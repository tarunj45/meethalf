"""Optional venue and travel providers. Network I/O occurs outside room transactions."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .algorithms import SPEED, centroid, haversine

VALHALLA = os.getenv("VALHALLA_URL", "").rstrip("/")
OVERPASS = os.getenv("OVERPASS_URL", "")
GEOCODER = os.getenv("GEOCODER_URL", "").rstrip("/")
USER_AGENT = os.getenv("PROVIDER_USER_AGENT", "MeetHalf local development")
ROUTING_CLIENT_ID = os.getenv("ROUTING_CLIENT_ID", "meethalf-local-development")
COSTING = {"walk": "pedestrian", "drive": "auto", "cycle": "bicycle"}
CATEGORIES = {"cafe": "Café", "restaurant": "Restaurant", "park": "Park",
              "library": "Library", "marketplace": "Market", "arts_centre": "Arts centre"}


class ProviderError(Exception):
    pass


def fetch(url, data=None, content_type="application/json"):
    headers = {"User-Agent": USER_AGENT, "Content-Type": content_type}
    if VALHALLA and url.startswith(f"{VALHALLA}/"):
        headers["X-Client-Id"] = ROUTING_CLIENT_ID
    request = Request(url, data, headers)
    try:
        with urlopen(request, timeout=7) as response:
            return json.loads(response.read(4_000_000))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise ProviderError("The configured provider is temporarily unavailable.") from exc


def discover(center):
    if not OVERPASS:
        return []
    lat, lon = center
    query = (
        '[out:json][timeout:5];('
        f'nwr(around:3500,{lat},{lon})[amenity~"^(cafe|restaurant|library|marketplace|arts_centre)$"][name];'
        f'nwr(around:3500,{lat},{lon})[leisure=park][name];'
        ');out center 80;'
    )
    payload = fetch(OVERPASS, urlencode({"data": query}).encode(), "application/x-www-form-urlencoded")
    venues, seen = [], set()
    for element in payload.get("elements", []):
        tags = element["tags"]
        point = element.get("center", element)
        coordinates = (point["lat"], point["lon"])
        key = (tags["name"].casefold(), *(round(value, 4) for value in coordinates))
        if key in seen:
            continue
        seen.add(key)
        venues.append({"id": f"osm-{element['type']}-{element['id']}", "name": tags["name"],
                       "point": coordinates, "category": CATEGORIES[tags.get("amenity", tags.get("leisure"))],
                       "accessible": True if tags.get("wheelchair") == "yes" else None})
    return sorted(venues, key=lambda venue: haversine(center, venue["point"]))[:16]


def recommend_inputs(people, manual):
    center = centroid([p["point"] for p in people])
    venues = list(manual) + discover(center)
    if not venues:
        venues = [{"id": "center", "name": "Geographic midpoint", "point": center,
                   "category": "Custom point", "accessible": None}]
    if not VALHALLA:
        matrix = [[haversine(p["point"], v["point"])*60/SPEED[p["mode"]] for v in venues] for p in people]
        return venues, matrix, "Straight-line estimates · excludes roads, barriers and traffic"

    def location(point):
        return {"lat": point[0], "lon": point[1]}

    matrix = [None] * len(people)
    for mode, costing in COSTING.items():
        indices = [i for i, p in enumerate(people) if p["mode"] == mode]
        if not indices:
            continue
        payload = {"sources": [location(people[i]["point"]) for i in indices],
                   "targets": [location(v["point"]) for v in venues], "costing": costing}
        result = fetch(f"{VALHALLA}/sources_to_targets", json.dumps(payload).encode())
        rows = result.get("sources_to_targets", [])
        if len(rows) != len(indices) or any(len(row) != len(venues) for row in rows):
            raise ProviderError("The configured router returned an incomplete matrix.")
        for i, row in zip(indices, rows, strict=True):
            matrix[i] = [cell["time"]/60 if isinstance(cell.get("time"), (int, float))
                         and cell["time"] >= 0 else None for cell in row]
    return venues, matrix, "Valhalla · © OpenStreetMap contributors · no live traffic"


def geocode(query):
    if not GEOCODER:
        raise ProviderError("Address search is unconfigured. Enter coordinates or use your location.")
    url = GEOCODER + "/search?" + urlencode({"q": query, "format": "jsonv2", "limit": 5})
    return [{"name": item["display_name"], "point": [float(item["lat"]), float(item["lon"])]}
            for item in fetch(url)]

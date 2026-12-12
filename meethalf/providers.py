"""Optional venue and travel providers. Network I/O occurs outside room transactions."""
import json
import os
from math import cos, isfinite, radians
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .algorithms import SPEED, centroid, haversine

VALHALLA = os.getenv("VALHALLA_URL", "").rstrip("/")
ORS_KEY = os.getenv("OPENROUTESERVICE_API_KEY", "")
ORS_BASE = "https://api.heigit.org/openrouteservice/v2"
ORS_MATRIX = ORS_BASE + "/matrix"
ORS_PROFILES = {"drive": "driving-car", "walk": "foot-walking", "cycle": "cycling-regular"}
PUBLIC_OVERPASS = "https://overpass.private.coffee/api/interpreter"
REGIONAL_OVERPASS = "https://ovp.dresel.systems"
OVERPASS = os.getenv("OVERPASS_URL", "regional" if os.getenv("VERCEL") == "1" else "")
GEOCODER = os.getenv("GEOCODER_URL", "").rstrip("/")
GOOGLE_MAPS_KEY = os.getenv("GOOGLE_MAPS_BROWSER_KEY", "")
WEATHER_URL = os.getenv("OPEN_METEO_URL", "").rstrip("/")
WEATHER_KEY = os.getenv("OPEN_METEO_API_KEY", "")
USER_AGENT = os.getenv("PROVIDER_USER_AGENT") or "MeetHalf (" + (
    os.getenv("PUBLIC_ORIGIN") or os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or "local development") + ")"
ROUTING_CLIENT_ID = os.getenv("ROUTING_CLIENT_ID", "meethalf-local-development")
COSTING = {"walk": "pedestrian", "drive": "auto", "cycle": "bicycle"}
CATEGORIES = {"cafe": "Café", "restaurant": "Restaurant", "park": "Park",
              "library": "Library", "marketplace": "Market", "arts_centre": "Arts centre"}
_public_cache = {}
_cache_lock = Lock()


class ProviderError(Exception):
    pass


def fetch(url, data=None, content_type="application/json", authorization=None):
    headers = {"User-Agent": USER_AGENT, "Content-Type": content_type}
    if VALHALLA and url.startswith(f"{VALHALLA}/"):
        headers["X-Client-Id"] = ROUTING_CLIENT_ID
    if authorization:
        headers["Authorization"] = authorization
    request = Request(url, data, headers)
    try:
        with urlopen(request, timeout=7) as response:
            return json.loads(response.read(4_000_000))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise ProviderError("The configured provider is temporarily unavailable.") from exc


def cached_public(key, lifetime, fetch_value):
    with _cache_lock:
        cached = _public_cache.get(key)
        if cached and cached[0] > monotonic():
            return cached[1]
    value = fetch_value()
    with _cache_lock:
        if len(_public_cache) >= 128:
            del _public_cache[min(_public_cache, key=lambda item: _public_cache[item][0])]
        _public_cache[key] = monotonic() + lifetime, value
    return value


def overpass_endpoints(lat, lon):
    if OVERPASS != "regional":
        return [OVERPASS]
    if lon < -30:
        region = "-na" if lat >= 8 else "-sa"
    elif -28 <= lon <= 45 and lat >= 35:
        region = ""
    elif -26 <= lon <= 54 and lat < 35:
        region = "-af"
    elif lon >= 110 and lat < -10:
        region = "-oc"
    else:
        region = "-as"
    return [f"{REGIONAL_OVERPASS}/api{region}/interpreter", PUBLIC_OVERPASS]


def discover(center, radius, category=None):
    if not OVERPASS:
        return []
    lat, lon = (round(coordinate, 2) for coordinate in center)
    # Use indexed bounding boxes and keep the exact group center out of provider requests.
    delta_lat = (radius + 800) / 111320
    delta_lon = min(180, delta_lat / max(0.001, cos(radians(lat))))
    south, north = max(-90, lat - delta_lat), min(90, lat + delta_lat)
    west, east = lon - delta_lon, lon + delta_lon
    if delta_lon >= 180:
        intervals = [(-180, 180)]
    elif west < -180:
        intervals = [(-180, east), (west + 360, 180)]
    elif east > 180:
        intervals = [(west, 180), (-180, east - 360)]
    else:
        intervals = [(west, east)]
    tags = [("leisure" if key == "park" else "amenity", key) for key, label in CATEGORIES.items()
            if (label == category if category else key in ("cafe", "restaurant"))]
    if not tags:
        return []
    filters = "".join(f'nwr["{kind}"="{value}"]["name"]({south:.4f},{left:.4f},{north:.4f},{right:.4f});'
                      for left, right in intervals for kind, value in tags)
    query = f"[out:json][timeout:4];({filters});out center 100;"

    def search():
        for endpoint in overpass_endpoints(lat, lon):
            try:
                payload = fetch(endpoint, urlencode({"data": query}).encode(), "application/x-www-form-urlencoded")
                if isinstance(payload, dict) and isinstance(payload.get("elements"), list) and not payload.get("remark"):
                    return payload["elements"]
            except ProviderError:
                continue
        raise ProviderError("No venue provider responded.")

    elements = cached_public(("overpass", OVERPASS, query), 1800, search)
    venues, seen = [], set()
    for element in elements:
        tags = element.get("tags", {})
        point = element.get("center", element)
        category = CATEGORIES.get(tags.get("amenity", tags.get("leisure")))
        if not category or not tags.get("name") or "lat" not in point or "lon" not in point:
            continue
        coordinates = (point["lat"], point["lon"])
        if haversine(center, coordinates) > radius/1000:
            continue
        key = (tags["name"].casefold(), *(round(value, 4) for value in coordinates))
        if key in seen:
            continue
        seen.add(key)
        venues.append({"id": f"osm-{element['type']}-{element['id']}", "name": tags["name"],
                       "point": coordinates, "category": category,
                       "accessible": {"yes": True, "no": False}.get(tags.get("wheelchair"))})
    return venues


def routing_status():
    if ORS_KEY:
        return "openrouteservice configured"
    if VALHALLA:
        return "Valhalla configured"
    return "Straight-line estimates"


def openrouteservice_matrix(people, venues):
    matrix = [None] * len(people)
    for mode, profile in ORS_PROFILES.items():
        indices = [index for index, person in enumerate(people) if person["mode"] == mode]
        if not indices:
            continue
        points = [people[index]["point"] for index in indices] + [venue["point"] for venue in venues]
        request = {"locations": [[lon, lat] for lat, lon in points],
                   "sources": [str(index) for index in range(len(indices))],
                   "destinations": [str(index) for index in range(len(indices), len(points))],
                   "metrics": ["duration"]}
        result = fetch(f"{ORS_MATRIX}/{profile}", json.dumps(request).encode(), authorization=ORS_KEY)
        rows = result.get("durations") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) != len(indices) or any(
                not isinstance(row, list) or len(row) != len(venues) for row in rows):
            raise ProviderError("openrouteservice returned an incomplete matrix.")
        for index, row in zip(indices, rows, strict=True):
            matrix[index] = [seconds/60 if type(seconds) in (int, float) and isfinite(seconds) and seconds >= 0
                             else None for seconds in row]
    return matrix


def recommend_inputs(people, manual, category=None, accessible=False, discover_venues=True):
    center = centroid([p["point"] for p in people])
    radius = round(min(12000, max(3500, max(haversine(center, p["point"]) for p in people) * 350)))
    venues = [v for v in manual if (not category or v["category"] == category)
              and (not accessible or v["accessible"] is True)]
    try:
        found = discover(center, radius, category) if discover_venues else []
    except ProviderError:
        if not venues:
            raise ProviderError("Nearby venue search is temporarily unavailable. Add a venue using the map.")
        found = []
    # Shortlist by the worst straight-line journey time before spending a road-matrix request.
    found = [v for v in found if not accessible or v["accessible"] is True]
    found.sort(key=lambda v: max(haversine(p["point"], v["point"])/SPEED[p["mode"]] for p in people))
    venues += found[:16]
    if not venues:
        raise ProviderError("No meeting venues match. Try a different filter or add a venue using the map.")
    if ORS_KEY:
        return venues, openrouteservice_matrix(people, venues), "openrouteservice · © OpenStreetMap contributors · no live traffic"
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
    if GEOCODER:
        url = GEOCODER + "/search?" + urlencode({"q": query, "format": "jsonv2", "limit": 5})
        return [{"name": item["display_name"], "point": [float(item["lat"]), float(item["lon"])]}
                for item in fetch(url)]
    if ORS_KEY:
        url = "https://api.heigit.org/pelias/v1/search?" + urlencode({"text": query, "size": 5})
        results = fetch(url, authorization=ORS_KEY)
        return [{"name": item["properties"]["label"], "point": item["geometry"]["coordinates"][:2][::-1]}
                for item in results.get("features", []) if item.get("geometry", {}).get("type") == "Point"]
    raise ProviderError("Address search is unconfigured. Place a map pin, enter coordinates, or use your location.")


def reverse_geocode(point):
    lat, lon = point
    if GEOCODER:
        url = GEOCODER + "/reverse?" + urlencode({"lat": lat, "lon": lon, "format": "jsonv2"})
        return fetch(url).get("display_name")
    if ORS_KEY:
        url = "https://api.heigit.org/pelias/v1/reverse?" + urlencode({
            "point.lat": lat, "point.lon": lon, "size": 1})
        features = fetch(url, authorization=ORS_KEY).get("features", [])
        return features[0].get("properties", {}).get("label") if features else None
    raise ProviderError("Reverse address lookup is unconfigured.")


def route(origin, venue, mode):
    if not ORS_KEY:
        distance = haversine(origin, venue)
        return {"geometry": None, "minutes": distance*60/SPEED[mode],
                "kilometers": distance, "source": "Straight-line estimate"}
    points = [origin[::-1], venue[::-1]]
    payload = json.dumps({"coordinates": points, "instructions": False}).encode()
    response = fetch(f"{ORS_BASE}/directions/{ORS_PROFILES[mode]}/geojson", payload,
                     authorization=ORS_KEY)
    features = response.get("features", [])
    feature = features[0] if features else {}
    geometry = feature.get("geometry", {})
    summary = feature.get("properties", {}).get("summary", {})
    if geometry.get("type") != "LineString" or any(
            type(summary.get(key)) not in (int, float) or not isfinite(summary[key]) or summary[key] < 0
            for key in ("duration", "distance")):
        raise ProviderError("No road route was returned for this journey.")
    return {"geometry": geometry, "minutes": summary["duration"]/60,
            "kilometers": summary["distance"]/1000,
            "source": "openrouteservice · © OpenStreetMap contributors · no live traffic"}


def time_rings(venue, mode):
    if not ORS_KEY:
        raise ProviderError("Time rings require openrouteservice.")

    def request_rings():
        payload = json.dumps({"locations": [venue[::-1]], "location_type": "destination",
                              "range": [600, 1200, 1800], "range_type": "time"}).encode()
        response = fetch(f"{ORS_BASE}/isochrones/{ORS_PROFILES[mode]}", payload, authorization=ORS_KEY)
        features = [{"type": "Feature", "geometry": item["geometry"],
                     "properties": {"minutes": item["properties"]["value"] // 60}}
                    for item in response.get("features", [])
                    if item.get("geometry", {}).get("type") in ("Polygon", "MultiPolygon")
                    and item.get("properties", {}).get("value") in (600, 1200, 1800)]
        if not features:
            raise ProviderError("No travel-time rings were returned for this venue.")
        return {"type": "FeatureCollection", "features": features}

    return cached_public(("rings", tuple(venue), mode), 1800, request_rings)


def venue_forecast(point, when):
    lat, lon = (round(value, 2) for value in point)
    # Open-Meteo hourly data are returned in UTC. Use the hour containing the meeting.
    hour = when.strftime("%Y-%m-%dT%H:00")

    def request_weather():
        query = {"latitude": lat, "longitude": lon, "timezone": "UTC",
                 "start_hour": hour, "end_hour": hour,
                 "hourly": "temperature_2m,precipitation_probability"}
        if WEATHER_KEY:
            query["apikey"] = WEATHER_KEY
        response = fetch(WEATHER_URL + "/v1/forecast?" + urlencode(query))
        data = response.get("hourly", {})
        if not data or hour not in data.get("time", []):
            return None
        index = data["time"].index(hour)
        try:
            temperature = data["temperature_2m"][index]
            rain = data["precipitation_probability"][index]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("The weather provider returned incomplete data.") from None
        return {"temperatureC": temperature, "precipitationPercent": rain, "source": "Open-Meteo"}

    return cached_public(("weather", lat, lon, hour), 900, request_weather)

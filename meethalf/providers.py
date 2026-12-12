"""Optional venue and travel providers. Network I/O occurs outside room transactions."""
import json
import os
from math import cos, isfinite, radians
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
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
TOMTOM_KEY = os.getenv("TOMTOM_API_KEY", "")
WEATHER_URL = os.getenv("OPEN_METEO_URL", "https://api.open-meteo.com" if os.getenv("VERCEL") == "1" else "").rstrip("/")
WEATHER_KEY = os.getenv("OPEN_METEO_API_KEY", "")
USER_AGENT = os.getenv("PROVIDER_USER_AGENT") or "MeetHalf (" + (
    os.getenv("PUBLIC_ORIGIN") or os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or "local development") + ")"
ROUTING_CLIENT_ID = os.getenv("ROUTING_CLIENT_ID", "meethalf-local-development")
COSTING = {"walk": "pedestrian", "drive": "auto", "cycle": "bicycle"}
CATEGORIES = {"cafe": "Café", "restaurant": "Restaurant", "park": "Park",
              "library": "Library", "marketplace": "Market", "arts_centre": "Arts centre",
              "mall": "Shopping mall", "coworking_space": "Coworking space",
              "cinema": "Entertainment", "theatre": "Entertainment", "museum": "Landmark",
              "monument": "Landmark"}
VENUE_TAGS = {"park": "leisure", "mall": "shop", "coworking_space": "office",
              "museum": "tourism", "monument": "historic"}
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


def search_boxes(center, radius):
    lat, lon = (round(coordinate, 2) for coordinate in center)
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
    return [(south, left, north, right) for left, right in intervals]


def venue_details(tags):
    address = ", ".join(filter(None, (" ".join(filter(None, (
        tags.get("addr:housenumber"), tags.get("addr:street")))), tags.get("addr:city"))))
    website = tags.get("contact:website") or tags.get("website")
    try:
        url = urlsplit(website or "")
        if url.scheme not in ("https", "http") or not url.hostname:
            website = None
    except ValueError:
        website = None
    return {key: value[:240] for key, value in {
        "address": address, "website": website, "hours": tags.get("opening_hours"),
        "phone": tags.get("contact:phone") or tags.get("phone"),
        "seats": tags.get("seats"), "indoorSeating": tags.get("indoor_seating"),
        "outdoorSeating": tags.get("outdoor_seating"), "entryFee": tags.get("fee"), "entryCharge": tags.get("charge"),
    }.items() if value}


def discover(center, radius, category=None, extra_centers=()):
    if not OVERPASS:
        return []
    tags = [(VENUE_TAGS.get(key, "amenity"), key) for key, label in CATEGORIES.items()
            if (label == category if category else key in ("cafe", "restaurant"))]
    if not tags:
        return []
    areas = [(center, radius), *extra_centers]
    query = "[out:json][timeout:5];"
    seen_boxes = set()
    for point, distance in areas:
        for box in search_boxes(point, distance):
            bounds = ",".join(f"{value:.4f}" for value in box)
            if bounds not in seen_boxes:
                seen_boxes.add(bounds)
                filters = "".join(f'nwr["{kind}"="{value}"]["name"]({bounds});' for kind, value in tags)
                query += f"({filters});out center 55;"

    def search():
        for endpoint in overpass_endpoints(*center):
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
        category = next((CATEGORIES[value] for kind, value in (
            (kind, tags.get(kind)) for kind in ("amenity", "leisure", "shop", "office", "tourism", "historic"))
            if value in CATEGORIES and VENUE_TAGS.get(value, "amenity") == kind), None)
        if not category or not tags.get("name") or "lat" not in point or "lon" not in point:
            continue
        coordinates = (point["lat"], point["lon"])
        if not any(haversine(point, coordinates) <= distance/1000 for point, distance in areas):
            continue
        key = (tags["name"].casefold(), *(round(value, 4) for value in coordinates))
        if key in seen:
            continue
        seen.add(key)
        venues.append({"id": f"osm-{element['type']}-{element['id']}", "name": tags["name"],
                       "point": coordinates, "category": category,
                       "accessible": {"yes": True, "no": False}.get(tags.get("wheelchair"))} | venue_details(tags))
    return venues


def routing_status():
    if ORS_KEY:
        return "openrouteservice configured"
    if VALHALLA:
        return "Valhalla configured"
    return "Straight-line estimates"


def openrouteservice_matrix(people, venues, distances=None):
    matrix = [None] * len(people)
    for mode, profile in ORS_PROFILES.items():
        indices = [index for index, person in enumerate(people) if person["mode"] == mode]
        if not indices:
            continue
        points = [people[index]["point"] for index in indices] + [venue["point"] for venue in venues]
        request = {"locations": [[lon, lat] for lat, lon in points],
                   "sources": [str(index) for index in range(len(indices))],
                   "destinations": [str(index) for index in range(len(indices), len(points))],
                   "metrics": ["duration", "distance"] if distances is not None else ["duration"]}
        result = fetch(f"{ORS_MATRIX}/{profile}", json.dumps(request).encode(), authorization=ORS_KEY)
        rows = result.get("durations") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) != len(indices) or any(
                not isinstance(row, list) or len(row) != len(venues) for row in rows):
            raise ProviderError("openrouteservice returned an incomplete matrix.")
        for index, row in zip(indices, rows, strict=True):
            matrix[index] = [seconds/60 if type(seconds) in (int, float) and isfinite(seconds) and seconds >= 0
                             else None for seconds in row]
        if distances is not None:
            meters = result.get("distances", [])
            if len(meters) == len(indices) and all(isinstance(row,list) and len(row)==len(venues) for row in meters):
                for index, row in zip(indices,meters,strict=True):
                    distances[index] = [value/1000 if type(value) in (int,float) and isfinite(value) and value >= 0
                                        else None for value in row]
    return matrix


def search_speed(mode):
    return SPEED.get(mode,15)


def corridor_centers(people):
    points = [p["point"] for p in people]
    weights = [1/search_speed(p["mode"]) for p in people]
    center = centroid(points, weights)
    a, b = max(((a, b) for i, a in enumerate(points) for b in points[i+1:]),
               key=lambda pair: haversine(*pair))
    distance = haversine(a,b)
    radius = min(6500, max(2400, round(distance*280)))
    anchors = [center]
    if distance >= 2:
        anchors.extend(centroid([a,b], [weight, 1-weight]) for weight in (.7, .3))
        if ORS_KEY and len(people) == 2 and people[0]["mode"] in ORS_PROFILES and people[0]["mode"] == people[1]["mode"]:
            try:
                coordinates = route(a,b,people[0]["mode"])["geometry"]["coordinates"]
                track = [(lat,lon) for lon,lat in coordinates]
                segments = [haversine(start,end) for start,end in zip(track,track[1:])]
                remaining = sum(segments)/2
                for start, end, length in zip(track,track[1:],segments):
                    if length > 0 and remaining <= length:
                        # Prefer the connecting road corridor when a river or highway changes access.
                        fraction = max(0, remaining/length)
                        anchors.insert(0, centroid([start,end], [1-fraction,fraction]))
                        break
                    remaining -= length
            except (ProviderError, KeyError, TypeError, ValueError):
                pass
    selected = []
    for anchor in anchors:
        if all(haversine(anchor, point) >= 1.4 for point in selected):
            selected.append(anchor)
    return [(point, radius) for point in selected]


def recommend_inputs(people, manual, category=None, accessible=False, discover_venues=True, cached_venues=None):
    venues = [v for v in manual if (not category or v["category"] == category)
              and (not accessible or v["accessible"] is True)]
    areas = corridor_centers(people) if discover_venues else []
    try:
        found = discover(*areas[0], category, areas[1:]) if areas else []
    except ProviderError:
        found = [venue | {"cachedVenue": True} for venue in cached_venues(areas)] if cached_venues else []
        if not venues and not found:
            raise ProviderError("Nearby venue search is temporarily unavailable. Add a venue using the map.")
    found = [v for v in found if not accessible or v["accessible"] is True]
    # Give each part of the corridor a share of the road matrix before filling the remaining slots.
    shortlist = {}
    for center, radius in areas:
        nearby = sorted((v for v in found if haversine(center,v["point"]) <= radius/1000),
                        key=lambda v: haversine(center,v["point"]))
        for v in nearby[:5]:
            shortlist[v["id"]] = v
    found.sort(key=lambda v: max(haversine(p["point"], v["point"])/search_speed(p["mode"]) for p in people))
    for v in found:
        if len(shortlist) >= 32:
            break
        shortlist.setdefault(v["id"],v)
    venues += list(shortlist.values())
    if not venues:
        raise ProviderError("No meeting venues match. Try a different filter or add a venue using the map.")
    has_costs = any(p.get("costPerKm") is not None for p in people)
    distances = [[haversine(p["point"],v["point"]) for v in venues] for p in people] if has_costs else None
    if ORS_KEY:
        distances = [[None] * len(venues) for _ in people] if has_costs else None
        matrix = openrouteservice_matrix(people, venues, distances)
        if distances is not None:
            venues = with_costs(venues, people, distances)
        return venues, matrix, "openrouteservice · © OpenStreetMap contributors · no live traffic"
    if not VALHALLA:
        matrix = [[haversine(p["point"], v["point"])*60/SPEED[p["mode"]] if p["mode"] in SPEED else None
                   for v in venues] for p in people]
        return with_costs(venues, people, distances), matrix, "Straight-line estimates · excludes roads, barriers and traffic"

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
    return with_costs(venues, people, distances), matrix, "Valhalla · © OpenStreetMap contributors · no live traffic"


def with_costs(venues, people, distances):
    if distances is None:
        return venues
    priced = []
    for index, venue in enumerate(venues):
        rates = [p.get("costPerKm") for p in people]
        costs = [distance[index]*rate if distance[index] is not None and rate is not None else None
                 for distance, rate in zip(distances,rates,strict=True)]
        too_expensive = any(p.get("budget") is not None and (cost is None or cost > p["budget"])
                            for p, cost in zip(people,costs,strict=True))
        priced.append(venue | {"overBudget": too_expensive,
                              "groupCost": round(sum(costs), 2) if all(c is not None for c in costs) else None})
    return priced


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


def traffic_route(origin, venue):
    if not TOMTOM_KEY:
        raise ProviderError("Live traffic needs a free TomTom routing key.")
    locations = ":".join(f"{lat:.6f},{lon:.6f}" for lat,lon in (origin,venue))
    query = urlencode({"key":TOMTOM_KEY,"traffic":"true","travelMode":"car",
                       "routeType":"fastest","routeRepresentation":"polyline","computeTravelTimeFor":"all"})
    response = fetch(f"https://api.tomtom.com/routing/1/calculateRoute/{locations}/json?{query}")
    try:
        route = response["routes"][0]
        summary = route["summary"]
        coordinates = [[point["longitude"],point["latitude"]] for leg in route["legs"] for point in leg["points"]]
        minutes = summary["travelTimeInSeconds"]/60
        kilometers = summary["lengthInMeters"]/1000
        delay = summary["trafficDelayInSeconds"]/60
        if len(coordinates)<2 or not all(isfinite(value) and value>=0 for value in (minutes,kilometers,delay)):
            raise ValueError("Incomplete route")
    except (KeyError,IndexError,TypeError,ValueError) as exc:
        raise ProviderError("Current traffic data was unavailable for this route.") from exc
    return {"geometry":{"type":"LineString","coordinates":coordinates},"minutes":minutes,"kilometers":kilometers,
            "trafficDelayMinutes":delay,"source":"TomTom · traffic-aware driving estimate"}


def time_rings(venue, mode):
    if not ORS_KEY:
        raise ProviderError("Time rings require openrouteservice.")

    def request_rings():
        payload = json.dumps({"locations": [venue[::-1]], "location_type": "destination",
                              "range": [900, 1800, 2700, 3600], "range_type": "time"}).encode()
        response = fetch(f"{ORS_BASE}/isochrones/{ORS_PROFILES[mode]}", payload, authorization=ORS_KEY)
        features = [{"type": "Feature", "geometry": item["geometry"],
                     "properties": {"minutes": item["properties"]["value"] // 60}}
                    for item in response.get("features", [])
                    if item.get("geometry", {}).get("type") in ("Polygon", "MultiPolygon")
                    and item.get("properties", {}).get("value") in (900, 1800, 2700, 3600)]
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

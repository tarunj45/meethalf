"""Deterministic geospatial baselines and independent network algorithms."""

from heapq import heappop, heappush
from math import asin, atan2, cos, degrees, hypot, radians, sin, sqrt
from statistics import fmean, pstdev

RADIUS = 6371.0088
SPEED = {"drive": 29, "cycle": 15, "walk": 4.6}
PRESETS = {"balanced": (.47, .30, .23), "fair": (.15, .15, .70),
           "total": (0, 1, 0), "max": (1, 0, 0), "budget": (.47,.30,.23)}


def haversine(a, b):
    lat, lon = map(radians, a)
    lat2, lon2 = map(radians, b)
    h = sin((lat2-lat)/2)**2 + cos(lat)*cos(lat2)*sin((lon2-lon)/2)**2
    return 2 * RADIUS * asin(sqrt(min(1, max(0, h))))


def centroid(points, weights=None):
    weights = [1] * len(points) if weights is None else weights
    xyz = [0., 0., 0.]
    for (lat, lon), weight in zip(points, weights, strict=True):
        lat, lon = radians(lat), radians(lon)
        for i, value in enumerate((cos(lat)*cos(lon), cos(lat)*sin(lon), sin(lat))):
            xyz[i] += weight * value
    x, y, z = xyz
    if hypot(hypot(x, y), z) < 1e-12:
        return points[0]
    return degrees(atan2(z, hypot(x, y))), degrees(atan2(y, x))


def geometric_median(points):
    """Modified Weiszfeld in a local tangent plane, intended for city-scale origins."""
    lat, lon = centroid(points)
    scale = max(.00001, cos(radians(lat)))
    local = [(p[0]-lat, ((p[1]-lon+180) % 360-180)*scale) for p in points]
    current = (fmean(p[0] for p in local), fmean(p[1] for p in local))
    for _ in range(500):
        terms = [(a-current[0], b-current[1]) for a, b in local]
        distances = [hypot(a, b) for a, b in terms]
        subset = [(a, b, d) for (a, b), d in zip(terms, distances) if d > 1e-10]
        if not subset:
            break
        sx = sum(a/d for a, b, d in subset)
        sy = sum(b/d for a, b, d in subset)
        magnitude = hypot(sx, sy)
        coincident = len(local)-len(subset)
        if magnitude <= coincident:
            break
        step = (1-coincident/magnitude)/sum(1/d for a, b, d in subset)
        current = (current[0]+sx*step, current[1]+sy*step)
        if magnitude*step < 1e-9:
            break
    return lat+current[0], (lon+current[1]/scale+180)%360-180


def shortest(graph, start, target=None, heuristic=lambda _: 0):
    """Dijkstra with the default heuristic, A* with an admissible heuristic."""
    best, previous = {start: 0.}, {}
    queue = [(heuristic(start), 0., start)]
    while queue:
        _, distance, node = heappop(queue)
        if distance != best[node]:
            continue
        if node == target:
            break
        for neighbor, weight in graph.get(node, ()):
            if weight < 0:
                raise ValueError("Edge weights must be nonnegative")
            next_distance = distance + weight
            if next_distance < best.get(neighbor, float("inf")):
                best[neighbor], previous[neighbor] = next_distance, node
                heappush(queue, (next_distance+heuristic(neighbor), next_distance, neighbor))
    return best, previous


def path(previous, start, target):
    route = [target]
    while route[-1] != start:
        if route[-1] not in previous:
            return []
        route.append(previous[route[-1]])
    return route[::-1]


def rank(participants, venues, matrix, preset="balanced", weights=None, category=None, wheelchair=False):
    choices, rejected = [], {}
    for index, venue in enumerate(venues):
        trips = [matrix[i][index] for i in range(len(participants))]
        reason = venue.get("venueRejection")
        if reason:
            rejected[venue["id"]] = reason
            continue
        if category and venue["category"] != category:
            reason = "Category mismatch"
        elif wheelchair and venue.get("accessible") is not True:
            reason = "Wheelchair access unverified"
        elif any(t is None for t in trips):
            reason = "Unreachable for at least one mode"
        elif any(p.get("limit") is not None and t > p["limit"] for p, t in zip(participants, trips)):
            reason = "Exceeds a participant’s travel limit"
        elif venue.get("overBudget"):
            reason = "Exceeds a participant’s estimated transport budget"
        if reason:
            rejected[venue["id"]] = reason
            continue
        mean = fmean(trips)
        choices.append({**venue, "trips": [round(t, 1) for t in trips],
                        "maximum": max(trips), "total": sum(trips),
                        "spread": max(trips)-min(trips), "mean": mean,
                        "stddev": pstdev(trips), "mad": fmean(abs(t-mean) for t in trips)})
    keys = ("maximum", "total", "spread")
    traits = [(min(c[k] for c in choices), max(c[k] for c in choices))
              for k in keys] if choices else []
    weights = PRESETS[preset] if weights is None else weights
    if len(weights) != len(keys) or any(not 0 <= w <= 100 for w in weights) or not sum(weights):
        raise ValueError("Supply three nonnegative weights with a positive sum")
    for choice in choices:
        choice["breakdown"] = {
            key: (choice[key]-lo)/(hi-lo)*weight/sum(weights) if hi > lo else 0.
            for key, (lo, hi), weight in zip(keys, traits, weights, strict=True)
        }
        choice["score"] = sum(choice["breakdown"].values())
        choice["pareto"] = not any(
            all(other[k] <= choice[k] for k in keys) and any(other[k] < choice[k] for k in keys)
            for other in choices
        )
    def ranking_key(choice):
        cost = choice.get("groupCost")
        budget = (cost if cost is not None else float("inf")) if preset == "budget" else 0
        return budget, choice["score"], choice["maximum"], choice["total"], choice["id"]

    choices.sort(key=ranking_key)
    return choices, rejected


def intersect_availability(windows):
    common = sorted(windows[0]) if windows else []
    for person in windows[1:]:
        common = sorted((max(a, c), min(b, d)) for a, b in common for c, d in person
                        if max(a, c) < min(b, d))
    merged = []
    for start, end in common:
        if merged and merged[-1][1] >= start:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged

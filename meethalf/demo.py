"""Synthetic city networks. Coordinates and duration estimates are demonstration data."""

from .algorithms import SPEED, centroid, geometric_median, haversine, path, rank, shortest

COLORS = ["#be9aff", "#ff9a6c", "#79bcff", "#f6d67b", "#f384b8", "#68d5bc"]
SCENARIOS = [
    {"id": "jaipur", "city": "Jaipur", "center": [26.9124, 75.7873],
     "labels": ["Vaishali Nagar", "Vidyadhar Nagar", "Malviya Nagar", "Raja Park"],
     "names": ["Aarav", "Diya", "Kabir", "Meera"], "scale": .0041},
    {"id": "bengaluru", "city": "Bengaluru", "center": [12.9716, 77.5946],
     "labels": ["Malleshwaram", "Hebbal", "Jayanagar", "Indiranagar", "Richmond Town"],
     "names": ["Isha", "Neel", "Ananya", "Dev", "Riya"], "scale": .005},
    {"id": "delhi", "city": "Delhi NCR", "center": [28.6139, 77.2090],
     "labels": ["Dwarka", "North Delhi", "Noida"],
     "names": ["Arjun", "Tara", "Sana"], "scale": .0075},
]
VENUES = {
    "junction": ("The Junction Café", 40, "Café", True),
    "garden": ("Central Garden", 31, "Park", True),
    "library": ("City Reading Room", 50, "Library", False),
    "market": ("Market Hall", 46, "Restaurant", True),
    "courtyard": ("The Courtyard", 58, "Café", False),
    "island": ("Riverside Pavilion", 81, "Landmark", False),
}


def network(scenario):
    lat, lon = scenario["center"]
    step = scenario["scale"]
    nodes = {i: (lat+(i//9-4)*step, lon+(i%9-4)*step) for i in range(81)}
    nodes[81] = (lat+5*step, lon+2*step)
    edges = []
    for i in range(81):
        for j in (i-1, i+1, i-9, i+9):
            if j not in range(81) or abs(i//9-j//9)+abs(i%9-j%9) != 1:
                continue
            # A corridor interruption leaves crossings at three streets.
            if {i%9,j%9} == {5,6} and i//9 not in (1,4,7):
                continue
            edges.append((i,j))
    return nodes, edges


def scenario_for(key):
    return next(s for s in SCENARIOS if s["id"] == key)


def participants_for(scenario):
    modes = ("drive", "cycle", "drive", "walk", "cycle")
    return [{"id": str(i), "name": name, "node": node, "mode": modes[i],
             "label": scenario["labels"][i], "color": COLORS[i], "point": list(network(scenario)[0][node])}
            for i, (name, node) in enumerate(zip(scenario["names"], (29,65,15,43,39)))]


def graph_for(nodes, edges, mode):
    graph = {}
    for start, end in edges:
        # The ring road is one-way for motorists on alternating blocks.
        if mode == "drive" and end == start-1 and start//9 in (2,6):
            continue
        speed = SPEED[mode] * (1 if (start+end)%5 else .67)
        graph.setdefault(start, []).append((end, 60*haversine(nodes[start], nodes[end])/speed))
    return graph


def recommend(scenario, modes=None, preset="balanced", weights=None, limit=None,
              nodes_override=None, category=None, wheelchair=False):
    nodes, edges = network(scenario)
    participants = participants_for(scenario)
    for i, participant in enumerate(participants):
        if modes:
            participant["mode"] = modes[i]
        if nodes_override:
            participant["node"] = nodes_override[i]
            participant["point"] = nodes[participant["node"]]
        participant["limit"] = limit
    venues = [{"id": key, "name": name, "point": nodes[node], "node": node,
               "category": kind, "accessible": access}
              for key, (name, node, kind, access) in VENUES.items()]
    trees = [shortest(graph_for(nodes, edges, p["mode"]), p["node"]) for p in participants]
    matrix = [[tree.get(v["node"]) for v in venues] for tree, _ in trees]
    choices, rejected = rank(participants, venues, matrix, preset, weights, category, wheelchair)
    for candidate in choices:
        candidate["routes"] = [[nodes[node] for node in path(previous, p["node"], candidate["node"])]
                               for p, (_, previous) in zip(participants, trees, strict=True)]
    origins = [p["point"] for p in participants]
    centers = {"Geographic centroid": centroid(origins),
               "Weighted centroid": centroid(origins, list(range(1, len(origins)+1))),
               "Geometric median": geometric_median(origins)}
    baselines = {name: min(choices, key=lambda c: haversine(c["point"], point))["id"] if choices else None
                 for name, point in centers.items()}
    return {"scenario": scenario["id"], "city": scenario["city"], "participants": participants,
            "venues": venues, "candidates": choices, "rejected": rejected, "matrix": matrix,
            "baselines": baselines, "centers": centers, "network": {"nodes": nodes, "edges": edges},
            "source": "Simulated road network · no live traffic"}

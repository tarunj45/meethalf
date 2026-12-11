"""Generate repeatable wall-clock measurements from the bundled synthetic street graph."""
import json
import platform
import random
import statistics
from pathlib import Path
from time import perf_counter

from meethalf.algorithms import SPEED, haversine, rank, shortest
from meethalf.demo import VENUES, graph_for, network, recommend, SCENARIOS


def benchmark():
    seed, repeats = 1729, 60
    rng = random.Random(seed)
    nodes, edges = network(SCENARIOS[0])
    graphs = {mode: graph_for(nodes, edges, mode) for mode in SPEED}
    targets = [{"id": key, "node": value[1], "category": value[2]} for key,value in VENUES.items()]
    rows = []
    for n in (2,4,8,16,32):
        times = []
        for _ in range(repeats):
            players = [(rng.randrange(81),rng.choice(list(SPEED))) for _ in range(n)]
            start = perf_counter()
            mapped = [shortest(graphs[mode],node)[0] for node,mode in players]
            matrix = [[distance.get(v["node"]) for v in targets] for distance in mapped]
            rank([{} for _ in players],targets,matrix)
            times.append((perf_counter()-start)*1000)
        rows.append({"participants":n,"p50_ms":statistics.median(times),
                     "p95_ms":statistics.quantiles(times,n=100,method="inclusive")[94],"candidates":len(targets)})
    pairs = [rng.sample(range(81),2) for _ in range(repeats)]
    graph = graphs["drive"]
    searches = {}
    for algorithm in ("Dijkstra","A*"):
        start = perf_counter()
        costs = []
        for origin, target in pairs:
            heuristic = (lambda node: 60*haversine(nodes[node], nodes[target])/SPEED["drive"]) if algorithm == "A*" else lambda _: 0
            costs.append(shortest(graph,origin,target,heuristic)[0].get(target))
        searches[algorithm]={"aggregate_ms":(perf_counter()-start)*1000,"costs":costs}
    assert all(abs(a-b)<1e-7 if a is not None and b is not None else a==b
               for a,b in zip(searches["Dijkstra"].pop("costs"),searches["A*"].pop("costs"),strict=True))
    sample = recommend(SCENARIOS[0])
    preferred = sample["candidates"][0]
    baseline = next(v for v in sample["candidates"] if v["id"]==sample["baselines"]["Geographic centroid"])
    return {"seed":seed,"runs":repeats,"python":platform.python_version(),"system":platform.platform(),
            "cpu":platform.processor(),"dataset":"Jaipur-shaped synthetic fixture",
            "scaling":rows,"search":searches,
            "comparison":{name:{k:venue[k] for k in ("name","maximum","total","mean","spread","stddev")}
                          for name,venue in (("fairmeet",preferred),("geographic",baseline))}}


if __name__ == "__main__":
    report = benchmark()
    target = Path(__file__).resolve().parents[1] / "web/assets/benchmarks.json"
    target.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(report,indent=2))

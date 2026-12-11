# Benchmark report

Reproduce the recorded run with `python -m scripts.benchmark`. The run uses seed 1729, 60 trials per participant size, 82 synthetic nodes, six venue candidates, Python 3.13.3 and Windows 11 on AMD64 hardware. Directed fixture graphs are prebuilt. Timings include individual shortest paths, matrix construction and ranking. Wall-clock time excludes HTTP, map rendering, remote providers, database work and instance cold starts. Cache and live provider throughput are separate future measurements.

| Participants | Median | P95 |
| ---: | ---: | ---: |
| 2 | 1.02 ms | 2.07 ms |
| 4 | 1.57 ms | 2.95 ms |
| 8 | 3.54 ms | 5.40 ms |
| 16 | 5.46 ms | 7.44 ms |
| 32 | 10.79 ms | 13.89 ms |

The run compared 60 directed origin/destination pairs. Dijkstra took 9.67 ms in aggregate and A* took 7.57 ms, with equal path costs. These timings describe one synthetic workload. In the Jaipur sample, FairMeet and the centroid-nearest baseline both selected The Junction Café, with an 18.52-minute longest trip, 35.64 minutes total and a 15.89-minute travel-time range. See [machine-readable results](web/assets/benchmarks.json).

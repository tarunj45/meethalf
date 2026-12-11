import unittest

from meethalf.algorithms import (centroid, geometric_median, haversine,
                                intersect_availability, path, rank, shortest)
from meethalf.demo import recommend, scenario_for


class AlgorithmTests(unittest.TestCase):
    def test_earth_distance_and_antimeridian(self):
        self.assertAlmostEqual(haversine((0, 179), (0, -179)), 222.39, places=1)
        self.assertAlmostEqual(abs(centroid([(0, 179), (0, -179)])[1]), 180)
        self.assertLess(centroid([(0, -10), (0, 10)], [3, 1])[1], 0)

    def test_coincident_geometric_median(self):
        near = (12.75, 45.82)
        result = geometric_median([near, near, (12.9, 45.76)])
        self.assertLess(haversine(near, result), .001)

    def test_directed_dijkstra_and_astar(self):
        graph = {0: [(1, 1), (2, 8)], 1: [(2, 1)], 2: [(3, 1)]}
        basic, earlier = shortest(graph, 0, 3)
        informed, _ = shortest(graph, 0, 3, lambda node: 3-node)
        self.assertEqual(basic[3], informed[3])
        self.assertEqual(path(earlier,0,3), [0,1,2,3])
        self.assertNotIn(0, shortest(graph,3)[0])
        with self.assertRaises(ValueError):
            shortest({0:[(1,-1)]},0)

    def test_pareto_and_unreachable(self):
        venues = [{"id": key, "category":"Park"} for key in ('a','b','c','d')]
        people=[{"limit":10},{"limit":10}]
        result, rejected=rank(people,venues,[[4,6,8,None],[9,6,8,4]],preset="max")
        self.assertEqual(result[0]["id"],'b')
        self.assertTrue(result[0]["pareto"])
        self.assertFalse(next(row for row in result if row["id"]=='c')["pareto"])
        self.assertIn('d',rejected)
        self.assertEqual(rank(people,venues,[[None]*4,[1]*4])[0],[])
        with self.assertRaises(ValueError):
            rank(people,venues,[[4]*4,[4]*4],weights=[0,0,0])

    def test_interval_intersection(self):
        self.assertEqual(intersect_availability([[(1,5),(7,10)],[(3,7),(8,9)]]),[(3,5),(8,9)])
        self.assertEqual(intersect_availability([[(1,2)],[(2,3)]]),[])

    def test_reproducible_demo_and_constraints(self):
        scenario=scenario_for("jaipur")
        run=recommend(scenario)
        self.assertEqual(run,recommend(scenario))
        self.assertEqual(len(run["matrix"]),4)
        self.assertIn("island",run["rejected"])
        self.assertTrue(run["candidates"][0]["routes"])
        self.assertLess(len(recommend(scenario,limit=5)["candidates"]),len(run["candidates"]))

import json
import unittest
from unittest.mock import patch

from meethalf import providers


class OpenrouteServiceTests(unittest.TestCase):
    def test_batches_each_profile_and_preserves_order_and_unreachable_routes(self):
        people = [{"mode":"cycle","point":(26, 75)}, {"mode":"walk","point":(27, 76)},
                  {"mode":"cycle","point":(28, 77)}]
        venues = [{"point":(29, 78)}, {"point":(30, 79)}]
        replies = [{"durations":[[240, 540]]}, {"durations":[[600, None], [300, 720]]}]
        with patch.object(providers, "ORS_KEY", "test-key"), patch.object(providers, "fetch", side_effect=replies) as fetch:
            result = providers.openrouteservice_matrix(people, venues)
        self.assertEqual(result, [[10,None], [4,9], [5,12]])
        walking, cycle = fetch.call_args_list
        self.assertTrue(cycle.args[0].endswith("/cycling-regular"))
        self.assertTrue(walking.args[0].endswith("/foot-walking"))
        self.assertEqual(cycle.kwargs["authorization"],"test-key")
        self.assertEqual(json.loads(cycle.args[1]), {
            "locations":[[75,26],[77,28],[78,29],[79,30]], "sources":["0","1"],
            "destinations":["2","3"], "metrics":["duration"]
        })

    def test_rejects_incomplete_provider_matrix(self):
        with patch.object(providers, "fetch", return_value={"durations":[[]]}):
            with self.assertRaises(providers.ProviderError):
                providers.openrouteservice_matrix([{"mode":"drive","point":(26,75)}],[{"point":(27,76)}])

    def test_heigit_key_also_enables_address_search(self):
        answer = {"features":[{"geometry":{"type":"Point","coordinates":[75.79,26.91]},
                              "properties":{"label":"Test venue, Jaipur"}}]}
        with patch.object(providers, "ORS_KEY", "test-key"), patch.object(providers, "GEOCODER", ""), patch.object(providers, "fetch", return_value=answer) as fetch:
            self.assertEqual(providers.geocode("Test & venue"), [{"name":"Test venue, Jaipur","point":[26.91,75.79]}])
        self.assertIn("/pelias/v1/search?text=Test+%26+venue",fetch.call_args.args[0])
        self.assertEqual(fetch.call_args.kwargs["authorization"],"test-key")

    def test_returns_named_venues_instead_of_a_geographic_midpoint(self):
        people = [{"point": (26.91,75.79), "mode": "walk"}, {"point": (26.90,75.80), "mode": "cycle"}]
        venues = [{"name":"Coffee house","point":(26.91,75.80),"category":"Café","accessible":True,"id":"cafe"}]
        with patch.object(providers,"discover",return_value=venues), patch.object(providers,"ORS_KEY",""), patch.object(providers,"VALHALLA",""):
            options, matrix, _ = providers.recommend_inputs(people, [], "Café", True)
            self.assertEqual(options, venues)
            self.assertEqual([len(row) for row in matrix], [1, 1])
        with self.assertRaisesRegex(providers.ProviderError, "No meeting venues"):
            providers.recommend_inputs(people, [], discover_venues=False)

    def test_regional_venue_search_uses_a_bounding_box_and_falls_back(self):
        reply = {"elements":[{"type":"node","id":5,"lat":26.905,"lon":75.801,
                              "tags":{"name":"Coffee house","amenity":"cafe","wheelchair":"yes"}}]}
        with patch.object(providers,"OVERPASS","regional"), patch.object(providers,"_public_cache",{}), patch.object(
                providers,"fetch",side_effect=[providers.ProviderError("Unavailable"),reply]) as fetch:
            result = providers.discover((26.9041,75.8042),3500,"Café")
        self.assertEqual(result,[{"id":"osm-node-5","name":"Coffee house","category":"Café",
                                  "point":(26.905,75.801),"accessible":True}])
        self.assertIn("/api-as/",fetch.call_args_list[0].args[0])
        self.assertEqual(fetch.call_args_list[1].args[0],providers.PUBLIC_OVERPASS)
        self.assertNotIn(b"26.9041",fetch.call_args_list[0].args[1])

    def test_route_uses_geojson_and_converts_provider_units(self):
        geometry = {"type":"LineString","coordinates":[[75,26],[76,27]]}
        reply = {"features":[{"geometry":geometry,"properties":{"summary":{"distance":1500,"duration":540}}}]}
        with patch.object(providers,"ORS_KEY","test-key"), patch.object(providers,"fetch",return_value=reply) as fetch:
            route = providers.route([26,75],[27,76],"walk")
        self.assertEqual(route["geometry"], geometry)
        self.assertEqual((route["minutes"],route["kilometers"]), (9,1.5))
        self.assertEqual(json.loads(fetch.call_args.args[1])["coordinates"], [[75,26],[76,27]])

    def test_traffic_route_uses_live_delays(self):
        answer={"routes":[{"summary":{"travelTimeInSeconds":900,"lengthInMeters":12000,"trafficDelayInSeconds":180},
                           "legs":[{"points":[{"latitude":26,"longitude":75},{"latitude":27,"longitude":76}]}]}]}
        with patch.object(providers,"TOMTOM_KEY","test-key"),patch.object(providers,"fetch",return_value=answer) as fetch:
            route=providers.traffic_route((26,75),(27,76))
        self.assertIn("traffic=true",fetch.call_args.args[0])
        self.assertEqual((route["minutes"],route["trafficDelayMinutes"],route["kilometers"]),(15,3,12))

    def test_road_corridor_expands_venue_search_past_the_geographic_center(self):
        people=[{"point":(26.88,75.75),"mode":"walk"},{"point":(26.88,75.85),"mode":"walk"}]
        connector={"geometry":{"coordinates":[[75.75,26.88],[75.80,26.94],[75.85,26.88]]}}
        venue={"point":(26.94,75.80),"id":"coffee","name":"Market café","category":"Café","accessible":None}
        with patch.object(providers,"ORS_KEY","test-key"),patch.object(
                providers,"route",return_value=connector),patch.object(
                providers,"openrouteservice_matrix",return_value=[[15],[15]]),patch.object(
                providers,"discover",return_value=[venue]) as discover:
            venues,matrix,_=providers.recommend_inputs(people,[])
        self.assertAlmostEqual(discover.call_args.args[0][0],26.94,places=4)
        self.assertAlmostEqual(discover.call_args.args[0][1],75.80,places=4)
        self.assertGreaterEqual(len(discover.call_args.args[3]),2)
        self.assertEqual((venues,matrix),([venue],[[15],[15]]))

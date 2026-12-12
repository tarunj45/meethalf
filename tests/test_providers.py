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

    def test_route_uses_geojson_and_converts_provider_units(self):
        geometry = {"type":"LineString","coordinates":[[75,26],[76,27]]}
        reply = {"features":[{"geometry":geometry,"properties":{"summary":{"distance":1500,"duration":540}}}]}
        with patch.object(providers,"ORS_KEY","test-key"), patch.object(providers,"fetch",return_value=reply) as fetch:
            route = providers.route([26,75],[27,76],"walk")
        self.assertEqual(route["geometry"], geometry)
        self.assertEqual((route["minutes"],route["kilometers"]), (9,1.5))
        self.assertEqual(json.loads(fetch.call_args.args[1])["coordinates"], [[75,26],[76,27]])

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

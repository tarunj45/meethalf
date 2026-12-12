import io
import unittest
from datetime import datetime
from zipfile import ZipFile

from meethalf import transit
from meethalf.venue_hours import opening_status


class TransitTests(unittest.TestCase):
    def feed(self):
        archive = io.BytesIO()
        with ZipFile(archive,"w") as gtfs:
            tables = {
                "stops.txt":"stop_id,stop_name,stop_lat,stop_lon\nwest,West,26.91,75.80\neast,East,26.91,75.90\n",
                "routes.txt":"route_id,route_long_name\npink,Pink Line\n",
                "trips.txt":"trip_id,service_id,route_id,shape_id\ntrain,weekday,pink,rail\n",
                "stop_times.txt":"trip_id,stop_sequence,stop_id,arrival_time,departure_time\n"
                                 "train,1,west,10:00:00,10:00:00\ntrain,2,east,10:30:00,10:30:00\n",
                "shapes.txt":"shape_id,shape_pt_sequence,shape_pt_lat,shape_pt_lon\nrail,1,26.91,75.80\nrail,2,26.91,75.90\n",
                "calendar.txt":"service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                               "weekday,1,1,1,1,1,0,0,20261207,20261231\n",
                "calendar_dates.txt":"service_id,date,exception_type\nweekday,20261214,2\n",
            }
            for name, data in tables.items():
                gtfs.writestr(name,data)
        return transit.read_feed(archive.getvalue())

    def test_timetable_respects_arrival_deadline_and_service_cancellations(self):
        feed = self.feed()
        origin,destination=(26.91,75.80),(26.91,75.90)
        now = datetime.fromisoformat("2026-12-15T09:30:00+05:30")
        result = transit.direct_journey(feed,origin,destination,now,datetime.fromisoformat("2026-12-15T10:40:00+05:30"))
        self.assertEqual(result["transit"]["board"],"West")
        self.assertEqual(result["transit"]["leave"],"2026-12-15T09:57:00+05:30")
        self.assertEqual(result["geometry"]["type"],"LineString")
        self.assertIsNone(transit.direct_journey(feed,origin,destination,now,datetime.fromisoformat("2026-12-15T10:20:00+05:30")))
        cancelled_date = datetime.fromisoformat("2026-12-14T09:30:00+05:30")
        self.assertIsNone(transit.direct_journey(feed,origin,destination,cancelled_date))

    def test_reverse_routes_allow_transfers_only_with_boarding_time(self):
        edges = [
            (1800,2100,("last","today"),0,"Junction","East",True,True),
            (900,1560,("first","today"),0,"West","Junction",True,True),
            (1300,1690,("late","today"),0,"Too late","Junction",True,True),
        ]
        departures = transit.reachable_departures(edges,{"East":120},2300)
        self.assertEqual(departures["West"],720)
        self.assertNotIn("Too late",departures)


class OpeningHoursTests(unittest.TestCase):
    def test_weekly_rules_and_overnight_intervals(self):
        self.assertTrue(opening_status("Mo-Fr 17:00-02:00",datetime(2026,12,19,1,0)))
        self.assertFalse(opening_status("Mo-Fr 17:00-02:00",datetime(2026,12,19,2,0)))
        self.assertIsNone(opening_status("Mo-Su 10:00-20:00; PH off",datetime(2026,12,19,11,0)))
        self.assertTrue(opening_status("24/7",datetime(2026,12,19,11,0)))

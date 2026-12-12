"""Exercise the ASGI application in-process, including persistence and session boundaries."""
import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from meethalf import auth, providers, storage, transit
from fastapi import HTTPException

from meethalf.app import app, redeem_socket_ticket


class Client:
    def __init__(self):
        self.cookies = {}

    def call(self, method, url, payload=None, headers=()):
        async def invoke():
            path, _, query = url.partition('?')
            body = json.dumps(payload).encode() if payload is not None else b''
            outgoing = []
            base = [(b'host', b'test'), (b'content-type',b'application/json')]
            base += [(b'cookie', ('; '.join(k+'='+v for k,v in self.cookies.items())).encode())]

            async def receive():
                return {"type":"http.request", "body":body, "more_body":False}

            async def send(message):
                outgoing.append(message)

            await app({"type":"http","method":method,"path":path,"root_path":"",
                       "query_string":query.encode(),"scheme":"http","headers":base+list(headers),
                       "http_version":"1.1","client":("127.0.0.1",1234),"server":("test",80)},receive,send)
            start=outgoing[0]
            for key,value in start["headers"]:
                if key == b'set-cookie':
                    label,content=value.decode().split(';',1)[0].split('=',1)
                    self.cookies[label]=content
            result=b''.join(item.get('body',b'') for item in outgoing)
            if any(k==b'content-type' and b'json' in v for k,v in start["headers"]):
                result=json.loads(result)
            return start["status"],result
        return asyncio.run(invoke())


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.database=patch.object(storage,"DATABASE",str(Path(self.folder.name)/"tests.sqlite3"))
        self.sqlite=patch.object(storage,"POSTGRES",False)
        self.database.start()
        self.sqlite.start()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.sqlite.stop)
        self.addCleanup(self.database.stop)
        storage.migrate()
        self.host, self.guest = Client(), Client()

    def create(self):
        code,room=self.host.call("POST","/api/v1/rooms",{"name":"Host","title":"Group coffee"})
        self.assertEqual(code,201)
        return room,"/api/v1/rooms/"+room["id"]

    def test_live_room_flow_and_privacy(self):
        room,url=self.create()
        self.assertEqual(self.guest.call("GET",url)[0],404)
        self.assertEqual(self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":"A"*43})[0],410)
        self.assertEqual(self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})[0],200)
        self.assertEqual(self.host.call("GET",url)[1]["version"],2)
        self.assertEqual(self.guest.call("POST",url+"/recommendations",{})[0],403)
        self.assertEqual(self.host.call("PATCH",url+"/participants/me",{"point":[100,75],"consent":True})[0],422)
        self.assertEqual(self.host.call("PATCH",url+"/participants/me",{"point":[26.91,75.79]})[0],422)
        self.assertEqual(self.host.call("PATCH",url+"/participants/me",{"point":[26.9124,75.7873],"consent":True})[0],200)
        self.assertEqual(self.guest.call("PATCH",url+"/participants/me",{"point":[26.9005,75.8001],"mode":"cycle","consent":True})[0],200)
        self.assertIsNone(self.host.call("GET",url)[1]["participants"][1]["point"])
        self.assertIsNone(self.guest.call("GET",url)[1]["participants"][0]["point"])
        self.assertEqual(self.host.call("POST",url+"/venues",{"name":"Coffee","point":[26.91,75.795]})[0],200)
        status,result=self.host.call("POST",url+"/recommendations",{"preset":"balanced"})
        self.assertEqual(status,200)
        candidate=result["results"]["candidates"][0]["id"]
        self.assertEqual(self.guest.call("GET",url+"/journey/"+candidate)[1]["source"],"Straight-line estimate")
        self.assertEqual(Client().call("GET",url+"/journey/"+candidate)[0],404)
        self.assertEqual(self.guest.call("POST",url+"/votes",{"candidate":"missing"})[0],422)
        self.assertEqual(self.guest.call("POST",url+"/votes",{"candidate":candidate})[0],200)
        self.assertEqual(self.guest.call("POST",url+"/votes",{"candidate":candidate})[0],200)
        self.assertEqual(len(self.host.call("GET",url)[1]["votes"]),1)
        when=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        self.assertEqual(self.guest.call("POST",url+"/finalize",{"when":when})[0],403)
        code,result=self.host.call("POST",url+"/finalize",{"when":when,"duration":45,"occurrences":3})
        self.assertEqual(code,200)
        self.assertNotIn("departures",result["final"])
        self.assertTrue(result["final"]["departure"])
        self.assertEqual(result["expires"], int(datetime.fromisoformat(when).timestamp()) + 44*86400)
        self.assertFalse(any(p["hasOrigin"] for p in result["participants"]))
        code, calendar=self.guest.call("GET",url+"/calendar")
        self.assertEqual(code,200)
        self.assertIn(b'BEGIN:VEVENT',calendar)
        self.assertIn(b'RRULE:FREQ=WEEKLY;COUNT=3',calendar)
        subscription="/api/v1/calendar/subscription"
        feed_path=urlsplit(self.host.call("POST",subscription,{})[1]["url"]).path
        self.assertTrue(self.host.call("GET",subscription)[1]["active"])
        self.assertFalse(self.guest.call("GET",subscription)[1]["active"])
        status,feed=Client().call("GET",feed_path)
        self.assertEqual(status,200)
        self.assertIn(b"SUMMARY:Group coffee",feed)
        self.assertNotIn(b"26.9124",feed)
        self.assertNotIn(room["invite"].encode(),feed)
        listed = self.guest.call("GET","/api/v1/rooms")[1][0]["final"]
        self.assertNotIn("departures",listed)
        self.assertNotIn("trips",listed)
        self.assertEqual(listed["departure"], self.guest.call("GET",url+"/itinerary")[1]["departure"])
        with patch.object(providers,"WEATHER_URL","https://example.org"), patch.object(
                providers,"venue_forecast",return_value={"temperatureC":20}) as weather:
            self.assertEqual(self.guest.call("GET",url+"/forecast")[1]["forecast"], {"temperatureC":20})
            weather.assert_called_once()
        self.assertEqual(self.host.call("POST",url+"/close",{})[0],200)
        self.assertIn(b'STATUS:CANCELLED', self.guest.call("GET",url+"/calendar")[1])
        self.assertIn(b'STATUS:CANCELLED', Client().call("GET",feed_path)[1])
        next_feed=urlsplit(self.host.call("POST",subscription,{})[1]["url"]).path
        self.assertEqual(Client().call("GET",feed_path)[0],404)
        self.assertEqual(Client().call("GET",next_feed)[0],200)
        self.host.call("DELETE",subscription,{})
        self.assertEqual(Client().call("GET",next_feed)[0],404)
        self.assertIsNone(self.guest.call("GET",url+"/itinerary")[1]["departure"])
        self.assertNotIn(b'26.9005',calendar)
        self.assertNotIn(room["invite"].encode(),calendar)
        self.assertEqual(self.guest.call("POST","/api/v1/auth/logout",{})[0],200)
        self.assertEqual(self.guest.call("GET",url)[0],404)

    def test_guest_can_keep_multiple_meetings_in_one_browser(self):
        first, first_url = self.create()
        second, second_url = self.create()
        self.assertEqual(first["self"], second["self"])
        self.assertEqual({room["id"] for room in self.host.call("GET","/api/v1/rooms")[1]}, {first["id"], second["id"]})
        for room, url in ((first, first_url), (second, second_url)):
            self.assertEqual(self.guest.call("GET",url)[0],404)
            self.assertEqual(self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})[0],200)
        self.assertEqual(self.guest.call("GET",first_url)[0],200)
        self.assertEqual(self.guest.call("GET",second_url)[0],200)

    def test_room_suggests_only_the_overlap_and_keeps_individual_windows_private(self):
        room,url = self.create()
        endpoint = url + "/availability/me"
        self.assertEqual(self.guest.call("PATCH",endpoint,{})[0],404)
        self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})
        tomorrow=datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1)
        times=[(tomorrow+timedelta(hours=i)).isoformat() for i in range(4)]
        self.assertEqual(self.host.call("PATCH",endpoint,{"start":times[2],"end":times[1]})[0],422)
        self.assertEqual(self.host.call("PATCH",endpoint,{"start":times[0],"end":times[2]})[0],200)
        status,result=self.guest.call("PATCH",endpoint,{"start":times[1],"end":times[3]})
        self.assertEqual(status,200)
        self.assertEqual(result["availability"], {"self":[times[1],times[3]],"windows":[[times[1],times[3]]],
                                                   "responses":2,"common":[[times[1],times[2]]]})
        self.assertNotIn("availability",result["participants"][0])
        self.assertEqual(self.guest.call("PATCH",endpoint,{})[1]["availability"]["common"],[])
        times.extend((tomorrow+timedelta(hours=i)).isoformat() for i in range(4, 8))
        self.host.call("PATCH",endpoint,{"windows":[[times[5],times[7]],[times[0],times[2]]]})
        status,result = self.guest.call("PATCH",endpoint,{"windows":[
            [times[1],times[2]],[times[2],times[3]],[times[4],times[6]]]})
        self.assertEqual(status,200)
        self.assertEqual(result["availability"]["windows"], [[times[1],times[3]],[times[4],times[6]]])
        self.assertEqual(result["availability"]["common"], [[times[1],times[2]],[times[5],times[6]]])

    def test_host_can_rename_and_remove_members(self):
        room,url = self.create()
        _, joined = self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})
        self.assertEqual(self.guest.call("PATCH",url,{"title":"Brunch"})[0],403)
        self.assertEqual(self.host.call("PATCH",url,{"title":"Brunch"})[1]["title"],"Brunch")
        self.assertEqual(self.host.call("DELETE",url+"/participants/"+joined["self"],{})[0],200)
        self.assertEqual(self.guest.call("GET",url)[0],404)
        self.assertEqual(self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})[0],403)

    def test_profile_places_presence_and_reopening_a_room(self):
        room,url = self.create()
        prefs = "/api/v1/preferences"
        self.assertEqual(self.guest.call("GET",prefs)[0],401)
        self.assertEqual(self.host.call("PATCH",prefs,{"name":"Tara","mode":"walk","locale":"hi"})[0],200)
        added = self.host.call("POST",prefs+"/places",{"label":"Office","point":[26,75],"mode":"walk"})[1]
        self.assertEqual(added["places"][0]["label"],"Office")
        _, joined = self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})
        self.assertEqual(self.guest.call("GET",prefs)[1]["places"],[])
        self.assertEqual(self.host.call("POST",url+"/presence",{})[1]["online"],[room["self"]])
        self.assertEqual(set(self.guest.call("POST",url+"/presence",{})[1]["online"]),{room["self"],joined["self"]})
        self.assertEqual(self.host.call("GET",url)[1]["version"],joined["version"])
        self.host.call("POST",url+"/close",{})
        self.assertEqual(self.guest.call("POST",url+"/reopen",{})[0],403)
        reopened = self.host.call("POST",url+"/reopen",{})[1]
        self.assertFalse(reopened["closed"])
        self.assertNotEqual(reopened["invite"],room["invite"])
        self.assertFalse(any(member["ready"] for member in reopened["participants"]))
        self.assertEqual(self.host.call("DELETE",prefs+"/places/"+added["places"][0]["id"],{})[1]["places"],[])

    def test_transport_budget_is_private_and_filters_over_budget_venues(self):
        room,url = self.create()
        self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})
        self.host.call("PATCH",url+"/participants/me",{"point":[26,75],"consent":True,
                                                      "cost_per_km":10,"budget":2})
        self.guest.call("PATCH",url+"/participants/me",{"point":[26.1,75.1],"consent":True})
        self.assertIsNone(self.guest.call("GET",url)[1]["participants"][0]["budget"])
        self.host.call("POST",url+"/venues",{"name":"Coffee","point":[26.05,75.05]})
        with patch.object(providers,"ORS_KEY",""), patch.object(providers,"VALHALLA",""), patch.object(providers,"OVERPASS",""):
            code,result = self.host.call("POST",url+"/recommendations",{})
        self.assertEqual(code,200)
        self.assertEqual(result["results"]["preset"],"balanced")
        self.assertEqual(result["results"]["candidates"],[])
        self.assertIn("budget",next(iter(result["results"]["rejected"].values())))

    def test_mixed_metro_group_can_reschedule_and_repeat_without_copying_origins(self):
        room,url = self.create()
        self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})
        self.host.call("PATCH",url+"/participants/me",{"point":[26.91,75.76],"mode":"metro","consent":True})
        self.guest.call("PATCH",url+"/participants/me",{"point":[26.91,75.81],"mode":"walk","consent":True})
        self.host.call("POST",url+"/venues",{"name":"Coffee","point":[26.91,75.80],"indoor_seating":True,
                                           "free_entry":True,"hours":"24/7"})
        self.assertEqual(self.host.call("POST",url+"/recommendations",{})[0],422)
        now=datetime.now(timezone.utc).replace(microsecond=0)
        when=(now+timedelta(days=1)).isoformat()
        with patch.object(providers,"ORS_KEY",""),patch.object(providers,"VALHALLA",""),patch.object(
                providers,"OVERPASS",""),patch.object(transit,"matrix",return_value={0:[35]}):
            code, result=self.host.call("POST",url+"/recommendations",{
                "scheduled_at":when,"indoor_only":True,"free_entry":True,"open_only":True})
        self.assertEqual(code,200)
        self.assertEqual(result["results"]["candidates"][0]["trips"][0],35)
        self.assertTrue(result["results"]["candidates"][0]["openAtMeeting"])
        new_when=(now+timedelta(days=2)).isoformat()
        self.assertEqual(self.host.call("POST",url+"/finalize",{"when":new_when})[0],409)
        self.assertEqual(self.host.call("POST",url+"/finalize",{"when":when})[0],200)
        self.assertEqual(self.guest.call("PATCH",url+"/schedule",{"when":new_when})[0],403)
        amended=self.host.call("PATCH",url+"/schedule",{"when":new_when})[1]["final"]
        self.assertEqual(amended["when"],new_when)
        self.assertIsNone(amended["departure"])
        self.assertIn(b'SEQUENCE:1',self.guest.call("GET",url+"/calendar")[1])
        status,new_room=self.host.call("POST",url+"/repeat",{})
        self.assertEqual(status,201)
        self.assertNotEqual(new_room["id"],room["id"])
        self.assertNotEqual(new_room["invite"],room["invite"])
        self.assertEqual(len(new_room["participants"]),2)
        self.assertFalse(any(p["hasOrigin"] or p["ready"] for p in new_room["participants"]))
        self.assertIsNone(new_room["final"])
        self.assertTrue(new_room["template"]["indoorOnly"])
        self.assertEqual(self.guest.call("GET","/api/v1/rooms/"+new_room["id"])[0],200)

    def test_otp_attempts_replay_and_guest_upgrade(self):
        room,url=self.create()
        _,second_url=self.create()
        first={"email":"host@example.org"}
        with patch.object(auth,"mailbox") as send, patch.object(auth.secrets,"randbelow",return_value=543210):
            self.assertEqual(self.host.call("POST","/api/v1/auth/otp",first)[0],202)
            send.assert_called_once_with(first["email"],"543210")
            self.assertEqual(self.host.call("POST","/api/v1/auth/otp",first)[0],429)
            self.assertEqual(self.host.call("POST","/api/v1/auth/verify",first|{"code":"000000"})[0],400)
            self.assertEqual(self.host.call("POST","/api/v1/auth/verify",first|{"code":"543210"})[0],200)
            self.assertTrue(self.host.call("GET",url)[1]["isHost"])
            self.assertTrue(self.host.call("GET",second_url)[1]["isHost"])
            self.assertEqual(self.guest.call("POST","/api/v1/auth/verify",first|{"code":"543210"})[0],400)
            second={"email":"second@example.org"}
            self.assertEqual(self.guest.call("POST","/api/v1/auth/otp",second)[0],202)
            for _ in range(5):
                self.assertEqual(self.guest.call("POST","/api/v1/auth/verify",second|{"code":"999999"})[0],400)
            self.assertEqual(self.guest.call("POST","/api/v1/auth/verify",second|{"code":"543210"})[0],400)

    def test_origin_invite_rotation_and_expiration(self):
        room,url=self.create()
        code,_=self.host.call("POST",url+"/invite",{},[(b'origin',b'https://example.org')])
        self.assertEqual(code,403)
        code,new=self.host.call("POST",url+"/invite",{})
        self.assertEqual(code,200)
        self.assertNotEqual(room["invite"],new["invite"])
        self.assertEqual(self.guest.call("POST","/api/v1/rooms/join",{"name":"Guest","token":room["invite"]})[0],410)
        with storage.connect(write=True) as conn:
            saved=storage.get_room(conn,room["id"])
            saved["expires"]=auth.now()-1
            storage.write_room(conn,saved)
        self.assertEqual(self.host.call("GET",url)[0],410)

    def test_split_socket_ticket_requires_membership_and_expires(self):
        room,url=self.create()
        self.assertEqual(self.guest.call("POST",url+"/socket-ticket",{})[0],404)
        _, result=self.host.call("POST",url+"/socket-ticket",{})
        ticket=result["ticket"]
        with self.assertRaises(HTTPException):
            redeem_socket_ticket("another-room",ticket)
        session=redeem_socket_ticket(room["id"],ticket)
        self.assertEqual(session,auth.digest(self.host.cookies[auth.COOKIE]))
        with self.assertRaises(HTTPException):
            redeem_socket_ticket(room["id"],ticket)
        _, next_ticket=self.host.call("POST",url+"/socket-ticket",{})
        self.host.call("POST","/api/v1/auth/logout",{})
        with self.assertRaises(HTTPException):
            redeem_socket_ticket(room["id"],next_ticket["ticket"])

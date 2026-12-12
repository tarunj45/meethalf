"""Direct scheduled metro journeys from openly published GTFS data."""
import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import ceil
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from .algorithms import haversine

FEEDS = (
    ("Jaipur", (26.91,75.80), 25, "rajasthan/jaipur/metro.zip"),
    ("Delhi NCR", (28.62,77.22), 85, "delhi/metro-india-metro.zip"),
    ("Bengaluru", (12.98,77.59), 45, "karnataka/bengaluru/metro.zip"),
)
GTFS_BASE = "https://raw.githubusercontent.com/reclaimchennai/India_GTFS/main/"
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MAX_WALK_KM = 1.8
MAX_ARCHIVE = 4_000_000
MAX_TABLE = 25_000_000


class TransitUnavailable(Exception):
    pass


def seconds(value):
    hours, minutes, remainder = map(int, value.split(":"))
    return hours*3600 + minutes*60 + remainder


def read_feed(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        def rows(name):
            if name not in archive.namelist():
                return []
            if archive.getinfo(name).file_size > MAX_TABLE:
                raise ValueError("GTFS table too large")
            return csv.DictReader(io.StringIO(archive.read(name).decode("utf-8-sig")))

        stops = {s["stop_id"]: (s["stop_name"], (float(s["stop_lat"]), float(s["stop_lon"])))
                 for s in rows("stops.txt") if s.get("stop_lat") and s.get("stop_lon")}
        routes = {r["route_id"]: r.get("route_long_name") or r.get("route_short_name") or "Metro"
                  for r in rows("routes.txt")}
        trips = {r["trip_id"]: (r["service_id"], routes.get(r["route_id"], "Metro"), r.get("shape_id"))
                 for r in rows("trips.txt")}
        calls, shapes = defaultdict(list), defaultdict(list)
        for r in rows("stop_times.txt"):
            if r["stop_id"] in stops and r.get("arrival_time") and r.get("departure_time"):
                calls[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"], seconds(r["arrival_time"]),
                                            seconds(r["departure_time"]), r.get("pickup_type") != "1",
                                            r.get("drop_off_type") != "1"))
        for r in rows("shapes.txt"):
            shapes[r["shape_id"]].append((int(r["shape_pt_sequence"]),
                                         (float(r["shape_pt_lat"]),float(r["shape_pt_lon"]))))
        services = {r["service_id"]: r for r in rows("calendar.txt")}
        exceptions = {(r["service_id"],r["date"]): r["exception_type"]=="1" for r in rows("calendar_dates.txt")}
        return stops, trips, {key: sorted(value) for key,value in calls.items()}, shapes, services, exceptions


def load_feed(path):
    request = Request(GTFS_BASE+path, headers={"User-Agent":"MeetHalf/1.0 (https://meethalf-woad.vercel.app)"})
    try:
        with urlopen(request,timeout=6) as response:
            raw = response.read(MAX_ARCHIVE+1)
        if len(raw) > MAX_ARCHIVE:
            raise ValueError("GTFS archive too large")
        return read_feed(raw)
    except (URLError,TimeoutError,BadZipFile,ValueError,KeyError) as exc:
        raise TransitUnavailable("The metro timetable is temporarily unavailable.") from exc


def direct_journey(feed, origin, venue, now, arrival_by=None):
    stops,trips,calls,shapes,services,exceptions = feed
    now = now.astimezone(INDIA_TIME)
    goal = (arrival_by or now).astimezone(INDIA_TIME)
    nearby = []
    for point in (origin,venue):
        distances = {ident:haversine(point,stop[1])*1.2 for ident,stop in stops.items()}
        nearby.append({ident: (km,ceil(km*60/4.6)) for ident,km in distances.items() if km<=MAX_WALK_KM})
    starts,ends = nearby
    if not starts or not ends:
        return None
    best = None
    for day in (-1,0,1):
        midnight = (goal+timedelta(days=day)).replace(hour=0,minute=0,second=0,microsecond=0)
        date = midnight.strftime("%Y%m%d")
        active = {ident for ident,r in services.items() if r["start_date"]<=date<=r["end_date"]
                  and r[WEEKDAYS[midnight.weekday()]] == "1"}
        for (ident,day_key), add in exceptions.items():
            if day_key==date:
                active.add(ident) if add else active.discard(ident)
        for ident,(service,line,shape) in trips.items():
            if service not in active:
                continue
            trip = calls.get(ident,())
            for index,(_,board,_,departure,pickup,_) in enumerate(trip):
                if not pickup or board not in starts:
                    continue
                km_in, walk_in = starts[board]
                leave = midnight+timedelta(seconds=departure,minutes=-walk_in-3)
                if leave<now:
                    continue
                for end,(_,exit_stop,arrival,_,_,dropoff) in enumerate(trip[index+1:],index+1):
                    if not dropoff or exit_stop not in ends or arrival<departure:
                        continue
                    km_out, walk_out = ends[exit_stop]
                    reach = midnight+timedelta(seconds=arrival,minutes=walk_out)
                    if arrival_by and (reach>goal or reach<goal-timedelta(hours=2)):
                        continue
                    if not arrival_by and reach>now+timedelta(hours=4):
                        continue
                    key = (-leave.timestamp(),reach.timestamp()) if arrival_by else (reach.timestamp(),-leave.timestamp())
                    if best is None or key<best[0]:
                        best = key,(trip[index:end+1],line,shape,midnight,leave,reach,
                                    km_in+km_out,walk_in,walk_out)
    if best is None:
        return None
    trip,line,shape,midnight,leave,reach,walk_km,walk_in,walk_out = best[1]
    first,last = trip[0],trip[-1]
    board,exit_stop = stops[first[1]],stops[last[1]]
    path = [point for _,point in sorted(shapes.get(shape,()))]
    coordinates = rail_coordinates(path, board, exit_stop)
    return {"geometry":{"type":"LineString","coordinates":coordinates} if coordinates else None,
            "minutes":(reach-(leave if arrival_by else now)).total_seconds()/60,
            "kilometers":None, "source":"Published metro timetable",
            "transit":{"line":line,"board":board[0],"alight":exit_stop[0],
                       "departure":(midnight+timedelta(seconds=first[3])).isoformat(),
                       "arrival":(midnight+timedelta(seconds=last[2])).isoformat(),
                       "leave":leave.isoformat(),"reach":reach.isoformat(),
                       "walkMinutes":[walk_in,walk_out],"walkKilometers":round(walk_km,2)}}


def rail_coordinates(path, board, exit_stop):
    if path:
        a,b = (min(range(len(path)),key=lambda index:haversine(stop[1],path[index])) for stop in (board,exit_stop))
        if a<b:
            return [[lon,lat] for lat,lon in path[a:b+1]]
    return []


def journey(origin, venue, arrival_by, cache):
    for city,center,radius,path in FEEDS:
        if max(haversine(origin,center),haversine(venue,center))<=radius:
            feed = cache(("gtfs",path),21600,lambda:load_feed(path))
            now = datetime.now(timezone.utc)
            result = direct_journey(feed,origin,venue,now,arrival_by)
            if arrival_by:
                transfer = transfer_journey(feed,origin,venue,now,arrival_by)
                if transfer and (not result or transfer["transit"]["leave"]>result["transit"]["leave"]):
                    result = transfer
            elif not result:
                for hours in (1,2,4):
                    result = transfer_journey(feed,origin,venue,now,now+timedelta(hours=hours))
                    if result:
                        result["minutes"] = (datetime.fromisoformat(result["transit"]["reach"])-now).total_seconds()/60
                        break
            if result:
                return result | {"network":city}
            raise TransitUnavailable("No scheduled metro service fits these locations and times.")
    raise TransitUnavailable("MeetHalf has metro timetables for Jaipur, Delhi NCR, and Bengaluru.")


def timetable_connections(feed, deadline):
    _,trips,calls,_,services,exceptions = feed
    connections = []
    for delta in (-1,0):
        midnight = (deadline.astimezone(INDIA_TIME)+timedelta(days=delta)).replace(
            hour=0,minute=0,second=0,microsecond=0)
        date = midnight.strftime("%Y%m%d")
        day = WEEKDAYS[midnight.weekday()]
        active = {key for key,value in services.items()
                  if value["start_date"]<=date<=value["end_date"] and value[day]=="1"}
        for (key, exception_date), added in exceptions.items():
            if exception_date == date:
                active.add(key) if added else active.discard(key)
        start = midnight.timestamp()
        for ident, (service, _, _) in trips.items():
            if service not in active:
                continue
            trip = calls.get(ident,())
            for index,(board,exit_stop) in enumerate(zip(trip,trip[1:])):
                depart,arrive = start+board[3],start+exit_stop[2]
                if deadline.timestamp()-7200 <= depart <= arrive <= deadline.timestamp():
                    connections.append((depart,arrive,(ident,date),index,board[1],exit_stop[1],board[4],exit_stop[5]))
    return sorted(connections,reverse=True)


def walk_access(stops, point):
    result = {}
    for ident, (_,position) in stops.items():
        distance = haversine(position,point)*1.2
        if distance<=MAX_WALK_KM:
            result[ident] = ceil(distance*60/4.6)*60
    return result


def reachable_departures(connections, access, deadline, paths=False):
    # Reverse sweep. Staying on a train needs no interchange buffer.
    # A change at the same GTFS stop requires three minutes before boarding.
    latest = {ident:deadline-walk for ident,walk in access.items()}
    reachable_trains, boarded = {}, {}
    tails = {}
    for edge in connections:
        depart,arrive,trip,index,board,exit_stop,pickup,dropoff = edge
        following = reachable_trains.get(trip)
        continuing = following is not None and following[0]==index+1
        if continuing or (dropoff and arrive<=latest.get(exit_stop,-1)):
            tail = (edge,following[1] if continuing else tails.get(exit_stop)) if paths else None
            reachable_trains[trip] = (index,tail)
            if pickup:
                ready=depart-180
                if ready>latest.get(board,-1):
                    latest[board]=ready
                    if paths:
                        tails[board]=tail
                if ready>boarded.get(board,(-1,None))[0]:
                    boarded[board]=(ready,tail)
    if not paths:
        return {ident:ready for ident,(ready,_) in boarded.items()}
    return boarded


def transfer_journey(feed, origin, venue, now, arrive_by):
    stops,trips,_,shapes,_,_ = feed
    start_access,end_access = walk_access(stops,origin),walk_access(stops,venue)
    if not start_access or not end_access:
        return None
    boarded = reachable_departures(timetable_connections(feed,arrive_by),end_access,arrive_by.timestamp(),paths=True)
    origins = [(boarded[key][0]-walk,key,boarded[key][1]) for key,walk in start_access.items() if key in boarded]
    if not origins:
        return None
    leave,first_stop,tail = max(origins,key=lambda item:item[0])
    if leave<now.timestamp():
        return None
    legs = []
    coordinates = []
    all_shapes = True
    def timestamp(value):
        return datetime.fromtimestamp(value,INDIA_TIME).isoformat()
    while tail:
        first,tail = tail
        last=first
        while tail and tail[0][2]==first[2]:
            last,tail=tail
        _,line,shape = trips[first[2][0]]
        board,exit_stop=stops[first[4]],stops[last[5]]
        path = [point for _,point in sorted(shapes.get(shape,()))]
        portion = rail_coordinates(path,board,exit_stop)
        all_shapes = all_shapes and bool(portion)
        coordinates.extend(portion)
        legs.append({"line":line,"board":board[0],"alight":exit_stop[0],
                     "departure":timestamp(first[0]),"arrival":timestamp(last[1])})
    if len(legs)<2:
        return None
    reach = last[1]+end_access[last[5]]
    return {"geometry":{"type":"LineString","coordinates":coordinates} if all_shapes else None,
            "minutes":(reach-leave)/60,"kilometers":None,"source":"Published metro timetable",
            "transit":{"legs":legs,"line":legs[0]["line"],"board":legs[0]["board"],"alight":legs[-1]["alight"],
                       "departure":legs[0]["departure"],"arrival":legs[-1]["arrival"],
                       "leave":timestamp(leave),"reach":timestamp(reach),
                       "walkMinutes":[start_access[first_stop]//60,end_access[last[5]]//60]}}


def matrix(people, venues, arrive_by, cache, now=None):
    now = (now or datetime.now(timezone.utc)).timestamp()
    deadline = arrive_by.timestamp()
    rows = {index:[None]*len(venues) for index,p in enumerate(people) if p["mode"]=="metro"}
    for _,center,radius,path in FEEDS:
        group = {index:people[index]["point"] for index in rows if haversine(people[index]["point"],center)<=radius}
        targets = {index:v["point"] for index,v in enumerate(venues) if haversine(v["point"],center)<=radius}
        if not group or not targets:
            continue
        feed = cache(("gtfs",path),21600,lambda:load_feed(path))
        connections = timetable_connections(feed,arrive_by)
        starts = {index:walk_access(feed[0],point) for index,point in group.items()}
        for column, point in targets.items():
            times = reachable_departures(connections,walk_access(feed[0],point),deadline)
            for row, access in starts.items():
                leave = max((times[ident]-walk for ident,walk in access.items() if ident in times),default=-1)
                if leave>=now:
                    rows[row][column] = (deadline-leave)/60
    return rows

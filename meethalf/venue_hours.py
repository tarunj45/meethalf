"""Conservative matching for the common weekly subset of OpenStreetMap hours."""
import re

DAYS = ("Mo","Tu","We","Th","Fr","Sa","Su")
DAY = "(?:Mo|Tu|We|Th|Fr|Sa|Su)"
DAY_LIST = rf"{DAY}(?:-{DAY})?(?:,{DAY}(?:-{DAY})?)*"
RULE = re.compile(rf"(?:(?P<days>{DAY_LIST})\s+)?(?P<times>off|closed|\d{{2}}:\d{{2}}-\d{{2}}:\d{{2}}(?:,\d{{2}}:\d{{2}}-\d{{2}}:\d{{2}})*)")


def minute(value):
    hour,minutes = map(int,value.split(":"))
    if minutes>59 or hour>24 or (hour==24 and minutes):
        raise ValueError("Invalid opening hour")
    return hour*60+minutes


def opening_status(value, local_time):
    if not value:
        return None
    if value.strip()=="24/7":
        return True
    schedule = {}
    try:
        for fragment in value.split(";"):
            normalized = re.sub(r"\s*([,-])\s*",r"\1",fragment.strip())
            rule = RULE.fullmatch(normalized)
            if not rule:
                return None
            days = set(range(7))
            if rule["days"]:
                days.clear()
                for part in rule["days"].split(","):
                    first,_,last = part.partition("-")
                    start,end = DAYS.index(first),DAYS.index(last or first)
                    days.update((start+i)%7 for i in range((end-start)%7+1))
            hours=[]
            if rule["times"] not in ("off","closed"):
                for slot in rule["times"].split(","):
                    start,end = map(minute,slot.split("-"))
                    if start==end or start==1440:
                        return None
                    hours.append((start,end if end>start else end+1440))
            for day in days:
                schedule[day]=hours
    except ValueError:
        return None
    today = local_time.weekday()
    clock = local_time.hour*60+local_time.minute
    current = any(start<=clock<end for start,end in schedule.get(today,()))
    if current or today in schedule and not schedule[today]:
        return current
    return any(start<=clock+1440<end for start,end in schedule.get((today-1)%7,()))

"""Generate an editable Postman collection from the actual FastAPI route contract."""
import json
from pathlib import Path

from meethalf.app import app

ROOT = Path(__file__).resolve().parents[1] / "docs"
EXAMPLES = {
    "demo_run": {"scenario":"jaipur","preset":"balanced"},
    "send_otp":{"email":"developer@example.test"},
    "verify_otp":{"email":"developer@example.test","code":"{{otp}}"},
    "create_room": {"name":"Host Tara","title":"Coffee"},
    "join_room":{"token":"{{invite}}","name":"Guest Dev"},
    "set_origin":{"point":[26.9124,75.7873],"mode":"cycle","consent":True},
    "add_venue":{"name":"Coffee spot","point":[26.915,75.79]},
    "recommendations":{"preset":"balanced"},
    "vote":{"candidate":"{{candidate}}"},
    "finalize":{"when":"{{meetingTime}}"},
    "qr_code":{"token":"{{invite}}"},
}
CAPTURE = {
    "create_room":["const room = pm.response.json();", "pm.environment.set('roomId', room.id);",
                   "pm.environment.set('invite', room.invite);"],
    "new_invite":["pm.environment.set('invite', pm.response.json().invite);"],
    "recommendations":["const top = pm.response.json().results?.candidates?.[0];",
                       "if (top) pm.environment.set('candidate', top.id);"],
}
ENV = {"baseUrl":"http://127.0.0.1:8000","roomId":"","invite":"","candidate":"",
       "otp":"","meetingTime":"","query":"Hawa Mahal, Jaipur"}


def save(filename, value):
    (ROOT / filename).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\n")


def generate():
    groups = {}
    for path, methods in app.openapi()["paths"].items():
        for method, operation in methods.items():
            func = operation["summary"].lower().replace(" ", "_")
            url = "{{baseUrl}}" + path.replace("{room_id}", "{{roomId}}")
            if func == "geocoding":
                url += "?query={{query}}"
            request = {"method":method.upper(),"url":url,"description":
                       "Use the app's session cookie for protected routes. See API_CONTRACTS.md."}
            if method in ("post","patch","put","delete"):
                request["header"]=[{"key":"Content-Type","value":"application/json"}]
                request["body"]={"mode":"raw","raw":json.dumps(EXAMPLES.get(func,{}),indent=2)}
            entry={"name":operation["summary"],"request":request}
            if func in CAPTURE:
                entry["event"]=[{"listen":"test","script":{"type":"text/javascript","exec":CAPTURE[func]}}]
            group=path.split("/")[3] if path.startswith("/api/v1/") else "health"
            groups.setdefault(group,[]).append(entry)
    save("MeetHalf.postman_collection.json", {
        "info":{"name":"MeetHalf local API","schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "item":[{"name":name.title(),"item":entries} for name,entries in groups.items()],
    })
    save("MeetHalf.postman_environment.json", {"name":"MeetHalf local","values":[
        {"key":key,"value":value,"enabled":True,"type":"secret" if key in ("otp","invite") else "default"}
        for key,value in ENV.items()]})


if __name__ == "__main__":
    generate()

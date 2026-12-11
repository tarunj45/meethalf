"""Verify one complete auth flow against a running loopback MeetHalf and Mailpit."""
import json
import re
import time
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
from uuid import uuid4

SITE = "http://127.0.0.1:8000"
MAILPIT = "http://127.0.0.1:8025"
client = build_opener(HTTPCookieProcessor(CookieJar()))


def post(path, data):
    request = Request(SITE + "/api/v1/auth" + path, json.dumps(data).encode(),
                      {"Content-Type":"application/json", "Origin":SITE})
    with client.open(request, timeout=8) as response:
        return json.load(response)


if __name__ == "__main__":
    email = f"verify-{uuid4().hex[:10]}@example.test"
    post("/otp", {"email":email})
    message = None
    for _ in range(20):
        with urlopen(MAILPIT + "/api/v1/messages", timeout=5) as response:
            messages = json.load(response)["messages"]
        item = next((item for item in messages if any(address["Address"] == email
                     for address in item["To"])), None)
        if item:
            with urlopen(MAILPIT + "/api/v1/message/" + item["ID"], timeout=5) as response:
                message = json.load(response)
            break
        time.sleep(.25)
    assert message, "Mailpit did not receive the OTP email"
    code = re.search(r"\b\d{6}\b", message["Text"]).group()
    assert post("/verify", {"email":email,"code":code})["signedIn"]
    with client.open(SITE + "/api/v1/auth/me", timeout=5) as response:
        assert json.load(response)["signedIn"]
    assert post("/delete-account", {})["deleted"]
    print("Mailpit received the code, MeetHalf verified it, and the test account was deleted.")

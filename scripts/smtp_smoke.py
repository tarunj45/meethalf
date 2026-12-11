"""Exercise real local SMTP without sending to any external recipient."""
import os
import socket
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

from aiosmtpd.controller import Controller

from meethalf.auth import mailbox


class Inbox:
    received = None

    async def handle_DATA(self, server, session, envelope):
        self.received = BytesParser(policy=policy.default).parsebytes(envelope.original_content)
        return "250 Accepted by the local test inbox"


if __name__ == "__main__":
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    inbox = Inbox()
    server = Controller(inbox, hostname="127.0.0.1", port=port)
    server.start()
    try:
        with patch.dict(os.environ, {"SMTP_HOST":"127.0.0.1", "SMTP_PORT":str(port), "SMTP_TLS":"0",
                                     "SMTP_USER":"", "SMTP_FROM_EMAIL":"hello@meethalf.local"}):
            mailbox("recipient@example.test", "143592")
        assert inbox.received["To"] == "recipient@example.test"
        assert "143592" in inbox.received.get_body(("plain",)).get_content()
        assert "143592" in inbox.received.get_body(("html",)).get_content()
        print("Local SMTP captured a complete multipart OTP message.")
    finally:
        server.stop()

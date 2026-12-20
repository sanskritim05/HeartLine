"""Nurse SMS alerts via Twilio.

Message: "HeartLine: Call {first name} ({phone}) today. Reasons: ... Dashboard: {link}"
At most one alert per patient per local calendar day (also enforced by a
unique constraint in the database). Study participants never trigger alerts.
When SMS is disabled (SEND_SMS=false, DEMO_MODE, or missing credentials) the
alert is logged and stored with delivery='simulated'.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from .config import Settings

log = logging.getLogger(__name__)

MAX_SMS_CHARS = 320  # two segments; trial accounts also prepend a short notice


@dataclass
class SmsResult:
    delivery: str          # sent | simulated | failed
    sid: str | None = None
    error: str | None = None


SmsSender = Callable[[str, str], SmsResult]


def first_name(name: str) -> str:
    return (name or "patient").strip().split()[0]


def compose_message(patient: dict, reasons: list[str], dashboard_url: str) -> str:
    """Build the nurse SMS, trimming reasons to fit MAX_SMS_CHARS."""
    phone = patient.get("phone_number") or "no phone on file"
    head = f"HeartLine: Call {first_name(patient['name'])} ({phone}) today."
    tail = f" Dashboard: {dashboard_url}"
    reason_txt = ""
    kept: list[str] = []
    for r in reasons:
        candidate = "; ".join(kept + [r])
        if len(head) + len(" Reasons: ") + len(candidate) + len(tail) > MAX_SMS_CHARS:
            break
        kept.append(r)
    if kept:
        more = len(reasons) - len(kept)
        reason_txt = " Reasons: " + "; ".join(kept) + (f" (+{more} more)" if more else "") + "."
    return head + reason_txt + tail


def twilio_sender(settings: Settings) -> SmsSender:
    """Return a function that sends SMS with Twilio, or simulates if not configured."""
    enabled = (settings.send_sms and not settings.demo_mode and settings.twilio_account_sid
               and settings.twilio_auth_token and settings.twilio_phone_number)
    if not enabled:
        def simulated(to: str, body: str) -> SmsResult:
            log.info("[SMS simulated] to=%s body=%s", to, body)
            return SmsResult("simulated")
        return simulated

    from twilio.rest import Client

    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

    def send(to: str, body: str) -> SmsResult:
        try:
            msg = client.messages.create(to=to, from_=settings.twilio_phone_number, body=body)
            log.info("SMS sent to %s sid=%s", to, msg.sid)
            return SmsResult("sent", sid=msg.sid)
        except Exception as exc:  # noqa: BLE001 - log and record any Twilio failure
            log.exception("SMS to %s failed", to)
            return SmsResult("failed", error=str(exc)[:500])

    return send

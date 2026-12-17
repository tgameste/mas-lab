#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Sample events and Gong flows, and the simulated actions on them.

Nothing here reaches a ticketing system or Gong: holds and enrolments are made up and
say so (``simulated: true``), and offers are drafts for a person to send.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

MAX_SEATS = 4
HOLD_MINUTES = 30
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

EVENTS: list[dict[str, Any]] = [
    {
        "id": "nfl-tnf-min-chi-2026-12-17",
        "name": "Thursday Night Football: Minnesota Vikings vs Chicago Bears",
        "category": "NFL",
        "starts_at": "2026-12-17T19:15:00-06:00",
        "venue": "U.S. Bank Stadium",
        "city": "Minneapolis",
        "state": "MN",
        "package": "Cisco hospitality suite, food and parking included",
        "seats_available": 12,
        "face_value_usd": 650,
    },
    {
        "id": "nba-min-den-2026-12-19",
        "name": "Minnesota Timberwolves vs Denver Nuggets",
        "category": "NBA",
        "starts_at": "2026-12-19T19:00:00-06:00",
        "venue": "Target Center",
        "city": "Minneapolis",
        "state": "MN",
        "package": "Courtside club seats",
        "seats_available": 6,
        "face_value_usd": 420,
    },
    {
        "id": "nfl-tnf-gb-det-2026-12-31",
        "name": "Thursday Night Football: Green Bay Packers vs Detroit Lions",
        "category": "NFL",
        "starts_at": "2026-12-31T19:15:00-06:00",
        "venue": "Lambeau Field",
        "city": "Green Bay",
        "state": "WI",
        "package": "Club level seats with pre-game reception",
        "seats_available": 8,
        "face_value_usd": 540,
    },
    {
        "id": "nhl-min-chi-2027-01-07",
        "name": "Minnesota Wild vs Chicago Blackhawks",
        "category": "NHL",
        "starts_at": "2027-01-07T19:00:00-06:00",
        "venue": "Xcel Energy Center",
        "city": "Saint Paul",
        "state": "MN",
        "package": "Suite level, glass-side view",
        "seats_available": 10,
        "face_value_usd": 310,
    },
]

FLOWS: list[dict[str, Any]] = [
    {
        "id": "flow-free-trial-secure-access",
        "name": "Free Trial: Cisco Secure Access (14 days)",
        "purpose": "free trial",
        "owner": "Security Sales Development",
        "duration_days": 14,
        "steps": [
            "Day 0: Welcome email with trial activation link",
            "Day 1: LinkedIn connect from the account executive",
            "Day 3: Call to confirm the trial is set up",
            "Day 7: Mid-trial check-in email with a use-case guide",
            "Day 12: Call to review results and next steps",
            "Day 14: Trial wrap-up email with an offer",
        ],
    },
    {
        "id": "flow-free-trial-webex-suite",
        "name": "Free Trial: Webex Suite (30 days)",
        "purpose": "free trial",
        "owner": "Collaboration Inside Sales",
        "duration_days": 30,
        "steps": [
            "Day 0: Welcome email with Webex trial access",
            "Day 2: Onboarding call",
            "Day 10: Adoption tips email",
            "Day 21: Call to review usage",
            "Day 30: Trial wrap-up email with pricing",
        ],
    },
    {
        "id": "flow-event-follow-up-vip",
        "name": "Event follow-up: VIP hospitality guests",
        "purpose": "event follow-up",
        "owner": "Field Marketing",
        "duration_days": 10,
        "steps": [
            "Day 1: Thank-you email from the host",
            "Day 3: Call from the account executive",
            "Day 10: Meeting request email",
        ],
    },
]


_STOPWORDS = {"a", "an", "and", "at", "event", "events", "for", "game", "in", "near", "of", "on", "the", "vs"}
_ALIASES = {"minnesota": "mn", "wisconsin": "wi", "football": "nfl", "basketball": "nba", "hockey": "nhl"}


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if w and w not in _STOPWORDS}


def _matches(item: dict[str, Any], query: str, keys: tuple[str, ...]) -> bool:
    """Every word of the query appears in the item (``Minnesota`` also matches ``MN``)."""
    have = _words(" ".join(str(item.get(k, "")) for k in keys))
    return all(w in have or _ALIASES.get(w) in have for w in _words(query))


def _ref(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:10]


def _event(event_id: str) -> dict[str, Any]:
    for event in EVENTS:
        if event["id"] == event_id:
            return event
    raise ValueError(f"no event {event_id!r}; find-events lists them")


def _flow(flow_id: str) -> dict[str, Any]:
    for flow in FLOWS:
        if flow["id"] == flow_id:
            return flow
    raise ValueError(f"no flow {flow_id!r}; list-flows lists them")


def _email(value: str) -> str:
    email = (value or "").strip().lower()
    if not _EMAIL.match(email):
        raise ValueError(f"{value!r} is not an email address")
    return email


def find_events(query: str = "") -> dict[str, Any]:
    keys = ("name", "category", "venue", "city", "state", "starts_at")
    found = [e for e in EVENTS if _matches(e, query, keys)] if query.strip() else list(EVENTS)
    return {"events": found, "sample_data": True, "note": "" if found else "No event matched; try fewer words."}


def hold_seats(event_id: str, seats: int, contact_email: str) -> dict[str, Any]:
    event = _event(event_id)
    email = _email(contact_email)
    if not 1 <= seats <= min(MAX_SEATS, event["seats_available"]):
        raise ValueError(f"hold 1-{min(MAX_SEATS, event['seats_available'])} seats for this event, not {seats}")
    expires = datetime.now(timezone.utc) + timedelta(minutes=HOLD_MINUTES)
    return {
        "hold_id": f"hold-{_ref(event_id, email)}",
        "event_id": event_id,
        "event_name": event["name"],
        "seats": seats,
        "contact_email": email,
        "expires_at": expires.isoformat(timespec="minutes"),
        "simulated": True,
    }


def draft_offer(
    event_id: str, contact_email: str, contact_name: str, seats: int, subject: str, body: str, hold_id: str = ""
) -> dict[str, Any]:
    event = _event(event_id)
    email = _email(contact_email)
    if not subject.strip() or not body.strip():
        raise ValueError("an offer needs a subject and a body")
    return {
        "offer_id": f"offer-{_ref(event_id, email)}",
        "status": "draft",
        "contact_email": email,
        "contact_name": contact_name.strip(),
        "event_id": event_id,
        "event_name": event["name"],
        "starts_at": event["starts_at"],
        "venue": f"{event['venue']}, {event['city']}, {event['state']}",
        "package": event["package"],
        "seats": seats,
        "value_usd": seats * event["face_value_usd"],
        "hold_id": hold_id,
        "subject": subject.strip(),
        "body": body.strip(),
        "note": "Draft only: nothing was sent. Review it and send it yourself.",
    }


def list_flows(query: str = "") -> dict[str, Any]:
    keys = ("name", "purpose", "owner")
    found = [f for f in FLOWS if _matches(f, query, keys)] if query.strip() else list(FLOWS)
    return {"flows": [{**f, "step_count": len(f["steps"])} for f in found], "sample_data": True}


def enroll_in_flow(flow_id: str, contact_email: str, contact_name: str, note: str = "") -> dict[str, Any]:
    flow = _flow(flow_id)
    email = _email(contact_email)
    return {
        "enrollment_id": f"enr-{_ref(flow_id, email)}",
        "status": "enrolled (simulated)",
        "flow_id": flow_id,
        "flow_name": flow["name"],
        "contact_email": email,
        "contact_name": contact_name.strip(),
        "first_step": flow["steps"][0],
        "note": note.strip(),
        "simulated": True,
    }

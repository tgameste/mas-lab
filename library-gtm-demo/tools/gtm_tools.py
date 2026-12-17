#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""GTM demo tools: event tickets (find, hold, draft an offer) and Gong flows (list, enrol).

Thin adapters over ``mas.library.gtm_demo.demo``, which holds the sample data and
simulates every change. A bad argument comes back as ``{"error": ...}`` for the agent.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from mas.library.gtm_demo import demo
from mas.runtime.contracts import ToolContract

_STR = {"type": "string"}
_INT = {"type": "integer"}


class _DemoTool(ToolContract):
    NAME = ""
    DESCRIPTION = ""
    PROPERTIES: Dict[str, Dict[str, Any]] = {}
    REQUIRED: List[str] = []
    RUN: Callable[..., Dict[str, Any]]

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": self.DESCRIPTION,
                "parameters": {"type": "object", "properties": self.PROPERTIES, "required": self.REQUIRED},
            }
        ]

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if tool_name != self.NAME:
            return None
        args = {k: v for k, v in (arguments or {}).items() if k in self.PROPERTIES}
        try:
            return type(self).RUN(**args)
        except (TypeError, ValueError) as exc:
            return {"error": str(exc)}


class FindEventsTool(_DemoTool):
    NAME = "find-events"
    DESCRIPTION = (
        "Find hospitality events (sports, with Cisco seats) by words such as team, sport, city, state or "
        "'Thursday Night Football'. Empty query lists every event. Sample data."
    )
    PROPERTIES = {"query": {**_STR, "description": "Words to match, e.g. 'Thursday Night Football Minnesota'."}}
    RUN = staticmethod(demo.find_events)


class HoldSeatsTool(_DemoTool):
    NAME = "hold-seats"
    DESCRIPTION = (
        f"Hold 1-{demo.MAX_SEATS} seats at an event for a contact for {demo.HOLD_MINUTES} minutes (simulated)."
    )
    PROPERTIES = {
        "event_id": {**_STR, "description": "The event's id from find-events."},
        "seats": {**_INT, "description": f"How many seats, 1-{demo.MAX_SEATS}."},
        "contact_email": {**_STR, "description": "The contact the seats are for."},
    }
    REQUIRED = ["event_id", "seats", "contact_email"]
    RUN = staticmethod(demo.hold_seats)


class DraftOfferTool(_DemoTool):
    NAME = "draft-offer"
    DESCRIPTION = (
        "Save a drafted free-ticket offer for a contact: the email subject and body you wrote, the event and "
        "the seats. It is a draft for a person to review and send; nothing is sent."
    )
    PROPERTIES = {
        "event_id": {**_STR, "description": "The event's id."},
        "contact_email": _STR,
        "contact_name": _STR,
        "seats": _INT,
        "subject": {**_STR, "description": "The offer email's subject line."},
        "body": {**_STR, "description": "The offer email's body, addressed to the contact."},
        "hold_id": {**_STR, "description": "The hold from hold-seats, if there is one."},
    }
    REQUIRED = ["event_id", "contact_email", "contact_name", "seats", "subject", "body"]
    RUN = staticmethod(demo.draft_offer)


class ListFlowsTool(_DemoTool):
    NAME = "list-flows"
    DESCRIPTION = "List Gong Engage flows, e.g. 'free trial'. Empty query lists every flow. Sample data."
    PROPERTIES = {"query": {**_STR, "description": "Words to match in the flow's name, purpose or owner."}}
    RUN = staticmethod(demo.list_flows)


class EnrollInFlowTool(_DemoTool):
    NAME = "enroll-in-flow"
    DESCRIPTION = "Enrol a contact in a Gong Engage flow (simulated: no prospect is added in Gong)."
    PROPERTIES = {
        "flow_id": {**_STR, "description": "The flow's id from list-flows."},
        "contact_email": _STR,
        "contact_name": _STR,
        "note": {**_STR, "description": "A short note for the flow owner: why this contact, what they care about."},
    }
    REQUIRED = ["flow_id", "contact_email", "contact_name"]
    RUN = staticmethod(demo.enroll_in_flow)

#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Contact-bio tools: generate-contact-bio and generate-contact-bios.

Thin adapters over ``mas.library.contact_bio.bios``; the DSC bio service does the
enrichment, identity resolution and writing.
"""

from __future__ import annotations

from typing import Any, Dict, List

from mas.library.contact_bio import bios
from mas.runtime.contracts import ToolContract


class GenerateContactBioTool(ToolContract):
    """Seller-facing bio for one contact, from their email address."""

    NAME = "generate-contact-bio"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": (
                    "Generate a seller-facing professional bio for ONE contact from their email address: "
                    "executive and short bio, profile with identity confidence, company bio and pipeline "
                    "snapshot. `record` is the service's complete JSON for machine consumers; do not show it."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "email": {"type": "string", "description": "The contact's email address."},
                    },
                    "required": ["email"],
                },
            }
        ]

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if tool_name != self.NAME:
            return None
        return await bios.generate_contact_bio(str((arguments or {}).get("email") or ""))


class GenerateContactBiosTool(ToolContract):
    """Compact bios for up to ten contacts in one call."""

    NAME = "generate-contact-bios"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": (
                    f"Generate bios for SEVERAL contacts at once (up to {bios.MAX_BATCH} emails). Returns a compact "
                    "row per contact plus `record`, the service's complete JSON (do not show it). Emails beyond "
                    "the limit are listed in `not_processed`."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "emails": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": f"Contact email addresses (1-{bios.MAX_BATCH}). Duplicates are removed.",
                        },
                    },
                    "required": ["emails"],
                },
            }
        ]

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if tool_name != self.NAME:
            return None
        emails = (arguments or {}).get("emails") or []
        if isinstance(emails, str):
            emails = [emails]
        return await bios.generate_contact_bios([str(e) for e in emails])

#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Bio tool logic.

Each result carries two things: seller-facing fields the model presents, and
``record`` - the endpoint's complete JSON, untouched, for agents that consume the
structured bio. The model's internal reasoning fields are dropped from the view.
"""

from __future__ import annotations

import asyncio
from typing import Any

from mas.library.contact_bio.bio_client import BioResult, fetch_bio, make_client, normalize_email

MAX_BATCH = 10
BATCH_CONCURRENCY = 4
# The pipeline's full opportunity list can run to dozens of rows; the model only
# needs the top few to summarise. ``record`` keeps all of them.
TOP_OPPORTUNITIES = 5


def view(result: BioResult, *, compact: bool = False) -> dict[str, Any]:
    """Seller-facing view of one result."""
    if result.status != "ok" or not result.bio:
        return {"email": result.email, "status": result.status, "error": result.error}
    bio = result.bio
    cb = bio.get("contact_bio") or {}
    profile = dict(cb.get("profile") or {})
    company = bio.get("company_bio") or {}
    pipe = bio.get("pipeline_snapshot") or {}
    out: dict[str, Any] = {
        "email": result.email,
        "status": "ok",
        "identity_confidence": profile.get("identity_confidence"),
        "identity_note": profile.get("identity_note"),
        "short_bio": cb.get("short_bio"),
        "title": profile.get("current_title"),
        "company": profile.get("company"),
        "total_pipeline_usd": pipe.get("total_pipeline_usd"),
    }
    if compact:
        out["record"] = bio
        return out
    out.update(
        executive_bio=cb.get("executive_bio"),
        profile=profile,
        company_bio={
            "about": company.get("about"),
            "one_liner": company.get("one_liner"),
            "snapshot": company.get("snapshot"),
        },
        pipeline_snapshot={
            "narrative": pipe.get("narrative"),
            "total_pipeline_usd": pipe.get("total_pipeline_usd"),
            "unique_opportunity_count": pipe.get("unique_opportunity_count"),
            "primary_stage": pipe.get("primary_stage"),
            "by_business_entity": pipe.get("by_business_entity"),
            "top_opportunities": (pipe.get("opportunities") or [])[:TOP_OPPORTUNITIES],
        },
        record=bio,
    )
    return out


async def generate_contact_bio(email: str) -> dict[str, Any]:
    """Full seller-facing bio for one contact."""
    return view(await fetch_bio(email))


async def generate_contact_bios(emails: list[str]) -> dict[str, Any]:
    """Compact bios for up to ``MAX_BATCH`` contacts, deduplicated, in input order."""
    unique: list[str] = []
    for e in emails or []:
        key = normalize_email(e) or e
        if key not in unique:
            unique.append(key)
    batch, overflow = unique[:MAX_BATCH], unique[MAX_BATCH:]

    semaphore = asyncio.Semaphore(BATCH_CONCURRENCY)
    async with make_client() as client:

        async def run(email: str) -> BioResult:
            async with semaphore:
                return await fetch_bio(email, client=client)

        results = await asyncio.gather(*(run(e) for e in batch))

    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    return {
        "results": [view(r, compact=True) for r in results],
        "counts": counts,
        "not_processed": overflow,
        "limit": MAX_BATCH,
    }

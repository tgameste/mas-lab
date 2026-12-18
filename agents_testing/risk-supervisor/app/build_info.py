"""The agent's build stamp: name, version and source commit.

``AGENT_VERSION`` and ``COMMIT_SHA`` are set by the image build (Dockerfile
build args), so a reply or a span names the exact build that produced it.
"""

from __future__ import annotations

import os

AGENT_NAME = "risk-supervisor"
AGENT_VERSION = os.getenv("AGENT_VERSION", "0.1.0")
COMMIT_SHA = os.getenv("COMMIT_SHA", "")


def stamp() -> dict[str, str]:
    """The build stamp carried in every reply."""
    return {"name": AGENT_NAME, "version": AGENT_VERSION, "commit": COMMIT_SHA}

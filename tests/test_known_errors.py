"""The published known-errors entry must match what the registry really raises, and its fixes must work."""

import json
from pathlib import Path

import pytest

from agentmesh.registry import RegistrationError, Registry

SITE = Path(__file__).parents[1] / "web" / "known-errors"
URL = "http://127.0.0.1:9001"


def test_entry_matches_the_real_error_and_both_fixes_work(tmp_path):
    entry = json.loads((SITE / "known-errors.json").read_text(encoding="utf-8"))["entries"][0]
    registry = Registry(tmp_path / "mesh.db")
    registry.add("a2a", URL, "echo", "echoes", "{}")
    # Another host spelling, a trailing slash and another port all count as a different URL.
    for other in ("http://localhost:9001", URL + "/", "http://127.0.0.1:9002"):
        with pytest.raises(RegistrationError) as error:
            registry.add("a2a", other, "echo", "echoes", "{}")
        assert type(error.value).__name__ == entry["signatures"][0]["error_type"]
        for part in entry["signatures"][0]["contains"]:
            assert part in str(error.value)
    registry.add("a2a", URL, "echo", "echoes again", "{}")  # fix 1: the exact same URL
    registry.add("a2a", "http://127.0.0.1:9002", "echo-2", "echoes", "{}")  # fix 2: a unique name

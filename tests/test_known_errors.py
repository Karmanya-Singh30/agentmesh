"""The published known-errors entry must match what the registry really raises, and its fixes must work."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_mcp import serve

from agentmesh.mocks.mcp_server import build_mcp_server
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


MATCH = """
import { readFileSync } from "node:fs";
const [site, ...messages] = process.argv.slice(1);
const { matchRegistry } = await import(site + "/core/known-errors.js");
const { cleanMessage } = await import(site + "/core/parser.js");
const registry = JSON.parse(readFileSync(new URL(site + "/known-errors.json"), "utf8"));
const ids = (message, symbol) => matchRegistry(registry, { package: "agentmesh", version: "0.1.0",
  error_type: "RegistrationError", message: cleanMessage(message), symbol }).entries.map(e => e.id);
console.log(JSON.stringify(messages.map((m, i) => [ids(m), ids(m, registry.entries[i].symbols[0])])));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="the site's matcher needs node")
def test_each_real_message_matches_only_its_own_entry(tmp_path):
    registry = Registry(tmp_path / "mesh.db")
    registry.add("a2a", URL, "echo", "echoes", "{}")
    with pytest.raises(RegistrationError) as one:
        registry.add("a2a", URL + "/", "echo", "echoes", "{}")
    with serve(build_mcp_server().streamable_http_app()) as url:
        asyncio.run(registry.register_mcp(url + "/mcp"))
        with pytest.raises(RegistrationError) as many:
            asyncio.run(registry.register_mcp(url.replace("127.0.0.1", "localhost") + "/mcp"))
    registry.close()
    output = subprocess.run(
        ["node", "--input-type=module", "-e", MATCH, SITE.as_uri(), str(one.value), str(many.value)],
        capture_output=True, text=True, check=True,
    ).stdout
    expected = ["agentmesh-name-registered-from-other-url", "agentmesh-mcp-names-registered-from-other-url"]
    assert json.loads(output) == [[[i], [i]] for i in expected]

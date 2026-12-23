"""The card in Node with jsdom: its pure rules and the card itself against a fake `hass`
(tests/e2e/card.js). Skipped without Node and jsdom (`npm install --no-save jsdom`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parent.parent
CARD = ROOT / "custom_components" / "clayr" / "www" / "clayr-card.js"


def _jsdom_available() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('jsdom')"], capture_output=True, cwd=ROOT).returncode == 0


pytestmark = pytest.mark.skipif(not _jsdom_available(), reason="needs node + jsdom")


@pytest.fixture(scope="module")
def results() -> list[dict]:
    proc = subprocess.run(
        ["node", str(ROOT / "tests" / "e2e" / "card.js"), str(CARD)],
        capture_output=True, text=True, timeout=60, cwd=ROOT, env=os.environ,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    assert lines, proc.stderr[-2000:]
    return json.loads(lines[-1])["results"]


def test_card(results: list[dict]) -> None:
    failed = [f"{r['name']}: {r.get('error')}" for r in results if not r["ok"]]
    assert len(results) >= 10
    assert not failed, "\n".join(failed)


def test_card_cases_name_a_requirement(results: list[dict]) -> None:
    """Every case says which requirement it checks (see tests/test_traceability.py)."""
    assert all(r["name"].startswith(("BR-", "NFR-")) for r in results)

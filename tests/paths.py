"""The repository paths the tests share (standard library only): import them from here, do not redefine them."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLATFORM = ROOT / "platform"
PEOPLE = PLATFORM / "people"
MONITORING = PLATFORM / "monitoring"
METER = ROOT / "meter"
FIXTURES = ROOT / "tests" / "fixtures" / "people"

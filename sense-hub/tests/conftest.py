import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
REPO_ROOT = Path(__file__).parents[2]


def load_cases() -> list[dict]:
    return json.loads((FIXTURES / "switchbot_ble" / "adverts.json").read_text())["cases"]


@pytest.fixture
def cases() -> list[dict]:
    return load_cases()


def case(device: str, name: str = "real_1") -> dict:
    return next(c for c in load_cases() if c["device"] == device and c["case"] == name)


def hexb(value: str | None) -> bytes | None:
    return bytes.fromhex(value) if value else None

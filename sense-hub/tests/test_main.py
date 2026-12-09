import sqlite3

import pytest
from conftest import case, hexb
from sense_hub.main import flush
from sense_hub.switchbot.tracker import Tracker


class FlakyStore:
    def __init__(self):
        self.fail = True
        self.saved = []

    def save_readings(self, readings):
        if self.fail:
            raise sqlite3.OperationalError("database is locked")
        self.saved.extend(readings)


def test_failed_flush_is_retried_next_time():
    tracker = Tracker()
    c = case("meter_pro")
    tracker.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0)
    store = FlakyStore()
    flush(tracker, store)  # 失敗しても例外は外に出さない
    assert store.saved == []
    store.fail = False
    flush(tracker, store)
    assert [r.received_at for r in store.saved] == [1.0]


async def test_board_loop_survives_unexpected_errors(monkeypatch):
    import asyncio

    from sense_hub import main

    calls = 0

    class Board:
        poll_interval = 0

        async def refresh(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("sqlite went away")
            if calls == 3:
                raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await main.board_loop(Board())
    assert calls == 3

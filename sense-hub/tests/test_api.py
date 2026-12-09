import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import case, hexb
from sense_hub.api import create_app
from sense_hub.hub import Hub
from sense_hub.rooms import Room
from sense_hub.switchbot.scanner import ScanState, ScanStatus
from sense_hub.switchbot.tracker import Tracker

NOW = 1_000_000.0


@pytest.fixture
async def make_client():
    clients = []

    async def make(state=ScanState.SCANNING, detail=None):
        tracker = Tracker()
        c = case("hub2")
        tracker.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), NOW - 120)
        rooms = [
            Room("living", "リビング", ("AA:BB:CC:00:00:01",)),
            Room("bedroom", "寝室", ("AA:BB:CC:00:00:06",)),
        ]
        hub = Hub(
            rooms, tracker, lambda: ScanStatus(state, NOW - 10, detail),
            stale_after=300, clock=lambda: NOW,
        )
        client = TestClient(TestServer(create_app(hub)))
        await client.start_server()
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.close()


async def test_rooms(make_client):
    client = await make_client()
    body = await (await client.get("/v1/rooms")).json()
    assert body["notice"] is None
    assert [r["line"] for r in body["rooms"]] == ["リビング 21.4℃ 67% 薄明るい 2分前", "寝室 受信なし"]
    assert body["rooms"][0]["age_seconds"] == 120


async def test_room_and_unknown_room(make_client):
    client = await make_client()
    body = await (await client.get("/v1/rooms/living")).json()
    assert body["values"]["temperature"] == 21.4
    resp = await client.get("/v1/rooms/kitchen")
    assert resp.status == 404
    assert (await resp.json())["rooms"] == ["bedroom", "living"]


async def test_notice_when_waiting_for_permission(make_client):
    client = await make_client(ScanState.WAITING_FOR_PERMISSION)
    body = await (await client.get("/v1/rooms")).json()
    assert "Bluetooth の許可" in body["notice"]


async def test_status(make_client):
    client = await make_client(ScanState.UNAVAILABLE, "denied")
    body = await (await client.get("/v1/status")).json()
    assert body["scan"]["state"] == "unavailable"
    assert body["notice"] == "BLE の受信ができない: denied"
    sensors = {s["room"]: s for s in body["sensors"]}
    assert sensors["living"]["model"] == "hub2" and sensors["living"]["stale"] is False
    assert sensors["bedroom"]["stale"] is True
    assert sensors["living"]["age_seconds"] >= 0


async def test_healthz(make_client):
    client = await make_client()
    assert await (await client.get("/healthz")).text() == "ok"

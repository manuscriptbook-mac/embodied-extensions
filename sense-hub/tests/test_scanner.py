import asyncio
from types import SimpleNamespace

import pytest
from bleak.exc import BleakBluetoothNotAvailableError, BleakBluetoothNotAvailableReason
from conftest import case, hexb
from sense_hub.switchbot.decode import COMPANY_ID, SERVICE_UUID
from sense_hub.switchbot.scanner import ScanState, SwitchBotReceiver
from sense_hub.switchbot.tracker import Tracker


class FakeScanner:
    def __init__(self, start_behavior):
        self.start_behavior = start_behavior
        self.stopped = False

    async def start(self):
        await self.start_behavior()

    async def stop(self):
        self.stopped = True


async def run_briefly(receiver, seconds=0.05):
    task = asyncio.create_task(receiver.run())
    await asyncio.sleep(seconds)
    return task


async def stop(task):
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_scanning_after_start():
    scanners = []

    async def ok():
        return None

    def factory(cb):
        scanners.append(FakeScanner(ok))
        return scanners[-1]

    receiver = SwitchBotReceiver(Tracker(), factory)
    task = await run_briefly(receiver)
    assert receiver.status.state is ScanState.SCANNING
    await stop(task)
    assert scanners[0].stopped
    assert receiver.status.state is ScanState.STOPPED


async def test_waiting_for_permission_when_start_hangs():
    release = asyncio.Event()

    async def hang():
        await release.wait()

    receiver = SwitchBotReceiver(Tracker(), lambda cb: FakeScanner(hang), permission_wait=0.01)
    task = await run_briefly(receiver)
    assert receiver.status.state is ScanState.WAITING_FOR_PERMISSION
    release.set()  # ダイアログで許可された
    await asyncio.sleep(0.01)
    assert receiver.status.state is ScanState.SCANNING
    await stop(task)


async def test_unavailable_keeps_state_and_since_while_retrying():
    calls = []
    now = [100.0]

    async def denied():
        calls.append(1)
        now[0] += 1
        raise BleakBluetoothNotAvailableError(
            "denied", BleakBluetoothNotAvailableReason.DENIED_BY_USER
        )

    receiver = SwitchBotReceiver(
        Tracker(), lambda cb: FakeScanner(denied), retry_interval=0.01, clock=lambda: now[0]
    )
    task = await run_briefly(receiver, 0.08)
    assert len(calls) >= 3  # 再試行している
    status = receiver.status
    assert status.state is ScanState.UNAVAILABLE  # STARTING に戻らない
    assert status.since == 101.0  # 最初に使えなくなった時刻のまま
    await stop(task)


async def test_cancel_while_waiting_for_permission_cancels_start():
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def hang():
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    receiver = SwitchBotReceiver(Tracker(), lambda cb: FakeScanner(hang), permission_wait=10)
    task = asyncio.create_task(receiver.run())
    await started.wait()
    await stop(task)  # permission_wait の 10 秒を待たずに止める
    assert cancelled.is_set()
    assert receiver.status.state is ScanState.STOPPED


async def test_cancel_right_after_start_completes_stops_scanner():
    """start が終わったのと同時にキャンセルされたら、始まったスキャンを stop する。"""
    holder = {}

    async def start_then_get_cancelled():
        holder["task"].cancel()  # start が戻る直前に、外側（run）がキャンセルされる

    scanner = FakeScanner(start_then_get_cancelled)
    receiver = SwitchBotReceiver(Tracker(), lambda cb: scanner, permission_wait=10)
    holder["task"] = asyncio.create_task(receiver._start(scanner))
    with pytest.raises(asyncio.CancelledError):
        await holder["task"]
    assert scanner.stopped


async def test_advertisement_is_passed_to_tracker():
    tracker = Tracker()
    receiver = SwitchBotReceiver(tracker, clock=lambda: 42.0)
    c = case("hub2")
    adv = SimpleNamespace(
        manufacturer_data={COMPANY_ID: hexb(c["mfr_0969"])},
        service_data={SERVICE_UUID: hexb(c["svc_fd3d"])},
        rssi=-60,
    )
    receiver.on_advertisement(SimpleNamespace(address="peer"), adv)
    assert tracker.latest("AA:BB:CC:00:00:01").received_at == 42.0
    assert receiver.status.last_advert_at == 42.0
    # SwitchBot 以外は無視する
    receiver.on_advertisement(
        SimpleNamespace(address="x"), SimpleNamespace(manufacturer_data={}, service_data={}, rssi=0)
    )

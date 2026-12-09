"""BLE の受信（bleak）。受信した広告を Tracker に渡し、受信の状態を持つ。

macOS では Bluetooth の権限（TCC）がないとスキャンを始められない。
- 許可ダイアログが出ている間、bleak は応答があるまで待ち続ける → 「許可待ち」として扱う
- 拒否などで使えないときは BleakBluetoothNotAvailableError → 「利用不可」として、間隔を空けて再試行する
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from .decode import COMPANY_ID, SERVICE_UUID
from .tracker import Tracker

log = logging.getLogger(__name__)


class ScanState(StrEnum):
    STARTING = "starting"
    WAITING_FOR_PERMISSION = "waiting_for_permission"
    SCANNING = "scanning"
    UNAVAILABLE = "unavailable"
    STOPPED = "stopped"


@dataclass(frozen=True, slots=True)
class ScanStatus:
    state: ScanState
    since: float
    detail: str | None = None
    last_advert_at: float | None = None


class BleScanner(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...


ScannerFactory = Callable[[Callable[[Any, Any], None]], BleScanner]


def bleak_scanner_factory(callback: Callable[[Any, Any], None]) -> BleScanner:
    from bleak import BleakScanner

    return BleakScanner(detection_callback=callback)


def _is_not_available(exc: BaseException) -> bool:
    try:
        from bleak.exc import BleakBluetoothNotAvailableError
    except ImportError:  # pragma: no cover
        return False
    return isinstance(exc, BleakBluetoothNotAvailableError)


class SwitchBotReceiver:
    def __init__(
        self,
        tracker: Tracker,
        scanner_factory: ScannerFactory = bleak_scanner_factory,
        *,
        permission_wait: float = 15.0,
        retry_interval: float = 60.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._tracker = tracker
        self._factory = scanner_factory
        self._permission_wait = permission_wait
        self._retry_interval = retry_interval
        self._clock = clock
        self._status = ScanStatus(ScanState.STOPPED, clock())
        self._last_advert_at: float | None = None

    @property
    def status(self) -> ScanStatus:
        return ScanStatus(
            self._status.state, self._status.since, self._status.detail, self._last_advert_at
        )

    def _set(self, state: ScanState, detail: str | None = None) -> None:
        """状態を変える。状態も詳細も同じなら何もしない（since を保ち、ログも重ねない）。"""
        if state == self._status.state and detail == self._status.detail:
            return
        log.info("BLE scan: %s%s", state.value, f" ({detail})" if detail else "")
        self._status = ScanStatus(state, self._clock(), detail)

    def on_advertisement(self, device: Any, adv: Any) -> None:
        mfr = adv.manufacturer_data.get(COMPANY_ID)
        svc = adv.service_data.get(SERVICE_UUID)
        if mfr is None and svc is None:
            return
        now = self._clock()
        self._last_advert_at = now
        self._tracker.ingest(device.address, mfr, svc, now, adv.rssi)

    async def _start(self, scanner: BleScanner) -> None:
        """scanner.start() を待つ。長く待たされたら「許可待ち」にする。

        待っている間にキャンセルされたら、start も止めて回収する。すでに始まっていたら stop する。
        """
        start = asyncio.ensure_future(scanner.start())
        try:
            done, _ = await asyncio.wait({start}, timeout=self._permission_wait)
            if not done:
                self._set(
                    ScanState.WAITING_FOR_PERMISSION,
                    "Bluetooth の許可ダイアログへの応答を待っている可能性がある",
                )
            await start
        except asyncio.CancelledError:
            if not start.done():
                start.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await start
            elif not start.cancelled() and start.exception() is None:
                await scanner.stop()
            raise

    async def run(self) -> None:
        """スキャンを続ける。使えないときは間隔を空けて再試行する。キャンセルで止まる。

        再試行の間は「利用不可」のまま試す（STARTING に戻さない）ので、いつから使えないかが分かる。
        """
        self._set(ScanState.STARTING)
        try:
            while True:
                scanner = self._factory(self.on_advertisement)
                try:
                    await self._start(scanner)
                except Exception as exc:
                    if not _is_not_available(exc):
                        log.exception("BLE scan failed to start")
                    self._set(ScanState.UNAVAILABLE, str(exc.args[0] if exc.args else exc))
                    await asyncio.sleep(self._retry_interval)
                    continue
                self._set(ScanState.SCANNING)
                try:
                    await asyncio.Event().wait()  # キャンセルされるまで受信を続ける
                finally:
                    await scanner.stop()
        finally:
            self._set(ScanState.STOPPED)

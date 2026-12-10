"""sense-hub の起動。launchd（LaunchAgent）から常駐させる。"""

import asyncio
import contextlib
import logging
import signal
import sys

from aiohttp import web

from .api import create_app
from .board.memos import PINNED_VERSION, MemosAdapter
from .board.service import Board
from .config import Settings, SettingsError, load_board_tokens
from .hub import Hub
from .rooms import RoomsError, load_rooms
from .store import Store
from .switchbot.scanner import SwitchBotReceiver
from .switchbot.tracker import Tracker
from .weather.jma import JmaSource
from .weather.service import Weather

log = logging.getLogger("sense_hub")
HOST = "127.0.0.1"  # コンパニオン向け API は LAN に出さない


async def flush_loop(tracker: Tracker, store: Store, interval: float) -> None:
    try:
        while True:
            await asyncio.sleep(interval)
            flush(tracker, store)
    finally:
        flush(tracker, store)


def flush(tracker: Tracker, store: Store) -> None:
    readings = tracker.take_dirty()
    try:
        store.save_readings(readings)
    except Exception:
        log.exception("failed to save readings; will retry on next flush")
        tracker.mark_dirty([r.values.mac for r in readings])


async def board_loop(board: Board) -> None:
    while True:
        try:
            await board.refresh()
        except Exception:  # 予期しない失敗（SQLite など）でも、ポーリングは止めない
            log.exception("board refresh crashed; will retry")
        await asyncio.sleep(board.poll_interval)


def make_board(settings: Settings, store: Store) -> Board | None:
    if settings.board_token_dir is None:
        log.info("board disabled (SENSE_BOARD_TOKEN_DIR is not set)")
        return None
    tokens = load_board_tokens(settings.board_token_dir)
    adapter = MemosAdapter(settings.board_url, tokens)
    return Board(
        adapter, store, tokens, settings.board_people,
        pinned_version=PINNED_VERSION, poll_interval=settings.board_poll_interval,
    )


def make_weather(settings: Settings, store: Store) -> Weather | None:
    if not settings.weather_enabled:
        log.info("weather disabled (SENSE_WEATHER_OFFICE / SENSE_WEATHER_STATION are not set)")
        return None
    source = JmaSource(
        office=settings.weather_office, area=settings.weather_area,
        point=settings.weather_point, station=settings.weather_station,
    )
    return Weather(
        source, store,
        observation_interval=settings.weather_observation_interval,
        forecast_interval=settings.weather_forecast_interval,
    )


async def serve(settings: Settings) -> None:
    rooms = load_rooms(settings.rooms_path)
    macs = {mac for room in rooms for mac in room.sensors}
    tracker = Tracker(allowed_macs=macs)
    store = Store(settings.db_path)
    runner: web.AppRunner | None = None
    board: Board | None = None
    weather: Weather | None = None
    tasks: list[asyncio.Task] = []
    try:
        for reading in store.latest_readings(sorted(macs)):
            tracker.restore(reading)

        receiver = SwitchBotReceiver(tracker)
        hub = Hub(rooms, tracker, lambda: receiver.status, stale_after=settings.stale_after)
        board = make_board(settings, store)
        weather = make_weather(settings, store)
        runner = web.AppRunner(create_app(hub, board, weather), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, HOST, settings.port).start()
        log.info(
            "sense-hub listening on http://%s:%d (rooms=%d, board=%s, weather=%s, db=%s)",
            HOST, settings.port, len(rooms),
            ",".join(sorted(board.agents)) if board else "off",
            "on" if weather else "off", settings.db_path,
        )

        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)

        tasks = [
            asyncio.create_task(receiver.run(), name="ble"),
            asyncio.create_task(flush_loop(tracker, store, settings.flush_interval), name="flush"),
        ]
        if board is not None:
            tasks.append(asyncio.create_task(board_loop(board), name="board"))
        if weather is not None:
            tasks.append(asyncio.create_task(weather.run(), name="weather"))
        await stop.wait()
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if runner is not None:
            await runner.cleanup()
        if board is not None:
            await board.settle(timeout=5)
            await board.adapter.close()
        if weather is not None:
            await weather.source.close()
        store.close()
        log.info("sense-hub stopped")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 定期取得のたびにログが出ないように
    try:
        settings = Settings.from_env()
        asyncio.run(serve(settings))
    except (RoomsError, SettingsError) as exc:
        log.error("%s", exc)
        sys.exit(2)

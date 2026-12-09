from conftest import case, hexb
from sense_hub.switchbot.tracker import Tracker

HUB2_MAC = "AA:BB:CC:00:00:01"


def test_waits_for_scan_response_before_deciding_model():
    t = Tracker()
    early = case("hub2", "mfr_only_before_scan_response")
    assert t.ingest("peer-1", hexb(early["mfr_0969"]), None, 100.0) is None
    c = case("hub2")
    r = t.ingest("peer-1", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 101.0, -60)
    assert r.values.mac == HUB2_MAC and r.values.temperature == 21.4
    # 機種を覚えたあとは manufacturer data だけでも読める
    later = t.ingest("peer-1", hexb(early["mfr_0969"]), None, 102.0)
    assert later is not None and later.received_at == 102.0


def test_ignores_sensors_not_in_rooms():
    t = Tracker(allowed_macs={"aa:bb:cc:00:00:06"})
    c = case("hub2")
    assert t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0) is None
    c = case("meter_pro")
    assert t.ingest("q", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0) is not None


def test_non_sensor_is_ignored():
    t = Tracker()
    c = case("plug_mini_jp", "not_a_sensor")
    assert t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0) is None
    assert t.all_latest() == {}


def test_battery_is_carried_over_when_service_data_is_missing():
    t = Tracker()
    c = case("meter_pro")
    t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0)
    r = t.ingest("p", hexb(c["mfr_0969"]), None, 2.0)
    assert r.values.battery == 79


def test_take_dirty_returns_updated_once():
    t = Tracker()
    c = case("meter_plus")
    t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 1.0)
    t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 2.0)
    dirty = t.take_dirty()
    assert [r.received_at for r in dirty] == [2.0]
    assert t.take_dirty() == []


def test_restore_does_not_overwrite_newer():
    t = Tracker()
    c = case("meter_plus")
    newer = t.ingest("p", hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]), 10.0)
    from dataclasses import replace

    t.restore(replace(newer, received_at=5.0))
    assert t.latest(newer.values.mac).received_at == 10.0

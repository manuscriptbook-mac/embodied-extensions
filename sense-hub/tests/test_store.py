from sense_hub.store import MIGRATIONS, Store
from sense_hub.switchbot.decode import Model, Values
from sense_hub.switchbot.tracker import Reading


def r(mac, at, temp):
    return Reading(Model.METER_PRO, Values(mac=mac, temperature=temp, humidity=50, battery=80), at, -60)


def test_migrates_to_latest(tmp_path):
    store = Store(tmp_path / "data" / "hub.db")
    assert store.schema_version == len(MIGRATIONS)
    store.close()
    # 2 回目は何もしない
    assert Store(tmp_path / "data" / "hub.db").schema_version == len(MIGRATIONS)


def test_latest_readings_survive_reopen(tmp_path):
    path = tmp_path / "hub.db"
    store = Store(path)
    store.save_readings([r("AA", 1.0, 20.0), r("BB", 1.0, 10.0)])
    store.save_readings([r("AA", 2.0, 21.0)])
    store.close()
    latest = {x.values.mac: x for x in Store(path).latest_readings(["AA", "BB", "CC"])}
    assert latest["AA"].received_at == 2.0 and latest["AA"].values.temperature == 21.0
    assert latest["BB"].values.temperature == 10.0
    assert latest["AA"].model is Model.METER_PRO and latest["AA"].values.battery == 80


def test_latest_reading_ties_are_broken_by_insert_order(tmp_path):
    store = Store(tmp_path / "hub.db")
    store.save_readings([r("AA", 5.0, 20.0)])
    store.save_readings([r("AA", 5.0, 21.0)])
    assert [x.values.temperature for x in store.latest_readings(["AA"])] == [21.0]


def test_failed_migration_is_rolled_back(tmp_path, monkeypatch):
    import sqlite3

    import pytest
    from sense_hub import store as store_module

    path = tmp_path / "hub.db"
    Store(path).close()
    monkeypatch.setattr(
        store_module, "MIGRATIONS",
        [*MIGRATIONS, "CREATE TABLE extra (x INTEGER); SELECT * FROM no_such_table"],
    )
    with pytest.raises(sqlite3.Error):
        Store(path)
    reopened = sqlite3.connect(path)
    assert reopened.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    tables = {row[0] for row in reopened.execute("SELECT name FROM sqlite_master")}
    assert "extra" not in tables

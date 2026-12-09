import pytest
from sense_hub.rooms import Room
from sense_hub.switchbot.decode import Model, Values
from sense_hub.switchbot.tracker import Reading
from sense_hub.view import age_phrase, hub2_light_label, room_view

STALE = 300.0
NOW = 1_000_000.0
HUB, METER = "AA:BB:CC:00:00:01", "AA:BB:CC:00:00:06"


def reading(mac, model, at, **values):
    return Reading(model=model, values=Values(mac=mac, **values), received_at=at)


@pytest.mark.parametrize(
    ("level", "label"),
    [(0, "暗い"), (2, "暗い"), (3, "薄暗い"), (6, "薄暗い"), (7, "薄明るい"), (11, "薄明るい"),
     (12, "明るい"), (17, "明るい"), (18, "眩しいほど明るい"), (20, "眩しいほど明るい")],
)
def test_hub2_light_label(level, label):
    assert hub2_light_label(level) == label


def test_age_phrase():
    assert age_phrase(5) == "今"
    assert age_phrase(125) == "2分前"
    assert age_phrase(7200) == "2時間前"
    assert age_phrase(3 * 86400) == "3日前"


def test_fresh_room_line():
    room = Room("living", "リビング", (HUB,))
    latest = {HUB: reading(HUB, Model.HUB2, NOW - 90, temperature=21.4, humidity=67, light_level=10)}
    v = room_view(room, latest, NOW, STALE)
    assert v["line"] == "リビング 21.4℃ 67% 薄明るい 1分前"
    assert v["stale"] is False
    assert v["values"] == {"temperature": 21.4, "humidity": 67, "light_level": 10}
    assert v["age_seconds"] == 90


def test_stale_room_line():
    room = Room("entrance", "玄関（屋外）", (METER,))
    latest = {METER: reading(METER, Model.OUTDOOR_METER, NOW - 720, temperature=12.3, humidity=94)}
    v = room_view(room, latest, NOW, STALE)
    assert v["stale"] is True
    assert v["line"] == "玄関（屋外） 12.3℃ 94%（受信が12分止まっている）"


def test_stale_under_a_minute_says_seconds():
    room = Room("entrance", "玄関（屋外）", (METER,))
    latest = {METER: reading(METER, Model.OUTDOOR_METER, NOW - 45, temperature=12.3, humidity=94)}
    v = room_view(room, latest, NOW, stale_after=30)
    assert v["line"] == "玄関（屋外） 12.3℃ 94%（受信が45秒止まっている）"


def test_no_data():
    v = room_view(Room("x", "書斎", (HUB,)), {}, NOW, STALE)
    assert v["line"] == "書斎 受信なし"
    assert v["stale"] is True


def test_first_fresh_sensor_wins_per_metric():
    room = Room("living", "リビング", (METER, HUB))
    latest = {
        METER: reading(METER, Model.METER_PRO, NOW - 10, temperature=22.0, humidity=50),
        HUB: reading(HUB, Model.HUB2, NOW - 10, temperature=21.0, humidity=60, light_level=3),
    }
    v = room_view(room, latest, NOW, STALE)
    # 温湿度は先頭の Meter、照度は Hub 2 しか測っていない
    assert v["values"] == {"temperature": 22.0, "humidity": 50, "light_level": 3}
    assert v["line"] == "リビング 22.0℃ 50% 薄暗い 今"


def test_falls_back_when_first_sensor_is_stale():
    room = Room("living", "リビング", (METER, HUB))
    latest = {
        METER: reading(METER, Model.METER_PRO, NOW - 900, temperature=22.0, humidity=50),
        HUB: reading(HUB, Model.HUB2, NOW - 10, temperature=21.0, humidity=60, light_level=3),
    }
    v = room_view(room, latest, NOW, STALE)
    assert v["values"]["temperature"] == 21.0
    assert v["stale"] is False


def test_low_battery_is_mentioned():
    room = Room("bedroom", "寝室", (METER,))
    latest = {METER: reading(METER, Model.METER_PRO, NOW, temperature=20.0, humidity=40, battery=15)}
    assert room_view(room, latest, NOW, STALE)["line"] == "寝室 20.0℃ 40% 電池15% 今"


def test_co2_is_shown():
    room = Room("study", "書斎", (METER,))
    latest = {METER: reading(METER, Model.METER_PRO_CO2, NOW, temperature=24.5, humidity=45, co2=1120)}
    assert room_view(room, latest, NOW, STALE)["line"] == "書斎 24.5℃ 45% CO2 1120ppm 今"

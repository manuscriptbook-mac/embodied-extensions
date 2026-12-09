import pytest
from conftest import hexb, load_cases
from sense_hub.switchbot.decode import Model, classify, decode

SENSOR_CASES = [c for c in load_cases() if c["expected"] is not None]
OTHER_CASES = [c for c in load_cases() if c["expected"] is None]


@pytest.mark.parametrize("c", SENSOR_CASES, ids=lambda c: f"{c['device']}-{c['case']}")
def test_decodes_real_adverts(c):
    model = classify(hexb(c["svc_fd3d"]))
    assert model == Model(c["device"])
    values = decode(model, hexb(c["mfr_0969"]), hexb(c["svc_fd3d"]))
    exp = c["expected"]
    assert values.mac == exp["mac"].upper()
    assert values.temperature == exp["temp"]
    assert values.humidity == exp["hum"]
    assert values.light_level == exp.get("light")
    assert values.battery == exp.get("batt")


@pytest.mark.parametrize("c", OTHER_CASES, ids=lambda c: f"{c['device']}-{c['case']}")
def test_unknown_or_non_sensor_is_not_classified(c):
    assert classify(hexb(c["svc_fd3d"])) is None


def test_negative_temperature_per_spec():
    # 実機の記録がないため meter.md の定義から作った合成データ: 符号ビット 0 = 氷点下
    mfr = bytes.fromhex("aabbcc000009" "8b0a" "03" "05" "5e")  # -5.3℃ 94%
    values = decode(Model.OUTDOOR_METER, mfr, bytes.fromhex("778044"))
    assert values.temperature == -5.3
    assert values.humidity == 94


def test_zero_degrees_has_no_minus_sign():
    mfr = bytes.fromhex("aabbcc000009" "8b0a" "00" "00" "5e")  # 符号ビット 0 で 0.0℃
    assert str(decode(Model.OUTDOOR_METER, mfr, None).temperature) == "0.0"


def test_meter_pro_co2_per_spec():
    # 実機を持っていないため meter.md の定義から作った合成データ
    mfr = bytes.fromhex("aabbcc00000a" "0000" "07" "95" "40" "0000" "04b0")  # 1200ppm
    values = decode(Model.METER_PRO_CO2, mfr, bytes.fromhex("350050"))
    assert values.co2 == 1200
    assert values.battery == 80


def test_short_payload_is_rejected():
    assert decode(Model.HUB2, bytes.fromhex("aabbcc000001"), None) is None
    assert decode(Model.METER, bytes.fromhex("aabb"), None) is None

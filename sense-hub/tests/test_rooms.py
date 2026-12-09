import pytest
from conftest import REPO_ROOT
from sense_hub.rooms import RoomsError, load_rooms, parse_rooms


def test_example_file_is_valid():
    rooms = load_rooms(REPO_ROOT / "rooms.example.toml")
    assert [r.id for r in rooms] == ["living", "bedroom", "server_room", "entrance"]
    assert rooms[0].sensors == ("AA:BB:CC:00:00:01",)


def test_mac_is_normalized_to_upper():
    rooms = parse_rooms({"rooms": [{"id": "a", "name": "A", "sensors": ["aa:bb:cc:dd:ee:ff"]}]})
    assert rooms[0].sensors == ("AA:BB:CC:DD:EE:FF",)


@pytest.mark.parametrize(
    "room",
    [
        {"id": "Bad Id", "name": "A", "sensors": ["AA:BB:CC:DD:EE:FF"]},
        {"id": "a", "name": "", "sensors": ["AA:BB:CC:DD:EE:FF"]},
        {"id": "a", "name": "A", "sensors": []},
        {"id": "a", "name": "A", "sensors": ["AA:BB:CC"]},
    ],
)
def test_invalid_room(room):
    with pytest.raises(RoomsError):
        parse_rooms({"rooms": [room]})


def test_duplicate_id_and_empty():
    r = {"id": "a", "name": "A", "sensors": ["AA:BB:CC:DD:EE:FF"]}
    with pytest.raises(RoomsError):
        parse_rooms({"rooms": [r, r]})
    with pytest.raises(RoomsError):
        parse_rooms({})


def test_invalid_toml(tmp_path):
    path = tmp_path / "rooms.toml"
    path.write_text("[[rooms]\nid = ")
    with pytest.raises(RoomsError, match="TOML"):
        load_rooms(path)


@pytest.mark.parametrize("data", [{"rooms": "living"}, {"rooms": ["living"]}])
def test_wrong_types(data):
    with pytest.raises(RoomsError):
        parse_rooms(data)


def test_missing_file(tmp_path):
    with pytest.raises(RoomsError, match="rooms.example.toml"):
        load_rooms(tmp_path / "rooms.toml")

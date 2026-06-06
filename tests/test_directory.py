import pytest
from backend.directory import Directory, MatchResult


@pytest.fixture
def d():
    return Directory("hoiv_directory.json")


def test_alias_coffee(d):
    r = d.fuzzy_match("coffee")
    assert r is not None
    assert r.id == "2f-cafe"
    assert r.floor == 2


def test_alias_robotics(d):
    r = d.fuzzy_match("robotics")
    assert r is not None
    assert r.id == "4f-makerspace"


def test_alias_case_insensitive(d):
    r = d.fuzzy_match("Coffee")
    assert r is not None
    assert r.id == "2f-cafe"


def test_fuzzy_room_name(d):
    r = d.fuzzy_match("Pitch Stage")
    assert r is not None
    assert r.id == "4f-pitch-stage"


def test_fuzzy_room_partial(d):
    r = d.fuzzy_match("robotics club")
    assert r is not None
    assert r.id == "4f-makerspace"


def test_fuzzy_person(d):
    r = d.fuzzy_match("Alexander")
    assert r is not None
    assert r.type == "person"
    assert r.floor == 5


def test_fuzzy_event(d):
    r = d.fuzzy_match("hackathon")
    assert r is not None
    assert r.id == "evt-hackathon-2026"


def test_no_match_returns_none(d):
    assert d.fuzzy_match("xyzzy frobble wibble") is None


def test_result_has_coordinates(d):
    r = d.fuzzy_match("cafe")
    assert r is not None
    assert isinstance(r.x, (int, float))
    assert isinstance(r.y, (int, float))
    assert isinstance(r.yaw, (int, float))

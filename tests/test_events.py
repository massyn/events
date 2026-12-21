import shutil
from pathlib import Path

import pytest

from editor import event_store as events

REPO = Path(__file__).resolve().parent.parent
FORM = {
    "title": "Test Lunch",
    "date": "2027-03-12",
    "time": "12:00",
    "end_time": "",
    "location": "Mondaze",
    "id": "fs2703",
    "description": "Come along.\r\n\r\nAll welcome.",
    "organisers": "",
}


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "community"
    shutil.copytree(REPO / "community" / "flagstone", root / "flagstone")
    shutil.copy(REPO / "community" / "config.yaml", root / "config.yaml")
    return root, tmp_path / "docs"


def test_unchanged_save_of_a_listed_event_leaves_the_file_identical(tree):
    root, docs = tree
    path = root / "flagstone" / "event-2027-01.yaml"
    before = path.read_bytes()
    original = events.find(root, "flagstone", "event-2027-01.yaml", 1)
    form = {
        "title": original["title"],
        "date": str(original["date"]),
        "time": events.clock(original["time"]),
        "end_time": events.clock(original.get("end_time")),
        "location": original["location"],
        "id": original["id"],
        "description": original["description"],
        "organisers": "",
    }
    events.save(root, docs, "flagstone", form, original)
    assert path.read_bytes() == before


def test_new_event_gets_its_own_file_with_a_quoted_time(tree):
    root, docs = tree
    events.save(root, docs, "flagstone", FORM, None)
    text = (root / "flagstone" / "2027-03-12-test-lunch.yaml").read_text(encoding="utf-8")
    assert 'time: "12:00"' in text and "description: |" in text
    assert [e["title"] for e in events.scan(root, "flagstone")][-1] == "Test Lunch"


def test_bad_input_is_refused_and_leaves_nothing_behind(tree):
    root, docs = tree
    for bad, message in (
        ({"location": "Nowhere Bar"}, "unknown location"),
        ({"time": "12:00", "end_time": "11:00"}, "end_time"),
        ({"id": "fs2701"}, "fs2701"),
        ({"time": "noon"}, "start time"),
        ({"description": " "}, "description"),
    ):
        with pytest.raises(events.ValidationError, match=message):
            events.save(root, docs, "flagstone", {**FORM, **bad}, None)
    assert not list((root / "flagstone").glob("2027-03-12*"))


def test_deleting_from_a_list_keeps_the_others_and_the_last_one_removes_the_file(tree):
    root, docs = tree
    path = root / "flagstone" / "event-2027-01.yaml"
    events.delete(root, docs, events.find(root, "flagstone", "event-2027-01.yaml", 0))
    assert [e["id"] for e in events.scan(root, "flagstone")] == ["fs2701b"]
    events.delete(root, docs, events.find(root, "flagstone", "event-2027-01.yaml", 0))
    assert not path.exists()


def test_suggested_id_skips_taken_ones_and_follows_the_group_style(tree):
    import datetime

    root, docs = tree
    assert events.suggest_id(root, docs, "flagstone", datetime.date(2027, 3, 5)) == "fs2703"
    assert events.suggest_id(root, docs, "flagstone", datetime.date(2027, 1, 5)) == "fs2701c"


def test_suggested_id_needs_no_existing_style_and_avoids_every_reserved_address(tree):
    import datetime

    root, docs = tree
    store_dir = root / "hervey-bay"
    store_dir.mkdir()
    (store_dir / "community.yaml").write_text(
        "community:\n  title: Bay\n  timezone: Australia/Brisbane\n  description: |\n    Hi\n", encoding="utf-8"
    )
    assert events.suggest_id(root, docs, "hervey-bay", datetime.date(2027, 3, 5)) == "hb2703"
    assert {"places", "bay", "fs2701"} <= events.taken_names(root, docs)


def test_an_existing_id_cannot_be_changed_by_the_form(tree):
    root, docs = tree
    original = events.find(root, "flagstone", "event-2027-01.yaml", 0)
    form = {**FORM, "title": "Renamed", "id": "fs9999", "date": str(original["date"])}
    events.save(root, docs, "flagstone", form, original)
    assert events.find(root, "flagstone", "event-2027-01.yaml", 0)["id"] == "fs2701"

import shutil
from pathlib import Path

import pytest

from editor import store

REPO = Path(__file__).resolve().parent.parent
FORM = {
    "title": "Test Group",
    "location": "Queensland / Brisbane",
    "timezone": "Australia/Brisbane",
    "url": "",
    "organisers": "Sam | https://www.facebook.com/sam\nAlex",
    "description": "Hello **there**.\r\n\r\nSecond paragraph.  ",
}


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "community"
    root.mkdir()
    shutil.copy(REPO / "community" / "config.yaml", root / "config.yaml")
    return root, tmp_path / "docs"


def test_create_round_trips_and_keeps_description_as_block(tree):
    root, docs = tree
    store.save(root, docs, "test-group", store.build({}, FORM), create=True)
    text = (root / "test-group" / "community.yaml").read_text(encoding="utf-8")
    assert "description: |\n" in text
    body = store.read(root, "test-group")
    assert body["description"] == "Hello **there**.\n\nSecond paragraph.\n"
    assert store.organisers_to_text(body["organiser"]) == FORM["organisers"].replace("\r", "")


def test_rejected_create_leaves_nothing_behind(tree):
    root, docs = tree
    bad = {**FORM, "timezone": "Mars/Olympus"}
    with pytest.raises(store.ValidationError, match="timezone"):
        store.save(root, docs, "test-group", store.build({}, bad), create=True)
    assert not (root / "test-group").exists()


def test_rejected_edit_restores_the_file(tree):
    root, docs = tree
    store.save(root, docs, "test-group", store.build({}, FORM), create=True)
    path = root / "test-group" / "community.yaml"
    before = path.read_bytes()
    existing = store.read(root, "test-group")
    with pytest.raises(store.ValidationError):
        store.save(root, docs, "test-group", store.build(existing, {**FORM, "url": "ftp://x"}), create=False)
    assert path.read_bytes() == before


def test_edit_keeps_fields_the_form_does_not_know(tree):
    root, docs = tree
    store.save(root, docs, "test-group", store.build({}, FORM), create=True)
    existing = {**store.read(root, "test-group"), "future": "kept"}
    body = store.build(existing, {**FORM, "organisers": ""})
    assert body["future"] == "kept" and "organiser" not in body


def test_delete_refuses_a_folder_with_other_files(tree):
    root, docs = tree
    store.save(root, docs, "test-group", store.build({}, FORM), create=True)
    (root / "test-group" / "locations.yaml").write_text("location: {}\n")
    with pytest.raises(store.ValidationError, match="locations.yaml"):
        store.delete(root, "test-group")
    (root / "test-group" / "locations.yaml").unlink()
    store.delete(root, "test-group")
    assert not (root / "test-group").exists()


def test_filter_rows_by_place_prefix_and_every_word():
    rows = [
        {"title": "Flagstone Group", "location": "Queensland / Logan / Flagstone", "folder": "flagstone", "description": "meet and eat"},
        {"title": "Bay Group", "location": "Queensland / Fraser Coast", "folder": "bay", "description": "beach"},
        {"title": "Perth Group", "location": "Western Australia", "folder": "perth", "description": ""},
    ]
    assert [r["folder"] for r in store.filter_rows(rows, "", "Queensland")] == ["flagstone", "bay"]
    assert [r["folder"] for r in store.filter_rows(rows, "group EAT", "")] == ["flagstone"]
    assert store.filter_rows(rows, "", "Queensland / Log") == []
    assert store.location_options(rows)[:3] == ["Queensland", "Queensland / Fraser Coast", "Queensland / Logan"]

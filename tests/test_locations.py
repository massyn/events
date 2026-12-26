import shutil
from pathlib import Path

import pytest

from editor import location_store as venues
from editor import store

REPO = Path(__file__).resolve().parent.parent
FORM = {
    "name": "Test Cafe",
    "address": "1 Main St, Brisbane QLD 4000",
    "url": "",
    "phone": "",
    "email": "",
    "lat": "",
    "long": "",
    "group": "",
}


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "community"
    shutil.copytree(REPO / "community" / "flagstone", root / "flagstone")
    shutil.copy(REPO / "community" / "config.yaml", root / "config.yaml")
    return root, tmp_path / "docs"


def test_unchanged_save_rewrites_the_file_identically(tree):
    root, docs = tree
    path = root / "flagstone" / "locations.yaml"
    before = path.read_bytes()
    original = venues.find(root, "Mondaze")
    form = {**FORM, **{k: str(original.get(k, "")) for k in ("name", "address", "url", "phone", "email", "lat", "long")}, "group": "flagstone"}
    venues.save(root, docs, form, original)
    assert path.read_bytes() == before.rstrip() + b"\n"


def test_no_group_goes_to_the_community_folder_and_group_goes_to_the_group(tree):
    root, docs = tree
    venues.save(root, docs, FORM, None)
    venues.save(root, docs, {**FORM, "name": "Grouped Cafe", "group": "flagstone"}, None)
    assert venues.find(root, "Test Cafe")["file"] == root / "locations.yaml"
    assert venues.find(root, "Grouped Cafe")["file"] == root / "flagstone" / "locations.yaml"


def test_name_and_address_are_required(tree):
    root, docs = tree
    with pytest.raises(venues.ValidationError, match="name"):
        venues.save(root, docs, {**FORM, "name": " "}, None)
    with pytest.raises(venues.ValidationError, match="address"):
        venues.save(root, docs, {**FORM, "address": ""}, None)
    assert not (root / "locations.yaml").exists()


def test_names_are_unique_across_groups_and_one_coordinate_is_refused(tree):
    root, docs = tree
    with pytest.raises(venues.ValidationError, match="already exists"):
        venues.save(root, docs, {**FORM, "name": "Mondaze"}, None)
    with pytest.raises(venues.ValidationError, match="both lat and long"):
        venues.save(root, docs, {**FORM, "lat": "-27.8"}, None)


def test_changing_group_moves_the_venue_and_removes_an_emptied_file(tree):
    root, docs = tree
    venues.save(root, docs, FORM, None)
    moved = venues.find(root, "Test Cafe")
    venues.save(root, docs, {**FORM, "group": "flagstone"}, moved)
    assert not (root / "locations.yaml").exists()
    assert venues.find(root, "Test Cafe")["group"] == "flagstone"


def test_deleting_a_venue_an_event_uses_is_refused_and_leaves_the_file(tree):
    root, docs = tree
    path = root / "flagstone" / "locations.yaml"
    before = path.read_bytes()
    used = next(v for v in venues.scan(root) if v["name"] == "Flagstone Tavern")
    with pytest.raises(venues.ValidationError, match="unknown location"):
        venues.delete(root, docs, used)
    assert path.read_bytes() == before


def test_map_link_uses_the_pin_when_there_is_one():
    assert venues.osm_url({"lat": -27.8, "long": 152.9, "address": "x"}).startswith("https://www.openstreetmap.org/?mlat=-27.8&mlon=152.9")
    assert "search?query=1+Main+St" in venues.osm_url({"address": "1 Main St"})


def test_map_url_is_the_sites_embed_or_empty_without_a_position():
    assert "marker=-27.8%2C152.9" in venues.map_url("-27.8", "152.9")
    assert venues.map_url("", "") == ""

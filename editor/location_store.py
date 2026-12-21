"""Read and write venues. Any YAML file whose only key is `location` holds venues, keyed by name.

A venue with a group lives in that group's folder (community/<group>/locations.yaml); one with
no group lives in community/locations.yaml. Venue names are global, as the site's loader needs.
"""

import logging
import urllib.parse
from pathlib import Path

import yaml

import render
from editor import files, store
from editor.files import ValidationError

logger = logging.getLogger(__name__)

LOCATIONS_FILE = "locations.yaml"
FIELD_ORDER = ("url", "address", "phone", "email", "lat", "long")
TEXT_FIELDS = ("url", "address", "phone", "email")


def _read_mapping(path: Path) -> dict | None:
    """The venues in a file, or None when the file is not a location file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and list(data) == ["location"] and isinstance(data["location"], dict):
        return data["location"]
    return None


def group_of(root: Path, path: Path) -> str:
    """The folder name of the community a file sits in, or '' when it sits outside every community."""
    for parent in path.parents:
        if (parent / store.COMMUNITY_FILE).is_file():
            return parent.name
        if parent == root:
            break
    return ""


def scan(root: Path) -> list[dict]:
    """Every venue as {name, group, file, **fields}, sorted by name."""
    venues = []
    for path in sorted(p for p in root.rglob("*") if p.suffix in (".yaml", ".yml") and p.name != store.COMMUNITY_FILE):
        try:
            mapping = _read_mapping(path)
        except yaml.YAMLError:
            logger.exception("%s could not be read, its venues are not listed", path)
            continue
        for name, fields in (mapping or {}).items():
            if isinstance(fields, dict):
                venues.append({**fields, "name": str(name), "group": group_of(root, path), "file": path})
    return sorted(venues, key=lambda v: v["name"].lower())


def find(root: Path, name: str) -> dict | None:
    return next((v for v in scan(root) if v["name"] == name), None)


def osm_url(venue: dict) -> str:
    """A map link: the pin when there are coordinates (as the site shows), otherwise an address search."""
    lat, long = venue.get("lat"), venue.get("long")
    if lat not in (None, "") and long not in (None, ""):
        return f"https://www.openstreetmap.org/?mlat={lat}&mlon={long}#map=17/{lat}/{long}"
    return "https://www.openstreetmap.org/search?" + urllib.parse.urlencode({"query": venue.get("address") or ""})


def map_url(lat: str, long: str) -> str:
    """The embeddable map the published site uses, or '' when there is no usable position."""
    try:
        return render.map_links(float(lat), float(long))["map_url"]
    except ValueError:
        return ""


def filter_rows(rows: list[dict], query: str, group: str) -> list[dict]:
    """group '' keeps all, '~' keeps venues with no group, anything else that group's venues."""
    words = query.lower().split()
    kept = []
    for row in rows:
        if group == "~" and row["group"]:
            continue
        if group not in ("", "~") and row["group"] != group:
            continue
        text = " ".join(str(row.get(key) or "") for key in ("name", "address", "phone", "email", "url")).lower()
        if all(word in text for word in words):
            kept.append(row)
    return kept


def build(existing: dict, form: dict) -> tuple[str, dict]:
    """Check the submitted fields and return (name, fields); unknown fields already in the file are kept."""
    name = form["name"].strip()
    if not name:
        raise ValidationError("A venue needs a name.")
    if not form["address"].strip():
        raise ValidationError("A venue needs an address, so people can find it.")
    fields = {key: value for key, value in existing.items() if key not in ("name", "group", "file")}
    for key in TEXT_FIELDS:
        value = form[key].strip()
        if value:
            fields[key] = value
        else:
            fields.pop(key, None)
    for key in ("lat", "long"):
        value = form[key].strip()
        try:
            if value:
                fields[key] = float(value)
            else:
                fields.pop(key, None)
        except ValueError:
            raise ValidationError(f"{key} must be a number, such as -27.809122.")
    if ("lat" in fields) != ("long" in fields):
        raise ValidationError("Give both lat and long, or neither.")
    return name, {**{k: fields[k] for k in FIELD_ORDER if k in fields}, **{k: v for k, v in fields.items() if k not in FIELD_ORDER}}


def to_text(mapping: dict) -> str:
    """The file text: one blank line between venues, the way the files are written by hand."""
    blocks = [files.indent(files.dump({name: fields}), "  ") for name, fields in mapping.items()]
    return "location:\n" + "\n".join(blocks)


def _mapping_for(path: Path) -> dict:
    if not path.exists():
        return {}
    mapping = _read_mapping(path)
    if mapping is None:
        raise ValidationError(f"{path.name} exists but is not a list of venues, so nothing can be added to it.")
    return mapping


def save(root: Path, docs: Path, form: dict, original: dict | None) -> str:
    """Create a venue (original None) or change one, moving it between files when its group changes."""
    name, fields = build(original or {}, form)
    group = form["group"]
    if group and group not in store.folders(root):
        raise ValidationError(f"There is no group '{group}'.")
    for other in scan(root):
        if other["name"] == name and not (original and other["name"] == original["name"] and other["file"] == original["file"]):
            raise ValidationError(f"A venue called '{name}' already exists. Names must be unique across all groups.")

    destination = root / group / LOCATIONS_FILE if group else root / LOCATIONS_FILE
    if original and group_of(root, original["file"]) == group:
        destination = original["file"]
    changes: dict[Path, str | None] = {}
    if original and original["file"] != destination:
        remaining = _mapping_for(original["file"])
        remaining.pop(original["name"], None)
        changes[original["file"]] = to_text(remaining) if remaining else None
    mapping = _mapping_for(destination)
    if original and original["file"] == destination:
        # Keep the venue where it was in the file, even when it is renamed.
        mapping = {(name if key == original["name"] else key): (fields if key == original["name"] else value) for key, value in mapping.items()}
    else:
        mapping[name] = fields
    changes[destination] = to_text(mapping)
    files.apply(root, docs, changes)
    return name


def delete(root: Path, docs: Path, venue: dict) -> None:
    """Remove a venue; the site's loader refuses if an event still uses it."""
    mapping = _mapping_for(venue["file"])
    mapping.pop(venue["name"], None)
    files.apply(root, docs, {venue["file"]: to_text(mapping) if mapping else None})

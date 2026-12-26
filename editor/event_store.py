"""Read and write a community's events.

An event is any item under a top-level `event:` key in a YAML file inside the community's folder.
A file holds one event (a mapping) or several (a list). New events get a file of their own.
"""

import datetime
import logging
import re
from pathlib import Path

import yaml

import publish
from editor import files, location_store, store
from editor.files import ValidationError
from slug import slugify

logger = logging.getLogger(__name__)

KEY_ORDER = ("date", "id", "time", "end_time", "title", "description", "location", "organiser")
META = ("file", "index", "is_list", "rel")
CLOCK = re.compile(r"\d{1,2}:\d{2}")
ID_SHAPE = re.compile(r"([a-z]+)\d{4}[a-z]?")


def clock(value) -> str:
    """HH:MM text from a time as YAML reads it (an unquoted 18:30 arrives as the number 1110)."""
    if value is None or value == "":
        return ""
    if isinstance(value, int):
        return f"{value // 60:02d}:{value % 60:02d}"
    return str(value)


def _read_items(path: Path) -> tuple[list[dict], bool] | None:
    """The event mappings in a file and whether it holds a list, or None when it is not an event file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or list(data) != ["event"]:
        return None
    body = data["event"]
    if isinstance(body, dict):
        return [body], False
    if isinstance(body, list) and all(isinstance(item, dict) for item in body):
        return body, True
    return None


def scan(root: Path, folder: str) -> list[dict]:
    """A community's events as {**fields, file, index, is_list, rel}, in date and time order."""
    directory = root / folder
    events = []
    for path in sorted(p for p in directory.rglob("*") if p.suffix in (".yaml", ".yml") and p.name != store.COMMUNITY_FILE):
        if location_store.group_of(root, path) != folder:
            continue
        try:
            found = _read_items(path)
        except yaml.YAMLError:
            logger.exception("%s could not be read, its events are not listed", path)
            continue
        if found is None:
            continue
        items, is_list = found
        for index, item in enumerate(items):
            events.append({**item, "file": path, "index": index, "is_list": is_list, "rel": path.relative_to(directory).as_posix()})
    return sorted(events, key=lambda e: (str(e.get("date")), clock(e.get("time"))))


def find(root: Path, folder: str, rel: str, index: int) -> dict | None:
    return next((e for e in scan(root, folder) if e["rel"] == rel and e["index"] == index), None)


def used_ids(root: Path) -> list[str]:
    """Every event id on the site; ids must be unique across all communities."""
    return sorted(str(e["id"]) for folder in store.folders(root) for e in scan(root, folder) if e.get("id"))


def taken_names(root: Path, docs: Path) -> set[str]:
    """Every top-level address an event id must not equal: event ids, community and page addresses, places."""
    communities = {slugify(str(store.read(root, folder)["title"])) for folder in store.folders(root)}
    pages = {page["slug"] for page in publish.load_pages(docs)}
    return {*used_ids(root), *communities, *pages, "places"}


def id_prefix(folder: str, events: list[dict]) -> str:
    """The letters this community's ids start with: its existing style (fs in fs2701), else the folder's initials."""
    for event in events:
        match = ID_SHAPE.fullmatch(str(event.get("id") or ""))
        if match:
            return match.group(1)
    return "".join(word[0] for word in folder.split("-") if word)


def suggest_id(root: Path, docs: Path, folder: str, date: datetime.date) -> str:
    """An id for an event on this date that collides with nothing: the prefix, year and month, then b, c..."""
    taken = taken_names(root, docs)
    base = f"{id_prefix(folder, scan(root, folder))}{date:%y%m}"
    candidates = [base, *(base + letter for letter in "bcdefghijklmnopqrstuvwxyz")]
    return next((c for c in candidates if c not in taken), "")


def build(existing: dict, form: dict) -> dict:
    """Check the submitted fields and return the event mapping; fields the form lacks are kept."""
    body = {k: v for k, v in existing.items() if k not in META}
    try:
        body["date"] = datetime.date.fromisoformat(form["date"].strip())
    except ValueError:
        raise ValidationError("The date must be a real date.")
    for key, label, required in (("time", "start time", True), ("end_time", "end time", False)):
        value = form[key].strip()
        if not value and not required:
            body.pop(key, None)
            continue
        if not CLOCK.fullmatch(value):
            raise ValidationError(f"The {label} must look like 18:30 (24 hour).")
        body[key] = value
    for key, label in (("title", "title"), ("location", "location")):
        if not form[key].strip():
            raise ValidationError(f"An event needs a {label}.")
        body[key] = form[key].strip()
    # An id is permanent: once an event has one the form cannot change it.
    if existing.get("id"):
        body["id"] = existing["id"]
    elif form["id"].strip():
        body["id"] = form["id"].strip()
    else:
        body.pop("id", None)
    body["description"] = store.clean_description(form["description"])
    if not body["description"]:
        raise ValidationError("An event needs a description.")
    organiser = store.organisers_from_text(form["organisers"])
    if organiser:
        body["organiser"] = organiser
    else:
        body.pop("organiser", None)
    return body


def _tidy(item: dict) -> dict:
    """Known keys first in the usual order, times quoted, anything else after."""
    item = {k: (files.Clock(clock(v)) if k in ("time", "end_time") else v) for k, v in item.items()}
    known = {k: item[k] for k in KEY_ORDER if k in item}
    return {**known, **{k: v for k, v in item.items() if k not in known}}


def to_text(items: list[dict], is_list: bool) -> str:
    if not is_list:
        return files.dump({"event": _tidy(items[0])})
    return "event:\n" + "\n".join(files.indent(files.dump([_tidy(item)]), "  ") for item in items)


def _new_path(directory: Path, body: dict) -> Path:
    stem = f"{body['date']}-{slugify(body['title']) or 'event'}"
    path, number = directory / f"{stem}.yaml", 2
    while path.exists():
        path = directory / f"{stem}-{number}.yaml"
        number += 1
    return path


def save(root: Path, docs: Path, folder: str, form: dict, original: dict | None) -> None:
    """Add an event (original None) in a new file, or change one in the file it already lives in."""
    body = build(original or {}, form)
    if original is None:
        files.apply(root, docs, {_new_path(root / folder, body): to_text([body], False)})
        return
    items, is_list = _read_items(original["file"])
    items[original["index"]] = body
    files.apply(root, docs, {original["file"]: to_text(items, is_list)})


def delete(root: Path, docs: Path, event: dict) -> None:
    """Remove an event; a file left with none is deleted."""
    items, is_list = _read_items(event["file"])
    del items[event["index"]]
    files.apply(root, docs, {event["file"]: to_text(items, is_list) if items else None})

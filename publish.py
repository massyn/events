"""Read the community folder and build the data the website is published from.

File names carry no meaning, with one exception: a directory is a community only
if it holds a community.yaml. Every other YAML file is classified by its single
top-level key: `event` or `location`. `event` holds one event, or a list of events
(`- date: ...`) to keep several in one file.

- Events may have an `id` (lowercase letters, digits and hyphens). With one the event
  lives at `/<id>/`; the id must differ from every other top-level address (event ids,
  community and docs page addresses, `places`) or the build fails.
- Events need a `time` (HH:MM, 24 hour, in the community's `timezone`) and may
  have an `end_time`; without one the config's `default_duration` applies.
- Communities need a `timezone` (e.g. Australia/Brisbane) and may have a
  `location` written as a path, `State / Area / Suburb`, which the home page
  uses for the place pages and search, plus an optional `url` (the group's own
  website or page) and `organiser` (a name, a {name, url} mapping, or a list of
  either). An event may set its own `organiser`, otherwise it shows its community's.
- A `docs` folder of Markdown files (front matter: `menu`, `order`) becomes
  the About-style pages and the navigation bar.
- One `config` (any file) sets `site_url` and `default_duration`, and optionally
  `rss_days` and `ics_days` (how far ahead the feeds look) and `list_threshold`
  (up to this many groups, a page lists them all instead of its places), and
  `intro`, the Markdown blurb at the top of the home page.
- Communities and events both need a `description`. It is passed through as
  written and is Markdown, so use a YAML block scalar (`description: |`).
- Locations may have `lat` and `long` (both or neither); `--geocode` fills them in.
- Locations are global. Their ids (the keys under `location:`) must be unique
  across the whole tree, or loading fails. Each event gets a copy of its
  location, so the output has no separate locations list.
- Events belong to the community whose directory is the nearest ancestor holding
  a community.yaml. Events with no such ancestor are ignored (with a warning),
  because there is no way to know which community they belong to.
"""

import argparse
import datetime
import logging
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from geocode import fill_missing
from render import render
from slug import slugify

logger = logging.getLogger(__name__)

COMMUNITY_FILE = "community.yaml"
DEFAULT_INTRO = (
    "Find social groups and see what is on. Each group lists its upcoming events with "
    "the date, time and venue, so you can see what is coming up and where to go.\n\n"
    "Browse by place or search for a group, then add events to your calendar or "
    "subscribe so you never miss one."
)
ROOT = Path("community")
OUT = Path("data/site")
PAGES = Path("docs")


class SchemaError(Exception):
    """The data on disk breaks the schema."""


def read(path: Path, kind: str) -> dict:
    """Parse a YAML file that must be a mapping with exactly one top-level key."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or len(data) != 1:
        raise SchemaError(f"{path}: expected a single top-level key")
    key = next(iter(data))
    if kind and key != kind:
        raise SchemaError(f"{path}: expected '{kind}', found '{key}'")
    if key == "event" and isinstance(data[key], list):
        if not data[key] or not all(isinstance(item, dict) for item in data[key]):
            raise SchemaError(f"{path}: 'event' must be a mapping or a list of mappings")
    elif not isinstance(data[key], dict):
        raise SchemaError(f"{path}: '{key}' must be a mapping")
    return {"kind": key, "body": data[key]}


def parse_clock(path: Path, field: str, value) -> datetime.time:
    if isinstance(value, int):
        # YAML reads an unquoted 18:30 as base-60 minutes (1110), so undo that.
        value = f"{value // 60}:{value % 60:02d}"
    try:
        return datetime.datetime.strptime(str(value), "%H:%M").time()
    except ValueError:
        raise SchemaError(f"{path}: {field} must be HH:MM (24 hour), got '{value}'")


def parse_duration(path: Path, field: str, value) -> datetime.timedelta:
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", str(value).replace(" ", ""))
    if not match or not any(match.groups()):
        raise SchemaError(f"{path}: {field} must look like 2h, 90m or 1h30m, got '{value}'")
    hours, minutes = (int(g or 0) for g in match.groups())
    return datetime.timedelta(hours=hours, minutes=minutes)


def load_pages(directory: Path) -> list[dict]:
    """Read the Markdown pages (About and so on) that become menu entries.

    Each file starts with front matter between --- lines: `menu` (required, the
    menu label and url) and `order` (optional, lower comes first). The page's
    own heading comes from the Markdown. No folder means no pages.
    """
    if not directory.is_dir():
        return []
    pages = []
    for path in sorted(directory.rglob("*.md")):
        match = re.match(r"---\n(.*?)\n---\n?(.*)", path.read_text(encoding="utf-8"), re.S)
        if not match:
            raise SchemaError(f"{path}: needs front matter between --- lines")
        meta = yaml.safe_load(match.group(1))
        if not isinstance(meta, dict):
            raise SchemaError(f"{path}: front matter must be key: value pairs")
        require(path, meta, ["menu"])
        order = meta.get("order", 1000)
        if isinstance(order, bool) or not isinstance(order, (int, float)):
            raise SchemaError(f"{path}: order must be a number, got '{order}'")
        slug = slugify(str(meta["menu"]))
        if not slug:
            raise SchemaError(f"{path}: menu has no usable characters for a url")
        if slug in {p["slug"] for p in pages}:
            raise SchemaError(f"{path}: another page already has the url '{slug}'")
        pages.append(
            {"title": str(meta["menu"]), "slug": slug, "order": order, "body": match.group(2)}
        )
    return sorted(pages, key=lambda p: (p["order"], p["title"].lower()))


def parse_organisers(path: Path, value) -> list[dict]:
    """Accept a name, a {name, url} mapping, or a list of either; return a list of mappings."""
    if value is None:
        return []
    people = []
    for item in value if isinstance(value, list) else [value]:
        person = {"name": item} if isinstance(item, str) else item
        if not isinstance(person, dict) or not str(person.get("name") or "").strip():
            raise SchemaError(f"{path}: each organiser needs a name")
        url = person.get("url")
        if url is not None and not str(url).startswith(("http://", "https://")):
            raise SchemaError(f"{path}: organiser url must start with http:// or https://")
        people.append({"name": str(person["name"]).strip(), "url": url})
    return people


def require(path: Path, body: dict, fields: list[str]) -> None:
    missing = [f for f in fields if body.get(f) in (None, "")]
    if missing:
        raise SchemaError(f"{path}: missing {', '.join(missing)}")


def parse_event(path: Path, body: dict) -> dict:
    """Check one event mapping and turn its date, time and id into usable values."""
    require(path, body, ["date", "time", "title", "description", "location"])
    if not isinstance(body["date"], datetime.date):
        raise SchemaError(f"{path}: date must be YYYY-MM-DD")
    body["organisers"] = parse_organisers(path, body.get("organiser"))
    if body.get("id") is not None:
        body["id"] = str(body["id"])
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", body["id"]):
            raise SchemaError(
                f"{path}: event id '{body['id']}' may only use lowercase letters, digits and hyphens"
            )
    body["time"] = parse_clock(path, "time", body["time"])
    if body.get("end_time") is not None:
        body["end_time"] = parse_clock(path, "end_time", body["end_time"])
        if body["end_time"] <= body["time"]:
            raise SchemaError(f"{path}: end_time must be after time")
    return body


def load(root: Path = ROOT, pages_dir: Path = PAGES) -> dict:
    """Return {"config": {...}, "pages": [...], "communities": [{..., "events": [...]}]}.

    Each event carries its full location (including its `id`) and its timezone
    aware `start` and `end`, so templates never need to look anything up.
    """
    files = sorted(p for p in root.rglob("*") if p.suffix in (".yaml", ".yml"))

    communities: dict[Path, dict] = {}
    locations: dict[str, dict] = {}
    location_source: dict[str, Path] = {}
    events: list[tuple[Path, dict]] = []
    config: dict = {}

    for path in files:
        if path.name == COMMUNITY_FILE:
            body = read(path, "community")["body"]
            require(path, body, ["title", "description", "timezone"])
            try:
                body["zone"] = ZoneInfo(body["timezone"])
            except (ZoneInfoNotFoundError, ValueError):
                raise SchemaError(f"{path}: unknown timezone '{body['timezone']}'")
            if body.get("location") is not None:
                parts = [part.strip() for part in str(body["location"]).split("/")]
                if not all(parts):
                    raise SchemaError(f"{path}: location must look like 'State / Area / Suburb'")
                body["location"] = " / ".join(parts)
                body["location_parts"] = parts
            else:
                body["location_parts"] = []
            body["organisers"] = parse_organisers(path, body.get("organiser"))
            if body.get("url") is not None and not str(body["url"]).startswith(("http://", "https://")):
                raise SchemaError(f"{path}: url must start with http:// or https://")
            slug = slugify(body["title"])
            if not slug:
                raise SchemaError(f"{path}: title has no usable characters for a url")
            if slug in {c["slug"] for c in communities.values()}:
                raise SchemaError(f"{path}: another community already has the url '{slug}'")
            communities[path.parent] = {**body, "slug": slug, "events": []}
            continue

        item = read(path, "")
        kind, body = item["kind"], item["body"]
        if kind == "config":
            if config:
                raise SchemaError(f"{path}: there is more than one config")
            require(path, body, ["site_url", "default_duration"])
            config = {
                "site_url": str(body["site_url"]).rstrip("/"),
                "default_duration": parse_duration(path, "default_duration", body["default_duration"]),
                "rss_days": int(body.get("rss_days", 90)),
                "ics_days": int(body.get("ics_days", 365)),
                "list_threshold": int(body.get("list_threshold", 12)),
                "intro": str(body.get("intro") or DEFAULT_INTRO),
            }
            if config["list_threshold"] < 1:
                raise SchemaError(f"{path}: list_threshold must be at least 1")
        elif kind == "location":
            for loc_id, loc in body.items():
                if loc_id in locations:
                    raise SchemaError(
                        f"duplicate location '{loc_id}' in {path} and {location_source[loc_id]}"
                    )
                if not isinstance(loc, dict):
                    raise SchemaError(f"{path}: location '{loc_id}' must be a mapping")
                if (loc.get("lat") is None) != (loc.get("long") is None):
                    raise SchemaError(f"{path}: location '{loc_id}' needs both lat and long, or neither")
                for field, limit in (("lat", 90), ("long", 180)):
                    value = loc.get(field)
                    if value is not None and (
                        isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > limit
                    ):
                        raise SchemaError(
                            f"{path}: location '{loc_id}' {field} must be a number between -{limit} and {limit}"
                        )
                locations[loc_id] = loc
                location_source[loc_id] = path
        elif kind == "event":
            for item in body if isinstance(body, list) else [body]:
                events.append((path, parse_event(path, item)))
        else:
            raise SchemaError(f"{path}: unknown top-level key '{kind}'")

    if not config:
        raise SchemaError(f"{root}: no config found (needs a top-level 'config' with site_url)")

    for path, event in events:
        if event["location"] not in locations:
            raise SchemaError(f"{path}: unknown location '{event['location']}'")
        owner = next((p for p in path.parents if p in communities), None)
        if owner is None:
            logger.warning("%s: no community.yaml above this event, ignored", path)
            continue
        location = {"id": event["location"], **locations[event["location"]]}
        # With an id the event lives at the top level of the site as /<id>/; without
        # one it sits under its community with a long, descriptive address.
        slug = event.get("id") or f"{event['date']}-{slugify(event['title'])}"
        if not event.get("id") and slug in {
            e["slug"] for e in communities[owner]["events"] if not e.get("id")
        }:
            raise SchemaError(f"{path}: another event in this community already has the url '{slug}'")
        event_path = slug if event.get("id") else f"{communities[owner]['slug']}/{slug}"
        zone = communities[owner]["zone"]
        start = datetime.datetime.combine(event["date"], event["time"], tzinfo=zone)
        if event.get("end_time"):
            end = datetime.datetime.combine(event["date"], event["end_time"], tzinfo=zone)
        else:
            end = start + config["default_duration"]
        communities[owner]["events"].append(
            {
                **event,
                "slug": slug,
                "path": event_path,
                "source": str(path),
                "location": location,
                "start": start,
                "end": end,
                # An event without its own organiser shows its community's.
                "organisers": event["organisers"] or communities[owner]["organisers"],
            }
        )

    for community in communities.values():
        community["events"].sort(key=lambda e: (e["date"], e["time"]))

    pages = load_pages(pages_dir)
    taken = {c["slug"]: f"the community '{c['title']}'" for c in communities.values()}
    for page in pages:
        if page["slug"] in taken:
            raise SchemaError(f"page '{page['title']}' has the same url as a community")
        taken[page["slug"]] = f"the page '{page['title']}'"
    taken["places"] = "the places pages"
    for community in communities.values():
        for event in community["events"]:
            if not event.get("id"):
                continue
            if event["id"] in taken:
                raise SchemaError(
                    f"{event['source']}: event id '{event['id']}' is already used by {taken[event['id']]}"
                )
            taken[event["id"]] = f"the event in {event['source']}"

    return {"config": config, "pages": pages, "communities": list(communities.values())}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Build the events website.")
    parser.add_argument("--root", type=Path, default=ROOT, help="community folder")
    parser.add_argument("--pages", type=Path, default=PAGES, help="Markdown docs folder")
    parser.add_argument("--out", type=Path, default=OUT, help="output folder")
    parser.add_argument(
        "--today",
        type=datetime.date.fromisoformat,
        default=datetime.date.today(),
        help="treat this date as today (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--geocode",
        action="store_true",
        help="add lat and long to venues that have none (looked up on OpenStreetMap), then stop",
    )
    args = parser.parse_args()
    if args.geocode:
        fill_missing(args.root)
        return
    try:
        data = load(args.root, args.pages)
        render(data, args.out, args.today)
    except (SchemaError, ValueError) as exc:
        logger.error("%s", exc)
        sys.exit(1)
    logger.info("Wrote %s", args.out)


if __name__ == "__main__":
    main()

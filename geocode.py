"""Find GPS coordinates for venues that have none and write them into the YAML.

This is a local, one-off helper (`python publish.py --geocode`), never part of the
build, so a site build needs no network and never moves a pin. Lookups use
OpenStreetMap's Nominatim service, at no more than one request a second. A venue
that cannot be found is reported and skipped; the rest carry on.
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
USER_AGENT = "events-site-geocoder/1.0"
DELAY_SECONDS = 1.1


def lookup(address: str) -> tuple[float, float, str] | None:
    """Return (lat, long, matched name) for an address, or None if there is no match."""
    query = urllib.parse.urlencode({"q": address, "format": "jsonv2", "limit": 1})
    request = urllib.request.Request(f"{URL}?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=15) as response:
        results = json.load(response)
    if not results:
        return None
    best = results[0]
    return round(float(best["lat"]), 6), round(float(best["lon"]), 6), best.get("display_name", "")


def add_coordinates(path: Path, loc_id: str, lat: float, long: float) -> bool:
    """Insert lat and long at the end of one location's block, leaving the rest of the file alone."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    key = re.compile(rf"^(\s+)[\"']?{re.escape(loc_id)}[\"']?:\s*(#.*)?\r?\n?$")
    for start, line in enumerate(lines):
        match = key.match(line)
        if not match:
            continue
        parent = len(match.group(1))
        last, child = start, None
        for index in range(start + 1, len(lines)):
            text = lines[index]
            if not text.strip():
                continue
            indent = len(text) - len(text.lstrip())
            if indent <= parent:
                break
            child = child if child is not None else indent
            last = index
        newline = "\r\n" if lines[last].endswith("\r\n") else "\n"
        if not lines[last].endswith("\n"):
            lines[last] += newline
        pad = " " * (child if child is not None else parent + 2)
        lines.insert(last + 1, f"{pad}lat: {lat}{newline}{pad}long: {long}{newline}")
        path.write_text("".join(lines), encoding="utf-8", newline="")
        return True
    return False


def fill_missing(root: Path) -> None:
    found = failed = 0
    first = True
    for path in sorted(p for p in root.rglob("*") if p.suffix in (".yaml", ".yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("location"), dict) or len(data) != 1:
            continue
        for loc_id, loc in data["location"].items():
            if not isinstance(loc, dict):
                continue
            has = [loc.get("lat") is not None, loc.get("long") is not None]
            if all(has):
                continue
            if any(has):
                logger.warning("%s: '%s' has only one of lat and long, fix it by hand", path, loc_id)
                failed += 1
                continue
            if not loc.get("address"):
                logger.warning("%s: '%s' has no address to look up", path, loc_id)
                failed += 1
                continue
            if not first:
                time.sleep(DELAY_SECONDS)
            first = False
            try:
                result = lookup(str(loc["address"]))
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
                logger.warning("'%s': OpenStreetMap lookup failed (%s), skipped", loc_id, exc)
                failed += 1
                continue
            if result is None:
                logger.warning("'%s': OpenStreetMap found nothing for '%s', skipped", loc_id, loc["address"])
                failed += 1
                continue
            lat, long, name = result
            if not add_coordinates(path, loc_id, lat, long):
                logger.warning("'%s': could not edit %s, add lat: %s and long: %s by hand", loc_id, path, lat, long)
                failed += 1
                continue
            found += 1
            logger.info("'%s' -> %s, %s", loc_id, lat, long)
            logger.info("    matched: %s", name)
            logger.info("    check:   https://www.openstreetmap.org/?mlat=%s&mlon=%s#map=18/%s/%s", lat, long, lat, long)
    logger.info("Geocoding done: %d added, %d skipped", found, failed)

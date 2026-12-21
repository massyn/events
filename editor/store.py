"""Read and write community.yaml files, using the site's own loader as the validator."""

import re
from pathlib import Path

import publish
from editor import files
from editor.files import ValidationError
from slug import slugify

COMMUNITY_FILE = publish.COMMUNITY_FILE
FOLDER_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# The order the keys are written in; keys the editor does not know keep their place after these.
KEY_ORDER = ("title", "location", "timezone", "url", "organiser", "description")


def folders(root: Path) -> list[str]:
    """Names of the folders directly under root that hold a community.yaml, sorted."""
    return sorted(p.parent.name for p in root.glob(f"*/{COMMUNITY_FILE}"))


def read(root: Path, folder: str) -> dict | None:
    """The community mapping for a folder, or None when the folder is not a community."""
    if not FOLDER_PATTERN.fullmatch(folder):
        return None
    path = root / folder / COMMUNITY_FILE
    if not path.is_file():
        return None
    return publish.read(path, "community")["body"]


def location_options(rows: list[dict]) -> list[str]:
    """Every place and every parent of a place (Queensland, Queensland / Logan, ...), sorted."""
    places = set()
    for row in rows:
        parts = [part.strip() for part in str(row.get("location") or "").split("/") if part.strip()]
        places.update(" / ".join(parts[: i + 1]) for i in range(len(parts)))
    return sorted(places, key=str.lower)


def filter_rows(rows: list[dict], query: str, location: str) -> list[dict]:
    """Keep rows inside the chosen place (or any place below it) that contain every word of the query."""
    words = query.lower().split()
    kept = []
    for row in rows:
        place = str(row.get("location") or "")
        if location and place != location and not place.startswith(location + " / "):
            continue
        text = " ".join(str(row.get(key) or "") for key in ("title", "location", "folder", "description")).lower()
        if all(word in text for word in words):
            kept.append(row)
    return kept


def organisers_to_text(value) -> str:
    """One organiser per line: `Name` or `Name | https://link`."""
    lines = []
    for item in value if isinstance(value, list) else [value] if value else []:
        person = {"name": item} if isinstance(item, str) else item
        lines.append(f"{person['name']} | {person['url']}" if person.get("url") else str(person["name"]))
    return "\n".join(lines)


def organisers_from_text(text: str):
    """The reverse of organisers_to_text: a name, a {name, url} mapping, a list, or None."""
    people = []
    for line in text.splitlines():
        if not line.strip():
            continue
        name, _, url = (part.strip() for part in line.partition("|"))
        people.append({"name": name, "url": url} if url else name)
    if len(people) == 1:
        return people[0]
    return people or None


def clean_description(text: str) -> str:
    """Block scalars cannot hold trailing spaces, and end with exactly one newline."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").strip().split("\n")]
    return "\n".join(lines) + "\n" if any(lines) else ""


def build(existing: dict, form: dict) -> dict:
    """Apply the submitted fields to the existing mapping, leaving fields the form lacks alone."""
    body = dict(existing)
    for key in ("title", "location", "timezone", "url"):
        value = form[key].strip()
        if value:
            body[key] = value
        else:
            body.pop(key, None)
    organiser = organisers_from_text(form["organisers"])
    if organiser:
        body["organiser"] = organiser
    else:
        body.pop("organiser", None)
    body["description"] = clean_description(form["description"])
    known = {key: body[key] for key in KEY_ORDER if key in body}
    return {**known, **{key: value for key, value in body.items() if key not in known}}


def save(root: Path, docs: Path, folder: str, body: dict, *, create: bool) -> None:
    """Write the community, then run the site loader over everything; undo the write if it objects."""
    if not FOLDER_PATTERN.fullmatch(folder):
        raise ValidationError("The folder name may only use lowercase letters, digits and hyphens.")
    if create and (root / folder).exists():
        raise ValidationError(f"The folder '{folder}' already exists.")
    files.apply(root, docs, {root / folder / COMMUNITY_FILE: files.dump({"community": body})})


def delete(root: Path, folder: str) -> None:
    """Remove a community that holds nothing but its community.yaml."""
    directory = root / folder
    others = sorted(p.name for p in directory.iterdir() if p.name != COMMUNITY_FILE)
    if others:
        raise ValidationError(
            f"'{folder}' also holds {', '.join(others)}. Locations are shared across communities, "
            "so remove or move those files first."
        )
    (directory / COMMUNITY_FILE).unlink()
    directory.rmdir()


def default_folder(title: str) -> str:
    return slugify(title)

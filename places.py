"""Group communities into a tree of places from their `location` paths."""

from slug import slugify


def build_tree(communities: list[dict]) -> tuple[dict, list[dict]]:
    """Return (root, unplaced).

    Every node has name, slugs (the path of slugs), url (relative to the site
    root), children (by name), groups (communities located exactly here) and
    count (communities here or below). `unplaced` holds communities with no
    location.
    """
    root = {"name": "", "slugs": (), "url": "", "children": {}, "groups": [], "count": 0}
    unplaced = []
    for community in communities:
        parts = community["location_parts"]
        if not parts:
            unplaced.append(community)
            continue
        node = root
        root["count"] += 1
        for part in parts:
            child = node["children"].get(part)
            if child is None:
                slug = slugify(part)
                if not slug:
                    raise ValueError(f"place '{part}' has no usable characters for a url")
                clash = next((c for c in node["children"].values() if c["slug"] == slug), None)
                if clash:
                    raise ValueError(
                        f"places '{clash['name']}' and '{part}' under "
                        f"'{node['name'] or 'the top level'}' would share the url '{slug}'"
                    )
                slugs = node["slugs"] + (slug,)
                child = {
                    "name": part,
                    "slug": slug,
                    "slugs": slugs,
                    "url": "places/" + "/".join(slugs) + "/",
                    "children": {},
                    "groups": [],
                    "count": 0,
                }
                node["children"][part] = child
            child["count"] += 1
            node = child
        node["groups"].append(community)
    return root, unplaced


def walk(node: dict):
    """Yield every place below `node`, depth first."""
    for child in node["children"].values():
        yield child
        yield from walk(child)


def resolve(node: dict) -> tuple[dict, list[str]]:
    """Skip past places that only lead to one other place and hold no groups.

    Returns the place worth showing and the names from `node` down to it.
    """
    names = [node["name"]] if node["name"] else []
    while len(node["children"]) == 1 and not node["groups"]:
        node = next(iter(node["children"].values()))
        names.append(node["name"])
    return node, names


def all_groups(node: dict) -> list[dict]:
    groups = list(node["groups"])
    for child in node["children"].values():
        groups += all_groups(child)
    return groups


def place_entries(node: dict) -> list[dict]:
    """The places directly below `node`, each linking past single-branch levels."""
    entries = []
    for child in sorted(node["children"].values(), key=lambda c: c["name"].lower()):
        target, names = resolve(child)
        entries.append({"label": " / ".join(names), "url": target["url"], "count": child["count"]})
    return entries


def listing(node: dict, unplaced: list[dict], threshold: int) -> dict:
    """What a page for `node` shows.

    With `threshold` groups or fewer it is a flat list of every group below;
    otherwise the places (single-branch levels skipped) and the groups held
    directly here. `unplaced` is for the home page only.
    """
    shown, names = resolve(node)
    label = " / ".join(names)
    if shown["count"] + len(unplaced) <= threshold:
        groups = sorted(all_groups(shown) + unplaced, key=lambda g: g["title"].lower())
        return {"label": label, "flat": True, "places": [], "groups": groups, "unplaced": []}

    places = place_entries(shown)
    return {
        "label": label,
        "flat": False,
        "places": places,
        "groups": shown["groups"],
        "unplaced": unplaced,
    }

"""Render the loaded community data to a static website with Jinja2.

Links are relative, so the site works from a sub-path (GitHub Pages) and from
the root of a domain (Cloudflare Pages) alike.
"""

import calendar
import datetime
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from feeds import google_calendar_url, write_feeds
from places import build_tree, listing, place_entries, resolve, walk
from textutil import plain

TEMPLATES = Path(__file__).parent / "templates"
MARKER = ".generated"


def sitename(url: str) -> str:
    """A friendly name for a link: Facebook group, Instagram, or the plain domain."""
    parts = urlparse(url)
    host = parts.netloc.removeprefix("www.").removeprefix("m.")
    if host == "facebook.com":
        return "Facebook group" if parts.path.startswith("/groups/") else "Facebook"
    return {"instagram.com": "Instagram", "meetup.com": "Meetup"}.get(host, host)


def map_links(lat: float, long: float) -> dict:
    """OpenStreetMap links for a point: the embeddable map and the full map page."""
    box = f"{long - 0.005:.6f},{lat - 0.003:.6f},{long + 0.005:.6f},{lat + 0.003:.6f}"
    return {
        "map_url": f"https://www.openstreetmap.org/export/embed.html?bbox={box}&layer=mapnik&marker={lat}%2C{long}",
        "osm_url": f"https://www.openstreetmap.org/?mlat={lat}&mlon={long}#map=17/{lat}/{long}",
    }


def longdate(d: datetime.date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


def clock(t: datetime.time | datetime.datetime) -> str:
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"


def whatsapp_text(text: str) -> str:
    """Turn simple Markdown into WhatsApp formatting (*bold*, _italic_)."""
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"(?<![*\w])\*(?!\s)([^*\n]+?)\*(?![*\w])", r"_\1_", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"^#+\s*(.+)$", r"*\1*", text, flags=re.M)
    return text.strip()


def share_message(community: dict, event: dict, site_url: str) -> str:
    """The text a person pastes into a WhatsApp chat to share an event."""
    location = event["location"]
    where = ", ".join(p for p in (location["id"], location.get("address")) if p)
    return (
        f"*{event['title']}*\n"
        f"📅 {longdate(event['date'])}, {clock(event['start'])} to {clock(event['end'])}\n"
        f"📍 {where}\n\n"
        f"{whatsapp_text(event['description'])}\n\n"
        f"Event details: {site_url}/{event['path']}/\n"
        f"{community['title']}: {site_url}/{community['slug']}/"
    )


def build_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["markdown"] = lambda text: Markup(
        markdown.markdown(text, extensions=["extra"])
    )
    env.filters["plain"] = plain
    env.filters["sitename"] = sitename
    env.filters["longdate"] = longdate
    env.filters["clock"] = clock
    env.filters["shortdate"] = lambda d: f"{d.day} {d:%b %Y}"
    return env


def months(events: list[dict], today: datetime.date) -> list[dict]:
    """One grid per month from the first to the last event, always including this month."""
    keys = {(e["date"].year, e["date"].month) for e in events}
    keys.add((today.year, today.month))
    year, month = min(keys)
    last = max(keys)

    by_date: dict[datetime.date, list[dict]] = {}
    for event in events:
        by_date.setdefault(event["date"], []).append(event)

    result = []
    while (year, month) <= last:
        weeks = [
            [
                {
                    "date": day,
                    "in_month": day.month == month,
                    "events": by_date.get(day, []) if day.month == month else [],
                }
                for day in week
            ]
            for week in calendar.Calendar().monthdatescalendar(year, month)
        ]
        result.append(
            {
                "key": f"{year}-{month:02d}",
                "label": f"{calendar.month_name[month]} {year}",
                "weeks": weeks,
            }
        )
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return result


def place_names(tree: dict, place: dict) -> list[str]:
    """The names from the top level down to `place`."""
    names, node = [], tree
    for slug in place["slugs"]:
        node = next(c for c in node["children"].values() if c["slug"] == slug)
        names.append(node["name"])
    return names


def render(data: dict, out: Path, today: datetime.date) -> None:
    """Write the whole site into `out`, replacing a previous build."""
    if out.exists():
        if not (out / MARKER).exists() and any(out.iterdir()):
            raise ValueError(f"{out} exists and was not generated by this tool")
        for child in out.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("", encoding="utf-8")
    shutil.copytree(TEMPLATES / "static", out, dirs_exist_ok=True)

    env = build_env()

    site = data["config"]["site_url"]
    written: list[str] = []

    def write(
        path: str,
        template: str,
        depth: int,
        crumbs: list[dict],
        current: str = "",
        filename: str = "index.html",
        absolute: bool = False,
        **context,
    ) -> None:
        """Render one page. `absolute` makes links absolute, for the 404 page, which is
        served from any depth."""
        target = out / path / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        root = site + "/" if absolute else "../" * depth or "./"
        canonical = "" if absolute else (f"{site}/{path}/" if path else f"{site}/")
        html = env.get_template(template).render(
            root=root,
            feed=context.pop("feed", root),
            crumbs=crumbs,
            pages=data["pages"],
            current=current,
            canonical=canonical,
            site_url=site,
            site_description="Find community groups and see their upcoming events.",
            today=today,
            **context,
        )
        target.write_text(html, encoding="utf-8")
        if canonical:
            written.append(canonical)

    communities = []
    for community in sorted(data["communities"], key=lambda c: c["title"].lower()):
        events = community["events"]
        communities.append(
            {
                **community,
                "upcoming": [e for e in events if e["date"] >= today],
                "past": [e for e in reversed(events) if e["date"] < today],
            }
        )

    tree, unplaced = build_tree(communities)

    def place_crumbs(depth: int, names: list[str], tree_node: dict = tree) -> list[dict]:
        """Home plus a link for each place above, relative to a page `depth` deep."""
        prefix = "../" * depth
        crumbs = [{"label": "Home", "href": prefix}]
        node = tree_node
        for name in names:
            node = node["children"][name]
            crumbs.append({"label": name, "href": prefix + node["url"]})
        return crumbs

    threshold = data["config"]["list_threshold"]
    write(
        "",
        "index.html",
        0,
        [{"label": "Home", "href": None}],
        listing=listing(tree, unplaced, threshold),
        intro=data["config"]["intro"],
    )

    top, _ = resolve(tree)
    write(
        "places",
        "places.html",
        1,
        [{"label": "Home", "href": "../"}, {"label": "Browse by place", "href": None}],
        places=place_entries(top),
    )

    for place in walk(tree):
        names = place_names(tree, place)
        crumbs = place_crumbs(1 + len(place["slugs"]), names[:-1])
        crumbs.append({"label": place["name"], "href": None})
        write(
            place["url"].rstrip("/"),
            "place.html",
            1 + len(place["slugs"]),
            crumbs,
            place=place,
            listing=listing(place, [], threshold),
        )

    for community in communities:
        slug = community["slug"]
        where = place_crumbs(1, community["location_parts"])
        write(
            slug,
            "community.html",
            1,
            where + [{"label": community["title"], "href": None}],
            community=community,
            feed="",
            months=months(community["events"], today),
        )
        for event in community["events"]:
            depth = event["path"].count("/") + 1
            prefix = "../" * depth
            write(
                event["path"],
                "event.html",
                depth,
                place_crumbs(depth, community["location_parts"])
                + [
                    {"label": community["title"], "href": f"{prefix}{slug}/"},
                    {"label": event["title"], "href": None},
                ],
                community=community,
                event=event,
                feed=f"{prefix}{slug}/",
                share_text=share_message(community, event, site),
                **(
                    map_links(event["location"]["lat"], event["location"]["long"])
                    if event["location"].get("lat") is not None
                    else {}
                ),
                google_url=google_calendar_url(community, event, site),
            )

    for page in data["pages"]:
        write(
            page["slug"],
            "page.html",
            1,
            [{"label": "Home", "href": "../"}, {"label": page["title"], "href": None}],
            current=page["slug"],
            page=page,
        )

    (out / "sw.js").write_text(
        env.get_template("sw.js").render(version=today.isoformat()), encoding="utf-8"
    )

    entries = [
        {"n": c["title"], "u": f"{c['slug']}/", "l": c["location"] if c.get("location") else "", "t": "group"}
        for c in communities
    ]
    for place in walk(tree):
        entries.append(
            {
                "n": place["name"],
                "u": place["url"],
                "l": " / ".join(place_names(tree, place)[:-1]),
                "t": "place",
                "c": place["count"],
            }
        )
    (out / "search.json").write_text(json.dumps(entries, separators=(",", ":")), encoding="utf-8")

    write(
        "",
        "404.html",
        0,
        [{"label": "Home", "href": site + "/"}, {"label": "Page not found", "href": None}],
        filename="404.html",
        absolute=True,
        feed=site + "/",
    )
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{url}</loc></url>\n" for url in sorted(set(written)))
        + "</urlset>\n",
        encoding="utf-8",
    )
    (out / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {site}/sitemap.xml\n", encoding="utf-8"
    )

    write_feeds(data, out, today)

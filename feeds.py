"""Write the RSS feeds and ICS calendars for upcoming events.

There is one of each for the whole site and one of each per community. Past
events are left out, and so is anything beyond the configured horizon. Every
event also gets its own small .ics file for "add to calendar".

Calendar times are written in UTC, so they need no timezone definitions and
every calendar app shows the right local time.
"""

import datetime
import email.utils
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

import icalendar
import markdown

from textutil import plain

ATOM = "http://www.w3.org/2005/Atom"
UTC = datetime.timezone.utc


def window(events: list[dict], today: datetime.date, days: int) -> list[dict]:
    last = today + datetime.timedelta(days=days)
    return [e for e in events if today <= e["date"] <= last]


def where(event: dict) -> str:
    location = event["location"]
    return ", ".join(p for p in (location["id"], location.get("address")) if p)


def event_url(site: str, community: dict, event: dict) -> str:
    return f"{site}/{event['path']}/"


def calendar_entry(
    community: dict, event: dict, site: str, stamp: datetime.datetime, with_group: bool = False
) -> icalendar.Event:
    url = event_url(site, community, event)
    entry = icalendar.Event()
    # An id keeps the calendar entry the same through renames and reschedules.
    identity = event["id"] if event.get("id") else f"{community['slug']}/{event['slug']}"
    entry.add("uid", f"{identity}@{urlparse(site).netloc}")
    entry.add("dtstamp", stamp)
    entry.add("dtstart", event["start"].astimezone(UTC))
    entry.add("dtend", event["end"].astimezone(UTC))
    # The site-wide calendar mixes groups, so say which one.
    entry.add("summary", f"{community['title']}: {event['title']}" if with_group else event["title"])
    entry.add("location", where(event))
    entry.add("url", url)
    entry.add(
        "description",
        f"{community['title']}\n\n{plain(event['description'], keep_lines=True)}\n\n{url}",
    )
    return entry


def google_calendar_url(community: dict, event: dict, site: str) -> str:
    """A link that opens Google Calendar with the event filled in."""
    fmt = "%Y%m%dT%H%M%SZ"
    start, end = (event[k].astimezone(UTC).strftime(fmt) for k in ("start", "end"))
    details = f"{community['title']}\n\n{plain(event['description'], keep_lines=True)}\n\n{event_url(site, community, event)}"
    return "https://calendar.google.com/calendar/render?" + urlencode(
        {
            "action": "TEMPLATE",
            "text": event["title"],
            "dates": f"{start}/{end}",
            "details": details,
            "location": where(event),
        },
        quote_via=quote,
    )


def new_calendar(name: str) -> icalendar.Calendar:
    cal = icalendar.Calendar()
    cal.add("prodid", "-//Events//EN")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", name)
    return cal


def write_feeds(data: dict, out: Path, today: datetime.date) -> None:
    config = data["config"]
    site = config["site_url"]
    stamp = datetime.datetime.combine(today, datetime.time(), tzinfo=UTC)

    # Each event on its own, for "add to calendar".
    for community in data["communities"]:
        for event in community["events"]:
            single = new_calendar(event["title"])
            single.add_component(calendar_entry(community, event, site, stamp))
            target = out / event["path"]
            target.mkdir(parents=True, exist_ok=True)
            (target / "event.ics").write_bytes(single.to_ical())

    # (folder, title, link, [(community, event), ...]) for the site and each community
    everything = [(c, e) for c in data["communities"] for e in c["events"]]
    scopes = [("", "All communities", site + "/", everything)] + [
        (c["slug"], c["title"], f"{site}/{c['slug']}/", [(c, e) for e in c["events"]])
        for c in data["communities"]
    ]

    for folder, title, link, pairs in scopes:
        target = out / folder
        target.mkdir(parents=True, exist_ok=True)
        pairs = sorted(pairs, key=lambda p: p[1]["start"])
        in_rss = {id(e) for e in window([e for _, e in pairs], today, config["rss_days"])}
        in_ics = {id(e) for e in window([e for _, e in pairs], today, config["ics_days"])}

        # RSS
        ET.register_namespace("atom", ATOM)
        rss = ET.Element("rss", version="2.0")
        channel = ET.SubElement(rss, "channel")
        ET.SubElement(channel, "title").text = f"{title}: upcoming events" if folder else "Upcoming events"
        ET.SubElement(channel, "link").text = link
        ET.SubElement(channel, "description").text = f"Events in the next {config['rss_days']} days"
        ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(stamp)
        ET.SubElement(channel, f"{{{ATOM}}}link", href=f"{link}feed.xml", rel="self", type="application/rss+xml")
        for community, event in pairs:
            if id(event) not in in_rss:
                continue
            url = event_url(site, community, event)
            when = f"{event['date']:%a} {event['date'].day} {event['date']:%b}"
            item = ET.SubElement(channel, "item")
            # The site-wide feed mixes groups, so say which one.
            heading = f"{community['title']}: {event['title']}" if not folder else event["title"]
            ET.SubElement(item, "title").text = f"{heading}, {when}"
            ET.SubElement(item, "link").text = url
            ET.SubElement(item, "guid", isPermaLink="true").text = url
            ET.SubElement(item, "category").text = community["title"]
            ET.SubElement(item, "description").text = (
                f"<p><strong>{event['start']:%A} {event['start'].day} {event['start']:%B %Y}, "
                f"{event['start']:%H:%M} to {event['end']:%H:%M}</strong><br>{where(event)}</p>"
                + markdown.markdown(event["description"], extensions=["extra"])
            )
        ET.indent(rss)
        ET.ElementTree(rss).write(target / "feed.xml", encoding="utf-8", xml_declaration=True)

        # ICS
        cal = new_calendar(title)
        for community, event in pairs:
            if id(event) in in_ics:
                cal.add_component(calendar_entry(community, event, site, stamp, with_group=not folder))
        (target / "calendar.ics").write_bytes(cal.to_ical())

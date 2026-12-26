---
name: events-data
description: Add or edit the YAML data for this events site - create a community, add a location (venue), add an event, or change the site config. Use whenever the user asks to add a group, community, venue, location or event, or to fix their YAML, in this repo.
---

# Events data

All content is YAML under `community/`, read by `publish.py`. Nothing is edited in the
generated site (`data/site/`). After any change, build and read the result:

```bash
python publish.py          # writes data/site/; exits 1 with a one-line reason if the data is wrong
python publish.py --today 2027-01-20   # pretend it is another day (upcoming/past, feeds)
```

A build error is the validator. Fix the YAML, never the loader, unless the user asks.

**Every time you add, edit, move, rename or delete an event, run `python publish.py` straight
afterwards, without being asked.** Do not report the change as done until it exits 0. If it
fails, fix the YAML and run it again. Say in your reply that you ran it and what it printed.
The same applies to a change to a community, a location or the config.

## Rules that apply to everything

- **File names mean nothing.** A file is classified by its single top-level key (`community`,
  `event`, `location`, `config`). Name files so a human can find them.
- **Never invent facts.** Addresses, phone numbers, emails, websites, dates, times and
  descriptions come from the user or a source they point to. If something is missing, ask or
  leave the optional field out. Do not guess a venue's opening details.
- **Descriptions are Markdown** and use a block scalar (`description: |`), indented two spaces
  more than the key. Bold is `**text**`.
- **Quote times**: `time: "18:30"`. 24 hour, `HH:MM`.
- **Dates** are `YYYY-MM-DD`, unquoted.
- **Organisers are real people.** Only add an organiser with their agreement. A first name or
  nickname is enough. Use a profile or Messenger link as the contact, not an email address or
  phone number. Organisers appear on the pages only, never in feeds, calendars or share text.
- Australian English. No emdashes.
- Do not commit or push unless the user says so. This repo is edited on a working branch.

## Where things live

```
community/
  config.yaml                  # the one site config
  <community-folder>/          # one folder per community; the name is only for grouping
    community.yaml             # REQUIRED: this file name makes the folder a community
    locations.yaml             # venues (any file with a `location:` key works)
    2027-01-08-gathering.yaml  # one file per event (any file with an `event:` key works)
docs/                          # About-style pages, one Markdown file each
```

- A folder without `community.yaml` is not a community. Its events are ignored (with a
  warning). Its locations are still usable by every community.
- An event belongs to the nearest folder above it that has a `community.yaml`.

## Create a community

1. Make `community/<short-kebab-name>/community.yaml`:

```yaml
community:
  title: South Africans in Hervey Bay Social Group
  location: Queensland / Fraser Coast
  timezone: Australia/Brisbane
  url: https://www.example.com/hervey-bay   # optional
  description: |
    A social group for **South Africans** living in and around Hervey Bay.
```

| Field | Required | Notes |
|---|---|---|
| `title` | yes | Becomes the page URL (`south-africans-in-hervey-bay-social-group`). Renaming it changes the URL. Two communities cannot slugify to the same URL. |
| `description` | yes | Markdown. |
| `timezone` | yes | IANA name, for example `Australia/Brisbane`. Event times are in this zone. Queensland has no daylight saving. |
| `location` | no | A path, `State / Area / Suburb`, any depth. It drives the place pages and search. |
| `organiser` | no | Who runs the group. A name (`organiser: Sam`), a mapping (`{name: Sam, url: https://www.facebook.com/...}`) or a list of either. Shown on the community page. |
| `url` | no | The group's own website or page, starting `http://` or `https://`. When set, the community page links to it. |

2. **Check existing places first** so spelling matches. Read the other `community.yaml` files
   for their `location:` values. `Queensland` and `queensland` are treated as a clash and the
   build fails, and `QLD` and `Queensland` become two separate places.
3. A community needs no events or locations to build.

## Add a location (venue)

Locations are **global**: any community can use any location, and ids must be unique across
the whole tree. A duplicate id fails the build.

1. Search all `location:` files for the venue before adding it (`Grep` for its name). If it
   exists, reuse its id.
2. Add it to a `locations.yaml` in the community folder that first uses it:

```yaml
location:
  Flagstone Tavern:
    url: https://www.flagstonetavern.com.au/
    address: 242 Homestead Dr, Flagstone QLD 4280, Australia
    phone: +61 7 2145 9300
    email: enquiries@flagstonetavern.com.au
```

- `lat` and `long` (decimal degrees, both or neither) switch on the map on event pages. Do
  not type them by hand if you can avoid it: run `python publish.py --geocode`, which looks up
  every venue that has an address but no coordinates on OpenStreetMap (one request a second),
  writes `lat` and `long` into the YAML, and prints an OpenStreetMap link per venue. Open each
  link to check the pin is on the right building. A venue it cannot find is reported and
  skipped. It only runs when asked, never in CI, and it edits the files as plain text.
- The **key is the id** and is also shown as the venue name. An event refers to it with the
  exact same text (case sensitive).
- One file can hold several venues. All four fields are optional; only these are shown. The
  address becomes a Google Maps link, so write it as you would type it into a search.

## Add or edit an event

Whether you add a new event or change an existing one (date, time, title, venue, file name),
finish by running `python publish.py` and checking it exits 0.

1. Confirm the venue's id exists (see above). An unknown location fails the build.
2. Create a file inside the community's folder, for example
   `community/flagstone/2027-03-12-gathering.yaml`:

```yaml
event:
  date: 2027-03-12
  time: "18:00"
  end_time: "20:30"
  title: Community Gathering
  description: |
    Join us for our monthly **community gathering**.
  location: Flagstone Tavern
```

One file can hold several events: make `event:` a list, one `- date: ...` item per event, each
with the same fields below. Group related events (a month's, or a series) in one file, and use
a single mapping when a file holds only one. Each item still needs its own unique `id`.

```yaml
event:
  - date: 2027-01-16
    id: fs2701
    time: "09:00"
    title: Saturday Coffee
    description: |
      Come along for a **Saturday morning coffee**.
    location: Cornerstone Cafe

  - date: 2027-01-27
    id: fs2701b
    time: "18:00"
    title: Monthly Catch-up
    description: |
      Our **monthly catch-up**.
    location: Flagstone Tavern
```

| Field | Required | Notes |
|---|---|---|
| `date` | yes | `YYYY-MM-DD`. |
| `time` | yes | Start, `HH:MM` 24 hour, in the community's timezone. |
| `end_time` | no | Must be later the same day. Without it the event lasts `default_duration` from the config. |
| `title` | yes | Without an `id`, the URL is `/<community>/<date>-<title>/`, so a community cannot have two events with the same date and title. |
| `id` | no | Always set one, using the scheme in "Choosing an event id" below. A short permanent address: with `id: flag-jan27` the event lives at `/flag-jan27/` and nowhere else. Lowercase letters, digits and hyphens only. It must differ from every event id, community address, docs page address and `places`, or the build fails. Every occurrence of a repeating event needs its own. Never change it after the link has been shared. It also keeps the calendar entry the same through renames and reschedules. |
| `description` | yes | Markdown. |
| `location` | yes | A location id. |
| `organiser` | no | Same shapes as on a community. Overrides the community's organiser for this event; without it the event shows the community's. |

3. Build. Check the event page, the community's upcoming list, and that past dates land under
   "Past events".

## Config (`community/config.yaml`)

```yaml
config:
  site_url: https://events.massyn.net   # absolute links in feeds, calendars and share text
  default_duration: 2h                # 2h, 90m or 1h30m
  list_threshold: 12                  # optional: up to this many groups a page lists them all
  rss_days: 90                        # optional: how far ahead the RSS feed looks
  ics_days: 365                       # optional: how far ahead the calendar file looks
  intro: |                            # optional: Markdown blurb at the top of the home page
    Find social groups and see what is on.
```

Exactly one config may exist. `site_url` and `default_duration` are required.

## About pages (`docs/*.md`)

```markdown
---
menu: About
order: 1
---
# About this site

Markdown body.
```

`menu` is the nav label and the URL; `order` sorts the menu (lower first).

## Choosing an event id

Give every event an `id`. Uniqueness is what matters, so use a short, predictable scheme and never
a placeholder such as `abc123`.

- **Format:** the community's initials, then the two-digit year and two-digit month of the event
  date, all lowercase. A Flagstone event in January 2027 is `fs2701`; Hervey Bay in March 2027
  is `hb2703`. Take the initials from the community's name (Flagstone South Africans is `fs`)
  and keep the same ones for that community every time.
- **Two events in the same month:** add a letter, `fs2701`, `fs2701b`.
- **Check it is free before using it:** `Grep` for `id: <value>` across `community/`. It must also
  differ from every community address, docs page address and `places`, or the build fails.
- **The id is permanent.** If the event moves to another day or month, keep the id. The month in
  it is only where the event started. Never rename it once the link has been shared.
- Never leave a template or placeholder id in a file you hand back.

## Checking the place hierarchy

The home page lists groups directly while there are `list_threshold` groups or fewer, and
skips places that only lead to one other place. To test the hierarchy with few groups, build
with a low threshold in a scratch copy of `community/` (never in the real config):

```bash
cp -r community "$TEMP/try" && sed -i 's/default_duration: 2h/default_duration: 2h\n  list_threshold: 1/' "$TEMP/try/config.yaml"
python publish.py --root "$TEMP/try" --out "$TEMP/try-out"
```

## Common errors

| Message | Fix |
|---|---|
| `unknown location 'X'` | The event's `location` does not match a location id exactly. |
| `duplicate location 'X' in A and B` | Two files define the same venue. Keep one. |
| `missing timezone` / `unknown timezone` | Add an IANA zone such as `Australia/Brisbane`. |
| `time must be HH:MM` | Use 24 hour time, quoted. |
| `places 'A' and 'a' ... would share the url` | The same place is spelled two ways in `location:` paths. |
| `no community.yaml above this event, ignored` (warning) | The event file is outside any community folder. Move it. |

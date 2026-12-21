"""Routes for adding, editing and deleting a community's events."""

import datetime

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from editor import event_store as events
from editor import location_store, store

bp = Blueprint("events", __name__, url_prefix="/communities/<folder>/events")

FIELDS = ("date", "time", "end_time", "title", "id", "description", "location", "organisers")


def root():
    return current_app.config["COMMUNITY_DIR"]


def community_or_404(folder: str) -> dict:
    body = store.read(root(), folder)
    if body is None:
        abort(404)
    return body


def event_or_404(folder: str, source) -> dict:
    try:
        found = events.find(root(), folder, source.get("file", ""), int(source.get("index", "")))
    except ValueError:
        found = None
    if found is None:
        abort(404)
    return found


def page(folder: str, community: dict, **context):
    venues = location_store.scan(root())
    groups = [
        ("This group", [v for v in venues if v["group"] == folder]),
        ("Shared by all groups", [v for v in venues if not v["group"]]),
        ("Other groups", [v for v in venues if v["group"] and v["group"] != folder]),
    ]
    return render_template(
        "events/form.html",
        folder=folder,
        community=community,
        venue_groups=[(label, found) for label, found in groups if found],
        venue_names={v["name"] for v in venues},
        taken_ids=sorted(events.taken_names(root(), current_app.config["DOCS_DIR"])),
        id_prefix=events.id_prefix(folder, events.scan(root(), folder)),
        locked_id=bool(context["original"] and context["original"].get("id")),
        **context,
    )


@bp.route("/new", methods=["GET", "POST"])
def create(folder: str):
    community = community_or_404(folder)
    values = {field: "" for field in FIELDS}
    values["date"] = request.args.get("date", "")
    try:
        day = datetime.date.fromisoformat(values["date"])
    except ValueError:
        day = datetime.date.today()
    values["id"] = events.suggest_id(root(), current_app.config["DOCS_DIR"], folder, day)
    if request.method == "POST":
        values = {field: request.form.get(field, "") for field in FIELDS}
        try:
            events.save(root(), current_app.config["DOCS_DIR"], folder, values, None)
        except events.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Added {values['title'].strip()}.", "ok")
            return redirect(url_for("communities.show", folder=folder))
    return page(folder, community, values=values, original=None)


@bp.route("/edit", methods=["GET", "POST"])
def edit(folder: str):
    community = community_or_404(folder)
    original = event_or_404(folder, request.args)
    values = {
        "date": str(original.get("date") or ""),
        "time": events.clock(original.get("time")),
        "end_time": events.clock(original.get("end_time")),
        "organisers": store.organisers_to_text(original.get("organiser")),
        **{key: str(original.get(key) or "") for key in ("title", "id", "description", "location")},
    }
    if request.method == "POST":
        values = {field: request.form.get(field, "") for field in FIELDS}
        try:
            events.save(root(), current_app.config["DOCS_DIR"], folder, values, original)
        except events.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Saved {values['title'].strip()}.", "ok")
            return redirect(url_for("communities.show", folder=folder))
    return page(folder, community, values=values, original=original)


@bp.post("/delete")
def delete(folder: str):
    community_or_404(folder)
    original = event_or_404(folder, request.form)
    try:
        events.delete(root(), current_app.config["DOCS_DIR"], original)
    except events.ValidationError as exc:
        flash(str(exc), "error")
        return redirect(url_for("events.edit", folder=folder, file=original["rel"], index=original["index"]))
    flash(f"Deleted {original.get('title')}.", "ok")
    return redirect(url_for("communities.show", folder=folder))

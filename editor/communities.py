"""Routes for listing, adding, editing and deleting communities."""

import zoneinfo

import datetime

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for

import publish
from editor import event_store, store

bp = Blueprint("communities", __name__)

FIELDS = ("title", "location", "timezone", "url", "organisers", "description")


def root():
    return current_app.config["COMMUNITY_DIR"]


def page(template: str, **context):
    return render_template(
        template, timezones=sorted(zoneinfo.available_timezones()), **context
    )


def submitted() -> dict:
    return {field: request.form.get(field, "") for field in FIELDS}


def existing_or_404(folder: str) -> dict:
    body = store.read(root(), folder)
    if body is None:
        abort(404)
    return body


@bp.get("/theme.css")
def theme():
    """The public site's stylesheet, so the editor keeps its colours."""
    return send_from_directory(current_app.config["SITE_TEMPLATES_DIR"] / "static", "style.css")


@bp.get("/")
def index():
    everything = [{"folder": name, **store.read(root(), name)} for name in store.folders(root())]
    query = request.args.get("q", "").strip()
    location = request.args.get("location", "").strip()
    return page(
        "communities/list.html",
        rows=store.filter_rows(everything, query, location),
        total=len(everything),
        places=store.location_options(everything),
        query=query,
        location=location,
    )


@bp.get("/communities/<folder>")
def show(folder: str):
    body = existing_or_404(folder)
    today = datetime.date.today().isoformat()
    everything = event_store.scan(root(), folder)
    return page(
        "communities/show.html",
        folder=folder,
        community=body,
        organisers=publish.parse_organisers(root() / folder / store.COMMUNITY_FILE, body.get("organiser")),
        upcoming=[e for e in everything if str(e.get("date")) >= today],
        past=[e for e in reversed(everything) if str(e.get("date")) < today],
        clock=event_store.clock,
    )


@bp.route("/communities/new", methods=["GET", "POST"])
def create():
    values = {field: "" for field in FIELDS}
    values["timezone"] = "Australia/Brisbane"
    values["folder"] = ""
    if request.method == "POST":
        values = {**submitted(), "folder": request.form.get("folder", "").strip()}
        folder = values["folder"] or store.default_folder(values["title"])
        try:
            store.save(root(), current_app.config["DOCS_DIR"], folder, store.build({}, values), create=True)
        except store.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Added {values['title'].strip()}.", "ok")
            return redirect(url_for("communities.show", folder=folder))
    return page("communities/form.html", values=values, folder=None)


@bp.route("/communities/<folder>/edit", methods=["GET", "POST"])
def edit(folder: str):
    body = existing_or_404(folder)
    values = {
        **{key: str(body.get(key) or "") for key in ("title", "location", "timezone", "url", "description")},
        "organisers": store.organisers_to_text(body.get("organiser")),
    }
    if request.method == "POST":
        values = submitted()
        try:
            store.save(root(), current_app.config["DOCS_DIR"], folder, store.build(body, values), create=False)
        except store.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Saved {values['title'].strip()}.", "ok")
            return redirect(url_for("communities.show", folder=folder))
    return page("communities/form.html", values=values, folder=folder)


@bp.post("/communities/<folder>/delete")
def delete(folder: str):
    body = existing_or_404(folder)
    try:
        store.delete(root(), folder)
    except store.ValidationError as exc:
        flash(str(exc), "error")
        return redirect(url_for("communities.edit", folder=folder))
    flash(f"Deleted {body['title']}.", "ok")
    return redirect(url_for("communities.index"))

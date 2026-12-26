"""Routes for listing, adding, editing and deleting venues."""

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from editor import location_store as venues
from editor import store

bp = Blueprint("locations", __name__, url_prefix="/locations")

FIELDS = ("name", "address", "url", "phone", "email", "lat", "long", "group")


def root():
    return current_app.config["COMMUNITY_DIR"]


def groups() -> list[dict]:
    return [{"folder": name, "title": store.read(root(), name)["title"]} for name in store.folders(root())]


def page(template: str, **context):
    return render_template(template, groups=groups(), osm_url=venues.osm_url, **context)


def venue_or_404(name: str) -> dict:
    venue = venues.find(root(), name)
    if venue is None:
        abort(404)
    return venue


@bp.get("/")
def index():
    everything = venues.scan(root())
    query = request.args.get("q", "").strip()
    group = request.args.get("group", "").strip()
    return page(
        "locations/list.html",
        rows=venues.filter_rows(everything, query, group),
        total=len(everything),
        query=query,
        group=group,
    )


@bp.route("/new", methods=["GET", "POST"])
def create():
    values = {field: "" for field in FIELDS}
    values["group"] = request.args.get("group", "")
    if request.method == "POST":
        values = {field: request.form.get(field, "") for field in FIELDS}
        try:
            name = venues.save(root(), current_app.config["DOCS_DIR"], values, None)
        except venues.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Added {name}.", "ok")
            return redirect(url_for("locations.index"))
    return page("locations/form.html", values=values, original=None, map_url=venues.map_url(values["lat"], values["long"]))


@bp.route("/<path:name>/edit", methods=["GET", "POST"])
def edit(name: str):
    original = venue_or_404(name)
    values = {field: str(original.get(field) if original.get(field) is not None else "") for field in FIELDS}
    values["name"], values["group"] = original["name"], original["group"]
    if request.method == "POST":
        values = {field: request.form.get(field, "") for field in FIELDS}
        try:
            saved = venues.save(root(), current_app.config["DOCS_DIR"], values, original)
        except venues.ValidationError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Saved {saved}.", "ok")
            return redirect(url_for("locations.index"))
    return page("locations/form.html", values=values, original=original, map_url=venues.map_url(values["lat"], values["long"]))


@bp.post("/<path:name>/delete")
def delete(name: str):
    venue = venue_or_404(name)
    try:
        venues.delete(root(), current_app.config["DOCS_DIR"], venue)
    except venues.ValidationError as exc:
        flash(str(exc), "error")
        return redirect(url_for("locations.edit", name=name))
    flash(f"Deleted {venue['name']}.", "ok")
    return redirect(url_for("locations.index"))

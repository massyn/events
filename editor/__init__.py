"""A small Flask app for editing the YAML under community/."""

from pathlib import Path

from flask import Flask
from flask_wtf.csrf import CSRFProtect
from jinja2 import ChoiceLoader, FileSystemLoader

from editor.communities import bp as communities_bp
from editor.events import bp as events_bp
from editor.locations import bp as locations_bp

csrf = CSRFProtect()


def create_app(config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)
    # The editor reuses the site's icons and stylesheet so both look the same.
    app.jinja_loader = ChoiceLoader([app.jinja_loader, FileSystemLoader(app.config["SITE_TEMPLATES_DIR"])])
    csrf.init_app(app)
    app.register_blueprint(communities_bp)
    app.register_blueprint(locations_bp)
    app.register_blueprint(events_bp)
    return app

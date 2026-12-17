import os
import sys
from datetime import timedelta

import flask
import sentry_sdk
from flask_mail import Mail
from flask_migrate import Migrate
from flask_security import Security
from flask_wtf.csrf import CSRFProtect
from sentry_sdk.scrubber import DEFAULT_DENYLIST, EventScrubber
from werkzeug.middleware.proxy_fix import ProxyFix

from art12 import headers
from art12.admin import admin_register
from art12.assets import assets_env
from art12.forms import LoginForm
from art12.health import HealthCheckMiddleware
from art12.limiter import limiter, account_rate_limit
from art12 import models
from art12.definitions import TREND_CLASSES
from art12.models import db
from art12.urls import views
from art12.wiki import wiki
from art12.factsheet import factsheet
from art12.common import common, HOMEPAGE_VIEW_NAME
from art12.utils import inject_static_file, sanitize_html
from art12.factsheet import factsheet_manager
from art12.management.import_greece import import_greece
from art12.management.generate_lu_data_bird import generate_lu_data_bird
from art12.management.check_factsheets_urls import check_factsheets_urls
from art12.management.generate_wiki_trail import generate_wiki_trail
from art12.management.import_new_data import import_new_data
from art12.management.import_new_data_v2 import import_new_data_v2
from art12.management.import_new_wiki_data import import_new_wiki_data
from art12.management.generate_new_period import generate_new_period
from art12.management.import_audit_trail_2026 import import_audit_trail_2026  # noqa: F401

from eea_integration.auth.script import user_manager, role_manager
from eea_integration.layout import layout
from eea_integration.auth import UserDatastore, Auth
from eea_integration.auth.security import login_manager

security_ext = Security(
    datastore=UserDatastore(
        models.db,
        models.RegisteredUser,
        models.Role,
    ),
)
csrf = CSRFProtect()

DEFAULT_CONFIG = {
    "WTF_CSRF_ENABLED": True,
    # The proxy sends "Referrer-Policy: no-referrer", so browsers never send the
    # Referer header that Flask-WTF checks on HTTPS; the CSRF token is still checked.
    "WTF_CSRF_SSL_STRICT": False,
    "PDF_DESTINATION": ".",
    "DEFAULT_PERIOD": 3,
}

# placeholders found in example settings files, never valid keys
WEAK_SECRET_KEYS = {"", "secret", "secret is secret", "changeme", "change-me"}
# form fields with passwords, missing from Sentry's default list
SENTRY_EXTRA_DENYLIST = [
    "new_password",
    "new_password_confirm",
    "password_confirm",
    "csrf_token",
]
# Flask-Security views that send emails or create accounts
ACCOUNT_ENDPOINTS = ("auth.register_local", "security.forgot_password")


def create_app(config={}, testing=False):
    app = flask.Flask(__name__, instance_relative_config=True)
    app.config.update(DEFAULT_CONFIG)
    if testing:
        app.testing = True
        app.config.from_pyfile("test_settings.py", silent=True)
    else:
        app.config.from_pyfile("settings.py", silent=True)
    app.config.update(config)
    if not app.testing:
        check_secret_key(app)
    csrf.init_app(app)
    headers.init_app(app)
    app.permanent_session_lifetime = timedelta(
        hours=app.config.get("SESSION_LIFETIME_HOURS", 12)
    )
    # the session cookie expires after SESSION_LIFETIME_HOURS without activity
    app.before_request(make_session_permanent)
    limiter.init_app(app)
    app.register_error_handler(429, rate_limited)
    create_cli_commands(app)
    assets_env.init_app(app)

    db.init_app(app)
    admin_register(app)
    MIGRATION_DIR = os.path.join("art12", "migrations")
    migrate = Migrate()
    migrate.init_app(app, db, directory=MIGRATION_DIR)

    app.register_blueprint(common)
    app.register_blueprint(views)
    app.register_blueprint(layout)
    app.register_blueprint(wiki)
    app.register_blueprint(factsheet)
    login_manager.init_app(app)
    login_manager.login_view = "login"
    app.add_template_global(inject_static_file)
    app.add_template_filter(sanitize_html)

    app.jinja_env.globals["TREND_CLASSES"] = TREND_CLASSES
    app.jinja_env.globals["SCRIPT_NAME"] = app.config.get("SCRIPT_NAME", "/article12")
    app.jinja_env.globals["EEA_PASSWORD_RESET"] = app.config.get("EEA_PASSWORD_RESET")

    if not app.testing:
        auth_ext = Auth(
            models=models, security_ext=security_ext, homepage=HOMEPAGE_VIEW_NAME
        )
        auth_ext.init_app(app)
        limit_account_views(app)
    Mail().init_app(app)

    if app.config.get("SENTRY_DSN"):
        sentry_sdk.init(
            dsn=app.config.get("SENTRY_DSN"),
            # no cookies, IP addresses or user details; the form fields with
            # passwords are scrubbed
            send_default_pii=False,
            event_scrubber=EventScrubber(
                denylist=DEFAULT_DENYLIST + SENTRY_EXTRA_DENYLIST, recursive=True
            ),
            environment=app.config.get("SENTRY_ENVIRONMENT", "production"),
        )

    url_prefix = app.config.get("URL_PREFIX")
    if url_prefix:
        app.wsgi_app = create_url_prefix_middleware(app.wsgi_app, url_prefix)

    proxy_for = app.config.get("PROXY_FIX_X_FOR", 0)
    proxy_proto = app.config.get("PROXY_FIX_X_PROTO", 0)
    if proxy_for or proxy_proto:
        # The real client IP (login rate limits) and scheme (https redirects and
        # links in emails, secure cookies) from the ingress' X-Forwarded-* headers
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_for, x_proto=proxy_proto)

    # outermost: answers before the proxy/prefix handling and the app
    app.wsgi_app = HealthCheckMiddleware(app.wsgi_app)

    return app


def check_secret_key(app):
    """The secret key signs the session cookies and the password reset links."""
    key = app.config.get("SECRET_KEY") or ""
    if key in WEAK_SECRET_KEYS and not app.debug:
        raise RuntimeError("SECRET_KEY is not set (or is an example value)")
    if len(key) < 32 and not app.debug:
        print("WARNING: SECRET_KEY is shorter than 32 characters", file=sys.stderr)


def make_session_permanent():
    flask.session.permanent = True


def limit_account_views(app):
    """Rate limit the POSTs of the views that create accounts or send emails
    (registration, forgot password)."""
    for endpoint in ACCOUNT_ENDPOINTS:
        view = app.view_functions.get(endpoint)
        if view is not None:
            app.view_functions[endpoint] = limiter.limit(
                account_rate_limit, methods=["POST"]
            )(view)


def rate_limited(error):
    if flask.request.endpoint == "views.login":
        flask.flash(
            "Too many login attempts. Please wait a few minutes and try again.",
            "danger",
        )
        return flask.render_template("login.html", form=LoginForm()), 429
    message = "Too many requests. Please wait a few minutes and try again."
    return flask.render_template("message.html", message=message), 429


def create_url_prefix_middleware(wsgi_app, url_prefix):
    def middleware(environ, start_response):
        path_info = environ["PATH_INFO"]
        if path_info.startswith(url_prefix):
            environ["PATH_INFO"] = path_info[len(url_prefix) :]  # noqa: E203
            environ["SCRIPT_NAME"] += url_prefix
        return wsgi_app(environ, start_response)

    return middleware


def create_cli_commands(app):
    app.cli.add_command(user_manager)
    app.cli.add_command(import_greece)
    app.cli.add_command(generate_new_period)
    app.cli.add_command(import_new_data)
    app.cli.add_command(import_new_data_v2)
    app.cli.add_command(import_new_wiki_data)
    app.cli.add_command(generate_lu_data_bird)
    app.cli.add_command(check_factsheets_urls)
    app.cli.add_command(generate_wiki_trail)
    app.cli.add_command(role_manager)
    app.cli.add_command(factsheet_manager)

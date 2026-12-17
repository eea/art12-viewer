import flask
import ldap
import pytest
from flask_security.utils import encrypt_password
from mock import patch

from art12 import models
from art12.admin import escape_formula
from art12.app import check_secret_key
from art12.headers import sentry_csp_report_uri
from art12.utils import sanitize_html
from testsuite.conftest import create_user
from testsuite.factories import DatasetFactory


@pytest.fixture(autouse=True)
def _auth(plone_auth):
    """The auth extension (as in production), for every test here."""


def force_login(client, user_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = f"{user_id}_fs"
        sess["_fresh"] = True


def _login(client, username, password):
    page = client.get(flask.url_for("views.login"))
    page.form["username"] = username
    page.form["password"] = password
    return page.form.submit()


def _set_password(user_id, password, is_ldap=False):
    user = models.db.session.get(models.RegisteredUser, user_id)
    user.password = encrypt_password(password)
    user.is_ldap = is_ldap
    models.db.session.commit()


def _logged_in_as(client):
    # The tests keep one app context for all the requests (in production each
    # request has its own): forget the user Flask-Login loaded before.
    flask.g.pop("_login_user", None)
    response = client.get(flask.url_for("views.homepage"))
    return response.text


# --- headers ---


def test_security_headers(app, client):
    response = client.get(flask.url_for("views.login"))
    csp = response.headers["Content-Security-Policy"]
    assert "script-src 'self' 'nonce-" in csp
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'self'" in csp
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert "camera=()" in response.headers["Permissions-Policy"]
    assert response.headers["Cache-Control"] == "no-store"


def test_no_inline_event_handlers_or_scripts(app, client):
    DatasetFactory(id=3)
    create_user("foo")
    force_login(client, "foo")
    page = client.get(flask.url_for("views.summary")).text
    assert "onclick=" not in page
    assert "<script>" not in page


def test_hsts_only_when_configured(app, client):
    app.config["HSTS_SECONDS"] = 300
    response = client.get(flask.url_for("views.login"), extra_environ={"wsgi.url_scheme": "https"})
    assert response.headers["Strict-Transport-Security"] == "max-age=300"
    app.config["HSTS_SECONDS"] = 0
    response = client.get(flask.url_for("views.login"), extra_environ={"wsgi.url_scheme": "https"})
    assert "Strict-Transport-Security" not in response.headers


def test_nul_byte_is_a_bad_request(app, client):
    DatasetFactory(id=4)
    response = client.get(
        flask.url_for("views.report"),
        params={"period": "4", "country": "x\x00"},
        expect_errors=True,
    )
    assert response.status_code == 400


def test_sentry_csp_report_uri():
    assert (
        sentry_csp_report_uri("https://key@sentry.example.com/42")
        == "https://sentry.example.com/api/42/security/?sentry_key=key"
    )
    assert sentry_csp_report_uri("not a dsn") is None


def test_healthz_answers_without_the_app(app):
    client = app.test_client()
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.data == b"ok"


# --- configuration ---


@pytest.mark.parametrize("key", ["", "secret", "secret is secret"])
def test_weak_secret_key_refused(key):
    app = flask.Flask(__name__)
    app.config["SECRET_KEY"] = key
    with pytest.raises(RuntimeError):
        check_secret_key(app)


def test_weak_secret_key_allowed_in_debug():
    app = flask.Flask(__name__)
    app.debug = True
    app.config["SECRET_KEY"] = "secret"
    check_secret_key(app)


def test_admin_upload_removed(app, client):
    create_user("ze_admin", ["admin"])
    force_login(client, "ze_admin")
    response = client.get("/admin/file_upload/", expect_errors=True)
    assert response.status_code == 404


def test_auth_debug_removed(app, client):
    assert client.get("/auth/debug", expect_errors=True).status_code == 404


@pytest.mark.parametrize(
    "value, expected",
    [
        ("=HYPERLINK(1)", "'=HYPERLINK(1)"),
        ("+cmd", "'+cmd"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("-12.5", "-12.5"),
        ("+3", "+3"),
        ("Bird", "Bird"),
        (12, 12),
        (None, None),
    ],
)
def test_export_formula_escaping(value, expected):
    assert escape_formula(value) == expected


# --- login, logout, sessions ---


def test_logout_needs_a_post(app, client):
    create_user("foo")
    force_login(client, "foo")
    page = client.get(flask.url_for("views.logout"))
    assert page.status_code == 200
    assert "Do you want to log out?" in page.text
    assert "You are logged in as" in _logged_in_as(client)
    page.form.submit()
    assert "You are logged in as" not in _logged_in_as(client)


def test_logout_post_needs_the_csrf_token(app, client):
    create_user("foo")
    force_login(client, "foo")
    response = client.post(flask.url_for("views.logout"), expect_errors=True)
    assert response.status_code == 400
    assert "You are logged in as" in _logged_in_as(client)


def test_header_logout_link_is_a_post_link(app, client):
    create_user("foo")
    force_login(client, "foo")
    page = client.get(flask.url_for("views.homepage"))
    assert 'class="post-link"' in page.text
    assert 'name="csrf-token"' in page.text


def test_session_holds_fs_uniquifier_not_the_user_id(app, client):
    create_user("foo")
    with client.session_transaction() as sess:
        sess["_user_id"] = "foo"
    assert "You are logged in as" not in _logged_in_as(client)


def test_password_change_ends_other_sessions(app, client):
    create_user("foo")
    _set_password("foo", "old-p455w4rd")
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.fs_uniquifier = "foo_fs"
    models.db.session.commit()
    force_login(client, "foo")
    assert "You are logged in as" in _logged_in_as(client)

    user.password = encrypt_password("new-p455w4rd")
    models.db.session.commit()
    assert user.fs_uniquifier != "foo_fs"
    assert "You are logged in as" not in _logged_in_as(client)


def test_deactivated_user_is_logged_out(app, client):
    create_user("foo")
    force_login(client, "foo")
    assert "You are logged in as" in _logged_in_as(client)
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.active = False
    models.db.session.commit()
    assert "You are logged in as" not in _logged_in_as(client)


@patch("art12.models.get_ldap_connection")
def test_deactivated_local_user_cannot_log_in(ldap_conn, app, client):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    create_user("foo")
    _set_password("foo", "p455w4rd")
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.active = False
    models.db.session.commit()
    response = _login(client, "foo", "p455w4rd")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text


@patch("art12.models.get_ldap_connection")
def test_deactivated_eionet_user_cannot_log_in(ldap_conn, app, client):
    create_user("foo")
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.is_ldap = True
    user.active = False
    models.db.session.commit()
    response = _login(client, "foo", "eionet-password")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text


@patch("art12.models.get_ldap_connection")
def test_eionet_password_does_not_open_a_local_account(ldap_conn, app, client):
    # the LDAP bind succeeds: "foo" is also an EIONET user, somebody else
    create_user("foo")
    _set_password("foo", "local-p455w4rd")
    response = _login(client, "foo", "eionet-password")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text
    # the account's own password still works
    response = _login(client, "foo", "local-p455w4rd")
    assert response.status_code == 302


# --- XSS ---


def test_sanitize_html():
    dirty = (
        '<p class="delete-btn" onclick="x()">Hi <b>there</b>'
        '<script>alert(1)</script><a href="javascript:x()">l</a>'
        '<img src=x onerror=alert(1)></p>'
    )
    clean = sanitize_html(dirty)
    assert "<b>there</b>" in clean
    assert "script" not in clean
    assert "onclick" not in clean
    assert "onerror" not in clean
    assert "javascript" not in clean
    assert "class=" not in clean


def test_audit_trail_html_is_sanitized(app, client):
    dataset = DatasetFactory(id=4, public_can_view_assessments=True)
    wiki = models.WikiTrail(speciescode="A001", dataset=dataset)
    models.db.session.add(wiki)
    models.db.session.add(
        models.WikiTrailChange(
            wiki=wiki,
            body="<b>ok</b><script>alert(1)</script><img src=x onerror=alert(2)>",
            editor="x",
            active=True,
            dataset=dataset,
        )
    )
    models.db.session.commit()
    response = client.get(
        flask.url_for("wiki.audittrail"), params={"period": 4, "subject": "A001"}
    )
    assert "<b>ok</b>" in response.text
    assert "alert(1)" not in response.text
    assert "onerror" not in response.text


def test_audit_trail_2013_2018_line_breaks(app, client):
    dataset = DatasetFactory(id=3, public_can_view_assessments=True)
    wiki = models.WikiTrail(speciescode="A001", dataset=dataset)
    models.db.session.add(wiki)
    models.db.session.add(
        models.WikiTrailChange(
            wiki=wiki, body="line 1\nline 2", editor="x", active=True, dataset=dataset
        )
    )
    models.db.session.commit()
    response = client.get(
        flask.url_for("wiki.audittrail"), params={"period": 3, "subject": "A001"}
    )
    assert "line 1<br>line 2" in response.text


def test_report_does_not_show_unknown_country(app, client):
    DatasetFactory(id=4)
    response = client.get(
        flask.url_for("views.report"),
        params={"period": "4", "country": "<b>C:\\Windows\\win.ini</b>"},
    )
    assert response.status_code == 200
    assert "win.ini" not in response.text


def test_eu_map_rejects_paths(app, client):
    response = client.get(
        flask.url_for("views.eu_map"),
        params={"speciescode": "../../etc/x", "suffix": "breeding"},
        expect_errors=True,
    )
    assert response.status_code == 404
    response = client.get(
        flask.url_for("views.eu_map"),
        params={"speciescode": "A001", "suffix": "../x"},
        expect_errors=True,
    )
    assert response.status_code == 404


def test_factsheet_rejects_invalid_species_code(app, client):
    response = client.get(
        flask.url_for("factsheet.factsheet"),
        params={"subject": "A001' OR '1'='1", "period": 3},
        expect_errors=True,
    )
    assert response.status_code == 404


def test_login_password_not_remembered(app, client):
    page = client.get(flask.url_for("views.login"))
    assert 'autocomplete="off"' in page.text


def test_datasheet_is_read_only(app, client):
    DatasetFactory(id=4)
    response = client.post(
        flask.url_for("wiki.datasheet", period=4, subject="A001"), expect_errors=True
    )
    assert response.status_code == 405

import flask
import ldap
from flask_security.utils import encrypt_password
from mock import patch

from art12 import models
from art12.factsheet import format_info, format_subpopulation

from testsuite.conftest import create_user


def _login(client, username, password):
    page = client.get(flask.url_for("views.login"))
    page.form["username"] = username
    page.form["password"] = password
    return page.form.submit()


def _set_password(user_id, password, is_ldap):
    user = models.db.session.get(models.RegisteredUser, user_id)
    user.password = encrypt_password(password)
    user.is_ldap = is_ldap
    models.db.session.commit()


@patch("art12.models.get_ldap_connection")
def test_login_rejects_empty_password(ldap_conn, app, client):
    create_user("foo")
    response = _login(client, "foo", "")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text
    assert not ldap_conn.called


@patch("art12.models.get_ldap_connection")
def test_login_escapes_ldap_dn(ldap_conn, app, client):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    _login(client, "foo,ou=Admins", "secret")
    user_dn = ldap_conn.return_value.simple_bind_s.call_args[0][0]
    assert user_dn == "uid=foo\\,ou\\=Admins,ou=Users,o=EIONET,l=Europe"


@patch("art12.models.get_ldap_connection")
def test_login_local_user_falls_back_to_local_password(
    ldap_conn, app, plone_auth, client
):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    create_user("foo")
    _set_password("foo", "p455w4rd", is_ldap=False)
    response = _login(client, "foo", "p455w4rd")
    assert response.status_code == 302
    assert "You have successfully logged in." in response.follow().text


@patch("art12.models.get_ldap_connection")
def test_login_ldap_user_cannot_use_stale_local_password(
    ldap_conn, app, plone_auth, client
):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    create_user("foo")
    _set_password("foo", "old_eionet_password", is_ldap=True)
    response = _login(client, "foo", "old_eionet_password")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text


@patch("art12.models.get_ldap_connection")
def test_login_upgrades_legacy_sha1_hash_to_argon2(
    ldap_conn, app, plone_auth, client
):
    from passlib.hash import ldap_salted_sha1

    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    create_user("foo")
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.password = ldap_salted_sha1.hash("p455w4rd")
    user.is_ldap = False
    models.db.session.commit()

    response = _login(client, "foo", "p455w4rd")
    assert response.status_code == 302

    user = models.db.session.get(models.RegisteredUser, "foo")
    assert user.password.startswith("$argon2")
    # and the upgraded hash keeps working
    client.get(flask.url_for("views.logout")).form.submit()
    assert _login(client, "foo", "p455w4rd").status_code == 302


def test_new_passwords_are_hashed_with_argon2(app, plone_auth):
    assert encrypt_password("p455w4rd").startswith("$argon2")


@patch("art12.models.get_ldap_connection")
def test_login_corrupt_local_hash_fails_cleanly(ldap_conn, app, plone_auth, client):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    create_user("foo")
    user = models.db.session.get(models.RegisteredUser, "foo")
    user.password = "not-a-hash"
    models.db.session.commit()
    response = _login(client, "foo", "whatever")
    assert response.status_code == 200
    assert "Invalid username or password" in response.text


@patch("art12.models.get_ldap_connection")
def test_new_eionet_user_has_no_local_password(
    ldap_conn, app, plone_auth, client, ldap_user_info
):
    ldap_user_info["foo"] = {
        "full_name": "Foo Bar",
        "organisation": "EEA",
        "job_title": "Expert",
        "email": "foo@example.com",
    }
    response = _login(client, "foo", "eionet_password")
    assert response.status_code == 302
    user = models.db.session.get(models.RegisteredUser, "foo")
    assert user.is_ldap
    assert user.password is None
    assert user.name == "Foo Bar"


@patch("art12.models.get_ldap_connection")
def test_login_ldap_down_local_user_can_still_log_in(
    ldap_conn, app, plone_auth, client
):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.SERVER_DOWN
    create_user("foo")
    _set_password("foo", "p455w4rd", is_ldap=False)
    response = _login(client, "foo", "p455w4rd")
    assert response.status_code == 302


@patch("art12.models.get_ldap_connection")
def test_login_ldap_down_shows_message(ldap_conn, app, plone_auth, client):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.TIMEOUT
    response = _login(client, "eionet_user", "secret")
    assert response.status_code == 200
    assert "temporarily unavailable" in response.text


def test_ldap_connection_has_timeouts(app):
    from art12.models import get_ldap_connection

    app.config.update(
        EEA_LDAP_PROTOCOL="ldap",
        EEA_LDAP_SERVER="localhost",
        EEA_LDAP_PORT="389",
        EEA_LDAP_TIMEOUT=7,
    )
    conn = get_ldap_connection()
    assert conn.get_option(ldap.OPT_NETWORK_TIMEOUT) == 7
    assert conn.get_option(ldap.OPT_TIMEOUT) == 7


@patch("art12.models.get_ldap_connection")
def test_login_is_rate_limited(ldap_conn, app, client):
    ldap_conn.return_value.simple_bind_s.side_effect = ldap.INVALID_CREDENTIALS
    app.config["LOGIN_RATE_LIMIT"] = "3 per minute"
    for _ in range(3):
        assert _login(client, "nobody", "wrong").status_code == 200
    page = client.get(flask.url_for("views.login"))  # GET is not limited
    page.form["username"] = "nobody"
    page.form["password"] = "wrong"
    response = page.form.submit(expect_errors=True)
    assert response.status_code == 429
    assert "Too many login attempts" in response.text


def test_format_info_escapes_html():
    value = format_info("<script>alert(1)</script>|second line")
    assert value == "&lt;script&gt;alert(1)&lt;/script&gt;<br>second line"


def test_format_subpopulation_escapes_html():
    value = format_subpopulation("<b>x</b> [all others]")
    assert value == "<i>&lt;b&gt;x&lt;/b&gt; </i>[</i>all others<i>]<i></i>"

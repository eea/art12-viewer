"""Pages and commands not covered by the other modules: the user/role CLI,
the admin user pages, registration, the data sheet/audit trail popups, the
progress and report filters, the app wiring."""

import flask
import pytest
from mock import patch

from art12 import models
from art12.app import (
    create_url_prefix_middleware,
    limit_account_views,
    rate_limited,
)
from testsuite.conftest import create_user
from testsuite.factories import (
    DatasetFactory,
    EtcBirdsEuFactory,
    EtcDataBirdFactory,
    LuDataBirdFactory,
)


@pytest.fixture(autouse=True)
def _auth(plone_auth):
    """The auth extension (as in production), for every test here."""


def force_login(client, user_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = f"{user_id}_fs"
        sess["_fresh"] = True


# --- command line ---


def test_user_commands(app):
    create_user("foo", ["admin"], name="Foo")
    runner = app.test_cli_runner()

    result = runner.invoke(args=["user", "ls"])
    assert "foo <foo@example.com>" in result.output

    result = runner.invoke(args=["user", "info", "foo"])
    assert "name: Foo" in result.output
    assert "roles: ['admin']" in result.output

    result = runner.invoke(args=["user", "deactivate", "foo"])
    assert "has been deactivated" in result.output
    assert not models.db.session.get(models.RegisteredUser, "foo").active

    result = runner.invoke(args=["user", "activate", "foo"])
    assert "has been activated" in result.output
    assert models.db.session.get(models.RegisteredUser, "foo").active


def test_user_reset_password_command(app):
    create_user("foo")
    runner = app.test_cli_runner()
    with patch("getpass.getpass", return_value="n3w-p455w4rd"):
        result = runner.invoke(args=["user", "reset-password", "foo"])
    assert "password for foo has been changed" in result.output
    user = models.db.session.get(models.RegisteredUser, "foo")
    assert user.password.startswith("$argon2")


def test_user_reset_password_command_refuses_eionet_users(app):
    user = create_user("foo")
    user.is_ldap = True
    models.db.session.commit()
    result = app.test_cli_runner().invoke(args=["user", "reset-password", "foo"])
    assert "Can't change password for EIONET users" in result.output


def test_user_remove_command(app):
    create_user("foo")
    app.test_cli_runner().invoke(args=["user", "remove", "foo"])
    assert models.db.session.get(models.RegisteredUser, "foo") is None


def test_role_commands(app):
    create_user("foo", ["etc"])
    runner = app.test_cli_runner()
    assert "etc: European topic center" in runner.invoke(args=["role", "ls"]).output
    assert "foo <foo@example.com>" in runner.invoke(args=["role", "members", "etc"]).output
    assert "No such role" in runner.invoke(args=["role", "members", "nope"]).output


# --- admin user pages ---


def test_admin_deletes_user(app, client):
    create_user("ze_admin", ["admin"])
    create_user("foo")
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("auth.admin_user", user_id="foo"))
    page.form.submit("btn", value="delete").follow()
    assert models.db.session.get(models.RegisteredUser, "foo") is None


def test_admin_resets_local_password(app, client):
    create_user("ze_admin", ["admin"])
    create_user("foo")
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("auth.admin_user_reset_password", user_id="foo"))
    page.form["password"] = "n3w-p455w4rd!"
    page.form["password_confirm"] = "n3w-p455w4rd!"
    result = page.form.submit()
    assert "has been reset successfully" in result.text
    user = models.db.session.get(models.RegisteredUser, "foo")
    assert user.password.startswith("$argon2")


def test_admin_cannot_reset_eionet_password(app, client):
    create_user("ze_admin", ["admin"])
    user = create_user("foo")
    user.is_ldap = True
    models.db.session.commit()
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("auth.admin_user_reset_password", user_id="foo"))
    assert "can be changed only from the EIONET website" in page.text


def test_admin_create_ldap_unknown_user(app, client, ldap_user_info):
    create_user("ze_admin", ["admin"])
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("auth.admin_create_ldap"))
    page.form["user_id"] = "nobody"
    result = page.form.submit("_fields_from_ldap").follow()
    assert "not found in Eionet" in result.text


def test_admin_create_ldap_existing_user(app, client, ldap_user_info):
    create_user("ze_admin", ["admin"])
    create_user("foo")
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("auth.admin_create_ldap"))
    page.form["user_id"] = "foo"
    result = page.form.submit("_fields_from_ldap").follow()
    assert "already registered" in result.text


def test_users_page_forbidden_to_others(app, client):
    create_user("foo")
    force_login(client, "foo")
    page = client.get(flask.url_for("auth.users"), expect_errors=True)
    assert page.status_code == 403


def test_register_local(app, client, outbox, ldap_user_info):
    page = client.get(flask.url_for("auth.register_local"))
    page.form["id"] = "newbie"
    page.form["email"] = "newbie@example.com"
    page.form["password"] = "p455w4rd-n3wb1e"
    page.form["name"] = "New Bie"
    page.form.submit()
    user = models.db.session.get(models.RegisteredUser, "newbie")
    assert user is not None
    # active only after the email address is confirmed
    assert not user.active
    assert [r.name for r in user.roles] == ["stakeholder"]


def test_register_local_name_taken_in_eionet(app, client, ldap_user_info):
    ldap_user_info["taken"] = {"full_name": "Someone"}
    page = client.get(flask.url_for("auth.register_local"))
    page.form["id"] = "taken"
    page.form["email"] = "taken@example.com"
    page.form["password"] = "p455w4rd-n3wb1e"
    page.form["name"] = "Taken"
    result = page.form.submit()
    assert "already exists in the EIONET database" in result.text


def test_register_ldap_needs_an_eionet_login(app, client):
    page = client.get(flask.url_for("auth.register_ldap"))
    assert "First log into your EIONET account" in page.text


def test_change_password_anonymous(app, client):
    page = client.get(flask.url_for("auth.change_password"))
    assert "You must log in" in page.text


def test_me_page(app, client):
    create_user("foo")
    force_login(client, "foo")
    assert client.get(flask.url_for("auth.me")).status_code == 200


# --- account pages ---


def test_change_details(app, client):
    create_user("foo")
    force_login(client, "foo")
    page = client.get(flask.url_for("common.change_details"))
    page.form["institution"] = "EEA"
    page.form["qualification"] = "Ornithologist"
    result = page.form.submit()
    assert "Details updated successfully!" in result.text
    user = models.db.session.get(models.RegisteredUser, "foo")
    assert user.institution == "EEA"


def test_change_details_anonymous(app, client):
    result = client.get(flask.url_for("common.change_details")).follow()
    assert "You need to login" in result.text


def test_config_page(app, client):
    DatasetFactory(id=3, name="2013-2018")
    DatasetFactory(id=4, name="2019-2024")
    create_user("ze_admin", ["admin"])
    force_login(client, "ze_admin")
    page = client.get(flask.url_for("common.config"))
    page.form["default_dataset_id"] = "4"
    page.form["default_public_dataset_id"] = "3"
    result = page.form.submit().follow()
    assert "Configuration updated successfully." in result.text
    config = models.Config.query.one()
    assert (config.default_dataset_id, config.default_public_dataset_id) == (4, 3)


def test_config_page_admins_only(app, client):
    create_user("foo")
    force_login(client, "foo")
    assert client.get(flask.url_for("common.config"), expect_errors=True).status_code == 403


def test_login_page_when_logged_in(app, client):
    create_user("foo")
    force_login(client, "foo")
    result = client.get(flask.url_for("views.login")).follow()
    assert "You are already logged in." in result.text


# --- data sheet info and audit trail ---


def test_datasheet(app, client):
    dataset = DatasetFactory(id=4, public_can_view_assessments=True)
    wiki = models.Wiki(id=1, speciescode="A085", dataset=dataset)
    models.db.session.add(wiki)
    models.db.session.add(
        models.WikiChange(
            wiki=wiki, body="<p>About <em>A085</em></p>", editor="x", active=True,
            dataset=dataset,
        )
    )
    models.db.session.commit()
    page = client.get(
        flask.url_for("wiki.datasheet"), params={"period": 4, "subject": "A085"}
    )
    assert "<p>About <em>A085</em></p>" in page.text
    assert "Data Sheet Info" in page.text


def test_datasheet_by_species_name_and_sub_specific_unit(app, client):
    dataset = DatasetFactory(id=3)
    EtcDataBirdFactory(dataset=dataset, speciesname="Accipiter gentilis", speciescode="A085")
    models.db.session.add(models.Wiki(id=1, speciescode="A085-B", dataset=dataset))
    models.db.session.commit()
    page = client.get(
        flask.url_for("wiki.datasheet"),
        params={"period": 3, "subject": "Accipiter gentilis", "reported_name": "A085-B"},
    )
    assert page.status_code == 200


def test_datasheet_bad_period(app, client):
    page = client.get(
        flask.url_for("wiki.datasheet"),
        params={"period": "x", "subject": "A085"},
        expect_errors=True,
    )
    assert page.status_code == 404
    page = client.get(
        flask.url_for("wiki.datasheet"), params={"subject": "A085"}, expect_errors=True
    )
    assert page.status_code == 404


def _audit_trail(dataset, speciescode, body, reported_name_code=None):
    wiki = models.WikiTrail(
        speciescode=speciescode, dataset=dataset, reported_name_code=reported_name_code
    )
    models.db.session.add(wiki)
    models.db.session.add(
        models.WikiTrailChange(
            wiki=wiki, body=body, editor="x", active=True, dataset=dataset
        )
    )
    models.db.session.commit()


def test_audit_trail_2013_2018_sub_specific_units(app, client):
    dataset = DatasetFactory(id=3)
    _audit_trail(dataset, "A085", "unit B", reported_name_code="A085-B")
    _audit_trail(dataset, "A085", "unit C", reported_name_code="A085-C")
    url = flask.url_for("wiki.audittrail")
    page = client.get(url, params={"period": 3, "subject": "A085"})
    assert "only available at subspecific level" in page.text
    page = client.get(
        url, params={"period": 3, "subject": "A085", "reported_name": "A085-C"}
    )
    assert "unit C" in page.text
    assert "unit B" not in page.text


def test_audit_trail_bad_period(app, client):
    page = client.get(
        flask.url_for("wiki.audittrail"),
        params={"period": "x", "subject": "A085"},
        expect_errors=True,
    )
    assert page.status_code == 404


# --- progress, report, summary ---


@pytest.mark.parametrize("conclusion", ["bs", "stbp", "ltbp", "stwp", "ltwp"])
def test_progress_conclusion_types(app, client, conclusion):
    dataset = DatasetFactory(id=3)
    EtcBirdsEuFactory(dataset=dataset)
    LuDataBirdFactory(dataset=dataset, speciescode="2222", speciesname="Other")
    models.db.session.commit()
    page = client.get(
        flask.url_for("views.progress"), params={"period": 3, "conclusion": conclusion}
    )
    assert page.status_code == 200


def test_progress_unknown_conclusion(app, client):
    DatasetFactory(id=3)
    page = client.get(
        flask.url_for("views.progress"),
        params={"period": 3, "conclusion": "nope"},
        expect_errors=True,
    )
    assert page.status_code == 404


def test_report_2019_2024(app, client):
    dataset = DatasetFactory(id=4)
    EtcDataBirdFactory(dataset=dataset, country="AT")
    models.db.session.commit()
    page = client.get(flask.url_for("views.report"), params={"period": 4, "country": "AT"})
    assert page.status_code == 200
    assert "Species name 1" in page.text


@pytest.mark.parametrize(
    "endpoint",
    ["views.filter_form", "views.filter_form_reported_name", "views.filter_form_countries"],
)
def test_filter_forms_bad_dataset(app, client, endpoint):
    page = client.get(flask.url_for(endpoint), params={"dataset_id": "x"}, expect_errors=True)
    assert page.status_code == 404


@pytest.mark.parametrize("period", ["x", "999"])
def test_bad_period_is_404(app, client, period):
    DatasetFactory(id=3)
    page = client.get(
        flask.url_for("views.summary"), params={"period": period}, expect_errors=True
    )
    assert page.status_code == 404


@patch("art12.views.get_factsheet_url", return_value="")
def test_summary_several_sub_specific_units_no_map(url, app, client):
    dataset = DatasetFactory(id=3, species_map_url="https://maps/?l={},{}")
    LuDataBirdFactory(dataset=dataset, speciescode="A085", speciesname="Accipiter")
    for code in ("A085-B", "A085-C"):
        EtcDataBirdFactory(
            dataset=dataset,
            speciescode=code,
            reported_name=code,
            assessment_speciesname="Accipiter",
        )
    models.db.session.commit()
    page = client.get(
        flask.url_for("views.summary"), params={"period": 3, "subject": "Accipiter"}
    )
    assert page.status_code == 200
    assert "js-show-map" not in page.text
    page = client.get(
        flask.url_for("views.summary"),
        params={"period": 3, "subject": "Accipiter", "reported_name": "A085-B"},
    )
    assert "js-show-map" in page.text


@patch("art12.views.get_factsheet_url", return_value="")
def test_summary_sensitive_species(url, app, client):
    dataset = DatasetFactory(id=1, species_map_url="https://maps/?l={},{}")
    LuDataBirdFactory(dataset=dataset, speciescode="A085", speciesname="Accipiter")
    models.db.session.add(
        models.LuRestrictedDataBird(
            speciescode="A085", country="AT", show_data=0, dataset=dataset
        )
    )
    models.db.session.commit()
    EtcDataBirdFactory(dataset=dataset, speciescode="A085", speciesname="Accipiter")
    models.db.session.commit()
    page = client.get(flask.url_for("views.summary"), params={"period": 1, "subject": "A085"})
    assert "Sensitive spatial information" in page.text


# --- app wiring ---


def test_url_prefix_middleware():
    seen = {}

    def wsgi_app(environ, start_response):
        seen.update(environ)
        return []

    middleware = create_url_prefix_middleware(wsgi_app, "/article12")
    middleware({"PATH_INFO": "/article12/summary", "SCRIPT_NAME": ""}, None)
    assert (seen["SCRIPT_NAME"], seen["PATH_INFO"]) == ("/article12", "/summary")
    middleware({"PATH_INFO": "/other", "SCRIPT_NAME": ""}, None)
    assert (seen["SCRIPT_NAME"], seen["PATH_INFO"]) == ("", "/other")


def test_rate_limited_other_pages(app):
    with app.test_request_context("/auth/register/local"):
        body, status = rate_limited(None)
    assert status == 429
    assert "Too many requests" in body


def test_account_views_are_rate_limited(app, client, outbox, ldap_user_info):
    limit_account_views(app)
    app.config["ACCOUNT_RATE_LIMIT"] = "2 per minute"
    statuses = []
    for _ in range(3):
        page = client.get(flask.url_for("auth.register_local"))
        page.form["id"] = "x"
        statuses.append(page.form.submit(expect_errors=True).status_code)
    assert statuses == [200, 200, 429]


def test_sentry_without_personal_data(app):
    from art12.app import create_app
    from testsuite.conftest import TEST_CONFIG

    with patch("art12.app.sentry_sdk.init") as init:
        create_app(dict(TEST_CONFIG, SENTRY_DSN="https://k@sentry.example.com/1"), testing=True)
    assert init.call_args.kwargs["send_default_pii"] is False


def test_proxy_fix_trusts_the_ingress_scheme(app):
    """Behind the ingress (PROXY_FIX_X_PROTO) a request forwarded from HTTPS
    is secure: HSTS is sent."""
    from art12.app import create_app
    from testsuite.conftest import TEST_CONFIG

    config = dict(TEST_CONFIG, HSTS_SECONDS=60)
    headers = {"X-Forwarded-Proto": "https"}
    proxied = create_app(dict(config, PROXY_FIX_X_PROTO=1), testing=True)
    response = proxied.test_client().get("/login", headers=headers)
    assert response.headers["Strict-Transport-Security"] == "max-age=60"
    direct = create_app(config, testing=True)
    response = direct.test_client().get("/login", headers=headers)
    assert "Strict-Transport-Security" not in response.headers

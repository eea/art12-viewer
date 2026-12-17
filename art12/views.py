import json
import ldap
import logging
import re
import uuid

from datetime import datetime, UTC

from flask import flash, g, redirect, render_template, request, url_for, abort
from flask.views import View

from flask_login import login_user, logout_user

from sqlalchemy.sql.expression import bindparam

from eea_integration.auth.security import (
    current_user,
    login_manager,
    verify_and_update,
)
from eea_integration.auth.providers import _get_initial_ldap_data
from eea_integration.auth.common import set_user_active

from art12.common import HOMEPAGE_VIEW_NAME
from art12.common import TemplateView, get_map_path, get_map_url
from art12.common import get_eu_map_breeding_url, get_eu_map_winter_url
from art12.definitions import EU_COUNTRY
from art12.factsheet import SPECIES_CODE, get_factsheet_url
from art12.forms import (
    ProgressFilterForm,
    ReportsFilterForm,
    SummaryFilterForm,
    LoginForm,
)
from art12.mixins import SpeciesMixin
from art12.models import Dataset, LuDataBird, LuRestrictedDataBird, RegisteredUser, db

logger = logging.getLogger(__name__)

# ex: breeding, winter (part of the map file names)
MAP_SUFFIX = re.compile(r"^[A-Za-z0-9_-]{1,30}$")


class Homepage(TemplateView):
    template_name = "homepage.html"

    def get_context_data(self, **kwargs):
        context = super(Homepage, self).get_context_data(**kwargs)
        context.update(
            {
                "current_user": current_user,
            }
        )
        return context


class Summary(SpeciesMixin, TemplateView):
    template_name = "summary/species.html"

    def get_speciescode(self, dataset, speciesname):
        return (
            LuDataBird.query.filter_by(dataset=dataset, speciesname=speciesname)
            .first_or_404()
            .speciescode
        )

    def get_filter(self, dataset, subject, reported_name):
        """The species code, the filter of the assessments and whether the
        map can be shown (not for several sub-specific units at once)."""
        if not subject:
            return None, {}, True
        if dataset.id not in [3, 4]:
            return subject, {"speciescode": subject}, True
        speciescode = self.get_speciescode(dataset, subject)
        filter_args = {"assessment_speciesname": subject}
        if reported_name:
            filter_args["speciescode"] = reported_name
            return speciescode, filter_args, True
        map_available = len(self.get_reported_name(dataset, subject)) <= 1
        return speciescode, filter_args, map_available

    def get_ms_objects(self, dataset, filter_args):
        qs = self.model_cls.query.filter_by(**filter_args)
        if dataset.id == 4:
            return qs.filter(self.model_cls.country != EU_COUNTRY).order_by(
                self.model_cls.use_for_statistics.desc(), self.model_cls.country
            )
        return qs.filter(self.model_cls.country_isocode != EU_COUNTRY)

    def get_maps(self, dataset, speciescode, reported_name):
        sensitive_records = LuRestrictedDataBird.query.filter_by(
            speciescode=speciescode, dataset=dataset, show_data=0
        ).all()
        sensitive = bool(sensitive_records)
        return {
            "sensitive": sensitive,
            "map_warning": ", ".join([s.country for s in sensitive_records]),
            "map_url": get_map_url(
                subject=speciescode,
                reported_name=reported_name,
                dataset=dataset,
                sensitive=sensitive,
            ),
            "eu_map_breeding_url": get_eu_map_breeding_url(
                dataset=dataset, subject=speciescode, sensitive=sensitive
            ),
            "eu_map_winter_url": get_eu_map_winter_url(
                dataset=dataset, subject=speciescode, sensitive=sensitive
            ),
            "factsheet_url": get_factsheet_url(subject=speciescode, dataset=dataset),
        }

    def get_context_data(self, **kwargs):
        filter_form = SummaryFilterForm(request.args)
        subject = filter_form.subject.data
        dataset = filter_form.dataset
        reported_name = filter_form.reported_name.data
        speciescode, filter_args, map_available = self.get_filter(
            dataset, subject, reported_name
        )
        context = {
            "filter_form": filter_form,
            "objects": [],
            "eu_objects": [],
            "current_selection": filter_form.get_selection(),
            "dataset": dataset,
            "speciescode": speciescode,
            "subject": subject,
            "reported_name": reported_name,
            "map_available": map_available,
            "sensitive": False,
            "map_url": "",
            "map_warning": "",
            "eu_map_breeding_url": "",
            "eu_map_winter_url": "",
            "factsheet_url": "",
        }
        if filter_args:
            filter_args["dataset"] = dataset
            context["objects"] = self.get_ms_objects(dataset, filter_args)
            context["eu_objects"] = self.model_eu_cls.query.filter_by(
                **filter_args
            ).order_by(self.model_eu_cls.additional_record.desc())
            context.update(self.get_maps(dataset, speciescode, reported_name))
        return context


class Progress(SpeciesMixin, TemplateView):
    template_name = "progress/species.html"
    TREND_LABEL = "trend"
    STATUS_LABEL = "status"

    def get_species_qs(self, dataset, conclusion_value, status_level):

        return (
            self.model_eu_cls.query.filter_by(dataset=dataset)
            .filter(conclusion_value is not None)
            .with_entities(
                self.model_eu_cls.speciescode.label("code"),
                self.model_eu_cls.speciesname.label("name"),
                conclusion_value.label("conclusion"),
                status_level.label("status"),
                self.model_eu_cls.additional_record,
                self.model_eu_cls.assessment_speciesname.label("url_name"),
                self.model_eu_cls.reported_name.label("reported_name"),
            )
        )

    def get_context_data(self, **kwargs):
        filter_form = ProgressFilterForm(request.args)

        conclusion_type = filter_form.conclusion.data
        dataset = filter_form.dataset
        status_level = self.model_eu_cls.conclusion_status_level2
        label_type = self.TREND_LABEL
        species = []
        if conclusion_type:
            if conclusion_type == "bs":
                status_level = self.model_eu_cls.conclusion_status_level1
                conclusion_value = self.model_eu_cls.conclusion_status_label
                label_type = self.STATUS_LABEL
            elif conclusion_type == "stbp":
                conclusion_value = self.model_eu_cls.br_population_trend
            elif conclusion_type == "ltbp":
                conclusion_value = self.model_eu_cls.br_population_trend_long
            elif conclusion_type == "stwp":
                conclusion_value = self.model_eu_cls.wi_population_trend
            elif conclusion_type == "ltwp":
                conclusion_value = self.model_eu_cls.wi_population_trend_long
            else:
                abort(404)
            eu_species = self.get_species_qs(dataset, conclusion_value, status_level)
            ignore_species = self.model_eu_cls.query.with_entities(
                self.model_eu_cls.speciescode
            )
            ms_species = (
                LuDataBird.query.filter(~LuDataBird.speciescode.in_(ignore_species))
                .filter_by(dataset=dataset)
                .with_entities(
                    LuDataBird.speciescode.label("code"),
                    LuDataBird.speciesname.label("name"),
                    bindparam("conclution", ""),
                    bindparam("status", ""),
                    bindparam("additional_record", False),
                    bindparam("", ""),
                    bindparam("", ""),
                )
            )
            species = sorted(eu_species.union(ms_species), key=lambda x: x.name)

        return {
            "filter_form": filter_form,
            "species": species,
            "current_selection": filter_form.get_selection(),
            "dataset": dataset,
            "label_type": label_type,
        }


class Reports(SpeciesMixin, TemplateView):
    template_name = "reports/species.html"

    def get_context_data(self, **kwargs):
        filter_form = ReportsFilterForm(request.args)
        country = filter_form.country.data
        period = filter_form.period.data
        if country:
            if period == "4":
                objects = (
                    self.model_cls.query.filter_by(country=country)
                    .filter_by(dataset_id=period)
                    .order_by(self.model_cls.speciesname)
                )
            else:
                objects = (
                    self.model_cls.query.filter_by(country_isocode=country)
                    .filter_by(dataset_id=period)
                    .order_by(self.model_cls.speciesname)
                )
        else:
            objects = []

        return {
            "filter_form": filter_form,
            "current_selection": filter_form.get_selection(),
            "objects": objects,
            "dataset": filter_form.dataset,
        }


class ConnectedSelectBoxes(View, SpeciesMixin):
    methods = ["GET"]

    def dispatch_request(self):
        try:
            dataset_id = int(request.args.get("dataset_id", 4))
        except ValueError:
            abort(404)
        dataset = Dataset.query.get_or_404(dataset_id)
        options = [("", "-")] + self.get_subjects(dataset)
        return json.dumps(options)


class FilterFormReportedName(View, SpeciesMixin):
    methods = ["GET"]

    def dispatch_request(self):
        try:
            dataset_id = int(request.args.get("dataset_id", 4))
        except ValueError:
            abort(404)
        speciesname = request.args.get("subject", "")
        dataset = Dataset.query.get_or_404(dataset_id)
        options = [("", "-")] + self.get_reported_name(dataset, speciesname)
        return json.dumps(options)


class FilterFormCountries(View, SpeciesMixin):
    methods = ["GET"]

    def dispatch_request(self):
        try:
            dataset_id = int(request.args.get("dataset_id", 3))
        except ValueError:
            abort(404)
        dataset = Dataset.query.get_or_404(dataset_id)
        options = [("", "-")] + self.get_countries(dataset)
        return json.dumps(options)


class EuMap(TemplateView):
    template_name = "summary/eu_map.html"

    def get_context_data(self, **kwargs):
        speciescode = request.args.get("speciescode", "")
        suffix = request.args.get("suffix", "")
        if not MAP_SUFFIX.match(suffix) or not SPECIES_CODE.match(speciescode):
            abort(404)
        map_path = get_map_path(speciescode, suffix)
        map_url = url_for("static", filename=map_path) if map_path else None
        return {"map_url": map_url}


@login_manager.user_loader
def load_user(id=None):
    """The session holds the user's fs_uniquifier (see RegisteredUser.get_id):
    sessions end when it changes (new password) or the user is deactivated."""
    if not id:
        return None
    user = RegisteredUser.query.filter_by(fs_uniquifier=id).first()
    if user is None or not user.is_active:
        return None
    return user


def try_local_login(user, password):
    """Check the local password of a local (non EIONET) account."""
    # EIONET accounts must authenticate against LDAP, never the local hash
    if not user or user.is_ldap or not user.password:
        return False
    valid, new_hash = verify_and_update(password, user)
    if not valid:
        return False
    if new_hash:
        # Silently move the user from ldap_salted_sha1 to argon2
        user.password = new_hash
        db.session.commit()
    return True


def create_ldap_user(username):
    """The local record of an EIONET user, at their first login."""
    initial_data = _get_initial_ldap_data(username) or {}
    user = RegisteredUser(
        id=username,
        name=initial_data.get("name"),
        email=initial_data.get("email"),
        institution=initial_data.get("institution"),
        qualification=initial_data.get("qualification"),
        # EIONET users authenticate via LDAP; no local password copy
        password=None,
        is_ldap=True,
        fs_uniquifier=uuid.uuid4().hex,
        confirmed_at=datetime.now(UTC),
        account_date=datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
    )
    set_user_active(user, True)
    db.session.add(user)
    db.session.commit()
    return user


INVALID_LOGIN = "Invalid username or password. Please try again."
LDAP_UNAVAILABLE = (
    "The Eionet login service is temporarily unavailable. Please try again later."
)


def authenticate(username, password):
    """The user the credentials belong to, or an error message."""
    user = RegisteredUser.query.filter_by(id=username).first()
    try:
        RegisteredUser.try_login(username, password)
    except ldap.INVALID_CREDENTIALS:
        return (user, None) if try_local_login(user, password) else (None, INVALID_LOGIN)
    except ldap.LDAPError:
        # LDAP down/timing out: local accounts can still log in
        logger.exception("LDAP error during login of %r", username)
        if try_local_login(user, password):
            return user, None
        return None, LDAP_UNAVAILABLE
    # The EIONET password is right
    if user is None:
        return create_ldap_user(username), None
    if not user.is_ldap:
        # A local account with the same name as an EIONET account belongs to
        # somebody else: only its own (local) password opens it
        if try_local_login(user, password):
            return user, None
        return None, INVALID_LOGIN
    return user, None


class LoginView(TemplateView):
    template_name = "login.html"

    def get(self, *args, **kwargs):
        if current_user.is_authenticated:
            flash("You are already logged in.")
            return redirect(url_for(HOMEPAGE_VIEW_NAME))
        return render_template(self.template_name, form=LoginForm())

    def post(self, *args, **kwargs):
        if current_user.is_authenticated:
            flash("You are already logged in.")
            return redirect(url_for(HOMEPAGE_VIEW_NAME))
        form = LoginForm(request.form)
        if not form.validate():
            flash(INVALID_LOGIN, "danger")
            return render_template(self.template_name, form=form)
        user, error = authenticate(form.username.data, form.password.data)
        if error is None and not user.is_active:
            # same message: does not tell which accounts exist
            error = INVALID_LOGIN
        if error:
            flash(error, "danger")
            return render_template(self.template_name, form=form)
        login_user(user)
        g.user = user
        flash("You have successfully logged in.", "success")
        return redirect(url_for(HOMEPAGE_VIEW_NAME))


class LogoutView(TemplateView):
    def get(self, *args, **kwargs):
        # a POST (with the CSRF token): a link on another site cannot log
        # users out
        if current_user.is_anonymous:
            return redirect(url_for(HOMEPAGE_VIEW_NAME))
        return render_template("logout.html")

    def post(self, *args, **kwargs):
        logout_user()
        return redirect(url_for(HOMEPAGE_VIEW_NAME))

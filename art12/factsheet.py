import logging
import re
import subprocess
import time
from urllib.parse import quote

import click
import requests

from flask import Blueprint, abort
from flask import render_template, request, current_app as app, url_for
from flask.cli import AppGroup
from flask.views import MethodView
from markupsafe import Markup, escape
from path import Path

from sqlalchemy import text
from sqlalchemy.sql.expression import bindparam
from sqlalchemy.types import String, Integer

from art12.common import get_map_path
from art12.models import (
    db,
    EtcBirdsEu,
    EtcDataBird,
    LuDataBird,
    Wiki,
    WikiChange,
)
from art12.pdf import PdfRenderer
from art12.queries import (
    SPECIESNAME_Q,
    SUBUNIT_Q,
    ANNEX_Q,
    PLAN_Q,
    MS_TABLE_Q,
    SPA_TRIGGER_Q,
    PRESS_THRE_Q,
    N2K_Q,
    CONS_MEASURES_Q,
)
from art12.utils import slugify

logger = logging.getLogger(__name__)

# species codes, ex: A001, A007-B, A391-X
SPECIES_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,50}$")

factsheet_manager = AppGroup("factsheet")
factsheet = Blueprint("factsheet", __name__)


@factsheet.app_template_filter("format_subpopulation")
def format_subpopulation(subpopulation):
    subpopulation = f"<i>{escape(subpopulation)}</i>"
    return Markup(
        subpopulation.replace("[", "</i>[")
        .replace("]", "]<i>")
        .replace("all others", "</i>all others<i>")
    )


@factsheet.app_template_filter("format_info")
def format_info(value):
    return Markup("<br>").join(escape(value).split("|"))


@factsheet.app_template_filter("int_zero")
def int_zero(value):
    if value is None:
        return ""
    return int(value)


@factsheet.app_template_global("get_map_url")
def get_map_url(code, suffix):
    map_path = get_map_path(code=code, suffix=suffix)
    if map_path:
        return app.config["MAP_URL_PREFIX"] + url_for("static", filename=map_path)


def get_arg(kwargs, key, default=None):
    arg = kwargs.get(key)
    return arg[0] if isinstance(arg, list) else arg or default


def run_query(engine, sql, params):
    """All the rows of a query (bound parameters), read before the connection
    is closed."""
    with engine.connect() as conn:
        return conn.execute(sql, params).all()


def get_query_rows(engine, query, value):
    sql = text(query).bindparams(bindparam("value", String))
    return run_query(engine, sql, {"value": value})


def get_query_result(engine, query, value):
    return ", ".join([row[0] for row in get_query_rows(engine, query, value) if row[0]])


def get_subject(kwargs):
    """The species code of the request, None when there is none. Anything that
    is not a species code is a 404."""
    subject = get_arg(kwargs, "subject")
    if subject and not SPECIES_CODE.match(subject):
        abort(404)
    return subject


class DummyCls(object):
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


class BirdFactsheet(MethodView):
    template_name = "factsheet/species.html"
    property_to_query = {
        "speciesname": SPECIESNAME_Q,
        "subunit": SUBUNIT_Q,
        "annex": ANNEX_Q,
        "plan": PLAN_Q,
    }

    def list_all(self):
        objects = EtcDataBird.query.filter_by(dataset_id=self.period)
        return render_template("factsheet/list_all.html", objects=objects)

    def set_properties(self, obj):
        for prop_name, query in self.property_to_query.items():
            value = get_query_result(self.engine, query, self.subject)
            setattr(obj, prop_name, value)

    def set_wiki(self, obj):
        wiki_change = (
            WikiChange.query.join(Wiki)
            .filter(
                WikiChange.dataset_id == self.period,
                Wiki.speciescode == self.subject,
            )
            .first()
        )
        obj.wiki = wiki_change.body if wiki_change else ""

    def set_etc_birds(self, obj):
        obj.etc_birds = EtcBirdsEu.query.filter_by(
            speciescode=self.subject,
            dataset_id=self.period,
        )

    def set_conclusion_status_levels(self, obj):
        def get_bird_values(attr):
            return [getattr(b, attr) for b in obj.etc_birds if getattr(b, attr)]

        for attr in [
            "conclusion_status_level1_record",
            "conclusion_status_level2_record",
        ]:
            setattr(obj, attr, any(get_bird_values(attr)))

        for attr in ["conclusion_status_level1", "conclusion_status_level2"]:
            setattr(obj, attr, ", ".join(get_bird_values(attr)))

    def set_ms_birds(self, obj):
        sql = text(MS_TABLE_Q).bindparams(
            bindparam("subject", String), bindparam("period", Integer)
        )
        rows = run_query(
            self.tool_engine,
            sql,
            {"subject": str(self.subject), "period": int(self.period)},
        )
        obj.ms_birds = [DummyCls(**row._mapping) for row in rows]

    def is_spa_trigger(self):
        sql = text(SPA_TRIGGER_Q).bindparams(bindparam("subject", String))
        rows = run_query(self.engine, sql, {"subject": self.subject})
        return bool(rows) and rows[0]._mapping["count"] > 0

    def set_list_property(self, obj, prop_name, query):
        rows = get_query_rows(self.engine, query, self.subject)
        setattr(obj, prop_name, [DummyCls(**row._mapping) for row in rows])

    def get_context_data(self, **kwargs):
        try:
            self.period = int(get_arg(kwargs, "period", app.config["DEFAULT_PERIOD"]))
        except ValueError:
            self.period = app.config["DEFAULT_PERIOD"]
        self.subject = get_subject(kwargs)
        self.engine = db.get_engine("factsheet")
        self.tool_engine = db.get_engine()

        bird_obj = DummyCls()
        self.set_properties(bird_obj)
        self.set_wiki(bird_obj)
        self.set_etc_birds(bird_obj)
        self.set_conclusion_status_levels(bird_obj)
        self.set_ms_birds(bird_obj)
        bird_obj.url = app.config["LOCAL_PDF_URL_PREFIX"] + url_for(
            "views.summary", subject=self.subject, period=self.period
        )
        bird_obj.code = self.subject

        if self.is_spa_trigger():
            bird_obj.is_spa_trigger = True
            spa_properties = {
                "threats": PRESS_THRE_Q,
                "n2k": N2K_Q,
                "cons_measures": CONS_MEASURES_Q,
            }
            for prop, query in spa_properties.items():
                self.set_list_property(bird_obj, prop, query)

        return {"obj": bird_obj}

    def get(self):
        context = self.get_context_data(**request.args)

        if not self.subject:
            return self.list_all()

        return render_template(self.template_name, **context)

    @classmethod
    def get_pdf_file_name(cls, subject, engine=None):
        engine = engine or db.get_engine("factsheet")
        name = get_query_result(engine, SPECIESNAME_Q, subject)
        subunit = get_query_result(engine, SUBUNIT_Q, subject)
        return slugify(f"{name} {subunit}")

    def _get_pdf_file_name(self):
        return self.get_pdf_file_name(self.subject, self.engine)

    def get_pdf(self, **kwargs):
        context = self.get_context_data(**kwargs)
        header_url = app.config["LOCAL_PDF_URL_PREFIX"] + url_for(
            "factsheet.header", subject=self.subject, period=self.period
        )
        footer_url = app.config["LOCAL_PDF_URL_PREFIX"] + url_for("factsheet.footer")
        return PdfRenderer(
            self.template_name,
            pdf_file=self._get_pdf_file_name(),
            height="11.693in",
            width="8.268in",
            context=context,
            header_url=header_url,
            footer_url=footer_url,
        )

    @classmethod
    def get_all(cls, period):
        return (
            db.session.query(EtcDataBird.speciescode)
            .filter(EtcDataBird.dataset_id == period)
            .distinct()
        )


class FactsheetHeader(MethodView):
    def get_context_data(self, **kwargs):
        try:
            period = int(get_arg(kwargs, "period", app.config["DEFAULT_PERIOD"]))
        except ValueError:
            abort(404)
        subject = get_subject(kwargs)

        bird = EtcDataBird.query.filter_by(
            speciescode=subject, dataset_id=period
        ).first_or_404()
        factsheet_engine = db.get_engine("factsheet")
        subunit = get_query_result(factsheet_engine, SUBUNIT_Q, subject)

        return {
            "period": bird.dataset.name,
            "subject": bird.speciesname,
            "subunit": subunit,
        }

    def get(self):
        context = self.get_context_data(**request.args)
        return render_template("factsheet/header.html", **context)


class FactsheetFooter(MethodView):
    def get(self):
        return render_template("factsheet/footer.html")


def get_pdf_path(subject):
    pdf_path = Path(app.config["PDF_DESTINATION"]) / (
        BirdFactsheet.get_pdf_file_name(subject) + ".pdf"
    )
    real_path = Path(app.static_folder) / pdf_path
    if real_path.exists():
        return pdf_path


def check_if_species_is_non_native(subject, dataset):
    """
    Check if the subject is non-native and if there is a native version.
    """
    native_exists = LuDataBird.query.filter_by(
        dataset=dataset, speciescode=subject[:-2]
    ).count()
    if subject.endswith("-X") and native_exists:
        return True


def get_factsheet_url(subject, dataset):
    if not subject or not SPECIES_CODE.match(subject):
        return None
    if check_if_species_is_non_native(subject, dataset):
        return None
    # slugify: only letters, digits and "-" from the name in the database
    pdf_file_name = BirdFactsheet.get_pdf_file_name(subject)
    if not pdf_file_name:
        return None

    # only checks a file under the configured PDF server (PDF_URL_PREFIX)
    pdf_url = f"{app.config['PDF_URL_PREFIX']}/{quote(pdf_file_name)}.pdf"
    return pdf_url if pdf_exists(pdf_url) else None


# url -> (checked_at, exists). Per process; avoids re-checking (and waiting on
# an unresponsive PDF server) on every summary page view.
_pdf_exists_cache = {}


def pdf_exists(pdf_url):
    cache_seconds = app.config.get("PDF_URL_CACHE_SECONDS", 600)
    cached = _pdf_exists_cache.get(pdf_url)
    if cached and time.monotonic() - cached[0] < cache_seconds:
        return cached[1]

    timeout = app.config.get("PDF_URL_TIMEOUT", 5)
    try:
        # HEAD: only check the file exists, don't download the PDF
        response = requests.head(pdf_url, timeout=timeout, allow_redirects=True)
        if response.status_code == 405:  # server doesn't allow HEAD
            response = requests.get(pdf_url, timeout=timeout, stream=True)
            response.close()
        exists = response.status_code == 200
    except (requests.RequestException, ValueError):
        # unreachable/timeout/invalid URL (e.g. PDF_URL_PREFIX not set)
        logger.warning("Factsheet PDF check failed for %s", pdf_url, exc_info=True)
        exists = False

    _pdf_exists_cache[pdf_url] = (time.monotonic(), exists)
    return exists


@factsheet_manager.command()
@click.argument("subject")
@click.argument("period")
def species(subject, period):
    """The factsheet PDF of a species (needs wkhtmltopdf)."""
    generate_factsheet(subject, period)


def generate_factsheet(subject, period):
    renderer = BirdFactsheet().get_pdf(subject=subject, period=period)
    renderer._generate()
    print(f"Generated for {subject}: {renderer.pdf_path}")


@factsheet_manager.command()
@click.argument("period")
@click.option("--overwrite-existing", is_flag=True, help="Also the PDFs that exist")
def genall(period, overwrite_existing=False):
    """The factsheet PDFs of all the species of a period."""
    for obj in BirdFactsheet.get_all(period):
        if not overwrite_existing and get_pdf_path(obj.speciescode):
            continue
        try:
            generate_factsheet(obj.speciescode, period)
        except subprocess.CalledProcessError:
            print(f"Error occured for: {obj.speciescode}")
    print("Done")

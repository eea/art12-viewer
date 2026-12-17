"""The species factsheet (HTML for wkhtmltopdf, its header and footer) and the
PDF renderer. The factsheet database (BIND_NAME) is not there in the tests:
its queries are answered by fake_run_query."""

import os

import flask
import pytest
from mock import patch

from art12 import factsheet, models, queries
from art12.pdf import PdfRenderer
from testsuite.factories import DatasetFactory, EtcBirdsEuFactory, EtcDataBirdFactory


class Row(tuple):
    """A result row: by position and by name (like SQLAlchemy's Row)."""

    def __new__(cls, **values):
        row = super().__new__(cls, values.values())
        row._mapping = values
        return row


ANSWERS = {
    queries.SPECIESNAME_Q: [Row(speciesname="Accipiter gentilis")],
    queries.SUBUNIT_Q: [Row(sub_unit="all others")],
    queries.ANNEX_Q: [Row(annex="Yes")],
    queries.PLAN_Q: [Row(plan="No")],
    queries.MS_TABLE_Q: [
        Row(
            country="AT",
            percentage_distribution_grid_area=12.5,
            breeding_population_size="10 - 20 p",
            population_trend_bs="+",
            population_trend_long_bs="0",
            range_surface_area_bs=1000,
            range_trend_bs="+",
            range_trend_long_bs="x",
            winter_population_size=None,
            population_trend_ws=None,
            population_trend_long_ws=None,
        )
    ],
    queries.SPA_TRIGGER_Q: [Row(count=1)],
    queries.PRESS_THRE_Q: [Row(code="A01", name="Agriculture", pc="10.0")],
    queries.N2K_Q: [Row(country="AT", spa=3, pc="25.50", reg="", wb="")],
    queries.CONS_MEASURES_Q: [Row(code="CA01", name="Measure", pc=None)],
}


def fake_run_query(engine, sql, params):
    return ANSWERS[sql.text]


@pytest.fixture
def factsheet_db(app):
    app.config.update(
        PDF_URL_PREFIX="https://pdfs.example.com",
        LOCAL_PDF_URL_PREFIX="http://localhost",
    )
    with patch.object(factsheet, "run_query", side_effect=fake_run_query), patch.object(
        models.db, "get_engine", return_value=object()
    ):
        yield


def test_factsheet_page(app, client, factsheet_db):
    dataset = DatasetFactory(id=3)
    EtcBirdsEuFactory(dataset=dataset, speciescode="A085")
    page = client.get(
        flask.url_for("factsheet.factsheet"), params={"subject": "A085", "period": 3}
    )
    assert page.status_code == 200
    assert "Accipiter gentilis" in page.text
    assert "Agriculture" in page.text  # pressures and threats: a SPA trigger species


def test_factsheet_not_spa_trigger(app, client, factsheet_db):
    DatasetFactory(id=3)
    with patch.dict(ANSWERS, {queries.SPA_TRIGGER_Q: [Row(count=0)]}):
        page = client.get(
            flask.url_for("factsheet.factsheet"), params={"subject": "A085", "period": 3}
        )
    assert page.status_code == 200
    assert "Agriculture" not in page.text


def test_factsheet_bad_period_uses_the_default(app, client, factsheet_db):
    DatasetFactory(id=3)
    page = client.get(
        flask.url_for("factsheet.factsheet"), params={"subject": "A085", "period": "x"}
    )
    assert page.status_code == 200


def test_factsheet_list(app, client, factsheet_db):
    dataset = DatasetFactory(id=3)
    EtcDataBirdFactory(dataset=dataset)
    page = client.get(flask.url_for("factsheet.factsheet"), params={"period": 3})
    assert page.status_code == 200


def test_factsheet_header(app, client, factsheet_db):
    dataset = DatasetFactory(id=3, name="2013-2018")
    bird = EtcDataBirdFactory(dataset=dataset)
    models.db.session.commit()
    page = client.get(
        flask.url_for("factsheet.header"),
        params={"subject": bird.speciescode, "period": 3},
    )
    assert page.status_code == 200
    assert "all others" in page.text
    assert "2013-2018" in page.text


def test_factsheet_header_unknown_species(app, client, factsheet_db):
    DatasetFactory(id=3)
    page = client.get(
        flask.url_for("factsheet.header"),
        params={"subject": "A999", "period": 3},
        expect_errors=True,
    )
    assert page.status_code == 404
    page = client.get(
        flask.url_for("factsheet.header"),
        params={"subject": "A999", "period": "x"},
        expect_errors=True,
    )
    assert page.status_code == 404


def test_factsheet_footer(app, client):
    page = client.get(flask.url_for("factsheet.footer"))
    assert page.status_code == 200
    assert 'class="page"' in page.text


def test_pdf_file_name(app, factsheet_db):
    assert factsheet.BirdFactsheet.get_pdf_file_name("A085") == (
        "accipiter-gentilis-all-others"
    )


def test_factsheet_url_not_for_non_native_species(app, factsheet_db):
    dataset = DatasetFactory(id=3)
    from testsuite.factories import LuDataBirdFactory

    LuDataBirdFactory(dataset=dataset, speciescode="A085")
    models.db.session.commit()
    with patch.object(factsheet, "pdf_exists", return_value=True) as exists:
        assert factsheet.get_factsheet_url("A085-X", dataset) is None
        assert not exists.called
        url = factsheet.get_factsheet_url("A085", dataset)
    assert url.endswith("/accipiter-gentilis-all-others.pdf")
    assert factsheet.get_factsheet_url("../x y", dataset) is None


def test_pdf_renderer(app, tmp_path):
    """The HTML is written to a file and given to wkhtmltopdf (not in the
    image: a fake one here), the PDF is read back and both files removed."""
    app.config["PDF_DESTINATION"] = str(tmp_path)
    commands = []

    def fake_wkhtmltopdf(command, **kwargs):
        commands.append(command)
        html, pdf = command[-2], command[-1]
        with open(html, encoding="utf-8") as f:
            assert "Page" in f.read()
        with open(pdf, "wb") as f:
            f.write(b"%PDF-1.4 fake")

    with app.test_request_context(), patch(
        "art12.pdf.subprocess.check_call", side_effect=fake_wkhtmltopdf
    ):
        renderer = PdfRenderer(
            "factsheet/footer.html",
            pdf_file="species",
            title="A title",
            height="11.693in",
            width="8.268in",
            header_url="http://localhost/header",
            footer_url="http://localhost/footer",
        )
        response = renderer.as_response()
        assert response.mimetype == "application/pdf"
        assert b"".join(response.response) == b"%PDF-1.4 fake"

    command = commands[0]
    assert command[0] == "wkhtmltopdf"
    assert command[command.index("--title") + 1] == "A title"
    assert command[command.index("--header-html") + 1] == "http://localhost/header"
    assert os.listdir(tmp_path) == []


def test_pdf_renderer_attachment(app, tmp_path):
    app.config["PDF_DESTINATION"] = str(tmp_path / "new")

    def fake_wkhtmltopdf(command, **kwargs):
        with open(command[-1], "wb") as f:
            f.write(b"%PDF")

    with app.test_request_context(), patch(
        "art12.pdf.subprocess.check_call", side_effect=fake_wkhtmltopdf
    ):
        pdf = PdfRenderer("factsheet/footer.html", height="1in", width="1in").as_attachement()
        assert pdf.read() == b"%PDF"
        pdf.close()


def test_species_command_generates_the_pdf(app, factsheet_db, tmp_path):
    app.config["PDF_DESTINATION"] = str(tmp_path)
    DatasetFactory(id=3)
    generated = []

    def fake_wkhtmltopdf(command, **kwargs):
        generated.append(os.path.basename(command[-1]))

    runner = app.test_cli_runner()
    with patch("art12.pdf.subprocess.check_call", side_effect=fake_wkhtmltopdf):
        result = runner.invoke(args=["factsheet", "species", "A085", "3"])
    assert result.exit_code == 0, result.output
    assert generated == ["accipiter-gentilis-all-others.pdf"]


def test_genall_skips_existing_pdfs(app, factsheet_db, tmp_path):
    app.config["PDF_DESTINATION"] = str(tmp_path)
    dataset = DatasetFactory(id=3)
    EtcDataBirdFactory(dataset=dataset, speciescode="A085")
    models.db.session.commit()
    (tmp_path / "accipiter-gentilis-all-others.pdf").write_bytes(b"%PDF")
    runner = app.test_cli_runner()
    with patch("art12.pdf.subprocess.check_call") as wkhtmltopdf:
        result = runner.invoke(args=["factsheet", "genall", "3"])
        assert "Done" in result.output
        assert not wkhtmltopdf.called
        result = runner.invoke(args=["factsheet", "genall", "3", "--overwrite-existing"])
        assert wkhtmltopdf.called

"""The display helpers of art12.common and art12.utils."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from art12 import models
from art12.common import (
    break_audit_text,
    get_conclusion,
    get_eu_map_breeding_url,
    get_eu_map_winter_url,
    get_map_url,
    get_original_url,
    get_title_for_species_country,
    get_zero,
    population_size_unit,
    population_trend,
    population_trend_long,
    range_trend,
    range_trend_long,
)
from art12.utils import inject_static_file, slugify, str2num


def _season(**values):
    season = {
        "population_minimum_size": None,
        "population_maximum_size": None,
        "filled_population": None,
        "population_size_unit": None,
    }
    season.update(values)
    return season


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, ""),
        (Decimal("12.50"), "12.50"),
        (Decimal("12.00"), "12"),
        ("3.0", "3"),
        ("", ""),
        ("1.25 - 4.0", "1.25 - 4"),
    ],
)
def test_str2num(value, expected):
    assert str2num(value) == expected


def test_str2num_default():
    assert str2num(None, default="N/A") == "N/A"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Prunella modularis é", "prunella-modularis-e"),
        ("Larus  argentatus [all others]", "larus-argentatus-all-others"),
        ("", ""),
        (None, ""),
        (123, "123"),
    ],
)
def test_slugify(value, expected):
    assert slugify(value) == expected


def test_inject_static_file(app):
    css = inject_static_file("css/print-factsheet.css")
    assert "@page" in css


def test_get_zero():
    assert get_zero(None) == ""
    assert get_zero("") == ""
    assert get_zero(Decimal("7")) == 7


@pytest.mark.parametrize(
    "season, expected",
    [
        (_season(), " "),
        (
            _season(
                population_minimum_size=10,
                population_maximum_size=20,
                population_size_unit="p",
            ),
            "10 - 20 p",
        ),
        (
            _season(
                population_minimum_size=10,
                population_maximum_size=20,
                filled_population="Min",
                population_size_unit="p",
            ),
            "(10) - 20 p",
        ),
        (
            _season(
                population_minimum_size=10,
                population_maximum_size=20,
                filled_population="Max",
            ),
            "10 - (20) ",
        ),
        (_season(population_minimum_size=5, population_size_unit="i"), "5 i"),
        (_season(population_maximum_size=8, population_size_unit="i"), "8 i"),
    ],
)
def test_population_size_unit(season, expected):
    assert population_size_unit(season) == expected


def test_population_trends():
    season = {
        "population_trend": "+",
        "population_trend_magnitude_min": Decimal("1.50"),
        "population_trend_magnitude_max": Decimal("3.00"),
        "population_trend_long": "x",
        "population_trend_long_magnitude_min": None,
        "population_trend_long_magnitude_max": None,
    }
    assert population_trend(season) == "+ (1.50 - 3)"
    # a trend without magnitude, like unknown, is shown alone
    assert population_trend_long(season) == "x"
    season["population_trend"] = "-"
    season["population_trend_magnitude_min"] = None
    season["population_trend_magnitude_max"] = None
    assert population_trend(season) == "- "
    season["population_trend_long"] = "-"
    season["population_trend_long_magnitude_max"] = 5
    assert population_trend_long(season) == "- ( - 5)"


def test_range_trends():
    assert range_trend("+", 1, 2) == "+ (1 - 2)"
    assert range_trend("+", None, None) == "+ "
    assert range_trend("x", 1, 2) == "x"
    assert range_trend(None, None, None) == " "
    assert range_trend_long("-", 3, 4) == "- (3 - 4)"
    assert range_trend_long("-", None, None) == "- "
    assert range_trend_long("0", 3, 4) == "0"


def test_break_audit_text():
    assert break_audit_text("a\nb") == "a<br>b"


def test_get_conclusion():
    assert get_conclusion([], "A001") is None
    assert get_conclusion(None, "A001") is None

    class Row(tuple):
        @property
        def code(self):
            return self[0]

    rows = [Row(("A001", "x", "FV")), Row(("A002", "y", "U1"))]
    assert get_conclusion(rows, "A002") == "U1"
    assert get_conclusion(rows, "A003") is None


def _dataset(id, **urls):
    return models.Dataset(id=id, name=str(id), **urls)


def test_map_url_2019_2024(app):
    dataset = _dataset(4, species_map_url="https://maps/?app=1")
    assert (
        get_map_url("A001", "", dataset)
        == "https://maps/?app=1&url-filter=birds;A001;filter;filterZoom"
    )


def test_map_url_2008_2012_and_2013_2018(app):
    dataset = _dataset(1, species_map_url="https://maps/?layers={},{}")
    assert (
        get_map_url("A001", "", dataset)
        == "https://maps/?layers=0,1&code=A001&zoomto=true&embed=true"
    )
    dataset = _dataset(3, species_map_url="https://maps/?layers={},{}")
    # a sub-specific unit has its own map
    assert (
        get_map_url("A001", "A001-B", dataset)
        == "https://maps/?layers=2,3&code=A001-B&zoomto=true&embed=true"
    )


def test_map_url_none_configured(app):
    assert get_map_url("A001", "", _dataset(2, species_map_url="")) == ""


def test_sensitive_map_only_for_logged_in_users(app):
    dataset = _dataset(
        4,
        species_map_url="https://public/?",
        sensitive_species_map_url="https://sensitive/?",
    )
    with app.test_request_context():
        # anonymous: the public map, even for a sensitive species
        url = get_map_url("A001", "", dataset, sensitive=True)
    assert url.startswith("https://public/")


def test_eu_map_urls(app):
    dataset = _dataset(
        1,
        eu_species_map_breeding_url="https://eu/b?x=1",
        eu_sensitive_species_map_breeding_url="https://eu/sb?x=1",
        eu_species_map_winter_url="https://eu/w?x=1",
        eu_sensitive_species_map_winter_url="https://eu/sw?x=1",
    )
    with app.test_request_context():
        assert get_eu_map_breeding_url(dataset, "A001") == "https://eu/b?x=1&CCode=A001"
        assert (
            get_eu_map_breeding_url(dataset, "A001", sensitive=True)
            == "https://eu/sb?x=1&CCode=A001"
        )
        assert get_eu_map_winter_url(dataset, "A001") == "https://eu/w?x=1&CCode=A001"
        assert (
            get_eu_map_winter_url(dataset, "A001", sensitive=True)
            == "https://eu/sw?x=1&CCode=A001"
        )
        # no EU map service: the local map image
        empty = _dataset(1)
        assert get_eu_map_breeding_url(empty, "A001").endswith(
            "/eu_map?speciescode=A001&suffix=breeding"
        )
        assert get_eu_map_winter_url(empty, "A001").endswith(
            "/eu_map?speciescode=A001&suffix=winter"
        )


def _report_row(dataset_id, country="AT", envelope="https://cdr/at/eu/art12/envx"):
    return SimpleNamespace(
        envelope=envelope,
        filename="art12.xml",
        dataset=SimpleNamespace(id=dataset_id),
        country=country,
        speciescode="A001",
    )


def test_original_url():
    assert get_original_url(_report_row(3)) == (
        "https://cdr/Converters/run_conversion?file=/at/eu/art12/envx/art12.xml"
        "&conv=612&source=remote#A001_B"
    )
    assert "conv=343" in get_original_url(_report_row(1))
    assert "conv=345" in get_original_url(_report_row(1, country="CZ"))
    assert get_original_url(_report_row(1, envelope="")) == ""


def test_title_for_species_country():
    same = SimpleNamespace(speciesname="A b", assessment_speciesname="A b")
    assert get_title_for_species_country(same) == ("", "", "")
    other = SimpleNamespace(speciesname="A b c", assessment_speciesname="A b")
    assert get_title_for_species_country(other) == ("A b c", "", "")

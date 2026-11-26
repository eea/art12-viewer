from mock import Mock, patch

import pytest
import requests

from art12 import factsheet
from art12.factsheet import pdf_exists

URL = "http://pdfs.example.com/some-bird.pdf"


@pytest.fixture(autouse=True)
def clear_cache():
    factsheet._pdf_exists_cache.clear()
    yield
    factsheet._pdf_exists_cache.clear()


@patch("art12.factsheet.requests.head")
def test_pdf_exists_uses_head_with_timeout(head, app):
    head.return_value = Mock(status_code=200)
    app.config["PDF_URL_TIMEOUT"] = 3
    assert pdf_exists(URL) is True
    head.assert_called_once_with(URL, timeout=3, allow_redirects=True)


@patch("art12.factsheet.requests.head")
def test_pdf_missing(head, app):
    head.return_value = Mock(status_code=404)
    assert pdf_exists(URL) is False


@patch("art12.factsheet.requests.head")
def test_unresponsive_pdf_server_does_not_raise(head, app):
    head.side_effect = requests.Timeout()
    assert pdf_exists(URL) is False


@patch("art12.factsheet.requests.head")
def test_invalid_url_when_prefix_not_set(head, app):
    head.side_effect = requests.exceptions.MissingSchema()
    assert pdf_exists("/some-bird.pdf") is False


@patch("art12.factsheet.requests.get")
@patch("art12.factsheet.requests.head")
def test_falls_back_to_get_when_head_not_allowed(head, get, app):
    head.return_value = Mock(status_code=405)
    get.return_value = Mock(status_code=200)
    assert pdf_exists(URL) is True
    get.assert_called_once_with(URL, timeout=5, stream=True)
    get.return_value.close.assert_called_once()


@patch("art12.factsheet.requests.head")
def test_result_is_cached(head, app):
    head.side_effect = requests.Timeout()
    assert pdf_exists(URL) is False
    assert pdf_exists(URL) is False
    assert head.call_count == 1  # second page view doesn't wait again


@patch("art12.factsheet.requests.head")
def test_cache_expires(head, app):
    head.return_value = Mock(status_code=404)
    app.config["PDF_URL_CACHE_SECONDS"] = 0
    pdf_exists(URL)
    pdf_exists(URL)
    assert head.call_count == 2

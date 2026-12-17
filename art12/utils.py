# -*- coding: utf-8 -*-
import re
from decimal import Decimal

import nh3
from markupsafe import Markup
from path import Path
from flask import current_app as app

patt = re.compile(r"(?<!\d)(\d+)(\.0*)?(?!\d)")

# Wiki (data sheet info, audit trail) texts are imported HTML
SANITIZE_TAGS = {
    "a", "b", "blockquote", "br", "del", "div", "em", "font", "h1", "h2", "h3",
    "h4", "h5", "h6", "hr", "i", "ins", "li", "ol", "p", "s", "span", "strong",
    "sub", "sup", "table", "tbody", "td", "th", "thead", "tr", "u", "ul",
}  # fmt: skip
# No "class": the page scripts bind actions to CSS classes, imported content
# must not be able to look like one of them.
SANITIZE_ATTRIBUTES = {
    "*": {"style", "title"},
    "a": {"href", "target"},
    "del": {"cite", "datetime"},
    "font": {"color", "face", "size"},
    "ins": {"cite", "datetime"},
    "ol": {"start"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
SANITIZE_STYLE_PROPERTIES = {
    "color", "font-family", "font-size", "font-style", "font-weight",
    "line-height", "margin", "margin-bottom", "margin-left", "margin-right",
    "margin-top", "text-align", "text-decoration",
}  # fmt: skip


def sanitize_html(s):
    """Strips scripts, event handlers and unsafe markup from HTML"""
    if not s:
        return Markup("")
    return Markup(
        nh3.clean(
            str(s),
            tags=SANITIZE_TAGS,
            clean_content_tags={"script", "style", "xml", "object"},
            attributes=SANITIZE_ATTRIBUTES,
            url_schemes={"http", "https", "mailto"},
            filter_style_properties=SANITIZE_STYLE_PROPERTIES,
        )
    )


def str2num(s, default="", number_format="%.2f"):
    """Check if a string can be represented as integer"""
    if s is None:
        return default
    if isinstance(s, Decimal):
        buffer = number_format % s
    else:
        buffer = str(s)
    if buffer:
        return re.sub(patt, r"\1", buffer)
    else:
        return default


def inject_static_file(filepath):
    data = None
    with open(Path(app.static_folder) / filepath, "r") as f:
        data = f.read()
    return Markup(data)


# See: https://gist.github.com/berlotto/6295018
_slugify_strip_re = re.compile(r"[^\w\s-]")
_slugify_hyphenate_re = re.compile(r"[-\s]+")
_slugify_strip_multiple_spaces = re.compile(r"\s+")


def slugify(value):
    """
    Normalizes string, converts to lowercase, removes non-alpha characters,
    and converts spaces to hyphens.

    From Django's "django/template/defaultfilters.py".
    """
    import unicodedata

    if not value:
        return ""
    if not isinstance(value, str):
        value = str(value)
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = _slugify_strip_re.sub(" ", value).strip().lower()
    value = _slugify_strip_multiple_spaces.sub(" ", value)
    value = _slugify_hyphenate_re.sub("-", value)
    return value

"""Clean HTML that an agent or GitHub wrote, before it's shown on the desk.

Agents read web pages and PR text, so what they post can carry someone else's
markup. This is a prototype's allow-list: nh3 does the work.
"""

from __future__ import annotations

import nh3

ATTACHMENT_PREFIX = "/attachments/"

_SVG_SHAPES = ("path", "circle", "rect", "line", "polyline", "polygon", "text", "g")
_SVG_ATTRS = {
    "d", "x", "y", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2", "width", "height", "points",
    "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin",
    "opacity", "transform", "text-anchor", "font-size", "font-weight",
}

_TAGS = set(nh3.ALLOWED_TAGS) | {"details", "summary", "figure", "figcaption", "svg", "title", *_SVG_SHAPES}
_ATTRIBUTES = {tag: set(attrs) for tag, attrs in nh3.ALLOWED_ATTRIBUTES.items()}
_ATTRIBUTES["details"] = {"open"}
_ATTRIBUTES["svg"] = {"viewBox", "width", "height", "role", "aria-label"}
_ATTRIBUTES["img"] = {"src", "alt", "width", "height"}
for _shape in _SVG_SHAPES:
    _ATTRIBUTES[_shape] = _SVG_ATTRS


def _keep_attribute(tag: str, attribute: str, value: str) -> str | None:
    # A remote image is fetched when the desk opens, which can leak data in
    # its URL. Only pictures the agent uploaded to desk are shown.
    if tag == "img" and attribute == "src" and not value.startswith(ATTACHMENT_PREFIX):
        return None
    # The same goes for an SVG paint that points at a URL: fill="url(https://...)".
    if "url(" in value.lower():
        return None
    return value


def clean(html: str) -> str:
    return nh3.clean(html, tags=_TAGS, attributes=_ATTRIBUTES, attribute_filter=_keep_attribute)

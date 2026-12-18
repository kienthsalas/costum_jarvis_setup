"""Open websites and web searches."""
from __future__ import annotations

import re
import urllib.parse
import webbrowser

from tools.registry import tool

_DOMAIN = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?$", re.I)


def to_url(url_or_query: str) -> tuple[str, bool]:
    """Return (url, is_search)."""
    s = url_or_query.strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        return s, False
    if " " not in s and (_DOMAIN.match(s) or s.lower().startswith("localhost")):
        return "https://" + s, False
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(s), True


@tool("open_website",
      "Open a URL in the default browser, or do a Google search if the text is not a URL. "
      "Examples: 'youtube.com', 'https://github.com', 'weather in Manila'.",
      {"url_or_query": {"type": "string", "description": "A URL/domain or a search query"}},
      ["url_or_query"])
def open_website(url_or_query: str) -> str:
    url, is_search = to_url(url_or_query)
    webbrowser.open(url, new=2)
    return f"Searched Google for '{url_or_query}'." if is_search else f"Opened {url}."

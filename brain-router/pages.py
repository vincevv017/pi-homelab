"""Read public pages: the text, and the preview banner of the Snowflake documentation."""

import re
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

ALLOWED_HOSTS = {"docs.snowflake.com", "medium.com"}
DOCS = "https://docs.snowflake.com/"
MIN_SOURCE_CHARS = 200
MAX_DOC_LINKS = 6       # links of a release note that are tried, one page each
HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
BANNER = re.compile(r"\W*Preview Feature\b", re.IGNORECASE)


class RouteError(Exception):
    """The candidate cannot be routed. It stays in the inbox."""


def check_host(url):
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise RouteError(f"source not allowed: {url}")


def fetch_page(url):
    """Return the main part of the page. Every redirect is checked against ALLOWED_HOSTS."""
    for _ in range(4):
        check_host(url)
        resp = requests.get(url, timeout=30, allow_redirects=False,
                            headers={"User-Agent": "brain-router/0.1"})
        if not resp.is_redirect:
            break
        url = urljoin(url, resp.headers["Location"])
    else:
        raise RouteError("too many redirects")
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    return soup.find("article") or soup.find("main") or soup.body or soup


def text_of(page):
    return re.sub(r"\s+", " ", page.get_text(" ")).strip()


def fetch_source(url):
    return text_of(fetch_page(url))


def opening(heading):
    """Return the first words after a heading."""
    found = ""
    for text in heading.find_all_next(string=True):
        if heading not in text.parents:
            found = f"{found} {text}".strip()
        if len(found) > 40:
            break
    return found


def has_banner(page, fragment=""):
    """Is the page, or the section that the fragment names, marked as a preview feature?

    A banner under a parent heading counts too. Return None if the section is not on the page.
    """
    anchor = page.find(id=fragment) if fragment else page.find("h1")
    if anchor is None:
        return None
    heading = anchor
    if anchor.name not in HEADINGS:
        heading = anchor.find(HEADINGS) or anchor.find_next(HEADINGS)
    while heading is not None:
        if BANNER.match(opening(heading)):
            return True
        heading = heading.find_previous(HEADINGS[:HEADINGS.index(heading.name)])
    return False


def find_preview_doc(note_url):
    """Return the first documentation address in a release note that has the banner, or ""."""
    links = []
    for tag in fetch_page(note_url).find_all("a", href=True):
        link = urljoin(note_url, tag["href"])
        if link.startswith(DOCS) and "/release-notes" not in link and link not in links:
            links.append(link)
    for link in links[:MAX_DOC_LINKS]:
        address, fragment = urldefrag(link)
        try:
            if has_banner(fetch_page(address), fragment):
                return link
        except (RouteError, requests.RequestException):
            continue
    return ""

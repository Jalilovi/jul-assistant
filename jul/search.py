import html
import json
import re
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from .actions import ActionResult

USER_AGENT = "JulAssistant/1.0 (https://github.com/Jalilovi/jul-assistant)"


def fetch(endpoint, params, headers=None):
    request = Request(f"{endpoint}?{urlencode(params)}",
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    with urlopen(request, timeout=7) as response:
        return json.load(response)


def plain(text):
    return html.unescape(re.sub(r"<[^>]*>", "", str(text))).strip()


def public_search(query, brave_key="", request=fetch):
    browser_link = ("Web’de daha geniş ara", "https://www.google.com/search?" + urlencode({"q": query}))
    if brave_key:
        try:
            data = request("https://api.search.brave.com/res/v1/web/search",
                           {"q": query, "count": 5}, {"X-Subscription-Token": brave_key})
            sources, snippets = [], []
            for row in data.get("web", {}).get("results", [])[:5]:
                url = row.get("url", "")
                if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
                    continue
                title = plain(row.get("title", "")) or urlsplit(url).hostname
                sources.append((title, url))
                if row.get("description"):
                    snippets.append(f"{title}: {plain(row['description'])}")
            if sources:
                text = "Brave Search sonuçları:\n" + "\n".join(snippets[:3] or [t for t, _ in sources])
                return ActionResult(text, tuple(sources))
        except (OSError, ValueError, TypeError):
            pass
    for language in ("tr", "en"):
        try:
            data = request(f"https://{language}.wikipedia.org/w/rest.php/v1/search/page",
                           {"q": query, "limit": 3})
            pages = [page for page in data.get("pages", []) if page.get("title") and page.get("key")]
        except (OSError, ValueError, TypeError):
            continue
        if not pages:
            continue
        sources = tuple((page["title"], f"https://{language}.wikipedia.org/wiki/{quote(page['key'], safe='')}")
                        for page in pages)
        first = pages[0]
        text = f'Vikipedi sonucu: {first["title"]}'
        if snippet := plain(first.get("description") or first.get("excerpt") or ""):
            text += f". {snippet}"
        return ActionResult(text, (*sources, browser_link))
    return ActionResult("Bu sorgu için kaynak bulamadım. Tarayıcıda arama bağlantısını açabilirsin.",
                        (browser_link,))

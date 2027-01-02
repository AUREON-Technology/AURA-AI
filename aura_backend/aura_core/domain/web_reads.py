"""What one turn found and opened on the web (2027-01-02, docs/plans/web-answer-evidence_plan.md).

A live answer described books from a site that had refused both page reads: the two reads went to
the same search result, nothing moved on to another one, and nothing downstream knew that no page had
been opened. :class:`WebReads` is the turn's one record of that. ``web_search`` adds what it found,
``fetch_url`` claims a page before it reads it and says how it ended, and the kernel reads the record
back to tell the model what was opened, to put the pages under the answer as sources, and to say so
when none opened.

Titles and previews are other people's text. They reach the model only inside fenced tool output and
the person only as a card's title, never the SYSTEM channel: what the kernel says about a page there
is its ``ref`` (``web-01``), which is ours.

Stdlib only (``domain/``).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import unquote, urlsplit

__all__ = [
    "MAX_OPENED",
    "MAX_TRIES",
    "PageEnd",
    "WebPage",
    "WebReads",
    "end_of",
    "failure_words",
    "link_target",
    "page_key",
    "results_for_prompt",
    "site_of",
]

#: Pages one answer reads from its search results, and how many it may try to get them.
MAX_OPENED = 3
MAX_TRIES = 6
#: Results shown to the model beside the pages that were opened. A search returns more, so that there
#: is something to fall back on; the prompt does not grow for it.
_PROMPT_RESULTS = 5
_MAX_PAGES = 99  # two digits in a ref
#: The start of a page kept to tell whether the answer used it.
_TEXT_KEPT = 20_000


class PageEnd:
    """How a page read ended. Plain strings, because they go to the apps as they are."""

    FOUND = "found"  #: in the search results; nobody tried to open it
    READING = "reading"
    OPENED = "opened"
    REFUSED = "refused"  #: the site answered that it does not allow it
    MISSING = "missing"
    TIMEOUT = "timeout"
    FAILED = "failed"


#: The site's own "no": asked once, and never again in the same answer.
_REFUSALS = frozenset({401, 403, 407, 429, 451})


def page_end_for(status_code: int) -> str:
    if status_code in _REFUSALS:
        return PageEnd.REFUSED
    return PageEnd.MISSING if status_code in (404, 410) else PageEnd.FAILED


def site_of(url: str) -> str:
    """The host a person would call the site by: ``noor-book.com``."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def page_key(url: str) -> str:
    """One key for the ways one address is written: scheme, fragment, percent-encoding, last slash."""
    text = url.strip().split("#", 1)[0]
    text = re.sub(r"^https?://", "", text, flags=re.IGNORECASE)
    return unquote(text).rstrip("/").casefold()


def link_target(url: str) -> str:
    """``url`` as it stands inside a markdown link, whose target ends at the first bracket."""
    return url.replace("(", "%28").replace(")", "%29")


@dataclass(slots=True)
class WebPage:
    ref: str
    url: str
    title: str = ""
    snippet: str = ""
    status: str = PageEnd.FOUND
    elapsed_ms: float = 0.0
    text: str = ""
    searched: bool = False  #: a search found it; otherwise somebody gave its address

    @property
    def site(self) -> str:
        return site_of(self.url)

    @property
    def name(self) -> str:
        """What to call the page: its title, flattened, or its site."""
        return " ".join(self.title.split())[:120] or self.site or self.url

    @property
    def opened(self) -> bool:
        return self.status == PageEnd.OPENED

    @property
    def tried(self) -> bool:
        return self.status not in (PageEnd.FOUND, PageEnd.READING)


@dataclass(slots=True)
class WebReads:
    """One turn's pages, by :func:`page_key`. A helper agent's turn shares ``pages`` with the turn that
    started it (:meth:`for_helper`), so a ref names one page in both and a site that refused one is not
    asked again by the other, while each has its own room to open pages."""

    pages: dict[str, WebPage] = field(default_factory=dict)
    #: One entry per search, in a list so that a helper's turn can share it.
    searched: list[int] = field(default_factory=list)
    #: The pages this turn itself tried to open from search results.
    _mine: list[WebPage] = field(default_factory=list)

    def for_helper(self) -> "WebReads":
        return WebReads(pages=self.pages, searched=self.searched)

    @property
    def searches(self) -> int:
        return len(self.searched)

    def _page(self, url: str) -> WebPage:
        key = page_key(url)
        page = self.pages.get(key)
        if page is None:
            kept = len(self.pages) < _MAX_PAGES
            page = WebPage(ref=f"web-{len(self.pages) + 1:02d}" if kept else "", url=url)
            if kept:
                self.pages[key] = page
        return page

    def found(self, results: Iterable[Mapping[str, Any]]) -> list[str]:
        """Record one search's results; the ref of each, in order."""
        refs: list[str] = []
        for item in results:
            page = self._page(str(item.get("url") or ""))
            page.searched = True
            page.title = page.title or str(item.get("title") or "")
            page.snippet = page.snippet or str(item.get("snippet") or "")
            refs.append(page.ref)
        self.searched.append(len(refs))
        return refs

    def begin(self, url: str, *, from_results: bool = False) -> WebPage:
        """Claim ``url`` for a read. Called before the first ``await``, so two steps running at the same
        time cannot both take one page."""
        page = self._page(url)
        if from_results and page not in self._mine:
            self._mine.append(page)
        if not page.opened:
            page.status = PageEnd.READING
        return page

    def end(self, page: WebPage, status: str, *, elapsed_ms: float = 0.0, text: str = "") -> None:
        if page.opened and status != PageEnd.OPENED:
            return  # its next part could not be read; the page itself was opened
        page.status = status
        page.elapsed_ms += max(0.0, elapsed_ms)
        if text:
            page.text = text[:_TEXT_KEPT]

    @property
    def opened(self) -> list[WebPage]:
        return [p for p in self.pages.values() if p.opened]

    @property
    def tried(self) -> list[WebPage]:
        return [p for p in self.pages.values() if p.tried]

    @property
    def nothing_opened(self) -> bool:
        """Pages were tried and not one of them opened."""
        return bool(self.tried) and not self.opened

    def refused(self, url: str) -> bool:
        site = site_of(url)
        return any(p.status == PageEnd.REFUSED and p.site == site for p in self.pages.values())

    def room(self) -> bool:
        """Whether this turn may still open a page of its search results."""
        kept = sum(p.status in (PageEnd.OPENED, PageEnd.READING) for p in self._mine)
        return kept < MAX_OPENED and len(self._mine) < MAX_TRIES

    def let_go(self, page: WebPage) -> None:
        """Give up a claim before the page was asked for."""
        page.status = PageEnd.FOUND
        self._mine = [p for p in self._mine if p is not page]

    def next_result(self, urls: Sequence[str], wanted: int | None = None) -> int | None:
        """The index in ``urls`` of the result to open next, or ``None`` when none is left.

        ``wanted`` is the result the plan asked for. It is taken when it is still free; otherwise the
        ones after it are tried, then the ones before. No page is taken twice and no site that refused
        is asked again. With no wish, a site that is not being read right now goes first, so that two
        reads running together do not both wait for the same refusal.
        """
        def free(index: int) -> bool:
            page = self.pages.get(page_key(urls[index]))
            return (page is None or page.status == PageEnd.FOUND) and not self.refused(urls[index])

        start = min(max(wanted or 0, 0), max(len(urls) - 1, 0))
        order = [*range(start, len(urls)), *range(0, start)]
        left = [i for i in order if free(i)]
        if not left:
            return None
        if wanted is not None and left[0] == wanted:
            return wanted
        busy = {p.site for p in self.pages.values() if p.status == PageEnd.READING}
        return next((i for i in left if site_of(urls[i]) not in busy), left[0])

    # -- what the rest of the turn is told -------------------------------------------------

    def note(self, *, cite: bool = True) -> str | None:
        """For the model, on the SYSTEM channel: refs only, never a title or an address. ``cite`` for an
        answer a person reads: how to point at a page."""
        if not self.pages:
            return None
        opened = [p.ref for p in self.opened]
        shown = [p.ref for p in self.pages.values() if p.searched and not p.opened][:_PROMPT_RESULTS]
        shut = [p.ref for p in self.tried if not p.opened and not p.searched]
        lines = ["Execution note (from the system, not from a tool). Web pages opened: "
                 + (", ".join(opened) or "none") + "."]
        if shown:
            lines.append(
                f"Not opened, seen only as search results: {', '.join(shown)}. You have not read these: "
                "say only what the result itself says, never what the page contains.")
        if shut:
            lines.append(f"Could not be opened: {', '.join(shut)}. You have seen nothing of it: say so, and "
                         "do not describe it.")
        if cite:
            lines.append("Cite a page as [source=web-01] with its own ref, one per bracket. Never write out a "
                         "web address.")
        return " ".join(lines)

    def notice(self, language: str) -> str | None:
        """The line the answer starts with when no page opened, whatever the model wrote after it."""
        if not self.nothing_opened:
            return None
        arabic = language.startswith("ar")
        if self.searches:
            return (
                "**AURA ماقدرش يفتح أي صفحة من دول.** أي كلام عنهم هنا جاي من نتايج البحث بس، فراجع الصفحات بنفسك."
                if arabic else
                "**AURA couldn't open any of these pages.** Anything said about them here comes from search "
                "results only, so check the pages yourself.")
        return ("**AURA ماقدرش يفتح الصفحة.** مفيش حاجة في الإجابة دي جاية منها."
                if arabic else
                "**AURA couldn't open the page.** Nothing in this answer comes from it.")

    def as_dict(self, notice: str | None = None) -> dict[str, Any] | None:
        """For the apps (``done.web``): what was searched, and every page that was tried."""
        if not self.searches and not self.tried:
            return None
        return {
            "searches": self.searches,
            "opened": len(self.opened),
            "pages": [{"ref": p.ref, "title": p.name, "url": p.url, "site": p.site, "status": p.status,
                       "elapsed_ms": round(p.elapsed_ms, 1)} for p in self.tried],
            **({"notice": notice} if notice else {}),
        }


def results_for_prompt(label: str, text: str, reads: WebReads) -> str:
    """A web tool's result as the model is shown it: every page under the ref an answer cites it by.

    ``fetch_url``'s page is matched by its own first words, so the tool still returns a page as it is.
    ``web_search`` keeps the pages that were opened and the first few others; ``research_topic``'s own
    ``[1]`` numbers become refs too, because ``[1]`` under an answer is a source card's number. Anything
    that is not the expected JSON is returned as it is.
    """
    if not reads.pages:
        return text
    if label == "fetch_url":
        page = next((p for p in reads.opened if p.text and p.text[:200] in text), None)
        return f"[This page is {page.ref}.]\n{text}" if page is not None else text
    if label not in ("web_search", "research_topic"):
        return text
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return text
    if not isinstance(data, dict):
        return text

    def page_of(item: Any) -> WebPage | None:
        url = item.get("url") if isinstance(item, dict) else None
        return reads.pages.get(page_key(url)) if isinstance(url, str) else None

    if label == "web_search":
        if not isinstance(data.get("results"), list):
            return text
        rows: list[dict[str, Any]] = []
        unopened = 0
        for item in data["results"]:
            page = page_of(item)
            if page is None:
                continue
            if not page.opened:
                unopened += 1
                if unopened > _PROMPT_RESULTS:
                    continue
            rows.append({"ref": page.ref, "opened": page.opened,
                         **{k: v for k, v in item.items() if k not in ("ref", "engine")}})
        data["results"] = rows
        return json.dumps(data, ensure_ascii=False)

    numbers: dict[str, str] = {}
    for item in data.get("sources") or ():
        page = page_of(item)
        if page is not None:
            item["ref"] = page.ref
            numbers[str(item.get("id"))] = page.ref
    if isinstance(data.get("report_markdown"), str):
        data["report_markdown"] = re.sub(
            r"\[(\d{1,2})\]", lambda m: f"[source={numbers[m[1]]}]" if m[1] in numbers else m[0],
            data["report_markdown"])
    return json.dumps(data, ensure_ascii=False)


_HTTP = re.compile(r"\bHTTP (\d{3})\b")
_LATE = re.compile(r"did not answer in time|timed out")


def end_of(message: str) -> str:
    """Which :class:`PageEnd` a failed read's message means."""
    found = _HTTP.search(message)
    if found:
        return page_end_for(int(found.group(1)))
    return PageEnd.TIMEOUT if _LATE.search(message) else PageEnd.FAILED


def failure_words(message: str, language: str | None) -> str:
    """Why a page could not be read, for the person. The tool's own words ("HTTP 403") are for the model."""
    end = end_of(message)
    arabic = (language or "").startswith("ar")
    words = {
        PageEnd.REFUSED: ("The site didn't let AURA open its page.", "الموقع ماسمحش لـ AURA يفتح صفحته."),
        PageEnd.MISSING: ("The page is no longer there.", "الصفحة مابقتش موجودة."),
        PageEnd.TIMEOUT: ("The page took too long to answer.", "الصفحة اتأخرت في الرد."),
    }.get(end, ("The page couldn't be opened.", "الصفحة مااتفتحتش."))
    return words[1] if arabic else words[0]

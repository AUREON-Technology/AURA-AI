"""Whether a message asks for something only the web can answer, so the planner runs.

``PlanningEngine.needs_plan`` skips planning for short questions and for anything its prose
heuristics do not recognise as multi-step, and planning is the only path that runs a tool
(ADR-006). A short "what is the dollar rate in Egypt today?" therefore reached the model alone,
which could only say it has no current data -- with ``web_search`` and ``fetch_url`` offered and
unused (2026-12-14, live test of the Research Agent in Arabic). This is the same kind of narrow
exception as ``matching_repository_tool`` and ``matching_personal_os_tool``: it fires only when a
web tool is actually offered, and the worst a false positive costs is one planning generation
that ends in a plain answer.

Three signals, each enough on its own:

* the message carries a web address (``https://...``, ``www.``, or a bare ``name.tld/...``);
* it asks to search, browse or open a site ("search", "look up", "on the internet", "ابحث",
  "الانترنت", "موقع");
* it asks for something that changes from day to day ("latest", "today", "news", "exchange rate",
  "price", "سعر", "اليوم", "الان", "اخبار").

"tonight" is deliberately not a signal: it names when the user plans something far more often than
it asks for news ("what should I cook tonight?", "remind me tonight"), and "weather tonight" is
still caught by "weather".

Arabic is matched after :func:`fold_arabic`, so hamza and taa-marbuta spellings meet, and an
attached prefix (و، ف، ب، ل، ال) does not hide a word.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .text import fold_arabic

__all__ = [
    "EARLIER_MARK",
    "has_strong_web_intent",
    "WEB_TOOLS_BY_PREFERENCE",
    "has_web_intent",
    "matching_web_tool",
    "with_earlier_question",
]

#: The tools a web request should reach, best first. ``research_topic`` comes last: it is for a
#: question that needs several sources, and the planner still chooses among everything offered.
WEB_TOOLS_BY_PREFERENCE: tuple[str, ...] = ("web_search", "fetch_url", "research_topic")

_ADDRESS = re.compile(
    r"https?://\S+|\bwww\.[\w-]+\.\S+|"
    r"\b[a-z0-9][\w-]*(?:\.[\w-]+)*\.(?:com|org|net|gov|edu|info|io|ai|app|dev|tech|news|"
    r"eg|sa|ae|uk|us|de|fr|google|goo\.gl)\b(?:/\S*)?",
    re.IGNORECASE,
)

_ENGLISH = re.compile(
    r"\b(?:search(?:es|ed|ing)?|look(?:ing)?\s+(?:it\s+)?up|google\s+(?:it|for|this)|browse|"
    r"online|on\s+the\s+(?:web|internet|net)|internet|web\s*(?:site|page)s?|"
    r"open\s+(?:the\s+)?(?:link|site|page|url)|this\s+(?:link|url|site|page)|"
    r"latest|current(?:ly)?|today'?s?|right\s+now|this\s+(?:week|morning)|"
    r"news|headlines?|exchange\s+rates?|(?:stock|share|gold|oil|fuel)\s+prices?|"
    r"price\s+of|how\s+much\s+(?:is|does|are)\b.{0,40}\b(?:cost|worth|now|today)|"
    r"weather|forecast|scores?\s+(?:of|for|in)|who\s+won)\b",
    re.IGNORECASE | re.DOTALL,
)

# Folded forms (fold_arabic): ا for أ/إ/آ, ه for ة, ي for ى. ``(?:و|ف|ب|ل|ك)?(?:ال)?`` lets an
# attached conjunction, preposition or article sit in front of the stem.
_AR_PREFIX = r"(?:^|(?<=[^\w]))(?:و|ف|ب|ل|ك)?(?:ال)?"
_ARABIC = re.compile(
    _AR_PREFIX
    + r"(?:"
    # search / look up / browse / open
    r"ابحث|بحث|تبحث|يبحث|دور|دورلي|فتش|جوجل|قوقل|تصفح|افتح|"
    r"انترنت|نت|اونلاين|موقع|مواقع|رابط|لينك|صفحه|"
    # changes from day to day
    r"احدث|اخر|اخبار|خبر|سعر|اسعار|صرف|بورصه|اليوم|الان|دلوقتي|حاليا|حالي|الحالي|"
    r"طقس|الطقس|درجه\s+الحراره\s+(?:في|ب)|نتيجه\s+مباراه"
    r")(?=$|[^\w])",
)


# The narrower reading, for what *forces* a search or a helper: an explicit ask to search or open
# something, a link, or a request for data that changes day to day. The wide reading above only
# decides whether the planner gets to run, where a false positive costs one planning generation. A
# forced search overrides a planner that chose to answer, so a bare "today", "now", "site", "link",
# "another" ("اخر") or "heat" ("حراره": "explain heat vs temperature") must not be enough.
_STRONG_ENGLISH = re.compile(
    r"\b(?:search(?:es|ed|ing)?\s+(?:for|the\s+web|the\s+internet|online|google)|"
    r"(?:search|look)\s+(?:it\s+)?(?:up\s+)?online|look(?:ing)?\s+(?:it\s+)?up|"
    r"google\s+(?:it|for|this)|browse\s+(?:the\s+)?(?:web|internet|site)|"
    r"on\s+the\s+(?:web|internet|net)|"
    r"open\s+(?:the\s+)?(?:link|site|page|url)|"
    r"latest\s+(?:news|headlines?|prices?|rates?|scores?|results?|updates?\s+on)|"
    r"(?:latest|today'?s|breaking|this\s+week'?s)\s+(?:[\w-]+\s+){0,2}(?:news|headlines?)|"
    r"(?:news|headlines?)\s+(?:today|this\s+week)|"
    r"exchange\s+rates?|(?:stock|share|gold|oil|fuel|silver|bitcoin)\s+prices?|"
    r"(?:current|today'?s|live)\s+(?:price|rate)s?|"
    r"price\s+of\s+(?:gold|silver|oil|fuel|petrol|gas|bitcoin|btc|ethereum|the\s+dollar|the\s+euro|"
    r"(?:a|an|one)\s+(?:[\w-]+\s+)?(?:gram|ounce|barrel|share)\b)|"
    r"weather|forecast|scores?\s+(?:of|for|in)|who\s+won)\b",
    re.IGNORECASE | re.DOTALL,
)
# Not a bare "دور" ("role" in standard Arabic), "بحث" ("a research paper"), "خبر" (grammar's
# "predicate") or "صرف" (morphology): each is common in study and work questions. The dialect
# imperative "دور على/عن" and "دورلي", the search verbs, and "سعر الصرف" still count.
_STRONG_ARABIC = re.compile(
    _AR_PREFIX
    + r"(?:"
    r"ابحث|تبحث|يبحث|نبحث|ابحثلي|دورلي|دور\s+(?:علي|عن)|فتش|جوجل|قوقل|تصفح|اونلاين|"
    r"(?:في|علي|من)\s+(?:ال)?(?:انترنت|نت|ويب)|"
    r"(?:احدث|اخر)\s+(?:ال)?(?:اخبار|اسعار|سعر)|اخبار\s+(?:ال)?(?:يوم|النهارده|انهارده|الاسبوع)|"
    r"(?:سعر|اسعار)\s+(?:ال)?(?:ذهب|دولار|يورو|جنيه|ريال|درهم|دينار|بنزين|سولار|نفط|بترول|فضه|"
    r"بيتكوين|صرف|سهم|اسهم|بورصه|عمله|عملات|جرام|اونصه|ذهب\w*)|(?:سعر|اسعار)\s+\S+\s+(?:ال)?(?:يوم|النهارده|الان)|"
    r"بورصه|طقس|نتيجه\s+مباراه|"
    r"درجه\s+الحراره\s+(?:في|ب)"
    r")(?=$|[^\w])",
)


def has_strong_web_intent(message: str) -> bool:
    """Whether ``message`` plainly asks to search, opens a link, or asks for data that changes daily.

    A subset of :func:`has_web_intent`. Used where acting on a false positive is expensive -- a
    search the planner chose not to run, a helper agent's whole turn -- not where it only lets the
    planner look at the message.
    """
    text = (message or "").strip()
    if not text:
        return False
    if _ADDRESS.search(text) or _STRONG_ENGLISH.search(text):
        return True
    return bool(_STRONG_ARABIC.search(fold_arabic(text)))


def has_web_intent(message: str) -> bool:
    """Whether ``message`` holds a web address or asks for something only the web can answer."""
    text = (message or "").strip()
    if not text:
        return False
    if _ADDRESS.search(text) or _ENGLISH.search(text):
        return True
    return bool(_ARABIC.search(fold_arabic(text)))


def matching_web_tool(message: str, available_tools: Sequence[str]) -> str | None:
    """The web tool a "search / open this / what is it today" request should reach, or ``None``.

    ``None`` unless such a tool is actually offered, so a persona without web access does not
    pay for a planning generation that could only end in a plain answer.
    """
    offered = set(available_tools)
    best = next((name for name in WEB_TOOLS_BY_PREFERENCE if name in offered), None)
    if best is None:
        return None
    return best if has_web_intent(message) else None


#: Opens the line that gives a short web request the question it leans on. ``planning`` writes it
#: into the planner's goal and ``agents.routing`` into a web helper's task; the planner's fallback
#: reads it back to build a search query, so all three share this one spelling.
EARLIER_MARK = "(Earlier in this conversation"

_REFERENT_USER_CHARS = 300
_REFERENT_REPLY_CHARS = 400


def with_earlier_question(
    message: str, previous_user: str | None, previous_reply: str | None = None
) -> str:
    """``message`` with the question before it appended, so "its price in EGP" has a subject.

    Unchanged when there is no earlier question. The caller decides *whether* a message leans on
    the one before it (a short web request); this only writes the referent down.
    """
    text = (message or "").strip()
    if not previous_user:
        return text
    asked = " ".join(previous_user.split())[:_REFERENT_USER_CHARS]
    answered = " ".join((previous_reply or "").split())[:_REFERENT_REPLY_CHARS]
    tail = f"; the assistant answered: {answered}" if answered else ""
    return f"{text}\n\n{EARLIER_MARK} the person asked: {asked}{tail})"

"""Lines AURA already understands (ADR-093, amended 2027-01-01).

Each entry is written by hand, in code review, and says what the line means. Two kinds:

* a **fault** gets a plain name, what it means for people, and a fixed seriousness, the same from its first sighting;
* a **note** is a line that looks like a problem and is none. It is counted, never listed as a fault, and its entry
  must say why it is harmless.

A note matches a whole line, so a line with one more thing in it is not hidden. A line with a traceback or a critical
level is never a note. A line no entry matches goes on to ``findings.py`` and is always judged there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping

from ..domain.care import CareFault, FaultKind, Severity

__all__ = ["KNOWN", "KnownLine", "describe", "fingerprint_of", "known_line", "note_words"]

Words = Mapping[str, str]


@dataclass(frozen=True, slots=True)
class KnownLine:
    key: str
    #: The whole message, without its date, level and program name.
    line: re.Pattern[str]
    name: Words
    #: For a fault what it means; for a note why it is harmless.
    meaning: Words
    #: ``None`` makes it a note.
    severity: str | None = None
    part: str | None = None
    #: Only in these services. Empty: wherever AURA's own code runs, for a sentence only AURA's code writes.
    services: tuple[str, ...] = ()
    #: Something else the same moment must show: the traceback, or for the database another line of the same failure.
    beside: re.Pattern[str] | None = None


def _line(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _fault(key: str, severity: str, part: str, pattern: str, en: tuple[str, str], ar: tuple[str, str], *,
           services: tuple[str, ...] = (), beside: str | None = None) -> KnownLine:
    return KnownLine(key, _line(pattern), {"en": en[0], "ar": ar[0]}, {"en": en[1], "ar": ar[1]}, severity, part,
                     services, re.compile(beside, re.IGNORECASE) if beside else None)


def _note(key: str, pattern: str, en: tuple[str, str], ar: tuple[str, str], *services: str) -> KnownLine:
    return KnownLine(key, _line(pattern), {"en": en[0], "ar": ar[0]}, {"en": en[1], "ar": ar[1]}, services=services)


_WORKERS = ("aura-worker", "aura-learning-worker", "aura-beat")
_PAGES = ("AURA-Admin", "AURA-Web")

#: The first entry that matches a line decides.
KNOWN: tuple[KnownLine, ...] = (
    _fault("graph-blocked", Severity.MEDIUM, "knowledge.graph", r"deadlock detected",
           ("Two knowledge updates blocked each other, and one was lost",
            "Some links between topics are missing from the knowledge map. The documents are safe, and search finds them."),
           ("تحديثين للمعرفة وقفوا بعض، وواحد منهم ضاع",
            "في روابط بين المواضيع ناقصة من خريطة المعرفة. المستندات نفسها سليمة والبحث بيلاقيها."),
           services=("Postgres",), beside=r'relation "aura_graph_'),
    _fault("writes-blocked", Severity.MEDIUM, "platform.database", r"deadlock detected",
           ("Two updates blocked each other, and the database stopped one",
            "What the stopped one was saving may be missing."),
           ("تحديثين وقفوا بعض، وقاعدة البيانات وقّفت واحد منهم",
            "ممكن اللي كان بيتحفظ فيه يكون ناقص."),
           services=("Postgres",)),
    _fault("search-contact", Severity.MEDIUM, "knowledge.web",
           r"(?:OSM|openstreetmap|wikidata|wikipedia)(?:: can't register engine .*|: engine setup was not successful"
           r"| engine requires general\.contact_url.*)",
           ("Web search starts without Wikipedia, Wikidata and OpenStreetMap",
            "Answers from the web can never use these three. The search service needs a contact address in its settings."),
           ("البحث على الويب بيبدأ من غير ويكيبيديا وويكي داتا وOpenStreetMap",
            "إجابات الويب مش هتقدر تستخدم التلاتة دول. خدمة البحث محتاجة عنوان تواصل في إعداداتها."),
           services=("searxng",)),
    _fault("cache-lost", Severity.LOW, "platform.jobs", r"redis cache operation failed",
           ("A background worker lost the shared cache for a while", "It carried on without it, only slower."),
           ("خدمة شغّالة في الخلفية فقدت الذاكرة المشتركة شوية", "كمّلت من غيرها، بس أبطأ."),
           services=_WORKERS),
    _fault("cache-lost", Severity.LOW, "platform.jobs", r"prompt pin sync failed; keeping the last known pins",
           ("A background worker lost the shared cache for a while", "It carried on without it, only slower."),
           ("خدمة شغّالة في الخلفية فقدت الذاكرة المشتركة شوية", "كمّلت من غيرها، بس أبطأ."),
           services=_WORKERS, beside=r"redis"),

    _note("relay-off", r"host-agent relay off: a paired desktop is reachable only from the gateway worker holding its "
          r"socket, so run one worker \(AURA_WORKERS=1\)",
          ("The link to paired computers is off in a background job", "Background jobs never use it."),
          ("الربط بالكمبيوترات مقفول في خدمة خلفية", "الخدمات دي عمرها ما بتستخدمه."),
          *_WORKERS, "aura-cloud-cleanup"),
    _note("json-mode", r"no enabled provider declares SUPPORTS_JSON_MODE=true: [^\n]*",
          ("No AI model is marked for strict form answers", "The clean-up job never asks a model for anything."),
          ("مفيش موديل متعلّم إنه بيرد في شكل ثابت", "خدمة التنضيف عمرها ما بتسأل موديل."),
          "aura-cloud-cleanup"),
    _note("provider-allowed", r"(?:remote inference host|hosted open-weight inference|Claude inference) permitted by "
          r"AURA_ALLOW_[A-Z_]+(?: \(ADR-\d+\))?(?:; [^\n]*)?",
          ("An outside AI provider is allowed", "You switched it on. AURA repeats it at each start."),
          ("في مزوّد ذكاء اصطناعي خارجي مسموح بيه", "إنت اللي شغّلته. AURA بتكررها كل ما تبدأ.")),
    _note("provider-private", r"(?:hosted|Claude) provider may receive SENSITIVE content \([^)]*\): "
          r"AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION=sensitive",
          ("An outside AI provider may read private content", "You switched it on. AURA repeats it at each start."),
          ("في مزوّد خارجي مسموح له يقرا محتوى خاص", "إنت اللي شغّلته. AURA بتكررها كل ما تبدأ.")),
    _note("no-docker", r"sandbox\.enabled is set but no Docker daemon is reachable; [^\n]*",
          ("No local place to run code in a background worker", "Code runs in cloud workspaces, not in this worker."),
          ("مفيش مكان محلي لتشغيل الكود في خدمة خلفية", "الكود بيشتغل في مساحات السحابة، مش في الخدمة دي."), *_WORKERS),
    _note("old-search", r"Failed to connect to Qdrant Cloud: [^\n]* Falling back to local disk storage\.",
          ("The old search code could not connect", "AURA's search uses a newer connection of its own."),
          ("كود البحث القديم ما قدرش يتصل", "بحث AURA بيستخدم اتصال أحدث خاص بيه."), *_WORKERS),
    _note("old-search", r"\S+/qdrant_client/qdrant_remote\.py:\d+: UserWarning: Failed to obtain server version\. [^\n]*",
          ("The old search code could not connect", "AURA's search uses a newer connection of its own."),
          ("كود البحث القديم ما قدرش يتصل", "بحث AURA بيستخدم اتصال أحدث خاص بيه."), *_WORKERS),
    _note("model-download", r"Warning: You are sending unauthenticated requests to the HF Hub\. [^\n]*",
          ("A model file is fetched without an account", "The files are public, so no account is needed."),
          ("ملف موديل بيتحمّل من غير حساب", "الملفات عامة، فمش محتاجة حساب.")),
    _note("search-unused", r"(?:torch|ahmia): can't register engine \(loading engine failed\)",
          ("Two search sites on the dark web stay off", "AURA never searches them."),
          ("موقعين بحث على الويب المظلم مقفولين", "AURA عمرها ما بتبحث فيهم."), "searxng"),
    _note("search-address", r"X-Forwarded-For nor X-Real-IP header is set!",
          ("The search service sees no visitor address", "Only AURA itself calls it, so there is no visitor."),
          ("خدمة البحث مش شايفة عنوان زائر", "AURA بس اللي بتكلمها، فمفيش زائر أصلًا."), "searxng"),
    _note("page-closed", r"Error: aborted",
          ("A browser closed a page early", "Nobody lost anything."),
          ("متصفح قفل صفحة قبل ما تخلص", "محدش خسر حاجة."), *_PAGES),
    _note("page-probe", r"Error: The Server Reference ID did not match the expected format\. Received \"[^\"\n]{0,80}\"\.",
          ("Someone sent a made-up request to a page", "It was refused. Strangers' scanners do this all day."),
          ("حد بعت طلب متألّف لصفحة", "اترفض. برامج الفحص بتاعة الغرباء بتعمل كده طول اليوم."), *_PAGES),
    _note("page-steps", r"\s+at [^\n]+|  code: '[A-Z]+'|\}|Read more: https://nextjs\.org/docs/messages/[\w\-]+",
          ("The lines under a page's error", "They only repeat where it happened. The error itself has its own line."),
          ("السطور اللي تحت خطأ في صفحة", "بتكرر مكانه بس. الخطأ نفسه له سطر لوحده."), *_PAGES),
    _note("app-link", r"upstream sent too big header while reading response header from upstream, [^\n]*"
          r"request: \"GET /android HTTP/[\d.]+\"[^\n]*",
          ("The Android download took its second way", "The visitor was sent to the download all the same."),
          ("تحميل تطبيق أندرويد مشي من الطريق التاني", "الزائر وصل للتحميل برضه."), "AURA-Web"),
)

_PREFIX = "known:"
_CHECK = re.compile(r"the check ([\w\-]{1,60}) fails on main")
#: What a check on GitHub is for, for the ones whose name does not say it.
_CHECKS: Mapping[str, Words] = {
    "assurance-nightly": {"en": "Its AI answers come from a small test model, not from your live ones.",
                          "ar": "إجاباته بتيجي من موديل تجربة صغير، مش من الموديلات الشغّالة عندك."},
    "web-app-main-channel": {"en": "It builds the website and makes sure that it is live at its address.",
                             "ar": "بيبني الموقع وبيتأكد إنه شغّال على عنوانه."},
    "web-service-guard": {"en": "It makes sure that the website's address shows AURA.",
                          "ar": "بيتأكد إن عنوان الموقع بيفتح AURA."},
    "backend-ci": {"en": "It tests AURA's server code.", "ar": "بيختبر كود سيرفر AURA."},
    "admin-ci": {"en": "It tests this console.", "ar": "بيختبر لوحة التحكم دي."},
    "client-ci": {"en": "It tests the phone, Windows and web app.", "ar": "بيختبر تطبيق الموبايل وويندوز والويب."},
}


def known_line(service: str, message: str, *, beside: str = "", whole: bool = True) -> KnownLine | None:
    """The entry this line has. ``whole`` is false for a line that may not be a note: one with a traceback, or one
    its program calls critical."""
    for entry in KNOWN:
        if entry.services and service not in entry.services:
            continue
        if entry.severity is None and not whole:
            continue
        if entry.line.fullmatch(message) and (entry.beside is None or entry.beside.search(beside)):
            return entry
    return None


def fingerprint_of(entry: KnownLine, service: str) -> str:
    return f"{_PREFIX}{entry.key}:{service}"[:120]


def describe(fault: CareFault) -> tuple[Words, Words | None] | None:
    """The name and the meaning to show, read from the code as it is now. ``None`` when AURA doesn't know the fault."""
    if fault.fingerprint.startswith(_PREFIX):
        key = fault.fingerprint.split(":")[1]
        entry = next((k for k in KNOWN if k.key == key and k.severity is not None), None)
        return (entry.name, entry.meaning) if entry else None
    check = _CHECK.fullmatch(fault.title) if fault.kind == FaultKind.CHECK else None
    if check:
        name = check.group(1)
        return {"en": f"GitHub check fails: {name}", "ar": f"اختبار على GitHub بيفشل: {name}"}, _CHECKS.get(name)
    return None


def note_words(key: str) -> tuple[Words, Words] | None:
    entry = next((k for k in KNOWN if k.key == key and k.severity is None), None)
    return (entry.name, entry.meaning) if entry else None

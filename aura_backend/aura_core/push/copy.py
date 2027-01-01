"""The words of every push, in the two languages the app ships (KAN-335).

Generic on purpose (ADR-060): a push shows on a lock screen, so none of this names a goal, a file or
a command. ``include_detail`` is the one exception and is appended by the notifier, not here.

The language follows the repo's Arabic convention (``text.normalize_language``: ``ar`` / ``en``, any
regional tag accepted). Anything else, or nothing, falls back to English, so a missing or odd value
can never lose a push. Arabic copy matches the app's own Egyptian-leaning wording (``app_ar.arb``);
the brand stays ``AURA`` in both.
"""

from __future__ import annotations

from ..text.language import normalize_language

__all__ = ["DEFAULT_LANGUAGE", "push_text", "push_language"]

DEFAULT_LANGUAGE = "en"

# key -> {language: (title, body)}. Every key must have both languages (pinned by a test).
_COPY: dict[str, dict[str, tuple[str, str]]] = {
    "approval_needed": {
        "en": ("AURA needs you", "A step is waiting for your approval."),
        "ar": ("AURA محتاجك", "في خطوة مستنية موافقتك."),
    },
    "agent_paused": {
        "en": ("AURA", "An agent was paused after repeated failures."),
        "ar": ("AURA", "وكيل اتوقف مؤقتًا بعد أخطاء متكررة."),
    },
    "plan_ready": {
        "en": ("AURA", "A plan is ready for your review."),
        "ar": ("AURA", "في خطة جاهزة لمراجعتك."),
    },
    "task_finished": {
        "en": ("AURA", "A task has finished."),
        "ar": ("AURA", "مهمة خلصت."),
    },
    "task_reminder": {
        "en": ("AURA", "You have a reminder. Open Tasks to see it."),
        "ar": ("AURA", "عندك تذكير. افتح المهام عشان تشوفه."),
    },
    "care_critical": {
        "en": ("AURA", "System care found a critical fault. Open the console to see it."),
        "ar": ("AURA", "العناية بالنظام لقت عطل خطير. افتح لوحة التحكم عشان تشوفه."),
    },
    "chat_reply": {
        "en": ("AURA", "You have a new reply."),
        "ar": ("AURA", "عندك رد جديد."),
    },
    "session_finished": {
        "en": ("AURA", "A code session has finished."),
        "ar": ("AURA", "جلسة كود خلصت."),
    },
    "session_failed": {
        "en": ("AURA", "A code session has failed."),
        "ar": ("AURA", "جلسة كود فشلت."),
    },
    "test": {
        "en": ("AURA", "Alerts work on this phone."),
        "ar": ("AURA", "التنبيهات شغالة على الموبايل ده."),
    },
}


def push_language(language: object) -> str:
    """``"ar"`` or ``"en"``; English for anything unsupported, so a bad value never drops a push."""
    return normalize_language(language) or DEFAULT_LANGUAGE


def push_text(key: str, language: object = None) -> tuple[str, str]:
    """``(title, body)`` for a push kind in ``language``. An unknown key is a programming error."""
    return _COPY[key][push_language(language)]

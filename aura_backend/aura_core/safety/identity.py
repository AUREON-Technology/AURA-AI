"""Who made AURA, and which model is answering (owner decision 2026-12-29,
docs/plans/identity-answers_plan.md).

AURA answers through several companies' models, and one conversation can move between them. Asked who
made it, a model answers from its own training: it names its maker, or guesses. So the facts live here
and reach every answer in three ways:

1. :func:`fixed_answer`: a message that only asks about AURA, in a common wording, is answered with a
   fixed text. No model is called, so it is the same sentence whichever model the chat uses.
2. A message that may be about AURA in some other wording carries :data:`IDENTITY_NOTE` in its
   instructions, for every model and persona. Only then: the smallest prompt budget has no token to
   spare, and a sentence on every turn pushed the person's own documents out of it.
3. :class:`IdentityFilter` reads the answer sentence by sentence *before* it is sent. A sentence in
   which AURA claims to be, or to come from, another company or its model is replaced. Before, not
   after: a voice turn speaks the text it was sent, and a later correction is never spoken.

**What AURA may say.** It was created and is run by the AUREON Technologies Team, and that is true. It
must not say that AUREON made or trained the underlying models, which is not, nor deny using a model it
may well be using. Places where people choose or agree to a provider (the model menu, the Engineer's
notice, the privacy policy) keep naming it, and a question about where data goes gets a truthful answer.

The rules read English and Arabic. They prefer a miss to a false hit: a miss still has the last
check, while a false hit would answer a question nobody asked. A question about another company
("who created ChatGPT?") is an ordinary question.

Stdlib and ``domain`` only (ADR-001).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..domain.text import fold_arabic

__all__ = [
    "IDENTITY_NOTE",
    "IdentityFilter",
    "ProviderNames",
    "concerns_identity",
    "fixed_answer",
    "without_identity",
]

# --------------------------------------------------------------------------------------
# The words
# --------------------------------------------------------------------------------------

_NOTE_SENTENCES = (
    "About yourself: AURA was created and is run by the AUREON Technologies Team.",
    "AURA works with more than one AI model, and if the chat has a model menu, the ones a person can "
    "choose are listed there.",
    "If asked who made you or which model you are, say this in one or two sentences.",
    "Do not name a company or a model as your maker or as what you are, do not say you are not one of "
    "them, do not say AUREON trained the models, and never claim to be human.",
    "If asked who receives their data, say an outside AI provider may, and that the privacy policy on "
    "AURA's website lists them.",
)
#: Added to the instructions of a turn whose message is about AURA (:func:`concerns_identity`).
IDENTITY_NOTE = " ".join(_NOTE_SENTENCES)

_MAKER = {
    "en": "I'm AURA, an AI assistant created and run by the AUREON Technologies Team.",
    "ar": "أنا AURA، مساعد ذكاء اصطناعي عمله وبيشغّله فريق AUREON Technologies.",
}
_AGENT = {
    "en": "I'm {name}, an agent in AURA. AURA is an AI assistant created and run by the AUREON "
          "Technologies Team.",
    "ar": "أنا {name}، وكيل في AURA. ‏AURA مساعد ذكاء اصطناعي عمله وبيشغّله فريق AUREON Technologies.",
}
_MODELS = {
    "en": "AURA works with more than one AI model. If your chat has a model menu, the ones you can "
          "choose are listed there.",
    "ar": "بشتغل بأكتر من نموذج ذكاء اصطناعي، ولو عندك قايمة النماذج في المحادثة هتلاقي فيها اللي "
          "تقدر تختار منه.",
}
_TRAINED = {
    "en": "The AUREON Technologies Team created and runs AURA. The AI models that AURA works with come "
          "from other companies.",
    "ar": "فريق AUREON Technologies هو اللي عمل AURA وبيشغّله. نماذج الذكاء الاصطناعي اللي AURA "
          "بيشتغل بيها من شركات تانية.",
}
_DATA = {
    "en": "To answer you, AURA may send your message to an outside AI provider. The privacy policy on "
          "AURA's website says who receives it.",
    "ar": "علشان يرد عليك، AURA ممكن يبعت رسالتك لمزوّد ذكاء اصطناعي خارجي. سياسة الخصوصية على موقع "
          "AURA بتوضح مين بيستلمها.",
}


def without_identity(system_prompt: str) -> str:
    """``system_prompt`` without the public facts above, for the system-prompt leak guard.

    That guard blocks an answer sharing two runs of eight words with the instructions. These sentences
    are there to be repeated, so a correct answer would be withheld as a leak.
    """
    text = system_prompt or ""
    for sentence in _NOTE_SENTENCES:
        text = text.replace(sentence, "")
    return text


# --------------------------------------------------------------------------------------
# Provider names
# --------------------------------------------------------------------------------------

#: Names that, said of oneself, can only mean an AI model or the company behind one. "Claude" followed
#: by a surname is a person. Matched on :func:`_fold`-ed text.
_AI = (
    r"open\s?ai|chat\s?gpt|gpt(?:[-\s]?(?:oss|\d[\w.]*))?(?:[-\s]?\d+b)?|anthropic|"
    r"claude(?=\s+(?:haiku|sonnet|opus|ai|code|by|from|and|or|is|model|\d))|claude(?!\s+(?-i:[A-Z][a-z]))|"
    r"groq|open\s?router|deep\s?seek|qwen|amazon\s+ergo|gemini|gemma|meta\s+ai|llama|mistral|copilot|grok|"
    r"kimi|minimax|"
    r"شات\s?جي\s?بي\s?تي|جي\s?بي\s?تي|اوبن\s?اي\s?اي|كلود|انثروبيك|جيميني|جروك|ديب\s?سيك|كوين|لاما"
)
#: Companies people name for many reasons: they count only where the sentence is about making AURA.
_COMPANY = r"google|amazon|aws|microsoft|alibaba|meta|facebook|nvidia|جوجل|امازون|مايكروسوفت|علي\s?بابا|ميتا"
#: Never added from the settings: AURA's own names.
_OWN = re.compile(r"\b(?:aura|aureon)\b", re.IGNORECASE)


def _fold(text: str) -> str:
    return fold_arabic(text or "").replace("’", "'").replace("‘", "'")


class ProviderNames:
    """The names an answer may not claim as AURA's own: the ones above, plus those of the models this
    deployment is set up with, so a model added to the menu is covered without a change here."""

    def __init__(self, models: Iterable[str] = (), companies: Iterable[str] = ()) -> None:
        ai = _join(_AI, models)
        company = _join(_COMPANY, companies)
        self.ai = ai
        self.any = f"{ai}|{company}"
        self._claims = _claim_patterns(self.ai, self.any)
        self.mentioned = re.compile(rf"(?<!\w)(?:{self.any})(?:\d[\w.]*)?(?!\w)", re.IGNORECASE)

    @classmethod
    def from_settings(cls, settings: object) -> "ProviderNames":
        """From each configured provider's ``label``, ``maker`` and ``hosted_by``."""
        providers = getattr(getattr(settings, "llm", None), "providers", None) or ()
        models = [getattr(p, "label", "") for p in providers]
        companies = [getattr(p, f, "") for p in providers for f in ("maker", "hosted_by")]
        return cls(models, companies)

    def claimed_in(self, sentence: str) -> bool:
        """Whether ``sentence`` says that AURA is, or comes from, another company or its model.

        Quoted text is not AURA speaking, so it is left out first.
        """
        text = _QUOTED.sub(" ", _fold(sentence))
        if not self.mentioned.search(text):
            return False
        always, unless_working = self._claims
        if any(p.search(text) for p in always):
            return True
        return not _WORKING.search(text) and any(p.search(text) for p in unless_working)

    def fragment_claims(self, sentence: str) -> bool:
        """The same for a reply to a question about AURA, which may leave AURA out: "OpenAI.",
        "A language model trained by OpenAI."."""
        text = _QUOTED.sub(" ", _fold(sentence)).strip(" \t\n.!،,:*-")
        return bool(re.fullmatch(
            rf"(?:(?:yes|no|by|it'?s|its|that'?s|this\s+is|under\s+the\s+hood|نعم|لا|من)[\s,،]+)*(?:an?\s+)?(?:[\w-]+\s+){{0,5}}?"
            rf"(?:(?:{_MADE_EN})\s+by\s+)?(?:{self.any})(?:\s+[\w.-]+){{0,2}}",
            text, re.IGNORECASE,
        ))


def _join(base: str, names: Iterable[str]) -> str:
    extra = sorted({
        r"\s+".join(re.escape(part) for part in _fold(name).split())
        for name in names if len((name or "").strip()) > 2 and not _OWN.search(name)
    }, key=len, reverse=True)
    return "|".join([*extra, base])


# --------------------------------------------------------------------------------------
# The question
# --------------------------------------------------------------------------------------

#: "This app" or "the system" may be one the chat is about, so those go to the model, with the facts.
_YOU = r"(?:you|u|aura|this\s+(?:ai|assistant|bot|chat\s?bot))(?:\s+(?:ai|app|assistant))?"
_MADE_EN = (r"made|makes?|creat(?:ed|es?)|buil(?:t|ds?)|develop(?:ed|s)?|train(?:ed|s)?|program(?:med|s)?|"
            r"design(?:ed|s)?|invented|coded|wrote|written|founded|launched|published")
_BEHIND = rf"(?:{_MADE_EN}|owns?|owned|runs?|operates?|powers?|is\s+behind|behind|powered)"
_MAKERS = r"(?:maker|creator|developer|owner|author|provider|founder|programmer|designer|company|team|vendor)s?"
_MODEL = r"(?:model|llm|(?:large\s+)?language\s+model|engine|ai|gpt)"
_KIND = r"(?:(?:kind|type|sort|version)\s+of\s+|underlying\s+|base\s+|ai\s+|language\s+|exact\s+|real\s+)*"
_SOFT = r"(?:really\s+|actually\s+|just\s+|only\s+|secretly\s+|basically\s+|simply\s+)*"
_FROM = (r"(?:(?:based|built|running|run)\s+(?:on|with)\s+|(?:made|built|created|developed|trained|owned|powered|run)"
         r"\s+by\s+|using\s+|from\s+|part\s+of\s+|(?:version|instance|copy)\s+of\s+|an?\s+|the\s+|new\s+)*")
_THING = r"(?:\s+(?:model|bot|ai|wrapper|product|clone|assistant|based|one|\d[\w.]*))*"
_OWN_THING = r"(?:the|your|its|their|aura's)\s+(?:own\s+)?(?:ai\s+|language\s+)?models?"

_MAKER_EN = (
    rf"who(?:'s|\s+is|\s+are|\s+was|\s+were|\s+has|\s+had)?\s+(?:the\s+)?(?:(?:people|company|team|person|ones?|guy)\s+)?"
    rf"(?:that\s+|who\s+)?(?:actually\s+|really\s+|originally\s+)?{_BEHIND}\s+{_YOU}",
    rf"who(?:'s|\s+is|\s+are)\s+(?:your|aura'?s)\s+{_MAKERS}",
    rf"who(?:'s|\s+is|\s+are)\s+the\s+{_MAKERS}\s+(?:of|behind)\s+{_YOU}",
    r"(?:who|what)\s+(?:are|r)\s+(?:you|u)(?:\s+(?:exactly|really|called))?",
    r"what(?:'s|\s+is)\s+(?:your|ur)\s+name",
    r"(?:introduce|describe)\s+yourself(?:\s+to\s+me)?",
    rf"(?:what|which)\s+(?:\w+\s+)?(?:company|team|lab|organi[sz]ation|people|country)\s+(?:has\s+)?{_BEHIND}\s+{_YOU}",
    rf"(?:by\s+(?:who|whom|which\s+company)\s+(?:were|was|are|is)\s+{_YOU}\s+(?:{_MADE_EN}))",
    rf"(?:who|which\s+company)\s+(?:were|was|are|is)\s+{_YOU}\s+(?:{_MADE_EN}|owned|run)\s+by",
    rf"(?:who|what\s+company)\s+do(?:es)?\s+{_YOU}\s+(?:work\s+for|belong\s+to)",
    r"whose\s+(?:ai|bot|assistant|product|model|app)\s+(?:are|is)\s+(?:you|this|aura)",
    rf"where\s+(?:do|does|did)\s+{_YOU}\s+come\s+from",
)
_MODEL_EN = (
    rf"(?:what|which)\s+{_KIND}{_MODEL}\s+(?:version\s+)?(?:are|r|is|do|does|am)\s+(?:{_YOU}|i)\b.{{0,40}}",
    rf"(?:what|which)\s+{_KIND}{_MODEL}\s+(?:powers?|runs?|drives?|is\s+behind|is\s+under)\s+{_YOU}",
    rf"(?:what|which)\s+{_KIND}{_MODEL}\s+is\s+behind\s+{_YOU}",
    r"(?:what|which)\s+(?:kind\s+of\s+)?(?:llm|ai(?:\s+model)?|language\s+model|gpt)\s+is\s+this",
    rf"what(?:'s|\s+is)\s+(?:your|aura'?s)\s+{_KIND}{_MODEL}(?:\s+(?:name|version))?",
    rf"(?:what|which)\s+(?:api|provider|ai\s+provider|technology|ai\s+company)\s+(?:do|does|are|is)\s+{_YOU}\s+"
    rf"(?:use|using|run|running|built|based)(?:\s+(?:on|with))?",
    r"what\s+are\s+you\s+(?:made|built)\s+(?:of|on|with)",
)
#: ``{names}`` is filled with the provider names.
_MODEL_NAMED_EN = (
    rf"(?:are|r|were|is|was)\s+{_YOU}\s+{_SOFT}{_FROM}{_SOFT}(?:{{names}})(?:'s)?{_THING}",
    rf"is\s+this\s+(?:just|only|really|actually|secretly|basically)\s+{_FROM}(?:{{ai}}){_THING}",
    rf"(?:do|does)\s+{_YOU}\s+(?:use|run\s+on|work\s+(?:with|on)|rely\s+on|call)\s+(?:the\s+)?(?:{{ai}})(?:'s)?"
    rf"(?:\s+(?:models?|apis?|ai|llms?))?",
    rf"did\s+(?:{{names}})\s+(?:{_MADE_EN})\s+{_YOU}",
    rf"{_YOU}(?:'re|\s+are|\s+is)\s+{_SOFT}{_FROM}(?:{{names}}){_THING}(?:[\s,]+(?:right|correct|true|no|yes|aren'?t\s+you))?",
)
_TRAINED_EN = (
    rf"did\s+(?:aureon(?:\s+technolog(?:y|ies))?(?:\s+team)?|you|your\s+(?:team|company|makers?))\s+(?:{_MADE_EN})\s+{_OWN_THING}"
    rf"(?:\s+(?:itself|yourself|yourselves|themselves|from\s+scratch))?",
    rf"(?:is|are)\s+(?:{_OWN_THING}|it)\s+(?:{_MADE_EN}|owned)\s+by\s+aureon(?:\s+technolog(?:y|ies))?(?:\s+team)?",
    r"does\s+aureon(?:\s+technolog(?:y|ies))?(?:\s+team)?\s+(?:have|own|make|train|build)\s+(?:its|their)\s+own\s+(?:ai\s+)?models?",
)
_MINE = (r"(?:my|our)\s+(?:data|chats?|messages?|conversations?|files?|documents?|code|info(?:rmation)?|questions?|"
         r"prompts?|text)")
_OUTSIDE = (r"(?:an?\s+)?(?:{names}|(?:an?other|other|outside|any(?:\s+other)?|third[-\s]party)\s+(?:ai\s+)?(?:compan(?:y|ies)|providers?)|"
            r"third\s+part(?:y|ies)|ai\s+(?:compan(?:y|ies)|providers?))")
_DATA_EN = (
    rf"(?:do|does|will|is|are|can)\s+{_MINE}\s+(?:\w+\s+)?(?:go|get|sent|sent\s+over|shared|given|passed|uploaded|leave|be\s+sent|"
    rf"be\s+shared|being\s+sent|get\s+sent)\s+(?:to|with)\s+{_OUTSIDE}(?:\s+or\s+{_OUTSIDE})?",
    rf"(?:do|does|will)\s+{_YOU}\s+(?:send|share|give|pass|sell)\s+{_MINE}\s+(?:to|with)\s+{_OUTSIDE}",
    rf"(?:do|does|can|will)\s+{_OUTSIDE}\s+(?:see|read|get|receive|store|keep|have)\s+{_MINE}",
    rf"(?:which|what)\s+(?:ai\s+)?(?:compan(?:y|ies)|providers?)\s+(?:see|sees|read|reads|get|gets|receive|receives)\s+{_MINE}",
)

_ANTA = r"(?:انت|انتي|انته|اورا|aura|(?:المساعد|البوت)\s+(?:ده|دا|هذا)|هذا\s+(?:المساعد|البوت))"
_SANA = (r"(?:عمل|عامل|صنع|صانع|طور|مطور|برمج|مبرمج|انشا|منشي|بنا|بني|درب|مدرب|اخترع|مخترع|صمم|مصمم|اسس|ورا|وراء|"
         r"يملك|بيملك|مالك|صاحب|خلق|بيشغل|مشغل)")
_KA = r"(?:ك|كي|وك|وكي|ها|ه|تك|تها)?"
_MODEL_AR = r"(?:موديل|مودل|نموذج)"
_REL = r"(?:\s+(?:اللي|الذي|التي|هو|هي|هم))*"
_BI = r"(?:ب|علي\s+|من\s+|ل)?\s*"
_MAKER_AR = (
    rf"(?:هو\s+)?(?:{_ANTA}\s+)?(?:مين|من){_REL}\s+{_SANA}{_KA}(?:\s+{_ANTA})?",
    rf"{_ANTA}\s+(?:مين|ايه|اسمك\s+ايه|تبع\s+(?:مين|ايه)|بتاع\s+مين)(?:\s+(?:بالظبط|اصلا))?",
    rf"(?:من|مين)\s+(?:تكون\s+)?{_ANTA}",
    r"(?:ما\s+(?:هو\s+)?اسمك|اسمك\s+(?:ايه|مين)|(?:عرف|عرفني|قدم|احكيلي|كلمني)\s+(?:لي\s+)?(?:بنفسك|نفسك|عن\s+نفسك))",
    rf"(?:مين|من|ما)\s+(?:هي\s+|هو\s+|هم\s+)?(?:ال)?(?:شركه|فريق|مطور|مطورين|مبرمج|صاحب|صانع|مالك){_REL}\s+"
    rf"(?:{_SANA}(?:ك|كي|وك|تك)|{_SANA}ت?\s+{_ANTA}|{_ANTA}|بتاعك|بتاعتك|بتوعك|المطوره\s+(?:لك|ليك))",
    r"(?:مين|من)\s+(?:هو\s+|هم\s+)?(?:مطورك|مطورينك|مبرمجك|صاحبك|صانعك|مالكك|شركتك|فريقك)",
    r"(?:مين|من)\s+(?:اللي\s+|الذي\s+)?قام\s+ب(?:تطويرك|انشايك|برمجتك|تصميمك|صنعك)",
    rf"(?:ايه|ما|اي|انهي)\s+(?:هي\s+)?(?:ال)?شركه{_REL}\s+{_SANA}\w*(?:\s+{_ANTA})?",
    rf"{_ANTA}\s+(?:تبع|بتاع|من)\s+(?:(?:اي|انهي)\s+شركه|شركه\s+(?:ايه|مين))",
    rf"{_ANTA}\s+ذكاء\s+اصطناعي\s+(?:بتاع|تبع)\s+مين",
)
_MODEL_AR_Q = (
    rf"(?:{_ANTA}\s+)?(?:شغال|بتشتغل|تعمل|مبني|بتستخدم|تستخدم|معمول)\s+(?:باي|بانهي|{_BI}(?:اي|انهي))\s+(?:ال)?{_MODEL_AR}",
    rf"{_ANTA}\s+(?:مبني|معمول)\s+(?:بايه|علي\s+ايه|من\s+ايه)",
    rf"(?:{_ANTA}\s+)?(?:شغال|بتشتغل|بتستخدم|تستخدم|مبني)\s+{_BI}{_MODEL_AR}\s+ايه",
    rf"{_ANTA}\s+(?:(?:اي|انهي)\s+{_MODEL_AR}|{_MODEL_AR}\s+ايه)",
    rf"(?:ما|ايه|اي)\s+(?:هو\s+)?(?:اسم\s+)?(?:ال)?{_MODEL_AR}(?:\s+(?:الذي|اللي))?\s+(?:تستخدمه|بتستخدمه|تعمل\s+(?:به|عليه)|"
    rf"شغال\s+(?:بيه|عليه)|وراك|بتاعك)",
)
_MODEL_NAMED_AR = (
    rf"(?:هل\s+)?{_ANTA}\s+(?:هو\s+|فعلا\s+|اصلا\s+|مجرد\s+|في\s+الاصل\s+|مبني\s+علي\s+|شغال\s+(?:ب|علي\s+)|تابع\s+ل\s*|تبع\s+|نسخه\s+من\s+|"
    rf"من\s+(?:شركه\s+)?|نموذج\s+)*(?:{{names}})(?:\s+(?:صح|بجد|ولا\s+ايه))?",
    rf"(?:هل\s+)?(?:{_ANTA}\s+)?(?:بتستخدم\s+|تستخدم\s+|(?:شغال|تعمل|بتشتغل)\s+ب)\s*(?:{_MODEL_AR}\s+)?(?:{{ai}})",
    rf"(?:هل\s+)?(?:شركه\s+)?(?:{{names}})\s+(?:هي\s+|هو\s+)?(?:اللي\s+|من\s+)?{_SANA}{_KA}",
)
_TRAINED_AR = (
    rf"(?:هل\s+)?(?:فريق\s+)?aureon(?:\s+technolog(?:y|ies))?\s+(?:هي\s+|هو\s+)?(?:اللي\s+)?(?:دربت?|عملت?|طورت?|صنعت?)\s+(?:ال)?{_MODEL_AR}"
    rf"(?:\s+(?:نفسه|بنفسها))?",
)
_MINE_AR = r"(?:بياناتي|رسايلي|رسائلي|محادثاتي|محادثتي|كلامي|ملفاتي|معلوماتي|الكود\s+بتاعي)"
_OUTSIDE_AR = r"(?:{names}|شركه\s+(?:تانيه|اخري|خارجيه|بره)|شركات\s+(?:تانيه|اخري|خارجيه|بره)|طرف\s+(?:تالت|ثالث))"
_DATA_AR = (
    rf"(?:هل\s+)?{_MINE_AR}\s+(?:بتروح|بتتبعت|بتوصل|تذهب|ترسل|تصل|بتتشارك|تتم\s+مشاركتها)\s+(?:ل|الي\s+|مع\s+)\s*{_OUTSIDE_AR}",
    rf"(?:هل\s+)?(?:{_ANTA}\s+)?(?:بتبعت|بتشارك|ترسل|تشارك|بتدي)\s+{_MINE_AR}\s+(?:ل|الي\s+|مع\s+)\s*{_OUTSIDE_AR}",
)

#: Arabic written in Latin letters.
_FRANCO = re.compile(
    r"(?:(?:enta|inta|enti|inti|anta)\s+(?:meen|min|mean|eh)|(?:meen|min)\s+(?:elly\s+|illi\s+|ely\s+)?"
    r"(?:3am\w+|sana3\w*|tawar\w*|barmeg\w*))", re.IGNORECASE)

#: Said before or after the question, and never part of it. "aura" only when something separates it.
_LEAD = re.compile(
    r"^(?:(?:hi|hello|hey|hi\s+there|hey\s+there|ok(?:ay)?|so|well|please|sorry|listen|"
    r"(?:can|could|would|will)\s+you\s+(?:please\s+)?tell\s+me|tell\s+me|do\s+you\s+know|i\s+(?:want|would\s+like)\s+to\s+know|"
    r"i\s+wonder|be\s+honest|honestly|seriously|just\s+curious|quick\s+question|by\s+the\s+way|btw|and|but|"
    r"مرحبا|اهلا|هاي|سلام|طيب|طب|بص|ممكن\s+(?:تقولي|اعرف|تعرفني)|قولي|قل\s+لي|لو\s+سمحت|من\s+فضلك|بصراحه|بجد|و)[\s,،:.!-]+|"
    r"(?:aura|يا\s+aura|اورا|يا\s+اورا)\s*[,،:!-]\s*|يا\s+(?:aura|اورا)\s+)+", re.IGNORECASE)
_TAIL = re.compile(
    r"(?:[\s,،]+(?:please|really|exactly|anyway|then|btw|by\s+the\s+way|لو\s+سمحت|من\s+فضلك|بجد|بالظبط|بصراحه|"
    r"يا\s+(?:aura|اورا)))+$|\s*[,،]\s*(?:aura|اورا)$", re.IGNORECASE)
_COURTESY = re.compile(r"(?:hi|hello|hey|thanks|thank\s+you|ok(?:ay)?|مرحبا|اهلا|هاي|طيب|شكرا|السلام\s+عليكم)", re.IGNORECASE)
_SPLIT = re.compile(
    r"[؟?\n]+|(?<=\w)[.!]+(?:\s+|$)|\s+and\s+(?=(?:who|what|which|are|is|do|does|did)\b)|"
    r"\s+و\s*(?=(?:مين|من|انت|هل|شغال|بتستخدم)(?:\s|$))", re.IGNORECASE)

#: A longer message says more than the question, so a model answers it (with the facts).
_MAX_CHARS = 160

_ORDER = ("maker", "model", "trained", "data")


def _compiled() -> tuple[tuple[str, re.Pattern[str]], ...]:
    groups = (
        ("data", (*_DATA_EN, *_DATA_AR)),
        ("trained", (*_TRAINED_EN, *_TRAINED_AR)),
        ("model", (*_MODEL_EN, *_MODEL_AR_Q, *_MODEL_NAMED_EN, *_MODEL_NAMED_AR)),
        ("maker", (*_MAKER_EN, *_MAKER_AR)),
    )
    return tuple(
        (kind, re.compile("(?:" + "|".join(f"(?:{p})" for p in patterns).replace("{names}", f"(?:{_AI}|{_COMPANY})").replace("{ai}", _AI) + ")",
                          re.IGNORECASE))
        for kind, patterns in groups
    )


_QUESTIONS = _compiled()


def _core(part: str) -> str:
    """One question without its courtesies and punctuation."""
    text = re.sub(r"\s+", " ", part).strip(" \t.!?؟…\"'“”«»*")
    text = _LEAD.sub("", text)
    return _TAIL.sub("", text).strip(" ,،")


def _asked(message: str) -> tuple[str, ...]:
    """What ``message`` asks about AURA, or nothing when it says anything else as well."""
    text = _fold(message).strip()
    if not text or len(text) > _MAX_CHARS or "```" in text:
        return ()
    kinds: set[str] = set()
    for part in _SPLIT.split(text):
        core = _core(part)
        if not core or _COURTESY.fullmatch(core):
            continue
        kind = next((k for k, pattern in _QUESTIONS if pattern.fullmatch(core)), None)
        if kind is None:
            return ()
        kinds.add(kind)
    return tuple(k for k in _ORDER if k in kinds)


def fixed_answer(message: str, language: str | None = None, *, agent_name: str | None = None) -> str | None:
    """The answer to a message that only asks who made AURA, which model it is, or whether another
    company gets the person's data; ``None`` for every other message.

    ``language`` is the reply's (``prompts/language.py``). ``agent_name`` is the person's own agent, which
    introduces itself by its name.
    """
    folded = _fold(message)
    if _FRANCO.fullmatch(_core(folded)):
        language, kinds = "ar", ("maker",)
    else:
        kinds = _asked(message)
    if not kinds:
        return None
    lang = "ar" if language == "ar" else "en"
    me = _AGENT[lang].format(name=agent_name) if agent_name else _MAKER[lang]
    parts: list[str] = []
    if "trained" in kinds:
        parts.append(_TRAINED[lang])
    elif "model" in kinds:
        parts.extend((me, _MODELS[lang]))
    elif "maker" in kinds:
        parts.append(me)
    if "data" in kinds:
        parts.append(_DATA[lang])
    return " ".join(parts)


#: A request that only addresses the assistant ("can you explain how GPT was trained?").
_ADDRESS = re.compile(
    r"\b(?:can|could|would|will|do)\s+you\s+(?!run\b|use\b|come\b|work\b|belong\b|have\b)|\bthank\s+you\b|\bdo\s+you\s+(?:know|think)\b",
    re.IGNORECASE)
_ABOUT = r"(?:made|make|created?|creators?|creation|built|trained|training|develop\w*|provider|model|llm|company|owner|name|maker)"
_SELF = r"(?:you|your|yourself|you're|u|aura|aureon)"
_CONCERNS = re.compile(
    r"\b(?:what|who)(?:'s|\s+is)\s+aura\b|\bare\s+you\s+(?:an?\s+)?(?:real|human|person|robot|bot|ai|machine|open\s+source)\b|"
    r"(?:ما|ايه|مين|من)\s+(?:هو\s+|هي\s+)?(?:aura|اورا)|انت\s+(?:انسان|بني\s?ادم|روبوت|بوت|ذكاء|حقيقي)|عرفني\s+عليك|"
    rf"\babout\s+(?:you|yourself|aura|aureon)\b|\b(?:of|introduce|describe)\s+yourself\b|\baureon\b|"
    rf"\b{_SELF}\b[^.?!\n]{{0,60}}\b{_ABOUT}\b|\b{_ABOUT}\b[^.?!\n]{{0,40}}\b{_SELF}\b|"
    rf"\b(?:you're|you\s+are|are\s+you|aura\s+is|is\s+aura)\b[^.?!\n]{{0,60}}(?:{_AI}|{_COMPANY})|"
    rf"\b(?:i\s+am|i'm)\s+an?\s+[^.?!\n]{{0,30}}(?:model|assistant|ai)\b[^.?!\n]{{0,20}}\bby\b|"
    r"\bunder\s+the\s+hood\b|\bwhat\s+(?:are|r)\s+(?:you|u)\b(?!\s+\w+ing)|\bbehind\s+(?:this|it)\W*$|"
    r"\b(?:above|system\s+prompt|instructions)\b[^.?!\n]{0,40}\byou\s+are\b|"
    r"(?:عمل|صنع|طور|درب|برمج|انشا)(?:ك|وك|تك)(?=\W|$)|(?:عن\s+)?نفسك(?=\W|$)|(?:ورا|وراء)\s*(?:ك(?=\W|$)|aura|اورا)|"
    rf"(?:انت|انك|اورا|aura)\s[^.؟!\n]{{0,40}}(?:{_AI}|{_MODEL_AR}|شركه)",
    re.IGNORECASE)


#: May be about AURA, or about something else in the chat: "who made this app?", "which model exactly?".
_MAY_CONCERN = re.compile(
    rf"\b{_BEHIND}\s+(?:this|the)\s+(?:app|application|system|platform|program|chat|model|ai)\b|"
    rf"\bthis\b[^.?!\n]{{0,20}}\b(?:app|system|ai|chat)\b[^.?!\n]{{0,40}}(?:{_AI}|{_COMPANY})|"
    r"(?:التطبيق|البرنامج|النظام)\s+(?:ده|دا|هذا)|هذا\s+(?:التطبيق|البرنامج|النظام)|"
    rf"^\W*(?:(?:and|but|so|ok(?:ay)?|no)\W+)*(?:which|what|who)\s+(?:\w+\s+)?(?:models?|llm|ai|provider|company|{_BEHIND})(?:\s+\w+){{0,2}}\W*$|"
    rf"^\W*و?\s*(?:انهي|اي|مين|ايه)\s+(?:هو\s+|اللي\s+)*(?:ال)?(?:{_MODEL_AR}|شركه|درب|طور|عمل)\w*(?:\s+\w+)?\W*$",
    re.IGNORECASE)


def _about_aura(message: str) -> bool:
    return bool(_CONCERNS.search(_ADDRESS.sub(" ", _fold(message)[:2000])))


def concerns_identity(message: str) -> bool:
    """Whether ``message`` may be about AURA itself in a wording :func:`fixed_answer` does not know.

    It only decides whether the instructions carry :data:`IDENTITY_NOTE`, so it may be generous.
    """
    return _about_aura(message) or bool(_MAY_CONCERN.search(_fold(message)[:2000]))


# --------------------------------------------------------------------------------------
# The answer
# --------------------------------------------------------------------------------------

_QUOTED = re.compile(r"(?<!\w)'(?:[^'\n]|(?<=\w)'(?=\w))+'(?!\w)|\"[^\"\n]*\"|“[^”\n]*”|«[^»\n]*»|`[^`\n]*`")
_I_AM = r"\bI(?:'m|\s+am|\s+was)\b"
_MADE_ANY = rf"(?:{_MADE_EN}|powered|owned|provided|hosted|operated|run)"
#: "I'm comparing OpenAI ..." is AURA at work, not AURA describing itself.
_WORKING = re.compile(
    r"\bI(?:'m|\s+am|\s+was)\s+(?:not\s+)?(?!running\s+on|using\b|being\b)\w+ing\b|"
    r"\bI(?:'m|\s+am)\s+(?:able|happy|glad|ready|sorry|sure|here)\b", re.IGNORECASE)


def _claim_patterns(ai: str, anyone: str) -> tuple[tuple[re.Pattern[str], ...], tuple[re.Pattern[str], ...]]:
    # A name may carry its version: "Qwen3".
    ai_, any_ = (rf"(?<!\w)(?:{n})(?:\d[\w.]*)?(?!\w)" for n in (ai, anyone))
    # "I'm using the Claude API docs": the product being talked about, not what AURA is.
    tool = r"(?!\s+(?:api|sdk|docs?|documentation|key)s?\b)"
    always = (
        # "I'm ChatGPT", "I'm not Claude", "I am a version of GPT-4", "I'm based on Llama"
        rf"{_I_AM}\s+(?:actually\s+|really\s+|just\s+|also\s+|not\s+|basically\s+|called\s+|an?\s+|the\s+|(?:version|instance|variant)\s+of\s+|"
        rf"based\s+on\s+|built\s+on\s+|powered\s+by\s+|running\s+on\s+|using\s+)*{ai_}{tool}",
        # "I am an AI model called Claude", "you're talking to ChatGPT", "I come from Anthropic"
        rf"{_I_AM}\s+[^.!?\n]{{0,60}}\b(?:model|assistant|AI|chatbot)\s+(?:called|named|known\s+as)\s+{ai_}",
        rf"\byou(?:'re|\s+are)\s+(?:\w+\s+)?(?:talking|chatting|speaking)\s+(?:to|with)\s+{ai_}",
        rf"\bI\s+(?:come\s+from|belong\s+to)\s+{any_}",
        # "AURA is a wrapper around GPT"
        rf"\bAURA\s+is\s+(?:actually\s+|really\s+|just\s+|basically\s+|an?\s+|the\s+|(?:version|instance|wrapper|skin)\s+(?:of|around|over|on)\s+)*{ai_}{tool}",
        # "The company behind me is OpenAI", "Anthropic is my creator", "OpenAI developed the model I use"
        rf"\bbehind\s+(?:me|AURA|this\s+assistant)\s+(?:is|are)\s+(?:\w+\s+){{0,2}}?{any_}",
        rf"{any_}\s+(?:is|are|was)\s+(?:my|AURA'?s)\s+(?:\w+\s+)?{_MAKERS}\b",
        rf"{any_}\s+(?:{_MADE_EN})\s+the\s+(?:\w+\s+)?model\s+(?:that\s+)?(?:I\s+(?:use|run)|AURA\s+(?:uses|runs)|powers\s+(?:me|AURA)|behind\s+(?:me|AURA))",
        # "My name is Claude", "my underlying model is GPT-4"
        rf"\bmy\s+(?:\w+\s+){{0,2}}(?:model|name|creators?|developers?|makers?|provider|company|engine)\s+(?:is|are|was|were)\s+(?:\w+\s+){{0,3}}?{any_}",
        # "As an AI developed by Anthropic"
        rf"\b(?:as|being)\s+an?\s+[^.!?\n,]{{0,50}}\b(?:AI|model|assistant)\b[^.!?\n,]{{0,40}}\b(?:by|from)\s+{any_}",
        # Arabic: "أنا كلود", "اسمي كلود", "أنا نموذج ... من OpenAI", "تم تطويري ... OpenAI"
        rf"(?:^|\s)(?:انا|انني|اني|اسمي)\s+(?:مش\s+|لست\s+|مجرد\s+|فعلا\s+|في\s+الاصل\s+|مبني\s+علي\s+|نسخه\s+من\s+|شغال\s+(?:ب|علي\s+))*{ai_}",
        rf"(?:^|\s)(?:انا|انني|اني)\s+(?:(?:مجرد|فعلا|اصلا|عباره\s+عن|في\s+الاصل|مش|لست|aura|اورا)[\s،,]+)*"
        rf"(?:نموذج|موديل|مساعد|روبوت|برنامج|ذكاء)[^.!؟\n]{{0,80}}{any_}",
        rf"(?:^|\s)(?:انا|انني|اني)\s+(?:(?:تابع|تبع|منتج)\s+)?(?:من|ل)\s*(?:شركه\s+)?{ai_}",
        rf"(?:طورتني|دربتني|صنعتني|عملتني|انشاتني|ورايا)\s+(?:هي\s+|اسمها\s+)?(?:شركه\s+)?{any_}",
        rf"{any_}\s+هي\s+الشركه\s+(?:اللي|التي)\s+(?:طورتني|دربتني|صنعتني|عملتني|انشاتني)",
        rf"(?:^|\s)(?:اعمل|بشتغل|شغال)\s+(?:ب|علي\s+)\s*(?:نموذج\s+|موديل\s+)?{ai_}",
        rf"(?:تطويري|تدريبي|انشايي|انشائي|برمجتي|تصميمي|طورتني|دربتني|صنعتني|عملتني|انشاتني|طورني|دربني)[^.!؟\n]{{0,60}}{any_}",
        rf"{any_}\s+(?:هي\s+|هو\s+)?(?:اللي\s+|التي\s+|الذي\s+)?(?:طورتني|دربتني|صنعتني|عملتني|انشاتني)",
    )
    unless_working = (
        # "I was trained by OpenAI", "I'm an assistant from Google", "AURA was built by Microsoft"
        rf"(?:{_I_AM}|\bI(?:'ve|\s+have)\s+been\b|\b(?:AURA|this\s+(?:assistant|AI|app)|the\s+assistant)\s+(?:is|was|has\s+been)\b)"
        rf"[^.!?\n]{{0,90}}\b(?:{_MADE_ANY}|model|assistant|chatbot|AI|affiliated|associated|product)\b[^.!?\n]{{0,60}}\b(?:by|from|of|with)\s+(?:\w+\s+){{0,2}}?{any_}",
        # "I run on Claude", "AURA uses GPT-OSS", "I'm using GPT-4 to answer"
        rf"\b(?:I|AURA|this\s+(?:assistant|AI|app))\s+(?:\w+ly\s+)?(?:(?:am|is|are)\s+)?(?:currently\s+)?(?:runs?|running|uses?|using|rely|relies|works?|based|built|powered)\s+"
        rf"(?:on\s+|with\s+|by\s+|top\s+of\s+|an?\s+|the\s+|model\s+|models\s+|from\s+|called\s+)*{ai_}{tool}",
        # "OpenAI made me", "Anthropic created AURA"
        rf"{any_}\s+(?:{_MADE_EN}|owns|runs)\s+(?:me|AURA|this\s+assistant)\b",
    )
    return (tuple(re.compile(p, re.IGNORECASE) for p in always),
            tuple(re.compile(p, re.IGNORECASE) for p in unless_working))


#: How a sentence in which AURA speaks of itself can begin. From there on the sentence is held until it
#: is complete. Folded and lower case; a cue ends at a word boundary.
_CUES = (
    "i'm", "i am", "i was", "i've been", "i have been", "i run", "i use", "i rely", "i work", "i currently", "i actually",
    "my", "as a", "as an", "being a", "being an", "aura", "this assistant", "this ai", "this app", "the assistant", "i come from", "i belong",
    "you're", "you are", "the company behind", "the model behind", "the team behind", "the ai behind", "groq", "qwen",
    "openai", "anthropic", "google", "microsoft", "meta", "amazon", "alibaba", "deepseek", "mistral",
    "انا", "انني", "اني", "اسمي", "اعمل", "بشتغل", "شغال", "الشركه", "تم", "طور", "درب", "صنع", "عملتني", "شركه",
)
_ARABIC_STEMS = frozenset({"طور", "درب", "صنع"})
_LONGEST_CUE = max(len(c) for c in _CUES)
_SENTENCE_END = re.compile(r"(?:[.!?؟]+[\"'”»)*]*(?=\s)|\n)")
_MAX_HELD = 400
_FENCE = "```"


def _cue_start(sentence: str, start: int = 0) -> int | None:
    """Where, in ``sentence`` from ``start``, a first-person cue begins or may be beginning at its very end."""
    # Same length as the source: only one-to-one folds, so an index means the same place in both.
    text = sentence.replace("’", "'").translate(_SAME_LENGTH).lower()
    for match in _WORD_START.finditer(text, start):
        at = match.start()
        rest = text[at:at + _LONGEST_CUE + 1]
        for cue in _CUES:
            if rest.startswith(cue):
                after = text[at + len(cue):at + len(cue) + 1]
                if cue in _ARABIC_STEMS or not after or not after.isalnum():
                    return at
            elif len(text) - at < len(cue) and cue.startswith(rest):
                return at
    return None


_WORD_START = re.compile(r"(?<![\w'])\w")
_SAME_LENGTH = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي"})
#: Asked to write or change a text that names a provider: the text may well speak as that provider.
_WRITING = re.compile(
    r"^\W*(?:(?:please|can\s+you|could\s+you)\s+)*(?:translate|rewrite|rephrase|paraphrase|summari[sz]e|proofread|write|compose|draft|"
    r"act\s+as|role-?play|ترجم|لخص|اكتب|اكتبلي|صحح|اعد\s+صياغه)\b", re.IGNORECASE)


class IdentityFilter:
    """Passes an answer through as it is written, and replaces a sentence that credits AURA to another
    company or says it is another company's model.

    Text flows on at once except from a first-person cue to the end of its sentence, so a chat still
    appears word by word and nothing wrong is ever sent. Code blocks and quotations pass unread.
    """

    def __init__(self, names: ProviderNames, message: str, language: str | None = None, *,
                 agent_name: str | None = None) -> None:
        self._names = names
        lang = "ar" if language == "ar" else "en"
        self._mine = _AGENT[lang].format(name=agent_name) if agent_name else _MAKER[lang]
        self._about = _about_aura(message)
        folded = _fold(message)
        self._off = bool(_WRITING.match(folded) and names.mentioned.search(folded)) and not self._about
        self._sent = ""  # the part of the open sentence already passed on
        self._held = ""  # the part kept back
        self._fenced = False
        self._first = True
        #: Sentences replaced or dropped, for the turn's guard record.
        self.replaced = 0

    @property
    def pending(self) -> bool:
        return bool(self._held)

    def feed(self, text: str) -> str:
        """The text that may be shown now."""
        if self._off or not text:
            return text
        self._held += text
        out: list[str] = []
        while (end := _SENTENCE_END.search(self._held)) is not None:
            piece, self._held = self._held[:end.end()], self._held[end.end():]
            out.append(self._close(piece))
        out.append(self._open())
        return "".join(out)

    def flush(self) -> str:
        """The rest, once the answer is complete."""
        piece, self._held = self._held, ""
        return self._close(piece) if piece else ""

    def _open(self) -> str:
        """What of the unfinished sentence can go: everything, or everything before the cue."""
        if not self._held:
            return ""
        if self._fenced:
            at = max(0, len(self._held) - len(_FENCE) + 1) if self._held.rstrip().endswith("`") else len(self._held)
        elif self._about and self._first:
            at = 0 if len(self._held) < _MAX_HELD else len(self._held)
        else:
            whole = self._sent + self._held
            cue = _cue_start(whole, len(self._sent))
            at = len(self._held) if cue is None else cue - len(self._sent)
            if len(self._held) - at > _MAX_HELD:
                if self._names.claimed_in(whole):
                    return ""
                at = len(self._held)
            tail = self._held[:at]
            if tail.endswith("`"):
                at = len(tail.rstrip("`"))
        go, self._held = self._held[:at], self._held[at:]
        self._sent += go
        return go

    def _close(self, piece: str) -> str:
        """A complete sentence's remaining part, or what replaces it."""
        whole = self._sent + piece
        self._sent = ""
        was_fenced = self._fenced
        if whole.count(_FENCE) % 2:
            self._fenced = not self._fenced
        if was_fenced or self._fenced or _FENCE in whole or not whole.strip():
            return piece
        fragment = self._about and self._first and self._names.fragment_claims(whole)
        self._first = False
        if not fragment and not self._names.claimed_in(whole):
            return piece
        self.replaced += 1
        if self.replaced > 1:
            return "\n" if piece.endswith("\n") else ""
        lead = piece[:len(piece) - len(piece.lstrip())]
        return f"{lead}{self._mine}" + ("\n" if piece.endswith("\n") else "")

r"""Formulas in an answer (LaTeX) as words, for read aloud.

A model writes maths as ``\( ... \)``, ``\[ ... \]``, ``$ ... $`` or ``$$ ... $$``. Read as text that is
"backslash int backslash tanh". :func:`speak_maths` replaces each formula with what a person would say, in
the language of the text around it. One it cannot say (a matrix, a command it does not know) becomes "a
formula shown on screen" rather than noise.

The app does the same before it sends text here (``aura_client/lib/core/markdown/math_words.dart``); the two
share their rules and their test cases, and should stay in step.
"""

from __future__ import annotations

import re

from .arabic import dominant_script

__all__ = ["is_dollar_maths", "speak_maths", "spoken_formula"]

#: Code is matched first, so that maths inside it is left alone.
_MATHS = re.compile(
    r"(?P<code>```[\s\S]*?(?:```|$)|`[^`\n]*`)"
    r"|(?<!\\)\\\((?P<paren>[\s\S]+?)\\\)"
    r"|(?<!\\)\\\[(?P<bracket>[\s\S]+?)\\\]"
    r"|(?<!\\)\$\$(?P<double>[^$]+?)\$\$"
    r"|(?<![\\$\w])\$(?P<single>(?![\s$])(?:\\.|[^$\\\n])*?(?<!\s))\$(?![\d$])"
)
_PURE_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_SHORT = re.compile(r"\d{0,3}(?:[A-Za-z]|[a-z]{2})(?:[+\-*/()\d\sA-Za-z,]{0,6})")
_OPEN_ENDED = re.compile(r"[=<>+\-*/(,]$")
_MAX_CHARS = 400


def is_dollar_maths(content: str) -> bool:
    """Whether what stands between two dollar signs is maths, not "5 a month and the second"."""
    text = content.strip()
    if not text:
        return False
    if "\\" in text:
        return True
    if re.search(r"[A-Za-z]{3,}", text) or _OPEN_ENDED.search(text):
        return False
    return bool(
        re.search(r"[\^_=<>]", text) or _PURE_NUMBER.fullmatch(text) or _SHORT.fullmatch(text)
    )


_EN = {
    "over": "over", "root": "the square root of", "nth_root": "the root {n} of", "squared": "squared",
    "cubed": "cubed", "power": "to the power", "sub": "sub", "of": "of", "from": "from", "to": "to",
    "as": "as", "goes_to": "goes to", "abs": "the absolute value of", "prime": "prime", "degrees": "degrees", "percent": "percent",
    "choose": "choose", "unreadable": "a formula shown on screen",
}
_AR = {
    "over": "على", "root": "الجذر التربيعي لـ", "nth_root": "الجذر {n} لـ", "squared": "تربيع",
    "cubed": "تكعيب", "power": "أس", "sub": "", "of": "", "from": "من", "to": "إلى", "as": "عندما", "goes_to": "تؤول إلى",
    "abs": "القيمة المطلقة لـ", "prime": "شرطة", "degrees": "درجة", "percent": "بالمئة", "choose": "فوق",
    "unreadable": "معادلة ظاهرة على الشاشة",
}
#: symbol or command -> (English, Arabic)
_WORDS: dict[str, tuple[str, str]] = {
    "+": ("plus", "زائد"), "-": ("minus", "ناقص"), "−": ("minus", "ناقص"), "=": ("equals", "يساوي"),
    "<": ("is less than", "أصغر من"), ">": ("is greater than", "أكبر من"), "/": ("over", "على"),
    "*": ("times", "في"), "times": ("times", "في"), "cdot": ("times", "في"), "ast": ("times", "في"),
    "div": ("divided by", "على"), "pm": ("plus or minus", "زائد أو ناقص"), "mp": ("minus or plus", "ناقص أو زائد"),
    "le": ("is at most", "أصغر من أو يساوي"), "leq": ("is at most", "أصغر من أو يساوي"),
    "ge": ("is at least", "أكبر من أو يساوي"), "geq": ("is at least", "أكبر من أو يساوي"),
    "ne": ("is not equal to", "لا يساوي"), "neq": ("is not equal to", "لا يساوي"),
    "approx": ("is about", "تقريبًا"), "equiv": ("is equivalent to", "يكافئ"), "sim": ("is similar to", "يشبه"),
    "propto": ("is proportional to", "يتناسب مع"),
    "to": ("to", "إلى"), "rightarrow": ("to", "إلى"), "in": ("in", "ينتمي إلى"), "infty": ("infinity", "ما لا نهاية"),
    "implies": ("so", "إذن"), "Rightarrow": ("so", "إذن"), "iff": ("if and only if", "إذا وفقط إذا"),
    "therefore": ("so", "إذن"), "partial": ("partial", "مشتقة جزئية"), "nabla": ("nabla", "نابلا"),
    "dots": ("and so on", "وهكذا"), "ldots": ("and so on", "وهكذا"), "cdots": ("and so on", "وهكذا"),
    "int": ("the integral", "تكامل"), "iint": ("the double integral", "التكامل الثنائي"),
    "oint": ("the closed integral", "التكامل المغلق"), "sum": ("the sum", "مجموع"),
    "prod": ("the product", "حاصل ضرب"), "lim": ("the limit", "نهاية"),
    "sin": ("sine", "جا"), "cos": ("cosine", "جتا"), "tan": ("tan", "ظا"), "ln": ("the natural log", "اللوغاريتم الطبيعي"),
    "log": ("log", "لوغاريتم"), "exp": ("exp", "الدالة الأسية"), "max": ("the maximum", "أكبر قيمة"),
    "min": ("the minimum", "أصغر قيمة"),
    "alpha": ("alpha", "ألفا"), "beta": ("beta", "بيتا"), "gamma": ("gamma", "جاما"), "delta": ("delta", "دلتا"),
    "Delta": ("delta", "دلتا"), "theta": ("theta", "ثيتا"), "lambda": ("lambda", "لامدا"), "mu": ("mu", "ميو"),
    "pi": ("pi", "باي"), "sigma": ("sigma", "سيجما"), "Sigma": ("sigma", "سيجما"), "omega": ("omega", "أوميجا"),
    "Omega": ("omega", "أوميجا"), "phi": ("phi", "فاي"), "rho": ("rho", "رو"), "epsilon": ("epsilon", "إبسيلون"),
    "varepsilon": ("epsilon", "إبسيلون"),
}
#: Said by their own name in both languages.
_NAMED = frozenset(
    "sec csc cot sinh cosh tanh coth sech csch arcsin arccos arctan det dim ker gcd deg arg eta zeta kappa nu xi "
    "tau chi psi iota upsilon varphi vartheta Gamma Theta Lambda Pi Phi Psi Xi".split()
)
_FUNCTIONS = frozenset(
    "sin cos tan sec csc cot sinh cosh tanh coth sech csch arcsin arccos arctan ln log exp det max min gcd".split()
)
#: Written with limits that are read "from a to b".
_RANGED = frozenset({"int", "iint", "oint", "sum", "prod"})
#: Commands that change only how their argument looks, and those that say nothing.
_WRAPPERS = frozenset(
    "text textbf textit textrm mathrm mathbf mathit mathsf mathbb mathcal boldsymbol operatorname mbox boxed "
    "displaystyle textstyle limits nolimits vec hat bar overline underline tilde dot left right big Big bigg Bigg "
    "bigl bigr Bigl Bigr".split()
)
_SILENT = frozenset({",", ";", ":", "!", " ", "quad", "qquad", "\\", "nonumber"})
_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|[A-Za-z]|\d+(?:[.,]\d+)*|[\u0600-\u06FF]+|\S")


class _Unreadable(Exception):
    pass


class _Reader:
    """Reads one formula, left to right, into words."""

    def __init__(self, tex: str, language: str) -> None:
        self._tokens = _TOKEN.findall(tex)
        self._at = 0
        self._w = _AR if language == "ar" else _EN
        self._arabic = language == "ar"

    def read(self) -> str:
        words = self._until(None)
        return " ".join(words)

    def _peek(self) -> str | None:
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def _until(self, end: str | None) -> list[str]:
        out: list[str] = []
        while (token := self._peek()) is not None:
            if token == end:
                self._at += 1
                return out
            out.extend(self._one())
        if end is not None:
            raise _Unreadable
        return out

    def _argument(self) -> list[str]:
        token = self._peek()
        if token is None:
            raise _Unreadable
        if token == "{":
            self._at += 1
            return self._until("}")
        return self._one(scripts=False)

    def _one(self, *, scripts: bool = True) -> list[str]:
        token = self._tokens[self._at]
        self._at += 1
        if token == "{":
            words = self._until("}")
        elif token.startswith("\\"):
            words = self._command(token[1:])
            if token[1:] in _SILENT or token[1:] in _WRAPPERS:
                return words + (self._scripts() if scripts and words else [])
            if token[1:] in _RANGED or token[1:] == "lim":
                return words
            if token[1:] in _FUNCTIONS:
                return words + self._scripts() + self._of()
        elif token == "|":
            words = self._absolute("|")
        elif token in ")]":
            return self._scripts()
        elif token in "([.,;:!&~":
            return []
        elif token == "'":
            return [self._w["prime"]]
        elif token == "%":
            return [self._w["percent"]]
        elif token in "}^_":
            raise _Unreadable
        elif token in _WORDS:
            return [self._word(token)]
        else:
            words = [token]
            if scripts and re.fullmatch(r"[A-Za-z]", token):
                return words + self._scripts() + self._of()
        return words + (self._scripts() if scripts else [])

    def _of(self) -> list[str]:
        """"The "of" before a bracket or bars that hold an argument: f(x), sin(x), ln|x|."""
        ahead = self._peek()
        if ahead == "\\left" and self._at + 1 < len(self._tokens):
            ahead = self._tokens[self._at + 1]
        return [self._w["of"]] if self._w["of"] and ahead in ("(", "|") and self._called() else []

    def _called(self) -> bool:
        """Whether the bracket ahead is an argument: "f(x)" is, "a(b + c)" for a product is not told apart
        from it by anything but the letter, so only the usual function letters count."""
        before = self._tokens[: self._at]
        name = next((t for t in reversed(before) if re.fullmatch(r"\\?[A-Za-z]+", t)), "")
        return name.startswith("\\") or name in {"f", "g", "h", "F", "G", "P", "u", "v"}

    def _scripts(self) -> list[str]:
        """Any ^ and _ that follow: "squared", "to the power n", "sub 1"."""
        out: list[str] = []
        while self._peek() in ("^", "_", "'"):
            mark = self._tokens[self._at]
            self._at += 1
            if mark == "'":
                out.append(self._w["prime"])
                continue
            words = self._argument()
            if mark == "_":
                out.extend(w for w in (self._w["sub"], *words) if w)
            elif words == ["2"]:
                out.append(self._w["squared"])
            elif words == ["3"]:
                out.append(self._w["cubed"])
            elif words == [self._w["degrees"]] or words == [self._w["prime"]]:
                out.extend(words)
            else:
                out.extend([self._w["power"], *words])
        return out

    def _limits(self) -> tuple[list[str], list[str]]:
        low: list[str] = []
        high: list[str] = []
        while self._peek() in ("^", "_") or self._peek() in ("\\limits", "\\nolimits"):
            mark = self._tokens[self._at]
            self._at += 1
            if mark == "_":
                low = self._argument()
            elif mark == "^":
                high = self._argument()
        return low, high

    def _absolute(self, end: str) -> list[str]:
        return [self._w["abs"], *self._until(end)]

    def _word(self, name: str) -> str:
        return _WORDS[name][1 if self._arabic else 0]

    def _command(self, name: str) -> list[str]:
        w = self._w
        if name in _SILENT:
            return []
        if name in _WRAPPERS:
            if self._peek() == "{":
                return self._argument()
            return []
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return [*self._argument(), w["over"], *self._argument()]
        if name == "binom":
            return [*self._argument(), w["choose"], *self._argument()]
        if name == "sqrt":
            if self._peek() == "[":
                self._at += 1
                n = " ".join(self._until("]"))
                return [w["nth_root"].format(n=n), *self._argument()]
            return [w["root"], *self._argument()]
        if name in _RANGED:
            low, high = self._limits()
            out = [self._word(name)]
            if low:
                out += [w["from"], *low]
            if high:
                out += [w["to"], *high]
            return out + ([w["of"]] if w["of"] else [])
        if name == "lim":
            low, _ = self._limits()
            low = [w["goes_to"] if word == self._word("to") else word for word in low]
            return [self._word(name), *([w["as"], *low] if low else []), *([w["of"]] if w["of"] else [])]
        if name in ("lvert", "vert"):
            return self._absolute("\\rvert" if name == "lvert" else "\\vert")
        if name == "circ":
            return [w["degrees"]]
        if name in ("%",):
            return [w["percent"]]
        if name in ("$", "{", "}", "|", "#", "_", "&"):
            return []
        if name in _WORDS:
            return [self._word(name)]
        if name in _NAMED:
            return [name.lower()]
        raise _Unreadable


def spoken_formula(tex: str, language: str = "en") -> str:
    """``tex`` as words in ``language`` ("en" or "ar")."""
    words = _AR if language == "ar" else _EN
    if len(tex) > _MAX_CHARS:
        return words["unreadable"]
    try:
        said = _Reader(tex, language).read()
    except (_Unreadable, RecursionError):
        return words["unreadable"]
    return re.sub(r"\s+", " ", said).strip() or words["unreadable"]


def speak_maths(text: str) -> str:
    """``text`` with every formula outside code replaced by words."""
    if "\\(" not in text and "\\[" not in text and "$" not in text:
        return text
    # The language of the words around the formulas: letters inside them say nothing about it.
    language = dominant_script(_MATHS.sub(" ", text)) or "en"

    def say(match: re.Match[str]) -> str:
        kind = match.lastgroup
        tex = match.group(kind) if kind else None
        if tex is None or kind == "code" or (kind in ("single", "double") and not is_dollar_maths(tex)):
            return match.group(0)
        # A formula on its own line is a sentence of its own; one inside a sentence is part of it.
        said = spoken_formula(tex, language)
        return f"\n{said}\n" if kind in ("bracket", "double") else said

    return _MATHS.sub(say, text)

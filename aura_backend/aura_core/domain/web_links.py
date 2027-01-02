"""What a model writes about web pages, tidied while the answer streams.

Two things. An address this turn found becomes a link on the page's name: written out,
``https://site/tag/%D8%A8...`` is four lines of percent codes in the middle of Arabic text. And the ways a
model points at a page (``[web-02]``, ``[source=web-01, web-02]``) become one label each,
``[source=web-02]``, which the source cards already know how to number. Both happen before the words are
sent, so nothing on the screen has to be revised. Code, and the address inside a link the model wrote
itself, stay as they are.

Stdlib only (``domain/``).
"""

from __future__ import annotations

import re

from .web_reads import WebReads, link_target, page_key, site_of

__all__ = ["PageNames"]

#: What ends an address: space, quotes, brackets, backticks and Arabic punctuation.
_ADDRESS = re.compile(r"https?://[^\s<>\"'`\[\]{}|\\^،؛؟»”“]*", re.IGNORECASE)
_ONE_REF = r"(?:(?:source|src)\s*[=:]\s*)?[\"']?web-\d{2}[\"']?"
_REFS = re.compile(rf"[\[【(]\s*{_ONE_REF}(?:\s*[,،;؛]\s*{_ONE_REF})*\s*[\]】)]", re.IGNORECASE)
_FOUND = re.compile(f"{_REFS.pattern}|{_ADDRESS.pattern}", re.IGNORECASE)
_OPEN_BRACKET = re.compile(r"[\[【(]([^\[\]【】()\n`]{0,80})$")
_LABEL_STARTS = ("source", "src", "web-")
_TRAILING = ".,;:!?*_"
#: The longest run held back while it may still be one address.
_LONGEST = 2_000
#: An address nobody can read: percent codes, or longer than a line.
_LONG = 60


class PageNames:
    __slots__ = ("_reads", "_held", "_before", "_fence", "_code")

    def __init__(self, reads: WebReads) -> None:
        self._reads = reads
        self._held = ""
        self._before = ""  # the last characters sent
        self._fence = False
        self._code = False

    def feed(self, text: str) -> str:
        text, self._held = self._held + text, ""
        cut = self._unfinished(text)
        if cut is not None and len(text) - cut <= _LONGEST:
            text, self._held = text[:cut], text[cut:]
        return self._tidy(text)

    @property
    def pending(self) -> bool:
        return bool(self._held)

    def flush(self) -> str:
        held, self._held = self._held, ""
        return self._tidy(held)

    @staticmethod
    def _unfinished(text: str) -> int | None:
        """Where an address or a label that may still go on begins, or ``None``."""
        starts: list[int] = []
        bracket = _OPEN_BRACKET.search(text)
        if bracket is not None:
            inside = bracket.group(1).strip(" \"'").lower()
            if any(s.startswith(inside) or inside.startswith(s) for s in _LABEL_STARTS):
                starts.append(bracket.start())
        last = None
        for last in _ADDRESS.finditer(text):
            pass
        if last is not None and last.end() == len(text):
            starts.append(last.start())
        else:
            start = next((len(text) - size for size in range(min(8, len(text)), 0, -1)
                          if "https://".startswith(text[-size:].lower())
                          or "http://".startswith(text[-size:].lower())), len(text))
            if start < len(text) or text.endswith("<"):
                starts.append(start)
        if starts and text[:starts[-1]].endswith("<"):
            starts[-1] -= 1  # an opening "<" belongs to its address: <https://...>
        ticks = len(text) - len(text.rstrip("`"))
        if ticks:
            starts.append(len(text) - ticks)  # one, two or three: what they open is known when the run ends
        return min(starts, default=None)

    def _tidy(self, text: str) -> str:
        out: list[str] = []
        pos = 0
        for found in _FOUND.finditer(text):
            self._send(out, text[pos:found.start()])
            pos = found.end()
            whole = found.group(0)
            if self._fence or self._code:
                self._send(out, whole)
                continue
            if whole[0] in "[【(":
                refs = re.findall(r"web-\d{2}", whole, re.IGNORECASE)
                self._send(out, "".join(f"[source={ref.lower()}]" for ref in refs))
                continue
            address, rest = self._trim(whole)
            shown = address if self._before.endswith("](") else self._named(address)
            if shown != address and self._before.endswith("<"):
                if not rest and text[pos:pos + 1] == ">" and out and out[-1].endswith("<"):
                    out[-1] = out[-1][:-1]
                    pos += 1
                else:
                    shown = address
            self._send(out, shown + rest)
        self._send(out, text[pos:])
        return "".join(out)

    def _send(self, out: list[str], text: str) -> None:
        if not text:
            return
        out.append(text)
        for run in re.findall(r"`+|\n", text):
            if run.startswith("```"):
                self._fence, self._code = not self._fence, False
            elif run == "\n":
                self._code = False
            elif not self._fence:
                self._code = not self._code
        self._before = (self._before + text)[-3:]

    @staticmethod
    def _trim(address: str) -> tuple[str, str]:
        """``address`` without the punctuation of the sentence around it, and that punctuation."""
        end = len(address)
        while end and (address[end - 1] in _TRAILING
                       or (address[end - 1] == ")" and address.count(")", 0, end) > address.count("(", 0, end))):
            end -= 1
        return address[:end], address[end:]

    def _named(self, address: str) -> str:
        page = self._reads.pages.get(page_key(address))
        if page is not None:
            name, target = page.name, page.url
        elif ("%" in address or len(address) > _LONG) and site_of(address):
            name, target = site_of(address), address
        else:
            return address
        name = re.sub(r"([\[\]\\`*_])", r"\\\1", name[:80])
        if self._before.endswith("["):
            return name  # the words of a link the model is writing; its address follows
        return f"[{name}]({link_target(target)})"

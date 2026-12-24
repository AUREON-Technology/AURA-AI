"""Chat backups: who answers a chat when the main provider cannot, and in what order.

Owner decision 2026-12-24 (``docs/plans/chat-backups_plan.md``): chat had one provider, so the day
its request limit ran out every chat failed. ``AURA_CHAT_BACKUPS`` names the providers that may
take over, in order. It amends two earlier decisions that kept those providers to coding work, and
it does that *without* touching their ``WORKLOADS``/``POOLS`` fence: only this list lets a fenced
provider answer a chat, only for the answer itself, and never with private content.

Two kinds of backup, told apart by what the provider already declares:

* **paid** -- a third party (``ProviderCapabilities.third_party``). It receives at most ``INTERNAL``
  content for a chat, whatever ceiling its slot was given for coding work. It is a chat backup only
  with a daily cap (``AURA_PROVIDER_<NAME>_DAILY_USD``, ``llm/spend.py``), so naming it spends nothing
  until an amount is set. The cap covers all its work, not only chats.
* **own** -- a model AURA runs itself. Free, but assumed small and slow: always tried last, for
  typed chats only, with its own timeout (``AURA_PROVIDER_<NAME>_TIMEOUT_S``). A provider listed as
  an own backup serves nothing else.

**The split.** The first paid backup in the list goes first. A later one takes a chat once the first has
used more of its own cap, so with caps of $2 and $3 the money divides 2 to 3. Coding work counts towards
the same caps: a day of heavy coding on one of them sends the chats to the other.
"""

from __future__ import annotations

import logging
from typing import Any, Mapping, Sequence

from ..domain.llm import CompletionRequest, ProviderCapabilities, WorkloadClass, WorkloadHint
from .spend import DailySpend

__all__ = ["ANSWER_PURPOSES", "CHAT_WORKLOADS", "ChatBackups", "OWN", "PAID"]

logger = logging.getLogger(__name__)

PAID = "paid"
OWN = "own"

#: The workloads that are a person chatting.
CHAT_WORKLOADS = frozenset({WorkloadClass.INTERACTIVE, WorkloadClass.VOICE})
#: The generations a backup may serve: the answer, and its one schema repair. A helper step (which
#: agent, which skill, a plan) falls back to word matching instead, so a message costs one paid call.
ANSWER_PURPOSES = frozenset({"answer", "repair"})
#: Output length assumed when comparing what a chat would cost, not when reserving for it.
_TYPICAL_OUTPUT_TOKENS = 300


class ChatBackups:
    def __init__(
        self,
        names: Sequence[str] = (),
        *,
        spend: DailySpend | None = None,
        timeouts: Mapping[str, float] | None = None,
    ) -> None:
        self._names = tuple(dict.fromkeys(names))
        self._spend = spend or DailySpend()
        self._timeouts = dict(timeouts or {})
        self._caps: dict[str, ProviderCapabilities] = {}
        self._roles: dict[str, str] = {}
        #: Why a listed provider is not in use, for the boot log and the status page.
        self.problems: dict[str, str] = {}

    def bind(self, capabilities: Mapping[str, ProviderCapabilities]) -> None:
        """Learn the providers' own declarations. Called once, by the router that owns them, after
        :meth:`DailySpend.bind`.

        A name that cannot be used is left out with a warning rather than refused: a wrong backup
        setting must not stop the service that the backup exists to keep answering.
        """
        self._caps = {n: capabilities[n] for n in self._names if n in capabilities}
        self._roles.clear()
        self.problems.clear()
        for name in self._names:
            caps = self._caps.get(name)
            if caps is None:
                self.problems[name] = "not a configured provider"
            elif not caps.is_generative:
                self.problems[name] = "not a chat model"
            elif not caps.third_party:
                self._roles[name] = OWN
            elif not self._spend.capped(name):
                self.problems[name] = f"off until AURA_PROVIDER_{name.upper()}_DAILY_USD is set"
            elif name in self._spend.problems:
                self.problems[name] = self._spend.problems[name]
            else:
                self._roles[name] = PAID
        for name, problem in self.problems.items():
            logger.warning("chat backup not in use", extra={"provider": name, "problem": problem})

    @property
    def third_party_in_use(self) -> bool:
        """Whether a chat may go to a provider that must not see private content."""
        return PAID in self._roles.values()

    def is_own(self, name: str) -> bool:
        return self._roles.get(name) == OWN

    def roles(self, request: CompletionRequest, hint: WorkloadHint) -> Mapping[str, str]:
        """The backups in play for ``request``: none unless it is a person's chat that is free to
        go to any provider (it pinned no model and did not require a local one)."""
        if (
            not self._roles or hint.workload not in CHAT_WORKLOADS
            or request.pinned_provider is not None or request.require_local
        ):
            return {}
        return self._roles

    def refusal(self, name: str, *, hint: WorkloadHint, purpose: str | None) -> str | None:
        """Why this backup may not serve this generation, or ``None``. ``purpose=None`` asks on
        behalf of an answer (the kernel's own planning probes)."""
        if purpose is not None and purpose not in ANSWER_PURPOSES:
            return "backup_answers_only"
        if self._roles.get(name) == OWN and hint.workload is WorkloadClass.VOICE:
            return "backup_text_only"
        return None

    def order(self, names: Sequence[str], prompt_tokens: Mapping[str, int]) -> tuple[str, ...]:
        """``names`` in the order to try them: paid ones by the split, then AURA's own."""
        listed = [n for n in self._names if n in names]
        paid = [n for n in listed if self._roles.get(n) == PAID]
        own = [n for n in listed if self._roles.get(n) == OWN]
        if len(paid) > 1:
            first = paid[0]
            for name in paid[1:]:
                cost = self._caps[name].projected_cost_usd(
                    prompt_tokens.get(name, 0), _TYPICAL_OUTPUT_TOKENS
                )
                if self._spend.share_used(name, cost) <= self._spend.share_used(first):
                    first = name
            paid = [first, *(n for n in paid if n != first)]
        return (*paid, *own)

    def timeout_s(self, name: str) -> float | None:
        """An own backup's own deadline: it is slower than the request's was sized for."""
        return self._timeouts.get(name) if self.is_own(name) else None

    def snapshot(self) -> dict[str, Any]:
        """For the operator's status page: the order and what is not in use."""
        return {
            "order": list(self._names),
            "providers": {
                name: {"role": self._roles.get(name), "problem": self.problems.get(name)}
                for name in self._names
            },
        }

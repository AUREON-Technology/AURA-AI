"""Asking a company's live tools from that company's own apps (ADR-097).

``POST /blueprint/{company}/ask`` takes one question and answers 202 at once; ``GET .../ask/{id}``
gives its state and, once there, the answer. Both are for a **service key only**, and only for the
one company the key was issued for (``ServiceKey.allows``): a person signed in to AURA uses
``/blueprint/{company}/chat``, and gets the same 404 here as for a company that does not exist.
"""

# No `from __future__ import annotations`: FastAPI resolves the route signatures at decoration time.
from typing import Any, Callable, Literal

from ..domain.errors import NotFoundError

__all__ = ["register_company_ask_ops"]


def register_company_ask_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    require_super_admin: Callable,
    enforce_rate_limit: Callable,
    client_ip: Callable,
    Request: Any,
    Depends: Any,
    JSONResponse: Any,
    Query: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class CompanyQuestion(BaseModel):
        model_config = ConfigDict(extra="forbid")

        question: str = Field(min_length=1, max_length=2000)
        #: The signed-in person, as a number or a code. Never a name or an email.
        person: str = Field(min_length=1, max_length=64)
        #: The tables this person's role opens (``table`` or ``schema.table``). Everything else is closed.
        can_read: list[str] = Field(min_length=1, max_length=200)
        #: Columns kept from this person, in every table.
        hide: list[str] = Field(default_factory=list, max_length=200)
        #: What the company's own app calls those areas, so a refusal can be worded.
        areas: list[str] = Field(default_factory=list, max_length=40)
        #: Lists the company made for AURA, and the tables each stands in for. The tables stay in
        #: ``can_read`` and are used until AURA's live version has the list.
        replaces: dict[str, list[str]] = Field(default_factory=dict, max_length=40)
        language: Literal["en", "ar"] | None = None
        conversation: str | None = Field(default=None, pattern=r"^c_[0-9a-f]{24}$")

    class CompanyQuestionReply(BaseModel):
        id: str
        status: Literal["working", "answered", "failed"]
        conversation: str
        asked_at: str
        answered_at: str | None
        answer: str | None
        read: list[str]
        reason: str | None
        #: Whether it counts against today's questions: one that was not answered does not.
        counted: bool
        left_today: int
        resets_at: str

    class CompanyAskKey(BaseModel):
        key_id: str
        name: str
        created_at: str
        created_by: str

    class CompanyAskUseReply(BaseModel):
        used: int
        allowed: int
        per_person: int
        resets_at: str
        #: The company's keys that still work, newest first. Never a token: AURA does not have it.
        keys: list[CompanyAskKey]

    def service(caller: Any) -> Any:
        found = getattr(container, "company_ask", None)
        if found is None or not caller.is_service:
            raise NotFoundError("company not found")
        return found

    @router.post("/blueprint/{company}/ask", status_code=202, response_model=CompanyQuestionReply)
    async def ask_company(company: str, payload: CompanyQuestion, request: Request,
                          caller=Depends(principal)) -> JSONResponse:
        asking = service(caller)
        await enforce_rate_limit(request, caller, "chat")
        record = await asking.ask(
            company, key=caller.service_key, question=payload.question, person=payload.person,
            can_read=payload.can_read, hide=payload.hide, areas=payload.areas, language=payload.language,
            conversation=payload.conversation, replaces=payload.replaces, source_ip=client_ip(request),
        )
        return JSONResponse(status_code=202, content=record, headers={"Cache-Control": "no-store"})

    @router.get("/blueprint/{company}/ask/{question_id}", response_model=CompanyQuestionReply)
    async def read_company_answer(company: str, question_id: str, caller=Depends(principal),
                                  person: str = Query(min_length=1, max_length=64)) -> JSONResponse:
        record = await service(caller).read(company, question_id, person=person)
        return JSONResponse(content=record, headers={"Cache-Control": "no-store"})

    @router.get("/admin/companies/{slug}/ask", response_model=CompanyAskUseReply)
    async def company_ask_use(slug: str, caller=Depends(principal)) -> JSONResponse:
        """Today's questions from the company's own apps, and the keys they may ask with."""
        require_super_admin(caller)
        asking = getattr(container, "company_ask", None)
        if asking is None:
            raise NotFoundError("company not found")
        await container.companies.get(slug)
        use = await asking.use_today(slug)
        keys = [k for k in await container.service_keys.list() if k.company == slug and k.revoked_at is None]
        return JSONResponse(content={"used": use.used, "allowed": use.allowed, "per_person": use.per_person,
                                     "resets_at": use.resets_at.isoformat(),
                                     "keys": [{"key_id": k.key_id, "name": k.name, "created_by": k.created_by,
                                               "created_at": k.created_at.isoformat()}
                                              for k in sorted(keys, key=lambda k: k.created_at, reverse=True)]})

# ADR-097 — A company's own apps ask its system with a key (amends ADR-029 and ADR-086)

**Status:** Proposed 2027-01-02 (built, not run against the live platform) · **Amends:** [ADR-029](029-service-principals-and-caller-context.md) (a key may now reach tools, on one route), [ADR-086](086-blueprint-companies.md) (who may ask) · **Reads with:** ADR-018 (the adaptation layer), ADR-094 (a system belongs to a team) · **Decided by the owner:** 2027-01-02 · **Plan:** [`company-apps-ask_plan.md`](../plans/company-apps-ask_plan.md)

## Context

A connected company's system could be asked only by someone signed in to AURA. VELVET's staff work in VELVET's own app and site
admin, have VELVET accounts with VELVET roles, and have no AURA account. The owner wants them to ask from there.

AURA cannot know a VELVET role, and a small shop server cannot hold a request open while a model works.

## Decisions

1. **The company's server asks, with a key made for that one company.** The key's only grant is
   `POST /api/v3/blueprint/<company>/ask`, stored in the routes a key already has, so there is no migration. Such a key holds no
   other route, and reaches nothing of another company: the company in the address must be the key's own.
2. **The server says what the person may see, and AURA enforces it.** Each question carries the tables the person's role opens
   and the columns hidden from them. Everything else is closed. The check runs twice: when the tools for the turn are picked,
   and again inside each read, on the compiled query itself. A hidden column is taken out of the query; a read that filters,
   groups, sorts or totals by one is refused, because its answer would say something about the hidden value.
   Document search is closed on this route: a document carries no table to check.
3. **Two calls, not one.** `POST` counts the question and answers `202` at once; `GET` gives its state. A lost poll costs nothing.
4. **No private memory, no session, no knowledge base.** The turn reads the company's tools and nothing else. The last three
   questions and answers of a conversation are kept for an hour, encrypted where the install has a key, and are dropped when the
   person's access changes. An answer is kept for 15 minutes, for the person it was asked for.
5. **A person is a code.** An email or a name is refused. The audit row holds the code, the tables read and the outcome, never
   the question or the answer.
6. **Limits are AURA's.** 20 questions a day a person and 100 a company (`AURA_COMPANY_ASK_*`), counted before the model is
   called, in the company's time zone. A question that failed is given back. When they cannot be counted, the answer is no.
7. **Anyone else gets "company not found"**, a Super Admin's token included: a person signed in to AURA uses the chat route.

## Trust

The key proves it is the company's server. AURA believes that server about who is asking and what they may see, as it must:
the roles live there. So a stolen key can read everything the company's live tools can read, and no more: not another company,
not a secret or personal column the blueprint left out, and nothing can be written, because every compiled tool only reads.
The remedy is *Stop* on the company's page in the console, which works on the next request.

Text in the company's data is still untrusted (ADR-006, ADR-022): it reaches the model as tool output, in a turn that holds no
tool that changes anything.

## Alternatives rejected

- **AURA accounts for the company's staff.** Two sign-ins and two lists of people, and AURA still would not know the shop's roles.
- **Calling AURA straight from the app.** The key would be in every phone.
- **A role name in the request, mapped to tables in AURA.** Two copies of the shop's roles drift, and the older one leaks.
- **Filtering the answer's text.** The model would already have read what it must not say.
- **One long request.** It would hold a worker of a small server for up to a minute and a half.

## Consequences

- An AURA older than this refuses such a key's route when it lists keys. Stop the company's keys before going back.
- The planner is shown more of the tool list on these turns (30,000 characters; 36,000 since [ADR-098](098-the-right-figure-for-a-companys-question.md)). A shop's 120 or so tools do not fit the usual
  8,000, and a question in Arabic shares no words with their English names, so the cut would be blind.
- Customers asking is a separate decision: what a customer may see is rows, not tables, and this contract has no rows.

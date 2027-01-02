# ADR-098 — The right figure for a company's question (amends ADR-024 and ADR-097)

**Status:** Proposed 2027-01-02 (built; not run against the live platform or a real model) · **Amends:** ADR-024 (what is
compiled from a connected system), [ADR-097](097-company-questions-from-its-own-apps.md) (what a question carries and what an
answer says) · **Reads with:** ADR-018, ADR-022 (statements come from templates, values are bound) · **Decided by the owner:** 2027-01-02

## Context

The first questions staff asked from a company's own app got answers that were wrong or said nothing. None was a model's slip:

- "This week" ended at the first instant of today, so today's orders were left out.
- A list stops at 50 rows, oldest first, and a count was made by counting those rows.
- An order's total is not stored in that system. It is worked out on each page, so there was nothing to add up.
- A name was searched as one exact phrase, so two words of it in another order found nothing.
- A search's whole result was handed on as the next read's product number.
- The same empty result was told as "none this week" and, nine minutes later, as "no data".
- "What is about to run out?" read nothing, and the person was sent to a manager.

## Decisions

1. **Counting and adding is the database's work.** Each entity with something to filter by gets one *figures* read: how many, the
   sum and average of its numbers, between two dates, split one way at a time (by day, month, year, status, a name or a
   reference) and ranked by one of its sums. The ways to split are written in the statement when it is compiled; the argument is
   only compared with their names, so no value becomes SQL. Lists are newest first.
2. **A company can make lists for AURA.** A view whose name begins with `aura_` is read like a table: its `id` is the key, `*_id`
   is a reference, and a name that ends in a status or a kind is one. That is where a company puts a sum it works out itself, so the rule lives beside
   its other rules and not in AURA. Any other view stays out, as before. A question may name the tables each list stands in for
   (`replaces`); they are left out once the live version has the list, so one question never has two answers.
3. **Dates are the company's.** The planner is given the first and last day of what people say ("this week", "last month"), in the
   company's time zone, with the week starting on `AURA_COMPANY_ASK_WEEK_START` (Saturday). A bare end date includes that day, and
   the read runs in that zone.
4. **Names and words are matched as people write them.** Every word of a search, in any order, in any of the name columns, with
   Arabic letters folded (hamza, ta marbuta, alef maqsura, vowel marks, digits). A status matches in any letter case, with a space, `-` or `_`.
5. **One value between steps.** A connected system's read hands on the one value its record holds for the argument. None, or
   several, hands on nothing and says why, so the next plan can do something else.
6. **The answering model is told what was read**, in AURA's own words: the dates covered, a zero that is a zero, a list that was
   cut, a name nothing has, or that nothing was read at all. Never a value from a row. The prompt asks for everyday words, and what is left of
   Markdown, tool and field names is taken out. AURA's own English caveats do not follow a company's answer.
7. **A question that could not be answered is given back** (`counted` in the answer): one that failed, and one about a name that
   nothing has.

## Trust

Nothing opens wider. A figures read is cut to the person's scope like any other: a hidden column leaves its sums, its splits and
its filters, and an argument that names it is refused rather than ignored. `replaces` only closes tables. The log holds the
table, the dates and how many rows a read gave, never a question, an answer or a value.

## Alternatives rejected

- **A model that writes SQL.** ADR-022 stands: a statement comes from a template.
- **Letting the model add up rows.** It sees 50 of them, and adds badly.
- **Teaching AURA each company's sums.** Two copies of a rule drift, and the one in AURA would be the older.
- **Every view.** Most restate a table, and their rows would be counted twice.

## Consequences

- A system connected before this keeps its live version as it is: a stored read that uses nothing new has the digest it had. Dates,
  names, words and zeros improve at once; the figures and the lists come with its next version, which needs its checks and approval.
- The planner is shown up to 36,000 characters of tools on these turns (30,000 before), because a figures read names its splits.
- A shop's server must send `replaces` only to an AURA that has this. An older one refuses the field.
- Searching folds text in the database, so it reads the whole table. A connected system with millions of names needs an index made for it.

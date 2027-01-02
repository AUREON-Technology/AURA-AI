"""The right figure for a company's question (ADR-098): dates, counts, names, and what is said of a zero.

Each test is an answer a shop's staff really got wrong: "this week" that left out today, 62 orders told as
50, a product in stock "not found", a whole record handed on as a product's number, "no data" for none.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from aura_core.adaptation.compiler import compile_blueprint
from aura_core.adaptation.company_ask import _plain
from aura_core.adaptation.planner import CapabilityRegistry, plan_capabilities
from aura_core.adaptation.runtime import GeneratedReadTool
from aura_core.adaptation.twin import build_twin
from aura_core.adapters.connectors.memory import InMemoryReadConnector
from aura_core.domain.blueprint import ConnectorRef
from aura_core.domain.company_ask import (
    COMPANY_SCOPE_KEY, CompanyAskScope, ask_dates_note, nothing_found, read_notes, without_repeats,
)
from aura_core.domain.connectors import ConnectorKind
from aura_core.domain.discovery import ArtifactKind, DiscoveryReport, RawArtifact
from aura_core.domain.errors import ToolExecutionError, ValidationError
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus
from aura_core.domain.serialization import to_data
from aura_core.domain.templates import ReadTemplate, SqlColumn, SqlSelect, TemplateKind, render_sql
from aura_core.domain.untrusted import UntrustedText
from aura_core.execution.engine import _resolve_output_tokens
from aura_core.kernel.kernel import AIKernel
from aura_core.ports.runtime import ToolContext

CAIRO = "Africa/Cairo"
ORDERS = {"id": "bigint", "ordered_at": "timestamp with time zone", "status": "text", "cancelled": "boolean",
          "customer_id": "bigint", "sales": "numeric(12,2)", "pieces": "bigint"}
STOCK = {"id": "text", "product_name": "text", "product_name_ar": "text", "category_name": "text", "pieces_left": "integer",
         "running_low": "boolean", "cost_price": "numeric(10,2)"}


def _order(number: int, when: str, status: str = "DELIVERED", sales: float | None = 100.0, customer: int = 1) -> dict:
    return {"id": number, "ordered_at": when, "status": status, "cancelled": status == "CANCELLED",
            "customer_id": customer, "sales": sales, "pieces": 1}


ROWS = {
    ("public", "aura_orders"): [
        _order(1, "2026-12-31T21:30:00+00:00"),  # 23:30 in Cairo, still December
        _order(2, "2026-12-31T22:30:00+00:00", sales=50.5),  # 00:30 on Jan 1
        _order(3, "2027-01-02T21:30:00+00:00", "OUT_FOR_DELIVERY", 200.0, customer=2),  # 23:30 on Jan 2
        _order(4, "2027-01-02T07:00:00+00:00", "CANCELLED", None),
        *(_order(100 + n, "2026-06-01T10:00:00+00:00", "COMPLETED", 1.0, customer=3) for n in range(60)),
    ],
    ("public", "aura_stock"): [
        {"id": "product-1", "product_name": "Velvet Protein", "product_name_ar": "بروتين الشعر فيلفيت",
         "category_name": "Hair", "pieces_left": 8, "running_low": False, "cost_price": 60.0},
        {"id": "size-2", "product_name": "Argan Mask", "product_name_ar": "ماسك الأرجان", "category_name": "Hair",
         "pieces_left": 4, "running_low": True, "cost_price": 30.0},
    ],
}


def _view(name: str, columns: dict[str, str]) -> list[RawArtifact]:
    view = f"view:public.{name}"
    return [RawArtifact(ArtifactKind.VIEW, view, UntrustedText(name), "pg_catalog", attributes={"schema": "public"}), *(
        RawArtifact(ArtifactKind.COLUMN, f"column:public.{name}.{c}", UntrustedText(c), "pg_catalog", parent=view,
                    attributes={"data_type": kind, "nullable": True, "position": i})
        for i, (c, kind) in enumerate(columns.items(), 1))]


@pytest.fixture(scope="module")
def shop():
    report = DiscoveryReport.build("shop-db", "postgres", (
        *_view("aura_orders", ORDERS), *_view("aura_stock", STOCK), *_view("monthly_report", {"id": "bigint", "state": "text"})))
    twin = build_twin("shop", 1, [report]).twin
    return compile_blueprint(twin, plan_capabilities(twin, CapabilityRegistry.from_directory()),
                             connectors=[ConnectorRef("shop-db", ConnectorKind.POSTGRES, "0" * 64)], version=1).blueprint


def _scope(**changes) -> CompanyAskScope:
    return CompanyAskScope(**{
        "company": "shop", "company_name": "SHOP", "person": "staff-1", "timezone": CAIRO,
        "tables": frozenset({"aura_orders", "aura_stock"}), **changes})


class Asked:
    def __init__(self, blueprint) -> None:
        self.tools = {t.name: t for t in blueprint.tools}
        self.templates = {t.id: t for t in blueprint.templates}
        self.scope = _scope()

    async def __call__(self, name: str, **arguments):
        tool = self.tools[name]

        async def opened(_connector: str):
            return InMemoryReadConnector("shop-db", ROWS)

        from aura_core.domain.tools import ToolSpec

        read = GeneratedReadTool(
            ToolSpec(name=name, description="x", parameters=tool.parameters, output_schema=tool.output_schema),
            self.templates[tool.template], opened, project_id="shop")
        context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0,
                              allowed_tools=frozenset({name}), allowed_tool_prefixes=frozenset(),
                              metadata={COMPANY_SCOPE_KEY: self.scope} if self.scope else {})
        return json.loads(await read.execute(arguments, context))

    def note(self) -> str:
        return read_notes(self.scope.reads)[-1]


@pytest.fixture
def ask(shop) -> Asked:
    return Asked(shop)


class TestWhatIsRead:
    def test_a_view_made_for_aura_is_read_like_a_table_and_any_other_is_not(self, shop) -> None:
        names = {t.name for t in shop.tools}
        assert {"figures_aura_orders", "list_aura_orders", "search_aura_stock", "lookup_aura_orders"} <= names
        assert not [n for n in names if "monthly_report" in n]

    async def test_a_date_is_the_companys_whole_day(self, ask) -> None:
        assert (await ask("figures_aura_orders", ordered_at_from="2027-01-02", ordered_at_to="2027-01-02"))[0]["count"] == 2
        assert (await ask("figures_aura_orders", ordered_at_from="2027-01-01", ordered_at_to="2027-01-01"))[0]["count"] == 1
        december = await ask("figures_aura_orders", ordered_at_from="2026-12-01", ordered_at_to="2026-12-31")
        assert (december[0]["count"], december[0]["sum_sales"]) == (1, 100.0)
        assert "covered from 2026-12-01 to 2026-12-31" in ask.note()

    async def test_a_count_is_over_every_row_and_a_list_is_the_newest(self, ask) -> None:
        assert (await ask("figures_aura_orders"))[0]["count"] == 64
        listed = await ask("list_aura_orders", limit=500)  # more than it gives is not an error
        assert len(listed) == 50 and [r["id"] for r in listed[:4]] == [3, 4, 2, 1]
        assert "only the first 50 were read" in ask.note() and "Never count" in ask.note()

    async def test_a_total_split_and_ranked(self, ask) -> None:
        by_month = await ask("figures_aura_orders", split_by="month")
        assert [(r["group"], r["sum_sales"]) for r in by_month] == [("2027-01", 250.5), ("2026-12", 100.0), ("2026-06", 60.0)]
        best = await ask("figures_aura_orders", split_by="customer_id", rank_by="sum_sales")
        assert [r["group"] for r in best] == ["2", "1", "3"]
        by_status = await ask("figures_aura_orders", split_by="status", ordered_at_from="2027-01-01")
        assert {r["group"]: r["count"] for r in by_status} == {"DELIVERED": 1, "OUT_FOR_DELIVERY": 1, "CANCELLED": 1}

    async def test_a_status_is_found_however_it_is_written(self, ask) -> None:
        for word in ("out for delivery", "Out-For-Delivery", "OUT_FOR_DELIVERY"):
            assert (await ask("figures_aura_orders", status=word))[0]["count"] == 1, word
        assert (await ask("figures_aura_orders", status="waiting"))[0]["count"] == 0
        assert "may not be one these records use" in ask.note()

    async def test_a_name_is_found_by_its_words_in_any_order_and_spelling(self, ask) -> None:
        for query in ("بروتين فيلفيت", "velvet protein", "protein VELVET", "فيلفيت"):
            assert [r["id"] for r in await ask("search_aura_stock", query=query)] == ["product-1"], query
        assert [r["id"] for r in await ask("search_aura_stock", query="ارجان")] == ["size-2"]
        assert await ask("search_aura_stock", query="keratin") == [] and nothing_found(ask.scope.reads) is False
        ask.scope.reads[:] = ask.scope.reads[-1:]
        assert nothing_found(ask.scope.reads) and "nothing has that name" in ask.note()

    async def test_what_is_about_to_run_out(self, ask) -> None:
        low = await ask("list_aura_stock", running_low=True)
        assert [(r["product_name"], r["pieces_left"]) for r in low] == [("Argan Mask", 4)]

    async def test_none_is_a_zero(self, ask) -> None:
        none = await ask("figures_aura_orders", ordered_at_from="2026-08-01", ordered_at_to="2026-08-31", split_by="status")
        assert none == [{"group": None, "count": 0}]
        assert "real zero" in ask.note() and "never \"no data\"" in ask.note()

    async def test_an_argument_the_read_does_not_take_is_refused_not_ignored(self, ask) -> None:
        ask.scope = _scope(hidden=frozenset({"customer_id"}))
        for arguments in ({"customer_id": 1}, {"split_by": "customer_id"}, {"rank_by": "sum_secret"}):
            with pytest.raises(ToolExecutionError):
                await ask("figures_aura_orders", **arguments)
        assert (await ask("figures_aura_orders"))[0]["count"] == 64

    async def test_a_read_outside_a_companys_question_keeps_its_own_clock(self, ask) -> None:
        ask.scope = None
        assert (await ask("figures_aura_orders", ordered_at_from="2027-01-01", ordered_at_to="2027-01-01"))[0]["count"] == 0


class TestTheStatement:
    def test_every_value_it_binds_is_used_and_nothing_else_is(self, shop) -> None:
        import re

        for template in shop.templates:
            rendered = render_sql(template, {})
            used = {int(n) for n in re.findall(r"\$(\d+)", rendered.text)}
            assert used == set(range(1, len(rendered.values) + 1)), template.id

    def test_a_stored_read_says_what_it_said_before(self) -> None:
        """A live version is approved by its digest, so a read that uses nothing new is stored as it was."""
        stored = to_data(ReadTemplate("list_x", "db", TemplateKind.SQL, sql=SqlSelect(
            "public", "x", columns=(SqlColumn("id", "id"),), order_by=("id",))))
        assert not {"descending", "choices", "choice_param", "rank_param"} & set(stored["sql"])


class TestTheScope:
    def test_a_list_made_for_aura_stands_in_for_its_tables_once_it_is_live(self) -> None:
        scope = _scope(replaces={"aura_orders": ["orders", "order_lines"], "aura_stock": ["products"]})
        assert scope.stood_in_for([("public", "orders"), ("public", "products")]) == frozenset()
        assert scope.stood_in_for([("public", "aura_orders"), ("public", "orders")]) == {"orders", "order_lines"}
        with pytest.raises(ValidationError):
            _scope(replaces={"aura_orders": ["orders; drop"]})

    def test_a_hidden_column_leaves_the_figures_too(self, shop) -> None:
        figures = next(t for t in shop.templates if t.id == "figures_aura_stock")
        cut = _scope(hidden=frozenset({"cost_price", "running_low"})).narrow(figures).sql
        assert not {"cost_price", "running_low"} & cut.referenced_columns()
        assert "sum_pieces_left" in {a.alias for a in cut.aggregates}

    def test_single_totals_go_when_the_figures_say_them(self, shop) -> None:
        reads = {t.id: t.sql for t in shop.templates}
        assert "total_aura_orders_sales" in reads and "total_aura_orders_sales" in without_repeats(reads)


class TestTheWords:
    def test_the_dates_people_mean(self) -> None:
        note = ask_dates_note(datetime(2027, 1, 2, 18, 30, tzinfo=ZoneInfo(CAIRO)), "saturday", CAIRO)
        for said in ("today: 2027-01-02 to 2027-01-02", "this week: 2027-01-02 to 2027-01-02",
                     "last week: 2026-12-26 to 2027-01-01", "last month: 2026-12-01 to 2026-12-31",
                     "last 3 months: 2026-10-02 to 2027-01-02", "last year: 2026-01-01 to 2026-12-31"):
            assert said in note
        sunday = ask_dates_note(datetime(2027, 5, 31, tzinfo=ZoneInfo(CAIRO)), "sunday", CAIRO)
        assert "this week: 2027-05-30" in sunday and "last 3 months: 2027-02-28" in sunday

    def test_a_question_nothing_was_read_for_is_not_told_as_no_data(self) -> None:
        note, = read_notes([])
        assert "Never say there is no data" in note and "never send the person to a colleague" in note

    @pytest.mark.parametrize("said,shown", [
        ("عدد الطلبات **3** وهي `36` و**37**.", "عدد الطلبات 3 وهي 36 و37."),
        ("## Sales\nThe `total_amount` is **1,200**.", "Sales\nThe total amount is 1,200."),
        ("الإجمالي (total_amount) هو 1,200.", "الإجمالي هو 1,200."),
        ("- Argan Mask: 4 * 2\n- 5 * 3", "- Argan Mask: 4 * 2\n- 5 * 3"),
    ])
    def test_an_answer_is_plain_words(self, said, shown) -> None:
        assert _plain(said) == shown

    def test_no_english_caveat_follows_a_companys_answer(self) -> None:
        assert AIKernel._answer_caveat(object(), "x", "y", company=True) == ("", [])


class TestOneStepsRecordInTheNext:
    @staticmethod
    def _next(result: str, argument: str = "product_id"):
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="bpc_abc_v1_search_products", description="find it",
            status=StepStatus.SUCCEEDED, result=result),))
        problems: list[str] = []
        resolved, unresolved = _resolve_output_tokens(
            {argument: "${s1.output}"}, plan, "bpc_abc_v1_list_stock", problems=problems)
        return resolved[argument], unresolved, problems

    def test_the_one_record_found_hands_on_its_number(self) -> None:
        assert self._next('[{"id": 7, "name": "Oil"}]')[:2] == ("7", [])
        assert self._next('[{"id": 1, "product_id": 7}, {"id": 2, "product_id": 7}]')[:2] == ("7", [])

    @pytest.mark.parametrize("result,why", [
        ("[]", "found no record"), ('[{"id": 7}, {"id": 8}]', "2 records"), ('[{"name": "Oil"}]', "has no product_id"),
        ("no access", "not a record")])
    def test_no_record_or_several_hand_on_nothing_and_say_why(self, result, why) -> None:
        _value, unresolved, problems = self._next(result)
        assert unresolved and why in problems[0]


def test_the_choices_of_a_figures_read_are_slugs(shop) -> None:
    for template in shop.templates:
        for choice in template.sql.choices:
            with pytest.raises(ValidationError):
                dataclasses.replace(choice, value="day' OR 1=1 --")

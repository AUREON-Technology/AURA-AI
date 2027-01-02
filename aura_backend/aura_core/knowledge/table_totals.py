"""The figures of a whole table, worked out once when the file is read (ADR-095).

A turn has room for a few pages of a file, so a model asked for the total of 20,000 rows would add
up the handful it can see. Instead every numeric column's total, average, smallest and largest
value are computed here over every row and written at the top of the file's text, which always
reaches the model.

Exact decimal arithmetic, so a total matches the one a spreadsheet shows. Rows that are themselves
totals ("Total", "الإجمالي") are left out of the sums and said to be. Columns of codes, phone
numbers, years and the like are not summed: their total means nothing. Stdlib only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Sequence

from .tabular import cell_text

__all__ = ["TableSummary", "ColumnTotal", "summarise_table", "MAX_SUMMARY_COLUMNS"]

#: Columns whose totals are written. A sheet with more numeric columns says how many it left out.
MAX_SUMMARY_COLUMNS = 12
_NAME_CHARS = 40
_MAX_NUMBER_CHARS = 60

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_NUMBER = re.compile(r"^[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?$")
#: Money written beside a figure. Left out of the number; the column's name usually carries it.
_MONEY = re.compile(r"^(?:egp|usd|eur|gbp|sar|aed|le|l\.e\.?|ج\.?\s?م\.?|جنيه|ريال|درهم|[$€£])\s*|"
                    r"\s*(?:egp|usd|eur|gbp|sar|aed|le|l\.e\.?|ج\.?\s?م\.?|جنيه|ريال|درهم|[$€£])$", re.IGNORECASE)
_TOTAL_ROW = re.compile(r"^(?:(?:grand |sub[- ]?)?totals?|sum|(?:ال)?(?:إجمالي|اجمالي|مجموع)(?:\s+(?:الكلي|العام|الكلى))?)\s*:?$",
                        re.IGNORECASE)
_CODE_COLUMN = re.compile(
    r"(?:^|[\s_#-])(?:id|no|nr|num|number|code|sku|barcode|ean|phone|mobile|tel|fax|zip|postcode|year|month|day|"
    r"week|lat|lng|latitude|longitude|index|row|serial)(?:$|[\s_#.-])|رقم|كود|موبايل|تليفون|هاتف|محمول|سنة|السنة|شهر|مسلسل|باركود",
    re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ColumnTotal:
    name: str
    count: int
    total: Decimal
    smallest: Decimal
    largest: Decimal
    #: Cells in the column that are neither empty nor a number.
    skipped: int = 0


@dataclass(frozen=True, slots=True)
class TableSummary:
    rows: int
    columns: int
    totals: tuple[ColumnTotal, ...] = ()
    #: Rows left out of the sums because they are totals themselves.
    total_rows: int = 0
    #: Numeric columns beyond ``MAX_SUMMARY_COLUMNS``.
    more_columns: int = 0

    def text(self, *, what: str = "Table", covers: str = "every row") -> str:
        """Two to fourteen lines a model can answer from."""
        lines = [f"{what}: {self.rows:,} rows, {self.columns} columns."]
        if self.totals:
            left_out = (f"; {self.total_rows} row(s) already labelled as a total are not added in"
                        if self.total_rows else "")
            lines.append(f"Worked out over {covers}{left_out}:")
            for c in self.totals:
                note = f", {c.skipped:,} cells are not numbers" if c.skipped else ""
                lines.append(f"- {c.name}: total {_plain(c.total)}, average {_plain(c.total / c.count, places=4)}, "
                             f"smallest {_plain(c.smallest)}, largest {_plain(c.largest)} ({c.count:,} values{note})")
            if self.more_columns:
                lines.append(f"- and {self.more_columns} more number columns")
        return "\n".join(lines)


def _plain(value: Decimal, *, places: int = 6) -> str:
    """``1234.50`` -> ``1,234.5``; never scientific notation."""
    rounded = round(value, places)
    text = f"{rounded:,f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _number(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        # The shortest decimal that is this float: what the sheet shows, not its binary tail.
        return Decimal(repr(value)) if value == value and abs(value) != float("inf") else None
    if not isinstance(value, str) or len(value) > _MAX_NUMBER_CHARS:
        return None
    text = value.strip().translate(_DIGITS).replace("٬", ",")
    if not text:
        return None
    text = _MONEY.sub("", text).strip()
    negative = len(text) > 2 and text[0] == "(" and text[-1] == ")"
    if negative:
        text = text[1:-1]
    if not text or not _NUMBER.match(text) or not any(c.isdigit() for c in text):
        return None
    bare = text.lstrip("+-")
    if len(bare) > 1 and bare[0] == "0" and bare[1].isdigit():
        return None  # 0100 is a code, not a hundred
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None
    return -number if negative else number


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _is_total_row(row: Sequence[Any]) -> bool:
    """Its first words say it is one."""
    first = next((v for v in row if not _empty(v)), None)
    return isinstance(first, str) and bool(_TOTAL_ROW.match(first.strip()))


class _Column:
    __slots__ = ("total", "count", "skipped", "smallest", "largest")

    def __init__(self) -> None:
        self.total, self.count, self.skipped = Decimal(0), 0, 0
        self.smallest: Decimal | None = None
        self.largest: Decimal | None = None


#: A column with more words than numbers after this many words is a column of words: no longer read.
_GIVE_UP_AFTER = 50


def summarise_table(header: Sequence[Any], rows: Iterable[Sequence[Any]]) -> TableSummary:
    """Count the rows and add up the number columns of a table, in one pass: ``rows`` may be a
    stream, so a big CSV never has to be held as cells.

    A column counts as numbers when at least four in five of its filled cells are. Its odd cells
    (``n/a``, ``-``) are skipped and counted.
    """
    columns: list[_Column | None] = []
    count = total_rows = 0

    def name_of(j: int) -> str:
        name = cell_text(header[j]) if j < len(header) and header[j] not in (None, "") else f"column {j + 1}"
        return " ".join(name.split())[:_NAME_CHARS]

    def widen(width: int) -> None:
        while len(columns) < width:
            columns.append(None if _CODE_COLUMN.search(name_of(len(columns))) else _Column())

    widen(len(header))
    for row in rows:
        if all(_empty(v) for v in row):
            continue
        if _is_total_row(row):
            total_rows += 1
            continue
        count += 1
        if len(row) > len(columns):
            widen(len(row))
        for j, value in enumerate(row):
            column = columns[j]
            if column is None or _empty(value):
                continue
            number = _number(value)
            if number is None:
                column.skipped += 1
                if column.skipped > _GIVE_UP_AFTER and column.skipped > column.count:
                    columns[j] = None
                continue
            column.total += number
            column.count += 1
            if column.smallest is None or number < column.smallest:
                column.smallest = number
            if column.largest is None or number > column.largest:
                column.largest = number
    found = [ColumnTotal(name_of(j), c.count, c.total, c.smallest, c.largest, c.skipped)
             for j, c in enumerate(columns)
             if c is not None and c.smallest is not None and c.largest is not None and c.count >= 4 * c.skipped]
    return TableSummary(rows=count, columns=len(columns), totals=tuple(found[:MAX_SUMMARY_COLUMNS]),
                        total_rows=total_rows, more_columns=max(0, len(found) - MAX_SUMMARY_COLUMNS))

"""Deterministic proposal edits and supplier quote reconciliation.

The caller owns approval, persistence and the provenance of an imported email.
A From address is a claim, not proof of identity. No mail is sent here.
Amounts are whole units of the stated currency. One approved change specifies
a replacement unit price, never a delta inferred from text or a model.
"""

import csv
import hashlib
import io
import re
import unicodedata
from email import policy
from email.errors import MessageError
from email.parser import BytesParser

from .store import clean

_COLUMNS = ("id", "revision", "currency", "name", "quantity", "unit_price")
_MAX = 2**53 - 1  # Also exact when a browser or JSON client previews an approval.
_MAIL_LIMIT = 512 * 1024


def _number(value, minimum=0):
    if type(value) is not int or not minimum <= value <= _MAX:
        raise ValueError("Expected a whole number in range")
    return value


def _validate(budget):
    if not isinstance(budget, dict) or set(budget) != {
        "id",
        "revision",
        "currency",
        "lines",
        "total",
    }:
        raise ValueError("Expected a complete budget")
    ident = clean(budget["id"], "budget ID", 64)
    if ident != budget["id"] or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", ident):
        raise ValueError("Invalid budget ID")
    if not isinstance(budget["currency"], str) or not re.fullmatch(r"[A-Z]{3}", budget["currency"]):
        raise ValueError("Expected a three-letter uppercase currency code")
    _number(budget["revision"], 1)
    lines = budget["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 256:
        raise ValueError("Expected 1 to 256 budget lines")
    seen = set()
    total = 0
    for line in lines:
        if not isinstance(line, dict) or set(line) - {"protected"} != {
            "name",
            "quantity",
            "unit_price",
        }:
            raise ValueError("Invalid budget line")
        if type(line.get("protected", False)) is not bool:
            raise ValueError("Expected a boolean protection flag")
        name = clean(line["name"], "line name", 96)
        key = unicodedata.normalize("NFKC", name).casefold()
        # Keep spreadsheet formulas, direction controls and multiline cells out of exports.
        if name != line["name"] or not key.isprintable() or not key[0].isalnum() or key in seen:
            raise ValueError("Expected unique printable line names starting with a letter or digit")
        seen.add(key)
        total += _number(line["quantity"], 1) * _number(line["unit_price"])
    if total != _number(budget["total"], 1):
        raise ValueError("Line items do not add up to the declared total")


def revise(budget, *, revision, target, changes):
    """Return a new revision with only the explicitly approved unit prices changed."""
    _validate(budget)
    if _number(revision, 1) != budget["revision"]:
        raise ValueError(f"Stale budget revision. Current revision is {budget['revision']}")
    if not isinstance(changes, dict) or not changes:
        raise ValueError("Specify the new unit prices to approve")
    prices = changes.copy()
    lines = []
    for line in budget["lines"]:
        item = line.copy()
        if line["name"] in prices:
            if line.get("protected"):
                raise ValueError("Cannot edit a protected budget line")
            item["unit_price"] = _number(prices.pop(line["name"]))
        lines.append(item)
    if prices or lines == budget["lines"]:
        raise ValueError("Expected changed prices for existing budget lines")
    updated = {**budget, "revision": revision + 1, "total": target, "lines": lines}
    _validate(updated)
    return updated


def subject(budget):
    """The reference that must be echoed by the supplier, including the revision."""
    _validate(budget)
    return f"[{budget['id']} v{budget['revision']}] 报价单"


def _rows(budget):
    return [[str(row.get(k, budget.get(k))) for k in _COLUMNS] for row in budget["lines"]]


def materials(budget):
    """Produce the approved plan and its machine-checkable, line-by-line quote."""
    title = subject(budget)
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(_COLUMNS)
    writer.writerows(_rows(budget))
    plan = [
        f"# {title}",
        "",
        f"合计 {budget['total']:,} {budget['currency']}",
        "",
        "| 项目 | 数量 | 单价 | 小计 | 约束 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for line in budget["lines"]:
        name = re.sub(r"([\\|`~_*\[\]<>!&])", r"\\\1", line["name"])
        count = line["quantity"]
        price = line["unit_price"]
        lock = "保持不变" if line.get("protected") else ""
        plan.append(f"| {name} | {count} | {price:,} | {count * price:,} | {lock} |")
    return {"plan.md": "\n".join(plan) + "\n", "quote.csv": out.getvalue()}


def _content(part):
    for header in ("Content-Type", "Content-Disposition", "Content-Transfer-Encoding"):
        if len(part.get_all(header, [])) > 1 or getattr(part[header], "defects", ()):
            raise ValueError("Ambiguous quote encoding")
    if part.get_content_charset("utf-8") not in ("utf-8", "us-ascii"):
        raise ValueError("Use UTF-8 for the quote")
    if str(part.get("Content-Transfer-Encoding", "7bit")).lower() not in (
        "7bit",
        "8bit",
        "base64",
        "quoted-printable",
    ):
        raise ValueError("Unsupported mail encoding")
    data = part.get_payload(decode=True)
    if not data or part.defects:
        raise ValueError("Invalid quote content")
    return data.decode("utf-8-sig", errors="strict")


def _headers(mail, name):
    # BytesParser uses surrogateescape before parsing international headers.
    # Decode RFC 6532 display names strictly without changing any body bytes.
    return [
        policy.strict.header_fetch_parse(
            key, value.encode("ascii", "surrogateescape").decode("utf-8")
        )
        for key, value in mail.raw_items()
        if key.lower() == name.lower()
    ]


def _extract(mail, sender, expected):
    for header in ("From", "Sender", "Reply-To"):
        addresses = _headers(mail, header)
        if header != "From" and not addresses:
            continue
        if len(addresses) != 1 or addresses[0].defects or len(addresses[0].addresses) != 1:
            raise ValueError("Expected one supplier address")
        if addresses[0].addresses[0].addr_spec != sender:
            raise ValueError("Supplier address does not match")
    titles = _headers(mail, "Subject")
    if (
        len(titles) != 1
        or titles[0].defects
        or re.sub(r"[ \t]+", " ", titles[0]).strip(" ") not in (expected, "Re: " + expected)
    ):
        raise ValueError("Subject does not identify the current budget revision")
    if mail.get_content_type() == "text/plain" and not mail.get_content_disposition():
        return _content(mail)
    if mail.get_content_type() != "multipart/mixed" or len(mail.get_all("Content-Type")) != 1:
        raise ValueError("Expected plain CSV or one quote.csv attachment")
    if (
        (mail.preamble or "").strip()
        or (mail.epilogue or "").strip()
        or mail["Content-Type"].defects
    ):
        raise ValueError("Ambiguous multipart message")
    parts = list(mail.iter_parts())
    if len(parts) == 2:
        # Mixed presentations can disagree. Never infer terms from free-form prose.
        cover = parts.pop(0)
        if (
            cover.get_content_type() != "text/plain"
            or cover.get_content_disposition()
            or _content(cover).strip() not in ("", "报价单见附件。", "See attached quote.")
        ):
            raise ValueError("Review the covering note before accepting this quote")
    if (
        len(parts) != 1
        or parts[0].get_filename() != "quote.csv"
        or (
            parts[0].get_content_disposition() != "attachment"
            or parts[0].get_content_type() not in ("text/csv", "application/octet-stream")
        )
    ):
        raise ValueError("Expected a single quote.csv attachment")
    return _content(parts[0])


def _check_prices(budget, rows):
    # Validate every reference before attributing a discrepancy to a supplier.
    # Never echo a message cell. Names and currency come from the approved plan.
    pending = {
        tuple(row[:-1]): line for row, line in zip(_rows(budget), budget["lines"], strict=True)
    }
    differences = {}
    for row in rows:
        line = pending.pop(tuple(row[:-1]), None)
        if line is None or not re.fullmatch(r"0|[1-9][0-9]{0,15}", row[-1]):
            raise ValueError("Quoted items do not match the approved budget")
        quoted = _number(int(row[-1]) * line["quantity"])
        approved = line["unit_price"] * line["quantity"]
        if approved != quoted:
            differences[line["name"]] = (approved, quoted)
    if pending:
        raise ValueError("Quote is missing approved items")
    for line in budget["lines"]:
        name = line["name"]
        if line.get("protected") and name in differences:
            approved, quoted = differences[name]
            currency = budget["currency"]
            raise ValueError(
                f"Protected line {name}: expected {approved} {currency}, quoted {quoted} {currency}"
            )
    if differences:
        raise ValueError("Quoted prices do not match the approved budget")


def verify_quote(budget, raw, *, sender):
    """Reconcile an entire .eml against an approved revision, returning only trusted values.

    Accepting two line changes that cancel out financially would defeat a protected
    item. Compare canonical cells, including reference, quantities and currency, as
    a multiset so duplicate, extra and missing items are detected in any order.
    """
    expected = subject(budget)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= _MAIL_LIMIT:
        raise ValueError("Expected a nonempty .eml at most 512 KiB")
    if (
        not isinstance(sender, str)
        or not sender.isascii()
        or not re.fullmatch(r"[^\s@,<>]+@[^\s@,<>]+", sender)
    ):
        raise ValueError("Expected a supplier mailbox")
    try:
        mail = BytesParser(policy=policy.strict).parsebytes(raw)
        text = _extract(mail, sender, expected)
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        if next(rows, None) != list(_COLUMNS):
            raise ValueError("Expected a quote with the approved columns")
        _check_prices(budget, rows)
    except (MessageError, csv.Error, UnicodeError, RecursionError, IndexError, KeyError):
        raise ValueError("Invalid quote message or encoding") from None
    return {
        "id": budget["id"],
        "revision": budget["revision"],
        "currency": budget["currency"],
        "total": budget["total"],
        "protected": {
            r["name"]: r["quantity"] * r["unit_price"]
            for r in budget["lines"]
            if r.get("protected")
        },
        "sha256": hashlib.sha256(raw).hexdigest(),
    }

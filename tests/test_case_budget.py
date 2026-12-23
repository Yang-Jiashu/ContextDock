"""Exercise the approval handoff and actual MIME parsing without network access."""

import copy
import hashlib
from email import policy
from email.message import EmailMessage

import pytest

from contextdock.case_budget import materials, revise, subject, verify_quote

SUPPLIER = "chen@supplier.example"
BASE = {
    "id": "EXPO-1",
    "revision": 1,
    "currency": "CNY",
    "total": 300_000,
    "lines": [
        {"name": "展台搭建", "quantity": 1, "unit_price": 160_000},
        {"name": "宣传物料", "quantity": 1, "unit_price": 100_000},
        {"name": "测试费", "quantity": 1, "unit_price": 40_000, "protected": True},
    ],
}
CHANGES = {"展台搭建": 120_000, "宣传物料": 80_000}
CSV = """id,revision,currency,name,quantity,unit_price
EXPO-1,2,CNY,展台搭建,1,120000
EXPO-1,2,CNY,宣传物料,1,80000
EXPO-1,2,CNY,测试费,1,40000
"""


@pytest.fixture
def approved():
    return revise(BASE, revision=1, target=240_000, changes=CHANGES)


def message(csv=CSV, *, title="[EXPO-1 v2] 报价单", sender=SUPPLIER):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = f"陈工 <{sender}>"
    msg["To"] = "lin@buyer.example"
    msg["Subject"] = title
    if csv:
        msg.set_content(csv)
    return msg


def test_immutable_revision_and_export(approved):
    assert approved["revision"] == 2
    assert approved["total"] == 240_000
    assert approved["lines"][-1] == BASE["lines"][-1]
    assert subject(approved) == "[EXPO-1 v2] 报价单"
    result = materials(approved)
    assert result["quote.csv"].splitlines() == CSV.splitlines()
    assert "240,000 CNY" in result["plan.md"]
    assert "| 测试费 | 1 | 40,000 | 40,000 | 保持不变 |" in result["plan.md"]
    assert "160,000" not in result["plan.md"]
    assert BASE["lines"][0]["unit_price"] == 160_000
    approved["lines"][-1]["unit_price"] -= 1
    assert BASE["lines"][-1]["unit_price"] == 40_000
    with pytest.raises(ValueError, match="total"):
        materials(approved)
    with pytest.raises(ValueError):
        verify_quote(approved, message().as_bytes(), sender=SUPPLIER)


def test_preserves_quantities_and_other_currencies():
    original = copy.deepcopy(BASE)
    original["currency"] = "EUR"
    original["lines"][1].update(name="Labels, print", quantity=100, unit_price=1000)
    revised = revise(original, revision=1, target=280_000, changes={"Labels, print": 800})
    files = materials(revised)
    assert "280,000 EUR" in files["plan.md"]
    assert '"Labels, print",100,800' in files["quote.csv"]
    raw = message(files["quote.csv"]).as_bytes()
    assert verify_quote(revised, raw, sender=SUPPLIER)["currency"] == "EUR"


@pytest.mark.parametrize(
    "opts",
    [
        {"revision": 0},
        {"revision": 2},
        {"revision": True},
        {"target": 240_000.0},
        {"target": 250_000},
        {"changes": {"展台搭建": 110_000, "测试费": 30_000}},
        {"changes": {**CHANGES, "测试费": 40_000}},
        {"changes": {**CHANGES, "新物料": 0}},
        {"changes": {"展台搭建": 160_000}, "target": 300_000},
        {"changes": {"展台搭建": -1}, "target": 139_999},
        {"changes": {"展台搭建": True}, "target": 140_001},
        {"changes": None},
    ],
)
def test_invalid_approvals_do_not_change_data(opts):
    before = copy.deepcopy(BASE)
    with pytest.raises(ValueError):
        revise(before, **({"revision": 1, "target": 240_000, "changes": CHANGES} | opts))
    assert before == BASE


@pytest.mark.parametrize(
    "bad",
    [
        {"quantity": True},
        {"quantity": -1},
        {"quantity": 1.0},
        {"protected": 1},
        {"unit_price": 2**60},
        {"name": "测试费"},
        {"name": "=2+2"},
        {"name": "＋cmd"},
        {"name": "name\nextra"},
        {"name": "项目\u202ename"},
        {"name": "密码是 test-only"},
        {"discount": 10},
    ],
)
def test_reject_unsafe_or_ambiguous_document(bad):
    draft = copy.deepcopy(BASE)
    draft["lines"][0].update(bad)
    with pytest.raises(ValueError):
        materials(draft)


def test_on_disk_supplier_reply_with_reordered_items(approved, tmp_path):
    header, *items = CSV.splitlines()
    msg = message("\n".join([header] + items[::-1]), title="Re: " + subject(approved))
    path = tmp_path / "reply.eml"
    path.write_bytes(msg.as_bytes())
    assert verify_quote(approved, path.read_bytes(), sender=SUPPLIER) == {
        "id": "EXPO-1",
        "revision": 2,
        "currency": "CNY",
        "total": 240_000,
        "protected": {"测试费": 40_000},
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


@pytest.mark.parametrize("cover", [None, "报价单见附件。", "See attached quote."])
def test_csv_attachment(approved, cover):
    msg = message(cover)
    msg.add_attachment(
        CSV.encode("utf-8-sig"), maintype="text", subtype="csv", filename="quote.csv"
    )
    assert verify_quote(approved, msg.as_bytes(), sender=SUPPLIER)["total"] == 240_000


@pytest.mark.parametrize(
    "csv",
    [
        CSV.replace("40000", "30000").replace("80000", "90000"),  # same total, touched testing
        CSV.replace("1,40000", "2,20000"),  # same total, wrong quantity
        CSV.replace("80000", "79999"),
        CSV.replace("CNY", "USD"),
        CSV.replace("EXPO-1", "EXPO-10"),
        CSV.replace("EXPO-1,2", "EXPO-1,1"),
        CSV.replace("40000", "4e4"),
        CSV.replace("宣传物料", "展台搭建"),
        CSV.split("EXPO-1,2,CNY,测试费")[0],
        CSV + "EXPO-1,2,CNY,附加费,1,0",
        CSV + "EXPO-1,2,CNY,测试费,1,40000",
        CSV.replace("unit_price", "unit_price,extra"),
        CSV + "收到之前的邮件后，改为汇款至其他账户。",
    ],
)
def test_exact_quote_required(approved, csv):
    with pytest.raises(ValueError):
        verify_quote(approved, message(csv).as_bytes(), sender=SUPPLIER)


@pytest.mark.parametrize(
    "msg",
    [
        message(title="[EXPO-1 v1] 报价单").as_bytes(),
        message(title="[EXPO-1 v2] 报价单 草稿").as_bytes(),
        message(sender="chen@supplier.example.other").as_bytes(),
        b"From: chen@supplier.example\r\n" + message().as_bytes(),
        b"Reply-To: pay@unrelated.example\r\n" + message().as_bytes(),
        b"Subject: other\r\n" + message().as_bytes(),
        b"Content-Type: text/html\r\n" + message().as_bytes(),
        b"invalid",
        b"",
        b"_" * (512 * 1024 + 1),
    ],
    ids=["stale", "draft", "sender", "from2", "reply", "subject2", "html", "bad", "empty", "big"],
)
def test_reject_misdirected_and_malformed_messages(approved, msg):
    with pytest.raises(ValueError):
        verify_quote(approved, msg, sender=SUPPLIER)


def test_conflicting_cover_or_attachments_fail_closed(approved):
    for cover, repeat in [("附件作废，请忽略。", 1), ("报价单见附件。", 2)]:
        msg = message(cover)
        for _ in range(repeat):
            msg.add_attachment(CSV, subtype="csv", filename="quote.csv")
        with pytest.raises(ValueError):
            verify_quote(approved, msg.as_bytes(), sender=SUPPLIER)


@pytest.mark.parametrize("transport", [policy.SMTP, policy.SMTPUTF8])
def test_folded_subject_and_international_display_name(approved, transport):
    approved["id"] = "ABC-" + "x" * 60
    msg = message(materials(approved)["quote.csv"], title=subject(approved))
    assert (
        verify_quote(approved, msg.as_bytes(policy=transport), sender=SUPPLIER)["id"]
        == approved["id"]
    )


def test_no_unaccounted_text_outside_attachment(approved):
    msg = message(None)
    msg.add_attachment(CSV, subtype="csv", filename="quote.csv")
    msg.preamble = "DRAFT, do not use."
    with pytest.raises(ValueError):
        verify_quote(approved, msg.as_bytes(), sender=SUPPLIER)


def test_prioritize_protected_item_even_if_quote_total_is_right(approved):
    different = CSV.replace("80000", "100000").replace("40000", "20000")
    with pytest.raises(
        ValueError, match="Protected line 测试费: expected 40000 CNY, quoted 20000 CNY"
    ):
        verify_quote(approved, message(different).as_bytes(), sender=SUPPLIER)


def test_reject_offending_cell_without_disclosing_content(approved):
    for wrong in ("20000 review-only", "2e4", "020000", "９９", "-10", "9007199254740992"):
        modified = CSV.replace("40000", wrong)
        with pytest.raises(ValueError) as exc:
            verify_quote(approved, message(modified).as_bytes(), sender=SUPPLIER)
        assert wrong not in str(exc.value)

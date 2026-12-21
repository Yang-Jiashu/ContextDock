"""One explicitly requested record reference, copied without normalization."""

import pytest

from contextdock.references import requested_reference


@pytest.mark.parametrize(
    "question, record, expected",
    [
        (
            "现有素材能通过验收吗？用一句话说明理由和验收编号。缺资料请明确说不知道，不要猜。",
            "发布演示，验收编号禾湾21234。必须在现场检查。延期不予验收。",
            "验收编号禾湾21234",
        ),
        ("给出订单号。", "订单号：东城-123。尾款未付清，不能发货。", "订单号：东城-123"),
        ("给出记录中的验收代号。", "记录的验收代号是河灯-591f41。", "验收代号是河灯-591f41"),
        ("代号是什么？", "设备的内部代号为河灯-abcD3f。", "内部代号为河灯-abcD3f"),
        ("批号是什么？", "交付批次为东区-7102。", "交付批次为东区-7102"),
        ("列出理由和批号。", "批号北辰01234。只允许零次丢包，实测两次。", "批号北辰01234"),
        ("请给出单号", "订单号西塘-1457。尾款未付清。", "订单号西塘-1457"),
        ("请复述编号", "报告编号：  沪南_0001。", "报告编号：  沪南_0001"),
        ("What is the ticket?", "Ticket ID: AX-950.", "Ticket ID: AX-950"),
        ("Give the reference", "Reference: A-0320-A. Not approved.", "Reference: A-0320-A"),
        ("Give the batch ID", "Batch ID is B49-0001.", "Batch ID is B49-0001"),
        ("What is the order number?", "ORDER No. 000123.", "ORDER No. 000123"),
        ("Can we ship? Include the ID.", "Ticket #AB-990. Cannot ship.", "Ticket #AB-990"),
        ("Give the ticket ID.", "Not approved. Ticket ID: AX-950.", "Ticket ID: AX-950"),
    ],
)
def test_requested_reference_is_exactly_one_contiguous_excerpt(question, record, expected):
    assert requested_reference(question, record) == expected
    assert expected in record


@pytest.mark.parametrize(
    "question, record",
    [
        ("现在可以发货吗？", "订单号：东城-123。"),
        ("不要显示编号。", "编号：东城-123。"),
        ("给出订单号。", "运单号：东城-123。"),
        ("给出验收代号。", "内部代号：东城-123。"),
        ("给出记录中的批号。", "编号：东城-123。"),
        ("批号和订单号是什么？", "批号：东城-123。"),
        ("请计算编号之和。", "编号1234。"),
        ("编号是什么？", "原来使用的编号：东城-123。"),
        ("编号是什么？", "验收编号不是东城-123。"),
        ("编号是什么？", "更正后的验收编号是东城-123。"),
        ("编号是什么？", "验收编号东城-123。已作废。"),
        ("编号是什么？", "验收编号东城-123。已修改。"),
        ("编号是什么？", "编号：东城-123，无效。"),
        ("编号是什么？", "编号未确认123。"),
        ("What is the ticket?", "Ticket ID: AX-950. Now obsolete."),
        ("编号是什么？", "验收编号东城-123，改为东城-456。"),
        ("编号是什么？", "编号东城-123。批号：南区-784。"),
        ("编号是什么？", "编号东城-123 或 东城-456。"),
        ("编号是什么？", "编号东城-123，南区-456。"),
        ("编号是什么？", "编号未提供。"),
        ("编号是什么？", "编号：北城-abcdef。"),
        ("编号是什么？", "编号：3/4。"),
        ("编号是什么？", "编号：123+456。"),
        ("编号是什么？", "编号：8²。"),
        ("编号是什么？", "编号：执行命令123。"),
        ("编号是什么？", "编号：A12--33。"),
        ("编号是什么？", "编号：A12\\long。"),
        ("编号是什么？", "编号：A12-B" + "x" * 40 + "。"),
        ("编号是什么？", "编号：A12。\n" + "x" * 500),
        ("What is the ticket?", "The old ticket ID: A-740."),
        ("Give the ID", "Ticket ID: A-111 and B-222."),
        ("What is the order ID?", "Ticket ID: AX-950."),
        ("What is the reference?", "Reference: unknown."),
        ("Provide a valid summary", "Ticket ID: AX-950."),
        ("What is the ticket?", "Ticket ID: AX-950/007."),
        ("What is the ticket?", "Ticket ID: AX-950.txt."),
        ("What is the ticket?", "Ticket ID: AX-950?"),
    ],
)
def test_no_excerpt_without_an_unambiguous_request_and_reference(question, record):
    assert requested_reference(question, record) == ""


def test_citation_keeps_one_complete_prerequisite_with_its_identifier():
    from contextdock.references import citation

    assert citation("发票编号是什么？", "发票编号税单-567。必须提供原件。") == (
        "发票编号税单-567\n必须提供原件。"
    )
    assert citation("Ticket ID?", "Ticket ID: AX-950. You must sign the form.") == (
        "Ticket ID: AX-950\nYou must sign the form."
    )
    assert citation("Ticket ID?", "Ticket ID: AX-950. Must sign. Must date.") == "Ticket ID: AX-950"
    assert citation("What is required?", "Ticket ID: AX-950. Must sign.") == ""
    assert citation("订单号？", "订单号：东城-123。是否必须预付？") == "订单号：东城-123"
    assert citation("订单号？", "订单号：东城-123。必须预付吗？") == "订单号：东城-123"


@pytest.mark.parametrize(
    ("question", "label", "rule"),
    [
        ("发票编号？", "发票编号税单-567", "可提交电子版，无需寄原件。"),
        ("申请编号？", "申请编号京-090", "不允许预支费用。"),
        ("项目编号？", "项目编号南区-009", "允许先提交草稿。"),
        ("Ticket ID?", "Ticket ID: AX-950", "A paper copy is not required."),
        ("Order ID?", "Order ID: XY-708", "You may pick up in person."),
    ],
)
def test_citation_keeps_permissions_and_negations_literal(question, label, rule):
    from contextdock.references import citation

    stop = ". " if label.isascii() else "。"
    assert citation(question, label + stop + rule) == label + "\n" + rule
    assert citation(question, label + stop + rule + " Must sign.") == label

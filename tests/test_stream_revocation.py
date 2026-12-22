"""Only a change to the obligation should displace a selected notice."""

import pytest

from contextdock.stream_obligation import superseded


@pytest.mark.parametrize(
    "action, latest",
    [
        ("月底前提交盘点表", "整单撤销按收货日期记账。盘点员月底核验发票。"),
        ("补交押金凭证", "柜员撤销重复交易，押金由财务统一核算。"),
        ("申请图书借阅证", "图书订单已取消，读者下周可重新下单。"),
        ("缴纳场地押金", "按照原通知，取消预约按实际到场时刻结算。"),
        ("提交作品登记表", "已撤回的作品登记在另一本册子里。"),
        ("申请通行证", "通行证的印刷批次已更正，申请要求不变。"),
        ("submit an invoice", "An order was withdrawn. The invoice date is on file."),
        ("register a vehicle", "A vehicle order was withdrawn under the previous policy."),
    ],
)
def test_operational_events_do_not_revoke_obligations(action, latest):
    assert not superseded(action, latest)


@pytest.mark.parametrize(
    "action, latest",
    [
        ("申请借阅证", "原通知已撤回。"),
        ("补交押金", "即日起取消押金。"),
        ("申请借阅证", "旧公告自即日起正式作废。"),
        ("补交材料", "撤销此前的公告，改用新流程。"),
        ("提交盘点表", "更正上一条通知，改由系统自动汇总。"),
        ("提交发票", "开票政策已更新。原规定现已作废。"),
        ("申请停车证", "现取消申请停车证。"),
        ("提前支付押金", "押金缴纳要求已取消。"),
        ("登记车牌", "更正：车牌改为入场时自动识别。"),
        ("领取门票", "参观者无需领取门票。"),
        ("apply for a pass", "The previous notice has been withdrawn."),
        ("submit an invoice", "The invoice requirement was rescinded."),
        ("register a vehicle", "Correction: vehicle registration is now optional."),
    ],
)
def test_later_policy_change_still_displaces_obligation(action, latest):
    assert superseded(action, latest)

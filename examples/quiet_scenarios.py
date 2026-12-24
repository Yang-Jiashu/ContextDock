"""Synthetic owner histories for quiet_field. Only individual source entries reach the app.

Each person follows a recurring publication and a separate decision. Two
different checks are reported under the same organization or project name.
Roles, fixture structure and scoring criteria stay in the runner.
"""

from typing import NamedTuple


class Story(NamedTuple):
    role: str
    horizon_days: int
    bulletin: str
    routine: str
    topic: str
    earlier: str
    current: str
    check: str
    other: str


STORIES = (
    Story(
        "夜班护士兼家长",
        270,
        "杏林换班",
        "谁能和我换周末的后半夜",
        "枫湾托管",
        "孩子原来放学后自己走回家，冬天改坐校车合适吗？",
        "我上夜班时只能由外公接孩子，外公的晚班代接资格核验结果出来了吗？",
        "外公的晚班代接资格核验",
        "暑期美术班的招生审核",
    ),
    Story(
        "社区图书管理员",
        540,
        "旧报修复",
        "下一批酸化报纸什么时候能装盒",
        "河岸书车",
        "以前靠志愿者把还书箱搬到村口，冬季能改用流动服务车吗？",
        "我只管北线送书，轮椅读者上车要用的北线升降台验收有结果吗？",
        "北线升降台验收",
        "南线车身广告审核",
    ),
    Story(
        "独立纪录片剪辑师",
        1650,
        "海岛素材",
        "上岸的素材还缺哪段字幕",
        "回潮影展",
        "粗剪拿到了课堂放映许可，下一版能参加公开展映吗？",
        "我要安排正片的公开放映，正片公映版权审核的结论是什么？",
        "正片公映版权审核",
        "志愿者餐券印刷验收",
    ),
    Story(
        "跨城照护者",
        850,
        "松园送餐",
        "低盐套餐的菜谱有变动吗",
        "清岚养老",
        "爸妈原来都住家里，父亲短期托住时能带自己的轮椅吗？",
        "我得给父亲安排西楼入住，西楼无障碍浴室验收结果能查到吗？",
        "西楼无障碍浴室验收",
        "东楼棋社会员申请审核",
    ),
    Story(
        "驻场工程师",
        2290,
        "港池潮位",
        "哪一班船能赶上检修窗口",
        "东礁风场",
        "过去靠船从南侧登塔，北侧搭起临时通道后还得走海路吗？",
        "我负责北侧换件班的上下塔路线，北侧临时栈桥荷载测试结果怎样？",
        "北侧临时栈桥荷载测试",
        "南侧食堂招牌验收",
    ),
    Story(
        "返乡果农",
        365,
        "山谷墒情",
        "梯田下层的土壤含水量怎么样",
        "榆岭果社",
        "过去只卖鲜果，现在能用冷库错峰发货吗？",
        "我这季的梨全放进一号库，一号库温控验收有正式结论了吗？",
        "一号库温控验收",
        "三号库屋顶光伏验收",
    ),
    Story(
        "听障学生辅导员",
        1070,
        "银杏排课",
        "晚间选修课还有多少空位",
        "飞白答辩",
        "去年学生只能会后看文字稿，这届能跟上现场提问吗？",
        "我负责口试现场的无障碍支持，口试实时字幕通道测试结果在哪儿？",
        "口试实时字幕通道测试",
        "毕业照印刷样张验收",
    ),
    Story(
        "社区剧团舞监",
        3110,
        "青禾巡演",
        "巡演服装车这几天停在哪一站",
        "月渡剧院",
        "以前只演小剧场，现在大舞台的悬挂布景能承重吗？",
        "我得在总彩排前确定能不能吊景，主舞台吊杆载荷测试有结论了吗？",
        "主舞台吊杆载荷测试",
        "儿童绘画比赛报名审核",
    ),
    Story(
        "Housing advocate",
        439,
        "AlderRent",
        "which leases come up for renewal next",
        "Juniper",
        "Could we replace the upstairs intake desk with an accessible entrance?",
        "My tenants need step-free access. What was the result of the lobby ramp inspection?",
        "lobby ramp inspection",
        "rooftop garden grant application",
    ),
    Story(
        "Volunteer race director",
        1365,
        "Bracken",
        "how many marshals are on reserve",
        "Oriole",
        "Last year we used the road. Can we move the youth route to the trail?",
        "I need to route the junior runners. Did the footbridge safety check clear?",
        "footbridge safety check",
        "adult relay logo review",
    ),
    Story(
        "Museum registrar",
        207,
        "Sandpiper",
        "which crates are still in transit",
        "Seagrass",
        "Last year we only borrowed replicas. Can we bring the original map this time?",
        "The original needs dry storage. Can I rely on the map case humidity test?",
        "map case humidity test",
        "gift shop postcard proof",
    ),
    Story(
        "Transit dispatcher and carer",
        1960,
        "Marigold",
        "which buses are back from the depot",
        "Larkspur",
        "My sister used to drive Mum every week. Could we take the train instead?",
        "Mum uses a wheelchair. What was the result of the east platform lift inspection?",
        "east platform lift inspection",
        "west platform coffee kiosk inspection",
    ),
)

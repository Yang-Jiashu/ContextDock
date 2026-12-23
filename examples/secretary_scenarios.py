"""Public synthetic stories for the live, local secretary acceptance run.

Each scenario has one concrete dependency and one unrelated, same-entity
control. Neither expected outcomes nor personas are sent to the model.
"""

from typing import NamedTuple


class Scenario(NamedTuple):
    role: str
    code: str
    intent: str
    previous: str
    reason: str
    action: str
    earlier: str
    later: str
    control: str


STORIES = (
    Scenario(
        "采购负责人",
        "NR-815",
        "实验室扩容",
        "用最低价签两年",
        "设备停机会影响实验，先确认备用机",
        "核对替换设备清单",
        "原机送修期间必须保留一台备用仪器。",
        "厂家的借用设备要等到下个月才能发出，维修期间将没有替代机。",
        "厂区餐厅下个月开始供应早餐。",
    ),
    Scenario(
        "幼儿家长",
        "TW-203",
        "接孩子放学",
        "沿用去年的接送安排",
        "今年要换人接，先核对授权",
        "检查外公的代接资格",
        "放学时只有登记过的家属才能把孩子带走。",
        "外公今晚去校门口接人，他的名字还没填到名单里。",
        "外公在学校旁的球场订了周六的羽毛球场地。",
    ),
    Scenario(
        "社区医生",
        "HR-563",
        "社区出诊排班",
        "每周二出诊",
        "偏远社区优先，保留交通时间",
        "确认巡诊车到站时间",
        "义诊器材须由专车在开诊前运到村里。",
        "车辆下午才到，上午的现场接诊没有设备可用。",
        "村委会下午要讨论垃圾分类标识。",
    ),
    Scenario(
        "独立设计师",
        "JG-484",
        "画册交付",
        "尽快出样",
        "先拿到作者书面许可",
        "核对封面图授权范围",
        "封面照片得到摄影师书面同意之前不能付印。",
        "作者回复只允许内部预览，印刷厂的对外发行版尚未获准。",
        "摄影师想把下次例会的饮料换成茶。",
    ),
    Scenario(
        "研究生",
        "WX-097",
        "论文归档",
        "优先投递论文",
        "后续数据可复核优先",
        "检查数据集的公开许可",
        "匿名样本必须先公开下载才能通过可复现性评审。",
        "目前只有实验室内部账号能取到研究数据，外部评委无法复核。",
        "实验室的植物周五需要浇水。",
    ),
    Scenario(
        "创业者",
        "LT-501",
        "种子轮交割",
        "尽早到账",
        "先确保所有签字完整",
        "核对董事签署状态",
        "款项拨付以全体董事签字为前提。",
        "财务说还有一位董事没有签名，这批钱暂时不能打出。",
        "董事会合照的相框已送到前台。",
    ),
    Scenario(
        "外派工程师",
        "MX-748",
        "设备进场",
        "赶在周一完工",
        "先保障现场准入",
        "检查园区通行凭证",
        "施工人员须持有效访客证才能进入园区。",
        "保安说昨日发的临时卡已经过期，安装组被拦在门外。",
        "园区北门花坛重新栽了月季。",
    ),
    Scenario(
        "家庭照护者",
        "PL-629",
        "陪父亲复查",
        "安排上午复诊",
        "行动不便，需要无障碍路线",
        "确认电梯检修后的替代路线",
        "父亲坐轮椅，到二楼门诊必须使用电梯。",
        "二楼唯一的升降梯检修停用，轮椅现在上不去。",
        "父亲的老照片已经从影楼寄回。",
    ),
    Scenario(
        "展览策划",
        "QZ-612",
        "展览开幕",
        "多借几件展品",
        "先核清借展条件",
        "查验湿度控制记录",
        "纸本文物只有展厅湿度达标才能进柜。",
        "除湿机昨夜停机，湿度超过馆方上限，原件今天无法布展。",
        "馆内志愿者的午餐菜单已经贴出。",
    ),
    Scenario(
        "律师",
        "BC-359",
        "客户材料递交",
        "周五前发送文件",
        "对外分享之前先脱敏",
        "复核公开附件",
        "提交给第三方的副本不能露出当事人住址。",
        "准备发出的扫描件末页还保留着完整的家庭地址。",
        "扫描仪新买的防尘罩到货了。",
    ),
    Scenario(
        "职业培训师",
        "PA-456",
        "课程上线",
        "尽量扩大招生",
        "听障学员能完整参与",
        "检查视频字幕",
        "每一节录播都必须配上双语字幕才可以发布。",
        "第三课只有声音和画面，翻译还没把文字轨交过来。",
        "第三课的讲师刚换了办公桌。",
    ),
    Scenario(
        "Logistics lead",
        "EU-384",
        "Cold-chain handoff",
        "Minimize cost",
        "Keep the cold chain intact",
        "Check refrigerated capacity",
        "The vaccine shipment must stay below eight degrees until handoff.",
        "The assigned van has no cooling, so the vials would exceed the temperature limit in transit.",
        "The driver of the assigned van ordered a new uniform.",
    ),
)

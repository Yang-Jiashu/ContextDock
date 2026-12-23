# 一件事该不该现在找你

**“外公今晚去校门口接人，他的名字还没填到名单里。”** 此前学校发过一封邮件，要求接孩子的家属先登记。另一条消息说，外公在学校旁的球场订了周六的羽毛球场地。

这三条记录里，有两条值得连起来。秘书应该让你看到「检查外公的代接资格」，并列出原文。确认其中一条消息有误并驳回后，这件事就不该继续靠这条依据排在前面。整个过程不需要让模型决定谁有权接孩子。

[场景数据](../examples/secretary_scenarios.py) · [可运行脚本](../examples/secretary_field.py) · [语义图谱](semantics.md) · [长期意图](secretary.md) · [授权排期](autonomy.md)

## 3.3.0 验收记录

[查看逐组结果](secretary-results.json)。使用本地 Qwen3-4B-Instruct-2507，Q4_K_M 量化。十二个独立工作区共执行 432 次 CLI，264 项检查通过。模型逐对读取 24 对记录，最终图谱保留了 12 条有关的依赖，排除了 12 条干扰信息。6 组由本人撤销委托，6 组在记录阻塞后使旧版本失效。这里的判定是模型和本地程序共同产出的结果。

初测的候选混淆和主题编号问题修复后，先完成一轮。随后发现日历结束时间被拼进了导入正文，影响导出后再读回的原文一致性。修正后第二轮前 8 组连续执行，环境重启后按 `--case` 分别完成第 9 至 12 组。所有组使用同一份修复版安装包和同一模型文件，每组从空目录开始。两轮逐组摘要一致。

## 复跑

使用仓库源码或发布包，安装对应版本的 ContextDock。Linux、macOS 或 Windows 上启动支持 JSON Schema 的本地 OpenAI 兼容模型服务。以下命令以已有的 llama.cpp 和 Qwen3 GGUF 为例。将模型路径替换为本机文件。脚本无需邮箱密码，不会联系真实收件人。

```sh
llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf -a Qwen3-4B-Instruct-2507 --host 127.0.0.1 --port 18876 -c 6144 --parallel 1 --temp 0 -s 114
```

另开终端，从源码根目录运行。需要 Python 3.11 或更高版本。第二条命令运行整批，第一条可单独复查家长案例。

```sh
python examples/secretary_field.py --case 2
python examples/secretary_field.py
python examples/secretary_day.py
python examples/secretary_service.py
python examples/secretary_year.py
python examples/first_song.py --out month-replay
```

模型名和端口可以用 `--model` 与 `--port` 指定。脚本在临时目录中创建工作区和来源。每组结束后清理这些文件。任何一项验收失败都会返回非零退出码。月度回放需使用全新的输出目录，详见[《差一点》](first-song.md)。

## 每组检查什么

1. **八年前就说过，后来又改过。** 用受控时钟走过六次偏好选择、定期复核、等待结果和一次改变主意。通过正式备份命令迁到第二个工作区。最新目的、已替代的旧决定和过去各年的选择都应在。旧版本写入应被拒绝。多年未跟进只补一份简报，再次启动不重复。
2. **消息换了说法。** 通过授权预览和确认接入 EML 邮件和聊天、Agent 或普通记录。每组有一条影响决定的消息和一条干扰消息，顺序交替。一半案例带共享编号，另一半没有共享编号。开始时图谱不得已经有边。真实模型应独立判定两对，只保留正确的一对。校验两端逐字引文、来源和当前下一步，并验证重复运行不再次请求模型。
3. **人纠正，系统更新。** 驳回推断后，秘书回顾和优先事项都应撤回对应依据。断开来源后不再显示相关边。原始记录和本人决定分开处理。
4. **把复核安排好。** 授权只对当前意图版本生效。等待本人确认时不排。确认后避开 9 点的会议，10 点排入。把 ICS 会议延长到 11 点，同一条待办移到 11 点。全天已满时应把排期问题交给本人。最后一半案例撤销委托，另一半修改意图。即使恢复空档，旧委托也不能复活。检查外部日历文件保持不变。

| 角色 | 会改变原决定的线索 | 应保持安静的消息 |
| --- | --- | --- |
| 采购负责人 | 借用设备到货晚于送修期 | 厂区餐厅供应早餐 |
| 幼儿家长 | 接孩子的家属尚未登记 | 同一人在附近订了球场 |
| 社区医生 | 设备车下午才到，上午无法出诊 | 村委会讨论垃圾分类 |
| 独立设计师 | 仅获内部预览许可 | 摄影师更换例会饮料 |
| 研究生 | 外部评委拿不到复现数据 | 实验室植物要浇水 |
| 创业者 | 款项拨付缺董事签名 | 董事合影相框到货 |
| 外派工程师 | 临时通行卡过期 | 北门花坛重新栽种 |
| 家庭照护者 | 唯一的升降梯检修 | 父亲的照片寄回 |
| 展览策划 | 除湿停机，湿度超过借展限制 | 馆内午餐菜单 |
| 律师 | 对外副本仍有家庭地址 | 扫描仪防尘罩到货 |
| 职业培训师 | 第三课翻译字幕未交 | 第三课讲师换了办公桌 |
| 冷链物流负责人（英文） | 指派的车辆无法维持规定温度 | 同一位司机订了制服 |

## 一个人同时要顾三件事

[另一个独立回放](../examples/secretary_day.py)只需安装 ContextDock，运行 `python examples/secretary_day.py` 即可。安排发生在两天后的下午，用 UTC 统一展示。每个步骤都重新启动 CLI，优先级由本人给出。

| 发生的变化 | 整理培训问卷 | 核验客户附件 | 准备家属证明 | 需要本人处理 |
| --- | --- | --- | --- | --- |
| 13:30 开始有空，三项各需 45 分钟 | 15:00 | 14:15 | 13:30 | 无 |
| 消防检查延长到 14:30，16:00 前只剩 90 分钟 | 暂停 | 15:15 | 14:30 | 问卷排不下 |
| 本人登记客户已经签收，附件无需复核 | 原待办移到 15:15 | 关闭旧授权 | 14:30 | 无 |
| 本次证明已备齐，撤销日历访问 | 关闭旧授权 | 关闭旧授权 | 本次完成 | 无 |

这次实跑用 22 个 CLI 进程，出现一次需本人处理的决定。勾选准备证明只完成这次工作，长期照护事项仍在。最后逐字节核对了外部日历文件。

## 不手动同步，后台会跟上吗

[服务测试](../examples/secretary_service.py)启动实际的 `contextdock personal` 服务，使用随机本机端口。测试只改写 ICS 文件，之后仅执行只读查询。等待服务把 10 点的同一条待办调整到 11 点。再次延长会议，等到当天排不下，再观察有没有置顶。接着关闭服务、恢复日历并重启，验证排期恢复。撤销授权再重启一次，检查旧待办是否仍然失效。每一阶段最多等 90 秒。服务运行时才会轮询。

## 怎么看结果

模型负责跨来源语义分类。历史恢复、版本校验、引用、排序、排程和撤回由本地程序执行。场景共用一套排期压力测试，人物、用途和证据不同。这些是开发时可见的合成用例，使用真实模型、CLI、SQLite 和文件读写。年份通过时钟加速。它们不能估计真实用户误报率、证明连续运行八年或证明某款手机收到了通知。

初测时，混在一次请求中的候选让模型误连了同一个人的球场消息。新版逐对调用，要求指出新事实影响的条件。采购场景还暴露出两个问题。编号前缀会让意图丢失证据，设备晚到会被误当成原要求已被替换。现在仅接受唯一编号的完整主题匹配，并保留没有被明确替换的必要条件。

## Reproduce in English

The first command starts a loopback model. Run the Python commands from the repository root with the matching package installed. Each synthetic persona has an independent workspace, two candidate pairs, a corrected mandate and a changing calendar. The model sees only one pair per request. A run fails on missed links, extra links, wrong evidence, stale authority, duplicated work or a changed calendar. Dates are accelerated. This is a development regression set with a shared workflow, so it does not measure population accuracy or delivery to locked phones.

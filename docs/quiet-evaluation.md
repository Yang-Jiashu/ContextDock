# 小渡何时应该打扰你？

**ContextDock 3.4.0** · [开启主动发现](quiet.md) · [English summary](#english-summary)

上班前，一位夜班护士在托管机构的登记表里看到外公的晚班代接资格已经通过，随后又收到一封说未通过的邮件。她真正需要确认的是今晚能否接走孩子。系统能不能记起她几个月前问过的问题，把两份证据一起交给她？这时，美术班招生又来了一对矛盾通知。更晚的消息会不会挤掉前一件事？

[第 1 组记录](quiet-results.json)可以核对这个过程。把代接问题交给小渡跟进后，重开进程、邮件更新、同机构另一项审核发生冲突，仍只有原来那一条待办。撤回授权后，待办消失。小渡没有替家长认定资格有效。

## 验证了哪些行为

在隔离环境安装候选 wheel，启动真实 Qwen3-4B-Instruct-2507（GGUF Q4_K_M）回环服务。测试脚本生成虚构的聊天、登记表、邮件和日历文件。通过正式导入器、SQLite、关联图、秘书、待办和 CLI 回放，程序以外的评分器保存预期答案。模型实际收到的是应用筛出的当前问题或指令和有限的来源摘录。一次模型调用只判断一项是否值得核对。

| 回放 | 模型参与 | 可核对结果 |
| --- | --- | --- |
| [12 组同输入对照](../examples/quiet_field.py) | 24 次复核 | [逐组记录](quiet-results.json)含 12 个相关冲突、12 个同机构干扰、重复检查、授权、重启和撤销 |
| [4 条独立时间线](../examples/quiet_journeys.py) | 4 次复核 | [逐步结果](quiet-journeys.json)含趋势、缺报、路线换版和跨主题变更，11 次 CLI 子进程 |
| [4 组换说法对照](../examples/quiet_paraphrase.py) | 8 次复核 | [逐项判断](quiet-paraphrase.json)列出本地规则、模型判断、最终置顶和未授权待办数 |
| [夜班调度员](../examples/quiet_schedule.py) | 0 次 | [同一日历与不同偏好](quiet-schedule.json)，跟踪 18 次完成、5 次撤销和 1 次过期，每个空间独立计数 |

## 先学会少打扰，再检查漏掉了什么

为[每个角色](../examples/quiet_scenarios.py)建两个独立的个人空间，读取相同的文件。一边从未反馈，另一边只在头两次不同日期出现缺报时点「少看此类」。每次缺报之间都有正常更新。第三、四次的新事件用于比较，第四次判断结束后才点「有用」，第五次检查是否恢复。

| 阶段 | 无反馈时置顶 | 学到偏好后置顶 |
| --- | ---: | ---: |
| 第三次缺报 | 12 | 0 |
| 第四次缺报 | 12 | 0 |
| 改回「有用」后的第五次 | 12 | 12 |

之后 12 个相关冲突全部置顶，12 个干扰均未置顶。又各自加进一对更新的无关通知，已授权待办仍指向原先的问题。过滤同类缺报与维护待办由本地策略完成。**24 → 0** 衡量指定的两次后续缺报是否登上秘书面板首位。面板展开次数、锁屏推送数、用户满意度另需实测。

## 四种不同的长期判断

- **海岸调查员**记录跨度 1,960 天。只有一个监测站变化时不置顶。两站在连续两个 56 天窗口中，合计记录日由 3 天升至 8 天，提示重新核对徒步测绘安排。第二站撤回数据，趋势随即撤回。记录密度本身不能证明事故率上升。
- **创业者**融资前又提起季度版税。旧问题沉寂时保持安静。近期账本仍有其他更新，过去通常每 90 天一次的报表已经 180 天没出现。提示先核对来源，新的报表到达后停止跟进。
- **仓库运营主管**把夜班外包车队从北门改到西门。北门的跟进授权和待办随旧版指令失效。两份新规对西门冷藏车通行的要求冲突，秘书提示核对。统一名单生效后关闭。
- **陪诊家属**照顾依赖无障碍班车的母亲。班车 09:30 到达，邮件把门诊从 10:00 改到 07:40。通过共同预约编号把不同主题的记录关联起来。本人表示不再跟进后，自动待办撤回。

## 规则听不懂时，模型增加了什么

给每个人分别接入同一机构的两种通知，在独立个人空间逐一测。只改通知所指的对象。对每条结果，评分器同时核对预期、实际模型调用、是否置顶、是否未经授权创建待办。

| 用户用词 | 有关的变化 | 同机构干扰 |
| --- | --- | --- |
| 转学时的预防针电子记录 | 电子疫苗接种凭证 | 电子校报投稿 |
| 演唱时的无线话筒（radio mic） | 无线麦克风许可 | 无线检票机许可 |
| 鲜草莓怎么冷藏保鲜 | 低温库制冷系统 | 办公区供暖系统 |
| 观众看不懂西语，需要英文屏幕文字 | 英文字幕 | 英文餐饮手册 |

单靠本机规则，这八项都没有置顶。接入模型后，四项有关的变化全部置顶。四项干扰中，模型明确略过两项，另两项表示不能确定，面板均保持安静。没有一项未经授权变成待办。

试跑时模型曾漏掉冷藏需求。第一次放宽判断后，又把办公区供暖错认为有关。修订后，如果本人问的是一项明确的审核，就核对这一项本身。如果本人只描述了需求，就从相互矛盾的记录里找出共同的审核对象，去掉重复的机构名，再交给模型比较实际用途。早期版本的 12 组对照只通过 10 组。模型漏掉了步桥安检，又把明信片打样错当成展柜湿度测试的相关变动。英文审核问题现在单独核对用户提到的审核对象，避免把“问的是哪项检查”混同于“检查是否通过”。

另一个回归来自同一机构两件事同时发生，原先按新旧排序会漏掉本人关心的事。现在优先比较与本人问题的关联，再看时间。分别保留[回归测试](../tests/test_quiet_review.py)和实测数据，方便换模型复查。

## 自动排期的边界

夜班调度员过去三个有记录的日期都在下午标记同主题的专注任务已完成。两个空间获得相同的一次性授权和日历快照。空闲时，一个选 09:00，另一个学到偏好后选 12:00。午间有会时，后者选 14:30。下午排满就退回 10:15，全天没有空位就不排。明确指定上午，或清除学习记录，恢复到 09:00。勾选时间只能作为线索。排期在授权范围内保持，日历文件的字节没有改变。

## 复跑

在源码目录安装同版本应用并启动支持严格 JSON Schema 的可信本机服务。本次模型文件 SHA-256 为 `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597`，温度为 0。以下端口、模型 ID 可换。脚本新建临时目录，不读你的邮箱和私人空间。最后一项可以离线单独运行。

```sh
python -m pip install .
python examples/quiet_field.py --model Qwen3-4B-Instruct-2507 --port 18877 --out results.json
python examples/quiet_journeys.py --model Qwen3-4B-Instruct-2507 --port 18877 --out journeys.json
python examples/quiet_paraphrase.py --model Qwen3-4B-Instruct-2507 --port 18877 --out wording.json
python examples/quiet_schedule.py --out schedule.json
```

时间来自历史时间戳和加速回放，最长一组从首次记录到最后一次检查跨 3,206 天。全部场景为合成数据，其中 12 组共用同一实验设计。测试过程中用这些场景定位过问题。结果只适用于当前脚本、模型和版本。没有真人多年跟踪、生产邮箱采集、手机蜂窝网络或实体设备锁屏验证。每个主题一次只展示一个优先候选。资料改写、语义含混、来源离线或缺少可识别的主题仍可能造成误判。正在导入的活跃记录总量上限为 5,000 条。

## English summary

The installed 3.4.0 package used a real local Qwen3-4B-Instruct-2507 Q4_K_M server for 36 checks across 20 profiles with synthetic histories. Twelve paired profiles share one design. Two separate missed bulletins per person after negative feedback yielded 0 highlights against 24 in the parallel stores. All twelve highlighted the next gap after a reversal. The follow-up tests also check that a newer dispute at the same organization cannot displace the owner's ongoing concern.

The other scenarios cover evidence withdrawn by a monitoring station, a missing quarterly statement, a superseded truck route, a clinic appointment before the accessible shuttle arrives and four pairs of differently worded requirements. A separate model-free replay checks how real calendar constraints and explicit preferences override learned check-off times.

These are accelerated engineering regressions. We used the cases during development. Treat the results as evidence for these workflows only. We did not measure long-term user satisfaction, unsolicited phone notifications or real-world interruption rates.

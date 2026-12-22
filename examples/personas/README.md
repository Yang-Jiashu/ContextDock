# 同一则通知，谁需要行动？ · Who needs to act?

先看 [48 万元年约的交互回放](../../docs/stream.zh-CN.md#同一个模型怎样判断要不要提醒)，再检验不同人的需求会不会改变判断。

For one decision across three dates, start with the [¥480,000 contract replay](../../docs/stream.md#how-a-single-review-works).

## 运行 · Run

在仓库根目录使用 [uv](https://docs.astral.sh/uv/)。先启动可信的本机 Qwen3 服务，替换为实际模型名和端口，输出目录必须尚不存在。模型服务和权重需另备。第一条命令会请求真实模型，第二条可在模型服务关闭后单独运行。

From the repository root, use a trusted local Qwen3 server supporting strict JSON Schema at `http://127.0.0.1:18767/v1/chat/completions`. Supply your server's exact model ID and port and a new output directory. Provide model weights and server separately. The first command runs live inference. The second replays the results offline with the same installation.

```sh
uv run --locked python examples/personas/evaluate.py --model Qwen3-4B-Instruct-2507 --port 18767 --out persona-run
uv run --locked python examples/personas/audit.py persona-run
```

默认单进程，`--workers` 可按服务并发容量设为 1–8。离线核验前保留相同版本的源码、环境、案例及整个输出目录。报告包含模型输入、输出及引用原文，只使用合成数据。

The default is one worker. Set `--workers` to 1–8 within server capacity. Keep the exact checkout, environment, cases and full output folder. Use synthetic data only. Reports contain input excerpts, model outputs and cited sources.

## 设计 · Design

默认使用 `second-life.jsonl` 和 `second-pro.jsonl`，覆盖日常生活与工作，共 100 组中文合成场景、200 个独立临时空间。每组两人共用同一段历史、相同通知和干扰项，只改变当事人近况。一人应行动，一人应静默。模型看不到角色标签、标准答案或评分。每人接入五个来源，初始 1,000–1,550 条记录跨 95–176 天。首次复核后立刻重复，再为需要行动的一方补入办结记录，同步后检查旧卡撤回及重复复核。

The default files above cover 100 synthetic Chinese pairs across work and daily life. Each pair shares history, notices and distractions. Only the current first-person statement changes. Each person gets a separate temporary space with five feeds and 1,000–1,550 initial records spanning 95–176 days. The model sees no persona label, expected answer or score. Each initial review is repeated. The action arm also receives a completion record followed by sync, review and another repeat.

## 验收条件 · Acceptance criteria

| 检查 · Check | 门槛 · Required |
| --- | ---: |
| 完整对照组 · Complete pairs | ≥ 100 |
| 应行动者的提示命中 · Hits among people needing action | ≥ 90% |
| 应静默者的误报 · False positives among unaffected people | ≤ 5% |
| 同组两人均判断正确 · Both decisions correct in a pair | ≥ 90% |
| 请求或评测错误 · Inference or grading errors | 0 |
| 重复或办结后残留 · Duplicates or stale cards | 0 |
| 来源无法核对 · Untraceable results | 0 |

每人首次复核都要有请求记录，模型输入里须有本人近况和最后一条通知。命中要求建议引用含目标动作的通知原文，评分会排除部分明确否定表达。静默要求没有卡片。卡片还要能对上本主题的来源编号、本人原文与通知。请人工检查建议是否恰当，字面匹配会漏掉复杂语义。这些合成场景无法证明真实用户长期体验或真机推送效果。

Each initial review needs a recorded model request with the current statement and latest update present across the inputs. A hit requires a cited notice containing the expected action in the suggestion. Scoring filters some explicit negations. Silence means no card. Trace checks bind source IDs, topic, user statement and quoted notice. Inspect advice manually because literal checks can miss complex meanings. These cases do not measure long-term user outcomes or physical phone delivery.

## 复查 · Audit

`manifest.json` 记录环境与摘要，`pair-NNN.json` 保存每组请求和结果，`metrics.json` 在运行中会不断更新。等待评测结束再核验。审计脚本校验案例、脚本与模块摘要，逐组重建临时空间，回放记录的回复，重新计算引用、撤回、去重和总分。退出码 `0` 表示达标，`1` 表示证据一致但未达标，`2` 表示证据不全或不一致。离线核验只能检查内部一致性，无法证明回复来自指定模型，也无法排除整套记录被一起改写。

Wait for evaluation to finish. The metrics file updates during the run. The auditor checks manifest hashes, coverage and both arms in every pair, rebuilds temporary spaces, replays recorded replies and recomputes citations, retirement, deduplication and scores. Audit exits `0` for a pass, `1` for a consistent run below threshold and `2` for missing or inconsistent evidence. Offline replay cannot establish model provenance or detect coordinated rewriting of all dependent records.

## 3.1 发布复核 · Release check

以 `second-life` 和 `second-pro` 为旧题，用两份独立编写的 `holdout` 文件评估新场景。新题在首次模型测试前封存，38 组目标动作出现在第一条通知，62 组出现在第二条。首轮未达标后，保留这批作为复测集，并在下一次测试前独立编写和封存两份新的 `confirm` 文件。第二批的动作分别位于第 1 条和第 2 条通知的有 48 和 52 组。目标通知较长、等长、较短的分别为 51、1、48 组。工作类的通知绝对长度仍可能提供线索，引用得分无法单独衡量语义理解。现在题目已公开，后续使用按回归测试计。下面的端口分别指向两个独立、可信、只处理合成数据的测试服务。复现发布设置时，在服务端启用思考、预算 2,048、最大输出 3,072、温度 0，并保留严格结构化输出。模型版本和服务端配置会影响结果。

The holdout contains 100 new pairs, shared across models. After the first run missed the thresholds, the team retained these pairs for regression testing and wrote a second independent set of 100 pairs in the `confirm` files. All six files are pinned in `audit.py`. Use the source checkout and two trusted, separately configured benchmark endpoints. The recorded tests used thinking enabled, a 2,048-token thinking budget, a 3,072-token output cap, temperature 0 and strict structured output. The public fixtures are now regression data.

```sh
uv run --locked python examples/personas/evaluate.py --model qwen3.8-flash --port 18767 --out regression
uv run --locked python examples/personas/evaluate.py --model qwen3.8-flash --port 18767 --cases examples/personas/holdout-life.jsonl examples/personas/holdout-work.jsonl --out retest3
uv run --locked python examples/personas/evaluate.py --model qwen4-35b-a3b --port 18768 --cases examples/personas/holdout-life.jsonl examples/personas/holdout-work.jsonl --out retest4
uv run --locked python examples/personas/evaluate.py --model qwen3.8-flash --port 18767 --cases examples/personas/confirm-life.jsonl examples/personas/confirm-work.jsonl --out new3
uv run --locked python examples/personas/evaluate.py --model qwen4-35b-a3b --port 18768 --cases examples/personas/confirm-life.jsonl examples/personas/confirm-work.jsonl --out new4
uv run --locked python examples/personas/release_check.py --regression regression --retest3 retest3 --retest4 retest4 --qwen3 new3 --qwen4 new4
```

发布检查沿用上表并加严两项。旧题保留同推理设置下原程序的全部 100 次正例命中。两种模型各自的新题命中率须达到 96%。每组单独检查正反两人和引用，五份结果分别过线，不能取平均抵消。详见[误报复盘](../../docs/decision-validation.zh-CN.md)。

The release gate requires all 100 hits from the same-settings control on the original fixtures and at least 96% hits per model on the new pairs. All five cohorts must pass independently. Run the final command on each set of recorded results together, with the original package installed. Inference is unnecessary for that command.

**首批新题勘误**　`holdout-life` 编号 013（从 0 开始）的说明误把 140 + 85 写为 205，实际为 225，超出 180 分钟共 45 分钟。回执称只转走 25 分钟，又给出最新管理方登记为 180 分钟。按最新登记应静默，但该组存在歧义。保留封存材料和原评分，另外检查两条数值一致的回执，均不计入 100 组。

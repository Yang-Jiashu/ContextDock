# 用 DeepSeek Harness 接手任务

[English](deepseek-harness.md) · [执行器指南](agent-runtime.zh-CN.md) · [手机远程访问](remote.zh-CN.md)

想用官方 CLI 执行交接，选 **DeepSeek Harness**（`dsh`）。只想直接调用模型，选 **DeepSeek API**（`deepseek`），无需安装 CLI。两种方式都能用自己的 DeepSeek API 密钥。模型服务商可能按量计费。

## 启动官方 CLI

在运行项目的电脑上安装[官方运行时](https://github.com/deepseek-ai/deepseek-harness)，安装位置应在项目目录外。实测的 npm 版本要求 Node.js 24.x 中的 24.22.3 及以上版本，或 26.13.1 及以上版本。

```sh
npm install -g @deepseek-ai/dsh@0.3.0-rc.2
dsh --version
```

在 ContextDock 桌面端选择 **DeepSeek Harness**，在这台电脑上设置 API 密钥。用终端时，通过密钥管理器给启动进程提供 `DEEPSEEK_API_KEY`。默认服务地址为 `https://api.deepseek.com`，默认模型为 [`deepseek-flash`](https://api-docs.deepseek.com/zh-cn/quick_start/pricing)。执行器不会读取 DSH 网页端保存的登录信息和扩展。

在项目目录里创建一条带任务的交接，再用 `--project .` 打开同一个共享项目。省略这个参数会打开单独的个人空间。

```sh
contextdock --agent developer handoff "支付失败最多重试两次。" --task "列出三个边界测试" --to reviewer
contextdock --project . personal --worker dsh=reviewer
```

想用已配对的手机派发，先[配置私有 HTTPS](remote.zh-CN.md)，再用 `contextdock remote --edit --worker dsh=reviewer` 启动服务。确认接收者、模型、服务地址和交接内容后再派发。已有服务运行时，在同一项目另开终端运行 `contextdock worker dsh --name reviewer` 即可。

## 自选模型和网关

选择可信的 **流式 Chat Completions** 服务，需要支持 Bearer 密钥、`max_tokens`、分段文本消息及 SSE 流式响应。通过密钥管理器设置 `WORK_API_KEY`，把下面的地址和模型名替换成实际值。

```sh
contextdock provider set work --protocol chat --base-url https://gateway.example/v1 --model my-model --key-env WORK_API_KEY
contextdock worker dsh --profile work --name reviewer
```

也可以用 `contextdock --project . personal --worker dsh:work=reviewer` 一起启动。DSH 会在基础地址后追加 `/chat/completions`。仅本机回环地址允许明文 HTTP。使用 DSH 时本机服务也要提供密钥。无需密钥的本地模型可选直连 API 或 Ollama。修改配置后请重启执行器，并重新核对派发预览。

## 数据和权限边界

- 每次调用都会创建临时 `DSH_HOME` 和独立配置，启动[官方无界面执行器](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/bundle/headless)。配置只启用必要的 Agent 循环、空工具注册表和 [DSH 的 Chat Completions 适配器](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/llm/llm-pi-ai)等组件。命令行工具、文件工具、MCP 客户端、用户钩子、遥测和会话上传均未启用。CLI 进程本身拥有当前电脑用户的权限，请使用可信的安装包和网关。
- 任务通过标准输入送至 CLI，密钥只通过子进程环境传入。仅采纳已完成会话的最终文本。推理过程和中间输出不会写入项目日志。执行器正常结束时会清理临时会话文件。
- 如果派发失败，请先检查 `dsh --version`、启动进程的密钥、模型 ID 以及网关是否支持流式响应。`provider check` 仅检查模型列表。出现工具调用或缺少完整的结束事件时，执行器会拒绝结果。

开发者可把 `CONTEXTDOCK_TEST_DSH` 设为可信的 `dsh` 绝对路径，运行 `pytest -q tests/test_deepseek_harness.py`。可选集成测试会用虚构密钥和模拟交接，连接本机回环测试服务。

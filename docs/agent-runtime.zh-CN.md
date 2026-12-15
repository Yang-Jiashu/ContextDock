# 让 Agent 接到完整交接

[English](agent-runtime.md) · [手机远程派发](remote.zh-CN.md) · [选择执行器与自定义 API](providers.zh-CN.md)

开发 Agent 已经确认「支付失败最多重试两次」。复核 Agent 要看到这句决定，需要把正文和后续任务一起创建。在电脑上进入同一个项目，运行以下示例。

```sh
contextdock --agent developer handoff "支付失败最多重试两次。" --task "提出边界测试" --to reviewer
```

在已配置[私有 HTTPS](remote.zh-CN.md) 的电脑上启动 `contextdock remote --edit --worker codex=reviewer`。在手机上找到这条任务，点「派发」。检查接收者、标题、声明的文件路径和原始交接，再确认发送。改派只改变接收者。给已有任务另写一条普通笔记也不会自动附上去。

- 通过 CLI、MCP、Context 或手机创建的关联交接都能进入派发预览。Codex、Claude Code、DeepSeek Harness、直连 API、Ollama 和外部适配器共用这条路径。交接正文和文件名都按不可信资料处理。内置执行器只接收文字，项目源码、无关日志和未选中的个人记忆不会自动传出。
- 请同时升级远程服务和执行器，重启后刷新浏览器。旧页面未确认过 Agent 创建的交接正文，服务器会拒绝这种派发。自建远程客户端应在确认后把 `/api/preview` 返回的 `handoff_digest` 和 `model_id` 原样带到 `/api/dispatch`，只有返回了相应字段才携带。切换设备、接收者或网关时重新预览。

## 让 Codex 使用指定网关

默认的 Codex 执行器继续使用隔离设置。如果你的服务支持 **OpenAI Responses API 的流式响应和 Bearer 密钥认证**，可在启动执行器的电脑上单独配置。只支持 Chat Completions 或必须执行自定义脚本的服务不适用。

| 环境变量 | 用途 |
| --- | --- |
| `CONTEXTDOCK_CODEX_BASE_URL` | 填写 API 根地址，例如 `https://gateway.example/v1`。Codex 会追加 `/responses`。禁止把密钥放在地址里。不支持查询参数和片段。仅本机回环可用 HTTP |
| `CONTEXTDOCK_CODEX_MODEL` | 网关提供的模型名 |
| `CONTEXTDOCK_CODEX_API_KEY` | 仅供此网关使用的密钥。通过密码管理器或独立终端的隐藏输入注入，避免写入仓库、命令参数和终端历史 |

下面的 Bash 示例请在单独的终端中执行。先替换网关和模型。保持手机服务运行，使用独立执行器时请给它尚未占用的名称。

```bash
(
  export CONTEXTDOCK_CODEX_BASE_URL=https://gateway.example/v1
  export CONTEXTDOCK_CODEX_MODEL=my-model
  read -rs -p "Gateway key: " CONTEXTDOCK_CODEX_API_KEY
  echo
  export CONTEXTDOCK_CODEX_API_KEY
  contextdock worker codex --name reviewer
)
```

三个变量必须同时设置。使用 `remote --worker` 或 `personal --worker` 时，也可在启动命令的环境中设置这三个变量，适用于该进程中未单独指定配置或本次连接的 Codex 执行器。每次调用用临时 `CODEX_HOME` 写入最小配置，仅引用密钥变量名。Codex 仍使用只读沙箱，关闭 Shell、MCP、插件和 hooks。手机不能修改网关。

确认前核对网关主机和模型名称，网关会收到你确认的内容并可能收费。密钥保存在执行器进程环境中，应只在可信电脑使用。修改或移除变量后重启执行器，再次预览。不使用网关时移除全部三个变量。

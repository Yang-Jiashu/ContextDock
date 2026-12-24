# Follow GitHub Actions failures

[简体中文](#跟进-github-actions-失败) · [Connect personal sources](stream-sources.md) · [Gmail setup](google.md)

A failed workflow and several notifications can describe one problem. ContextDock groups evidence for the same repository and run. A successful rerun can settle it. A green check on a new commit leaves the earlier run unchanged.

## Connect a repository

Use a private directory on the trusted desktop, outside the project, personal workspace and shared folders. Replace `owner/repo` with a repository you can read. Use a separate output file for each repository and keep issue exports separate.

```sh
contextdock collect github-actions --repo owner/repo --limit 10 --out runs.jsonl
contextdock stream connect github runs.jsonl
```

Check the preview and its count privately. If the selection is correct, replace `PREVIEW_DIGEST` with its digest. Approval covers future changes to that file.

```sh
contextdock stream connect github runs.jsonl --confirm PREVIEW_DIGEST
contextdock stream sync
contextdock stream sources
```

- Public repositories work anonymously. Private repositories need a fine-grained token scoped to the chosen repository with **Actions read** permission. Supply it through a password manager or another private environment mechanism. Add `--token-env CD_GH_READ` to the collector with the variable name only. The command ignores ambient GitHub credentials. The optional `--public-proxy` uses `HTTPS_PROXY` for anonymous reads only.
- The collector runs once by default. To refresh, repeat the first command with `--interval 600` in a separate terminal. Keep the personal service running to pick up changes or run `contextdock stream sync` manually.
- The collector uses HTTPS GET requests to `api.github.com`. It can read a listing and up to one more response per run. It never follows links from mail or an API response, changes a repository, acknowledges an alert or reruns a workflow.
- The export and connected cache are local plaintext. Repository names, workflow and job names, branches and commit IDs can be sensitive. Review [mobile access and cache removal](stream-sources.md) before sharing.

## What the evidence shows

The collector reads one page of recent workflow runs, 25 by default and 1–100 with `--limit`. Each row identifies the repository, run and attempt. It uses the status update time, falling back to the start or creation time if needed. The projection can include the branch, commit and a single unambiguous PR number. It omits commit messages, actors, logs and step details. For each failed run it samples the first 100 jobs of that attempt and keeps failing job IDs and names that fit in the 1,800-character record. For a retry still in progress or ending without a definitive result, it also reads the preceding attempt. The number of rows can therefore exceed the run limit.

| Observation | Interpretation |
| --- | --- |
| A run failed, timed out or requires action | Review the run and its failed jobs on GitHub. |
| A retry follows the failure | The incident waits up to ten minutes from the observed retry status. Without confirmation it returns for review. |
| A successful attempt on the same run | The failure is resolved. A later failure can reopen it. |
| A cancellation alone | No failure is inferred. A cancelled retry does not establish recovery. |

When a recognized run notification includes an exact GitHub Actions URL, its repository and run ID can link it to native data. GitHub run evidence takes precedence over mail. The [Gmail context collector](google.md) retains a canonical run or attempt reference without URL queries or fragments. When a URL is absent, a complete subject containing the repository, workflow, branch or PR description and commit hash can group messages **within that mail source only**. This weaker match can miss edited subjects or group two executions with the same subject. Verify the run before acting.

A successful refresh replaces the selection. Older runs can leave the window without recovery, and a valid empty result clears it. A rate limit, invalid response, timeout or oversized response leaves the last complete export in place. Each response and the exported snapshot have a 2 MiB limit. Check the collector terminal for errors before relying on old evidence. Reduce `--limit` or increase the polling interval if necessary.

To stop, press Ctrl+C in the collector, use `contextdock stream disconnect ID` with the ID from `stream sources`, then delete the private export and revoke any unneeded token separately.

## 跟进 GitHub Actions 失败

在可信电脑的专用目录中运行上面的第一组命令，把 `owner/repo` 换成要读取的仓库。每个仓库使用单独的文件，和议题导出分开存放。核对预览后，把第二组命令中的 `PREVIEW_DIGEST` 换成实际摘要。确认后，个人空间会持续读取该文件的更新。快照和本地缓存均为明文，详见[来源与手机可见范围](stream-sources.zh-CN.md)。

公开仓库可以匿名读取。私有仓库建议使用仅覆盖该仓库、具有 Actions 读取权限的细粒度令牌。通过安全方式设置环境变量后，在采集命令后加 `--token-env CD_GH_READ`，只传变量名。采集器默认读取最近 25 次运行，可用 `--limit` 选择 1 到 100 次。加 `--interval 600` 可每十分钟采集一次。采集器只向 GitHub API 发出读取请求，不会重跑工作流或修改仓库。

每条记录区分仓库、运行编号和尝试次数。失败时读取本次尝试的前 100 个作业，在 1,800 字符内保留失败作业的编号和名称。重试中或结果未定时，还会读取前一次尝试。失败后如有重试，先等待十分钟。仍无成功证据时，恢复待核对状态。单独的取消记录不会触发失败提示。只有同一次运行的成功结果能说明已恢复。

邮件中明确的运行链接可把通知与同一次运行合并，判断以原生运行记录为先。缺少链接时，仅在同一邮件来源内按完整的仓库、工作流、分支或 PR 描述和提交哈希归组。这种匹配可能遗漏改过标题的通知，也可能合并标题相同的不同执行，处理前应回到 GitHub 核实。

每次成功采集都会替换快照。旧运行滑出窗口不代表恢复。限流、超时或响应异常时会保留上次完整快照，请查看采集终端核对时效。停用时按 Ctrl+C，再用 `contextdock stream disconnect ID` 断开来源，另行删除导出文件并撤销不再使用的令牌。

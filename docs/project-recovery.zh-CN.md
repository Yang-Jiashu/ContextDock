# 恢复升级到 2.1 之前已移动的项目

[English](project-recovery.md)

如果你还在用 2.0.0 时就移动或改名了项目，请在**原电脑、原数据目录**下恢复。2.0.0 用旧项目的绝对路径计算数据库文件名，仅凭新目录无法确定对应的数据库。

- **还没移动**，先升级到 2.1，在原位置执行 `contextdock --project OLD info`，确认没有标记写入警告。移动时一并保留隐藏标记。
- **已登记项目的副本**，保留复制过来的标记，执行 `project link --from OLD` 共享原记录，或用 `project separate` 创建独立项目。
- **换电脑**，必要时先在原电脑按下方步骤恢复，再用 `project backup` 和 `project restore` 迁移加密备份。项目标记本身不含记录。

## 在本机重新关联

1. 关闭两处目录的 ContextDock 服务、Agent、MCP 客户端和后台任务，包括关联的 Git 工作树。把数据目录离线备份到安全位置。默认目录是 `~/.contextdock`。如果改过，每条命令都要在 `project` 前加相同的 `--home PATH`。
2. 把下面路径换成实际的新旧绝对路径，先预览。Git 工作树的 `--from` 应填写旧主仓库根目录。Windows 要带原盘符。旧目录必须已经移走。

   ```sh
   contextdock --project "/work/shop" project recover --from "/work/shop-old"
   ```

3. 核对数据库路径、笔记数、任务数、记忆数和历史版本数。预览不显示正文，也不创建标记、登记表或项目数据库。若 `replaced_empty_binding` 为真，表示新目录已关联一个空数据库。确认后会更新关联，保留空数据库文件。
4. 用刚才输出的完整摘要值替换 `DIGEST`，确认后核对内容。

   ```sh
   contextdock --project "/work/shop" project recover --from "/work/shop-old" --confirm DIGEST
   contextdock --project "/work/shop" info
   contextdock --project "/work/shop" memory list
   ```

5. 修改客户端配置中的绝对路径，再启动各个 Agent。项目沿用原数据库，任务和记忆历史都保留。所有客户端都应升级到 2.1 或更新版本。

如果原数据有变，请重新预览。若新目录已经写入内容，**两份数据库都要保留**。另选未使用的本机项目目录恢复旧记录，分别备份两个项目，再用经核对的导出和导入合并所需内容。项目级备份保留任务历史，已领取的任务在新电脑恢复为待领取。旧库已被其他项目占用、个人空间、未知数据库结构或后台任务仍在运行时，恢复会被拒绝。请勿删除登记表、标记或 SQLite 辅助文件来绕过检查。

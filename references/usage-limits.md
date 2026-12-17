# 额度耗尽：检测、切换 provider 与恢复

目标：绝不把任务派给没有额度的实例；在保留进度的前提下把任务转到其他实例继续；额度恢复后再重新启用。

## 状态文件

这些文件放在仓库之外，保持 git 干净：

- **Provider 账本，本机所有运行共享**（额度属于账号，不属于项目）：`~/.local/state/t3-smart-router/providers.json`

  只通过 `scripts/ledger.py` 读写。脚本负责日期计算、加锁和原子替换，避免并发写入损坏文件：

  | 命令 | 使用时机 |
  |---|---|
  | `ledger.py status [instance ...]` | 开始时，以及每一批任务之前。 |
  | `ledger.py limit <instance> [--resets-at <ISO>] [--window 5h\|weekly\|daily] [--source "<thread>: <quote>"]` | 子任务额度耗尽。 |
  | `ledger.py probe <instance>` | `status` 显示 `ready_to_probe`，准备给它一个低风险小任务时。 |
  | `ledger.py ok <instance>` | 该任务完成且没有额度提示。 |
  | `ledger.py broken <instance> --source "<what failed>"` | 认证、网络或二进制失败，不是额度问题。 |
  | `ledger.py forget <instance>` | 用户说账号已恢复，或实例已不存在。 |

  任何命令加 `--json` 可得到机器可读输出。账本里每个实例记录：`status`、`window`、`limitedAt`、`resetsAt`、`probeAfter`、`failures`、`source`。

- **运行状态：** `~/.local/state/t3-smart-router/runs/<repo>-<YYYYMMDD-HHMM>.md`。记录范围、计划、任务表（taskId、childThreadId、实例、模型、effort、worktree、分支、状态）、决策和下一步。每次变化后更新。它是在额度耗尽时让另一个模型接手的依据。

写入前重新读一遍文件。写临时文件后重命名，避免覆盖其他运行。不要把 token 或 `secrets/` 里的任何内容写进去。

## 检测子任务额度耗尽

因为不做轮询，只在这些时机检查：T3 唤醒你报告子任务失败或没有结果就停止时；子任务静默时间远超任务预期时。

1. 用 `t3_thread_read` 和 `view: "activity"` 读取一次子任务动态，只取最近的条目。
2. **优先相信结构化信号。** T3 内部会把 provider 失败分类为 `usage_limit`、`provider_error`、`transport_error`、`permission_error`、`validation_error`，并保存重置时间 `usageLimitResetAt`。线程、最近一次运行或任务结果里出现任一信号，直接采用。
3. **否则读取文本。** 不区分大小写查找类似提示：`usage limit`、`rate limit`、`limit reached`、`hit your limit`、`out of usage`、`quota`、`exceeded`、`429`、`insufficient credits`、`resets at`、`try again at`。T3 界面里这个状态叫 **Limited**。
4. 提取窗口（5 小时、每周或每日）和重置时间（如果文本里有）。
5. 如果错误是认证、网络或二进制问题而不是额度，运行 `ledger.py broken <instance>` 并告知用户；这不属于额度耗尽。

另外两个信号：

- **静默回退：** `delegate_task` 返回实际使用的 `providerInstanceId`、`model` 和 `executedModel`。如果它们和你请求的不一致，说明 T3 做了重路由，通常是原实例额度不足。记录实际实例，并对被请求的实例执行 `ledger.py limit`（不填重置时间）。
- **共享账号：** 如果你的账号下的子任务已耗尽，你很快也会遇到。转到“如果耗尽的是你自己”。

## 切换 provider 且不丢进度

1. **记录：** `ledger.py limit <instance>`。提示里有重置时间就传 `--resets-at`，提到窗口就传 `--window`。没有重置时间时脚本自行计算等待：1 小时、2 小时、4 小时、24 小时；每周窗口从 24 小时开始翻倍。
2. **停止已耗尽的任务。** 如果 T3 开启了“额度恢复后自动继续”，受限线程在额度重置后会自己继续并重复已完成工作。调用 `task_cancel` 并写明原因，它也会停止该任务后续运行。例外：没有其他实例能接这个任务时，让它自动恢复，并告诉用户何时会继续。
3. **抢救进度。** 从 `t3_thread_read` 取 `thread.worktreePath` 和 `thread.branch`，运行 `git -C <worktreePath> status`、`diff --stat`、`log` 查看已完成内容。
4. **选择替代实例：** 使用相同角色，按同一份[路由规则](model-routing.md)，排除 `limited` 实例。先试同 driver 的另一个账号（行为一致），再试满足 `canRunCrossProviderChildTask` 的其他 driver。API 实例仍需用户授权。
5. **继续任务。** 按以下顺序尝试：
   1. **把同一线程迁到新账号。** 保留 worktree、分支和对话。
      - 用子线程的 `threadId` 调用 `t3_thread_configure`，传入替代实例的 `modelSelection: { instanceId, model, options }`。
      - 然后向该线程调用 `t3_thread_send` 发送 handoff 消息。
      - 向已停止的子线程发送消息会启动一个新任务并返回新的 `taskId`，需要记录；旧任务保持已取消状态。
      - T3 只把先前对话的一部分（有预算限制）传给新 provider，因此 handoff 消息必须自包含。
   2. **迁移被拒绝时，在同一 worktree 启动新线程。** 调用 `t3_thread_launch`，传 `workspaceStrategy: { type: "existing_worktree", worktreePath }`、替代实例的 `modelSelection`、可用的 `delegatedFrom`，以及作为 `message` 的 handoff。它是顶层线程而不是任务：没有 `taskId`，用 `t3_thread_wait` 等待，用 `t3_thread_interrupt` 停止。
   3. **没有进度需要保留时，新建任务。** 用新 `target` 和新 `clientRequestId` 再次调用 `delegate_task`。

   handoff 消息包含原始 brief、已完成内容（commit 和文件）、剩余任务，以及指令：“继续在当前 worktree 工作，不要重复已完成的工作。问题先升级给编排者。”

6. **更新运行文件**并向用户报告一行，例如：“Codex · Personal 额度耗尽（5 小时窗口，18:40 恢复），已把 T3 迁到 Claude · Personal，沿用同一 worktree。”

## 如果耗尽的是你自己

每完成一步都保存运行状态。跨切换传递的是运行文件，而不是对话。

如果看到自己额度即将耗尽的迹象（例如自己账号下的子任务已经耗尽，或出现额度警告）：

1. 在运行文件里写好交接：已完成、正在运行和下一步。
2. **切换自己的线程。** 不带 `threadId` 调用 `t3_thread_configure`，传入可用实例的 `modelSelection`，下一回合就在新实例运行。只有部分对话会带过去，所以新回合开始时先读运行文件。
3. **如果切换被拒绝，** 用 `t3_thread_launch` 在可用实例上启动继任编排者，传 `workspaceStrategy: { type: "root" }` 和消息：“读取 `<run file path>` 并使用 t3-smart-router 技能继续这次运行。”把新线程的链接给用户，并停止从当前线程继续委派。

**如果你是被恢复的线程**（自动恢复、切换模型或用户改了线程模型）：先读运行文件，运行 `ledger.py status`，并对每个未完成任务调用一次 `task_status`。

## 恢复后重新使用实例

在规划下一批任务时做这些，不要设定时器：

1. 运行 `ledger.py status`。等待时间已过的实例显示为 `ready_to_probe`。
2. 运行 `ledger.py probe <instance>`，并在使用前调用一次 `orchestrator_capabilities`，因为 `constraints` 可能已经变化。
3. `probing` 实例只接下一个低风险小任务作为测试：
   - 完成且没有额度提示时，运行 `ledger.py ok <instance>`。
   - 再次耗尽时，运行 `ledger.py limit <instance>`，等待时间翻倍。
4. 不要因为时间到了就直接 `ok`；必须用小任务探测确认。

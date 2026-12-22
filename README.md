[![DDDD「懂得都懂」智能路由](assets/dddd.svg)](https://2aran.com/tools/dddd)

# DDDD「懂得都懂」智能路由

在 T3 Code 里用一句话交代任务。主线程按任务难度和可用模型分工，最后汇总改动、测试结果和待确认的问题。

[产品与上手指南](https://2aran.com/tools/dddd) · [路由规则](references/model-routing.md) · [额度处理](references/usage-limits.md) · [MIT](LICENSE)

## 开始使用

在终端运行，选择 T3 主线程使用的 Claude Code、Codex 或 OpenCode。已安装旧版的用户也可以用同一命令更新。

```bash
npx skills add TUARAN/t3-smart-router
```

新开一个加载了技能的 T3 Code 主线程，把下面这句话作为普通文本发送。

> @DDDD 给登录模块补上多账号切换测试，再请另一个模型审查边界情况。

已经讲清任务时，单独发 `@DDDD` 即可。没有待办时，主线程会询问任务。小任务直接处理。保留旧口令“帮我智能路由，任务是：……”。

`@DDDD` 是技能识别的消息前缀，无需在 @ 菜单选人或文件。若未识别，请核对当前主线程的技能列表里是否有 `t3-smart-router`，并确认 T3 的编排工具可用。

基于 [wincrack07/t3-orchestrator](https://github.com/wincrack07/t3-orchestrator)（MIT）开发。[阅读中文化设计记录](https://2aran.com/articles/research/topics/t3-smart-router-localization)。

## ✦ 它做什么

|   |   |
|---|---|
| **自动发现环境** | 通过 T3 的 `orchestrator_capabilities` 读取 provider、模型和 effort 选项，不假设固定列表；跳过禁用或未登录的实例。 |
| **区分实例用途** | 订阅优先于按 token 计费的 API（API 需用户明确同意）；displayName 带账号时优先匹配仓库所有者。 |
| **按任务角色路由** | 硬设计、难调试交给最强模型和高 effort；明确的功能实现交给强编码模型和中等 effort；research、test 交给快模型和较低 effort；review 换一个模型系列。 |
| **适配各 provider 参数** | Claude 用 `effort`，Codex 用 `reasoningEffort`，Gemini 用 `thought_level`；按模型实际列出的 id 和 values 传入，避免子任务继承 lead 的 effort。 |
| **不轮询等待** | 子任务完成、提问或失败时由 T3 唤醒 lead，不在中间循环查状态消耗额度。 |
| **学习陌生模型** | 脚本读取本机已有的 provider 模型描述并自动分级；只有完全没有说明的代号才查官方文档一次。 |
| **应对额度耗尽** | 检测到账号额度耗尽后停止卡住的任务，避免自动恢复造成重复工作，并把**同一线程**迁到下一个可用账号/实例：保留 worktree、分支和对话。 |
| **额度恢复后再用** | 到达重置时间后先用一个低风险小任务探测，确认可用后才恢复派活。 |
| **守住边界** | 未经用户授权不合并、不部署、不删除、不改权限、不启用付费 API；子任务继承同样的限制。 |

## ✦ 一次运行的流程

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#fdfcfa','primaryTextColor':'#2b1b0f','primaryBorderColor':'#2b1b0f','lineColor':'#6f6259','edgeLabelBackground':'#fdfcfa','fontFamily':'PingFang SC, ui-sans-serif, system-ui, sans-serif','fontSize':'16px'}}}%%
flowchart TB
  subgraph prep [" "]
    direction LR
    A([1 · 发现能力<br/>provider · 模型 · 额度]) --> B([2 · 审阅仓库<br/>git · 分支 · 规则]) --> C([3 · 规划<br/>任务 · 文件 · 验收]) --> D{{4 · 委派<br/>角色 → 模型 + effort}}
  end
  subgraph run [" "]
    direction LR
    E([5 · 监控<br/>回复子任务]) -. 额度耗尽 .-> F([故障切换<br/>同一 worktree，新账号]) -.-> G([6 · 集成<br/>review · 测试 · e2e]) --> H([7 · 交付<br/>PR + 已验证内容])
    E --> G
  end
  prep --> run

  classDef base fill:#fdfcfa,stroke:#2b1b0f,stroke-width:2px,color:#2b1b0f;
  classDef lead fill:#f1b82d,stroke:#2b1b0f,stroke-width:2px,color:#2b1b0f;
  classDef sky fill:#dce7f5,stroke:#2b1b0f,stroke-width:2px,color:#2b1b0f;
  class A,B,C,E,G,H base;
  class D lead;
  class F sky;
  style prep fill:none,stroke:none;
  style run fill:none,stroke:none;
```

## ✦ 路由速览

| 角色 | 典型任务 | 模型等级 | 起始 effort |
|---|---|---|---|
| `design` | 架构、数据迁移、安全、多依赖决策 | 当前可用的最强模型 | high；关键任务可到 xhigh |
| `implementation`（困难） | 深度调试、并发、跨模块改动 | 最强模型或强编码模型 | high |
| `implementation`（明确） | 需求清晰、文件范围有限的功能 | 中高等级强编码模型 | medium |
| `review` | PR 或 diff 审查 | 与作者**不同模型系列**的强模型 | high |
| `research` | 读代码/文档、梳理、搜索 | 大上下文的快模型 | low → medium |
| `test` | 写/跑测试、机械修复 | 快模型或中等级模型 | low → medium |
| `general` | 文档、重命名、琐碎改动 | 最快或最便宜的模型 | low |

只有尝试失败后才升级：**先升 effort，再升模型等级**。完整规则见 [`references/model-routing.md`](references/model-routing.md)。

## ✦ 账号额度耗尽时

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#fdfcfa','primaryTextColor':'#2b1b0f','primaryBorderColor':'#2b1b0f','lineColor':'#6f6259','edgeLabelBackground':'#fdfcfa','fontFamily':'PingFang SC, ui-sans-serif, system-ui, sans-serif','fontSize':'16px'}}}%%
flowchart LR
  AV([available]) -- 额度耗尽 --> LI([limited])
  LI -- 重置时间到 --> PR([probing])
  PR -- 小任务成功 --> AV
  PR -- 再次耗尽 · 等待 ×2 --> LI
  AV -. 认证或二进制错误 .-> BR([broken])

  classDef ok fill:#dce7f5,stroke:#2b1b0f,stroke-width:2px,color:#2b1b0f;
  classDef stop fill:#2b1b0f,stroke:#2b1b0f,stroke-width:2px,color:#fdfcfa;
  classDef probe fill:#f1b82d,stroke:#2b1b0f,stroke-width:2px,color:#2b1b0f;
  classDef off fill:#e7e0d6,stroke:#6f6259,stroke-width:2px,color:#4b3b2f,stroke-dasharray:5 4;
  class AV ok;
  class LI stop;
  class PR probe;
  class BR off;
```

1. **记录**账号、窗口和重置时间到本机账本 `~/.local/state/t3-smart-router/providers.json`，日期计算由 `ledger.py` 完成。
2. **停止**已达上限的线程，避免 T3 的自动恢复在额度重置后重复执行工作。
3. **抢救进度**：从子任务 worktree 读取 `git status`、`diff`、`log`。
4. **继续**：优先把同一线程迁到下一个可用账号（`t3_thread_configure` 后发送 handoff 消息，说明已完成和剩余任务）；T3 拒绝迁移时在同一 worktree 启动新线程。
5. **告诉用户**一行：*“Codex · Personal 额度耗尽（5 小时窗口，18:40 恢复），已把 T3 迁到 Claude · Personal，沿用同一 worktree。”*

编排者每完成一步都会把状态写进运行文件。自己的账号额度不足时，它会尝试把自身线程切到其他可用账号，并从运行文件继续。细节见 [`references/usage-limits.md`](references/usage-limits.md)。

## ✦ 安装

| 方式 | 步骤 |
|---|---|
| **skills CLI** | `npx skills add TUARAN/t3-smart-router` |
| **手动复制** | 把本目录复制到 `~/.claude/skills/t3-smart-router`、`~/.codex/skills/t3-smart-router`，或 OpenCode 的 skills 目录（本机为 `~/.agents/skills/t3-smart-router`） |

技能 ID 和安装目录沿用 `t3-smart-router`，升级后继续使用原有额度账本。

<details>
<summary><b>运行要求</b></summary>

- T3 Code 提供编排 MCP 工具：`orchestrator_capabilities`、`delegate_task`、`task_status`、`task_cancel`、`t3_thread_read`、`t3_thread_wait`、`t3_thread_send`、`t3_thread_configure`、`t3_thread_launch`。缺失时回退到 `t3 thread` CLI。
- **Settings → Providers** 中至少配置一个可用 provider 实例；有多个账号或 provider 时，额度切换才能真正发挥作用。
- Python 3.9 或更新版本（两个辅助脚本只用标准库）。
- 主线程需运行在 Claude Code、Codex 或 OpenCode harness 中，技能才能被加载；WorkBuddy 主线程不会读取此技能。

</details>

<details>
<summary><b>说明与限制</b></summary>

- 原版基于 T3 Code v0.1.12（2026 年 11 月）编写并验证跨 provider 委派、任务取消和子线程迁移；本分支在本机 T3 Code v0.1.13 上完成安装与脚本自测。T3 迭代较快，实际调用以 T3 提供的工具说明为准。
- 真实账号额度耗尽的端到端检测尚未在满额用尽账号上验证：T3 内部维护 limited 状态与重置时间，但工具未必把它暴露给 Agent，因此技能会退回到读取线程动态文本。新 provider 的错误措辞可能需要在 `references/usage-limits.md` 里补充匹配模式。
- 线程跨 provider 迁移时，T3 只交接一部分对话上下文（budgeted handoff），所以 handoff 消息必须自包含，运行文件才是完整事实来源。
- 状态默认保存在 `~/.local/state/t3-smart-router/`，不包含任何凭据。`profiles.py` 只读取 T3 模型 manifest、各 Codex home 的 `models_cache.json` 和 T3 设置里 Codex 实例的 `homePath`，不读其他字段。
- 本地化改动：中文版技能说明、中文路由规则与额度规则、支持 `@DDDD` 和原有中文口令，脚本输出与帮助改为中文，支持中文模型描述分级，状态目录改为 `~/.local/state/t3-smart-router`（兼容旧环境变量 `T3_ORCHESTRATOR_STATE`）。
- 兼容性提示：T3 在 `orchestrator_capabilities` 中仍会把其他 harness（例如 WorkBuddy）列出来；是否能作为子任务目标，以其 `canRunChildTask`、`canRunCrossProviderChildTask` 和模型列表为准。技能本身无法在 WorkBuddy 线程中加载。

</details>

<details>
<summary><b>文件结构</b></summary>

```text
t3-smart-router/
├── SKILL.md                    中文智能路由工作流
├── scripts/
│   ├── ledger.py               记录哪些账号额度耗尽、何时恢复
│   └── profiles.py             给模型分级，并记录依据
├── references/
│   ├── model-routing.md        实例、模型与 effort 选择规则
│   └── usage-limits.md         检测耗尽、故障切换与恢复
└── tests/                      两个脚本的单元测试
```

</details>

---

<p align="center">
  <a href="https://juliosaldana.com"><img src="assets/made-by.png" width="56" alt="Julio Saldaña logo"></a><br>
  <sub>原作者 <a href="https://juliosaldana.com"><b>Julio Saldaña</b></a> · <a href="LICENSE">MIT</a> · 中文二次开发：TUARAN</sub>
</p>

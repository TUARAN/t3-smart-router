<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.png">
    <img alt="T3智能路由：把任务拆给不同 T3 线程，为每项任务挑选合适的模型，在额度耗尽时继续推进。" src="assets/banner-light.png" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://skills.sh"><img alt="Agent skill" src="https://img.shields.io/badge/agent%20skill-T3%20Code-f1b82d?style=flat-square&labelColor=2b1b0f"></a>
  <img alt="Works with Claude Code, Codex and OpenCode" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20OpenCode-dce7f5?style=flat-square&labelColor=2b1b0f">
  <img alt="T3 Code 0.1.12 or newer" src="https://img.shields.io/badge/T3%20Code-%E2%89%A5%200.1.12-fdfcfa?style=flat-square&labelColor=2b1b0f">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-f1b82d?style=flat-square&labelColor=2b1b0f"></a>
</p>

<p align="center">
  <b>T3智能路由：一个主线程，任务各用合适的模型，账号额度用尽时仍有退路。</b>
</p>

<p align="center">
  中文二次开发分支，基于 <a href="https://github.com/wincrack07/t3-orchestrator">wincrack07/t3-orchestrator</a>（MIT）。
</p>

```bash
npx skills add TUARAN/t3-smart-router
```

然后在 [T3 Code](https://github.com/pingdotgg/t3code) 线程里说：

> **帮我智能路由，任务是：……**

例如：

> 帮我智能路由，任务是：把当前仓库的登录模块改成支持多账号，并补测试。

---

## ✦ 改造过程：从 t3-orchestrator 到 T3智能路由

本仓库是面向中文用户二次开发的**智能路由 harness 技能**：它在 T3 Code（ADE 控制台）的 lead harness 里运行，负责把任务按角色分派给不同 provider/harness、模型和 effort，并维护额度账本。它不是新的 harness，也不是独立后台代理。

1. **Fork 与审阅。** 从 `wincrack07/t3-orchestrator`（MIT）fork 为 `TUARAN/t3-smart-router`，保留上游仓库作为 `upstream`。逐项审阅 `SKILL.md`、两份 `references`、`scripts/ledger.py` 和 `scripts/profiles.py`，确认脚本只读取 T3 模型 manifest、Codex `models_cache.json` 和 settings 中的 `homePath`，不读取凭据；上游 17 项单元测试全部通过。
2. **重命名与触发语。** 技能 ID 从 `t3-orchestrator` 改为 `t3-smart-router`，对外名称与文档标题统一为 **T3智能路由**；触发语改为 **“帮我智能路由，任务是：……”**，任务范围从“任务是：”之后开始，同时保留“智能路由”“拆给不同模型/线程做”等说法。
3. **中文化改造。** 翻译 `SKILL.md`、本 README、`references/model-routing.md` 和 `references/usage-limits.md`；`ledger.py`、`profiles.py` 的 docstring、帮助、状态行与错误提示改为中文，JSON 的 `state`/`tier`/`flags` 键值保持英文供程序读取，人类可读输出补充中文说明。
4. **本土化适配。** 状态目录改为 `~/.local/state/t3-smart-router/`（兼容旧环境变量 `T3_ORCHESTRATOR_STATE`）；`profiles.py` 增加中文模型描述关键词分级；主线程面向用户的汇报默认中文，技术字段与命令保留原文。
5. **安装与验证。** 安装到 `~/.claude/skills/t3-smart-router`、`~/.codex/skills/t3-smart-router`、`~/.agents/skills/t3-smart-router` 并移除旧的 `t3-orchestrator` 副本；`profiles.py refresh` 写入 42 个模型（2 个 Gemini 模型未分级），`ledger.py status` 正常，17 项单元测试通过。提交 `e176f01 feat: 中文化并改造为 T3智能路由`。

完整设计与过程记录见站内调研文章《T3智能路由：把 t3-orchestrator 改造成中文智能路由 harness 的过程与设计》。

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

技能目录名 `t3-smart-router` 对应技能 ID；面向用户的名称与触发语是 **T3智能路由** / **“帮我智能路由，任务是：……”**。

**可用指令示例：**

- *“帮我智能路由，任务是：修复支付回调重复扣款并补回归测试。”*
- *“帮我智能路由，任务是：把这份文档里的 5 个改进点拆给不同模型实现。”*
- *“帮我智能路由，任务是：重构这个模块，并用另一个模型做 review。”*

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
- 本地化改动：中文版技能说明、中文路由规则与额度规则、触发器改为“帮我智能路由，任务是：……”，脚本输出与帮助改为中文，支持中文模型描述分级，状态目录改为 `~/.local/state/t3-smart-router`（兼容旧环境变量 `T3_ORCHESTRATOR_STATE`）。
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

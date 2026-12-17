# 路由：选哪个实例、模型和 effort

模型更新频繁。这份文件给出选择方法，不给出固定名单。具体名称始终以使用时 `orchestrator_capabilities` 返回的结果为准。

## 决策顺序

1. **用户或仓库的明确规则**（`AGENTS.md`、`CLAUDE.md` 或用户知识库）。始终优先。
2. **可用性：** 只使用没有阻断性 `constraints`、且 `scripts/ledger.py status` 显示为 `available` 的实例；`probing` 的实例只能接一个低风险小任务。
3. **计费：** 订阅优先于 API。只有用户本轮明确授权时才使用 API。
4. **任务角色** → 按下表确定模型等级和 effort。
5. **负载分散：** 不要把全部任务压在一个账号上。把最强实例留给困难任务，把便宜任务分给额度更充裕的实例。使用自己的账号跑子任务会消耗自己的额度。

## 角色 → 等级与 effort

| 角色 | 示例 | 模型等级 | 起始 effort |
|---|---|---|---|
| `design` | 架构、数据迁移、安全、多依赖决策 | 当前可用的最强模型 | high；关键任务可用 xhigh |
| 困难的 `implementation` | 深度调试、并发、跨多个模块的改动 | 最强模型或强编码模型 | high |
| 明确的 `implementation` | 需求明确、文件范围有限的功能 | 中高等级的强编码模型 | medium |
| `review` | PR 或 diff 审查 | 与作者**不同模型系列**的强模型 | high |
| `research` | 阅读代码或文档、梳理结构、搜索 | 大上下文的快模型 | low 或 medium |
| `test` | 写测试、跑测试、机械修复 | 快模型或中等级模型 | low 或 medium |
| `general` | 文档、重命名、琐碎改动 | 最快或最便宜的模型 | low |

**升级策略：** 先选择满足验收标准的最低配置。如果因质量（非额度）失败，先把 effort 提高一档，再提高模型等级。在运行状态文件中记录升级原因。

## 如何判断模型等级

`orchestrator_capabilities` 不说明每个模型擅长什么，很多模型 id 只是代号。`scripts/profiles.py` 会根据本机 provider 已有的描述推断等级，并保存在 `~/.local/state/t3-smart-router/model-profiles.json`：

1. **刷新并列出。** 运行 `profiles.py refresh`，再运行 `profiles.py list`。当前模型会带等级：`top`（最强）、`mid`（强日常编码）、`fast`（快速便宜）。`list --all` 包含旧模型。
   - Codex 模型从 provider 自带的模型描述推断。
   - 其他模型从 T3 manifest 的名称与别名推断：`opus`、`fable`、`pro` 为 top；`sonnet` 为 mid；`haiku`、`flash`、`mini`、`lite`、`nano` 为 fast。
   - `provider default` 标记 provider 推荐的模型。
2. **只查无法分类的模型。** 标记为 `unclassified` 或不在列表里的模型，说明本机没有解释其代号的信息。查阅 provider 官方文档，不要猜。标记为 `stale` 的模型表示上次确认已超过 30 天，需要复查。
3. **保存确认结果：** `profiles.py set <model> --tier top|mid|fast --source <URL> [--driver <driver>] [--strengths "<一句话>"]`。`refresh` 会保留这些手动条目，后续不再重复查找。
4. **用户知识库里的模型笔记**优先于脚本结果。

另外两条从名称和选项读取的信息：

- 模型 id 中带 `-high`、`-medium` 或 `-low` 后缀时，effort 已固定。
- 名称描述为 orchestrator 或多 Agent 工作流的模型不是等级，按 effort 规则处理。

如果等级仍不明确且任务关键，使用 provider 默认模型配 high effort；否则使用该系列的中间档模型。

## Effort 规则

- **option id 因 provider 而异。** Claude 用 `effort`，Codex 用 `reasoningEffort`，Gemini 用 `thought_level`。使用模型 `options` 中列出的 `id` 和某个 `values`。
- **把上表的 level 映射到模型接受的最接近值。** 例如表里写 xhigh，但模型最高只到 high，就用 high。
- **总是显式传入。** 子任务会继承你未填的选项，省略 effort 就等于继承 lead 的 effort。
- 更高 effort 通常带来更好质量，也会增加延迟和额度消耗。不要默认拉高。
- **除非用户要求或正常尝试后仍卡住，不要使用：**
  - 会启动自身多 Agent 工作流的值，例如 `ultracode`（会与本次编排冲突）；
  - 最高档 effort，例如 `max`、`ultra`、`ultrathink`；
  - 额外收费的速度或优先级档位，例如 `fastMode: true`、`serviceTier: "priority"`。
- 与 effort 无关的选项保持其 `default`。

## 跨 provider

- 委派给与自己不同的 `driverKind` 时，目标实例必须满足 `canRunCrossProviderChildTask = true`。
- `review` 优先选择与写代码不同的 driver；只有一个 driver 时，用同系列的其他模型并提高 effort。
- 部分 provider 只支持部分权限模式（`runtimeModes`）。子任务权限模式不能高于 lead。

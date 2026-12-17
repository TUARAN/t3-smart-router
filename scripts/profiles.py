#!/usr/bin/env python3
"""T3智能路由的模型档案：每个模型属于哪个等级，以及判断依据。

模型 id 经常是看不出强弱的代号。这个脚本读取 provider 在本机已有的模型描述，
为每个模型保存等级，编排者只需要再查那些没有本地说明的模型：

    ~/.local/state/t3-smart-router/model-profiles.json

命令：

    profiles.py refresh                  读取本机来源并更新模型档案
    profiles.py list [--driver codex] [--all]   查看当前模型的等级和依据
    profiles.py show MODEL               查看单个模型
    profiles.py set MODEL --tier top|mid|fast --source URL [--driver D] [--strengths TEXT]
                                         记录你在官方文档里确认的结果

等级：`top`（最强）、`mid`（强日常编码）、`fast`（快速便宜）。
`list` 会把没有本地依据的模型标记为 `unclassified`，把超过 30 天未确认的标记为
`stale`：在 provider 文档里核对后用 `set` 保存。

`refresh` 只读取这些位置中的以下字段，不读取其他内容：
  - T3 的 model manifest：名称、别名、状态和 provider 默认模型。
  - 每个 Codex home 的 models_cache.json：只读 `models` 列表
    （slug、name、description、reasoning levels、context window）。
  - T3 的 settings.json：只读 Codex 实例的 `homePath`，用于定位 Codex home。

仅使用标准库。
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import tempfile

TIERS = ("top", "mid", "fast")
STALE_AFTER = dt.timedelta(days=30)

# 按顺序匹配：第一条命中的规则生效。英文与中文描述都支持。
DESCRIPTION_RULES = (
    ("top", r"most capable|most intelligent|most powerful|flagship|frontier|complex (coding|reasoning|tasks)|最强|旗舰|复杂(编码|推理|任务)|最高能力"),
    ("fast", r"affordable|fastest|simpler tasks|easier tasks|lightweight|low[- ]latency|cheap|便宜|最快|轻量|低延迟|简单任务|更简单|快速"),
    ("mid", r"everyday|go-to|balanced|efficient|general[- ]purpose|日常|均衡|通用|高效|性价比"),
)
NAME_RULES = (
    ("top", r"(^|[-_. ])(opus|fable|mythos|pro|ultra)($|[-_. \d])"),
    ("mid", r"(^|[-_. ])sonnet($|[-_. \d])"),
    ("fast", r"(^|[-_. ])(haiku|flash|mini|lite|nano)($|[-_. \d])"),
)
OLD = r"legacy|previous generation|deprecated|旧版|上一代|已弃用"
FLAG_LABELS = {
    "unclassified": "未分级",
    "stale": "陈旧",
    "old": "旧模型",
    "provider default": "provider 默认",
}


def state_dir(override=None):
    path = (
        override
        or os.environ.get("T3_SMART_ROUTER_STATE")
        or os.environ.get("T3_ORCHESTRATOR_STATE")
        or "~/.local/state/t3-smart-router"
    )
    return pathlib.Path(path).expanduser()


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def read_json(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def classify(description, name):
    """先看 provider 描述，再看名称，返回 (tier, how)。"""
    text = (description or "").lower()
    for tier, pattern in DESCRIPTION_RULES:
        if re.search(pattern, text):
            return tier, "description"
    label = (name or "").lower()
    for tier, pattern in NAME_RULES:
        if re.search(pattern, label):
            return tier, "name"
    return None, None


def from_codex_home(home):
    """从一个 Codex home 生成档案；只读取 models_cache.json 的 `models` 列表。"""
    data = read_json(pathlib.Path(home).expanduser() / "models_cache.json")
    found = {}
    for model in (data or {}).get("models") or []:
        slug = model.get("slug")
        if not slug or model.get("visibility") == "hide":
            continue
        description = model.get("description") or ""
        tier, how = classify(description, slug)
        found[slug] = {
            "driver": "codex",
            "name": model.get("display_name") or slug,
            "tier": tier,
            "current": not re.search(OLD, description.lower()),
            "description": description,
            "efforts": [level.get("effort") for level in model.get("supported_reasoning_levels") or [] if level.get("effort")],
            "contextWindow": model.get("context_window"),
            "source": f"codex models_cache ({how})" if how else "codex models_cache (描述里没有等级信息)",
        }
    return found


def from_manifest(path):
    """从 T3 模型 manifest 生成档案：名称、别名、状态和 provider 默认模型。"""
    data = read_json(path) or {}
    manifest = data.get("manifest") or data
    found = {}
    for driver, provider in (manifest.get("providers") or {}).items():
        default = (provider.get("defaults") or {}).get("chat")
        for model in provider.get("models") or []:
            slug = model.get("slug")
            if not slug:
                continue
            label = " ".join([slug, model.get("name") or ""] + list(model.get("aliases") or []))
            tier, how = classify("", label)
            found[slug] = {
                "driver": driver,
                "name": model.get("name") or slug,
                "tier": tier,
                "current": model.get("status", "current") == "current",
                "providerDefault": slug == default,
                "source": "t3 manifest (name)" if how else "t3 manifest (名称无法判断等级)",
            }
    return found


def codex_homes(settings_path, extra):
    homes = [pathlib.Path(home).expanduser() for home in extra]
    if os.environ.get("CODEX_HOME"):
        homes.append(pathlib.Path(os.environ["CODEX_HOME"]).expanduser())
    homes.append(pathlib.Path("~/.codex").expanduser())
    settings = read_json(settings_path) or {}
    for instance in (settings.get("providerInstances") or {}).values():
        if isinstance(instance, dict) and instance.get("driver") == "codex":
            home = (instance.get("config") or {}).get("homePath")  # 只读 config 里的这个字段
            if home:
                homes.append(pathlib.Path(home).expanduser())
    unique = []
    for home in homes:
        if home not in unique and (home / "models_cache.json").exists():
            unique.append(home)
    return unique


def load(folder):
    data = read_json(folder / "model-profiles.json") or {}
    data.setdefault("models", {})
    return data


def save(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    data["updatedAt"] = now_utc().isoformat(timespec="seconds")
    fd, temp = tempfile.mkstemp(dir=str(folder), prefix="model-profiles.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write("\n")
    os.replace(temp, folder / "model-profiles.json")


def is_manual(profile):
    return str(profile.get("source", "")).startswith("manual")


def flags(profile, now):
    marks = []
    if not profile.get("tier"):
        marks.append("unclassified")
    verified = profile.get("verifiedAt")
    if verified and now - dt.datetime.fromisoformat(verified) > STALE_AFTER:
        marks.append("stale")
    if profile.get("current") is False:
        marks.append("old")
    if profile.get("providerDefault"):
        marks.append("provider default")
    return marks


def refresh(args, folder):
    data = load(folder)
    models = data["models"]
    found = from_manifest(args.manifest)
    homes = codex_homes(args.settings, args.codex_home)
    for home in homes:
        for slug, profile in from_codex_home(home).items():
            # provider 自带的描述比 manifest 里的名称更准确。
            found[slug] = dict(found.get(slug, {}), **profile)
    stamp = now_utc().isoformat(timespec="seconds")
    kept = 0
    for slug, profile in found.items():
        if slug in models and is_manual(models[slug]) and not args.force:
            kept += 1
            continue
        models[slug] = dict(profile, verifiedAt=stamp)
    save(folder, data)
    unclassified = sorted(
        slug for slug, profile in models.items() if not profile.get("tier") and profile.get("current") is not False
    )
    summary = {
        "file": str(folder / "model-profiles.json"),
        "models": len(models),
        "refreshed": len(found) - kept,
        "manualKept": kept,
        "codexHomesRead": len(homes),
        "unclassified": unclassified,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"共 {summary['models']} 个模型，已写入 {summary['file']}（刷新 {summary['refreshed']} 个，保留手动 {kept} 个）。")
        if unclassified:
            print("以下当前模型没有本地依据可用于分级：" + ", ".join(unclassified))
            print("请查阅各自 provider 文档，然后运行：profiles.py set MODEL --tier ... --source URL")
    return 0


def show_list(args, folder):
    models = load(folder)["models"]
    now = now_utc()
    rows = []
    for slug in sorted(models, key=lambda item: (models[item].get("driver", ""), item)):
        profile = models[slug]
        if args.driver and profile.get("driver") != args.driver:
            continue
        if profile.get("current") is False and not args.all:
            continue
        rows.append(dict(profile, model=slug, flags=flags(profile, now)))
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    if not rows:
        print("还没有模型档案。运行：profiles.py refresh")
        return 0
    for row in rows:
        labels = [FLAG_LABELS.get(flag, flag) for flag in row["flags"]]
        marks = f" [{', '.join(labels)}]" if labels else ""
        note = row.get("strengths") or row.get("description") or ""
        print(f"{row.get('driver', '?'):<12} {row['model']:<28} {row.get('tier') or '?':<5}{marks}  {note}".rstrip())
    return 0


def show_one(args, folder):
    profile = load(folder)["models"].get(args.model)
    if not profile:
        print(f"没有 {args.model} 的档案。先运行 `profiles.py refresh`，或查文档后用 `set`。", file=sys.stderr)
        return 1
    print(json.dumps(dict(profile, model=args.model, flags=flags(profile, now_utc())), indent=2, ensure_ascii=False))
    return 0


def set_profile(args, folder):
    data = load(folder)
    profile = data["models"].get(args.model, {})
    profile.update({
        "tier": args.tier,
        "source": "manual: " + args.source,
        "verifiedAt": now_utc().isoformat(timespec="seconds"),
    })
    if args.driver:
        profile["driver"] = args.driver
    if args.strengths:
        profile["strengths"] = args.strengths
    data["models"][args.model] = profile
    save(folder, data)
    print(json.dumps(dict(profile, model=args.model), indent=2, ensure_ascii=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--state-dir", help="model-profiles.json 所在目录（默认 ~/.local/state/t3-smart-router）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    commands = parser.add_subparsers(dest="command", required=True)

    refresh_cmd = commands.add_parser("refresh", help="读取本机来源并更新模型档案")
    refresh_cmd.add_argument("--manifest", default="~/.t3/userdata/model-manifest.json")
    refresh_cmd.add_argument("--settings", default="~/.t3/userdata/settings.json")
    refresh_cmd.add_argument("--codex-home", action="append", default=[], help="额外读取的 Codex home（可重复）")
    refresh_cmd.add_argument("--force", action="store_true", help="同时覆盖用 `set` 保存的模型档案")

    list_cmd = commands.add_parser("list", help="查看当前模型的等级和依据")
    list_cmd.add_argument("--driver")
    list_cmd.add_argument("--all", action="store_true", help="包含旧模型")

    show_cmd = commands.add_parser("show", help="查看单个模型档案")
    show_cmd.add_argument("model")

    set_cmd = commands.add_parser("set", help="记录你在 provider 文档中确认的模型等级")
    set_cmd.add_argument("model")
    set_cmd.add_argument("--tier", choices=TIERS, required=True)
    set_cmd.add_argument("--source", required=True, help="写有该信息的页面 URL")
    set_cmd.add_argument("--driver")
    set_cmd.add_argument("--strengths", help="一句话说明模型擅长什么")

    args = parser.parse_args(argv)
    folder = state_dir(args.state_dir)
    if args.command == "refresh":
        args.manifest = pathlib.Path(args.manifest).expanduser()
        args.settings = pathlib.Path(args.settings).expanduser()
        return refresh(args, folder)
    if args.command == "list":
        return show_list(args, folder)
    if args.command == "show":
        return show_one(args, folder)
    return set_profile(args, folder)


if __name__ == "__main__":
    sys.exit(main())

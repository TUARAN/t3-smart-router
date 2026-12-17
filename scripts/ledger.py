#!/usr/bin/env python3
"""T3智能路由的 provider 账本：哪些账号额度已耗尽、何时恢复。

账本是一个本机所有运行共享的 JSON 文件，因为额度属于账号而不是项目：

    ~/.local/state/t3-smart-router/providers.json

命令（实例指 T3 的 `providerInstanceId`，例如 `codex-personal`）：

    ledger.py status [INSTANCE ...]      查看每个实例当前可接的任务
    ledger.py limit INSTANCE [--resets-at ISO] [--window 5h|weekly|daily] [--source TEXT]
    ledger.py probe INSTANCE             对等待结束的受限实例做一次小任务探测
    ledger.py ok INSTANCE                任务完成且未出现额度提示
    ledger.py broken INSTANCE [--source TEXT]   认证、网络或二进制失败，不是额度问题
    ledger.py forget INSTANCE            删除记录

`status` 输出的 state 之一：available、limited、ready_to_probe、probing、broken。
只给 `available` 派活；`ready_to_probe` 在运行 `probe` 后只给一个小任务。
任何命令加 `--json` 可输出机器可读结果。

仅使用标准库。不要在 --source 中放 token 或凭据。
"""
import argparse
import contextlib
import datetime as dt
import json
import math
import os
import pathlib
import sys
import tempfile

try:
    import fcntl
except ImportError:  # Windows 没有 advisory lock；原子替换仍然生效
    fcntl = None

HOUR = dt.timedelta(hours=1)
WINDOWS = ("5h", "weekly", "daily", "unknown")
SOURCE_LIMIT = 200
STATE_LABELS = {
    "available": "可用",
    "limited": "额度受限",
    "ready_to_probe": "可探测",
    "probing": "探测中",
    "broken": "故障",
}


def state_dir(override=None):
    path = (
        override
        or os.environ.get("T3_SMART_ROUTER_STATE")
        or os.environ.get("T3_ORCHESTRATOR_STATE")
        or "~/.local/state/t3-smart-router"
    )
    return pathlib.Path(path).expanduser()


def parse_time(text):
    """解析带时区偏移或 Z 结尾的 ISO-8601 时间；无时区按本地时间处理。"""
    value = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.astimezone()
    return value


def stamp(value):
    return value.astimezone().isoformat(timespec="seconds")


def backoff(failures, window):
    """provider 未给出重置时间时的探测等待。

    依次为 1 小时、2 小时、4 小时、24 小时；每周窗口从 24 小时开始翻倍，最多 7 天。
    """
    step = max(failures, 1) - 1
    if window == "weekly":
        return min(24 * HOUR * (2 ** step), 7 * 24 * HOUR)
    return [1 * HOUR, 2 * HOUR, 4 * HOUR][step] if step < 3 else 24 * HOUR


@contextlib.contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True)
    handle = open(folder / "providers.json.lock", "w")
    try:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def load(folder):
    path = folder / "providers.json"
    if not path.exists():
        return {"updatedAt": None, "instances": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        sys.exit(f"{path} 不是合法 JSON。请修复或删除它；里面只保存额度状态，不含任务。")
    data.setdefault("instances", {})
    return data


def save(folder, data, now):
    data["updatedAt"] = stamp(now)
    fd, temp = tempfile.mkstemp(dir=str(folder), prefix="providers.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write("\n")
    os.replace(temp, folder / "providers.json")


def effective(entry, now):
    """根据存储状态和当前时间计算路由实际使用的状态。"""
    status = entry.get("status", "available")
    if status != "limited":
        return status
    due = entry.get("probeAfter") or entry.get("resetsAt")
    if due and parse_time(due) <= now:
        return "ready_to_probe"
    return "limited"


def describe(name, entry, now):
    state = effective(entry, now)
    row = {"instance": name, "state": state}
    for key in ("window", "limitedAt", "resetsAt", "probeAfter", "failures", "source"):
        if entry.get(key) not in (None, "", 0, "unknown"):
            row[key] = entry[key]
    if state == "limited":
        due = parse_time(entry.get("probeAfter") or entry["resetsAt"])
        minutes = max(1, math.ceil((due - now).total_seconds() / 60))
        row["waitMinutes"] = minutes
    return row


def line(row):
    text = f"{row['instance']}: {row['state']}（{STATE_LABELS.get(row['state'], row['state'])}）"
    if row["state"] == "limited":
        hours, minutes = divmod(row["waitMinutes"], 60)
        wait = f"{hours} 小时 {minutes} 分钟" if hours else f"{minutes} 分钟"
        text += f" 至 {row.get('probeAfter') or row.get('resetsAt')}（还剩 {wait}）"
    elif row["state"] == "ready_to_probe":
        text += "（等待已结束：先运行 `probe`，再给一个低风险小任务）"
    elif row["state"] == "probing":
        text += "（只接一个低风险小任务；随后执行 `ok` 或 `limit`）"
    if row.get("window"):
        text += f" · 窗口 {row['window']}"
    if row.get("failures"):
        text += f" · 失败 {row['failures']} 次"
    if row.get("source"):
        text += f" · {row['source']}"
    return text


def emit(rows, as_json):
    if as_json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        for row in rows if isinstance(rows, list) else [rows]:
            print(line(row))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--state-dir", help="providers.json 所在目录（默认 ~/.local/state/t3-smart-router）")
    parser.add_argument("--now", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    commands = parser.add_subparsers(dest="command", required=True)

    status = commands.add_parser("status", help="查看每个实例当前可接的任务")
    status.add_argument("instances", nargs="*", help="要显示的实例；未记录的实例视为可用")

    limit = commands.add_parser("limit", help="该实例额度已耗尽")
    limit.add_argument("instance")
    limit.add_argument("--resets-at", help="provider 给出的重置时间，ISO-8601")
    limit.add_argument("--window", choices=WINDOWS, default="unknown")
    limit.add_argument("--source", default="", help="依据：线程 id 和简短引用")

    probe = commands.add_parser("probe", help="开始探测等待已结束的受限实例")
    probe.add_argument("instance")
    probe.add_argument("--force", action="store_true", help="即使等待未结束也强制探测")

    ok = commands.add_parser("ok", help="实例已恢复正常")
    ok.add_argument("instance")

    broken = commands.add_parser("broken", help="认证、网络或二进制失败，不是额度问题")
    broken.add_argument("instance")
    broken.add_argument("--source", default="")

    forget = commands.add_parser("forget", help="删除记录")
    forget.add_argument("instance")

    args = parser.parse_args(argv)
    now = parse_time(args.now) if args.now else dt.datetime.now().astimezone()
    folder = state_dir(args.state_dir)

    if args.command == "status":
        entries = load(folder)["instances"]
        names = args.instances or sorted(entries)
        rows = [describe(name, entries.get(name, {}), now) for name in names]
        if not rows and not args.json:
            print("尚未记录任何实例：全部可用。")
        else:
            emit(rows, args.json)
        return 0

    with locked(folder):
        data = load(folder)
        entries = data["instances"]
        name = args.instance
        entry = entries.get(name, {})

        if args.command == "limit":
            failures = int(entry.get("failures", 0)) + 1
            resets_at = parse_time(args.resets_at) if args.resets_at else None
            window = args.window if args.window != "unknown" else entry.get("window", "unknown")
            if resets_at and resets_at > now:
                probe_after = resets_at
            else:
                probe_after = now + backoff(failures, window)
            entry = {
                "status": "limited",
                "window": window,
                "limitedAt": stamp(now),
                "resetsAt": stamp(resets_at) if resets_at and resets_at > now else None,
                "probeAfter": stamp(probe_after),
                "failures": failures,
                "source": args.source[:SOURCE_LIMIT],
            }
        elif args.command == "probe":
            state = effective(entry, now)
            if state not in ("ready_to_probe", "probing") and not args.force:
                emit(describe(name, entry, now), args.json)
                print(
                    f"不探测 {name}：当前状态为 {state}。只有用户确认恢复后才使用 --force。",
                    file=sys.stderr,
                )
                return 1
            entry = dict(entry, status="probing")
        elif args.command == "ok":
            entry = {"status": "available", "failures": 0}
        elif args.command == "broken":
            entry = dict(entry, status="broken", source=args.source[:SOURCE_LIMIT])
        elif args.command == "forget":
            entries.pop(name, None)
            save(folder, data, now)
            if not args.json:
                print(f"{name}: 已删除记录")
            return 0

        entries[name] = entry
        save(folder, data, now)
        emit(describe(name, entry, now), args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())

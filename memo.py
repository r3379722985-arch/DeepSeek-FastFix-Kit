#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
memo.py - 防失忆排查状态备忘录（零第三方依赖）
用途：在项目根目录维护 .deepseek_memo.md，固定记录：
  1. 已查位置与结论
  2. 已排除假设
  3. 当前锁定目标
防止上下文压缩或新开对话后，AI 失忆重复扫描同一批文件。
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

STATE_JSON = ".deepseek_memo.json"
MEMO_MD = ".deepseek_memo.md"


def load_state(root: Path) -> dict:
    p = root / STATE_JSON
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"checked": [], "excluded": [], "targets": [], "updated_at": ""}


def save_state(root: Path, state: dict) -> Path:
    state["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (root / STATE_JSON).write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        f"<!-- 更新时间: {state['updated_at']} -->",
        "### 1. 已查位置与结论（严禁重复全量重读）",
    ]
    if state["checked"]:
        lines.extend(f"- {item}" for item in state["checked"])
    else:
        lines.append("- （暂无）")

    lines.append("\n### 2. 已排除假设（严禁再往这些方向兜圈）")
    if state["excluded"]:
        lines.extend(f"- {item}" for item in state["excluded"])
    else:
        lines.append("- （暂无）")

    lines.append("\n### 3. 当前锁定目标 / 下一步行动")
    if state["targets"]:
        lines.extend(f"- {item}" for item in state["targets"])
    else:
        lines.append("- （暂无）")

    md_path = root / MEMO_MD
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md_path


def interactive_mode(root: Path):
    state = load_state(root)
    print(f"\n当前项目: {root}")
    print("当前备忘状态:")
    if (root / MEMO_MD).exists():
        print((root / MEMO_MD).read_text(encoding="utf-8"))
    else:
        print("（尚无备忘记录）\n")

    print("请选择操作：")
    print("  1. 添加【已查位置与结论】")
    print("  2. 添加【已排除假设】")
    print("  3. 更新【当前锁定目标】")
    print("  4. 清空重置本轮排查备忘（修完 Bug 后用）")
    print("  0. 退出")

    choice = input("\n输入编号 (0-4): ").strip()
    if choice == "1":
        val = input("输入已查文件及结论（如 auth.py L1-80 无异常）: ").strip()
        if val:
            state["checked"].append(val)
            p = save_state(root, state)
            print(f"[已记录] -> {p}")
    elif choice == "2":
        val = input("输入已排除假设（如 不是数据库连接超时）: ").strip()
        if val:
            state["excluded"].append(val)
            p = save_state(root, state)
            print(f"[已记录] -> {p}")
    elif choice == "3":
        val = input("输入当前锁定目标（如 重点修 worker.py 的队列锁）: ").strip()
        if val:
            state["targets"] = [val]
            p = save_state(root, state)
            print(f"[已更新] -> {p}")
    elif choice == "4":
        state = {"checked": [], "excluded": [], "targets": [], "updated_at": ""}
        p = save_state(root, state)
        print(f"[已清空重置] -> {p}")
    else:
        print("已退出。")


def main():
    parser = argparse.ArgumentParser(description="DeepSeek 防失忆排查备忘录")
    parser.add_argument("target", nargs="?", default=".", help="项目目录路径（默认当前目录）")
    parser.add_argument("--checked", default="", help="追加一条已查位置与结论")
    parser.add_argument("--exclude", default="", help="追加一条已排除假设")
    parser.add_argument("--focus", default="", help="设置当前锁定目标")
    parser.add_argument("--show", action="store_true", help="查看当前备忘录")
    parser.add_argument("--reset", action="store_true", help="清空备忘录")
    args = parser.parse_args()

    root = Path(args.target).resolve()
    if not root.exists() or not root.is_dir():
        print(f"[错误] 目录不存在: {root}", file=sys.stderr)
        sys.exit(1)

    has_cli_action = any([args.checked, args.exclude, args.focus, args.show, args.reset])
    if not has_cli_action:
        interactive_mode(root)
        return

    state = load_state(root)
    if args.reset:
        state = {"checked": [], "excluded": [], "targets": [], "updated_at": ""}
        p = save_state(root, state)
        print(f"[已重置] {p}")
        return

    changed = False
    if args.checked:
        state["checked"].append(args.checked.strip())
        changed = True
    if args.exclude:
        state["excluded"].append(args.exclude.strip())
        changed = True
    if args.focus:
        state["targets"] = [args.focus.strip()]
        changed = True

    if changed:
        p = save_state(root, state)
        print(f"[已更新] {p}")

    if args.show or changed:
        md_p = root / MEMO_MD
        if md_p.exists():
            print("\n" + md_p.read_text(encoding="utf-8"))
        else:
            print("（暂无备忘录）")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ctx_pack.py - DeepSeek 高密度代码排查打包脚本（零第三方依赖）
用途：
  1. 1 秒本地完成目录扫描、关键词上下文切片、代码骨架提取、近期变更与日志压缩（0 Token 消耗）
  2. 自动挂载 .deepseek_memo.md 防失忆备忘录
  3. 头部自动注入 DeepSeek 防发呆/止损熔断指令，生成 ai_brief.md 并自动复制进剪贴板
"""

import argparse
import ast
import os
import re
import subprocess
import sys
from pathlib import Path

# 尝试导入同目录下的日志压缩模块
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from log_slim import compress_log_text
except ImportError:
    compress_log_text = None

IGNORE_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv",
    "env", "dist", "build", "out", "target", ".idea", ".vscode", ".next",
    ".nuxt", ".pytest_cache", ".mypy_cache", "coverage", "tmp", "temp"
}

IGNORE_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg",
    ".mp3", ".mp4", ".wav", ".avi", ".mov", ".zip", ".tar", ".gz", ".7z",
    ".rar", ".exe", ".dll", ".so", ".dylib", ".bin", ".pdf", ".doc", ".docx",
    ".xls", ".xlsx", ".pyc", ".pyo", ".class", ".o", ".a", ".woff", ".woff2",
    ".ttf", ".eot", ".db", ".sqlite", ".sqlite3", ".lock"
}

CODE_EXTS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".c", ".cpp", ".h", ".hpp",
    ".go", ".rs", ".java", ".kt", ".cs", ".php", ".rb", ".sh", ".bash",
    ".bat", ".cmd", ".ps1", ".lua", ".sql", ".yaml", ".yml", ".toml", ".json"
}

OUTPUT_FILENAME = "ai_brief.md"
MEMO_FILENAME = ".deepseek_memo.md"
MAX_FILE_BYTES = 512 * 1024  # 跳过超过 512KB 的单文件


def is_binary_file(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return b"\x00" in f.read(1024)
    except OSError:
        return True


def read_text_safe(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def collect_files(root: Path) -> list[Path]:
    files = []
    skip_names = {OUTPUT_FILENAME, MEMO_FILENAME, ".deepseek_memo.json"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            if name in skip_names:
                continue
            p = Path(dirpath) / name
            if p.suffix.lower() in IGNORE_EXTS:
                continue
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            if not is_binary_file(p):
                files.append(p)
    return files


def build_tree(root: Path, files: list[Path], max_lines: int = 80) -> str:
    lines = []
    for f in files:
        rel = f.relative_to(root).as_posix()
        line_cnt = len(read_text_safe(f).splitlines())
        lines.append(f"- {rel} ({line_cnt} 行)")
        if len(lines) >= max_lines:
            remaining = len(files) - max_lines
            if remaining > 0:
                lines.append(f"- ... 其余 {remaining} 个文件已省略")
            break
    return "\n".join(lines)


def get_recent_info(root: Path, files: list[Path]) -> str:
    if (root / ".git").exists():
        try:
            st = subprocess.run(
                ["git", "-C", str(root), "status", "-s"],
                capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=5
            )
            diff = subprocess.run(
                ["git", "-C", str(root), "diff", "--stat"],
                capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=5
            )
            parts = []
            if st.stdout.strip():
                parts.append("Git 状态:\n" + st.stdout.strip()[:1200])
            if diff.stdout.strip():
                parts.append("Diff 统计:\n" + diff.stdout.strip()[:1200])
            if parts:
                return "\n\n".join(parts)
        except Exception:
            pass

    ranked = sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:6]
    return "最近修改的文件:\n" + "\n".join(
        f"- {p.relative_to(root).as_posix()}" for p in ranked
    )


def merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not ranges:
        return []
    ranges.sort()
    merged = [ranges[0]]
    for start, end in ranges[1:]:
        prev_s, prev_e = merged[-1]
        if start <= prev_e + 1:
            merged[-1] = (prev_s, max(prev_e, end))
        else:
            merged.append((start, end))
    return merged


def search_hits(root: Path, files: list[Path], keywords: list[str], context_lines: int = 12) -> tuple[str, int]:
    lower_kws = [k.lower() for k in keywords if k.strip()]
    if not lower_kws:
        return "", 0

    blocks = []
    total_hits = 0
    for f in files:
        text = read_text_safe(f)
        if not text:
            continue
        lines = text.splitlines()
        hit_ranges = []
        for idx, line in enumerate(lines):
            low = line.lower()
            if any(k in low for k in lower_kws):
                total_hits += 1
                s = max(0, idx - context_lines)
                e = min(len(lines) - 1, idx + context_lines)
                hit_ranges.append((s, e))

        if not hit_ranges:
            continue

        rel = f.relative_to(root).as_posix()
        merged = merge_ranges(hit_ranges)
        for s, e in merged[:5]:
            snippet = "\n".join(f"{i + 1:>4} | {lines[i]}" for i in range(s, e + 1))
            blocks.append(f"#### `{rel}` (L{s + 1}-L{e + 1})\n```\n{snippet}\n```")

    return "\n\n".join(blocks), total_hits


def extract_skeleton(path: Path, text: str) -> list[str]:
    ext = path.suffix.lower()
    items = []
    if ext == ".py":
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    items.append((node.lineno, f"L{node.lineno}: class {node.name}"))
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in node.args.args[:6]]
                    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                    items.append((node.lineno, f"L{node.lineno}: {prefix} {node.name}({', '.join(args)})"))
            items.sort(key=lambda x: x[0])
            return [x[1] for x in items[:30]]
        except SyntaxError:
            pass

    patterns = {
        ".py": r"^\s*(class|async\s+def|def)\s+([A-Za-z_]\w*)",
        ".js": r"^\s*(?:export\s+)?(?:async\s+)?(function|class)\s+([A-Za-z_$]\w*)",
        ".ts": r"^\s*(?:export\s+)?(?:async\s+)?(function|class|interface|type)\s+([A-Za-z_$]\w*)",
        ".tsx": r"^\s*(?:export\s+)?(?:async\s+)?(function|class|interface|type)\s+([A-Za-z_$]\w*)",
        ".jsx": r"^\s*(?:export\s+)?(?:async\s+)?(function|class)\s+([A-Za-z_$]\w*)",
        ".c": r"^[A-Za-z_][\w\s\*]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{?",
        ".cpp": r"^[A-Za-z_][\w\s\*:&<>]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{?",
        ".go": r"^\s*(func|type)\s+([A-Za-z_]\w*)",
        ".rs": r"^\s*(?:pub\s+)?(?:async\s+)?(fn|struct|enum|impl)\s+([A-Za-z_]\w*)",
        ".sh": r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\)\s*\{",
        ".ps1": r"^\s*function\s+([A-Za-z0-9_-]+)",
        ".bat": r"^\s*:([A-Za-z0-9_-]+)\s*$",
        ".cmd": r"^\s*:([A-Za-z0-9_-]+)\s*$",
    }
    pat = patterns.get(ext)
    if not pat:
        return []
    regex = re.compile(pat, re.IGNORECASE)
    for idx, line in enumerate(text.splitlines(), 1):
        if regex.match(line):
            items.append(f"L{idx}: {line.strip()[:80]}")
            if len(items) >= 25:
                break
    return items


def build_skeletons(root: Path, files: list[Path], budget: int) -> str:
    chunks = []
    used = 0
    for f in files:
        if f.suffix.lower() not in CODE_EXTS:
            continue
        text = read_text_safe(f)
        sk = extract_skeleton(f, text)
        if not sk:
            continue
        rel = f.relative_to(root).as_posix()
        block = f"- **{rel}**\n  " + "\n  ".join(sk)
        if used + len(block) > budget:
            chunks.append("- ... (达到字符预算，其余骨架已省略)")
            break
        chunks.append(block)
        used += len(block) + 2
    return "\n".join(chunks)


def pack_log_section(log_path_str: str, budget: int = 4000) -> str:
    if not log_path_str:
        return ""
    p = Path(log_path_str.strip().strip('"')).resolve()
    if not p.exists() or not p.is_file():
        return f"*(提示：指定的日志文件不存在: {log_path_str})*"
    raw = read_text_safe(p)
    if not raw.strip():
        return ""
    if compress_log_text:
        slim, stats = compress_log_text(raw, max_chars=budget)
        ratio = (1 - stats["out_chars"] / max(1, stats["raw_chars"])) * 100
        meta = f"原始 {stats['raw_lines']} 行 -> 压缩至 {stats['out_lines']} 行（节省 {ratio:.1f}%）"
    else:
        slim = raw[-budget:]
        meta = f"截取末尾 {len(slim)} 字符"
    return f"来源: `{p.name}` ({meta})\n```log\n{slim}\n```"


def copy_file_to_clipboard_windows(file_path: Path) -> bool:
    if sys.platform != "win32":
        return False
    escaped = str(file_path.resolve()).replace("'", "''")
    cmd = [
        "powershell", "-NoProfile", "-Command",
        f"Get-Content -Raw -Encoding UTF8 -LiteralPath '{escaped}' | Set-Clipboard"
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=8)
        return res.returncode == 0
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="DeepSeek 高密度代码排查打包工具")
    parser.add_argument("target", nargs="?", default="", help="项目目录路径（或单个日志/代码文件）")
    parser.add_argument("-t", "--task", default="", help="本次要查/要修的问题描述")
    parser.add_argument("-k", "--keywords", default="", help="精准定位关键词，多个用逗号分隔")
    parser.add_argument("-l", "--log", default="", help="可选：报错日志文件路径（自动压缩去重）")
    parser.add_argument("-c", "--context", type=int, default=12, help="命中行上下保留行数（默认 12）")
    parser.add_argument("--max-chars", type=int, default=16000, help="总字符预算上限（默认 16000）")
    parser.add_argument("--no-clip", action="store_true", help="不自动复制到剪贴板")
    args = parser.parse_args()

    interactive = not any([args.task, args.keywords, args.log])
    target_str = args.target
    if not target_str:
        target_str = input("请输入项目文件夹路径（回车默认当前目录）: ").strip().strip('"') or "."

    target_path = Path(target_str).resolve()
    auto_log = args.log
    if target_path.is_file():
        # 如果用户直接拖进来一个 .log/.txt 文件，自动当日志处理，项目目录取其父目录
        if target_path.suffix.lower() in {".log", ".txt", ".out", ".err"} and not auto_log:
            auto_log = str(target_path)
        root = target_path.parent
    else:
        root = target_path

    if not root.exists() or not root.is_dir():
        print(f"[错误] 目录不存在: {root}", file=sys.stderr)
        sys.exit(1)

    task = args.task
    kw_str = args.keywords
    if interactive:
        task = input("1/3 要让 DeepSeek 修什么问题（简短一句话，回车可跳过）: ").strip()
        kw_str = input("2/3 报错关键词 / 函数名（逗号隔开，回车只打包结构）: ").strip()
        if not auto_log:
            auto_log = input("3/3 报错日志路径（可直接拖文件进来，没有请回车跳过）: ").strip().strip('"')

    keywords = [k.strip() for k in re.split(r"[,，]", kw_str) if k.strip()]

    files = collect_files(root)
    tree_md = build_tree(root, files)
    recent_md = get_recent_info(root, files)
    hits_md, hit_count = search_hits(root, files, keywords, args.context)
    log_md = pack_log_section(auto_log, budget=int(args.max_chars * 0.25))

    memo_path = root / MEMO_FILENAME
    memo_md = read_text_safe(memo_path).strip() if memo_path.exists() else ""

    header = f"""# DeepSeek 代码排查简报（已本地预处理）

> **强制执行纪律（严禁违背）**
> 1. **禁止全仓盲扫**：目录树、关键命中片段、压缩日志与函数骨架已在下方给齐，不要重新遍历项目发呆。
> 2. **三步止损熔断**：若你具备读文件工具，最多只允许做 **3 次定向行号读取**；严禁重读「排查备忘录」中已排除的文件。
> 3. **定位即改**：找到根因后**直接给出精确修改代码/Diff 或直接动手修改**，不要只总结“看完了”。
> 4. **兜底汇报**：若 3 次定向读取后仍缺信息，必须立刻停止，严格用三行汇报【已查位置 / 已排除假设 / 下一步需看的文件及行号】并等我确认。

## 本次任务
{task or "请根据下方预处理线索直接定位根因并给出修复代码。"}
"""

    sections = [header]
    used = len(header)

    if memo_md:
        sec = f"\n## 历史排查备忘录（防失忆状态锁）\n\n{memo_md}\n"
        sections.append(sec)
        used += len(sec)

    if log_md:
        sec = f"\n## 压缩报错日志\n\n{log_md}\n"
        sections.append(sec)
        used += len(sec)

    if hits_md:
        hits_budget = int(args.max_chars * 0.48)
        if len(hits_md) > hits_budget:
            hits_md = hits_md[:hits_budget] + "\n\n*(命中片段达到预算上限，已自动截断)*"
        sec = f"\n## 关键词精准命中 ({', '.join(keywords)}，共 {hit_count} 处)\n\n{hits_md}\n"
        sections.append(sec)
        used += len(sec)

    recent_sec = f"\n## 近期变更\n\n{recent_md}\n"
    sections.append(recent_sec)
    used += len(recent_sec)

    tree_sec = f"\n## 精简目录（共扫描 {len(files)} 个文本文件）\n\n{tree_md}\n"
    sections.append(tree_sec)
    used += len(tree_sec)

    remaining = args.max_chars - used - 200
    if remaining > 500:
        sk_md = build_skeletons(root, files, remaining)
        if sk_md:
            sections.append(f"\n## 代码结构骨架\n\n{sk_md}\n")

    final_text = "\n".join(sections)
    out_path = root / OUTPUT_FILENAME
    out_path.write_text(final_text, encoding="utf-8")

    copied = False
    if not args.no_clip:
        copied = copy_file_to_clipboard_windows(out_path)

    est_tokens = int(len(final_text) / 3.2)
    print("\n================ 打包完成（可直接扔给 DeepSeek）================")
    print(f"扫描文件数 : {len(files)}")
    print(f"关键词命中 : {hit_count} 处")
    print(f"压缩日志   : {'已附带' if log_md else '未附带'}")
    print(f"防失忆备忘 : {'已挂载 .deepseek_memo.md' if memo_md else '无'}")
    print(f"输出文件   : {out_path}")
    print(f"总字符数   : {len(final_text)} (约 {est_tokens} Tokens)")
    print(f"剪贴板状态 : {'已自动复制，直接 Ctrl+V 扔给 DeepSeek 即可' if copied else '未复制，请直接发送 ai_brief.md'}")
    print("===============================================================")


if __name__ == "__main__":
    main()

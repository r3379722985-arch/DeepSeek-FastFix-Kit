#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
log_slim.py - 本地报错日志去重与压缩工具（零第三方依赖）
用途：将几千行刷屏日志/重复堆栈折叠清洗，保留核心报错与首尾关键上下文。
"""

import argparse
import re
import sys
from pathlib import Path

# 用于归一化“实质相同但时间戳/地址/行号数字略不同”的日志行
RE_ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
RE_TS = re.compile(
    r"^\s*(?:\[?\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\]?|"
    r"\[?\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\]?)\s*"
)
RE_HEX = re.compile(r"0x[0-9a-fA-F]+")
RE_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
RE_PROGRESS = re.compile(r"^\s*(?:\d{1,3}%|\[\s*[#=>.\-]+\s*\]|Downloading|Installing|Building wheel|Collecting ).*$")
RE_ERROR_HINT = re.compile(
    r"(Traceback \(most recent call last\)|Exception|Error:|FATAL|CRITICAL|panic:|Segmentation fault|FAILED|AssertionError)",
    re.IGNORECASE,
)


def read_text_safe(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def normalize_line(line: str) -> str:
    s = RE_ANSI.sub("", line).strip()
    s = RE_TS.sub("", s)
    s = RE_UUID.sub("<UUID>", s)
    s = RE_HEX.sub("<HEX>", s)
    s = re.sub(r"\b\d{4,}\b", "<NUM>", s)
    return s


def compress_log_text(raw_text: str, max_chars: int = 5000) -> tuple[str, dict]:
    raw_lines = raw_text.splitlines()
    total_raw_lines = len(raw_lines)

    # 1) 去除 ANSI 颜色码、纯空行与刷屏进度条
    cleaned = []
    skipped_progress = 0
    for line in raw_lines:
        line = RE_ANSI.sub("", line).rstrip()
        if not line.strip():
            continue
        if RE_PROGRESS.match(line) and not RE_ERROR_HINT.search(line):
            skipped_progress += 1
            continue
        cleaned.append(line)

    # 2) 连续重复行折叠 + 全局高频噪音行折叠
    collapsed = []
    seen_counts: dict[str, int] = {}
    i = 0
    while i < len(cleaned):
        cur = cleaned[i]
        norm = normalize_line(cur)
        # 连续重复折叠
        run = 1
        while i + run < len(cleaned) and normalize_line(cleaned[i + run]) == norm:
            run += 1

        seen_counts[norm] = seen_counts.get(norm, 0) + run
        is_err = bool(RE_ERROR_HINT.search(cur))

        if run > 1:
            collapsed.append(f"{cur}  [连续重复 x{run}]")
        else:
            # 非关键报错行，全局重复超过 3 次后跳过，减少刷屏
            if seen_counts[norm] <= 3 or is_err:
                collapsed.append(cur)
            elif seen_counts[norm] == 4:
                collapsed.append(f"... (同类日志后续重复已折叠: {cur[:80]})")
        i += run

    # 3) 优先保留包含错误/堆栈的区域 + 末尾日志
    result_text = "\n".join(collapsed)
    if len(result_text) > max_chars:
        # 提取所有报错线索行及其上下 6 行
        important_idx = set()
        for idx, line in enumerate(collapsed):
            if RE_ERROR_HINT.search(line):
                for k in range(max(0, idx - 4), min(len(collapsed), idx + 12)):
                    important_idx.add(k)
        # 始终保留最后 25 行
        for k in range(max(0, len(collapsed) - 25), len(collapsed)):
            important_idx.add(k)

        if important_idx:
            picked = []
            prev = -2
            for idx in sorted(important_idx):
                if idx > prev + 1 and prev >= 0:
                    picked.append(f"... [省略 {idx - prev - 1} 行无关日志] ...")
                picked.append(collapsed[idx])
                prev = idx
            result_text = "\n".join(picked)

        # 终极预算截断：保留开头 30% + 结尾 70%（结尾通常是最终报错）
        if len(result_text) > max_chars:
            head_len = int(max_chars * 0.28)
            tail_len = max_chars - head_len - 40
            result_text = (
                result_text[:head_len]
                + "\n\n... [日志过长，中间段已按预算折叠] ...\n\n"
                + result_text[-tail_len:]
            )

    stats = {
        "raw_lines": total_raw_lines,
        "raw_chars": len(raw_text),
        "out_lines": len(result_text.splitlines()),
        "out_chars": len(result_text),
        "skipped_progress": skipped_progress,
    }
    return result_text, stats


def main():
    parser = argparse.ArgumentParser(description="报错日志去重与压缩清洗工具")
    parser.add_argument("log_file", help="日志文件路径")
    parser.add_argument("--max-chars", type=int, default=5000, help="压缩后最大字符数（默认 5000）")
    parser.add_argument("-o", "--output", default="", help="输出文件路径（默认打印到控制台）")
    args = parser.parse_args()

    p = Path(args.log_file).resolve()
    if not p.exists():
        print(f"[错误] 找不到日志文件: {p}", file=sys.stderr)
        sys.exit(1)

    raw = read_text_safe(p)
    slim, stats = compress_log_text(raw, args.max_chars)
    ratio = (1 - stats["out_chars"] / max(1, stats["raw_chars"])) * 100

    header = (
        f"# 压缩日志摘要 ({p.name})\n"
        f"> 原始: {stats['raw_lines']} 行 / {stats['raw_chars']} 字符 -> "
        f"压缩后: {stats['out_lines']} 行 / {stats['out_chars']} 字符（节省 {ratio:.1f}%）\n\n"
        f"```log\n{slim}\n```\n"
    )

    if args.output:
        out_p = Path(args.output)
        out_p.write_text(header, encoding="utf-8")
        print(f"[完成] 已输出压缩日志到: {out_p} (节省 {ratio:.1f}%)")
    else:
        print(header)


if __name__ == "__main__":
    main()

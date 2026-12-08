# DeepSeek FastFix Kit

给「排查问题前先打包上下文」用的一套零依赖 Python 小工具，目标是让模型在**看简报之后直接动手修**，而不是满仓翻文件。

- `ctx_pack.py`：一次扫描生成 `ai_brief.md`（目录树 + 关键词切片 + 函数骨架 + 日志压缩 + 备忘挂载）
- `log_slim.py`：超大报错日志去重折叠（可单独跑，也会被 `ctx_pack.py` 自动调用）
- `memo.py`：排查状态备忘（读写项目内 `.deepseek_memo.md`）
- `一键打包给DeepSeek.bat` / `一键登记排查备忘.bat`：把文件夹拖到图标上即可
- `READ_FIRST_给DeepSeek看.md`：给模型/Agent 的「防发呆」执行协议

## 环境

Windows 10/11 + Python 3.8+，纯标准库，无需 `pip install`。

## 用法

**A. 手动喂给 DeepSeek 网页/客户端**

1. 先把 `READ_FIRST_给DeepSeek看.md` 贴给模型（或放进系统提示词）；
2. 把项目文件夹拖到 `一键打包给DeepSeek.bat`；
3. 按提示填一句问题 + 可选日志文件，1 秒生成 `ai_brief.md` 并复制到剪贴板；
4. Ctrl+V 扔给 DeepSeek，让它照着修。

**B. 给本地 Agent 当规则**

1. 解压到工具目录，把 `READ_FIRST_给DeepSeek看.md` 加进 Agent 规则/Skill；
2. 排查前先跑 `python ctx_pack.py <项目目录>`，只读 `ai_brief.md`，单轮定向读取不超过 3 次。

## 说明

源码来自用户工具包 v2（2026-12），原样收录；未在本仓库做过额外改动与跨平台测试（脚本面向 Windows）。

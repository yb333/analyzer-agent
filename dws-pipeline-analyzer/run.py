#!/usr/bin/env python3
"""Skill script dispatcher.

Usage:
    python run.py <script_name> [script_args...]

Examples:
    python run.py analyze --input {制品目录} --output output/    # 三形态自识别（推荐）
    python run.py analyzer --input execution_tasks.xlsx --output output/
    python run.py inspect --draft knowledge_draft.json --step step_1 --part sql
      （inspect = 只读探查入口：AI 定向下钻 draft，纯 stdlib 无需分析依赖，
        选择器 --step/--field/--table/--search/--schema，详见 draft_inspect.py）
    python run.py view_generator --input knowledge_draft.json --output output/
    python run.py facts --dir {制品目录} --output {asset_facts.json 绝对路径}
      （facts = 面向 agent 的存量资产事实包入口：目录直入、一次调用一次交卷，
        退出码 0=交卷 / 1=制品问题 / 2=参数错误，详见 docs/14 使用说明）
    python run.py semantic --dir {制品目录} --output ./output/
      （semantic = 资产说明书（语义视角）入口：工具出事实 → 模型分析、自己写 SQL 查数据并
        逐笔记录（工具按别名判主张）→ 模型写本体卡 → 形式校验 → 说明书初稿；
        分阶段 --stage pack|profile|fields|inspect|schema|checks|log|report|validate|render，
        退出码 0=成功 / 1=制品问题或形式校验不过 / 2=参数错误（含检查记录不合约），
        模型流程见 references/semantic_workflow.md）
"""

import sys
import subprocess
from pathlib import Path

# 命令别名映射（用户/AI 可能用简称）
ALIAS_MAP = {
    "analyze": "analyzer",     # analyze → analyzer.py
    "view": "view_generator",  # view → view_generator.py
    # inspect → draft_inspect.py（不直接叫 inspect.py：避免遮蔽标准库 inspect，
    # 被 sqlglot/openpyxl 等传递 import 时拿错模块）
    "inspect": "draft_inspect",
}

# 纯 stdlib 子命令（跳过 openpyxl/sqlglot 依赖自检——只读探查不该被分析依赖挡住）
NO_DEP_SCRIPTS = {"inspect"}


# sqlglot 版本敏感常量（嵌套子查询 AST 结构跨版本有差异，
# 2026-11-03 内网 Win 实测非此版本导致 tt 层代入链断裂）
SQLGLOT_REQUIRED = "28.10.1"


def check_dependencies():
    """启动时检查依赖，缺失则友好提示安装（不抛 ImportError 堆栈）。

    无论用户用 install 脚本（建 venv）还是手工复制，最终都靠运行 run.py 的
    python 解释器来 import。这里统一兜底，避免依赖缺失时给出不友好的报错。
    """
    missing = []
    for pkg in ("openpyxl", "sqlglot"):
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[ERROR] 缺少依赖: {', '.join(missing)}", file=sys.stderr)
        print(f"  请安装: pip install {' '.join(missing)}", file=sys.stderr)
        print(f"  （当前 Python: {sys.executable}）", file=sys.stderr)
        sys.exit(1)
    # sqlglot 版本检测（warn 不 fail——近版本可能兼容，但 28.10.1 已验证）
    import sqlglot
    if sqlglot.__version__ != SQLGLOT_REQUIRED:
        print(f"[WARN] sqlglot {sqlglot.__version__} ≠ 已验证版本 "
              f"{SQLGLOT_REQUIRED}——嵌套子查询代入链可能断裂",
              file=sys.stderr)
        print(f"  建议: pip install sqlglot=={SQLGLOT_REQUIRED}", file=sys.stderr)


def main():
    # analyze-chain → analyzer --chain（命令面统一：/analyze-chain 的脚本入口直接可跑）
    if len(sys.argv) > 1 and sys.argv[1] == "analyze-chain":
        sys.argv = [sys.argv[0], "analyzer", "--chain"] + sys.argv[2:]
    # 纯 stdlib 子命令跳过依赖自检（inspect 只读 JSON，不需要 openpyxl/sqlglot）
    if len(sys.argv) < 2 or sys.argv[1] not in NO_DEP_SCRIPTS:
        check_dependencies()
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        references_dir = Path(__file__).resolve().parent / "references"
        print("Usage: python run.py <script_name> [script_args...]")
        print(f"\nAvailable scripts in references/:")
        for f in sorted(references_dir.glob("*.py")):
            print(f"  - {f.stem}")
        sys.exit(0 if len(sys.argv) >= 2 else 1)

    script_name = sys.argv[1]
    # 别名映射
    script_name = ALIAS_MAP.get(script_name, script_name)
    if not script_name.endswith(".py"):
        script_name += ".py"

    script_path = Path(__file__).resolve().parent / "references" / script_name
    if not script_path.exists():
        print(f"Error: Script not found: {script_path}", file=sys.stderr)
        sys.exit(1)

    result = subprocess.run([sys.executable, str(script_path)] + sys.argv[2:])
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""object —— 对象语义模型入口（对象本体技能 dws-object-ontology）。

对象技能是**模型当分析师**：读各表的资产说明书，判断一组表描述的对象是什么、表和表怎么连，
写成一份结构化的对象语义模型，再用数据验证。本入口是工具那一侧，只做三件事：
    从各表说明书拼跨表事实（不读知识草稿、不解析 SQL）
    起草关联列画像 SQL（纯统计，数据验证的第一步）
    记模型做的数据检查：模型写一句主张，工具按结果算真假

用法:
    python run.py --object-dir {对象目录} --assets {资产目录1},{资产目录2},…   # 登记 + 准备
    python run.py --object-dir {对象目录} --stage prepare                      # 重新准备
    python run.py --object-dir {对象目录} --stage inspect --asset 表名 | --column 列名 | --search 关键字

退出码：0 成功 / 1 读不了模型或探查无结果 / 2 参数错误（含某张表没有资产说明书、检查记录不合形）。

Author: 院博
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import object_view as ov  # noqa: E402

STAGES = ("prepare", "inspect")
STAGES_WITHOUT_DIR = ()


def _open(args):
    """--object-dir → 登记的各表说明书 + 跨表事实。没登记、某张表没说明书都是参数错误（exit 2）。"""
    try:
        assets = ov.load_assets(args.object_dir, dirs=args.assets or None)
        return ov.build_facts(assets)
    except ov.ManualError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)


def _work(object_dir) -> Path:
    work = ov.work_dir_of(object_dir)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _next(*lines: str) -> None:
    print()
    print("下一步：")
    for ln in lines:
        print(f"  - {ln}")


def stage_prepare(args) -> None:
    facts = _open(args)                      # 先验各表的说明书（不合格就不留任何东西）
    work = _work(args.object_dir)
    text = ov.render_facts(facts)
    path = work / "facts.md"
    path.write_text(text, encoding="utf-8")
    print(f"facts（跨表事实）: {path}")
    print()
    print(text, end="")
    _next("读上面的事实；要看细：`--stage inspect --column 列名`、`--asset 表名`、`--search 关键字`")


def stage_inspect(args) -> None:
    facts = _open(args)
    text = ov.inspect_facts(facts, asset=args.asset, column=args.column, search=args.search, limit=args.limit)
    print(text, end="" if text.endswith("\n") else "\n")
    if text.startswith("未找到"):
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="对象语义模型：读各表的资产说明书 → 模型分析（自己查数据）→ 对象语义模型")
    p.add_argument("--object-dir", default="", help="对象目录：放对象语义模型的文件夹（第一次带 --assets 登记这组表）")
    p.add_argument("--assets", default="", help="第一次：这组表的资产目录（逗号分隔；每个目录里要有 asset_manual.json）")
    p.add_argument("--stage", default="prepare", choices=STAGES, help="阶段（省略=prepare：跨表事实 + 空骨架 + 画像脚本）")
    p.add_argument("--asset", default="", help="inspect：只看某张表（名字子串）")
    p.add_argument("--column", default="", help="inspect：某列在各表里是什么")
    p.add_argument("--search", default="", help="inspect：关键字（列名 / 中文名 / 族名）")
    p.add_argument("--limit", type=int, default=60, help="inspect --search：最多列出多少条")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_DIR and not str(args.object_dir or "").strip():
        parser.error("--object-dir 必填")
    args.assets = [x.strip() for x in args.assets.replace("；", ",").split(",") if x.strip()]
    {"prepare": stage_prepare, "inspect": stage_inspect}[args.stage](args)


if __name__ == "__main__":
    main()

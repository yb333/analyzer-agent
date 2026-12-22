#!/usr/bin/env python3
"""ontology —— 资产说明书（语义视角）入口（本体技能 dws-asset-ontology）。

证据包（逆向技能导出）→ 模型分析：看证据、自己判断、哪里有疑问就自己写 SQL 去查、
把每次检查记一笔（工具判主张、留证）→ 模型写本体卡 → 工具做形式校验 → 说明书初稿。

分工原则：确定性的动作、能完全准确反映现状的，交给脚本；判断归模型。
- 证据包里是**事实**：每列的来源、表达式、类型、约束、怎么被使用，以及定义性的逻辑
  （CASE 规则、聚合口径、分组键、过滤条件、关联条件）。族、角色、行类型只作线索。
- 工具起草一份**可选**的基础画像 SQL（行数 + 各列非空数/去重数/最小最大，纯统计），跑不跑模型定。
- 数据检查由模型主导：模型自己写 SQL、经库访问能力执行，再用 `--stage log` 记录；
  工具按检查类型认结果列别名，从原始数字判断主张成不成立。
- 本技能不连库、不带引擎、零第三方依赖；边界是文件和命令行，不依赖任何 agent 平台的斜杠命令。

用法:
    python run.py --pack {pack.json}                          # 准备：概要 + 空卡骨架 + 可选画像脚本
    python run.py --pack {pack.json} --stage summary          # 概要打到 stdout
    python run.py --pack {pack.json} --stage fields [--from 表] [--transform pivot] [--usage join] [--expressions] [--json]
    python run.py --pack {pack.json} --stage inspect --field F012
    python run.py --stage schema            # 卡的结构（不用带 --pack）
    python run.py --stage checks            # 数据检查的记录约定（不用带 --pack）
    python run.py --pack {pack.json} --stage log --check unique --fields F001,F128 --purpose "…" --sql "…" --result-file r.txt
    python run.py --pack {pack.json} --stage report          # 重判全部检查记录，出报告
    python run.py --pack {pack.json} --stage validate [--card 路径]
    python run.py --pack {pack.json} --stage render [--card 路径] [--round 1]

证据包从哪来（不归本技能管）:
    python {dws-pipeline-analyzer 技能目录}/run.py evidence --dir {制品目录} --output ./output/
    → stdout 首行 `pack: {output}/{规则组英文名}/_internal/evidence/pack.json`

工作目录 = pack.json 所在目录。本技能在那里写：summary.md / card_skeleton.json / profile.sql /
data_log.jsonl / data_evidence.json / verification_report.md / card.json；说明书 asset_manual.md
放在资产目录根（工作目录是 {资产目录}/_internal/evidence 时）。pack.json 本身只读。

退出码：0 成功 / 1 形式校验不过或探查无结果 / 2 参数错误（含证据包缺失、形态不符、检查记录不合约）。

Author: 院博
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import ontology_card as oc  # noqa: E402
import ontology_checks as ovc  # noqa: E402
import ontology_view as ov  # noqa: E402

STAGES = ("prepare", "summary", "fields", "inspect", "profile", "schema", "checks", "log", "report",
          "validate", "render")
STAGES_WITHOUT_PACK = ("schema", "checks")


def _open(args) -> tuple:
    """--pack → (工作目录, 证据包)。证据包缺失或形态不符是参数错误（exit 2）。"""
    try:
        work, pack_path = ov.resolve_pack(args.pack)
        return work, ov.load_pack(pack_path)
    except ov.PackError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)


def _load_card(args, work: Path) -> dict:
    p = Path(args.card) if args.card else work / "card.json"
    if not p.exists():
        print(f"错误: 找不到本体卡 {p}——把 card_skeleton.json 另存为 card.json，按 `--stage schema` "
              f"的说明写好后重试", file=sys.stderr)
        sys.exit(2)
    return oc.load_card(p)


# ── 准备与看证据 ──

def _write_profile(pack: dict, work: Path, dialect: str, scope: str) -> Path:
    script = ovc.build_profile_script(pack, dialect, scope)
    sql_path = work / "profile.sql"
    sql_path.write_text(ovc.render_script_sql(script), encoding="utf-8")
    return sql_path


def stage_prepare(args) -> None:
    work, pack = _open(args)
    summary = work / "summary.md"
    summary.write_text(ov.render_summary(pack), encoding="utf-8")
    sk_path = oc.save_card(oc.card_skeleton(pack), work / "card_skeleton.json")
    sql_path = _write_profile(pack, work, args.dialect, args.scope)
    print(f"summary: {summary}")
    print(f"card_skeleton: {sk_path}")
    print(f"profile（可选的基础画像，纯统计）: {sql_path}")
    print(f"prior_understanding: "
          + ("有（按假设对待）" if (pack.get("prior_understanding") or {}).get("present") else "无"))
    print()
    print(ov.render_summary(pack), end="")


def stage_summary(args) -> None:
    _, pack = _open(args)
    print(ov.render_summary(pack), end="")


def stage_profile(args) -> None:
    work, pack = _open(args)
    sql_path = _write_profile(pack, work, args.dialect or "", args.scope or "")
    print(f"基础画像脚本已生成（方言 {args.dialect or pack['provenance'].get('dialect') or 'dws'}；"
          f"范围 {args.scope or '全表'}）: {sql_path}")


def stage_fields(args) -> None:
    _, pack = _open(args)
    rows = ov.filter_fields(pack, from_table=args.from_table, transform=args.transform,
                            type_kind=args.type_kind, usage=args.usage, hint=args.hint)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1 if len(rows) <= 40 else None))
        return
    print(ov.render_fields(rows, total=len(pack["fields"]), expressions=args.expressions,
                           limit=args.limit, pack=pack))


def stage_inspect(args) -> None:
    _, pack = _open(args)
    text = ov.inspect_pack(pack, family=args.family or "", field=args.field or "",
                           search=args.search or "", limit=args.limit)
    print(text, end="" if text.endswith("\n") else "\n")
    if text.startswith("未找到"):
        sys.exit(1)


# ── 数据检查：记录与判主张 ──

def _read_text(inline: str, path: str, what: str) -> str:
    if inline:
        return inline
    if path:
        p = Path(path)
        if not p.exists():
            print(f"错误: {what}文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        return p.read_text(encoding="utf-8", errors="replace")
    return ""


def _grain_ids(work: Path) -> list:
    p = work / "card.json"
    if not p.exists():
        return []
    try:
        return (oc.load_card(p).get("row_type") or {}).get("grain_fields") or []
    except Exception:
        return []


def _judge(pack: dict, work: Path) -> None:
    """重判全部记录：结论只回写 side-car（data_evidence.json），pack.json 不动。"""
    entries = ovc.read_log(work / "data_log.jsonl")
    ovc.judge_checks(pack, entries)
    ov.save_data_evidence(pack, work)
    (work / "verification_report.md").write_text(
        ovc.render_verification_report(pack, _grain_ids(work)), encoding="utf-8")


def stage_log(args) -> None:
    work, pack = _open(args)
    sql = _read_text(args.sql, args.sql_file, "SQL")
    result = _read_text(args.result, args.result_file, "结果")
    if not sql.strip():
        print("错误: 缺 SQL（--sql 或 --sql-file）", file=sys.stderr)
        sys.exit(2)
    if not result.strip():
        print("错误: 缺结果（--result 或 --result-file）——先执行 SQL，把结果如实记下来", file=sys.stderr)
        sys.exit(2)
    fields = [x for x in re.split(r"[,\s，]+", args.fields or "") if x]
    try:
        tables = ovc.parse_result_text(result)
        entry = ovc.make_check(pack, args.check, fields, args.purpose, sql, tables, scope=args.scope)
    except ovc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    n = ovc.append_log(work / "data_log.jsonl", entry)
    _judge(pack, work)
    v = pack["data_evidence"]["checks"][-1]["verdict"]
    print(f"已记录 C{n:03d} {ovc.CHECK_LABELS.get(entry['check'], entry['check'])}"
          + (f"（{'、'.join(f['name'] for f in pack['fields'] if f['id'] in entry['fields'])}）"
             if entry["fields"] else "")
          + f" → {json.dumps(v, ensure_ascii=False)}")
    grain = _grain_ids(work)
    ms = ovc.mandatory_status(pack, grain)
    print(f"必验门：行数 {'有' if ms['rows'] else '缺'}｜"
          + (f"所声明粒度键唯一性 {ms['grain_unique']}" if grain else "卡上还没声明粒度键")
          + f" → {'已验证' if ms['verified'] else '未验证'}")


def stage_report(args) -> None:
    work, pack = _open(args)
    _judge(pack, work)
    de = pack["data_evidence"]
    print(f"已重判 {len(de['checks'])} 笔检查记录；行数 {de.get('rows')}")
    for e in de.get("errors") or []:
        print(f"  [判不了] {e['id']}: {e['error']}", file=sys.stderr)
    print(f"report: {work / 'verification_report.md'}")


# ── 卡：校验与渲染 ──

def stage_validate(args) -> None:
    work, pack = _open(args)
    card = _load_card(args, work)
    errors = oc.validate_card(card, pack)
    st = oc.card_status(card, pack, errors)
    print(oc.format_errors(errors))
    ms = st["mandatory"]
    if st["status"] == "verified":
        print("状态: verified（行数与所声明粒度键的唯一性检查都已到位）")
    else:
        grain = {True: "唯一性成立", False: "唯一性被数据否证——请回头改粒度键", None: "未做唯一性检查"}
        print(f"状态: draft（必验门未齐：行数{'有' if ms['rows'] else '缺'}；"
              f"所声明粒度键{grain[ms['grain_unique']]}）")
    if errors:
        sys.exit(1)


def stage_render(args) -> None:
    work, pack = _open(args)
    card = _load_card(args, work)
    errors = oc.validate_card(card, pack)
    if errors:
        print(oc.format_errors(errors), file=sys.stderr)
        print("形式校验未通过，不出说明书——先 `--stage validate` 修正卡", file=sys.stderr)
        sys.exit(1)
    out_dir = ov.asset_dir_of(work)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "asset_manual.md"
    path.write_text(oc.render_manual(card, pack, round_no=args.round), encoding="utf-8")
    print(f"manual: {path}（状态 {oc.card_status(card, pack, errors)['status']}）")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="资产说明书（语义视角）入口：读证据包 → 模型分析（自己查数据）→ 本体卡 → 说明书初稿")
    p.add_argument("--pack", default="",
                   help="证据包 pack.json 的路径（或它所在的目录）。由逆向技能 dws-pipeline-analyzer 的 "
                        "`run.py evidence` 导出。schema/checks 阶段可不填")
    p.add_argument("--stage", default="prepare", choices=STAGES,
                   help="阶段（省略=prepare：概要 + 空卡骨架 + 可选画像脚本）")
    # profile
    p.add_argument("--dialect", default="", help="画像脚本方言：dws（默认，LIMIT）| oracle（FETCH FIRST）")
    p.add_argument("--scope", default="", help="画像范围/检查范围：目标表上的 WHERE 谓词文本，如 \"data_date = '2026-12-18'\"")
    # fields / inspect
    p.add_argument("--from", dest="from_table", default="", help="fields：只看来源于某张表的列（表名子串）")
    p.add_argument("--transform", default="", help="fields：按转换类型筛（direct/aggregate/pivot/window/case_when/value…）")
    p.add_argument("--type", dest="type_kind", default="", help="fields：按类型族筛（number/string/char1/date/datetime…）")
    p.add_argument("--usage", default="", help="fields：只看有某种用法的列（join/where/group_by）")
    p.add_argument("--hint", default="", help="fields：按列名形态线索筛（identity/measure/category/flag/time/technical）")
    p.add_argument("--expressions", action="store_true", help="fields：每列附上表达式、聚合口径与规则")
    p.add_argument("--limit", type=int, default=400, help="fields/search：最多列出多少列")
    p.add_argument("--json", action="store_true", help="fields：输出原始记录（JSON）")
    p.add_argument("--family", default="", help="inspect：族候选编号，如 G01")
    p.add_argument("--field", default="", help="inspect：字段编号或列名，如 F012 / cust_id")
    p.add_argument("--search", default="", help="inspect：关键字（列名/中文名/表达式）")
    # log
    p.add_argument("--check", default="", help="log：检查类型（见 --stage checks）")
    p.add_argument("--fields", default="", help="log：检查涉及的字段（编号或列名，逗号分隔）")
    p.add_argument("--purpose", default="", help="log：这次检查要证明什么")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log：查询结果文本（内联）")
    p.add_argument("--result-file", default="", help="log：查询结果文本所在文件（表头一行+数据行；CSV/制表符/Markdown 表格；空行分表）")
    # card
    p.add_argument("--card", default="", help="validate/render：本体卡路径（默认工作目录下的 card.json）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_PACK and not str(args.pack or "").strip():
        parser.error("--pack 必填（证据包 pack.json 的路径）")
    if args.stage == "schema":
        print(oc.card_schema_doc())
    elif args.stage == "checks":
        print(ovc.CHECK_CONTRACT)
    else:
        {"prepare": stage_prepare, "summary": stage_summary, "fields": stage_fields,
         "inspect": stage_inspect, "profile": stage_profile, "log": stage_log,
         "report": stage_report, "validate": stage_validate, "render": stage_render}[args.stage](args)


if __name__ == "__main__":
    main()

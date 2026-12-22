#!/usr/bin/env python3
"""ontology —— 资产说明书（语义视角）入口（本体技能 dws-asset-ontology）。

本体技能是**模型当分析师**：读 /analyze 留下的知识草稿（引擎是单一真相），判断这个资产是什么，
写成一份结构化的资产说明书，再经数据探索验证。本入口是工具那一侧，只做四件事：
    从知识草稿组卷、出概要和列清单（不解析 SQL）
    起草一份可选的基础画像 SQL（纯统计）
    记录模型做的数据检查，从原始数字判断主张成不成立
    说明书的形式校验与渲染

用法:
    python run.py --asset-dir {资产目录}                     # 准备：概要 + 空骨架 + 可选画像脚本
    python run.py --asset-dir {资产目录} --stage summary     # 概要打到 stdout
    python run.py --asset-dir {资产目录} --stage fields [--from 表] [--lineage pass_through] [--expressions] [--json]
    python run.py --asset-dir {资产目录} --stage inspect --field F012 | --family G01 | --step step_1 | --search 关键字
    python run.py --stage schema                              # 说明书的结构（不用带 --asset-dir）
    python run.py --stage checks                              # 数据检查的记录约定（不用带 --asset-dir）
    python run.py --asset-dir {资产目录} --stage log --check unique --fields F001,F128 --purpose "…" --sql "…" --result-file r.txt
    python run.py --asset-dir {资产目录} --stage report       # 重判全部检查记录
    python run.py --asset-dir {资产目录} --stage validate     # 说明书的形式校验
    python run.py --asset-dir {资产目录} --stage render       # 出 asset_manual.md 与 asset_manual.json

{资产目录} 是 /analyze 的输出子目录（它打印的「输出目录」）：交付物在根，过程件在 _internal/。
本技能往里写：
    asset_manual.md / asset_manual.json      说明书，与 asset_report.html 同级
    _internal/ontology/                      manual.json、manual_skeleton.json、summary.md、profile.sql、
                                             data_log.jsonl、data_evidence.json、verification_report.md
知识草稿只读。

退出码：0 成功 / 1 形式校验不过或探查无结果 / 2 参数错误（含资产目录下没有知识草稿、检查记录不合约）。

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

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402

STAGES = ("prepare", "summary", "fields", "inspect", "profile", "schema", "checks", "log", "report",
          "validate", "render")
STAGES_WITHOUT_ASSET = ("schema", "checks")


def _work(asset_dir) -> Path:
    """本体技能的工作目录（_internal/ontology/），没有就建。知识草稿所在的目录不动。"""
    work = ov.work_dir_of(asset_dir)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _open(args, with_data: bool = True) -> dict:
    """--asset-dir → 语义档案。资产目录或知识草稿缺失是参数错误（exit 2）。"""
    try:
        return ov.load_dossier(args.asset_dir, with_data=with_data)
    except ov.DraftError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)


def _load_manual(args, work: Path) -> dict:
    p = Path(args.manual) if args.manual else work / "manual.json"
    if not p.exists():
        print(f"错误: 找不到说明书 {p}——把 manual_skeleton.json 另存为 manual.json，按 `--stage schema` "
              f"的说明写好后重试", file=sys.stderr)
        sys.exit(2)
    return om.load_manual(p)


# ── 准备与看证据 ──

def _write_profile(dossier: dict, work: Path, dialect: str, scope: str) -> Path:
    script = ovc.build_profile_script(dossier, dialect, scope)
    sql_path = work / "profile.sql"
    sql_path.write_text(ovc.render_script_sql(script), encoding="utf-8")
    return sql_path


def stage_prepare(args) -> None:
    dossier = _open(args)                      # 先验资产目录（不合格就不留任何东西）
    work = _work(args.asset_dir)
    summary = work / "summary.md"
    summary.write_text(ov.render_dossier(dossier), encoding="utf-8")
    sk_path = om.save_manual(om.manual_skeleton(dossier), work / "manual_skeleton.json")
    sql_path = _write_profile(dossier, work, args.dialect, args.scope)
    print(f"summary: {summary}")
    print(f"manual_skeleton: {sk_path}")
    print(f"profile（可选的基础画像，纯统计）: {sql_path}")
    print()
    print(ov.render_dossier(dossier), end="")


def stage_summary(args) -> None:
    print(ov.render_dossier(_open(args)), end="")


def stage_profile(args) -> None:
    dossier = _open(args)
    sql_path = _write_profile(dossier, _work(args.asset_dir), args.dialect or "", args.scope or "")
    print(f"基础画像脚本已生成（方言 {args.dialect or dossier['provenance'].get('dialect') or 'dws'}；"
          f"范围 {args.scope or '全表'}）: {sql_path}")


def stage_fields(args) -> None:
    dossier = _open(args)
    rows = ov.filter_columns(dossier, from_table=args.from_table, transform=args.transform,
                             lineage=args.lineage, type_kind=args.type_kind, usage=args.usage,
                             hint=args.hint, search=args.search)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1 if len(rows) <= 40 else None))
        return
    print(ov.render_columns(rows, total=len(dossier["fields"]), expressions=args.expressions,
                            limit=args.limit, dossier=dossier))


def stage_inspect(args) -> None:
    dossier = _open(args)
    text = ov.inspect_dossier(dossier, family=args.family or "", field=args.field or "",
                              step=args.step or "", search=args.search or "", limit=args.limit)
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
    p = work / "manual.json"
    if not p.exists():
        return []
    try:
        return (om.load_manual(p).get("row") or {}).get("grain_fields") or []
    except Exception:
        return []


def _judge(dossier: dict, work: Path) -> None:
    """重判全部记录：结论只回写 side-car（data_evidence.json），知识草稿不动。"""
    entries = ovc.read_log(work / "data_log.jsonl")
    ovc.judge_checks(dossier, entries)
    ov.save_data_evidence(dossier, work)
    work.mkdir(parents=True, exist_ok=True)
    (work / "verification_report.md").write_text(
        ovc.render_verification_report(dossier, _grain_ids(work)), encoding="utf-8")


def stage_log(args) -> None:
    dossier = _open(args)
    work = _work(args.asset_dir)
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
        entry = ovc.make_check(dossier, args.check, fields, args.purpose, sql, tables, scope=args.scope)
    except ovc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    n = ovc.append_log(work / "data_log.jsonl", entry)
    _judge(dossier, work)
    v = dossier["data_evidence"]["checks"][-1]["verdict"]
    print(f"已记录 C{n:03d} {ovc.CHECK_LABELS.get(entry['check'], entry['check'])}"
          + (f"（{'、'.join(f['name'] for f in dossier['fields'] if f['id'] in entry['fields'])}）"
             if entry["fields"] else "")
          + f" → {json.dumps(v, ensure_ascii=False)}")
    grain = _grain_ids(work)
    ms = ovc.mandatory_status(dossier, grain)
    print(f"必验门：行数 {'有' if ms['rows'] else '缺'}｜"
          + (f"所声明粒度键唯一性 {ms['grain_unique']}" if grain else "说明书里还没声明粒度键")
          + f" → {'已验证' if ms['verified'] else '未验证'}")


def stage_report(args) -> None:
    dossier = _open(args)
    work = _work(args.asset_dir)
    _judge(dossier, work)
    de = dossier["data_evidence"]
    print(f"已重判 {len(de['checks'])} 笔检查记录；行数 {de.get('rows')}")
    for e in de.get("errors") or []:
        print(f"  [判不了] {e['id']}: {e['error']}", file=sys.stderr)
    print(f"report: {work / 'verification_report.md'}")


# ── 说明书：校验与渲染 ──

def stage_validate(args) -> None:
    dossier = _open(args)
    work = ov.work_dir_of(args.asset_dir)      # 只读：没有 manual.json 就报错，不建目录
    manual = _load_manual(args, work)
    errors = om.validate_manual(manual, dossier)
    st = om.manual_status(manual, dossier, errors)
    print(om.format_errors(errors))
    ms = st["mandatory"]
    if st["status"] == "verified":
        print("状态: verified（行数与所声明粒度键的唯一性检查都已到位）")
    else:
        grain = {True: "唯一性成立", False: "唯一性被数据否证——请回头修正粒度键", None: "未做唯一性检查"}
        print(f"状态: draft（必验门未齐：行数{'有' if ms['rows'] else '缺'}；"
              f"所声明粒度键{grain[ms['grain_unique']]}）")
    if errors:
        sys.exit(1)


def stage_render(args) -> None:
    asset_dir = ov.resolve_asset_dir(args.asset_dir)
    dossier = _open(args)
    work = ov.work_dir_of(asset_dir)
    manual = _load_manual(args, work)
    errors = om.validate_manual(manual, dossier)
    if errors:
        print(om.format_errors(errors), file=sys.stderr)
        print("形式校验未通过，不出说明书——先 `--stage validate` 修正", file=sys.stderr)
        sys.exit(1)
    md_path = ov.manual_path_of(asset_dir)
    md_path.write_text(om.render_manual(manual, dossier, round_no=args.round), encoding="utf-8")
    json_path = md_path.with_suffix(".json")
    json_path.write_text(json.dumps(om.materialize(manual, dossier), ensure_ascii=False, indent=2),
                         encoding="utf-8")
    print(f"manual: {md_path}（状态 {om.manual_status(manual, dossier, errors)['status']}）")
    print(f"manual（结构化全量内容）: {json_path}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="资产说明书（语义视角）：读 /analyze 留下的知识草稿 → 模型分析（自己查数据）→ 说明书")
    p.add_argument("--asset-dir", default="",
                   help="资产目录：/analyze 打印的「输出目录」（交付物在根、_internal/knowledge_draft.json 在内）")
    p.add_argument("--stage", default="prepare", choices=STAGES,
                   help="阶段（省略=prepare：概要 + 空骨架 + 可选画像脚本）")
    p.add_argument("--dialect", default="", help="画像脚本方言：dws（默认，LIMIT）| oracle（FETCH FIRST）")
    p.add_argument("--scope", default="", help="画像范围/检查范围：目标表上的 WHERE 谓词文本，如 \"data_date = '2026-12-18'\"")
    # fields / inspect
    p.add_argument("--from", dest="from_table", default="", help="fields：只看来源于某张表的列（表名子串）")
    p.add_argument("--transform", default="", help="fields：按加工类型筛（direct/aggregate/pivot/window/case_when/value…）")
    p.add_argument("--lineage", default="", help="fields：按全链路筛（pass_through 全链路直取 / derived 有加工 / constant 常量变量）")
    p.add_argument("--type", dest="type_kind", default="", help="fields：按类型族筛（number/string/char1/date/datetime…）")
    p.add_argument("--usage", default="", help="fields：只看有某种用法的列（join/where/group_by）")
    p.add_argument("--hint", default="", help="fields：按列名形态线索筛（identity/measure/category/flag/time/technical）")
    p.add_argument("--expressions", action="store_true", help="fields：每列附上表达式原文")
    p.add_argument("--limit", type=int, default=400, help="fields/search：最多列出多少列")
    p.add_argument("--json", action="store_true", help="fields：输出原始记录（JSON）")
    p.add_argument("--family", default="", help="inspect：族候选编号，如 G01")
    p.add_argument("--field", default="", help="inspect：列编号或列名，如 F012 / cust_id")
    p.add_argument("--step", default="", help="inspect：步骤编号，如 step_1")
    p.add_argument("--search", default="", help="inspect/fields：关键字（列名/中文名/表达式）")
    # log
    p.add_argument("--check", default="", help="log：检查类型（见 --stage checks）")
    p.add_argument("--fields", default="", help="log：检查涉及的字段（编号或列名，逗号分隔）")
    p.add_argument("--purpose", default="", help="log：这次检查要证明什么")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log：查询结果文本（内联）")
    p.add_argument("--result-file", default="", help="log：查询结果文本所在文件（表头一行+数据行；CSV/制表符/Markdown 表格；空行分表）")
    # manual
    p.add_argument("--manual", default="", help="validate/render：说明书路径（默认 _internal/ontology/manual.json）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_ASSET and not str(args.asset_dir or "").strip():
        parser.error("--asset-dir 必填（/analyze 的输出目录）")
    if args.stage == "schema":
        print(om.manual_schema_doc())
    elif args.stage == "checks":
        print(ovc.CHECK_CONTRACT)
    else:
        {"prepare": stage_prepare, "summary": stage_summary, "fields": stage_fields,
         "inspect": stage_inspect, "profile": stage_profile, "log": stage_log,
         "report": stage_report, "validate": stage_validate, "render": stage_render}[args.stage](args)


if __name__ == "__main__":
    main()

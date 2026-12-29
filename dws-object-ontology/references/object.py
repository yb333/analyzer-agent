#!/usr/bin/env python3
"""object —— 对象语义模型入口（对象本体技能 dws-object-ontology）。

对象技能是**模型当分析师**：读各表的资产说明书，判断一组表描述的对象是什么、表和表怎么连，
写成一份结构化的对象语义模型，再用数据验证。本入口是工具那一侧，只做三件事：
    从各表说明书拼跨表事实（不读知识草稿、不解析 SQL）
    起草关联列画像 SQL（纯统计，数据验证的第一步）
    记模型做的数据检查：模型写一句主张，工具按结果算真假

用法:
    python run.py --object-dir {对象目录}                                  # 准备：认出下面的资产目录并登记 + 跨表事实 + 空骨架 + 画像脚本
    python run.py --object-dir {对象目录} --assets {资产目录1},{资产目录2},…   # 资产目录不在对象目录下时，逐个指定（登记 + 准备）
    python run.py --object-dir {对象目录} --stage inspect --asset 表名 | --column 列名 | --search 关键字
    python run.py --stage schema                                           # 模型的结构 + 怎么记检查（不用带 --object-dir）
    python run.py --object-dir {对象目录} --stage log-profile --result-file _internal/object/profile/results
    python run.py --object-dir {对象目录} --stage log --purpose "…" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "…" --result-file r.txt
    python run.py --object-dir {对象目录} --stage report       # 重判全部记录，出检查报告
    python run.py --object-dir {对象目录} --stage check        # 模型的提醒（缺口 / 提醒），不拦
    python run.py --object-dir {对象目录} --stage render       # 出 object_model.md / .json / .html

对象级在资产级的上一层：{对象目录} 是放着几张表的资产目录的那一层文件夹，对象语义模型就放在这里（和资产目录同级）；
{资产目录} 是它的直接子文件夹（/analyze 的输出目录，资产本体技能 dws-asset-ontology 出的 asset_manual.json 也在里面）。
只指定对象目录，下面的资产目录自动认出来；资产目录散在别处时才用 --assets。对象级只读各表的资产说明书。
本技能往对象目录里写：
    object_model.md / .json / .html       对象语义模型
    _internal/object/                     assets.json、facts.md、model_skeleton.json、model.json、profile.sql、
                                          data_log.jsonl、data_evidence.json、verification_report.md
查数据由模型经库访问能力（内网是 dbkit）执行，本技能不连库。

Author: 院博
"""

from __future__ import annotations

import argparse
import re
import json
import sys
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import object_checks as oc  # noqa: E402
import object_model as om  # noqa: E402
import object_view as ov  # noqa: E402

STAGES = ("prepare", "inspect", "schema", "log-profile", "log", "report", "check", "render")
STAGES_WITHOUT_DIR = ("schema",)


def _open(args, discover: bool = False) -> tuple:
    """--object-dir → (跨表事实, 登记方式, 没认出的子文件夹)。没登记、某张表没说明书都是参数错误（exit 2）。

    只有 prepare 会登记：带 --assets 就按指定的登记，不带就按"一个文件夹 = 一个对象"认对象目录下的资产目录；
    其余阶段一律凭登记表。
    """
    try:
        assets, mode, skipped = ov.load_registered(
            args.object_dir, dirs=(args.assets or None) if args.stage == "prepare" else None, discover=discover)
        return ov.build_facts(assets), mode, skipped
    except ov.ManualError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)


def _work(object_dir) -> Path:
    work = ov.work_dir_of(object_dir)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _model_path(args) -> Path:
    return Path(args.model) if args.model else ov.work_dir_of(args.object_dir) / "model.json"


def _load_model(args) -> dict:
    p = _model_path(args)
    if not p.exists():
        print(f"错误: 找不到模型 {p}——把 model_skeleton.json 另存为 model.json，按 `--stage schema` 的说明写好后重试",
              file=sys.stderr)
        sys.exit(2)
    try:
        model = om.load_model(p)
    except json.JSONDecodeError as e:
        print(f"错误: {p} 不是合法 JSON：{e}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(model, dict):
        print(f"错误: {p} 的最外层必须是 JSON 对象", file=sys.stderr)
        sys.exit(1)
    return model


def _read_text(inline: str, paths, what: str) -> str:
    """结果文本：内联 > 文件。--result-file 可以给多次，也可以给目录——目录下按文件名顺序把 *.json / *.txt / *.result / *.csv 都读进来，文件之间空一行。"""
    if inline:
        return inline
    if isinstance(paths, (str, Path)) and not str(paths):
        return ""                                   # 没给（argparse 的空字符串），别把 Path("") 当成当前目录
    out = []
    for p in ([paths] if isinstance(paths, (str, Path)) else list(paths or [])):
        p = Path(p)
        if not p.exists():
            print(f"错误: {what}文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        files = sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in (".json", ".txt", ".result", ".csv")) if p.is_dir() else [p]
        if p.is_dir() and not files:
            print(f"错误: {what}目录里没有结果文件（*.txt / *.result / *.csv）：{p}", file=sys.stderr)
            sys.exit(2)
        out += [f.read_text(encoding="utf-8-sig", errors="replace") for f in files]
    return "\n\n".join(out)


def _next(*lines: str) -> None:
    print()
    print("下一步：")
    for ln in lines:
        print(f"  - {ln}")


def _verdict(c: dict) -> str:
    return {True: "成立", False: "不成立", None: "只留证，不判" if not c.get("claim") else "判不了"}[c.get("holds")]


def _judge(args, facts: dict) -> dict:
    """重判全部记录 → 证据 side-car + 检查报告。各表的资产说明书不动。"""
    work = _work(args.object_dir)
    ev = oc.judge(oc.read_log(work / "data_log.jsonl"))
    oc.save_evidence(ev, work)
    name = ""
    if _model_path(args).exists():
        try:
            name = str((om.load_model(_model_path(args)).get("object") or {}).get("name") or "")
        except (json.JSONDecodeError, OSError, AttributeError):
            name = ""
    (work / "verification_report.md").write_text(oc.render_verification_report(ev, name), encoding="utf-8")
    return ev


# ── 准备与看事实 ──

def stage_prepare(args) -> None:
    facts, mode, skipped = _open(args, discover=not args.assets)   # 先验各表的说明书（不合格就不留任何东西；登记在这里落盘）
    work = _work(args.object_dir)
    assets = facts["assets"]
    print(f"对象目录: {args.object_dir}")
    print(("认出" if mode == "auto" else "登记") + f" {len(assets)} 个资产目录（都是这个对象的表）："
          + "、".join(a["name"] for a in assets))
    drafts = [a["name"] for a in assets if a.get("status") != "verified"]
    print(f"资产说明书：已验证 {len(assets) - len(drafts)} 张" + (f"，还没验证 {len(drafts)} 张（{'、'.join(drafts)}）——"
          "——没验证的说明书不能作为依据，先回资产本体技能验证到已验证" if drafts else ""))
    if skipped:
        print(f"没当作资产目录的子文件夹：{'、'.join(d.name for d in skipped)}（里面没有 {ov.MANUAL_NAME}，没当作这个对象的表）")
    pending = ov.pending_asset_dirs(args.object_dir) if mode == "auto" else []
    if pending:
        print(f"还没出说明书的子文件夹（只有 /analyze 的草稿，没登记为这个对象的表）：{'、'.join(d.name for d in pending)}——先跑资产本体技能：")
        for d in pending:
            print(f"    {ov.asset_skill_command(d)}")
    text = ov.render_facts(facts)
    (work / "facts.md").write_text(text, encoding="utf-8")
    sk_path = om.save_model(om.model_skeleton(facts), work / "model_skeleton.json")
    script = oc.build_profile_script(facts)
    sql_path = work / "profile.sql"
    sql_path.write_text(oc.render_script_sql(script), encoding="utf-8")
    oc.write_script_files(script, work / "profile")            # 每条语句一个文件：给只认单条语句的库访问工具直接执行
    (work / "profile" / "results").mkdir(parents=True, exist_ok=True)
    print(f"facts（跨表事实）: {work / 'facts.md'}")
    print(f"model_skeleton: {sk_path}")
    print(f"profile（关联列画像，数据验证的第一步）: {work / 'profile'}（每条语句一个文件；profile.sql 只是给人看的清单）")
    print()
    print(text, end="")
    _next("读上面的事实；要看细：`--stage inspect --column 列名`、`--asset 表名`、`--search 关键字`",
          f"写模型：把 model_skeleton.json 另存为 {work / 'model.json'}，按 `--stage schema` 填；写完 `--stage check`",
          "查数据（必做）：用 dbkit 逐个执行 profile/ 下的文件（每条语句一个文件，<数据日期> 换成实际值），"
          "结果按编号存成 profile/results/编号.json；`--stage log-profile --result-file _internal/object/profile/results` 记下；"
          "自己的疑问写成 SQL + 一句主张，`--stage log` 记下")


def stage_inspect(args) -> None:
    facts = _open(args)[0]
    text = ov.inspect_facts(facts, asset=args.asset, column=args.column, search=args.search, limit=args.limit)
    print(text, end="" if text.endswith("\n") else "\n")
    if text.startswith("未找到"):
        sys.exit(1)


# ── 数据检查：记录与算主张 ──

_AFTER_DATA = ("读检查报告：成立的检查，在模型对应信息的 evidence 里写它的编号（如 O003），confirmation 改成 data；"
               "不成立的，要有下文（见下）",
               "改完 `--stage check`，最后 `--stage render`")


def _result_tables(paths) -> list:
    """结果目录 / 文件 → 每个文件解析出的表（一个文件一条语句的结果；dbkit 的 JSON 原样存盘，也认文本表格）。
    按文件名里的语句编号排序（S001…），没有编号的按文件名排。"""
    files = []
    for p in ([paths] if isinstance(paths, (str, Path)) else list(paths or [])):
        p = Path(p)
        if not p.exists():
            print(f"错误: 结果文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        files += sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in (".json", ".txt", ".result", ".csv")) if p.is_dir() else [p]
    if not files:
        return []
    sid = lambda f: (re.search(r"(S\d{3})", f.stem).group(1) if re.search(r"(S\d{3})", f.stem) else "S999", f.name)
    tables, bad = [], []
    for f in sorted(files, key=sid):
        try:
            ts = oc.parse_result_text(f.read_text(encoding="utf-8-sig", errors="replace"))
        except oc.CheckError as e:
            bad.append(f"{f.name}：{e}")
            continue
        tables += ts
    return tables, bad


def stage_log_profile(args) -> None:
    facts = _open(args)[0]
    script = oc.build_profile_script(facts)
    if args.result.strip():
        tables, bad = [oc.parse_result_text(args.result)], []
    else:
        tables, bad = _result_tables(args.result_file)
    if not tables:
        print("错误: 画像结果为空——用 dbkit 逐个执行 profile/ 下的文件，结果（JSON）按编号存进 profile/results/S001.json，"
              "--result-file 带上这个目录", file=sys.stderr)
        sys.exit(2)
    for b in bad:
        print(f"  [跳过] {b}", file=sys.stderr)
    work = _work(args.object_dir)
    try:
        entry = oc.make_profile(tables, script)
    except oc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    oc.append_log(work / "data_log.jsonl", entry)
    ev = _judge(args, facts)
    if ev["profile"] is None:
        print("错误: 画像没有记上（结果里没有数据行）", file=sys.stderr)
        sys.exit(2)
    print(f"画像已记录：{len(ev['profile']['rows'])} 行（每张表的每个关联列一行）")
    print(f"检查报告: {work / 'verification_report.md'}")
    _next(*_AFTER_DATA)


def _try_check(args, tables: list) -> None:
    """试算：结果在本地，当场算出结论、数据实际是什么、每列的实测摘要——不落账、不占编号。"""
    claim = args.claim or ""
    if not tables:
        print("试算：结果里没有解析到任何表（需要 dbkit 的 JSON，或表头一行 + 数据行）", file=sys.stderr)
        sys.exit(2)
    table = tables[0]
    if table.get("error") or table.get("truncated"):
        print("试算：结果用不了——" + ("dbkit 报错：" + table["error"] if table.get("error") else
                                    f"结果被截断（count={table['truncated']}，只返回 {len(table['rows'])} 行），缩小范围重跑"), file=sys.stderr)
        sys.exit(2)
    try:
        oc.claim_names(claim)
    except oc.CheckError as e:
        print(f"试算：主张写不了——{e}", file=sys.stderr)
        sys.exit(2)
    ex = oc.explain_claim(claim, table)
    kind = oc.CLAIM_TYPE_LABELS.get(ex["claim_type"], "")
    verdict = {True: "成立", False: "不成立", None: "只留证，不判" if not claim else "判不了"}[ex["holds"]]
    print(f"试算（不落账）：{verdict}" + (f"｜{kind}" if claim else "") + (f"｜{ex['note']}" if ex["note"] else ""))
    for line in ex["actual"]:
        print(f"  数据实际：{line}")
    print("  实测摘要：")
    for line in oc.summarize_table(table):
        print(f"    - {line}")
    if not claim:
        nxt = ["恒等式（引用完整性、基数、重算）写精确主张；探索写阈值（如 `max(n) / sum(n) < 0.6`、`distinct(v) <= 5`）；写好加 --try 再试"]
    elif ex["holds"] is True:
        nxt = ["照这个写法落账（去掉 --try），在模型对应信息的 evidence 里引用它"]
    elif ex["holds"] is False and kind == "阈值":
        nxt = ["阈值和实测差得远：这就是事实 → 照原样落账并在模型里解释；或对着实测摘要改阈值，加 --try 再试，再落账"]
    elif ex["holds"] is False:
        nxt = ["恒等式不成立是真发现：照原样落账（去掉 --try），然后改模型或写进 issues，在依据里引用它"]
    else:
        nxt = ["判不了：按上面的原因改主张或 SQL；改完加 --try 再试，不用重跑"]
    _next(*nxt)


def stage_log(args) -> None:
    facts = _open(args)[0]
    sql = _read_text(args.sql, args.sql_file, "SQL")
    if not sql.strip():
        print("错误: 要带 SQL 原文（--sql 或 --sql-file）", file=sys.stderr)
        sys.exit(2)
    text = _read_text(args.result, args.result_file, "结果")
    if not text.strip():
        print("错误: 要带查询结果（--result 或 --result-file：dbkit 的 JSON，或表头一行 + 数据行）", file=sys.stderr)
        sys.exit(2)
    work = _work(args.object_dir)
    tables = oc.parse_result_text(text)
    if args.try_:
        _try_check(args, tables)
        return
    try:
        entry = oc.make_check(args.purpose, sql, tables, kind=args.kind, claim=args.claim,
                              assets=args.tables, scope=args.scope)
    except oc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    before = len(oc.judge(oc.read_log(work / "data_log.jsonl"))["checks"])
    oc.append_log(work / "data_log.jsonl", entry)
    ev = _judge(args, facts)
    if len(ev["checks"]) != before + 1:      # 刚记的这笔被判不了之外的原因拒了（不合形）
        print(f"错误: 这笔检查没记上——{ev['errors'][-1]['error'] if ev['errors'] else '未知原因'}", file=sys.stderr)
        sys.exit(2)
    c = ev["checks"][-1]
    first = "；".join(c.get("actual") or [])
    print(f"已记录 {c['id']} {c['kind']}" + (f"（{'、'.join(c['assets'])}）" if c["assets"] else "")
          + f" → {_verdict(c)}" + (f"（{first}）" if first else "") + (f"｜{c['note']}" if c["note"] else ""))
    print(f"检查报告: {work / 'verification_report.md'}")
    if c["holds"] is False:
        head = f"{c['id']} 不成立（{oc.CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')}）——数据实际：{first}"
        if c.get("claim_type") == "threshold":
            _next(head + "。阈值不成立 = 和预期差得远：",
                  "① 这就是事实 → 已记下，在模型对应信息的 evidence 里写上 " + c["id"] + " 并解释",
                  "② 阈值写得不合理 → 对着同一个结果改阈值，加 `--try` 先试算再重记，重记后在 evidence 里写「" + c["id"] + " 阈值写错，Oxxx 重记」")
        else:
            _next(head + "。恒等式不成立是真发现，二选一：",
                  "① 数据就是这样 → 改模型（基数、键是否可靠）或写进 issues，并在依据里写上 " + c["id"],
                  "② SQL 写错了 → 改了重查（先 `--try`），重查成立后在依据里写「" + c["id"] + " 当时写错，Oxxx 重查成立」")
        return
    _next(*_AFTER_DATA)


def stage_report(args) -> None:
    facts = _open(args)[0]
    work = _work(args.object_dir)
    ev = _judge(args, facts)
    held = sum(1 for c in ev["checks"] if c["holds"] is True)
    print(f"已重判 {len(ev['checks'])} 笔检查：成立 {held}｜不成立 {sum(1 for c in ev['checks'] if c['holds'] is False)}"
          f"｜其余只留证或判不了")
    prof = (ev.get("profile") or {}).get("rows") or []
    print(f"关联列画像：{len(prof)} 行" if prof else "关联列画像：还没记录")
    for e in ev.get("errors") or []:
        print(f"  [判不了] {e['id']}: {e['error']}", file=sys.stderr)
    print(f"report: {work / 'verification_report.md'}")


# ── 模型：提醒与渲染 ──

def _why(result: dict) -> str:
    reasons = []
    if result["gaps"]:
        reasons.append(f"缺口 {len(result['gaps'])} 条")
    if result["unchecked"]:
        reasons.append(f"两端都有数据、还没验证的关系 {len(result['unchecked'])} 条")
    key = result["key"]
    if key["column"] and key["in_grain"] is not True:
        reasons.append(f"对象标识列 {key['column']} 不在主数据源的粒度键里")
    elif key["in_grain"] is True and key["source_status"] != "verified":
        reasons.append("主数据源的资产说明书还没到已验证")
    return "（" + "；".join(reasons) + "）" if reasons else ""


def stage_check(args) -> None:
    facts = _open(args)[0]
    model = _load_model(args)
    ev = oc.load_evidence(_work(args.object_dir))
    result = om.check_model(model, facts, ev)
    print(om.format_notes(result))
    print()
    print(f"状态: {result['status']}" + ("（没有缺口；对象标识已随主数据源的说明书验证；两端都有数据的关系都已用数据验证）"
                                   if result["status"] == "verified" else _why(result)))
    if result["gaps"]:
        _next("按上面的「缺口」改 model.json，再 `--stage check`")
        return
    lines = []
    if result["key"]["in_grain"] is not True:
        lines.append("对象标识列要在主数据源的粒度键里：换标识列，或换主数据源")
    elif result["key"]["source_status"] != "verified":
        lines.append(f"主数据源 {str((model.get('object') or {}).get('source') or '')} 的资产说明书还没到已验证："
                     "先回到那张表跑资产本体技能（数据验证）")
    if result["unchecked"]:
        lines.append(f"用数据验证这几条关系：{('、'.join(result['unchecked']))}——写 SQL 查引用完整性，"
                     "`--stage log --kind 引用完整性 --claim \"orphan_cnt = 0\" --sql \"…\" --result-file …`")
        lines.append("把检查编号写进对应关系的 evidence，confirmation 改成 data")
    if (ev.get("profile") or {}).get("rows") is None:
        lines.insert(0, "用 dbkit 逐个执行 profile/ 下的文件，结果存进 profile/results/，`--stage log-profile --result-file` 带上这个目录")
    if lines:
        lines.append("改完 `--stage check`")
        _next(*lines)
    else:
        _next("`--stage render` 出模型，然后向用户汇报")


def stage_render(args) -> None:
    facts = _open(args)[0]
    model = _load_model(args)
    ev = oc.load_evidence(_work(args.object_dir))
    md_path = ov.model_path_of(args.object_dir)
    md_path.write_text(om.render_model(model, facts, ev, object_dir=args.object_dir, round_no=args.round), encoding="utf-8")
    full = om.materialize(model, facts, ev, object_dir=args.object_dir)
    md_path.with_suffix(".json").write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.with_suffix(".html").write_text(om.render_html(full, facts), encoding="utf-8")
    result = om.check_model(model, facts, ev)
    print(f"model: {md_path}（状态 {result['status']}；缺口 {len(result['gaps'])}｜提醒 {len(result['reminders'])}）")
    print(f"model（结构化全量内容）: {md_path.with_suffix('.json')}")
    print(f"model（网页视图）: {md_path.with_suffix('.html')}")
    _next("向用户汇报：模型路径、状态、一句话结论（这个对象是什么、表和表怎么连）、做了哪些检查、有哪些一致性问题；"
          "用大白话，拿具体的表和列举例")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="对象语义模型：读各表的资产说明书 → 模型分析（自己查数据）→ 对象语义模型")
    p.add_argument("--object-dir", default="", help="对象目录：放着这几张表的资产目录的文件夹（一个文件夹 = 一个对象）；模型也放在这里，与资产目录同级")
    p.add_argument("--assets", action="append", default=[], metavar="目录1,目录2,…",
                   help="prepare：资产目录不在对象目录下时逐个指定（逗号分隔，或重复 --assets；每个目录里要有 asset_manual.json）")
    p.add_argument("--stage", default="prepare", choices=STAGES, help="阶段（省略=prepare：跨表事实 + 空骨架 + 关联列画像脚本）")
    p.add_argument("--asset", default="", help="inspect：只看某张表（名字子串）")
    p.add_argument("--column", default="", help="inspect：某列在各表里是什么")
    p.add_argument("--search", default="", help="inspect：关键字（列名 / 中文名 / 族名）")
    p.add_argument("--limit", type=int, default=60, help="inspect --search：最多列出多少条")
    # log
    p.add_argument("--purpose", default="", help="log：这次检查想确认什么")
    p.add_argument("--kind", default="", help="log：检查类型，随手填一个词（引用完整性/基数/冗余一致性…），只用于展示")
    p.add_argument("--tables", default="", help="log：这次检查涉及哪些表（资产名，逗号分隔，可省；只用于展示）")
    p.add_argument("--claim", default="", help="log：一句能判真假的主张，如 \"orphan_cnt = 0\"；不写只留证")
    p.add_argument("--scope", default="", help="log：检查范围（如 data_date = '2026-12-18'），只用于展示")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log/log-profile：查询结果文本（内联）")
    p.add_argument("--result-file", action="append", help="log/log-profile：结果文件，可给多次，也可给目录（目录下 *.json/*.txt/*.result/*.csv 按文件名顺序读；dbkit 的 JSON，或表头一行+数据行的 CSV/制表符/竖线/Markdown）")
    p.add_argument("--try", dest="try_", action="store_true", help="log：只试算不落账——按结果算出结论、数据实际是什么、实测摘要，看完再决定怎么写")
    # model
    p.add_argument("--model", default="", help="check/render：模型路径（默认 _internal/object/model.json）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_DIR and not str(args.object_dir or "").strip():
        parser.error("--object-dir 必填")
    # --assets 只在 prepare 登记时用；写法随意：逗号分隔、重复 --assets 都认
    args.assets = [x.strip() for item in (args.assets or []) for x in str(item).replace("；", ",").split(",") if x.strip()]
    args.tables = [x.strip() for x in args.tables.replace("；", ",").split(",") if x.strip()]
    if args.stage == "schema":
        print(om.model_schema_doc(), end="")
        return
    {"prepare": stage_prepare, "inspect": stage_inspect, "log-profile": stage_log_profile, "log": stage_log,
     "report": stage_report, "check": stage_check, "render": stage_render}[args.stage](args)


if __name__ == "__main__":
    main()

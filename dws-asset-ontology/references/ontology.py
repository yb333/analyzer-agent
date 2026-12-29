#!/usr/bin/env python3
"""ontology —— 资产说明书入口（本体技能 dws-asset-ontology）。

本体技能是**模型当分析师**：读 /analyze 留下的知识草稿（引擎是单一真相），判断这个资产是什么，
写成一份结构化的资产说明书，再用数据验证。本入口是工具那一侧，只做四件事：
    从知识草稿组卷、出概要和列清单（不解析 SQL）
    起草基础画像 SQL（纯统计，数据验证的第一步）
    记模型做的数据检查：模型写一句主张，工具按结果算真假
    说明书的提醒（不拦）与渲染

用法:
    python run.py --asset-dir {资产目录}                     # 准备：概要 + 空骨架 + 画像脚本
    python run.py --asset-dir {资产目录} --stage summary     # 概要打到 stdout
    python run.py --asset-dir {资产目录} --stage fields [--from 表] [--lineage pass_through] [--template T01] [--expressions] [--json]
    python run.py --asset-dir {资产目录} --stage inspect --field F012 | --template T01 | --step step_1 | --search 关键字
    python run.py --stage schema                              # 说明书的结构 + 怎么记检查（不用带 --asset-dir）
    python run.py --asset-dir {资产目录} --stage log-profile --result-file _internal/ontology/profile/results
    python run.py --asset-dir {资产目录} --stage log --purpose "…" --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --sql "…" --result-file r.txt
    python run.py --asset-dir {资产目录} --stage report       # 重判全部记录，出检查报告
    python run.py --asset-dir {资产目录} --stage check        # 说明书的提醒（缺口 / 提醒），不拦
    python run.py --asset-dir {资产目录} --stage render       # 出 asset_manual.md 与 asset_manual.json

{资产目录} 是 /analyze 的输出子目录（它打印的「输出目录」）：交付物在根，过程件在 _internal/。
本技能往里写：
    asset_manual.md / asset_manual.json      说明书，与 asset_report.html 同级
    _internal/ontology/                      manual.json、manual_skeleton.json、summary.md、profile.sql、
                                             data_log.jsonl、data_evidence.json、verification_report.md
知识草稿只读。查数据由模型经库访问能力（内网是 dbkit）执行，本技能不连库。

退出码：0 成功 / 1 读不了说明书或探查无结果 / 2 参数错误（含资产目录下没有知识草稿、检查记录不合形）。

Author: 院博
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402

STAGES = ("prepare", "summary", "fields", "inspect", "log-profile", "profile", "ask", "log", "report", "check", "render", "schema")
STAGES_WITHOUT_ASSET = ("schema",)


def _open(args, with_data: bool = True) -> dict:
    """--asset-dir → 语义档案。资产目录或知识草稿缺失是参数错误（exit 2）。"""
    try:
        return ov.load_dossier(args.asset_dir, with_data=with_data)
    except ov.DraftError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)


def _work(asset_dir) -> Path:
    """本体技能的工作目录（_internal/ontology/），没有就建。知识草稿所在的目录不动。"""
    work = ov.work_dir_of(asset_dir)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _manual_path(args, asset_dir) -> Path:
    return Path(args.manual) if args.manual else ov.work_dir_of(asset_dir) / "manual.json"


def _load_manual(args, asset_dir) -> dict:
    p = _manual_path(args, asset_dir)
    if not p.exists():
        print(f"错误: 找不到说明书 {p}——把 manual_skeleton.json 另存为 manual.json，按 `--stage schema` "
              f"的说明写好后重试", file=sys.stderr)
        sys.exit(2)
    try:
        manual = om.load_manual(p)
    except json.JSONDecodeError as e:
        print(f"错误: {p} 不是合法 JSON：{e}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(manual, dict):
        print(f"错误: {p} 的最外层必须是 JSON 对象", file=sys.stderr)
        sys.exit(1)
    return manual


def _grain_ids(args, asset_dir) -> list:
    p = _manual_path(args, asset_dir)
    if not p.exists():
        return []
    try:
        manual = om.load_manual(p)
    except Exception:
        return []
    return (manual.get("row") or {}).get("grain_fields") or [] if isinstance(manual, dict) else []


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


# ── 准备与看证据 ──

def _write_profile(dossier: dict, work: Path, dialect: str, scope: str, manual: dict = None) -> dict:
    """按当前的事实重新生成画像脚本：第一轮一定有；第一轮记下了，按形态出第二轮；说明书有了，出标准检查。
    早先的语句和编号不变，新出的排在后面；profile/ 下每条语句一个文件。"""
    script = ovc.build_profile_script(dossier, dialect, scope, manual=manual)
    (work / "profile_script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "profile.sql").write_text(ovc.render_script_sql(script), encoding="utf-8")
    ovc.write_script_files(script, work / "profile")            # 每条语句一个文件：给只认单条语句的库访问工具直接执行
    (work / "profile" / "results").mkdir(parents=True, exist_ok=True)
    dossier["profile_script"] = script
    return script


def _n(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _next(*lines: str) -> None:
    print()
    print("下一步：")
    for ln in lines:
        print(f"  - {ln}")


def stage_prepare(args) -> None:
    dossier = _open(args)                      # 先验资产目录（不合格就不留任何东西）
    work = _work(args.asset_dir)
    summary = work / "summary.md"
    summary.write_text(ov.render_dossier(dossier), encoding="utf-8")
    sk_path = om.save_manual(om.manual_skeleton(dossier), work / "manual_skeleton.json")
    script = _write_profile(dossier, work, args.dialect, args.scope)
    print(f"summary: {summary}")
    print(f"manual_skeleton: {sk_path}")
    print(f"profile（画像第一轮）: {work / 'profile'}（每条语句一个文件；profile.sql 只是给人看的清单）")
    print()
    print(ov.render_dossier(dossier), end="")
    _next("读上面的概要；要看细：`--stage fields`（筛列）、`--stage inspect --field F012`（单列）、"
          "`--stage inspect --step step_1`（某一步）",
          f"写说明书：把 manual_skeleton.json 另存为 {work / 'manual.json'}，按 `--stage schema` 填；"
          "写完 `--stage check`",
          "查数据（必做）：用 dbkit 逐个执行 profile/ 下的文件（每条语句一个文件），结果选 JSON 输出、原样按编号存成 profile/results/编号.json，"
          "`--stage log-profile --result-file _internal/ontology/profile/results` 记下；工具会接着出下一批，照做直到它说语句都记完了",
          "然后读画像报告 profile_report.md（意外清单 / 留给你的问题）；要再探的用 `--stage ask` 出题；自己的疑问写成 SQL + 一句主张，"
          "先 `--stage log --try` 试算，再落账")


def stage_summary(args) -> None:
    print(ov.render_dossier(_open(args)), end="")


def stage_profile(args) -> None:
    dossier = _open(args)
    manual = _load_manual_if_any(args, args.asset_dir)
    print(ovc.render_profile_report(dossier, manual), end="")


def stage_ask(args) -> None:
    """按问题出题（第二档）：--null-of 列 / --dist-of 列 / --implies 列 / --pair 列A,列B → 画像脚本里多出几条语句。"""
    dossier = _open(args)
    work = _work(args.asset_dir)
    de = dossier.get("data_evidence") or {}
    if not de.get("rows"):
        print("错误: 还没记画像——先跑第一轮（profile/ 下的文件）并 `--stage log-profile`，有了形态才出得了题", file=sys.stderr)
        sys.exit(2)
    given = [(k, [x for x in v.split(",") if x.strip()]) for k, v in (("null_of", args.null_of), ("dist_of", args.dist_of),
                                                                     ("implies", args.implies), ("pair", args.pair)) if v.strip()]
    if not given:
        print("错误: --stage ask 要带一个问题：--null-of 列（空值跟着谁走）/ --dist-of 列（分布）/ --implies 列（标签蕴含）/ --pair 列A,列B（两列对应）",
              file=sys.stderr)
        sys.exit(2)
    try:
        asks = [ovc.normalize_ask(dossier, kind, names) for kind, names in given]
    except ovc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    known = dossier.get("asks") or []
    added = [a for a in asks if a not in known]
    dossier["asks"] = known + added
    if not added:
        print("这个问题问过了，题已经在画像脚本里；没记结果的用 dbkit 执行、`--stage log-profile` 记下")
    else:
        (work / "asks.json").write_text(json.dumps(dossier["asks"], ensure_ascii=False, indent=1), encoding="utf-8")
        before = {s["id"] for s in (dossier.get("profile_script") or {}).get("statements") or []}
        script = _write_profile(dossier, work, args.dialect, args.scope, _load_manual_if_any(args, args.asset_dir))
        new = [s for s in script["statements"] if s["id"] not in before]
        print("已出题（第二档）：" + "；".join(f"{s['id']} {s['purpose']}" for s in new))
        print(f"用 dbkit 逐个执行 profile/ 下对应的文件（{_format_list(s['id'] for s in new)}），结果（JSON）按编号存成 profile/results/编号.json，"
              "`--stage log-profile --result-file profile/results` 记下")
    _next("记完后读画像报告：`--stage profile`（或 profile_report.md）里对应的小节")


def stage_fields(args) -> None:
    dossier = _open(args)
    rows = ov.filter_columns(dossier, from_table=args.from_table, transform=args.transform,
                             lineage=args.lineage, type_kind=args.type_kind, usage=args.usage,
                             hint=args.hint, search=args.search, template=args.template,
                             role=args.role, shape=args.shape)
    if args.order == "role" and not args.template:            # 默认按 角色 → 同干 排：照着写族就不会按列顺序切
        rows = ov.sort_by_role(rows)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1 if len(rows) <= 40 else None))
        return
    print(ov.render_columns(rows, total=len(dossier["fields"]), expressions=args.expressions,
                            limit=args.limit, dossier=dossier))


def stage_inspect(args) -> None:
    dossier = _open(args)
    text = ov.inspect_dossier(dossier, template=args.template or "", field=args.field or "",
                              step=args.step or "", search=args.search or "", limit=args.limit)
    print(text, end="" if text.endswith("\n") else "\n")
    if text.startswith("未找到"):
        sys.exit(1)
    if not args.step:
        _next("读够了就写说明书：`--stage schema` 看结构，manual_skeleton.json 另存为 manual.json；"
              "写完 `--stage check`")


# ── 数据检查：记录与算主张 ──

def _judge(dossier: dict, work: Path, grain: list) -> None:
    """重判全部记录：结论只回写 side-car（data_evidence.json），知识草稿不动。"""
    entries = ovc.read_log(work / "data_log.jsonl")
    de = ovc.judge(dossier, entries)
    ov.save_data_evidence(dossier, work)
    (work / "verification_report.md").write_text(ovc.render_verification_report(dossier, grain), encoding="utf-8")


def _grain_line(dossier: dict, grain: list) -> str:
    if not grain:
        return "粒度键：说明书里还没声明（manual.json 的 row.grain_fields）"
    gs = ovc.grain_status(dossier, grain)
    return "粒度键（" + ", ".join(ov.find_column(dossier, i)["name"] for i in grain if ov.find_column(dossier, i)) + \
        "）：" + {True: f"成立（{gs['check_id']}）", False: f"不成立（{gs['check_id']}）",
                 None: "还没验证" if not gs["done"] else "判不了"}[gs["holds"]]


_AFTER_DATA = ("读检查报告：成立的检查，在说明书对应信息的 evidence 里写它的编号（如 C003），"
               "confirmation 改成 data；不成立的，要有下文（见下）",
               "改完 `--stage check`，最后 `--stage render`")


def _after_refuted(c: dict, names: str) -> tuple:
    """不成立不是结论，是待办：数据实际是什么已经摆在上面，下一步按记录的类型给路。"""
    head = f"{c['id']} 不成立（{ovc.CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')}）——数据实际：{'；'.join(c.get('actual') or [])}"
    if c.get("claim_type") == "threshold":
        return (head + "。阈值不成立 = 和预期差得远：",
                "① 这就是事实 → 照原样落账（已记下），在说明书对应信息的 evidence 里写上 " + c["id"] + " 并解释",
                "② 阈值写得不合理 → 对着同一个结果文件改阈值，加 `--try` 先试算，再 `--stage log` 重记；"
                "重记后在 evidence 里写「" + c["id"] + " 阈值写错，Cxxx 重记」",
                "没有下文的不成立检查，`--stage check` 会报缺口")
    return (head + "。恒等式不成立是真发现，二选一：",
            "① 数据就是这样 → 改说明书（改粒度键 row.grain_fields / 改取值 / 改口径）或写进 conflicts，"
            "并在那条信息的 evidence 里写上 " + c["id"],
            "② SQL 写错了 → 改了用 `--stage log` 重查（先 `--try`），重查成立后在 evidence 里写「" + c["id"] + " 当时写错，Cxxx 重查成立」",
            "没有下文的不成立检查，`--stage check` 会报缺口")


def _try_check(dossier: dict, args, tables: list) -> None:
    """试算：结果在本地，当场算出结论、数据实际是什么、每列的实测摘要——不落账、不占编号。"""
    claim = args.claim or ""
    try:
        ovc.make_check(dossier, args.purpose or "试算", _read_text(args.sql, args.sql_file, "SQL"), tables,
                       fields=args.fields, kind=args.kind, claim=claim, scope=args.scope)
        names_ok = True
    except ovc.CheckError as e:
        if "要写目的" in str(e):
            pass                                   # 试算可以不写目的
        elif "不在结果里" in str(e) or "写法认不出" in str(e) or "只能写" in str(e) or "里的" in str(e):
            print(f"试算：主张写不了——{e}", file=sys.stderr)
            sys.exit(2)
        else:
            print(f"试算：结果用不了——{e}", file=sys.stderr)
            sys.exit(2)
    table = tables[0] if tables else {"columns": [], "rows": []}
    if table.get("error") or table.get("truncated"):
        print("试算：结果用不了——" + ("dbkit 报错：" + table["error"] if table.get("error") else
                                    f"结果被截断（count={table['truncated']}，只返回 {len(table['rows'])} 行），缩小范围重跑"), file=sys.stderr)
        sys.exit(2)
    ex = ovc.explain_claim(claim, table)
    kind = ovc.CLAIM_TYPE_LABELS.get(ex["claim_type"], "")
    verdict = {True: "成立", False: "不成立", None: "只留证，不判" if not claim else "判不了"}[ex["holds"]]
    print(f"试算（不落账）：{verdict}" + (f"｜{kind}" if claim else "") + (f"｜{ex['note']}" if claim and ex["note"] else ""))
    for line in ex["actual"]:
        print(f"  数据实际：{line}")
    print("  实测摘要：")
    for line in ovc.summarize_table(table):
        print(f"    - {line}")
    _next(*_try_next(ex, claim, kind))


def _try_next(ex: dict, claim: str, kind: str) -> list:
    if not claim:
        return ["这句是恒等式（唯一、一致、重算）就写精确主张；是探索（取值、组合、分布）就对着实测摘要写阈值，如 `distinct(v) <= 10`、`max(n) / sum(n) < 0.9`",
                "写好后去掉 --try 落账；不想判就只留证（不写 --claim）直接落账"]
    if ex["holds"] is True:
        return [f"照这个写法落账（去掉 --try），在说明书对应信息的 evidence 里引用它（{kind}）"]
    if ex["holds"] is False:
        if kind == "阈值":
            return ["阈值和实测差得远：这就是事实 → 照原样落账，并在说明书里解释；",
                    "或阈值写得不合理 → 对着实测摘要改阈值（同一结果文件不用重跑），加 --try 再试一次，再落账"]
        return ["恒等式不成立是真发现：照原样落账（去掉 --try），然后改说明书或写进 conflicts，在依据里引用它",
                "SQL 写错了 → 改 SQL 重查"]
    return ["判不了：按上面的原因改主张或 SQL；结果在本地，改完加 --try 再试，不用重跑"]


def _result_files(paths) -> list:
    files = []
    for p in ([paths] if isinstance(paths, (str, Path)) else list(paths or [])):
        p = Path(p)
        if not p.exists():
            print(f"错误: 结果文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        files += sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in (".json", ".txt", ".result", ".csv")) if p.is_dir() else [p]
    return files


def stage_log_profile(args) -> None:
    """把 profile/results/ 下的结果按语句编号记下：文件名里的编号（S001）对上画像脚本里的语句。"""
    dossier = _open(args)
    work = _work(args.asset_dir)
    script = dossier.get("profile_script") or {}
    if not script.get("statements"):
        script = _write_profile(dossier, work, args.dialect, args.scope)
    entries, unchanged = [], 0
    if args.result.strip():
        sid = (args.statement or "").strip().upper()
        if sid not in {s["id"] for s in script["statements"]}:
            print(f"错误: --statement 要写画像脚本里的语句编号（如 S001）", file=sys.stderr)
            sys.exit(2)
        entries.append(ovc.make_statement_result(sid, ovc.parse_result_text(args.result),
                                                 next(s["fingerprint"] for s in script["statements"] if s["id"] == sid)))
    else:
        files = _result_files(args.result_file)
        if not files:
            print("错误: 缺结果（--result 或 --result-file）——先用 dbkit 逐个执行 profile/ 下的文件，结果按编号存成 profile/results/S001.json，"
                  "--result-file 带上这个目录", file=sys.stderr)
            sys.exit(2)
        by_sid, unknown = ovc.match_result_files(files, script)
        for f in unknown:
            print(f"  [跳过] {f.name}：文件名里没有画像语句的编号（如 S001）", file=sys.stderr)
        done = (dossier.get("data_evidence") or {}).get("statements") or {}
        for s in script["statements"]:
            if s["id"] not in by_sid:
                continue
            src = by_sid[s["id"]][-1]                                  # 同一个编号有几个文件：按文件名顺序取最后一个
            was = done.get(s["id"])                                    # 记过、文件之后没改过：不重复记（结果目录每次整个指过来）
            if was and was.get("logged_at") and src.stat().st_mtime <= datetime.strptime(was["logged_at"], "%Y-%m-%d %H:%M:%S").timestamp() + 1:
                unchanged += 1
                continue
            fp = ovc.parse_result_file(src)
            try:
                entries.append(ovc.make_statement_result(s["id"], fp, s["fingerprint"]))
            except ovc.CheckError as e:
                print(f"  [跳过] {by_sid[s['id']][-1].name}：{e}", file=sys.stderr)
    if not entries and not unchanged:
        print("错误: 没有可记的结果（results/ 下还没有文件，或文件名里没有语句编号）", file=sys.stderr)
        sys.exit(2)
    for e in entries:
        ovc.append_log(work / "data_log.jsonl", e)
    grain = _grain_ids(args, args.asset_dir)
    _judge(dossier, work, grain)
    de = dossier["data_evidence"]
    if not de.get("profile"):
        print("错误: 这一笔画像记录判不了：" + (de.get("errors") or [{}])[-1].get("error", ""), file=sys.stderr)
        sys.exit(2)
    prof = de["profile"]
    print(f"画像已记录：本次 {len(entries)} 条" + (f"（{unchanged} 条记过、没变，不重复）" if unchanged else "")
          + f"｜行数 {_n(de['rows'])}｜列指标 {prof['columns_profiled']}"
          + (f"｜缺 {len(prof['missing'])} 个：{', '.join(prof['missing'][:10])}{'…' if len(prof['missing']) > 10 else ''}"
             f"（结果被截断或格式不认：重跑缺指标所在的那条语句）" if prof["missing"] else "")
          + f"｜语句 {prof['statements_done']}/{prof['statements_total']}")
    for e in de.get("errors") or []:
        if e["id"].startswith("S"):
            print(f"  [要重跑] {e['id']}：{e['error']}", file=sys.stderr)
    # 记下的结果可能撑起了后面的语句（第二轮、追查、标准检查）：按当前事实重新生成脚本
    manual = _load_manual_if_any(args, args.asset_dir)
    new_count = len(_write_profile(dossier, work, args.dialect, args.scope, manual)["statements"])
    de = ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl"))    # 脚本变了（多了语句）：重判一次，进度才准
    ov.save_data_evidence(dossier, work)
    (work / "verification_report.md").write_text(ovc.render_verification_report(dossier, grain), encoding="utf-8")
    pending = (de.get("profile") or {}).get("pending") or []
    report = ovc.render_profile_report(dossier, manual)
    (work / "profile_report.md").write_text(report, encoding="utf-8")
    print(f"检查报告: {work / 'verification_report.md'}")
    print(f"画像报告: {work / 'profile_report.md'}")
    for ln in report.split("## 留给你的问题")[0].splitlines():
        if ln.startswith("- ") and "意外" not in ln and "工具算得出" not in ln and ln.startswith("- ") and not ln.startswith("- 行数") \
                and not ln.startswith("- 没有发现"):
            print("  [意外] " + ln[2:][:160])
    added = dossier["profile_script"]["statements"][len(script["statements"]):]
    if added:
        print(f"按已记的事实又出了 {len(added)} 条语句（{_format_list(s['id'] for s in added)}）：{work / 'profile'}")
    _next(*_profile_next(work, pending, grain, de))


def _load_manual_if_any(args, asset_dir) -> dict:
    p = _manual_path(args, asset_dir)
    try:
        m = om.load_manual(p) if p.exists() else None
    except json.JSONDecodeError:
        return None
    return m if isinstance(m, dict) else None


def _profile_next(work: Path, pending: list, grain: list, de: dict) -> list:
    """记完画像后下一步说什么：还有没跑的就接着跑；都跑完了就转去写说明书 / 标准检查 / 自己的检查。"""
    if pending:
        return [f"还没记结果的画像语句 {len(pending)} 条：用 dbkit 逐个执行 profile/ 下对应的文件（{_format_list(pending)}），"
                f"结果按编号存成 profile/results/编号.json，再 `--stage log-profile --result-file profile/results`",
                "做多少记多少；不想跑的跳过，画像报告里会标出哪些没探到"]
    facts = de.get("facts") or {}
    if facts.get("key") and not (de.get("checks") or []):
        return ["读画像报告 profile_report.md：先看「意外清单」和「留给你的问题」，再看粒度键分析——一行到底是什么",
                "写说明书：把 manual_skeleton.json 另存为 manual.json（角色、一行是什么、族、码表、空值含义），按 `--stage schema` 填；"
                "写完 `--stage check`——工具会按声明起草粒度键的标准检查"]
    return ["画像语句都记完了：读画像报告 profile_report.md（意外清单 / 留给你的问题）",
            "写说明书：把 manual_skeleton.json 另存为 manual.json，按 `--stage schema` 填；写完 `--stage check`"]


def _format_list(ids: list, limit: int = 12) -> str:
    ids = list(ids)
    return "、".join(ids[:limit]) + (f" … 共 {len(ids)} 条" if len(ids) > limit else "")


def stage_log(args) -> None:
    dossier = _open(args)
    work = _work(args.asset_dir)
    sql = _read_text(args.sql, args.sql_file, "SQL")
    result = _read_text(args.result, args.result_file, "结果")
    if not sql.strip():
        print("错误: 缺 SQL（--sql 或 --sql-file）", file=sys.stderr)
        sys.exit(2)
    if not result.strip():
        print("错误: 缺结果（--result 或 --result-file）——先用 dbkit 执行 SQL，结果选 JSON 输出、原样存成文件",
              file=sys.stderr)
        sys.exit(2)
    tables = ovc.parse_result_text(result)
    if args.try_:
        _try_check(dossier, args, tables)
        return
    try:
        entry = ovc.make_check(dossier, args.purpose, sql, tables, fields=args.fields,
                               kind=args.kind, claim=args.claim, scope=args.scope)
    except ovc.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    before = {c["id"]: c for c in dossier["data_evidence"].get("checks") or []}
    ovc.append_log(work / "data_log.jsonl", entry)
    grain = _grain_ids(args, args.asset_dir)
    _judge(dossier, work, grain)
    checks = dossier["data_evidence"]["checks"]
    c = next((x for x in checks if x["id"] not in before), None) or \
        next((x for x in checks if x["id"] in before and x["purpose"] == args.purpose and x["claim"] == args.claim), None)
    if c is None:                                      # 这一笔没进检查清单：记录坏了，错误在重判里
        err = (dossier["data_evidence"].get("errors") or [{}])[-1].get("error", "")
        print(f"错误: 这一笔记录判不了：{err}", file=sys.stderr)
        sys.exit(2)
    same = c["id"] in before
    names = ", ".join(ov.find_column(dossier, i)["name"] for i in c["fields"] if ov.find_column(dossier, i))
    verdict = {True: "成立", False: "不成立", None: "只留证，不判" if not c["claim"] else "判不了"}[c["holds"]]
    actual = "；".join(c.get("actual") or [])
    print((f"和已有的 {c['id']} 是同一笔检查（SQL 和主张一样），不重复记：" if same else f"已记录 {c['id']} ")
          + f"{c['check_kind']}" + (f"（{names}）" if names else "")
          + f" → {verdict}" + (f"（{actual}）" if actual else "") + (f"｜{c['note']}" if c.get("note") else ""))
    print(_grain_line(dossier, grain))
    print(f"检查报告: {work / 'verification_report.md'}")
    _next(*(_AFTER_DATA if c["holds"] is not False else _after_refuted(c, names)))


def stage_report(args) -> None:
    dossier = _open(args)
    work = _work(args.asset_dir)
    grain = _grain_ids(args, args.asset_dir)
    _judge(dossier, work, grain)
    de = dossier["data_evidence"]
    print(f"已重判 {len(de['checks'])} 笔检查；行数 {de.get('rows') if de.get('rows') is not None else '未取到'}")
    print(_grain_line(dossier, grain))
    for e in de.get("errors") or []:
        print(f"  [判不了] {e['id']}: {e['error']}", file=sys.stderr)
    print(f"report: {work / 'verification_report.md'}")


# ── 说明书：提醒与渲染 ──

def stage_check(args) -> None:
    dossier = _open(args)
    manual = _load_manual(args, args.asset_dir)
    work = _work(args.asset_dir)
    if dossier.get("profile_script"):                       # 说明书有了：按声明起草标准检查（粒度键唯一），排在画像语句后面
        before = len(dossier["profile_script"]["statements"])
        script = _write_profile(dossier, work, args.dialect, args.scope, manual)
        added = script["statements"][before:]
        de = ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl"))
        ov.save_data_evidence(dossier, work)
        if added:
            print("按说明书的声明起草了标准检查：" + "、".join(f"{s['id']}（{s['purpose']}）" for s in added)
                  + f"——用 dbkit 执行 profile/ 下对应的文件，结果按编号存进 profile/results/，`--stage log-profile` 记下")
    result = om.check_manual(manual, dossier)
    print(om.format_notes(result))
    print()
    print(f"状态: {result['status']}" + ("（没有缺口，粒度键已被一笔成立的检查验证）" if result["status"] == "verified"
                                   else f"（缺口 {len(result['gaps'])} 条；{_grain_line(dossier, [i for i in (manual.get('row') or {}).get('grain_fields') or []])[len('粒度键') + 3:]}）"))
    if result["gaps"]:
        _next(*([] if result["grain"]["holds"] is not False else
               ["粒度键被数据否证：回头改 row.grain_fields（或声明 row.unique_key=false），或把矛盾写进 conflicts，并在依据里引用那笔检查"])
             + ["按上面的「缺口」改 manual.json，再 `--stage check`"])
    elif result["grain"]["holds"] is False:
        _next("粒度键被数据否证：回头改 row.grain_fields，或把矛盾写进 conflicts", "改完 `--stage check`")
    elif result["status"] != "verified":
        grain = [i for i in (manual.get("row") or {}).get("grain_fields") or []]
        has_profile = dossier["data_evidence"].get("profile") is not None
        lines = ([] if has_profile else ["用 dbkit 逐个执行 profile/ 下的文件，结果存进 profile/results/，`--stage log-profile --result-file` 带上这个目录"]) + [
            f"对粒度键做一笔检查并声明成立条件：`--stage log --fields {','.join(grain)} "
            f"--claim \"key_cnt = row_cnt\" --purpose \"…\" --sql \"…\" --result-file …`",
            "改完 `--stage check`"]
        _next(*lines)
    else:
        _next("`--stage render` 出说明书，然后向用户汇报")


def stage_render(args) -> None:
    asset_dir = ov.resolve_asset_dir(args.asset_dir)
    dossier = _open(args)
    manual = _load_manual(args, asset_dir)
    md_path = ov.manual_path_of(asset_dir)
    md_path.write_text(om.render_manual(manual, dossier, round_no=args.round), encoding="utf-8")
    full = om.materialize(manual, dossier)
    json_path = md_path.with_suffix(".json")
    json_path.write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path = md_path.with_suffix(".html")
    html_path.write_text(om.render_html(full), encoding="utf-8")
    result = om.check_manual(manual, dossier)
    print(f"manual: {md_path}（状态 {result['status']}；缺口 {len(result['gaps'])}｜提醒 {len(result['reminders'])}）")
    print(f"manual（结构化全量内容）: {json_path}")
    print(f"manual（网页视图）: {html_path}")
    _next("向用户汇报：说明书路径、状态、一句话结论（这个资产是什么）、做了哪些数据检查、有哪些矛盾；"
          "用大白话，拿具体的列举例")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="资产说明书：读 /analyze 留下的知识草稿 → 模型分析（自己查数据）→ 说明书")
    p.add_argument("--asset-dir", default="",
                   help="资产目录：/analyze 打印的「输出目录」（交付物在根、_internal/knowledge_draft.json 在内）")
    p.add_argument("--stage", default="prepare", choices=STAGES,
                   help="阶段（省略=prepare：概要 + 空骨架 + 画像脚本）")
    p.add_argument("--dialect", default="", help="画像脚本方言：dws（默认）| oracle")
    p.add_argument("--scope", default="",
                   help="画像范围/检查范围：目标表上的 WHERE 谓词文本，如 \"data_date = '2026-12-18'\"（大表建议限定）")
    # fields / inspect
    p.add_argument("--from", dest="from_table", default="", help="fields：只看来源于某张表的列（表名子串）")
    p.add_argument("--transform", default="", help="fields：按加工类型筛（direct/aggregate/pivot/window/case_when/value…）")
    p.add_argument("--lineage", default="", help="fields：按全链路筛（pass_through 全链路直取 / derived 有加工 / constant 常量变量）")
    p.add_argument("--type", dest="type_kind", default="", help="fields：按类型族筛（number/string/char1/date/datetime…）")
    p.add_argument("--usage", default="", help="fields：只看有某种用法的列（join/where/group_by）")
    p.add_argument("--hint", default="", help="fields：按列名形态线索筛（identity/measure/category/flag/time/technical）")
    p.add_argument("--role", default="", help="fields：按角色筛（关系/维度/标签/度量/属性/审计，中英文都行）")
    p.add_argument("--shape", default="", help="fields：按数据形态筛（enum 枚举/id 标识/text 文本/measure 度量/time 时间/constant 常量/all_null 恒空）")
    p.add_argument("--order", default="role", choices=("role", "id"), help="fields：列的顺序——role 角色→同干（默认）| id 按列的先后")
    p.add_argument("--expressions", action="store_true", help="fields：每列附上表达式原文")
    p.add_argument("--limit", type=int, default=400, help="fields/search：最多列出多少列")
    p.add_argument("--json", action="store_true", help="fields：输出原始记录（JSON）")
    p.add_argument("--template", default="", help="inspect/fields：表达式模板组编号，如 T01")
    p.add_argument("--field", default="", help="inspect：列编号或列名，如 F012 / cust_id")
    p.add_argument("--step", default="", help="inspect：步骤编号，如 step_1")
    p.add_argument("--search", default="", help="inspect/fields：关键字（列名/中文名/表达式）")
    # log
    p.add_argument("--purpose", default="", help="log：这次检查想确认什么")
    p.add_argument("--kind", default="", help="log：检查类型，随手填一个词（唯一性/非空/取值/重算…），只用于展示")
    p.add_argument("--fields", default="", help="log：这次检查涉及的字段（编号或列名，逗号分隔，可省）")
    p.add_argument("--claim", default="", help="log：一句能判真假的主张，如 \"key_cnt = row_cnt\"；不写只留证")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log / log-profile：查询结果（内联；dbkit 的 JSON 或文本；log-profile 内联时要带 --statement）")
    p.add_argument("--try", dest="try_", action="store_true", help="log：只试算不落账——按结果算出结论、数据实际是什么、实测摘要，看完再决定怎么写")
    p.add_argument("--statement", default="", help="log-profile：内联结果对应的画像语句编号（如 S009）")
    p.add_argument("--null-of", dest="null_of", default="", help="ask：这一列的空值是不是跟着某个列走（列名或编号）")
    p.add_argument("--dist-of", dest="dist_of", default="", help="ask：这些度量列的分布（列名，逗号分隔；省略 = 全部度量列）")
    p.add_argument("--implies", default="", help="ask：这个标签和别的标签之间谁推出谁、谁和谁互斥（列名或编号）")
    p.add_argument("--pair", default="", help="ask：两列的对应表，如 cust_type,cust_type_name")
    p.add_argument("--result-file", action="append", help="log：查询结果文本所在文件，可给多次；log-profile：结果目录 profile/results（按文件名里的语句编号认；表头一行+数据行；CSV/制表符/竖线/Markdown）")
    # manual
    p.add_argument("--manual", default="", help="check/render：说明书路径（默认 _internal/ontology/manual.json）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_ASSET and not str(args.asset_dir or "").strip():
        parser.error("--asset-dir 必填（/analyze 的输出目录）")
    if args.stage == "schema":
        print(om.manual_schema_doc(), end="")
        return
    fields = [x for x in re.split(r"[,\s，]+", getattr(args, "fields", "") or "") if x]
    args.fields = fields
    {"prepare": stage_prepare, "summary": stage_summary, "fields": stage_fields, "profile": stage_profile, "ask": stage_ask,
     "inspect": stage_inspect, "log-profile": stage_log_profile, "log": stage_log,
     "report": stage_report, "check": stage_check, "render": stage_render}[args.stage](args)


if __name__ == "__main__":
    main()

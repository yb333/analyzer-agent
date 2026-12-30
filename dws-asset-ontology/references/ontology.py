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
    python run.py --asset-dir {资产目录} --stage profile                    # 画像台：账（每条语句的状态、完成度）、意外清单、留给你的问题、下一批
    python run.py --asset-dir {资产目录} --stage profile --run [--env prod] [--conn 名] [--workers 4] [--timeout 300] [--batch N]
                                                             # 脚本把 dbkit 当库用，并发跑完待跑的语句（含第二档 / 标准检查），结果落盘、自动记账
    python run.py --asset-dir {资产目录} --stage profile --skip S012 --reason "…"
    python run.py --asset-dir {资产目录} --stage profile --dismiss U03 --reason "…"
    python run.py --asset-dir {资产目录} --stage log-profile --result-file _internal/ontology/profile/results
    python run.py --asset-dir {资产目录} --stage log --purpose "…" --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --sql "…" --result-file r.json
    python run.py --asset-dir {资产目录} --stage report       # 重判全部记录，检查报告打到屏幕
    python run.py --asset-dir {资产目录} --stage check        # 说明书的提醒（缺口 / 提醒），不拦
    python run.py --asset-dir {资产目录} --stage render       # 出 asset_manual.json 与 asset_manual.html（HTML 从 JSON 渲染）

{资产目录} 是 /analyze 的输出子目录（它打印的「输出目录」）：交付物在根，过程件在 _internal/。
本技能往里写：
    asset_manual.json / asset_manual.html    说明书：JSON 是唯一交付物（给模型、给对象级），HTML 从它渲染；不出 Markdown
    _internal/ontology/                      manual.json、manual_skeleton.json、profile_script.json、profile/、profile/results/、
                                             asks.json、profile_ledger.json、data_log.jsonl、data_evidence.json（过程件只有 JSON，报告打到屏幕）
知识草稿只读。查数据由模型经库访问能力（内网是 dbkit）执行；`--stage profile --run` 让脚本当库用驱动 dbkit
（from dbkit import connect：进程池并发、每进程一个 client、结果原子写、自动记账、有结果的不重跑、只对传输层失败重试）。

退出码：0 成功 / 1 读不了说明书或探查无结果 / 2 参数错误（含资产目录下没有知识草稿、检查记录不合形）。

Author: 院博
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, TimeoutError as _FutTimeout, as_completed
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


def _target_line(dossier: dict, asset_dir) -> list:
    """画像对象说清楚：资产自己（_i 视图时就是视图）；底表只是事实。拿不到 _i 视图时大声说出来，不悄悄退回 _f。"""
    a = dossier["asset"]
    L = [f"画像对象: {a['target_full']}" + ("（视图）" if a.get("is_view") else "")
         + (f"｜底表: {'、'.join(a['base_tables'])}" if a.get("base_tables") else "")
         + ("｜--table 指定过" if a.get("target_given") else "")]
    if not a.get("target_given") and Path(asset_dir).name.lower().endswith("_i") and not a["target_full"].lower().split(".")[-1].endswith("_i"):
        L.append("  [注意] 资产目录名是 _i 视图，画像对象却是 _f 表——_i 视图的 DDL 没被认成链路最后一步。"
                 "画像和检查都会对着 _f 跑，和资产（_i）可能不一样：把 _i 视图的 DDL 放进资产目录重新 /analyze，"
                 f"或 `--table {Path(asset_dir).name.lower()}` 指定画像对象")
    return L


def _ledger_lines(dossier: dict, batch: int) -> list:
    """账的几行：全景完成度、下一批。"""
    prof = (dossier.get("data_evidence") or {}).get("profile")
    if not prof:
        return ["画像的账: 还没记任何结果（全景第一步的语句已出全，见 profile/）"]
    L = [f"画像的账: {ovc.ledger_line(prof)}"]
    if prof.get("pending"):
        nb = ovc.next_batch(prof, batch)
        L.append(f"  下一批（{len(nb)} 条）: {'、'.join(nb)}" + (f"（之后还有 {len(prof['pending']) - len(nb)} 条）" if len(prof["pending"]) > len(nb) else ""))
    return L


def stage_prepare(args) -> None:
    dossier = _open(args)                      # 先验资产目录（不合格就不留任何东西）
    work = _work(args.asset_dir)
    if args.table.strip():                     # 画像对象被显式指定：记下来，以后每次都按它
        ov.save_side(args.asset_dir, ov.TARGET_FILENAME, {"table": args.table.strip()})
        dossier = _open(args)
    sk_path = om.save_manual(om.manual_skeleton(dossier), work / "manual_skeleton.json")
    script = _write_profile(dossier, work, args.dialect, args.scope)
    print(f"manual_skeleton: {sk_path}")
    print(f"profile（画像语句，每条一个文件）: {work / 'profile'}（profile.sql 只是给人看的清单）")
    print()
    for ln in _target_line(dossier, args.asset_dir):
        print(ln)
    plan = script.get("plan") or {}
    print(f"全景扫描（脚本做广度，只陈述事实）: 第一步 {plan.get('upfront', 0)} 条已出全（行数、每列形态、候选粒度键——DDL 就能定的）；"
          "第一步记完后工具按形态规则自动追加第二步（每列取值、函数依赖、互斥、码值↔名称），两步都是必做、都计入完成度")
    print("  优先级 P0 → P1 → P2 → P3；中断了再跑接着来（只跑待跑的、有结果的不重跑）")
    print()
    print(ov.render_dossier(dossier), end="")
    _next("读上面的概要；要看细：`--stage fields`（筛列）、`--stage inspect --field F012`（单列）、`--stage inspect --step step_1`（某一步）",
          f"画像（必做，脚本自己跑）：`--stage profile --run`（脚本当库用驱动 dbkit：并发、落盘、自动记账，一直跑到没待跑的）；"
          "没有 dbkit 库就逐个执行 profile/ 下的文件，结果选 JSON 输出、原样按编号存成 profile/results/编号.json，"
          "`--stage log-profile --result-file _internal/ontology/profile/results` 记下——重复直到它说全景跑完了",
          "跑完读画像：`--stage profile`（账、意外清单、留给你的问题）；意外每条要有下文；要深挖的用 `--stage ask` 出题",
          f"写说明书：把 manual_skeleton.json 另存为 {work / 'manual.json'}，按 `--stage schema` 填；写完 `--stage check`",
          "自己的疑问写成 SQL + 一句主张，先 `--stage log --try` 试算，再落账")


def stage_summary(args) -> None:
    print(ov.render_dossier(_open(args)), end="")


def _mark(args, key: str, ids: str) -> None:
    """--skip（跳过语句，带原因）/ --dismiss（意外标为不是问题，带原因）：记进画像的账。"""
    names = [x.strip().upper() for x in ids.replace("；", ",").split(",") if x.strip()]
    if not names:
        print(f"错误: --{key} 要带编号（逗号分隔）", file=sys.stderr)
        sys.exit(2)
    if not args.reason.strip():
        print(f"错误: --{key} 要带 --reason（为什么跳过 / 为什么不是问题）——账上要留痕", file=sys.stderr)
        sys.exit(2)
    dossier = _open(args)
    ledger = dossier.get("profile_ledger") or {"skipped": {}, "dismissed": {}}
    if key == "skip":
        known = {s["id"] for s in (dossier.get("profile_script") or {}).get("statements") or []}
        bad = [n for n in names if n not in known]
        if bad:
            print(f"错误: 画像脚本里没有这些语句：{'、'.join(bad)}（编号见 profile/ 或 `--stage profile`）", file=sys.stderr)
            sys.exit(2)
    else:
        known = {s["id"] for s in (dossier.get("data_evidence") or {}).get("surprises") or []}
        bad = [n for n in names if n not in known]
        if bad:
            print(f"错误: 意外清单里没有这些编号：{'、'.join(bad)}（编号见 `--stage profile`）", file=sys.stderr)
            sys.exit(2)
    bucket = ledger.setdefault("skipped" if key == "skip" else "dismissed", {})
    for n in names:
        bucket[n] = {"reason": args.reason.strip(), "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    ov.save_side(args.asset_dir, ov.LEDGER_FILENAME, ledger)
    print(f"已记进画像的账：{key} {'、'.join(names)}——{args.reason.strip()}")
    dossier = _open(args)
    _rejudge(dossier, args)
    for ln in _ledger_lines(dossier, _batch(args)):
        print(ln)


def _rejudge(dossier: dict, args) -> None:
    work = _work(args.asset_dir)
    manual = _load_manual_if_any(args, args.asset_dir)
    _write_profile(dossier, work, args.dialect, args.scope, manual)
    ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl"))
    ov.save_data_evidence(dossier, work)


def _script_for(args, dossier: dict) -> dict:
    """当前的画像脚本（没有就现出一份）。"""
    script = dossier.get("profile_script") or {}
    if not script.get("statements"):
        script = _write_profile(dossier, _work(args.asset_dir), args.dialect, args.scope)
    return script


# ── 脚本直驱 dbkit：照内网的用法，当库使（connect(env, conn=…) → client.query(sql)）────────────────────────
#   每进程一个 client（线程共享它会炸）→ 进程池并发；结果原子写（先 .part 再换名）；已落盘没记账的先记账，有结果的不再跑；
#   只对传输层失败退避重试，SQL 错误就是错、重跑不会变；失败也落一份 ok=false——账上这条仍是待跑，原因打出来给人看。
#   dbkit 是内网才有的可选库：动态加载、没有就明说（退出码 2）——技能本身仍然零第三方依赖，别的阶段不碰它。

_CLIENT = {}         # 子进程里的 client：第一次用时连，之后复用
TRIES = 3            # 传输层失败的重试次数（退避 1 秒、2 秒）
BATCH_DEFAULT = 8    # 屏幕上列"下一批"时列几条；--run 每轮把待跑的都跑了（--batch 给了才限量）


def _batch(args) -> int:
    return args.batch or BATCH_DEFAULT


def _dbkit_missing() -> str:
    """这个 Python 里有没有 dbkit 这个库；没有就返回一句说明（--run 只能在装了 dbkit 的环境用）。"""
    if importlib.util.find_spec("dbkit") is None:
        return ("这个 Python 里没有 dbkit 这个库（import dbkit 失败）——`--run` 要在装了 dbkit 的环境跑（内网）。"
                "没有就照 SKILL.md 用 dbkit 逐个执行 profile/ 下的文件，结果按编号存进 profile/results/，"
                "再 `--stage log-profile --result-file _internal/ontology/profile/results` 记下")
    return ""


def _dump(path, out: dict) -> None:
    """原子写：先写 .part 再换名，不留半截 JSON 被当成坏事实。"""
    path = Path(path)
    with open(str(path) + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    os.replace(str(path) + ".part", str(path))


def _query_one(job: dict) -> tuple:
    """跑一条语句（在子进程里）→ (编号, 成功没, 一句话)。

    结果照 dbkit 的格式落盘：{ok: true, data: [{列: 值}, …], count, sql, conn, elapsed_ms, columns}；
    失败也落一份 {ok: false, error, data: [], columns: [], count: 0, sql}——账上这条还是待跑，原因打出来给人看。
    """
    sid, sql, path, err = job["id"], str(job["sql"]).strip().lstrip("\ufeff"), Path(job["path"]), ""
    try:
        c = _CLIENT.get("c")
        if c is None:
            connect = getattr(importlib.import_module("dbkit"), "connect")
            c = _CLIENT["c"] = connect(job["env"], conn=job["conn"] or None, timeout=job["timeout"], max_retries=TRIES)
    except Exception as e:                                     # 没装库 / 连不上：这条算失败，原因照实报
        return sid, False, f"连 dbkit 失败：{e}"
    for i in range(TRIES):
        try:
            r = c.query(sql)
        except Exception as e:                                 # 传输层失败才重试
            err = str(e)
            time.sleep(2 ** i)
            continue
        ms = getattr(r, "elapsed_ms", 0) or 0
        if getattr(r, "ok", False):
            rows = list(getattr(r, "rows", None) or [])
            cols = [str(x) for x in getattr(r, "columns", None) or []]
            if rows and not isinstance(rows[0], dict):         # 行是数组（有些驱动）：按 columns 拼成 {列: 值}
                cols = cols or [f"c{i + 1}" for i in range(len(rows[0]))]
                rows = [{k: v for k, v in zip(cols, row)} for row in rows]
            cols = cols or (list(rows[0]) if rows else [])
            _dump(path, {"ok": True, "data": rows, "count": len(rows), "sql": sql, "conn": getattr(r, "conn", ""),
                         "elapsed_ms": round(ms, 1), "columns": cols})
            return sid, True, f"{len(rows)} 行 {round(ms)} ms"
        err = r.error.render() if getattr(r, "error", None) else "SQL 失败"
        break                                                  # SQL 错误就是错，重跑不会变
    _dump(path, {"ok": False, "error": err, "data": [], "columns": [], "count": 0, "sql": sql})
    return sid, False, ((err or "").splitlines() or ["SQL 失败"])[0]


def _run_jobs(jobs: list, workers: int, budget: float) -> dict:
    """并发跑一批：进程池（每进程一个 dbkit client）→ {编号: (成功没, 一句话)}。
    workers ≤ 1、或进程池起不来（沙箱不让开子进程等）就在本进程里串行跑。超过 budget 秒没都回来：杀掉子进程，剩下的算没跑成。"""
    def say(sid, good, info):
        print(f"  {'[成功]' if good else '[失败]'} {sid} {info}", flush=True)

    out = {}
    if workers <= 1:
        for j in jobs:
            sid, good, info = _query_one(j)
            out[sid] = (good, info)
            say(sid, good, info)
        return out
    ex = ProcessPoolExecutor(max_workers=min(workers, len(jobs)))
    try:
        futs = {ex.submit(_query_one, j): j["id"] for j in jobs}
    except Exception as e:                                     # 进程池起不来：退回本进程串行
        ex.shutdown(wait=False)
        print(f"  （进程池起不来：{e}；改在本进程里串行跑）", flush=True)
        return _run_jobs(jobs, 1, budget)
    try:
        for f in as_completed(futs, timeout=max(30, budget)):
            sid = futs[f]
            try:
                sid, good, info = f.result()
            except Exception as e:                             # 子进程被杀 / 起不来：先不报，下面统一改在本进程里重跑
                good, info = False, f"子进程没返回：{type(e).__name__}: {e}"
            out[sid] = (good, info)
            if not info.startswith("子进程没返回"):
                say(sid, good, info)
    except _FutTimeout:
        for proc in getattr(ex, "_processes", {}).values():    # 超时：杀掉还在跑的子进程，别让整个进程退出时一直等它们
            proc.kill()
        for j in jobs:
            if j["id"] not in out:
                out[j["id"]] = (False, f"超过 {int(budget)} 秒没返回")
                say(j["id"], False, out[j["id"]][1])
    except Exception as e:                                     # 迭代本身断了（进程池整体坏掉）
        for j in jobs:
            if j["id"] not in out:
                out[j["id"]] = (False, f"子进程没返回：{type(e).__name__}: {e}")
    finally:
        ex.shutdown(wait=False)
    broken = [j for j in jobs if not out[j["id"]][0] and out[j["id"]][1].startswith("子进程没返回")]
    if broken:                                                 # 子进程起不来 / 中途被杀（沙箱、内存）：这些改在本进程里串行跑
        print(f"  （{len(broken)} 条的子进程没返回：改在本进程里串行跑）", flush=True)
        out.update(_run_jobs(broken, 1, budget))
    return out


def _pending_rows(dossier: dict) -> list:
    """账上待跑的语句（必做在前、第二档 / 标准检查在后，各按优先级、编号排）。"""
    return sorted((r for r in ovc.statement_ledger(dossier)["rows"] if r["status"] == "pending"),
                  key=lambda r: (r["tier"] != "must", r["priority"], r["id"]))


def _run_all(args) -> None:
    """脚本直驱 dbkit，一直跑到没有待跑的语句。每一轮：挑待跑的 → 并发跑 → 记账（记下的结果可能撑起后面的语句：全景第二步）。
    先把上次落了盘没记账的结果记上（中断了再跑接着来，有结果的不再跑）；跑不成的如实报、不编结果。"""
    hint = _dbkit_missing()
    if hint:
        print("错误: " + hint, file=sys.stderr)
        sys.exit(2)
    work = _work(args.asset_dir)
    (work / "profile" / "results").mkdir(parents=True, exist_ok=True)
    args.result_file = [str(work / "profile" / "results")]            # 记账只看这个目录（--run 落盘的地方）
    dossier = _open(args)
    _script_for(args, dossier)
    _log_results(args, dossier, work, quiet=True)                       # 上次落了盘没记账的先记上
    rounds, failed, rec = 0, {}, {"entries": 0, "logged": [], "skipped": []}
    while True:
        dossier = _open(args)
        rows = [r for r in _pending_rows(dossier) if r["id"] not in failed]   # 这次已经失败的不再重跑（SQL 错误重跑不会变）
        if not rows:
            break
        if args.batch:
            rows = rows[:args.batch]
        stmts = {s["id"]: s for s in dossier["profile_script"]["statements"]}
        jobs = [{"id": r["id"], "sql": stmts[r["id"]]["sql"], "path": str(work / "profile" / "results" / f"{r['id']}.json"),
                 "env": args.env, "conn": args.conn, "timeout": args.timeout} for r in rows]
        budget = args.timeout * -(-len(jobs) // max(1, args.workers)) + 60       # 每条最多等 timeout 秒，按并发折成几轮
        rounds += 1
        print(f"第 {rounds} 轮：{len(jobs)} 条（{_format_list([j['id'] for j in jobs])}），{min(args.workers, len(jobs))} 路并发", flush=True)
        failed.update({sid: info for sid, (good, info) in _run_jobs(jobs, args.workers, budget).items() if not good})
        dossier = _open(args)
        rec = _log_results(args, dossier, work, quiet=True)
        for sid in rec["logged"]:                                           # 之前失败、这一轮记上了的：不算失败
            failed.pop(sid, None)
        if not rec["entries"]:                                               # 这一轮没记上新东西（都失败 / 结果对不上）：再跑也一样
            break
    dossier = _open(args)
    for ln in [x for x in rec["skipped"] if x.split("：")[0] not in failed][:12]:   # 失败的下面统一报；这里只报别的没记上的（认不出编号的文件等）
        print(f"  [没记上] {ln}", file=sys.stderr)
    if failed:
        print(f"没跑成 {len(failed)} 条（账上仍是待跑，不编结果）：看每条的原因——画像对象不对就 `--table 库.表名` 重新 prepare；"
              "这个库跑不了、确实不用跑的 `--stage profile --skip 编号 --reason \"…\"`（账上要留痕）", file=sys.stderr)
        for sid, info in list(failed.items())[:12]:
            print(f"  [失败] {sid} {info}", file=sys.stderr)
    print()
    print(ovc.render_profile_report(dossier, _load_manual_if_any(args, args.asset_dir)).split("## 留给你的问题")[0], end="")
    _next(*_profile_next(dossier, _batch(args)))
    if failed:
        sys.exit(1)


def stage_profile(args) -> None:
    """画像台：账（每条语句的状态、完成度）→ 下一批 → 意外清单 → 留给你的问题 → 事实。
    带 --skip / --dismiss 记账；带 --run 让脚本直接驱动 dbkit（当库用）把待跑的语句跑完、自动记账。"""
    dossier = _open(args)
    if args.skip.strip():
        _mark(args, "skip", args.skip)
        return
    if args.dismiss.strip():
        _mark(args, "dismiss", args.dismiss)
        return
    if args.run:
        _run_all(args)
        return
    manual = _load_manual_if_any(args, args.asset_dir)
    for ln in _target_line(dossier, args.asset_dir):
        print(ln)
    print()
    for ln in _ledger_lines(dossier, _batch(args)):
        print(ln)
    print()
    print(ovc.render_profile_report(dossier, manual), end="")
    _next(*_profile_next(dossier, _batch(args)))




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
    _next("记完后读画像：`--stage profile` 里对应的小节")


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
    ovc.judge(dossier, entries)
    ov.save_data_evidence(dossier, work)                 # 报告不落 md 文件：要看 `--stage report`（屏幕）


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
    _script_for(args, dossier)
    _log_results(args, dossier, _work(args.asset_dir))


def _log_results(args, dossier: dict, work: Path, quiet: bool = False) -> dict:
    """记结果（内联的、results/ 目录里的、或 --run 刚落下的）→ 重判 → 按记下的事实重新出语句。
    返回 {entries 本次记了几条, logged 记了哪些编号, unchanged 记过没变跳过的, skipped 没记上的（原因）, added 新出的语句数}；
    quiet=True（--run 的中间轮）只记账不打印，最后一轮之后由调用方打印账、意外、下一步。"""
    script = dossier.get("profile_script") or {}
    entries, unchanged, skipped = [], 0, []
    if args.result.strip():
        sid = (args.statement or "").strip().upper()
        if sid not in {s["id"] for s in script.get("statements") or []}:
            print("错误: --statement 要写画像脚本里的语句编号（如 S001）", file=sys.stderr)
            sys.exit(2)
        entries.append(ovc.make_statement_result(sid, ovc.parse_result_text(args.result),
                                                 next(s["fingerprint"] for s in script["statements"] if s["id"] == sid)))
    else:
        files = _result_files(args.result_file)
        if not files:
            if quiet:
                return {"entries": 0, "logged": [], "unchanged": 0, "skipped": [], "added": 0}
            print("错误: 缺结果（--result 或 --result-file）——先用 dbkit 逐个执行 profile/ 下的文件，结果按编号存成 profile/results/S001.json，"
                  "--result-file 带上这个目录（或直接 `--stage profile --run` 让脚本跑）", file=sys.stderr)
            sys.exit(2)
        by_sid, unknown = ovc.match_result_files(files, script)
        for f in unknown:
            skipped.append(f"{f.name}：文件名里没有画像语句的编号（如 S001）")
        done = (dossier.get("data_evidence") or {}).get("statements") or {}
        for s in script.get("statements") or []:
            if s["id"] not in by_sid:
                continue
            src = by_sid[s["id"]][-1]                                  # 同一个编号有几个文件：按文件名顺序取最后一个
            was = done.get(s["id"])                                    # 记过、文件之后没改过：不重复记（结果目录每次整个指过来）
            if was and was.get("logged_at") and src.stat().st_mtime <= datetime.strptime(was["logged_at"], "%Y-%m-%d %H:%M:%S").timestamp() + 1:
                unchanged += 1
                continue
            try:
                entries.append(ovc.make_statement_result(s["id"], ovc.parse_result_file(src), s["fingerprint"]))
            except ovc.CheckError as e:
                skipped.append(f"{s['id']}：{e}")                      # dbkit 报了 ok=false / 结果对不上：不记，账上仍待跑
    if not quiet:
        for ln in skipped:
            print(f"  [没记上] {ln}", file=sys.stderr)
    if not entries and not unchanged:
        if (args.result_file or args.result.strip()) and not quiet:
            print("错误: 没有可记的结果（results/ 下还没有文件，或文件名里没有语句编号）", file=sys.stderr)
            sys.exit(2)
        return {"entries": 0, "logged": [], "unchanged": 0, "skipped": skipped, "added": 0}
    for e in entries:
        ovc.append_log(work / "data_log.jsonl", e)
    logged = [e["sid"] for e in entries]
    ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl"))         # 先按记下的结果重判：行数、形态进了证据，第二步才出得来
    manual = _load_manual_if_any(args, args.asset_dir)                # 记下的结果撑起了后面的语句（全景第二步、追查、标准检查）：按当前事实重新出脚本
    before = len(script.get("statements") or [])
    script = _write_profile(dossier, work, args.dialect, args.scope, manual)
    de = ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl"))    # 脚本变了（多了语句）：再判一次，账才准
    ov.save_data_evidence(dossier, work)
    prof = de.get("profile") or {}
    if not prof and entries:
        print("错误: 这一笔画像记录判不了：" + (de.get("errors") or [{}])[-1].get("error", ""), file=sys.stderr)
        sys.exit(2)
    added = script["statements"][before:]
    if quiet:
        return {"entries": len(entries), "logged": logged, "unchanged": unchanged, "skipped": skipped, "added": len(added)}
    if entries:
        rows_now = (ovc.judge(dossier, ovc.read_log(work / "data_log.jsonl")) or {}).get("rows")
        print(f"画像已记录：本次 {len(entries)} 条" + (f"（{unchanged} 条记过、没变，不重复）" if unchanged else "")
              + f"｜行数 {_n(rows_now)}")
    for ln in _ledger_lines(dossier, _batch(args)):
        print(ln)
    if prof.get("missing_metrics"):
        print(f"  [要重跑] 第一轮的列指标缺 {len(prof['missing_metrics'])} 个（结果被截断或格式不认）：{', '.join(prof['missing_metrics'][:8])}")
    for e in de.get("errors") or []:
        if e["id"].startswith("S"):
            print(f"  [要重跑] {e['id']}：{e['error']}", file=sys.stderr)
    if added:
        print(f"按已记的事实又出了 {len(added)} 条语句（{_format_list(s['id'] for s in added)}）：{work / 'profile'}")
    report = ovc.render_profile_report(dossier, manual)
    for ln in report.split("## 留给你的问题")[0].splitlines():
        if ln.startswith("- ") and "意外" not in ln and "工具算得出" not in ln and not ln.startswith("- 行数") \
                and not ln.startswith("- 没有发现") and not ln.startswith("- 画像"):
            print("  [意外] " + ln[2:].strip("*")[:200])
    _next(*_profile_next(dossier, _batch(args)))
    return {"entries": len(entries), "logged": logged, "unchanged": unchanged, "skipped": skipped, "added": len(added)}


def _load_manual_if_any(args, asset_dir) -> dict:
    p = _manual_path(args, asset_dir)
    try:
        m = om.load_manual(p) if p.exists() else None
    except json.JSONDecodeError:
        return None
    return m if isinstance(m, dict) else None


def _profile_next(dossier: dict, batch: int) -> list:
    """画像台 / 记完结果后下一步说什么：还有待跑的就接着跑（一批一批）；跑完了转去读意外、写说明书。"""
    prof = (dossier.get("data_evidence") or {}).get("profile") or {}
    if not prof:                                                 # 一条结果都没记下（没跑过 / 都跑失败了）
        return ["画像还没有任何结果记下：`--stage profile --run` 让脚本跑（并发、落盘、自动记账）；跑失败的看上面的原因，"
                "SQL 改得了的改了再跑；或用 dbkit 逐个执行 profile/ 下的文件，结果按编号存成 profile/results/编号.json，"
                "`--stage log-profile --result-file _internal/ontology/profile/results` 记下"]
    if prof.get("pending"):
        nb = ovc.next_batch(prof, batch)
        return [f"下一批 {len(nb)} 条（{_format_list(nb)}）：`--stage profile --run` 让脚本直接跑（并发、落盘、自动记账，一直跑到没待跑的）；"
                f"或用 dbkit 逐个执行 profile/ 下对应的文件，结果按编号存成 profile/results/编号.json，"
                f"`--stage log-profile --result-file _internal/ontology/profile/results` 记下"
                + (f"；之后还有 {len(prof['pending']) - len(nb)} 条" if len(prof["pending"]) > len(nb) else ""),
                "确实不用跑的（表太大、语句在这个库上跑不了）：`--stage profile --skip 编号 --reason \"…\"`——账上要留痕，不跑完到不了已验证"]
    others = [r for r in (prof.get("statements") or []) if r.get("status") == "pending" and r.get("tier") in ("ask", "check")]
    if others:
        return [f"全景跑完了；第二档 / 标准检查还有 {len(others)} 条没跑（{_format_list(r['id'] for r in others)}）：`--stage profile --run` 让脚本跑，"
                "或用 dbkit 执行 profile/ 下对应的文件后 `--stage log-profile --result-file _internal/ontology/profile/results` 记下"]
    open_ = ovc.open_surprises(dossier, None)
    if open_:
        return ["全景跑完了：读 `--stage profile` 的意外清单，每条要有下文（说明书里引用编号解释、写进 conflicts，或 --dismiss 标为不是问题）",
                "写说明书：把 manual_skeleton.json 另存为 manual.json，按 `--stage schema` 填；写完 `--stage check`"]
    return ["全景跑完了、意外都有了下文：读 `--stage profile` 的「留给你的问题」，要深挖的 `--stage ask`；"
            "写说明书（manual_skeleton.json 另存为 manual.json），写完 `--stage check`"]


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
    print()
    print(ovc.render_verification_report(dossier, grain), end="")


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
    kinds = {g.get("where") for g in result["gaps"]}
    why = []
    if "profile" in kinds:
        n_pend = sum(1 for g in result["gaps"] if "画像没跑完" in g["message"])
        why.append(f"画像没跑完 {n_pend} 处" if n_pend else "意外还没有下文")
    if result["grain"]["holds"] is not True:
        why.append("粒度键还没被一笔成立的检查验证")
    if kinds - {"profile"}:
        why.append("其它缺口")
    print(f"状态: {result['status']}" + ("（没有缺口：画像必做的语句都有下落、意外都有下文、粒度键已被一笔成立的检查验证）" if result["status"] == "verified"
                                   else f"（缺口 {len(result['gaps'])} 条：{'；'.join(why)}）"))
    for ln in _ledger_lines(dossier, _batch(args)):
        print(ln)
    if result["gaps"]:
        prof_gaps = [g for g in result["gaps"] if g.get("where") == "profile"]
        _next(*([] if result["grain"]["holds"] is not False else
               ["粒度键被数据否证：回头改 row.grain_fields（或声明 row.unique_key=false），或把矛盾写进 conflicts，并在依据里引用那笔检查"])
             + (["画像的缺口：跑完（`--stage profile --run` / log-profile）或跳过要留原因；意外每条要有下文（说明书里引用编号 / 写进 conflicts / --dismiss）"
                 "`--stage profile` 看账和意外清单"] if prof_gaps else [])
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
    full = om.materialize(manual, dossier)
    json_path = ov.manual_path_of(asset_dir)
    json_path.write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path = json_path.with_suffix(".html")
    html_path.write_text(om.render_html(full), encoding="utf-8")      # HTML 只从 JSON 渲染
    result = om.check_manual(manual, dossier)
    print(f"manual（JSON，唯一交付物）: {json_path}（状态 {result['status']}；缺口 {len(result['gaps'])}｜提醒 {len(result['reminders'])}）")
    print(f"manual（网页视图，从 JSON 渲染）: {html_path}")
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
    p.add_argument("--table", default="",
                   help="prepare：画像对象（库.表 / 视图），默认 = 资产自己（_i 视图就是视图）；底表 _f 只是事实")
    p.add_argument("--batch", type=int, default=0, help="每批最多跑几条画像语句（默认：屏幕上列下一批 8 条；--run 每轮把待跑的都跑了，给了就每轮最多这么多）")
    p.add_argument("--skip", default="", help="profile：跳过这些语句（编号逗号分隔），要带 --reason")
    p.add_argument("--dismiss", default="", help="profile：把这些意外标为不是问题（U 编号逗号分隔），要带 --reason")
    p.add_argument("--reason", default="", help="profile：--skip / --dismiss 的原因（账上留痕）")
    p.add_argument("--run", action="store_true", help="profile：脚本当库用驱动 dbkit（from dbkit import connect）把待跑的语句跑完、落盘、自动记账")
    p.add_argument("--workers", type=int, default=4, help="profile --run：几路并发（每路一个进程、一个 dbkit client；默认 4，1 = 本进程串行）")
    p.add_argument("--env", default="prod", help="profile --run：dbkit 的环境（connect 的第一个参数，默认 prod）")
    p.add_argument("--conn", default="", help="profile --run：dbkit 的连接名（connect 的 conn；不写用该环境的默认连接）")
    p.add_argument("--timeout", type=int, default=300, help="profile --run：每条语句最多等多少秒（传给 dbkit 的 timeout，默认 300）")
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

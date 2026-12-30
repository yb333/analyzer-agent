#!/usr/bin/env python3
"""object —— 对象语义模型（网）入口（对象本体技能 dws-object-ontology）。

对象技能是**模型当分析师**：读各表的资产说明书，判断哪些表描述同一个对象、哪张表的哪一列指向谁，一块一块写成网，
再用数据验证。本入口是工具那一侧，只做四件事：
    从各表说明书拼跨表事实，按"指向"分页（不读知识草稿、不解析 SQL）
    按模型写的指向起草检查 SQL（一个对象一条语句、每组指向一行）
    记模型做的数据检查：模型写一句主张，工具按结果算真假
    按模型推网（边、直连、悬空）、提提醒、渲染

用法:
    python run.py --object-dir {网目录}                                  # 准备：认出下面的资产目录并登记 + 跨表事实 + 骨架
    python run.py --object-dir {网目录} --assets {资产目录1},{资产目录2},…   # 资产目录不在网目录下时，逐个指定（登记 + 准备）
    python run.py --object-dir {网目录} --stage inspect --object 键列名 | --asset 表名 | --column 列名 | --search 关键字
    python run.py --stage schema                                           # 模型的结构 + 怎么记检查（不用带 --object-dir）
    python run.py --object-dir {网目录} --stage put --file 块.json           # 把一块（一个对象 / 动作与问题）合并进网
    python run.py --object-dir {网目录} --stage drop --object 名 | --action 名   # 删一块（删完自动 check；编号不复用）
    python run.py --object-dir {网目录} --stage check                        # 提醒 + 按指向起草检查语句（profile/ 每条一个文件）
    python run.py --object-dir {网目录} --stage log-profile --result-file _internal/object/profile/results
    python run.py --object-dir {网目录} --stage log [--try] --purpose "…" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "…" --result-file r.json
    python run.py --object-dir {网目录} --stage report       # 重判全部记录，检查报告打到屏幕
    python run.py --object-dir {网目录} --stage render       # 出 object_model.json 与 .html（HTML 从 JSON 渲染）

对象级在资产级的上一层：{网目录} 是放着几张表的资产目录的那一层文件夹（直接放着，或隔一层业务文件夹），对象语义模型就放在这里；
{资产目录} 是 /analyze 的输出目录，资产本体技能 dws-asset-ontology 出的 asset_manual.json 也在里面。
只指定网目录，下面的资产目录自动认出来；资产目录散在别处时才用 --assets。对象级只读各表的资产说明书。
本技能往网目录里写：
    object_model.json / .html             对象语义模型（网）：JSON 是唯一交付物，HTML 从它渲染；不出 Markdown
    _internal/object/                     assets.json、model_skeleton.json、model.json、profile_script.json、profile/、
                                          data_log.jsonl、data_evidence.json（过程件只有 JSON；报告打到屏幕）
查数据由模型经库访问能力（内网是 dbkit）执行，本技能不连库。

Author: 院博
"""

from __future__ import annotations

import argparse
import re
import json
import sys
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import object_checks as oc  # noqa: E402
import object_model as om  # noqa: E402
import object_view as ov  # noqa: E402

STAGES = ("prepare", "inspect", "schema", "put", "drop", "check", "log-profile", "log", "report", "render")
STAGES_WITHOUT_DIR = ("schema",)


def _open(args, discover: bool = False) -> tuple:
    """--object-dir → (跨表事实, 登记方式, 没认出的子文件夹)。没登记、某张表没说明书都是参数错误（exit 2）。

    只有 prepare 会登记：带 --assets 就按指定的登记，不带就认网目录下的资产目录；其余阶段一律凭登记表。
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


def _load_json(p: Path, what: str) -> dict:
    try:
        data = json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        print(f"错误: {p} 不是合法 JSON：{e}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(data, dict):
        print(f"错误: {p} 的最外层必须是 JSON 对象", file=sys.stderr)
        sys.exit(1)
    return data


def _load_model(args) -> dict:
    p = _model_path(args)
    if not p.exists():
        print(f"错误: 找不到模型 {p}——先 `--stage put --file 块.json` 把对象块一块一块放进去（块照 model_skeleton.json 里预填的改）",
              file=sys.stderr)
        sys.exit(2)
    return _load_json(p, "模型")


def _read_text(inline: str, paths, what: str) -> str:
    """结果 / SQL 文本：内联 > 文件。--result-file 可以给多次，也可以给目录。"""
    if inline:
        return inline
    if isinstance(paths, (str, Path)) and not str(paths):
        return ""
    out = []
    for p in ([paths] if isinstance(paths, (str, Path)) else list(paths or [])):
        p = Path(p)
        if not p.exists():
            print(f"错误: {what}文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        files = sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in (".json", ".txt", ".result", ".csv")) if p.is_dir() else [p]
        if p.is_dir() and not files:
            print(f"错误: {what}目录里没有结果文件（*.json / *.txt / *.result / *.csv）：{p}", file=sys.stderr)
            sys.exit(2)
        out += [f.read_text(encoding="utf-8-sig", errors="replace") for f in files]
    return "\n\n".join(out)


def _result_files(paths) -> list:
    files = []
    for p in ([paths] if isinstance(paths, (str, Path)) else list(paths or [])):
        p = Path(p)
        if not p.exists():
            print(f"错误: 结果文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        files += sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in (".json", ".txt", ".result", ".csv")) if p.is_dir() else [p]
    return files


def _next(*lines: str) -> None:
    print()
    print("下一步：")
    for ln in lines:
        print(f"  - {ln}")


def _verdict(c: dict) -> str:
    return {True: "成立", False: "不成立", None: "只留证，不判" if not c.get("claim") else "判不了"}[c.get("holds")]


# ── 模型 + 证据 + 脚本：三样总是一起算 ──

def _pipeline(args, facts: dict, model: dict) -> tuple:
    """按模型推网 → 起草语句（编号沿用旧的）→ 重判日志 → 证据落盘。返回 (证据, 脚本, 检查结果)。"""
    work = _work(args.object_dir)
    old = oc.load_evidence(work)
    prev = {}
    if (work / "profile_script.json").exists():
        try:
            prev = json.loads((work / "profile_script.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = {}
    net = om.build_network(model, facts, None)
    script = oc.build_profile_script(net, facts, prev, date=getattr(args, "date", ""))
    ev = oc.judge(oc.read_log(work / "data_log.jsonl"), known=old.get("ids") or {}, script=script)
    oc.save_evidence(ev, work)
    (work / "profile_script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    result = om.check_model(model, facts, ev)
    return ev, script, result


def _write_script(args, script: dict) -> Path:
    work = _work(args.object_dir)
    (work / "profile.sql").write_text(oc.render_script_sql(script), encoding="utf-8")
    oc.remove_stale_files(work / "profile", script)               # 每条语句一个文件：给只认单条语句的库访问工具直接执行
    (work / "profile" / "results").mkdir(parents=True, exist_ok=True)
    return work / "profile"


# ── 准备与看事实 ──

def stage_prepare(args) -> None:
    facts, mode, skipped = _open(args, discover=not args.assets)   # 先验各表的说明书（不合格就不留任何东西；登记在这里落盘）
    work = _work(args.object_dir)
    assets = facts["assets"]
    print(f"网目录: {args.object_dir}")
    print(("认出" if mode == "auto" else "登记") + f" {len(assets)} 个资产目录：" + "、".join(a["name"] for a in assets))
    drafts = [a["name"] for a in assets if a.get("status") != "verified"]
    print(f"资产说明书：已验证 {len(assets) - len(drafts)} 张" + (f"，还没验证 {len(drafts)} 张（{'、'.join(drafts[:10])}{'…' if len(drafts) > 10 else ''}）——"
          "没验证的说明书不能作为依据，先回资产本体技能验证到已验证" if drafts else ""))
    if skipped:
        print(f"没当作资产目录的子文件夹：{'、'.join(d.name for d in skipped[:10])}{'…' if len(skipped) > 10 else ''}（往下两层里没有 asset_manual.json）")
    pending = ov.pending_asset_dirs(args.object_dir) if mode == "auto" else []
    if pending:
        print(f"还没出说明书的文件夹（只有 /analyze 的草稿，没登记为表）：{'、'.join(d.name for d in pending[:10])}{'…' if len(pending) > 10 else ''}——先跑资产本体技能：")
        for d in pending[:10]:
            print(f"    {ov.asset_skill_command(d)}")
    sk_path = om.save_model(om.model_skeleton(facts), work / "model_skeleton.json")
    print(f"model_skeleton（预填了显而易见的对象块）: {sk_path}")
    print()
    print(ov.render_summary(facts), end="")
    _next("一个对象一批：`--stage inspect --object 键列名`（或表名、主体名）看那一页——老家是谁、哪些表的哪些列指着它、证据是什么",
          "把 model_skeleton.json 里那一块复制出来改（成员表归谁、指向留哪些、角色名叫什么），存成块.json，"
          "`--stage put --file 块.json` 合并进网；没有预填的对象（没接入主表的、别的表没指着的）也这样写一块放进去",
          "动作、问题、说明另写一块 {\"actions\": […], \"issues\": […], \"notes\": […]}，同样 put",
          "都放进去后 `--stage check`：列缺口和提醒，并按你写的指向起草检查语句；结构看 `--stage schema`")


def stage_inspect(args) -> None:
    facts = _open(args)[0]
    text = ov.inspect_facts(facts, object=args.object, asset=args.asset, column=args.column, search=args.search, limit=args.limit)
    if args.object and not text.startswith("未找到"):
        h = ov.find_hub(facts, args.object)
        p = _model_path(args)
        block = None
        if p.exists():
            try:
                for o in om.objects_of(_load_json(p, "模型")):
                    if str(o.get("source") or "").strip() == h["asset"] or str(om._obj(o.get("key")).get("column") or "").lower() == h["column"].lower():
                        block = o
                        break
                if block is not None:
                    text += "\n## 网里现在的这一块（要改就改好再 put）\n\n```json\n" + json.dumps({"object": block}, ensure_ascii=False, indent=2) + "\n```\n"
            except SystemExit:
                pass
        if block is None:
            sk_path = ov.work_dir_of(args.object_dir) / "model_skeleton.json"
            if sk_path.exists():
                for o in om.objects_of(_load_json(sk_path, "骨架")):
                    if str(o.get("source") or "").strip() == h["asset"]:
                        text += "\n## 预填的块（复制出来改，`--stage put --file 块.json`）\n\n```json\n" + json.dumps({"object": o}, ensure_ascii=False, indent=2) + "\n```\n"
                        break
    print(text, end="" if text.endswith("\n") else "\n")
    if text.startswith("未找到"):
        sys.exit(1)


# ── 模型：一块一块合并、提醒 ──

def _print_check(args, result: dict, script: dict, ev: dict) -> None:
    print(om.format_notes(result))
    print()
    cov = result["objects"]
    print(f"状态: {result['status']}" + ("（没有缺口；有主表的对象都已验证）" if result["status"] == "verified" else
                                         f"（对象 {len(cov)} 个：已验证 {sum(1 for o in cov if o['status'] == 'verified')}、"
                                         f"草稿 {sum(1 for o in cov if o['status'] == 'draft')}、未接入主表 {sum(1 for o in cov if o['status'] == 'dangling')}）"))
    for o in cov:
        tag = {"verified": "已验证", "draft": "草稿", "dangling": "未接入主表"}[o["status"]]
        print(f"  - {o['name']}：{tag}" + (f"（{'；'.join(o['why'])}）" if o.get("why") else "")
              + f"｜指向 {o['pointers']} 条：通过 {o['verified']}" + (f"（其中阈值内 {o['by_threshold']}）" if o.get("by_threshold") else "")
              + f"、含告警 {o['warned']}、未通过 {o['refuted']}、弱验证 {o['weak']}"
                + (f"、弱验证没过 {o['weak_warn']}" if o["weak_warn"] else "") + f"、未验证 {o['unchecked']}")
    work = _work(args.object_dir)
    done = {r["sid"] for r in (ev.get("profile") or {}).get("rows") or []}
    pending = [s for s in script["statements"] if s["id"] not in done]
    if script["statements"]:
        print()
        print(f"检查语句: {work / 'profile'}（每条语句一个文件，第一行就是 SELECT）" + (f"；还没跑的：{'、'.join(s['id'] for s in pending)}" if pending else "；都记过了"))
    for s in stale_lines(ev):
        print(f"  [对不上] {s}", file=sys.stderr)
    for s in script["statements"]:
        for c in s.get("casts") or []:
            print(f"  [类型] {s['id']} {c}")
    if script.get("unfilled"):
        print(f"  [注意] {'、'.join(script['unfilled'])} 的必带条件里还有 <数据日期> 占位符（没有分区列可用）：执行前手动替换，"
              f"或 `--stage check --date YYYY-MM-DD` 重新起草", file=sys.stderr)
    if result["gaps"]:
        _next("按上面的「缺口」改块，`--stage put --file 块.json`，再 `--stage check`")
        return
    lines = []
    if pending:
        lines.append(f"用 dbkit 逐个执行 profile/ 下的这些文件：{'、'.join(s['id'] for s in pending)}（必带条件里的数据日期已经换好了："
                     + (f"{script['date']}" if script.get("date") else "各表最新分区") + "；要换日期就 `--stage check --date YYYY-MM-DD` 重新起草），"
                     "结果选 JSON 输出、原样存进 profile/results/编号.json，`--stage log-profile --result-file _internal/object/profile/results` 记下"
                     "（指向检查默认主张是全部匹配，想表达基本匹配就带 --claim \"all(match_rate >= 0.99)\"；弱验证默认主张是每对都有共同取值）")
    for o in cov:
        if o["refuted"]:
            lines.append(f"对象「{o['name']}」有 {o['refuted']} 条指向数据没对上（见缺口）：不能用于取数就在那一条上标 reliable: false 并写 issue；"
                         "指向错了就改；改好 put、再 check")
    unassigned = result["network"]["unassigned"]
    if unassigned:
        lines.append(f"还有 {len(unassigned)} 个关系列没归指向（见提醒）：指向没接入的对象就建一个 source 为 null 的对象；不是真的关系列就不用管")
    lines.append("改完 `--stage put` → `--stage check`；没有缺口了 `--stage render` 出模型，然后向用户汇报")
    _next(*lines)


def stale_lines(ev: dict) -> list:
    return list(ev.get("stale") or [])


def stage_put(args) -> None:
    facts = _open(args)[0]
    if not str(args.file or "").strip():
        print("错误: put 要带 --file（一块 JSON：{\"object\": {…}}，或 {\"actions\": […], \"issues\": […], \"notes\": […]}）", file=sys.stderr)
        sys.exit(2)
    p = Path(args.file)
    if not p.exists():
        print(f"错误: 块文件不存在 {p}", file=sys.stderr)
        sys.exit(2)
    block = _load_json(p, "块")
    model = _load_json(_model_path(args), "模型") if _model_path(args).exists() else om.empty_model()
    try:
        model, placed = om.put_block(model, block)
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    om.save_model(model, _model_path(args))
    print(f"已合并进 {_model_path(args)}：{placed}（对象现有 {len(om.objects_of(model))} 个：{'、'.join(o['name'] for o in om.objects_of(model)) or '无'}）")
    ev, script, result = _pipeline(args, facts, model)
    _write_script(args, script)
    _print_check(args, result, script, ev)


def stage_check(args) -> None:
    facts = _open(args)[0]
    model = _load_model(args)
    ev, script, result = _pipeline(args, facts, model)
    _write_script(args, script)
    _print_check(args, result, script, ev)


def stage_drop(args) -> None:
    """删一块：--object 名（对象块，连带它的指向）/ --action 名。删完自动 check；删掉对象的语句编号不给别的用。"""
    facts = _open(args)[0]
    p = _model_path(args)
    model = _load_model(args)
    name = (args.object or "").strip()
    aname = (args.action or "").strip()
    if not name and not aname:
        print("错误: drop 要带 --object 对象名 或 --action 动作名", file=sys.stderr)
        sys.exit(2)
    if name:
        names = [str(o.get("name") or "").strip() for o in om.objects_of(model)]
        hit = next((n for n in names if n == name), "") or next((n for n in names if n.lower() == name.lower()), "")
        if not hit:
            print(f"错误: 网里没有对象「{name}」（现有：{'、'.join(names) or '空'}）", file=sys.stderr)
            sys.exit(1)
        block = next(o for o in om.objects_of(model) if o["name"] == hit)
        gone = [str(m.get("asset") or "") for m in om._items(block, "members")]
        model["objects"] = [o for o in om._items(model, "objects") if str(o.get("name") or "").strip() != hit]
        print(f"已删对象「{hit}」（它圈着的 {len(gone)} 张表要重新归到别的对象：{'、'.join(gone) or '无'}）")
    if aname:
        acts = om._items(model, "actions")
        names_a = [str(a.get("name") or "").strip() for a in acts]
        hit = next((n for n in names_a if n == aname), "") or next((n for n in names_a if n.lower() == aname.lower()), "")
        if not hit:
            print(f"错误: 网里没有动作「{aname}」（现有：{'、'.join(names_a) or '空'}）", file=sys.stderr)
            sys.exit(1)
        model["actions"] = [a for a in acts if str(a.get("name") or "").strip() != hit]
        print(f"已删动作「{hit}」")
    om.save_model(model, p)
    print(f"model: {p}")
    ev, script, result = _pipeline(args, facts, model)
    _write_script(args, script)
    _print_check(args, result, script, ev)


# ── 数据检查：记录与算主张 ──

_AFTER_DATA = ("读检查报告：成立的检查，在模型对应信息的 evidence 里写它的编号（如 O003），confirmation 改成 data；"
               "不成立的，要有下文（见下）",
               "改好块 `--stage put`，`--stage check`，最后 `--stage render`")


def _logged_at(text: str):
    try:
        return datetime.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return None


def stage_log_profile(args) -> None:
    facts = _open(args)[0]
    model = _load_model(args)
    ev_old, script, _r = _pipeline(args, facts, model)
    work = _work(args.object_dir)
    files = _result_files(args.result_file)
    by_sid, unknown = oc.match_result_files(files, script)
    if args.result.strip():
        m = re.search(r"(S\d{3})", args.sid or "", re.IGNORECASE)
        if not m:
            print("错误: 内联结果要带 --sid S001（是哪条语句的结果）", file=sys.stderr)
            sys.exit(2)
        by_sid = {m.group(1).upper(): [Path(".") / f"{m.group(1)}.json"]}
        files = [Path(".") / f"{m.group(1)}.json"]
    if not by_sid:
        print("错误: 结果目录里没有按语句编号命名的文件（S001.json…）——用 dbkit 逐个执行 profile/ 下的文件，"
              "结果（JSON）按编号存进 profile/results/S001.json，--result-file 带上这个目录", file=sys.stderr)
        sys.exit(2)
    for f in unknown:
        print(f"  [跳过] {f.name}：文件名里没有语句编号（S001…）", file=sys.stderr)
    log = work / "data_log.jsonl"
    old_entries = [e for e in oc.read_log(log) if e.get("type") == "statement"]
    noted, skipped = [], 0
    for sid in sorted(by_sid):
        s = next(x for x in script["statements"] if x["id"] == sid)
        f = by_sid[sid][-1]
        tables = []
        bad = None
        if args.result.strip():
            try:
                tables = oc.parse_result_text(args.result)
            except oc.CheckError as e:
                bad = str(e)
        else:
            try:
                tables = oc.parse_result_text(f.read_text(encoding="utf-8-sig", errors="replace"))
            except oc.CheckError as e:
                bad = str(e)
        if bad:
            print(f"  [跳过] {sid}（{f.name}）：{bad}", file=sys.stderr)
            continue
        entry = oc.make_statement_result(sid, tables, s["fingerprint"])
        if args.claim.strip():
            entry["claim"] = args.claim.strip()                        # 记结果时带的主张优先于语句的默认主张
        same = [e for e in old_entries if str(e.get("sid")).upper() == sid and e.get("fingerprint") == s["fingerprint"]
                and e.get("claim", "") == entry.get("claim", "")]
        if same and not args.result.strip() and not args.claim.strip():
            at = _logged_at(same[-1].get("logged_at", ""))
            if at is not None and f.stat().st_mtime <= at + 1:        # 文件没变、指纹没变：不重复记
                skipped += 1
                continue
        oc.append_log(log, entry)
        noted.append(sid)
    if not noted:
        if skipped:
            print(f"结果没变（{skipped} 条语句记过了），没有重复记；要看现状 `--stage report`")
            _next(*_AFTER_DATA)
        else:
            print("错误: 没有记上任何结果", file=sys.stderr)
            sys.exit(2)
        return
    ev = oc.judge(oc.read_log(log), known=ev_old.get("ids") or {}, script=script)
    oc.save_evidence(ev, work)
    rows = ev["profile"]["rows"] if ev.get("profile") else []
    n_weak = sum(1 for r in rows if r.get("kind") == "weak")
    print(f"已记下 {len(noted)} 条语句的结果：{'、'.join(noted)}（指向检查 {len(rows) - n_weak} 行、弱验证 {n_weak} 行）")
    for sid in noted:
        s = next(x for x in script["statements"] if x["id"] == sid)
        rs = [r for r in rows if r["sid"] == sid]
        if s["kind"] == "weak":
            ok = sum(1 for r in rs if r.get("holds") is True)
            bad = [r for r in rs if r.get("holds") is not True]
            print(f"  {sid} {s['purpose']}：{len(rs)} 行——对得上 {ok}｜对不上 {len(bad)}")
            for r in bad:
                print(f"    - {r['asset']}.{r['column']} ↔ {r['partner']}：共同取值 {_n(r.get('both_cnt'))}、去重 {_n(r.get('distinct_cnt'))}")
        elif s["kind"] == "pointers":
            ok = sum(1 for r in rs if r.get("identity") is True)
            warn = sum(1 for r in rs if r.get("identity") is not True and r.get("holds") is True)
            bad = [r for r in rs if r.get("identity") is not True and r.get("holds") is not True]
            print(f"  {sid} {s['purpose']}：{len(rs)} 行——全部匹配 {ok}｜阈值内 {warn}｜没对上 {len(bad)}")
            for r in bad:
                print(f"    - {r['asset']}.{r['column']}：非空 {_n(r.get('notnull_cnt'))}、在主表找到 {_n(r.get('matched_cnt'))}、"
                      f"匹配率 {oc._rate(r.get('match_rate'))}")
        else:
            print(f"  {sid} {s['purpose']}：{len(rs)} 行")
    for st in stale_lines(ev):
        print(f"  [对不上] {st}", file=sys.stderr)
    _next(*_after_profile(ev))


def _n(v) -> str:
    return "未取到" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _after_profile(ev: dict) -> list:
    rows = (ev.get("profile") or {}).get("rows") or []
    bad = [r for r in rows if r.get("object") and r.get("identity") is not True and r.get("holds") is not True]
    lines = []
    if bad:
        lines.append("没对上的指向要有下文：这组键不能用于取数 → 在那一条指向上标 reliable: false 并写 issue；指向错了 → 改；"
                     "只是想表达基本匹配、有少数例外 → 重记这条：`--stage log-profile --result-file … --claim \"all(match_rate >= 0.99)\"`")
    lines += list(_AFTER_DATA)
    if stale_lines(ev):
        lines.insert(0, "结果对不上当前语句（指向改过）：重跑上面列的语句再记")
    return lines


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
    model = _load_json(_model_path(args), "模型") if _model_path(args).exists() else om.empty_model()
    ev_old, script, _r = _pipeline(args, facts, model)
    before = len(ev_old["checks"])
    oc.append_log(work / "data_log.jsonl", entry)
    ev = oc.judge(oc.read_log(work / "data_log.jsonl"), known=ev_old.get("ids") or {}, script=script)
    oc.save_evidence(ev, work)
    if len(ev["errors"]) > len(ev_old["errors"]):      # 刚记的这笔被判不了之外的原因拒了（不合形）
        print(f"错误: 这笔检查没记上——{ev['errors'][-1]['error']}", file=sys.stderr)
        sys.exit(2)
    fp = oc.fingerprint(entry)
    c = next(x for x in ev["checks"] if oc.fingerprint(x) == fp)
    if len(ev["checks"]) == before and c["logged_at"] != entry["logged_at"]:
        print("（这笔检查之前记过，内容一样：编号不变）")
    first = "；".join(c.get("actual") or [])
    print(f"已记录 {c['id']} {c['kind']}" + (f"（{'、'.join(c['assets'])}）" if c["assets"] else "")
          + f" → {_verdict(c)}" + (f"（{first}）" if first else "") + (f"｜{c['note']}" if c["note"] else ""))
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
    model = _load_json(_model_path(args), "模型") if _model_path(args).exists() else om.empty_model()
    ev, _script, _r = _pipeline(args, facts, model)
    held = sum(1 for c in ev["checks"] if c["holds"] is True)
    rows = (ev.get("profile") or {}).get("rows") or []
    print(f"已重判 {len(ev['checks'])} 笔检查：成立 {held}｜不成立 {sum(1 for c in ev['checks'] if c['holds'] is False)}｜其余只留证或判不了")
    print(f"指向检查：{sum(1 for r in rows if r.get('kind') != 'weak')} 行、弱验证：{sum(1 for r in rows if r.get('kind') == 'weak')} 行" if rows else "指向检查：还没记录")
    for e in ev.get("errors") or []:
        print(f"  [判不了] {e.get('id', '')}: {e['error']}", file=sys.stderr)
    for st in stale_lines(ev):
        print(f"  [对不上] {st}", file=sys.stderr)
    print()
    print(oc.render_verification_report(ev, "网"), end="")


# ── 渲染 ──

def stage_render(args) -> None:
    facts = _open(args)[0]
    model = _load_model(args)
    ev, _script, result = _pipeline(args, facts, model)
    full = om.materialize(model, facts, ev, object_dir=args.object_dir)
    json_path = ov.model_path_of(args.object_dir)
    json_path.write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path = json_path.with_suffix(".html")
    html_path.write_text(om.render_html(full, facts), encoding="utf-8")      # HTML 只从 JSON 渲染
    print(f"model（JSON，唯一交付物）: {json_path}（状态 {result['status']}；缺口 {len(result['gaps'])}｜提醒 {len(result['reminders'])}）")
    print(f"model（网页视图，从 JSON 渲染）: {html_path}")
    _next("向用户汇报：模型路径、状态、一句话结论（有几个对象、表和表怎么连）、做了哪些检查、有哪些一致性问题；"
          "用大白话，拿具体的表和列举例")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="对象语义模型（网）：读各表的资产说明书 → 模型一块一块写对象与指向（自己查数据）→ 对象语义模型")
    p.add_argument("--object-dir", default="", help="网目录：放着这几张表的资产目录的文件夹（直接放着，或隔一层业务文件夹）；模型也放在这里")
    p.add_argument("--assets", action="append", default=[], metavar="目录1,目录2,…",
                   help="prepare：资产目录不在网目录下时逐个指定（逗号分隔，或重复 --assets；每个目录里要有 asset_manual.json）")
    p.add_argument("--stage", default="prepare", choices=STAGES, help="阶段（省略=prepare：登记 + 跨表事实 + 骨架）")
    p.add_argument("--object", default="", help="inspect：一个对象一批——老家那一页（键列名 / 表名 / 主体名）")
    p.add_argument("--asset", default="", help="inspect：只看某张表（名字子串）")
    p.add_argument("--column", default="", help="inspect：某列在各表里是什么")
    p.add_argument("--search", default="", help="inspect：关键字（列名 / 中文名 / 族名）")
    p.add_argument("--limit", type=int, default=60, help="inspect --search：最多列出多少条")
    p.add_argument("--file", default="", help="put：一块 JSON 文件（{\"object\": {…}}，或带 actions / issues / notes 的那块）")
    p.add_argument("--action", default="", help="drop：要删的动作名（--object 是要删的对象名）")
    # log
    p.add_argument("--purpose", default="", help="log：这次检查想确认什么")
    p.add_argument("--kind", default="", help="log：检查类型，随手填一个词（引用完整性/基数/冗余一致性…），只用于展示")
    p.add_argument("--tables", default="", help="log：这次检查涉及哪些表（资产名，逗号分隔，可省；只用于展示）")
    p.add_argument("--claim", default="", help="log：一句能判真假的主张，如 \"orphan_cnt = 0\"；log-profile：覆盖语句的默认主张；不写只留证")
    p.add_argument("--scope", default="", help="log：检查范围（如 data_date = '2026-12-18'），只用于展示")
    p.add_argument("--date", default="", help="check：数据日期（如 2026-12-18）——必带条件里的 <数据日期> 换成它；不写就用各表最新的一个分区")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log/log-profile：查询结果文本（内联）")
    p.add_argument("--sid", default="", help="log-profile：内联结果（--result）是哪条语句的（如 S001）")
    p.add_argument("--result-file", action="append", help="log/log-profile：结果文件，可给多次，也可给目录（log-profile 按文件名里的编号 S001 认；dbkit 的 JSON，或表头一行+数据行）")
    p.add_argument("--try", dest="try_", action="store_true", help="log：只试算不落账——按结果算出结论、数据实际是什么、实测摘要，看完再决定怎么写")
    # model
    p.add_argument("--model", default="", help="模型路径（默认 _internal/object/model.json）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in STAGES_WITHOUT_DIR and not str(args.object_dir or "").strip():
        parser.error("--object-dir 必填")
    args.assets = [x.strip() for item in (args.assets or []) for x in str(item).replace("；", ",").split(",") if x.strip()]
    args.tables = [x.strip() for x in args.tables.replace("；", ",").split(",") if x.strip()]
    if args.stage == "schema":
        print(om.model_schema_doc(), end="")
        return
    {"prepare": stage_prepare, "inspect": stage_inspect, "put": stage_put, "drop": stage_drop, "check": stage_check,
     "log-profile": stage_log_profile, "log": stage_log, "report": stage_report, "render": stage_render}[args.stage](args)


if __name__ == "__main__":
    main()

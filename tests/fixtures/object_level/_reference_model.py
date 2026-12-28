"""对象级的参考模型（我充当模型写的）与它做的跨表检查。

资产说明书是资产级技能的产出（见 _reference_manuals）；到了对象级，模型（这里是我）读各表的说明书与跨表事实，
判断：哪些表是「机会点」这个对象的主数据源 / 组成部分 / 关联对象，表和表用哪两列连、基数是多少，对象身上有哪些动作；
再用数据验证：关联列画像 + 自己写的检查（MODEL_CHECKS；SQL 在 sqlite 假库上真跑，主张由工具算真假）。

    MODEL_CHECKS                      模型做的检查（按这个顺序记账，编号 O001…）
    reference_model(facts, evidence)  模型本身：不给 evidence 是静态版（只凭说明书里的事实），给了是数据验证版
                                      ——静态版里"每个机会点至少有一个方案"是我的想当然，数据把它否了

以后做对象级技能，这份参考模型就是测试的底子；样例 docs/samples/object_level 由它生成。
"""

INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"

# ── 我（模型）做的跨表检查：SQL 我写，主张我写，真假由工具算 ──
RI, CD, RC = "引用完整性", "基数", "冗余一致性"
D = "2026-12-18"
MODEL_CHECKS = [
    {"kind": RI, "assets": [INFO, CUST], "claim": "orphan_cnt = 0",
     "purpose": "机会点.客户号 → 客户.客户号：孤立记录数",
     "sql": f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_info_d o LEFT JOIN dws.dim_customer c ON o.cust_id = c.cust_id "
            f"WHERE o.data_date = '{D}' AND c.cust_id IS NULL"},
    {"kind": RI, "assets": [PLAN, INFO], "claim": "orphan_cnt = 0",
     "purpose": "方案.机会点编号 → 机会点.机会点编号：孤立记录数",
     "sql": f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_plan_d p LEFT JOIN dws.dwb_opp_info_d o "
            f"ON p.opp_id = o.opp_id AND o.data_date = p.data_date WHERE p.data_date = '{D}' AND o.opp_id IS NULL"},
    {"kind": RI, "assets": [FCST, INFO], "claim": "orphan_cnt = 0",
     "purpose": "预测.机会点编号 → 机会点.机会点编号：孤立记录数",
     "sql": f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_fcst_m f LEFT JOIN dws.dwb_opp_info_d o "
            f"ON f.opp_id = o.opp_id AND o.data_date = f.data_date WHERE f.data_date = '{D}' AND o.opp_id IS NULL"},
    {"kind": RI, "assets": [FCST, INFO], "claim": "orphan_rate < 0.01",
     "purpose": "预测能关联到机会点的比例：孤立记录占比（想表达「基本能关联、有少数例外」就写带范围的主张）",
     "sql": f"SELECT ROUND(SUM(CASE WHEN o.opp_id IS NULL THEN 1 ELSE 0 END) * 1.0 / COUNT(*), 4) AS orphan_rate "
            f"FROM dws.dwb_opp_fcst_m f LEFT JOIN dws.dwb_opp_info_d o ON f.opp_id = o.opp_id AND o.data_date = f.data_date "
            f"WHERE f.data_date = '{D}'"},
    {"kind": RI, "assets": [APPL, INFO], "claim": "orphan_cnt = 0",
     "purpose": "审批单.回写的机会点编号 → 机会点.机会点编号：孤立记录数（不含空值）",
     "sql": f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_approval_d a LEFT JOIN dws.dwb_opp_info_d o "
            f"ON a.opp_id = o.opp_id AND o.data_date = a.data_date "
            f"WHERE a.data_date = '{D}' AND a.opp_id IS NOT NULL AND o.opp_id IS NULL"},
    {"kind": RI, "assets": [INFO, APPL], "claim": "orphan_cnt = 0",
     "purpose": "机会点.来源审批单号 → 审批单.审批单号：孤立记录数（不含空值），并统计来源审批单号为空的机会点",
     "sql": f"SELECT SUM(CASE WHEN o.apply_no IS NOT NULL AND a.apply_no IS NULL THEN 1 ELSE 0 END) AS orphan_cnt, "
            f"SUM(CASE WHEN o.apply_no IS NULL THEN 1 ELSE 0 END) AS blank_cnt "
            f"FROM dws.dwb_opp_info_d o LEFT JOIN dws.dwb_opp_approval_d a ON o.apply_no = a.apply_no AND a.data_date = o.data_date "
            f"WHERE o.data_date = '{D}'"},
    {"kind": CD, "assets": [INFO, APPL], "claim": "multi_cnt > 0",
     "purpose": "转化为多个机会点的审批单数量",
     "sql": f"SELECT COUNT(*) AS multi_cnt FROM (SELECT apply_no FROM dws.dwb_opp_info_d WHERE data_date = '{D}' "
            f"AND apply_no IS NOT NULL GROUP BY apply_no HAVING COUNT(*) > 1) t"},
    {"kind": RC, "assets": [PLAN, INFO], "claim": "diff_cnt = 0",
     "purpose": "方案.客户号 与 机会点当前客户号 的不一致行数",
     "sql": f"SELECT SUM(CASE WHEN p.cust_id <> o.cust_id THEN 1 ELSE 0 END) AS diff_cnt, COUNT(*) AS row_cnt, "
            f"COUNT(DISTINCT CASE WHEN p.cust_id <> o.cust_id THEN o.opp_id END) AS transferred_cnt "
            f"FROM dws.dwb_opp_plan_d p JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id AND o.data_date = p.data_date "
            f"WHERE p.data_date = '{D}'"},
    {"kind": CD, "assets": [INFO, PLAN, FCST], "claim": "",
     "purpose": "每个机会点平均的方案数、预测行数",
     "sql": f"SELECT ROUND((SELECT COUNT(*) FROM dws.dwb_opp_plan_d WHERE data_date = '{D}') * 1.0 / "
            f"(SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_plan_d WHERE data_date = '{D}'), 2) AS plans_per_opp, "
            f"ROUND((SELECT COUNT(*) FROM dws.dwb_opp_fcst_m WHERE data_date = '{D}' AND opp_id IN "
            f"(SELECT opp_id FROM dws.dwb_opp_info_d WHERE data_date = '{D}')) * 1.0 / "
            f"(SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_fcst_m WHERE data_date = '{D}' AND opp_id IN "
            f"(SELECT opp_id FROM dws.dwb_opp_info_d WHERE data_date = '{D}')), 2) AS fcst_rows_per_opp"},
    {"kind": CD, "assets": [INFO, PLAN], "claim": "no_plan_cnt = 0",
     "purpose": "每个机会点都有方案吗：没有方案的机会点数",
     "sql": f"SELECT COUNT(*) AS no_plan_cnt FROM dws.dwb_opp_info_d o WHERE o.data_date = '{D}' AND NOT EXISTS "
            f"(SELECT 1 FROM dws.dwb_opp_plan_d p WHERE p.opp_id = o.opp_id AND p.data_date = o.data_date)"},
    {"kind": CD, "assets": [INFO, FCST], "claim": "no_fcst_cnt = 0",
     "purpose": "每个机会点都有预测吗：没有预测的机会点数",
     "sql": f"SELECT COUNT(*) AS no_fcst_cnt FROM dws.dwb_opp_info_d o WHERE o.data_date = '{D}' AND NOT EXISTS "
            f"(SELECT 1 FROM dws.dwb_opp_fcst_m f WHERE f.opp_id = o.opp_id AND f.data_date = o.data_date)"},
]


def _fam(facts, asset, name):
    return next(g["id"] for g in next(a for a in facts["assets"] if a["name"] == asset)["groups"] if g["name"] == name)


def _origin(facts, asset, column):
    c = next(x for a in facts["assets"] if a["name"] == asset for x in a["columns"] if x["name"] == column)
    return "、".join(f"{o['table']}.{o['field']}" for o in c["origin"])


def _rel(facts, asset):
    return next(a for a in facts["assets"] if a["name"] == asset)["relations"][0]["text"]


def reference_model(facts: dict, evidence: dict = None) -> dict:
    """我（模型）写的对象语义模型。静态版只凭各表说明书里的事实；数据验证版带检查编号与数字。"""
    A = {a["name"]: a for a in facts["assets"]}
    ck = {c["id"]: c for c in (evidence or {}).get("checks") or []}

    def row(cid):
        c = ck.get(cid)
        return dict(zip(c["columns"], c["rows"][0])) if c and c.get("rows") else {}

    def res(cid):
        c = ck.get(cid)
        return ", ".join(f"{k}={v}" for k, v in zip(c["columns"], c["rows"][0])) if c and c.get("rows") else ""

    def num(cid, col):
        v = row(cid).get(col)
        if v is None:
            return None
        f = float(v)                                   # 结果可能来自库（数字）也可能来自模型记下的文本（字符串）
        return int(f) if f.is_integer() else f

    data = evidence is not None
    conf = "data" if data else "static"
    n_opp = n_from = n_direct = n_split = n_stale = n_transferred = n_orphan = plans_per = fcst_per = n_no_plan = n_no_fcst = None
    if data:
        prof = {(r["asset"], r["column"]): r for r in (evidence.get("profile") or {}).get("rows") or []}
        n_opp = prof.get((INFO, "opp_id"), {}).get("row_cnt")
        n_direct = num("O006", "blank_cnt")
        n_from = n_opp - n_direct if n_opp is not None and n_direct is not None else None
        n_split, n_stale, n_transferred = num("O007", "multi_cnt"), num("O008", "diff_cnt"), num("O008", "transferred_cnt")
        n_orphan = num("O003", "orphan_cnt")
        plans_per, fcst_per = num("O009", "plans_per_opp"), num("O009", "fcst_rows_per_opp")
        n_no_plan, n_no_fcst = num("O010", "no_plan_cnt"), num("O011", "no_fcst_cnt")

    def col(asset, column):
        return {"asset": asset, "column": column}

    def src(asset, family, column):
        return {"asset": asset, "family": _fam(facts, asset, family), "column": column}

    def ev_etl(asset):
        return f"{asset} 的加工逻辑：{_rel(facts, asset)}"

    def ev_lineage(a, b, note):
        return f"两列物理来源不同（{a[0]}.{a[1]} ← {_origin(facts, *a)}；{b[0]}.{b[1]} ← {_origin(facts, *b)}）：{note}"

    def ev_data(cid, text):
        return f"{cid} {text}" if data else None

    def ev_list(*items):
        return [x for x in items if x]

    has = lambda name: name in ck  # noqa: E731
    def ok(cid):
        return "" if cid not in ck else ("成立" if ck[cid]["holds"] else "不成立")

    properties = [
        {"name": "基本信息", "items": [
            {"name": "机会点名称", "source": src(INFO, "基本信息", "opp_name"),
             "copies": [{"asset": PLAN, "family": _fam(facts, PLAN, "引用副本"), "note": "与主数据源血缘同源"}],
             "evidence": ev_list(f"两表 {PLAN}.opp_name 与 {INFO}.opp_name 物理来源相同（{_origin(facts, INFO, 'opp_name')}）"),
             "confirmation": "static"},
            {"name": "产品代码", "source": src(INFO, "基本信息", "prod_code"), "copies": [], "evidence": [], "confirmation": "static"},
            {"name": "预计成交日期", "source": src(INFO, "基本信息", "expect_date"), "copies": [], "evidence": [], "confirmation": "static"}]},
        {"name": "金额", "items": [
            {"name": "机会点金额", "source": src(INFO, "机会点金额", "opp_amt"),
             "measure": "可跨机会点求和；同一机会点跨数据日期不可累加（各日期均为全量快照）", "copies": [],
             "evidence": [f"{INFO} 的资产说明书：度量「机会点金额」"], "confirmation": "static"}]},
        {"name": "阶段与结果", "items": [
            {"name": "阶段", "source": src(INFO, "阶段与状态", "stage_name"), "copies": [], "evidence": [], "confirmation": "static"},
            {"name": "结果", "source": src(INFO, "阶段与状态", "status_name"), "copies": [], "evidence": [], "confirmation": "static"}]},
    ]
    parts = [
        {"name": "方案", "kind": "明细", "source": PLAN, "grain": "每个方案一行",
         "key": ["plan_id"], "attach_key": ["opp_id"], "cardinality": "1:N",
         "per_object": f"平均 {plans_per} 个" if plans_per is not None else "",
         "properties": [
             {"name": "方案名称", "source": src(PLAN, "方案内容", "plan_name"), "evidence": [], "confirmation": "static"},
             {"name": "方案版本", "source": src(PLAN, "方案内容", "plan_ver"), "evidence": [], "confirmation": "static"},
             {"name": "生效日期", "source": src(PLAN, "方案内容", "eff_date"), "evidence": [], "confirmation": "static"},
             {"name": "方案金额", "source": src(PLAN, "方案金额", "plan_amt"), "measure": "可跨方案求和；同一方案跨数据日期不可累加",
              "evidence": [f"{PLAN} 的资产说明书：度量「方案金额」"], "confirmation": "static"},
             {"name": "方案状态", "source": src(PLAN, "方案状态", "plan_status_name"),
              "values": ["草稿", "已提交", "已确认"], "evidence": [f"{PLAN} 的资产说明书：枚举「方案状态」"], "confirmation": "static"}],
         "carried_copies": [{"asset": PLAN, "columns": ["opp_name", "cust_id"],
                             "note": "方案表另含机会点名称与客户号两份冗余列；其中客户号为失效副本，见关系「属于客户」"}],
         "evidence": ev_list(f"{PLAN} 的说明书：主体「机会点方案」，粒度键 plan_id + data_date"),
         "confirmation": "static"},
        {"name": "预测", "kind": "度量", "source": FCST, "grain": "每个机会点每月一行",
         "key": ["opp_id", "fcst_month"], "attach_key": ["opp_id"], "cardinality": "1:N",
         "per_object": f"每个机会点 {fcst_per} 行" if fcst_per is not None else "",
         "properties": [
             {"name": "预测金额", "source": src(FCST, "预测度量", "fcst_amt"), "measure": "可跨机会点、跨月份求和；同一机会点同一月份跨数据日期不可累加",
              "evidence": [f"{FCST} 的资产说明书：度量「预测金额」"], "confirmation": "static"},
             {"name": "预测数量", "source": src(FCST, "预测度量", "fcst_qty"), "measure": "可跨机会点、跨月份求和",
              "evidence": [f"{FCST} 的资产说明书：度量「预测数量」"], "confirmation": "static"},
             {"name": "预测版本", "source": src(FCST, "预测版本", "fcst_version"), "evidence": [], "confirmation": "static"},
             {"name": "预测日期", "source": src(FCST, "预测版本", "fcst_date"), "evidence": [], "confirmation": "static"}],
         "carried_copies": [],
         "evidence": ev_list(f"{FCST} 的说明书：主体「机会点预测」，粒度键 opp_id + fcst_month + data_date"),
         "confirmation": "static"},
    ]
    relations = [
        {"kind": "组合", "name": "包含方案", "from": "机会点", "to": "方案",
         "multiplicity": {"from": "1", "to": "0..N" if has("O010") and ck["O010"]["holds"] is False else "1..N"},
         "keys": [{"from": col(INFO, "opp_id"), "to": col(PLAN, "opp_id"), "reliable": True}],
         "evidence": ev_list(ev_etl(PLAN), ev_data("O002", f"每个方案都能关联到机会点（{res('O002')}），{ok('O002') if has('O002') else ''}"),
                             ev_data("O009", f"平均每个机会点 {plans_per} 个方案"),
                             ev_data("O010", f"每个机会点都有方案：{ok('O010')}，{n_no_plan} 个机会点没有方案")),
         "confirmation": "data" if has("O002") else "static",
         "notes": [f"并非每个机会点都有方案：{n_no_plan} 个没有"] if n_no_plan else []},
        {"kind": "组合", "name": "包含预测", "from": "机会点", "to": "预测",
         "multiplicity": {"from": "0..1" if n_orphan else "1", "to": "0..N" if has("O011") and ck["O011"]["holds"] is False else "1..N"},
         "keys": [{"from": col(INFO, "opp_id"), "to": col(FCST, "opp_id"), "reliable": True}],
         "evidence": ev_list(ev_lineage((FCST, "opp_id"), (INFO, "opp_id"), "ETL 加工中无关联，仅凭同名不足以认定"),
                             ev_data("O004", f"孤立记录占比 {row('O004').get('orphan_rate')}，{ok('O004')}"),
                             ev_data("O003", f"每条预测都能关联到机会点：{ok('O003')}，{n_orphan} 条孤立记录"),
                             ev_data("O009", f"有预测的机会点平均 {fcst_per} 行"),
                             ev_data("O011", f"每个机会点都有预测：{ok('O011')}，{n_no_fcst} 个机会点没有预测")),
         "confirmation": "data" if has("O003") else "static", "warn": f"{n_orphan} 条孤立记录" if n_orphan else "",
         "notes": [f"预测表存在 {n_orphan} 行无法关联到机会点的记录（疑为已删除机会点的遗留预测）"] if n_orphan else []},
        {"kind": "来源", "name": "来源于审批单", "from": "机会点", "to": "审批单",
         "multiplicity": {"from": "0..N", "to": "0..1"}, "produced_by": "审批通过并转化",
         "keys": [{"from": col(INFO, "apply_no"), "to": col(APPL, "apply_no"), "reliable": True},
                  {"from": col(INFO, "opp_id"), "to": col(APPL, "opp_id"), "reliable": False, "issue": "回写仅记首个", "issue_on": "to",
                   "note": f"审批表回写仅记录首个机会点：{n_split} 张审批单各拆分为 2 个，其余会遗漏" if n_split else "审批表回写仅记录首个机会点"}],
         "evidence": ev_list(ev_lineage((INFO, "apply_no"), (APPL, "apply_no"), "审批通过后由审批表回写，机会点记录来源单号"),
                             ev_data("O005", f"回写编号均可关联（{res('O005')}），{ok('O005')}"),
                             ev_data("O006", f"来源单号均可关联（orphan_cnt={row('O006').get('orphan_cnt')}），{ok('O006')}；apply_no 为空 {n_direct} 个"),
                             ev_data("O007", f"拆分为多个机会点的审批单 {n_split} 张")),
         "confirmation": "data" if has("O005") else "static",
         "notes": [f"审批转化 {n_from} 个，直接创建 {n_direct} 个"] if n_from is not None else []},
        {"kind": "关联", "name": "属于客户", "from": "机会点", "to": "客户",
         "multiplicity": {"from": "0..N", "to": "1"}, "changed_by": "客户转派" if has("O008") else "",
         "keys": [{"from": col(INFO, "cust_id"), "to": col(CUST, "cust_id"), "reliable": True}]
                 + ([{"from": col(PLAN, "cust_id"), "to": col(CUST, "cust_id"), "reliable": False, "issue": "副本已过期", "issue_on": "from",
                      "note": f"方案表的客户号为创建方案时的冗余列：{n_stale} 行与机会点当前客户不一致"}]
                    if has("O008") else []),
         "evidence": ev_list(ev_etl(INFO), ev_lineage((PLAN, "cust_id"), (INFO, "cust_id"), "方案表的客户号为创建方案时的冗余列"),
                             ev_data("O001", f"孤立机会点 {res('O001')}，{ok('O001')}"),
                             ev_data("O008", f"冗余列与当前值不一致 {n_stale} 行，{ok('O008')}")),
         "confirmation": "data" if has("O001") else "static",
         "notes": [f"{n_transferred} 个机会点发生过客户转派；其在方案表中的冗余客户号仍为转派前的值"] if n_transferred else []},
        {"kind": "关联", "name": "针对产品", "from": "机会点", "to": "产品", "multiplicity": {"from": "0..N", "to": "1"},
         "keys": [{"from": col(INFO, "prod_code")}],
         "target": {"known": False, "note": "本次输入未包含产品对象的数据源，仅有产品代码"},
         "evidence": [f"{INFO}.prod_code 全链路直取自 {_origin(facts, INFO, 'prod_code')}"], "confirmation": "static", "notes": []},
        {"kind": "关联", "name": "由客户经理负责", "from": "机会点", "to": "客户经理", "multiplicity": {"from": "0..N", "to": "1"},
         "keys": [{"from": col(INFO, "manager_id")}],
         "target": {"known": False, "note": "本次输入未包含客户经理对象的数据源，仅有编号"},
         "evidence": [f"{INFO}.manager_id 全链路直取自 {_origin(facts, INFO, 'manager_id')}"], "confirmation": "static", "notes": []},
    ]
    actions = [
        {"name": "审批通过并转化", "acts_on": "机会点", "effect": "创建对象，并建立关系「来源于审批单」",
         "recorded_in": [{"asset": APPL, "columns": ["approve_status_name", "approve_date", "opp_id"]},
                         {"asset": INFO, "columns": ["apply_no"]}],
         "basis": "事件记录", "confirmation": "data" if has("O005") else "static",
         "evidence": ev_list(f"{APPL} 的说明书：族「审批结果」记了审批状态与审批日期；「回写的机会点编号」只在通过后回写",
                             ev_data("O007", f"拆分为多个机会点的审批单 {n_split} 张")),
         "notes": [f"一张审批单可拆分为多个机会点（{n_split} 张各 2 个）；审批表仅回写首个"] if n_split else []},
        {"name": "直接创建", "acts_on": "机会点", "effect": "创建对象；无来源审批单",
         "recorded_in": [{"asset": INFO, "columns": ["apply_no"]}], "basis": "状态快照",
         "confirmation": "data" if has("O006") else "static",
         "evidence": ev_list(f"{INFO} 的说明书：apply_no 为空表示这个机会点不是审批转来的", ev_data("O006", f"apply_no 为空 {n_direct} 个")),
         "notes": [f"无独立记录列；以 apply_no 为空识别，共 {n_direct} 个"] if n_direct is not None else []},
        {"name": "阶段推进", "acts_on": "机会点", "effect": "变更属性「阶段」",
         "recorded_in": [{"asset": INFO, "columns": ["stage_code", "stage_name"]}], "basis": "状态快照",
         "evidence": [f"{INFO} 的说明书：枚举「阶段名称」"], "confirmation": "static", "notes": ["无历史流水：无法追溯推进时间"]},
        {"name": "赢单 / 输单", "acts_on": "机会点", "effect": "变更属性「结果」",
         "recorded_in": [{"asset": INFO, "columns": ["status_name"]}], "basis": "状态快照",
         "evidence": [f"{INFO} 的说明书：枚举「状态」"], "confirmation": "static", "notes": []},
        {"name": "方案创建 / 提交 / 确认", "acts_on": "方案", "effect": "变更属性「方案状态」",
         "recorded_in": [{"asset": PLAN, "columns": ["plan_status_name"]}], "basis": "状态快照",
         "evidence": [f"{PLAN} 的说明书：枚举「方案状态」"], "confirmation": "static", "notes": []},
        {"name": "预测更新", "acts_on": "预测", "effect": "产生新版本的预测",
         "recorded_in": [{"asset": FCST, "columns": ["fcst_version", "fcst_date"]}], "basis": "状态快照",
         "evidence": [f"{FCST} 的说明书：族「预测版本」"], "confirmation": "static", "notes": []},
    ] + ([{"name": "客户转派", "acts_on": "机会点", "effect": "变更所属客户",
           "recorded_in": [{"asset": INFO, "columns": ["cust_id"]}], "basis": "数据推断", "confirmation": "data",
           "evidence": ev_list(ev_data("O008", f"方案表冗余客户号与机会点当前客户号不一致 {n_stale} 行，涉及 {n_transferred} 个机会点，{ok('O008')}")),
           "notes": [f"无直接记录；由方案表冗余客户号与机会点当前客户号的不一致推断：{n_transferred} 个机会点发生转派，"
                     f"其 {n_stale} 个方案的冗余客户号未同步"] if n_transferred else []}]
          if has("O008") else [])   # 静态版里没有它：这是数据查出来才知道的动作
    sources = [
        {"asset": INFO, "role": "主数据源", "grain": "每个机会点一行", "note": ""},
        {"asset": PLAN, "role": "组成部分的数据源", "grain": "每个方案一行", "note": "组成部分「方案」"},
        {"asset": FCST, "role": "组成部分的数据源", "grain": "每个机会点每月一行", "note": "组成部分「预测」"},
        {"asset": APPL, "role": "关联对象的数据源", "grain": "每张审批单一行", "note": "关联对象「审批单」；对象由它转化而来"},
        {"asset": CUST, "role": "关联对象的数据源", "grain": "每个客户一行", "note": "关联对象「客户」"},
    ]
    issues = [
        {"kind": "引用悬空", "text": f"预测表有 {n_orphan} 行无法关联到机会点（疑为已删除机会点的遗留预测）",
         "affects": ["包含预测"], "evidence": [f"O003：{res('O003')}"]},
        {"kind": "冗余副本失效", "text": f"方案表的客户号为创建方案时的冗余列，{n_stale} 行与机会点当前客户号不一致"
                                       f"（涉及 {n_transferred} 个发生转派的机会点）",
         "affects": ["属于客户", "客户转派"], "evidence": [f"O008：diff_cnt={n_stale}"]},
        {"kind": "回写不完整", "text": f"审批表回写的机会点编号仅记录首个，{n_split} 张审批单各拆分为 2 个机会点",
         "affects": ["来源于审批单", "审批通过并转化"], "evidence": [f"O007：multi_cnt={n_split}"]},
    ]
    return {
        "schema_version": "1.0",
        "object": {
            "name": "机会点",
            "source": INFO,
            "grain": "每个机会点一行",
            "definition": "一个可能成交的销售机会：归属于一个客户、针对一个产品、具有金额与所处阶段；由审批单转化或直接创建，并关联方案与预测。",
            "key": {"name": "机会点编号", "column": "opp_id"},
            "identity_in": [
                {"asset": INFO, "columns": ["opp_id"], "unique": True, "how": "对象的主数据源：一行对应一个机会点"},
                {"asset": PLAN, "columns": ["opp_id"], "unique": False, "how": "外键：每个方案引用所属机会点"},
                {"asset": FCST, "columns": ["opp_id"], "unique": False, "how": "外键：每个机会点按月一行"},
                {"asset": APPL, "columns": ["opp_id"], "unique": True, "how": "审批通过后回写；仅记录首个，未通过的为空"}],
            "state": [
                {"name": "阶段", "asset": INFO, "column": "stage_name", "code_column": "stage_code",
                 "values": ["初步接触", "需求确认", "方案报价", "商务谈判"],
                 "flow": "初步接触 → 需求确认 → 方案报价 → 商务谈判", "note": "单向顺序推进（代码 10 → 40）",
                 "evidence": [f"{INFO} 的说明书：枚举「阶段名称」"], "confirmation": "static"},
                {"name": "结果", "asset": INFO, "column": "status_name", "values": ["进行中", "已赢", "已输"],
                 "flow": "进行中 → 已赢 | 已输", "note": "终态二选一",
                 "evidence": [f"{INFO} 的说明书：枚举「状态」"], "confirmation": "static"}],
            "classifications": [
                {"name": "创建方式", "by": col(INFO, "apply_no"),
                 "values": ([{"value": "审批转化", "count": n_from}, {"value": "直接创建", "count": n_direct}]
                            if n_from is not None else [{"value": "审批转化"}, {"value": "直接创建"}]),
                 "evidence": ev_list(f"{INFO} 的说明书：apply_no 为空表示不是审批转来的",
                                     ev_data("O006", f"apply_no 为空（直接创建）{n_direct} 个")),
                 "confirmation": "data" if has("O006") else "static"}],
            "time_basis": "日快照（data_date）：每日保留全部机会点的当前状态",
            "count": n_opp,
            "evidence": ev_list(f"{INFO} 的资产说明书：主体为「机会点」，粒度键 opp_id + data_date（已验证）",
                                "审批通过后转化为机会点（审批表回写 opp_id，机会点记录 apply_no）",
                                "方案、预测均以 opp_id 与机会点关联",
                                f"现有数量取自关联列画像：{INFO}.opp_id 所在行数 {n_opp}" if n_opp is not None else None),
            "confirmation": "static",            # 对象标识是否唯一沿用主数据源说明书的粒度键检查，这里没有自己的检查
        },
        "properties": properties, "parts": parts, "relations": relations, "actions": actions,
        "sources": sources,
        "issues": issues if data else [],
        "notes": [
            "本层只描述关系与动作，不保存取数路径；路径在提问时基于关系即时推导。",
            "关系的证据分为：ETL 加工中已关联 > 血缘同源 > 仅同名并经数据验证。",
            "一条关系可包含多组关联键：有效键可用于取数，失效键标注原因。",
            "多数动作仅保留当前状态、无历史流水" + ("；「客户转派」为数据推断。" if has("O008") else "。"),
            "产品、客户经理两个关联对象在本次输入中没有数据源，仅记录代码。",
            "预测表与审批表之间不存在可直接关联的字段，需经机会点信息表连通。",
        ],
    }

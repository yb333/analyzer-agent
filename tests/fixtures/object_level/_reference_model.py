"""对象级的参考模型（我充当模型写的）：一张网 + 我做的跨表检查。

资产说明书是资产级技能的产出（见 _reference_manuals）；到了对象级，模型（这里是我）读各表的说明书与按"指向"分页的事实，
判断：哪些表描述同一个对象（圈）、哪张表的哪一列装的是哪个对象的标识（指向，底料）、角色名叫什么、对象身上有哪些动作；
再用数据验证：指向检查（工具按我写的指向起草，每组指向一行）+ 自己写的检查（MODEL_CHECKS；SQL 在 sqlite 假库上真跑，
主张由工具算真假）。边只到主表、同一个对象的两组键可以直接 join、没有主表的对象悬空——都是工具从指向推出来的。

    MODEL_CHECKS                      模型做的检查（按这个顺序记账，编号接着指向检查往后排）
    reference_model(facts, evidence)  模型本身：不给 evidence 是静态版（只凭说明书里的事实），给了是数据验证版
                                      ——静态版里"每个机会点至少有一个方案"是我的想当然，数据把它否了
    reference_blocks(model)           把模型拆成一块一块（put 的单位），走 CLI 流程用

以后做对象级技能，这份参考模型就是测试的底子；样例 docs/samples/object_level 由它生成。
"""

INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"
THRESHOLD_CLAIM = "all(match_rate >= 0.99)"      # 机会点的指向检查：预测表有 3 行挂不到机会点，我按"基本能匹配、有少数例外"记

# ── 我（模型）做的跨表检查：SQL 我写，主张我写，真假由工具算 ──
RI, CD, RC = "引用完整性", "基数", "冗余一致性"
D = "2026-12-18"
MODEL_CHECKS = [
    {"kind": RI, "assets": [FCST, INFO], "claim": "orphan_rate < 0.01",
     "purpose": "预测能关联到机会点的比例：孤立记录占比（想表达「基本能关联、有少数例外」就写带范围的主张）",
     "sql": f"SELECT ROUND(SUM(CASE WHEN o.opp_id IS NULL THEN 1 ELSE 0 END) * 1.0 / COUNT(*), 4) AS orphan_rate "
            f"FROM dws.dwb_opp_fcst_m f LEFT JOIN dws.dwb_opp_info_d o ON f.opp_id = o.opp_id AND o.data_date = f.data_date "
            f"WHERE f.data_date = '{D}'"},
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
    """我（模型）写的对象语义模型（网）。静态版只凭各表说明书里的事实；数据验证版带检查编号、匹配率与数字。"""
    A = {a["name"]: a for a in facts["assets"]}
    ck = {c["id"]: c for c in (evidence or {}).get("checks") or []}
    rows = {(r.get("object"), r.get("asset"), r.get("column")): r for r in ((evidence or {}).get("profile") or {}).get("rows") or []}
    by_purpose = {c["purpose"]: i for i, c in ck.items()}            # 检查编号按目的找，不写死（指向检查排在前面）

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
        f = float(v)
        return int(f) if f.is_integer() else f

    def cid(prefix):
        return next((i for purpose, i in by_purpose.items() if purpose.startswith(prefix)), "")

    data = evidence is not None
    C_RATE, C_BLANK, C_MULTI, C_DIFF, C_AVG, C_NOPLAN, C_NOFCST = (cid(x) for x in (
        "预测能关联到机会点", "机会点.来源审批单号", "转化为多个机会点", "方案.客户号", "每个机会点平均", "每个机会点都有方案吗", "每个机会点都有预测吗"))
    n_opp = A[INFO].get("rows")
    n_direct = n_split = n_stale = n_transferred = n_orphan = plans_per = fcst_per = n_no_plan = n_no_fcst = None
    fcst_rate = None
    stmt = {}
    if data:
        n_direct = num(C_BLANK, "blank_cnt")
        n_split, n_stale, n_transferred = num(C_MULTI, "multi_cnt"), num(C_DIFF, "diff_cnt"), num(C_DIFF, "transferred_cnt")
        plans_per, fcst_per = num(C_AVG, "plans_per_opp"), num(C_AVG, "fcst_rows_per_opp")
        n_no_plan, n_no_fcst = num(C_NOPLAN, "no_plan_cnt"), num(C_NOFCST, "no_fcst_cnt")
        r = rows.get(("机会点", FCST, "opp_id")) or {}
        n_orphan = r.get("orphan_cnt")
        fcst_rate = f"{float(r['match_rate']) * 100:.1f}%" if r.get("match_rate") is not None else None
        for c in ck.values():                      # 指向检查的编号：按语句找
            if c.get("sid") and c["kind"] == "指向检查":
                stmt[c["sid"]] = c["id"]

    def col(asset, column):
        return {"asset": asset, "column": column}

    def src(asset, family, column):
        return {"asset": asset, "family": _fam(facts, asset, family), "column": column}

    def ev_etl(asset):
        return f"{asset} 的加工逻辑：{_rel(facts, asset)}"

    def ev_data(cid, text):
        return f"{cid} {text}" if data else None

    def ev_list(*items):
        return [x for x in items if x]

    has = lambda name: name in ck  # noqa: E731

    def ok(cid):
        return "" if cid not in ck else ("成立" if ck[cid]["holds"] else "不成立")

    def member(asset, role, note=""):
        return {"asset": asset, "role": role, "note": note}

    def pointer(asset, column, role, evidence, notes=(), reliable=True, issue="", to=""):
        """一条指向：asset.column 装的是对象的标识，对到对象的 to 列（这组样例里各表都存同名列）。"""
        return {"asset": asset, "column": column, "to": to or column, "role": role, "reliable": reliable, "issue": issue,
                "evidence": evidence, "notes": list(notes)}

    def pointer_ev(sid_key, asset, column, extra=()):
        """指向的依据：证据 + 数据验证版里那一条指向检查的结论。"""
        r = rows.get((sid_key, asset, column)) or {}
        base = list(extra)
        if data and r:
            verdict = "全部匹配" if r.get("identity") is True else ("阈值内" if r.get("holds") is True else "没对上")
            base.append(f"指向检查 {stmt.get(r.get('sid'), '')}：{verdict}（非空 {r.get('notnull_cnt')}、在主表找到 {r.get('matched_cnt')}、"
                        f"匹配率 {float(r['match_rate']) * 100:.1f}%）" if r.get("match_rate") is not None else "")
        return [x for x in base if x]

    objects = [
        {"name": "机会点", "source": INFO, "key": {"name": "机会点编号", "column": "opp_id"}, "grain": "每个机会点一行",
         "definition": "一个可能成交的销售机会：归属于一个客户、针对一个产品、具有金额与所处阶段；由审批单转化或直接创建，并关联方案与预测。",
         "members": [member(INFO, "主表", "对象的主数据源：一行一个机会点"),
                     member(PLAN, "方案明细", f"每个机会点{'平均 ' + str(plans_per) + ' 个' if plans_per is not None else ''}方案；不是每个机会点都有"
                              + (f"（{n_no_plan} 个没有）" if n_no_plan else "")),
                     member(FCST, "预测（按月）", f"每个机会点每月一行；有预测的机会点平均 {fcst_per} 行" if fcst_per is not None else "每个机会点每月一行")],
         "pointers": [
             pointer(PLAN, "opp_id", "所属机会点", pointer_ev("机会点", PLAN, "opp_id", [ev_etl(PLAN), "同名"]),
                     notes=[]),
             pointer(FCST, "opp_id", "所属机会点", pointer_ev("机会点", FCST, "opp_id",
                     ["两列物理来源不同（预测 ← ods.ods_opp_fcst.opp_id；机会点 ← ods.ods_opp_info.opp_id）：加工里没关联过，只凭同名，靠数据验证"]),
                     notes=[f"{n_orphan} 行挂不到机会点（疑为已删除机会点的遗留预测），匹配率 {fcst_rate}：基本能匹配，按阈值记"] if n_orphan else []),
             pointer(APPL, "opp_id", "转化后的机会点", pointer_ev("机会点", APPL, "opp_id", ["同名；审批通过后由审批表回写"]),
                     notes=[f"回写仅记首个：{n_split} 张审批单各拆成 2 个机会点，其余会遗漏" if n_split else "审批表回写仅记录首个机会点"])],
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
              "values": ([{"value": "审批转化", "count": n_opp - n_direct if n_opp is not None and n_direct is not None else None},
                          {"value": "直接创建", "count": n_direct}] if n_direct is not None else [{"value": "审批转化"}, {"value": "直接创建"}]),
              "evidence": ev_list(f"{INFO} 的说明书：apply_no 为空表示不是审批转来的", ev_data(C_BLANK, f"apply_no 为空（直接创建）{n_direct} 个")),
              "confirmation": "data" if has(C_BLANK) else "static"}],
         "time_basis": "日快照（data_date）：每日保留全部机会点的当前状态", "count": n_opp,
         "evidence": ev_list(f"{INFO} 的资产说明书：主体为「机会点」，粒度键 opp_id + data_date（已验证）",
                             "审批通过后转化为机会点（审批表回写 opp_id，机会点记录 apply_no）",
                             "方案、预测、审批单都以 opp_id 指向机会点"),
         "confirmation": "static",            # 对象标识是否唯一沿用主数据源说明书的粒度键检查，这里没有自己的检查
         "properties": [
             {"name": "基本信息", "items": [
                 {"name": "机会点名称", "source": src(INFO, "基本信息", "opp_name"),
                  "copies": [{"asset": PLAN, "family": _fam(facts, PLAN, "引用副本"), "note": "与主数据源血缘同源"}],
                  "evidence": [f"两表 {PLAN}.opp_name 与 {INFO}.opp_name 物理来源相同（{_origin(facts, INFO, 'opp_name')}）"],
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
             {"name": "方案的属性", "items": [
                 {"name": "方案名称", "source": src(PLAN, "方案内容", "plan_name"), "evidence": [], "confirmation": "static"},
                 {"name": "方案金额", "source": src(PLAN, "方案金额", "plan_amt"),
                  "measure": "可跨方案求和；同一方案跨数据日期不可累加", "evidence": [f"{PLAN} 的资产说明书：度量「方案金额」"], "confirmation": "static"},
                 {"name": "方案状态", "source": src(PLAN, "方案状态", "plan_status_name"), "values": ["草稿", "已提交", "已确认"],
                  "evidence": [f"{PLAN} 的资产说明书：枚举「方案状态」"], "confirmation": "static"}]},
             {"name": "预测的属性", "items": [
                 {"name": "预测金额", "source": src(FCST, "预测度量", "fcst_amt"),
                  "measure": "可跨机会点、跨月份求和；同一机会点同一月份跨数据日期不可累加",
                  "evidence": [f"{FCST} 的资产说明书：度量「预测金额」"], "confirmation": "static"}]}],
         "notes": []},
        {"name": "客户", "source": CUST, "key": {"name": "客户ID", "column": "cust_id"}, "grain": "每个客户一行",
         "definition": "银行的一个客户（个人或企业）：有机会点、方案、审批单都指向它；当前态，不留历史。",
         "members": [member(CUST, "主表")],
         "pointers": [
             pointer(INFO, "cust_id", "所属客户", pointer_ev("客户", INFO, "cust_id", [ev_etl(INFO), "同名"])),
             pointer(PLAN, "cust_id", "建方案时的客户", pointer_ev("客户", PLAN, "cust_id",
                     [f"两列物理来源不同（方案 ← {_origin(facts, PLAN, 'cust_id')}；机会点 ← {_origin(facts, INFO, 'cust_id')}）：建方案时的副本"])),
             pointer(APPL, "cust_id", "申请客户", pointer_ev("客户", APPL, "cust_id", ["同名"]))],
         "time_basis": "当前态（MERGE 按客户号合并，不留历史）", "count": A[CUST].get("rows"),
         "evidence": [f"{CUST} 的资产说明书：主体为「客户」，粒度键 cust_id（已验证）", "被机会点、方案、审批单三张表指着"],
         "confirmation": "static", "properties": [], "notes": []},
        {"name": "审批单", "source": APPL, "key": {"name": "审批单号", "column": "apply_no"}, "grain": "每张审批单一行",
         "definition": "一次业务申请的审批记录：通过后转化为机会点（审批表回写首个机会点编号）。",
         "members": [member(APPL, "主表")],
         "pointers": [pointer(INFO, "apply_no", "来源审批单", pointer_ev("审批单", INFO, "apply_no",
                      [f"两列物理来源不同（机会点 ← {_origin(facts, INFO, 'apply_no')}；审批单 ← {_origin(facts, APPL, 'apply_no')}）：审批通过后回写"]),
                      notes=[f"为空 = 机会点是直接创建的（{n_direct} 个）" if n_direct is not None else "为空 = 机会点是直接创建的"])],
         "time_basis": "日快照（data_date）", "count": A[APPL].get("rows"),
         "evidence": ev_list(f"{APPL} 的资产说明书：主体为「机会点审批单」，粒度键 apply_no + data_date（已验证）",
                             ev_data(C_MULTI, f"拆分为多个机会点的审批单 {n_split} 张")),
         "confirmation": "static", "properties": [], "notes": []},
        {"name": "产品", "source": None, "key": {"name": "产品代码", "column": "prod_code"},
         "definition": "业务产品：机会点针对它、审批单申请它；本次输入没有它的主表，只有代码列。",
         "members": [],
         "pointers": [pointer(INFO, "prod_code", "针对的产品", [f"{INFO}.prod_code 全链路直取自 {_origin(facts, INFO, 'prod_code')}"]),
                      pointer(APPL, "prod_code", "申请的产品", [f"{APPL}.prod_code 全链路直取自 {_origin(facts, APPL, 'prod_code')}"])],
         "time_basis": "", "evidence": ["本次输入没有以产品代码为键的表"], "confirmation": "static", "properties": [],
         "notes": ["网里没有它的主表：不画边；机会点与审批单都装了产品代码，两组键可以直接 join"]},
        {"name": "客户经理", "source": None, "key": {"name": "客户经理编号", "column": "manager_id"},
         "definition": "负责机会点或客户的员工；本次输入没有员工表，只有编号列。",
         "members": [],
         "pointers": [pointer(INFO, "manager_id", "机会点的客户经理", [f"{INFO}.manager_id 全链路直取自 {_origin(facts, INFO, 'manager_id')}"]),
                      pointer(CUST, "manager_id", "客户的客户经理", [f"{CUST}.manager_id 全链路直取自 {_origin(facts, CUST, 'manager_id')}"])],
         "time_basis": "", "evidence": ["本次输入没有员工表"], "confirmation": "static", "properties": [],
         "notes": ["两个角色是同一种编号：机会点的客户经理 = 客户的客户经理，可以直接 join"]},
        {"name": "区域", "source": None, "key": {"name": "区域编码", "column": "region_id"},
         "definition": "客户所属的区域；本次输入没有区域表，只有编码列。",
         "members": [],
         "pointers": [pointer(CUST, "region_id", "所属区域", [f"{CUST}.region_id 全链路直取自 {_origin(facts, CUST, 'region_id')}"])],
         "time_basis": "", "evidence": ["本次输入没有区域表"], "confirmation": "static", "properties": [], "notes": []},
    ]
    actions = [
        {"name": "审批通过并转化", "acts_on": "机会点", "effect": "创建对象，并把机会点指向来源审批单",
         "recorded_in": [{"asset": APPL, "columns": ["approve_status_name", "approve_date", "opp_id"]},
                         {"asset": INFO, "columns": ["apply_no"]}],
         "basis": "事件记录", "confirmation": "data" if has(C_MULTI) else "static",
         "evidence": ev_list(f"{APPL} 的说明书：族「审批结果」记了审批状态与审批日期；「回写的机会点编号」只在通过后回写",
                             ev_data(C_MULTI, f"拆分为多个机会点的审批单 {n_split} 张")),
         "notes": [f"一张审批单可拆分为多个机会点（{n_split} 张各 2 个）；审批表仅回写首个"] if n_split else []},
        {"name": "直接创建", "acts_on": "机会点", "effect": "创建对象；无来源审批单",
         "recorded_in": [{"asset": INFO, "columns": ["apply_no"]}], "basis": "状态快照",
         "confirmation": "data" if has(C_BLANK) else "static",
         "evidence": ev_list(f"{INFO} 的说明书：apply_no 为空表示这个机会点不是审批转来的", ev_data(C_BLANK, f"apply_no 为空 {n_direct} 个")),
         "notes": [f"无独立记录列；以 apply_no 为空识别，共 {n_direct} 个"] if n_direct is not None else []},
        {"name": "阶段推进", "acts_on": "机会点", "effect": "变更属性「阶段」",
         "recorded_in": [{"asset": INFO, "columns": ["stage_code", "stage_name"]}], "basis": "状态快照",
         "evidence": [f"{INFO} 的说明书：枚举「阶段名称」"], "confirmation": "static", "notes": ["无历史流水：无法追溯推进时间"]},
        {"name": "赢单 / 输单", "acts_on": "机会点", "effect": "变更属性「结果」",
         "recorded_in": [{"asset": INFO, "columns": ["status_name"]}], "basis": "状态快照",
         "evidence": [f"{INFO} 的说明书：枚举「状态」"], "confirmation": "static", "notes": []},
        {"name": "方案创建 / 提交 / 确认", "acts_on": PLAN, "effect": "变更方案的「方案状态」",
         "recorded_in": [{"asset": PLAN, "columns": ["plan_status_name"]}], "basis": "状态快照",
         "evidence": [f"{PLAN} 的说明书：枚举「方案状态」"], "confirmation": "static", "notes": []},
        {"name": "预测更新", "acts_on": FCST, "effect": "产生新版本的预测",
         "recorded_in": [{"asset": FCST, "columns": ["fcst_version", "fcst_date"]}], "basis": "状态快照",
         "evidence": [f"{FCST} 的说明书：族「预测版本」"], "confirmation": "static", "notes": []},
    ] + ([{"name": "客户转派", "acts_on": "机会点", "effect": "变更所属客户（机会点的 cust_id 指向另一个客户）",
           "recorded_in": [{"asset": INFO, "columns": ["cust_id"]}], "basis": "数据推断", "confirmation": "data",
           "evidence": ev_list(ev_data(C_DIFF, f"方案表冗余客户号与机会点当前客户号不一致 {n_stale} 行，涉及 {n_transferred} 个机会点，{ok(C_DIFF)}")),
           "notes": [f"无直接记录；由方案表冗余客户号与机会点当前客户号的不一致推断：{n_transferred} 个机会点发生转派，"
                     f"其 {n_stale} 个方案的冗余客户号未同步"] if n_transferred else []}]
          if has(C_DIFF) else [])   # 静态版里没有它：这是数据查出来才知道的动作
    issues = [
        {"kind": "引用悬空", "text": f"预测表有 {n_orphan} 行无法关联到机会点（疑为已删除机会点的遗留预测）",
         "affects": ["机会点"], "evidence": [f"{C_RATE}：{res(C_RATE)}；指向检查 S001"]},
        {"kind": "冗余副本失效", "text": f"方案表的客户号为创建方案时的冗余列，{n_stale} 行与机会点当前客户号不一致"
                                       f"（涉及 {n_transferred} 个发生转派的机会点）",
         "affects": ["客户", "客户转派"], "evidence": [f"{C_DIFF}：diff_cnt={n_stale}"]},
        {"kind": "回写不完整", "text": f"审批表回写的机会点编号仅记录首个，{n_split} 张审批单各拆分为 2 个机会点",
         "affects": ["审批单", "审批通过并转化"], "evidence": [f"{C_MULTI}：multi_cnt={n_split}"]},
    ]
    return {
        "schema_version": "2.2",
        "objects": objects, "actions": actions,
        "issues": issues if data else [],
        # 对象之间的关系名（≤ 4 字）：X 的表里存着 Y 的标识 → X 认得 Y；全网图的边上写它
        "relations": [
            {"from": "审批单", "to": "机会点", "name": "转化"}, {"from": "机会点", "to": "审批单", "name": "来源"},
            {"from": "机会点", "to": "客户", "name": "归属"}, {"from": "审批单", "to": "客户", "name": "申请"},
            {"from": "机会点", "to": "产品", "name": "针对"}, {"from": "审批单", "to": "产品", "name": "针对"},
            {"from": "机会点", "to": "客户经理", "name": "负责"}, {"from": "客户", "to": "客户经理", "name": "维护"},
            {"from": "客户", "to": "区域", "name": "位于"},
        ],
        "notes": [
            "本层只描述对象与指向，不保存取数路径；指向同一个对象的任意两组键可以直接 join，路径在提问时现算。",
            "画出来的边只到主表；同一个对象的表之间不直接连线。",
            "对象按「它的行离开哪个身份就没意义」划：方案、预测归机会点；客户、审批单自己有身份、被别的表指着，独立成对象。",
            "多数动作仅保留当前状态、无历史流水" + ("；「客户转派」为数据推断。" if has(C_DIFF) else "。"),
            "产品、客户经理、区域三个对象在本次输入中没有主表，只有指向它们的列。",
            "预测表与审批表之间不存在可直接关联的字段，需经机会点信息表连通。",
        ],
    }


def reference_blocks(model: dict) -> list:
    """把模型拆成 put 的单位：一个对象一块，动作 / 问题 / 说明合一块。"""
    blocks = [{"object": o} for o in model["objects"]]
    blocks.append({"actions": model["actions"], "issues": model["issues"], "notes": model["notes"]})
    blocks.append({"relations": model["relations"]})
    return blocks

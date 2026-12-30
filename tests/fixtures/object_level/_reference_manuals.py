"""五张表的参考说明书：我充当模型，对"机会点"这组资产的每一张**从头写**的 asset_manual（schema 2.0）。

对象级样例的输入——对象说明书只能建立在资产说明书之上。每张表列少，族按含义归；引用别处的列单独成族并写明归谁。
按列名定位，不依赖编号。

    asset_manual(name, dossier, with_data=True)   with_data=True 时把粒度键的检查编号写进依据、确认程度标 data
"""

PARTITION_EV = ["DDL：PARTITION BY RANGE (data_date)", "每日重写当天分区（写入方式 TRUNCATE PARTITION）"]


def _ids(d):
    return {f["name"]: f["id"] for f in d["fields"]}


def _group(gid, name, role, meaning, ids, names, evidence, confirmation="static", **extra):
    g = {"id": gid, "name": name, "aliases": [], "meaning": meaning, "role": role,
         "fields": [ids[n] for n in names], "axis": "", "unit": "", "nullable_meaning": "",
         "evidence": list(evidence), "confirmation": confirmation}
    g.update(extra)
    return g


def _grain_ev(d, with_data, extra):
    pk = ", ".join(d["constraints"]["pk"]) or "（DDL 未声明主键）"
    ev = [f"DDL 主键 ({pk})"] + list(extra)
    if with_data:
        ev.append(f"C001：{pk} 唯一性成立（去重键数 = 行数）")
    return ev


def _enums(ids, col, label, values, expr_note):
    return [{"field": ids[col], "name": label, "values": [{"value": v, "label": v} for v in values],
             "evidence": [expr_note], "confirmation": "static"}]


def asset_manual(name: str, d: dict, with_data: bool = True) -> dict:
    m = _asset_manual(name, d, with_data)
    return _cite_surprises(d, m)


def _cite_surprises(d: dict, m: dict) -> dict:
    """画像的意外每条要有下文（v1.47 的门槛）：码值在表达式原文里找不到的，在它所在的族里解释一句；
    "去掉 data_date 仍唯一"的，在 row 里说明假库只有一个数据日期。按内容认，不依赖编号。"""
    by_name = {f["id"]: f["name"] for f in d["fields"]}
    for s in (d.get("data_evidence") or {}).get("surprises") or []:
        tag = f"画像 {s['id']}"
        if "在表达式原文和注释里找不到" in s["text"]:
            fid = next((x for x in s["fields"] if x in by_name), "")
            g = next((g for g in m["catalog"]["groups"] if fid in g["fields"]), None)
            if g is not None:
                g["evidence"].append(f"{tag}：{by_name.get(fid, '')} 的码值来自上游源表的分类字段，本表全链路直取，表达式原文里没有")
        elif "多余的键" in s["text"]:
            m["row"]["evidence"].append(f"{tag}：假库里只有一个数据日期，去掉 data_date 看起来仍唯一；按日快照在全表范围内 data_date 必须在粒度键里")
        else:
            m["conflicts"].append({"kind": "画像意外", "text": s["text"], "fields": list(s["fields"]), "evidence": [tag]})
    return m


def _asset_manual(name: str, d: dict, with_data: bool = True) -> dict:
    ids = _ids(d)
    conf = "data" if with_data else "static"
    grain_ev = _grain_ev(d, with_data, PARTITION_EV if name != "DIM_CUSTOMER" else ["MERGE 写入：按客户号合并，不留历史"])
    m = {"schema_version": "2.0", "asset": name, "background": [], "metrics": {"measures": [], "enums": [], "rules": []},
         "conflicts": []}

    if name == "DIM_CUSTOMER":
        m["row"] = {"one_sentence": "这是关于「客户」的当前态表：每个客户一行，记录其名称、类型、所属区域与客户经理。",
                    "subject": "客户", "kind": "object", "grain_fields": [ids["cust_id"]],
                    "time_basis": "当前态（MERGE 按客户号合并，不留历史）", "update_frequency": "每日",
                    "evidence": grain_ev, "confirmation": conf}
        m["access_rules"] = {"must_filters": [], "partition": {"column": "", "how_to_pick_latest": "", "data_range": "", "evidence": []},
                             "freshness": "每日加工", "counting_notes": "一行一个客户；按客户计数直接 COUNT(*)", "evidence": ["粒度键 cust_id"]}
        m["catalog"] = {"groups": [
            _group("P01", "键", "identity", "客户编号，唯一确定一行", ids, ["cust_id"], grain_ev, conf),
            _group("P02", "客户基本信息", "descriptive", "客户自身的名称与类型（P 个人 / C 企业）；归客户对象所有，本表就是它的主表",
                   ids, ["cust_name", "cust_type"], ["来源都是 ods.ods_cust_info_di", "全链路直取，没有加工"]),
            _group("P03", "归属信息", "descriptive", "客户所属的区域与客户经理", ids, ["region_id", "manager_id"],
                   ["来源 ods.ods_cust_info_di", "全链路直取"]),
            _group("P04", "技术列", "technical", "加工留痕，不进业务语义", ids, ["etl_time"], ["常量 CURRENT_TIMESTAMP"]),
        ]}
        return m

    filter_row = {"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期",
                  "fields": [ids["data_date"]], "evidence": PARTITION_EV}
    partition = {"column": ids["data_date"], "how_to_pick_latest": "取 data_date 的最大值", "data_range": "现有数据 2026-12-18",
                 "evidence": PARTITION_EV}

    if name == "DWB_OPP_INFO_D":
        m["row"] = {"one_sentence": "这是关于「机会点」的日度快照表：每个机会点在每个数据日期一行，记录它的名称、客户、产品、金额、阶段和状态。",
                    "subject": "机会点", "kind": "observation", "grain_fields": [ids["opp_id"], ids["data_date"]],
                    "time_basis": "按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）",
                    "update_frequency": "每日", "evidence": grain_ev, "confirmation": conf}
        m["access_rules"] = {"must_filters": [filter_row], "partition": partition, "freshness": "每日加工",
                             "counting_notes": "一行是机会点 × 日；数机会点个数要限定一个数据日期；按客户汇总金额前先确认客户号取的是本表的（方案表里的客户号是副本，见对象说明书）",
                             "evidence": ["粒度键 (opp_id, data_date)"]}
        m["catalog"] = {"groups": [
            _group("P01", "键与数据日期", "identity", "机会点编号 + 数据日期唯一确定一行", ids, ["opp_id", "data_date"], grain_ev, conf),
            _group("P02", "基本信息", "descriptive", "机会点自身的名称、产品、预计成交日期与阶段代码", ids,
                   ["opp_name", "prod_code", "expect_date", "stage_code"], ["来源 ods.ods_opp_info_di", "全链路直取"]),
            _group("P03", "阶段与状态", "category", "阶段代码、状态代码翻译成中文", ids, ["stage_name", "status_name"],
                   ["表达式里的 CASE 字面量"]),
            _group("P04", "机会点金额", "measure", "机会点的金额（当期快照）", ids, ["opp_amt"], ["来源 ods.ods_opp_info_di"], unit="元"),
            _group("P05", "关联对象", "descriptive", "属于哪个客户、谁负责、来自哪张审批单（直接创建的为空）", ids,
                   ["cust_id", "manager_id", "apply_no"], ["SQL 里关联了 ods.ods_cust_info_di 取客户号",
                                                            "apply_no 是审批单回写到机会点上的来源单号"],
                   nullable_meaning="apply_no 为空表示这个机会点不是审批转来的，是直接创建的"),
            _group("P06", "客户名称副本", "descriptive", "从客户表带出的客户名称；归客户对象所有，这里只是副本", ids, ["cust_name"],
                   ["SQL 里 JOIN ods.ods_cust_info_di 带出", "全链路直取"]),
            _group("P07", "技术列", "technical", "加工留痕，不进业务语义", ids, ["etl_time"], ["常量 CURRENT_TIMESTAMP"]),
        ]}
        m["metrics"]["measures"] = [
            {"name": "机会点金额", "group": "P04", "fields": [ids["opp_amt"]], "definition": "机会点的金额（当期快照）",
             "template": "a.opp_amt", "filters": ["只取 del_flag = '0' 的机会点"], "time_window": "当期",
             "additive": "跨机会点、跨客户可加；同一机会点跨数据日期不可加（每日都是全量快照）", "unit": "元",
             "evidence": ["表达式原文"], "confirmation": "static"}]
        m["metrics"]["enums"] = _enums(ids, "stage_name", "阶段名称", ["初步接触", "需求确认", "方案报价", "商务谈判", "未知"],
                                      "表达式里的 CASE 字面量") + \
            _enums(ids, "status_name", "状态", ["进行中", "已赢", "已输", "未知"], "表达式里的 CASE 字面量")
        return m

    if name == "DWB_OPP_PLAN_D":
        m["row"] = {"one_sentence": "这是关于「机会点方案」的日度快照表：每个机会点方案在每个数据日期一行，记录它属于哪个机会点、方案名称、金额与状态。",
                    "subject": "机会点方案", "kind": "observation", "grain_fields": [ids["plan_id"], ids["data_date"]],
                    "time_basis": "按日快照；每日重写当天分区", "update_frequency": "每日", "evidence": grain_ev, "confirmation": conf}
        m["access_rules"] = {"must_filters": [filter_row], "partition": partition, "freshness": "每日加工",
                             "counting_notes": "一行是一个方案；一个机会点可以有多个方案，按机会点汇总金额时不能直接带本表（会按方案数重复）",
                             "evidence": ["粒度键 (plan_id, data_date)"]}
        m["catalog"] = {"groups": [
            _group("P01", "键与数据日期", "identity", "方案ID + 数据日期唯一确定一行", ids, ["plan_id", "data_date"], grain_ev, conf),
            _group("P02", "方案内容", "descriptive", "方案自己的名称、版本、生效日期", ids, ["plan_name", "plan_ver", "eff_date"],
                   ["来源 ods.ods_opp_plan_di", "全链路直取"]),
            _group("P03", "方案金额", "measure", "方案的金额", ids, ["plan_amt"], ["来源 ods.ods_opp_plan_di"], unit="元"),
            _group("P04", "方案状态", "category", "方案状态代码翻译成中文", ids, ["plan_status_name"], ["表达式里的 CASE 字面量"]),
            _group("P05", "所属机会点", "identity", "这个方案挂在哪个机会点上（一个机会点可以有多个方案）", ids, ["opp_id"],
                   ["SQL 里 JOIN ods.ods_opp_info_di ON p.opp_id = o.opp_id", "物理来源 ods.ods_opp_plan_di.opp_id"]),
            _group("P06", "引用副本", "descriptive", "机会点名称和客户号是带出来的副本；机会点名称归机会点对象所有，客户号归客户对象所有。客户号是建方案时记下的，机会点转派客户后不会更新",
                   ids, ["opp_name", "cust_id"],
                   ["opp_name：SQL 里从 ods.ods_opp_info_di 带出，与机会点信息日表的 opp_name 同源",
                    "cust_id：物理来源是 ods.ods_opp_plan_di.cust_id（方案自己的副本），与机会点信息日表的 cust_id 不同源"]),
            _group("P07", "技术列", "technical", "加工留痕，不进业务语义", ids, ["etl_time"], ["常量 CURRENT_TIMESTAMP"]),
        ]}
        m["metrics"]["measures"] = [
            {"name": "方案金额", "group": "P03", "fields": [ids["plan_amt"]], "definition": "方案的金额（当期快照）",
             "template": "p.plan_amt", "filters": ["只取 del_flag = '0' 的方案"], "time_window": "当期",
             "additive": "跨方案可加；同一方案跨数据日期不可加", "unit": "元", "evidence": ["表达式原文"], "confirmation": "static"}]
        m["metrics"]["enums"] = _enums(ids, "plan_status_name", "方案状态", ["草稿", "已提交", "已确认", "未知"],
                                      "表达式里的 CASE 字面量")
        return m

    if name == "DWB_OPP_FCST_M":
        m["row"] = {"one_sentence": "这是关于「机会点预测」的日度快照表：每个机会点在每个预测月份、每个数据日期一行，记录预测的金额与数量。",
                    "subject": "机会点预测", "kind": "observation", "grain_fields": [ids["opp_id"], ids["fcst_month"], ids["data_date"]],
                    "time_basis": "按日快照；每日重写当天分区。每一行是对未来某个月的预测", "update_frequency": "每日",
                    "evidence": grain_ev, "confirmation": conf}
        m["access_rules"] = {"must_filters": [filter_row], "partition": partition, "freshness": "每日加工",
                             "counting_notes": "一行是机会点 × 预测月份；一个机会点有 6 行。按机会点汇总要先按机会点收拢；有 3 行挂不到机会点（见对象说明书）",
                             "evidence": ["粒度键 (opp_id, fcst_month, data_date)"]}
        m["catalog"] = {"groups": [
            _group("P01", "键与数据日期", "identity", "机会点编号 + 预测月份 + 数据日期唯一确定一行", ids,
                   ["opp_id", "fcst_month", "data_date"], grain_ev, conf),
            _group("P02", "预测度量", "measure", "对某个月预测的金额与数量（按机会点、月份汇总）", ids, ["fcst_amt", "fcst_qty"],
                   ["SUM(f.fcst_amt) / SUM(f.fcst_qty) 按 opp_id, fcst_month 分组"], unit="元 / 件"),
            _group("P03", "预测版本", "descriptive", "这一版预测的版本号与预测日期", ids, ["fcst_version", "fcst_date"],
                   ["MAX(f.fcst_version) / MAX(f.fcst_date)"]),
            _group("P04", "技术列", "technical", "加工留痕，不进业务语义", ids, ["etl_time"], ["常量 CURRENT_TIMESTAMP"]),
        ]}
        m["metrics"]["measures"] = [
            {"name": "预测金额", "group": "P02", "fields": [ids["fcst_amt"]], "definition": "某机会点在某个月的预测金额",
             "template": "SUM(f.fcst_amt)", "filters": ["只取 del_flag = '0' 的预测明细"], "time_window": "预测月份 fcst_month",
             "additive": "跨机会点、跨预测月份可加；同一机会点同一月份跨数据日期不可加", "unit": "元", "evidence": ["表达式原文"],
             "confirmation": "static"},
            {"name": "预测数量", "group": "P02", "fields": [ids["fcst_qty"]], "definition": "某机会点在某个月的预测数量",
             "template": "SUM(f.fcst_qty)", "filters": [], "time_window": "预测月份 fcst_month",
             "additive": "跨机会点、跨预测月份可加", "unit": "件", "evidence": ["表达式原文"], "confirmation": "static"}]
        return m

    if name == "DWB_OPP_APPROVAL_D":
        m["row"] = {"one_sentence": "这是关于「机会点审批单」的日度快照表：每张审批单在每个数据日期一行，记录申请内容、审批结果，以及通过后转化出的机会点编号。",
                    "subject": "机会点审批单", "kind": "observation", "grain_fields": [ids["apply_no"], ids["data_date"]],
                    "time_basis": "按日快照；每日重写当天分区", "update_frequency": "每日", "evidence": grain_ev, "confirmation": conf}
        m["access_rules"] = {"must_filters": [filter_row], "partition": partition, "freshness": "每日加工",
                             "counting_notes": "一行是一张审批单；审批中、驳回的单子没有转化出机会点（opp_id 为空）",
                             "evidence": ["粒度键 (apply_no, data_date)"]}
        m["catalog"] = {"groups": [
            _group("P01", "键与数据日期", "identity", "审批单号 + 数据日期唯一确定一行", ids, ["apply_no", "data_date"], grain_ev, conf),
            _group("P02", "申请内容", "descriptive", "申请的是哪个客户、哪个产品、多少钱、什么时候提的", ids,
                   ["cust_id", "prod_code", "apply_date"], ["来源 ods.ods_opp_apply_di", "全链路直取"]),
            _group("P03", "申请金额", "measure", "申请的金额", ids, ["apply_amt"], ["来源 ods.ods_opp_apply_di"], unit="元"),
            _group("P04", "审批结果", "category", "审批状态代码与它的中文名，以及审批日期、审批人", ids,
                   ["approve_status", "approve_status_name", "approve_date", "approve_user"],
                   ["中文名是表达式里的 CASE 翻译的；代码本身全链路直取"],
                   nullable_meaning="审批中的单子 approve_date 为空"),
            _group("P05", "回写的机会点编号", "identity", "审批通过后转化出的机会点编号（回写）；一单拆成多个机会点时只回写第一个；审批中、驳回的为空",
                   ids, ["opp_id"], ["物理来源 ods.ods_opp_apply_di.opp_id"],
                   nullable_meaning="为空表示尚未转化出机会点（审批中或被驳回）"),
            _group("P06", "技术列", "technical", "加工留痕，不进业务语义", ids, ["etl_time"], ["常量 CURRENT_TIMESTAMP"]),
        ]}
        m["metrics"]["measures"] = [
            {"name": "申请金额", "group": "P03", "fields": [ids["apply_amt"]], "definition": "审批单申请的金额",
             "template": "a.apply_amt", "filters": [], "time_window": "当期", "additive": "跨审批单可加；同一单跨数据日期不可加",
             "unit": "元", "evidence": ["表达式原文"], "confirmation": "static"}]
        m["metrics"]["enums"] = _enums(ids, "approve_status_name", "审批状态", ["审批中", "通过", "驳回", "未知"],
                                      "表达式里的 CASE 字面量")
        return m

    raise KeyError(name)

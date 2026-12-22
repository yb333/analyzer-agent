"""参考说明书：我充当模型，对测试资产 DWB_CUST_ASSET_D **从头写**的资产说明书（manual.json）。

作用有二：
    1. 证明「模型读知识草稿 → 写说明书 → 形式校验 → 渲染」这条链走得通（必须 0 错误）
    2. 渲染出的说明书作为黄金快照（expected/ 之下），也是给人看的样例

写法体现模型主导：族候选只是线索，核对后有的照用（成员列照抄），有的自己归组。
按列名定位，不依赖编号。确认程度：族只写 static（归组是静态判断）；行、度量、枚举在数据检查
成立后升到 data——这是「数据坐实由度量、枚举、行承载」的分工。

    reference_manual(dossier)                 静态版（只有静态证据）
    reference_manual(dossier, with_data=True) 做完数据检查后的版本（把有检查支撑的判断升到「数据坐实」）
"""

METRIC_FAMILIES = [
    ("bal", "各产品余额", "按产品 × 统计口径汇总的账户余额", "SUM(CASE WHEN 统计口径 = … AND 产品 = … THEN 余额 ELSE 0 END)", "元"),
    ("cnt", "各产品账户数", "按产品 × 统计口径的去重账户数", "COUNT(DISTINCT CASE WHEN 统计口径 = … AND 产品 = … THEN 账户ID END)", "个"),
    ("txn", "各产品交易笔数", "按产品 × 统计口径的账户记录数", "COUNT(CASE WHEN 统计口径 = … AND 产品 = … THEN 账户ID END)", "笔"),
    ("avg", "各产品户均余额", "按产品 × 统计口径的户均余额", "AVG(CASE WHEN 统计口径 = … AND 产品 = … THEN 余额 END)", "元"),
]
AXIS = "产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月）"
METRIC_EVIDENCE = ["来源都是 ods.ods_acct_balance_di 的 balance / acct_id",
                   "同一个表达式模板换产品和统计口径（族候选的签名一致）", "列名形态：{产品}_{指标}_{口径}"]


def _ids(dossier):
    return {f["name"]: f["id"] for f in dossier["fields"]}


def _expr(dossier, name):
    return next(f for f in dossier["fields"] if f["name"] == name)["expressions_by_step"]


def _family(dossier, predicate):
    return next((f for f in dossier["families"] if predicate(f)), None)


def _group(gid, name, role, meaning, fields, evidence, axis="", unit="", aliases=(), nullable_meaning="",
           confirmation="static"):
    return {"id": gid, "name": name, "aliases": list(aliases), "meaning": meaning, "role": role,
            "fields": fields, "axis": axis, "unit": unit, "nullable_meaning": nullable_meaning,
            "evidence": list(evidence), "confirmation": confirmation}


def reference_manual(dossier: dict, with_data: bool = False) -> dict:
    ids = _ids(dossier)
    conf = "data" if with_data else "static"
    groups, measures = [], []
    groups.append(_group("P01", "键与数据日期", "identity", "客户 + 数据日期唯一确定一行",
                         [ids["cust_id"], ids["data_date"]],
                         ["DDL 主键 (cust_id, data_date)", "质量规则 DQ_0001 也查它", "data_date 由批次变量生成"]))
    region = _family(dossier, lambda f: "0:region" in f["fixed_tokens"])
    groups.append(_group("P02", "区域信息（借来的）", "descriptive", "从区域维表带出的属性，归区域对象所有",
                         [ids["region_id"]] + region["member_ids"],
                         ["region_id 全链路直取；区域名称、层级是关联区域维表后直接投影"]))
    borrowed = _family(dossier, lambda f: f["origin_tables"] == ["ods.ods_cust_info_di"])
    groups.append(_group("P03", "客户基本信息（借来的）", "descriptive",
                         "从客户基本信息表带出的属性，归客户对象所有；证件号加密",
                         borrowed["member_ids"], ["来源都是 ods.ods_cust_info_di", "都是 MAX(t.x) 带出"]))
    for n, (infix, name, definition, template, unit) in enumerate(METRIC_FAMILIES):
        fam = _family(dossier, lambda f, infix=infix: f"1:{infix}" in f["fixed_tokens"])
        gid = f"P{4 + n:02d}"
        groups.append(_group(gid, name, "measure", definition, fam["member_ids"], METRIC_EVIDENCE,
                             axis=AXIS, unit=unit))
        first = next(x for x in fam["member_names"] if x.endswith("_cur"))
        measures.append({
            "name": name, "group": gid, "fields": [ids[first]],
            "definition": definition + "；以当期存款为例：" + first,
            "template": next(iter(_expr(dossier, first).values())).split(" AS ")[0],
            "filters": ["只统计当期、近1月、近3月、近12月四个统计口径", "上游只取 del_flag = '0' 的有效账户"],
            "time_window": "当期 / 近1月 / 近3月 / 近12月（随列变化）",
            "additive": {"time": "no", "dimension": "可按客户加总", "note": "同一客户各时间口径之间不可加"},
            "unit": unit, "evidence": METRIC_EVIDENCE,
            "confirmation": "static",      # 假库里没有账户源表，重算不了：口径只到静态坐实
        })
    for gid, name, definition, has_12m in (
            ("P08", "是否持有各产品（当期）", "当期该产品有账户记 1，否则 0", False),
            ("P09", "近 12 月是否持有各产品", "近 12 月任一统计口径有该产品账户记 1，否则 0", True)):
        fam = _family(dossier, lambda f, has_12m=has_12m: "0:is" in f["fixed_tokens"]
                      and (("3:12m" in f["fixed_tokens"]) == has_12m))
        groups.append(_group(gid, name, "flag", definition, fam["member_ids"],
                             ["MAX(CASE WHEN … THEN '1' ELSE '0' END)", "来源 ods.ods_acct_balance_di"],
                             axis="产品"))
    tot_expr = next(iter(_expr(dossier, "tot_bal").values())).split(" AS ")[0]
    groups += [
        _group("P10", "客户类型名称", "category", "客户类型代码翻译：P→个人、C→企业，其余→未知",
               [ids["cust_type_name"]], ["表达式里的 CASE 字面量"]),
        _group("P11", "客户等级", "category", "按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D",
               [ids["cust_lvl"]], ["表达式里的阈值 CASE（不是字面量对）"]),
        _group("P12", "是否风险客户", "flag", "risk_flag = 1 记 Y，否则 N",
               [ids["is_risk_cust"]], ["表达式里的 CASE 字面量"]),
        _group("P13", "日期", "time", "客户最早开户日期、首次与最近交易日期",
               [ids["join_date"], ids["first_txn_date"], ids["last_txn_date"]],
               ["MIN / MAX；类型 DATE"]),
        _group("P14", "区域内余额排名", "measure", "区域内按当期总余额降序排名",
               [ids["bal_rank_in_region"]], ["RANK() OVER (PARTITION BY region_id …)"]),
        _group("P15", "联系电话", "descriptive", "优先手机号，其次固话，最后 N/A；加密列",
               [ids["contact_phone"]], ["COALESCE(MAX(mobile), MAX(home_phone), 'N/A')", "制品包登记加密方式 SM4"],
               nullable_meaning="约一成客户为空：不是必有属性" if with_data else ""),
        _group("P16", "账户总数", "measure", "去重账户数", [ids["acct_cnt"]], ["COUNT(DISTINCT t.acct_id)"], unit="个"),
        _group("P17", "总余额", "measure", "当期全部产品余额之和", [ids["tot_bal"]], ["SUM(CASE WHEN stat_cycle = 'CUR' …)"], unit="元"),
        _group("P18", "逾期贷款余额", "measure", "逾期 30 天以上的贷款余额",
               [ids["overdue_loa_bal"]], ["SUM(CASE WHEN prod_code = 'LOA' AND overdue_days > 30 …)"], unit="元"),
        _group("P19", "技术列", "technical", "审计、批次、常量列，不进业务语义",
               [ids[n] for n in ("etl_cycle", "etl_time", "data_src", "del_flag")], ["都是常量或批次变量"]),
    ]
    manual = {
        "schema_version": "1.0",
        "asset": dossier["asset"]["name"],
        "background": [],
        "row": {
            "one_sentence": ("这是关于「客户」的日度观测表：每个客户在每个数据日期一行，"
                             "汇总其各产品的余额、账户数、交易笔数与持有情况。"),
            "subject": "客户",
            "kind": "observation",
            "grain_fields": [ids["cust_id"], ids["data_date"]],
            "time_basis": "按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）",
            "update_frequency": "每日（调度 cron 0 30 2 * * ?）",
            "evidence": ["DDL 主键 (cust_id, data_date)，质量规则 DQ_0001 也查它",
                         "写入方式：每日 TRUNCATE PARTITION 重写",
                         "data_date 是分区列，值来自批次变量"],
            "confirmation": conf,
        },
        "access_rules": {
            "must_filters": [{"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期",
                              "fields": [ids["data_date"]], "evidence": ["DDL：PARTITION BY RANGE (data_date)"]}],
            "partition": {"column": ids["data_date"], "how_to_pick_latest": "取 data_date 的最大值",
                          "data_range": "", "evidence": ["DDL：PARTITION BY RANGE (data_date)"]},
            "freshness": "", "counting_notes": "一行是客户 × 日；按客户计数要先按 cust_id 去重",
            "evidence": ["粒度键 (cust_id, data_date)"],
        },
        "catalog": {"groups": groups},
        "metrics": {
            "measures": measures + [
                {"name": "总余额", "group": "P17", "fields": [ids["tot_bal"]],
                 "definition": "当期全部产品的余额之和（含存款、理财、基金、贷款、保险、债券）",
                 "template": tot_expr,
                 "filters": ["只统计当期（stat_cycle = 'CUR'）的账户余额"],
                 "time_window": "当期", "additive": {"time": "no", "dimension": "可按客户加总",
                                                    "note": "跨数据日期不可加（每日都是全量快照）"},
                 "unit": "元", "evidence": ["表达式原文"] + (["重算比对：与当期各产品余额之和逐行一致"] if with_data else []),
                 "confirmation": "data" if with_data else "static"},
            ],
            "enums": [
                {"field": ids["cust_type_name"], "name": "客户类型名称",
                 "values": [{"value": "个人", "label": "个人"}, {"value": "企业", "label": "企业"}],
                 "basis": [ids["cust_type"]] if with_data else [], "source": "both" if with_data else "logic",
                 "evidence": ["表达式里的 CASE 字面量"] + (["实际取值检查：只有 个人/企业 两种；按表达式重算与存量一致"]
                                                   if with_data else []),
                 "confirmation": conf if with_data else "static"},
                {"field": ids["cust_lvl"], "name": "客户等级", "values": [{"value": v, "label": v} for v in "ABCD"],
                 "basis": [], "source": "both" if with_data else "logic", "evidence": ["表达式里的阈值 CASE"],
                 "confirmation": conf if with_data else "static"},
                {"field": ids["is_risk_cust"], "name": "是否风险客户",
                 "values": [{"value": "Y", "label": "是"}, {"value": "N", "label": "否"}],
                 "basis": [], "source": "logic", "evidence": ["表达式里的 CASE 字面量"], "confirmation": "static"},
            ],
            "rules": [{"name": "客户等级分档", "fields": [ids["cust_lvl"]],
                       "text": "按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D",
                       "template": next(iter(_expr(dossier, "cust_lvl").values())).split(" AS ")[0],
                       "evidence": ["表达式原文"]}],
        },
        "conflicts": [],
    }
    if with_data:
        manual["catalog"]["groups"][14]["nullable_meaning"] = "约一成客户为空：不是必有属性（数据检查）"
    return manual

"""参考卡：我充当模型，对测试资产 DWB_CUST_ASSET_D **从头写**的本体卡。

作用有二：
    1. 证明「模型自己判断 → 写卡 → 形式校验 → 渲染」这条链走得通（必须 0 错误）
    2. 渲染出的说明书作为黄金快照（expected/ 之下），也是给人看的样例初稿

写法体现模型主导：族候选只是线索，模型核对自己的判断后有的照用（family 填族编号），
有的自己归组（用 fields 把几列归成一个属性）。按列名定位，不依赖编号。

    reference_card(pack)                 静态卡（只有静态证据）
    reference_card(pack, with_data=True) 做完数据检查后的卡（把有检查支撑的判断升到「数据坐实」）
"""

import semantic_card as sc

_METRIC_FAMILIES = [
    ("avg", "各产品户均余额", "按产品 × 统计口径的户均余额（AVG）"),
    ("bal", "各产品余额", "按产品 × 统计口径汇总的账户余额（SUM）"),
    ("cnt", "各产品账户数", "按产品 × 统计口径的去重账户数（COUNT DISTINCT）"),
    ("txn", "各产品交易笔数", "按产品 × 统计口径的账户记录数（COUNT）"),
]
_METRIC_EVIDENCE = ["来源都是 ods.ods_acct_balance_di 的 balance / acct_id",
                    "同一个表达式模板换产品和统计口径", "列名形态：{产品}_{指标}_{口径}"]


def _ids(pack):
    return {f["name"]: f["id"] for f in pack["fields"]}


def _family_by(pack, predicate):
    return next((f for f in pack["families"] if predicate(f)), None)


def _property(pack, name, role, definition, fields=(), family="", axis="", evidence=(), confirmation="static"):
    ids = _ids(pack)
    p = {"role": role, "name": name, "definition": definition, "axis": axis,
         "evidence": list(evidence), "confirmation": confirmation}
    if family:
        p["family"] = family
    else:
        p["fields"] = [ids[n] for n in fields]
    return p


def reference_card(pack: dict, with_data: bool = False) -> dict:
    ids = _ids(pack)
    props = []
    # 四个叉乘族：核对过表达式模板与列名，照用族候选
    for infix, name, definition in _METRIC_FAMILIES:
        fam = _family_by(pack, lambda f, infix=infix: f"1:{infix}" in f["fixed_tokens"])
        props.append(_property(pack, name, "measure", definition, family=fam["id"],
                               axis="产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月）",
                               evidence=_METRIC_EVIDENCE))
    # 两个「是否持有」族：MAX(CASE … THEN '1' ELSE '0')，是标志
    for name, definition, has_12m in (("是否持有各产品（当期）", "当期该产品有账户记 1，否则 0", False),
                                      ("近 12 月是否持有各产品", "近 12 月任一统计口径有该产品账户记 1，否则 0", True)):
        fam = _family_by(pack, lambda f, has_12m=has_12m:
                         "0:is" in f["fixed_tokens"] and (("3:12m" in f["fixed_tokens"]) == has_12m))
        props.append(_property(pack, name, "flag", definition, family=fam["id"], axis="产品",
                               evidence=["MAX(CASE WHEN prod_code = '…' THEN '1' ELSE '0' END)（CASE 字面量对）",
                                         "来源 ods.ods_acct_balance_di"]))
    # 借来的属性块：模型自己归的组（不是族候选）
    props.append(_property(pack, "客户基本信息（借来的）", "attribute",
                           "从客户基本信息表带出的属性，归客户对象所有；证件号加密",
                           fields=["cust_name", "cust_type", "cert_no", "branch_id"],
                           evidence=["来源都是 ods.ods_cust_info_di", "都是 MAX(t.x) 带出"]))
    props.append(_property(pack, "区域信息（借来的）", "attribute",
                           "从区域维表带出的属性，归区域对象所有",
                           fields=["region_name", "region_lvl"],
                           evidence=["来源 ods.dim_region（INNER JOIN 后直接投影）"]))
    # 例外：逐列判断
    props += [
        _property(pack, "客户类型名称", "category", "客户类型代码翻译：P→个人、C→企业，其余→未知",
                  fields=["cust_type_name"], evidence=["CASE 字面量对（判断列 cust_type）"],
                  confirmation="static"),
        _property(pack, "客户等级", "category", "按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D",
                  fields=["cust_lvl"], evidence=["表达式里的阈值 CASE（不是字面量对）"], confirmation="static"),
        _property(pack, "是否风险客户", "flag", "risk_flag = 1 记 Y，否则 N",
                  fields=["is_risk_cust"], evidence=["CASE 字面量对（判断列 risk_flag）"]),
        _property(pack, "开户日期", "time", "客户最早开户日期", fields=["join_date"],
                  evidence=["MIN(t.join_date)", "类型 DATE"]),
        _property(pack, "首次/最近交易日期", "time", "客户首次与最近交易日期",
                  fields=["first_txn_date", "last_txn_date"], evidence=["MIN / MAX；类型 DATE"]),
        _property(pack, "区域内余额排名", "measure", "区域内按当期总余额降序排名",
                  fields=["bal_rank_in_region"], evidence=["RANK() OVER (PARTITION BY region_id …)"],
                  confirmation="proposal"),
        _property(pack, "联系电话", "attribute", "优先手机号，其次固话，最后 N/A；加密列",
                  fields=["contact_phone"], evidence=["COALESCE(MAX(mobile), MAX(home_phone), 'N/A')",
                                                      "制品包登记加密方式 SM4"], confirmation="proposal"),
        _property(pack, "账户总数", "measure", "去重账户数", fields=["acct_cnt"],
                  evidence=["COUNT(DISTINCT t.acct_id)"]),
        _property(pack, "总余额", "measure", "当期全部产品余额之和", fields=["tot_bal"],
                  evidence=["SUM(CASE WHEN stat_cycle = 'CUR' …)"]),
        _property(pack, "逾期贷款余额", "measure", "逾期 30 天以上的贷款余额", fields=["overdue_loa_bal"],
                  evidence=["SUM(CASE WHEN prod_code = 'LOA' AND overdue_days > 30 …)"]),
    ]
    data = "data" if with_data else "static"
    card = {
        "schema_version": sc.CARD_SCHEMA_VERSION,
        "asset": pack["asset"]["name"],
        "one_sentence": ("这是关于「客户」的日度观测表：每个客户在每个数据日期一行，"
                         "汇总其各产品的余额、账户数、交易笔数与持有情况。"),
        "row_type": {"kind": "observation",
                     "grain_fields": [ids["cust_id"], ids["data_date"]],
                     "time_basis": "按日；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）",
                     "evidence": ["DDL 主键 (cust_id, data_date)，质量规则 DQ_0001 也查它",
                                  "写入方式：每日 TRUNCATE PARTITION 重写",
                                  "data_date 是分区列，值来自批次变量"],
                     "confirmation": data},
        "objects": [
            {"name": "客户", "relation": "observed", "identity_fields": [ids["cust_id"]],
             "evidence": ["主键含 cust_id", "质量规则 DQ_0001 唯一检查", "cust_id 是分布键"],
             "confirmation": data},
            {"name": "区域", "relation": "referenced", "identity_fields": [ids["region_id"]],
             "evidence": ["INNER JOIN ods.dim_region", "region_id 非空"], "confirmation": "static"},
        ],
        "properties": props,
        "relations": [
            {"target_object": "区域", "fields": [ids["region_id"]], "cardinality": "n:1",
             "mandatory": True,
             "evidence": ["INNER JOIN ods.dim_region ON t.region_id = r.region_id", "region_id 非空"],
             "confirmation": data},
        ],
        "enums": [
            {"field": ids["cust_type_name"], "name": "客户类型名称",
             "values": [{"value": "个人", "label": "个人"}, {"value": "企业", "label": "企业"}],
             "basis": [], "source": "logic", "confirmation": "static"},
        ],
        "constraints": [
            {"kind": "unique", "text": "(cust_id, data_date) 唯一", "fields": [ids["cust_id"], ids["data_date"]],
             "evidence": ["DDL 主键", "质量规则 DQ_0001"], "confirmation": data},
            {"kind": "unique", "text": "(cert_no, data_date) 唯一", "fields": [ids["cert_no"], ids["data_date"]],
             "evidence": ["DDL 唯一键", "质量规则 DQ_0002"], "confirmation": data},
            {"kind": "not_null", "text": "客户名称非空", "fields": [ids["cust_name"]],
             "evidence": ["质量规则 DQ_0003"], "confirmation": data},
            {"kind": "other", "text": "客户等级按当期总余额阈值分档", "fields": [ids["cust_lvl"]],
             "evidence": ["CASE 表达式里的阈值"], "confirmation": "static"},
        ],
        "technical_fields": [ids[n] for n in ("etl_cycle", "etl_time", "data_src", "del_flag")],
        "pending": [
            {"kind": "question", "text": "区域内余额排名依赖区域内其他客户的余额，是否算客户自身的业务属性",
             "fields": [ids["bal_rank_in_region"]]},
            {"kind": "unverified", "text": "粒度、证件号唯一、客户名称非空目前只有 DDL 与质量规则的声明，待查数据",
             "fields": [ids["cust_id"], ids["data_date"]]},
        ],
    }
    checks = (pack.get("data_evidence") or {}).get("checks") or []
    if with_data and checks:
        card["enums"].append(
            {"field": ids["cust_lvl"], "name": "客户等级（实际取值）",
             "values": [{"value": v, "label": v} for v in "ABCD"],
             "basis": [], "source": "data", "confirmation": "static"})
        phone_check = next(c["id"] for c in pack["data_evidence"]["checks"]
                           if c["check"] == "not_null" and c["fields"] == [ids["contact_phone"]])
        card["pending"] = [
            {"kind": "question", "text": "区域内余额排名依赖区域内其他客户的余额，是否算客户自身的业务属性",
             "fields": [ids["bal_rank_in_region"]]},
            {"kind": "question", "text": f"联系电话约一成客户为空（数据检查 {phone_check}）：不是必有属性；"
                                         "是否按个人敏感属性治理需人定",
             "fields": [ids["contact_phone"]]},
        ]
    return card

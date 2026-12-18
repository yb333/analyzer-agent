"""参考卡：我充当模型，对测试资产 DWB_CUST_ASSET_D 手工填好的本体卡。

作用有二：
    1. 证明「模板 → 模型填名与定义 → 形式校验 → 渲染」这条链走得通（必须 0 错误）
    2. 渲染出的说明书作为黄金快照（expected/ 之下），也是给人看的样例初稿

填法按族/字段名定位，不依赖编号——fixture 重新生成后编号变了也不受影响。

    reference_card(pack)                 静态卡（只有静态证据）
    reference_card(pack, with_data=True) 数据回填后的卡（把有数据支撑的判断升到「数据坐实」）
"""

import semantic_card as sc

_METRIC_NAMES = {
    "avg": ("各产品户均余额", "按产品 × 统计口径的户均余额（AVG）"),
    "bal": ("各产品余额", "按产品 × 统计口径汇总的账户余额（SUM）"),
    "cnt": ("各产品账户数", "按产品 × 统计口径的去重账户数（COUNT DISTINCT）"),
    "txn": ("各产品交易笔数", "按产品 × 统计口径的账户记录数（COUNT）"),
}
_FIELD_FILLS = {
    "cust_type_name": ("category", "客户类型名称", "个人 / 企业（由客户类型代码翻译）"),
    "cust_lvl": ("category", "客户等级", "按当期总余额阈值分 A/B/C/D"),
    "is_risk_cust": ("flag", "是否风险客户", "Y / N"),
    "join_date": ("time", "开户日期", "客户最早开户日期"),
    "first_txn_date": ("time", "首次交易日期", "客户首次交易日期"),
    "last_txn_date": ("time", "最近交易日期", "客户最近交易日期"),
    "bal_rank_in_region": ("measure", "区域内余额排名", "区域内按当期总余额降序排名"),
    "contact_phone": ("attribute", "联系电话", "优先手机号，其次固话，最后 N/A；加密列"),
    "acct_cnt": ("measure", "账户总数", "去重账户数"),
    "tot_bal": ("measure", "总余额", "当期全部产品余额之和"),
    "overdue_loa_bal": ("measure", "逾期贷款余额", "逾期 30 天以上的贷款余额"),
}


def _fixed_infix(fam: dict) -> str:
    for t in fam["fixed_tokens"]:
        pos, _, tok = t.partition(":")
        if pos == "1":
            return tok
    return ""


def reference_card(pack: dict, with_data: bool = False) -> dict:
    card = sc.card_template(pack)
    by_name = {f["name"]: f for f in pack["fields"]}
    card["one_sentence"] = ("这是关于「客户」的日度观测表：每个客户在每个数据日期一行，"
                            "汇总其各产品的余额、账户数、交易笔数与持有情况。")
    card["row_type"]["time_basis"] = "按日；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）"

    card["objects"] = [
        {"name": "客户", "relation": "observed", "identity_fields": [by_name["cust_id"]["id"]],
         "evidence": ["主键含 cust_id", "质量规则 DQ_0001 唯一检查", "分布键"],
         "confirmation": "static"},
        {"name": "区域", "relation": "referenced", "identity_fields": [by_name["region_id"]["id"]],
         "evidence": ["INNER JOIN ods.dim_region", "region_id 非空"],
         "confirmation": "static"},
    ]
    # 守恒：已经作为对象身份的字段不再单列成属性（区域通过「对象 + 关系」表达）
    skeleton = {i for o in card["objects"] for i in o["identity_fields"]} | set(card["row_type"]["grain_fields"])
    card["properties"] = [p for p in card["properties"]
                         if not (p.get("fields") and set(p["fields"]) <= skeleton)]
    for p in card["properties"]:
        if p.get("family"):
            fam = next(f for f in pack["families"] if f["id"] == p["family"])
            infix = _fixed_infix(fam)
            if infix in _METRIC_NAMES:
                p["name"], p["definition"], p["role"] = _METRIC_NAMES[infix][0], _METRIC_NAMES[infix][1], "measure"
            elif "0:is" in fam["fixed_tokens"]:
                p["name"] = "是否持有各产品（当期）" if "3:12m" not in fam["fixed_tokens"] else "近 12 月是否持有各产品"
                p["definition"] = "有该产品的账户记 1，否则 0"
                p["role"] = "flag"
            elif "ods.ods_cust_info_di" in fam["origin_tables"]:
                p["name"], p["definition"], p["role"] = "客户基本信息（借来的）", "从客户基本信息表带出的属性，归客户对象所有", "attribute"
            elif "ods.dim_region" in fam["origin_tables"]:
                p["name"], p["definition"], p["role"] = "区域信息（借来的）", "从区域维表带出的属性，归区域对象所有", "attribute"
        else:
            f = next(x for x in pack["fields"] if x["id"] == p["fields"][0])
            if f["name"] in _FIELD_FILLS:
                p["role"], p["name"], p["definition"] = _FIELD_FILLS[f["name"]]
    card["relations"] = [
        {"target_object": "区域", "fields": [by_name["region_id"]["id"]], "cardinality": "n:1",
         "mandatory": True, "evidence": ["INNER JOIN ods.dim_region", "region_id 非空"],
         "confirmation": "static"},
    ]
    card["enums"] = [
        {"field": by_name["cust_type_name"]["id"], "name": "客户类型名称",
         "values": [{"value": "个人", "label": "个人"}, {"value": "企业", "label": "企业"}],
         "basis": [], "source": "logic", "confirmation": "static"},
    ]
    card["pending"] = [
        {"kind": "question", "text": "区域内余额排名是否算业务属性（它依赖区域内其他客户的余额）",
         "fields": [by_name["bal_rank_in_region"]["id"]]},
    ]
    if with_data:
        card["row_type"]["confirmation"] = "data"
        card["objects"][0]["confirmation"] = "data"
        card["relations"][0]["confirmation"] = "data"
        card["relations"][0]["cardinality"] = "n:1"
        for c in card["constraints"]:
            if c["kind"] == "unique":
                c["confirmation"] = "data"
        card["enums"].append(
            {"field": by_name["cust_lvl"]["id"], "name": "客户等级（实际取值）",
             "values": [{"value": v, "label": v} for v in "ABCD"],
             "basis": [], "source": "data", "confirmation": "static"})
    return card

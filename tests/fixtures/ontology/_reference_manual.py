"""参考说明书：我充当模型，对测试资产 DWB_CUST_ASSET_D **从头写**的资产说明书（manual.json，schema 2.0）。

作用有二：
    1. 证明「模型读知识草稿 → 写说明书 → 提醒 → 渲染」这条链走得通（静态版与数据验证版都 0 缺口 0 提醒）；
       数据验证版带一条矛盾——合成数据里客户等级是随机生成的，与分档表达式不符，靠重算比对发现
    2. 渲染出的说明书作为黄金快照（expected/ 之下），也是给人看的样例

写法体现模型主导、少设限：骨架预填的只有每列的角色初始值、技术列一族、名字同干的簇——这里改了两处角色
（证件号是主体自己的标识，不是指向别的对象；客户类型名称是维度属性），同干簇 cust 按概念拆成了几族；
工具给的「表达式模板相同的列」只是一条事实——有的照用成员（各产品余额，fields 里直接写 T01），
有的核对后拆开（模板 T05 把 12 月持有标志和是否风险客户混在一起，分开归族），其余自己归组。
按列名定位，不依赖编号。确认程度两档：static 从草稿事实得出 / data 数据验证过（evidence 里引用检查编号）。

    reference_manual(dossier)                 静态版（只有草稿里的事实）
    reference_manual(dossier, with_data=True) 做完数据检查后的版本（把有检查支撑的判断标成 data 并引用检查编号）
"""

METRIC_FAMILIES = [
    ("bal", "各产品余额", "按产品 × 统计口径汇总的账户余额", "SUM(CASE WHEN 统计口径 = … AND 产品 = … THEN 余额 ELSE 0 END)", "元",
     "同一客户各时间口径之间不可加；可按客户加总"),
    ("cnt", "各产品账户数", "按产品 × 统计口径的去重账户数", "COUNT(DISTINCT CASE WHEN 统计口径 = … AND 产品 = … THEN 账户ID END)", "个",
     "同一客户各时间口径之间不可加；可按客户加总"),
    ("txn", "各产品交易笔数", "按产品 × 统计口径的账户记录数", "COUNT(CASE WHEN 统计口径 = … AND 产品 = … THEN 账户ID END)", "笔",
     "同一客户各时间口径之间不可加；可按客户加总"),
    ("avg", "各产品户均余额", "按产品 × 统计口径的户均余额", "AVG(CASE WHEN 统计口径 = … AND 产品 = … THEN 余额 END)", "元",
     "户均不能加总"),
]
AXIS = "产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月）"
METRIC_EVIDENCE = ["来源都是 ods.ods_acct_balance_di 的 balance / acct_id",
                   "同一个表达式模板换产品和统计口径（概要里的 T01–T04）", "列名形态：{产品}_{指标}_{口径}"]


def _ids(dossier):
    return {f["name"]: f["id"] for f in dossier["fields"]}


def _expr(dossier, name):
    return next(f for f in dossier["fields"] if f["name"] == name)["expressions_by_step"]


def _names(dossier, pred) -> list:
    return [f["id"] for f in dossier["fields"] if pred(f["name"])]


def _template(dossier, example_suffix: str) -> list:
    t = next(t for t in dossier["templates"] if t["example_member"].endswith(example_suffix))
    return list(t["member_ids"])


def _group(gid, name, meaning, fields, evidence, axis="", unit="", aliases=(), nullable_meaning="",
           confirmation="static"):
    return {"id": gid, "name": name, "aliases": list(aliases), "meaning": meaning,
            "fields": fields, "axis": axis, "unit": unit, "nullable_meaning": nullable_meaning,
            "evidence": list(evidence), "confirmation": confirmation}


ROLE_OVERRIDES = {"cert_no": "attribute",        # 证件号：主体自己的标识，不指向别的对象
                  "cust_type_name": "dimension"}   # 客户类型名称：维度属性


def _uid(dossier: dict, keyword: str) -> str:
    """意外清单里文本含 keyword 的那一条的编号（内容指纹，Uxxxx）；数据版用它给每条意外一个下文。"""
    return next((s["id"] for s in (dossier.get("data_evidence") or {}).get("surprises") or [] if keyword in s["text"]), "")


def reference_manual(dossier: dict, with_data: bool = False) -> dict:
    ids = _ids(dossier)
    U = (lambda k: f"画像 {_uid(dossier, k)}") if with_data else (lambda k: "")
    groups, measures = [], []
    grain_ev = ["DDL 主键 (cust_id, data_date)", "质量规则 DQ_0001 也查它", "data_date 由批次变量生成"]
    if with_data:
        grain_ev.append("C001：客户+日期 400 个不同键 = 400 行，唯一性成立")
    groups.append(_group("P01", "键与数据日期", "客户 + 数据日期唯一确定一行",
                         [ids["cust_id"], ids["data_date"]], grain_ev,
                         confirmation="data" if with_data else "static"))
    groups.append(_group("P02", "区域信息（借来的）", "从区域维表带出的属性，归区域对象所有",
                         [ids["region_id"], ids["region_name"], ids["region_lvl"]],
                         ["region_id 全链路直取；区域名称、层级是关联区域维表后直接投影"]
                         + ([U("region_id → region_name") + "：码值↔名称 R03 对应两个名称（区域03 / 区域03（旧），各 28 行），已写进矛盾"] if with_data else [])))
    groups.append(_group("P03", "客户基本信息（借来的）",
                         "从客户基本信息表带出的属性，归客户对象所有；证件号加密",
                         [ids[n] for n in ("cust_name", "cust_type", "cert_no", "branch_id")],
                         ["来源都是 ods.ods_cust_info_di", "都是 MAX(t.x) 带出"]
                         + ([U("cert_no 的空值跟着") + "：cert_no 的空值跟着 cust_type 走（企业客户 100% 为空）",
                             U("cust_type 的取值") + "：码值 P / C 来自客户信息表的类型字段，表达式原文里只在 cust_type_name 的 CASE 里出现"]
                            if with_data else []),
                         nullable_meaning="企业客户（cust_type = C）没有个人证件号，cert_no 为空" if with_data else ""))
    for n, (infix, name, definition, template, unit, additive) in enumerate(METRIC_FAMILIES):
        tpl = next(t for t in dossier["templates"] if t["example_member"].endswith(f"_{infix}_cur"))
        members, gid = list(tpl["member_ids"]), f"P{4 + n:02d}"
        groups.append(_group(gid, name, definition, [tpl["id"]], METRIC_EVIDENCE, axis=AXIS, unit=unit))   # fields 里写模板编号
        first_name = next(f["name"] for f in dossier["fields"] if f["id"] == members[0] and f["name"].endswith("_cur"))
        measures.append({
            "name": name, "group": gid, "fields": [ids[first_name]],
            "definition": definition + "；以当期存款为例：" + first_name,
            "template": next(iter(_expr(dossier, first_name).values())).split(" AS ")[0],
            "filters": ["只统计当期、近1月、近3月、近12月四个统计口径", "上游只取 del_flag = '0' 的有效账户"],
            "time_window": "当期 / 近1月 / 近3月 / 近12月（随列变化）",
            "additive": additive, "unit": unit, "evidence": METRIC_EVIDENCE,
            "confirmation": "static",      # 假库里没有账户源表，重算不了：口径只到 static
        })
    groups += [
        _group("P08", "是否持有各产品（当期）", "当期该产品有账户记 1，否则 0",
               _names(dossier, lambda n: n.startswith("is_hold_") and not n.endswith("_12m")),
               ["MAX(CASE WHEN … THEN '1' ELSE '0' END)", "来源 ods.ods_acct_balance_di"], axis="产品"),
        _group("P09", "近 12 月是否持有各产品", "近 12 月任一统计口径有该产品账户记 1，否则 0",
               _names(dossier, lambda n: n.startswith("is_hold_") and n.endswith("_12m")),
               ["MAX(CASE WHEN … THEN '1' ELSE '0' END)", "来源 ods.ods_acct_balance_di"], axis="产品"),
        _group("P10", "客户类型名称", "客户类型代码翻译：P→个人、C→企业，其余→未知",
               [ids["cust_type_name"]],
               ["表达式里的 CASE 字面量"] + (["C008：实际取值只有 个人/企业", "C010：按表达式重算与存量一致"] if with_data else []),
               confirmation="data" if with_data else "static"),
        _group("P11", "客户等级", "按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D",
               [ids["cust_lvl"]],
               ["表达式里的阈值 CASE（不是字面量对）"] + (["C003：实际取值 A/B/C/D", "C004：按分档规则重算 303 行不符——实际口径与表达式对不上"]
                                                   if with_data else []),
               confirmation="data" if with_data else "static"),
        _group("P12", "是否风险客户", "risk_flag = 1 记 Y，否则 N",
               [ids["is_risk_cust"]], ["表达式里的 CASE 字面量；与 12 月持有标志表达式同模板，但不是一族"]),
        _group("P13", "日期", "客户最早开户日期、首次与最近交易日期",
               [ids["join_date"], ids["first_txn_date"], ids["last_txn_date"]],
               ["MIN / MAX；类型 DATE"] + ([U("first_txn_date 和 last_txn_date") + "、" + U("first_txn_date 和 contact_phone")
                                           + "：首次 / 最近交易日期与联系电话同进同出（约一成客户都为空）"] if with_data else []),
               nullable_meaning="没交易过的客户没有交易日期（约一成，和联系电话同时为空）" if with_data else ""),
        _group("P14", "区域内余额排名", "区域内按当期总余额降序排名",
               [ids["bal_rank_in_region"]], ["RANK() OVER (PARTITION BY region_id …)"]),
        _group("P15", "联系电话", "优先手机号，其次固话，最后 N/A；加密列",
               [ids["contact_phone"]], ["COALESCE(MAX(mobile), MAX(home_phone), 'N/A')", "制品包登记加密方式 SM4"]
               + (["C006：null_cnt = 36，约一成为空", U("last_txn_date 和 contact_phone") + "：和交易日期同进同出"] if with_data else []),
               nullable_meaning="约一成客户为空：不是必有属性" if with_data else "",
               confirmation="data" if with_data else "static"),
        _group("P16", "账户总数", "去重账户数", [ids["acct_cnt"]], ["COUNT(DISTINCT t.acct_id)"], unit="个"),
        _group("P17", "总余额", "当期全部产品余额之和",
               [ids["tot_bal"]], ["SUM(CASE WHEN stat_cycle = 'CUR' …)"]
               + (["C009：按定义重算（当期各产品余额之和）与存量逐行一致"] if with_data else []),
               unit="元", confirmation="data" if with_data else "static"),
        _group("P18", "逾期贷款余额", "逾期 30 天以上的贷款余额；少量负数是冲销",
               [ids["overdue_loa_bal"]], ["SUM(CASE WHEN prod_code = 'LOA' AND overdue_days > 30 …)"]
               + ([U("overdue_loa_bal 有负数") + "：负数 8 行（2%），是冲销"] if with_data else []), unit="元"),
        _group("P19", "技术列", "审计、批次、常量列，不进业务语义",
               [ids[n] for n in ("etl_cycle", "etl_time", "data_src", "del_flag")], ["都是常量或批次变量"]),
    ]
    from ontology_view import ROLE_LABELS
    roles = {f["name"]: ROLE_LABELS.get(f.get("role"), "属性") for f in dossier["fields"]}
    roles.update({k: {"attribute": "属性", "dimension": "维度"}[v] for k, v in ROLE_OVERRIDES.items()})
    tot_expr = next(iter(_expr(dossier, "tot_bal").values())).split(" AS ")[0]
    manual = {
        "schema_version": "2.0",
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
            "evidence": grain_ev + ["写入方式：每日 TRUNCATE PARTITION 重写", "data_date 是分区列，值来自批次变量"],
            "confirmation": "data" if with_data else "static",
        },
        "access_rules": {
            "must_filters": [{"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期",
                              "fields": [ids["data_date"]], "evidence": ["DDL：PARTITION BY RANGE (data_date)"]}],
            "partition": {"column": ids["data_date"], "how_to_pick_latest": "取 data_date 的最大值",
                          "data_range": "", "evidence": ["DDL：PARTITION BY RANGE (data_date)"]},
            "freshness": "", "counting_notes": "一行是客户 × 日；按客户计数要先按 cust_id 去重",
            "evidence": ["粒度键 (cust_id, data_date)"],
        },
        "catalog": {"groups": groups, "roles": {ids[n]: r for n, r in roles.items()}},
        "metrics": {
            "measures": measures + [
                {"name": "总余额", "group": "P17", "fields": [ids["tot_bal"]],
                 "definition": "当期全部产品的余额之和（含存款、理财、基金、贷款、保险、债券）",
                 "template": tot_expr,
                 "filters": ["只统计当期（stat_cycle = 'CUR'）的账户余额"],
                 "time_window": "当期",
                 "additive": "跨数据日期不可加（每日都是全量快照）；可按客户加总",
                 "unit": "元", "evidence": ["表达式原文"] + (["C009：重算比对成立"] if with_data else []),
                 "confirmation": "data" if with_data else "static"},
            ],
            "enums": [
                {"field": ids["cust_type_name"], "name": "客户类型名称",
                 "values": [{"value": "个人", "label": "个人"}, {"value": "企业", "label": "企业"}],
                 "evidence": ["表达式里的 CASE 字面量"] + (["C008：实际取值", "C010：重算比对成立"] if with_data else []),
                 "confirmation": "data" if with_data else "static"},
                {"field": ids["cust_lvl"], "name": "客户等级", "values": [{"value": v, "label": v} for v in "ABCD"],
                 "evidence": ["表达式里的阈值 CASE"] + (["C003：实际取值 A/B/C/D"] if with_data else []),
                 "confirmation": "data" if with_data else "static"},
                {"field": ids["is_risk_cust"], "name": "是否风险客户",
                 "values": [{"value": "Y", "label": "是"}, {"value": "N", "label": "否"}],
                 "evidence": ["表达式里的 CASE 字面量"], "confirmation": "static"},
            ],
            "rules": [{"name": "客户等级分档", "fields": [ids["cust_lvl"]],
                       "text": "按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D",
                       "template": next(iter(_expr(dossier, "cust_lvl").values())).split(" AS ")[0],
                       "evidence": ["表达式原文"] + (["C004：按这条规则重算不成立（diff_cnt=303）"] if with_data else []),
                       "confirmation": "data" if with_data else "static"}],
        },
        "conflicts": ([{
            "kind": "质量规则与数据不符",
            "text": "质量规则 DQ_0002 声称同一日期下证件号唯一；实际企业客户（约一半的行）没有证件号，证件号非空的只有 205 个键——"
                    "这条规则对一半的行没有约束力（证件号为空时不查）",
            "fields": [ids["cert_no"], ids["data_date"]],
            "evidence": ["质量规则 DQ_0002 的 SQL 原文", "C002 不成立：key_cnt=205 / row_cnt=400"],
        }, {
            "kind": "码表不是一对一",
            "text": "区域编码 R03 在表里对应两个名称：区域03、区域03（旧），各 28 行——维表里像是改过名，本表带着历史值",
            "fields": [ids["region_id"], ids["region_name"]],
            "evidence": ["画像：码值↔名称的对应表（region_id → region_name 不是一对一）"],
        }, {
            "kind": "规则与数据不符",
            "text": "客户等级按表达式里的分档规则（≥500 万 A、≥100 万 B、>0 C、其余 D）重算，400 行里 303 行与落表值不符；"
                    "全表总余额最大约 60.6 万，按规则应全是 C，实际 A–D 都有——等级列的实际口径与表达式对不上",
            "fields": [ids["cust_lvl"], ids["tot_bal"]],
            "evidence": ["step_2 cust_lvl 表达式原文", "C004：重算不成立（diff_cnt=303）"],
        }] if with_data else []),
    }
    return manual



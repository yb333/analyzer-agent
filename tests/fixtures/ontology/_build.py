#!/usr/bin/env python3
"""生成本地测试资产 DWB_CUST_ASSET_D（客户资产日表，约 130 列的宽表）。

资产说明书（语义视角）的端到端测试资产（逆向技能 analyze 落知识草稿 → 本体技能出说明书）。全部内容为合成数据，
不含任何真实业务口径；形态对齐真实制品：术加制品包 + LTS 调度 + DQ 质量规则 +
DDL 放同一目录（`run.py analyze --input` 直入，类型自动识别；DDL 按后缀收录，
所以必须放在目录顶层，不能放子目录）。

列按族生成（验证「先骨架、再成族、例外单看」）：
  - 客户基本信息块（借来的）：同源
  - 余额/账户数/交易笔数/户均余额 × 6 产品 × 4 时间口径 = 96 列：同源 + 同形 + 同名形态
  - 是否持有 × 产品（当期 / 近 12 月）= 12 列：同形 + 同名形态
  - 客户等级（阈值 CASE）、风险标志、日期、区域排名（窗口）、兜底联系电话
  - 审计与常量列
  - 例外：归不进族的 3 个单独口径

重新生成：python3 tests/fixtures/ontology/_build.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analyzer"))

from openpyxl import Workbook  # noqa: E402

from _build_xlsx import build_xlsx  # noqa: E402

ASSET_DIR = HERE / "dwb_cust_asset_d"

SCHEMA = "dws"
TABLE = "dwb_cust_asset_d"
GROUP_CODE = "GR_CUST_ASSET"
GROUP_EN = "DWB_CUST_ASSET_D"
CYCLE = "20261218"

# (代码, 中文名)
PRODUCTS = [("DEP", "存款"), ("WEA", "理财"), ("FND", "基金"),
            ("LOA", "贷款"), ("INS", "保险"), ("BON", "债券")]
# (列后缀, 中文名, 加工口径里的取值)
WINDOWS = [("cur", "当期", "CUR"), ("m1", "近1月日均", "M1"),
           ("m3", "近3月日均", "M3"), ("m12", "近12月日均", "M12")]
# (列后缀, 中文名, 聚合方式)
METRICS = [("bal", "余额", "SUM"), ("cnt", "账户数", "COUNT DISTINCT"),
           ("txn", "交易笔数", "COUNT"), ("avg", "户均余额", "AVG")]

R0001, R0002, R0003 = "R0001", "R0002", "R0003"


def _metric_cols():
    """产品 × 指标 × 时间口径 的叉乘列。"""
    cols = []
    for pcode, pcn in PRODUCTS:
        for mkey, mcn, agg in METRICS:
            for wkey, wcn, wval in WINDOWS:
                cond = f"t.stat_cycle = '{wval}' AND t.prod_code = '{pcode}'"
                if agg == "SUM":
                    expr, typ = f"SUM(CASE WHEN {cond} THEN t.balance ELSE 0 END)", "DECIMAL(20,2)"
                elif agg == "COUNT DISTINCT":
                    expr, typ = f"COUNT(DISTINCT CASE WHEN {cond} THEN t.acct_id END)", "BIGINT"
                elif agg == "COUNT":
                    expr, typ = f"COUNT(CASE WHEN {cond} THEN t.acct_id END)", "BIGINT"
                else:
                    expr, typ = f"AVG(CASE WHEN {cond} THEN t.balance END)", "DECIMAL(20,2)"
                cols.append((f"{pcode.lower()}_{mkey}_{wkey}", expr, typ, f"{pcn}{mcn}-{wcn}"))
    return cols


def _hold_cols():
    """是否持有 × 产品：当期与近 12 月两种口径。"""
    cols = []
    for pcode, pcn in PRODUCTS:
        cols.append((f"is_hold_{pcode.lower()}",
                     f"MAX(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = '{pcode}' "
                     f"THEN '1' ELSE '0' END)",
                     "CHAR(1)", f"是否持有{pcn}"))
    for pcode, pcn in PRODUCTS:
        cols.append((f"is_hold_{pcode.lower()}_12m",
                     f"MAX(CASE WHEN t.prod_code = '{pcode}' THEN '1' ELSE '0' END)",
                     "CHAR(1)", f"近12月是否持有{pcn}"))
    return cols


def _basic_cols():
    return [
        ("cust_name", "MAX(t.cust_name)", "VARCHAR(128)", "客户名称"),
        ("cust_type", "MAX(t.cust_type)", "VARCHAR(8)", "客户类型"),
        ("cust_type_name",
         "CASE WHEN MAX(t.cust_type) = 'P' THEN '个人' WHEN MAX(t.cust_type) = 'C' "
         "THEN '企业' ELSE '未知' END",
         "VARCHAR(16)", "客户类型名称"),
        ("cert_no", "MAX(t.cert_no)", "VARCHAR(32)", "证件号码"),
        ("region_name", "r.region_name", "VARCHAR(128)", "区域名称"),
        ("region_lvl", "r.region_lvl", "VARCHAR(8)", "区域层级"),
        ("branch_id", "MAX(t.branch_id)", "VARCHAR(32)", "归属机构编码"),
        ("join_date", "MIN(t.join_date)", "DATE", "开户日期"),
    ]


def _misc_cols():
    cur_bal = "SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END)"
    return [
        ("cust_lvl",
         f"CASE WHEN {cur_bal} >= 5000000 THEN 'A' WHEN {cur_bal} >= 1000000 THEN 'B' "
         f"WHEN {cur_bal} > 0 THEN 'C' ELSE 'D' END",
         "VARCHAR(2)", "客户等级"),
        ("is_risk_cust", "MAX(CASE WHEN t.risk_flag = '1' THEN 'Y' ELSE 'N' END)",
         "CHAR(1)", "是否风险客户"),
        ("first_txn_date", "MIN(t.first_txn_date)", "DATE", "首次交易日期"),
        ("last_txn_date", "MAX(t.last_txn_date)", "DATE", "最近交易日期"),
        ("bal_rank_in_region", f"RANK() OVER (PARTITION BY t.region_id ORDER BY {cur_bal} DESC)",
         "INTEGER", "区域内余额排名"),
        ("contact_phone", "COALESCE(MAX(t.mobile), MAX(t.home_phone), 'N/A')",
         "VARCHAR(128)", "联系电话"),
        ("acct_cnt", "COUNT(DISTINCT t.acct_id)", "BIGINT", "账户总数"),
        ("tot_bal", cur_bal, "DECIMAL(20,2)", "总余额"),
        ("overdue_loa_bal",
         "SUM(CASE WHEN t.prod_code = 'LOA' AND t.overdue_days > 30 THEN t.balance ELSE 0 END)",
         "DECIMAL(20,2)", "逾期30天以上贷款余额"),
        ("data_date", f"TO_DATE('${{P_CYCLE_ID}}', 'YYYYMMDD')", "DATE", "数据日期"),
        ("etl_cycle", f"'${{P_CYCLE_ID}}'", "VARCHAR(16)", "加工批次"),
        ("etl_time", "CURRENT_TIMESTAMP", "TIMESTAMP", "加工时间"),
        ("data_src", "'DWS_EDW'", "VARCHAR(32)", "数据来源系统"),
        ("del_flag", "'0'", "CHAR(1)", "删除标志"),
    ]


# 分组键（不参与聚合，直接投影）
KEY_COLS = [("cust_id", "VARCHAR(64)", "客户ID"), ("region_id", "VARCHAR(16)", "区域编码")]


def final_columns():
    """目标表全部列，按 SELECT 顺序：[{name, expr, type, comment, block}]。"""
    cols = [{"name": n, "expr": f"t.{n}", "type": t, "comment": c, "block": "key"}
            for n, t, c in KEY_COLS]
    for block, fn in (("basic", _basic_cols), ("metric", _metric_cols),
                      ("hold", _hold_cols), ("misc", _misc_cols)):
        for n, e, t, c in fn():
            cols.append({"name": n, "expr": e, "type": t, "comment": c, "block": block})
    return cols


def _sql_r0001():
    return (
        "SELECT a.acct_id, a.cust_id, a.prod_code, a.balance, a.stat_cycle, a.acct_date, "
        "a.first_txn_date, a.last_txn_date, a.risk_flag, a.overdue_days, a.mobile, a.home_phone, "
        "c.cust_name, c.cust_type, c.cert_no, c.region_id, c.branch_id, c.join_date "
        "FROM ods.ods_acct_balance_di a "
        "JOIN ods.ods_cust_info_di c ON a.cust_id = c.cust_id "
        "WHERE a.del_flag = '0'"
    )


def _sql_r0002():
    selects = ",\n       ".join(f'{c["expr"]} AS {c["name"]}' for c in final_columns())
    return (
        f"SELECT\n       {selects}\n"
        "FROM dws.tmp_cust_asset_detail t\n"
        "JOIN ods.dim_region r ON t.region_id = r.region_id\n"
        "WHERE t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')\n"
        "GROUP BY t.cust_id, t.region_id, r.region_name, r.region_lvl"
    )


# ── 加密字段（制品包 TargetFields「加密方式」列）：个人敏感信息 ──
ENCRYPTED = {"cert_no": "SM4", "contact_phone": "SM4"}


def _rules():
    common = dict(rule_group_code=GROUP_CODE, rule_group_en=GROUP_EN, project_code="P_CUST_ASSET",
                  data_source="DWS_EDW", business_owner="li_si", owner="li_si")
    return [
        dict(rule_code=R0001, rule_type=1, exec_sequence=1, rule_name="客户资产明细加工",
             target_schema=SCHEMA, target_table="tmp_cust_asset_detail",
             delete_mode="1", delete_condition="", query_sql=_sql_r0001(), **common),
        dict(rule_code=R0002, rule_type=1, exec_sequence=2, rule_name="客户资产日表加工",
             target_schema=SCHEMA, target_table=TABLE,
             delete_mode="5", delete_condition="P_CUR", query_sql=_sql_r0002(), **common),
        dict(rule_code=R0003, rule_type=12, exec_sequence=0, rule_name="P_CYCLE_ID",
             target_schema="", target_table="", delete_mode="", delete_condition="",
             query_sql="", **common),
    ]


def _target_fields():
    rows = []
    tmp_cols = [("acct_id", "VARCHAR(32)", "账户ID"), ("cust_id", "VARCHAR(64)", "客户ID"),
                ("prod_code", "VARCHAR(8)", "产品代码"), ("balance", "DECIMAL(20,2)", "账户余额"),
                ("stat_cycle", "VARCHAR(8)", "统计口径"), ("acct_date", "DATE", "账户日期"),
                ("first_txn_date", "DATE", "首次交易日期"), ("last_txn_date", "DATE", "最近交易日期"),
                ("risk_flag", "CHAR(1)", "风险标志"), ("overdue_days", "INTEGER", "逾期天数"),
                ("mobile", "VARCHAR(128)", "手机号"), ("home_phone", "VARCHAR(128)", "固话"),
                ("cust_name", "VARCHAR(128)", "客户名称"), ("cust_type", "VARCHAR(8)", "客户类型"),
                ("cert_no", "VARCHAR(32)", "证件号码"), ("region_id", "VARCHAR(16)", "区域编码"),
                ("branch_id", "VARCHAR(32)", "归属机构编码"), ("join_date", "DATE", "开户日期")]
    for n, t, c in tmp_cols:
        rows.append(dict(rule_code=R0001, target_field=n, source_field="", field_type=t, remark=c))
    for c in final_columns():
        rows.append(dict(rule_code=R0002, target_field=c["name"], source_field="",
                         field_type=c["type"], remark=c["comment"],
                         encryption=ENCRYPTED.get(c["name"], ""),
                         alias=c["comment"] if c["block"] == "key" else ""))
    return rows


def _group_variables():
    return [dict(rule_code=R0002, var_name="P_CYCLE_ID", default_value=CYCLE)]


def _dq_rows():
    """DQ 质量规则：主键唯一、证件号唯一、客户名称非空。"""
    return [
        ("DQ_0001", "客户资产主键唯一性检查", "客户ID+数据日期 在表内唯一",
         "唯一性", "高",
         "SELECT cust_id, data_date FROM dws.dwb_cust_asset_d "
         "GROUP BY cust_id, data_date HAVING COUNT(*) > 1"),
        ("DQ_0002", "证件号唯一性检查", "同一数据日期下证件号唯一",
         "唯一性", "高",
         "SELECT cert_no, data_date FROM dws.dwb_cust_asset_d "
         "WHERE data_date = '20261218' GROUP BY cert_no, data_date HAVING COUNT(*) > 1"),
        ("DQ_0003", "客户名称非空检查", "客户名称不能为空",
         "非空", "中",
         "SELECT cust_id, data_date FROM dws.dwb_cust_asset_d WHERE cust_name IS NULL"),
    ]


def _write_dq(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "规则基础信息"
    ws.append(["规则Number", "规则中文名", "规则中文描述", "检查类型", "告警级别",
               "SQL", "目标表", "目标表schema", "规则负责人"])
    for num, name, desc, ctype, level, sql in _dq_rows():
        ws.append([num, name, desc, ctype, level, sql, TABLE, SCHEMA, "li_si"])
    wb.create_sheet("参数配置")
    wb.create_sheet("输出列配置")
    wb.save(str(path))


def _write_lts(path):
    """LTS 调度任务：每日凌晨的 F 任务（任务名 _F 尾缀 → F 任务）。"""
    task = "TASK_DWB_CUST_ASSET_D_F"
    wb = Workbook()
    ws = wb.active
    ws.title = "tasks"
    ws.append(["项目名称", "任务组名称", "任务名称", "任务类型", "开始时间", "调度周期",
               "依赖上一周期", "责任人", "是否一天多调"])
    ws.append(["客户资产项目", "客户资产组", task, "周期任务", "2026-01-01 00:00:00",
               "0 30 2 * * ?", "是", "li_si", "否"])
    wj = wb.create_sheet("jobs")
    wj.append(["任务名称", "job名称", "job类型", "job的父节点名称", "job重试次数",
               "job重试间隔", "job超时时间", "job异常处理方式", "执行路径信息"])
    wj.append([task, "Pjob_DWB_CUST_ASSET_D_F", "datacom", "", "2", "5", "3600", "中断",
               "/opt/dws/jobs/DWS_EDW/Pjob_DWB_CUST_ASSET_D_F"])
    wp = wb.create_sheet("taskParams")
    wp.append(["任务名称", "参数名称", "参数值"])
    wp.append([task, "V_GROUP_CODE", GROUP_CODE])
    wp.append([task, "p_cycle_id", CYCLE])
    wb.save(str(path))


def _target_ddl():
    cols = final_columns()
    lines = [f"CREATE TABLE {SCHEMA}.{TABLE} ("]
    body = []
    for c in cols:
        not_null = " NOT NULL" if c["name"] in ("cust_id", "region_id", "data_date") else ""
        body.append(f"  {c['name']} {c['type']}{not_null}")
    body.append("  CONSTRAINT pk_dwb_cust_asset_d PRIMARY KEY (cust_id, data_date)")
    body.append("  CONSTRAINT uk_cust_asset_cert UNIQUE (cert_no, data_date)")
    lines.append(",\n".join(body))
    lines.append(")")
    lines.append("WITH (orientation=column, compression=low)")
    lines.append("DISTRIBUTE BY HASH (cust_id)")
    lines.append("PARTITION BY RANGE (data_date) (")
    lines.append("  PARTITION p202612 VALUES LESS THAN ('20261219'),")
    lines.append("  PARTITION p202701 VALUES LESS THAN ('20270201')")
    lines.append(")")
    lines.append(";")
    lines.append("")
    lines.append(f"COMMENT ON TABLE {SCHEMA}.{TABLE} IS '客户资产日表';")
    for c in cols:
        lines.append(f"COMMENT ON COLUMN {SCHEMA}.{TABLE}.{c['name']} IS '{c['comment']}';")
    return "\n".join(lines) + "\n"


def _source_ddls():
    return {
        "ods_acct_balance_di.sql": """-- 账户余额日增量（源系统同步，无主键声明）
CREATE TABLE ods.ods_acct_balance_di (
  acct_id VARCHAR(32),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  balance DECIMAL(20,2),
  stat_cycle VARCHAR(8),
  acct_date DATE,
  first_txn_date DATE,
  last_txn_date DATE,
  risk_flag CHAR(1),
  overdue_days INTEGER,
  mobile VARCHAR(128),
  home_phone VARCHAR(128),
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_acct_balance_di IS '账户余额日增量表';
COMMENT ON COLUMN ods.ods_acct_balance_di.acct_id IS '账户ID';
COMMENT ON COLUMN ods.ods_acct_balance_di.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_acct_balance_di.balance IS '账户余额';
""",
        "ods_cust_info_di.sql": """-- 客户基本信息（源系统同步，列级主键写法）
CREATE TABLE ods.ods_cust_info_di (
  cust_id VARCHAR(64) NOT NULL PRIMARY KEY,
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  cert_no VARCHAR(32) NOT NULL UNIQUE,
  region_id VARCHAR(16),
  branch_id VARCHAR(32),
  join_date DATE
);
COMMENT ON TABLE ods.ods_cust_info_di IS '客户基本信息表';
COMMENT ON COLUMN ods.ods_cust_info_di.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_cust_info_di.cust_name IS '客户名称';
COMMENT ON COLUMN ods.ods_cust_info_di.cert_no IS '证件号码';
""",
        "dim_region.sql": """-- 区域维表
CREATE TABLE ods.dim_region (
  region_id VARCHAR(16) NOT NULL,
  region_name VARCHAR(128),
  region_lvl VARCHAR(8),
  CONSTRAINT pk_dim_region PRIMARY KEY (region_id)
);
COMMENT ON TABLE ods.dim_region IS '区域维表';
COMMENT ON COLUMN ods.dim_region.region_id IS '区域编码';
COMMENT ON COLUMN ods.dim_region.region_name IS '区域名称';
""",
    }


def build(asset_dir: Path = ASSET_DIR) -> Path:
    asset_dir.mkdir(parents=True, exist_ok=True)
    build_xlsx(str(asset_dir / "execution_tasks.xlsx"), rules=_rules(),
               target_fields=_target_fields(), group_variables=_group_variables())
    _write_dq(asset_dir / "dq_rules.xlsx")
    _write_lts(asset_dir / "lts_tasks.xlsx")
    (asset_dir / f"{TABLE}.sql").write_text(_target_ddl(), encoding="utf-8")
    for name, text in _source_ddls().items():
        (asset_dir / name).write_text(text, encoding="utf-8")
    return asset_dir


if __name__ == "__main__":
    out = build()
    print(f"生成: {out}（目标表 {len(final_columns())} 列）")

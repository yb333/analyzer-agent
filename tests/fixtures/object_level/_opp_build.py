#!/usr/bin/env python3
"""生成"机会点"这组本地测试资产（对象级语义模型的样例输入）。全部是合成数据，不含任何真实业务口径。

五个资产、两类对象，覆盖对象级要面对的几种情形：
  DIM_CUSTOMER      客户维表（MERGE，当前态）            邻居对象"客户"的主表
  DWB_OPP_INFO_D    机会点信息日表（分区覆写）            对象"机会点"的主表：关联客户表（引擎能追到关联事实）
  DWB_OPP_PLAN_D    机会点方案日表                        补充表：SQL 里就关联了机会点（关联事实 + 借来的机会点名称）；
                                                          自带一份客户号副本（物理来源与主表不同——近路要靠数据验证）
  DWB_OPP_FCST_M    机会点预测月表（机会点 × 预测月份）    补充表：SQL 里没有关联，只靠同名列 opp_id 挂接
  DWB_OPP_APPROVAL_D 机会点审批表（审批通过才转成机会点）   前置过程表：审批单回写机会点编号；机会点记来源审批单号

形态对齐真实制品：术加制品包 + DDL 放同一目录（DDL 放顶层，按后缀收录）。
重新生成：python3 tests/fixtures/object_level/_opp_build.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analyzer"))

from _build_xlsx import build_xlsx  # noqa: E402

CYCLE = "20261218"

# ── 源表 DDL（ODS，同步来的，没有主键声明）──
SOURCES = {
    "ods_cust_info.sql": """-- 客户基本信息（源系统同步）
CREATE TABLE ods.ods_cust_info (
  cust_id VARCHAR(64),
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  region_id VARCHAR(16),
  manager_id VARCHAR(32),
  join_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_cust_info IS '客户基本信息表';
COMMENT ON COLUMN ods.ods_cust_info.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_cust_info.cust_name IS '客户名称';
COMMENT ON COLUMN ods.ods_cust_info.manager_id IS '客户经理ID';
""",
    "ods_opp_info.sql": """-- 机会点信息（源系统同步）
CREATE TABLE ods.ods_opp_info (
  opp_id VARCHAR(32),
  opp_name VARCHAR(256),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  opp_amt DECIMAL(20,2),
  stage_code VARCHAR(8),
  status VARCHAR(8),
  manager_id VARCHAR(32),
  apply_no VARCHAR(32),
  expect_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_info IS '机会点信息表';
COMMENT ON COLUMN ods.ods_opp_info.opp_id IS '机会点编号';
COMMENT ON COLUMN ods.ods_opp_info.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_opp_info.apply_no IS '来源审批单号';
""",
    "ods_opp_plan.sql": """-- 机会点方案（源系统同步；cust_id 是建方案时记下的副本）
CREATE TABLE ods.ods_opp_plan (
  plan_id VARCHAR(32),
  opp_id VARCHAR(32),
  cust_id VARCHAR(64),
  plan_name VARCHAR(256),
  plan_amt DECIMAL(20,2),
  plan_status VARCHAR(8),
  plan_ver INTEGER,
  eff_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_plan IS '机会点方案表';
COMMENT ON COLUMN ods.ods_opp_plan.cust_id IS '客户ID（建方案时的副本）';
""",
    "ods_opp_fcst.sql": """-- 机会点预测明细（源系统同步）
CREATE TABLE ods.ods_opp_fcst (
  opp_id VARCHAR(32),
  fcst_month VARCHAR(6),
  fcst_amt DECIMAL(20,2),
  fcst_qty DECIMAL(20,2),
  fcst_version INTEGER,
  fcst_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_fcst IS '机会点预测明细表';
""",
    "ods_opp_apply.sql": """-- 机会点审批申请（源系统同步；通过后回写机会点编号）
CREATE TABLE ods.ods_opp_apply (
  apply_no VARCHAR(32),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  apply_amt DECIMAL(20,2),
  apply_date DATE,
  approve_status VARCHAR(8),
  approve_date DATE,
  opp_id VARCHAR(32),
  approve_user VARCHAR(32)
);
COMMENT ON TABLE ods.ods_opp_apply IS '机会点审批申请表';
COMMENT ON COLUMN ods.ods_opp_apply.opp_id IS '转成的机会点编号';
""",
}

_STAGE_CASE = ("CASE WHEN a.stage_code = '10' THEN '初步接触' WHEN a.stage_code = '20' THEN '需求确认' "
               "WHEN a.stage_code = '30' THEN '方案报价' WHEN a.stage_code = '40' THEN '商务谈判' ELSE '未知' END")
_STATUS_CASE = ("CASE WHEN a.status = '1' THEN '进行中' WHEN a.status = '2' THEN '已赢' "
                "WHEN a.status = '3' THEN '已输' ELSE '未知' END")
_PLAN_CASE = ("CASE WHEN p.plan_status = '1' THEN '草稿' WHEN p.plan_status = '2' THEN '已提交' "
              "WHEN p.plan_status = '3' THEN '已确认' ELSE '未知' END")
_APPROVAL_CASE = ("CASE WHEN a.approve_status = '0' THEN '审批中' WHEN a.approve_status = '1' THEN '通过' "
                  "WHEN a.approve_status = '2' THEN '驳回' ELSE '未知' END")
_DT = f"TO_DATE('${{P_CYCLE_ID}}', 'YYYYMMDD')"

# ── 五个资产：每个一条取数规则 ──
# name=资产目录名 / table / comment / delete_mode,delete_condition / uses_cycle / sql / cols (名, 类型, 中文名, 非空)
#   / pk / distribute / sources（要带的源表 DDL）
ASSETS = [
    dict(
        name="DIM_CUSTOMER", table="dim_customer", comment="客户维表", rule_name="客户维表加工",
        delete_mode="6", delete_condition="f.cust_id = t.cust_id", uses_cycle=False,
        sql=("SELECT c.cust_id, c.cust_name, c.cust_type, c.region_id, c.manager_id, "
             "CURRENT_TIMESTAMP AS etl_time FROM ods.ods_cust_info c WHERE c.del_flag = '0'"),
        cols=[("cust_id", "VARCHAR(64)", "客户ID", True), ("cust_name", "VARCHAR(128)", "客户名称", False),
              ("cust_type", "VARCHAR(8)", "客户类型", False), ("region_id", "VARCHAR(16)", "区域编码", False),
              ("manager_id", "VARCHAR(32)", "客户经理ID", False), ("etl_time", "TIMESTAMP", "加工时间", False)],
        pk=["cust_id"], distribute="cust_id", partition=None, sources=["ods_cust_info.sql"]),
    dict(
        name="DWB_OPP_INFO_D", table="dwb_opp_info_d", comment="机会点信息日表", rule_name="机会点信息日表加工",
        delete_mode="5", delete_condition="P_CUR", uses_cycle=True,
        sql=("SELECT a.opp_id, a.opp_name, a.cust_id, c.cust_name, a.prod_code, a.opp_amt, a.stage_code, "
             f"{_STAGE_CASE} AS stage_name, {_STATUS_CASE} AS status_name, a.manager_id, a.apply_no, a.expect_date, "
             f"{_DT} AS data_date, CURRENT_TIMESTAMP AS etl_time "
             "FROM ods.ods_opp_info a JOIN ods.ods_cust_info c ON a.cust_id = c.cust_id WHERE a.del_flag = '0'"),
        cols=[("opp_id", "VARCHAR(32)", "机会点编号", True), ("opp_name", "VARCHAR(256)", "机会点名称", False),
              ("cust_id", "VARCHAR(64)", "客户ID", True), ("cust_name", "VARCHAR(128)", "客户名称", False),
              ("prod_code", "VARCHAR(8)", "产品代码", False), ("opp_amt", "DECIMAL(20,2)", "机会点金额", False),
              ("stage_code", "VARCHAR(8)", "阶段代码", False), ("stage_name", "VARCHAR(32)", "阶段名称", False),
              ("status_name", "VARCHAR(16)", "状态", False), ("manager_id", "VARCHAR(32)", "客户经理ID", False),
              ("apply_no", "VARCHAR(32)", "来源审批单号", False), ("expect_date", "DATE", "预计成交日期", False),
              ("data_date", "DATE", "数据日期", True), ("etl_time", "TIMESTAMP", "加工时间", False)],
        pk=["opp_id", "data_date"], distribute="opp_id", partition="data_date",
        sources=["ods_opp_info.sql", "ods_cust_info.sql"]),
    dict(
        name="DWB_OPP_PLAN_D", table="dwb_opp_plan_d", comment="机会点方案日表", rule_name="机会点方案日表加工",
        delete_mode="5", delete_condition="P_CUR", uses_cycle=True,
        sql=("SELECT p.plan_id, p.opp_id, o.opp_name, p.cust_id, p.plan_name, p.plan_amt, "
             f"{_PLAN_CASE} AS plan_status_name, p.plan_ver, p.eff_date, {_DT} AS data_date, "
             "CURRENT_TIMESTAMP AS etl_time FROM ods.ods_opp_plan p JOIN ods.ods_opp_info o ON p.opp_id = o.opp_id "
             "WHERE p.del_flag = '0'"),
        cols=[("plan_id", "VARCHAR(32)", "方案ID", True), ("opp_id", "VARCHAR(32)", "机会点编号", True),
              ("opp_name", "VARCHAR(256)", "机会点名称", False), ("cust_id", "VARCHAR(64)", "客户ID", False),
              ("plan_name", "VARCHAR(256)", "方案名称", False), ("plan_amt", "DECIMAL(20,2)", "方案金额", False),
              ("plan_status_name", "VARCHAR(16)", "方案状态", False), ("plan_ver", "INTEGER", "方案版本", False),
              ("eff_date", "DATE", "生效日期", False), ("data_date", "DATE", "数据日期", True),
              ("etl_time", "TIMESTAMP", "加工时间", False)],
        pk=["plan_id", "data_date"], distribute="plan_id", partition="data_date", sources=["ods_opp_plan.sql", "ods_opp_info.sql"]),
    dict(
        name="DWB_OPP_FCST_M", table="dwb_opp_fcst_m", comment="机会点预测月表", rule_name="机会点预测月表加工",
        delete_mode="5", delete_condition="P_CUR", uses_cycle=True,
        sql=("SELECT f.opp_id, f.fcst_month, SUM(f.fcst_amt) AS fcst_amt, SUM(f.fcst_qty) AS fcst_qty, "
             f"MAX(f.fcst_version) AS fcst_version, MAX(f.fcst_date) AS fcst_date, {_DT} AS data_date, "
             "CURRENT_TIMESTAMP AS etl_time FROM ods.ods_opp_fcst f WHERE f.del_flag = '0' "
             "GROUP BY f.opp_id, f.fcst_month"),
        cols=[("opp_id", "VARCHAR(32)", "机会点编号", True), ("fcst_month", "VARCHAR(6)", "预测月份", True),
              ("fcst_amt", "DECIMAL(20,2)", "预测金额", False), ("fcst_qty", "DECIMAL(20,2)", "预测数量", False),
              ("fcst_version", "INTEGER", "预测版本", False), ("fcst_date", "DATE", "预测日期", False),
              ("data_date", "DATE", "数据日期", True), ("etl_time", "TIMESTAMP", "加工时间", False)],
        pk=["opp_id", "fcst_month", "data_date"], distribute="opp_id", partition="data_date", sources=["ods_opp_fcst.sql"]),
    dict(
        name="DWB_OPP_APPROVAL_D", table="dwb_opp_approval_d", comment="机会点审批表", rule_name="机会点审批表加工",
        delete_mode="5", delete_condition="P_CUR", uses_cycle=True,
        sql=("SELECT a.apply_no, a.cust_id, a.prod_code, a.apply_amt, a.apply_date, a.approve_status, "
             f"{_APPROVAL_CASE} AS approve_status_name, a.approve_date, a.opp_id, a.approve_user, "
             f"{_DT} AS data_date, CURRENT_TIMESTAMP AS etl_time FROM ods.ods_opp_apply a"),
        cols=[("apply_no", "VARCHAR(32)", "审批单号", True), ("cust_id", "VARCHAR(64)", "客户ID", False),
              ("prod_code", "VARCHAR(8)", "产品代码", False), ("apply_amt", "DECIMAL(20,2)", "申请金额", False),
              ("apply_date", "DATE", "申请日期", False), ("approve_status", "VARCHAR(8)", "审批状态代码", False),
              ("approve_status_name", "VARCHAR(16)", "审批状态", False), ("approve_date", "DATE", "审批日期", False),
              ("opp_id", "VARCHAR(32)", "机会点编号", False), ("approve_user", "VARCHAR(32)", "审批人", False),
              ("data_date", "DATE", "数据日期", True), ("etl_time", "TIMESTAMP", "加工时间", False)],
        pk=["apply_no", "data_date"], distribute="apply_no", partition="data_date", sources=["ods_opp_apply.sql"]),
]


def _ddl(a: dict) -> str:
    t = f"dws.{a['table']}"
    body = [f"  {n} {ty}{' NOT NULL' if nn else ''}" for n, ty, _c, nn in a["cols"]]
    body.append(f"  CONSTRAINT pk_{a['table']} PRIMARY KEY ({', '.join(a['pk'])})")
    lines = [f"CREATE TABLE {t} (", ",\n".join(body), ")", "WITH (orientation=column, compression=low)",
             f"DISTRIBUTE BY HASH ({a['distribute']})"]
    if a["partition"]:
        lines += [f"PARTITION BY RANGE ({a['partition']}) (",
                  "  PARTITION p202612 VALUES LESS THAN ('20261219'),",
                  "  PARTITION p202701 VALUES LESS THAN ('20270201')", ")"]
    lines.append(";")
    lines.append("")
    lines.append(f"COMMENT ON TABLE {t} IS '{a['comment']}';")
    for n, _ty, c, _nn in a["cols"]:
        lines.append(f"COMMENT ON COLUMN {t}.{n} IS '{c}';")
    return "\n".join(lines) + "\n"


def build(root: Path = HERE) -> list:
    for a in ASSETS:
        d = root / a["name"]
        d.mkdir(parents=True, exist_ok=True)
        common = dict(rule_group_code=f"GR_{a['name']}", rule_group_en=a["name"],
                      project_code="P_OPP" if "OPP" in a["name"] else "P_CUST",
                      data_source="CRM_ODS", business_owner="zhang_san", owner="zhang_san")
        rules = [dict(rule_code="UR001", rule_type=1, exec_sequence=1, rule_name=a["rule_name"],
                      target_schema="dws", target_table=a["table"], delete_mode=a["delete_mode"],
                      delete_condition=a["delete_condition"], query_sql=a["sql"], **common)]
        variables = []
        if a["uses_cycle"]:
            rules.append(dict(rule_code="UR002", rule_type=12, exec_sequence=0, rule_name="P_CYCLE_ID",
                              target_schema="", target_table="", delete_mode="", delete_condition="",
                              query_sql="", **common))
            variables = [dict(rule_code="UR001", var_name="P_CYCLE_ID", default_value=CYCLE)]
        build_xlsx(str(d / "execution_tasks.xlsx"), rules=rules,
                   target_fields=[dict(rule_code="UR001", target_field=n, source_field="", field_type=ty, remark=c)
                                  for n, ty, c, _nn in a["cols"]],
                   group_variables=variables)
        for old in d.glob("*.sql"):
            old.unlink()
        (d / f"{a['table']}.sql").write_text(_ddl(a), encoding="utf-8")
        for s in a["sources"]:
            (d / s).write_text(SOURCES[s], encoding="utf-8")
    return ASSETS


if __name__ == "__main__":
    build()
    print(f"生成: {', '.join(a['name'] for a in ASSETS)}")

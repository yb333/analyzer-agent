"""本地假库：用 sqlite 模拟数仓，装着"机会点"这组五张表。全部是合成数据（随机数 + 编号），不含真实业务口径。

数据里故意埋了几种情形，给对象级的数据验证用：
  - 机会点信息关联客户表：每条客户号都能在客户维表里找到（关联成立）
  - 方案表的客户号是建方案时的副本：7 个机会点后来转派了客户，它们名下的方案还挂着旧客户号（近路不可靠）
  - 预测表有 3 行挂不到机会点（已删除机会点的预测没清掉）
  - 审批表：25 单审批中、20 单驳回（都没转成机会点）；3 单通过后拆成了 2 个机会点；机会点里 62 个是直接创建的（没有来源审批单号）

用法:
    con = make_db(); run_sql(con, "SELECT COUNT(*) AS n FROM dws.dwb_opp_info_d")
"""

import csv
import io
import json
import random
import re
import sqlite3

import _opp_build as _build

DATE = "2026-12-18"
ETL = "2026-12-18 02:30:00"
N_CUST, N_APPLY, N_OPP, N_PLAN, N_FCST_OPP = 60, 100, 120, 180, 110
PRODUCTS = ["DEP", "LOA", "WM", "INS", "FND"]
STAGES = {"10": "初步接触", "20": "需求确认", "30": "方案报价", "40": "商务谈判"}
STATUS = {"1": "进行中", "2": "已赢", "3": "已输"}
PLAN_STATUS = {"1": "草稿", "2": "已提交", "3": "已确认"}
APPROVAL = {"0": "审批中", "1": "通过", "2": "驳回"}


def _sqlite_type(t):
    head = t.split("(")[0].strip().upper()
    if head in ("DECIMAL", "BIGINT", "INTEGER", "NUMBER", "INT"):
        return "INTEGER" if head in ("BIGINT", "INTEGER", "INT") else "REAL"
    return "TEXT"


def make_db():
    con = sqlite3.connect(":memory:")
    con.execute("ATTACH DATABASE ':memory:' AS dws")
    rnd = random.Random(20261218)
    cols = {a["name"]: a["cols"] for a in _build.ASSETS}

    def create(a):
        con.execute(f"CREATE TABLE dws.{a['table']} ("
                    + ", ".join(f'{n} {_sqlite_type(ty)}' for n, ty, _c, _nn in a["cols"]) + ")")

    def insert(a, rows):
        names = [n for n, _t, _c, _nn in a["cols"]]
        con.executemany(f"INSERT INTO dws.{a['table']} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                        [tuple(r.get(n) for n in names) for r in rows])

    by = {a["name"]: a for a in _build.ASSETS}
    for a in _build.ASSETS:
        create(a)

    custs = [{"cust_id": f"C{i:04d}", "cust_name": f"客户{i:04d}", "cust_type": rnd.choice(["P", "C"]),
              "region_id": f"R{i % 7:02d}", "manager_id": f"M{1 + i % 8:02d}", "etl_time": ETL}
             for i in range(1, N_CUST + 1)]
    insert(by["DIM_CUSTOMER"], custs)
    pick = lambda: custs[rnd.randrange(N_CUST)]["cust_id"]  # noqa: E731

    # 审批：前 55 单通过（其中 3 单拆成两个机会点），接着 25 单审批中，最后 20 单驳回
    applies = []
    for i in range(1, N_APPLY + 1):
        st = "1" if i <= 55 else "0" if i <= 80 else "2"
        applies.append({"apply_no": f"A2026{i:04d}", "cust_id": pick(), "prod_code": rnd.choice(PRODUCTS),
                        "apply_amt": float(rnd.randint(1, 200) * 10000), "apply_date": f"2026-{9 + i % 4:02d}-{1 + i % 28:02d}",
                        "approve_status": st, "approve_status_name": APPROVAL[st],
                        "approve_date": (f"2026-{10 + i % 3:02d}-{1 + i % 27:02d}" if st != "0" else None),
                        "opp_id": None, "approve_user": f"U{i % 5 + 1:02d}", "data_date": DATE, "etl_time": ETL})

    # 机会点：58 个来自审批单（52 单各 1 个 + 3 单各 2 个），62 个直接创建；每 17 个里有 1 个后来转派了客户
    opps = []
    n = 0
    for i, ap in enumerate(applies[:55], 1):
        for _ in range(2 if i > 52 else 1):
            n += 1
            opps.append({"opp_id": f"OPP{n:04d}", "apply_no": ap["apply_no"], "cust_id": ap["cust_id"], "src": i})
    while n < N_OPP:
        n += 1
        opps.append({"opp_id": f"OPP{n:04d}", "apply_no": "", "cust_id": pick(), "src": 0})
    first_of = {}
    for k, o in enumerate(opps, 1):
        o["orig_cust"] = o["cust_id"]
        if k % 17 == 0:
            o["cust_id"] = pick()                                  # 转派给另一个客户
        first_of.setdefault(o["src"], o["opp_id"])
    for ap in applies:
        ap["opp_id"] = first_of.get(applies.index(ap) + 1) if ap["approve_status"] == "1" else None
    cust_name = {c["cust_id"]: c["cust_name"] for c in custs}
    info_rows = []
    for k, o in enumerate(opps, 1):
        sc = rnd.choice(list(STAGES))
        st = rnd.choice(list(STATUS))
        info_rows.append({"opp_id": o["opp_id"], "opp_name": f"机会点-{o['orig_cust']}-{k:03d}", "cust_id": o["cust_id"],
                          "cust_name": cust_name[o["cust_id"]], "prod_code": rnd.choice(PRODUCTS),
                          "opp_amt": float(rnd.randint(5, 300) * 10000), "stage_code": sc, "stage_name": STAGES[sc],
                          "status_name": STATUS[st], "manager_id": f"M{1 + k % 8:02d}", "apply_no": o["apply_no"] or None,
                          "expect_date": f"2027-{1 + k % 6:02d}-{1 + k % 28:02d}", "data_date": DATE, "etl_time": ETL})
    insert(by["DWB_OPP_INFO_D"], info_rows)

    # 方案：客户号是建方案时的副本（取机会点原来的客户）
    plans = []
    for i in range(1, N_PLAN + 1):
        o = opps[rnd.randrange(N_OPP)]
        ps = rnd.choice(list(PLAN_STATUS))
        plans.append({"plan_id": f"PL{i:04d}", "opp_id": o["opp_id"], "opp_name": f"机会点-{o['orig_cust']}-{o['opp_id'][-3:]}",
                      "cust_id": o["orig_cust"], "plan_name": f"方案-{i:03d}",
                      "plan_amt": float(rnd.randint(1, 80) * 10000), "plan_status_name": PLAN_STATUS[ps],
                      "plan_ver": 1 + i % 3, "eff_date": f"2027-{1 + i % 3:02d}-01", "data_date": DATE, "etl_time": ETL})
    insert(by["DWB_OPP_PLAN_D"], plans)

    # 预测：110 个机会点 × 6 个月，另有 3 行挂不到机会点
    fc = []
    for o in opps[:N_FCST_OPP]:
        for m in range(1, 7):
            fc.append({"opp_id": o["opp_id"], "fcst_month": f"2027{m:02d}", "fcst_amt": float(rnd.randint(1, 50) * 1000),
                       "fcst_qty": float(rnd.randint(1, 20)), "fcst_version": 1 + m % 2,
                       "fcst_date": f"2026-12-{1 + m:02d}", "data_date": DATE, "etl_time": ETL})
    for j in range(3):
        fc.append({"opp_id": f"OPP99{j:02d}", "fcst_month": "202701", "fcst_amt": 1000.0, "fcst_qty": 1.0,
                   "fcst_version": 1, "fcst_date": "2026-12-01", "data_date": DATE, "etl_time": ETL})
    insert(by["DWB_OPP_FCST_M"], fc)

    arows = [{**{k: v for k, v in ap.items() if k != "src"}} for ap in applies]
    insert(by["DWB_OPP_APPROVAL_D"], arows)
    return con


def run_sql(con, sql):
    cur = con.execute(sql)
    return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}


def to_json(table):
    """结果表 → dbkit 那种 JSON：{ok, data: [{列: 值}, …], columns: [列名], count}。"""
    cols = list(table["columns"])
    return json.dumps({"ok": True, "data": [{c: v for c, v in zip(cols, r)} for r in table["rows"]], "columns": cols,
                       "count": len(table["rows"])}, ensure_ascii=False)


def to_csv(table):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(table["columns"])
    for r in table["rows"]:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue()

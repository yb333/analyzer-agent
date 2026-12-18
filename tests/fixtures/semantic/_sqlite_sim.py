"""本地假库：用 sqlite 模拟数仓，让剖析脚本在无库环境里真实执行一遍。

真实数据不出内网（数据安全），所以数据验证这一环在本地靠合成数据验证：
    make_db()       建 dws.dwb_cust_asset_d 与两张被引用表，灌入合成行
    run_script()    逐条执行脚本，产出与「模型转录」同形的结果 dict
合成数据全部由随机数与编号生成，不含任何真实业务口径。

用法（测试内）:
    con = make_db()
    results = run_script(con, build_profile_script(pack, dialect="sqlite"))
"""

import random
import sqlite3

import _build


def _sqlite_type(ddl_type: str) -> str:
    head = ddl_type.split("(")[0].strip().upper()
    if head in ("DECIMAL", "BIGINT", "INTEGER", "NUMBER", "INT"):
        return "INTEGER" if head in ("BIGINT", "INTEGER", "INT") else "REAL"
    return "TEXT"


def _row(cust: int, day: str, rnd: random.Random) -> dict:
    r = {}
    for c in _build.final_columns():
        n, t = c["name"], c["type"]
        if n == "cust_id":
            v = f"C{cust:05d}"
        elif n == "data_date":
            v = day
        elif n == "region_id":
            v = f"R{cust % 7:02d}"
        elif n == "cust_name":
            v = f"客户{cust:04d}"
        elif n == "cust_type":
            v = rnd.choice(["P", "C"])
        elif n == "cust_type_name":
            v = {"P": "个人", "C": "企业"}[r["cust_type"]]
        elif n == "cert_no":
            v = f"ID{cust:08d}"
        elif n == "branch_id":
            v = f"B{cust % 13:03d}"
        elif n == "region_name":
            v = f"区域{cust % 7:02d}"
        elif n == "region_lvl":
            v = "1"
        elif n in ("join_date", "first_txn_date", "last_txn_date"):
            v = f"20{15 + cust % 10}-{1 + cust % 12:02d}-{1 + cust % 28:02d}"
        elif n.startswith("is_hold"):
            v = rnd.choice(["0", "1"])
        elif n == "is_risk_cust":
            v = rnd.choice(["Y", "N"])       # 与逻辑一致：MAX(CASE WHEN risk_flag='1' THEN 'Y' ELSE 'N')
        elif n == "del_flag":
            v = "0"                          # 与逻辑一致：常量 '0'
        elif n == "cust_lvl":
            v = rnd.choice("ABCD")
        elif n == "bal_rank_in_region":
            v = 1 + cust % 40
        elif n == "contact_phone":
            v = None if cust % 11 == 0 else f"13{cust:09d}"   # 约一成客户没有联系电话（空值）
        elif n == "acct_cnt":
            v = 1 + cust % 9
        elif n == "etl_cycle":
            v = "20261218"
        elif n == "etl_time":
            v = "2026-12-18 02:30:00"
        elif n == "data_src":
            v = "DWS_EDW"
        elif _sqlite_type(t) == "INTEGER":
            v = 1 + cust % 30
        elif _sqlite_type(t) == "REAL":
            v = float(1000 * (1 + cust % 500) + rnd.randint(0, 99))
        else:
            v = "x"
        r[n] = v
    return r


def make_db(dup: bool = False) -> sqlite3.Connection:
    """建库灌数。dup=True 时追加两行重复的 (cust_id, data_date)，用来验证「数据否证」。"""
    con = sqlite3.connect(":memory:")
    con.execute("ATTACH DATABASE ':memory:' AS dws")
    con.execute("ATTACH DATABASE ':memory:' AS ods")
    cols = _build.final_columns()
    con.execute("CREATE TABLE dws.dwb_cust_asset_d ("
                + ", ".join(f'{c["name"]} {_sqlite_type(c["type"])}' for c in cols) + ")")
    con.execute("CREATE TABLE ods.ods_cust_info_di (cust_id TEXT, cust_name TEXT)")
    con.execute("CREATE TABLE ods.dim_region (region_id TEXT, region_name TEXT, region_lvl TEXT)")
    for i in range(1, 101):
        con.execute("INSERT INTO ods.ods_cust_info_di VALUES (?, ?)", (f"C{i:05d}", f"客户{i:04d}"))
    for i in range(7):
        con.execute("INSERT INTO ods.dim_region VALUES (?, ?, ?)", (f"R{i:02d}", f"区域{i:02d}", "1"))
    rnd = random.Random(20261218)
    rows = [_row(c, d, rnd) for d in ("2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18")
            for c in range(1, 101)]
    if dup:
        rows += [_row(5, "2026-12-18", rnd), _row(5, "2026-12-18", rnd)]
    names = [c["name"] for c in cols]
    con.executemany(
        f"INSERT INTO dws.dwb_cust_asset_d ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
        [tuple(r[n] for n in names) for r in rows])
    return con


def run_sql_text(con: sqlite3.Connection, sql_text: str, template: dict) -> dict:
    """执行落盘的脚本文本（按 `-- [编号]` 注释切句），把结果填进结果模板的副本。

    走的是 CLI 真正写出来的 .sql 文件（默认 dws 方言），比 run_script 多验一层：
    落盘的 SQL 本身可执行。
    """
    import copy
    import re

    results = copy.deepcopy(template)
    results["executed_at"] = "2026-12-18 10:00:00"
    cur_id, buf = None, []

    def flush():
        if cur_id and "".join(buf).strip():
            sql = "".join(buf).strip().rstrip(";")
            entry = results["statements"][cur_id]
            try:
                cur = con.execute(sql)
                entry.update({"status": "ok", "error": "",
                              "columns": [d[0] for d in cur.description],
                              "rows": [list(r) for r in cur.fetchall()]})
            except Exception as e:
                entry.update({"status": "error", "error": str(e), "columns": [], "rows": []})

    for line in sql_text.splitlines():
        m = re.match(r"-- \[(\w+)\]", line)
        if m:
            flush()
            cur_id, buf = m.group(1), []
        elif cur_id is not None and not line.startswith("--"):
            buf.append(line + "\n")
    flush()
    return results


def run_script(con: sqlite3.Connection, script: dict) -> dict:
    """逐条执行脚本 → 结果 dict（status ok/error，columns + 原始 rows），形同模型转录。"""
    import semantic_verify as sv
    results = sv.render_results_template(script)
    results["executed_at"] = "2026-12-18 10:00:00"
    for s in script["statements"]:
        entry = results["statements"][s["id"]]
        try:
            cur = con.execute(s["sql"])
            entry.update({"status": "ok", "error": "",
                          "columns": [d[0] for d in cur.description],
                          "rows": [list(r) for r in cur.fetchall()]})
        except Exception as e:  # 记错不中断：与真实执行时逐条转录的行为一致
            entry.update({"status": "error", "error": str(e), "columns": [], "rows": []})
    return results

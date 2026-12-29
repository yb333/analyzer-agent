"""本地假库：用 sqlite 模拟数仓，让数据检查在无库环境里真实走一遍。

真实数据不出内网（数据安全），所以数据环节在本地靠合成数据验证：
    make_db()          建 dws.dwb_cust_asset_d 与两张被引用表，灌入合成行
    run_sql()          执行一条 SQL → {columns, rows}
    run_sql_text()     执行落盘的脚本文本（按 `-- [编号]` 注释切句）→ {编号: 表}
    to_csv()           结果表 → 文本（表头一行 + 数据行），即「模型执行后记下来的结果」
    MODEL_CHECKS       模拟模型自己决定要做的数据检查（模型写的 SQL 与主张）
合成数据全部由随机数与编号生成，不含任何真实业务口径。

用法（测试内）:
    con = make_db()
    table = run_sql(con, "SELECT COUNT(*) AS row_cnt FROM dws.dwb_cust_asset_d")
"""

import csv
import io
import json
import random
import re
import sqlite3

import _build

TABLE = "dws.dwb_cust_asset_d"


def _sqlite_type(ddl_type: str) -> str:
    head = ddl_type.split("(")[0].strip().upper()
    if head in ("DECIMAL", "BIGINT", "INTEGER", "NUMBER", "INT"):
        return "INTEGER" if head in ("BIGINT", "INTEGER", "INT") else "REAL"
    return "TEXT"


PRODUCTS = ("dep", "wea", "fnd", "loa", "ins", "bon")


def _row(cust: int, day: str, rnd: random.Random) -> dict:
    r = {}
    # 当期各产品余额先生成，总余额取其和——与 tot_bal 的表达式（当期余额求和）一致
    bal_cur = {p: float(1000 * (1 + cust % 500) + rnd.randint(0, 99)) for p in PRODUCTS}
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
            v = None if r.get("cust_type") == "C" else f"ID{cust:08d}"   # 企业客户没有个人证件号（条件非空）
        elif n == "branch_id":
            v = f"B{cust % 13:03d}"
        elif n == "region_name":
            v = f"区域{cust % 7:02d}" + ("（旧）" if cust % 7 == 3 and cust % 2 == 0 else "")   # R03 对应两个名称（码表不是一对一）
        elif n == "region_lvl":
            v = "1"
        elif n == "join_date":
            v = f"20{15 + cust % 10}-{1 + cust % 12:02d}-{1 + cust % 28:02d}"
        elif n in ("first_txn_date", "last_txn_date"):
            v = None if cust % 11 == 0 else f"20{15 + cust % 10}-{1 + cust % 12:02d}-{1 + cust % 28:02d}"   # 没交易过的客户：和联系电话同进同出
        elif n.startswith("is_hold"):
            v = rnd.choice(["0", "1"])
        elif n == "is_risk_cust":
            v = rnd.choice(["Y", "N"])       # 与逻辑一致：MAX(CASE WHEN risk_flag='1' THEN 'Y' ELSE 'N')
        elif n == "del_flag":
            v = "0"                          # 与逻辑一致：常量 '0'
        elif n == "cust_lvl":
            v = rnd.choice("ABCD")         # 故意与分档表达式不符（按 tot_bal 重算应全为 C）：留给模型靠数据验证发现
        elif n == "bal_rank_in_region":
            v = 1 + cust % 40
        elif n == "contact_phone":
            v = None if cust % 11 == 0 else f"13{cust:09d}"   # 约一成客户没有联系电话（空值）
        elif n == "overdue_loa_bal":
            noise = rnd.randint(0, 99)                                                    # 少量负数：冲销
            v = -(1000.0 * (1 + cust % 500)) if cust % 37 == 0 else float(1000 * (1 + cust % 500) + noise)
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
        elif n.endswith("_bal_cur"):
            v = bal_cur[n[:-len("_bal_cur")]]
        elif n == "tot_bal":
            v = round(sum(bal_cur.values()), 2)
        elif _sqlite_type(t) == "REAL":
            v = float(1000 * (1 + cust % 500) + rnd.randint(0, 99))
        else:
            v = "x"
        r[n] = v
    return r


def make_db(dup: bool = False) -> sqlite3.Connection:
    """建库灌数。dup=True 时追加两行重复的 (cust_id, data_date)，用来验证「被数据否证」。"""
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


def run_sql(con: sqlite3.Connection, sql: str) -> dict:
    cur = con.execute(sql)
    return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}


def run_sql_text(con: sqlite3.Connection, sql_text: str) -> dict:
    """执行落盘的脚本文本（按 `-- [编号]` 注释切句）→ {编号: {columns, rows}}。"""
    out, cur_id, buf = {}, None, []

    def flush():
        if cur_id and "".join(buf).strip():
            out[cur_id] = run_sql(con, "".join(buf).strip().rstrip(";"))

    for line in sql_text.splitlines():
        m = re.match(r"-- \[(\w+)\]", line)
        if m:
            flush()
            cur_id, buf = m.group(1), []
        elif cur_id is not None and not line.startswith("--"):
            buf.append(line + "\n")
    flush()
    return out


def to_json(table: dict) -> str:
    """结果表 → dbkit 那种 JSON：{ok, data: [{列: 值}, …], columns: [列名], count}——内网的模型就是这样原样存盘的。"""
    cols = list(table["columns"])
    return json.dumps({"ok": True, "data": [{c: v for c, v in zip(cols, r)} for r in table["rows"]], "columns": cols,
                       "count": len(table["rows"])}, ensure_ascii=False)


def to_csv(table: dict) -> str:
    """结果表 → 文本：表头一行 + 数据行（逗号分隔，值含逗号时加引号）。"""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(table["columns"])
    for r in table["rows"]:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue()


# 模拟模型自己决定要做的数据检查：看完证据后它起了这些疑问，于是自己写了这些 SQL。
# 工具不生成这些 SQL，只按模型写的那句主张（claim）对着结果算真假。顺序 = 模型的调查顺序。
MODEL_CHECKS = [
    {"kind": "唯一性", "fields": ["cust_id", "data_date"], "claim": "key_cnt = row_cnt",
     "purpose": "每个客户每个日期一行吗（粒度）",
     "sql": "SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM dws.dwb_cust_asset_d)) AS key_cnt, "
            "(SELECT COUNT(*) FROM dws.dwb_cust_asset_d) AS row_cnt"},
    {"kind": "唯一性", "fields": ["cert_no", "data_date"], "claim": "key_cnt = row_cnt",
     "purpose": "同一日期下证件号唯一吗（质量规则 DQ_0002 的声明）",
     "sql": "SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cert_no, data_date FROM dws.dwb_cust_asset_d)) AS key_cnt, "
            "(SELECT COUNT(*) FROM dws.dwb_cust_asset_d) AS row_cnt"},
    {"kind": "取值", "fields": ["cust_lvl"], "claim": "v in ('A', 'B', 'C', 'D')",
     "purpose": "客户等级是按阈值分的，看实际取值有哪些",
     "sql": "SELECT cust_lvl AS v, COUNT(*) AS n FROM dws.dwb_cust_asset_d GROUP BY cust_lvl ORDER BY n DESC"},
    {"kind": "重算", "fields": ["cust_lvl"], "claim": "diff_cnt = 0",
     "purpose": "客户等级是不是按表达式里的分档规则算出来的（按 tot_bal 重算一遍）",
     "sql": "SELECT SUM(CASE WHEN CASE WHEN tot_bal >= 5000000 THEN 'A' WHEN tot_bal >= 1000000 THEN 'B' "
            "WHEN tot_bal > 0 THEN 'C' ELSE 'D' END <> cust_lvl THEN 1 ELSE 0 END) AS diff_cnt "
            "FROM dws.dwb_cust_asset_d"},
    {"kind": "非空", "fields": ["cust_name"], "claim": "null_cnt = 0",
     "purpose": "客户名称真的非空吗（质量规则 DQ_0003 的声明）",
     "sql": "SELECT SUM(CASE WHEN cust_name IS NULL THEN 1 ELSE 0 END) AS null_cnt FROM dws.dwb_cust_asset_d"},
    {"kind": "非空", "fields": ["contact_phone"], "claim": "null_cnt = 0",
     "purpose": "联系电话是不是每行都有（决定它算不算必有属性）",
     "sql": "SELECT SUM(CASE WHEN contact_phone IS NULL THEN 1 ELSE 0 END) AS null_cnt "
            "FROM dws.dwb_cust_asset_d"},
    {"kind": "引用完整性", "fields": ["region_id"], "claim": "orphan_cnt = 0",
     "purpose": "每个区域编码都能在区域维表里找到吗",
     "sql": "SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_cust_asset_d t "
            "LEFT JOIN ods.dim_region r ON t.region_id = r.region_id WHERE r.region_id IS NULL"},
    {"kind": "取值", "fields": ["cust_type_name"], "claim": "v in ('个人', '企业')",
     "purpose": "客户类型名称的实际取值（核对逻辑里的 个人/企业/未知）",
     "sql": "SELECT cust_type_name AS v, COUNT(*) AS n FROM dws.dwb_cust_asset_d "
            "GROUP BY cust_type_name ORDER BY n DESC"},
    {"kind": "重算", "fields": ["tot_bal"], "claim": "diff_cnt = 0",
     "purpose": "总余额是不是当期各产品余额之和（度量的定义按存量重算一遍）",
     "sql": "SELECT SUM(CASE WHEN ABS(tot_bal - (dep_bal_cur + wea_bal_cur + fnd_bal_cur "
            "+ loa_bal_cur + ins_bal_cur + bon_bal_cur)) > 0.005 THEN 1 ELSE 0 END) AS diff_cnt "
            "FROM dws.dwb_cust_asset_d"},
    {"kind": "重算", "fields": ["cust_type_name"], "claim": "diff_cnt = 0",
     "purpose": "按表达式重算客户类型名称，与存量一致吗",
     "sql": "SELECT SUM(CASE WHEN CASE WHEN cust_type = 'P' THEN '个人' "
            "WHEN cust_type = 'C' THEN '企业' ELSE '未知' END <> cust_type_name THEN 1 ELSE 0 END) AS diff_cnt "
            "FROM dws.dwb_cust_asset_d"},
    {"kind": "分布", "fields": [], "claim": "",
     "purpose": "各区域等级分布（看客户等级与区域是否有关，给「变化轴」的描述作材料）",
     "sql": "SELECT region_lvl AS lvl, cust_lvl AS lvl2, COUNT(*) AS n FROM dws.dwb_cust_asset_d "
            "GROUP BY region_lvl, cust_lvl ORDER BY n DESC"},
]

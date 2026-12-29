#!/usr/bin/env python3
"""dbkit 的本地替身：内网用 dbkit 执行 SQL，本机没有库，用 sqlite 假库顶上。

给弱模型试跑技能用——模型照 SKILL.md 的说法"用 dbkit 执行 SQL"，在这里就是调用本脚本：

    python _dbkit.py --sql "SELECT COUNT(*) AS row_cnt FROM dws.dwb_cust_asset_d"
    python _dbkit.py --sql-file profile.sql            # 多条语句（-- [S001] 注释分句），每张表之间空一行
    python _dbkit.py --sql "…" --out result.txt        # 结果写到文件而不是打印

输出：dbkit 那种 JSON（{ok, data, columns, count}；--format csv 出表头一行 + 数据行的 CSV）。数据是合成的（_sqlite_sim.make_db），不含任何真实业务内容。
本地假库只有一个数据日期：SQL 里的占位符 <数据日期> 会自动换成它（真库里要自己填实际日期）。
"""

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _opp_sim import DATE, make_db, run_sql, to_json  # noqa: E402


def _run_script(con, text):
    out, buf = [], []
    for line in text.splitlines():
        if line.strip().startswith("--"):            # 注释行（含 -- [S001] 分句标记）
            if buf and line.strip().startswith("-- ["):
                out.append("".join(buf).strip().rstrip(";"))
                buf = []
            continue
        buf.append(line + "\n")
    if "".join(buf).strip():
        out.append("".join(buf).strip().rstrip(";"))
    return [sql for sql in out if sql]


def main():
    ap = argparse.ArgumentParser(description="在本地假库上执行 SQL（dbkit 替身）")
    ap.add_argument("--sql", default="", help="一条 SQL")
    ap.add_argument("--sql-file", default="", help="SQL 文件（多条语句用 -- [编号] 注释分句）")
    ap.add_argument("--out", default="", help="结果写到这个文件（默认打印到屏幕）")
    ap.add_argument("--format", default="json", choices=("json", "csv"), help="输出格式：json（默认，dbkit 的样子）| csv")
    a = ap.parse_args()
    sqls = _run_script(None, Path(a.sql_file).read_text(encoding="utf-8")) if a.sql_file else [a.sql.strip().rstrip(";")]
    con = make_db()
    results = []
    for sql in sqls:
        if not sql:
            continue
        try:
            table = run_sql(con, sql.replace("<数据日期>", DATE))
        except Exception as e:                      # 如实报错，不吞：和真 dbkit 一样，报 ok=false
            results.append({"ok": False, "error": f"{e}"})
            continue
        cols = list(table["columns"])
        results.append({"ok": True, "data": [{c: v for c, v in zip(cols, r)} for r in table["rows"]],
                        "columns": cols, "count": len(table["rows"])})
    if a.format == "json":
        text = json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=1) + "\n"
    else:
        blocks = []
        for r in results:
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            if not r.get("ok"):
                w.writerow(["error"])
                w.writerow([r.get("error")])
            else:
                w.writerow(r["columns"])
                for row in r["data"]:
                    w.writerow(["" if v is None else v for v in row.values()])
            blocks.append(buf.getvalue().rstrip("\n"))
        text = "\n\n".join(blocks) + "\n"
    bad = [r for r in results if not r.get("ok")]
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"已写入 {a.out}（{len(results)} 条语句{'，其中 ' + str(len(bad)) + ' 条报错' if bad else ''}）")
    else:
        print(text, end="")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

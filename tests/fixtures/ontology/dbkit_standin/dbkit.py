"""dbkit 库的本地替身：内网把 dbkit 当库用（from dbkit import connect → client.query(sql)），本机没有这个库，用 sqlite 假库顶上。

接口照内网的用法（见 dws-asset-ontology 的 --stage profile --run）：
    from dbkit import connect
    c = connect("prod", conn=None, timeout=300, max_retries=3)
    r = c.query(sql)
    r.ok / r.rows（[{列: 值}, …]）/ r.columns / r.conn / r.elapsed_ms / r.error（.render() → 一句话）

只给测试用：不在任何 sys.path 上，要用就把这个目录放进 PYTHONPATH——技能的 --run 在子进程里 import 它，和内网一模一样地走一遍
（进程池、每进程一个 client、结果落盘的格式）。数据是合成的（_sqlite_sim.make_db），不含任何真实业务内容。
环境变量（模拟内网会碰到的几种情况）：
    DBKIT_STANDIN_LOG=<文件>        每次尝试追加一行：env|conn|ok|flaky|error|SQL 前 60 字——测试据此看"传输层失败重试了、SQL 错没重试"
    DBKIT_STANDIN_FLAKY=<n>         每个进程里前 n 次查询抛传输层异常（像网络抖动），之后正常
    DBKIT_STANDIN_CRASH_WORKERS=1   子进程里的 client 一连就被杀（模拟沙箱不让开子进程 / 内存爆了）——技能应退回本进程串行跑
"""

import multiprocessing
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _sqlite_sim import make_db, run_sql  # noqa: E402

_DB = {}


class Error:
    def __init__(self, msg):
        self.msg = str(msg)

    def render(self):
        return self.msg


class Result:
    def __init__(self, rows=None, columns=None, conn="", ms=0.0, error=None):
        self.ok = error is None
        self.rows = rows or []
        self.columns = columns or []
        self.conn = conn
        self.elapsed_ms = ms
        self.error = Error(error) if error is not None and not isinstance(error, Error) else error


class Client:
    def __init__(self, env, conn, timeout, max_retries):
        self.env, self.conn, self.timeout, self.max_retries = env, conn, timeout, max_retries
        self.tries = 0

    def query(self, sql):
        self.tries += 1
        flaky = self.tries <= int(os.environ.get("DBKIT_STANDIN_FLAKY") or 0)
        _log(self.env, self.conn, "flaky" if flaky else "", sql)
        if flaky:
            raise ConnectionError("传输层失败（替身故意抖一下）")
        if "c" not in _DB:                                   # 每个进程第一次查询时建库
            _DB["c"] = make_db()
        t0 = time.time()
        try:
            table = run_sql(_DB["c"], sql)
        except Exception as e:                               # SQL 错误：和真 dbkit 一样 ok=false，不抛
            _log(self.env, self.conn, "error", sql, str(e).splitlines()[0])
            return Result(error=f"SQL 失败：{e}")
        rows = [{c: v for c, v in zip(table["columns"], r)} for r in table["rows"]]
        _log(self.env, self.conn, "ok", sql)
        return Result(rows=rows, columns=list(table["columns"]), conn=f"{self.env}/{self.conn or 'default'}",
                      ms=round((time.time() - t0) * 1000, 1))


def connect(env, conn=None, timeout=300, max_retries=3):
    if os.environ.get("DBKIT_STANDIN_CRASH_WORKERS") and multiprocessing.current_process().name != "MainProcess":
        os._exit(1)                                           # 子进程里直接死掉：进程池整体坏掉
    return Client(env, conn, timeout, max_retries)


def _log(env, conn, what, sql, extra=""):
    p = os.environ.get("DBKIT_STANDIN_LOG")
    if not p:
        return
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"{os.getpid()}|{env}|{conn or ''}|{what}|{extra}|{' '.join(sql.split())[:60]}\n")

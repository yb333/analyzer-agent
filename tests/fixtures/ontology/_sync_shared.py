#!/usr/bin/env python3
"""把资产级 ontology_checks.py 里【与资产级同源】的那一段，原样同步到对象级 object_checks.py。

两个技能独立安装、互不 import，但结果解析和主张求值的写法只能有一套：改了资产级的那几个定义，就跑一次

    python3 tests/fixtures/ontology/_sync_shared.py          # 同步（两边一样时不写文件）
    python3 tests/fixtures/ontology/_sync_shared.py --check  # 只检查，不一致退出码 1

对象级文件里以 `【与资产级同源】以下区间` / `【与资产级同源】到此为止` 两行注释为界，中间整段按 SHARED 的顺序重写。
tests/test_object_checks.py 用同一份 SHARED 守着两份逐字一致。
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
ASSET = ROOT / "dws-asset-ontology" / "references" / "ontology_checks.py"
OBJECT = ROOT / "dws-object-ontology" / "references" / "object_checks.py"

# 对象级文件里这一段的定义顺序（与资产级文件里的先后一致）
SHARED = ["CheckError", "_FORBIDDEN", "ensure_readonly",
          "_is_rule", "_detect_delimiter", "_records", "_json_tables", "parse_result_text", "_NOISE_RE", "_RULE_RE", "parse_result_file",
          "_ALLOWED", "_AGG_FNS", "_ROW_FNS", "_BINOPS", "_CMPOPS", "_CLAIM_WORDS", "_Missing", "_num", "_cell",
          "_is_word", "_normalize_claim", "_fn_name", "compile_claim", "claim_names", "_Undecidable", "_UnknownName",
          "_agg", "_eval", "evaluate_claim",
          # 把一笔检查说清楚：结论、原因、数据实际是什么、是恒等式还是阈值——两个技能的 log --try 与报告共用
          "_fmt_val", "_n2", "_unparse", "_counterexamples", "explain_claim", "claim_type", "CLAIM_TYPE_LABELS", "summarize_table",
          "_now", "read_log", "append_log",
          # 语句结果按编号记（画像 / 指向检查共用一个办法）：只认第一张表、不拿报错或被截断的结果当证据、编号 + SQL 是一条语句的身份
          "_first_table", "_SID_RE", "statement_fingerprint", "make_statement_result", "match_result_files"]

# 赋值语句前面的说明注释（ast 的行区间不含它），按名字补回去
LEADING_COMMENTS = {
    "_NOISE_RE": "# 不属于结果的行：库客户端的脚注与状态行（dbkit 的 `_1 rows in 456 ms_`、psql 的 `(3 rows)`、`Time: …`）。剥掉 Markdown 的斜体记号后再认",
}
BEGIN = "# 【与资产级同源】以下区间原样拷贝自 ontology_checks.py，不要在这里单方面修改"
END = "# 【与资产级同源】到此为止"


def top_level_defs(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    out = {}
    for node in ast.parse(text).body:
        names = []
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        for n in names:
            out[n] = "\n".join(lines[node.lineno - 1:node.end_lineno])
    return out


def shared_block(asset_defs: dict = None) -> str:
    """资产级那几个定义，按 SHARED 的顺序拼成对象级文件里那一段的正文（不含首尾的界线注释）。"""
    asset_defs = asset_defs if asset_defs is not None else top_level_defs(ASSET)
    parts = []
    for n in SHARED:
        if n not in asset_defs:
            sys.exit(f"资产级 ontology_checks.py 里找不到定义 {n}")
        parts.append((LEADING_COMMENTS.get(n, "") + "\n" if n in LEADING_COMMENTS else "") + asset_defs[n])
    return "\n\n\n".join(parts) + "\n"


def object_block(object_text: str) -> str:
    """对象级文件里两行界线注释之间的正文。"""
    lines = object_text.split("\n")
    b = lines.index(BEGIN)
    e = lines.index(END)
    return "\n".join(lines[b + 1:e]).strip("\n") + "\n"


def main() -> int:
    check = "--check" in sys.argv[1:]
    want = shared_block()
    text = OBJECT.read_text(encoding="utf-8")
    have = object_block(text)
    if have == want:
        print("两份同源区间一致")
        return 0
    if check:
        print("同源区间不一致：先改资产级，再跑 _sync_shared.py", file=sys.stderr)
        return 1
    lines = text.split("\n")
    b, e = lines.index(BEGIN), lines.index(END)
    new = lines[:b + 1] + [""] + want.split("\n") + [""] + lines[e:]
    OBJECT.write_text("\n".join(new), encoding="utf-8")
    print(f"已同步 {len(SHARED)} 个定义到 {OBJECT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""evidence —— 证据包导出（逆向技能交给本体技能的入口，契约 schema 0.2）。

定位：一个制品目录 → 一份自描述的 JSON 证据包（pack.json），给 `dws-asset-ontology`
技能出「资产说明书（语义视角）」用。本入口只出事实，不做任何语义判断——怎么归族、
每列是什么角色、一行是什么，都由本体技能里的模型判断。

调用合同（退出码语义，与 facts 同一范式，agent 据此分流）:
    exit 0   成功：stdout 首行 `pack: {pack.json 绝对路径}`（按行前缀解析）
    exit 1   制品问题：stderr 给可行动的错误；产物不落盘
    exit 2   调用参数错误

用法:
    python run.py evidence --dir {制品目录} --output ./output/

产物: {output}/{规则组英文名}/_internal/evidence/pack.json
      同目录下若已有过程视角的 AI 增强（{规则组英文名}/_internal/knowledge_ai.md，由 /analyze
      的精修步骤产生），原文嵌进包里当「假设」——有则带上，没有不影响导出。

下一步（不归本入口管）:
    python {dws-asset-ontology 技能目录}/run.py --pack {pack.json} --stage prepare

Author: 院博
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from pipeline_core import AssemblyError, run_from_dir  # noqa: E402
import evidence_pack as ep  # noqa: E402

EVIDENCE_DIRNAME = "evidence"          # 资产输出目录下 _internal/ 里的子目录名
PRIOR_FILENAME = "knowledge_ai.md"     # 过程视角 AI 增强的产物名（/analyze 精修步骤写）


def _record_usage(payload: dict) -> None:
    """运营埋点（全程吞异常——绝不影响交付）。"""
    try:
        from usage import record as _rec
        _rec(payload)
    except Exception:
        pass


def asset_dir_name(raw: dict) -> str:
    """资产输出子目录名：规则组英文名 → 规则组编码 → output（与 analyze 的目录约定一致）。"""
    name = ((raw.get("rule_group_en") or "").strip()
            or (raw.get("rule_group_code") or "").strip() or "output")
    return re.sub(r'[<>:"/\\|?*\s]', "_", str(name))


def evidence_paths(out_dir: Path) -> tuple:
    """资产输出目录 → (证据目录, pack.json 路径)。"""
    ev_dir = out_dir / "_internal" / EVIDENCE_DIRNAME
    return ev_dir, ev_dir / "pack.json"


def run_evidence(dir_path: str, output: str) -> Path:
    """制品目录 → 证据包落盘 → pack.json 路径（一次调用一次交卷）。"""
    t0 = time.time()
    try:
        core = run_from_dir(dir_path, include_dq=True, channel="evidence",
                            entry_title="=== 证据包（evidence 入口）===")
    except AssemblyError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    out_dir = Path(output) / asset_dir_name(core.get("raw") or {})
    ev_dir, pack_path = evidence_paths(out_dir)
    # 过程视角已经形成的理解：有就带上，标明是假设（本体技能按假设对待，该验证还是要验证）
    prior_path = out_dir / "_internal" / PRIOR_FILENAME
    prior_text = ""
    if prior_path.exists():
        prior_text = prior_path.read_text(encoding="utf-8", errors="replace")
    pack = ep.build_pack(core, prior_understanding=prior_text,
                         prior_source=prior_path.name if prior_text else "")
    ep.save_pack(pack, pack_path)
    print(f"pack: {pack_path.resolve()}")
    print(f"fields: {len(pack['fields'])}｜schema: {pack['schema_version']}｜"
          f"聚合范围: {len(pack['scopes'])}｜用时 {time.time() - t0:.1f}s")
    pu = pack["prior_understanding"]
    if pu["present"]:
        prior_line = "有（" + pu["source_file"] + "，按假设对待）"
    else:
        prior_line = "无（未跑 /analyze 的 AI 增强精修）"
    print(f"prior_understanding: {prior_line}")
    _record_usage({"command": "evidence", "input_type": "artifact_dir",
                   "asset": (core.get("raw") or {}).get("rule_group_en") or "",
                   "elapsed_sec": round(time.time() - t0, 2), "status": "ok",
                   "field_count": len(pack["fields"]),
                   "prior_understanding": bool(prior_text)})
    return pack_path


def main():
    parser = argparse.ArgumentParser(
        description="evidence —— 证据包导出入口（制品目录直入，一次调用一次交卷；"
                    "产物交给 dws-asset-ontology 技能出资产说明书（语义视角）")
    parser.add_argument("--dir", required=True,
                        help="制品目录（该资产全部原始制品；类型自动识别；术加制品包必需，其余可选）")
    parser.add_argument("--output", default="./output/",
                        help="输出基础目录（其下按规则组英文名建子目录，与 analyze 同一约定）")
    args = parser.parse_args()
    t0 = time.time()
    try:
        run_evidence(args.dir, args.output)
    except SystemExit as e:
        # 失败统一粗记（成功已由 run_evidence 内部记过，这里只拦非零退出）
        if e.code not in (0, None):
            _record_usage({"command": "evidence", "input_type": "artifact_dir",
                           "asset": Path(args.dir).name,
                           "elapsed_sec": round(time.time() - t0, 2), "status": "error",
                           "error_type": "input_error",
                           "error_message": "non-zero exit (见 stderr 错误清单)"})
        raise


if __name__ == "__main__":
    main()

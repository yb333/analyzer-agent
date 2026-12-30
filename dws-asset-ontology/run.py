"""Skill script launcher（本体技能 dws-asset-ontology）。

本技能零第三方依赖（只靠 Python 标准库），所以没有依赖自检；入口只有一个：
    python run.py --asset-dir {资产目录}                     # 准备：概要 + 空骨架 + 基础画像脚本
    python run.py --asset-dir {资产目录} --stage summary|fields|inspect|log-profile|log|report|check|render
    python run.py --stage schema                              # 说明书的结构 + 怎么记检查（不用带 --asset-dir）

{资产目录} 是逆向技能 /analyze 打印的「输出目录」（交付物在根，_internal/knowledge_draft.json 在内）；
本技能只读这份知识草稿，不解析 SQL。手头没有就先让逆向技能跑：
    python {dws-pipeline-analyzer 技能目录}/run.py analyze --input {制品目录} --output ./output/
从它的 stdout 读 `输出目录: …`，作为 --asset-dir。每个阶段做完都会打印下一步。

查数据由模型经库访问能力（内网是 dbkit）执行：模型写一句主张（--claim），工具按结果算真假。
产出：{资产目录}/asset_manual.json 与 asset_manual.html（说明书：JSON 是唯一交付物，HTML 从它渲染，不出 Markdown；与 asset_report.html 同级）；
过程件在 {资产目录}/_internal/ontology/。说明书随时能出，缺口和提醒写在抬头。

退出码：0 成功 / 1 读不了说明书或探查无结果 / 2 参数错误（含资产目录下没有知识草稿、检查记录不合形）。
"""

import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if len(sys.argv) > 1 else 1
    script = Path(__file__).resolve().parent / "references" / "ontology.py"
    if not script.exists():
        print(f"Error: Script not found: {script}", file=sys.stderr)
        return 1
    result = subprocess.run([sys.executable, str(script)] + sys.argv[1:])
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())

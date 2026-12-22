#!/usr/bin/env python3
"""Skill script launcher（本体技能 dws-asset-ontology）。

本技能零第三方依赖（只靠 Python 标准库），所以没有依赖自检；入口只有一个：
    python run.py --pack {pack.json}
    python run.py --pack {pack.json} --stage summary|fields|inspect|profile|log|report|validate|render
    python run.py --stage schema            # 本体卡的结构（不用带 --pack）
    python run.py --stage checks            # 数据检查的记录约定（不用带 --pack）

证据包不归本技能产：由逆向技能 dws-pipeline-analyzer 导出——
    python {dws-pipeline-analyzer 技能目录}/run.py evidence --dir {制品目录} --output ./output/
    stdout 首行 `pack: …/_internal/evidence/pack.json`，把这个路径交给 --pack。

退出码：0 成功 / 1 形式校验不过或探查无结果 / 2 参数错误（含证据包缺失或形态不符）。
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

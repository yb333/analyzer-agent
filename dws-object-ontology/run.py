#!/usr/bin/env python3
"""Skill script launcher（对象本体技能 dws-object-ontology）。

本技能零第三方依赖（只靠 Python 标准库），所以没有依赖自检；入口只有一个：
    python run.py --object-dir {对象目录}                                  # 准备：认出下面的资产目录 + 跨表事实 + 空骨架 + 关联列画像脚本
    python run.py --object-dir {对象目录} --assets {资产目录1},{资产目录2},…   # 资产目录不在对象目录下时，逐个指定
    python run.py --object-dir {对象目录} --stage inspect [--asset 表 | --column 列 | --search 关键字]
    python run.py --stage schema                                           # 模型的结构 + 怎么记检查（不用带 --object-dir）

对象级在资产级的上一层：{对象目录} 是放着这几张表的资产目录的文件夹（一个文件夹 = 一个对象），对象语义模型
object_model.json（+.html，从它渲染）就放在这里，与资产目录同级；{资产目录} 是它的直接子文件夹（/analyze 的输出目录，
资产本体技能 dws-asset-ontology 出的 asset_manual.json 也在里面）。只指定对象目录，下面的资产目录自动认出来；
散在别处时才用 --assets。对象级只读各表的资产说明书；哪张表还没有，先跑资产本体技能 dws-asset-ontology。
每个阶段做完都会打印下一步。

查数据由模型经库访问能力（内网是 dbkit）执行：模型写一句主张（--claim），工具按结果算真假。
产出：{对象目录}/object_model.json 与 object_model.html（HTML 从 JSON 渲染，不出 Markdown）；过程件在 {对象目录}/_internal/object/。

退出码：0 成功 / 1 读不了模型或探查无结果 / 2 参数错误（含某张表没有资产说明书、检查记录不合形）。
"""
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    script = Path(__file__).resolve().parent / "references" / "object.py"
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)
    if not script.exists():
        print(f"错误: 找不到 {script}", file=sys.stderr)
        sys.exit(1)
    sys.exit(subprocess.run([sys.executable, str(script), *sys.argv[1:]]).returncode)

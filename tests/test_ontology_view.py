"""看证据（ontology_view，本体技能）测试：证据包的加载与只读契约、概要、字段清单、探查。

概要的编排是「事实在前、线索在后」。事实部分除了资产、列的构成、键与约束、关联与资格，
还有定义性的逻辑：CASE 规则、聚合口径（带范围：分组键与过滤）、条件原子；
过程视角的理解有才出，并标明是假设。

运行:
    pytest tests/test_ontology_view.py -v
"""

import copy
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))
sys.path.insert(0, str(ONT_FIX))

import evidence_pack as ep  # noqa: E402
import ontology_view as ov  # noqa: E402
from _golden import build_pack  # noqa: E402

EMPTY_EVIDENCE = {"checks": [], "rows": None, "fields": {}, "errors": []}


@pytest.fixture(scope="module")
def pack():
    return build_pack()


def _write_pack(tmp_path: Path, data: dict, name: str = "pack.json") -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


class TestLoadContract:
    """只读契约：pack.json 只读；本体的可变状态在旁边的 data_evidence.json。"""

    def test_load_attaches_side_car(self, pack, tmp_path):
        p = _write_pack(tmp_path, pack)
        assert ov.load_pack(p)["data_evidence"] == EMPTY_EVIDENCE          # 还没有账本 → 空
        (tmp_path / "data_evidence.json").write_text(json.dumps({"checks": [{"id": "C001"}], "rows": 7}), encoding="utf-8")
        assert ov.load_pack(p)["data_evidence"] == {"checks": [{"id": "C001"}], "rows": 7}

    def test_saving_data_evidence_never_touches_pack_json(self, pack, tmp_path):
        p = _write_pack(tmp_path, pack)
        before = p.read_bytes()
        pack["data_evidence"]["rows"] = 42
        out = ov.save_data_evidence(pack, tmp_path)
        assert out.name == "data_evidence.json" and p.read_bytes() == before
        assert json.loads(out.read_text(encoding="utf-8"))["rows"] == 42

    def test_schema_mismatch_is_rejected_with_producer_hint(self, pack, tmp_path):
        old = copy.deepcopy(pack)
        old["schema_version"] = "0.1"
        p = _write_pack(tmp_path, old)
        with pytest.raises(ov.PackError, match="需要 0.2.*dws-pipeline-analyzer"):
            ov.load_pack(p)

    def test_bad_json_is_rejected(self, tmp_path):
        p = tmp_path / "pack.json"
        p.write_text("{not json", encoding="utf-8")
        with pytest.raises(ov.PackError, match="不是合法 JSON"):
            ov.load_pack(p)

    def test_resolve_pack_accepts_file_or_dir(self, pack, tmp_path):
        p = _write_pack(tmp_path, pack)
        assert ov.resolve_pack(p) == (tmp_path, p)
        assert ov.resolve_pack(tmp_path) == (tmp_path, p)
        with pytest.raises(ov.PackError, match="run.py evidence"):
            ov.resolve_pack(tmp_path / "nope" / "pack.json")

    def test_manual_goes_to_asset_dir_root(self, tmp_path):
        work = tmp_path / "DWB_CUST_ASSET_D" / "_internal" / "evidence"
        assert ov.asset_dir_of(work) == work.parent.parent
        assert ov.asset_dir_of(tmp_path / "elsewhere") == tmp_path / "elsewhere"      # 不在约定位置：就地放


class TestSummary:
    def test_facts_first_then_hints(self, pack):
        md = ov.render_summary(pack)
        for head in ("## 资产（事实）", "## 列的构成（事实）", "## 键与约束（事实）",
                     "## 关联与资格（事实）", "## CASE 规则（事实）", "## 聚合口径（事实）",
                     "## 窗口函数（事实）", "## 工具线索（仅供参考"):
            assert head in md, head
        order = [md.index(h) for h in ("## 资产（事实）", "## 键与约束（事实）", "## CASE 规则（事实）",
                                     "## 聚合口径（事实）", "## 工具线索")]
        assert order == sorted(order)                       # 事实在前，线索在后
        assert md.count("\n") <= 300

    def test_facts_lines(self, pack):
        md = ov.render_summary(pack)
        assert "- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）" in md
        assert "按转换类型：直取 4 · 聚合/透视 122 · 窗口 1 · 常量/变量 5" in md
        assert "- 出现在关联条件里的列：cust_id, region_id" in md
        assert "DDL 主键：cust_id, data_date｜唯一键：(cert_no, data_date)｜非空列：cust_id, data_date, region_id" in md
        assert "step_1 INNER JOIN：a.cust_id = c.cust_id（ods.ods_acct_balance_di ↔ ods.ods_cust_info_di；落到目标表的列：cust_id）" in md
        assert "step_2 过滤条件：t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')" in md
        assert "还没有记录数据检查" in md

    def test_filter_atoms_line(self, pack):
        """过滤条件原文之外给一行结构化原子——变量、IN 列表一眼能看出来。"""
        md = ov.render_summary(pack)
        assert "  - 条件原子：t.stat_cycle IN (CUR, M1, M3, M12)" in md

    def test_case_rules_section(self, pack):
        md = ov.render_summary(pack)
        # 字面量对形态的规则
        assert "cust_type_name（F005）：WHEN t.cust_type（外包 MAX） = P → 个人；WHEN t.cust_type（外包 MAX） = C → 企业；否则 → 未知" in md
        assert "is_risk_cust（F120）：WHEN t.risk_flag = 1 → Y；否则 → N" in md
        # 阈值规则：认不出结构的条件留原文并标明不完整
        lvl = next(ln for ln in md.splitlines() if ln.startswith("- cust_lvl（F119）"))
        assert lvl.startswith("- cust_lvl（F119）：WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 → A")
        assert lvl.endswith("否则 → D；【规则不完整，以表达式原文为准】")
        # 行转列（THEN 是列）只给数量和一个例子，不逐列铺开
        assert "另有 99 列是「条件取值」形态（THEN 是列或表达式，常见于行转列）：例 dep_bal_cur：WHEN t.stat_cycle = CUR AND t.prod_code = DEP 取 t.balance；否则 → 0" in md

    def test_aggregate_section(self, pack):
        md = ov.render_summary(pack)
        assert "- 范围 `step_2`：步骤 2 主查询｜分组键：t.cust_id, t.region_id, r.region_name, r.region_lvl｜过滤：t.stat_cycle IN (CUR, M1, M3, M12)" in md
        assert "- MAX：21 列（范围 `step_2`）——" in md and "MAX(t.cust_name) → cust_name" in md
        # 同一个函数下：参数是单列的与参数是表达式的分开说，表达式只给例子
        assert "- COUNT DISTINCT：25 列（范围 `step_2`）——参数是单列的 1 列：COUNT(DISTINCT t.acct_id) → acct_cnt；参数是表达式的 24 列，例 " in md
        assert "MAX：21 列（范围 `step_2`）——参数是单列的 8 列：" in md          # 单列与表达式分开说
        assert "- 窗口聚合 SUM：1 列（范围 `step_2`）——" in md                   # 组内累计，不是全组合计

    def test_prior_understanding_shown_only_when_present(self, pack):
        md = ov.render_summary(pack)
        assert "过程视角的理解" not in md                                   # 没跑 /analyze 的精修：不出这一节
        hinted = copy.deepcopy(pack)
        hinted["prior_understanding"] = {"present": True, "source_file": "knowledge_ai.md",
                                         "text": "# 整体描述\n客户资产日表\n\n## step_1\n汇总"}
        md = ov.render_summary(hinted)
        head = "## 过程视角的理解（假设，未核实）"
        assert head in md and "**不是证据**" in md and "knowledge_ai.md" in md
        assert "> # 整体描述" in md and "> 客户资产日表" in md and ">" in md     # 引用块：空行也留 ">"
        assert md.index(head) < md.index("## 工具线索")                       # 假设在事实之后、线索之前

    def test_hints_are_labelled_as_hints(self, pack):
        md = ov.render_summary(pack)
        hints = md[md.index("## 工具线索"):]
        assert "由你判断" in hints and "仅供参考" in hints
        assert "行类型线索：observation" in hints
        assert "被键/分组/窗口点名的列 [cust_id, data_date]：质量规则唯一检查、DDL 主键" in hints
        assert "族候选 8 个" in hints and "G02：24 列，同源+同形+同名形态，固定词 bal" in hints

    def test_labels_come_from_pack_vocab(self, pack):
        """显示词表随证据包走：包里改了叫法，概要跟着改。"""
        renamed = copy.deepcopy(pack)
        renamed["vocab"]["role_hint"]["measure"] = "指标"
        renamed["vocab"]["family_basis"]["same_origin"] = "同出处"
        md = ov.render_summary(renamed)
        assert "指标 99" in md and "同出处" in md

    def test_summary_truncates_when_too_long(self, pack):
        md = ov.render_summary(pack, max_lines=20)
        assert "概要超长已截断" in md and md.count("\n") <= 20


class TestAtomAndRuleText:
    def test_atom_text(self):
        atom = lambda **kw: {"column": "", "op": "", "value": "", "value_kind": "other", "raw": "RAW", **kw}  # noqa: E731
        assert ov._atom_text(atom(column="data_date", op=">=", value="${bizdate}", value_kind="parameter")) == "data_date >= ${bizdate}（变量）"
        assert ov._atom_text(atom(column="t.id", op="=", value="b.id", value_kind="column")) == "t.id = b.id（另一列）"
        assert ov._atom_text(atom(column="x", op="IS NOT NULL", value_kind="null")) == "x IS NOT NULL"
        assert ov._atom_text(atom(column="amt", op="BETWEEN", value="1 AND 10", value_kind="range")) == "amt BETWEEN 1 AND 10"
        assert ov._atom_text(atom(column="f", op="=", value="Y", value_kind="literal", wrapped="MAX")) == "f（外包 MAX） = Y"
        assert ov._atom_text(atom()) == "RAW"                               # 认不出：原文

    def test_rule_text(self):
        rule = {"branches": [{"when": [{"column": "amt", "op": ">", "value": "100", "value_kind": "literal"}],
                              "then": "A", "then_kind": "literal"}],
                "else": "", "else_kind": "none", "partial": True}
        assert ov._rule_text(rule) == "WHEN amt > 100 → A；否则 → NULL（没有 ELSE）；【规则不完整，以表达式原文为准】"


class TestFieldListing:
    def test_filter_by_origin(self, pack):
        rows = ov.filter_fields(pack, from_table="ods_cust_info_di")
        assert [f["name"] for f in rows] == ["region_id", "cust_name", "cust_type", "cust_type_name",
                                             "cert_no", "branch_id", "join_date", "bal_rank_in_region"]

    def test_filters_combine(self, pack):
        assert [f["name"] for f in ov.filter_fields(pack, transform="window")] == ["bal_rank_in_region"]
        assert [f["name"] for f in ov.filter_fields(pack, usage="join")] == ["cust_id", "region_id"]
        assert len(ov.filter_fields(pack, type_kind="char1")) == 14
        assert len(ov.filter_fields(pack, hint="measure")) == 99
        assert len(ov.filter_fields(pack, transform="pivot", from_table="ods_acct_balance_di")) == 112
        assert ov.filter_fields(pack, from_table="no_such_table") == []

    def test_render_fields(self, pack):
        md = ov.render_fields(ov.filter_fields(pack, usage="join"), total=132, expressions=True)
        assert "# 字段清单（筛出 2 列，共 132 列）" in md
        assert "| F002 | region_id | 区域编码 | VARCHAR(16) | direct | ods_cust_info_di | — | 关联2 分组1 | 标识 |" in md
        assert "## 表达式" in md and "t.region_id AS region_id" in md
        assert "| 唯 |" in ov.render_fields([next(f for f in pack["fields"] if f["name"] == "cert_no")])
        truncated = ov.render_fields(pack["fields"], limit=5)
        assert "另有 127 列未列出" in truncated

    def test_table_marks_aggregates_and_rules(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        md = ov.render_fields([by["cust_name"], by["cust_lvl"], by["cust_type_name"]])
        assert "| ods_cust_info_di（聚合） |" in md                 # 聚合列
        assert "| ods_acct_balance_di（聚合；规则） |" in md          # 有 CASE 规则但不是字面量对（阈值分档）
        assert "| ods_cust_info_di（聚合；CASE） |" in md             # 字面量对：仍标 CASE

    def test_expressions_with_scope_and_rule(self, pack):
        """--expressions：每列附上口径（函数 + 范围：分组键与过滤）和规则。"""
        md = ov.render_fields(ov.filter_fields(pack, search="acct_cnt"), expressions=True, pack=pack)
        assert "  - 口径：COUNT(DISTINCT t.acct_id)｜步骤 2 主查询｜分组键：t.cust_id, t.region_id, r.region_name, r.region_lvl｜过滤：t.stat_cycle IN (CUR, M1, M3, M12)" in md
        md = ov.render_fields(ov.filter_fields(pack, search="is_risk_cust"), expressions=True, pack=pack)
        assert "  - 规则：WHEN t.risk_flag = 1 → Y；否则 → N" in md
        assert "  - 口径：" not in ov.render_fields(ov.filter_fields(pack, search="data_src"), expressions=True, pack=pack)
        assert "  - 规则：" not in ov.render_fields(ov.filter_fields(pack, search="data_src"), expressions=True, pack=pack)

    def test_inspect_family_field_search(self, pack):
        fam = ov.inspect_pack(pack, family="G02")
        assert "# 族候选 G02（24 列）——仅供参考" in fam and "dep_bal_cur" in fam
        fld = ov.inspect_pack(pack, field="F123")
        assert "# 字段 F123：bal_rank_in_region" in fld and "PARTITION BY" in fld
        assert "族候选：不在任何族里" in fld and "列名线索（仅供参考）：无" in fld
        by_name = ov.inspect_pack(pack, field="cust_lvl")
        assert "# 字段 F119：cust_lvl" in by_name and "族候选：" in by_name
        hits = ov.inspect_pack(pack, search="hold")
        assert "hold" in hits and "is_hold_dep" in hits and "字段清单" in hits
        assert ov.inspect_pack(pack, family="G99").startswith("未找到")
        assert ov.inspect_pack(pack, field="F999").startswith("未找到")

    def test_inspect_shows_aggregate_and_rule(self, pack):
        text = ov.inspect_pack(pack, field="acct_cnt")
        assert "- 聚合口径：COUNT(DISTINCT t.acct_id)｜步骤 2 主查询｜分组键：t.cust_id, t.region_id, r.region_name, r.region_lvl" in text
        text = ov.inspect_pack(pack, field="cust_lvl")
        assert "- CASE 规则：WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 → A" in text
        assert "- CASE 规则" not in ov.inspect_pack(pack, field="cust_id")


class TestEveryExportedPackRenders:
    """契约层面的冒烟在 test_evidence_smoke.py；这里只钉「渲染不依赖包以外的任何东西」。"""

    def test_render_works_on_a_reloaded_export(self, pack, tmp_path):
        """导出 → 落盘 → 读回（没有 side-car）→ 渲染：与内存里直接渲染一字不差。"""
        p = ep.save_pack({k: v for k, v in pack.items() if k != "data_evidence"}, tmp_path / "pack.json")
        reloaded = ov.load_pack(p)
        assert ov.render_summary(reloaded) == ov.render_summary(pack)
        assert ov.inspect_pack(reloaded, field="dep_bal_cur") == ov.inspect_pack(pack, field="dep_bal_cur")

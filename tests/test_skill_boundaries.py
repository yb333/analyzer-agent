"""技能边界守卫：三个技能之间只隔着文件，这里把边界钉死。

- 资产本体技能（dws-asset-ontology）零第三方依赖、不 import 引擎、不解析 SQL：装到哪都能跑，
  事实全部来自 /analyze 落盘的 {资产目录}/_internal/knowledge_draft.json
- 对象本体技能（dws-object-ontology）同样零依赖、不 import 别的技能、不解析 SQL：只读各表的 asset_manual.json，
  资产之间的关系在这一层才找（资产级的说明书里不记）
- 逆向技能（dws-pipeline-analyzer）不再带语义入口、不再导出证据包，只负责 analyze
- 三份 SKILL.md 的描述不超过 500 字符（dsh 的技能目录只渲染前 500，超了触发词会被截掉）

运行:
    pytest tests/test_skill_boundaries.py -v
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER = PROJECT_ROOT / "dws-pipeline-analyzer"
ONTOLOGY = PROJECT_ROOT / "dws-asset-ontology"
OBJECT = PROJECT_ROOT / "dws-object-ontology"
OWN_MODULES = {"ontology", "ontology_view", "ontology_checks", "ontology_manual"}
# 少设限的纪律：这些词在本体技能的源码和说明里不该再出现（族候选、检查类型与别名约定、硬门校验）
_RETIRED_TOKENS = ("族候选", "family", "CHECK_REQUIRED_COLUMNS", "validate_manual", "--pack", "证据包",
                   "待确认清单：", "ontology_workflow")
ENGINE_MODULES = {"engine", "pipeline_core", "analyzer", "evidence", "evidence_pack", "draft_inspect"}

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([\w.]+)", re.MULTILINE)
# 解析 SQL 才会用到的东西：本体技能里一个都不许出现（引擎整理好的事实直接读草稿）
_SQL_PARSING_TOKENS = ("sqlglot", "parse_one(", "parse_single_sql", "expression_signature", "ParsedSQL",
                       "parsed_map", "_collect_relations", "_extract_select_columns")


def _imports(path: Path) -> set:
    return {m.group(1).split(".")[0] for m in _IMPORT_RE.finditer(path.read_text(encoding="utf-8"))}


def _description(skill: Path) -> str:
    """SKILL.md frontmatter 里 description 的实际字符串（去掉 YAML 块缩进）。"""
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n"), skill
    _, front, _ = text.split("---\n", 2)
    name = re.search(r"^name:\s*(\S+)", front, re.MULTILINE).group(1)
    block = re.search(r"^description: \|-\n((?:  .*\n?)+)", front, re.MULTILINE).group(1)
    desc = "\n".join(line[2:] if line.startswith("  ") else line for line in block.splitlines())
    return name, desc.rstrip()


# 两个本体技能同一条规矩：各管一摊，技能表里写清各自的形状与 SKILL.md 必须讲到的内容
SEMANTIC_SKILLS = {
    ONTOLOGY: {
        "modules": {"ontology", "ontology_view", "ontology_checks", "ontology_manual"},
        "templates": ["asset_manual_view.html"],
        "help": ["--asset-dir", "run.py analyze", "dbkit", "--claim"], "help_gone": ["--pack"],
        "doc": ["--asset-dir", "run.py analyze", "三步走", "下一步", "dbkit", "--stage schema", "manual_skeleton.json",
                "--stage check", "--stage render", "--stage log-profile", "--stage log", "--claim", "log-profile",
                "asset_manual.json", "asset_manual.html", "不解析 SQL", "每一列恰好属于一个族", "列要全", "查没查数据要如实",
                "--stage profile --run", "--skip", "--dismiss", "画像对象",
                "只提醒", "没有声明主键", "manual.json 长什么样", "汇报"],
        "doc_gone": ["pack.json", "--stage validate", "--stage checks", "族候选", "G01"],
    },
    OBJECT: {
        "modules": {"object", "object_view", "object_checks", "object_model"},
        "templates": ["object_model_view.html"],
        "help": ["--object-dir", "dws-asset-ontology", "dbkit", "--claim"], "help_gone": [],
        "doc": ["--object-dir", "--assets", "dws-asset-ontology", "/analyze", "三步走", "下一步", "dbkit",
                "--stage schema", "model_skeleton.json", "--stage check", "--stage render", "--stage log-profile",
                "--stage log", "--claim", "log-profile", "--tables", "object_model.json", "不解析 SQL",
                "用名字互相引用，不设编号", "不存路径", "每张表都有归属", "查没查数据要如实", "只提醒", "--stage put", "--object",
                "model.json 长什么样", "汇报"],
        "doc_gone": ["pack.json", "--pack", "族候选", "证据包", "R01", "A01"],
    },
}
_RETIRED_EVERYWHERE = ("族候选", "CHECK_REQUIRED_COLUMNS", "validate_manual", "--pack", "证据包", "待确认清单：",
                       "ontology_workflow")


def _pys(skill: Path) -> list:
    return sorted(skill.rglob("*.py"))


class TestSemanticSkillsAreSelfContained:
    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_every_source_file_imports_stdlib_or_its_own_modules_only(self, skill):
        files = _pys(skill)
        assert files, f"{skill.name} 目录下没有 .py"
        for f in files:
            bad = _imports(f) - set(sys.stdlib_module_names) - SEMANTIC_SKILLS[skill]["modules"] - {"__future__"}
            assert not bad, f"{f.relative_to(PROJECT_ROOT)} 引用了技能外的东西：{sorted(bad)}"

    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_no_sql_parsing_anywhere(self, skill):
        for f in _pys(skill):
            text = f.read_text(encoding="utf-8")
            for token in _SQL_PARSING_TOKENS:
                assert token not in text, f"{f.name} 出现了 {token}——本体技能只读整理好的事实，不解析 SQL"

    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_only_its_own_modules_and_view_templates_ship(self, skill):
        refs, want = skill / "references", SEMANTIC_SKILLS[skill]
        names = {p.name for p in refs.iterdir() if p.name != "__pycache__"}
        assert names == {m + ".py" for m in want["modules"]} | {"templates"}, names      # 流程写在 SKILL.md 里，不另设文档
        assert sorted(p.name for p in (refs / "templates").iterdir()) == want["templates"]
        assert not (skill / "vendor").exists()
        assert not (skill / "requirements.txt").exists(), "本体技能不该有第三方依赖清单"

    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_run_help_works_without_dependencies(self, skill):
        r = subprocess.run([sys.executable, str(skill / "run.py"), "-h"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0
        for must in SEMANTIC_SKILLS[skill]["help"]:
            assert must in r.stdout, f"{skill.name} 的 -h 缺 {must}"
        for gone in SEMANTIC_SKILLS[skill]["help_gone"]:
            assert gone not in r.stdout

    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_skill_doc_is_short_and_self_sufficient(self, skill):
        """流程简单清楚（弱模型靠它走得通）：三步、分工、怎么记检查、一个样例；库访问能力点名 dbkit。"""
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        want = SEMANTIC_SKILLS[skill]
        for must in want["doc"]:
            assert must in text, f"{skill.name}/SKILL.md 缺 {must}"
        for gone in tuple(want["doc_gone"]):
            assert gone not in text, f"{skill.name}/SKILL.md 还留着 {gone}"
        # 三分之一是命令和 JSON 样例；正文不到一百行——别再长回去
        assert text.count("\n") <= 160, f"{skill.name}/SKILL.md 有 {text.count(chr(10))} 行，太长了（弱模型读不完）"

    @pytest.mark.parametrize("skill", SEMANTIC_SKILLS, ids=[p.name for p in SEMANTIC_SKILLS])
    def test_no_retired_constraints_anywhere(self, skill):
        """少设限：族候选、检查类型与别名的硬约定、硬门校验都不许回潮。"""
        for f in _pys(skill):
            text = f.read_text(encoding="utf-8")
            for token in _RETIRED_EVERYWHERE:
                assert token not in text, f"{f.name} 还留着 {token}"


ALL_SEMANTIC_MODULES = SEMANTIC_SKILLS[ONTOLOGY]["modules"] | SEMANTIC_SKILLS[OBJECT]["modules"]


class TestAnalyzerOnlyAnalyzes:
    def test_semantic_and_evidence_entries_are_gone(self):
        refs = ANALYZER / "references"
        for gone in ("semantic.py", "semantic_evidence.py", "semantic_verify.py", "semantic_card.py",
                     "semantic_workflow.md", "evidence.py", "evidence_pack.py"):
            assert not (refs / gone).exists(), f"{gone} 应已删除——本体技能直接读知识草稿"
        for kept in ("engine.py", "pipeline_core.py", "draft_inspect.py"):
            assert (refs / kept).exists(), kept
        r = subprocess.run([sys.executable, str(ANALYZER / "run.py"), "-h"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0 and "evidence" not in r.stdout and "semantic" not in r.stdout

    def test_producer_does_not_depend_on_consumer_code(self):
        """逆向技能是生产方，不该反过来 import 消费方的代码；只以技能名的形式提示「下一步」。"""
        for f in sorted((ANALYZER / "references").glob("*.py")):
            assert not (_imports(f) & ALL_SEMANTIC_MODULES), f.name
        text = (ANALYZER / "SKILL.md").read_text(encoding="utf-8")
        assert "dws-asset-ontology" in text and "dws-object-ontology" in text

    def test_engine_facts_are_in_the_draft(self):
        """本体技能依赖的四样确定性事实由引擎落进草稿（细节在 test_engine_semantic_facts.py）。"""
        doc = (ANALYZER / "references" / "draft_inspect.py").read_text(encoding="utf-8")
        for key in ("data_flow.steps[].relations", "field_mappings.fields[].lineage_kind",
                    "field_mappings.fields[].defined_at", "field_mappings.fields[].signature",
                    "data_flow.tables[].ddl"):
            assert key in doc, f"结构字典缺 {key}"


class TestEachLayerKnowsOnlyItsOwnScope:
    def test_the_asset_manual_records_nothing_about_other_assets(self):
        """层级有先后：资产级一次只看一张表，不知道表和表的关系。它的结构里不许出现「引用 / 关联 / 关系」这类要素；
        资产自己的加工关联（facts.relations）是工具取的事实，不算。"""
        sys.path.insert(0, str(ONTOLOGY / "references"))
        import ontology_manual as oam
        paths = [p for p, *_ in oam.SPEC]
        assert not [p for p in paths if re.search(r"reference|relation|link|关联|引用", p)], paths
        doc = oam.manual_schema_doc()
        assert "对象级" in doc and "不在这里记" in doc and "facts" in doc

    def test_the_object_skill_reads_only_asset_manuals(self):
        """对象级只读各表的 asset_manual.json：不读知识草稿的内容、不出现引擎模块。

        知识草稿的文件名只出现一处——认资产目录时看它在不在（有草稿、还没出说明书的目录也是这个对象的表）。
        """
        for f in _pys(OBJECT):
            text = f.read_text(encoding="utf-8")
            assert "pipeline_core" not in text, f.name
            assert text.count("knowledge_draft") == (1 if f.name == "object_view.py" else 0), f.name
        text = (OBJECT / "references" / "object_view.py").read_text(encoding="utf-8")
        assert 'DRAFT_RELPATH = Path("_internal") / "knowledge_draft.json"' in text
        uses = [ln for ln in text.splitlines() if "DRAFT_RELPATH" in ln and "DRAFT_RELPATH =" not in ln]
        # 只问它在不在、或在提示语里念出它的路径，从不打开它读内容
        assert uses and all("DRAFT_RELPATH).exists()" in ln or 'f"' in ln for ln in uses), uses
        assert "asset_manual.json" in text and "dws-asset-ontology" in text


class TestSkillFrontmatter:
    @pytest.mark.parametrize("skill", (ANALYZER, ONTOLOGY, OBJECT), ids=lambda p: p.name)
    def test_description_fits_the_dsh_catalog_window(self, skill):
        name, desc = _description(skill)
        assert name == skill.name
        assert len(desc) <= 500, f"{skill.name} 的描述 {len(desc)} 字符，dsh 只渲染前 500"

    def test_routing_is_unambiguous_across_skills(self):
        """各管各的触发词：资产本体认「本体/语义/这个资产是什么」，对象本体认「对象语义模型/对象级/怎么连」，逆向技能都不认。"""
        _, analyzer = _description(ANALYZER)
        _, ontology = _description(ONTOLOGY)
        _, obj = _description(OBJECT)
        for word in ("本体", "语义", "资产说明书", "这个资产是什么"):
            assert word in ontology, f"资产本体技能的描述缺触发词 {word}"
        for word in ("对象语义模型", "对象级", "怎么连", "dws-asset-ontology"):
            assert word in obj, f"对象本体技能的描述缺 {word}"
        assert "这个资产是什么" not in obj                                  # 单张表是什么，不归对象级
        assert "dws-object-ontology" in ontology                            # 资产级要指得到对象级
        assert "本体" not in analyzer.replace("dws-asset-ontology", "").replace("dws-object-ontology", "")
        assert "dws-asset-ontology" in analyzer and "dws-object-ontology" in analyzer   # 逆向技能要指得到两个本体技能

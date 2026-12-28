"""技能边界守卫：两个技能之间只隔着一个知识草稿，这里把边界钉死。

- 本体技能（dws-asset-ontology）零第三方依赖、不 import 引擎、不解析 SQL：装到哪都能跑，
  事实全部来自 /analyze 落盘的 {资产目录}/_internal/knowledge_draft.json
- 逆向技能（dws-pipeline-analyzer）不再带语义入口、不再导出证据包，只负责 analyze
- 两份 SKILL.md 的描述不超过 500 字符（dsh 的技能目录只渲染前 500，超了触发词会被截掉）

运行:
    pytest tests/test_skill_boundaries.py -v
"""

import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER = PROJECT_ROOT / "dws-pipeline-analyzer"
ONTOLOGY = PROJECT_ROOT / "dws-asset-ontology"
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


class TestOntologySkillIsSelfContained:
    def test_every_source_file_imports_stdlib_or_own_modules_only(self):
        files = sorted(ONTOLOGY.rglob("*.py"))
        assert files, "本体技能目录下没有 .py"
        for f in files:
            bad = _imports(f) - set(sys.stdlib_module_names) - OWN_MODULES - {"__future__"}
            assert not bad, f"{f.relative_to(PROJECT_ROOT)} 引用了技能外的东西：{sorted(bad)}"

    def test_no_sql_parsing_anywhere(self):
        for f in sorted(ONTOLOGY.rglob("*.py")):
            text = f.read_text(encoding="utf-8")
            for token in _SQL_PARSING_TOKENS:
                assert token not in text, f"{f.name} 出现了 {token}——本体技能只读知识草稿，不解析 SQL"

    def test_no_engine_or_third_party_files_shipped(self):
        refs = ONTOLOGY / "references"
        names = {p.name for p in refs.iterdir() if p.name != "__pycache__"}
        assert names == {m + ".py" for m in OWN_MODULES} | {"templates"}, names   # 流程写在 SKILL.md 里，不另设文档
        assert [p.name for p in sorted((refs / "templates").iterdir())] == ["asset_manual_view.html"]  # 只带给人看的视图模板
        assert not (ONTOLOGY / "vendor").exists()
        assert not (ONTOLOGY / "requirements.txt").exists(), "本体技能不该有第三方依赖清单"

    def test_run_help_works_without_dependencies(self):
        r = subprocess.run([sys.executable, str(ONTOLOGY / "run.py"), "-h"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0 and "--asset-dir" in r.stdout and "run.py analyze" in r.stdout
        assert "--pack" not in r.stdout and "dbkit" in r.stdout and "--claim" in r.stdout

    def test_skill_doc_is_short_and_self_sufficient(self):
        """流程简单清楚（弱模型靠它走得通）：三步、分工、怎么记检查、一个样例；库访问能力点名 dbkit。"""
        text = (ONTOLOGY / "SKILL.md").read_text(encoding="utf-8")
        for must in ("--asset-dir", "run.py analyze", "三步走", "下一步", "dbkit", "--stage schema",
                     "manual_skeleton.json", "--stage check", "--stage render", "--stage log-profile",
                     "--stage log", "--claim", "log-profile", "asset_manual.md", "不解析 SQL",
                     "每一列恰好属于一个族", "列要全", "查没查数据要如实", "只提醒", "没有声明主键",
                     "manual.json 长什么样", "汇报", "asset_manual.html"):
            assert must in text, f"SKILL.md 缺 {must}"
        for gone in _RETIRED_TOKENS + ("pack.json", "--stage validate", "--stage checks", "族候选", "G01"):
            assert gone not in text, f"SKILL.md 还留着 {gone}"
        # 三分之一是命令和 JSON 样例；正文不到一百行——别再长回去
        assert text.count("\n") <= 160, f"SKILL.md 有 {text.count(chr(10))} 行，太长了（弱模型读不完）"

    def test_no_retired_constraints_anywhere(self):
        """v1.37 瘦身：族候选、检查类型与别名的硬约定、硬门校验都不许回潮。"""
        for f in sorted(ONTOLOGY.rglob("*.py")):
            text = f.read_text(encoding="utf-8")
            for token in _RETIRED_TOKENS:
                assert token not in text, f"{f.name} 还留着 {token}"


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
            assert not (_imports(f) & OWN_MODULES), f.name
        assert "dws-asset-ontology" in (ANALYZER / "SKILL.md").read_text(encoding="utf-8")

    def test_engine_facts_are_in_the_draft(self):
        """本体技能依赖的四样确定性事实由引擎落进草稿（细节在 test_engine_semantic_facts.py）。"""
        doc = (ANALYZER / "references" / "draft_inspect.py").read_text(encoding="utf-8")
        for key in ("data_flow.steps[].relations", "field_mappings.fields[].lineage_kind",
                    "field_mappings.fields[].defined_at", "field_mappings.fields[].signature",
                    "data_flow.tables[].ddl"):
            assert key in doc, f"结构字典缺 {key}"


class TestSkillFrontmatter:
    def test_description_fits_the_dsh_catalog_window(self):
        for skill in (ANALYZER, ONTOLOGY):
            name, desc = _description(skill)
            assert name == skill.name
            assert len(desc) <= 500, f"{skill.name} 的描述 {len(desc)} 字符，dsh 只渲染前 500"

    def test_routing_is_unambiguous_across_skills(self):
        """两个技能各管各的触发词：本体技能认「本体/语义/这个资产是什么」，逆向技能不再认。"""
        _, analyzer = _description(ANALYZER)
        _, ontology = _description(ONTOLOGY)
        for word in ("本体", "语义", "资产说明书", "这个资产是什么"):
            assert word in ontology, f"本体技能的描述缺触发词 {word}"
        assert "本体" not in analyzer.replace("dws-asset-ontology", "")
        assert "dws-asset-ontology" in analyzer            # 逆向技能要指得到本体技能

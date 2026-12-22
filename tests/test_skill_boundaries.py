"""技能边界守卫：两个技能之间只隔着一个 pack.json，这里把边界钉死。

- 本体技能（dws-asset-ontology）零第三方依赖、不 import 引擎：装到哪都能跑，也不会绕过契约去读制品
- 逆向技能（dws-pipeline-analyzer）不再带语义入口（整个迁到了本体技能），只负责导出证据包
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
OWN_MODULES = {"ontology", "ontology_view", "ontology_checks", "ontology_card"}

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([\w.]+)", re.MULTILINE)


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

    def test_no_engine_or_third_party_files_shipped(self):
        refs = ONTOLOGY / "references"
        names = {p.name for p in refs.iterdir() if p.name != "__pycache__"}
        assert names == {m + ".py" for m in OWN_MODULES} | {"ontology_workflow.md"}
        assert not (ONTOLOGY / "vendor").exists()
        assert not (ONTOLOGY / "requirements.txt").exists(), "本体技能不该有第三方依赖清单"

    def test_run_help_works_without_dependencies(self):
        r = subprocess.run([sys.executable, str(ONTOLOGY / "run.py"), "-h"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0 and "--pack" in r.stdout and "run.py evidence" in r.stdout


class TestAnalyzerOnlyExportsEvidence:
    def test_semantic_entry_is_gone_and_evidence_is_there(self):
        refs = ANALYZER / "references"
        for gone in ("semantic.py", "semantic_evidence.py", "semantic_verify.py", "semantic_card.py",
                     "semantic_workflow.md"):
            assert not (refs / gone).exists(), f"{gone} 应已迁到本体技能"
        for kept in ("evidence.py", "evidence_pack.py"):
            assert (refs / kept).exists(), kept

    def test_producer_does_not_depend_on_consumer_code(self):
        """逆向技能是生产方，不该反过来 import 消费方的代码；只以技能名的形式提示「下一步」。"""
        for name in ("evidence.py", "evidence_pack.py"):
            assert not (_imports(ANALYZER / "references" / name) & OWN_MODULES), name
        assert "dws-asset-ontology" in (ANALYZER / "references" / "evidence.py").read_text(encoding="utf-8")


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
        for word in ("本体", "语义视角", "这个资产是什么", "对象/事件/观测"):
            assert word in ontology, f"本体技能的描述缺触发词 {word}"
        assert "本体" not in analyzer.replace("dws-asset-ontology", "")
        assert "dws-asset-ontology" in analyzer            # 逆向技能要指得到本体技能

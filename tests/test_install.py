"""安装器同步安装契约（install.py）。

背景：安装器一次把技能装两处——codeagent(opencode) 技能目录 + dsh(DeepSeek Harness)
技能目录；斜杠命令只有 codeagent 有（dsh 没有放 markdown 命令文件的机制，人工斜杠
命令要插件用代码注册）。dsh 只认 <agentsHome>/skills/ 下的 <name>/SKILL.md，装错
目录它就看不到，所以把目录解析与复制规则锁在这里。不碰 venv / pip（那两步要联网）。

覆盖：
1. 目标解析：全局 / 项目级各落到哪两个目录；DSH_AGENTS_HOME 改 dsh 根
2. 复制规则：技能两处都有；命令只进 codeagent；缓存垃圾不带过去；重装不留旧文件
3. 真技能形状：dws-pipeline-analyzer 装完正好是 dsh 的发现形状

运行:
    pytest tests/test_install.py -v
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from install import collect_requirements, copy_skill, install_files, install_targets, scan_skills


def _fake_repo(tmp_path: Path) -> Path:
    """最小仓库：一个 skill（带缓存垃圾）+ 一个斜杠命令"""
    repo = tmp_path / "repo"
    skill = repo / "demo-skill"
    (skill / "references" / "__pycache__").mkdir(parents=True)
    (skill / "references" / ".pytest_cache").mkdir()
    (skill / "SKILL.md").write_text("---\nname: demo-skill\ndescription: demo\n---\n", encoding="utf-8")
    (skill / "references" / "engine.py").write_text("x = 1\n", encoding="utf-8")
    (skill / "references" / "__pycache__" / "engine.cpython-312.pyc").write_bytes(b"junk")
    (skill / "references" / ".pytest_cache" / "CACHEDIR.TAG").write_text("", encoding="utf-8")
    (repo / "commands").mkdir()
    (repo / "commands" / "analyze.md").write_text("# /analyze\n", encoding="utf-8")
    return repo


class TestTargets:
    """两个目标各落到哪：技能目录一对，命令目录只有 codeagent"""

    def test_global(self, tmp_path):
        home = tmp_path / "home"

        codeagent, dsh = install_targets("global", home=home)

        assert codeagent["skills"] == home / ".config" / "opencode" / "skills"
        assert codeagent["commands"] == home / ".config" / "opencode" / "commands"
        assert dsh["skills"] == home / ".agents" / "skills"
        assert dsh["commands"] is None

    def test_local(self, tmp_path):
        cwd = tmp_path / "proj"

        codeagent, dsh = install_targets("local", cwd=cwd)

        assert codeagent["skills"] == cwd / ".opencode" / "skills"
        assert dsh["skills"] == cwd / ".agents" / "skills"

    def test_dsh_agents_home_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DSH_AGENTS_HOME", str(tmp_path / "elsewhere"))

        _, dsh = install_targets("global", home=tmp_path / "home")

        assert dsh["skills"] == tmp_path / "elsewhere" / "skills"


class TestInstallFiles:

    def test_skill_in_both_targets(self, tmp_path):
        repo = _fake_repo(tmp_path)
        targets = install_targets("global", home=tmp_path / "home")

        install_files(repo, ["demo-skill"], targets)

        for target in targets:
            assert (target["skills"] / "demo-skill" / "SKILL.md").exists()
            assert (target["skills"] / "demo-skill" / "references" / "engine.py").exists()

    def test_commands_only_in_codeagent(self, tmp_path):
        repo = _fake_repo(tmp_path)
        targets = install_targets("global", home=tmp_path / "home")
        codeagent, dsh = targets

        install_files(repo, ["demo-skill"], targets)

        assert (codeagent["commands"] / "analyze.md").exists()
        assert not (dsh["skills"].parent / "commands").exists()

    def test_caches_not_copied(self, tmp_path):
        repo = _fake_repo(tmp_path)
        dst = tmp_path / "dst" / "demo-skill"

        copy_skill(repo / "demo-skill", dst)

        assert (dst / "SKILL.md").exists()
        assert not (dst / "references" / "__pycache__").exists()
        assert not (dst / "references" / ".pytest_cache").exists()

    def test_reinstall_leaves_no_stale_files(self, tmp_path):
        repo = _fake_repo(tmp_path)
        targets = install_targets("global", home=tmp_path / "home")
        stale = targets[1]["skills"] / "demo-skill" / "references" / "old.py"
        install_files(repo, ["demo-skill"], targets)
        stale.write_text("x = 2\n", encoding="utf-8")

        install_files(repo, ["demo-skill"], targets)

        assert not stale.exists()


class TestRealSkillShape:
    """真技能装完的形状要正好是 dsh 的发现规则：<根>/<name>/SKILL.md"""

    def test_dws_pipeline_analyzer(self, tmp_path):
        targets = install_targets("global", home=tmp_path / "home")

        install_files(PROJECT_ROOT, ["dws-pipeline-analyzer"], targets)

        for target in targets:
            skill_dir = target["skills"] / "dws-pipeline-analyzer"
            assert (skill_dir / "SKILL.md").exists()
            assert (skill_dir / "run.py").exists()
            front = (skill_dir / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            assert "name: dws-pipeline-analyzer" in front

    def test_dws_asset_ontology_is_discovered_and_installed_alongside(self, tmp_path):
        """第二个技能（资产本体）不用改安装器：按目录自动发现、装到同样两处、不额外带依赖。"""
        assert "dws-asset-ontology" in scan_skills(PROJECT_ROOT)
        targets = install_targets("global", home=tmp_path / "home")

        install_files(PROJECT_ROOT, scan_skills(PROJECT_ROOT), targets)

        assert [s["name"] for s in targets] == ["codeagent", "dsh"]
        for target in targets:
            skill_dir = target["skills"] / "dws-asset-ontology"
            assert (skill_dir / "SKILL.md").exists()
            assert (skill_dir / "run.py").exists()
            assert (skill_dir / "references" / "ontology.py").exists()
            front = (skill_dir / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            assert "name: dws-asset-ontology" in front
        # 本体技能零第三方依赖：合并后的依赖清单不会因为多了它而变长
        assert collect_requirements(PROJECT_ROOT, scan_skills(PROJECT_ROOT)) == collect_requirements(
            PROJECT_ROOT, ["dws-pipeline-analyzer"])

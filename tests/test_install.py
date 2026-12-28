"""安装器契约（install.py）。

背景：opencode(codeagent) 已彻底下线（2026-12-28），安装器只装 dsh(DeepSeek Harness)
一处——技能进 <agentsHome>/skills/ 下的 <name>/SKILL.md，依赖环境进本工具自己的
~/.analyzer-agent/venv。dsh 装错目录就看不到技能，所以把目录解析与复制规则锁在这里。
不碰 venv / pip（那两步要联网）。

覆盖：
1. 目录解析：全局 / 项目级落到哪；DSH_AGENTS_HOME 改 dsh 根；不再碰 opencode 的目录
2. 复制规则：缓存垃圾不带过去；重装不留旧文件；斜杠命令不装
3. 真技能形状：仓库里每个技能目录都装成 <name>/SKILL.md，目录名与 frontmatter 名一致且是 kebab-case

运行:
    pytest tests/test_install.py -v
"""

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from install import (collect_requirements, copy_skill, dsh_skills_dir, install_files, scan_skills,
                     venv_path)

ALL_SKILLS = {"dws-pipeline-analyzer", "dws-asset-ontology", "dws-object-ontology"}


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


class TestDirs:
    """装到哪：技能进 dsh 的技能目录，依赖环境进本工具自己的数据目录"""

    def test_global(self, tmp_path):
        home = tmp_path / "home"

        assert dsh_skills_dir("global", home=home) == home / ".agents" / "skills"
        assert venv_path(home) == home / ".analyzer-agent" / "venv"

    def test_local(self, tmp_path):
        cwd = tmp_path / "proj"

        assert dsh_skills_dir("local", cwd=cwd) == cwd / ".agents" / "skills"

    def test_dsh_agents_home_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DSH_AGENTS_HOME", str(tmp_path / "elsewhere"))

        assert dsh_skills_dir("global", home=tmp_path / "home") == tmp_path / "elsewhere" / "skills"

    def test_nothing_under_retired_opencode_dirs(self, tmp_path, monkeypatch):
        """opencode 已下线：全局和项目级都不该再往它的目录里写东西"""
        monkeypatch.delenv("DSH_AGENTS_HOME", raising=False)
        home, cwd = tmp_path / "home", tmp_path / "proj"

        for path in (dsh_skills_dir("global", home=home), dsh_skills_dir("local", cwd=cwd),
                     venv_path(home)):
            assert not any("opencode" in part or part == ".config" for part in path.parts), path


class TestInstallFiles:

    def test_skill_installed(self, tmp_path):
        repo = _fake_repo(tmp_path)
        skills_dir = tmp_path / "skills"

        install_files(repo, ["demo-skill"], skills_dir)

        assert (skills_dir / "demo-skill" / "SKILL.md").exists()
        assert (skills_dir / "demo-skill" / "references" / "engine.py").exists()

    def test_slash_commands_not_installed(self, tmp_path):
        repo = _fake_repo(tmp_path)
        skills_dir = tmp_path / "skills"

        install_files(repo, ["demo-skill"], skills_dir)

        assert not list(skills_dir.rglob("analyze.md"))

    def test_caches_not_copied(self, tmp_path):
        repo = _fake_repo(tmp_path)
        dst = tmp_path / "dst" / "demo-skill"

        copy_skill(repo / "demo-skill", dst)

        assert (dst / "SKILL.md").exists()
        assert not (dst / "references" / "__pycache__").exists()
        assert not (dst / "references" / ".pytest_cache").exists()

    def test_reinstall_leaves_no_stale_files(self, tmp_path):
        repo = _fake_repo(tmp_path)
        skills_dir = tmp_path / "skills"
        stale = skills_dir / "demo-skill" / "references" / "old.py"
        install_files(repo, ["demo-skill"], skills_dir)
        stale.write_text("x = 2\n", encoding="utf-8")

        install_files(repo, ["demo-skill"], skills_dir)

        assert not stale.exists()


class TestRealSkillShape:
    """仓库里每个技能都按目录自动发现，装完正好是 dsh 的发现形状：<根>/<name>/SKILL.md"""

    def test_every_skill_is_discoverable_by_dsh(self, tmp_path):
        skills = scan_skills(PROJECT_ROOT)
        assert ALL_SKILLS <= set(skills)
        skills_dir = tmp_path / "skills"

        install_files(PROJECT_ROOT, skills, skills_dir)

        for s in skills:
            skill_dir = skills_dir / s
            assert (skill_dir / "SKILL.md").exists()
            assert (skill_dir / "run.py").exists()
            front = (skill_dir / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            assert f"name: {s}" in front                                   # 目录名 = frontmatter 名
            assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", s)             # dsh 要求 kebab-case

    def test_ontology_skills_add_no_dependencies(self):
        """两个本体技能零第三方依赖：依赖清单不会因为多了它们而变长"""
        assert collect_requirements(PROJECT_ROOT, scan_skills(PROJECT_ROOT)) == collect_requirements(
            PROJECT_ROOT, ["dws-pipeline-analyzer"])

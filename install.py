#!/usr/bin/env python3
"""DWS Skills 安装器 — 跨平台核心逻辑。

被 install.bat / install.sh 调用，也可直接执行：
    python install.py
    python install.py dws-pipeline-analyzer    # 只装指定 skill
    python install.py --local                   # 装到当前项目 .opencode/

技能一次装两处：codeagent(opencode) 技能目录 + dsh(DeepSeek Harness) 技能目录
（~/.agents/skills/，环境变量 DSH_AGENTS_HOME 可改）。斜杠命令只有 codeagent 有。
"""

import os
import sys
import shutil
import subprocess
from pathlib import Path


def find_python() -> str:
    """找到 Python 3.10+ 解释器"""
    candidates = []
    if os.name == "nt":
        candidates = ["py -3", "python", "python3"]
    else:
        candidates = ["python3", "python"]

    for cmd in candidates:
        parts = cmd.split()
        try:
            r = subprocess.run(
                parts + ["-c", "import sys; exit(0 if sys.version_info >= (3,10) else 1)"],
                capture_output=True,
            )
            if r.returncode == 0:
                return cmd
        except FileNotFoundError:
            continue
    return ""


def scan_skills(script_dir: Path) -> list[str]:
    """扫描所有含 SKILL.md 的目录"""
    skills = []
    for d in sorted(script_dir.iterdir()):
        if d.is_dir() and (d / "SKILL.md").exists():
            skills.append(d.name)
    return skills


def collect_requirements(script_dir: Path, skills: list[str]) -> list[str]:
    """汇总所有 skill 的 requirements.txt，去重"""
    reqs = set()
    for s in skills:
        req_file = script_dir / s / "requirements.txt"
        if req_file.exists():
            for line in req_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    reqs.add(line)
    return sorted(reqs)


def copy_skill(src: Path, dst: Path):
    """复制 skill 目录，排除 __pycache__/.venv/.git/.DS_Store/.pytest_cache"""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "__pycache__", ".venv", ".git", ".DS_Store", "*.pyc", ".pytest_cache"
    ))


def install_targets(mode: str, home: "Path | None" = None, cwd: "Path | None" = None) -> list[dict]:
    """同步安装的目标：codeagent 与 dsh 各一份技能；commands 只有 codeagent 有。

    dsh 从 <agentsHome>/skills/ 发现技能（默认 ~/.agents，DSH_AGENTS_HOME 可改），
    项目级是 <项目>/.agents/skills/。dsh 没有放 markdown 命令文件的机制，命令不装。
    """
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    if mode == "local":
        codeagent_dir = cwd / ".opencode"
        agents_dir = cwd / ".agents"
    else:
        codeagent_dir = home / ".config" / "opencode"
        agents_dir = Path(os.environ.get("DSH_AGENTS_HOME") or home / ".agents")
    return [
        {"name": "codeagent", "skills": codeagent_dir / "skills", "commands": codeagent_dir / "commands"},
        {"name": "dsh", "skills": agents_dir / "skills", "commands": None},
    ]


def install_files(script_dir: Path, skills: list[str], targets: list[dict]):
    """把 skill 复制到每个目标；带 commands 的目标再复制斜杠命令"""
    cmd_source = script_dir / "commands"
    for target in targets:
        skills_dir = target["skills"]
        skills_dir.mkdir(parents=True, exist_ok=True)
        for s in skills:
            copy_skill(script_dir / s, skills_dir / s)
            print(f"  [{target['name']}] skill: {s} → {skills_dir / s}")

        if target["commands"] is None:
            continue
        target["commands"].mkdir(parents=True, exist_ok=True)
        if cmd_source.exists():
            for cmd_file in cmd_source.glob("*.md"):
                shutil.copy2(cmd_file, target["commands"] / cmd_file.name)
                print(f"  [{target['name']}] 命令: {cmd_file.name}")


def main():
    script_dir = Path(__file__).resolve().parent

    # 解析参数
    skill_filter = ""
    mode = "global"
    for arg in sys.argv[1:]:
        if arg in ("-l", "--local"):
            mode = "local"
        elif arg in ("-h", "--help"):
            print(__doc__)
            return
        else:
            skill_filter = arg

    print("=" * 50)
    print("  DWS Skills 安装器")
    print("=" * 50)
    print()

    # ── 1. 扫描 skill ──
    print("[1/4] 扫描可用 skill...")
    all_skills = scan_skills(script_dir)
    if not all_skills:
        print("  未找到任何 skill（需要 SKILL.md 文件）")
        input("按回车退出...")
        sys.exit(1)

    if skill_filter:
        skills = [s for s in all_skills if skill_filter in s]
        if not skills:
            print(f"  未找到匹配 '{skill_filter}' 的 skill")
            print(f"  可用: {', '.join(all_skills)}")
            input("按回车退出...")
            sys.exit(1)
    else:
        skills = all_skills

    targets = install_targets(mode)
    print(f"  将安装 {len(skills)} 个 skill: {', '.join(skills)}")
    print("  模式: " + ("项目级" if mode == "local" else "全局") + "，同步安装到 "
          + " + ".join(str(t["skills"]) for t in targets))
    print()

    # ── 2. 检测 Python ──
    print("[2/4] 检测 Python...")
    python_cmd = find_python()
    if not python_cmd:
        print("  未找到 Python 3.10+")
        print()
        if os.name == "nt":
            print("  请安装: winget install Python.Python.3.12")
            print("  或: https://www.python.org/downloads/")
            print('  安装时勾选 "Add Python to PATH"')
        else:
            print("  macOS:  brew install python3")
            print("  Ubuntu: sudo apt install python3 python3-venv")
        input("按回车退出...")
        sys.exit(1)

    py_parts = python_cmd.split()
    ver = subprocess.run(py_parts + ["--version"], capture_output=True, text=True)
    print(f"  {python_cmd} ({ver.stdout.strip()})")
    print()

    # ── 3. venv + 依赖 ──
    # 注意：SKILL 运行时（run.py）用调用它的 python 解释器，不强制使用此 venv。
    # venv 供偏好隔离环境的用户使用；手工复制的用户只要系统 python 装好依赖即可
    # （run.py 启动时会自检依赖并友好提示安装）。
    print("[3/4] 创建虚拟环境 + 安装依赖...")
    # venv 沿用 codeagent 的配置目录（两处技能共用同一份依赖）
    config_dir = targets[0]["skills"].parent
    venv_dir = config_dir / "venv"
    if not venv_dir.exists():
        config_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(py_parts + ["-m", "venv", str(venv_dir)], check=True)

    if os.name == "nt":
        venv_py = venv_dir / "Scripts" / "python.exe"
    else:
        venv_py = venv_dir / "bin" / "python"

    reqs = collect_requirements(script_dir, skills)
    if reqs:
        subprocess.run([str(venv_py), "-m", "pip", "install", "--upgrade", "pip", "--quiet"],
                       capture_output=True)
        print(f"  安装依赖: {' '.join(reqs)}")
        r = subprocess.run([str(venv_py), "-m", "pip", "install"] + reqs + ["--quiet"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"  依赖安装失败: {r.stderr}")
            input("按回车退出...")
            sys.exit(1)
        print(f"  依赖安装完成")
    print()

    # ── 4. 复制 skill + 命令 ──
    print("[4/4] 安装 skill 文件...")
    install_files(script_dir, skills, targets)

    print()
    print("=" * 50)
    print("  安装完成！")
    print("=" * 50)
    print()
    print(f"Python 依赖: {' '.join(reqs) if reqs else '无'}")
    print("安装位置:")
    for target in targets:
        print(f"  {target['name']}: {target['skills']}")
    print()
    print("在 codeagent(opencode) 中使用:")
    print("  /analyze @execution_tasks.xlsx")
    print("在 dsh(DeepSeek Harness) 中使用（没有斜杠命令）:")
    print("  " + "、".join("/" + s for s in skills) + " 加上制品路径，或直接用自然语言说需求")
    print()

    if os.name == "nt":
        input("按回车退出...")


if __name__ == "__main__":
    main()

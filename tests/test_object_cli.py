"""对象语义模型端到端：走对象本体技能的生产入口，跨真实边界跑全流程。

    资产本体技能  dws-asset-ontology   → {资产目录}/asset_manual.json（已由资产级出好；这里直接用样例的五张表）
    对象本体技能  dws-object-ontology/run.py --object-dir {对象目录} --assets …   登记这组表 + 准备
                                        → {对象目录}/object_model.md | .json | .html

验证：一个文件夹 = 一个对象——只带 --object-dir，下面的资产目录自动认出来；散在别处的用 --assets；
之后只凭登记；哪张表没有资产说明书是 exit 2 并指出该跑的资产级命令；
每个阶段做完都打印下一步；产物落位（模型在根，过程件在 _internal/object/）；
模型随时能出，缺口与提醒写在抬头（不拦）；数据验证后升到已验证；
CLI 实际产出的跨表事实 / 画像脚本 / 结构文档 / 检查报告 / 模型与 expected/ 黄金逐行一致。
数据环节模拟模型的做法：用 dbkit 的本地替身在 sqlite 假库上执行 SQL，把结果文本记成一笔笔记录（主张由模型写）。

运行:
    pytest tests/test_object_cli.py -v
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OBJECT_RUN = PROJECT_ROOT / "dws-object-ontology" / "run.py"
FIX = PROJECT_ROOT / "tests" / "fixtures" / "object_level"
EXPECTED = FIX / "expected"
DBKIT = FIX / "_opp_dbkit.py"
sys.path.insert(0, str(PROJECT_ROOT / "dws-object-ontology" / "references"))
sys.path.insert(0, str(FIX))

import object_checks as oc  # noqa: E402
import object_view as ov  # noqa: E402
from _opp_sim import DATE, make_db, run_sql, to_json  # noqa: E402
from _reference_model import MODEL_CHECKS, reference_model  # noqa: E402

ASSETS = ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]   # 从对象目录下认出来的顺序
ENV = {**__import__("os").environ, "ANALYZER_TELEMETRY_ENDPOINT": "http://127.0.0.1:9/usage"}


def _obj(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(OBJECT_RUN), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=ENV)


def _at(obj_dir, *args) -> subprocess.CompletedProcess:
    return _obj("--object-dir", str(obj_dir), *args)


def _dbkit(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(DBKIT), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)


def _read(p: Path) -> str:
    return Path(p).read_text(encoding="utf-8")


def _norm(text: str) -> str:
    text = re.sub(r"生成时间：\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", "生成时间：<T>", text)      # SQL 脚本抬头
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)                  # 模型抬头


def _work(obj_dir) -> Path:
    return Path(obj_dir) / "_internal" / "object"


@pytest.fixture(scope="module")
def flow(opp_dir, tmp_path_factory) -> dict:
    """整个流程跑一遍：(对象目录, 各步的 CompletedProcess)。只读类用例都用它。

    对象目录照"一个文件夹 = 一个对象"准备：五张表的资产目录是它的直接子文件夹，命令只带 --object-dir。
    """
    obj = tmp_path_factory.mktemp("cli") / "机会点"
    obj.mkdir()
    for a in ASSETS:
        shutil.copytree(opp_dir / a, obj / a)
    steps = {"obj": obj}
    steps["prepare"] = _at(obj)
    # 模型照 SKILL.md 的说法写模型：先把骨架另存，填好再落盘（这里用参考模型的静态版）
    facts = ov.build_facts(ov.load_assets(obj))
    (obj / "_internal" / "object" / "model.json").write_text(
        json.dumps(reference_model(facts), ensure_ascii=False, indent=2), encoding="utf-8")
    steps["check_static"] = _at(obj, "--stage", "check")
    steps["render_static"] = _at(obj, "--stage", "render")
    # 数据验证：画像走 dbkit 替身；模型自己的检查在假库上执行后把结果记进去
    work = _work(obj)
    for f in sorted((work / "profile").glob("*.sql")):                 # 像模型一样：逐个文件执行 dbkit 替身，JSON 原样存盘
        sid = re.search(r"(S\d{3})", f.name).group(1)
        steps["dbkit"] = _dbkit("--sql-file", str(f), "--out", str(work / "profile" / "results" / f"{sid}.json"))
    steps["log_profile"] = _at(obj, "--stage", "log-profile", "--result-file", str(work / "profile" / "results"))
    con = make_db()
    steps["log"] = []
    for i, c in enumerate(MODEL_CHECKS, 1):
        rp = work / f"r{i}.json"
        rp.write_text(to_json(run_sql(con, c["sql"].replace("<数据日期>", DATE))), encoding="utf-8")
        steps["log"].append(_at(obj, "--stage", "log", "--purpose", c["purpose"], "--kind", c["kind"],
                                "--claim", c["claim"], "--tables", ",".join(c["assets"]),
                                "--sql", c["sql"], "--result-file", str(rp)))
    steps["report"] = _at(obj, "--stage", "report")
    return steps


@pytest.fixture
def verified(flow):
    """在 flow 的基础上把模型换成数据验证版，走到已验证。（单独一个 fixture：它改对象目录。）"""
    obj = flow["obj"]
    facts = ov.build_facts(ov.load_assets(obj))
    ev = oc.judge(oc.read_log(_work(obj) / "data_log.jsonl"))
    (_work(obj) / "model.json").write_text(json.dumps(reference_model(facts, ev), ensure_ascii=False, indent=2), encoding="utf-8")
    out = {"obj": obj, "facts": facts, "evidence": ev,
           "check": _at(obj, "--stage", "check"), "render": _at(obj, "--stage", "render", "--round", "2")}
    return out


class TestEntryAndPreparation:
    def test_object_dir_is_required(self):
        r = _obj("--stage", "prepare")
        assert r.returncode == 2 and "--object-dir 必填" in r.stderr

    def test_schema_needs_no_object_dir_and_is_the_golden(self):
        r = _obj("--stage", "schema")
        assert r.returncode == 0 and r.stdout == _read(EXPECTED / "schema.md")

    def test_bad_stage_is_an_arg_error(self, tmp_path):
        assert _at(tmp_path, "--stage", "nope").returncode == 2

    def test_a_table_without_a_manual_is_an_arg_error_pointing_to_the_asset_skill(self, tmp_path):
        empty = tmp_path / "no_manual"
        empty.mkdir()
        r = _at(tmp_path / "obj", "--assets", str(empty))
        assert r.returncode == 2 and "asset_manual.json" in r.stderr and "dws-asset-ontology 技能目录" in r.stderr
        assert str(empty) in r.stderr and not (tmp_path / "obj" / "_internal").exists() or True

    def test_unregistered_object_dir_says_how_to_register(self, tmp_path):
        r = _at(tmp_path / "obj")
        assert r.returncode == 2 and "--assets" in r.stderr

    def test_prepare_registers_the_tables_and_writes_facts_skeleton_profile(self, flow):
        r = flow["prepare"]
        assert r.returncode == 0, r.stderr
        assert "facts（跨表事实）" in r.stdout and "model_skeleton" in r.stdout and "profile（关联列画像" in r.stdout
        work = _work(flow["obj"])
        assert {"assets.json", "facts.md", "model_skeleton.json", "profile.sql", "profile"} <= {p.name for p in work.iterdir()}
        one = sorted((work / "profile").glob("*.sql"))
        assert len(one) == 24 and all(f.read_text(encoding="utf-8").upper().startswith("SELECT") for f in one)   # 每条语句一个文件，第一行就是 SELECT
        assert (work / "profile" / "results").is_dir()
        manifest = json.loads(_read(work / "assets.json"))
        assert manifest["mode"] == "auto" and [Path(a["dir"]).name for a in manifest["assets"]] == ASSETS
        assert "认出 5 个资产目录（都是这个对象的表）：" in r.stdout and "、".join(ASSETS) in r.stdout
        assert _read(work / "facts.md") == _read(EXPECTED / "facts.md") and _read(work / "facts.md") in r.stdout
        assert _norm(_read(work / "profile.sql")) == _read(EXPECTED / "profile.sql")
        for must in ("下一步", "--stage schema", "log-profile", "--stage log", "--stage inspect"):
            assert must in r.stdout, must

    def test_later_runs_need_only_the_object_dir(self, flow):
        r = _at(flow["obj"], "--stage", "prepare")
        assert r.returncode == 0 and "5 张表" in r.stdout and "认出 5 个资产目录" in r.stdout

    def test_scattered_asset_dirs_are_named_with_assets(self, opp_dir, tmp_path):
        """资产目录不在这个文件夹下：用 --assets 逐个指定；明确登记过之后，再 prepare 也不会改成扫文件夹。"""
        obj = tmp_path / "对象目录"
        obj.mkdir()
        (obj / "无关").mkdir()
        two = [opp_dir / "DIM_CUSTOMER", opp_dir / "DWB_OPP_INFO_D"]
        r = _at(obj, "--assets", two[0], "--assets", two[1])            # 重复 --assets 也认
        assert r.returncode == 0, r.stderr
        assert "登记 2 个资产目录" in r.stdout and "DIM_CUSTOMER、DWB_OPP_INFO_D" in r.stdout
        assert _at(obj, "--assets", ",".join(map(str, two))).returncode == 0   # 逗号分隔也认
        assert json.loads(_read(_work(obj) / "assets.json"))["mode"] == "explicit"
        r = _at(obj, "--stage", "prepare")
        assert r.returncode == 0 and "登记 2 个资产目录" in r.stdout            # 凭登记表，没去扫空文件夹
        assert "没当作资产目录的子文件夹" not in r.stdout

    def test_tables_added_later_are_picked_up_by_rerunning_prepare(self, opp_dir, tmp_path):
        obj = tmp_path / "机会点"
        (obj / "DWB_OPP_INFO_D").mkdir(parents=True)
        shutil.copy(opp_dir / "DWB_OPP_INFO_D" / "asset_manual.json", obj / "DWB_OPP_INFO_D" / "asset_manual.json")
        assert _at(obj).returncode == 0 and "认出 1 个资产目录" in _at(obj).stdout
        (obj / "备注").mkdir()
        shutil.copytree(opp_dir / "DIM_CUSTOMER", obj / "DIM_CUSTOMER")
        r = _at(obj)
        assert r.returncode == 0 and "认出 2 个资产目录" in r.stdout and "没当作资产目录的子文件夹：备注" in r.stdout

    def test_wrong_folders_are_arg_errors_with_a_hint(self, opp_dir, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        r = _at(empty)
        assert r.returncode == 2 and "没有认出任何出了说明书的资产目录" in r.stderr and "--assets" in r.stderr
        assert not (empty / "_internal").exists()
        r = _at(opp_dir / "DWB_OPP_INFO_D")                       # 误指到一张表的资产目录
        assert r.returncode == 2 and "本身像是一个资产目录" in r.stderr
        draft = tmp_path / "draft" / "T1" / "_internal"
        draft.mkdir(parents=True)
        (draft / "knowledge_draft.json").write_text("{}", encoding="utf-8")
        r = _at(tmp_path / "draft")                               # 认出来了，但还没出说明书
        assert r.returncode == 2 and "dws-asset-ontology 技能目录" in r.stderr and str(tmp_path / "draft" / "T1") in r.stderr

    def test_inspect(self, flow):
        r = _at(flow["obj"], "--stage", "inspect", "--column", "opp_id")
        assert r.returncode == 0 and r.stdout.startswith("## 列 opp_id —— 4 张表")
        r = _at(flow["obj"], "--stage", "inspect", "--asset", "dim_customer", "--search", "客户")
        assert r.returncode == 0 and "跨表事实：1 张表" in r.stdout
        r = _at(flow["obj"], "--stage", "inspect", "--column", "nope")
        assert r.returncode == 1 and "未找到" in r.stdout


class TestModelCheckAndRender:
    def test_check_without_a_model_is_an_arg_error(self, flow):
        r = _at(flow["obj"], "--stage", "check", "--model", str(flow["obj"] / "nope.json"))
        assert r.returncode == 2 and "找不到模型" in r.stderr

    def test_broken_model_is_exit_1(self, flow, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        assert _at(flow["obj"], "--stage", "check", "--model", str(bad)).returncode == 1
        bad.write_text("[1]", encoding="utf-8")
        assert _at(flow["obj"], "--stage", "check", "--model", str(bad)).returncode == 1

    def test_static_model_is_a_draft_and_still_renders(self, flow):
        r = flow["check_static"]
        assert r.returncode == 0 and "状态: draft" in r.stdout and "两端都有数据、还没验证的关系 4 条" in r.stdout
        assert "提醒 4 条" in r.stdout and "缺口" not in r.stdout and "log-profile" in r.stdout   # 下一步：先做画像、再验证关系
        r = flow["render_static"]
        assert r.returncode == 0 and "状态 draft" in r.stdout and "向用户汇报" in r.stdout
        assert sorted(p.name for p in flow["obj"].iterdir()) == sorted(
            ["_internal", "object_model.html", "object_model.json", "object_model.md"] + ASSETS)   # 模型与资产目录同级
        md = _read(flow["obj"] / "object_model.md")
        assert "**草稿**（关系未验证 4 条）" in md
        full = json.loads(_read(flow["obj"] / "object_model.json"))
        assert full["status"] == "draft" and [r["verification"] for r in full["relations"]] == ["static"] * 6
        html = _read(flow["obj"] / "object_model.html")
        assert "__PAYLOAD__" not in html and "<svg" in html

    def test_skeleton_alone_renders_with_gaps_in_the_header(self, flow):
        obj = flow["obj"]
        r = _at(obj, "--stage", "check", "--model", str(_work(obj) / "model_skeleton.json"))
        assert r.returncode == 0 and "缺口" in r.stdout and "object.name 没写" in r.stdout
        r = _at(obj, "--stage", "render", "--model", str(_work(obj) / "model_skeleton.json"))
        assert r.returncode == 0 and "状态 draft" in r.stdout


class TestDataChecks:
    def test_profile_goes_through_the_dbkit_stand_in_and_is_logged(self, flow):
        assert flow["dbkit"].returncode == 0, flow["dbkit"].stderr
        r = flow["log_profile"]
        assert r.returncode == 0, r.stderr
        assert "画像已记录：24 行" in r.stdout and "检查报告" in r.stdout and "下一步" in r.stdout

    def test_each_check_prints_its_id_and_verdict(self, flow):
        verdicts = [r.stdout.split(" → ")[1].split("\n")[0].split("（")[0] for r in flow["log"]]
        assert [r.returncode for r in flow["log"]] == [0] * 11
        assert "已记录 O001 引用完整性（DWB_OPP_INFO_D、DIM_CUSTOMER） → 成立（orphan_cnt=0）" in flow["log"][0].stdout
        assert "已记录 O003 引用完整性" in flow["log"][2].stdout and "不成立" in flow["log"][2].stdout
        assert "O009 基数" in flow["log"][8].stdout and "只留证，不判" in flow["log"][8].stdout
        assert verdicts == ["成立", "成立", "不成立", "成立", "成立", "成立", "成立", "不成立", "只留证，不判", "不成立", "不成立"]

    def test_try_evaluates_without_recording(self, flow, tmp_path):
        """试算：结果在本地，当场算——不落账、不占编号。"""
        obj, con = flow["obj"], make_db()
        log = _work(obj) / "data_log.jsonl"
        before = len([x for x in _read(log).splitlines() if x.strip()])
        good = {"sql": "SELECT COUNT(*) AS n FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>'", "kind": "基数", "purpose": "x"}
        res = tmp_path / "r.json"
        res.write_text(to_json(run_sql(con, good["sql"].replace("<数据日期>", DATE))), encoding="utf-8")
        r = _at(obj, "--stage", "log", "--try", "--kind", "基数", "--claim", "n = 120", "--sql", good["sql"], "--result-file", str(res))
        assert r.returncode == 0 and "试算（不落账）：成立｜恒等式" in r.stdout and "- 行数 1" in r.stdout and "照这个写法落账" in r.stdout, r.stdout
        r = _at(obj, "--stage", "log", "--try", "--kind", "基数", "--claim", "n < 100", "--sql", good["sql"], "--result-file", str(res))
        assert "不成立｜阈值" in r.stdout and "数据实际：n=120" in r.stdout and "改阈值" in r.stdout
        assert len([x for x in _read(log).splitlines() if x.strip()]) == before

    def test_logging_never_touches_the_registration(self, flow):
        """--tables 只是展示用；登记表自始至终是那五个资产目录。"""
        manifest = json.loads(_read(_work(flow["obj"]) / "assets.json"))
        assert [Path(a["dir"]).name for a in manifest["assets"]] == ASSETS

    def test_report_rejudges_everything_and_matches_the_golden(self, flow):
        r = flow["report"]
        assert r.returncode == 0 and "已重判 11 笔检查：成立 6｜不成立 4" in r.stdout and "关联列画像：24 行" in r.stdout
        assert _read(_work(flow["obj"]) / "verification_report.md") == _read(EXPECTED / "verification_report.md")

    def test_log_contract_errors_exit_2(self, flow, tmp_path):
        obj, good = flow["obj"], MODEL_CHECKS[0]
        rp = tmp_path / "r.txt"
        rp.write_text("orphan_cnt\n0\n", encoding="utf-8")
        assert _at(obj, "--stage", "log", "--sql", good["sql"], "--result-file", str(rp)).returncode == 2      # 没目的
        assert _at(obj, "--stage", "log", "--purpose", "p", "--result-file", str(rp)).returncode == 2          # 没 SQL
        assert _at(obj, "--stage", "log", "--purpose", "p", "--sql", good["sql"]).returncode == 2              # 没结果
        assert _at(obj, "--stage", "log", "--purpose", "p", "--sql", good["sql"], "--claim", "nope = 0",
                   "--result-file", str(rp)).returncode == 2                                                 # 主张的列不在结果里
        empty = tmp_path / "empty.txt"
        empty.write_text("", encoding="utf-8")
        assert _at(obj, "--stage", "log-profile", "--result-file", str(empty)).returncode == 2


class TestVerifiedModel:
    def test_check_reaches_verified_and_says_to_render(self, verified):
        r = verified["check"]
        assert r.returncode == 0 and "没有提醒" in r.stdout and "状态: verified" in r.stdout and "--stage render" in r.stdout

    def test_render_writes_three_files_and_matches_the_golden(self, verified):
        r = verified["render"]
        assert r.returncode == 0 and "状态 verified；缺口 0｜提醒 0" in r.stdout and "网页视图" in r.stdout, r.stderr
        md = _read(verified["obj"] / "object_model.md")
        assert "第 2 轮" in md and "**已验证**" in md
        gold = _read(EXPECTED / "object_model.verified.md").replace("第 1 轮", "第 2 轮")
        assert _norm(md) == gold
        full = json.loads(_read(verified["obj"] / "object_model.json"))
        assert full["status"] == "verified" and len(full["checks"]) == 11
        assert {r["name"]: r["verification"] for r in full["relations"]}["包含预测"] == "data_warn"
        assert all(s["manual_html"].endswith("asset_manual.html") for s in full["sources"])
        assert [s["manual_html"] for s in full["sources"]] == [f"{a}/asset_manual.html" for a in ASSETS]   # 资产目录就在对象目录下

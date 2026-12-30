"""对象语义模型（网）端到端：走对象本体技能的生产入口，跨真实边界跑全流程。

    资产本体技能  dws-asset-ontology   → {资产目录}/asset_manual.json（已由资产级出好；这里直接用样例的五张表）
    对象本体技能  dws-object-ontology/run.py --object-dir {网目录} …
        prepare（认出资产目录 + 跨表事实 + 骨架）→ inspect（一个老家一页，带预填的块）→ put（一块一块合并）→ check（提醒 + 按指向起草语句）
        → dbkit 执行 → log-profile（按编号记，每个指向一行）→ log（模型自己的检查，--try 先试算）→ report → render
                                        → {网目录}/object_model.json | .html（不出 Markdown，报告都打到屏幕）

验证：网目录下直接放着或隔一层业务文件夹的资产目录都自动认出来；散在别处的用 --assets；之后只凭登记；
哪个阶段缺什么是 exit 2 并指出路；每个阶段做完都打印下一步；产物落位（模型在根，过程件在 _internal/object/）；
一块一块 put 时同名对象替换；语句编号只增不减；结果没变不重复记、记结果时带的阈值主张生效；
模型随时能出，缺口与提醒写在抬头（不拦）；指向都验过、主表已验证后升到已验证；
CLI 实际产出的跨表事实（inspect 全文）/ 画像脚本 / 结构文档 / 检查报告与 expected/ 黄金逐行一致；过程件里没有一个 md。
数据环节模拟模型的做法：用 dbkit 的本地替身在 sqlite 假库上执行 SQL，把结果 JSON 原样存盘再记（主张由模型写）。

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
import object_model as om  # noqa: E402
import object_view as ov  # noqa: E402
from _opp_sim import DATE, make_db, run_sql, to_json  # noqa: E402
from _reference_model import MODEL_CHECKS, THRESHOLD_CLAIM, reference_blocks, reference_model  # noqa: E402

ASSETS = ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]   # 从网目录下认出来的顺序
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


def _put_blocks(obj_dir, model, tmp, tag) -> list:
    """像模型一样：一块一块写成文件、一块一块 put。"""
    out = []
    for i, block in enumerate(reference_blocks(model)):
        f = Path(tmp) / f"{tag}_{i}.json"
        f.write_text(json.dumps(block, ensure_ascii=False, indent=2), encoding="utf-8")
        out.append(_at(obj_dir, "--stage", "put", "--file", str(f)))
    return out


def _run_profile(obj_dir) -> list:
    """像模型一样：逐个文件执行 dbkit 替身，JSON 原样存盘。"""
    work = _work(obj_dir)
    out = []
    for f in sorted((work / "profile").glob("*.sql")):
        sid = re.search(r"(S\d{3})", f.name).group(1)
        out.append(_dbkit("--sql-file", str(f), "--out", str(work / "profile" / "results" / f"{sid}.json")))
    return out


@pytest.fixture(scope="module")
def flow(opp_dir, tmp_path_factory) -> dict:
    """整个流程跑一遍：(网目录, 各步的 CompletedProcess)。只读类用例都用它。

    网目录照"一个文件夹 = 一张网"准备：五张表的资产目录是它的直接子文件夹，命令只带 --object-dir。
    """
    tmp = tmp_path_factory.mktemp("cli")
    obj = tmp / "机会点"
    obj.mkdir()
    for a in ASSETS:
        shutil.copytree(opp_dir / a, obj / a)
    steps = {"obj": obj, "tmp": tmp}
    steps["prepare"] = _at(obj)
    steps["inspect"] = _at(obj, "--stage", "inspect", "--object", "cust_id")
    facts = ov.build_facts(ov.load_assets(obj))
    steps["put_static"] = _put_blocks(obj, reference_model(facts), tmp, "static")
    steps["check_static"] = _at(obj, "--stage", "check")
    steps["render_static"] = _at(obj, "--stage", "render")
    # 数据验证：指向检查走 dbkit 替身；看了结果，机会点那一条按阈值重记；再记模型自己的检查
    steps["dbkit"] = _run_profile(obj)
    work = _work(obj)
    steps["log_profile"] = _at(obj, "--stage", "log-profile", "--result-file", str(work / "profile" / "results"))
    steps["log_profile_again"] = _at(obj, "--stage", "log-profile", "--result-file", str(work / "profile" / "results"))
    steps["log_profile_threshold"] = _at(obj, "--stage", "log-profile", "--result-file", str(work / "profile" / "results" / "S001.json"),
                                         "--claim", THRESHOLD_CLAIM)
    con = make_db()
    steps["log"] = []
    for i, c in enumerate(MODEL_CHECKS, 1):
        rp = work / f"r{i}.json"
        rp.write_text(to_json(run_sql(con, c["sql"])), encoding="utf-8")
        steps["log"].append(_at(obj, "--stage", "log", "--purpose", c["purpose"], "--kind", c["kind"],
                                "--claim", c["claim"], "--tables", ",".join(c["assets"]),
                                "--sql", c["sql"], "--result-file", str(rp)))
    steps["report"] = _at(obj, "--stage", "report")
    return steps


@pytest.fixture
def verified(flow):
    """在 flow 的基础上把块换成数据验证版，走到已验证。（单独一个 fixture：它改网目录。）"""
    obj = flow["obj"]
    facts = ov.build_facts(ov.load_assets(obj))
    script = json.loads(_read(_work(obj) / "profile_script.json"))
    ev = oc.judge(oc.read_log(_work(obj) / "data_log.jsonl"), script=script)
    puts = _put_blocks(obj, reference_model(facts, ev), flow["tmp"], "data")
    return {"obj": obj, "facts": facts, "evidence": ev, "puts": puts,
            "check": _at(obj, "--stage", "check"), "render": _at(obj, "--stage", "render")}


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
        assert str(empty) in r.stderr and not (tmp_path / "obj" / "_internal").exists()

    def test_unregistered_net_dir_says_how_to_register(self, tmp_path):
        r = _at(tmp_path / "obj")
        assert r.returncode == 2 and "--assets" in r.stderr

    def test_prepare_registers_the_tables_and_writes_facts_and_skeleton(self, flow):
        r = flow["prepare"]
        assert r.returncode == 0, r.stderr
        work = _work(flow["obj"])
        assert {"assets.json", "model_skeleton.json"} <= {p.name for p in work.iterdir()}
        assert not list(work.rglob("*.md")), "过程件只有 JSON，不出 Markdown"
        assert "检查语句: " not in r.stdout                                 # 还没有模型：不出语句
        manifest = json.loads(_read(work / "assets.json"))
        assert manifest["mode"] == "auto" and manifest["schema_version"] == "2"
        assert [Path(a["dir"]).name for a in manifest["assets"]] == ASSETS
        assert "认出 5 个资产目录：DIM_CUSTOMER、DWB_OPP_APPROVAL_D、DWB_OPP_FCST_M、DWB_OPP_INFO_D、DWB_OPP_PLAN_D" in r.stdout
        assert "资产说明书：已验证 5 张" in r.stdout and "跨表事实概要：5 张表" in r.stdout and "| `cust_id` | DIM_CUSTOMER（客户） | 3 | 3 | verified |" in r.stdout
        assert "## 指向" not in r.stdout                                  # 全文走 --stage inspect，不刷屏
        assert _at(flow["obj"], "--stage", "inspect").stdout == _read(EXPECTED / "facts.txt")     # 跨表事实全文 = 黄金
        sk = json.loads(_read(work / "model_skeleton.json"))
        assert [o["name"] for o in sk["objects"]] == ["客户", "机会点", "机会点审批单"]
        for must in ("下一步", "--stage inspect --object", "--stage put --file", "--stage schema", "--stage check"):
            assert must in r.stdout, must

    def test_later_runs_need_only_the_net_dir(self, flow):
        r = _at(flow["obj"], "--stage", "prepare")
        assert r.returncode == 0 and "认出 5 个资产目录" in r.stdout

    def test_inspect_shows_one_home_per_page_with_the_prefilled_block(self, flow):
        r = flow["inspect"]
        assert r.returncode == 0 and r.stdout.startswith("## 指向 cust_id 的表 —— 老家 DIM_CUSTOMER.cust_id")
        assert "| DWB_OPP_INFO_D | `cust_id` | 客户ID | 关系 | 否 | DWB_OPP_INFO_D 的加工里关联过" in r.stdout
        assert "## 预填的块（复制出来改，`--stage put --file 块.json`）" in r.stdout and '"name": "客户"' in r.stdout
        r = _at(flow["obj"], "--stage", "inspect", "--object", "apply_no")
        assert "## 指向 apply_no 的表 —— 老家 DWB_OPP_APPROVAL_D.apply_no" in r.stdout
        r = _at(flow["obj"], "--stage", "inspect", "--asset", "dim_customer", "--search", "客户")
        assert r.returncode == 0 and "### DIM_CUSTOMER" in r.stdout
        r = _at(flow["obj"], "--stage", "inspect", "--column", "manager_id")
        assert r.returncode == 0 and "网里没有以它为键的表" in r.stdout
        r = _at(flow["obj"], "--stage", "inspect", "--object", "nope")
        assert r.returncode == 1 and "未找到老家" in r.stdout

    def test_after_put_inspect_shows_the_block_as_it_is_in_the_net(self, flow):
        r = _at(flow["obj"], "--stage", "inspect", "--object", "cust_id")
        assert "## 网里现在的这一块（要改就改好再 put）" in r.stdout and '"role": "建方案时的客户"' in r.stdout

    def test_scattered_asset_dirs_are_named_with_assets(self, opp_dir, tmp_path):
        """资产目录不在这个文件夹下：用 --assets 逐个指定；明确登记过之后，再 prepare 也不会改成扫文件夹。"""
        obj = tmp_path / "网目录"
        obj.mkdir()
        (obj / "无关").mkdir()
        two = [opp_dir / "DIM_CUSTOMER", opp_dir / "DWB_OPP_INFO_D"]
        r = _at(obj, "--assets", two[0], "--assets", two[1])            # 重复 --assets 也认
        assert r.returncode == 0, r.stderr
        assert "登记 2 个资产目录：DIM_CUSTOMER、DWB_OPP_INFO_D" in r.stdout
        assert _at(obj, "--assets", ",".join(map(str, two))).returncode == 0   # 逗号分隔也认
        assert json.loads(_read(_work(obj) / "assets.json"))["mode"] == "explicit"
        r = _at(obj, "--stage", "prepare")
        assert r.returncode == 0 and "登记 2 个资产目录" in r.stdout            # 凭登记表，没去扫空文件夹
        assert "没当作资产目录的子文件夹" not in r.stdout

    def test_asset_dirs_one_business_folder_deeper_are_picked_up(self, opp_dir, tmp_path):
        obj = tmp_path / "网"
        for folder, names in (("审批", ["DWB_OPP_APPROVAL_D"]), ("客户", ["DIM_CUSTOMER"])):
            for n in names:
                shutil.copytree(opp_dir / n, obj / folder / n)
        (obj / "备注").mkdir()
        r = _at(obj)
        assert r.returncode == 0 and "认出 2 个资产目录" in r.stdout and "没当作资产目录的子文件夹：备注" in r.stdout
        assert not (_work(obj) / "profile").exists() and not (_work(obj) / "model.json").exists()   # 还没有模型：不出语句
        (obj / "机会点" / "DWB_OPP_INFO_D").mkdir(parents=True)
        shutil.copytree(opp_dir / "DWB_OPP_INFO_D", obj / "机会点" / "DWB_OPP_INFO_D", dirs_exist_ok=True)
        assert "认出 3 个资产目录" in _at(obj).stdout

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


class TestPutAndCheck:
    def test_check_without_a_model_is_an_arg_error(self, opp_dir, tmp_path):
        obj = tmp_path / "obj"
        shutil.copytree(opp_dir / "DIM_CUSTOMER", obj / "DIM_CUSTOMER")
        assert _at(obj).returncode == 0
        r = _at(obj, "--stage", "check")
        assert r.returncode == 2 and "找不到模型" in r.stderr and "--stage put" in r.stderr
        assert _at(obj, "--stage", "log-profile", "--result-file", str(tmp_path)).returncode == 2 and "找不到模型" in \
            _at(obj, "--stage", "log-profile", "--result-file", str(tmp_path)).stderr

    def test_put_needs_a_well_formed_block(self, flow, tmp_path):
        obj = flow["obj"]
        r = _at(obj, "--stage", "put")
        assert r.returncode == 2 and "put 要带 --file" in r.stderr
        assert _at(obj, "--stage", "put", "--file", str(tmp_path / "nope.json")).returncode == 2
        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        assert _at(obj, "--stage", "put", "--file", str(bad)).returncode == 1
        bad.write_text("[1]", encoding="utf-8")
        assert _at(obj, "--stage", "put", "--file", str(bad)).returncode == 1
        bad.write_text(json.dumps({"objects": [{"name": "甲"}, {"name": "甲"}]}), encoding="utf-8")
        r = _at(obj, "--stage", "put", "--file", str(bad))
        assert r.returncode == 2 and "对象名重复" in r.stderr
        bad.write_text(json.dumps({"whatever": 1}), encoding="utf-8")
        assert _at(obj, "--stage", "put", "--file", str(bad)).returncode == 2

    def test_blocks_merge_one_by_one_and_check_drafts_the_statements(self, flow):
        puts = flow["put_static"]
        assert [r.returncode for r in puts] == [0] * 8
        assert "已合并进" in puts[0].stdout and "：对象 机会点（对象现有 1 个：机会点）" in puts[0].stdout
        assert "：对象 客户（对象现有 2 个：机会点、客户）" in puts[1].stdout and "actions 6 条；issues 0 条；notes 6 条" in puts[-2].stdout and "relations 9 条" in puts[-1].stdout
        model = json.loads(_read(_work(flow["obj"]) / "model.json"))
        assert [o["name"] for o in model["objects"]] == ["机会点", "客户", "审批单", "产品", "客户经理", "区域"]   # 照 put 的顺序
        r = flow["check_static"]
        assert r.returncode == 0 and "状态: draft（对象 6 个：已验证 0、草稿 3、未接入主表 3）" in r.stdout
        assert "  - 机会点：草稿（指向未验证 3 条）｜指向 3 条：通过 0、含告警 0、未通过 0、弱验证 0、未验证 3" in r.stdout
        assert "  - 产品：未接入主表（没有主表：不做指向检查；2 组指向可以两两对照（弱验证），还没跑）" in r.stdout
        assert "  - 区域：未接入主表（网里没有它的主表：不做指向检查" in r.stdout
        work = _work(flow["obj"])
        one = sorted((work / "profile").glob("*.sql"))
        assert [f.name for f in one] == ["01_S001.sql", "02_S002.sql", "03_S003.sql", "04_S004.sql", "05_S005.sql"] and all(f.read_text(encoding="utf-8").startswith("SELECT") for f in one)
        assert "检查语句: " in r.stdout and "还没跑的：S001、S002、S003、S004、S005" in r.stdout and "<数据日期>" not in "".join(f.read_text(encoding="utf-8") for f in one)
        assert "log-profile" in r.stdout and "all(match_rate >= 0.99)" in r.stdout and "--stage render" in r.stdout
        assert _norm(_read(work / "profile.sql")) == _read(EXPECTED / "profile.sql")

    def test_putting_the_same_block_again_keeps_statement_ids(self, flow, tmp_path):
        """同一块再 put 一次：对象原地替换，语句编号不变、结果不用重跑。"""
        obj = flow["obj"]
        model = json.loads(_read(_work(obj) / "model.json"))
        f = tmp_path / "again.json"
        f.write_text(json.dumps({"object": model["objects"][0]}, ensure_ascii=False), encoding="utf-8")
        r = _at(obj, "--stage", "put", "--file", str(f))
        assert r.returncode == 0 and [o["id"] for o in json.loads(_read(_work(obj) / "profile_script.json"))["statements"]] == ["S001", "S002", "S003", "S004", "S005"]
        assert [o["name"] for o in json.loads(_read(_work(obj) / "model.json"))["objects"]] == [o["name"] for o in model["objects"]]

    def test_drop_removes_a_block_and_ids_are_not_reused(self, flow, tmp_path):
        """--stage drop --object 名：删掉那块、自动 check；删掉的语句编号不给别的用。"""
        obj = flow["obj"]
        before = json.loads(_read(_work(obj) / "model.json"))
        r = _at(obj, "--stage", "drop")
        assert r.returncode == 2 and "--object 对象名" in r.stderr
        r = _at(obj, "--stage", "drop", "--object", "不存在")
        assert r.returncode == 1 and "网里没有对象「不存在」" in r.stderr
        r = _at(obj, "--stage", "drop", "--object", "区域")
        assert r.returncode == 0 and "已删对象「区域」（它圈着的 0 张表" in r.stdout and "状态:" in r.stdout, r.stdout + r.stderr
        after = json.loads(_read(_work(obj) / "model.json"))
        assert [o["name"] for o in after["objects"]] == [n for n in (o["name"] for o in before["objects"]) if n != "区域"]
        r = _at(obj, "--stage", "drop", "--action", "直接创建")
        assert r.returncode == 0 and "已删动作「直接创建」" in r.stdout
        assert "直接创建" not in [a["name"] for a in json.loads(_read(_work(obj) / "model.json"))["actions"]]
        # 删掉的对象重新 put 回来：编号另起，不沿用
        block = next(o for o in before["objects"] if o["name"] == "区域")
        f = tmp_path / "region.json"
        f.write_text(json.dumps({"object": block}, ensure_ascii=False), encoding="utf-8")
        assert _at(obj, "--stage", "put", "--file", str(f)).returncode == 0

    def test_static_model_is_a_draft_and_still_renders(self, flow):
        r = flow["render_static"]
        assert r.returncode == 0 and "状态 draft" in r.stdout and "向用户汇报" in r.stdout
        assert sorted(p.name for p in flow["obj"].iterdir()) == sorted(["_internal", "object_model.html", "object_model.json"] + ASSETS)
        full = json.loads(_read(flow["obj"] / "object_model.json"))
        assert full["status"] == "draft" and len(full["nodes"]) == 5 and len(full["edges"]) == 7
        assert sum(1 for o in full["objects"] if o["status"] == "draft") == 3                 # 对象未验证 3 个
        assert full["coverage"]["pointer_states"] == {"data": 0, "data_ok": 0, "data_warn": 0, "refuted": 0, "unchecked": 7, "weak": 0, "weak_warn": 0, "static": 5}
        assert len(full["links"]) == 12 and len(full["virtual_nodes"]) == 3
        html = _read(flow["obj"] / "object_model.html")
        assert "__PAYLOAD__" not in html and "const DATA = JSON.parse" in html

    def test_skeleton_blocks_alone_render_with_the_home_unassigned(self, flow, tmp_path):
        """只把骨架预填的三块原样放进去：方案、预测两张表没归属——缺口写在抬头，照样能出。"""
        obj = tmp_path / "skeleton"
        for a in ASSETS:
            shutil.copytree(flow["obj"] / a, obj / a)
        assert _at(obj).returncode == 0
        sk = json.loads(_read(_work(obj) / "model_skeleton.json"))
        for o in sk["objects"]:
            f = tmp_path / f"sk_{o['name']}.json"
            f.write_text(json.dumps({"object": o}, ensure_ascii=False), encoding="utf-8")
            assert _at(obj, "--stage", "put", "--file", str(f)).returncode == 0
        r = _at(obj, "--stage", "check")
        assert "缺口 2 条" in r.stdout and "表 DWB_OPP_PLAN_D 没有归属" in r.stdout and "表 DWB_OPP_FCST_M 没有归属" in r.stdout
        assert _at(obj, "--stage", "render").returncode == 0 and "状态 draft" in _at(obj, "--stage", "render").stdout


class TestDataChecks:
    def test_profile_goes_through_the_dbkit_stand_in_and_is_logged_per_statement(self, flow):
        assert [r.returncode for r in flow["dbkit"]] == [0] * 5, [r.stderr for r in flow["dbkit"]]
        r = flow["log_profile"]
        assert r.returncode == 0, r.stderr
        assert "已记下 5 条语句的结果：S001、S002、S003、S004、S005（指向检查 7 行、弱验证 4 行）" in r.stdout
        assert "  S001 指向「机会点」的列都能在主表 DWB_OPP_INFO_D 里找到吗（每组指向一行；按 列 = 主表的 to 列 关联）：3 行——全部匹配 2｜阈值内 0｜没对上 1" in r.stdout
        assert "    - DWB_OPP_FCST_M.opp_id：非空 663、在主表找到 660、匹配率 99.6%" in r.stdout
        assert "  S004 指向「产品」的列两两对照：装的是同一批标识吗（每对一行）——没有主表，只能这样弱验证：2 行——对得上 2｜对不上 0" in r.stdout
        assert "没对上的指向要有下文" in r.stdout and "--claim" in r.stdout and "检查报告" in r.stdout
        r = flow["log_profile_again"]
        assert r.returncode == 0 and "结果没变（5 条语句记过了），没有重复记" in r.stdout
        r = flow["log_profile_threshold"]
        assert r.returncode == 0 and "已记下 1 条语句的结果：S001" in r.stdout
        assert "3 行——全部匹配 2｜阈值内 1｜没对上 0" in r.stdout

    def test_each_check_prints_its_id_and_verdict(self, flow):
        verdicts = [r.stdout.split(" → ")[1].split("\n")[0].split("（")[0] for r in flow["log"]]
        assert [r.returncode for r in flow["log"]] == [0] * 7
        assert "已记录 O006 引用完整性（DWB_OPP_FCST_M、DWB_OPP_INFO_D） → 成立（orphan_rate=0.0045）" in flow["log"][0].stdout
        assert "已记录 O009 冗余一致性" in flow["log"][3].stdout and "不成立" in flow["log"][3].stdout
        assert "O010 基数" in flow["log"][4].stdout and "只留证，不判" in flow["log"][4].stdout
        assert verdicts == ["成立", "成立", "成立", "不成立", "只留证，不判", "不成立", "不成立"]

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
        manifest = json.loads(_read(_work(flow["obj"]) / "assets.json"))
        assert [Path(a["dir"]).name for a in manifest["assets"]] == ASSETS and manifest["mode"] == "auto"

    def test_report_rejudges_everything_and_matches_the_golden(self, flow):
        r = flow["report"]
        assert r.returncode == 0 and "已重判 12 笔检查：成立 8｜不成立 3｜其余只留证或判不了" in r.stdout and "指向检查：7 行、弱验证：4 行" in r.stdout
        assert r.stdout.endswith(_read(EXPECTED / "verification_report.txt"))          # 报告打到屏幕，不落文件
        assert not (_work(flow["obj"]) / "verification_report.md").exists()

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
        nameless = tmp_path / "results"
        nameless.mkdir()
        shutil.copy(tmp_path / "r.txt", nameless / "x.json")
        r = _at(obj, "--stage", "log-profile", "--result-file", str(nameless))
        assert r.returncode == 2 and "按语句编号命名" in r.stderr


class TestVerifiedModel:
    def test_check_reaches_verified_and_says_to_render(self, verified):
        assert [r.returncode for r in verified["puts"]] == [0] * 8
        r = verified["check"]
        assert r.returncode == 0 and "没有提醒" in r.stdout and "状态: verified（没有缺口；有主表的对象都已验证）" in r.stdout
        assert "  - 机会点：已验证｜指向 3 条：通过 3（其中阈值内 1）、含告警 0、未通过 0、弱验证 0、未验证 0" in r.stdout
        assert "  - 产品：未接入主表（没有主表（没做过资产分析的维度）：不做指向检查；2 组指向两两对照都对得上（弱验证））" in r.stdout
        assert "都记过了" in r.stdout and "--stage render" in r.stdout

    def test_render_writes_json_and_html_only(self, verified):
        r = verified["render"]
        assert r.returncode == 0 and "状态 verified；缺口 0｜提醒 0" in r.stdout and "网页视图" in r.stdout, r.stderr
        assert sorted(p.name for p in verified["obj"].iterdir() if p.is_file()) == ["object_model.html", "object_model.json"]
        html = _read(verified["obj"] / "object_model.html")
        assert "__PAYLOAD__" not in html and "const DATA = JSON.parse" in html
        full = json.loads(_read(verified["obj"] / "object_model.json"))
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload["model"]["objects"] == full["objects"] and payload["model"]["edges"] == full["edges"]   # HTML 只从 JSON 渲染
        assert full["status"] == "verified" and len(full["checks"]) == 12
        assert {o["name"]: o["status"] for o in full["objects"]} == {"机会点": "verified", "客户": "verified", "审批单": "verified",
                                                                    "产品": "dangling", "客户经理": "dangling", "区域": "dangling"}
        assert [n["manual_html"] for n in full["nodes"]] == [f"{a}/asset_manual.html" for a in ASSETS]   # 资产目录就在网目录下

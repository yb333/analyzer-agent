"""对象级的「读」（object_view，对象本体技能 dws-object-ontology）测试。

对象级只读各表的资产说明书（资产本体技能的交付物），不读知识草稿、不解析 SQL；这里做的全是「拼」：
    对象文件夹   一个文件夹 = 一个对象：只给对象目录，下面的资产目录自动认出来并登记；新加的表下次 prepare 带上；
                散在别处的用 --assets 逐个指定（明确登记过就不再扫）；空文件夹 / 误指到资产目录都有提示
    登记与读取   哪张表没有说明书是参数错误并指出路
    跨表事实     主体分组、同名列（每处是否在粒度键里、物理来源）、跨表同源列、加工里已关联的
    只拼不判     事实里没有关系名、类型、基数——那些是模型的判断
运行:
    pytest tests/test_object_view.py -v
"""

import copy
import json
import shutil
from pathlib import Path

import pytest

import object_view as ov

ASSETS = ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]


def _dirs(root):
    return [root / a for a in ASSETS]


@pytest.fixture(scope="module")
def facts(opp_dir, tmp_path_factory):
    root = tmp_path_factory.mktemp("obj")
    return root, ov.build_facts(ov.load_assets(root, dirs=_dirs(opp_dir)))


class TestManifestAndLoading:
    def test_first_run_registers_the_assets_and_later_runs_need_only_the_object_dir(self, facts, opp_dir):
        root, f = facts
        manifest = json.loads(ov.manifest_path_of(root).read_text(encoding="utf-8"))
        assert manifest["schema_version"] == "1" and [a["dir"] for a in manifest["assets"]] == [str(d) for d in _dirs(opp_dir)]
        assert [a["name"] for a in f["assets"]] == ASSETS                      # 表名以说明书里的 asset 为准
        again = ov.load_assets(root)
        assert [a["name"] for a in again] == ASSETS

    def test_missing_manual_is_an_arg_error_that_points_to_the_asset_skill(self, opp_dir, tmp_path):
        empty = tmp_path / "no_manual"
        empty.mkdir()
        with pytest.raises(ov.ManualError, match="dws-asset-ontology 技能目录") as e:
            ov.load_assets(tmp_path / "obj", dirs=[empty])
        assert str(empty) in str(e.value)

    def test_unregistered_object_dir_says_how_to_register(self, tmp_path):
        with pytest.raises(ov.ManualError, match="--assets"):
            ov.load_assets(tmp_path / "obj")


class TestTheObjectFolderIsTheObject:
    """对象级在资产级的上一层：放着几张表的资产目录的那个文件夹就是对象目录，只给它，下面的资产目录自动认出来。"""

    @pytest.fixture
    def obj(self, opp_dir, tmp_path):
        obj = tmp_path / "机会点"
        for a in ASSETS:
            shutil.copytree(opp_dir / a, obj / a)
        return obj

    def test_asset_dirs_under_the_object_dir_are_discovered_and_registered(self, opp_dir, obj):
        (obj / "备注").mkdir()                                  # 不相干的子文件夹
        (obj / "DWB_ONLY_DRAFT_D" / "_internal").mkdir(parents=True)            # 只有 /analyze 的草稿、还没出说明书
        (obj / "DWB_ONLY_DRAFT_D" / "_internal" / "knowledge_draft.json").write_text("{}", encoding="utf-8")
        found, skipped, pending = ov.discover_asset_dirs(obj)
        assert [d.name for d in found] == ASSETS and [d.name for d in skipped] == ["备注"] and [d.name for d in pending] == ["DWB_ONLY_DRAFT_D"]
        assert [d.name for d in ov.pending_asset_dirs(obj)] == ["DWB_ONLY_DRAFT_D"] and "--asset-dir" in ov.asset_skill_command(pending[0])
        assert [a["name"] for a in ov.load_assets(obj, discover=True)] == ASSETS       # 没出说明书的不算资产、不登记
        manifest = json.loads(ov.manifest_path_of(obj).read_text(encoding="utf-8"))
        assert manifest["mode"] == "auto" and [Path(d["dir"]).name for d in manifest["assets"]] == ASSETS
        assert ov.load_assets(obj)[0]["dir"] == str((obj / ASSETS[0]).resolve())     # 之后凭登记表，不再扫
        (obj / "DWB_ONLY_DRAFT_D" / "asset_manual.json").write_text(json.dumps({"asset": "DWB_ONLY_DRAFT_D", "status": "draft"}), encoding="utf-8")
        assert [a["name"] for a in ov.load_assets(obj, discover=True)] == sorted(ASSETS + ["DWB_ONLY_DRAFT_D"])   # 出了说明书才算

    def test_a_table_added_later_is_picked_up_by_the_next_prepare(self, opp_dir, obj):
        assert len(ov.load_assets(obj, discover=True)) == 5
        shutil.copytree(opp_dir / "DIM_CUSTOMER", obj / "DWB_EXTRA_D")
        (obj / "DWB_EXTRA_D" / "asset_manual.json").write_text(json.dumps({"asset": "DWB_EXTRA_D", "status": "draft"}), encoding="utf-8")
        assert len(ov.load_assets(obj)) == 5                          # 凭登记表：还没重新认
        assert [a["name"] for a in ov.load_assets(obj, discover=True)] == sorted(ASSETS + ["DWB_EXTRA_D"])   # 按文件夹名排

    def test_explicit_assets_win_over_discovery_and_are_kept(self, opp_dir, obj, tmp_path):
        scattered = tmp_path / "散落"
        scattered.mkdir()
        shutil.copytree(opp_dir / "DIM_CUSTOMER", scattered / "DIM_CUSTOMER")
        empty = tmp_path / "空对象目录"
        empty.mkdir()
        assert len(ov.load_assets(empty, dirs=[scattered / "DIM_CUSTOMER"])) == 1
        dirs, mode, _ = ov.registered_assets(empty, discover=True)
        assert mode == "explicit" and [Path(d).name for d in dirs] == ["DIM_CUSTOMER"]   # 明确登记过，就不再扫
        shutil.rmtree(obj / "DIM_CUSTOMER")
        assert len(ov.load_assets(obj, dirs=[scattered / "DIM_CUSTOMER"])) == 1        # 改用 --assets 就按指定的重新登记
        assert ov.load_assets(obj)[0]["dir"] == str((scattered / "DIM_CUSTOMER").resolve())

    def test_errors_say_what_to_do(self, opp_dir, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        with pytest.raises(ov.ManualError, match="没有认出任何出了说明书的资产目录.*--assets"):
            ov.load_assets(empty, discover=True)
        assert not ov.manifest_path_of(empty).exists()                                   # 认不出就不留登记
        with pytest.raises(ov.ManualError, match="本身像是一个资产目录"):
            ov.load_assets(opp_dir / "DIM_CUSTOMER", discover=True)
        draft_only = tmp_path / "draft_only"
        (draft_only / "T1" / "_internal").mkdir(parents=True)
        (draft_only / "T1" / "_internal" / "knowledge_draft.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ov.ManualError, match=r"(?s)还没出说明书，先跑.*dws-asset-ontology 技能目录.*--asset-dir.*T1"):   # 只有草稿：不算资产，告诉它先去出说明书
            ov.load_assets(draft_only, discover=True)
        assert not ov.manifest_path_of(draft_only).exists()                               # 没出说明书的不登记

    def test_broken_manual_is_an_arg_error(self, opp_dir, tmp_path):
        bad = tmp_path / "bad"
        bad.mkdir()
        (bad / "asset_manual.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(ov.ManualError, match="不是合法 JSON"):
            ov.load_assets(tmp_path / "obj", dirs=[bad])
        (bad / "asset_manual.json").write_text("[1, 2]", encoding="utf-8")
        with pytest.raises(ov.ManualError, match="最外层必须是 JSON 对象"):
            ov.load_manual(bad)


class TestFacts:
    def test_each_asset_record_is_selected_from_its_manual(self, facts):
        _, f = facts
        plan = next(a for a in f["assets"] if a["name"] == "DWB_OPP_PLAN_D")
        assert plan["subject"] == "机会点方案" and plan["one_sentence"].startswith("这是关于「机会点方案」") and plan["status"] == "verified"
        assert plan["grain"] == ["plan_id", "data_date"] and plan["table"] == "dws.dwb_opp_plan_d"
        assert plan["partition_columns"] == ["data_date"] and plan["source_tables"] == ["ods.ods_opp_info", "ods.ods_opp_plan"]
        assert [g["id"] for g in plan["groups"]] == ["P01", "P02", "P03", "P04", "P05", "P06", "P07"]
        assert plan["must_filters"] == [{"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期",
                                         "fields": ["data_date"]}]
        opp = next(c for c in plan["columns"] if c["name"] == "opp_id")
        assert (opp["id"], opp["group"], opp["role"], opp["in_grain"], opp["origin"]) == (
            "F002", "P05", "relation", False, [{"table": "ods.ods_opp_plan", "field": "opp_id"}])
        assert plan["enums"][0]["column"] == "plan_status_name" and plan["notes"] == {"gaps": 0, "reminders": 0}

    def test_subjects_and_shared_names(self, facts):
        _, f = facts
        assert {s["subject"]: s["assets"] for s in f["subjects"]} == {
            "客户": ["DIM_CUSTOMER"], "机会点": ["DWB_OPP_INFO_D"], "机会点审批单": ["DWB_OPP_APPROVAL_D"],
            "机会点预测": ["DWB_OPP_FCST_M"], "机会点方案": ["DWB_OPP_PLAN_D"]}
        shared = {s["name"]: s for s in f["shared_names"]}
        assert set(shared) == {"cust_id", "data_date", "opp_id", "apply_no", "cust_name", "manager_id", "opp_name", "prod_code"}
        opp_id = shared["opp_id"]
        assert [p["asset"] for p in opp_id["places"]] == ASSETS[1:] and opp_id["same_origin"] is False
        assert {p["asset"]: p["in_grain"] for p in opp_id["places"]} == {
            "DWB_OPP_APPROVAL_D": False, "DWB_OPP_FCST_M": True, "DWB_OPP_INFO_D": True, "DWB_OPP_PLAN_D": False}
        assert shared["cust_id"]["same_origin"] is False            # 方案表的客户号是自己的副本
        assert shared["cust_name"]["same_origin"] is True and shared["opp_name"]["same_origin"] is True   # 带出来的副本

    def test_only_cross_asset_facts_are_listed(self, facts):
        """技术列不列；表内的"代码 → 名称"同源不算跨表同源。"""
        _, f = facts
        assert "etl_time" not in {s["name"] for s in f["shared_names"]}
        assert f["same_origin"] == []

    def test_etl_hits_land_on_the_input_assets(self, facts):
        """某张表自己的加工把哪两列关联过——落到输入的表上是哪两列；这是"加工中已关联"的证据。"""
        _, f = facts
        hits = {(h["asset"], h["left"], h["right"]): h for h in f["etl_hits"]}
        assert set(hits) == {("DWB_OPP_INFO_D", "ods.ods_opp_info.cust_id", "ods.ods_cust_info.cust_id"),
                             ("DWB_OPP_PLAN_D", "ods.ods_opp_plan.opp_id", "ods.ods_opp_info.opp_id")}
        assert hits[("DWB_OPP_INFO_D", "ods.ods_opp_info.cust_id", "ods.ods_cust_info.cust_id")]["pairs"] == [
            ("DWB_OPP_INFO_D", "cust_id", "DIM_CUSTOMER", "cust_id")]
        assert hits[("DWB_OPP_PLAN_D", "ods.ods_opp_plan.opp_id", "ods.ods_opp_info.opp_id")]["pairs"] == [
            ("DWB_OPP_PLAN_D", "opp_id", "DWB_OPP_INFO_D", "opp_id")]

    def test_facts_are_facts_not_judgements(self, facts):
        _, f = facts
        assert set(f) == {"assets", "subjects", "shared_names", "same_origin", "etl_hits", "same_grain"}
        for key in ("cardinality", "multiplicity", "reliable", "relation_name", "object_name", "主数据源"):
            assert key not in json.dumps(f, ensure_ascii=False), key

    def test_same_grain_groups_tables_with_the_same_key(self, facts):
        """粒度键（去掉分区列）相同的表列成一组：疑似重复的线索；只列事实，是不是重复由模型核对。"""
        _, f = facts
        assert f["same_grain"] == []                                            # 样例五张表的粒度键各不相同
        twin = copy.deepcopy(next(a for a in f["assets"] if a["name"] == "DWB_OPP_PLAN_D"))
        twin["name"], twin["rows"] = "DWB_OPP_PLAN_I", 180
        f2 = ov.build_facts(f["assets"] + [twin])
        assert [(g["columns"], [x["asset"] for x in g["assets"]]) for g in f2["same_grain"]] == [
            (["plan_id"], ["DWB_OPP_PLAN_D", "DWB_OPP_PLAN_I"])]
        text = ov.render_facts(f2)
        assert "## 粒度键相同的表（疑似重复，由你核对）" in text and "`plan_id`：DWB_OPP_PLAN_D（" in text and "DWB_OPP_PLAN_I（180 行）" in text
        assert "## 粒度键相同" not in ov.render_facts(f)                           # 没有相同的就不出这一节


class TestRenderAndInspect:
    def test_render_facts_tells_each_asset_shared_columns_and_etl_hits(self, facts):
        _, f = facts
        text = ov.render_facts(f)
        for must in ("# 跨表事实：5 张表", "## 输入的表", "## 每张表说什么", "## 按主体分组", "## 同名列", "## 同源列",
                     "## 加工里已关联的", "## 枚举与状态取值", "### opp_id —— 4 张表（物理来源不同）",
                     "DWB_OPP_INFO_D.cust_id ↔ DIM_CUSTOMER.cust_id", "DWB_OPP_PLAN_D.opp_id ↔ DWB_OPP_INFO_D.opp_id",
                     "dws.dwb_opp_plan_d", "`data_date = '<数据日期>'`", "初步接触、需求确认、方案报价、商务谈判、未知"):
            assert must in text, must
        assert "### etl_time" not in text and "不含判断" in text          # 技术列不进同名列；族清单里照常列

    def test_long_facts_are_cut_and_say_how_to_drill_down(self, facts):
        _, f = facts
        text = ov.render_facts(f, max_lines=30)
        assert len(text.split("\n")) <= 32 and "--stage inspect" in text

    def test_inspect_by_asset_by_column_and_by_search(self, facts):
        _, f = facts
        by_col = ov.inspect_facts(f, column="OPP_ID")
        assert by_col.startswith("## 列 opp_id —— 4 张表") and "DWB_OPP_PLAN_D.opp_id ↔ DWB_OPP_INFO_D.opp_id" in by_col
        by_asset = ov.inspect_facts(f, asset="dim_customer")
        assert by_asset.startswith("# 跨表事实：1 张表") and "DIM_CUSTOMER" in by_asset and "DWB_OPP_PLAN_D" not in by_asset
        found = ov.inspect_facts(f, search="客户")
        assert "DIM_CUSTOMER.cust_name" in found and found.count("\n") <= 62
        assert ov.inspect_facts(f, limit=2, search="客户").count("\n") == 3
        for nothing in (ov.inspect_facts(f, column="nope"), ov.inspect_facts(f, asset="nope"), ov.inspect_facts(f, search="zzz")):
            assert nothing.startswith("未找到")
        assert ov.inspect_facts(f) == ov.render_facts(f)

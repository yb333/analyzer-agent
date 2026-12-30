"""对象级的「读」（object_view，对象本体技能 dws-object-ontology）测试。

对象级只读各表的资产说明书（资产本体技能的交付物），不读知识草稿、不解析 SQL；这里做的全是「拼」，按"指向"分好页：
    网目录        放着几张表的资产目录的文件夹就是网目录，只给它，下面的资产目录自动认出来并登记（直接放着、或隔一层业务文件夹）；
                新加的表下次 prepare 带上；散在别处的用 --assets 逐个指定（明确登记过就不再扫）；空文件夹 / 误指到资产目录都有提示
    登记与读取    哪张表没有说明书是参数错误并指出路
    老家与候选    老家 = 粒度键去掉分区列后只剩一列的表；候选指向按三种证据（加工里已关联 > 血缘同源 > 同名）；
                只预填同名且全库只有一个老家的；没有老家的同名单列；复合键不是老家
    只拼不判     事实里没有对象名、角色、基数——那些是模型的判断
运行:
    pytest tests/test_object_view.py -v
"""

import json
import shutil
from pathlib import Path

import pytest

import object_view as ov

ASSETS = ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]
INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"


def _dirs(root):
    return [root / a for a in ASSETS]


@pytest.fixture(scope="module")
def facts(opp_dir, tmp_path_factory):
    root = tmp_path_factory.mktemp("obj")
    return root, ov.build_facts(ov.load_assets(root, dirs=_dirs(opp_dir)))


@pytest.fixture
def net(opp_dir, tmp_path):
    """一个网目录：五张表的资产目录直接放在下面。"""
    root = tmp_path / "网"
    root.mkdir()
    for a in ASSETS:
        shutil.copytree(opp_dir / a, root / a)
    return root


class TestManifestAndLoading:
    def test_first_run_registers_the_assets_and_later_runs_need_only_the_net_dir(self, facts, opp_dir):
        root, f = facts
        manifest = json.loads(ov.manifest_path_of(root).read_text(encoding="utf-8"))
        assert manifest["schema_version"] == "2" and manifest["mode"] == "explicit"
        assert [a["dir"] for a in manifest["assets"]] == [str(d) for d in _dirs(opp_dir)]
        assert [a["name"] for a in f["assets"]] == ASSETS                      # 表名以说明书里的 asset 为准
        again, mode, _ = ov.load_registered(root)
        assert [a["name"] for a in again] == ASSETS and mode == "explicit"

    def test_missing_manual_is_an_arg_error_that_points_to_the_asset_skill(self, opp_dir, tmp_path):
        empty = tmp_path / "no_manual"
        empty.mkdir()
        with pytest.raises(ov.ManualError) as e:
            ov.load_assets(tmp_path / "net", dirs=[opp_dir / INFO, empty])
        assert "asset_manual.json" in str(e.value) and "dws-asset-ontology 技能目录" in str(e.value) and str(empty) in str(e.value)
        assert not (tmp_path / "net" / "_internal").exists()                 # 登记在验过之后才落盘

    def test_unregistered_net_dir_says_how_to_register(self, tmp_path):
        with pytest.raises(ov.ManualError) as e:
            ov.load_assets(tmp_path / "net")
        assert "--assets" in str(e.value) and "prepare" in str(e.value)

    def test_broken_manual_is_an_arg_error(self, net, tmp_path):
        (net / INFO / "asset_manual.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(ov.ManualError) as e:
            ov.load_assets(net, discover=True)
        assert "不是合法 JSON" in str(e.value)


class TestTheNetFolder:
    """对象级在资产级的上一层：放着几张表的资产目录的那个文件夹就是网目录，只给它，下面的资产目录自动认出来。"""

    def test_asset_dirs_under_the_net_dir_are_discovered_and_registered(self, net):
        assets, mode, skipped = ov.load_registered(net, discover=True)
        assert mode == "auto" and skipped == [] and [a["name"] for a in assets] == ASSETS
        manifest = json.loads(ov.manifest_path_of(net).read_text(encoding="utf-8"))
        assert manifest["mode"] == "auto" and [Path(a["dir"]).name for a in manifest["assets"]] == sorted(ASSETS)

    def test_asset_dirs_one_business_folder_deeper_are_found_too(self, opp_dir, tmp_path):
        """{网目录}/{业务分文件夹}/{资产目录} 也认；只有草稿的文件夹单列出来先去出说明书；什么都没有的文件夹跳过。"""
        root = tmp_path / "网"
        (root / "审批" / APPL).mkdir(parents=True)
        shutil.copy(opp_dir / APPL / "asset_manual.json", root / "审批" / APPL / "asset_manual.json")
        (root / "审批" / "审批节点" / "_internal").mkdir(parents=True)
        (root / "审批" / "审批节点" / "_internal" / "knowledge_draft.json").write_text("{}", encoding="utf-8")
        (root / "客户").mkdir()
        shutil.copytree(opp_dir / CUST, root / "客户" / CUST)
        (root / "备注").mkdir()
        (root / "机会点").mkdir()
        shutil.copy(opp_dir / INFO / "asset_manual.json", root / "机会点" / INFO)    # 不是一个目录：不认、也不报
        found, skipped, pending = ov.discover_asset_dirs(root)
        assert {p.name for p in found} == {CUST, APPL} and {p.name for p in skipped} == {"备注", "机会点"}
        assert [p.name for p in pending] == ["审批节点"]
        assets, mode, skipped = ov.load_registered(root, discover=True)
        assert mode == "auto" and {a["name"] for a in assets} == {CUST, APPL} and {p.name for p in skipped} == {"备注", "机会点"}
        assert [p.name for p in ov.pending_asset_dirs(root)] == ["审批节点"]

    def test_a_table_added_later_is_picked_up_by_the_next_prepare(self, opp_dir, net):
        only = net.parent / "一张表"
        (only / INFO).mkdir(parents=True)
        shutil.copy(opp_dir / INFO / "asset_manual.json", only / INFO / "asset_manual.json")
        assert [a["name"] for a in ov.load_registered(only, discover=True)[0]] == [INFO]
        shutil.copytree(opp_dir / CUST, only / CUST)
        assert [a["name"] for a in ov.load_registered(only, discover=True)[0]] == [CUST, INFO]      # 按文件夹名排

    def test_explicit_assets_win_over_discovery_and_are_kept(self, opp_dir, net, tmp_path):
        other = tmp_path / "别处"
        shutil.copytree(opp_dir / CUST, other / CUST)
        assets, mode, skipped = ov.load_registered(net, dirs=[other / CUST])
        assert mode == "explicit" and [a["name"] for a in assets] == [CUST]
        assets, mode, skipped = ov.load_registered(net, discover=True)              # 明确登记过：不再扫网目录
        assert mode == "explicit" and [a["name"] for a in assets] == [CUST] and skipped == []

    def test_errors_say_what_to_do(self, opp_dir, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        with pytest.raises(ov.ManualError) as e:
            ov.load_registered(empty, discover=True)
        assert "没有认出任何出了说明书的资产目录" in str(e.value) and "--assets" in str(e.value) and not (empty / "_internal").exists()
        with pytest.raises(ov.ManualError) as e:
            ov.load_registered(opp_dir / INFO, discover=True)                        # 误指到一张表的资产目录
        assert "本身像是一个资产目录" in str(e.value)
        draft = tmp_path / "draft" / "T1" / "_internal"
        draft.mkdir(parents=True)
        (draft / "knowledge_draft.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ov.ManualError) as e:
            ov.load_registered(tmp_path / "draft", discover=True)
        assert "dws-asset-ontology 技能目录" in str(e.value) and str(tmp_path / "draft" / "T1") in str(e.value)


class TestFacts:
    def test_each_asset_record_is_selected_from_its_manual(self, facts):
        _, f = facts
        a = next(x for x in f["assets"] if x["name"] == PLAN)
        assert a["subject"] == "机会点方案" and a["grain"] == ["plan_id", "data_date"] and a["grain_core"] == ["plan_id"]
        assert a["partition_columns"] == ["data_date"] and a["table"] == "dws.dwb_opp_plan_d" and a["status"] == "verified"
        assert a["must_filters"] == [{"condition": "data_date = '<数据日期>'", "why": a["must_filters"][0]["why"], "fields": ["data_date"]}]
        assert a["relations"][0]["left"] == {"table": "ods.ods_opp_plan", "alias": "p", "column": "opp_id"}
        col = next(c for c in a["columns"] if c["name"] == "opp_id")
        assert col["comment"] == "机会点编号" and col["role"] == "relation" and col["in_grain"] is False
        assert col["origin"] == [{"table": "ods.ods_opp_plan", "field": "opp_id"}]
        fcst = next(x for x in f["assets"] if x["name"] == FCST)
        assert fcst["grain_core"] == ["opp_id", "fcst_month"]                  # 复合键

    def test_homes_and_candidates_with_three_grades_of_evidence(self, facts):
        _, f = facts
        hubs = {h["column"]: h for h in f["hubs"]}
        assert [h["column"] for h in f["hubs"]] == ["cust_id", "opp_id", "apply_no", "plan_id"]   # 按被指向的多少排
        assert set(hubs) == {"cust_id", "opp_id", "apply_no", "plan_id"}        # 预测表的键是复合的，不是老家
        cust = hubs["cust_id"]
        assert cust["asset"] == CUST and cust["subject"] == "客户" and cust["status"] == "verified" and cust["rows"] == 60
        assert [(c["asset"], c["column"], c["grade"], c["prefill"]) for c in cust["candidates"]] == [   # 证据强的在前，其余按表名
            (INFO, "cust_id", "etl", True), (APPL, "cust_id", "name", True), (PLAN, "cust_id", "name", True)]
        assert list(cust["candidates"][0]["evidence"]) == ["etl", "name"] and "INNER JOIN" in cust["candidates"][0]["evidence"]["etl"]
        opp = hubs["opp_id"]
        assert opp["asset"] == INFO and [(c["asset"], c["grade"]) for c in opp["candidates"]] == [(PLAN, "etl"), (APPL, "name"), (FCST, "name")]
        assert opp["candidates"][0]["evidence"]["etl"].startswith(f"{PLAN} 的加工里关联过：")
        assert hubs["apply_no"]["asset"] == APPL and [(c["asset"], c["column"]) for c in hubs["apply_no"]["candidates"]] == [(INFO, "apply_no")]
        assert hubs["plan_id"]["asset"] == PLAN and hubs["plan_id"]["candidates"] == []   # 没有别的表指着它

    def test_same_name_columns_without_a_home(self, facts):
        _, f = facts
        groups = {g["name"]: g for g in f["no_home"]}
        assert set(groups) == {"manager_id", "region_id"}                       # 网里没有以它们为键的表
        assert [p["asset"] for p in groups["manager_id"]["places"]] == [CUST, INFO]       # 按登记顺序
        assert groups["region_id"]["places"][0]["origin"] == ["ods.ods_cust_info.region_id"]

    def test_same_origin_and_etl_hits_land_on_the_input_assets(self, facts):
        _, f = facts
        assert [s["origin"] for s in f["same_origin"]] == []                           # 没有列名不同、物理来源相同的列
        shared = {s["name"]: s for s in f["shared_names"]}
        assert shared["opp_name"]["same_origin"] is True and shared["cust_id"]["same_origin"] is False
        hit = next(h for h in f["etl_hits"] if h["asset"] == PLAN)
        assert hit["pairs"] == [(INFO, "opp_id", PLAN, "opp_id")] or hit["pairs"] == [(PLAN, "opp_id", INFO, "opp_id")]
        assert hit["text"].startswith("[main] INNER JOIN：ods.ods_opp_plan.opp_id")

    def test_facts_are_facts_not_judgements(self, facts):
        _, f = facts
        blob = json.dumps({k: v for k, v in f.items() if k != "assets"}, ensure_ascii=False, default=list)
        for judgement in ("机会点对象", "multiplicity", "cardinality", "verification", "关联对象"):
            assert judgement not in blob, judgement
        assert set(f) == {"assets", "subjects", "shared_names", "same_origin", "etl_hits", "same_grain", "hubs", "no_home"}

    def test_same_grain_groups_tables_with_the_same_key(self, facts):
        _, f = facts
        assert f["same_grain"] == []                                            # 五张表粒度键各不相同


class TestRenderAndInspect:
    def test_summary_is_short_and_facts_md_has_one_page_per_home(self, facts):
        _, f = facts
        cov = ov.coverage(f)
        assert cov == {"assets": 5, "verified": 5, "hubs": 4, "candidates": 7, "prefill": 7, "no_home": 2, "pending": 0}
        summary = ov.render_summary(f)
        assert summary.startswith("跨表事实概要：5 张表") and "| `cust_id` | DIM_CUSTOMER（客户） | 3 | 3 | verified |" in summary
        assert "没有老家的同名列：`manager_id`（2 张表）、`region_id`（1 张表）" in summary and "### " not in summary
        text = ov.render_facts(f)
        assert text.startswith("# 跨表事实：5 张表") and "## 老家与指向（按被指向的多少排；一个对象一批）" in text
        assert "## 指向 cust_id 的表 —— 老家 DIM_CUSTOMER.cust_id" in text
        assert "| DWB_OPP_INFO_D | `cust_id` | 客户ID | 关系 | 否 | DWB_OPP_INFO_D 的加工里关联过：[main] INNER JOIN：ods.ods_opp_info.cust_id = ods.ods_cust_info.cust_id；同名 | 是 |" in text
        assert "## 没有老家的同名列（网里没有以它为键的表）" in text and "- `manager_id`：DIM_CUSTOMER（客户经理ID）、DWB_OPP_INFO_D（客户经理ID）" in text
        assert "- 它是老家：`opp_id` 在这张表里唯一" in text and "- 它的关系列可能指向：`cust_id` → 客户" in text

    def test_inspect_by_home_by_asset_by_column_and_by_search(self, facts):
        _, f = facts
        page = ov.inspect_facts(f, object="cust_id")
        assert page.startswith("## 指向 cust_id 的表 —— 老家 DIM_CUSTOMER.cust_id") and "| DWB_OPP_PLAN_D | `cust_id` |" in page
        assert ov.inspect_facts(f, object="客户").startswith("## 指向 cust_id 的表")         # 主体名也认
        assert ov.inspect_facts(f, object="DWB_OPP_INFO_D").startswith("## 指向 opp_id 的表")  # 表名也认
        assert ov.inspect_facts(f, object="nope").startswith("未找到老家")
        assert ov.inspect_facts(f, asset="dim_customer").startswith("### DIM_CUSTOMER")
        assert ov.inspect_facts(f, column="apply_no").startswith("## 指向 apply_no 的表")
        col = ov.inspect_facts(f, column="manager_id")
        assert col.startswith("## 列 manager_id —— 2 张表（网里没有以它为键的表）") and "| DWB_OPP_INFO_D | 客户经理ID | 关系 | 否 |" in col
        assert ov.inspect_facts(f, column="nope").startswith("未找到列")
        assert "- DWB_OPP_INFO_D.cust_id（客户ID" in ov.inspect_facts(f, search="客户ID")
        assert ov.inspect_facts(f, search="zzz").startswith("未找到含")

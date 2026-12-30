"""资产说明书（ontology_manual，本体技能）测试：结构同源、提醒（不拦）、状态、渲染。

说明书由模型从头写；工具只守两条底线、其余只提醒。这里锁住：
    结构同源    说明文档、空骨架、形状检查都从 SPEC 生成——文档里有的字段骨架里就有，校验就查那些
    列要全      没归族的列是缺口（全量列出）；重复归族只是提醒
    查没查数据如实  升到「已验证」要求粒度键恰好被一笔成立的检查验证过；写了 data 要引用有结论的检查，否则提醒
    其余只提醒    用词、枚举取值落地、必带条件、依据、矛盾依据——都不影响出稿
    渲染        说明书永远能出，缺口和提醒写在抬头；参考说明书（静态 / 数据验证版）与黄金一致

运行:
    pytest tests/test_ontology_manual.py -v
"""

import copy
import json
import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology"
EXPECTED = ONT_FIX / "expected"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))
sys.path.insert(0, str(ONT_FIX))

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402
from _golden import log_all_checks, make_asset_dir  # noqa: E402
from _reference_manual import reference_manual  # noqa: E402
from _sqlite_sim import make_db, run_sql  # noqa: E402


@pytest.fixture(scope="module")
def asset_dir(tmp_path_factory) -> Path:
    return make_asset_dir(tmp_path_factory.mktemp("asset"))


@pytest.fixture
def dossier(asset_dir) -> dict:
    return ov.load_dossier(asset_dir, with_data=False)


@pytest.fixture
def manual(dossier) -> dict:
    return reference_manual(dossier)


@pytest.fixture
def checked(asset_dir) -> dict:
    """做完模型全部检查的语义档案（内存里，不落盘；每个用例各一份，不动 dossier 那份）。"""
    d = ov.load_dossier(asset_dir, with_data=False)
    log_all_checks(d, make_db())
    return d


def _checked_refuted(dossier) -> dict:
    log_all_checks(dossier, make_db(dup=True))
    return dossier


def _fid(d, name):
    return next(f["id"] for f in d["fields"] if f["name"] == name)


def _at(result, level, where=None):
    """某个位置（或全部）上的某一级提醒。"""
    return [n["message"] for n in result[level] if where is None or n["where"] == where]


def _norm(text):
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)


class TestSpecIsTheSingleSource:
    """v1.36 的教训：说明文档和校验器各写一套，对不上。现在只有 SPEC 一处。"""

    def test_doc_skeleton_and_check_come_from_one_definition(self, dossier):
        doc = om.manual_schema_doc()
        sk = om.manual_skeleton(dossier)
        for path, kind, req, _ in om.SPEC:
            assert f"| `{path}` |" in doc, path                       # 文档里有
            assert not _missing(sk, path), path                       # 骨架里有（可为空）
        roles = sk["catalog"].pop("roles")                                   # 每列一个角色：键是字段编号，整个算一片叶子
        assert len(roles) == 132 and set(roles.values()) <= set(ov.ROLE_LABELS.values())
        flat = sorted(_paths(sk))
        assert flat == sorted(p for p, k, _r, _d in om.SPEC if k != "obj")   # 骨架里没有 SPEC 之外的叶子
        (tmp := EXPECTED / "schema.md").read_text(encoding="utf-8")
        assert doc == tmp.read_text(encoding="utf-8")                  # 打给模型看的文档就是黄金这一份
        assert "dbkit" in doc and "key_cnt = row_cnt" in doc and "\\n  " not in doc.split("python {skill_dir}")[1].splitlines()[0]

    def test_empty_skeleton_only_reports_what_is_missing(self, dossier):
        result = om.check_manual(om.manual_skeleton(dossier), dossier)
        assert sorted(n["where"] for n in result["gaps"]) == [
            "catalog.groups", "row.grain_fields", "row.kind", "row.one_sentence", "row.subject"]   # 没归族只报一次
        unassigned = _at(result, "gaps", "catalog.groups")[0]
        assert unassigned.startswith("120 列没有归进任何族：F006 cert_no、") and "F128 data_date" in unassigned
        assert result["status"] == "draft"
        # 骨架预填的只有技术列一族和名字同干的两个簇（业务名、含义留给你写）：其余 120 列由你归
        sk = om.manual_skeleton(dossier)
        assert [(g["id"], g["name"], len(g["fields"])) for g in sk["catalog"]["groups"]] == [
            ("P01", "技术列", 4), ("P02", "", 5), ("P03", "", 3)]
        assert "名字同干 cust" in sk["catalog"]["groups"][1]["evidence"][0]
        assert [n["where"] for n in result["reminders"]] == [
            "catalog.groups[1].name", "catalog.groups[1].meaning", "catalog.groups[2].name", "catalog.groups[2].meaning"]

    def test_never_raises_on_junk(self, dossier):
        junk = [{"schema_version": 2, "row": "不是对象", "catalog": {"groups": "不是数组"},
                 "metrics": {"measures": [1, {"name": "x"}]}, "conflicts": [{"text": 3}], "access_rules": None},
                [], "字符串", None]
        for m in junk:
            result = om.check_manual(m, dossier)
            assert result["status"] == "draft" and isinstance(result["gaps"], list)
            full = om.materialize(m, dossier)                          # 垃圾也能落成 JSON、渲染网页，不抛异常
            json.dumps(full, ensure_ascii=False) and om.render_html(full)

    def test_manual_roundtrip(self, dossier, tmp_path):
        p = om.save_manual(om.manual_skeleton(dossier), tmp_path / "x" / "manual.json")
        assert om.load_manual(p) == om.manual_skeleton(dossier)


def _missing(sk, path):
    parent, key = om._locate(sk, path)
    return parent is None or key not in parent


def _paths(obj, prefix=""):
    out = []
    for k, v in obj.items():
        if isinstance(v, dict):
            out += _paths(v, f"{prefix}{k}.")
        else:
            out.append(prefix + k)
    return out


class TestReferenceManual:
    def test_static_version_is_a_clean_draft(self, dossier, manual):
        result = om.check_manual(manual, dossier)
        assert result["gaps"] == [] and result["reminders"] == [] and result["status"] == "draft"
        assert result["grain"] == {"done": False, "holds": None, "check_id": None}
        full = om.materialize(manual, dossier)                        # 说明书只有 JSON：静态版照样能出，状态草稿
        assert full["status"] == "draft" and full["profile"] is None and full["notes"] == {"gaps": [], "reminders": []}

    def test_verified_version(self, checked):
        m = reference_manual(checked, with_data=True)
        result = om.check_manual(m, checked)
        assert result["gaps"] == [] and result["reminders"] == [] and result["status"] == "verified"
        assert result["grain"] == {"done": True, "holds": True, "check_id": "C001"}
        full = om.materialize(m, checked)
        assert full["status"] == "verified" and full["grain"] == {"fields": ["cust_id", "data_date"], "holds": True, "check_id": "C001", "unique_key": None}
        prof = full["profile"]                                                   # 画像的账：全景跑完、每条意外都有下文，才到得了已验证
        assert prof["complete"] is True and prof["done"] == prof["total"] and not prof["pending"]
        assert prof["surprises"] and all(s["handled"] for s in prof["surprises"]) and all(s["id"] for s in prof["surprises"])
        assert prof["target"] == "dws.dwb_cust_asset_d" and prof["is_view"] is False
        assert {r["status"] for r in prof["statements"]} == {"logged"} and len(prof["statements"]) == prof["total"] + prof["ask"] + prof["check"]
        # 没有数据证据时，同一份说明书里写了 data 的条目都会被提醒，状态也升不上去
        plain = ov.load_dossier(make_asset_dir(), with_data=False)
        result = om.check_manual(m, plain)
        p17 = next(i for i, g in enumerate(m["catalog"]["groups"]) if g["id"] == "P17")
        assert result["status"] == "draft" and len(_at(result, "reminders", "row")) == 2
        assert len(_at(result, "reminders", f"catalog.groups[{p17}]")) == 2      # 引用的检查不存在 + 没引用有结论的检查
        assert result["gaps"] == []


class TestColumnCoverage:
    def test_unassigned_is_a_gap_duplicates_are_a_reminder(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"][0]["fields"].remove(_fid(dossier, "cust_id"))
        m["catalog"]["groups"][5]["fields"].append(_fid(dossier, "region_name"))
        m["catalog"]["groups"][3]["fields"].append("F999")
        result = om.check_manual(m, dossier)
        assert [(g["where"], g["message"]) for g in result["gaps"]] == [
            ("catalog.groups", "1 列没有归进任何族：F001 cust_id")]
        assert _at(result, "reminders", "catalog.groups") == ["1 列同时归进了多个族：region_name（P02、P06）"]
        assert "字段 'F999' 不存在" in _at(result, "reminders", "catalog.groups[3].fields")[0]
        assert result["status"] == "draft"

    def test_technical_columns_must_be_grouped_too(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"] = [g for g in m["catalog"]["groups"] if g["id"] != "P19"]
        gap = _at(om.check_manual(m, dossier), "gaps", "catalog.groups")[0]
        assert gap == ("4 列没有归进任何族：F129 etl_cycle、F130 etl_time、F131 data_src、F132 del_flag")


class TestShapeAndVocabulary:
    def test_required_core_missing_are_gaps(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["row"].update(one_sentence=" ", subject="", kind="", grain_fields=[])
        m["schema_version"] = "1.0"
        m["asset"] = "OTHER"
        result = om.check_manual(m, dossier)
        assert sorted(g["where"] for g in result["gaps"]) == [
            "row.grain_fields", "row.kind", "row.one_sentence", "row.subject"]
        assert _at(result, "reminders", "schema_version") and _at(result, "reminders", "asset")

    def test_off_list_words_are_only_reminders_and_rendered_as_is(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["row"]["kind"] = "快照表"
        m["catalog"]["roles"][_fid(dossier, "cust_id")] = "主键"          # 角色写了建议之外的词：提醒，照原样显示
        m["catalog"]["groups"][1]["confirmation"] = "probably"
        m["metrics"]["measures"][0]["additive"] = {"time": "maybe"}
        result = om.check_manual(m, dossier)
        assert "不在建议值" in _at(result, "reminders", "row.kind")[0]
        note = _at(result, "reminders", "catalog.roles")[0]
        assert note == "cust_id 的角色 '主键' 不在 关系 relation / 维度 dimension / 标签 label / 度量 measure / 属性 attribute / 审计 audit 里，按属性探索"
        assert "probably" in _at(result, "reminders", "catalog.groups[1]")[0]
        assert len(result["gaps"]) == 0
        full = om.materialize(m, dossier)                          # 不在建议范围的词原样进 JSON
        assert full["row"]["kind"] == "快照表" and full["catalog"]["groups"][0]["meaning"] == "客户 + 数据日期唯一确定一行"
        assert next(c for c in full["catalog"]["columns"] if c["name"] == "cust_id")["role_shown"] == "主键"
        assert full["catalog"]["groups"][0]["role"] == "relation"   # 族的角色由成员列推

    def test_measure_and_enum_housekeeping(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["metrics"]["measures"][0].update(group="P99", name="", definition="")
        m["metrics"]["measures"][1]["fields"] = [_fid(dossier, "cust_lvl")]
        m["metrics"]["rules"][0]["text"] = ""
        result = om.check_manual(m, dossier)
        for where in ("metrics.measures[0].group", "metrics.measures[0].name", "metrics.measures[0].definition",
                      "metrics.rules[0].text"):
            assert _at(result, "reminders", where), where
        assert not _at(result, "reminders", "metrics.measures[1].fields")     # 度量的列可以跨族（试跑反馈）
        assert result["gaps"] == []


class TestDataHonesty:
    def test_data_needs_a_cited_check_with_a_verdict(self, checked):
        m = reference_manual(checked, with_data=True)                # 全部引用到位：没有提醒
        assert om.check_manual(m, checked)["reminders"] == []
        m["row"]["evidence"] = ["DDL 主键 (cust_id, data_date)"]       # 去掉引用 → 提醒
        assert "没有引用" in _at(om.check_manual(m, checked), "reminders", "row")[0]
        m["row"]["evidence"] = ["C999 不存在", "C011 只留证"]           # 不存在的编号、没结论的检查都不算
        result = om.check_manual(m, checked)
        assert len(_at(result, "reminders", "row")) == 2
        assert "C999 不存在" in _at(result, "reminders", "row")[0] and "没有引用" in _at(result, "reminders", "row")[1]

    def test_refuted_check_is_still_evidence(self, checked):
        """「联系电话不是必有属性」的依据正是一笔不成立的非空检查——否证也是数据验证。"""
        m = reference_manual(checked, with_data=True)
        p15 = next(g for g in m["catalog"]["groups"] if g["id"] == "P15")
        assert p15["confirmation"] == "data" and "C006" in p15["evidence"][2]
        assert om.check_manual(m, checked)["reminders"] == []
        full = om.materialize(m, checked)
        assert full["catalog"]["groups"][14]["confirmation"] == "data" and "C006" in full["catalog"]["groups"][14]["evidence"][2]
        # 规则被数据否证：规则条目自己也能标 data 并引用那笔不成立的检查
        rule = m["metrics"]["rules"][0]
        assert rule["confirmation"] == "data" and "C004" in rule["evidence"][1]

    def test_status_follows_the_grain_check(self, dossier, manual, checked):
        assert om.check_manual(manual, dossier)["status"] == "draft"              # 没查数据
        m = reference_manual(checked, with_data=True)
        assert om.check_manual(m, checked)["status"] == "verified"                # C001 恰好针对粒度键且成立，不成立的都有下文：
        #                                                                                   状态看检查记录，不看条目上写的是 static 还是 data
        m["metrics"]["measures"][0]["confirmation"] = "static"
        assert om.check_manual(m, checked)["status"] == "verified"
        assert om.check_manual(manual, checked)["status"] == "draft"              # 静态版没交代两笔不成立的检查：停在草稿
        m["row"]["grain_fields"] = [_fid(dossier, "cust_id")]                     # 换了粒度键：没有针对它的检查
        assert om.check_manual(m, checked)["status"] == "draft"
        refuted = _checked_refuted(ov.load_dossier(make_asset_dir(), with_data=False))
        result = om.check_manual(reference_manual(refuted, with_data=True), refuted)
        assert result["status"] == "draft" and result["grain"] == {"done": True, "holds": False, "check_id": "C001"}

    def test_a_table_that_really_has_no_unique_key_can_still_be_verified(self, dossier, manual):
        """实际物理资产确实有没有唯一键的：声明 row.unique_key=false，用一笔"确实重复"的检查证明，状态照样到已验证。"""
        d = ov.load_dossier(make_asset_dir(), with_data=False)
        con = make_db(dup=True)                                    # 主键在数据里重复
        sql = ("SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM dws.dwb_cust_asset_d)) AS key_cnt, "
               "(SELECT COUNT(*) FROM dws.dwb_cust_asset_d) AS row_cnt")
        grain = [_fid(d, "cust_id"), _fid(d, "data_date")]
        m = copy.deepcopy(manual)
        m["row"]["unique_key"] = False
        r = om.check_manual(m, d)                                  # 没查数据：提醒要用检查证明
        assert r["status"] == "draft" and any("声明没有唯一键，就要用一笔检查证明" in x["message"] for x in r["reminders"])
        ovc.judge(d, [ovc.make_check(d, "每个客户每个日期唯一吗", sql, [run_sql(con, sql)], fields=grain, claim="key_cnt = row_cnt")])
        r = om.check_manual(m, d)                                  # 查了、但主张是"唯一"的方向（不成立）：提醒主张写反了
        assert r["status"] == "draft" and any("主张写反了" in x["message"] for x in r["reminders"])
        d2 = ov.load_dossier(make_asset_dir(), with_data=False)
        ovc.judge(d2, [ovc.make_check(d2, "每个客户每个日期是否重复", sql, [run_sql(con, sql)], fields=grain, claim="key_cnt < row_cnt")])
        r = om.check_manual(m, d2)                                 # 查了、主张是"确实重复"的方向（成立）：已验证
        assert r["status"] == "verified" and not [x for x in r["reminders"] if x["where"] == "row.unique_key"]
        full = om.materialize(m, d2)
        assert full["grain"]["unique_key"] is False and full["grain"]["holds"] is True
        assert full["status"] == "verified" and full["data_checks"][0]["id"] == "C001" and "已验证：没有唯一键" in om.render_html(full)
        m2 = copy.deepcopy(manual)                                 # 没声明就是原来的意思：工具只认主张的真假，说法由声明决定
        full2 = om.materialize(m2, d2)
        assert full2["status"] == "verified" and full2["grain"]["check_id"] == "C001" and full2["grain"]["unique_key"] is None

    def test_a_refuted_check_needs_a_follow_up(self, checked):
        """内网实测：agent 的主张和数据冲突，工具只说"不成立"，agent 就放着。现在没有下文 = 缺口，状态停在草稿。"""
        m = reference_manual(checked, with_data=True)               # 参考说明书把 C004、C006 都引用了（矛盾 / 依据）：没有缺口
        assert not _at(om.check_manual(m, checked), "gaps", "data_evidence")
        m["conflicts"] = []                                          # 拿掉写进矛盾的两条，再去掉别处对 C004 的引用
        p11 = next(g for g in m["catalog"]["groups"] if g["id"] == "P11")
        p11["evidence"] = [e for e in p11["evidence"] if "C004" not in e]
        m["metrics"]["rules"][0]["evidence"] = ["表达式原文"]
        result = om.check_manual(m, checked)
        gaps = _at(result, "gaps", "data_evidence")
        assert [g[:4] for g in gaps] == ["C002", "C004"] and gaps[1].startswith("C004 不成立（数据实际：diff_cnt=303）还没有下文")
        assert "改说明书" in gaps[0] and "重查" in gaps[0] and result["status"] == "draft"
        p11["evidence"].append("C004 当时主张写错，C012 重查成立；C002 证件号为空的事实在 P03 里交代")   # 交代一句，也算下文
        assert not _at(om.check_manual(m, checked), "gaps", "data_evidence")

    def test_declared_enum_values_must_match_the_data(self, checked):
        """说明书说枚举就这几个值，数据里却有别的：要么补上，要么写进矛盾——都不做是缺口。"""
        m = reference_manual(checked, with_data=True)
        fid = m["metrics"]["enums"][0]["field"]
        m["metrics"]["enums"][0]["values"] = [{"value": "个人", "label": "个人"}]          # 数据里还有 企业
        result = om.check_manual(m, checked)
        gaps = _at(result, "gaps", "metrics.enums[0]")
        assert len(gaps) == 1 and "['企业']" in gaps[0] and result["status"] == "draft"
        m["conflicts"].append({"kind": "取值对不上", "text": "客户类型名称实际还有 企业", "fields": [fid], "evidence": ["C008"]})
        assert not _at(om.check_manual(m, checked), "gaps", "metrics.enums[0]")
        m["conflicts"][-1]["fields"] = []                                                 # 矛盾没点到这一列：不算交代
        assert len(_at(om.check_manual(m, checked), "gaps", "metrics.enums[0]")) == 1
        m2 = reference_manual(checked, with_data=True)              # 没探到实际取值的列不报（不知道就不断言）
        assert not _at(om.check_manual(m2, checked), "gaps", "metrics.enums[2]")

    def test_conflicts_need_evidence_but_never_block(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["conflicts"] = [{"kind": "逻辑与数据不符", "text": "x", "fields": ["F001"], "evidence": ["C005"]},
                          {"kind": "", "text": " ", "evidence": []}]
        result = om.check_manual(m, dossier)
        assert len(_at(result, "reminders", "conflicts[1].text")) == 1 and len(_at(result, "reminders", "conflicts[1].evidence")) == 1
        assert not _at(result, "reminders", "conflicts[0]")
        full = om.materialize(m, dossier)                          # 矛盾原样进 JSON：没依据的那条不拦
        assert full["conflicts"][0] == {"kind": "逻辑与数据不符", "text": "x", "fields": ["F001"], "evidence": ["C005"]}


class TestRemindersOnly:
    def test_enum_values_must_be_grounded(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["metrics"]["enums"][0]["values"].append({"value": "政府", "label": "政府"})
        note = _at(om.check_manual(m, dossier), "reminders", "metrics.enums[0]")[0]
        assert note.startswith("枚举取值 ['政府'] 在 cust_type_name 的表达式原文和记下的实际取值里都找不到——没有依据。"
                               "查一次实际取值就能坐实（画像的频次表")
        assert om.check_manual(manual, dossier)["reminders"] == []                 # 原来的取值都在表达式里

    def test_literal_matching_is_on_literals_not_substrings(self):
        lit = om._literal_in
        assert lit("个人", "case when t.cust_type = 'p' then '个人' else '未知' end") is True
        assert lit("Y", "then 'y' else 'n'") is True
        assert lit("1", "when t.risk_flag = '1'") is True
        assert lit("1", "when t.a = 10 then 2 end") is False
        assert lit("10", "when t.a = 10 then 2 end") is True
        assert lit("A", "then 'ab'") is False and lit("", "anything") is False

    def test_values_found_in_data_or_backed_by_data(self, checked):
        d = checked
        m = reference_manual(d)                                                # 静态版
        rid = _fid(d, "region_lvl")                                           # 常量列：画像里没有频次表
        m["metrics"]["enums"].append({"field": rid, "name": "区域层级",
                                      "values": [{"value": "1", "label": "1"}], "evidence": ["想当然"]})
        assert len(_at(om.check_manual(m, d), "reminders", "metrics.enums[3]")) == 1   # 直取列：表达式里没有字面量
        entry = ovc.make_check(d, "区域层级的实际取值", "SELECT region_lvl AS v, COUNT(*) AS n FROM … GROUP BY 1",
                               [{"columns": ["v", "n"], "rows": [["1", "400"]]}], fields=[rid], kind="取值",
                               claim="n > 0")
        ovc.judge(d, list(d["data_evidence"]["checks"]) + [entry])
        assert om.check_manual(m, d)["reminders"] == []                        # 记下的实际取值里有它
        m["metrics"]["enums"][3]["values"].append({"value": "9"})
        m["metrics"]["enums"][3].update(confirmation="data", evidence=["C012 取值检查"])
        assert om.check_manual(m, d)["reminders"] == []                        # 引用了有结论的检查：以数据为准
        assert _at(om.check_manual(m, d), "gaps", "metrics.enums[3]") == []   # 编了一个数据里没有的值 9：只是没依据（上面已提醒），不算和数据不一致

    def test_must_filter_and_partition_point_at_real_columns(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["access_rules"]["must_filters"][0]["condition"] = "etl_cycle = '${P_CYCLE_ID}'"
        m["access_rules"]["partition"]["column"] = _fid(dossier, "cust_id")
        result = om.check_manual(m, dossier)
        assert "条件和列对不上" in _at(result, "reminders", "access_rules.must_filters[0]")[0]
        assert "不是 DDL 声明的分区列" in _at(result, "reminders", "access_rules.partition.column")[0]
        assert result["gaps"] == []

    def test_missing_evidence_is_one_summary_reminder(self, dossier, manual):
        m = copy.deepcopy(manual)
        for g in m["catalog"]["groups"]:
            g["evidence"] = []
        m["metrics"]["measures"][0]["evidence"] = []
        note = _at(om.check_manual(m, dossier), "reminders", "evidence")
        assert len(note) == 1 and note[0].startswith("有 20 条信息没写依据：P01、P02、P03、P04、P05、P06、P07、P08、P09、P10、P11、P12…")
        assert om.check_manual(manual, dossier)["reminders"] == []


class TestJsonOutput:
    """说明书只有 JSON（HTML 从它渲染）：状态、缺口、提醒、检查记录都在 JSON 里。"""

    def test_status_gaps_and_reminders_travel_in_the_json(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"] = m["catalog"]["groups"][1:]
        m["row"]["kind"] = "快照表"
        m["conflicts"] = [{"kind": "逻辑与数据不符", "text": "联系电话约一成空值"}]
        full = om.materialize(m, dossier)
        assert full["status"] == "draft" and len(full["notes"]["gaps"]) == 1 and len(full["notes"]["reminders"]) == 2
        assert full["notes"]["gaps"][0] == {"where": "catalog.groups", "message": "2 列没有归进任何族：F001 cust_id、F128 data_date"}
        assert [r["where"] for r in full["notes"]["reminders"]] == ["row.kind", "conflicts[0].evidence"]
        assert full["row"]["kind"] == "快照表" and full["catalog"]["groups"][0]["id"] == "P02"   # 正文照常出

    def test_static_and_verified_json(self, dossier, manual, checked):
        full = om.materialize(manual, dossier)
        assert full["status"] == "draft" and full["notes"] == {"gaps": [], "reminders": []} and full["grain"]["holds"] is None
        assert full["grain"]["fields"] == ["cust_id", "data_date"] and full["data_checks"] == []
        v = om.materialize(reference_manual(checked, with_data=True), checked)
        assert v["status"] == "verified" and v["grain"]["holds"] is True and v["grain"]["check_id"] == "C001"
        c6 = next(c for c in v["data_checks"] if c["id"] == "C006")
        assert c6 == {"id": "C006", "kind": "非空", "fields": ["contact_phone"], "purpose": "联系电话是不是每行都有（决定它算不算必有属性）",
                      "claim": "null_cnt = 0", "holds": False}
        assert v["rows"] == 400 and v["generated_at"]
        assert [c["kind"] for c in v["conflicts"]] == ["质量规则与数据不符", "码表不是一对一", "规则与数据不符"]   # 合成数据里故意埋的矛盾
        assert v["conflicts"][0]["text"].startswith("质量规则 DQ_0002 声称同一日期下证件号唯一") and "区域编码 R03" in v["conflicts"][1]["text"]
        assert next(c for c in v["data_checks"] if c["id"] == "C011")["holds"] is None      # 只留证，不下结论
        m = reference_manual(checked, with_data=True)
        m["background"] = [{"source": "设计说明.docx", "readable": True, "used_for": ["一行是什么"]},
                           {"source": "扫描件.pdf", "readable": False}]
        assert om.materialize(m, checked)["background"] == m["background"]              # 背景资料原样进 JSON

    def test_materialize(self, checked):
        full = om.materialize(reference_manual(checked, with_data=True), checked)
        cols = full["catalog"]["columns"]
        assert len(cols) == 132 and [c["id"] for c in cols] == [f["id"] for f in checked["fields"]]
        c = next(x for x in cols if x["name"] == "contact_phone")
        assert (c["group"], c["role"], c["lineage_kind"], c["data"]["null_rate"]) == ("P15", "attribute", "derived", 0.09)
        assert (c["role_shown"], c["role_initial"]) == ("属性", "attribute") and c["data"]["shape"] == "id"   # 定长短串、够散：像标识
        assert full["catalog"]["roles"][_fid(checked, "cert_no")] == "属性"      # 参考说明书改过的一处角色（初始值是关系）
        assert full["status"] == "verified" and full["rows"] == 400 and full["notes"] == {"gaps": [], "reminders": []}
        assert full["data_checks"][0] == {"id": "C001", "kind": "唯一性", "fields": ["cust_id", "data_date"],
                                          "purpose": "每个客户每个日期一行吗（粒度）", "claim": "key_cnt = row_cnt",
                                          "holds": True}
        assert full["draft_analysis_time"] == "2026-01-01 00:00:00"
        assert full["grain"] == {"fields": ["cust_id", "data_date"], "holds": True, "check_id": "C001", "unique_key": None}

    def test_facts_are_this_assets_own_processing(self, checked):
        """加工事实只说这张表自己：目标表、来源表、加工里的关联——全部取自草稿，模型不写。"""
        facts = om.materialize(reference_manual(checked, with_data=True), checked)["facts"]
        assert facts["target_table"].endswith("dwb_cust_asset_d") and facts["partition_columns"] == ["data_date"]
        assert "ods.ods_cust_info_di" in facts["source_tables"] and facts["target_table"] not in facts["source_tables"]
        assert facts["relations"] and all(r["text"] and r["scope"] for r in facts["relations"])
        assert facts["relations"][0]["left"]["table"].startswith("ods.") and set(facts["relations"][0]) == {
            "step_id", "scope", "join_type", "left", "right", "condition", "other_conditions", "text"}
        assert om.asset_facts(checked) == facts

    def test_format_notes(self, dossier, manual):
        assert om.format_notes(om.check_manual(manual, dossier)) == "没有提醒"
        result = om.check_manual(om.manual_skeleton(dossier), dossier)
        text = om.format_notes(result, limit=2)
        assert text.startswith("缺口 5 条（改了才能到已验证）：\n- row.one_sentence：row.one_sentence 没写")
        assert "…（列得太多，各只显示前 2 条）" in text


class TestHtmlView:
    def test_html_carries_the_same_content_and_needs_no_external_file(self, checked):
        """asset_manual.html 自带数据（与 json 同一份内容），不依赖外部文件。"""
        full = om.materialize(reference_manual(checked, with_data=True), checked)
        html = om.render_html(full)
        tpl = (ONTOLOGY_REF / "templates" / "asset_manual_view.html").read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "__PAYLOAD__" not in html
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload == full
        assert "<script src=" not in html and "<link " not in html


class TestGoldenFiles:
    def test_expected_dir_contents(self):
        assert sorted(p.name for p in EXPECTED.iterdir()) == [     # 说明书的黄金是 JSON（docs/samples 里的 asset_manual.json 与现场重建比对）
            "profile.sql", "profile_report.md", "schema.md", "summary.md", "verification_report.md"]

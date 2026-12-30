"""两份自带数据的网页视图，在 Node 里真的跑一遍渲染脚本（test_template_syntax.py 只查语法）。

页面给人看，模型由模型写——写得再不规范，页面也不该白屏。弱模型试跑时就栽过一次：它把属性写成 {"items": […]}，
检查没报提醒，网页却整页空白。这里拿三种载荷跑模板脚本：参考模型、照弱模型写法变形的模型、到处缺字段的模型——
要求每一页都渲染出内容，没有一页落到「这一页没能渲染」。对象页的全网图 / 对象子图 / 线路图是切到那一页才画的，
所以分别带着页签的 hash 各跑一遍。

运行:
    pytest tests/test_view_renders_in_node.py -v
"""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import object_model as om
import ontology_manual as oam

HARNESS = r'''
const els = {};
const stub = () => ({ innerHTML: '', textContent: '', title: '', dataset: {}, style: {}, clientWidth: 1200,
  classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
  addEventListener() {}, scrollIntoView() {}, querySelector() { return null; }, querySelectorAll() { return []; },
  dispatchEvent() {}, getAttribute() { return null; }, setAttribute() {} });
global.document = { getElementById: (id) => (els[id] = els[id] || Object.assign(stub(), { textContent: id === 'payload' ? PAYLOAD : '' })),
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: stub, title: '',
  body: Object.assign(stub(), {}) };
global.window = { scrollTo() {}, addEventListener() {} };
global.history = { replaceState() {} };
global.location = { hash: HASH };
'''
PAGES = ("p-overview", "p-network", "p-object", "p-line", "p-matrix", "p-act", "p-src")


def _run(html: str, hash_: str = "") -> dict:
    payload = re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1)
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    code = f"const PAYLOAD = {json.dumps(payload)}; const HASH = {json.dumps(hash_)};\n{HARNESS}\n{script}\n" + \
           "console.log(JSON.stringify({bad: Object.entries(els).filter(([id, el]) => el.innerHTML.includes('没能渲染')).map(([id]) => id), " \
           "pages: Object.fromEntries(Object.entries(els).filter(([id]) => id.startsWith('p-')).map(([id, el]) => [id, el.innerHTML.length]))}));"
    try:
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    except FileNotFoundError:
        pytest.skip("Node.js 未安装，跳过页面脚本渲染检查")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def _all_tabs(html: str) -> dict:
    """概览 / 矩阵 / 动作 / 数据验证一进页面就渲染；全网 / 对象 / 线路图切到那一页才画——各跑一遍，合并结果。"""
    out = {"bad": [], "pages": {}}
    for hash_ in ("", "#network", "#object", "#object?object=客户经理", "#line", "#line?line=机会点"):
        res = _run(html, hash_)
        out["bad"] += [f"{hash_} {b}" for b in res["bad"]]
        for k, v in res["pages"].items():
            out["pages"][k] = max(out["pages"].get(k, 0), v)
    return out


def _weak_shaped(model: dict) -> dict:
    """照弱模型试跑时的写法变形：属性写成 {items: […]}、顶层属性不分组、source 写成字符串 "null"、键写成字符串、成员只写表名。"""
    m = copy.deepcopy(model)
    for o in m["objects"]:
        if o["properties"]:
            o["properties"] = {"items": o["properties"]}
        if o["members"]:
            o["members"] = [{"asset": x["asset"]} if i else x["asset"] for i, x in enumerate(o["members"])]
        for p in o["pointers"]:
            p.pop("role", None)
            if p["reliable"] is True and len(p["notes"]) > 3:
                p["notes"] = "回写不完整：100 张审批单里仅 55 张（通过的）回写了 opp_id，审批中、驳回为空，用它连会一对一多变多"
    next(o for o in m["objects"] if o["name"] == "产品")["source"] = "null"
    next(o for o in m["objects"] if o["name"] == "客户")["key"] = "cust_id"
    return m


def _junk(model: dict) -> dict:
    m = copy.deepcopy(model)
    o = m["objects"][0]
    o.pop("pointers", None)
    o.pop("members", None)
    o["key"] = "opp_id"
    o["state"] = [{"name": "只有名字"}]
    o["classifications"] = "x"
    o["properties"] = "不是数组"
    m["objects"][1]["pointers"] = "不是数组"
    m["objects"][2]["pointers"] = [{"asset": "DIM_CUSTOMER", "column": "cust_id"}, "不是对象", {"asset": "DWB_OPP_INFO_D"}]
    m["objects"][3].pop("source", None)
    m["objects"][3]["pointers"] = [{"asset": "DWB_OPP_INFO_D", "column": "prod_code", "reliable": "否", "verification": "data"}]
    m["objects"][4]["holders"] = "x"
    m["actions"][0].pop("recorded_in", None)
    m["actions"][0]["acts_on"] = ["机会点"]
    m["actions"][1]["recorded_in"] = [{"asset": "DWB_OPP_INFO_D", "columns": "apply_no"}]
    m["issues"] = [{"kind": "没内容"}, "x"]
    m["notes"] = {"items": "x"}
    m["objects"].append({"name": "没主表也没指向", "source": None, "key": {}, "members": [], "pointers": []})
    return m


def test_object_view_renders_every_page_for_reference_weak_shaped_and_junk_models(opp_built):
    facts, ev = opp_built["facts"], opp_built["evidence"]
    for label, model in (("参考模型", opp_built["model"]), ("弱模型写法", _weak_shaped(opp_built["model"])), ("缺字段", _junk(opp_built["model"]))):
        out = _all_tabs(om.render_html(om.materialize(model, facts, ev, object_dir=str(opp_built["root"])), facts))
        assert out["bad"] == [], (label, out)
        assert all(out["pages"].get(p, 0) > 50 for p in PAGES), (label, out)


def test_object_view_shows_direct_joins_on_hover_and_in_the_matrix(opp_built):
    """人要能看出来谁能直连谁：矩阵页同一列里有两张表；悬停一张表的提示里列着可直接连接的表。"""
    facts, ev = opp_built["facts"], opp_built["evidence"]
    html = om.render_html(om.materialize(opp_built["model"], facts, ev, object_dir=str(opp_built["root"])), facts)
    matrix = _run(html, "#matrix")
    # 矩阵：机会点那一列里有预测表和方案表、审批表；客户经理那一列里有机会点表和客户表
    assert matrix["pages"]["p-matrix"] > 1000
    payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
    node = next(n for n in payload["model"]["nodes"] if n["asset"] == "DWB_OPP_PLAN_D")
    assert node["direct"]["机会点"] == ["DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D"] and node["direct"]["客户"] == ["DWB_OPP_INFO_D", "DWB_OPP_APPROVAL_D"]
    assert "可直接连接" in html and "同一条线上的任意两站直达" in html and "指向同一个对象的任意两组键可以直接相等 join" in html


def test_object_view_still_shows_other_pages_when_one_page_fails(opp_built):
    """兜底本身也要灵：硬塞一个渲染不出来的东西，只有那一页报错，别的页照常。"""
    html = om.render_html(om.materialize(opp_built["model"], opp_built["facts"], opp_built["evidence"]), opp_built["facts"])
    html = html.replace("function renderAct() {", "function renderAct() { throw new Error('boom');", 1)
    out = _run(html, "#network")
    assert out["bad"] == ["p-act"] and out["pages"]["p-overview"] > 50 and out["pages"]["p-src"] > 50 and out["pages"]["p-network"] > 50


def test_asset_manual_view_renders_every_page(opp_assets):
    name, (d, m, _r) = next(iter(opp_assets.items()))
    html = oam.render_html(oam.materialize(m, d))
    out = _run(html)
    assert out["bad"] == [] and all(v > 20 for v in out["pages"].values()), out
    assert 'class="crow"' in html and "全部展开" in html and "还没有解释的意外" in html       # 列目录的行可折叠；只显示没解释的意外
    assert len(out["pages"]) == 8 and "p-profile" not in out["pages"]       # 概览 / 一行 / 取数 / 列目录 / 度量 / 加工事实 / 验证 / 矛盾（数据画像页签已并入）

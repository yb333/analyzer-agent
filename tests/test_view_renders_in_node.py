"""两份自带数据的网页视图，在 Node 里真的跑一遍渲染脚本（test_template_syntax.py 只查语法）。

页面给人看，模型由模型写——写得再不规范，页面也不该白屏。弱模型试跑时就栽过一次：它把组成部分的属性写成
{"items": […]}，检查没报提醒，网页却整页空白。这里拿三种载荷跑模板脚本：参考模型、照弱模型写法变形的模型、
到处缺字段的模型——要求每一页都渲染出内容，没有一页落到「这一页没能渲染」。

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
const stub = () => ({ innerHTML: '', textContent: '', title: '', dataset: {}, style: {},
  classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
  addEventListener() {}, scrollIntoView() {}, querySelector() { return null; }, querySelectorAll() { return []; },
  dispatchEvent() {}, getAttribute() { return null; }, setAttribute() {} });
global.document = { getElementById: (id) => (els[id] = els[id] || Object.assign(stub(), { textContent: id === 'payload' ? PAYLOAD : '' })),
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: stub, title: '',
  body: Object.assign(stub(), {}) };
global.window = { scrollTo() {}, addEventListener() {} };
global.history = { replaceState() {} };
global.location = { hash: '' };
'''


def _run(html: str) -> dict:
    payload = re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1)
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    code = f"const PAYLOAD = {json.dumps(payload)};\n{HARNESS}\n{script}\n" + \
           "console.log(JSON.stringify({bad: Object.entries(els).filter(([id, el]) => el.innerHTML.includes('没能渲染')).map(([id]) => id), " \
           "pages: Object.fromEntries(Object.entries(els).filter(([id]) => id.startsWith('p-')).map(([id, el]) => [id, el.innerHTML.length]))}));"
    try:
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    except FileNotFoundError:
        pytest.skip("Node.js 未安装，跳过页面脚本渲染检查")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def _weak_shaped(model: dict) -> dict:
    """照弱模型试跑时的写法变形：组成部分的属性写成 {items: […]}、顶层属性不分组、失效原因写得很长、键的方向反着写。"""
    m = copy.deepcopy(model)
    for p in m["parts"]:
        p["properties"] = {"items": p["properties"]}
    m["properties"] = [it for g in m["properties"] for it in g["items"]]
    for r in m["relations"]:
        for k in r.get("keys", []):
            if k.get("reliable") is False:
                k.pop("issue_on", None)
                k["issue"] = "回写不完整：100 张审批单里仅 55 张（通过的）回写了 opp_id，审批中、驳回为空，用它连会一对一多变多"
        if r.get("reliable") is None and len(r.get("keys", [])) > 1:
            k = r["keys"][-1]
            k["from"], k["to"] = k["to"], k["from"]                      # 反向通道：from 写成对端
    return m


def _junk(model: dict) -> dict:
    m = copy.deepcopy(model)
    m["relations"][0].pop("keys", None)
    m["relations"][1].pop("multiplicity", None)
    m["relations"][2]["keys"] = "不是数组"
    m["actions"][0].pop("recorded_in", None)
    m["parts"][0]["properties"] = "x"
    m["properties"][0]["items"][1]["values"] = "a、b"
    m["properties"] = {"items": "x"}
    m["object"]["state"] = [{"name": "只有名字"}]
    m["object"]["classifications"] = "x"
    m["issues"] = [{"kind": "没内容"}]
    # 内网实测又暴露的：该是数组的写成字符串、该是对象的缺着、键写反——页面都不能白屏
    m["object"].pop("key", None)
    m["object"]["identity_in"] = [{"asset": "DWB_OPP_INFO_D", "columns": "opp_id"}]
    m["object"]["classifications"] = [{"name": "c", "by": "opp_id", "values": "x"}]
    m["relations"][3]["keys"] = [{"to": {"asset": "DIM_CUSTOMER", "column": "cust_id"}}, "不是对象"]
    m["relations"][4]["multiplicity"] = "0..N:1"
    m["relations"][4]["target"] = "未接入"
    m["parts"][1]["key"] = "opp_id"
    m["actions"][1]["recorded_in"] = [{"asset": "DWB_OPP_INFO_D", "columns": "apply_no"}]
    m["sources"].append({"asset": "DWB_OPP_PLAN_D", "role": "x", "node": "不存在的节点"})
    return m


def test_object_view_renders_every_page_for_reference_weak_shaped_and_junk_models(opp_built):
    facts, ev = opp_built["facts"], opp_built["evidence"]
    pages = ("p-overview", "p-def", "p-props", "p-rel", "p-act", "p-src")
    for label, model in (("参考模型", opp_built["model"]), ("弱模型写法", _weak_shaped(opp_built["model"])), ("缺字段", _junk(opp_built["model"]))):
        out = _run(om.render_html(om.materialize(model, facts, ev), facts))
        assert out["bad"] == [], (label, out)
        assert all(out["pages"].get(p, 0) > 50 for p in pages), (label, out)


def test_object_view_still_shows_other_pages_when_one_page_fails(opp_built, tmp_path):
    """兜底本身也要灵：硬塞一个渲染不出来的东西，只有那一页报错，别的页照常。"""
    html = om.render_html(om.materialize(opp_built["model"], opp_built["facts"], opp_built["evidence"]), opp_built["facts"])
    html = html.replace("function renderRel() {", "function renderRel() { throw new Error('boom');", 1)
    out = _run(html)
    assert out["bad"] == ["p-rel"] and out["pages"]["p-overview"] > 50 and out["pages"]["p-src"] > 50


def test_asset_manual_view_renders_every_page(opp_assets):
    name, (d, m, _r) = next(iter(opp_assets.items()))
    out = _run(oam.render_html(oam.materialize(m, d)))
    assert out["bad"] == [] and all(v > 20 for v in out["pages"].values()), out
    assert len(out["pages"]) == 9 and "p-profile" in out["pages"]          # 概览 / 一行 / 取数 / 列目录 / 度量 / 加工事实 / 数据画像 / 验证 / 矛盾

"""pytest 共用夹具。对象级技能的测试都拿同一组"机会点"资产说明书当输入（建一次，全会话共用）。"""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_FIX = PROJECT_ROOT / "tests" / "fixtures" / "object_level"
for _p in (PROJECT_ROOT / "dws-pipeline-analyzer" / "references", PROJECT_ROOT / "dws-asset-ontology" / "references",
           PROJECT_ROOT / "dws-object-ontology" / "references", _FIX):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


@pytest.fixture(scope="session")
def opp_dir(tmp_path_factory) -> Path:
    """五张合成表各过一遍真实引擎、各出一份资产说明书，写成资产目录的形状（<目录>/<资产>/asset_manual.*）。

    这个目录同时就是对象目录：对象级技能登记它下面的资产目录、读各表的 asset_manual.json。
    """
    import _build_sample as gen
    from _opp_sim import make_db

    root = tmp_path_factory.mktemp("opp")
    gen.write_manuals(gen.build_assets(make_db()), root)
    return root

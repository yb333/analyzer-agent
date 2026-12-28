"""pytest 共用夹具。对象级技能的测试都拿同一组"机会点"资产当输入（建一次，全会话共用）。"""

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
def opp_assets(tmp_path_factory):
    """五张合成表各过一遍真实引擎、各出一份资产说明书（我充当模型写的参考说明书）。{资产名: (dossier, manual, 结果)}"""
    import _build_sample as gen
    from _opp_sim import make_db

    return gen.build_assets(make_db())


@pytest.fixture(scope="session")
def opp_dir(opp_assets, tmp_path_factory) -> Path:
    """资产目录的形状：<目录>/<资产>/asset_manual.*。这个目录同时就是对象目录（登记它下面的资产目录）。"""
    import _build_sample as gen

    root = tmp_path_factory.mktemp("opp")
    gen.write_manuals(opp_assets, root)
    return root


@pytest.fixture(scope="session")
def opp_built(opp_assets, tmp_path_factory) -> dict:
    """对象级流程整个走完的结果：facts、evidence、静态版与数据验证版的模型、渲染产物所在目录。"""
    import _build_sample as gen
    from _opp_sim import make_db

    return gen.build_object(tmp_path_factory.mktemp("obj_sample"), make_db(), assets=opp_assets)

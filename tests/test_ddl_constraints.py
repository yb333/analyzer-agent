"""DDL 约束解析补缺（parse_ddl_for_metadata）。

覆盖此前解析不到的写法：
- 命名约束 PRIMARY KEY：CONSTRAINT pk_x PRIMARY KEY (a, b)
- 列级 PRIMARY KEY / UNIQUE
- 表级 UNIQUE / 命名 UNIQUE
- FOREIGN KEY ... REFERENCES
- 分区方法与分区列（__table_props__.partition_method / partition_columns）
- 以约束关键字为前缀的列名（unique_flag / key_type）不再被整列丢掉

运行:
    pytest tests/test_ddl_constraints.py -v
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))

from engine import parse_ddl_for_metadata  # noqa: E402


def _meta(tmp_path, ddl: str, table: str = "t"):
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir(parents=True, exist_ok=True)
    (ddl_dir / f"{table}.sql").write_text(ddl, encoding="utf-8")
    return parse_ddl_for_metadata(str(ddl_dir), table)


class TestPrimaryKeyForms:
    def test_named_constraint_primary_key(self, tmp_path):
        """CONSTRAINT pk_x PRIMARY KEY (a, b) → a、b 的 is_pk=True。"""
        meta = _meta(tmp_path, """CREATE TABLE dws.t (
          cust_id VARCHAR(64) NOT NULL,
          data_date DATE NOT NULL,
          amt DECIMAL(18,2),
          CONSTRAINT pk_t PRIMARY KEY (cust_id, data_date)
        )""")
        assert meta["cust_id"]["is_pk"] is True
        assert meta["data_date"]["is_pk"] is True
        assert meta["amt"]["is_pk"] is False

    def test_unnamed_primary_key_still_works(self, tmp_path):
        """旧行为不回归：行级 PRIMARY KEY (a, b)。"""
        meta = _meta(tmp_path, "CREATE TABLE t (a INT, b INT, PRIMARY KEY (a, b))")
        assert meta["a"]["is_pk"] is True and meta["b"]["is_pk"] is True

    def test_column_level_primary_key(self, tmp_path):
        """列级写法：id NUMBER(10) PRIMARY KEY。"""
        meta = _meta(tmp_path, "CREATE TABLE t (id NUMBER(10) PRIMARY KEY, v VARCHAR(8))")
        assert meta["id"]["is_pk"] is True
        assert meta["id"]["type"].upper().startswith("NUMBER")
        assert meta["v"]["is_pk"] is False


class TestUniqueKeys:
    def test_named_unique(self, tmp_path):
        meta = _meta(tmp_path, """CREATE TABLE t (
          id INT, cert_no VARCHAR(32), dt DATE,
          CONSTRAINT uk_cert UNIQUE (cert_no, dt)
        )""")
        assert meta["cert_no"]["is_unique"] is True
        assert meta["dt"]["is_unique"] is True
        assert meta["id"]["is_unique"] is False
        assert meta["__table_props__"]["unique_keys"] == [["cert_no", "dt"]]

    def test_unnamed_unique(self, tmp_path):
        meta = _meta(tmp_path, "CREATE TABLE t (a INT, b INT, UNIQUE (a))")
        assert meta["a"]["is_unique"] is True
        assert meta["__table_props__"]["unique_keys"] == [["a"]]

    def test_column_level_unique(self, tmp_path):
        meta = _meta(tmp_path, "CREATE TABLE t (code VARCHAR(8) UNIQUE, note VARCHAR(8))")
        assert meta["code"]["is_unique"] is True
        assert meta["note"]["is_unique"] is False

    def test_no_unique_no_key(self, tmp_path):
        """没有唯一约束时不写 unique_keys（形态不膨胀）。"""
        meta = _meta(tmp_path, "CREATE TABLE t (a INT)")
        assert "unique_keys" not in meta.get("__table_props__", {})


class TestForeignKeys:
    def test_foreign_key_with_ref_columns(self, tmp_path):
        meta = _meta(tmp_path, """CREATE TABLE t (
          id INT, region_id VARCHAR(16),
          CONSTRAINT fk_region FOREIGN KEY (region_id) REFERENCES dws.dim_region (region_id)
        )""")
        fks = meta["__table_props__"]["foreign_keys"]
        assert fks == [{"columns": ["region_id"], "ref_table": "dws.dim_region",
                        "ref_columns": ["region_id"]}]

    def test_foreign_key_without_ref_columns(self, tmp_path):
        """REFERENCES 不带列清单时 ref_columns 为空（不猜被引用列）。"""
        meta = _meta(tmp_path, "CREATE TABLE t (id INT, r_id INT, FOREIGN KEY (r_id) REFERENCES dim_r)")
        fks = meta["__table_props__"]["foreign_keys"]
        assert fks[0]["columns"] == ["r_id"] and fks[0]["ref_columns"] == []


class TestPartitionColumns:
    def test_range_partition_columns(self, tmp_path):
        meta = _meta(tmp_path, """CREATE TABLE t (a INT, dt DATE)
          PARTITION BY RANGE (dt) (PARTITION p1 VALUES LESS THAN ('2027-01-01'))""")
        props = meta["__table_props__"]
        assert props["partition_method"] == "RANGE"
        assert props["partition_columns"] == ["dt"]
        assert props["partition_by"].startswith("PARTITION BY RANGE")

    def test_list_and_composite(self, tmp_path):
        meta = _meta(tmp_path, "CREATE TABLE t (a INT, b INT, r VARCHAR(4)) PARTITION BY LIST (r)")
        assert meta["__table_props__"]["partition_columns"] == ["r"]
        meta2 = _meta(tmp_path / "x", "CREATE TABLE u (a INT, b INT) PARTITION BY (a, b)", "u")
        assert meta2["__table_props__"]["partition_columns"] == ["a", "b"]

    def test_expression_partition_not_guessed(self, tmp_path):
        """括号组里是表达式（TRUNC(dt)）时不给 partition_columns。"""
        meta = _meta(tmp_path, "CREATE TABLE t (dt DATE) PARTITION BY RANGE (TRUNC(dt))")
        assert "partition_columns" not in meta["__table_props__"]

    def test_partition_alone_writes_props(self, tmp_path):
        """只有分区、没有约束时 __table_props__ 照常存在。"""
        meta = _meta(tmp_path, "CREATE TABLE t (dt DATE) PARTITION BY RANGE (dt)")
        assert "__table_props__" in meta


class TestKeywordPrefixedColumns:
    def test_unique_and_key_prefixed_columns_kept(self, tmp_path):
        """unique_flag / key_type / check_flag 是字段，不是约束行。"""
        meta = _meta(tmp_path, """CREATE TABLE t (
          id INT, unique_flag CHAR(1), key_type VARCHAR(8), check_flag CHAR(1), primary_ind CHAR(1)
        )""")
        for col in ("unique_flag", "key_type", "check_flag", "primary_ind"):
            assert col in meta, f"{col} 被当成约束行丢掉了"
            assert meta[col]["is_unique"] is False
            assert meta[col]["is_pk"] is False


class TestCatalogShape:
    def test_is_unique_always_present(self, tmp_path):
        """每个字段条目都有 is_unique 键（消费方不必判有无）。"""
        meta = _meta(tmp_path, "CREATE TABLE t (a INT, b INT, PRIMARY KEY (a))")
        assert set(meta["a"]) >= {"type", "comment", "nullable", "default_value",
                                  "is_pk", "is_unique", "is_distribute_key"}
        assert set(meta["b"]) == set(meta["a"])

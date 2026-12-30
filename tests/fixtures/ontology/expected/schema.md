# 资产说明书结构（schema 2.0）

一张资产一份说明书，JSON 对象，由你从头写（`prepare` 阶段会落一份空骨架 `manual_skeleton.json`，另存为 `manual.json` 再填）。五个要素：一行是什么、取数规则、列目录（按族）、度量口径、矛盾。

| 字段 | 必填 | 写什么 |
|---|---|---|
| `schema_version` | 是 | 固定写 "2.0" |
| `asset` | 是 | 资产目录名（概要抬头里的名字），原样填 |
| `background` | 否 | 背景资料（可选）：建设背景、设计思路等，能读就读。每项 source（资料名）、readable（true/false）、used_for（用在了哪些信息上） |
| `row` | 是 | 一行是什么 |
| `row.one_sentence` | 是 | 一句话说清这张表 |
| `row.subject` | 是 | 关于哪个业务对象 |
| `row.kind` | 是 | 类型：object（对象当前态） / event（事件） / observation（观测） / unknown（未定（证据不足））；建议值，可自己写 |
| `row.grain_fields` | 是 | 粒度键：哪几列唯一确定一行（字段编号） |
| `row.unique_key` | 否 | 这张表有没有唯一键：确实没有唯一键（事件流水、允许重复的记录）就写 false——粒度键照样写，验证时用一笔检查证明它确实重复（如 key_cnt < row_cnt、dup_cnt > 0），成立照样到已验证；不写按有唯一键算 |
| `row.time_basis` | 否 | 时间口径（快照还是流水、按什么时间） |
| `row.update_frequency` | 否 | 更新频率 |
| `row.evidence` | 否 | 依据：指向概要 / 列清单里的事实；数据验证过的写检查编号（如 C003） |
| `row.confirmation` | 否 | 确认程度：static（从草稿里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，如 C003；成立或不成立都算）；不写按 static |
| `access_rules` | 是 | 取数规则 |
| `access_rules.must_filters` | 否 | 必带条件。每项 condition（条件：能直接拼进 WHERE 的 SQL 片段，如 data_date = '<数据日期>'——占位符只用 <数据日期>，工具执行时会换成实际日期；说明文字写在 why 里，不要混进 condition）、why（为什么必带）、fields（涉及的列）、evidence |
| `access_rules.partition` | 否 | 分区 |
| `access_rules.partition.column` | 否 | 分区列（字段编号） |
| `access_rules.partition.how_to_pick_latest` | 否 | 怎么取最新一期 |
| `access_rules.partition.data_range` | 否 | 数据范围 |
| `access_rules.partition.evidence` | 否 | 依据 |
| `access_rules.freshness` | 否 | 数据新鲜度 |
| `access_rules.counting_notes` | 否 | 计数和加总的注意点 |
| `access_rules.evidence` | 否 | 依据 |
| `catalog` | 是 | 列目录 |
| `catalog.groups` | 是 | 族：**每一列恰好属于一个族**，技术列单独成族；按业务概念归，不要按列顺序切。每项 id（P01…）、name（业务名）、aliases（同义说法）、meaning（这一族的含义）、fields（成员列的字段编号；可以写模板编号 T01 代指它的全部成员）、axis（变化轴）、unit（单位）、nullable_meaning（空值是什么意思）、evidence、confirmation。族的角色不用写，由成员列的角色推出来 |
| `catalog.roles` | 否 | 每列的角色：字段编号 → 关系 relation / 维度 dimension / 标签 label / 度量 measure / 属性 attribute / 审计 audit。骨架按线索预填了初始值（中文），由你改；写别的词也行，按属性探索。粒度不设角色——哪几列在粒度键里由 row.grain_fields 声明。角色的意思：关系＝指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id；维度＝属于哪一类：取值有限、有码表，用来分组筛选（时间列也算）；标签＝加工规则打上的判定结果：名字像 is_/flag_/ind，值是 Y/N、0/1 这类——不管是谁加工的，带过来也算；度量＝可以加总的数：聚合 / 透视 / 窗口加工出来的，或名字像金额数量；属性＝主体自身的描述内容：名称、地址、日期、备注——不是指向谁、不是分类、不是多少；审计＝加工过程留下的技术字段：常量 / 批次变量、列名像审计列 |
| `metrics` | 是 | 度量口径 |
| `metrics.measures` | 否 | 度量。每项 name、group（想挂在哪个族上展示就填它的编号，可省；度量的列不必都在这个族里）、fields、definition、template（算法模板）、filters、time_window、additive（一句话：能不能加总、怎么加）、unit、evidence、confirmation |
| `metrics.enums` | 否 | 枚举。每项 field、name、values（每项 value、label）、evidence、confirmation |
| `metrics.rules` | 否 | 分类规则。每项 name、fields、text（规则内容）、template、evidence、confirmation（这条规则有没有被数据验证过） |
| `conflicts` | 是 | 矛盾：只放事实之间对不上的地方，没有就留空数组。每项 kind（随手写是什么矛盾）、text、fields、evidence（哪两件事对不上、各自从哪看到） |

## 工具只守两条底线，其余只提醒（不拦出稿）

1. **列要全**：每一列恰好属于一个族（`catalog.groups[].fields`），技术列单独成族。没归的列是缺口，`--stage check` 会列出来。
2. **查没查数据要如实**：状态升到「已验证」，要求你声明的粒度键恰好被一笔成立的检查验证过（`--stage log --fields <粒度键> --claim …`）。写了 `data` 的信息要在 evidence 里引用检查编号（成立或不成立都算）。

不成立的检查要有下文：主张和数据冲突，要么改说明书、要么写进 conflicts，都在依据里引用那笔的编号；没引用的是缺口。说明书声明的枚举取值和数据不一致（多出来的值没写进 conflicts）也是缺口。

其余都只是提醒：角色或用词不在建议范围、枚举取值在表达式原文和记下的实际取值里都找不到、必带条件没提到所列的列、没写依据、矛盾没带依据、某个族像按列顺序切的。说明书照样出，提醒写在抬头。
族怎么归、每列是什么角色、一行是什么，由你判断；骨架预填的只是初始值（每列的角色、名字同干的簇、技术列）。
**没有待确认清单**：输入的事实是稳定的，产出就是确定的；只有事实之间对不上才进 `conflicts`。

说明书只说**这张表自己的情况**。这张表和别的表怎么连，资产级不知道，也不在这里记——关系要到对象级（技能 `dws-object-ontology`，读本技能出的各表 asset_manual.json）才找。工具会把自己从知识草稿里取的加工事实（目标表、来源表、加工里的关联）补进 `facts`，不用你写。

# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；**结果选 JSON 输出，原样存成文件**（dbkit 返回的
{ok, data, columns, count} 整个存下来，一个文件一条语句的结果），然后记一笔：

    python {skill_dir}/run.py --asset-dir {资产目录} --stage log --purpose "这次检查想确认什么" --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --sql "SELECT …" --result-file r.json

**先试算，再落账**（结果已经在本地，不用再扫库）：加 `--try` 只算不记，工具当场告诉你 成立 / 不成立 / 判不了、数据实际是什么、
每列的实测摘要；看完再决定怎么写。不成立时：恒等式 → 落账并写进矛盾；探索性的猜测 → 改成阈值写法或去掉主张，再落账。

两种记录，别混着写：
    恒等式断言   验证一个恒等式——唯一性、两列一致、按定义重算：写成精确的等式或取值名单
                key_cnt = row_cnt      diff_cnt = 0      a_name = b_name      v in ('个人', '企业')
    实测 + 阈值  探索事实——取值有哪些、几种组合、分布：写合理范围，不猜精确值
                distinct(v) <= 10      max(share) < 0.9      null_rate < 0.05      all(n > 0)

- `--kind` 随手填一个词（唯一性 / 一致性 / 重算 / 取值 / 分布…），只用于展示
- `--fields` 这次检查涉及哪些列（编号或列名，可省）
- `--claim` 一句能判真假的主张：不写函数就是工具按结果逐行算、全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in、is null / is not null 都认
- 结果是多行也不用改成一行：按列汇总再比写 `max(n) < 100`、`sum(diff_cnt) = 0`、`count(v) = 4`、`distinct(v) = 3`、
  `count_rows() = 0`；按行判写 `all(cnt > 0)`、`any(status = '失败')`
- 某一行的值是空：这一行算不出真假，不判违规，工具会数清有几行没参与（想连空值一起判就写 `v is null or …`）
- 让 SQL 返回一行数字，主张对着数字写，最不容易判不了。结果为空、列名对不上、dbkit 报错、结果被截断（count 比返回的行数多）
  都会记「判不了」并说清原因——截断的缩小范围重跑
- **不成立不是结论，是待办**：工具会把数据实际是什么摆出来。恒等式不成立 → 改说明书或写进 conflicts，并在依据里引用这笔的编号；
  SQL 写错了 → 改了重查，重查后在依据里写「C003 当时写错，C004 重查成立」。没有下文的不成立检查，`--stage check` 报缺口

常见写法：
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"                        -- 恒等式
    一致性        SELECT SUM(CASE WHEN a.x <> b.y THEN 1 ELSE 0 END) AS diff_cnt FROM t a JOIN u b ON a.k = b.k
                  --claim "diff_cnt = 0"                             -- 恒等式
    非空          SELECT SUM(CASE WHEN col IS NULL THEN 1 ELSE 0 END) AS null_cnt FROM t
                  --claim "null_cnt = 0"                             -- 恒等式
    判空          SELECT col AS v, COUNT(*) AS n FROM t GROUP BY col        -- 分组结果里有一组是空值：明写它该不该在
                  --claim "v is null or v in ('个人', '企业')"
    取值          SELECT col AS v, COUNT(*) AS n FROM t GROUP BY col        -- 探索：写阈值，不猜名单
                  --claim "distinct(v) <= 10 and max(n) / sum(n) < 0.9"
    分布          SELECT stage_code, COUNT(*) AS n FROM t GROUP BY stage_code
                  --claim "max(n) / sum(n) < 0.6"                      -- 阈值：最大的一组不超过 60%
    按定义重算    SELECT SUM(CASE WHEN ABS(a - (b + c)) > 0.01 THEN 1 ELSE 0 END) AS diff_cnt FROM t
                  --claim "diff_cnt = 0"                             -- 恒等式


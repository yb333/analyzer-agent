# 对象语义模型结构（schema 1.0）

一组表的资产说明书 → 一份对象语义模型。JSON 对象，由你从头写（`prepare` 阶段会落一份空骨架 `model_skeleton.json`，另存为 `model.json` 再填）。它回答：这个对象是什么、有哪些属性和组成部分、和别的对象怎么连、身上会发生什么、每张表在模型里是什么角色。

**关系与动作用名字互相引用，不设编号；不存取数路径**——路径在提问时从关系里现算。

| 字段 | 必填 | 写什么 |
|---|---|---|
| `schema_version` | 是 | 固定写 "1.0" |
| `object` | 是 | 对象本身 |
| `object.name` | 是 | 对象名：这组表共同描述的那个对象（各表说明书 row.subject 里最贴切的那个说法） |
| `object.definition` | 是 | 定义：一句话说清这个对象是什么 |
| `object.source` | 是 | 主数据源：哪个资产的说明书把这个对象当作主体（填资产名） |
| `object.grain` | 否 | 一行是什么，如「每个机会点一行」 |
| `object.key` | 是 | 对象标识 |
| `object.key.name` | 否 | 标识的业务名，如「机会点编号」 |
| `object.key.column` | 是 | 标识列：在主数据源里唯一确定一个对象的列名 |
| `object.identity_in` | 否 | 在各张表里怎么认出它。每项 asset、columns（用它里面的哪几列认出对象）、unique（在这张表里一个对象是否只有一行）、how（一句话） |
| `object.state` | 否 | 状态：阶段、结果这类会变的取值。每项 name、asset、column（取值列）、code_column（代码列，可省）、values（取值）、flow（流转，用 → 写成一行，分叉用 ｜，如「进行中 → 已赢 ｜ 已输」）、note、evidence、confirmation |
| `object.classifications` | 否 | 分类：按某一列把对象分成几类。每项 name、by（asset、column）、values（每项 value、count）、evidence、confirmation |
| `object.time_basis` | 否 | 时间口径 |
| `object.count` | 否 | 现有多少个（查过数据才填） |
| `object.evidence` | 否 | 依据：指向各表说明书里的事实；数据验证过的写检查编号（如 O003） |
| `object.confirmation` | 否 | 确认程度：static（从各表说明书里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，如 O003；成立或不成立都算）；不写按 static |
| `properties` | 是 | 属性，按组：对象自己有的东西。每项 name（组名）、items（每项 name、source（asset、family 族的编号、column）、measure（度量的口径）、values、copies（别处的副本：asset、family、note）、evidence、confirmation） |
| `parts` | 是 | 组成部分：挂在对象下面的明细 / 度量（它们不是独立的对象）。每项 name、kind（随手写：明细 / 度量 / …）、source（资产名）、grain（这个部分的粒度）、key（它自己的键）、attach_key（用来挂在对象上的列）、cardinality（如 1:N）、per_object（每个对象平均有几个）、properties（**数组**，每一项就是一个属性，写法同上面临属性 items 里的一项：name、source、measure、values、copies…）、carried_copies（表里另带的副本：asset、columns、note）、evidence、confirmation |
| `relations` | 是 | 关系：对象和组成部分、关联对象、来源之间怎么连。每项 kind（类型，自己起名：组合 / 来源 / 关联 / …）、name（关系的名字，别处靠名字引用它）、from、to（对象名 / 组成部分名 / 关联对象名）、multiplicity（from、to 两端的基数，如 1 / 0..1 / 0..N）、keys（关联键：每项 from（asset、column）、to（asset、column；对端没有数据源时可省）、reliable（这组键能不能用于取数）、issue（失效的原因，一句短话）、issue_on（失效的是哪一侧的列：from / to；不写就按「不在主数据源里的那一侧」算）、note），target（对端没有数据源时：known=false、note）、produced_by / changed_by（哪个动作产生 / 改变这条关系，填动作名）、warn（图上标的一句短话）、evidence、confirmation、notes |
| `actions` | 是 | 动作：对象身上会发生的事，以及记录在哪。每项 name（别处靠名字引用它）、acts_on（作用于谁：对象名或组成部分名）、effect（带来什么改变）、recorded_in（记录在哪：每项 asset、columns）、basis（依据：事件记录 / 状态快照 / 数据推断，随手写）、evidence、confirmation、notes |
| `sources` | 是 | 数据映射：输入的每张表在模型里是什么角色。每项 asset（资产名）、role（角色：主数据源 / 组成部分的数据源 / 关联对象的数据源 / 不属于本对象 …随手写）、grain（这张表一行是什么，一句话，可省）、node（这张表挂在哪个逻辑节点下面：组成部分名 / 关联对象名 / 对象名——一个节点下有多张表时才需要写，不写按模型里的引用算）、node_role（它在这个节点里是什么：主表 / 明细 / 扩展 …随手写）、attach_key（靠哪几列挂在节点的主表上，可省）、note（是重复接入的表就在这里注明） |
| `issues` | 是 | 一致性问题：数据检查发现的、数据与模型对不上的地方，没有就留空数组。每项 kind、text、affects（影响到哪些关系或动作，填名字）、evidence |
| `notes` | 否 | 说明：怎么读这份模型 |

## 关系怎么写

- `kind` 自己起名，不设枚举。视图只按关键词决定节点摆在哪一边（来源 / 派生 / 转化类放上边），线型只表达验证与否。
- `multiplicity` 写两端的基数：`1`（恰好一个）、`0..1`（可有可无）、`0..N`（零到多个）、`1..N`（至少一个）。两端都有数据的关系，基数要用数据查过再写。
- `keys` 可以有多组：能用于取数的 `reliable: true`；失效的（冗余副本过期、回写不完整）标 `reliable: false` 并在 `issue` 里写一句原因。
- 证据分三等，写在 `evidence` 里：各表说明书 `facts.relations` 里有的（加工中已关联）> 物理来源相同（血缘同源）> 只凭同名列、经数据验证。没有字段可连的两张表不要硬凑。
- 对端没有数据源的对象（如只有一列产品代码）照样写关系，`target` 里写 `known: false`，keys 里只写本方那一列。

## 工具只守两条底线，其余只提醒（不拦出稿）

1. **每张表都有角色，且依据是校验过的**：输入的每张表都要在 `sources` 里（不属于这个对象的也写一笔，role 里说明），每张表的资产说明书都要已验证（校验过才能作为依据，不然对象级又得自己跑一遍）；名字引用要能落地——表名、列名、族编号、关系指向的节点、动作名都要真存在，名字不能重复；对象标识列要在主数据源的粒度键里。做不到是缺口，`--stage check` 会全量列出。
2. **查没查数据要如实**：写了 `data` 的信息要在 evidence 里引用检查编号（成立或不成立都算）。状态升到「已验证」要求：主数据源的资产说明书已验证，且两端都有数据的每条关系都引用了有结论的检查。

其余都只是提醒，不影响出稿：必填的数组是空的、关系没写关联键、没写基数、没写依据。模型照样出，提醒写在抬头。
哪些表算同一个对象、关系叫什么、基数是多少，由你判断；概要里「同名列」「加工里已关联的」只是事实。

# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；把结果原样存成文本文件
（表头一行 + 数据行；CSV、制表符、竖线、Markdown 表格都认；dbkit 输出末尾的 `_N rows in … ms_` 脚注、BOM、
表格边框会自动丢掉），然后记一笔：

    python {skill_dir}/run.py --object-dir {对象目录} --stage log --purpose "这次检查想确认什么" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "SELECT …" --result-file r.txt

- `--kind` 随手填一个词（引用完整性 / 基数 / 冗余一致性 / 唯一性 …），只用于展示
- `--assets` 这次检查涉及哪些表（资产名，逗号分隔，可省）
- `--claim` 一句能判真假的主张：不写函数就是工具按结果逐行算、全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认
- 结果是多行也不用改成一行：按列汇总再比写 `max(orphan_rate) < 0.01`、`sum(diff_cnt) = 0`、`count(v) = 4`、
  `distinct(v) = 3`、`count_rows() = 0`；按行判写 `all(cnt > 0)`、`any(status = '失败')`
- 让 SQL 返回一行数字，主张对着数字写，最不容易判不了。结果为空或列名对不上，工具会记「判不了」
- 写了 `data`（数据验证过）的信息，在它的 evidence 里引用检查编号（如 `O003`，成立或不成立都算）

对象级常见的写法（跨表，别忘带上各表的必带条件，如数据日期）：
    引用完整性    SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_plan_d p
                  LEFT JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id AND o.data_date = p.data_date
                  WHERE p.data_date = '2026-12-18' AND o.opp_id IS NULL
                  --claim "orphan_cnt = 0"
    基数          SELECT COUNT(*) AS no_child_cnt FROM dws.dwb_opp_info_d o
                  WHERE o.data_date = '2026-12-18' AND NOT EXISTS (SELECT 1 FROM dws.dwb_opp_plan_d p WHERE p.opp_id = o.opp_id)
                  --claim "no_child_cnt = 0"
    冗余一致性    SELECT SUM(CASE WHEN p.cust_id <> o.cust_id THEN 1 ELSE 0 END) AS diff_cnt FROM … JOIN …
                  --claim "diff_cnt = 0"
    多行再汇总    SELECT o.cust_id, COUNT(*) AS n FROM … GROUP BY o.cust_id        -- 按列汇总：没有一个客户占过半
                  --claim "max(n) / sum(n) < 0.5"
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"


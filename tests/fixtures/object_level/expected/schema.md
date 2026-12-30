# 对象语义模型（网）结构（schema 2.2）

各表的资产说明书 → 一张对象语义模型（网）。节点是表，边是表和表之间经验证的连接，对象是一圈表 + 定义。JSON 对象，由你一块一块写：`prepare` 落的 `model_skeleton.json` 里预填了显而易见的对象块，把一块复制出来改好，`--stage put --file 块.json` 合并进网（块是 `{"object": {…}}`；动作、问题、说明是另一块 `{"actions": […], "issues": […], "notes": […]}`）。

**你写的只有四样**：对象块（定义、主表、键、成员表）、指进来的指向（哪张表的哪一列装的是这个对象的标识、对到哪一列、角色名）、对象之间的关系名（有指向的每一对对象起一个不超过 4 个字的名字）、动作与问题。边只到主表、同一个对象的两组键可以直接 join、哪几对对象有关系——都是工具从指向推出来的，不用你画。

**对象与动作用名字互相引用，不设编号；不存取数路径**。

| 字段 | 必填 | 写什么 |
|---|---|---|
| `schema_version` | 是 | 固定写 "2.2" |
| `objects` | 是 | 对象（网上的圈）：每个对象一块，一块一块写、一块一块合并（`--stage put --file 块.json`） |
| `actions` | 是 | 动作：对象身上会发生的事，以及记录在哪 |
| `issues` | 是 | 一致性问题：数据检查发现的、数据与模型对不上的地方，没有就留空数组 |
| `relations` | 否 | 对象之间的关系：有指向的每一对对象起一个名字（不超过 4 个字），全网图边上的标签就是它 |
| `notes` | 否 | 说明：怎么读这份模型 |
| `objects[].name` | 是 | 对象名：这一圈表共同描述的那个对象（业务叫法） |
| `objects[].definition` | 是 | 定义：一句话说清这个对象是什么 |
| `objects[].source` | 是 | 主表（老家）：一行一个对象、别的表指着它的那张表（填资产名）；网里没有它的主表就写 null |
| `objects[].key` | 是 | 对象标识 |
| `objects[].key.name` | 否 | 标识的业务名，如「机会点编号」 |
| `objects[].key.column` | 否 | 标识列：在主表里唯一确定一个对象的列名（source 为 null 时可空） |
| `objects[].grain` | 否 | 一行是什么，如「每个机会点一行」 |
| `objects[].state` | 否 | 状态：阶段、结果这类会变的取值。每项 name、asset、column（取值列）、code_column（代码列，可省）、values（取值）、flow（流转，用 → 写成一行，分叉用 ｜，如「进行中 → 已赢 ｜ 已输」）、note、evidence、confirmation |
| `objects[].classifications` | 否 | 分类：按某一列把对象分成几类。每项 name、by（asset、column）、values（每项 value、count）、evidence、confirmation |
| `objects[].time_basis` | 否 | 时间口径 |
| `objects[].count` | 否 | 现有多少个（查过数据才填） |
| `objects[].members` | 是 | 成员：归这个对象的表（主表也列进来）；一张表只归一个对象。每项 asset（资产名）、role（这张表在对象里是什么：主表 / 明细 / 观察记录 / 同一对象的另一份数据 …随手写）、note |
| `objects[].pointers` | 否 | 指进来的指向：哪些表的哪一列装的是这个对象的标识、对到对象的哪一列——网的底料，边和直连都从它推出来。每项 asset、column（哪张表的哪一列）、to（指到对象的哪一列：有主表就是主表里装这个对象标识的列，如 opp_id；没有主表就写逻辑列名，如 emp_id。不写按对象块的 key.column——绝大多数表在库里没有主键，这一列由你按说明书和跨表事实来定，不要指望库里的主键）、role（角色名：这列在这张表里叫什么，如 所属机会点 / 审批人 / 客户经理——取数时按它挑键）、reliable（false = 这组键不能用于取数，要在 issue 里写一句原因）、issue、evidence、notes。指向同一对象的多组列都记进来（一张表对一个对象只有一条边，边里带几组键） |
| `objects[].properties` | 否 | 属性，按组：对象自己有的东西。每项 name（组名）、items（每项 name、source（asset、family 族的编号、column）、measure（度量的口径）、values、copies（别处的副本：asset、family、note）、evidence、confirmation） |
| `objects[].evidence` | 否 | 依据：指向各表说明书里的事实；数据验证过的写检查编号（如 O003） |
| `objects[].confirmation` | 否 | 确认程度：static（从各表说明书里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，如 O003；成立或不成立都算）；不写按 static |
| `objects[].notes` | 否 | 说明 |

## 对象怎么划

- 先找锚：老家 = 粒度键去掉分区列后只剩一列的表，那一列是一个身份的键（概要里的老家表）。被别的表指着的锚多半是一个对象。
- 再归表：每张表问一句「它的行离开哪个身份就没意义」——离开机会点就没意义的（方案、预测、审批产品）归机会点的 members；自己有身份、被多个对象引用的（客户、产品）独立成对象；粒度键和某张老家表相同的，多半是同一对象的另一份数据。
- 后起名：对象名用业务叫法，定义、状态、分类照各表说明书里的事实写。一张表只归一个对象；圈画大画小不影响边。
- 没有主表的对象（网里只有指向它的列、没有以它为键的表——比如员工、组织这种没做过资产分析的维度）：照样建对象，`source` 写 null、`key.column` 可空，把指向它的列记进 pointers（to 写逻辑列名）。网里它是一个虚节点：指着它的表都连到它上面；它有两组以上指向时工具起草两两对照的弱验证（这些列装的是不是同一批标识）。

## 指向怎么写

- 指向记在**被指向的对象**里：`DWB_OPP_PLAN_D.opp_id` 指向机会点，就写在机会点块的 pointers 里（to 写机会点主表里的 opp_id）。指向同一对象的表各自一条边到主表。
- to 是「对到对象的哪一列」：绝大多数表在库里没有主键，别指望它——按各表说明书里的粒度键分析、跨表事实里的同名列 / 血缘同源来定；不同表可能指到对象的不同列（有的存编号、有的存代码），所以 to 记在每条指向上，不写在对象上。
- 一张表里有好几列指向同一个对象（创建人 / 审批人 / 客户经理都指向员工）：都记进来，各带角色名——边只有一条，键有几组。
- 角色名取那列的中文名（资产说明书里写好的），不合适就改；取数时按角色名挑键。
- 同名不同义的列（机会点的 manager_id 和客户的 manager_id）不要硬凑成一个对象：各建各的，或者只记一个、另一个写进 issues。
- 对象之间的关系名（`relations`）：工具按指向列出哪几对对象有关系、各自的角色是什么（骨架、`--stage check` 都有），你只给每一对起一个不超过 4 个字的名字——归属 / 申请 / 转化 / 负责 / 位于。全网图的边上写它。

## 工具只守两条底线，其余只提醒（不拦出稿）

1. **每张表都有归属，且依据是校验过的**：输入的每张表都要恰好归进一个对象的 `members`；每张表的资产说明书都要已验证（校验过才能作为依据，不然对象级又得自己跑一遍）；名字引用要能落地——表名、列名、对象名、动作名都要真存在，对象名不能重，一列只能指向一个对象；主表的键要在主表的粒度键里。做不到是缺口，`--stage check` 会全量列出。
2. **查没查数据要如实**：对象升到「已验证」要求主表的资产说明书已验证，且指进来的每个指向都有一笔有结论的指向检查（全部匹配成立；或阈值内；或数据没对上但标了 `reliable: false` 并写了原因）。指向检查的 SQL 由 `--stage check` 按你写的指向起草（一个对象一条语句，每组指向一行），执行、存结果、`--stage log-profile` 记下即可，不用在依据里引用编号。写了 `data` 的其它信息（定义、状态、动作）要在 evidence 里引用一笔有结论的检查。

其余都只是提醒，不影响出稿：成员表没直接连到主表、关系列还没归指向、没写依据、没写基数。模型照样出，提醒写在抬头。

**怎么取数**：指向同一个对象的任意两组键可以直接相等 join，不必经过主表（少一张表，孤儿行也不丢）；要用到对象的属性或靠它过滤时再经过主表。画出来的边只到主表——同一个对象的表之间不直接连线。

# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit），**结果选 JSON 输出、原样存盘**（dbkit 返回的 {ok, data, columns} 整个存下来；
也认表头一行 + 数据行的 CSV / 制表符 / 竖线 / Markdown 文本），然后记一笔：

    python {skill_dir}/run.py --object-dir {网目录} --stage log --purpose "这次检查想确认什么" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "SELECT …" --result-file r.json

- **先试算再落账**：结果在本地，加 `--try` 工具当场算出成立不成立、数据实际是什么、实测摘要，不落账不占编号；看完去掉 `--try` 落账
- `--kind` 随手填一个词（引用完整性 / 基数 / 冗余一致性 / 唯一性 …），只用于展示；`--tables` 涉及哪些表（只用于展示）
- `--claim` 一句能判真假的主张；**两种记录，别混着写**：恒等式断言（唯一性、两列一致、按定义重算）写精确值 `orphan_cnt = 0`、
  `diff_cnt = 0`；实测 + 阈值（取值有哪些、几种组合、分布）写合理范围 `distinct(v) <= 10`、`max(n) / sum(n) < 0.9`，不猜精确值
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认；判空写 `v is null`
- 结果是多行不用改成一行：按列汇总再比写 `max(orphan_rate) < 0.01`、`sum(diff_cnt) = 0`、`count(v) = 4`；按行判写 `all(cnt > 0)`；
  某行的值为空算未知、不判违规，数清没参与的行数
- 不成立不是结论，是待办：恒等式不成立是真发现 → 改模型或写进 issues，在依据里引用它的编号；阈值不成立 → 改阈值重记（先 `--try`）或照原样落账并解释；
  SQL 写错了 → 改了重查，在依据里写「O003 当时写错，O004 重查成立」
- 写了 `data`（数据验证过）的信息，在它的 evidence 里引用检查编号（如 `O003`，成立或不成立都算）

指向检查（每个指向在主表里找得到吗）由 `--stage check` 按你写的指向起草：一个对象一条语句、每组指向一行，
执行、结果按编号存进 profile/results/，`--stage log-profile --result-file _internal/object/profile/results` 记下即可，不用自己写 SQL；
默认主张是全部匹配成立，想表达"基本能匹配、有少数例外"就在 log-profile 时带 `--claim "all(match_rate >= 0.99)"`。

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


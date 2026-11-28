# gapgrid 设计文档

## 1. 目标

输入一段研究领域的描述，基于**封闭、全量收录**的顶会顶刊论文库，输出：

1. 相关论文（带结构化卡片）；
2. 一张**问题 × 技术**的两层二维格子，显示每个格子的论文数和时间趋势；
3. 对空格子或稀疏格子的判断：`meaningless`（组合无意义）/ `superseded`（已被更好方法取代）/ `gap`（真正的空白）/ `unsure`，每条判断都要附依据；
4. **按维度叠加对比**：例如同一格子里“经典程序 vs 量子程序”各有多少论文。“经典很满、量子为空”的格子就是方法迁移的候选。

核心原则：**范围封闭、全量收录**。这样“格子是空的”是可以核实的结论（在这些 venue 里确实没有），而不是“没搜到”。

个人使用，长期维护，本地运行。

## 2. 架构

```
profiles/*.yaml          venue 列表、年份、分层规则、领域维度（全部可配置）
        │
  ┌─────▼─────┐   DBLP XML dump（论文列表） OpenAlex / Semantic Scholar（摘要）
  │  采集层    │ ─────────────────────────────────────────────────────────
  └─────┬─────┘   gapgrid collect / enrich / check
        │ SQLite: papers, collect_log
  ┌─────▼─────┐
  │  抽取层    │   gapgrid extract export → Claude Code 写卡片 → gapgrid extract import
  └─────┬─────┘   SQLite: cards（每篇论文一次，永久缓存，带 schema_version）
        │
  ┌─────▼─────┐   领域描述 → 召回 → 两层分类 → 归位 → 格子 → 空格判断
  │  分析层    │   SQLite: analyses, taxonomy_nodes, assignments, cell_judgments
  └─────┬─────┘
        │
  ┌─────▼─────┐   FastAPI + React，本地 localhost
  │  前端      │   需要 LLM 的操作：后端以无头模式调用 Claude Code（`claude -p`）
  └───────────┘
```

## 3. Profile（当前：`se-quantum`）

- venue：CCF 第六版（2022）“软件工程/系统软件/程序设计语言” A 类，**不含** SOSP、OSDI、TSC：
  ICSE、FSE、ASE、ISSTA、PLDI、POPL、OOPSLA、FM、TSE、TOSEM、TOPLAS。
  CCF 第七版目录发布后，核对并更新 `profiles/se-quantum.yaml`。
- 年份：2010 起。
- 分层抽取：2021 年起用 `full` 卡片（用于画格子、找空白）；2010–2020 年用 `light` 卡片（用作成熟技术目录）。
- 维度 `research_object`：classical / quantum / hybrid / ml_model / other。

新增 profile 时只需要新写一个 yaml 文件，不要在代码里写死任何 venue 或领域相关内容。

## 4. 采集层：已知的坑

**数据源：DBLP XML dump**（`https://dblp.org/xml/dblp.xml.gz` + `dblp.dtd`，放在 `data/dblp/`）。
2026-11 起 DBLP 的搜索 API、镜像站和静态 XML 页面都对程序请求返回 bot 挑战页（Anubis），所以改用官方提供的全量 dump，
这本来就是 DBLP 推荐的批量获取方式。第一次扫描约 1 分钟，会把 profile 涉及的 key 前缀（`conf/icse/`、`journals/pacmse/` 等）
对应的记录缓存成 `data/dblp/subset-<hash>.jsonl.gz`；dump 或 profile 变了以后缓存会自动失效。
每条记录会转成和搜索 API 结果相同的结构，`keep`/`normalize` 两种来源共用。搜索 API 用 `gapgrid collect --api` 调用，仅作备用。

匹配方式：toc 规则按记录 `<url>` 所在的页面匹配（`db/conf/icse/icse2024.html#…` 对应 `icse2024.bht`），
stream 规则按 key 前缀加 `<year>` 匹配。

更新：重新下载 dump，然后对需要更新的年份运行 `gapgrid collect --year <y> --force`。

| 情况 | 处理 |
|---|---|
| FSE 2024 起发表在 PACMSE，ISSTA 约 2025 起也是 | `stream: journals/pacmse` 加 `number` 过滤 |
| POPL（2018 起）、OOPSLA（2017 起）、PLDI（2023 起）发表在 PACMPL | `stream: journals/pacmpl` 加 `number` / `number_prefix` 过滤 |
| OOPSLA 2023 起分 OOPSLA1/OOPSLA2 两期 | `number_prefix: OOPSLA` |
| ICSE 有 SEIP/NIER/Demo 等 track | 依赖 toc key 只取主会，再用页数过滤 |
| ASE 在 DBLP 的目录名是 `kbse` | 已写入配置 |
| FM 不是每年举办 | `expected_per_year` 下限为 0 |
| CCF 只认 full paper | `min_pages`（默认 8）；页数未知时保留 |
| ICSE 2010/2015、FM 2024 起的 proceedings 分成多卷（`-1`/`-2`） | 按年份拆分 source；`keys:` 可以列多个 toc |
| FSE 2012 的 pages 是文章编号 | 在 source 上设 `min_pages: 0` |
| DBLP 还没收录的年份（例如会议还没开） | venue 的 `pending: [年份]`，`check` 报 info |
| 数量偏低但核对后属实 | venue 的 `verified: {年份: 说明}`，`check` 降为 info 并显示说明 |

**配置中所有 `verify: true` 的规则都是按经验写的，必须在真实数据上核对**，尤其是：
`stream:` + `year:` 的查询语法、每个 venue 切换数据源的年份、PACM 的 issue number 写法。
`gapgrid check` 会报出某个 venue-年份论文数为 0、偏离预期范围，或低于该 venue 中位数一半的情况。

摘要：先用 OpenAlex（按 DOI 批量查询，每次 50 个，返回的 `abstract_inverted_index` 需要还原成文本），查不到再用 Semantic Scholar 的批量接口，
最后对 Springer 的 DOI（`10.1007/`，主要是 FM 的 LNCS）用 Springer Nature Meta API（每次 OR 20 个 DOI；key 从 `$SPRINGER_API_KEY` 读取，
错误信息里会抹掉 key）。目标覆盖率 ≥ 90%；`check` 也会对单个 venue 覆盖率 < 70% 报 warn。

## 5. 抽取层：卡片

见 `gapgrid/extract/cards.py`（字段定义和校验）、`gapgrid/extract/prompts/{full,light}.md`（提示词）。

最重要的规则：**`problem` 描述研究问题，而不是技术**。分格子时行按问题分、列按技术分，混在一起格子就失去意义了。

流程：
1. `gapgrid extract export --tier full` 生成 `data/batches/full/batch_XXXX.jsonl` 和 `PROMPT.md`；
2. Claude Code 按 `.claude/skills/extract-cards/SKILL.md` 处理：可以用 subagent 并行处理多个 batch，结果写到 `data/cards/full/batch_XXXX.jsonl`；
3. `gapgrid extract import --tier full data/cards/full/*.jsonl` 校验并入库，失败的行会被报告出来，修正后重新导入即可。

修改卡片字段时，提升 `CARD_SCHEMA_VERSION`；旧卡片会自动被视为待抽取。

**全文抽取**（后续里程碑）：选定领域后，对相关的几十篇论文抓取全文，补抽 limitations 和 threats to validity。这一步只针对小集合，不做全量。

## 6. 分析层（里程碑 3）

一次分析 = `analyses` 表中的一行。

1. **召回**：输入领域描述，先用 SQLite FTS5 对标题、摘要和卡片做 BM25 检索，取 top-K（例如 500），再由 LLM 判断相关性，剩下几十到两百篇。之后如有需要再加 embedding 检索（例如本地 sentence-transformers 模型）。
2. **建分类**：LLM 根据这些卡片的 `problem_tags` 和 `technique_tags` 归纳出两层的行（问题）和列（技术），写入 `taxonomy_nodes`。分类粒度要做到大约 5–10 个一级行、每行 2–6 个二级行，列也类似。
3. **归位**：每篇论文分配到一个或多个格子（`assignments`，多对多）。
4. **判断格子**：对空格子和只有 1–2 篇的稀疏格子，按维度值（例如 `quantum`）判断属于 `meaningless` / `superseded` / `gap` / `unsure`。`evidence` 必须记录：用了哪些检索词、最接近的论文 id，以及它们和这个格子的差别。
5. **用户编辑**：分类可以在网页上修改。修改后，新论文优先归入已有节点；归不进去的标记为“可能需要新节点”。

分类一旦经过用户编辑，就不再整体重新生成。

## 7. 前端（里程碑 4）

FastAPI（Python，直接读写同一个 SQLite）+ React（Vite）。

视图：
1. **领域分析入口**：输入描述，创建分析，查看进度。
2. **格子视图**（核心）：行和列都是两层，可以展开或折叠；格子显示论文数，颜色表示拥挤程度；悬停显示近三年趋势；维度切换（全部 / classical / quantum / 对比模式）；空格子用不同标记显示判断结果；点击格子展开论文列表。
3. **论文卡片**：卡片字段、原文链接、所在格子。
4. **分类编辑**：重命名、合并、拆分、拖动节点，或把论文移到别的格子。
5. **数据维护**：各 venue 每年的论文数（来自 `collect_log`）、摘要覆盖率、卡片进度、`check` 的结果。

**LLM 调用**：后端用 `claude -p "<prompt>" --output-format json` 在子进程里调用 Claude Code，输入输出通过文件或 JSON 传递，结果经过校验后写入数据库。这样使用的是用户自己的 Claude 订阅，不需要 API key。具体参数以 Claude Code 当前文档为准，实现前请先确认。长任务（批量抽卡片）仍然在终端里跑，网页只触发单次分析和格子判断这类较短的任务。

## 8. 维护（里程碑 5）

- 每年有新的会议论文出来后：运行 `gapgrid collect --year <y>`、`enrich`、`check`、抽取，新论文自动归入已有的分析。
- arXiv 监控（可选）：对用户正在做的 idea 设置关键词，定期检查 arXiv cs.SE / cs.PL 上的新论文，发现可能撞车的工作就提醒。

## 9. 里程碑

| # | 内容 | 完成标准 |
|---|---|---|
| M1 | 在真实数据上跑通采集 | 所有 venue 2010 年至今都已抓取；`gapgrid check` 没有 error；每个 `verify` 规则都已核对，核对结果记录在 yaml 的 notes 里 |
| M2 | 抽取卡片 | 2021 年及以后的论文全部有 full 卡片，2010–2020 年的全部有 light 卡片；抽查 30 张卡片，`problem` 字段没有混入技术描述 |
| M3 | 分析层 CLI | `gapgrid analyze "<描述>"` 能生成分类、归位和格子判断，并能导出静态 HTML 格子图 |
| M4 | Web 前端 | 上面五个视图可用 |
| M5 | 维护 | 增量更新、arXiv 监控 |

第一个真实用例：**“用 LLM 和软件工程技术辅助把经典程序翻译或重构为量子程序，并估算量子优势所需的资源”**。用它来验收 M3 和 M4。

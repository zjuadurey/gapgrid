# CLAUDE.md

gapgrid 是一个个人使用的文献分析工具：把顶会顶刊论文全量收录进本地 SQLite，用 LLM 抽取结构化卡片，
再针对某个研究方向生成**问题 × 技术**的两层格子，并判断哪些空格子是真正的研究空白。

**开始任何工作前先读 `docs/DESIGN.md`。** 里程碑定义在第 9 节。

## 常用命令

```bash
pip install -e ".[dev]"
pytest -q
gapgrid init
# 论文列表来自 data/dblp/dblp.xml.gz + dblp.dtd（DBLP 官方 dump；搜索 API 有 bot 挑战，--api 仅作备用）
gapgrid collect --venue FSE --year 2024     # 先单个 venue-年份验证规则
gapgrid collect                             # 全量抓取；已抓过的会跳过，--force 强制重抓
gapgrid enrich                              # 补全摘要
gapgrid check                               # 检查论文数和摘要覆盖率
gapgrid stats
gapgrid extract export --tier full          # 生成待抽取 batch
gapgrid extract import --tier full data/cards/full/*.jsonl
```

## 约定

- **不在代码里写死 venue 或领域相关内容**，一律放在 `profiles/*.yaml`。
- 采集规则改动后，先用 `--venue X --year Y` 单独验证，看抓取数量是否合理，再跑全量。
  标记为 `verify: true` 的规则核对完成后，删掉这个标记，并把核对结果写进 notes。
- 卡片字段改动时，同步修改 `extract/cards.py` 的 `FIELDS`、两个提示词文件，并提升 `CARD_SCHEMA_VERSION`。
- 抽取卡片用 `.claude/skills/extract-cards` 这个 skill，**不要**直接往数据库里写卡片，必须经过 `extract import` 校验。
- 对 DBLP、OpenAlex、Semantic Scholar、Springer 要礼貌：保留请求间隔，不要并发请求。
- Springer Meta API 的 key 放在 gapgrid conda 环境变量 `SPRINGER_API_KEY` 里，不要写进代码、配置或日志。
- `data/` 目录不进 git（数据库、batch、卡片都可以重新生成）。
- 每完成一个里程碑：更新 README 的状态部分，补测试，然后提交。

## 当前状态

- [x] M0：骨架——profile、schema、采集和摘要补全代码、卡片校验、导出/导入流程、离线测试
- [x] M1：在真实数据上跑通采集（数据源改为 DBLP XML dump；所有规则已核对，核对记录在 profile notes 里）
- [ ] M2：抽取卡片（**下一步**：`extract export --tier full`）
- [ ] M3：分析层 CLI
- [ ] M4：Web 前端
- [ ] M5：维护

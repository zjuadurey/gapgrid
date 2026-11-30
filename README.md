# gapgrid

把一个研究方向映射到 **问题 × 技术** 的二维格子上，并找出其中的研究空白。

- **全量收录、范围封闭**：按 profile 抓取指定顶会顶刊的全部论文（当前为 CCF-A 软件工程/程序设计语言类，2010 年起），所以“格子是空的”可以核实。
- **结构化卡片**：用 LLM（通过 Claude Code）给每篇论文抽取问题、设定、技术、评估、局限，以及可配置的领域维度（例如经典程序 vs 量子程序）。
- **两层格子与空白判断**：空格子会被区分为无意义、已被取代或真正的空白，每条判断都附有依据。
- **维度对比**：例如“经典上很满、量子上为空”的格子，提示方法迁移的机会。

设计见 [`docs/DESIGN.md`](docs/DESIGN.md)。

## 在另一台电脑继续

在新克隆的仓库根目录运行以下命令。数据包包含 SQLite 数据库、抽取批次和卡片。

```bash
conda env create -f environment.yml
conda activate gapgrid
python -m pip install -e ".[dev]"
tar -xzf gapgrid-data.tar.gz
gapgrid stats
gapgrid check
```

解压前请备份已有的 `data/`，同名文件会被覆盖。继续抽取可以使用已有批次。重新采集时，按下面的步骤下载 DBLP 原始数据。

## 快速开始

```bash
git clone https://github.com/zjuadurey/gapgrid && cd gapgrid
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q

gapgrid init
# DBLP 的搜索 API 对程序请求有 bot 挑战，所以论文列表从官方 XML dump 读取（约 1.1 GB）
mkdir -p data/dblp
curl -L -o data/dblp/dblp.dtd    https://dblp.org/xml/dblp.dtd
curl -L -o data/dblp/dblp.xml.gz https://dblp.org/xml/dblp.xml.gz
gapgrid collect --venue FSE --year 2024   # 先验证一个 venue-年份
gapgrid collect && gapgrid enrich && gapgrid check
gapgrid stats
```

建议先在 `profiles/se-quantum.yaml` 里填上 `contact_email`，OpenAlex 对带邮箱的请求更稳定。

抽取卡片：在项目目录里打开 Claude Code，说“用 extract-cards skill 抽取 full 卡片”。

## 状态

- [x] M0 骨架和离线测试
- [x] M1 真实数据采集：11 个 venue，2010–2026，13,636 篇 full paper；摘要覆盖率 99.8%
  （OpenAlex → Semantic Scholar → Springer Nature Meta API）；ICSE/ASE/ISSTA 2026 等待 DBLP 收录
- [ ] M2 卡片抽取
- [ ] M3 分析层
- [ ] M4 Web 前端
- [ ] M5 维护

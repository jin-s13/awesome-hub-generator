# awesome-hub-generator

> [English](README.md) | 简体中文

<p align="center">
  <a href="https://github.com/sindresorhus/awesome"><img alt="Awesome" src="https://awesome.re/badge.svg"></a>
  <a href="https://jin-s13.github.io/awesome-world-model-hub/zh"><img alt="World Model Hub" src="https://img.shields.io/badge/world%20model-web%20hub-2563eb?style=flat-square"></a>
  <a href="https://github.com/jin-s13/awesome-world-model-hub"><img alt="Generated Hub" src="https://img.shields.io/badge/generated%20hub-example-16a34a?style=flat-square"></a>
</p>

**awesome-hub-generator** 可以把一个研究方向自动生成成一个持续更新的 awesome hub：论文、数据集、GitHub 项目、引用信号、中英文摘要、深度解读、趋势分析、文献综述式归纳，以及可发布到 GitHub Pages 的静态网站。

它适合那些发展很快、很难纯手工维护的研究领域。你给它一个主题、若干种子来源和模型/API 配置，它会从 arXiv、Hugging Face、上游 awesome 列表、GitHub 项目、OpenAlex、Semantic Scholar 和手动配置的种子图中发现候选内容，然后生成可浏览的网站和可复用的结构化元数据。

## 已生成作品

下面这些是真实由本项目生成并维护的 hub。每个 hub 都有可浏览的网站，也有普通 GitHub 仓库用于保存结构化元数据。

| Hub | Website | GitHub | 方向 | 展示能力 |
| --- | --- | --- | --- | --- |
| **Awesome World Model Hub** | [中文](https://jin-s13.github.io/awesome-world-model-hub/zh) / [English](https://jin-s13.github.io/awesome-world-model-hub/en) | [jin-s13/awesome-world-model-hub](https://github.com/jin-s13/awesome-world-model-hub) | 世界模型、交互式视频模型、具身智能、仿真、benchmark | 完整研究 hub：论文、数据集、项目、引用排序、teaser 恢复、文献分析和 GitHub Actions 每日更新 |
| **Awesome AI4CAD Hub** | [中文](https://jin-s13.github.io/awesome-AI4CAD-hub/zh) / [English](https://jin-s13.github.io/awesome-AI4CAD-hub/en) | [jin-s13/awesome-AI4CAD-hub](https://github.com/jin-s13/awesome-AI4CAD-hub) | AI for CAD、Neural CAD、B-Rep 建模、text-to-CAD、CAD 重建 | 面向垂直领域的 arXiv 发现、上游 awesome 列表吸收、GitHub 项目挖掘和 AI4CAD 分类体系 |
| **Awesome Auto Research Hub** | [English](https://jin-s13.github.io/awesome-auto-research-hub/en) / [中文](https://jin-s13.github.io/awesome-auto-research-hub/zh) | [jin-s13/awesome-auto-research-hub](https://github.com/jin-s13/awesome-auto-research-hub) | AI research agents、自动化科研、论文写作、实验自动化 | 文献综述归纳、自动化科研系统追踪、数据集、项目索引和可部署的每日更新 workflow |

这些 hub 是独立的下游仓库，不是 submodule。generator 负责工具链和模板；每个 hub 自己保存数据、图片、网站和部署历史。

## 生成什么

| 页面/数据 | 内容 |
| --- | --- |
| 论文索引 | 可搜索、可过滤、按分数排序的论文卡片，包含 TLDR、标签、链接和 teaser 图 |
| 论文详情页 | 评分拆解、评分理由、关键词相关性、深度分析和相关资源 |
| 研究分析 | 按主题归纳共性、差异、主流路线、趋势演进和代表论文 |
| 数据集索引 | 从论文、Hugging Face 和上游来源中发现的数据集与 benchmark |
| 项目索引 | 相关 GitHub 项目，包含 stars、标签、来源仓库，以及可选的论文映射 |
| 趋势页 | 关键词趋势、年份分布、评分模式和分类切片 |
| 元数据 | 下游可读取的 `data/`、`assets/` 和 `resource/` 文件 |
| 部署 | 每日刷新和 GitHub Pages 部署所需的 workflow 模板 |

## 为什么需要它

传统 awesome 列表适合人工精选，但研究发现还需要更多自动化能力：

- **先读优先级排序**：综合主题相关性、时效性、引用信号、可复现性、方法证据和研究意图来排序。
- **LLM 辅助阅读**：为每篇论文生成 TLDR，为高价值论文生成更深入的分析。
- **多源融合**：同时吸收 arXiv、上游 awesome 仓库、Hugging Face 数据集、OpenAlex、Semantic Scholar、GitHub 项目发现和人工覆盖配置。
- **中英文站点**：同一份元数据生成英文和中文阅读界面。
- **每日更新**：让 hub 自动保持新鲜，而不是每次都靠人工维护。

## 快速开始

### 1. 创建本地 hub

```bash
uv run python scripts/init_hub.py --name awesome-cad-hub --title "Awesome CAD Hub"
```

这会创建 `.local/awesome-cad-hub/`，里面包含：

```text
awesome.yaml
data/
assets/
resource/
website/
```

### 2. 配置研究方向

编辑 `.local/awesome-cad-hub/awesome.yaml`：

```yaml
project:
  name: "Awesome CAD Hub"
  description: "A curated hub for CAD papers, datasets, projects, and Neural CAD research."
  site_url: "https://your-username.github.io/awesome-cad-hub"

research:
  keywords:
    - "CAD"
    - "B-Rep"
    - "parametric CAD"
    - "text-to-CAD"

  negative_keywords:
    - "medical imaging"
    - "weather forecast"

  arxiv_categories:
    - "cs.CV"
    - "cs.GR"
    - "cs.LG"

  date_from: "2020-01-01"
  daily_search_days: 3
```

### 3. 配置模型和数据源 key

本地运行时，可以在 hub 或 generator 工作区创建 `.env`：

```bash
cp .env.example .env
```

常用配置：

| 名称 | 是否必需 | 用途 |
| --- | --- | --- |
| `ARK_API_KEY` | LLM 运行必需 | 评分、TLDR、翻译、深度分析 |
| `ARK_API_BASE_URL` | 可选 | OpenAI-compatible `/responses` endpoint |
| `ARK_MODEL_NAME` | 可选 | 快速评分模型 |
| `SMART_MODEL_NAME` | 可选 | 深度分析和综述归纳模型 |
| `ARK_SURVEY_MAX_TOKENS` | 可选 | 文献综述生成的最大输出 token |
| `ARK_SURVEY_RETRY_MAX_TOKENS` | 可选 | 综述 JSON 无效或响应截断时，重试输出预算的上限，默认 32768 |
| `MINERU_API_KEY` | 可选 | teaser 抽取、图表抽取和元数据 fallback 的 PDF 解析 |
| `OPENALEX_API_KEY` | 可选 | 引用元数据 |
| `OPENALEX_MAILTO` | 可选 | OpenAlex polite pool 邮箱 |
| `SEMANTIC_SCHOLAR_API_KEY` | 可选 | 引文和参考文献扩展 |
| `GH_TOKEN` | 本地可选 | GitHub discovery 限流提升 |
| `GH_DISCOVERY_TOKEN` | Actions 可选 | GitHub Actions 中的 GitHub discovery token |

可选富化路径会用到的系统工具：

| 工具 | 是否必需 | 安装方式 | 用途 |
| --- | --- | --- | --- |
| `pdftotext` | 可选 | macOS: `brew install poppler`; Ubuntu/Debian: `apt-get install poppler-utils` | 当 arXiv HTML/abs/TeX 元数据不完整且 MinerU 不可用时，用本地 PDF fallback 抽取作者和机构信息 |

如果配置了 MinerU，元数据富化会优先使用 MinerU，再回退到 `pdftotext`。如果 MinerU 和 `pdftotext` 都不可用，构建仍会继续使用 HTML/abs/TeX 元数据富化，并只跳过 PDF fallback 路径。

### 4. 构建第一版

```bash
uv run python scripts/build.py --hub awesome-cad-hub
```

首次构建会发现论文、过滤相关性、评分排序、抓取 teaser、生成解释、构建研究分析页，并渲染 Astro 网站。再次运行时会复用已有元数据和 LLM cache。

### 5. 本地预览

```bash
uv run python scripts/serve_hub.py --hub awesome-cad-hub --port 4327
```

`serve_hub.py` 会在 hub 工作区干净时先同步远端，再启动 Astro dev server。若本地有未提交改动，它不会自动 pull，避免覆盖你的工作。

## 管理多个本地 hub

生成出来的 hub 会作为普通 git checkout 放在 `.local/` 下，通过 `hubs.yaml` 和 `scripts/hubctl.py` 管理：

```bash
uv run python scripts/hubctl.py list
uv run python scripts/hubctl.py status
uv run python scripts/hubctl.py pull
uv run python scripts/hubctl.py push awesome-world-model-hub
uv run python scripts/hubctl.py serve awesome-world-model-hub --port 4327
uv run python scripts/hubctl.py update awesome-world-model-hub --search-days 14 --skip-build
```

默认 `hubs.yaml` 注册了：

- `.local/awesome-world-model-hub`
- `.local/awesome-ai4cad-hub`

这样可以从 generator 工作区统一操作多个 hub，同时避免 submodule 指针提交带来的管理负担。

## 部署 hub 仓库

如果你想发布一个公开网站，可以创建独立的下游仓库，并让 generator 准备部署所需文件。

```bash
uv run python scripts/init_site.py --name awesome-cad-hub --title "Awesome CAD Hub"
```

对于已经在 `.local/` 下的 hub，可以使用部署 helper：

```bash
uv run python scripts/deploy_hub.py \
  .local/awesome-cad-hub \
  --repo jin-s13/awesome-cad-hub \
  --create-repo \
  --secrets-file .env.secrets \
  --set-generator-variable \
  --commit \
  --push
```

这个 helper 会：

- 需要时通过 `gh repo create` 创建 GitHub 仓库。
- 写入 `.github/workflows/daily-update.yml`，用于每日刷新和 GitHub Pages 部署。
- 更新 `awesome.yaml` 中的 `project.github_url` 和 `project.site_url`。
- 重新生成 `README.md` 和 `AWESOME.md`。
- 从 git index 中移除生成的 `website/` 文件。
- 只 stage 必要文件：`awesome.yaml`、`.github/workflows/`、`.gitignore`、`README.md`、`AWESOME.md`、`data/`、`assets/`、`resource/`。
- 在传入 `--secrets-file` 时，把共享 secrets 写入下游仓库。

准备本地 `.env.secrets`，并且不要提交它：

```dotenv
ARK_API_KEY=...
ARK_API_BASE_URL=https://ark.cn-beijing.volces.com/api/coding/v3
ARK_MODEL_NAME=deepseek-v4-flash
SMART_MODEL_NAME=deepseek-v4-pro
MINERU_API_KEY=...
OPENALEX_API_KEY=...
OPENALEX_MAILTO=you@example.com
SEMANTIC_SCHOLAR_API_KEY=...
GH_DISCOVERY_TOKEN=...
```

多个下游仓库可以复用同一个 secrets 文件：

```bash
for repo in awesome-world-model-hub awesome-AI4CAD-hub awesome-auto-research-hub; do
  gh secret set -R jin-s13/$repo -f .env.secrets
done
```

下游仓库建议配置：

| 配置项 | 值 |
| --- | --- |
| Repository variable | `GENERATOR_REPO=jin-s13/awesome-hub-generator` |
| 必需 secret | `ARK_API_KEY` |
| 可选 secrets | `ARK_API_BASE_URL`, `ARK_MODEL_NAME`, `SMART_MODEL_NAME`, `MINERU_API_KEY`, `OPENALEX_API_KEY`, `OPENALEX_MAILTO`, `SEMANTIC_SCHOLAR_API_KEY`, `GH_DISCOVERY_TOKEN` |
| 可选 variables | `ARK_TIMEOUT_SECONDS`, `ARK_SURVEY_TIMEOUT_SECONDS`, `ARK_SURVEY_MAX_TOKENS`, `SEMANTIC_SCHOLAR_REQUEST_INTERVAL_SECONDS` |

`templates/workflows/daily-update.yml` 会在 UTC 00:00 每日运行，刷新元数据、重建网站、部署 `gh-pages`，并把更新后的 hub 数据提交回 `main`。

下游使用者应该从 hub 仓库的 `main` 分支读取结构化元数据：

```text
data/
assets/
resource/
```

`gh-pages` 分支只保存构建后的静态网站。

## 项目结构

```text
awesome-hub-generator/
├── scripts/
│   ├── build.py                         # 完整构建流水线
│   ├── update.py                        # 每日增量更新流水线
│   ├── hubctl.py                        # 管理本地 hub checkout
│   ├── serve_hub.py                     # 同步并启动本地 Astro dev server
│   ├── paper_sources.py                 # 来源聚合
│   ├── ingest_source.py                 # 上游 awesome Markdown/YAML 解析
│   ├── paper_rank.py                    # 可解释的 read-first 排名
│   ├── fetch_teasers.py                 # teaser 图片和 PDF 图像恢复
│   ├── refresh_interpretations_parallel.py
│   └── literature_survey.py             # 主题综述和研究分析
├── templates/
│   ├── astro-site/                      # 静态网站模板
│   └── workflows/daily-update.yml       # GitHub Actions 模板
├── awesome.yaml.example                 # Hub 配置模板
├── hubs.yaml                            # 本地 hub 注册表
└── .local/                              # 被忽略的本地 hub checkout
```

## 流水线概览

```text
awesome.yaml
    |
    v
来源发现
    |-- arXiv
    |-- Hugging Face
    |-- 上游 awesome 仓库
    |-- GitHub 项目
    |-- OpenAlex / Semantic Scholar 信号
    v
候选池 -> 相关性过滤 -> 去重
    v
论文评分 + TLDR + 深度分析
    v
Teaser 恢复 + 数据集/项目同步
    v
文献综述归纳 + 趋势页
    v
Astro 网站 + 结构化元数据
```

## 配置示例

### 来源发现

```yaml
research:
  sources:
    arxiv: true
    huggingface: true
    upstream_awesome: true
    huggingface_datasets: true

  upstream_awesome:
    repos:
      - BunnySoCrazy/Awesome-Neural-CAD
    auto_discover: true

  auto_discover:
    enabled: true
    max_sources: 10
```

### 排名权重

```yaml
research:
  ranking:
    enabled: true
    weights:
      topical_relevance: 0.25
      citation_impact: 0.15
      graph_prestige: 0.15
      citation_velocity: 0.10
      methodology_quality: 0.15
      reproducibility: 0.15
      recency: 0.05
```

### Teaser 恢复

```yaml
research:
  teasers:
    workers: 4
    retry_fallbacks: true
```

fallback teaser SVG 会被视为未解决状态。抓取器会继续尝试 arXiv HTML、项目主页、直接 PDF、CVF/NeurIPS 页面推导、MinerU 和本地 PDF 渲染。仍然无法恢复真实图片时，会输出明确 warning，方便后续调查和修复。

## 开发

运行重点测试：

```bash
uv run pytest tests/test_hubctl.py tests/test_serve_hub.py
uv run pytest tests/test_paper_sources.py tests/test_fetch_teasers.py
```

运行完整测试：

```bash
uv run pytest
```

## 设计原则

- generator 是工具，不是某个具体 hub。
- 生成出来的 hub 是独立仓库，不使用 submodule。
- 元数据应该结构化、可读、可复用。
- warning 要暴露未解决的数据质量问题，而不是悄悄降级。
- 每日自动化应该可恢复、可增量、可反复运行。

## License

MIT

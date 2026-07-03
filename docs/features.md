# awesome-hub-generator Features

> Current as of 2026-07-03. This document describes the active generator
> architecture. Historical integrations and removed external engines are not
> part of the runtime.

## Architecture

```text
awesome.yaml
  -> build.py / update.py
  -> paper_sources + candidate_pool
  -> relevance filtering and promotion
  -> enrichment / ranking / teaser fetch
  -> interpretations / taxonomy / literature survey
  -> Astro static site
```

Generated hubs are normal downstream repositories. During local development,
hub workspaces live under `.local/<hub-name>/`.

## Data Sources

| Source | File | Purpose |
|---|---|---|
| arXiv | `scripts/sync.py` | arXiv metadata search and paper normalization |
| Hugging Face Daily/Trending | `scripts/hf_source.py` | Supplemental paper discovery |
| OpenAlex | `scripts/enrich_metadata.py`, source helpers | Citation and work metadata enrichment |
| Semantic Scholar | `scripts/seed_discoverer.py` | Reference expansion when API access is available |
| GitHub awesome lists | `scripts/discover_sources.py`, `scripts/ingest_source.py` | Upstream awesome-list discovery and ingestion |
| GitHub projects | `scripts/paper_sources.py` | Related project discovery for the Projects page |

All discovered papers first enter the candidate flow instead of being blindly
published.

## Candidate And Promotion Flow

| Step | File | Notes |
|---|---|---|
| Collect sources | `scripts/paper_sources.py` | Merge papers and projects from configured sources |
| Store candidates | `scripts/candidate_pool.py` | Persistent SQLite candidate pool |
| Filter relevance | `scripts/relevance_filter.py` | Rule-first checks with LLM fallback for ambiguous papers |
| Promote papers | `scripts/update.py` | Move accepted candidates into `data/papers.yaml` |
| Rank papers | `scripts/paper_rank.py` | Score-aware sorting and citation signals |

The active daily update entrypoint is `scripts/update.py`. `scripts/build.py`
renders and builds from current data and can also perform full initialization.

## Local Research Runtime

`scripts/research_runtime.py` is the local owned replacement for the former
external research engine. It provides:

- OpenAI-compatible scoring helper for keyword relevance, TLDR, reasoning, and
  Chinese abstract fields.
- JSON-mode fallback when a model does not support `response_format`.
- PDF download helper.
- MinerU parser for local FastAPI and official API modes.
- GitHub Actions protection that avoids accidentally using local MinerU service
  URLs in CI unless explicitly allowed.

`scripts/runtime_adapter.py` is a compatibility wrapper around the local runtime
and `sync.py`. It does not import external research-engine code.

## LLM Usage

All model calls use standard OpenAI-compatible HTTP `/responses` through
`scripts/openai_responses.py`.

| Task | Main file | Model env |
|---|---|---|
| Relevance filtering | `scripts/relevance_filter.py` | `ARK_MODEL_NAME` |
| Classification | `scripts/sync.py` | `ARK_MODEL_NAME` |
| TLDR/reasoning/deep analysis | `scripts/generate_interpretations.py` | `ARK_MODEL_NAME`, `SMART_MODEL_NAME` |
| Literature review synthesis | `scripts/literature_survey.py` | `SMART_MODEL_NAME` |
| Taxonomy discovery | `scripts/taxonomy_discovery.py` | `SMART_MODEL_NAME` |

Required secret: `ARK_API_KEY`.
Optional model settings: `ARK_API_BASE_URL`, `ARK_MODEL_NAME`,
`SMART_MODEL_NAME`, and timeout/token variables documented in `.env.example`.

## Enrichment

| Feature | File | Notes |
|---|---|---|
| Metadata enrichment | `scripts/enrich_metadata.py` | arXiv HTML/abs/TeX/PDF-style fallback extraction where available |
| Teaser fetch | `scripts/fetch_teasers.py` | Real image extraction first; fallback SVG is warned loudly |
| PaperRank-lite | `scripts/paper_rank.py` | Score, citation, reproducibility, and metadata signals |
| Dataset discovery | `scripts/dataset_sources.py`, `scripts/discover_datasets.py` | Dataset index and dataset detail pages |
| Literature review | `scripts/literature_survey.py`, `scripts/survey_worker.py` | Cross-paper synthesis for Analysis pages |
| Deep research queue | `scripts/deep_research_queue.py` | Follow-up research queue metadata |

## Website

The Astro template lives in `templates/astro-site/`.

Current navigation order:

```text
Home -> Papers -> Datasets -> Projects -> Analysis -> Trends
```

Generated routes include:

| Route | Purpose |
|---|---|
| `/{lang}/` | Home page with featured papers and datasets |
| `/{lang}/papers` | Searchable and sortable paper index |
| `/{lang}/papers/{id}` | Paper detail and interpretation page |
| `/{lang}/datasets` | Dataset index |
| `/{lang}/datasets/{id}` | Dataset detail page |
| `/{lang}/projects` | Related GitHub projects |
| `/{lang}/analysis` | Literature-review style aggregate analysis |
| `/{lang}/trends` | Trends and score distributions |

Generated hubs should use `projects.yaml`, `Projects` UI labels, and
project-oriented copy for GitHub repository entries.

## Outputs

For a local hub, outputs live under `.local/<hub-name>/`:

| Path | Content |
|---|---|
| `data/papers.yaml` | Published papers |
| `data/datasets.yaml` | Dataset entries |
| `data/projects.yaml` | GitHub projects |
| `data/surveys.yaml` | Internal Analysis topic data; rendered at `/analysis` |
| `assets/papers/` | Teaser images |
| `resource/` | Paper interpretation resources |
| `website/` | Generated Astro site |

For downstream repositories, the same data shape is committed at the repository
root according to the deploy workflow.

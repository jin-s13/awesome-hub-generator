# awesome-hub-generator — Current Architecture

> Updated: 2026-07-03

awesome-hub-generator is an end-to-end generator for research-oriented awesome
hubs. A downstream hub keeps only its own `awesome.yaml`, generated metadata,
static website output, and GitHub Actions workflow. The generator owns the
pipeline and templates.

## Principles

- No external copyleft research engine is vendored or imported.
- `awesome.yaml` remains the single user-facing configuration file.
- Paper discovery uses local source adapters: arXiv, Hugging Face, OpenAlex,
  Semantic Scholar, GitHub awesome lists, and seed-reference expansion.
- Candidate selection is handled by the local candidate pool and relevance
  filters before papers are promoted into `papers.yaml`.
- Scoring, TLDR, deep analysis, Chinese fields, and literature-review synthesis
  use the generator's own OpenAI-compatible `/responses` calls.
- PDF download and MinerU parsing use local helpers in `scripts/research_runtime.py`.

## Main Flow

```text
awesome.yaml
  -> scripts/update.py or scripts/build.py
  -> paper source adapters
  -> candidate_pool.sqlite
  -> relevance filtering and promotion
  -> metadata enrichment / ranking / teaser fetch
  -> interpretation and literature-review synthesis
  -> templates/astro-site
  -> static website
```

## Core Components

| Component | File | Purpose |
|---|---|---|
| Hub config | `awesome.yaml` | User-facing hub definition |
| Config bridge | `scripts/config_bridge.py` | Runtime config/env mapping |
| Local runtime | `scripts/research_runtime.py` | LLM scoring helpers, PDF download, MinerU parsing |
| Paper sources | `scripts/paper_sources.py` | Unified paper discovery |
| Candidate pool | `scripts/candidate_pool.py` | Persistent discovery/promote queue |
| Relevance filter | `scripts/relevance_filter.py` | LLM and rule-based relevance checks |
| Interpretations | `scripts/generate_interpretations.py` | TLDR, reasoning, deep analysis, Chinese fields |
| Literature review | `scripts/literature_survey.py` | Cross-paper synthesis per analysis topic |
| Teasers | `scripts/fetch_teasers.py` | Real teaser extraction with warnings for fallbacks |
| Site build | `scripts/build.py` | Render and build the static Astro site |
| Daily update | `scripts/update.py` | Incremental source collection and rebuild |

## Downstream Hub Shape

```text
awesome-xxx-hub/
├── awesome.yaml
├── README.md
├── AWESOME.md
├── data/
├── assets/
├── resource/
├── website/
└── .github/workflows/daily-update.yml
```

Generated hubs are normal repositories, not submodules. Local generator-managed
checkouts live under `.local/<hub-name>/` during development.

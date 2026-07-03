# Design Philosophy

awesome-hub-generator follows a simple rule:

> Fixed workflows own orchestration. LLMs are bounded compute steps.

The project should be able to run unattended in GitHub Actions, reproduce its
outputs from committed metadata and configured APIs, and expose failures clearly
instead of hiding them behind silent fallbacks.

## What This Means

| Principle | Practical rule |
|---|---|
| Fixed workflow first | `build.py`, `update.py`, and deployment scripts decide the order of work |
| Owned runtime | Runtime code lives in this repository; reference projects are not imported |
| LLM as compute | Prompts return structured data for scoring, filtering, translation, and synthesis |
| Rule before model | Use deterministic parsing for URLs, file paths, YAML, markdown, dates, and images |
| Loud fallbacks | Any generated placeholder teaser or rule-based synthesis should emit a warning |
| Downstream independence | Generated hubs are normal repositories, not submodules |

## Current Pipeline Shape

```text
configured sources
  -> candidate pool
  -> relevance filtering
  -> promotion to papers.yaml
  -> enrichment / teaser / ranking
  -> interpretation and literature review
  -> static Astro website
```

## Where LLMs Belong

Use LLMs for semantic tasks:

- paper relevance when keyword/rule checks are ambiguous
- scoring and TLDR generation
- deep paper analysis
- Chinese field generation
- taxonomy discovery
- cross-paper literature review synthesis

Do not use LLMs for deterministic tasks:

- YAML/JSON parsing
- URL classification when domains are known
- route generation
- GitHub Pages workflow generation
- static site file copying
- exact duplicate detection by IDs, URLs, and normalized titles

## Failure Policy

The generator should expose real problems:

- Missing required API keys should produce actionable errors or warnings.
- Teaser fallback SVGs should be clearly marked and retriable.
- Rule-based literature-review fallback should be visible in the UI until an LLM
  synthesis succeeds.
- GitHub/API rate limits should be handled with cache, throttling, and explicit
  retry timing, not by silently dropping sources.

This bias keeps generated hubs trustworthy: a page may be incomplete, but it
should not pretend that incomplete data is fully resolved.

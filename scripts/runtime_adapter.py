"""Local research adapter.

This adapter preserves the public helper surface that older generator code and
tests used, but the implementation is fully local to awesome-hub-generator. It
does not import or shell out to external research engines.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

from scripts.config_bridge import generate_env_file, sync_config

logger = logging.getLogger(__name__)


def _slugify(text: str) -> str:
    """Create a URL-safe slug from text."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text[:80].rstrip("-")


def _infer_venue(categories: List[str]) -> str:
    """Infer venue from arXiv categories."""
    return "arXiv"


class RuntimeAdapter:
    """Compatibility adapter backed by the generator's own arXiv pipeline."""

    def __init__(self, awesome_config: Dict[str, Any]):
        self.awesome_config = awesome_config

    def sync_config(self) -> None:
        """Apply runtime environment/configuration for local research calls."""
        sync_config(self.awesome_config)
        generate_env_file()
        logger.info("Local research runtime configuration synced")

    def run_daily_research(self) -> Any:
        """Run a local arXiv search and lightweight scoring pass.

        The returned object follows the same high-level shape that
        convert_to_papers_yaml accepts: scored_papers_by_source and
        analyses_by_source.
        """
        self.sync_config()
        from scripts.research_runtime import AnalysisAgent
        from scripts.sync import search_arxiv

        research = self.awesome_config.get("research", {})
        keywords = research.get("keywords", [])
        categories = research.get("arxiv_categories", [])
        search_days = int(research.get("daily_search_days", 3) or 3)
        date_from = (datetime.now() - timedelta(days=search_days)).strftime("%Y%m%d")
        date_to = datetime.now().strftime("%Y%m%d")
        papers = search_arxiv(keywords, categories, date_from, date_to, max_results=200)

        agent = AnalysisAgent()
        keyword_weights = {str(k): 1.0 for k in keywords}
        scored = []
        for paper in papers:
            meta = SimpleNamespace(
                paper_id=paper.get("arxiv_id") or paper.get("id") or _slugify(paper.get("title", "")),
                title=paper.get("title", ""),
                authors=paper.get("authors", []),
                abstract=paper.get("abstract", ""),
                published_date=paper.get("published", ""),
                url=paper.get("links", {}).get("paper", ""),
                pdf_url=paper.get("links", {}).get("pdf", ""),
                categories=paper.get("categories", []),
                source="arxiv",
            )
            try:
                score = agent.score_paper_with_keywords(
                    title=meta.title,
                    authors=", ".join(meta.authors),
                    abstract=meta.abstract,
                    keywords_dict=keyword_weights,
                )
            except Exception as exc:
                logger.warning("Local paper scoring failed for %s: %s", meta.title[:80], exc)
                score = SimpleNamespace(
                    total_score=0.0,
                    keyword_scores={},
                    author_bonus=0.0,
                    passing_score=0.0,
                    is_qualified=False,
                    tldr="",
                    reasoning="",
                    extracted_keywords=[],
                    abstract_cn="",
                )
            scored.append(
                {
                    "paper_metadata": meta,
                    "score_response": score,
                    "abstract_cn": getattr(score, "abstract_cn", ""),
                }
            )

        return SimpleNamespace(scored_papers_by_source={"arxiv": scored}, analyses_by_source={})

    def convert_to_papers_yaml(self, run_result: Any) -> List[Dict[str, Any]]:
        """Convert local run results to papers.yaml entries."""
        papers: List[Dict[str, Any]] = []
        analysis_lookup: Dict[str, Dict] = {}
        if getattr(run_result, "analyses_by_source", None):
            for analyses in run_result.analyses_by_source.values():
                for entry in analyses:
                    analysis_lookup[entry.get("paper_id", "")] = entry.get("analysis", {})

        for source, scored_list in getattr(run_result, "scored_papers_by_source", {}).items():
            for scored in scored_list:
                paper_meta = scored.get("paper_metadata")
                score_resp = scored.get("score_response")
                if not paper_meta or not score_resp:
                    continue
                paper_id = getattr(paper_meta, "paper_id", "")
                title = getattr(paper_meta, "title", "")
                published = getattr(paper_meta, "published_date", "")
                url = getattr(paper_meta, "url", "")
                pdf_url = getattr(paper_meta, "pdf_url", "")
                categories = getattr(paper_meta, "categories", [])

                from scripts.sync import extract_year

                year = extract_year({"published": published, "links": {"paper": url}, "venue": _infer_venue(categories)})
                entry: Dict[str, Any] = {
                    "id": _slugify(f"{title}-{year}"),
                    "title": title,
                    "authors": getattr(paper_meta, "authors", []),
                    "abstract": getattr(paper_meta, "abstract", ""),
                    "year": year,
                    "venue": _infer_venue(categories),
                    "category": "Others",
                    "tags": list(getattr(score_resp, "extracted_keywords", []) or [])[:8],
                    "representations": [],
                    "input_modalities": [],
                    "output_modalities": [],
                    "links": {"paper": url, "pdf": pdf_url},
                    "preview": "/assets/placeholder.svg",
                    "sources": [{"repo": source, "category": "arxiv"}],
                    "score": {
                        "total": float(getattr(score_resp, "total_score", 0.0) or 0.0),
                        "keyword_scores": getattr(score_resp, "keyword_scores", {}) or {},
                        "author_bonus": float(getattr(score_resp, "author_bonus", 0.0) or 0.0),
                        "passing_score": float(getattr(score_resp, "passing_score", 0.0) or 0.0),
                        "is_qualified": bool(getattr(score_resp, "is_qualified", False)),
                    },
                    "tldr": getattr(score_resp, "tldr", "") or "",
                    "reasoning": getattr(score_resp, "reasoning", "") or "",
                    "abstract_cn": scored.get("abstract_cn", ""),
                }
                if scored.get("title_cn"):
                    entry["title_cn"] = scored["title_cn"]
                if scored.get("tldr_cn"):
                    entry["tldr_cn"] = scored["tldr_cn"]
                if paper_id in analysis_lookup:
                    entry["analysis"] = analysis_lookup[paper_id]
                papers.append(entry)
        return papers

    @staticmethod
    def deduplicate(existing: List[Dict[str, Any]], new_items: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
        existing_titles = {e.get("title", "").lower().strip() for e in existing}
        existing_ids = {e.get("id", "") for e in existing}
        existing_urls = {e.get("links", {}).get("paper", "") for e in existing}
        added = 0
        merged = list(existing)
        for item in new_items:
            title = item.get("title", "").lower().strip()
            pid = item.get("id", "")
            purl = item.get("links", {}).get("paper", "")
            if title in existing_titles or pid in existing_ids or purl in existing_urls:
                continue
            merged.append(item)
            existing_titles.add(title)
            existing_ids.add(pid)
            existing_urls.add(purl)
            added += 1
        merged.sort(
            key=lambda x: (
                -int(x.get("year", 0) or 0),
                -x.get("score", {}).get("total", 0),
                x.get("title", ""),
            )
        )
        return merged, added

    def run_and_convert(self) -> List[Dict[str, Any]]:
        return self.convert_to_papers_yaml(self.run_daily_research())

    def run_and_merge(self, existing_papers: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
        return self.deduplicate(existing_papers, self.run_and_convert())

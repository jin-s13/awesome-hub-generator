"""Local research runtime helpers used by awesome-hub-generator.

This module intentionally contains only code owned by this repository.  It
replaces the former external research-engine integration with a small set of
interfaces needed by the generator: LLM scoring, PDF downloading/parsing hooks,
and runtime settings.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import requests

try:
    from scripts.openai_responses import call_openai_responses
except ImportError:  # pragma: no cover
    from openai_responses import call_openai_responses  # type: ignore


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _normalize_mineru_base_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url.endswith("/docs#"):
        url = url[:-6]
    if url.endswith("/docs"):
        url = url[:-5]
    return url.rstrip("/")


def _force_official_mineru() -> bool:
    return (
        os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
        and not _env_bool("MINERU_ALLOW_LOCAL_IN_CI")
    )


@dataclass
class Settings:
    """Runtime settings loaded from environment and optional JSON config."""

    ARK_API_KEY: str = field(default_factory=lambda: os.environ.get("ARK_API_KEY", ""))
    ARK_API_BASE_URL: str = field(
        default_factory=lambda: os.environ.get(
            "ARK_API_BASE_URL", "https://ark.cn-beijing.volces.com/api/coding/v3"
        )
    )
    ARK_MODEL_NAME: str = field(default_factory=lambda: os.environ.get("ARK_MODEL_NAME", "deepseek-v4-flash"))
    SMART_MODEL_NAME: str = field(default_factory=lambda: os.environ.get("SMART_MODEL_NAME", "deepseek-v4-pro"))
    RETRY_MAX_ATTEMPTS: int = 3
    RETRY_MIN_WAIT: float = 1
    RETRY_MAX_WAIT: float = 8
    TOKEN_TRACKING_ENABLED: bool = True
    MINERU_API_KEY: str = field(default_factory=lambda: os.environ.get("MINERU_API_KEY", ""))
    MINERU_BASE_URL: str = field(
        default_factory=lambda: os.environ.get("MINERU_BASE_URL", "https://mineru.net/api/v4")
    )
    MINERU_API_MODE: str = field(default_factory=lambda: os.environ.get("MINERU_API_MODE", "auto"))
    MINERU_MODEL_VERSION: str = field(default_factory=lambda: os.environ.get("MINERU_MODEL_VERSION", "vlm"))
    MINERU_POLL_INTERVAL: float = 3
    MINERU_POLL_TIMEOUT: float = 300

    def __post_init__(self) -> None:
        if _force_official_mineru():
            self.MINERU_BASE_URL = "https://mineru.net/api/v4"
            self.MINERU_API_MODE = "official"
        self.MINERU_BASE_URL = _normalize_mineru_base_url(self.MINERU_BASE_URL)

    def load_from_search_config(self, config_path: Optional[Path] = None) -> None:
        if config_path is None:
            config_path = Path(os.environ.get("HUB_RUNTIME_CONFIG", ""))
        if not config_path or not Path(config_path).exists():
            self.__post_init__()
            return
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
        pdf_parser = data.get("pdf_parser", {})
        self.MINERU_BASE_URL = pdf_parser.get("base_url", self.MINERU_BASE_URL)
        self.MINERU_API_MODE = pdf_parser.get("api_mode", self.MINERU_API_MODE)
        self.MINERU_MODEL_VERSION = pdf_parser.get("mineru_model_version", self.MINERU_MODEL_VERSION)
        self.MINERU_POLL_INTERVAL = float(pdf_parser.get("poll_interval", self.MINERU_POLL_INTERVAL))
        self.MINERU_POLL_TIMEOUT = float(pdf_parser.get("poll_timeout", self.MINERU_POLL_TIMEOUT))
        self.__post_init__()

    def ensure_directories(self) -> None:
        return None


settings = Settings()


@dataclass
class ScoreResponse:
    keyword_scores: Dict[str, float]
    expert_authors_found: List[str]
    reasoning: str
    tldr: str
    abstract_cn: str = ""
    extracted_keywords: List[str] = field(default_factory=list)
    author_bonus: float = 0.0
    passing_score: float = 0.0
    is_qualified: bool = False
    total_score: float = 0.0


class AnalysisAgent:
    """Small local analysis helper for scoring and PDF download."""

    def __init__(self, runtime_settings: Optional[Settings] = None):
        self.settings = runtime_settings or settings

    def _call_cheap_llm(self, prompt: str) -> str:
        if hasattr(self, "cheap_client"):
            return self._call_chat_client_with_json_fallback(self.cheap_client, prompt)
        if not self.settings.ARK_API_KEY:
            return ""
        messages = [{"role": "user", "content": prompt}]
        last_error: Optional[Exception] = None
        attempts = max(1, int(self.settings.RETRY_MAX_ATTEMPTS))
        for attempt in range(attempts):
            try:
                return call_openai_responses(
                    api_key=self.settings.ARK_API_KEY,
                    base_url=self.settings.ARK_API_BASE_URL,
                    model=self.settings.ARK_MODEL_NAME,
                    messages=messages,
                    temperature=0.1,
                    max_tokens=1024,
                    timeout=60,
                    response_format={"type": "json_object"},
                ).text
            except Exception as exc:
                last_error = exc
                if "response_format" in str(exc) or "json_object" in str(exc):
                    return call_openai_responses(
                        api_key=self.settings.ARK_API_KEY,
                        base_url=self.settings.ARK_API_BASE_URL,
                        model=self.settings.ARK_MODEL_NAME,
                        messages=messages,
                        temperature=0.1,
                        max_tokens=1024,
                        timeout=60,
                    ).text
                if attempt + 1 < attempts:
                    time.sleep(min(self.settings.RETRY_MAX_WAIT, self.settings.RETRY_MIN_WAIT * (2**attempt)))
        if last_error:
            raise last_error
        return ""

    def _call_chat_client_with_json_fallback(self, client: Any, prompt: str) -> str:
        messages = [{"role": "user", "content": prompt}]
        runtime_settings = getattr(self, "settings", settings)
        kwargs = {
            "model": runtime_settings.ARK_MODEL_NAME,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 1024,
            "response_format": {"type": "json_object"},
        }
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception as exc:
            if "response_format" not in str(exc) and "json_object" not in str(exc):
                raise
            kwargs.pop("response_format", None)
            response = client.chat.completions.create(**kwargs)
        return response.choices[0].message.content

    def score_paper_with_keywords(
        self,
        *,
        title: str,
        authors: str,
        abstract: str,
        keywords_dict: Dict[str, float],
    ) -> ScoreResponse:
        keyword_lines = "\n".join(f"- {k}: weight {v}" for k, v in keywords_dict.items())
        prompt = f"""Score this paper against the target keywords and return JSON only.

Title: {title}
Authors: {authors}
Abstract: {abstract}

Keywords:
{keyword_lines}

Return:
{{
  "keyword_scores": {{"keyword": 0-10}},
  "expert_authors_found": [],
  "reasoning": "short reason",
  "tldr": "one sentence",
  "abstract_cn": "Chinese abstract translation",
  "extracted_keywords": ["keyword"]
}}
"""
        raw = self._call_cheap_llm(prompt)
        data = _extract_json(raw) or {}
        keyword_scores = data.get("keyword_scores") if isinstance(data.get("keyword_scores"), dict) else {}
        weighted = 0.0
        for keyword, score in keyword_scores.items():
            try:
                weighted += float(score) * float(keywords_dict.get(keyword, 1.0))
            except (TypeError, ValueError):
                continue
        passing_score = max(1.0, min(10.0, sum(float(v) for v in keywords_dict.values()) * 1.5))
        return ScoreResponse(
            keyword_scores={str(k): float(v) for k, v in keyword_scores.items() if _is_number(v)},
            expert_authors_found=list(data.get("expert_authors_found") or []),
            reasoning=str(data.get("reasoning") or ""),
            tldr=str(data.get("tldr") or ""),
            abstract_cn=str(data.get("abstract_cn") or ""),
            extracted_keywords=list(data.get("extracted_keywords") or []),
            passing_score=passing_score,
            is_qualified=weighted >= passing_score,
            total_score=weighted,
        )

    def _download_pdf_bytes(self, pdf_url: str) -> bytes:
        response = requests.get(pdf_url, timeout=60, headers={"User-Agent": "awesome-hub-generator/1.0"})
        response.raise_for_status()
        return response.content


class MineruParser:
    """MinerU parser supporting local FastAPI and official async API modes."""

    def __init__(self, runtime_settings: Optional[Settings] = None):
        self.settings = runtime_settings or settings
        if _force_official_mineru():
            self.base_url = "https://mineru.net/api/v4"
            self.api_mode = "official"
        else:
            self.base_url = _normalize_mineru_base_url(self.settings.MINERU_BASE_URL)
            self.api_mode = self.settings.MINERU_API_MODE
        self.api_key = self.settings.MINERU_API_KEY
        self.model_version = self.settings.MINERU_MODEL_VERSION
        self.poll_interval = self.settings.MINERU_POLL_INTERVAL
        self.poll_timeout = self.settings.MINERU_POLL_TIMEOUT

    def _is_local_api(self) -> bool:
        if self.api_mode == "local":
            return True
        if self.api_mode == "official":
            return False
        return "mineru.net/api/v4" not in self.base_url

    def is_configured(self) -> bool:
        if self._is_local_api():
            return bool(self.base_url)
        return bool(self.api_key and self.base_url)

    def parse_pdf(self, pdf_url: str) -> str:
        if not self.is_configured():
            return ""
        if self._is_local_api():
            return self._parse_pdf_local(pdf_url)
        return self._parse_pdf_official(pdf_url)

    def _parse_pdf_local(self, pdf_url: str) -> str:
        pdf_response = requests.get(pdf_url, timeout=60)
        pdf_response.raise_for_status()
        filename = pdf_url.rstrip("/").split("/")[-1] or "paper.pdf"
        if not filename.endswith(".pdf"):
            filename = f"{filename}.pdf"
        response = requests.post(
            f"{self.base_url}/file_parse",
            files={"files": (filename, pdf_response.content, "application/pdf")},
            data={
                "return_md": "true",
                "backend": self.model_version or "pipeline",
            },
            timeout=self.poll_timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload.get("results"), dict):
            for item in payload["results"].values():
                if isinstance(item, dict) and item.get("md_content"):
                    return item["md_content"]
        return payload.get("md_content", "")

    def _parse_pdf_official(self, pdf_url: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        submit = requests.post(
            f"{self.base_url}/extract/task",
            headers=headers,
            json={"url": pdf_url, "model_version": self.model_version},
            timeout=60,
        )
        submit.raise_for_status()
        payload = submit.json()
        task_id = payload.get("task_id") or payload.get("data", {}).get("task_id")
        if not task_id:
            return ""
        deadline = time.time() + self.poll_timeout
        while time.time() < deadline:
            status = requests.get(f"{self.base_url}/extract/task/{task_id}", headers=headers, timeout=60)
            status.raise_for_status()
            data = status.json()
            if data.get("status") in {"done", "completed", "success"}:
                return data.get("md_content") or data.get("data", {}).get("md_content", "")
            if data.get("status") in {"failed", "error"}:
                return ""
            time.sleep(self.poll_interval)
        return ""


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _is_number(value: Any) -> bool:
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


__all__ = [
    "AnalysisAgent",
    "MineruParser",
    "ScoreResponse",
    "Settings",
    "settings",
]

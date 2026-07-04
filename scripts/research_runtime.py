"""Local research runtime helpers used by awesome-hub-generator.

This module intentionally contains only code owned by this repository.  It
replaces the former external research-engine integration with a small set of
interfaces needed by the generator: LLM scoring, PDF downloading/parsing hooks,
and runtime settings.
"""

from __future__ import annotations

import json
import io
import hashlib
import logging
import os
import re
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)
OFFICIAL_MINERU_BASE_URL = "https://mineru.net/api/v4"

try:
    from scripts.openai_responses import call_openai_responses
except ImportError:  # pragma: no cover
    from openai_responses import call_openai_responses  # type: ignore


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_override(name: str) -> Optional[str]:
    raw = os.environ.get(name)
    if raw is None:
        return None
    raw = raw.strip()
    return raw or None


def _normalize_mineru_base_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url.endswith("/docs#"):
        url = url[:-6]
    if url.endswith("/docs"):
        url = url[:-5]
    return url.rstrip("/")


def _local_mineru_backend(model_version: str = "vlm") -> str:
    backend = (model_version or "pipeline").strip().lower()
    if backend in {
        "pipeline",
        "vlm-engine",
        "hybrid-engine",
        "vlm-http-client",
        "hybrid-http-client",
    }:
        return backend
    if backend == "vlm":
        return "vlm-engine"
    return "pipeline"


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
            self.MINERU_BASE_URL = OFFICIAL_MINERU_BASE_URL
            self.MINERU_API_MODE = "official"
        elif str(self.MINERU_API_MODE).strip().lower() == "official":
            self.MINERU_BASE_URL = OFFICIAL_MINERU_BASE_URL
        self.MINERU_BASE_URL = _normalize_mineru_base_url(self.MINERU_BASE_URL)

    def load_from_search_config(self, config_path: Optional[Path] = None) -> None:
        if config_path is None:
            config_path = Path(os.environ.get("HUB_RUNTIME_CONFIG", ""))
        if not config_path or not Path(config_path).exists():
            self.__post_init__()
            return
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
        pdf_parser = data.get("pdf_parser", {})
        env_mineru_base_url = _env_override("MINERU_BASE_URL")
        env_mineru_api_mode = _env_override("MINERU_API_MODE")
        self.MINERU_BASE_URL = env_mineru_base_url or pdf_parser.get("base_url", self.MINERU_BASE_URL)
        self.MINERU_API_MODE = env_mineru_api_mode or pdf_parser.get("api_mode", self.MINERU_API_MODE)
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
            self.base_url = OFFICIAL_MINERU_BASE_URL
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
            try:
                local_text = self._parse_pdf_local(pdf_url)
            except Exception as exc:
                logger.warning(
                    "Local MinerU parse failed for %s via %s; %s",
                    pdf_url,
                    self.base_url,
                    exc,
                )
                local_text = ""
            if local_text and local_text.strip():
                return local_text
            if not self.api_key:
                logger.warning(
                    "Local MinerU returned no usable text for %s and MINERU_API_KEY is not configured; "
                    "official MinerU fallback is unavailable.",
                    pdf_url,
                )
                return ""
            logger.warning(
                "Local MinerU returned no usable text for %s; retrying with official MinerU API.",
                pdf_url,
            )
            return self._parse_pdf_official_fallback(pdf_url)
        return self._parse_pdf_official(pdf_url)

    def _parse_pdf_official_fallback(self, pdf_url: str) -> str:
        original_base_url = self.base_url
        original_api_mode = self.api_mode
        self.base_url = OFFICIAL_MINERU_BASE_URL
        self.api_mode = "official"
        try:
            return self._parse_pdf_official(pdf_url)
        finally:
            self.base_url = original_base_url
            self.api_mode = original_api_mode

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
                "return_images": "false",
                "response_format_zip": "false",
                "backend": _local_mineru_backend(self.model_version),
                "parse_method": "auto",
                "formula_enable": "false",
                "table_enable": "false",
                "image_analysis": "false",
            },
            timeout=self.poll_timeout,
        )
        response.raise_for_status()
        content_type = getattr(response, "headers", {}).get("Content-Type", "")
        if "zip" in content_type.lower() or response.content[:2] == b"PK":
            return self._extract_markdown_from_zip(response.content)
        payload = response.json()
        if isinstance(payload.get("results"), dict):
            for item in payload["results"].values():
                if isinstance(item, dict) and item.get("md_content"):
                    return item["md_content"]
        return payload.get("md_content", "")

    def _parse_pdf_official(self, pdf_url: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        task_cache_path = self._official_task_cache_path(pdf_url)
        task_id = self._read_cached_official_task(task_cache_path, pdf_url)
        if task_id:
            logger.info("Resuming official MinerU task %s for %s", task_id, pdf_url)
        else:
            task_id = self._submit_official_task(pdf_url, headers)
            self._write_official_task_cache(task_cache_path, pdf_url, task_id, "submitted")

        return self._poll_official_task(pdf_url, headers, task_id, task_cache_path)

    def _submit_official_task(self, pdf_url: str, headers: Dict[str, str]) -> str:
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
            raise RuntimeError(f"Official MinerU submit response did not include task_id; keys={sorted(payload.keys())}")
        return str(task_id)

    def _poll_official_task(
        self,
        pdf_url: str,
        headers: Dict[str, str],
        task_id: str,
        task_cache_path: Optional[Path],
    ) -> str:
        deadline = time.time() + self.poll_timeout
        last_state = ""
        while time.time() < deadline:
            status = requests.get(f"{self.base_url}/extract/task/{task_id}", headers=headers, timeout=60)
            status.raise_for_status()
            data = status.json()
            status_value = data.get("status") or data.get("data", {}).get("status")
            state_value = data.get("state") or data.get("data", {}).get("state")
            last_state = str(status_value or state_value or "")
            if status_value in {"done", "completed", "success"} or state_value == "done":
                md_content = data.get("md_content") or data.get("data", {}).get("md_content", "")
                if md_content:
                    self._clear_official_task_cache(task_cache_path)
                    return md_content
                zip_url = data.get("full_zip_url") or data.get("data", {}).get("full_zip_url", "")
                if zip_url:
                    zip_response = requests.get(zip_url, timeout=60)
                    zip_response.raise_for_status()
                    markdown = self._extract_markdown_from_zip(zip_response.content)
                    if markdown:
                        self._clear_official_task_cache(task_cache_path)
                        return markdown
                    self._clear_official_task_cache(task_cache_path)
                    raise RuntimeError(
                        f"Official MinerU task {task_id} completed but result ZIP contained no markdown"
                    )
                data_keys = sorted(data.get("data", {}).keys()) if isinstance(data.get("data"), dict) else []
                self._clear_official_task_cache(task_cache_path)
                raise RuntimeError(
                    f"Official MinerU task {task_id} completed without md_content or full_zip_url; "
                    f"status_keys={sorted(data.keys())}; data_keys={data_keys}"
                )
            if status_value in {"failed", "error"} or state_value == "failed":
                self._clear_official_task_cache(task_cache_path)
                raise RuntimeError(f"Official MinerU task {task_id} failed with state={last_state}")
            self._write_official_task_cache(task_cache_path, pdf_url, task_id, last_state or "pending")
            time.sleep(self.poll_interval)
        self._write_official_task_cache(task_cache_path, pdf_url, task_id, last_state or "timeout")
        raise TimeoutError(
            f"Official MinerU task {task_id} timed out after {self.poll_timeout:.0f}s; last_state={last_state or 'unknown'}"
        )

    def _official_task_cache_path(self, pdf_url: str) -> Optional[Path]:
        explicit_dir = _env_override("MINERU_TASK_CACHE_DIR")
        cache_root = _env_override("HUB_CACHE_DIR")
        resource_dir = _env_override("HUB_RESOURCE_DIR")
        if explicit_dir:
            cache_dir = Path(explicit_dir)
        elif cache_root:
            cache_dir = Path(cache_root) / "mineru_tasks"
        elif resource_dir:
            cache_dir = Path(resource_dir).parent / ".cache" / "mineru_tasks"
        else:
            return None
        cache_key = hashlib.sha256(
            f"{self.base_url}|{self.model_version}|{pdf_url}".encode("utf-8")
        ).hexdigest()
        return cache_dir / f"{cache_key}.json"

    def _read_cached_official_task(self, cache_path: Optional[Path], pdf_url: str) -> Optional[str]:
        if not cache_path or not cache_path.exists():
            return None
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring unreadable MinerU task cache %s: %s", cache_path, exc)
            return None
        if (
            data.get("pdf_url") != pdf_url
            or data.get("base_url") != self.base_url
            or data.get("model_version") != self.model_version
            or not data.get("task_id")
        ):
            logger.warning("Ignoring stale MinerU task cache %s", cache_path)
            return None
        return str(data["task_id"])

    def _write_official_task_cache(
        self,
        cache_path: Optional[Path],
        pdf_url: str,
        task_id: str,
        state: str,
    ) -> None:
        if not cache_path:
            return
        payload = {
            "pdf_url": pdf_url,
            "base_url": self.base_url,
            "model_version": self.model_version,
            "task_id": task_id,
            "state": state,
            "updated_at": time.time(),
        }
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Failed to write MinerU task cache %s: %s", cache_path, exc)

    def _clear_official_task_cache(self, cache_path: Optional[Path]) -> None:
        if not cache_path:
            return
        try:
            cache_path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Failed to clear MinerU task cache %s: %s", cache_path, exc)

    @staticmethod
    def _extract_markdown_from_zip(zip_bytes: bytes) -> str:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            markdown_files = [
                name
                for name in archive.namelist()
                if not name.endswith("/") and name.lower().endswith((".md", ".markdown"))
            ]
            if not markdown_files:
                return ""
            preferred = sorted(
                markdown_files,
                key=lambda name: (Path(name).name.lower() not in {"full.md", "result.md"}, len(name)),
            )[0]
            return archive.read(preferred).decode("utf-8", errors="replace")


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

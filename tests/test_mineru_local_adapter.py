"""Tests for the local MinerU FastAPI adapter."""

import io
import zipfile
from unittest.mock import MagicMock

import pytest

from scripts.research_runtime import MineruParser, Settings
import scripts.research_runtime as research_runtime
import scripts.fetch_teasers as fetch_teasers  # noqa: E402
from scripts.config_bridge import awesome_to_runtime_config  # noqa: E402


class _JsonResponse:
    def __init__(self, data, status_code=200, content=b""):
        self._data = data
        self.status_code = status_code
        self.content = content

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _zip_with_image(path="paper/images/figure1.png", data=None):
    payload = data or b"x" * (12 * 1024)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(path, payload)
        zf.writestr("paper/txt/paper.md", "![figure](images/figure1.png)")
    return buffer.getvalue()


def test_local_mineru_parser_uploads_pdf_and_returns_markdown(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "http://mineru.local:2511/docs#/", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "local", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "pipeline", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)

    pdf_response = _JsonResponse({}, content=b"%PDF-1.4")
    parse_response = _JsonResponse(
        {
            "status": "completed",
            "results": {
                "2501.00001": {
                    "md_content": "## Parsed by local MinerU",
                    "images": {},
                }
            },
        }
    )
    get_mock = MagicMock(return_value=pdf_response)
    post_mock = MagicMock(return_value=parse_response)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)

    parser = MineruParser()

    assert parser.is_configured() is True
    assert parser.parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "## Parsed by local MinerU"

    get_mock.assert_called_once_with("https://arxiv.org/pdf/2501.00001.pdf", timeout=60)
    post_mock.assert_called_once()
    assert post_mock.call_args.args[0] == "http://mineru.local:2511/file_parse"
    assert post_mock.call_args.kwargs["data"]["return_md"] == "true"
    assert post_mock.call_args.kwargs["data"]["parse_method"] == "auto"
    assert post_mock.call_args.kwargs["data"]["response_format_zip"] == "false"
    assert post_mock.call_args.kwargs["data"]["backend"] == "pipeline"
    uploaded = post_mock.call_args.kwargs["files"]["files"]
    assert uploaded[0] == "2501.00001.pdf"
    assert uploaded[2] == "application/pdf"


def test_local_mineru_parser_maps_vlm_backend(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "http://mineru.local:2511", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "local", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)

    get_mock = MagicMock(return_value=_JsonResponse({}, content=b"%PDF-1.4"))
    post_mock = MagicMock(return_value=_JsonResponse({"md_content": "parsed"}))
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)

    assert MineruParser().parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "parsed"
    assert post_mock.call_args.kwargs["data"]["backend"] == "vlm-engine"


def test_official_mineru_parser_downloads_zip_markdown(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "https://mineru.net/api/v4", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "official", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)

    submit_response = _JsonResponse({"code": 0, "data": {"task_id": "task-1"}})
    status_response = _JsonResponse({"code": 0, "data": {"state": "done", "full_zip_url": "https://files.example/result.zip"}})
    zip_response = _JsonResponse({}, content=_zip_with_image(path="paper/images/figure1.png"))
    post_mock = MagicMock(return_value=submit_response)
    get_mock = MagicMock(side_effect=[status_response, zip_response])
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)

    parser = MineruParser()

    assert parser.parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "![figure](images/figure1.png)"
    post_mock.assert_called_once()
    assert get_mock.call_args_list[0].args[0] == "https://mineru.net/api/v4/extract/task/task-1"
    assert get_mock.call_args_list[1].args[0] == "https://files.example/result.zip"


def test_official_mineru_parser_reports_timeout(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "https://mineru.net/api/v4", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "official", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 0, raising=False)

    post_mock = MagicMock(return_value=_JsonResponse({"code": 0, "data": {"task_id": "task-1"}}))
    get_mock = MagicMock()
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)

    with pytest.raises(TimeoutError, match="Official MinerU task task-1 timed out"):
        MineruParser().parse_pdf("https://arxiv.org/pdf/2501.00001.pdf")
    get_mock.assert_not_called()


def test_official_mineru_parser_resumes_cached_pending_task(monkeypatch, tmp_path):
    monkeypatch.setenv("MINERU_TASK_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "https://mineru.net/api/v4", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "official", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 0, raising=False)

    post_mock = MagicMock(return_value=_JsonResponse({"code": 0, "data": {"task_id": "task-pending"}}))
    get_mock = MagicMock()
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)

    with pytest.raises(TimeoutError, match="task-pending"):
        MineruParser().parse_pdf("https://arxiv.org/pdf/2501.00001.pdf")

    cache_files = list(tmp_path.glob("*.json"))
    assert len(cache_files) == 1
    assert "task-pending" in cache_files[0].read_text(encoding="utf-8")

    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)
    post_mock.reset_mock()
    status_response = _JsonResponse({"code": 0, "data": {"state": "done", "full_zip_url": "https://files.example/result.zip"}})
    zip_response = _JsonResponse({}, content=_zip_with_image())
    get_mock.side_effect = [status_response, zip_response]

    assert MineruParser().parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "![figure](images/figure1.png)"
    post_mock.assert_not_called()
    assert get_mock.call_args_list[0].args[0] == "https://mineru.net/api/v4/extract/task/task-pending"
    assert list(tmp_path.glob("*.json")) == []


def test_official_mineru_task_cache_stays_outside_resource_dir(monkeypatch, tmp_path):
    resource_dir = tmp_path / "resource"
    monkeypatch.delenv("MINERU_TASK_CACHE_DIR", raising=False)
    monkeypatch.delenv("HUB_CACHE_DIR", raising=False)
    monkeypatch.setenv("HUB_RESOURCE_DIR", str(resource_dir))
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "https://mineru.net/api/v4", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "official", raising=False)

    cache_path = MineruParser()._official_task_cache_path("https://arxiv.org/pdf/2501.00001.pdf")

    assert cache_path is not None
    assert cache_path.parent == tmp_path / ".cache" / "mineru_tasks"
    assert resource_dir not in cache_path.parents


def test_local_mineru_parser_falls_back_to_official_when_local_fails(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "http://mineru.local:2511", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "local", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)

    pdf_response = _JsonResponse({}, content=b"%PDF-1.4")
    local_failure = _JsonResponse({"detail": "bad backend"}, status_code=400)
    submit_response = _JsonResponse({"code": 0, "data": {"task_id": "task-1"}})
    status_response = _JsonResponse({"code": 0, "data": {"state": "done", "full_zip_url": "https://files.example/result.zip"}})
    zip_response = _JsonResponse({}, content=_zip_with_image())
    post_mock = MagicMock(side_effect=[local_failure, submit_response])
    get_mock = MagicMock(side_effect=[pdf_response, status_response, zip_response])
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)

    parser = MineruParser()

    assert parser.parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "![figure](images/figure1.png)"
    assert parser.base_url == "http://mineru.local:2511"
    assert post_mock.call_args_list[0].args[0] == "http://mineru.local:2511/file_parse"
    assert post_mock.call_args_list[1].args[0] == "https://mineru.net/api/v4/extract/task"
    assert get_mock.call_args_list[1].args[0] == "https://mineru.net/api/v4/extract/task/task-1"


def test_local_mineru_parser_falls_back_to_official_when_local_returns_empty(monkeypatch):
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "mineru-test-key", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "http://mineru.local:2511", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "local", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_MODEL_VERSION", "vlm", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_INTERVAL", 0, raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_POLL_TIMEOUT", 30, raising=False)

    pdf_response = _JsonResponse({}, content=b"%PDF-1.4")
    local_empty = _JsonResponse({"status": "completed", "results": {"2501.00001": {"md_content": ""}}})
    submit_response = _JsonResponse({"code": 0, "data": {"task_id": "task-1"}})
    status_response = _JsonResponse({"code": 0, "data": {"state": "done", "full_zip_url": "https://files.example/result.zip"}})
    zip_response = _JsonResponse({}, content=_zip_with_image())
    post_mock = MagicMock(side_effect=[local_empty, submit_response])
    get_mock = MagicMock(side_effect=[pdf_response, status_response, zip_response])
    monkeypatch.setattr(research_runtime.requests, "post", post_mock)
    monkeypatch.setattr(research_runtime.requests, "get", get_mock)

    parser = MineruParser()

    assert parser.parse_pdf("https://arxiv.org/pdf/2501.00001.pdf") == "![figure](images/figure1.png)"
    assert parser.base_url == "http://mineru.local:2511"
    assert post_mock.call_args_list[1].args[0] == "https://mineru.net/api/v4/extract/task"


def test_fetch_teasers_uses_local_mineru_zip_without_api_key(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch_teasers, "MINERU_API_KEY", "")
    monkeypatch.setattr(fetch_teasers, "MINERU_BASE_URL", "http://mineru.local:2511/docs#/")
    monkeypatch.setattr(fetch_teasers, "MINERU_API_MODE", "local", raising=False)

    pdf_response = _JsonResponse({}, content=b"%PDF-1.4")
    zip_response = _JsonResponse({}, content=_zip_with_image())
    zip_response.headers = {"Content-Type": "application/zip"}
    get_mock = MagicMock(return_value=pdf_response)
    post_mock = MagicMock(return_value=zip_response)
    monkeypatch.setattr(fetch_teasers.requests, "get", get_mock)
    monkeypatch.setattr(fetch_teasers.requests, "post", post_mock)

    dest = tmp_path / "teaser.png"

    assert fetch_teasers._extract_pdf_figures_mineru("2501.00001", dest) is True
    assert dest.read_bytes() == b"x" * (12 * 1024)

    get_mock.assert_called_once_with(
        "https://arxiv.org/pdf/2501.00001.pdf",
        timeout=60,
        verify=fetch_teasers.MINERU_VERIFY_SSL,
    )
    post_mock.assert_called_once()
    assert post_mock.call_args.args[0] == "http://mineru.local:2511/file_parse"
    assert post_mock.call_args.kwargs["data"]["response_format_zip"] == "true"


def test_github_actions_forces_official_mineru_for_parser(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("MINERU_ALLOW_LOCAL_IN_CI", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_KEY", "", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_BASE_URL", "http://mineru.local:2511", raising=False)
    monkeypatch.setattr(research_runtime.settings, "MINERU_API_MODE", "auto", raising=False)

    parser = MineruParser()

    assert parser.base_url == "https://mineru.net/api/v4"
    assert parser.api_mode == "official"
    assert parser._is_local_api() is False
    assert parser.is_configured() is False


def test_github_actions_forces_official_mineru_for_teasers(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("MINERU_ALLOW_LOCAL_IN_CI", raising=False)
    monkeypatch.setattr(fetch_teasers, "MINERU_BASE_URL", "http://mineru.local:2511")
    monkeypatch.setattr(fetch_teasers, "MINERU_API_MODE", "auto", raising=False)

    assert fetch_teasers._is_local_mineru_api() is False


def test_github_actions_does_not_export_local_mineru_to_runtime_config(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("MINERU_ALLOW_LOCAL_IN_CI", raising=False)

    config = awesome_to_runtime_config(
        {
            "project": {"name": "Test"},
            "research": {
                "deep_analysis": {
                    "pdf_parser": "mineru",
                    "mineru_base_url": "http://mineru.local:2511",
                    "mineru_api_mode": "local",
                }
            },
        }
    )

    assert config["pdf_parser"]["base_url"] == "https://mineru.net/api/v4"
    assert config["pdf_parser"]["api_mode"] == "official"


def test_github_actions_settings_ignores_local_mineru_config(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("MINERU_ALLOW_LOCAL_IN_CI", raising=False)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        """
        {
          "pdf_parser": {
            "mode": "mineru",
            "base_url": "http://mineru.local:2511",
            "api_mode": "local"
          }
        }
        """,
        encoding="utf-8",
    )

    settings = Settings()
    settings.load_from_search_config(config_path)

    assert settings.MINERU_BASE_URL == "https://mineru.net/api/v4"
    assert settings.MINERU_API_MODE == "official"


def test_settings_env_mode_official_overrides_local_runtime_config(monkeypatch, tmp_path):
    monkeypatch.setenv("MINERU_API_MODE", "official")
    monkeypatch.setenv("MINERU_BASE_URL", "http://mineru.local:2511")
    config_path = tmp_path / "config.json"
    config_path.write_text(
        """
        {
          "pdf_parser": {
            "mode": "mineru",
            "base_url": "http://mineru.local:2511",
            "api_mode": "local"
          }
        }
        """,
        encoding="utf-8",
    )

    settings = Settings()
    settings.load_from_search_config(config_path)

    assert settings.MINERU_BASE_URL == "https://mineru.net/api/v4"
    assert settings.MINERU_API_MODE == "official"

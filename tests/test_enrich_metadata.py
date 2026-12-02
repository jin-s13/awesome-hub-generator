import logging
import threading

import pytest
import requests

from scripts import enrich_metadata


@pytest.mark.parametrize("status", [401, 403])
def test_mineru_auth_failure_stops_live_calls_but_preserves_cache_and_fallback(tmp_path, monkeypatch, caplog, status):
    from scripts import research_runtime

    calls = []
    class Parser:
        poll_timeout = 60

        def is_configured(self):
            return True
        def parse_pdf(self, url):
            calls.append(url)
            response = requests.Response()
            response.status_code = status
            response.url = "https://mineru.net/api/v4/extract/task"
            raise requests.HTTPError("Unauthorized", response=response)

    monkeypatch.setenv("HUB_RESOURCE_DIR", str(tmp_path))
    monkeypatch.setattr(enrich_metadata, "_MINERU_AUTH_FAILED", threading.Event())
    monkeypatch.setattr(research_runtime, "MineruParser", Parser)
    monkeypatch.setattr(enrich_metadata, "_fetch_pdf_text", lambda *args: "PDF fallback text")
    monkeypatch.setattr(enrich_metadata, "_extract_affiliations_from_pdf", lambda text: {"authors": ["Author"], "affiliations": ["Lab"]})
    with caplog.at_level(logging.WARNING, logger="enrich_metadata"):
        first, second = {}, {}
        assert enrich_metadata._apply_pdf_metadata_fallback(first, "2601.00001", 30)
        assert enrich_metadata._apply_pdf_metadata_fallback(second, "2601.00002", 30)
    assert first == second == {"authors": ["Author"], "affiliations": ["Lab"]}
    assert len(calls) == 1
    assert "MINERU_API_KEY" in caplog.text
    cache = tmp_path / "mineru_pdf_text"
    cache.mkdir()
    (cache / "2601.00003.md").write_text("Previously parsed full text")
    assert enrich_metadata._fetch_mineru_pdf_text("2601.00003") == "Previously parsed full text"


def test_mineru_transient_failure_does_not_disable_future_calls(tmp_path, monkeypatch):
    from scripts import research_runtime
    calls = []
    class Parser:
        poll_timeout = 60

        def is_configured(self):
            return True
        def parse_pdf(self, url):
            calls.append(url)
            if len(calls) == 1:
                raise requests.Timeout("temporary timeout")
            return "Recovered full text"
    monkeypatch.setenv("HUB_RESOURCE_DIR", str(tmp_path))
    monkeypatch.setattr(enrich_metadata, "_MINERU_AUTH_FAILED", threading.Event())
    monkeypatch.setattr(research_runtime, "MineruParser", Parser)
    assert enrich_metadata._fetch_mineru_pdf_text("2601.00001") is None
    assert enrich_metadata._fetch_mineru_pdf_text("2601.00002") == "Recovered full text"
    assert len(calls) == 2


def test_mineru_result_download_403_does_not_disable_api(tmp_path, monkeypatch):
    from scripts import research_runtime
    class Parser:
        poll_timeout = 60

        def is_configured(self):
            return True
        def parse_pdf(self, url):
            response = requests.Response()
            response.status_code = 403
            response.url = "https://results.example.test/expired-download.zip"
            raise requests.HTTPError("Expired result link", response=response)
    monkeypatch.setenv("HUB_RESOURCE_DIR", str(tmp_path))
    monkeypatch.setattr(enrich_metadata, "_MINERU_AUTH_FAILED", threading.Event())
    monkeypatch.setattr(research_runtime, "MineruParser", Parser)
    assert enrich_metadata._fetch_mineru_pdf_text("2601.00001") is None
    assert not enrich_metadata._MINERU_AUTH_FAILED.is_set()


def test_fetch_pdf_text_warns_once_when_pdftotext_missing(monkeypatch, caplog):
    monkeypatch.setattr(enrich_metadata.shutil, "which", lambda name: None)
    monkeypatch.setattr(enrich_metadata, "_PDFTOTEXT_WARNING_EMITTED", False)

    with caplog.at_level(logging.WARNING, logger="enrich_metadata"):
        assert enrich_metadata._fetch_pdf_text("2401.00001") is None
        assert enrich_metadata._fetch_pdf_text("2401.00002") is None

    messages = [record.getMessage() for record in caplog.records]
    assert len([message for message in messages if "pdftotext not found" in message]) == 1
    assert "Poppler" in messages[0]


def test_pdf_metadata_fallback_prefers_mineru_over_pdftotext(monkeypatch):
    calls = []

    def fake_mineru(arxiv_id, poll_timeout=None):
        calls.append(("mineru", arxiv_id))
        return "John Doe\nExample University\nAbstract"

    def fake_pdftotext(arxiv_id, timeout):
        calls.append(("pdftotext", arxiv_id))
        return "Jane Doe\nFallback Institute"

    monkeypatch.setattr(enrich_metadata, "_fetch_mineru_pdf_text", fake_mineru)
    monkeypatch.setattr(enrich_metadata, "_fetch_pdf_text", fake_pdftotext)
    monkeypatch.setattr(
        enrich_metadata,
        "_extract_affiliations_from_pdf",
        lambda text: {"authors": ["John Doe"], "affiliations": ["Example University"]},
    )

    enriched = {}

    assert enrich_metadata._apply_pdf_metadata_fallback(enriched, "2401.00001", 30) is True
    assert enriched == {"authors": ["John Doe"], "affiliations": ["Example University"]}
    assert calls == [("mineru", "2401.00001")]


def test_pdf_metadata_fallback_uses_pdftotext_when_mineru_empty(monkeypatch):
    calls = []

    monkeypatch.setattr(enrich_metadata, "_fetch_mineru_pdf_text", lambda arxiv_id, poll_timeout=None: calls.append(("mineru", arxiv_id)) or "")
    monkeypatch.setattr(
        enrich_metadata,
        "_fetch_pdf_text",
        lambda arxiv_id, timeout: calls.append(("pdftotext", arxiv_id)) or "Jane Doe\nFallback Institute",
    )
    monkeypatch.setattr(
        enrich_metadata,
        "_extract_affiliations_from_pdf",
        lambda text: {"authors": ["Jane Doe"], "affiliations": ["Fallback Institute"]},
    )

    enriched = {}

    assert enrich_metadata._apply_pdf_metadata_fallback(enriched, "2401.00002", 30) is True
    assert enriched == {"authors": ["Jane Doe"], "affiliations": ["Fallback Institute"]}
    assert calls == [("mineru", "2401.00002"), ("pdftotext", "2401.00002")]


def test_enrich_papers_retries_partial_enriched_metadata(monkeypatch):
    calls = []
    papers = [
        {
            "id": "partial",
            "links": {"paper": "https://arxiv.org/abs/2401.00003"},
            "enriched": {"authors": ["Ada Lovelace"]},
        }
    ]

    def fake_enrich_paper(paper, timeout=30, mineru_poll_timeout=None, use_mineru_pdf_fallback=True):
        calls.append((paper["id"], mineru_poll_timeout, use_mineru_pdf_fallback))
        paper["enriched"]["affiliations"] = ["Example Lab"]
        return paper

    monkeypatch.setattr(enrich_metadata, "enrich_paper", fake_enrich_paper)

    result = enrich_metadata.enrich_papers(
        papers,
        {
            "research": {
                "enrichment": {
                    "enabled": True,
                    "max_concurrent": 1,
                    "request_timeout": 30,
                    "progress_interval_seconds": 1,
                    "mineru_poll_timeout": 180,
                    "use_mineru_pdf_fallback": True,
                    "extract_affiliations": True,
                    "extract_figures": False,
                    "extract_methods": False,
                }
            }
        },
    )

    assert calls == [("partial", 180.0, True)]
    assert result[0]["enriched"]["affiliations"] == ["Example Lab"]

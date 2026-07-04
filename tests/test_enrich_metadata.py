import logging

from scripts import enrich_metadata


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

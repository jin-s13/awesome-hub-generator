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

    def fake_mineru(arxiv_id):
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

    monkeypatch.setattr(enrich_metadata, "_fetch_mineru_pdf_text", lambda arxiv_id: calls.append(("mineru", arxiv_id)) or "")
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

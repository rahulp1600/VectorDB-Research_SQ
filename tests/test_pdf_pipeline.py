"""Unit and fault-injection tests for the LawEaseLM batch PDF ingestion pipeline."""

from __future__ import annotations

import pandas as pd
import pymupdf

from config import PdfIngestionConfig
from src.main import run_pdf_batch_pipeline


def _create_text_pdf(path, pages_text: list[str]) -> None:
    doc = pymupdf.open()
    for txt in pages_text:
        page = doc.new_page()
        if txt:
            page.insert_text((72, 72), txt, fontsize=11)
    doc.save(path)
    doc.close()


def _create_image_only_page(doc) -> None:
    page = doc.new_page()
    # Insert a 10x10 solid PNG pixmap with zero text layer to simulate a scanned page
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), 0)
    pix.clear_with(200)
    page.insert_image(pymupdf.Rect(50, 50, 150, 150), pixmap=pix)


def test_pdf_batch_handles_corrupted_encrypted_scanned_duplicate_and_resume(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    sub_dir = pdf_dir / "nested"
    pdf_dir.mkdir()
    sub_dir.mkdir()

    # 1. Valid 2-page PDF
    valid_pdf = pdf_dir / "valid_judgment.pdf"
    _create_text_pdf(
        valid_pdf,
        [
            "IN THE HIGH COURT OF JUDICATURE\n1. The appeal is filed under Section 374 Cr.P.C. " * 4,
            "2. Having heard counsel for both sides, the order is affirmed. " * 4,
        ],
    )

    # 2. Exact duplicate in nested folder with same name? Different name or same name
    dup_pdf = sub_dir / "valid_judgment.pdf"
    dup_pdf.write_bytes(valid_pdf.read_bytes())

    # 3. Mixed PDF: Page 1 valid text, Page 2 image-only scanned page
    mixed_pdf = pdf_dir / "mixed_scanned.pdf"
    mixed_doc = pymupdf.open()
    p1 = mixed_doc.new_page()
    p1.insert_text((72, 72), "Valid legal text on page one exceeding fifty characters easily.", fontsize=11)
    _create_image_only_page(mixed_doc)
    mixed_doc.save(mixed_pdf)
    mixed_doc.close()

    # 4. Fully scanned PDF (image-only, 0 extractable text)
    scanned_pdf = pdf_dir / "all_scanned.pdf"
    scanned_doc = pymupdf.open()
    _create_image_only_page(scanned_doc)
    scanned_doc.save(scanned_pdf)
    scanned_doc.close()

    # 5. Password-protected PDF
    enc_pdf = pdf_dir / "locked.pdf"
    enc_doc = pymupdf.open()
    ep = enc_doc.new_page()
    ep.insert_text((72, 72), "Secret judgment text", fontsize=11)
    enc_doc.save(
        enc_pdf,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner123",
        user_pw="user123",
    )
    enc_doc.close()

    # 6. Corrupted PDF (invalid bytes) and 0-byte PDF
    corrupt_pdf = pdf_dir / "corrupted.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.4\nnot-a-valid-xref-table-corrupted-bytes")
    zero_pdf = pdf_dir / "empty_zero_bytes.pdf"
    zero_pdf.write_bytes(b"")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    doc_csv = out_dir / "pdf_document_results.csv"
    content_csv = out_dir / "pdf_extracted_content.csv"
    failed_csv = out_dir / "pdf_failed_and_partial.csv"
    txt_rep = out_dir / "pdf_ingestion_report.txt"
    json_rep = out_dir / "pdf_ingestion_report.json"
    ckpt = out_dir / "ckpt.jsonl"

    cfg = PdfIngestionConfig(input_dir=pdf_dir, archive_existing_outputs=True, resume_from_checkpoint=True)
    report1 = run_pdf_batch_pipeline(
        config=cfg,
        doc_csv_path=doc_csv,
        content_csv_path=content_csv,
        failed_csv_path=failed_csv,
        report_txt_path=txt_rep,
        report_json_path=json_rep,
        checkpoint_path=ckpt,
    )

    assert report1["summary"]["total_pdfs_discovered"] == 7
    assert report1["summary"]["successful_pdfs"] == 1
    assert report1["summary"]["partial_pdfs"] == 1
    assert report1["summary"]["duplicate_pdfs"] == 1

    doc_df = pd.read_csv(doc_csv, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    statuses = dict(zip(doc_df["filename"], doc_df["processing_status"]))
    assert statuses["mixed_scanned.pdf"] == "partial_success"
    assert statuses["all_scanned.pdf"] == "suspected_scanned_ocr_needed"
    assert statuses["locked.pdf"] == "password_protected"
    assert statuses["corrupted.pdf"] == "corrupted_pdf"
    assert statuses["empty_zero_bytes.pdf"] == "corrupted_pdf"

    # Mixed PDF must STILL have its valid page 1 extracted and page 2 marked suspected_scanned
    content_df = pd.read_csv(content_csv, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    mixed_rows = content_df[content_df["filename"] == "mixed_scanned.pdf"]
    assert len(mixed_rows) == 2
    assert "Valid legal text on page one" in mixed_rows.iloc[0]["extracted_text"]
    assert mixed_rows.iloc[1]["extraction_status"] == "suspected_scanned"

    # Re-run with resume=True: must resume from checkpoint AND archive previous outputs safely
    report2 = run_pdf_batch_pipeline(
        config=cfg,
        doc_csv_path=doc_csv,
        content_csv_path=content_csv,
        failed_csv_path=failed_csv,
        report_txt_path=txt_rep,
        report_json_path=json_rep,
        checkpoint_path=ckpt,
    )
    assert report2["resumed_from_checkpoint_count"] == 6  # all 6 unique PDFs resumed
    archive_files = list((out_dir / "archive").glob("pdf_document_results_*.csv"))
    assert len(archive_files) == 1

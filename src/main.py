"""Batch PDF ingestion, validation, chunking, CSV export, and reporting for LawEaseLM."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from config import (
    PDF_CHECKPOINT_FILE,
    PDF_DOCUMENT_RESULTS_CSV,
    PDF_EXTRACTED_CONTENT_CSV,
    PDF_FAILED_PARTIAL_CSV,
    PDF_INGESTION_LOG_FILE,
    PDF_INGESTION_REPORT_JSON,
    PDF_INGESTION_REPORT_TXT,
    PdfIngestionConfig,
    ensure_project_directories,
)
from src.chunker import create_chunks
from src.deduplication import index_and_deduplicate_pdfs
from src.logging_utils import get_logger
from src.pdf_extractor import extract_pdf_detailed
from src.registry import PdfCheckpointRegistry, archive_existing_file, atomic_write_text, checkpoint_key
from src.scanner import scan_pdfs_detailed
from src.validator import classify_pdf_extraction

logger = get_logger("pdf_ingestion", log_file=PDF_INGESTION_LOG_FILE)

DOC_RESULT_COLUMNS = [
    "document_id",
    "filename",
    "relative_path",
    "source_path",
    "file_size_bytes",
    "file_hash",
    "processing_status",
    "total_pages",
    "successfully_extracted_pages",
    "failed_pages",
    "empty_pages",
    "suspected_scanned_pages",
    "low_text_pages",
    "garbled_pages",
    "total_extracted_characters",
    "total_chunks",
    "avg_chars_per_page",
    "extraction_method",
    "is_large_pdf",
    "requires_ocr_review",
    "processed_at_utc",
    "error_message",
]

CONTENT_COLUMNS = [
    "document_id",
    "filename",
    "relative_path",
    "page_number",
    "total_pages",
    "chunk_index",
    "chunk_id",
    "extraction_status",
    "text_length",
    "word_count",
    "extracted_text",
]


def _format_page_list(pages: list[int]) -> str:
    return ",".join(str(p) for p in pages) if pages else ""


def _build_content_rows_for_pdf(
    doc_id: str,
    relative_path: str,
    extraction_result: dict[str, Any],
    classification: dict[str, Any],
    chunk_size: int,
    chunk_overlap: int,
) -> list[dict[str, Any]]:
    """Build chunk-level rows for extractable pages plus marker rows for empty/scanned/failed pages."""
    rows: list[dict[str, Any]] = []
    if extraction_result.get("open_status") != "opened":
        return rows

    total_pages = int(extraction_result.get("total_pages") or 0)
    page_statuses: dict[int, str] = classification.get("page_statuses") or {}
    chunks = create_chunks(
        extraction_result,
        chunk_size=chunk_size,
        overlap=chunk_overlap,
        document_id=doc_id,
    )

    pages_with_chunks: set[int] = set()
    for ch in chunks:
        pno = int(ch["page_number"])
        pages_with_chunks.add(pno)
        text = str(ch["text"])
        rows.append(
            {
                "document_id": doc_id,
                "filename": extraction_result["file_name"],
                "relative_path": relative_path,
                "page_number": pno,
                "total_pages": total_pages,
                "chunk_index": int(ch["chunk_index"]),
                "chunk_id": ch["chunk_id"],
                "extraction_status": page_statuses.get(pno, "extracted_ok"),
                "text_length": len(text),
                "word_count": len(text.split()),
                "extracted_text": text,
            }
        )

    # Preserve traceability for empty, scanned, or failed pages without fabricating text
    for page in extraction_result.get("pages") or []:
        pno = int(page["page_number"])
        if pno in pages_with_chunks:
            continue
        status = page_statuses.get(pno, "empty")
        rows.append(
            {
                "document_id": doc_id,
                "filename": extraction_result["file_name"],
                "relative_path": relative_path,
                "page_number": pno,
                "total_pages": total_pages,
                "chunk_index": -1,
                "chunk_id": f"{doc_id}_p{pno}_no_text",
                "extraction_status": status,
                "text_length": 0,
                "word_count": 0,
                "extracted_text": "",
            }
        )

    rows.sort(key=lambda r: (int(r["page_number"]), int(r["chunk_index"]), str(r["chunk_id"])))
    return rows


def _safe_write_csv(
    df: pd.DataFrame,
    columns: list[str],
    target_path: Path,
    archive_existing: bool,
) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_existing and target_path.exists():
        archive_existing_file(target_path)

    out_df = df.reindex(columns=columns) if not df.empty else pd.DataFrame(columns=columns)
    tmp_path = target_path.with_suffix(target_path.suffix + ".tmp")
    out_df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    tmp_path.replace(target_path)


def _build_ingestion_report(
    doc_rows: list[dict[str, Any]],
    content_rows: list[dict[str, Any]],
    scan_errors: list[dict[str, str]],
    elapsed_seconds: float,
    resumed_count: int,
    input_dir: Path,
) -> dict[str, Any]:
    status_counts = Counter(r["processing_status"] for r in doc_rows)
    error_counts = Counter(
        f"{r['processing_status']}: {r['error_message']}"
        for r in doc_rows
        if r.get("error_message")
    )

    ocr_docs = [
        {
            "document_id": r["document_id"],
            "filename": r["filename"],
            "processing_status": r["processing_status"],
            "suspected_scanned_pages": r["suspected_scanned_pages"],
        }
        for r in doc_rows
        if r.get("requires_ocr_review")
    ]

    manual_review_docs = [
        {
            "document_id": r["document_id"],
            "filename": r["filename"],
            "processing_status": r["processing_status"],
            "empty_pages": r["empty_pages"],
            "suspected_scanned_pages": r["suspected_scanned_pages"],
            "low_text_pages": r["low_text_pages"],
            "garbled_pages": r["garbled_pages"],
            "failed_pages": r["failed_pages"],
            "error_message": r["error_message"],
        }
        for r in doc_rows
        if r["processing_status"] not in {"success", "duplicate"}
    ]

    total_pages = sum(int(r.get("total_pages") or 0) for r in doc_rows if r["processing_status"] != "duplicate")
    extracted_pages = sum(
        int(r.get("successfully_extracted_pages") or 0)
        for r in doc_rows
        if r["processing_status"] != "duplicate"
    )
    total_chars = sum(
        int(r.get("total_extracted_characters") or 0)
        for r in doc_rows
        if r["processing_status"] != "duplicate"
    )
    chunk_count = sum(1 for c in content_rows if int(c.get("text_length") or 0) > 0)

    recommendations = [
        "Route documents flagged with `requires_ocr_review=True` through an OCR engine (e.g., Tesseract or PaddleOCR) in a separate OCR stage—PyMuPDF alone cannot extract rasterized page images.",
        "Review `partial_success` PDFs by checking `empty_pages`, `low_text_pages`, and `failed_pages` before downstream indexing.",
        "Monitor `is_large_pdf=True` documents to tune batch memory and timeout budgets when scaling past 100 PDFs.",
    ]
    if status_counts.get("duplicate", 0) > 0:
        recommendations.append(
            "Deduplicate exact SHA-256 duplicates in the source directory or keep canonical pointers to avoid redundant storage."
        )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_directory": str(input_dir),
        "elapsed_seconds": round(elapsed_seconds, 3),
        "resumed_from_checkpoint_count": resumed_count,
        "summary": {
            "total_pdfs_discovered": len(doc_rows),
            "scan_errors_count": len(scan_errors),
            "status_counts": dict(status_counts),
            "successful_pdfs": status_counts.get("success", 0),
            "partial_pdfs": status_counts.get("partial_success", 0),
            "duplicate_pdfs": status_counts.get("duplicate", 0),
            "failed_or_unreadable_pdfs": sum(
                cnt
                for st, cnt in status_counts.items()
                if st not in {"success", "partial_success", "duplicate"}
            ),
            "total_pages_inspected": total_pages,
            "successfully_extracted_pages": extracted_pages,
            "total_extracted_characters": total_chars,
            "total_non_empty_chunks": chunk_count,
            "total_content_rows": len(content_rows),
        },
        "common_errors": dict(error_counts.most_common(20)),
        "scan_errors": scan_errors,
        "documents_requiring_ocr": ocr_docs,
        "documents_requiring_manual_review": manual_review_docs,
        "recommendations": recommendations,
    }


def _format_ingestion_report_text(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "============================================================",
        "LawEaseLM - PDF Ingestion & Extraction Report",
        "============================================================",
        f"Generated At (UTC)       : {report['generated_at_utc']}",
        f"Input Directory          : {report['input_directory']}",
        f"Processing Time          : {report['elapsed_seconds']}s",
        f"Resumed From Checkpoint  : {report['resumed_from_checkpoint_count']} document(s)",
        "",
        "--- 1. Batch Summary ---",
        f"Total PDFs Processed     : {s['total_pdfs_discovered']}",
        f"Successful PDFs          : {s['successful_pdfs']}",
        f"Partially Processed PDFs : {s['partial_pdfs']}",
        f"Duplicate PDFs           : {s['duplicate_pdfs']}",
        f"Failed / OCR-Needed PDFs : {s['failed_or_unreadable_pdfs']}",
        f"Directory Scan Errors    : {s['scan_errors_count']}",
        f"Status Breakdown         : {s['status_counts']}",
        "",
        "--- 2. Extraction Quality ---",
        f"Total Pages Inspected    : {s['total_pages_inspected']}",
        f"Valid Extracted Pages    : {s['successfully_extracted_pages']}",
        f"Total Extracted Chars    : {s['total_extracted_characters']}",
        f"Extracted Text Chunks    : {s['total_non_empty_chunks']}",
        f"Total Content CSV Rows   : {s['total_content_rows']}",
        "",
        "--- 3. Common Errors ---",
    ]
    if report["common_errors"]:
        for err, cnt in report["common_errors"].items():
            lines.append(f"  [{cnt}x] {err}")
    else:
        lines.append("  None observed.")

    lines.append("")
    lines.append("--- 4. Documents Requiring OCR (No OCR Performed) ---")
    if report["documents_requiring_ocr"]:
        for item in report["documents_requiring_ocr"]:
            lines.append(
                f"  {item['filename']} ({item['document_id']}) -> pages={item['suspected_scanned_pages']}"
            )
    else:
        lines.append("  None.")

    lines.append("")
    lines.append("--- 5. Documents / Pages Requiring Manual Review ---")
    if report["documents_requiring_manual_review"]:
        for item in report["documents_requiring_manual_review"]:
            lines.append(
                f"  {item['filename']} ({item['document_id']}) | status={item['processing_status']} | "
                f"empty={item['empty_pages']} | scanned={item['suspected_scanned_pages']} | "
                f"low={item['low_text_pages']} | failed={item['failed_pages']} | err={item['error_message']}"
            )
    else:
        lines.append("  None.")

    lines.append("")
    lines.append("--- 6. Recommendations ---")
    for rec in report["recommendations"]:
        lines.append(f"  - {rec}")

    return "\n".join(lines) + "\n"


def run_pdf_batch_pipeline(
    config: PdfIngestionConfig | None = None,
    limit: int | None = None,
    force_reprocess: bool = False,
    archive_existing: bool | None = None,
    doc_csv_path: Path | None = None,
    content_csv_path: Path | None = None,
    failed_csv_path: Path | None = None,
    report_txt_path: Path | None = None,
    report_json_path: Path | None = None,
    checkpoint_path: Path | None = None,
) -> dict[str, Any]:
    """Execute the fault-tolerant batch PDF ingestion pipeline."""
    ensure_project_directories()
    cfg = config or PdfIngestionConfig()
    do_archive = cfg.archive_existing_outputs if archive_existing is None else archive_existing

    doc_out = Path(doc_csv_path or PDF_DOCUMENT_RESULTS_CSV)
    content_out = Path(content_csv_path or PDF_EXTRACTED_CONTENT_CSV)
    failed_out = Path(failed_csv_path or PDF_FAILED_PARTIAL_CSV)
    txt_out = Path(report_txt_path or PDF_INGESTION_REPORT_TXT)
    json_out = Path(report_json_path or PDF_INGESTION_REPORT_JSON)
    registry = PdfCheckpointRegistry(checkpoint_path or PDF_CHECKPOINT_FILE)

    if force_reprocess:
        logger.info("Force reprocess requested: resetting checkpoint.")
        registry.reset()

    completed_cache = registry.load_completed() if (cfg.resume_from_checkpoint and not force_reprocess) else {}

    t0 = time.perf_counter()
    logger.info("Starting batch PDF ingestion | input_dir=%s | limit=%s", cfg.input_dir, limit)

    discovered, scan_errors = scan_pdfs_detailed(cfg.input_dir)
    if limit is not None and limit > 0:
        discovered = discovered[:limit]

    for err in scan_errors:
        logger.error("[SCAN ERROR] %s: %s (%s)", err["path"], err["error_type"], err["error_message"])

    unique_items, duplicate_items, hash_error_items = index_and_deduplicate_pdfs(discovered)

    print("\n========== INGESTION REPORT ==========")
    print(f"PDFs discovered : {len(discovered)}")
    print(f"Unique PDFs     : {len(unique_items)}")
    print(f"Duplicates      : {len(duplicate_items)}")
    print(f"Hash/IO Errors  : {len(hash_error_items)}")
    print("\n========== EXTRACTION & VALIDATION ==========")

    all_doc_rows: list[dict[str, Any]] = []
    all_content_rows: list[dict[str, Any]] = []
    resumed_count = 0

    # Record hash/access errors without stopping batch
    for err_item in hash_error_items:
        logger.error(
            "[ERROR] File access/hashing failed for %s: %s",
            err_item["filename"],
            err_item["error_message"],
        )
        all_doc_rows.append(
            {
                "document_id": err_item["document_id"],
                "filename": err_item["filename"],
                "relative_path": err_item.get("relative_path", err_item["filename"]),
                "source_path": str(err_item["source_path"]),
                "file_size_bytes": int(err_item.get("size_bytes") or 0),
                "file_hash": "",
                "processing_status": "file_access_error",
                "total_pages": 0,
                "successfully_extracted_pages": 0,
                "failed_pages": "",
                "empty_pages": "",
                "suspected_scanned_pages": "",
                "low_text_pages": "",
                "garbled_pages": "",
                "total_extracted_characters": 0,
                "total_chunks": 0,
                "avg_chars_per_page": 0.0,
                "extraction_method": cfg.extraction_method,
                "is_large_pdf": False,
                "requires_ocr_review": False,
                "processed_at_utc": datetime.now(timezone.utc).isoformat(),
                "error_message": f"{err_item['error_type']}: {err_item['error_message']}",
            }
        )

    # Record exact duplicates cleanly
    for dup in duplicate_items:
        logger.warning(
            "[DUPLICATE] %s matches %s (%s)",
            dup["filename"],
            dup["duplicate_of_document_id"],
            dup["duplicate_of_path"],
        )
        all_doc_rows.append(
            {
                "document_id": dup["document_id"],
                "filename": dup["filename"],
                "relative_path": dup.get("relative_path", dup["filename"]),
                "source_path": str(dup["source_path"]),
                "file_size_bytes": int(dup.get("size_bytes") or 0),
                "file_hash": dup["file_hash"],
                "processing_status": "duplicate",
                "total_pages": 0,
                "successfully_extracted_pages": 0,
                "failed_pages": "",
                "empty_pages": "",
                "suspected_scanned_pages": "",
                "low_text_pages": "",
                "garbled_pages": "",
                "total_extracted_characters": 0,
                "total_chunks": 0,
                "avg_chars_per_page": 0.0,
                "extraction_method": "skipped_duplicate",
                "is_large_pdf": (dup["size_bytes"] / (1024 * 1024)) >= cfg.large_pdf_warning_mb,
                "requires_ocr_review": False,
                "processed_at_utc": datetime.now(timezone.utc).isoformat(),
                "error_message": f"Exact SHA-256 duplicate of {dup['duplicate_of_document_id']} ({dup['duplicate_of_path']})",
            }
        )

    total_unique = len(unique_items)
    for idx, item in enumerate(unique_items, start=1):
        doc_id = item["document_id"]
        pdf_path = item["source_path"]
        rel_path = str(item.get("relative_path") or item["filename"])
        file_hash = item["file_hash"]
        key = checkpoint_key(file_hash, pdf_path)

        if key in completed_cache:
            cached = completed_cache[key]
            doc_summary = cached["document_summary"]
            doc_content = cached.get("content_rows") or []
            all_doc_rows.append(doc_summary)
            all_content_rows.extend(doc_content)
            resumed_count += 1
            logger.info(
                "[%d/%d] Resumed from checkpoint: %s (%s)",
                idx,
                total_unique,
                item["filename"],
                doc_summary["processing_status"],
            )
            continue

        logger.info("[%d/%d] Processing PDF: %s", idx, total_unique, rel_path)
        try:
            extraction = extract_pdf_detailed(
                pdf_path,
                document_id=doc_id,
                file_hash=file_hash,
                large_pdf_warning_mb=cfg.large_pdf_warning_mb,
            )
            if extraction.get("is_large_pdf"):
                logger.warning(
                    "Large PDF detected: %s (%.2f MB)",
                    item["filename"],
                    item["size_bytes"] / (1024 * 1024),
                )

            classification = classify_pdf_extraction(
                extraction,
                min_characters=cfg.min_valid_page_chars,
                max_garbled_ratio=cfg.max_garbled_ratio,
            )
            doc_content = _build_content_rows_for_pdf(
                doc_id,
                rel_path,
                extraction,
                classification,
                chunk_size=cfg.chunk_size,
                chunk_overlap=cfg.chunk_overlap,
            )
            non_empty_chunks = [c for c in doc_content if int(c["text_length"]) > 0]
            total_pages_val = int(classification["total_pages"])
            total_chars_val = int(classification["total_characters"])

            doc_summary = {
                "document_id": doc_id,
                "filename": item["filename"],
                "relative_path": rel_path,
                "source_path": str(pdf_path),
                "file_size_bytes": int(item.get("size_bytes") or 0),
                "file_hash": file_hash,
                "processing_status": classification["processing_status"],
                "total_pages": total_pages_val,
                "successfully_extracted_pages": classification["successfully_extracted_pages"],
                "failed_pages": _format_page_list(classification["failed_pages"]),
                "empty_pages": _format_page_list(classification["empty_pages"]),
                "suspected_scanned_pages": _format_page_list(classification["suspected_scanned_pages"]),
                "low_text_pages": _format_page_list(classification["low_text_pages"]),
                "garbled_pages": _format_page_list(classification["garbled_pages"]),
                "total_extracted_characters": total_chars_val,
                "total_chunks": len(non_empty_chunks),
                "avg_chars_per_page": round(total_chars_val / total_pages_val, 1) if total_pages_val else 0.0,
                "extraction_method": extraction["extraction_method"],
                "is_large_pdf": bool(extraction.get("is_large_pdf")),
                "requires_ocr_review": bool(classification["requires_ocr_review"]),
                "processed_at_utc": datetime.now(timezone.utc).isoformat(),
                "error_message": classification["error_message"],
            }

            registry.record(doc_summary, doc_content)
            all_doc_rows.append(doc_summary)
            all_content_rows.extend(doc_content)

            if total_unique <= 10:
                print(f"\nFile: {rel_path} (ID: {doc_id})")
                print(
                    f"Pages: {doc_summary['successfully_extracted_pages']}/{doc_summary['total_pages']} valid | "
                    f"Chars: {doc_summary['total_extracted_characters']} | Chunks: {len(non_empty_chunks)} | "
                    f"Status: {doc_summary['processing_status'].upper()}"
                )

            if doc_summary["processing_status"] == "success":
                logger.info(
                    "[SUCCESS] %s | pages=%d | chars=%d | chunks=%d",
                    item["filename"],
                    doc_summary["total_pages"],
                    doc_summary["total_extracted_characters"],
                    len(non_empty_chunks),
                )
            else:
                logger.warning(
                    "[%s] %s | valid=%d/%d | error=%s",
                    doc_summary["processing_status"].upper(),
                    item["filename"],
                    doc_summary["successfully_extracted_pages"],
                    doc_summary["total_pages"],
                    doc_summary["error_message"],
                )

        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            logger.error("[ERROR] Unexpected failure on %s: %s", item["filename"], err_msg)
            doc_summary = {
                "document_id": doc_id,
                "filename": item["filename"],
                "relative_path": rel_path,
                "source_path": str(pdf_path),
                "file_size_bytes": int(item.get("size_bytes") or 0),
                "file_hash": file_hash,
                "processing_status": "unexpected_error",
                "total_pages": 0,
                "successfully_extracted_pages": 0,
                "failed_pages": "",
                "empty_pages": "",
                "suspected_scanned_pages": "",
                "low_text_pages": "",
                "garbled_pages": "",
                "total_extracted_characters": 0,
                "total_chunks": 0,
                "avg_chars_per_page": 0.0,
                "extraction_method": cfg.extraction_method,
                "is_large_pdf": False,
                "requires_ocr_review": False,
                "processed_at_utc": datetime.now(timezone.utc).isoformat(),
                "error_message": err_msg,
            }
            registry.record(doc_summary, [])
            all_doc_rows.append(doc_summary)

    elapsed = time.perf_counter() - t0

    doc_df = pd.DataFrame(all_doc_rows)
    if not doc_df.empty:
        doc_df = doc_df.sort_values(["relative_path", "filename"]).reset_index(drop=True)
    content_df = pd.DataFrame(all_content_rows)
    if not content_df.empty:
        content_df = content_df.sort_values(["relative_path", "page_number", "chunk_index"]).reset_index(drop=True)
    failed_partial_df = (
        doc_df[doc_df["processing_status"] != "success"].copy()
        if not doc_df.empty
        else pd.DataFrame(columns=DOC_RESULT_COLUMNS)
    )

    _safe_write_csv(doc_df, DOC_RESULT_COLUMNS, doc_out, archive_existing=do_archive)
    _safe_write_csv(content_df, CONTENT_COLUMNS, content_out, archive_existing=do_archive)
    _safe_write_csv(failed_partial_df, DOC_RESULT_COLUMNS, failed_out, archive_existing=do_archive)

    report = _build_ingestion_report(
        all_doc_rows,
        all_content_rows,
        scan_errors,
        elapsed_seconds=elapsed,
        resumed_count=resumed_count,
        input_dir=cfg.input_dir,
    )
    report_txt = _format_ingestion_report_text(report)
    atomic_write_text(txt_out, report_txt, encoding="utf-8", archive_existing=do_archive)
    atomic_write_text(
        json_out,
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
        archive_existing=do_archive,
    )

    total_chunks = report["summary"]["total_non_empty_chunks"]
    print("\n========== CHUNKING SUMMARY ==========")
    print(f"Total chunks generated : {total_chunks}")
    print(f"Document Results CSV   : {doc_out}")
    print(f"Extracted Content CSV  : {content_out}")
    print(f"Failed/Partial CSV     : {failed_out}")
    print(f"Report (TXT / JSON)    : {txt_out} | {json_out}")
    logger.info(
        "[SUCCESS] Batch complete in %.2fs | docs=%d | chunks=%d",
        elapsed,
        len(all_doc_rows),
        total_chunks,
    )
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="LawEaseLM Batch PDF Ingestion Pipeline")
    parser.add_argument("--input-dir", type=Path, default=None, help="Directory containing PDFs")
    parser.add_argument("--limit", type=int, default=None, help="Process only first N discovered PDFs")
    parser.add_argument("--force", action="store_true", help="Ignore checkpoint and reprocess all PDFs")
    parser.add_argument("--no-archive", action="store_true", help="Do not archive previous CSV/report outputs")
    args = parser.parse_args(argv)

    cfg = PdfIngestionConfig(input_dir=args.input_dir) if args.input_dir else PdfIngestionConfig()
    run_pdf_batch_pipeline(
        config=cfg,
        limit=args.limit,
        force_reprocess=args.force,
        archive_existing=not args.no_archive,
    )


if __name__ == "__main__":
    main()

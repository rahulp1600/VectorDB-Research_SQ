"""Page-level and document-level PDF extraction validation & scanned-PDF classification."""

from __future__ import annotations

from typing import Any


def validate_extraction(extraction_result: dict[str, Any], min_characters: int = 50) -> dict[str, Any]:
    """Validate extracted PDF text page by page.

    Preserves the original function signature and return dictionary keys.
    Low-text and empty pages are flagged for review without claiming OCR.
    """
    pages = extraction_result["pages"]

    empty_pages: list[int] = []
    low_text_pages: list[int] = []
    valid_pages: list[int] = []

    for page in pages:
        page_number = page["page_number"]
        text = page.get("text") or ""
        character_count = len(text.strip())

        if character_count == 0:
            empty_pages.append(page_number)
        elif character_count < min_characters:
            low_text_pages.append(page_number)
        else:
            valid_pages.append(page_number)

    return {
        "file_name": extraction_result["file_name"],
        "total_pages": len(pages),
        "valid_pages": len(valid_pages),
        "empty_pages": empty_pages,
        "low_text_pages": low_text_pages,
        "needs_review": bool(empty_pages or low_text_pages),
        "total_characters": sum(len(page.get("text") or "") for page in pages),
    }


def classify_pdf_extraction(
    extraction_result: dict[str, Any],
    min_characters: int = 50,
    max_garbled_ratio: float = 0.05,
) -> dict[str, Any]:
    """Classify every page and summarize document-level status without discarding valid pages."""
    open_status = extraction_result.get("open_status", "opened")
    if open_status != "opened":
        return {
            "document_id": extraction_result.get("document_id", ""),
            "file_name": extraction_result["file_name"],
            "processing_status": open_status,
            "total_pages": 0,
            "successfully_extracted_pages": 0,
            "failed_pages": [],
            "empty_pages": [],
            "low_text_pages": [],
            "suspected_scanned_pages": [],
            "garbled_pages": [],
            "total_characters": 0,
            "requires_ocr_review": False,
            "needs_review": True,
            "page_statuses": {},
            "error_message": extraction_result.get("error_message", ""),
        }

    pages = extraction_result.get("pages") or []
    valid_pages: list[int] = []
    failed_pages: list[int] = []
    empty_pages: list[int] = []
    low_text_pages: list[int] = []
    suspected_scanned_pages: list[int] = []
    garbled_pages: list[int] = []
    page_statuses: dict[int, str] = {}
    page_errors: list[str] = []

    for page in pages:
        pno = int(page["page_number"])
        text = str(page.get("text") or "")
        stripped_len = len(text.strip())
        image_count = int(page.get("image_count") or 0)
        repl_count = int(page.get("replacement_char_count") or text.count("\ufffd"))
        page_err = str(page.get("page_error") or "").strip()

        if page_err:
            failed_pages.append(pno)
            page_statuses[pno] = "page_error"
            page_errors.append(f"p{pno}: {page_err}")
        elif stripped_len == 0 and image_count > 0:
            suspected_scanned_pages.append(pno)
            page_statuses[pno] = "suspected_scanned"
        elif stripped_len == 0:
            empty_pages.append(pno)
            page_statuses[pno] = "empty"
        elif stripped_len < min_characters and image_count > 0:
            suspected_scanned_pages.append(pno)
            page_statuses[pno] = "suspected_scanned"
        elif stripped_len < min_characters:
            low_text_pages.append(pno)
            page_statuses[pno] = "low_text"
        elif repl_count > 0 and (repl_count / max(1, stripped_len)) > max_garbled_ratio:
            garbled_pages.append(pno)
            page_statuses[pno] = "garbled_encoding"
        else:
            valid_pages.append(pno)
            page_statuses[pno] = "extracted_ok"

    total_pages = len(pages)
    total_chars = sum(len(str(p.get("text") or "")) for p in pages)
    has_issues = bool(
        failed_pages or empty_pages or low_text_pages or suspected_scanned_pages or garbled_pages
    )

    if total_pages == 0:
        doc_status = "empty_pdf"
    elif not valid_pages and suspected_scanned_pages:
        doc_status = "suspected_scanned_ocr_needed"
    elif not valid_pages and failed_pages and len(failed_pages) == total_pages:
        doc_status = "failed"
    elif not valid_pages:
        doc_status = "empty_extraction"
    elif has_issues:
        doc_status = "partial_success"
    else:
        doc_status = "success"

    summary_error = "; ".join(page_errors[:5])
    if len(page_errors) > 5:
        summary_error += f" (+{len(page_errors) - 5} more page errors)"

    return {
        "document_id": extraction_result.get("document_id", ""),
        "file_name": extraction_result["file_name"],
        "processing_status": doc_status,
        "total_pages": total_pages,
        "successfully_extracted_pages": len(valid_pages),
        "failed_pages": failed_pages,
        "empty_pages": empty_pages,
        "low_text_pages": low_text_pages,
        "suspected_scanned_pages": suspected_scanned_pages,
        "garbled_pages": garbled_pages,
        "total_characters": total_chars,
        "requires_ocr_review": bool(suspected_scanned_pages),
        "needs_review": has_issues or doc_status != "success",
        "page_statuses": page_statuses,
        "error_message": summary_error,
    }

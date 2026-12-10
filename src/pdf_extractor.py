"""Page-by-page PyMuPDF text extraction with per-page error isolation and scanned-PDF cues."""

from __future__ import annotations

import gc
import re
from pathlib import Path
from typing import Any

import pymupdf

TRAILING_SPACE_RE = re.compile(r"[ \t]+\n")
MULTI_SPACE_RE = re.compile(r"[ \t\u00a0]+")
EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")


def _normalize_block_text(raw: str) -> str:
    """Normalize horizontal spacing and excessive blank lines while preserving paragraphs."""
    lines = [MULTI_SPACE_RE.sub(" ", line).strip() for line in raw.replace("\r\n", "\n").split("\n")]
    joined = "\n".join(lines)
    return EXCESS_NEWLINES_RE.sub("\n\n", joined).strip()


def _extract_page_text_blocks(page: pymupdf.Page) -> str:
    """Extract text preserving reading order and paragraph boundaries via PyMuPDF blocks."""
    raw_blocks = page.get_text("blocks")
    # Block tuple: (x0, y0, x1, y1, text, block_no, block_type); block_type == 0 is text
    text_blocks = [
        (round(float(b[1]), 1), round(float(b[0]), 1), str(b[4]))
        for b in raw_blocks
        if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()
    ]
    if not text_blocks:
        return _normalize_block_text(page.get_text("text"))

    cleaned_blocks = [
        _normalize_block_text(blk_text)
        for _, _, blk_text in text_blocks
        if blk_text.strip()
    ]
    return EXCESS_NEWLINES_RE.sub("\n\n", "\n\n".join(b for b in cleaned_blocks if b)).strip()


def extract_pdf(pdf_path: str | Path) -> dict[str, Any]:
    """Extract text from every page of a PDF using PyMuPDF.

    Preserves original function signature and return shape while using block-aware
    paragraph extraction. Raises RuntimeError on fatal open failure.
    """
    path = Path(pdf_path)
    result = extract_pdf_detailed(path)

    if result["open_status"] != "opened":
        raise RuntimeError(f"Failed to extract {path.name}: {result['error_message']}")

    return {
        "file_name": result["file_name"],
        "total_pages": result["total_pages"],
        "pages": [
            {"page_number": p["page_number"], "text": p["text"]}
            for p in result["pages"]
        ],
    }


def extract_pdf_detailed(
    pdf_path: str | Path,
    document_id: str = "",
    file_hash: str = "",
    large_pdf_warning_mb: float = 50.0,
) -> dict[str, Any]:
    """Extract PDF page by page with full diagnostics and per-page error isolation.

    Never fabricates missing text and never claims OCR support.
    """
    path = Path(pdf_path)
    size_bytes = 0

    try:
        if not path.exists():
            raise FileNotFoundError(f"PDF file not found: {path}")
        size_bytes = int(path.stat().st_size)
    except OSError as exc:
        return {
            "document_id": document_id,
            "file_name": path.name,
            "source_path": str(path),
            "file_hash": file_hash,
            "size_bytes": size_bytes,
            "is_large_pdf": False,
            "extraction_method": "pymupdf_blocks",
            "open_status": "file_access_error",
            "is_encrypted": False,
            "total_pages": 0,
            "pages": [],
            "error_message": f"{type(exc).__name__}: {exc}",
        }

    size_mb = size_bytes / (1024 * 1024)
    is_large = size_mb >= large_pdf_warning_mb

    if size_bytes == 0:
        return {
            "document_id": document_id,
            "file_name": path.name,
            "source_path": str(path),
            "file_hash": file_hash,
            "size_bytes": 0,
            "is_large_pdf": False,
            "extraction_method": "pymupdf_blocks",
            "open_status": "corrupted_pdf",
            "is_encrypted": False,
            "total_pages": 0,
            "pages": [],
            "error_message": "Empty 0-byte PDF file.",
        }

    extracted_pages: list[dict[str, Any]] = []

    try:
        with pymupdf.open(path) as document:
            if document.is_encrypted and document.needs_pass:
                return {
                    "document_id": document_id,
                    "file_name": path.name,
                    "source_path": str(path),
                    "file_hash": file_hash,
                    "size_bytes": size_bytes,
                    "is_large_pdf": is_large,
                    "extraction_method": "pymupdf_blocks",
                    "open_status": "password_protected",
                    "is_encrypted": True,
                    "total_pages": 0,
                    "pages": [],
                    "error_message": "PDF is password-protected / encrypted and cannot be read without credentials.",
                }

            total_pages = len(document)
            if total_pages == 0:
                return {
                    "document_id": document_id,
                    "file_name": path.name,
                    "source_path": str(path),
                    "file_hash": file_hash,
                    "size_bytes": size_bytes,
                    "is_large_pdf": is_large,
                    "extraction_method": "pymupdf_blocks",
                    "open_status": "empty_pdf",
                    "is_encrypted": bool(document.is_encrypted),
                    "total_pages": 0,
                    "pages": [],
                    "error_message": "PDF contains 0 pages.",
                }

            for page_number in range(1, total_pages + 1):
                try:
                    page = document.load_page(page_number - 1)
                    text = _extract_page_text_blocks(page)
                    try:
                        image_count = len(page.get_images(full=False))
                    except Exception:
                        image_count = 0

                    replacement_chars = text.count("\ufffd")
                    extracted_pages.append(
                        {
                            "page_number": page_number,
                            "text": text,
                            "char_count": len(text.strip()),
                            "image_count": image_count,
                            "replacement_char_count": replacement_chars,
                            "page_error": "",
                        }
                    )
                except Exception as page_exc:
                    extracted_pages.append(
                        {
                            "page_number": page_number,
                            "text": "",
                            "char_count": 0,
                            "image_count": 0,
                            "replacement_char_count": 0,
                            "page_error": f"{type(page_exc).__name__}: {page_exc}",
                        }
                    )

            if is_large:
                gc.collect()

            return {
                "document_id": document_id,
                "file_name": path.name,
                "source_path": str(path),
                "file_hash": file_hash,
                "size_bytes": size_bytes,
                "is_large_pdf": is_large,
                "extraction_method": "pymupdf_blocks",
                "open_status": "opened",
                "is_encrypted": bool(document.is_encrypted),
                "total_pages": total_pages,
                "pages": extracted_pages,
                "error_message": "",
            }

    except Exception as exc:
        return {
            "document_id": document_id,
            "file_name": path.name,
            "source_path": str(path),
            "file_hash": file_hash,
            "size_bytes": size_bytes,
            "is_large_pdf": is_large,
            "extraction_method": "pymupdf_blocks",
            "open_status": "corrupted_pdf",
            "is_encrypted": False,
            "total_pages": 0,
            "pages": [],
            "error_message": f"{type(exc).__name__}: {exc}",
        }

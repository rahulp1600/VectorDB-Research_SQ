"""SHA-256 hashing, deterministic document IDs, and fault-tolerant PDF deduplication."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any


def calculate_file_hash(file_path: str | Path) -> str:
    """Calculate SHA-256 hash without loading the entire PDF into memory."""
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(block)

    return sha256.hexdigest()


def make_deterministic_document_id(file_path: Path, file_hash: str) -> str:
    """Build a deterministic, collision-resistant document ID from filename stem and SHA-256."""
    stem_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", file_path.stem).strip("_")[:48] or "pdf"
    return f"{stem_slug}_{file_hash[:12]}"


def find_duplicates(pdf_files: list[Path]) -> tuple[list[Path], list[Path]]:
    """Group PDF files by their SHA-256 hash.

    Preserves the original signature and return value ``(unique_files, duplicates)``
    while skipping unreadable files instead of crashing if an I/O error occurs.
    """
    unique_items, duplicate_items, _ = index_and_deduplicate_pdfs(pdf_files)
    return (
        [item["source_path"] for item in unique_items],
        [item["source_path"] for item in duplicate_items],
    )


def index_and_deduplicate_pdfs(
    pdf_entries: list[Path] | list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Hash PDFs safely, assign deterministic document IDs, and track duplicates & access errors.

    Returns ``(unique_items, duplicate_items, hash_error_items)``.
    """
    hash_groups: dict[str, dict[str, Any]] = {}
    unique_items: list[dict[str, Any]] = []
    duplicate_items: list[dict[str, Any]] = []
    hash_error_items: list[dict[str, Any]] = []

    for entry in pdf_entries:
        if isinstance(entry, dict):
            pdf_path = Path(entry["source_path"])
            size_bytes = entry.get("size_bytes")
            relative_path = str(entry.get("relative_path") or pdf_path.name)
        else:
            pdf_path = Path(entry)
            size_bytes = None
            relative_path = pdf_path.name

        try:
            if not pdf_path.exists():
                raise FileNotFoundError(f"File missing before hashing: {pdf_path}")
            if size_bytes is None:
                size_bytes = int(pdf_path.stat().st_size)
            file_hash = calculate_file_hash(pdf_path)
            doc_id = make_deterministic_document_id(pdf_path, file_hash)
        except Exception as exc:
            err_id = "err_" + hashlib.sha256(str(pdf_path).encode("utf-8")).hexdigest()[:12]
            hash_error_items.append(
                {
                    "document_id": err_id,
                    "filename": pdf_path.name,
                    "relative_path": relative_path,
                    "source_path": pdf_path,
                    "size_bytes": size_bytes or 0,
                    "file_hash": "",
                    "is_duplicate": False,
                    "duplicate_of_document_id": "",
                    "duplicate_of_path": "",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                }
            )
            continue

        record = {
            "document_id": doc_id,
            "filename": pdf_path.name,
            "relative_path": relative_path,
            "source_path": pdf_path,
            "size_bytes": int(size_bytes),
            "file_hash": file_hash,
        }

        if file_hash not in hash_groups:
            record["is_duplicate"] = False
            record["duplicate_of_document_id"] = ""
            record["duplicate_of_path"] = ""
            hash_groups[file_hash] = record
            unique_items.append(record)
        else:
            primary = hash_groups[file_hash]
            record["is_duplicate"] = True
            record["duplicate_of_document_id"] = primary["document_id"]
            record["duplicate_of_path"] = str(primary["source_path"])
            duplicate_items.append(record)

    return unique_items, duplicate_items, hash_error_items

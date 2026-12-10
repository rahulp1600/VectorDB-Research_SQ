"""Page-wise overlapping text chunker for extracted legal PDFs."""

from __future__ import annotations


def create_chunks(extraction_result, chunk_size=1000, overlap=150, document_id=None):
    """
    Split extracted PDF text into overlapping chunks.
    Preserve source filename, deterministic document_id, and page references.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")

    chunks = []
    chunk_index = 0
    doc_prefix = document_id or extraction_result.get("document_id") or extraction_result["file_name"]

    for page in extraction_result["pages"]:
        text = page.get("text") or ""

        if not text.strip():
            continue

        start = 0

        while start < len(text):
            end = min(start + chunk_size, len(text))

            chunk_text = text[start:end].strip()

            if chunk_text:
                chunks.append({
                    "chunk_id": (
                        f"{doc_prefix}_p{page['page_number']}_{chunk_index}"
                        if (document_id or extraction_result.get("document_id"))
                        else f"{extraction_result['file_name']}_{chunk_index}"
                    ),
                    "document_id": doc_prefix,
                    "document_name": extraction_result["file_name"],
                    "page_number": page["page_number"],
                    "chunk_index": chunk_index,
                    "text": chunk_text,
                })

                chunk_index += 1

            if end == len(text):
                break

            start = end - overlap

    return chunks

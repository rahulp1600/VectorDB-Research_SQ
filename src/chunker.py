
def create_chunks(extraction_result, chunk_size=1000, overlap=150):
    """
    Split extracted PDF text into overlapping chunks.
    Preserve source filename and page references.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")

    chunks = []
    chunk_index = 0

    for page in extraction_result["pages"]:
        text = page["text"]

        if not text.strip():
            continue

        start = 0

        while start < len(text):
            end = min(start + chunk_size, len(text))

            chunk_text = text[start:end].strip()

            if chunk_text:
                chunks.append({
                    "chunk_id": f"{extraction_result['file_name']}_{chunk_index}",
                    "document_name": extraction_result["file_name"],
                    "page_number": page["page_number"],
                    "chunk_index": chunk_index,
                    "text": chunk_text
                })

                chunk_index += 1

            if end == len(text):
                break

            start = end - overlap

    return chunks


def validate_extraction(extraction_result, min_characters=50):
    """
    Validate extracted PDF text page by page.

    Checks:
    1. Empty pages
    2. Pages with very little extracted text
    3. Total extraction statistics

    Low-text pages are flagged for review, not automatically
    classified as scanned pages.
    """

    pages = extraction_result["pages"]

    empty_pages = []
    low_text_pages = []
    valid_pages = []

    for page in pages:
        page_number = page["page_number"]
        text = page["text"]

        character_count = len(text.strip())

        if character_count == 0:
            empty_pages.append(page_number)

        elif character_count < min_characters:
            low_text_pages.append(page_number)

        else:
            valid_pages.append(page_number)

    total_pages = len(pages)

    return {
        "file_name": extraction_result["file_name"],
        "total_pages": total_pages,
        "valid_pages": len(valid_pages),
        "empty_pages": empty_pages,
        "low_text_pages": low_text_pages,
        "needs_review": bool(empty_pages or low_text_pages),
        "total_characters": sum(
            len(page["text"]) for page in pages
        )
    }

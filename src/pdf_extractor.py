
import pymupdf


def extract_pdf(pdf_path):
    """
    Extract text from every page of a PDF using PyMuPDF.

    Preserves page numbers for source traceability.
    Returns document information and page-level extracted text.
    """

    extracted_pages = []

    try:
        with pymupdf.open(pdf_path) as document:

            total_pages = len(document)

            for page_number, page in enumerate(document, start=1):

                # Extract text while attempting to preserve reading order
                text = page.get_text("text", sort=True)

                extracted_pages.append({
                    "page_number": page_number,
                    "text": text.strip()
                })

        return {
            "file_name": pdf_path.name,
            "total_pages": total_pages,
            "pages": extracted_pages
        }

    except Exception as error:
        raise RuntimeError(
            f"Failed to extract {pdf_path.name}: {error}"
        ) from error

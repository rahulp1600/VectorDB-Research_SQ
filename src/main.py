
from pathlib import Path

from src.scanner import scan_pdfs
from src.deduplication import find_duplicates
from src.pdf_extractor import extract_pdf
from src.validator import validate_extraction
from src.chunker import create_chunks


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS_FOLDER = PROJECT_ROOT / "documents"


def main():

    # Stage 1: Discover PDFs
    pdf_files = scan_pdfs(DOCUMENTS_FOLDER)

    # Stage 2: Detect exact duplicates
    unique_files, duplicates = find_duplicates(pdf_files)

    print("\n========== INGESTION REPORT ==========")
    print(f"PDFs discovered : {len(pdf_files)}")
    print(f"Unique PDFs     : {len(unique_files)}")
    print(f"Duplicates      : {len(duplicates)}")

    # Stage 3: Extract, validate and chunk
    print("\n========== EXTRACTION & VALIDATION ==========")

    total_chunks = 0

    for pdf in unique_files:

        try:
            # Extract PDF text
            result = extract_pdf(pdf)

            # Validate extracted content
            validation = validate_extraction(result)

            print(f"\nFile: {validation['file_name']}")
            print(f"Total pages: {validation['total_pages']}")
            print(f"Valid pages: {validation['valid_pages']}")
            print(f"Empty pages: {validation['empty_pages']}")
            print(f"Low-text pages: {validation['low_text_pages']}")
            print(f"Total characters: {validation['total_characters']}")

            if validation["needs_review"]:
                print("Status: NEEDS REVIEW")
                print("Chunking skipped due to extraction issues.")
                continue

            print("Status: PASSED")

            # Generate text chunks
            chunks = create_chunks(result)
            total_chunks += len(chunks)

            print(f"Generated chunks: {len(chunks)}")

            # Display first chunk preview
            if chunks:
                first_chunk = chunks[0]

                print("\nFirst chunk preview:")
                print(f"Chunk ID: {first_chunk['chunk_id']}")
                print(f"Page number: {first_chunk['page_number']}")
                print(f"Text: {first_chunk['text'][:300]}...")

        except Exception as error:
            print(f"\nFAILED: {pdf.name}")
            print(f"Reason: {error}")

    print("\n========== CHUNKING SUMMARY ==========")
    print(f"Total chunks generated: {total_chunks}")


if __name__ == "__main__":
    main()

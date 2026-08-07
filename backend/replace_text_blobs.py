import argparse
import time
from pathlib import Path

from services import BlobService, PDFProcessor, PDFProcessor_IMPORT_ERROR
from config import config


def _retry(fn, *, retries: int = 3, base_sleep: float = 2.0):
    last_exc = None
    for i in range(retries):
        try:
            return fn()
        except KeyboardInterrupt:
            raise
        except Exception as e:
            last_exc = e
            sleep_s = base_sleep * (2**i)
            print(f"    retry {i+1}/{retries} after error: {type(e).__name__}: {e} (sleep {sleep_s}s)")
            time.sleep(sleep_s)
    raise last_exc


def _iter_pdf_paths(pdf_folder: Path):
    for p in sorted([p for p in pdf_folder.rglob("*.pdf") if p.is_file()]):
        yield p


def _iter_units_for_pdf(pdf_processor: PDFProcessor, pdf_path: str):
    """Yield units: dict(title,page_start,page_end). Uses bookmarks if present, else page-wise."""
    bookmarks = pdf_processor.get_bookmarks(pdf_path)
    if bookmarks:
        for b in bookmarks:
            yield {
                "title": b["title"],
                "page_start": int(b["page_start"]),
                "page_end": int(b["page_end"]),
            }
        return

    page_count = pdf_processor.get_page_count(pdf_path)
    for page in range(1, page_count + 1):
        yield {
            "title": f"page_{page:04d}",
            "page_start": page,
            "page_end": page,
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Re-extract text (pymupdf4llm preferred) and replace text.txt blobs only. No embeddings / no Azure AI Search."
    )
    parser.add_argument("--pdf-input-folder", default=config.PDF_INPUT_FOLDER)
    parser.add_argument("--doc", dest="document_name", default="", help="Only process a specific PDF stem")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of units(bookmarks/pages) processed")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--skip-if-exists", action="store_true", help="Do not overwrite if text.txt already exists")
    args = parser.parse_args()

    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")

    pdf_folder = Path(args.pdf_input_folder)
    if not pdf_folder.exists():
        raise RuntimeError(f"PDF folder not found: {pdf_folder}")

    blob = BlobService()
    pdfp = PDFProcessor()

    processed_units = 0
    uploaded_txt = 0
    skipped_exists = 0
    errors = 0

    for pdf_path in _iter_pdf_paths(pdf_folder):
        document_name = pdf_path.stem
        if args.document_name and document_name != args.document_name:
            continue

        print(f"\n[PDF] {pdf_path}")

        for unit in _iter_units_for_pdf(pdfp, str(pdf_path)):
            if args.limit and processed_units >= int(args.limit):
                break

            title = unit["title"]
            page_start = int(unit["page_start"])
            page_end = int(unit["page_end"])

            text_blob_path = blob.get_text_blob_path(document_name, title)

            if args.skip_if_exists and blob.blob_exists(text_blob_path):
                skipped_exists += 1
                processed_units += 1
                continue

            print(f"  [TEXT] {title} pages={page_start}-{page_end} -> {text_blob_path}")

            if args.dry_run:
                processed_units += 1
                continue

            try:
                text_content = pdfp.extract_text_from_pages(str(pdf_path), page_start, page_end)
                _retry(
                    lambda: blob.upload_text(text_content or "", document_name, title),
                    retries=int(args.retries),
                )
                uploaded_txt += 1
            except Exception as e:
                errors += 1
                print(f"    error: {type(e).__name__}: {e}")

            processed_units += 1

        if args.limit and processed_units >= int(args.limit):
            break

    print("\n=== Summary ===")
    print(f"processed_units={processed_units}")
    print(f"uploaded_text={uploaded_txt}")
    print(f"skipped_exists={skipped_exists}")
    print(f"errors={errors}")


if __name__ == "__main__":
    main()

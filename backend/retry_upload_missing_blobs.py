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


def _get_units_for_pdf(pdf_processor: PDFProcessor, pdf_path: str):
    """Return iterable of units: dict(title,page_start,page_end)."""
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
    parser = argparse.ArgumentParser(description="Retry upload missing blobs (pdf/image/text) without embeddings/search")
    parser.add_argument("--pdf-input-folder", default=config.PDF_INPUT_FOLDER)
    parser.add_argument("--doc", dest="document_name", default="", help="Only process a specific PDF stem")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of units(bookmarks/pages) processed")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="Re-upload even if blob exists")
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()

    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")

    pdf_folder = Path(args.pdf_input_folder)
    if not pdf_folder.exists():
        raise RuntimeError(f"PDF folder not found: {pdf_folder}")

    blob = BlobService()
    pdfp = PDFProcessor()

    processed_units = 0
    missing_units = 0
    uploaded_pdf = 0
    uploaded_img = 0
    uploaded_txt = 0

    for pdf_path in _iter_pdf_paths(pdf_folder):
        document_name = pdf_path.stem
        if args.document_name and document_name != args.document_name:
            continue

        print(f"\n[PDF] {pdf_path}")

        for unit in _get_units_for_pdf(pdfp, str(pdf_path)):
            if args.limit and processed_units >= int(args.limit):
                break

            title = unit["title"]
            page_start = int(unit["page_start"])
            page_end = int(unit["page_end"])

            expected_pdf = blob.get_pdf_blob_path(document_name, title)
            expected_img = blob.get_image_blob_path(document_name, title)
            expected_txt = blob.get_text_blob_path(document_name, title)

            exists_pdf = (not args.force) and blob.blob_exists(expected_pdf)
            exists_img = (not args.force) and blob.blob_exists(expected_img)
            exists_txt = (not args.force) and blob.blob_exists(expected_txt)

            need_pdf = args.force or (not exists_pdf)
            need_img = args.force or (not exists_img)
            need_txt = args.force or (not exists_txt)

            if not (need_pdf or need_img or need_txt):
                processed_units += 1
                continue

            missing_units += 1
            print(
                f"  [UNIT] {title} pages={page_start}-{page_end} "
                f"need_pdf={need_pdf} need_img={need_img} need_txt={need_txt}"
            )

            if args.dry_run:
                processed_units += 1
                continue

            try:
                if need_pdf:
                    pdf_bytes = pdfp.extract_bookmark_pdf(str(pdf_path), page_start, page_end)
                    _retry(lambda: blob.upload_pdf(pdf_bytes, document_name, title), retries=int(args.retries))
                    uploaded_pdf += 1
                    print(f"    uploaded pdf -> {expected_pdf}")

                if need_img:
                    image_bytes = pdfp.pages_to_single_image(str(pdf_path), page_start, page_end)
                    _retry(lambda: blob.upload_image(image_bytes, document_name, title), retries=int(args.retries))
                    uploaded_img += 1
                    print(f"    uploaded image -> {expected_img}")

                if need_txt:
                    text_content = pdfp.extract_text_from_pages(str(pdf_path), page_start, page_end)
                    _retry(lambda: blob.upload_text(text_content or "", document_name, title), retries=int(args.retries))
                    uploaded_txt += 1
                    print(f"    uploaded text -> {expected_txt}")

            except Exception as e:
                print(f"    error: {type(e).__name__}: {e}")

            processed_units += 1

        if args.limit and processed_units >= int(args.limit):
            break

    print("\n=== Summary ===")
    print(f"processed_units={processed_units}")
    print(f"missing_units={missing_units}")
    print(f"uploaded_pdf={uploaded_pdf}")
    print(f"uploaded_image={uploaded_img}")
    print(f"uploaded_text={uploaded_txt}")


if __name__ == "__main__":
    main()

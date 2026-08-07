import argparse
from pathlib import Path

from services import BlobService, EmbeddingService, SearchService, PDFProcessor, PDFProcessor_IMPORT_ERROR
from data_processor import process_single_pdf
from config import config


def _delete_search_docs_for_servicetools(search: SearchService, document_name: str, dry_run: bool) -> int:
    dn = (document_name or "").replace("'", "''")
    filter_expr = f"document_category eq 'servicetools' and document_name eq '{dn}'"

    results = search.search_client.search(
        search_text="*",
        filter=filter_expr,
        select=["id"],
    )

    ids = [{"id": str(r["id"])} for r in results if r.get("id")]
    if not ids:
        return 0

    if dry_run:
        return len(ids)

    # delete in chunks
    batch_size = 500
    deleted = 0
    for i in range(0, len(ids), batch_size):
        chunk = ids[i : i + batch_size]
        search.search_client.delete_documents(documents=chunk)
        deleted += len(chunk)
    return deleted


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reprocess only servicetools PDFs which have NO bookmarks. Text extraction uses pymupdf4llm (preferred in PDFProcessor)."
    )
    parser.add_argument("--pdf-input-folder", default=config.PDF_INPUT_FOLDER)
    parser.add_argument(
        "--servicetools-subfolder",
        default="servicetools",
        help="Subfolder under pdf-input-folder that corresponds to document_category='servicetools'",
    )
    parser.add_argument("--doc", default="", help="Only process a specific PDF stem")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force-text-overwrite",
        action="store_true",
        default=True,
        help="Overwrite text.txt even if it already exists (default: on)",
    )
    args = parser.parse_args()

    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")

    pdf_root = Path(args.pdf_input_folder)
    st_folder = pdf_root / args.servicetools_subfolder
    if not st_folder.exists():
        raise RuntimeError(f"servicetools folder not found: {st_folder}")

    pdf_paths = sorted([p for p in st_folder.rglob("*.pdf") if p.is_file()])
    if args.doc:
        pdf_paths = [p for p in pdf_paths if p.stem == args.doc]

    if not pdf_paths:
        print("No target PDFs found.")
        return

    blob = BlobService()
    embed = EmbeddingService()
    search = SearchService()
    pdfp = PDFProcessor()

    processed = 0
    skipped_has_bookmarks = 0
    deleted_search_docs = 0

    for p in pdf_paths:
        if args.limit and processed >= int(args.limit):
            break

        bookmarks = pdfp.get_bookmarks(str(p))
        if bookmarks:
            skipped_has_bookmarks += 1
            continue

        document_name = p.stem
        print(f"\n[Target] {p} (no bookmarks)")

        to_delete = _delete_search_docs_for_servicetools(search, document_name, dry_run=bool(args.dry_run))
        deleted_search_docs += to_delete
        print(f"  delete_search_docs(servicetools): {to_delete} (dry_run={bool(args.dry_run)})")

        if args.dry_run:
            processed += 1
            continue

        # Re-run normal pipeline, but only force text overwrite.
        # PDF/image blobs will be skipped if already present.
        process_single_pdf(
            str(p),
            blob,
            embed,
            search,
            pdfp,
            document_category="servicetools",
            force_text_overwrite=bool(args.force_text_overwrite),
        )

        processed += 1

    print("\n=== Summary ===")
    print(f"targets_processed={processed}")
    print(f"skipped_has_bookmarks={skipped_has_bookmarks}")
    print(f"deleted_search_docs={deleted_search_docs}")


if __name__ == "__main__":
    main()

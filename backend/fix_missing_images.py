import argparse
from pathlib import Path

from services.blob_service import BlobService
from services.pdf_processor import PDFProcessor
from services.search_service import SearchService


def _iter_all_docs(search: SearchService, batch_size: int = 200):
    results = search.search_client.search(
        search_text="*",
        select=["id", "document_name", "bookmark_title", "pdf_blob_path", "image_blob_path"],
    )

    for page in results.by_page():
        docs = list(page)
        for d in docs:
            yield dict(d)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--doc", dest="document_name", default="")
    parser.add_argument("--bookmark", dest="bookmark_title", default="")
    parser.add_argument("--bookmark-contains", dest="bookmark_contains", default="")
    parser.add_argument("--id", dest="doc_id", default="")
    parser.add_argument("--only-missing-field", action="store_true")
    args = parser.parse_args()

    blob = BlobService()
    search = SearchService()
    pdfp = PDFProcessor()

    processed = 0
    missing = 0
    updated = 0

    for d in _iter_all_docs(search):
        if args.limit and processed >= args.limit:
            break

        doc_name = (d.get("document_name") or "").strip()
        bm_title = (d.get("bookmark_title") or "").strip()
        doc_id = (d.get("id") or "").strip()
        pdf_blob_path = (d.get("pdf_blob_path") or "").strip()
        image_blob_path = (d.get("image_blob_path") or "").strip()

        if not doc_id or not doc_name or not bm_title:
            continue

        if args.document_name and doc_name != args.document_name:
            continue

        if args.doc_id and doc_id != args.doc_id:
            continue

        if args.bookmark_title and bm_title != args.bookmark_title:
            continue

        if args.bookmark_contains and (args.bookmark_contains.lower() not in bm_title.lower()):
            continue

        expected_image_path = blob.get_image_blob_path(doc_name, bm_title)
        existing_path = image_blob_path or expected_image_path

        if args.only_missing_field and image_blob_path:
            processed += 1
            continue

        exists = False
        if existing_path:
            exists = blob.blob_exists(existing_path)

        if (not args.force) and exists:
            processed += 1
            continue

        if args.force:
            print(f"[REGEN] id={doc_id} doc={doc_name} bookmark={bm_title} image_blob_path={existing_path} existed={exists}")
        else:
            missing += 1
            print(f"[MISSING] id={doc_id} doc={doc_name} bookmark={bm_title} image_blob_path={existing_path}")

        if not pdf_blob_path:
            print("  skip: pdf_blob_path is empty")
            processed += 1
            continue
        if not blob.blob_exists(pdf_blob_path):
            print(f"  skip: pdf blob not found: {pdf_blob_path}")
            processed += 1
            continue

        if args.dry_run:
            processed += 1
            continue

        try:
            pdf_bytes = blob.download_blob(pdf_blob_path)
            image_bytes = pdfp.pdf_bytes_to_single_image(pdf_bytes)
            if not image_bytes:
                print("  skip: generated image is empty")
                processed += 1
                continue

            new_image_path = blob.upload_image(image_bytes, doc_name, bm_title)
            if new_image_path != image_blob_path:
                search.search_client.merge_documents(
                    documents=[{"id": doc_id, "image_blob_path": new_image_path}]
                )
                updated += 1
                print(f"  updated search image_blob_path -> {new_image_path}")
            else:
                print(f"  uploaded image -> {new_image_path}")
        except Exception as e:
            print(f"  error: {e}")

        processed += 1

    print("\n=== Summary ===")
    print(f"processed={processed}")
    print(f"missing={missing}")
    print(f"updated={updated}")


if __name__ == "__main__":
    main()

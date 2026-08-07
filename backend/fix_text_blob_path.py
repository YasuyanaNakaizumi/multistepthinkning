from __future__ import annotations

import argparse

from services import SearchService


def _derive_text_blob_path_from_pdf(pdf_blob_path: str) -> str:
    p = (pdf_blob_path or "").strip()
    if not p:
        return ""
    if p.endswith("/document.pdf"):
        return p[: -len("/document.pdf")] + "/text.txt"
    if p.endswith("document.pdf"):
        return p[: -len("document.pdf")] + "text.txt"
    if "/" in p:
        return p.rsplit("/", 1)[0] + "/text.txt"
    return "text.txt"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--document-name", default="")
    parser.add_argument("--bookmark-title", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()

    batch_size = max(1, min(1000, int(args.batch_size or 100)))

    search = SearchService()

    filter_expr = None
    if isinstance(args.document_name, str) and args.document_name.strip():
        dn = args.document_name.strip().replace("'", "''")
        filter_expr = f"document_name eq '{dn}'"

    search_text = "*"
    search_fields = None
    if isinstance(args.bookmark_title, str) and args.bookmark_title.strip():
        search_text = args.bookmark_title.strip()
        search_fields = ["bookmark_title"]

    scanned = 0
    changed = 0

    pending_updates: list[dict] = []

    results = search.search_client.search(
        search_text=search_text,
        search_fields=search_fields,
        filter=filter_expr,
        select=["id", "document_name", "bookmark_title", "pdf_blob_path", "text_blob_path"],
    )

    for page in results.by_page():
        for r in page:
            d = dict(r)
            scanned += 1
            if args.limit and scanned > args.limit:
                break

            doc_id = d.get("id")
            pdf_blob_path = d.get("pdf_blob_path")
            cur_text_blob_path = d.get("text_blob_path")
            new_text_blob_path = _derive_text_blob_path_from_pdf(str(pdf_blob_path or ""))

            if not isinstance(doc_id, str) or not doc_id.strip():
                continue
            if not new_text_blob_path:
                continue
            if isinstance(cur_text_blob_path, str) and cur_text_blob_path.strip() == new_text_blob_path:
                continue

            changed += 1
            print(
                f"[Fix] id={doc_id} doc={d.get('document_name','')} bm={d.get('bookmark_title','')}\n"
                f"      old={cur_text_blob_path}\n"
                f"      new={new_text_blob_path}"
            )

            if not args.dry_run:
                pending_updates.append({"id": doc_id, "text_blob_path": new_text_blob_path})

        if args.limit and scanned >= args.limit:
            break

        if args.limit and scanned >= args.limit:
            break

    if not args.dry_run and pending_updates:
        for i in range(0, len(pending_updates), batch_size):
            chunk = pending_updates[i : i + batch_size]
            search.search_client.merge_documents(documents=chunk)

    print(f"[Done] scanned={scanned} changed={changed} dry_run={bool(args.dry_run)}")


if __name__ == "__main__":
    main()

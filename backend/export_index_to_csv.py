import argparse
import csv
import os
from datetime import datetime

from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential

from config import config


def _build_search_client() -> SearchClient:
    if not config.AZURE_SEARCH_ENDPOINT:
        raise RuntimeError("AZURE_SEARCH_ENDPOINT is not set")
    if not config.AZURE_SEARCH_KEY:
        raise RuntimeError("AZURE_SEARCH_KEY is not set")
    if not config.AZURE_SEARCH_INDEX_NAME:
        raise RuntimeError("AZURE_SEARCH_INDEX_NAME is not set")

    return SearchClient(
        endpoint=config.AZURE_SEARCH_ENDPOINT,
        index_name=config.AZURE_SEARCH_INDEX_NAME,
        credential=AzureKeyCredential(config.AZURE_SEARCH_KEY),
    )


def _contains_target(text: str, target: str) -> bool:
    if text is None:
        return False
    return target.casefold() in str(text).casefold()


def export_index_to_csv(output_csv_path: str, target_heading: str, limit: int | None) -> None:
    client = _build_search_client()

    select_fields = [
        "id",
        "document_name",
        "document_category",
        "bookmark_title",
        "page_start",
        "page_end",
        "pdf_blob_path",
        "image_blob_path",
        "text_blob_path",
    ]

    page_size = 1000
    skip = 0
    total_count = None

    os.makedirs(os.path.dirname(os.path.abspath(output_csv_path)), exist_ok=True)

    rows_written = 0
    matched_count = 0
    unique_docs = set()

    with open(output_csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "document_name",
                "document_category",
                "bookmark_title",
                "page_start",
                "page_end",
                "match_target_heading",
                "id",
                "pdf_blob_path",
                "image_blob_path",
                "text_blob_path",
            ],
        )
        writer.writeheader()

        while True:
            results = client.search(
                search_text="*",
                select=select_fields,
                top=page_size,
                skip=skip,
                include_total_count=(skip == 0),
            )

            if total_count is None and hasattr(results, "get_count"):
                total_count = results.get_count()

            page_rows = 0
            for doc in results:
                page_rows += 1

                doc_dict = dict(doc)
                bookmark_title = doc_dict.get("bookmark_title")
                match = _contains_target(bookmark_title, target_heading)

                writer.writerow(
                    {
                        "document_name": doc_dict.get("document_name"),
                        "document_category": doc_dict.get("document_category"),
                        "bookmark_title": bookmark_title,
                        "page_start": doc_dict.get("page_start"),
                        "page_end": doc_dict.get("page_end"),
                        "match_target_heading": 1 if match else 0,
                        "id": doc_dict.get("id"),
                        "pdf_blob_path": doc_dict.get("pdf_blob_path"),
                        "image_blob_path": doc_dict.get("image_blob_path"),
                        "text_blob_path": doc_dict.get("text_blob_path"),
                    }
                )

                rows_written += 1
                if doc_dict.get("document_name"):
                    unique_docs.add(doc_dict.get("document_name"))
                if match:
                    matched_count += 1

                if limit is not None and rows_written >= limit:
                    break

            if limit is not None and rows_written >= limit:
                break

            if page_rows == 0:
                break

            skip += page_rows

    print("=== Export completed ===")
    print(f"index_name: {config.AZURE_SEARCH_INDEX_NAME}")
    print(f"output_csv: {output_csv_path}")
    if total_count is not None:
        print(f"total_count (reported): {total_count}")
    print(f"rows_written: {rows_written}")
    print(f"unique_document_name: {len(unique_docs)}")
    print(f"target_heading: {target_heading}")
    print(f"matched_rows: {matched_count}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export Azure AI Search index documents to CSV (document_name/bookmark_title)"
    )
    parser.add_argument(
        "--out",
        default=f"index_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        help="Output CSV path",
    )
    parser.add_argument(
        "--target",
        default="CONNECTOR LIST AND LAYOUT",
        help="Target heading text to detect (case-insensitive substring)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max rows to export (for quick sampling)",
    )

    args = parser.parse_args()
    export_index_to_csv(args.out, args.target, args.limit)


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import io
from pathlib import Path

from PIL import Image

from services import BlobService, EmbeddingService, SearchService, PDFProcessor, PDFProcessor_IMPORT_ERROR
from data_processor import generate_doc_id
from config import config


def _find_pdf_path(document_name: str, pdf_input_folder: str) -> str:
    root = Path(pdf_input_folder)
    if not root.exists():
        return ""

    target_stem = Path(document_name).stem
    for p in root.rglob("*.pdf"):
        if p.is_file() and p.stem == target_stem:
            return str(p)
    return ""


def _pick_bookmark_range(pdf_processor: PDFProcessor, pdf_path: str, bookmark_title: str) -> dict | None:
    bookmarks = pdf_processor.get_bookmarks(pdf_path)

    wanted_raw = bookmark_title
    wanted = (bookmark_title or "").strip()

    # 1) exact match
    for b in bookmarks:
        if b.get("title") == wanted_raw:
            return b

    # 2) strip match (common when titles have leading spaces)
    for b in bookmarks:
        t = str(b.get("title") or "")
        if t.strip() == wanted:
            return b

    return None


def _shrink_image_for_embedding(image_bytes: bytes, max_side: int = 2048) -> bytes:
    """Embedding用に画像サイズ(縦横)を抑える。縦長結合画像が大きすぎるとFoundry側で500になることがあるため。"""
    if not image_bytes:
        return image_bytes

    img = Image.open(io.BytesIO(image_bytes))
    img = img.convert("RGB")

    w, h = img.size
    max_dim = max(w, h)
    if max_dim <= max_side:
        return image_bytes

    scale = max_side / float(max_dim)
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    img = img.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description="Reprocess a single bookmark and upsert it into Azure AI Search")
    parser.add_argument("--document-name", required=True)
    parser.add_argument("--bookmark-title", required=True)
    parser.add_argument("--pdf-path", default="")
    parser.add_argument("--pdf-input-folder", default=config.PDF_INPUT_FOLDER)
    parser.add_argument("--from-blob", action="store_true", help="Re-embed and upsert using existing blob files (text.txt/preview.jpg)")
    parser.add_argument("--document-category", default="", help="Document category (subfolder name under PDF folder)")
    args = parser.parse_args()

    # document_name should be the PDF stem used in Azure AI Search and blob paths.
    # Allow passing paths like "PDF/PC200-10M0_ShopManual.pdf" and normalize.
    document_name = Path(args.document_name).stem
    bookmark_title = args.bookmark_title
    document_category = args.document_category.strip() if args.document_category else None

    blob = BlobService()
    embed = EmbeddingService()
    search = SearchService()

    expected_pdf_blob_path = blob.get_pdf_blob_path(document_name, bookmark_title)
    expected_image_blob_path = blob.get_image_blob_path(document_name, bookmark_title)
    expected_text_blob_path = blob.get_text_blob_path(document_name, bookmark_title)

    if args.from_blob:
        if not blob.blob_exists(expected_image_blob_path):
            raise RuntimeError(f"preview image blob not found: {expected_image_blob_path}")
        if not blob.blob_exists(expected_text_blob_path):
            raise RuntimeError(f"text blob not found: {expected_text_blob_path}")

        image_bytes = blob.download_blob(expected_image_blob_path)
        image_bytes_for_embedding = _shrink_image_for_embedding(image_bytes)
        text_content = blob.download_blob(expected_text_blob_path).decode("utf-8", errors="replace")

        embeddings = embed.embed_text_and_image(f"{bookmark_title}", image_bytes_for_embedding)

        doc_id = generate_doc_id(document_name, bookmark_title)
        search_doc = {
            "id": doc_id,
            "document_name": document_name,
            "document_category": document_category,
            "bookmark_title": bookmark_title,
            "pdf_blob_path": expected_pdf_blob_path if blob.blob_exists(expected_pdf_blob_path) else None,
            "image_blob_path": expected_image_blob_path,
            "text_blob_path": expected_text_blob_path,
            "page_start": None,
            "page_end": None,
            "text_embedding": embeddings["text_embedding"],
            "image_embedding": embeddings["image_embedding"],
        }
        search.upload_document(search_doc)
        print("[Done] upserted from blob")
        print(f"  id={doc_id}")
        print(f"  image_blob_path={expected_image_blob_path}")
        print(f"  text_blob_path={expected_text_blob_path}")
        return

    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")
    pdf_processor = PDFProcessor()

    pdf_path = (args.pdf_path or "").strip()
    if not pdf_path:
        pdf_path = _find_pdf_path(document_name, args.pdf_input_folder)
    if not pdf_path:
        raise RuntimeError(
            "PDF file not found. Provide --pdf-path or ensure PDF exists under PDF_INPUT_FOLDER. "
            f"document_name={document_name} pdf_input_folder={args.pdf_input_folder}"
        )

    bm = _pick_bookmark_range(pdf_processor, pdf_path, bookmark_title)
    if not bm:
        raise RuntimeError(f"Bookmark not found in PDF: {bookmark_title}")

    page_start = int(bm["page_start"])
    page_end = int(bm["page_end"])

    print(f"[Info] reprocess: doc={document_name} bookmark={bookmark_title} pages={page_start}-{page_end}")

    text_content = pdf_processor.extract_text_from_pages(pdf_path, page_start, page_end)
    pdf_bytes = pdf_processor.extract_bookmark_pdf(pdf_path, page_start, page_end)
    image_bytes = pdf_processor.pages_to_single_image(pdf_path, page_start, page_end)
    image_bytes_for_embedding = _shrink_image_for_embedding(image_bytes)

    # Upload/overwrite blobs
    pdf_blob_path = blob.upload_pdf(pdf_bytes, document_name, bookmark_title)
    image_blob_path = blob.upload_image(image_bytes, document_name, bookmark_title)
    text_blob_path = blob.upload_text(text_content or "", document_name, bookmark_title)

    embeddings = embed.embed_text_and_image(f"{bookmark_title}", image_bytes_for_embedding)

    # カテゴリが指定されていない場合、PDFパスから推測
    if document_category is None and pdf_path:
        pdf_folder = Path(args.pdf_input_folder).resolve()
        pdf_path_obj = Path(pdf_path).resolve()
        try:
            relative_path = pdf_path_obj.relative_to(pdf_folder)
            if len(relative_path.parts) > 1:
                document_category = relative_path.parts[0]
        except ValueError:
            pass

    doc_id = generate_doc_id(document_name, bookmark_title)
    search_doc = {
        "id": doc_id,
        "document_name": document_name,
        "document_category": document_category,
        "bookmark_title": bookmark_title,
        "pdf_blob_path": pdf_blob_path,
        "image_blob_path": image_blob_path,
        "text_blob_path": text_blob_path,
        "page_start": page_start,
        "page_end": page_end,
        "text_embedding": embeddings["text_embedding"],
        "image_embedding": embeddings["image_embedding"],
    }
    search.upload_document(search_doc)

    print("[Done] reprocessed and upserted")
    print(f"  id={doc_id}")
    print(f"  pdf_blob_path={pdf_blob_path}")
    print(f"  image_blob_path={image_blob_path}")
    print(f"  text_blob_path={text_blob_path}")


if __name__ == "__main__":
    main()

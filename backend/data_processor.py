"""
PDFデータ処理スクリプト
PDFフォルダ内のPDFを処理し、Blob StorageとAI Searchに登録
"""
import os
import hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from services import BlobService, EmbeddingService, SearchService, PDFProcessor, PDFProcessor_IMPORT_ERROR
from config import config

def generate_doc_id(document_name: str, bookmark_title: str) -> str:
    """ドキュメントIDを生成"""
    combined = f"{document_name}_{bookmark_title}"
    return hashlib.md5(combined.encode()).hexdigest()

def process_single_pdf(pdf_path: str, blob_service: BlobService, 
                       embedding_service: EmbeddingService,
                       search_service: SearchService,
                       pdf_processor: PDFProcessor,
                       document_category: str = None,
                       force_text_overwrite: bool = False):
    """単一のPDFを処理"""
    document_name = Path(pdf_path).stem
    print(f"\n処理中: {document_name} (カテゴリ: {document_category})")
    
    # PDFを栞ごとに処理
    bookmarks_data = pdf_processor.process_pdf(pdf_path)
    
    if not bookmarks_data:
        page_count = pdf_processor.get_page_count(pdf_path)
        if page_count <= 0:
            print(f"  栞が見つかりませんでした: {document_name}")
            return

        bookmarks_data = []
        if page_count < 10:
            title = "NO_BOOKMARKS"
            print(f"  栞が見つかりませんでした: {document_name} -> 10ページ未満のため全体を1つで処理します (pages={page_count})")
            try:
                text_content = pdf_processor.extract_text_from_pages(pdf_path, 1, page_count)
                pdf_bytes = pdf_processor.extract_bookmark_pdf(pdf_path, 1, page_count)
                image_bytes = pdf_processor.pages_to_single_image(pdf_path, 1, page_count)
            except Exception as e:
                print(f"    エラー(ページ準備): {title}: {e}")
                return

            bookmarks_data.append({
                "title": title,
                "page_start": 1,
                "page_end": page_count,
                "text_content": text_content,
                "pdf_bytes": pdf_bytes,
                "image_bytes": image_bytes,
            })
        else:
            print(f"  栞が見つかりませんでした: {document_name} -> 1ページずつ分割して処理します (pages={page_count})")
            for page in range(1, page_count + 1):
                title = f"page_{page:04d}"
                print(f"  ページ処理準備: {title} (page {page})")
                try:
                    text_content = pdf_processor.extract_text_from_pages(pdf_path, page, page)
                    pdf_bytes = pdf_processor.extract_bookmark_pdf(pdf_path, page, page)
                    image_bytes = pdf_processor.pages_to_single_image(pdf_path, page, page)
                except Exception as e:
                    print(f"    エラー(ページ準備): {title}: {e}")
                    continue

                bookmarks_data.append({
                    "title": title,
                    "page_start": page,
                    "page_end": page,
                    "text_content": text_content,
                    "pdf_bytes": pdf_bytes,
                    "image_bytes": image_bytes,
                })
    
    print(f"  {len(bookmarks_data)}個の栞を検出")
    
    jobs = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        for i, bookmark in enumerate(bookmarks_data):
            title = bookmark["title"]
            print(f"  [{i+1}/{len(bookmarks_data)}] 処理中: {title}")

            try:
                expected_pdf_blob_path = blob_service.get_pdf_blob_path(document_name, title)
                expected_image_blob_path = blob_service.get_image_blob_path(document_name, title)
                expected_text_blob_path = blob_service.get_text_blob_path(document_name, title)

                pdf_exists = blob_service.blob_exists(expected_pdf_blob_path)
                image_exists = blob_service.blob_exists(expected_image_blob_path)
                text_exists = blob_service.blob_exists(expected_text_blob_path)

                if pdf_exists and image_exists:
                    pdf_blob_path = expected_pdf_blob_path
                    image_blob_path = expected_image_blob_path
                    print("    Blobアップロード済みのためスキップ")
                else:
                    pdf_blob_path = blob_service.upload_pdf(
                        bookmark["pdf_bytes"],
                        document_name,
                        title
                    )
                    image_blob_path = blob_service.upload_image(
                        bookmark["image_bytes"],
                        document_name,
                        title
                    )
                    print(f"    Blobアップロード完了")

                if force_text_overwrite:
                    text_blob_path = blob_service.upload_text(
                        bookmark.get("text_content") or "",
                        document_name,
                        title,
                    )
                else:
                    if text_exists:
                        text_blob_path = expected_text_blob_path
                    else:
                        text_blob_path = blob_service.upload_text(
                            bookmark.get("text_content") or "",
                            document_name,
                            title,
                        )

                fut = executor.submit(
                    embedding_service.embed_text_and_image,
                    f"{title}",
                    bookmark["image_bytes"],
                )
                jobs.append((i, title, bookmark, pdf_blob_path, image_blob_path, text_blob_path, fut))

            except Exception as e:
                print(f"    エラー: {e}")
                continue

        future_to_job = {job[6]: job for job in jobs}
        for fut in as_completed(future_to_job):
            i, title, bookmark, pdf_blob_path, image_blob_path, text_blob_path, _ = future_to_job[fut]
            try:
                embeddings = fut.result()
                print(f"    エンベディング生成完了: [{i+1}/{len(bookmarks_data)}] {title}")

                doc_id = generate_doc_id(document_name, title)
                search_doc = {
                    "id": doc_id,
                    "document_name": document_name,
                    "document_category": document_category,
                    "bookmark_title": title,
                    "pdf_blob_path": pdf_blob_path,
                    "image_blob_path": image_blob_path,
                    "text_blob_path": text_blob_path,
                    "page_start": bookmark["page_start"],
                    "page_end": bookmark["page_end"],
                    "text_embedding": embeddings["text_embedding"],
                    "image_embedding": embeddings["image_embedding"],
                }
                search_service.upload_document(search_doc)
                print(f"    AI Search登録完了: [{i+1}/{len(bookmarks_data)}] {title}")

            except Exception as e:
                print(f"    エラー: [{i+1}/{len(bookmarks_data)}] {title}: {e}")
                continue
    
    print(f"  完了: {document_name}")

def process_all_from_blob():
    """PDF処理を行わず、Blob上の既存栞PDF/画像から Azure AI Search に再投入"""
    blob_service = BlobService()
    embedding_service = EmbeddingService()
    search_service = SearchService()

    bookmarks = blob_service.list_bookmarks()
    targets = [b for b in bookmarks if b.get("pdf_blob_path") and b.get("image_blob_path")]
    print(f"処理対象(Blob): {len(targets)}件")

    def _embed_one(item: dict) -> dict:
        image_bytes = blob_service.download_blob(item["image_blob_path"])
        embeddings = embedding_service.embed_text_and_image(
            item["bookmark_title"],
            image_bytes,
        )
        return {
            "embeddings": embeddings,
            "image_bytes": image_bytes,
        }

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {}
        for idx, item in enumerate(targets, start=1):
            title = item["bookmark_title"]
            doc = item["document_name"]
            print(f"  [{idx}/{len(targets)}] 処理中(Blob): {doc} / {title}")
            futures[executor.submit(_embed_one, item)] = (idx, item)

        for fut in as_completed(futures):
            idx, item = futures[fut]
            try:
                result = fut.result()
                embeddings = result["embeddings"]

                doc_id = generate_doc_id(item["document_name"], item["bookmark_title"])
                search_doc = {
                    "id": doc_id,
                    "document_name": item["document_name"],
                    "document_category": item.get("document_category"),
                    "bookmark_title": item["bookmark_title"],
                    "pdf_blob_path": item["pdf_blob_path"],
                    "image_blob_path": item["image_blob_path"],
                    "text_blob_path": item.get("text_blob_path"),
                    "page_start": None,
                    "page_end": None,
                    "text_embedding": embeddings["text_embedding"],
                    "image_embedding": embeddings["image_embedding"],
                }
                search_service.upload_document(search_doc)
                print(f"    AI Search登録完了(Blob): [{idx}/{len(targets)}] {item['document_name']} / {item['bookmark_title']}")
            except Exception as e:
                print(f"    エラー(Blob): [{idx}/{len(targets)}] {item.get('document_name')} / {item.get('bookmark_title')}: {e}")
                continue

def process_all_pdfs():
    """PDFフォルダ内の全PDFを処理"""
    pdf_folder = Path(config.PDF_INPUT_FOLDER)
    if not pdf_folder.exists():
        print(f"PDFフォルダが見つかりません: {pdf_folder}")
        return

    pdf_paths = sorted([p for p in pdf_folder.rglob("*.pdf") if p.is_file()])
    if not pdf_paths:
        print(f"PDFが見つかりません: {pdf_folder}")
        return

    blob_service = BlobService()
    embedding_service = EmbeddingService()
    search_service = SearchService()
    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")
    pdf_processor = PDFProcessor()

    print(f"処理対象(PDF): {len(pdf_paths)}件")
    for idx, p in enumerate(pdf_paths, start=1):
        # PDFフォルダ配下のサブフォルダ名をカテゴリとして取得
        try:
            relative_path = p.relative_to(pdf_folder)
            # 親フォルダ名を取得（直下の場合はNone）
            if len(relative_path.parts) > 1:
                document_category = relative_path.parts[0]
            else:
                document_category = None
        except ValueError:
            document_category = None
        
        print(f"[{idx}/{len(pdf_paths)}] {p}")
        process_single_pdf(str(p), blob_service, embedding_service, search_service, pdf_processor, document_category)

def process_specific_pdf(pdf_path: str, document_category: str = None):
    """特定のPDFを処理"""
    blob_service = BlobService()
    embedding_service = EmbeddingService()
    search_service = SearchService()
    if PDFProcessor_IMPORT_ERROR:
        raise RuntimeError(f"PDFProcessor import error: {PDFProcessor_IMPORT_ERROR}")
    pdf_processor = PDFProcessor()
    
    # カテゴリが指定されていない場合、PDFフォルダから推測
    if document_category is None:
        pdf_folder = Path(config.PDF_INPUT_FOLDER).resolve()
        pdf_path_obj = Path(pdf_path).resolve()
        try:
            relative_path = pdf_path_obj.relative_to(pdf_folder)
            if len(relative_path.parts) > 1:
                document_category = relative_path.parts[0]
        except ValueError:
            pass
    
    process_single_pdf(pdf_path, blob_service, embedding_service, search_service, pdf_processor, document_category)

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        # 特定のPDFを処理
        pdf_path = sys.argv[1]
        if os.path.exists(pdf_path):
            process_specific_pdf(pdf_path)
        else:
            print(f"ファイルが見つかりません: {pdf_path}")
    else:
        # 全PDFを処理
        process_all_pdfs()

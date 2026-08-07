import os
import io
from azure.storage.blob import BlobServiceClient, ContentSettings
from config import config

class BlobService:
    def __init__(self):
        self.blob_service_client = BlobServiceClient.from_connection_string(
            config.AZURE_STORAGE_CONNECTION_STRING
        )
        self.container_name = config.AZURE_STORAGE_CONTAINER_NAME
        self._ensure_container_exists()

    def get_pdf_blob_path(self, document_name: str, bookmark_title: str) -> str:
        """分割PDFのBlobパスを生成"""
        safe_bookmark = self._sanitize_filename(bookmark_title)
        safe_doc = self._sanitize_filename(document_name)
        return f"documents/{safe_doc}/bookmarks/{safe_bookmark}/document.pdf"

    def get_image_blob_path(self, document_name: str, bookmark_title: str) -> str:
        """栞画像のBlobパスを生成"""
        safe_bookmark = self._sanitize_filename(bookmark_title)
        safe_doc = self._sanitize_filename(document_name)
        return f"documents/{safe_doc}/bookmarks/{safe_bookmark}/preview.jpg"

    def get_text_blob_path(self, document_name: str, bookmark_title: str) -> str:
        """栞本文テキストのBlobパスを生成"""
        safe_bookmark = self._sanitize_filename(bookmark_title)
        safe_doc = self._sanitize_filename(document_name)
        return f"documents/{safe_doc}/bookmarks/{safe_bookmark}/text.txt"

    def blob_exists(self, blob_path: str) -> bool:
        """Blobが存在するか確認"""
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=self.container_name,
                blob=blob_path
            )
            return bool(blob_client.exists())
        except Exception:
            return False
    
    def _ensure_container_exists(self):
        """コンテナが存在しない場合は作成"""
        try:
            container_client = self.blob_service_client.get_container_client(self.container_name)
            if not container_client.exists():
                container_client.create_container()
        except Exception as e:
            print(f"コンテナ作成エラー: {e}")
    
    def upload_pdf(self, pdf_bytes: bytes, document_name: str, bookmark_title: str) -> str:
        """
        分割PDFをBlobにアップロード
        パス: documents/{document_name}/bookmarks/{bookmark_title}/document.pdf
        """
        blob_path = self.get_pdf_blob_path(document_name, bookmark_title)
        
        blob_client = self.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_path
        )
        blob_client.upload_blob(
            pdf_bytes,
            overwrite=True,
            content_settings=ContentSettings(content_type="application/pdf")
        )
        return blob_path
    
    def upload_image(self, image_bytes: bytes, document_name: str, bookmark_title: str) -> str:
        """
        栞画像をBlobにアップロード
        パス: documents/{document_name}/bookmarks/{bookmark_title}/preview.jpg
        """
        blob_path = self.get_image_blob_path(document_name, bookmark_title)
        
        blob_client = self.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_path
        )
        blob_client.upload_blob(
            image_bytes,
            overwrite=True,
            content_settings=ContentSettings(content_type="image/jpeg")
        )
        return blob_path

    def upload_text(self, text: str, document_name: str, bookmark_title: str) -> str:
        """栞本文テキストをBlobにアップロード（UTF-8）"""
        blob_path = self.get_text_blob_path(document_name, bookmark_title)
        blob_client = self.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_path
        )
        data = (text or "").encode("utf-8")
        blob_client.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type="text/plain; charset=utf-8")
        )
        return blob_path
    
    def get_blob_url(self, blob_path: str) -> str:
        """BlobのURLを取得"""
        blob_client = self.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_path
        )
        return blob_client.url
    
    def download_blob(self, blob_path: str) -> bytes:
        """Blobをダウンロード"""
        blob_client = self.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_path
        )
        return blob_client.download_blob().readall()
    
    def delete_blob(self, blob_path: str) -> bool:
        """Blobを削除"""
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=self.container_name,
                blob=blob_path
            )
            blob_client.delete_blob()
            return True
        except Exception as e:
            print(f"Blob削除エラー: {e}")
            return False
    
    def delete_document_folder(self, document_name: str) -> int:
        """ドキュメントフォルダ全体を削除"""
        safe_doc = self._sanitize_filename(document_name)
        prefix = f"documents/{safe_doc}/"
        container_client = self.blob_service_client.get_container_client(self.container_name)
        
        deleted_count = 0
        blobs = container_client.list_blobs(name_starts_with=prefix)
        for blob in blobs:
            container_client.delete_blob(blob.name)
            deleted_count += 1
        
        return deleted_count
    
    def delete_bookmark_folder(self, document_name: str, bookmark_title: str) -> int:
        """特定の栞フォルダを削除"""
        safe_doc = self._sanitize_filename(document_name)
        safe_bookmark = self._sanitize_filename(bookmark_title)
        prefix = f"documents/{safe_doc}/bookmarks/{safe_bookmark}/"
        container_client = self.blob_service_client.get_container_client(self.container_name)
        
        deleted_count = 0
        blobs = container_client.list_blobs(name_starts_with=prefix)
        for blob in blobs:
            container_client.delete_blob(blob.name)
            deleted_count += 1
        
        return deleted_count
    
    def list_documents(self) -> list:
        """登録されているドキュメント一覧を取得"""
        container_client = self.blob_service_client.get_container_client(self.container_name)
        blobs = container_client.list_blobs(name_starts_with="documents/")
        
        documents = set()
        for blob in blobs:
            parts = blob.name.split("/")
            if len(parts) >= 2:
                documents.add(parts[1])
        
        return list(documents)

    def list_pdf_stems_under_prefix(self, prefix: str) -> list:
        container_client = self.blob_service_client.get_container_client(self.container_name)
        prefix = (prefix or "").lstrip("/")
        blobs = container_client.list_blobs(name_starts_with=prefix)

        stems = set()
        for blob in blobs:
            name = str(getattr(blob, "name", "") or "")
            if not name.lower().endswith(".pdf"):
                continue
            base = name.rsplit("/", 1)[-1]
            if not base:
                continue
            if base.lower().endswith(".pdf"):
                stems.add(base[:-4])

        return sorted(stems)

    def list_bookmarks(self) -> list:
        """Blob上の栞一覧を取得（document_name / bookmark_title / pdf_blob_path / image_blob_path）"""
        container_client = self.blob_service_client.get_container_client(self.container_name)
        blobs = container_client.list_blobs(name_starts_with="documents/")

        entries = {}
        for blob in blobs:
            name = blob.name
            parts = name.split("/")
            # documents/{doc}/bookmarks/{bookmark}/(document.pdf|preview.jpg)
            if len(parts) < 5:
                continue
            if parts[0] != "documents":
                continue
            if parts[2] != "bookmarks":
                continue

            document_name = parts[1]
            bookmark_title = parts[3]
            filename = parts[4]
            key = (document_name, bookmark_title)
            if key not in entries:
                entries[key] = {
                    "document_name": document_name,
                    "bookmark_title": bookmark_title,
                    "pdf_blob_path": None,
                    "image_blob_path": None,
                    "text_blob_path": None,
                }

            if filename == "document.pdf":
                entries[key]["pdf_blob_path"] = name
            elif filename == "preview.jpg":
                entries[key]["image_blob_path"] = name
            elif filename == "text.txt":
                entries[key]["text_blob_path"] = name

        return list(entries.values())
    
    def read_account_csv(self) -> list:
        """account.csvを読み込んでユーザー情報を取得"""
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=self.container_name,
                blob="account.csv"
            )
            content = blob_client.download_blob().readall().decode("utf-8")
            lines = content.strip().split("\n")
            
            users = []
            for i, line in enumerate(lines):
                if i == 0:  # ヘッダースキップ
                    continue
                parts = line.strip().split(",")
                if len(parts) >= 2:
                    users.append({
                        "email": parts[0].strip(),
                        "password": parts[1].strip()
                    })
            return users
        except Exception as e:
            print(f"account.csv読み込みエラー: {e}")
            return []
    
    def _sanitize_filename(self, filename: str) -> str:
        """ファイル名をサニタイズ"""
        invalid_chars = '<>:"/\\|?*'
        for char in invalid_chars:
            filename = filename.replace(char, "_")
        return filename.strip()

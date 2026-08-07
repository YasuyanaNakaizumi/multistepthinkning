from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SearchField,
    SearchFieldDataType,
    VectorSearch,
    HnswAlgorithmConfiguration,
    VectorSearchProfile,
    SearchableField,
    SimpleField,
)
from azure.core.credentials import AzureKeyCredential
from config import config

class SearchService:
    def __init__(self):
        self.credential = AzureKeyCredential(config.AZURE_SEARCH_KEY)
        self.index_client = SearchIndexClient(
            endpoint=config.AZURE_SEARCH_ENDPOINT,
            credential=self.credential
        )
        self.index_name = config.AZURE_SEARCH_INDEX_NAME
        self.search_client = None
        self._init_search_client()
    
    def _init_search_client(self):
        """検索クライアントを初期化"""
        self.search_client = SearchClient(
            endpoint=config.AZURE_SEARCH_ENDPOINT,
            index_name=self.index_name,
            credential=self.credential
        )
    
    def create_index(self):
        """インデックスを作成"""
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SearchableField(name="document_name", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="document_category", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="bookmark_title", type=SearchFieldDataType.String, filterable=True),
            SimpleField(name="pdf_blob_path", type=SearchFieldDataType.String),
            SimpleField(name="image_blob_path", type=SearchFieldDataType.String),
            SimpleField(name="text_blob_path", type=SearchFieldDataType.String),
            SimpleField(name="page_start", type=SearchFieldDataType.Int32, nullable=True),
            SimpleField(name="page_end", type=SearchFieldDataType.Int32, nullable=True),
            SearchField(
                name="text_embedding",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=1536,
                vector_search_profile_name="vector-profile"
            ),
            SearchField(
                name="image_embedding",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=1536,
                vector_search_profile_name="vector-profile"
            ),
        ]
        
        vector_search = VectorSearch(
            algorithms=[
                HnswAlgorithmConfiguration(name="hnsw-config")
            ],
            profiles=[
                VectorSearchProfile(
                    name="vector-profile",
                    algorithm_configuration_name="hnsw-config"
                )
            ]
        )
        
        index = SearchIndex(
            name=self.index_name,
            fields=fields,
            vector_search=vector_search
        )
        
        result = self.index_client.create_or_update_index(index)
        return result
    
    def delete_index(self):
        """インデックスを削除"""
        try:
            self.index_client.delete_index(self.index_name)
            return True
        except Exception as e:
            print(f"インデックス削除エラー: {e}")
            return False
    
    def upload_document(self, doc: dict):
        """ドキュメントをアップロード"""
        self.search_client.upload_documents(documents=[doc])
    
    def upload_documents(self, docs: list):
        """複数ドキュメントをアップロード"""
        if docs:
            self.search_client.upload_documents(documents=docs)
    
    def delete_document(self, doc_id: str):
        """特定のドキュメントを削除"""
        self.search_client.delete_documents(documents=[{"id": doc_id}])
    
    def delete_by_document_name(self, document_name: str) -> int:
        """ドキュメント名でフィルタして削除"""
        results = self.search_client.search(
            search_text="*",
            filter=f"document_name eq '{document_name}'",
            select=["id"]
        )
        
        ids_to_delete = [{"id": doc["id"]} for doc in results]
        if ids_to_delete:
            self.search_client.delete_documents(documents=ids_to_delete)
        
        return len(ids_to_delete)
    
    def delete_by_bookmark(self, document_name: str, bookmark_title: str) -> int:
        """特定の栞を削除"""
        results = self.search_client.search(
            search_text="*",
            filter=f"document_name eq '{document_name}' and bookmark_title eq '{bookmark_title}'",
            select=["id"]
        )
        
        ids_to_delete = [{"id": doc["id"]} for doc in results]
        if ids_to_delete:
            self.search_client.delete_documents(documents=ids_to_delete)
        
        return len(ids_to_delete)
    
    def delete_all(self) -> int:
        """全データを削除"""
        results = self.search_client.search(
            search_text="*",
            select=["id"]
        )
        
        ids_to_delete = [{"id": doc["id"]} for doc in results]
        if ids_to_delete:
            self.search_client.delete_documents(documents=ids_to_delete)
        
        return len(ids_to_delete)
    
    def vector_search(self, query_embedding: list, top_k: int = 5, filter_expr: str = None) -> list:
        """ベクトル検索を実行"""
        from azure.search.documents.models import VectorizedQuery
        
        vector_query = VectorizedQuery(
            vector=query_embedding,
            k_nearest_neighbors=top_k,
            fields="text_embedding,image_embedding"
        )
        
        results = self.search_client.search(
            search_text=None,
            vector_queries=[vector_query],
            filter=filter_expr,
            select=["id", "document_name", "document_category", "bookmark_title",
                   "pdf_blob_path", "image_blob_path", "text_blob_path", "page_start", "page_end"]
        )
        
        return [dict(doc) for doc in results]
    
    def hybrid_search(self, query: str, query_embedding: list, top_k: int = 5) -> list:
        """ハイブリッド検索（テキスト+ベクトル）"""
        from azure.search.documents.models import VectorizedQuery
        
        vector_query = VectorizedQuery(
            vector=query_embedding,
            k_nearest_neighbors=top_k,
            fields="text_embedding,image_embedding"
        )
        
        results = self.search_client.search(
            search_text=query,
            vector_queries=[vector_query],
            select=["id", "document_name", "document_category", "bookmark_title",
                   "pdf_blob_path", "image_blob_path", "text_blob_path", "page_start", "page_end"]
        )
        
        return [dict(doc) for doc in results]
    
    def get_document_by_id(self, doc_id: str) -> dict:
        """IDでドキュメントを取得"""
        try:
            return self.search_client.get_document(key=doc_id)
        except Exception:
            return None
    
    def list_all_documents(self) -> list:
        """全ドキュメントを一覧"""
        results = self.search_client.search(
            search_text="*",
            select=["id", "document_name", "document_category", "bookmark_title", "page_start", "page_end"]
        )
        return [dict(doc) for doc in results]

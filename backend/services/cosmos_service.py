from azure.cosmos import CosmosClient, PartitionKey
from datetime import datetime
import uuid
from config import config

class CosmosService:
    def __init__(self):
        self.client = CosmosClient(config.AZURE_COSMOS_ENDPOINT, config.AZURE_COSMOS_KEY)
        self.database_name = config.AZURE_COSMOS_DATABASE_NAME
        self.container_name = config.AZURE_COSMOS_CONTAINER_NAME
        self._ensure_database_exists()
    
    def _ensure_database_exists(self):
        """データベースとコンテナが存在しない場合は作成"""
        try:
            self.database = self.client.create_database_if_not_exists(id=self.database_name)
            self.container = self.database.create_container_if_not_exists(
                id=self.container_name,
                partition_key=PartitionKey(path="/user_id"),
                offer_throughput=400
            )
        except Exception as e:
            print(f"Cosmos DB初期化エラー: {e}")
            self.database = self.client.get_database_client(self.database_name)
            self.container = self.database.get_container_client(self.container_name)
    
    def create_chat_session(self, user_id: str, title: str = None) -> dict:
        """新しいチャットセッションを作成"""
        session_id = str(uuid.uuid4())
        session = {
            "id": session_id,
            "user_id": user_id,
            "type": "session",
            "title": title or "新しいチャット",
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
            "messages": []
        }
        self.container.create_item(body=session)
        return session
    
    def add_message(self, session_id: str, user_id: str, role: str, content: str, 
                    references: list = None, thinking: list = None) -> dict:
        """チャットセッションにメッセージを追加"""
        # セッションを取得
        session = self.container.read_item(item=session_id, partition_key=user_id)
        
        message = {
            "id": str(uuid.uuid4()),
            "role": role,  # "user" or "assistant"
            "content": content,
            "references": references or [],
            "thinking": thinking or [],
            "timestamp": datetime.utcnow().isoformat()
        }
        
        session["messages"].append(message)
        session["updated_at"] = datetime.utcnow().isoformat()
        
        # 最初のユーザーメッセージをタイトルに設定
        if role == "user" and len(session["messages"]) == 1:
            session["title"] = content[:50] + ("..." if len(content) > 50 else "")
        
        self.container.replace_item(item=session_id, body=session)
        return message
    
    def get_session(self, session_id: str, user_id: str) -> dict:
        """セッションを取得"""
        try:
            return self.container.read_item(item=session_id, partition_key=user_id)
        except Exception:
            return None
    
    def get_user_sessions(self, user_id: str) -> list:
        """ユーザーの全セッションを取得"""
        query = "SELECT * FROM c WHERE c.user_id = @user_id AND c.type = 'session' ORDER BY c.updated_at DESC"
        parameters = [{"name": "@user_id", "value": user_id}]
        
        items = list(self.container.query_items(
            query=query,
            parameters=parameters,
            enable_cross_partition_query=False
        ))
        return items
    
    def delete_session(self, session_id: str, user_id: str) -> bool:
        """セッションを削除"""
        try:
            self.container.delete_item(item=session_id, partition_key=user_id)
            return True
        except Exception as e:
            print(f"セッション削除エラー: {e}")
            return False
    
    def update_session_title(self, session_id: str, user_id: str, title: str) -> bool:
        """セッションタイトルを更新"""
        try:
            session = self.container.read_item(item=session_id, partition_key=user_id)
            session["title"] = title
            session["updated_at"] = datetime.utcnow().isoformat()
            self.container.replace_item(item=session_id, body=session)
            return True
        except Exception as e:
            print(f"タイトル更新エラー: {e}")
            return False

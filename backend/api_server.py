"""
バックエンドAPIサーバー
フロントエンドからのリクエストを処理
"""
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import base64
import jwt
import datetime
import os

from services import BlobService, EmbeddingService, SearchService, CosmosService
from config import config

app = FastAPI(title="RAG Backend API")


class PublicConfig(BaseModel):
    azureAdClientId: str = ""
    azureAdTenantId: str = ""
    azureAdRedirectUri: str = ""
    azureAdCertThumbprint: str = ""

# CORS設定
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# サービスインスタンス（遅延初期化）
blob_service = None
embedding_service = None
search_service = None
cosmos_service = None

def get_blob_service():
    global blob_service
    if blob_service is None:
        blob_service = BlobService()
    return blob_service

def get_embedding_service():
    global embedding_service
    if embedding_service is None:
        embedding_service = EmbeddingService()
    return embedding_service

def get_search_service():
    global search_service
    if search_service is None:
        search_service = SearchService()
    return search_service

def get_cosmos_service():
    global cosmos_service
    if cosmos_service is None:
        cosmos_service = CosmosService()
    return cosmos_service


@app.get("/api/config", response_model=PublicConfig)
async def get_public_config():
    """フロントエンド向けの公開設定を返す"""
    return PublicConfig(
        azureAdClientId=config.AZURE_AD_CLIENT_ID,
        azureAdTenantId=config.AZURE_AD_TENANT_ID,
        azureAdRedirectUri=config.AZURE_AD_REDIRECT_URI,
        azureAdCertThumbprint=config.AZURE_AD_CERT_THUMBPRINT,
    )

# JWT設定
JWT_SECRET = "your-secret-key-change-in-production"
JWT_ALGORITHM = "HS256"

# リクエスト/レスポンスモデル
class LoginRequest(BaseModel):
    email: str
    password: str

class LoginResponse(BaseModel):
    token: str
    user_id: str

class DebugAccount(BaseModel):
    email: str
    password: str

class SearchRequest(BaseModel):
    query: str
    top_k: int = 5

class SearchResult(BaseModel):
    id: str
    document_name: str
    bookmark_title: str
    pdf_blob_path: str
    image_blob_path: str
    score: float

class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str

class ChatMessage(BaseModel):
    id: str
    role: str
    content: str
    references: List[dict] = []
    thinking: List[str] = []
    timestamp: str

class SessionInfo(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str

# 認証ヘルパー
def verify_token(authorization: str = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="認証が必要です")
    
    token = authorization.split(" ")[1]
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload["user_id"]
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="トークンが期限切れです")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="無効なトークンです")

# エンドポイント
@app.post("/api/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """ログイン認証"""
    users = get_blob_service().read_account_csv()

    req_email = (request.email or "").strip()
    req_password = (request.password or "").strip()
    
    for user in users:
        user_email = (user.get("email") or "").strip()
        user_password = (user.get("password") or "").strip()
        if user_email == req_email and user_password == req_password:
            # JWTトークン生成
            payload = {
                "user_id": req_email,
                "exp": datetime.datetime.utcnow() + datetime.timedelta(days=7)
            }
            token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
            return LoginResponse(token=token, user_id=req_email)
    
    raise HTTPException(status_code=401, detail="メールアドレスまたはパスワードが正しくありません")

@app.get("/api/debug/accounts", response_model=List[DebugAccount])
async def debug_accounts():
    """開発用: account.csv の内容を返す（パスワードはマスク）"""
    enabled = (os.getenv("DEBUG_SHOW_ACCOUNTS", "").lower() in ["1", "true", "yes"])
    if not enabled:
        raise HTTPException(status_code=404, detail="Not found")

    users = get_blob_service().read_account_csv()
    masked = []
    for user in users:
        pw = user.get("password", "")
        if not isinstance(pw, str):
            pw = ""
        masked_pw = "*" * max(4, len(pw))
        masked.append({
            "email": user.get("email", ""),
            "password": masked_pw,
        })
    return masked

@app.post("/api/search")
async def search(request: SearchRequest, user_id: str = Depends(verify_token)):
    """ベクトル検索を実行"""
    # クエリをエンベディング
    query_embedding = get_embedding_service().embed_query(request.query)
    
    # 検索実行
    results = get_search_service().vector_search(query_embedding, top_k=request.top_k)

    try:
        print(f"[search] user_id={user_id} top_k={request.top_k} query={request.query}")
        print(f"[search] results={len(results)}")
        for i, r in enumerate(results, start=1):
            print(
                f"[search] #{i} id={r.get('id')} document_name={r.get('document_name')} "
                f"bookmark_title={r.get('bookmark_title')} score={r.get('score')}"
            )
    except Exception as e:
        print(f"[search] log_error={e}")
    
    return {"results": results}

@app.get("/api/document/{doc_id}")
async def get_document(doc_id: str, user_id: str = Depends(verify_token)):
    """ドキュメント詳細を取得"""
    doc = get_search_service().get_document_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="ドキュメントが見つかりません")
    return doc

@app.get("/api/pdf/{doc_id}")
async def get_pdf(doc_id: str, user_id: str = Depends(verify_token)):
    """PDFをBase64で取得"""
    doc = get_search_service().get_document_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="ドキュメントが見つかりません")
    
    pdf_bytes = get_blob_service().download_blob(doc["pdf_blob_path"])
    pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")
    
    return {"pdf_base64": pdf_base64, "filename": f"{doc['bookmark_title']}.pdf"}

@app.get("/api/image/{doc_id}")
async def get_image(doc_id: str, user_id: str = Depends(verify_token)):
    """画像をBase64で取得"""
    doc = get_search_service().get_document_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="ドキュメントが見つかりません")
    
    image_bytes = get_blob_service().download_blob(doc["image_blob_path"])
    image_base64 = base64.b64encode(image_bytes).decode("utf-8")
    
    return {"image_base64": image_base64}

# チャットセッション管理
@app.get("/api/sessions")
async def get_sessions(user_id: str = Depends(verify_token)):
    """ユーザーのチャットセッション一覧を取得"""
    sessions = get_cosmos_service().get_user_sessions(user_id)
    return {"sessions": sessions}

@app.post("/api/sessions")
async def create_session(user_id: str = Depends(verify_token)):
    """新しいチャットセッションを作成"""
    session = get_cosmos_service().create_chat_session(user_id)
    return session

@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, user_id: str = Depends(verify_token)):
    """チャットセッションを取得"""
    session = get_cosmos_service().get_session(session_id, user_id)
    if not session:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    return session

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, user_id: str = Depends(verify_token)):
    """チャットセッションを削除"""
    if get_cosmos_service().delete_session(session_id, user_id):
        return {"message": "セッションを削除しました"}
    raise HTTPException(status_code=404, detail="セッションが見つかりません")

class AddMessageRequest(BaseModel):
    role: str
    content: str
    references: List[dict] = []
    thinking: List[str] = []

@app.post("/api/sessions/{session_id}/messages")
async def add_message(session_id: str, request: AddMessageRequest,
                      user_id: str = Depends(verify_token)):
    """メッセージを追加"""
    message = get_cosmos_service().add_message(
        session_id, user_id, request.role, request.content, 
        request.references, request.thinking
    )
    return message

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

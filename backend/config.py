import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

class Config:
    # Azure AD / Entra ID (public settings for the frontend)
    AZURE_AD_CLIENT_ID = os.getenv("AZURE_AD_CLIENT_ID", "")
    AZURE_AD_TENANT_ID = os.getenv("AZURE_AD_TENANT_ID", "")
    AZURE_AD_REDIRECT_URI = os.getenv("AZURE_AD_REDIRECT_URI", "")
    AZURE_AD_CERT_THUMBPRINT = os.getenv("AZURE_AD_CERT_THUMBPRINT", "")

    # Azure Blob Storage
    AZURE_STORAGE_CONNECTION_STRING = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    AZURE_STORAGE_CONTAINER_NAME = os.getenv("AZURE_STORAGE_CONTAINER_NAME", "rag-documents")
    
    # Azure AI Search
    AZURE_SEARCH_ENDPOINT = os.getenv("AZURE_SEARCH_ENDPOINT")
    AZURE_SEARCH_KEY = os.getenv("AZURE_SEARCH_KEY")
    AZURE_SEARCH_INDEX_NAME = os.getenv("AZURE_SEARCH_INDEX_NAME", "rag-index")
    
    # Azure OpenAI
    AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
    AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")
    AZURE_OPENAI_DEPLOYMENT_NAME = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
    AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")

    # Azure AI Foundry (Azure AI Inference) - Embeddings
    AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT = os.getenv("AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT")
    AZURE_FOUNDRY_EMBEDDINGS_KEY = os.getenv("AZURE_FOUNDRY_EMBEDDINGS_KEY")
    AZURE_FOUNDRY_EMBEDDINGS_MODEL = os.getenv("AZURE_FOUNDRY_EMBEDDINGS_MODEL")
    AZURE_FOUNDRY_EMBEDDINGS_API_VERSION = os.getenv(
        "AZURE_FOUNDRY_EMBEDDINGS_API_VERSION",
        "2024-05-01-preview"
    )
    
    # Cohere
    COHERE_API_KEY = os.getenv("COHERE_API_KEY")
    
    # Azure Cosmos DB
    AZURE_COSMOS_ENDPOINT = os.getenv("AZURE_COSMOS_ENDPOINT")
    AZURE_COSMOS_KEY = os.getenv("AZURE_COSMOS_KEY")
    AZURE_COSMOS_DATABASE_NAME = os.getenv("AZURE_COSMOS_DATABASE_NAME", "rag-db")
    AZURE_COSMOS_CONTAINER_NAME = os.getenv("AZURE_COSMOS_CONTAINER_NAME", "chat-history")
    
    # PDF処理設定
    PDF_INPUT_FOLDER = os.getenv("PDF_INPUT_FOLDER", "../PDF")
    IMAGE_DPI = int(os.getenv("IMAGE_DPI", "200"))

config = Config()

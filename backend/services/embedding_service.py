import base64
import io
from typing import List

import httpx
from PIL import Image

import cohere
from azure.ai.inference import EmbeddingsClient
from azure.core.credentials import AzureKeyCredential

from config import config

class EmbeddingService:
    def __init__(self):
        self.foundry_endpoint = config.AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT
        self.foundry_key = config.AZURE_FOUNDRY_EMBEDDINGS_KEY
        self.foundry_model = config.AZURE_FOUNDRY_EMBEDDINGS_MODEL
        self.foundry_api_version = config.AZURE_FOUNDRY_EMBEDDINGS_API_VERSION

        self.model = "embed-v4.0"

        # Fallback (direct Cohere) if Foundry is not configured
        self.client = None
        if config.COHERE_API_KEY:
            self.client = cohere.ClientV2(config.COHERE_API_KEY)

        self._foundry_text_client = None

        # Base64 になると 4/3 に膨らむので、元画像(PNG)のバイト数は控えめに制限する
        self._max_image_bytes_for_embedding = 7 * 1024 * 1024

    def _shrink_image_bytes_for_embedding(self, image_bytes: bytes) -> bytes:
        if not image_bytes:
            return image_bytes

        if len(image_bytes) <= self._max_image_bytes_for_embedding:
            return image_bytes

        img = Image.open(io.BytesIO(image_bytes))
        img = img.convert("RGB")

        max_attempts = 10
        scale = 1.0
        for _ in range(max_attempts):
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            out = buf.getvalue()
            if len(out) <= self._max_image_bytes_for_embedding:
                return out

            scale *= 0.8
            new_w = max(1, int(img.width * scale))
            new_h = max(1, int(img.height * scale))
            img = img.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)

        raise ValueError(
            f"image is too large for embedding after shrinking: {len(image_bytes)} bytes"
        )

    def _is_foundry_enabled(self) -> bool:
        return bool(self.foundry_endpoint and self.foundry_key and self.foundry_model)

    def _foundry_embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not self._is_foundry_enabled():
            raise ValueError("Azure AI Foundry embeddings client is not configured.")

        # Create client per call to avoid potential thread-safety issues under parallel embedding.
        client = EmbeddingsClient(
            endpoint=self.foundry_endpoint,
            credential=AzureKeyCredential(self.foundry_key)
        )

        response = client.embed(
            input=texts,
            model=self.foundry_model,
        )
        return [[float(x) for x in item.embedding] for item in response.data]

    def _foundry_embed_images(self, image_bytes_list: List[bytes]) -> List[List[float]]:
        base = (self.foundry_endpoint or "").rstrip("/")
        url = f"{base}/images/embeddings"

        params = {}
        if self.foundry_api_version:
            params["api-version"] = self.foundry_api_version

        # Docs: ImageEmbeddingInput expects a data URL string.
        # Convert to PNG and wrap as data:image/png;base64,...
        inputs = []
        for b in image_bytes_list:
            png_bytes = self._shrink_image_bytes_for_embedding(b)
            img = Image.open(io.BytesIO(png_bytes))
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            png_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            inputs.append({"image": f"data:image/png;base64,{png_b64}"})

        payload = {
            "input": inputs,
            "model": self.foundry_model,
        }

        headers = {
            "api-key": self.foundry_key,
            "Content-Type": "application/json",
        }

        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, headers=headers, params=params, json=payload)
            resp.raise_for_status()
            data = resp.json()

        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise ValueError("Unexpected image embeddings response format")

        embeddings: List[List[float]] = []
        for item in data["data"]:
            emb = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(emb, list):
                raise ValueError("Unexpected image embeddings response format")
            embeddings.append([float(x) for x in emb])
        return embeddings
    
    def embed_text(self, text: str) -> list:
        """テキストをエンベディング"""
        if self._is_foundry_enabled():
            return self._foundry_embed_texts([text])[0]

        if not self.client:
            raise ValueError("Embedding provider is not configured. Set Azure Foundry embeddings env vars or COHERE_API_KEY.")

        response = self.client.embed(
            texts=[text],
            model=self.model,
            input_type="search_document",
            embedding_types=["float"]
        )
        return list(response.embeddings.float_[0])
    
    def embed_texts(self, texts: list) -> list:
        """複数テキストをエンベディング"""
        if not texts:
            return []

        if self._is_foundry_enabled():
            return self._foundry_embed_texts(list(texts))

        if not self.client:
            raise ValueError("Embedding provider is not configured. Set Azure Foundry embeddings env vars or COHERE_API_KEY.")
        
        response = self.client.embed(
            texts=texts,
            model=self.model,
            input_type="search_document",
            embedding_types=["float"]
        )
        return [list(e) for e in response.embeddings.float_]
    
    def embed_image(self, image_bytes: bytes) -> list:
        """画像をエンベディング（Cohere Embed 4はマルチモーダル対応）"""
        image_bytes = self._shrink_image_bytes_for_embedding(image_bytes)
        if self._is_foundry_enabled():
            return self._foundry_embed_images([image_bytes])[0]

        image_base64 = base64.b64encode(image_bytes).decode("utf-8")

        if not self.client:
            raise ValueError("Embedding provider is not configured. Set Azure Foundry embeddings env vars or COHERE_API_KEY.")

        response = self.client.embed(
            model=self.model,
            input_type="image",
            embedding_types=["float"],
            images=[f"data:image/jpeg;base64,{image_base64}"]
        )
        return list(response.embeddings.float_[0])
    
    def embed_query(self, query: str) -> list:
        """検索クエリをエンベディング"""
        if self._is_foundry_enabled():
            return self._foundry_embed_texts([query])[0]

        if not self.client:
            raise ValueError("Embedding provider is not configured. Set Azure Foundry embeddings env vars or COHERE_API_KEY.")

        response = self.client.embed(
            texts=[query],
            model=self.model,
            input_type="search_query",
            embedding_types=["float"]
        )
        return list(response.embeddings.float_[0])
    
    def embed_text_and_image(self, text: str, image_bytes: bytes) -> dict:
        """テキストと画像の両方をエンベディング"""
        text_embedding = self.embed_text(text)
        image_embedding = self.embed_image(image_bytes)
        
        return {
            "text_embedding": text_embedding,
            "image_embedding": image_embedding
        }

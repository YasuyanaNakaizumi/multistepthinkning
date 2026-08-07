import base64
import io
import sys
from datetime import datetime

import httpx
from PIL import Image

from azure.core.credentials import AzureKeyCredential
from azure.storage.blob import BlobServiceClient
from azure.search.documents.indexes import SearchIndexClient
from azure.ai.inference import EmbeddingsClient
from azure.cosmos import CosmosClient

from config import config


def _section(title: str):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def _ok(msg: str):
    print(f"[OK] {msg}")


def _ng(msg: str):
    print(f"[NG] {msg}")


def test_blob():
    _section("Azure Blob Storage")
    try:
        if not config.AZURE_STORAGE_CONNECTION_STRING:
            _ng("AZURE_STORAGE_CONNECTION_STRING が未設定")
            return False

        service = BlobServiceClient.from_connection_string(config.AZURE_STORAGE_CONNECTION_STRING)
        container = service.get_container_client(config.AZURE_STORAGE_CONTAINER_NAME)
        props = container.get_container_properties()
        _ok(f"container OK: {props['name']}")
        return True
    except Exception as e:
        _ng(f"blob error: {type(e).__name__}: {e}")
        return False


def test_search_index():
    _section("Azure AI Search")
    try:
        if not config.AZURE_SEARCH_ENDPOINT or not config.AZURE_SEARCH_KEY:
            _ng("AZURE_SEARCH_ENDPOINT / AZURE_SEARCH_KEY が未設定")
            return False

        idx = SearchIndexClient(
            endpoint=config.AZURE_SEARCH_ENDPOINT,
            credential=AzureKeyCredential(config.AZURE_SEARCH_KEY),
        )
        index = idx.get_index(config.AZURE_SEARCH_INDEX_NAME)
        _ok(f"index OK: {index.name}")
        return True
    except Exception as e:
        _ng(f"search error: {type(e).__name__}: {e}")
        return False


def test_foundry_text_embeddings():
    _section("Azure AI Foundry Embeddings (text)")
    try:
        if not (config.AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT and config.AZURE_FOUNDRY_EMBEDDINGS_KEY and config.AZURE_FOUNDRY_EMBEDDINGS_MODEL):
            _ng("AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT / KEY / MODEL が未設定")
            return False

        client = EmbeddingsClient(
            endpoint=config.AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT,
            credential=AzureKeyCredential(config.AZURE_FOUNDRY_EMBEDDINGS_KEY),
        )

        response = client.embed(
            input=["health check"],
            model=config.AZURE_FOUNDRY_EMBEDDINGS_MODEL,
        )

        emb0 = response.data[0].embedding
        _ok(f"text embedding OK: dim={len(emb0)} model={response.model}")
        return True
    except Exception as e:
        _ng(f"foundry text embeddings error: {type(e).__name__}: {e}")
        return False


def test_foundry_image_embeddings():
    _section("Azure AI Foundry Embeddings (image)")
    try:
        if not (config.AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT and config.AZURE_FOUNDRY_EMBEDDINGS_KEY and config.AZURE_FOUNDRY_EMBEDDINGS_MODEL):
            _ng("AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT / KEY / MODEL が未設定")
            return False

        base = config.AZURE_FOUNDRY_EMBEDDINGS_ENDPOINT.rstrip("/")
        url = f"{base}/images/embeddings"

        params = {}
        if config.AZURE_FOUNDRY_EMBEDDINGS_API_VERSION:
            params["api-version"] = config.AZURE_FOUNDRY_EMBEDDINGS_API_VERSION

        # 1x1 PNG
        img = Image.new("RGB", (1, 1), (255, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        # ImageEmbeddingInput expects a data URL string.
        data_url = f"data:image/png;base64,{png_b64}"

        payload = {
            "input": [{"image": data_url}],
            "model": config.AZURE_FOUNDRY_EMBEDDINGS_MODEL,
        }
        headers = {
            "api-key": config.AZURE_FOUNDRY_EMBEDDINGS_KEY,
            "Content-Type": "application/json",
        }

        with httpx.Client(timeout=60.0) as http:
            resp = http.post(url, params=params, headers=headers, json=payload)
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError:
                # Print server error body for quicker troubleshooting (422 etc.)
                print("Response body:")
                print(resp.text)
                raise
            data = resp.json()

        emb0 = data["data"][0]["embedding"]
        _ok(f"image embedding OK: dim={len(emb0)}")
        return True
    except Exception as e:
        _ng(f"foundry image embeddings error: {type(e).__name__}: {e}")
        return False


def test_cosmos():
    _section("Azure Cosmos DB")
    try:
        if not (config.AZURE_COSMOS_ENDPOINT and config.AZURE_COSMOS_KEY):
            _ng("AZURE_COSMOS_ENDPOINT / AZURE_COSMOS_KEY が未設定")
            return False

        client = CosmosClient(config.AZURE_COSMOS_ENDPOINT, credential=config.AZURE_COSMOS_KEY)
        db = client.get_database_client(config.AZURE_COSMOS_DATABASE_NAME)
        db_props = db.read()
        _ok(f"database OK: {db_props['id']}")

        container = db.get_container_client(config.AZURE_COSMOS_CONTAINER_NAME)
        c_props = container.read()
        pk_paths = c_props.get("partitionKey", {}).get("paths", [])
        _ok(f"container OK: {c_props['id']} partitionKey={pk_paths}")
        return True
    except Exception as e:
        _ng(f"cosmos error: {type(e).__name__}: {e}")
        return False


def main():
    print(f"Connection Test: {datetime.now().isoformat(timespec='seconds')}")

    results = {
        "blob": test_blob(),
        "search": test_search_index(),
        "foundry_text": test_foundry_text_embeddings(),
        "foundry_image": test_foundry_image_embeddings(),
        "cosmos": test_cosmos(),
    }

    _section("SUMMARY")
    for k, v in results.items():
        print(f"{k}: {'OK' if v else 'NG'}")

    failed = [k for k, v in results.items() if not v]
    if failed:
        _ng(f"FAILED: {', '.join(failed)}")
        sys.exit(1)

    _ok("ALL PASSED")


if __name__ == "__main__":
    main()

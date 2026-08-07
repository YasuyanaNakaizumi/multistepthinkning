import json
import re
from typing import Any, Dict, Optional

import httpx

from config import config


class LLMService:
    def __init__(self):
        self.endpoint = (config.AZURE_OPENAI_ENDPOINT or "").strip()
        self.api_key = (config.AZURE_OPENAI_KEY or "").strip()
        self.deployment = (config.AZURE_OPENAI_DEPLOYMENT_NAME or "").strip()
        self.api_version = (config.AZURE_OPENAI_API_VERSION or "").strip()

    def _chat_completions_url(self) -> str:
        if not self.endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT is not configured")
        if not self.deployment:
            raise ValueError("AZURE_OPENAI_DEPLOYMENT_NAME is not configured")

        # Accept either base endpoint (https://{resource}.cognitiveservices.azure.com)
        # or a full path like .../openai/responses?api-version=...
        base = self.endpoint
        if "/openai/" in base:
            base = base.split("/openai/", 1)[0]
        base = base.rstrip("/")

        api_version = self.api_version or "2024-02-15-preview"
        return f"{base}/openai/deployments/{self.deployment}/chat/completions?api-version={api_version}"

    def _headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise ValueError("AZURE_OPENAI_KEY is not configured")
        return {
            "api-key": self.api_key,
            "Content-Type": "application/json",
        }

    def generate_text(self, *, system_prompt: str, user_prompt: str, temperature: float = 0.2, max_output_tokens: int = 800) -> str:
        url = self._chat_completions_url()
        payload: Dict[str, Any] = {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_completion_tokens": int(max_output_tokens),
        }

        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                body = resp.text
                raise httpx.HTTPStatusError(
                    f"Azure OpenAI request failed: status={resp.status_code} url={url} body={body}",
                    request=resp.request,
                    response=resp,
                )
            data = resp.json()

        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            msg = choices[0].get("message") if isinstance(choices[0], dict) else None
            if isinstance(msg, dict):
                content = msg.get("content")
                if isinstance(content, str):
                    return content.strip()

        return json.dumps(data, ensure_ascii=False)

    def extract_component_and_tool(self, query: str) -> Dict[str, Optional[str]]:
        """Backward-compatible name: now returns ONLY {component}."""
        q = (query or "").strip()

        system_prompt = (
            "You extract a single structured field from a Japanese user question about construction equipment maintenance/service manuals. "
            "Return ONLY valid JSON with key: component. "
            "Rules: If the query contains any construction equipment component-like term (part/assembly name), you MUST return it as component (do not return null). "
            "If the query contains multiple, choose the most central one. "
            "Only if there is truly no component-like term, return null. "
            "Do not include extra keys.\n"
            "Examples:\n"
            "- query: サプライポンプの外し方は？ -> {\"component\": \"サプライポンプ\"}\n"
            "- query: 油圧ポンプの点検手順は？ -> {\"component\": \"油圧ポンプ\"}\n"
            "- query: どうすればいい？ -> {\"component\": null}"
        )
        user_prompt = (
            "Extract component from the user query.\n"
            f"query: {q}"
        )

        raw = self.generate_text(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.0, max_output_tokens=80)
        try:
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError("non-dict")
            component = obj.get("component")
            if isinstance(component, str) and component.strip():
                return {"component": component.strip()}
            return {"component": None}
        except Exception:
            # Fallback heuristic: pick a likely noun phrase ending with common component suffixes.
            m = re.search(
                r"([\u3040-\u30FF\u4E00-\u9FFF\w\-・]+?(?:ポンプ|バルブ|モータ|モーター|フィルタ|フィルター|シリンダ|シリンダー|ホース|配管|ギヤ|ギア|ベルト|クラッチ|カプラ|カプラー|センサ|センサー|ECU|ユニット|アッセンブリ|ASSY))",
                q,
            )
            if m:
                return {"component": m.group(1)}
            return {"component": None}

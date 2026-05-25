import httpx

from app.config import get_settings


class LLMInterface:
    def __init__(self):
        self.settings = get_settings()
        self.base_url = self.settings.llm_local_base_url.rstrip("/")
        self.model = self.settings.llm_local_model

    async def chat_completion(self, messages: list[dict], temperature: float = 0.2) -> str:
        timeout = httpx.Timeout(timeout=25.0, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            openai_payload = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
            }
            resp = await client.post(f"{self.base_url}/chat/completions", json=openai_payload)
            if resp.status_code != 404:
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]

            native_base = self.base_url
            if native_base.endswith("/v1"):
                native_base = native_base[: -len("/v1")]
            native_payload = {
                "model": self.model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": temperature},
            }
            native_resp = await client.post(f"{native_base}/api/chat", json=native_payload)
            native_resp.raise_for_status()
            native_data = native_resp.json()
            return native_data.get("message", {}).get("content", "")

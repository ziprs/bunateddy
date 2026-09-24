# app/ollama_client.py
import json

import httpx


class OllamaClient:
    def __init__(
        self, base_url: str, model: str, temperature: float | None = None, think: bool | None = None
    ):
        self.base_url = base_url
        self.model = model
        # None = pakai default model di Ollama (0.8 untuk llama3.2)
        self.options = {} if temperature is None else {"temperature": temperature}
        # Mode "thinking" model penalaran (mis. qwen3.5). None = tidak dikirim, default model.
        self.think = think

    def _with_think(self, payload: dict) -> dict:
        if self.think is not None:
            payload["think"] = self.think
        return payload

    def generate(self, system_prompt: str, user_message: str) -> str:
        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/api/generate",
                json=self._with_think({
                    "model": self.model,
                    "system": system_prompt,
                    "prompt": user_message,
                    "stream": False,
                }),
                timeout=60.0,
            )
            response.raise_for_status()
            return response.json()["response"]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload = self._with_think({
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": self.options,
        })
        if tools:
            payload["tools"] = tools

        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=60.0,
            )
            response.raise_for_status()
            return response.json()["message"]

    def chat_stream(self, messages: list[dict]):
        with httpx.Client() as client:
            with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=self._with_think({
                    "model": self.model,
                    "messages": messages,
                    "stream": True,
                    "options": self.options,
                }),
                timeout=60.0,
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    content = chunk.get("message", {}).get("content", "")
                    if content:
                        yield content
                    if chunk.get("done"):
                        break

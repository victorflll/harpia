"""Implementação da porta LLM com a API Chat Completions."""
import json
import os

import httpx
from dotenv import dotenv_values

from checagem.application import AgentUnavailable


class ChatClient:
    def __init__(self, client: httpx.Client):
        self.client = client
        self.models_used: set[str] = set()
        settings = dotenv_values(".env") | os.environ
        self.url = settings.get("CHECAGEM_API_URL") or "https://api.openai.com/v1"
        self.model = settings.get("CHECAGEM_MODELO")
        self.key = settings.get("CHECAGEM_API_KEY")
        if self.url.rstrip("/") == "https://api.openai.com/v1":
            self.key = self.key or settings.get("OPENAI_API_KEY")
            self.model = self.model or "gpt-5-mini"

    @property
    def configured(self) -> bool:
        return bool(self.model and self.key and self.url)

    def complete(self, instructions: str, payload: dict) -> dict:
        if not self.configured:
            raise AgentUnavailable("Configure OPENAI_API_KEY ou as variáveis CHECAGEM_API_* e CHECAGEM_MODELO.")
        options = {}
        if self.url.rstrip("/") == "https://api.openai.com/v1" and self.model == "gpt-5-mini":
            options["reasoning_effort"] = "low"
        try:
            response = self.client.post(
                self.url.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={**options, "model": self.model, "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": instructions},
                                   {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]},
            )
            response.raise_for_status()
            body = response.json()
            if isinstance(body.get("model"), str):
                self.models_used.add(body["model"])
            return json.loads(body["choices"][0]["message"]["content"])
        except httpx.HTTPStatusError as exc:
            raise AgentUnavailable(f"API retornou HTTP {exc.response.status_code}.") from exc
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise AgentUnavailable("Falha de conexão ou resposta inválida da API.") from exc


    def search(self, instructions: str, query: str) -> list[dict]:
        """Busca web da OpenAI (Responses API). Devolve [{url, titulo}]; outros provedores não buscam."""
        if not self.configured or self.url.rstrip("/") != "https://api.openai.com/v1":
            return []
        options = {"reasoning": {"effort": "low"}} if self.model.startswith("gpt-5") else {}
        try:
            response = self.client.post(
                self.url.rstrip("/") + "/responses",
                headers={"Authorization": f"Bearer {self.key}"},
                json={**options, "model": self.model, "tools": [{"type": "web_search"}],
                      "include": ["web_search_call.action.sources"],
                      "instructions": instructions, "input": query},
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AgentUnavailable(f"Busca web retornou HTTP {exc.response.status_code}.") from exc
        except (httpx.RequestError, ValueError) as exc:
            raise AgentUnavailable("Falha de conexão na busca web.") from exc
        if isinstance(body.get("model"), str):
            self.models_used.add(body["model"])
        links = []
        for item in body.get("output") or []:
            if item.get("type") == "message":
                for part in item.get("content") or []:
                    links += [note for note in part.get("annotations") or [] if note.get("type") == "url_citation"]
            elif item.get("type") == "web_search_call":
                links += (item.get("action") or {}).get("sources") or []
        return [{"url": link["url"], "titulo": link.get("title") or link["url"]}
                for link in links if isinstance(link.get("url"), str)]

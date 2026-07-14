import json
import requests
from typing import Optional, List, Dict


def check_ollama_running(base_url: str = "http://localhost:11434") -> bool:
    try:
        r = requests.get(f"{base_url}/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def list_ollama_models(base_url: str = "http://localhost:11434") -> List[str]:
    try:
        r = requests.get(f"{base_url}/api/tags", timeout=3)
        if r.status_code == 200:
            return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        pass
    return []


PROVIDER_LABELS = {
    "auto": "Auto (local first)",
    "ollama": "Ollama (local)",
    "groq": "Groq (free cloud)",
    "anthropic": "Claude (Anthropic)",
    "openai": "GPT (OpenAI)",
    "gemini": "Gemini (Google)",
}


class LLMManager:
    def __init__(self, config: dict):
        self.ollama_url = config.get("ollama_url", "http://localhost:11434")
        self.ollama_model = config.get("ollama_model", "llama3.2:3b")
        self.groq_api_key = config.get("groq_api_key", "")
        self.groq_model = config.get("groq_model", "llama-3.1-70b-versatile")
        self.anthropic_api_key = config.get("anthropic_api_key", "")
        self.anthropic_model = config.get("anthropic_model", "claude-3-5-sonnet-latest")
        self.openai_api_key = config.get("openai_api_key", "")
        self.openai_model = config.get("openai_model", "gpt-4o-mini")
        self.gemini_api_key = config.get("gemini_api_key", "")
        self.gemini_model = config.get("gemini_model", "gemini-1.5-flash")
        self.provider = config.get("provider", "auto")
        self.temperature = config.get("temperature", 0.3)
        self.instructions = config.get("instructions", "")

        # token accounting
        self.last_usage = {"prompt": 0, "completion": 0}
        self.total_tokens = 0
        self._mode: Optional[str] = None

    # ── mode / status ────────────────────────────────────────────────────────
    def _has_key(self, p: str) -> bool:
        return bool(getattr(self, f"{p}_api_key", ""))

    def _detect_mode(self) -> str:
        p = self.provider
        if p and p != "auto":
            if p == "ollama":
                return "ollama" if check_ollama_running(self.ollama_url) else "none"
            return p if self._has_key(p) else "none"
        # auto: local first, then any configured cloud
        if check_ollama_running(self.ollama_url) and list_ollama_models(self.ollama_url):
            return "ollama"
        for cand in ("groq", "anthropic", "openai", "gemini"):
            if self._has_key(cand):
                return cand
        return "none"

    @property
    def mode(self) -> str:
        if self._mode is None:
            self._mode = self._detect_mode()
        return self._mode

    def _model_for(self, mode: str) -> str:
        return {
            "ollama": self.ollama_model, "groq": self.groq_model,
            "anthropic": self.anthropic_model, "openai": self.openai_model,
            "gemini": self.gemini_model,
        }.get(mode, "")

    def get_status(self) -> Dict:
        self._mode = self._detect_mode()
        return {"mode": self._mode, "model": self._model_for(self._mode),
                "available": self._mode != "none"}

    # ── public chat ───────────────────────────────────────────────────────────
    def generate(self, prompt: str, system: str = None) -> str:
        if self.instructions:
            system = f"{self.instructions}\n\n{system}" if system else self.instructions
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self.chat(messages)

    def chat(self, messages: List[Dict]) -> str:
        m = self.mode
        if m == "ollama":
            return self._chat_ollama(messages)
        if m == "groq":
            return self._chat_openai_like(messages, "https://api.groq.com/openai/v1/chat/completions",
                                          self.groq_api_key, self.groq_model)
        if m == "openai":
            return self._chat_openai_like(messages, "https://api.openai.com/v1/chat/completions",
                                          self.openai_api_key, self.openai_model)
        if m == "anthropic":
            return self._chat_anthropic(messages)
        if m == "gemini":
            return self._chat_gemini(messages)
        raise RuntimeError(
            "No LLM available. Start Ollama, or add an API key (Groq/Claude/GPT/Gemini) in Settings.")

    def chat_stream(self, messages: List[Dict], on_token) -> str:
        """Stream tokens via on_token(str). Live for Ollama; one-shot for cloud providers."""
        if self.mode == "ollama":
            return self._stream_ollama(messages, on_token)
        full = self.chat(messages)   # cloud providers: emit whole answer at once
        on_token(full)
        return full

    def _stream_ollama(self, messages, on_token) -> str:
        payload = {"model": self.ollama_model, "messages": messages, "stream": True,
                   "options": {"temperature": self.temperature}}
        full = ""
        with requests.post(f"{self.ollama_url}/api/chat", json=payload, stream=True, timeout=600) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                tok = d.get("message", {}).get("content", "")
                if tok:
                    full += tok
                    on_token(tok)
                if d.get("done"):
                    self._record(d.get("prompt_eval_count", 0), d.get("eval_count", 0))
        return full

    # ── token accounting helper ────────────────────────────────────────────────
    def _record(self, prompt_t: int, completion_t: int):
        self.last_usage = {"prompt": int(prompt_t or 0), "completion": int(completion_t or 0)}
        self.total_tokens += self.last_usage["prompt"] + self.last_usage["completion"]

    @staticmethod
    def _approx_tokens(text: str) -> int:
        return max(1, int(len(text) / 4))

    # ── providers ───────────────────────────────────────────────────────────────
    def _chat_ollama(self, messages):
        r = requests.post(f"{self.ollama_url}/api/chat",
                          json={"model": self.ollama_model, "messages": messages, "stream": False,
                                "options": {"temperature": self.temperature}},
                          timeout=600)
        r.raise_for_status()
        d = r.json()
        self._record(d.get("prompt_eval_count", 0), d.get("eval_count", 0))
        return d["message"]["content"]

    def _chat_openai_like(self, messages, url, key, model):
        r = requests.post(url, headers={"Authorization": f"Bearer {key}"},
                          json={"model": model, "messages": messages,
                                "temperature": self.temperature, "max_tokens": 4096},
                          timeout=180)
        if r.status_code != 200:
            raise RuntimeError(f"{model}: {r.status_code} {r.text[:200]}")
        d = r.json()
        u = d.get("usage", {})
        self._record(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
        return d["choices"][0]["message"]["content"]

    def _chat_anthropic(self, messages):
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        conv = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
        body = {"model": self.anthropic_model, "max_tokens": 4096,
                "temperature": self.temperature, "messages": conv}
        if system:
            body["system"] = system
        r = requests.post("https://api.anthropic.com/v1/messages",
                          headers={"x-api-key": self.anthropic_api_key,
                                   "anthropic-version": "2023-06-01",
                                   "content-type": "application/json"},
                          json=body, timeout=180)
        if r.status_code != 200:
            raise RuntimeError(f"Claude: {r.status_code} {r.text[:200]}")
        d = r.json()
        u = d.get("usage", {})
        self._record(u.get("input_tokens", 0), u.get("output_tokens", 0))
        return "".join(blk.get("text", "") for blk in d.get("content", []))

    def _chat_gemini(self, messages):
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = []
        for m in messages:
            if m["role"] == "system":
                continue
            contents.append({"role": "user" if m["role"] == "user" else "model",
                             "parts": [{"text": m["content"]}]})
        body = {"contents": contents,
                "generationConfig": {"temperature": self.temperature, "maxOutputTokens": 4096}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.gemini_model}:generateContent?key={self.gemini_api_key}")
        r = requests.post(url, json=body, timeout=180)
        if r.status_code != 200:
            raise RuntimeError(f"Gemini: {r.status_code} {r.text[:200]}")
        d = r.json()
        um = d.get("usageMetadata", {})
        self._record(um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0))
        cands = d.get("candidates", [])
        if not cands:
            return "(no response)"
        return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))

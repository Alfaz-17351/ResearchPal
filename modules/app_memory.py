"""Lightweight app memory so answers improve over time.

Stores two things in data/app_memory.json:
  - notes : facts/preferences the user saves
  - qa    : past chat questions + answers (learned automatically)

Relevant items are retrieved by keyword overlap and injected into the prompt.
Pure-offline, no embeddings, fast.
"""

import os
import json
import time
import re

_STOP = set("the a an of to in and or for on with is are be this that as by at from it its "
            "what how why when which who does do can could would should will paper papers study".split())


def _tokens(text: str):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP and len(w) > 2}


class AppMemory:
    def __init__(self, path: str):
        self.path = path
        self.data = {"notes": [], "qa": []}
        self._load()

    def _load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, encoding="utf-8") as f:
                    self.data = json.load(f)
            self.data.setdefault("notes", [])
            self.data.setdefault("qa", [])
        except Exception:
            self.data = {"notes": [], "qa": []}

    def _save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"memory save error: {e}")

    # ── add ────────────────────────────────────────────────────────────────
    def add_note(self, text: str):
        text = (text or "").strip()
        if text:
            self.data["notes"].append({"text": text, "ts": time.time()})
            self._save()

    def add_qa(self, question: str, answer: str):
        q = (question or "").strip()
        a = (answer or "").strip()
        if not q or not a or a.startswith("💡") or a.startswith("⚠"):
            return
        self.data["qa"].append({"q": q, "a": a[:1200], "ts": time.time()})
        # keep last 200 Q&A
        self.data["qa"] = self.data["qa"][-200:]
        self._save()

    def delete_note(self, idx: int):
        if 0 <= idx < len(self.data["notes"]):
            self.data["notes"].pop(idx)
            self._save()

    def clear_qa(self):
        self.data["qa"] = []
        self._save()

    def notes(self):
        return self.data["notes"]

    # ── retrieve ─────────────────────────────────────────────────────────────
    def recall(self, query: str, max_notes: int = 4, max_qa: int = 3) -> str:
        qt = _tokens(query)
        if not qt:
            return ""

        def score(text):
            return len(qt & _tokens(text))

        notes = sorted(self.data["notes"], key=lambda n: score(n["text"]), reverse=True)
        notes = [n for n in notes if score(n["text"]) > 0][:max_notes]

        qas = sorted(self.data["qa"], key=lambda x: score(x["q"] + " " + x["a"]), reverse=True)
        qas = [x for x in qas if score(x["q"] + " " + x["a"]) > 0][:max_qa]

        blocks = []
        if notes:
            blocks.append("Saved notes from the user:\n" + "\n".join(f"- {n['text']}" for n in notes))
        if qas:
            blocks.append("Relevant earlier answers (for consistency, verify against current sources):\n"
                          + "\n".join(f"Q: {x['q']}\nA: {x['a'][:400]}" for x in qas))
        return "\n\n".join(blocks)

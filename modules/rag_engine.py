import hashlib
import re
from typing import List, Dict, Tuple, Optional

import requests
import chromadb

try:
    from flashrank import Ranker, RerankRequest
    _FLASHRANK = True
except Exception:
    _FLASHRANK = False


class OllamaEmbedder:
    """Embeddings via Ollama (nomic-embed-text). No torch / sentence-transformers."""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "nomic-embed-text"):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        # Try batch endpoint first (newer Ollama)
        try:
            r = requests.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model, "input": texts},
                timeout=300,
            )
            if r.status_code == 200:
                data = r.json()
                if "embeddings" in data:
                    return data["embeddings"]
        except Exception:
            pass

        # Fallback: per-text legacy endpoint
        out = []
        for t in texts:
            r = requests.post(
                f"{self.base_url}/api/embeddings",
                json={"model": self.model, "prompt": t},
                timeout=120,
            )
            r.raise_for_status()
            out.append(r.json()["embedding"])
        return out

    def embed_one(self, text: str) -> List[float]:
        return self.embed([text])[0]


class RAGEngine:
    def __init__(self, config, db_path: str, ollama_url: str = "http://localhost:11434",
                 cache_dir: str = None):
        cfg = config if isinstance(config, dict) else {}
        self.top_k = cfg.get("top_k", 5)
        self.embedder = OllamaEmbedder(
            base_url=ollama_url,
            model=cfg.get("embed_model", "nomic-embed-text"),
        )
        self.cache_dir = cache_dir
        self._ranker = None

        self.client = chromadb.PersistentClient(path=db_path)
        # We supply our own embeddings, so no embedding_function needed.
        self.collection = self.client.get_or_create_collection(
            name="papers",
            metadata={"hnsw:space": "cosine"},
        )

    # ── FlashRank cross-encoder (optional, 3 MB CPU model) ─────────────────────
    def _get_ranker(self):
        if not _FLASHRANK:
            return None
        if self._ranker is None:
            try:
                self._ranker = Ranker(cache_dir=self.cache_dir) if self.cache_dir else Ranker()
            except Exception as e:
                print(f"FlashRank init failed: {e}")
                self._ranker = False
        return self._ranker or None

    # ── HYDE: hypothetical answer to improve retrieval ─────────────────────────
    def _hyde(self, question: str, llm) -> str:
        try:
            hypo = llm.generate(
                f"Write a short, factual paragraph that would answer this research question, "
                f"as if from a scientific paper. 3-4 sentences.\n\nQuestion: {question}",
                system="You generate concise hypothetical answer passages for retrieval.")
            return hypo.strip()
        except Exception:
            return ""

    def add_documents(self, documents: List[Dict], source: str) -> int:
        if not documents:
            return 0

        texts = [d["text"] for d in documents]
        embeddings = self.embedder.embed(texts)

        ids, metas = [], []
        for i, d in enumerate(documents):
            ids.append(hashlib.md5(f"{source}_{i}_{d.get('chunk_id', i)}".encode()).hexdigest())
            metas.append(
                {
                    "source": d.get("source", source),
                    "page": str(d.get("page", 1)),
                    "title": d.get("title", source),
                    "authors": d.get("authors", ""),
                }
            )

        batch = 100
        for i in range(0, len(texts), batch):
            self.collection.upsert(
                ids=ids[i : i + batch],
                documents=texts[i : i + batch],
                embeddings=embeddings[i : i + batch],
                metadatas=metas[i : i + batch],
            )
        return len(documents)

    def remove_document(self, source: str):
        try:
            res = self.collection.get(where={"source": source})
            if res["ids"]:
                self.collection.delete(ids=res["ids"])
        except Exception as e:
            print(f"Remove error for {source}: {e}")

    def document_exists(self, source: str) -> bool:
        try:
            res = self.collection.get(where={"source": source}, limit=1)
            return len(res["ids"]) > 0
        except Exception:
            return False

    def count(self) -> int:
        try:
            return self.collection.count()
        except Exception:
            return 0

    # ── index health (auto-heal stale embedding dimension) ─────────────────────
    def _probe_dim(self):
        try:
            return len(self.embedder.embed_one("probe"))
        except Exception:
            return None

    def collection_dim(self):
        try:
            r = self.collection.get(include=["embeddings"], limit=1)
            embs = r.get("embeddings") or []
            if len(embs) and embs[0] is not None:
                return len(embs[0])
        except Exception:
            pass
        return None

    def is_stale(self) -> bool:
        """True if the stored index dimension differs from the current embedder."""
        if self.count() == 0:
            return False
        cd = self.collection_dim()
        pd = self._probe_dim()
        return bool(cd and pd and cd != pd)

    def reset_collection(self):
        try:
            self.client.delete_collection("papers")
        except Exception:
            pass
        self.collection = self.client.get_or_create_collection(
            name="papers", metadata={"hnsw:space": "cosine"})

    def search(
        self,
        query: str,
        filter_sources: Optional[List[str]] = None,
        top_k: int = 5,
        rerank: bool = True,
        query_for_rerank: str = None,
        use_flashrank: bool = False,
    ) -> List[Dict]:
        total = self.collection.count()
        if total == 0:
            return []

        q_emb = self.embedder.embed_one(query)

        where = None
        if filter_sources:
            where = (
                {"source": filter_sources[0]}
                if len(filter_sources) == 1
                else {"source": {"$in": filter_sources}}
            )

        # Over-fetch then re-rank (hybrid: vector score + keyword overlap)
        fetch_n = min(top_k * 3 if rerank else top_k, total)
        try:
            res = self.collection.query(
                query_embeddings=[q_emb],
                n_results=fetch_n,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            print(f"Search error: {e}")
            return []

        sources = []
        if res["documents"] and res["documents"][0]:
            for i in range(len(res["documents"][0])):
                doc = res["documents"][0][i]
                sources.append(
                    {
                        "excerpt": doc[:500],
                        "full": doc,
                        "source": res["metadatas"][0][i].get("source", ""),
                        "page": res["metadatas"][0][i].get("page", "1"),
                        "title": res["metadatas"][0][i].get("title", ""),
                        "vscore": round(1 - res["distances"][0][i], 3),
                    }
                )

        rerank_q = query_for_rerank or query

        ranker = self._get_ranker() if (use_flashrank and rerank) else None
        if ranker and sources:
            try:
                req = RerankRequest(query=rerank_q,
                                    passages=[{"id": i, "text": s["full"]} for i, s in enumerate(sources)])
                ranked = ranker.rerank(req)
                scores = {r["id"]: float(r["score"]) for r in ranked}
                for i, s in enumerate(sources):
                    s["rscore"] = scores.get(i, 0.0)
                sources.sort(key=lambda s: s.get("rscore", 0.0), reverse=True)
            except Exception as e:
                print(f"FlashRank rerank failed, falling back: {e}")
                ranker = None

        if rerank and not ranker and sources:
            q_terms = {w for w in re.findall(r"[a-z0-9]+", rerank_q.lower()) if len(w) > 2}

            def combined(s):
                doc_terms = set(re.findall(r"[a-z0-9]+", s["full"].lower()))
                overlap = len(q_terms & doc_terms) / (len(q_terms) or 1)
                return 0.75 * s["vscore"] + 0.25 * overlap

            sources.sort(key=combined, reverse=True)

        for s in sources:
            s["score"] = s.pop("vscore")
            s.pop("full", None)
        return sources[:top_k]

    def retrieve(self, question, filter_sources=None, deep_read=False,
                 llm=None, hyde=False, use_flashrank=False):
        k = min(self.top_k * 2, 12) if deep_read else self.top_k
        search_q = question
        if hyde and llm:
            hypo = self._hyde(question, llm)
            if hypo:
                search_q = f"{question}\n{hypo}"
        return self.search(search_q, filter_sources=filter_sources, top_k=k,
                           query_for_rerank=question, use_flashrank=use_flashrank)

    def build_messages(self, question, sources, instructions=None, memory_context="",
                       history=None, exemplars=""):
        context = "\n\n---\n\n".join(
            f"[From: {s['source']}, Page {s['page']}]\n{s['excerpt']}" for s in sources
        )
        system = instructions or (
            "You are a scientific research assistant analyzing academic papers. "
            "Answer based solely on the provided excerpts. Cite sources as [Source: filename, Page X]. "
            "Do not invent facts. Be precise and academic in tone."
        )
        if exemplars:
            system = f"{system}\n\n{exemplars}"
        msgs = [{"role": "system", "content": system}]
        # conversational memory: include recent turns so follow-ups resolve
        for h in (history or [])[-6:]:
            role = h.get("role")
            if role in ("user", "assistant") and h.get("content"):
                msgs.append({"role": role, "content": str(h["content"])[:1500]})
        mem = f"\n\n# Saved memory (use only if relevant, verify against excerpts):\n{memory_context}" if memory_context else ""
        msgs.append({"role": "user", "content": (
            f"# Paper excerpts:\n\n{context}{mem}\n\n"
            f"# Question: {question}\n\n"
            "Answer using only the excerpts above, with [Source: filename, Page X] citations. "
            "If the excerpts do not answer it, say so.")})
        return msgs, context

    def query(
        self,
        question: str,
        filter_sources: Optional[List[str]] = None,
        llm_manager=None,
        instructions: Optional[str] = None,
        memory_context: str = "",
        self_refine: bool = False,
        deep_read: bool = False,
        history: Optional[List[Dict]] = None,
    ) -> Tuple[str, List[Dict]]:
        sources = self.retrieve(question, filter_sources, deep_read)
        if not sources:
            return ("The provided papers do not contain content relevant to this question. "
                    "Add papers or rephrase.", [])

        msgs, context = self.build_messages(question, sources, instructions, memory_context, history)
        response = llm_manager.chat(msgs)

        if self_refine:
            response = self._refine(llm_manager, question, context, response, msgs[0]["content"])
        return response, sources

    def _refine(self, llm_manager, question, context, draft, system) -> str:
        """One self-critique pass: fix unsupported claims, missing citations, tone."""
        try:
            critique_prompt = (
                f"# Paper excerpts:\n{context}\n\n"
                f"# Question:\n{question}\n\n"
                f"# Draft answer:\n{draft}\n\n"
                "Revise the draft answer. Requirements: (1) remove or correct any statement not "
                "supported by the excerpts; (2) ensure every claim has a [Source: filename, Page X] "
                "citation; (3) if something is not in the excerpts, state that instead of guessing; "
                "(4) keep an academic, formal tone. Output ONLY the improved answer."
            )
            improved = llm_manager.chat(
                [{"role": "system", "content": system},
                 {"role": "user", "content": critique_prompt}]
            )
            return improved.strip() or draft
        except Exception:
            return draft

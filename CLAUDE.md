# ResearchPal — project context for Claude Code

Native Windows desktop AI research assistant (offline + online). Read this before editing.

## Stack
- **UI:** CustomTkinter (native window) + `tkinter.ttk.Treeview` (Library table). Entry: `desktop_app.py`.
- **LLM:** Ollama local (default `llama3.2:3b`) + Groq/Claude/OpenAI/Gemini via REST. `modules/llm_manager.py`.
- **Embeddings:** Ollama `nomic-embed-text` (NO torch/sentence-transformers — kept out on purpose).
- **Vector store:** ChromaDB 1.5 (Rust backend `chromadb_rust_bindings`).
- **Packaging:** PyInstaller onedir → `dist\ResearchPal\`. Build via `build.bat`.

## Hardware target
NVIDIA GTX 1650, **4 GB VRAM**. Keep models small (`llama3.2:3b` fits; `8b` spills to CPU). Stay lightweight — no heavy ML deps.

## Build / run / deploy
- Test fast (no build): `venv\Scripts\pythonw.exe desktop_app.py`
- Rebuild exe: `build.bat`  (full PyInstaller flag set lives there)
- Deploy to live install `Z:\ResearchPal`: `sync_install.bat`
- Make installer + portable zip: `package.bat` → `release\`
- New dep MUST be added to `requirements.txt` AND `build.bat` (`--collect-all` / `--hidden-import`) or the frozen exe breaks. Lazy imports (`fpdf`, `groq`, `docx`, `pytesseract`) especially need `--hidden-import`.

## Data (next to exe, never overwritten by updates)
`data\papers, chroma_db, exports, history.db, tags.json, app_memory.json, highlights.json, instructions.txt, meta_cache.json, theme_active.json`

## Hard rules
- **No Sci-Hub / paywall bypass / proxy rotation** (copyright). Legal DOI fetch only (`paper_fetcher.fetch_by_doi`).
- New AI features = **opt-in toggles** in Settings (config `answer.*` / `retrieval.*`).
- Verify changes headlessly when possible (import + build the page) before rebuilding the exe.
- Bump `VERSION` + add a `CHANGELOG.md` entry per change.

## Module map
See UPDATING.md "Project map".

## Caveman note
The user prefers terse "caveman" replies for chat, but **code/commits/docs in normal English**.
The user is a researcher, not a coder — explain steps simply and give GUI/one-click paths.

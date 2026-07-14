# ResearchPal — Changelog

All notable changes, from first prototype to v1.0.0. Dates: 2026-06-04 (built in one session).

---

## [1.0.0] — Final · Zotero-style library, tagging, installer
**Library redesign (Zotero-like)**
- Native sortable multi-column table: **Title · Authors · Year · Tags** (click headers to sort)
- Live **search box** (title/author)
- **Detail pane** on selection: title, authors, year, type, size + actions (Read, Tables, Open file, Remove)
- Automatic **metadata extraction** (title/authors/year) cached to `meta_cache.json`

**Tagging system**
- Add/remove tags per document (detail pane); tags stored in `tags.json`
- **Tag-filter bar**: clickable chips with counts; multi-select = intersection (AND), like Zotero

**Distribution**
- Windows **installer** (`ResearchPal_Setup_v1.0.0.exe`, per-user, no admin)
- **Portable ZIP** (`ResearchPal_Portable_v1.0.0.zip`)
- Installation guide, user manual, this changelog, update workflow

**Design:** Minimalism/Swiss styling (via ui-ux-pro-max), recommended Indigo accent.

---

## [0.8.0] — Heavy retrieval features + eye-friendly themes
- **HYDE** retrieval (hypothetical-answer embedding) — toggle
- **FlashRank** cross-encoder reranking (3 MB CPU model) — toggle
- **OCR** for scanned PDFs via Tesseract (graceful if not installed) — toggle
- **10 eye-friendly accent colors** (Blue/Teal/Emerald/Indigo/Violet/Rose/Amber/Sepia/Slate/Cyan) generated as custom themes

## [0.7.0] — Streaming, conversation, more formats
- **Streaming responses** (live token-by-token for Ollama)
- **Conversational memory** — follow-up questions use prior turns
- **Multi-format ingest**: PDF, Word (.docx), .txt, .md, .html, .csv
- **Semantic chunking** (paragraph/heading-aware) replacing fixed windows
- Colored chat roles, file-type icons (UI polish)

## [0.6.0] — Multi-provider + monitoring
- **Multi-AI providers**: Ollama, Groq, **Claude, GPT, Gemini** (REST, no SDK bloat) + token accounting
- **Live stats strip**: CPU / RAM / GPU / VRAM / token counter
- **Reranking** (hybrid vector + keyword) and **Deep Read** mode
- **Storage folder** settings (data + cache, restart-applied)
- **Custom DOI resolver** field (institutional/library OpenURL)

## [0.5.0] — Reading aids, memory, instructions
- **Line-based PDF highlighting** + 5 highlight colors (persisted)
- **Instruction set** (editable): paper-reading method, academic/formal tone, anti-hallucination rules
- **App memory**: saved notes + auto-learned chat Q&A injected into answers
- **Self-refine** answers (AI critiques itself)
- **Legal DOI fetch** (Unpaywall / OpenAlex / Crossref / Europe PMC)
- (Sci-Hub integration declined — copyright)

## [0.4.0] — Reader, exports, references
- **Add Files** with count/confirm dialog
- **PDF Reader** (render pages, highlight → Ask AI)
- **Table extraction → Excel** (per PDF)
- **Excel comparison table** export
- **BibTeX / RIS** export + `.bib`/`.ris` import (incl. Zotero attachments)

## [0.3.0] — Folders, help, themes
- **Add Folder** (recursive PDF import)
- **Help / FAQ tab** + instant offline in-chat answers
- **Light / Dark / System** toggle + accent colour
- **Word comparison table** export

## [0.2.0] — Native desktop rewrite
- Rebuilt from Streamlit into a **native CustomTkinter app** (fixed the browser/session bug)
- **Embeddings moved to Ollama** (`nomic-embed-text`) → dropped torch/sentence-transformers
- Packaged to a standalone **.exe** (PyInstaller)
- Auto-starts Ollama; 6 tabs: Library, Chat, Fetch, Batch, Export, Settings

## [0.1.0] — Prototype
- Streamlit web app: Ollama LLM, ChromaDB RAG, PubMed/arXiv/bioRxiv fetch, batch analysis, Word/PDF export
- Deprecated (session-state bug + browser dependency)

# ResearchPal — User Manual (v1.0.0)

A private AI research assistant: read papers, ask questions across them, summarise in bulk, and export — offline or online.

The left sidebar switches between pages. The bottom strip shows live **CPU / RAM / GPU / token** usage. The sidebar badge shows the active AI (green = ready).

---

## 📚 Library
Your document collection — works like a reference manager.

- **Add Files** — pick any number of documents (PDF, Word, .txt, .md, .html, .csv); confirm which to import.
- **Add Folder** — import every supported file in a folder (and subfolders).
- **Import** — load references from a Zotero/EndNote `.bib` or `.ris` export (pulls attached PDFs too).
- **Table** — sortable columns: Title, Authors, Year, Tags. Click a header to sort.
- **Search** (top-right) — filter by title or author.
- **Tag-filter bar** — click tag chips to show only matching documents (multiple tags = must have all).
- **Detail pane** (right, when a row is selected) — metadata + **Read**, **Tables→Excel**, **Open file**, **Remove**.

### Tagging
Select a document → type a tag in the detail pane → Enter. Remove a tag by clicking its `tag ✕` chip. Tags drive the filter bar.

---

## 📖 PDF Reader
Read a PDF inside the app and ask about specific text.

- Pick a paper → **Open**. Navigate with **◀ ▶**, zoom **➕ ➖**.
- **Drag down the page** to highlight whole lines. Pick a **colour** first (Yellow/Green/Pink/Blue/Orange) — highlights are saved and reappear next time.
- Highlighted text fills the box → type a question → **Ask AI**, or **Send to Chat** to ask across the whole library.
- **Tables→Excel** extracts tables from the open PDF.

---

## 💬 Chat
Ask questions across your whole library. Answers stream live and cite the source paper + page.

- Follow-up questions remember the conversation ("why does that matter?").
- App-usage questions (e.g. "how do I export?") are answered instantly offline.
- **Save / Load** chat sessions. **Clear** to start fresh.

---

## 🔍 Fetch Papers
Find and download open-access papers.

- Type a topic, tick **PubMed / arXiv / bioRxiv**, **Search**. Click **Add** to import a PDF, or **Download all OA**.
- **By DOI** — paste a DOI to fetch its open-access PDF (via Unpaywall/OpenAlex/Crossref/Europe PMC). Paywalled DOIs return metadata only.

---

## 📊 Batch Analysis
Process many papers at once.

1. Tick papers (or **Select all**).
2. Choose a type: Comprehensive Summary · PICO · Theme Analysis · Research Gaps · Comparison Matrix · Literature Review (AI).
3. **Run Analysis**. Results appear on the right; go to **Export** to save.

---

## 📝 Export
Turn results into documents.

- **What**: Batch results, Chat transcript, or all paper summaries.
- **Format**: Word (.docx), PDF, **Word Comparison Table**, **Excel Table (.xlsx)**, **BibTeX (.bib)**, **RIS (.ris)**.
- Set citation style (APA/Vancouver/Harvard/IEEE), title, author, institution → **Generate**. The Exports folder opens automatically.

---

## 🧠 Memory
Make answers better over time.

- Save facts/preferences ("My thesis is on silk fibroin wound dressings", "always use SI units"). They inform future answers.
- The app also learns from your chats automatically. Clear learned Q&A any time.

---

## ⚙️ Settings
- **Provider** — Ollama / Groq / Claude / GPT / Gemini (+ per-provider key & model). *Auto* = local first.
- **Answer Quality** — toggles: Self-refine, Use memory, Learn from chats, Deep read, **HYDE**, **FlashRank**, **OCR**.
- **Instruction set** — edit how the AI reads/reasons/writes (academic tone, no hallucination). Reset to default any time.
- **Appearance** — Light/Dark/System + **10 accent colours** (Amber/Sepia are easiest on the eyes).
- **PubMed** — your email, optional API key, custom DOI resolver.
- **Storage Folders** — choose where data + cache live (restart to apply).

> Quality vs speed: turn on Self-refine + Deep read + HYDE + FlashRank for the best answers (slower). On a 4 GB GPU, keep the chat model at `llama3.2:3b`.

---

## Where your data lives
Next to the app, in `data\`: `papers` (your files), `chroma_db` (search index), `exports` (output), `history.db` (chats), `tags.json`, `app_memory.json`, `highlights.json`, `instructions.txt`. Everything stays on your computer.

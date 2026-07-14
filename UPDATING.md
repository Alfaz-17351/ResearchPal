# Updating ResearchPal with Claude Code

This is the workflow to keep improving the app. The **source project** lives at
`Z:\Claude\ResearchPal`. The **installed app** lives at `Z:\ResearchPal` (and on other
machines, wherever it was installed).

---

## The update loop (3 steps)

1. **Open Claude Code** in the source folder:
   ```
   cd Z:\Claude\ResearchPal
   claude
   ```
2. **Describe the change** in plain language, e.g.:
   - "Add an Excel export button to the Batch tab."
   - "The reader highlight colour isn't saving — fix it."
   - "Add a citation-graph view of related papers."
   Claude edits the right files, tests them, and rebuilds.
3. **Deploy**: Claude runs `build.bat` then `sync_install.bat` (updates `Z:\ResearchPal`),
   or `package.bat` to produce a new installer + portable ZIP in `release\`.

That's it. Claude already knows the architecture from **CLAUDE.md** (read automatically).

---

## Manual commands (if doing it yourself)

| Action | Command |
|---|---|
| Rebuild the .exe | `build.bat` |
| Deploy to `Z:\ResearchPal` | `sync_install.bat` |
| Make installer + portable ZIP | `package.bat` → see `release\` |
| Run from source (no build) | `venv\Scripts\pythonw.exe desktop_app.py` |

Running from source is the fastest way to test a change — no 3-minute rebuild.

---

## Project map (what to edit)

```
desktop_app.py            Main app: window, pages, all UI + wiring
modules/
  llm_manager.py          AI providers (Ollama/Groq/Claude/GPT/Gemini), streaming, tokens
  rag_engine.py           Embeddings + ChromaDB + rerank + HYDE + FlashRank
  pdf_processor.py        Multi-format extract + semantic chunking + OCR
  paper_fetcher.py        PubMed/arXiv/bioRxiv + DOI (Unpaywall/OpenAlex/Crossref/EuropePMC)
  summarizer.py           Summary / PICO / themes / gaps / matrix / literature review
  exporter.py             Word / PDF / Excel / comparison-table export
  references.py           BibTeX / RIS export + import
  table_extractor.py      PDF tables → Excel
  tags_store.py           Tags + metadata cache (Library)
  app_memory.py           Saved notes + learned Q&A
  instructions.py         Editable system prompt (tone, anti-hallucination)
  sysmon.py               CPU/RAM/GPU stats
  history_manager.py      Saved chat sessions (SQLite)
  faq.py                  Built-in offline help answers
config.json               Default settings shipped with the app
```

## Conventions for changes
- **Bump the version** in `VERSION` and add an entry to `CHANGELOG.md`.
- New Python dependency → add to `requirements.txt` **and** to the `build.bat` PyInstaller
  flags (`--collect-all <pkg>` and/or `--hidden-import <pkg>`), or the frozen .exe will miss it.
- Keep it **lightweight** (this app targets a 4 GB-VRAM GPU). Avoid torch-class deps.
- New AI features should be **opt-in toggles** in Settings so they don't slow everyone down.
- Do **not** add Sci-Hub / paywall-bypass / proxy-rotation (copyright). Use the legal DOI fetch.

## Releasing an update
1. `package.bat` → `release\ResearchPal_Setup_v<X>.exe` + `release\ResearchPal_Portable_v<X>.zip`
2. Share those two files. Users run the new setup (installs over the old) or unzip the portable.
3. User data (papers, tags, memory) is preserved — it lives in the `data\` folder, untouched by updates.

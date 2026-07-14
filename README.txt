============================================================
  ResearchPal — Local AI Research Assistant
  Native desktop app. Works offline (Ollama) + online (fetch papers, Groq).
============================================================

HOW TO OPEN
-----------
Double-click:  ResearchPal.exe   (inside the ResearchPal folder)
Or use the "ResearchPal" shortcut on your Desktop.

First launch takes ~10 seconds (loading the AI engine). The app
auto-starts Ollama for you — no terminal needed.


THE 6 TABS
----------
📚 Library        Upload up to 50 PDFs at once. They are indexed for
                  search. Delete any paper with the trash button.

💬 Chat           Ask questions across ALL your papers. Answers cite
                  the source paper + page. Save / load chat sessions.

🔍 Fetch Papers   Search PubMed, arXiv, bioRxiv. Download open-access
                  PDFs straight into your library with one click.

📊 Batch Analysis Select papers + an analysis type, click Run:
                    - Comprehensive Summary
                    - PICO Extraction (Population/Intervention/etc.)
                    - Theme Analysis
                    - Research Gaps
                    - Comparison Matrix
                    - Literature Review (AI writes a cited review)

📝 Export         Save results as Word (.docx) or PDF with a title
                  page and references (APA / Vancouver / Harvard / IEEE).
                  Opens the Exports folder when done.

⚙️ Settings       Switch AI model, set temperature, add a free Groq
                  cloud key, set your PubMed email, tune retrieval.


SPEED TIP (important for your GPU — GTX 1650, 4 GB)
---------------------------------------------------
Default model is llama3.2:3b — it fits fully in your GPU = FAST.
For deeper single-paper analysis you can switch to llama3.1:8b in
Settings (higher quality, slower). When online, add a free Groq key
in Settings for the fastest + highest quality (70B cloud model).


WHERE YOUR DATA LIVES
---------------------
Everything stays on your PC, next to ResearchPal.exe:
   data\papers      your PDF files
   data\chroma_db   the search index
   data\exports     generated Word/PDF documents
   data\history.db  saved chat sessions
   config.json      your settings

AI models (4.7 GB) live at:  Z:\Claude\ollama_models


OFFLINE vs ONLINE
-----------------
Offline:  Chat, Batch Analysis, Export, reading your library (Ollama).
Online:   Fetch Papers (PubMed/arXiv/bioRxiv) + optional Groq AI.


TROUBLESHOOTING
---------------
"No LLM" badge?      Open Ollama once (Start menu), then reopen the app.
Model not listed?    Settings -> Refresh models.
Slow answers?        Use llama3.2:3b (Settings) or add a Groq key.
PDF won't download?   It may be paywalled — only open-access PDFs work.
============================================================

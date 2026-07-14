# ResearchPal — Installation Guide (v1.0.0)

ResearchPal is a private, offline-capable AI research assistant for reading and synthesising papers. Windows 10/11, 64-bit.

There are **two ways to install**. Pick one.

---

## Option A — Installer (recommended)

1. Run **`ResearchPal_Setup_v1.0.0.exe`**.
2. Accept the prompts (installs per-user — **no admin needed**). Tick *Create a Desktop shortcut*.
3. Launch from the **Desktop** or Start Menu shortcut.

Installs to `%LOCALAPPDATA%\Programs\ResearchPal`. Uninstall any time via *Settings → Apps* or the Start-Menu *Uninstall* entry.

## Option B — Portable (no install)

1. Unzip **`ResearchPal_Portable_v1.0.0.zip`** anywhere (e.g. a USB drive or `D:\ResearchPal`).
2. Double-click **`ResearchPal.exe`** inside the folder.

Everything (app + your data) stays in that folder. Delete the folder to remove it.

> First launch takes ~10–15 seconds (loading the AI engine). This is normal.

---

## Make the AI work

ResearchPal needs an AI engine. Choose **offline**, **online**, or both.

### Offline AI (private, free) — Ollama
1. Install **Ollama**: https://ollama.ai → download → install.
2. Open a terminal (Command Prompt) and pull the models:
   ```
   ollama pull llama3.2:3b
   ollama pull nomic-embed-text
   ```
   - `llama3.2:3b` (~2 GB) — the chat model (fast on most GPUs/CPUs)
   - `nomic-embed-text` (~275 MB) — required for search/RAG
   - Optional, higher quality: `ollama pull llama3.1:8b`
3. Start ResearchPal — it auto-detects Ollama. The sidebar badge turns **green**.

> **Storing models elsewhere (e.g. a big drive):** set a Windows environment variable
> `OLLAMA_MODELS = D:\path\to\models` before pulling, then restart Ollama.

### Online AI (no big download) — free API key
No Ollama? Add a key in **Settings → Cloud AI Providers**:
- **Groq** (free): https://console.groq.com — then set *Default provider* = Groq.
- Or **Gemini** (free tier): https://aistudio.google.com
- Or paid **Claude** / **OpenAI** keys.

---

## Optional extras

| Feature | Needs | Where |
|---|---|---|
| OCR for **scanned** PDFs | Tesseract — https://github.com/UB-Mannheim/tesseract/wiki | enable in Settings → OCR |
| Sharper retrieval (**FlashRank**) | nothing (downloads a 3 MB model once, online) | Settings → FlashRank |

---

## System requirements
- Windows 10/11 64-bit, ~1 GB free disk for the app (more for models).
- Any modern CPU works. An NVIDIA GPU speeds up Ollama (4 GB VRAM → use `llama3.2:3b`).
- Internet only needed for: fetching papers, cloud AI, first FlashRank model download.

## Troubleshooting
| Problem | Fix |
|---|---|
| Sidebar says **"No LLM"** | Install Ollama + pull models, or add a Groq key in Settings |
| Answers slow | Use `llama3.2:3b`, or add a Groq key (online) |
| App won't open | First launch is slow (~15 s). If it still fails, run the portable `ResearchPal.exe` from a folder you can write to |
| Scanned PDF gives no text | Install Tesseract, enable OCR in Settings |

See **USER_MANUAL.md** for how to use every feature.

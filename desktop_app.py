"""ResearchPal — Local AI Research Assistant (Native Desktop App)

No browser, no localhost. Native window via CustomTkinter.
LLM + embeddings run through Ollama; Groq cloud fallback when online.
"""

import os
import re
import sys
import json
import time
import threading
import subprocess
from pathlib import Path

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
import fitz

# ── Paths (works both as script and as PyInstaller .exe) ──────────────────────

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        # Running as bundled exe — data lives next to the exe
        return Path(sys.executable).parent
    return Path(__file__).parent


BASE_DIR = _base_dir()
CONFIG_FILE = BASE_DIR / "config.json"


def _resolve_dirs():
    """Honour user-configured data/cache folders (Settings) at startup."""
    data = BASE_DIR / "data"
    cache = None
    try:
        if CONFIG_FILE.exists():
            c = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            p = c.get("paths", {})
            if p.get("data_dir") and str(p["data_dir"]).strip():
                data = Path(p["data_dir"])
            if p.get("cache_dir") and str(p["cache_dir"]).strip():
                cache = Path(p["cache_dir"])
    except Exception:
        pass
    return data, (cache if cache else data / "chroma_db")


DATA_DIR, CACHE_DIR = _resolve_dirs()
PAPERS_DIR = DATA_DIR / "papers"
EXPORTS_DIR = DATA_DIR / "exports"
CHROMA_PATH = str(CACHE_DIR)
DB_PATH = str(DATA_DIR / "history.db")
INSTRUCTIONS_FILE = str(DATA_DIR / "instructions.txt")
MEMORY_FILE = str(DATA_DIR / "app_memory.json")
HILITE_FILE = str(DATA_DIR / "highlights.json")
TAGS_FILE = str(DATA_DIR / "tags.json")
METACACHE_FILE = str(DATA_DIR / "meta_cache.json")
EXEMPLARS_FILE = str(DATA_DIR / "exemplars.json")

HILITE_COLORS = {
    "Yellow": "#ffe082", "Green": "#a5d6a7", "Pink": "#f48fb1",
    "Blue": "#90caf9", "Orange": "#ffcc80",
}

for d in (DATA_DIR, PAPERS_DIR, EXPORTS_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)


def iter_library(sort_mtime: bool = False):
    """All supported documents in the library (pdf/docx/txt/md/html/csv)."""
    files = [p for p in PAPERS_DIR.iterdir()
             if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
    if sort_mtime:
        return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)
    return sorted(files, key=lambda p: p.name.lower())

# Make local modules importable when frozen
sys.path.insert(0, str(BASE_DIR))

from modules.llm_manager import LLMManager, check_ollama_running, list_ollama_models
from modules.pdf_processor import PDFProcessor, SUPPORTED_EXTS
from modules.paper_fetcher import PaperFetcher
from modules.rag_engine import RAGEngine
from modules.summarizer import Summarizer
from modules.exporter import Exporter
from modules.history_manager import HistoryManager
from modules.faq import FAQ_ENTRIES, match_faq
from modules.table_extractor import extract_to_xlsx
from modules import references as refs
from modules.instructions import load_instructions, save_instructions, DEFAULT_INSTRUCTIONS
from modules.app_memory import AppMemory
from modules.exemplars import ExemplarStore
from modules.llm_manager import PROVIDER_LABELS
from modules import sysmon
from modules.tags_store import TagStore

# ── Config ────────────────────────────────────────────────────────────────────

DEFAULT_CONFIG = {
    "llm": {
        "provider": "auto",
        "ollama_model": "llama3.2:3b",
        "ollama_url": "http://localhost:11434",
        "groq_api_key": "",
        "groq_model": "llama-3.1-70b-versatile",
        "anthropic_api_key": "",
        "anthropic_model": "claude-3-5-sonnet-latest",
        "openai_api_key": "",
        "openai_model": "gpt-4o-mini",
        "gemini_api_key": "",
        "gemini_model": "gemini-2.5-flash",
        "temperature": 0.3,
    },
    "retrieval": {"chunk_size": 1000, "chunk_overlap": 200, "top_k": 5,
                  "embed_model": "nomic-embed-text", "ocr": False},
    "pubmed": {"email": "researcher@example.com", "api_key": "", "custom_resolver": ""},
    "ui": {"appearance": "dark", "accent": "Blue"},
    "answer": {"self_refine": False, "use_memory": True, "learn_from_chat": True,
               "deep_read": False, "hyde": False, "flashrank": False},
    "paths": {"data_dir": "", "cache_dir": ""},
}

# Eye-friendly accent palette: name -> (base, hover). Muted/balanced for low eye strain.
ACCENT_PALETTE = {
    "Blue":      ("#1f6aa5", "#155a8a"),
    "Teal":      ("#0d8a7d", "#0b7065"),
    "Emerald":   ("#2f8f5b", "#27744a"),
    "Indigo":    ("#5161c4", "#4250a8"),
    "Violet":    ("#7c5cbf", "#6849a6"),
    "Rose":      ("#b5546e", "#9a445c"),
    "Amber":     ("#b3791f", "#956318"),
    "Sepia":     ("#8a6d3b", "#705531"),
    "Slate":     ("#5b6b7b", "#4a5764"),
    "Cyan":      ("#0e7d96", "#0b647a"),
}


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE) as f:
                cfg = json.load(f)
            for k, v in DEFAULT_CONFIG.items():
                cfg.setdefault(k, v)
                if isinstance(v, dict):
                    for kk, vv in v.items():
                        cfg[k].setdefault(kk, vv)
            return cfg
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


# ── Ollama auto-start (so the app is one-click) ───────────────────────────────

def find_ollama_exe():
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Ollama" / "ollama.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Ollama" / "ollama.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def ensure_ollama_running(url: str, model_dir: str) -> bool:
    if check_ollama_running(url):
        return True
    exe = find_ollama_exe()
    if not exe:
        return False
    env = os.environ.copy()
    if model_dir:
        env["OLLAMA_MODELS"] = model_dir
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    try:
        subprocess.Popen([exe, "serve"], env=env, creationflags=flags)
    except Exception:
        return False
    for _ in range(20):
        time.sleep(1)
        if check_ollama_running(url):
            return True
    return False


# ── Appearance ────────────────────────────────────────────────────────────────

ACCENT = "#1f6aa5"
GREEN = "#2e7d32"
RED = "#c62828"
ORANGE = "#e65100"
CARD = "#2b2b2b"


def _apply_theme(cfg):
    """Apply appearance + a custom accent colour by generating a CTk theme."""
    global ACCENT
    import customtkinter as _ctk
    ui = cfg.get("ui", {})
    _ctk.set_appearance_mode(ui.get("appearance", "dark"))
    accent_name = ui.get("accent", "Blue")
    base, hover = ACCENT_PALETTE.get(accent_name, ACCENT_PALETTE["Blue"])
    ACCENT = base
    try:
        base_json = os.path.join(os.path.dirname(_ctk.__file__), "assets", "themes", "blue.json")
        with open(base_json, encoding="utf-8") as f:
            theme = json.load(f)
        widgets = ["CTkButton", "CTkSegmentedButton", "CTkProgressBar", "CTkSlider",
                   "CTkSwitch", "CTkOptionMenu", "CTkComboBox", "CTkCheckBox",
                   "CTkRadioButton", "CTkScrollbar"]
        for w in widgets:
            d = theme.get(w, {})
            for k in ("fg_color", "progress_color", "button_color", "selected_color"):
                if k in d:
                    d[k] = [base, base]
            for k in ("hover_color", "button_hover_color", "selected_hover_color"):
                if k in d:
                    d[k] = [hover, hover]
        out = os.path.join(str(DATA_DIR), "theme_active.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(theme, f)
        _ctk.set_default_color_theme(out)
    except Exception as e:
        print(f"theme gen failed: {e}")
        _ctk.set_default_color_theme("blue")


_boot_cfg = load_config()
_apply_theme(_boot_cfg)


# ══════════════════════════════════════════════════════════════════════════════
# MAIN APP
# ══════════════════════════════════════════════════════════════════════════════
class ResearchPal(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ResearchPal — Local AI Research Assistant")
        self.geometry("1240x820")
        self.minsize(1040, 680)

        self.config_data = load_config()
        self.chat_messages = []        # [{role, content, sources}]
        self._streaming = False
        self.chat_scope = None         # None = whole library; else list of filenames
        self.reader_find_term = ""
        self.search_results = []
        self.analysis_results = []
        self.review_text = ""
        self.batch_vars = {}           # paper name -> BooleanVar

        # PDF reader state
        self.reader_doc = None
        self.reader_pno = 0
        self.reader_zoom = 1.6
        self.reader_imgtk = None
        self.reader_band_id = None
        self.reader_drag_start = None
        self.reader_path = None
        self.reader_lines = []          # [{bbox:(x0,y0,x1,y1) in PDF pts, text}]
        self.reader_color = "#ffe082"   # current highlight colour
        self.reader_highlights = self._load_highlights()

        # Managers (lazy)
        self._llm = None
        self._rag = None
        self._proc = None
        self._fetcher = None
        self._summarizer = None
        self._exporter = None
        self._history = None
        self._memory = None
        self._tags = None

        # Library (Zotero-like) state
        self.lib_selected_tags = set()
        self.lib_sort = ("title", False)   # (column, descending)
        self.lib_query = ""
        self.lib_selected_file = None

        self._build_layout()
        self.show_page("Library")

        # Start Ollama in background so first action works
        threading.Thread(target=self._boot_ollama, daemon=True).start()

    # ── Managers ──────────────────────────────────────────────────────────────
    @property
    def llm(self):
        if self._llm is None:
            self._llm = LLMManager(self.config_data["llm"])
            self._llm.instructions = load_instructions(INSTRUCTIONS_FILE)
        return self._llm

    @property
    def memory(self):
        if self._memory is None:
            self._memory = AppMemory(MEMORY_FILE)
        return self._memory

    @property
    def tags(self):
        if self._tags is None:
            self._tags = TagStore(TAGS_FILE, METACACHE_FILE)
        return self._tags

    @property
    def exemplars(self):
        if getattr(self, "_exemplars", None) is None:
            self._exemplars = ExemplarStore(EXEMPLARS_FILE)
        return self._exemplars

    @property
    def rag(self):
        if self._rag is None:
            self._rag = RAGEngine(
                self.config_data["retrieval"],
                CHROMA_PATH,
                ollama_url=self.config_data["llm"]["ollama_url"],
                cache_dir=str(DATA_DIR / "flashrank"),
            )
        return self._rag

    @property
    def proc(self):
        if self._proc is None:
            self._proc = PDFProcessor(self.config_data["retrieval"])
        return self._proc

    @property
    def fetcher(self):
        if self._fetcher is None:
            self._fetcher = PaperFetcher(self.config_data["pubmed"])
        return self._fetcher

    @property
    def summarizer(self):
        if self._summarizer is None:
            self._summarizer = Summarizer(self.llm)
        return self._summarizer

    @property
    def exporter(self):
        if self._exporter is None:
            self._exporter = Exporter(str(EXPORTS_DIR))
        return self._exporter

    @property
    def history(self):
        if self._history is None:
            self._history = HistoryManager(DB_PATH)
        return self._history

    def _reload_managers(self):
        self._llm = None
        self._rag = None
        self._proc = None
        self._fetcher = None
        self._summarizer = None
        self._exporter = None

    # ── Async helper (run work off the UI thread) ──────────────────────────────
    def run_async(self, fn, on_done=None, on_error=None):
        def worker():
            try:
                result = fn()
                if on_done:
                    self.after(0, lambda: on_done(result))
            except Exception as e:
                msg = str(e)
                if on_error:
                    self.after(0, lambda: on_error(msg))
                else:
                    self.after(0, lambda: self.set_status(f"Error: {msg}", RED))
        threading.Thread(target=worker, daemon=True).start()

    # ── Layout ──────────────────────────────────────────────────────────────────
    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self.sidebar = ctk.CTkFrame(self, width=220, corner_radius=0)
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.sidebar.grid_rowconfigure(11, weight=1)

        ctk.CTkLabel(self.sidebar, text="🔬 ResearchPal", font=ctk.CTkFont(size=21, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(22, 2)
        )
        ctk.CTkLabel(self.sidebar, text="Local AI Research Assistant", font=ctk.CTkFont(size=11),
                     text_color="gray").grid(row=1, column=0, padx=20, pady=(0, 16))

        self.nav_buttons = {}
        pages = [
            ("Library", "📚   Library"),
            ("Reader", "📖   PDF Reader"),
            ("Chat", "💬   Chat"),
            ("Fetch", "🔍   Fetch Papers"),
            ("Batch", "📊   Batch Analysis"),
            ("Export", "📝   Export"),
            ("Memory", "🧠   Memory"),
            ("Help", "❓   Help / FAQ"),
            ("Settings", "⚙️   Settings"),
        ]
        for i, (key, label) in enumerate(pages, start=2):
            b = ctk.CTkButton(
                self.sidebar, text=label, anchor="w", height=40, corner_radius=8,
                font=ctk.CTkFont(size=14),
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray75", "gray25"),
                command=lambda k=key: self.show_page(k),
            )
            b.grid(row=i, column=0, padx=12, pady=3, sticky="ew")
            self.nav_buttons[key] = b

        # Appearance switch (Light / Dark / System)
        appear = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        appear.grid(row=12, column=0, padx=14, pady=(6, 2), sticky="ew")
        ctk.CTkLabel(appear, text="Appearance", font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w")
        self.appearance_seg = ctk.CTkSegmentedButton(
            appear, values=["Light", "Dark", "System"],
            command=self._on_appearance_change, font=ctk.CTkFont(size=11),
        )
        self.appearance_seg.set(self.config_data.get("ui", {}).get("appearance", "dark").capitalize())
        self.appearance_seg.pack(fill="x", pady=(2, 4))

        # LLM status badge
        self.status_badge = ctk.CTkLabel(
            self.sidebar, text="● connecting…", font=ctk.CTkFont(size=12, weight="bold"),
            text_color="gray",
        )
        self.status_badge.grid(row=13, column=0, padx=20, pady=(6, 2), sticky="w")

        self.papers_badge = ctk.CTkLabel(self.sidebar, text="0 papers in library",
                                         font=ctk.CTkFont(size=11), text_color="gray")
        self.papers_badge.grid(row=14, column=0, padx=20, pady=(0, 16), sticky="w")

        # Main content area
        self.content = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        # Status bar + live stats strip
        statusrow = ctk.CTkFrame(self, fg_color="transparent")
        statusrow.grid(row=1, column=1, sticky="ew", padx=16, pady=(0, 6))
        statusrow.grid_columnconfigure(0, weight=1)
        self.statusbar = ctk.CTkLabel(statusrow, text="Ready", anchor="w",
                                      font=ctk.CTkFont(size=12), height=26)
        self.statusbar.grid(row=0, column=0, sticky="ew")
        self.stats_label = ctk.CTkLabel(statusrow, text="", anchor="e",
                                        font=ctk.CTkFont(size=11, family="Consolas"), text_color="gray")
        self.stats_label.grid(row=0, column=1, sticky="e")

        self.pages = {}
        sysmon.prime()
        self._tick_stats()

    def set_status(self, text, color=None):
        self.statusbar.configure(text=text, text_color=color or ("gray10", "gray90"))

    def _on_appearance_change(self, value):
        ctk.set_appearance_mode(value.lower())
        self.config_data.setdefault("ui", {})["appearance"] = value.lower()
        save_config(self.config_data)

    def _tick_stats(self):
        # compute snapshot off the UI thread (nvidia-smi spawns a process)
        def work():
            s = sysmon.snapshot()
            self.after(0, lambda: self._render_stats(s))
        threading.Thread(target=work, daemon=True).start()
        self.after(2500, self._tick_stats)

    def _render_stats(self, s):
        parts = []
        if s.get("cpu") is not None:
            parts.append(f"CPU {s['cpu']:4.0f}%")
        if s.get("ram") is not None:
            parts.append(f"RAM {s['ram']:4.0f}%")
        if s.get("gpu") is not None:
            vram = ""
            if s.get("vram_total"):
                vram = f" {s['vram_used']:.0f}/{s['vram_total']:.0f}MB"
            parts.append(f"GPU {s['gpu']:3.0f}%{vram}")
        if self._llm is not None:
            lu = self._llm.last_usage
            parts.append(f"tok {self._llm.total_tokens:,}↑{lu['prompt']}↓{lu['completion']}")
        try:
            self.stats_label.configure(text="   ".join(parts))
        except Exception:
            pass

    def show_page(self, key):
        for k, b in self.nav_buttons.items():
            b.configure(fg_color=ACCENT if k == key else "transparent")
        for p in self.pages.values():
            p.grid_forget()
        if key not in self.pages:
            builder = getattr(self, f"_page_{key.lower()}")
            self.pages[key] = builder()
        self.pages[key].grid(row=0, column=0, sticky="nsew")
        # Refresh dynamic pages
        if key == "Library":
            self.refresh_library()
        elif key == "Reader":
            self.refresh_reader_list()
        elif key == "Batch":
            self.refresh_batch_list()
        elif key == "Memory":
            self._render_memory()
        elif key == "Settings":
            self.refresh_settings_models()
        self._update_badges()

    def _update_badges(self):
        n = len(iter_library())
        self.papers_badge.configure(text=f"{n} paper{'s' if n != 1 else ''} in library")

    # ── Boot ─────────────────────────────────────────────────────────────────────
    def _boot_ollama(self):
        url = self.config_data["llm"]["ollama_url"]
        model_dir = os.environ.get("OLLAMA_MODELS", "")
        self.after(0, lambda: self.set_status("Starting Ollama engine…", ORANGE))
        ok = ensure_ollama_running(url, model_dir)
        self.after(0, self._refresh_status_badge)
        if ok:
            self.after(0, lambda: self.set_status("Ollama ready.", GREEN))
            # Auto-heal a stale index (e.g. embeddings dimension changed)
            try:
                if self.rag.is_stale():
                    self.after(0, self.reindex_library)
            except Exception as e:
                print(f"stale-check: {e}")
        else:
            self.after(0, lambda: self.set_status(
                "Ollama not running — start it, or add a Groq key in Settings.", RED))

    def reindex_library(self):
        """Rebuild the vector index from all library documents (background)."""
        self.set_status("Rebuilding search index (one-time, ~1 min)…", ORANGE)

        def work():
            self.rag.reset_collection()
            n = 0
            for p in iter_library():
                try:
                    self.rag.add_documents(self.proc.process_file(str(p)), p.name)
                    n += 1
                except Exception as e:
                    print(f"reindex {p.name}: {e}")
            return n

        def done(n):
            self.set_status(f"✓ Search index rebuilt — {n} document(s). Chat is ready.", GREEN)

        self.run_async(work, done, on_error=lambda e: self.set_status(f"Reindex error: {e}", RED))

    def train_from_library(self, n=50):
        """Generate N grounded Q&A exemplars from indexed papers (in-context 'training')."""
        if getattr(self, "_training", False):
            self.set_status("Training already running…", ORANGE)
            return
        self._training = True
        self.set_status(f"Training: generating ~{n} Q&A from your papers (runs in background)…", ORANGE)

        def work():
            import random
            got = self.rag.collection.get(include=["documents", "metadatas"], limit=6000)
            docs = got.get("documents") or []
            metas = got.get("metadatas") or []
            if not docs:
                raise RuntimeError("No indexed papers yet. Add papers / wait for ingest.")
            idxs = random.sample(range(len(docs)), min(n, len(docs)))
            style = ExemplarStore.format_for_prompt(self.exemplars.recall("methods results findings", k=3))
            sysprompt = load_instructions(INSTRUCTIONS_FILE)
            made = 0
            for j, i in enumerate(idxs):
                chunk = (docs[i] or "")[:1500]
                meta = metas[i] or {}
                src = meta.get("source", "paper")
                pg = meta.get("page", "?")
                prompt = (f"{style}\n\nUsing ONLY the excerpt below from '{src}', write ONE insightful "
                          f"question a researcher would ask, then a high-quality answer in the SAME style "
                          f"as the examples (direct, precise, cite as [Source: {src}, Page {pg}], honest). "
                          f"Respond EXACTLY as:\nQ: <question>\nA: <answer>\n\nExcerpt:\n{chunk}")
                try:
                    out = self.llm.generate(prompt, system=sysprompt)
                    m = re.search(r"Q:\s*(.+?)\s*A:\s*(.+)", out, re.S)
                    if m and len(m.group(2).strip()) > 40:
                        self.exemplars.add(m.group(1).strip(), m.group(2).strip(), tags=[src])
                        made += 1
                except Exception as e:
                    print(f"train item: {e}")
                if (j + 1) % 5 == 0:
                    self.after(0, lambda j=j: self.set_status(
                        f"Training… {j + 1}/{len(idxs)} ({self.exemplars.count()} exemplars)", ORANGE))
            return made

        def done(made):
            self._training = False
            self._render_memory()
            self.set_status(f"✓ Training done — added {made} exemplars (total {self.exemplars.count()}). "
                            "Chat answers will now follow these examples.", GREEN)

        def err(e):
            self._training = False
            self.set_status(f"Training error: {e}", RED)

        self.run_async(work, done, err)

    def _refresh_status_badge(self):
        def work():
            return self.llm.get_status()
        def done(status):
            mode = status["mode"]
            labels = {"ollama": ("Ollama", "#4caf50"), "groq": ("Groq", "#42a5f5"),
                      "anthropic": ("Claude", "#d98a5b"), "openai": ("GPT", "#10a37f"),
                      "gemini": ("Gemini", "#4285f4")}
            if mode in labels:
                name, col = labels[mode]
                self.status_badge.configure(text=f"● {name}: {status['model']}", text_color=col)
            else:
                self.status_badge.configure(text="● No LLM (Settings)", text_color="#ef5350")
        self.run_async(work, done, on_error=lambda e: self.status_badge.configure(
            text="● LLM error", text_color="#ef5350"))

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: LIBRARY
    # ═════════════════════════════════════════════════════════════════════════════
    def _setup_tree_style(self):
        mode = ctk.get_appearance_mode()
        dark = mode == "Dark"
        bg = "#242424" if dark else "#fbfbfb"
        fg = "#e6e6e6" if dark else "#1a1a1a"
        sel = ACCENT
        head_bg = "#2f2f2f" if dark else "#ececec"
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("RP.Treeview", background=bg, fieldbackground=bg, foreground=fg,
                        rowheight=30, borderwidth=0, font=("Segoe UI", 11))
        style.configure("RP.Treeview.Heading", background=head_bg, foreground=fg,
                        relief="flat", font=("Segoe UI Semibold", 11), padding=6)
        style.map("RP.Treeview", background=[("selected", sel)], foreground=[("selected", "#ffffff")])
        style.map("RP.Treeview.Heading", background=[("active", sel)])

    def _page_library(self):
        self._setup_tree_style()
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)

        # Header: title + search + actions
        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 6))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(header, text="Library", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, sticky="w")
        self.lib_search = ctk.CTkEntry(header, placeholder_text="Search title or author…", height=34, width=260)
        self.lib_search.grid(row=0, column=1, sticky="e", padx=8)
        self.lib_search.bind("<KeyRelease>", lambda e: self._lib_on_search())
        btns = ctk.CTkFrame(header, fg_color="transparent")
        btns.grid(row=0, column=2, sticky="e")
        ctk.CTkButton(btns, text="Add Files", command=self.upload_pdfs, height=34, width=96,
                      font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=3)
        ctk.CTkButton(btns, text="Add Folder", command=self.add_folder, height=34, width=96,
                      fg_color="gray30", hover_color="gray40").pack(side="left", padx=3)
        ctk.CTkButton(btns, text="Import", command=self.import_references, height=34, width=72,
                      fg_color="gray30", hover_color="gray40").pack(side="left", padx=3)

        self.lib_progress = ctk.CTkProgressBar(page)
        self.lib_progress.set(0)
        self.lib_progress.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 4))
        self.lib_progress.grid_remove()

        # Tag filter bar
        self.tagbar = ctk.CTkScrollableFrame(page, orientation="horizontal", height=46,
                                             label_text="Filter by tag")
        self.tagbar.grid(row=2, column=0, sticky="ew", padx=24, pady=(2, 6))

        # Main: table (left) + detail (right)
        main = ctk.CTkFrame(page, fg_color="transparent")
        main.grid(row=3, column=0, sticky="nsew", padx=24, pady=(0, 16))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(0, weight=1)

        tree_wrap = ctk.CTkFrame(main, corner_radius=8)
        tree_wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)
        self.lib_tree = ttk.Treeview(tree_wrap, columns=("authors", "year", "tags"),
                                     show="tree headings", style="RP.Treeview", selectmode="extended")
        self.lib_tree.heading("#0", text="Title", command=lambda: self._lib_sort_by("title"))
        self.lib_tree.heading("authors", text="Authors", command=lambda: self._lib_sort_by("authors"))
        self.lib_tree.heading("year", text="Year", command=lambda: self._lib_sort_by("year"))
        self.lib_tree.heading("tags", text="Tags", command=lambda: self._lib_sort_by("tags"))
        self.lib_tree.column("#0", width=360, minwidth=200, stretch=True)
        self.lib_tree.column("authors", width=140, anchor="w")
        self.lib_tree.column("year", width=54, anchor="center", stretch=False)
        self.lib_tree.column("tags", width=180, anchor="w")
        self.lib_tree.grid(row=0, column=0, sticky="nsew")
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.lib_tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self.lib_tree.configure(yscrollcommand=vsb.set)
        self.lib_tree.bind("<<TreeviewSelect>>", lambda e: self._on_lib_select())
        self.lib_tree.bind("<Double-1>", lambda e: self._lib_open_selected())
        # keyboard shortcuts (Acrobat/file-manager style)
        self.lib_tree.bind("<Control-a>", self._lib_select_all)
        self.lib_tree.bind("<Control-A>", self._lib_select_all)
        self.lib_tree.bind("<Delete>", lambda e: self._lib_delete_selected())
        self.lib_tree.bind("<Return>", lambda e: self._lib_open_selected())
        self.lib_tree.bind("<Control-f>", lambda e: (self.lib_search.focus_set(), "break")[1])
        self.lib_tree.bind("<Control-F>", lambda e: (self.lib_search.focus_set(), "break")[1])

        self._lib_build_detail(main)
        return page

    def _lib_build_detail(self, parent):
        d = ctk.CTkFrame(parent, width=320, corner_radius=8)
        d.grid(row=0, column=1, sticky="nsew")
        d.grid_propagate(False)
        d.grid_columnconfigure(0, weight=1)
        self.detail_title = ctk.CTkLabel(d, text="Select a document", font=ctk.CTkFont(size=15, weight="bold"),
                                         wraplength=290, justify="left", anchor="w")
        self.detail_title.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 4))
        self.detail_meta = ctk.CTkLabel(d, text="", font=ctk.CTkFont(size=12), text_color="gray",
                                        wraplength=290, justify="left", anchor="w")
        self.detail_meta.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        ctk.CTkLabel(d, text="TAGS", font=ctk.CTkFont(size=11, weight="bold"), text_color="gray").grid(
            row=2, column=0, sticky="w", padx=14)
        self.detail_tags = ctk.CTkFrame(d, fg_color="transparent")
        self.detail_tags.grid(row=3, column=0, sticky="ew", padx=10, pady=(2, 6))
        addrow = ctk.CTkFrame(d, fg_color="transparent")
        addrow.grid(row=4, column=0, sticky="ew", padx=10, pady=(0, 10))
        addrow.grid_columnconfigure(0, weight=1)
        self.detail_tag_entry = ctk.CTkEntry(addrow, placeholder_text="add tag + Enter", height=30)
        self.detail_tag_entry.grid(row=0, column=0, sticky="ew", padx=(4, 4))
        self.detail_tag_entry.bind("<Return>", lambda e: self._lib_add_tag_current())
        ctk.CTkButton(addrow, text="＋", width=34, height=30,
                      command=self._lib_add_tag_current).grid(row=0, column=1)

        acts = ctk.CTkFrame(d, fg_color="transparent")
        acts.grid(row=6, column=0, sticky="ew", padx=10, pady=(8, 12))
        acts.grid_columnconfigure((0, 1), weight=1)
        self.detail_read_btn = ctk.CTkButton(acts, text="📖 Read", command=self._lib_open_selected, height=32)
        self.detail_read_btn.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        ctk.CTkButton(acts, text="📑 Tables", fg_color="gray30", hover_color="gray40", height=32,
                      command=self._lib_tables_selected).grid(row=0, column=1, sticky="ew", padx=3, pady=3)
        ctk.CTkButton(acts, text="📂 Open file", fg_color="gray30", hover_color="gray40", height=32,
                      command=self._lib_openfile_selected).grid(row=1, column=0, sticky="ew", padx=3, pady=3)
        ctk.CTkButton(acts, text="🗑 Remove", fg_color=RED, hover_color="#8e0000", height=32,
                      command=self._lib_delete_selected).grid(row=1, column=1, sticky="ew", padx=3, pady=3)
        d.grid_rowconfigure(5, weight=1)

    def upload_pdfs(self):
        files = filedialog.askopenfilenames(
            title="Select documents (PDF, Word, text, markdown, HTML, CSV) — choose any number",
            filetypes=[("Documents", "*.pdf *.docx *.txt *.md *.markdown *.html *.htm *.csv"),
                       ("PDF", "*.pdf"), ("Word", "*.docx"), ("All files", "*.*")])
        if files:
            self._confirm_files(list(files))

    def _confirm_files(self, files):
        """Show chosen files with checkboxes + count, let user pick how many to import."""
        win = ctk.CTkToplevel(self)
        win.title("Confirm import")
        win.geometry("560x520")
        win.transient(self)
        win.after(50, win.lift)

        head = ctk.CTkLabel(win, text=f"{len(files)} PDF(s) selected", font=ctk.CTkFont(size=16, weight="bold"))
        head.pack(pady=(14, 4))
        count_lbl = ctk.CTkLabel(win, text="", text_color="gray")
        count_lbl.pack()

        scroll = ctk.CTkScrollableFrame(win, label_text="Untick any you don't want")
        scroll.pack(fill="both", expand=True, padx=12, pady=8)
        vars_ = {}
        def update_count():
            n = sum(1 for v in vars_.values() if v.get())
            count_lbl.configure(text=f"{n} will be imported")
        for fp in files:
            v = ctk.BooleanVar(value=True)
            vars_[fp] = v
            ctk.CTkCheckBox(scroll, text=os.path.basename(fp)[:64], variable=v,
                            command=update_count, font=ctk.CTkFont(size=12)).pack(anchor="w", pady=2, padx=4)
        update_count()

        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkButton(bar, text="Select all", width=90, fg_color="gray30",
                      command=lambda: [v.set(True) for v in vars_.values()] or update_count()).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="None", width=70, fg_color="gray30",
                      command=lambda: [v.set(False) for v in vars_.values()] or update_count()).pack(side="left", padx=4)

        def do_import():
            chosen = [fp for fp, v in vars_.items() if v.get()]
            win.destroy()
            if chosen:
                self._ingest_paths(chosen)
        ctk.CTkButton(bar, text="✓ Import", command=do_import,
                      font=ctk.CTkFont(size=13, weight="bold")).pack(side="right", padx=4)

    def import_references(self):
        path = filedialog.askopenfilename(
            title="Import references (Zotero / EndNote export)",
            filetypes=[("Reference files", "*.bib *.ris"), ("BibTeX", "*.bib"), ("RIS", "*.ris")])
        if not path:
            return
        self.set_status("Reading references…", ORANGE)

        def work():
            entries = refs.import_file(path)
            self.search_results = [
                {"title": e.get("title", ""), "authors": refs._authors_list(e.get("authors")),
                 "year": e.get("year", ""), "source": e.get("journal", "Imported"),
                 "abstract": e.get("abstract", ""), "pdf_url": e.get("url", ""),
                 "_localfile": e.get("file", "")}
                for e in entries
            ]
            # Import any PDFs that the reference file points to locally (Zotero attachments)
            added = 0
            for e in entries:
                lf = e.get("file", "")
                if lf and os.path.exists(lf) and lf.lower().endswith(".pdf"):
                    try:
                        name = os.path.basename(lf)
                        dest = PAPERS_DIR / name
                        if str(Path(lf).resolve()) != str(dest.resolve()):
                            dest.write_bytes(Path(lf).read_bytes())
                        docs = self.proc.process_pdf(str(dest))
                        self.rag.add_documents(docs, source=name)
                        added += 1
                    except Exception as ex:
                        print(f"ref import {lf}: {ex}")
            return len(entries), added

        def done(result):
            total, added = result
            self._update_badges()
            self.refresh_library()
            msg = f"✓ Read {total} references."
            if added:
                msg += f" Imported {added} attached PDF(s) into library."
            else:
                msg += " (No local PDF attachments found — metadata is on the Fetch tab.)"
            self.set_status(msg, GREEN)
            messagebox.showinfo("References imported", msg)

        self.run_async(work, done)

    def add_folder(self):
        folder = filedialog.askdirectory(title="Choose a folder of documents (subfolders included)")
        if not folder:
            return
        files = [str(p) for p in Path(folder).rglob("*")
                 if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
        if not files:
            messagebox.showinfo("No documents", "No supported documents (PDF/Word/text/…) found in that folder.")
            return
        if len(files) > 50:
            if not messagebox.askyesno("Many PDFs",
                                       f"Found {len(files)} PDFs. Import the first 50?"):
                return
            files = files[:50]
        self._ingest_paths(files)

    def _ingest_paths(self, files):
        if not files:
            return
        self.lib_progress.grid()
        self.lib_progress.set(0)
        self.set_status(f"Importing {len(files)} PDFs…", ORANGE)

        def work():
            added, skipped = 0, 0
            for i, fp in enumerate(files):
                name = os.path.basename(fp)
                dest = PAPERS_DIR / name
                try:
                    if str(Path(fp).resolve()) != str(dest.resolve()):
                        dest.write_bytes(Path(fp).read_bytes())
                    docs = self.proc.process_pdf(str(dest))
                    self.rag.add_documents(docs, source=name)
                    added += 1
                except Exception as e:
                    skipped += 1
                    print(f"{name}: {e}")
                self.after(0, lambda v=(i + 1) / len(files): self.lib_progress.set(v))
            return added, skipped

        def done(result):
            added, skipped = result
            self.lib_progress.grid_remove()
            msg = f"✓ Imported {added} papers."
            if skipped:
                msg += f"  ({skipped} skipped — unreadable/encrypted)"
            self.set_status(msg, GREEN)
            self.refresh_library()
            self._update_badges()

        self.run_async(work, done)

    ICONS = {".pdf": "📕", ".docx": "📘", ".txt": "📄", ".md": "📝", ".markdown": "📝",
             ".html": "🌐", ".htm": "🌐", ".csv": "📊"}

    @staticmethod
    def _year_from(name, meta):
        y = str(meta.get("year", "")).strip()
        if y[:4].isdigit():
            return y[:4]
        m = re.search(r"\b(19|20)\d{2}\b", name)
        return m.group(0) if m else ""

    def refresh_library(self):
        if "Library" not in self.pages:
            return
        papers = iter_library(sort_mtime=True)
        self._ensure_meta_async(papers)
        self._lib_render_tagbar([p.name for p in papers])
        self._populate_tree(papers)

    def _ensure_meta_async(self, papers):
        missing = [p for p in papers if not self.tags.has_meta(p.name)]
        if not missing:
            return

        def work():
            for p in missing:
                try:
                    m = self.proc.get_metadata(str(p))
                    a = m.get("authors", "")
                    first = a.split(",")[0].split(" and ")[0].strip() if a else ""
                    authors = (first + " et al." if a and ("," in a or " and " in a) else first)
                    self.tags.set_meta(p.name, {"title": m.get("title", p.stem),
                                                "authors": authors,
                                                "year": self._year_from(p.name, m)})
                except Exception:
                    self.tags.set_meta(p.name, {"title": p.stem, "authors": "", "year": ""})
            return True

        self.run_async(work, lambda _: self._populate_tree(iter_library(sort_mtime=True)))

    def _populate_tree(self, papers):
        if not hasattr(self, "lib_tree"):
            return
        self.lib_tree.delete(*self.lib_tree.get_children())
        q = self.lib_query.lower()
        rows = []
        for p in papers:
            tags = self.tags.get_tags(p.name)
            if self.lib_selected_tags and not self.lib_selected_tags.issubset(set(tags)):
                continue
            meta = self.tags.get_meta(p.name)
            title = meta.get("title") or p.stem
            authors = meta.get("authors", "")
            year = self._year_from(p.name, meta)
            if q and q not in title.lower() and q not in authors.lower() and q not in p.name.lower():
                continue
            rows.append({"file": p.name, "icon": self.ICONS.get(p.suffix.lower(), "📄"),
                         "title": title, "authors": authors, "year": year,
                         "tags": ", ".join(tags)})

        col, desc = self.lib_sort
        rows.sort(key=lambda r: (r[col] or "").lower(), reverse=desc)
        for r in rows:
            self.lib_tree.insert("", "end", iid=r["file"],
                                 text=f"  {r['icon']}  {r['title'][:90]}",
                                 values=(r["authors"], r["year"], r["tags"]))
        self.lib_tree.heading("#0", text=f"Title  ({len(rows)})")

    def _lib_render_tagbar(self, names):
        for w in self.tagbar.winfo_children():
            w.destroy()
        counts = self.tags.all_tags_with_counts(set(names))
        if not counts:
            ctk.CTkLabel(self.tagbar, text="No tags yet — select a document and add tags →",
                         text_color="gray", font=ctk.CTkFont(size=11)).pack(side="left", padx=6)
            return
        if self.lib_selected_tags:
            ctk.CTkButton(self.tagbar, text="✕ clear", height=28, width=64, fg_color="gray30",
                          hover_color="gray40", command=self._lib_clear_tags).pack(side="left", padx=3)
        for t, c in counts.items():
            on = t in self.lib_selected_tags
            ctk.CTkButton(self.tagbar, text=f"{t} ({c})", height=28,
                          fg_color=ACCENT if on else "gray25",
                          hover_color=ACCENT if on else "gray35",
                          command=lambda tt=t: self._lib_toggle_tag(tt)).pack(side="left", padx=3)

    def _lib_toggle_tag(self, t):
        if t in self.lib_selected_tags:
            self.lib_selected_tags.discard(t)
        else:
            self.lib_selected_tags.add(t)
        self.refresh_library()

    def _lib_clear_tags(self):
        self.lib_selected_tags.clear()
        self.refresh_library()

    def _lib_on_search(self):
        self.lib_query = self.lib_search.get().strip()
        self._populate_tree(iter_library(sort_mtime=True))

    def _lib_sort_by(self, col):
        cur, desc = self.lib_sort
        self.lib_sort = (col, not desc if cur == col else False)
        self._populate_tree(iter_library(sort_mtime=True))

    # ── selection + detail pane ────────────────────────────────────────────────
    def _lib_selected_file(self):
        sel = self.lib_tree.selection()
        return sel[0] if sel else None

    def _lib_selected_files(self):
        return list(self.lib_tree.selection())

    def _lib_select_all(self, e=None):
        self.lib_tree.selection_set(self.lib_tree.get_children())
        return "break"

    def _on_lib_select(self):
        sels = self.lib_tree.selection()
        if not sels:
            return
        self.lib_selected_file = sels[0]
        if len(sels) > 1:
            self.detail_title.configure(text=f"{len(sels)} documents selected")
            self.detail_meta.configure(text="Add a tag → applies to all · Remove → deletes all")
            for w in self.detail_tags.winfo_children():
                w.destroy()
            self.detail_read_btn.configure(state="disabled")
            return
        name = sels[0]
        self.lib_selected_file = name
        meta = self.tags.get_meta(name)
        p = PAPERS_DIR / name
        self.detail_title.configure(text=meta.get("title") or p.stem)
        mb = (p.stat().st_size / 1e6) if p.exists() else 0
        bits = []
        if meta.get("authors"):
            bits.append(meta["authors"])
        if meta.get("year"):
            bits.append(meta["year"])
        bits.append(p.suffix.lstrip(".").upper())
        bits.append(f"{mb:.1f} MB")
        self.detail_meta.configure(text="  ·  ".join(bits))
        is_pdf = p.suffix.lower() == ".pdf"
        self.detail_read_btn.configure(state="normal" if is_pdf else "disabled")
        self._lib_render_detail_tags(name)

    def _lib_render_detail_tags(self, name):
        for w in self.detail_tags.winfo_children():
            w.destroy()
        tags = self.tags.get_tags(name)
        if not tags:
            ctk.CTkLabel(self.detail_tags, text="(none)", text_color="gray",
                         font=ctk.CTkFont(size=11)).pack(side="left", padx=4)
        for t in tags:
            chip = ctk.CTkButton(self.detail_tags, text=f"{t}  ✕", height=26, fg_color=ACCENT,
                                 font=ctk.CTkFont(size=11),
                                 command=lambda tt=t: self._lib_remove_tag_current(tt))
            chip.pack(side="left", padx=3, pady=2)

    def _lib_add_tag_current(self):
        names = self._lib_selected_files() or ([self.lib_selected_file] if self.lib_selected_file else [])
        if not names:
            messagebox.showinfo("Select a document", "Select one or more documents first, then add tags.")
            return
        t = self.detail_tag_entry.get().strip()
        if t:
            for n in names:
                self.tags.add_tag(n, t)
            self.detail_tag_entry.delete(0, "end")
            self.refresh_library()
            try:
                self.lib_tree.selection_set(names)
            except Exception:
                pass
            self.set_status(f"Tagged {len(names)} document(s) “{t}”.", GREEN)
            if len(names) == 1:
                self._lib_render_detail_tags(names[0])

    def _lib_remove_tag_current(self, tag):
        name = self.lib_selected_file
        if name:
            self.tags.remove_tag(name, tag)
            self._lib_render_detail_tags(name)
            self.refresh_library()

    def _lib_open_selected(self):
        name = self.lib_selected_file or self._lib_selected_file()
        if name and (PAPERS_DIR / name).suffix.lower() == ".pdf":
            self.open_in_reader(PAPERS_DIR / name)

    def _lib_tables_selected(self):
        name = self.lib_selected_file or self._lib_selected_file()
        if name and (PAPERS_DIR / name).suffix.lower() == ".pdf":
            self.extract_tables_for(PAPERS_DIR / name)
        else:
            messagebox.showinfo("PDF only", "Table extraction works on PDF files.")

    def _lib_openfile_selected(self):
        name = self.lib_selected_file or self._lib_selected_file()
        if name:
            try:
                os.startfile(str(PAPERS_DIR / name))
            except Exception as e:
                self.set_status(f"Cannot open: {e}", RED)

    def _lib_delete_selected(self):
        names = self._lib_selected_files()
        if not names:
            return
        if len(names) == 1:
            self.delete_paper(PAPERS_DIR / names[0])
            return
        if not messagebox.askyesno("Remove documents", f"Remove {len(names)} documents from the library?"):
            return
        for n in names:
            try:
                self.rag.remove_document(n)
            except Exception:
                pass
            try:
                self.tags.drop(n)
            except Exception:
                pass
            try:
                (PAPERS_DIR / n).unlink()
            except Exception:
                pass
        self.lib_selected_file = None
        self.detail_title.configure(text="Select a document")
        self.detail_meta.configure(text="")
        for w in self.detail_tags.winfo_children():
            w.destroy()
        self.refresh_library()
        self._update_badges()
        self.set_status(f"Removed {len(names)} documents.", None)

    def delete_paper(self, p: Path):
        if not messagebox.askyesno("Remove document", f"Remove '{p.stem}' from library?"):
            return
        try:
            self.rag.remove_document(p.name)
        except Exception:
            pass
        try:
            self.tags.drop(p.name)
        except Exception:
            pass
        try:
            p.unlink()
        except Exception:
            pass
        self.lib_selected_file = None
        self.detail_title.configure(text="Select a document")
        self.detail_meta.configure(text="")
        for w in self.detail_tags.winfo_children():
            w.destroy()
        self.refresh_library()
        self._update_badges()
        self.set_status("Document removed.", None)

    def extract_tables_for(self, p: Path):
        self.set_status(f"Extracting tables from {p.stem[:40]}…", ORANGE)

        def work():
            return extract_to_xlsx(str(p), str(EXPORTS_DIR))

        def done(result):
            path, n = result
            if n == 0:
                self.set_status("No tables detected in that PDF.", RED)
                messagebox.showinfo("Tables", "No tables were detected in this PDF.")
                return
            self.set_status(f"✓ {n} table(s) → {os.path.basename(path)}", GREEN)
            try:
                os.startfile(EXPORTS_DIR)
            except Exception:
                pass

        self.run_async(work, done)

    def open_in_reader(self, p: Path):
        self.show_page("Reader")
        try:
            self.reader_select.set(p.name)
        except Exception:
            pass
        self.reader_open()

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: PDF READER  (render + highlight-to-ask)
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_reader(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        # ── Toolbar (Acrobat-style, grouped) ──────────────────────────────────
        bar = ctk.CTkFrame(page, height=46)
        bar.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        # open group
        self.reader_select = ctk.CTkOptionMenu(bar, values=["(no papers)"], width=240)
        self.reader_select.pack(side="left", padx=(10, 4), pady=6)
        ctk.CTkButton(bar, text="Open", width=56, command=self.reader_open).pack(side="left", padx=2)
        # page nav
        ctk.CTkButton(bar, text="◀", width=34, fg_color="gray30", hover_color="gray40",
                      command=lambda: self.reader_turn(-1)).pack(side="left", padx=(12, 2))
        self.reader_page_lbl = ctk.CTkLabel(bar, text="–/–", width=52, font=ctk.CTkFont(size=12))
        self.reader_page_lbl.pack(side="left")
        ctk.CTkButton(bar, text="▶", width=34, fg_color="gray30", hover_color="gray40",
                      command=lambda: self.reader_turn(1)).pack(side="left", padx=2)
        # zoom group
        ctk.CTkButton(bar, text="Fit", width=42, fg_color="gray30", hover_color="gray40",
                      command=self.reader_fit_width).pack(side="left", padx=(12, 2))
        ctk.CTkButton(bar, text="−", width=30, fg_color="gray30", hover_color="gray40",
                      command=lambda: self.reader_set_zoom(-0.2)).pack(side="left", padx=2)
        self.reader_zoom_lbl = ctk.CTkLabel(bar, text="100%", width=42, font=ctk.CTkFont(size=11))
        self.reader_zoom_lbl.pack(side="left")
        ctk.CTkButton(bar, text="+", width=30, fg_color="gray30", hover_color="gray40",
                      command=lambda: self.reader_set_zoom(0.2)).pack(side="left", padx=2)
        # find group
        self.reader_find_entry = ctk.CTkEntry(bar, placeholder_text="Find in document…", width=170, height=30)
        self.reader_find_entry.pack(side="left", padx=(12, 2))
        self.reader_find_entry.bind("<Return>", lambda e: self.reader_find())
        ctk.CTkButton(bar, text="🔎", width=34, fg_color="gray30", hover_color="gray40",
                      command=self.reader_find).pack(side="left", padx=2)
        ctk.CTkButton(bar, text="↓", width=30, fg_color="gray30", hover_color="gray40",
                      command=self.reader_find_next).pack(side="left", padx=2)
        ctk.CTkButton(bar, text="📑 Tables", width=78, fg_color="gray30", hover_color="gray40",
                      command=self.reader_extract_tables).pack(side="right", padx=(2, 10))

        # ── Highlight controls row ────────────────────────────────────────────
        hl = ctk.CTkFrame(page, fg_color="transparent")
        hl.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 4))
        ctk.CTkLabel(hl, text="🖍 Click a line, or drag through lines to highlight.",
                     font=ctk.CTkFont(size=12), text_color="gray").pack(side="left")
        ctk.CTkButton(hl, text="Clear page", width=92, height=26, fg_color="gray30", hover_color="gray40",
                      font=ctk.CTkFont(size=11), command=self.reader_clear_highlights).pack(side="right")
        self.reader_color_seg = ctk.CTkSegmentedButton(hl, values=list(HILITE_COLORS.keys()),
                                                       command=self._reader_set_color, font=ctk.CTkFont(size=11))
        self.reader_color_seg.set("Yellow")
        self.reader_color_seg.pack(side="right", padx=8)

        # ── Canvas ────────────────────────────────────────────────────────────
        canvas_wrap = ctk.CTkFrame(page, corner_radius=8)
        canvas_wrap.grid(row=2, column=0, sticky="nsew", padx=16, pady=(4, 6))
        canvas_wrap.grid_rowconfigure(0, weight=1)
        canvas_wrap.grid_columnconfigure(0, weight=1)
        cbg = "#3a3a3a" if ctk.get_appearance_mode() == "Dark" else "#d9d9d9"
        self.reader_canvas = tk.Canvas(canvas_wrap, bg=cbg, highlightthickness=0, cursor="ibeam")
        self.reader_canvas.grid(row=0, column=0, sticky="nsew")
        vsb = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self.reader_canvas.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(canvas_wrap, orient="horizontal", command=self.reader_canvas.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.reader_canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.reader_canvas.bind("<ButtonPress-1>", self._reader_press)
        self.reader_canvas.bind("<B1-Motion>", self._reader_drag)
        self.reader_canvas.bind("<ButtonRelease-1>", self._reader_release)
        self.reader_canvas.bind("<MouseWheel>", lambda e: self.reader_canvas.yview_scroll(int(-e.delta / 120), "units"))
        self.reader_canvas.bind("<Shift-MouseWheel>", lambda e: self.reader_canvas.xview_scroll(int(-e.delta / 120), "units"))

        # ── Selection + Ask ───────────────────────────────────────────────────
        ask = ctk.CTkFrame(page)
        ask.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 12))
        ask.grid_columnconfigure(0, weight=1)
        self.reader_sel = ctk.CTkTextbox(ask, height=50, wrap="word", font=ctk.CTkFont(size=12))
        self.reader_sel.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(8, 2))
        self.reader_q = ctk.CTkEntry(ask, placeholder_text="Ask about the highlight (blank = explain simply)")
        self.reader_q.grid(row=1, column=0, sticky="ew", padx=10, pady=(2, 8))
        self.reader_q.bind("<Return>", lambda e: self.reader_ask())
        ctk.CTkButton(ask, text="💡 Ask AI", width=90, command=self.reader_ask).grid(row=1, column=1, padx=4, pady=(2, 8))
        ctk.CTkButton(ask, text="➡ Send to Chat", width=120, fg_color="gray30",
                      command=self.reader_send_to_chat).grid(row=1, column=2, padx=(4, 10), pady=(2, 8))
        return page

    def refresh_reader_list(self):
        if "Reader" not in self.pages:
            return
        papers = sorted(p.name for p in PAPERS_DIR.glob("*.pdf"))
        self.reader_select.configure(values=papers or ["(no papers)"])
        if papers and self.reader_select.get() not in papers:
            self.reader_select.set(papers[0])

    def reader_open(self):
        name = self.reader_select.get()
        path = PAPERS_DIR / name
        if not path.exists():
            self.set_status("Pick a paper first.", RED)
            return
        try:
            if self.reader_doc:
                self.reader_doc.close()
            self.reader_doc = fitz.open(str(path))
            self.reader_path = str(path)
            self.reader_pno = 0
            self.reader_find_term = ""
            self.update_idletasks()
            self.reader_fit_width()           # Acrobat-style: fit to width on open
        except Exception as e:
            self.set_status(f"Cannot open PDF: {e}", RED)

    def _build_lines(self, page):
        """Text-line index in PDF points. Falls back to OCR for scanned pages."""
        lines = []
        try:
            d = page.get_text("dict")
            for block in d.get("blocks", []):
                for line in block.get("lines", []):
                    txt = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
                    if txt:
                        lines.append({"bbox": tuple(line["bbox"]), "text": txt})
        except Exception:
            pass
        if not lines and self._reader_tess_ok():
            lines = self._ocr_lines(page)
        return lines

    def _reader_tess_ok(self):
        if getattr(self, "_tess_ok", None) is None:
            try:
                import pytesseract
                pytesseract.get_tesseract_version()
                self._tess_ok = True
            except Exception:
                self._tess_ok = False
        return self._tess_ok

    def _ocr_lines(self, page):
        try:
            import pytesseract
            z = 2.0
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            grp = {}
            for i in range(len(data["text"])):
                t = data["text"][i].strip()
                if not t:
                    continue
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
                b = grp.setdefault(key, {"x0": 1e9, "y0": 1e9, "x1": 0, "y1": 0, "w": []})
                b["x0"] = min(b["x0"], x); b["y0"] = min(b["y0"], y)
                b["x1"] = max(b["x1"], x + w); b["y1"] = max(b["y1"], y + h); b["w"].append(t)
            return [{"bbox": (b["x0"] / z, b["y0"] / z, b["x1"] / z, b["y1"] / z),
                     "text": " ".join(b["w"])} for b in grp.values()]
        except Exception:
            return []

    def reader_render(self):
        if not self.reader_doc:
            return
        self.reader_pno = max(0, min(self.reader_pno, len(self.reader_doc) - 1))
        page = self.reader_doc[self.reader_pno]
        mat = fitz.Matrix(self.reader_zoom, self.reader_zoom)
        pix = page.get_pixmap(matrix=mat)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        self.reader_imgtk = ImageTk.PhotoImage(img)
        self.reader_canvas.delete("all")
        self.reader_canvas.create_image(0, 0, anchor="nw", image=self.reader_imgtk)
        self.reader_canvas.configure(scrollregion=(0, 0, pix.width, pix.height))
        self.reader_canvas.yview_moveto(0)
        self.reader_page_lbl.configure(text=f"{self.reader_pno + 1}/{len(self.reader_doc)}")
        self.reader_zoom_lbl.configure(text=f"{int(self.reader_zoom * 100 / 1.0)}%")

        self.reader_lines = self._build_lines(page)
        self._reader_draw_highlights()
        self._reader_draw_find(page)

    def _reader_draw_highlights(self):
        z = self.reader_zoom
        page_hl = self.reader_highlights.get(self.reader_path, {}).get(str(self.reader_pno), [])
        for h in page_hl:
            x0, y0, x1, y1 = h["bbox"]
            self.reader_canvas.create_rectangle(x0 * z, y0 * z, x1 * z, y1 * z,
                                                fill=h.get("color", "#ffe082"), outline="", stipple="gray50")

    def _reader_draw_find(self, page):
        term = getattr(self, "reader_find_term", "")
        if not term:
            return
        z = self.reader_zoom
        try:
            for r in page.search_for(term):
                self.reader_canvas.create_rectangle(r.x0 * z, r.y0 * z, r.x1 * z, r.y1 * z,
                                                    outline="#ff6d00", width=2)
        except Exception:
            pass

    def reader_turn(self, d):
        if not self.reader_doc:
            return
        self.reader_pno += d
        self.reader_render()

    def reader_set_zoom(self, d):
        self.reader_zoom = max(0.4, min(self.reader_zoom + d, 5.0))
        self.reader_render()

    def reader_fit_width(self):
        if not self.reader_doc:
            return
        page = self.reader_doc[self.reader_pno]
        pw = page.rect.width or 612
        avail = self.reader_canvas.winfo_width() or 800
        self.reader_zoom = max(0.4, min((avail - 24) / pw, 5.0))
        self.reader_render()

    def reader_find(self):
        term = self.reader_find_entry.get().strip()
        if not term or not self.reader_doc:
            return
        n = len(self.reader_doc)
        for off in range(n):
            pno = (self.reader_pno + off) % n
            if self.reader_doc[pno].search_for(term):
                self.reader_pno = pno
                self.reader_find_term = term
                self.reader_render()
                self.set_status(f"Found '{term}' on page {pno + 1}.", GREEN)
                return
        self.reader_find_term = ""
        self.set_status(f"'{term}' not found.", RED)

    def reader_find_next(self):
        term = getattr(self, "reader_find_term", "") or self.reader_find_entry.get().strip()
        if not term or not self.reader_doc:
            return
        n = len(self.reader_doc)
        for off in range(1, n + 1):
            pno = (self.reader_pno + off) % n
            if self.reader_doc[pno].search_for(term):
                self.reader_pno = pno
                self.reader_find_term = term
                self.reader_render()
                self.set_status(f"'{term}' — page {pno + 1}.", GREEN)
                return

    # ── precise text-line selection (Acrobat-style, not area) ──────────────────
    def _lines_between(self, ya, yb):
        top, bot = min(ya, yb), max(ya, yb)
        if bot - top < 3:                      # treat as a click on one line
            return [ln for ln in self.reader_lines if ln["bbox"][1] - 2 <= (top + bot) / 2 <= ln["bbox"][3] + 2][:1]
        return [ln for ln in self.reader_lines
                if (ln["bbox"][1] + ln["bbox"][3]) / 2 >= top and (ln["bbox"][1] + ln["bbox"][3]) / 2 <= bot]

    def _reader_press(self, e):
        self.reader_drag_start = self.reader_canvas.canvasy(e.y)
        self.reader_canvas.delete("selpreview")

    def _reader_drag(self, e):
        if self.reader_drag_start is None:
            return
        z = self.reader_zoom
        picked = self._lines_between(self.reader_drag_start / z, self.reader_canvas.canvasy(e.y) / z)
        self.reader_canvas.delete("selpreview")
        for ln in picked:                       # tight per-line preview (NOT a full-width box)
            x0, y0, x1, y1 = ln["bbox"]
            self.reader_canvas.create_rectangle(x0 * z, y0 * z, x1 * z, y1 * z,
                                                fill=self.reader_color, outline="", stipple="gray25", tags="selpreview")

    def _reader_release(self, e):
        if self.reader_drag_start is None or not self.reader_doc:
            return
        z = self.reader_zoom
        picked = self._lines_between(self.reader_drag_start / z, self.reader_canvas.canvasy(e.y) / z)
        self.reader_drag_start = None
        self.reader_canvas.delete("selpreview")
        if not picked:
            self.set_status("No text line there (image-only? enable OCR in Settings).", RED)
            return
        self.reader_sel.delete("1.0", "end")
        self.reader_sel.insert("1.0", "\n".join(ln["text"] for ln in picked))
        store = self.reader_highlights.setdefault(self.reader_path, {}).setdefault(str(self.reader_pno), [])
        for ln in picked:
            store.append({"bbox": list(ln["bbox"]), "color": self.reader_color, "text": ln["text"]})
        self._save_highlights()
        self._reader_draw_highlights()
        self.set_status(f"Highlighted {len(picked)} line(s).", GREEN)

    def _reader_set_color(self, name):
        self.reader_color = HILITE_COLORS.get(name, "#ffe082")

    def reader_clear_highlights(self):
        if self.reader_path in self.reader_highlights:
            self.reader_highlights[self.reader_path].pop(str(self.reader_pno), None)
            self._save_highlights()
            self.reader_render()
            self.set_status("Cleared highlights on this page.", None)

    def _load_highlights(self):
        try:
            if os.path.exists(HILITE_FILE):
                with open(HILITE_FILE, encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _save_highlights(self):
        try:
            with open(HILITE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.reader_highlights, f)
        except Exception as ex:
            print(f"highlight save error: {ex}")

    def _reader_selection(self):
        return self.reader_sel.get("1.0", "end").strip()

    def reader_ask(self):
        sel = self._reader_selection()
        if not sel:
            messagebox.showinfo("Highlight first", "Drag on the page to highlight text, then Ask AI.")
            return
        question = self.reader_q.get().strip() or "Explain this clearly and simply."
        self.set_status("Thinking…", ORANGE)

        def work():
            sys_p = load_instructions(INSTRUCTIONS_FILE)
            user_p = (f"The user highlighted this text from a paper:\n\"\"\"\n{sel[:2000]}\n\"\"\"\n\n"
                      f"Question: {question}\n\n"
                      "Answer based on the highlighted text. Do not invent facts beyond it.")
            return self.llm.chat([{"role": "system", "content": sys_p},
                                  {"role": "user", "content": user_p}])

        def done(ans):
            self.set_status("Ready", GREEN)
            self._popup_answer(question, ans)

        self.run_async(work, done)

    def reader_send_to_chat(self):
        sel = self._reader_selection()
        if not sel:
            messagebox.showinfo("Highlight first", "Drag on the page to highlight text first.")
            return
        q = self.reader_q.get().strip() or "Explain this highlighted passage."
        self.show_page("Chat")
        self.chat_entry.delete(0, "end")
        self.chat_entry.insert(0, f"{q}  (regarding: \"{sel[:160]}\")")
        self.send_chat()

    def _popup_answer(self, question, answer):
        win = ctk.CTkToplevel(self)
        win.title("AI answer")
        win.geometry("620x440")
        win.transient(self)
        win.after(50, win.lift)
        ctk.CTkLabel(win, text=question[:90], font=ctk.CTkFont(size=14, weight="bold"),
                     wraplength=580, justify="left").pack(anchor="w", padx=16, pady=(14, 4))
        box = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=13))
        box.pack(fill="both", expand=True, padx=16, pady=8)
        box.insert("1.0", answer)
        box.configure(state="disabled")
        ctk.CTkButton(win, text="Close", command=win.destroy).pack(pady=(0, 12))

    def reader_extract_tables(self):
        if not self.reader_path:
            messagebox.showinfo("Open a PDF", "Open a paper in the reader first.")
            return
        self.extract_tables_for(Path(self.reader_path))

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: CHAT
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_chat(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 4))
        ctk.CTkLabel(header, text="💬 Chat with Your Papers",
                     font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(header, text="💾 Save", width=70, command=self.save_chat_session).pack(side="right", padx=4)
        ctk.CTkButton(header, text="📂 Load", width=70, command=self.load_chat_session).pack(side="right", padx=4)
        ctk.CTkButton(header, text="🗑 Clear", width=70, fg_color="gray30",
                      command=self.clear_chat).pack(side="right", padx=4)

        # Scope bar — choose which papers to ask (one, several, or all)
        scope = ctk.CTkFrame(page, fg_color="transparent")
        scope.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 4))
        ctk.CTkLabel(scope, text="Asking:", font=ctk.CTkFont(size=12), text_color="gray").pack(side="left")
        self.chat_scope_btn = ctk.CTkButton(scope, text="📚 All papers", height=28,
                                            fg_color="gray30", hover_color="gray40",
                                            command=self._chat_pick_scope)
        self.chat_scope_btn.pack(side="left", padx=8)

        self.chat_box = ctk.CTkTextbox(page, wrap="word", font=ctk.CTkFont(size=13))
        self.chat_box.grid(row=2, column=0, sticky="nsew", padx=24, pady=(4, 8))
        self.chat_box.configure(state="disabled")

        bottom = ctk.CTkFrame(page, fg_color="transparent")
        bottom.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 16))
        bottom.grid_columnconfigure(0, weight=1)
        self.chat_entry = ctk.CTkEntry(bottom, placeholder_text="Ask a question about your papers…",
                                       height=42, font=ctk.CTkFont(size=13))
        self.chat_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.chat_entry.bind("<Return>", lambda e: self.send_chat())
        self.chat_send_btn = ctk.CTkButton(bottom, text="Send ➤", width=90, height=42, command=self.send_chat)
        self.chat_send_btn.grid(row=0, column=1)

        self._update_scope_btn()
        self._render_chat()
        return page

    def _update_scope_btn(self):
        if not hasattr(self, "chat_scope_btn"):
            return
        if not self.chat_scope:
            self.chat_scope_btn.configure(text="📚 All papers")
        elif len(self.chat_scope) == 1:
            self.chat_scope_btn.configure(text=f"📄 {Path(self.chat_scope[0]).stem[:34]}")
        else:
            self.chat_scope_btn.configure(text=f"📄 {len(self.chat_scope)} papers")

    def _chat_pick_scope(self):
        papers = [p.name for p in iter_library()]
        if not papers:
            messagebox.showinfo("No papers", "Add papers to your library first.")
            return
        win = ctk.CTkToplevel(self)
        win.title("Choose papers to ask")
        win.geometry("520x520")
        win.transient(self)
        win.after(60, win.lift)
        ctk.CTkLabel(win, text="Select one or more papers (Ctrl/Shift-click for multiple)",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(pady=(12, 2))
        ctk.CTkLabel(win, text="Select none = ask across the whole library.",
                     text_color="gray", font=ctk.CTkFont(size=11)).pack(pady=(0, 8))
        # native Listbox gives Shift/Ctrl multi-select
        frame = ctk.CTkFrame(win)
        frame.pack(fill="both", expand=True, padx=12, pady=6)
        lb = tk.Listbox(frame, selectmode="extended", activestyle="none", borderwidth=0,
                        highlightthickness=0, font=("Segoe UI", 11),
                        bg="#2b2b2b" if ctk.get_appearance_mode() == "Dark" else "#ffffff",
                        fg="#e6e6e6" if ctk.get_appearance_mode() == "Dark" else "#1a1a1a",
                        selectbackground=ACCENT, selectforeground="#ffffff")
        sb = ttk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); lb.pack(side="left", fill="both", expand=True)
        for nm in papers:
            lb.insert("end", Path(nm).stem)
        # preselect current scope
        if self.chat_scope:
            for i, nm in enumerate(papers):
                if nm in self.chat_scope:
                    lb.selection_set(i)

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(4, 12))

        def use_selected():
            idxs = lb.curselection()
            self.chat_scope = [papers[i] for i in idxs] if idxs else None
            self._update_scope_btn()
            win.destroy()
            n = len(self.chat_scope) if self.chat_scope else 0
            self.set_status(f"Chat scope: {n or 'all'} paper(s).", GREEN)

        def use_all():
            self.chat_scope = None
            self._update_scope_btn()
            win.destroy()
            self.set_status("Chat scope: all papers.", GREEN)

        ctk.CTkButton(btns, text="📚 Use all", fg_color="gray30", hover_color="gray40",
                      command=use_all).pack(side="left")
        ctk.CTkButton(btns, text="✓ Ask selected", command=use_selected).pack(side="right")
        return win

    def _render_chat(self):
        self.chat_box.configure(state="normal")
        self.chat_box.delete("1.0", "end")
        if not self.chat_messages:
            self.chat_box.insert("end", "  Ask anything across your library. Answers cite the source paper and page.\n", ("muted",))
        for m in self.chat_messages:
            if m["role"] == "user":
                self.chat_box.insert("end", "\n  You\n", ("you",))
            else:
                self.chat_box.insert("end", "\n  ResearchPal\n", ("bot",))
            self.chat_box.insert("end", m["content"] + "\n")
            if m.get("sources"):
                srcs = ", ".join(f"{s['source']} p.{s.get('page','?')}" for s in m["sources"][:4])
                self.chat_box.insert("end", f"  📎 {srcs}\n", ("muted",))
        self.chat_box.tag_config("you", foreground="#4aa3ff")
        self.chat_box.tag_config("bot", foreground="#4caf50")
        self.chat_box.tag_config("muted", foreground="gray")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def send_chat(self):
        q = self.chat_entry.get().strip()
        if not q:
            return

        # Instant offline answer for app-usage questions (no LLM call)
        faq = match_faq(q)
        if faq:
            self.chat_entry.delete(0, "end")
            self.chat_messages.append({"role": "user", "content": q})
            self.chat_messages.append({"role": "assistant", "content": "💡 " + faq})
            self._render_chat()
            self.set_status("Answered from built-in Help.", GREEN)
            return

        if not iter_library():
            messagebox.showinfo("No papers", "Add papers to your library first (Library → Add Files or Add Folder).")
            return
        self.chat_entry.delete(0, "end")
        history = list(self.chat_messages)              # prior turns (for follow-ups)
        self.chat_messages.append({"role": "user", "content": q})
        self._render_chat()
        self.chat_send_btn.configure(state="disabled", text="…")
        self.set_status("Searching papers and thinking…", ORANGE)

        ans_cfg = self.config_data.get("answer", {})
        self_refine = ans_cfg.get("self_refine", False)

        def work():
            mem_ctx = self.memory.recall(q) if ans_cfg.get("use_memory", True) else ""
            instr = load_instructions(INSTRUCTIONS_FILE)
            sources = self.rag.retrieve(
                q, filter_sources=self.chat_scope,
                deep_read=ans_cfg.get("deep_read", False),
                llm=self.llm, hyde=ans_cfg.get("hyde", False),
                use_flashrank=ans_cfg.get("flashrank", False))
            if not sources:
                return ("The provided papers do not contain content relevant to this question.", [])
            ex_text = ExemplarStore.format_for_prompt(self.exemplars.recall(q, k=2))
            msgs, context = self.rag.build_messages(q, sources, instr, mem_ctx, history, exemplars=ex_text)

            if self_refine:
                resp = self.llm.chat(msgs)
                resp = self.rag._refine(self.llm, q, context, resp, msgs[0]["content"])
                return (resp, sources)

            # streaming path (live tokens for Ollama; one-shot for cloud)
            self.after(0, lambda: self._stream_start(sources))
            full = self.llm.chat_stream(
                msgs, lambda t: self.after(0, lambda tt=t: self._stream_token(tt)))
            return (full, sources)

        def done(result):
            response, sources = result
            if self.chat_messages and self.chat_messages[-1].get("streaming"):
                self.chat_messages[-1] = {"role": "assistant", "content": response, "sources": sources}
            else:
                self.chat_messages.append({"role": "assistant", "content": response, "sources": sources})
            self._streaming = False
            self._render_chat()
            self.chat_send_btn.configure(state="normal", text="Send ➤")
            self.set_status("Ready", GREEN)
            if ans_cfg.get("learn_from_chat", True):
                try:
                    self.memory.add_qa(q, response)
                except Exception:
                    pass

        def err(msg):
            self._streaming = False
            if self.chat_messages and self.chat_messages[-1].get("streaming"):
                self.chat_messages.pop()
            self.chat_messages.append({"role": "assistant", "content": f"⚠ Error: {msg}"})
            self._render_chat()
            self.chat_send_btn.configure(state="normal", text="Send ➤")
            self.set_status(f"Error: {msg}", RED)

        self.run_async(work, done, err)

    def _stream_start(self, sources):
        self._streaming = True
        self.chat_messages.append({"role": "assistant", "content": "", "sources": sources, "streaming": True})
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", "\nResearchPal:\n", ("bold",))
        self.chat_box.tag_config("bold", underline=True)
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _stream_token(self, tok):
        if not getattr(self, "_streaming", False):
            return
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", tok)
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def clear_chat(self):
        self.chat_messages = []
        self._render_chat()

    def save_chat_session(self):
        if not self.chat_messages:
            messagebox.showinfo("Nothing to save", "No chat messages yet.")
            return
        dlg = ctk.CTkInputDialog(text="Session name:", title="Save Session")
        name = dlg.get_input()
        if name:
            self.history.save_session(name, self.chat_messages)
            self.set_status(f"Session '{name}' saved.", GREEN)

    def load_chat_session(self):
        sessions = self.history.list_sessions()
        if not sessions:
            messagebox.showinfo("No sessions", "No saved sessions yet.")
            return
        win = ctk.CTkToplevel(self)
        win.title("Load Session")
        win.geometry("420x420")
        win.transient(self)
        ctk.CTkLabel(win, text="Saved Sessions", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=12)
        scroll = ctk.CTkScrollableFrame(win)
        scroll.pack(fill="both", expand=True, padx=12, pady=8)
        for s in sessions:
            r = ctk.CTkFrame(scroll, fg_color=CARD)
            r.pack(fill="x", pady=4)
            ctk.CTkLabel(r, text=f"{s['name']}  ({s['date']})", anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkButton(r, text="Load", width=60,
                          command=lambda sid=s["id"]: self._do_load_session(sid, win)).pack(side="right", padx=8)

    def _do_load_session(self, sid, win):
        self.chat_messages = self.history.load_session(sid)
        self._render_chat()
        win.destroy()
        self.set_status("Session loaded.", GREEN)

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: FETCH
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_fetch(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(page, text="🔍 Fetch Papers Online", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 8))

        bar = ctk.CTkFrame(page, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=24, pady=4)
        bar.grid_columnconfigure(0, weight=1)
        self.fetch_entry = ctk.CTkEntry(bar, placeholder_text="e.g. chitosan nanoparticles wound healing",
                                        height=40, font=ctk.CTkFont(size=13))
        self.fetch_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.fetch_entry.bind("<Return>", lambda e: self.do_fetch())

        self.src_pubmed = ctk.BooleanVar(value=True)
        self.src_arxiv = ctk.BooleanVar(value=True)
        self.src_biorxiv = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(bar, text="PubMed", variable=self.src_pubmed, width=80).grid(row=0, column=1, padx=4)
        ctk.CTkCheckBox(bar, text="arXiv", variable=self.src_arxiv, width=70).grid(row=0, column=2, padx=4)
        ctk.CTkCheckBox(bar, text="bioRxiv", variable=self.src_biorxiv, width=80).grid(row=0, column=3, padx=4)
        ctk.CTkButton(bar, text="🔍 Search", width=90, height=40, command=self.do_fetch).grid(row=0, column=4, padx=(8, 0))

        # DOI bar (legal open-access fetch)
        dbar = ctk.CTkFrame(page, fg_color="transparent")
        dbar.grid(row=2, column=0, sticky="ew", padx=24, pady=4)
        dbar.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(dbar, text="By DOI:", font=ctk.CTkFont(size=13)).grid(row=0, column=0, padx=(0, 6))
        self.doi_entry = ctk.CTkEntry(dbar, placeholder_text="10.1016/j.example.2024.01.001  (fetches open-access PDF if available)",
                                      height=38, font=ctk.CTkFont(size=13))
        self.doi_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.doi_entry.bind("<Return>", lambda e: self.fetch_doi())
        ctk.CTkButton(dbar, text="⬇ Fetch by DOI", width=130, height=38, command=self.fetch_doi).grid(row=0, column=2)
        self.fetch_dl_all = ctk.CTkButton(dbar, text="📥 Download all OA",
                                          command=self.download_all, fg_color=GREEN, hover_color="#1b5e20", width=150)
        self.fetch_dl_all.grid(row=0, column=3, padx=(8, 0))
        self.fetch_dl_all.grid_remove()

        self.fetch_scroll = ctk.CTkScrollableFrame(page, label_text="Results")
        self.fetch_scroll.grid(row=3, column=0, sticky="nsew", padx=24, pady=(8, 16))
        self.fetch_scroll.grid_columnconfigure(0, weight=1)
        return page

    def fetch_doi(self):
        doi = self.doi_entry.get().strip()
        if not doi:
            return
        self.set_status(f"Resolving DOI {doi}…", ORANGE)
        for w in self.fetch_scroll.winfo_children():
            w.destroy()

        def work():
            res = self.fetcher.fetch_by_doi(doi)
            return res

        def done(res):
            if not res:
                self.set_status("DOI not found in open-access sources.", RED)
                messagebox.showinfo(
                    "Not found",
                    "Could not resolve that DOI to an open-access PDF.\n\n"
                    "Open-access sources (Unpaywall/OpenAlex/Europe PMC) had no free full text. "
                    "Try your library, interlibrary loan, or email the author.")
                return
            self.search_results = [res]
            self._render_fetch_results()
            if res.get("pdf_url"):
                self.set_status("✓ Open-access PDF found — click Add to import.", GREEN)
            else:
                self.set_status("Found metadata, but no free PDF (paywalled).", ORANGE)

        self.run_async(work, done)

    def do_fetch(self):
        q = self.fetch_entry.get().strip()
        if not q:
            return
        srcs = []
        if self.src_pubmed.get(): srcs.append("PubMed")
        if self.src_arxiv.get(): srcs.append("arXiv")
        if self.src_biorxiv.get(): srcs.append("bioRxiv")
        if not srcs:
            messagebox.showinfo("Pick a source", "Select at least one source.")
            return
        self.set_status(f"Searching {', '.join(srcs)}…", ORANGE)
        for w in self.fetch_scroll.winfo_children():
            w.destroy()

        def work():
            res = []
            if "PubMed" in srcs: res += self.fetcher.search_pubmed(q, 15)
            if "arXiv" in srcs: res += self.fetcher.search_arxiv(q, 15)
            if "bioRxiv" in srcs: res += self.fetcher.search_biorxiv(q, 15)
            return res

        def done(res):
            self.search_results = res
            self._render_fetch_results()
            self.set_status(f"Found {len(res)} results.", GREEN)

        self.run_async(work, done)

    def _render_fetch_results(self):
        for w in self.fetch_scroll.winfo_children():
            w.destroy()
        if not self.search_results:
            ctk.CTkLabel(self.fetch_scroll, text="No results.", text_color="gray").grid(row=0, column=0, pady=20)
            self.fetch_dl_all.grid_remove()
            return
        if any(r.get("pdf_url") for r in self.search_results):
            self.fetch_dl_all.grid()
        else:
            self.fetch_dl_all.grid_remove()
        for i, r in enumerate(self.search_results):
            tag = {"PubMed": "🟢", "arXiv": "🔵", "bioRxiv": "🟠", "DOI": "🟣"}.get(r["source"], "⚪")
            card = ctk.CTkFrame(self.fetch_scroll, fg_color=CARD, corner_radius=8)
            card.grid(row=i, column=0, sticky="ew", pady=5, padx=4)
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text=f"{tag} [{r['source']}] {r['title'][:110]}", anchor="w",
                         font=ctk.CTkFont(size=13, weight="bold"), wraplength=760, justify="left").grid(
                row=0, column=0, sticky="ew", padx=12, pady=(10, 2))
            meta = []
            if r.get("authors"): meta.append(", ".join(r["authors"][:3]))
            if r.get("year"): meta.append(str(r["year"]))
            ctk.CTkLabel(card, text="  •  ".join(meta), anchor="w", text_color="gray",
                         font=ctk.CTkFont(size=11)).grid(row=1, column=0, sticky="ew", padx=12)
            if r.get("abstract"):
                ctk.CTkLabel(card, text=r["abstract"][:240] + "…", anchor="w", wraplength=760,
                             justify="left", font=ctk.CTkFont(size=11), text_color="gray70").grid(
                    row=2, column=0, sticky="ew", padx=12, pady=(2, 8))
            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.grid(row=0, column=1, rowspan=3, padx=10)
            if r.get("pdf_url"):
                ctk.CTkButton(btns, text="📥 Add", width=70,
                              command=lambda rr=r: self.add_online_paper(rr)).pack(pady=3)
            else:
                ctk.CTkLabel(btns, text="no OA PDF", text_color="gray", font=ctk.CTkFont(size=10)).pack(pady=3)

    def add_online_paper(self, r):
        self.set_status(f"Downloading: {r['title'][:50]}…", ORANGE)

        def work():
            path = self.fetcher.download_pdf(r["pdf_url"], r["title"], str(PAPERS_DIR))
            if not path:
                raise RuntimeError("Download failed (PDF may be behind a paywall).")
            docs = self.proc.process_pdf(path)
            self.rag.add_documents(docs, source=os.path.basename(path))
            return os.path.basename(path)

        def done(name):
            self.set_status(f"✓ Added '{name}' to library.", GREEN)
            self._update_badges()

        self.run_async(work, done)

    def download_all(self):
        items = [r for r in self.search_results if r.get("pdf_url")]
        if not items:
            return
        self.set_status(f"Downloading {len(items)} PDFs…", ORANGE)

        def work():
            n = 0
            for r in items:
                try:
                    path = self.fetcher.download_pdf(r["pdf_url"], r["title"], str(PAPERS_DIR))
                    if path:
                        docs = self.proc.process_pdf(path)
                        self.rag.add_documents(docs, source=os.path.basename(path))
                        n += 1
                except Exception:
                    pass
            return n

        def done(n):
            self.set_status(f"✓ Downloaded {n}/{len(items)} PDFs.", GREEN)
            self._update_badges()

        self.run_async(work, done)

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: BATCH
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_batch(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(1, weight=1)
        page.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(page, text="📊 Batch Analysis", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=24, pady=(20, 8))

        # Left: controls
        left = ctk.CTkFrame(page, width=320)
        left.grid(row=1, column=0, sticky="nsew", padx=(24, 8), pady=(4, 16))
        left.grid_rowconfigure(2, weight=1)

        topbar = ctk.CTkFrame(left, fg_color="transparent")
        topbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        ctk.CTkButton(topbar, text="Select all", width=90, command=lambda: self._batch_select(True)).pack(side="left", padx=2)
        ctk.CTkButton(topbar, text="None", width=70, fg_color="gray30",
                      command=lambda: self._batch_select(False)).pack(side="left", padx=2)

        self.analysis_type = ctk.StringVar(value="Comprehensive Summary")
        types = ["Comprehensive Summary", "PICO Extraction", "Theme Analysis",
                 "Research Gaps", "Comparison Matrix", "Literature Review (AI)"]
        opt = ctk.CTkOptionMenu(left, values=types, variable=self.analysis_type, width=290)
        opt.grid(row=1, column=0, padx=8, pady=4, sticky="ew")

        self.batch_scroll = ctk.CTkScrollableFrame(left, label_text="Papers")
        self.batch_scroll.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        self.review_topic = ctk.CTkEntry(left, placeholder_text="Review topic (for Literature Review)")
        self.review_topic.grid(row=3, column=0, padx=8, pady=4, sticky="ew")

        self.batch_progress = ctk.CTkProgressBar(left)
        self.batch_progress.set(0)
        self.batch_progress.grid(row=4, column=0, padx=8, pady=(4, 2), sticky="ew")
        self.batch_progress.grid_remove()

        self.batch_run_btn = ctk.CTkButton(left, text="▶  Run Analysis", height=40,
                                           font=ctk.CTkFont(size=14, weight="bold"), command=self.run_batch)
        self.batch_run_btn.grid(row=5, column=0, padx=8, pady=8, sticky="ew")

        # Right: results
        self.batch_results = ctk.CTkTextbox(page, wrap="word", font=ctk.CTkFont(size=12))
        self.batch_results.grid(row=1, column=1, sticky="nsew", padx=(8, 24), pady=(4, 16))
        self.batch_results.insert("end", "Select papers, choose an analysis type, and click Run.\n")
        self.batch_results.configure(state="disabled")

        return page

    def refresh_batch_list(self):
        if "Batch" not in self.pages:
            return
        for w in self.batch_scroll.winfo_children():
            w.destroy()
        self.batch_vars = {}
        papers = iter_library()
        if not papers:
            ctk.CTkLabel(self.batch_scroll, text="No papers.", text_color="gray").pack(pady=20)
            return
        for p in papers:
            var = ctk.BooleanVar(value=True)
            self.batch_vars[p.name] = var
            ctk.CTkCheckBox(self.batch_scroll, text=p.stem[:34], variable=var,
                            font=ctk.CTkFont(size=12)).pack(anchor="w", pady=2, padx=4)

    def _batch_select(self, val):
        for v in self.batch_vars.values():
            v.set(val)

    def run_batch(self):
        selected = [n for n, v in self.batch_vars.items() if v.get()]
        if not selected:
            messagebox.showinfo("No selection", "Select at least one paper.")
            return
        atype = self.analysis_type.get()
        topic = self.review_topic.get().strip()
        self.batch_progress.grid()
        self.batch_progress.set(0)
        self.batch_run_btn.configure(state="disabled", text="Running…")
        self.set_status(f"Analysing {len(selected)} papers…", ORANGE)
        self._batch_write(f"Running '{atype}' on {len(selected)} papers…\n\n", clear=True)

        def work():
            results = []
            for i, name in enumerate(selected):
                try:
                    text = self.proc.extract_text(str(PAPERS_DIR / name))
                    if atype == "Comprehensive Summary":
                        r = self.summarizer.summarize_paper(text, name)
                    elif atype == "PICO Extraction":
                        r = self.summarizer.extract_pico(text, name)
                    elif atype == "Theme Analysis":
                        r = self.summarizer.extract_themes(text, name)
                    elif atype == "Research Gaps":
                        r = self.summarizer.find_gaps(text, name)
                    elif atype == "Comparison Matrix":
                        r = self.summarizer.extract_for_matrix(text, name)
                    else:
                        r = self.summarizer.summarize_paper(text, name)
                    results.append(r)
                    self.after(0, lambda rr=r: self._batch_append_result(rr))
                except Exception as e:
                    results.append({"paper": name, "error": str(e)})
                    self.after(0, lambda n=name, e=str(e): self._batch_write(f"⚠ {n}: {e}\n\n"))
                self.after(0, lambda v=(i + 1) / len(selected): self.batch_progress.set(v))

            review = ""
            if atype == "Literature Review (AI)":
                review = self.summarizer.generate_literature_review(results, topic or "the selected papers")
            return results, review

        def done(out):
            results, review = out
            self.analysis_results = results
            self.review_text = review
            if review:
                self._batch_write("\n" + "=" * 60 + "\n✍️ GENERATED LITERATURE REVIEW\n" + "=" * 60 + "\n\n")
                self._batch_write(review + "\n")
            self.batch_progress.grid_remove()
            self.batch_run_btn.configure(state="normal", text="▶  Run Analysis")
            self.set_status(f"✓ Analysed {len(results)} papers. Go to Export to save.", GREEN)

        self.run_async(work, done, on_error=lambda e: (
            self.batch_progress.grid_remove(),
            self.batch_run_btn.configure(state="normal", text="▶  Run Analysis"),
            self.set_status(f"Error: {e}", RED)))

    def _batch_append_result(self, r):
        if "error" in r:
            self._batch_write(f"⚠ {r['paper']}: {r['error']}\n\n")
            return
        self._batch_write(f"📄 {r.get('paper','')}\n", )
        for k, v in r.items():
            if k in ("paper", "raw") or not str(v).strip():
                continue
            self._batch_write(f"   {k}: {v}\n")
        self._batch_write("\n")

    def _batch_write(self, text, clear=False):
        self.batch_results.configure(state="normal")
        if clear:
            self.batch_results.delete("1.0", "end")
        self.batch_results.insert("end", text)
        self.batch_results.see("end")
        self.batch_results.configure(state="disabled")

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: EXPORT
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_export(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(page, text="📝 Export Results", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 12))

        form = ctk.CTkFrame(page)
        form.grid(row=1, column=0, sticky="ew", padx=24, pady=8)
        form.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(form, text="What to export").grid(row=0, column=0, sticky="w", padx=12, pady=(12, 2))
        self.exp_what = ctk.CTkOptionMenu(form, values=["Batch Analysis Results", "Chat Transcript", "All Paper Summaries"])
        self.exp_what.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        ctk.CTkLabel(form, text="Format").grid(row=0, column=1, sticky="w", padx=12, pady=(12, 2))
        self.exp_fmt = ctk.CTkOptionMenu(form, values=[
            "Word (.docx)", "PDF", "Word Comparison Table",
            "Excel Table (.xlsx)", "BibTeX (.bib)", "RIS (.ris)"])
        self.exp_fmt.grid(row=1, column=1, sticky="ew", padx=12, pady=(0, 8))

        ctk.CTkLabel(form, text="Citation style").grid(row=2, column=0, sticky="w", padx=12, pady=(4, 2))
        self.exp_cite = ctk.CTkOptionMenu(form, values=["APA", "Vancouver", "Harvard", "IEEE"])
        self.exp_cite.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 8))

        ctk.CTkLabel(form, text="Document title").grid(row=2, column=1, sticky="w", padx=12, pady=(4, 2))
        self.exp_title = ctk.CTkEntry(form, placeholder_text="Literature Review Summary")
        self.exp_title.grid(row=3, column=1, sticky="ew", padx=12, pady=(0, 8))

        ctk.CTkLabel(form, text="Your name").grid(row=4, column=0, sticky="w", padx=12, pady=(4, 2))
        self.exp_author = ctk.CTkEntry(form, placeholder_text="")
        self.exp_author.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 12))

        ctk.CTkLabel(form, text="Institution").grid(row=4, column=1, sticky="w", padx=12, pady=(4, 2))
        self.exp_inst = ctk.CTkEntry(form, placeholder_text="")
        self.exp_inst.grid(row=5, column=1, sticky="ew", padx=12, pady=(0, 12))

        ctk.CTkButton(page, text="📤 Generate Document", height=44,
                      font=ctk.CTkFont(size=15, weight="bold"), command=self.do_export).grid(
            row=2, column=0, padx=24, pady=16, sticky="w")

        self.export_info = ctk.CTkLabel(page, text="", anchor="w", justify="left", wraplength=800)
        self.export_info.grid(row=3, column=0, sticky="ew", padx=24)
        return page

    def _auto_matrix_rows(self):
        papers = iter_library()
        if not papers:
            raise RuntimeError("Run a Batch Analysis first, or add papers to the library.")
        rows = []
        for p in papers:
            text = self.proc.extract_text(str(p))
            rows.append(self.summarizer.extract_for_matrix(text, p.name))
        return rows

    def _reference_entries(self):
        # 1) fetched/imported search results have rich metadata
        if self.search_results:
            return [
                {"title": r.get("title", ""), "authors": r.get("authors", ""),
                 "year": r.get("year", ""), "journal": r.get("source", ""),
                 "doi": r.get("doi", ""), "url": r.get("pdf_url", r.get("url", "")),
                 "abstract": r.get("abstract", "")}
                for r in self.search_results
            ]
        # 2) analysis results (summarizer extracts Title/Authors/Year)
        if self.analysis_results:
            return [
                {"title": r.get("Title", r.get("paper", "")), "authors": r.get("Authors", ""),
                 "year": r.get("Year", ""), "journal": r.get("Journal", "")}
                for r in self.analysis_results if "error" not in r
            ]
        # 3) fall back to library filenames
        return [{"title": p.stem, "authors": "", "year": ""} for p in iter_library()]

    def do_export(self):
        what = self.exp_what.get()
        fmt = self.exp_fmt.get()
        title = self.exp_title.get().strip() or "Literature Review Summary"
        author = self.exp_author.get().strip()
        inst = self.exp_inst.get().strip()
        cite = self.exp_cite.get()
        self.set_status("Generating document…", ORANGE)

        def work():
            # Excel comparison table
            if fmt == "Excel Table (.xlsx)":
                rows = self.analysis_results or self._auto_matrix_rows()
                return self.exporter.export_comparison_xlsx(rows, title, author, inst, cite)

            # Reference list export (BibTeX / RIS)
            if fmt in ("BibTeX (.bib)", "RIS (.ris)"):
                entries = self._reference_entries()
                if not entries:
                    raise RuntimeError("No references yet. Fetch papers, run Batch Analysis, or add papers first.")
                ext = "bib" if "BibTeX" in fmt else "ris"
                out = self.exporter._filepath("References", ext)
                return refs.save_references(entries, out, ext)

            # Comparison table format: build a real Word table from analysis results
            if fmt == "Word Comparison Table":
                rows = self.analysis_results
                if not rows:
                    papers = iter_library()
                    if not papers:
                        raise RuntimeError("Run a Batch Analysis first, or add papers to the library.")
                    rows = []
                    for p in papers:
                        text = self.proc.extract_text(str(p))
                        rows.append(self.summarizer.extract_for_matrix(text, p.name))
                return self.exporter.export_comparison_table(rows, title, author, inst, cite)

            if what == "Batch Analysis Results":
                if not self.analysis_results:
                    raise RuntimeError("Run a Batch Analysis first.")
                return self.exporter.export_analysis(self.analysis_results, title, author, inst,
                                                     fmt, cite, True, review_text=self.review_text)
            elif what == "Chat Transcript":
                if not self.chat_messages:
                    raise RuntimeError("No chat messages to export.")
                return self.exporter.export_chat(self.chat_messages, title, author, inst, fmt, cite)
            else:
                papers = iter_library()
                if not papers:
                    raise RuntimeError("No papers in library.")
                summaries = []
                for p in papers:
                    text = self.proc.extract_text(str(p))
                    summaries.append(self.summarizer.summarize_paper(text, p.name))
                return self.exporter.export_analysis(summaries, title, author, inst, fmt, cite, True)

        def done(path):
            self.export_info.configure(
                text=f"✓ Saved:\n{path}\n\nThe Exports folder will open now.", text_color="#4caf50")
            self.set_status("✓ Document generated.", GREEN)
            try:
                os.startfile(os.path.dirname(path))
            except Exception:
                pass

        self.run_async(work, done, on_error=lambda e: (
            self.export_info.configure(text=f"⚠ {e}", text_color="#ef5350"),
            self.set_status(f"Export error: {e}", RED)))

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: MEMORY
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_memory(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(page, text="🧠 App Memory", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 2))
        ctk.CTkLabel(page, text="Save facts, preferences, or context. The app uses them to answer better. "
                               "It also learns from your chats automatically.",
                     text_color="gray", font=ctk.CTkFont(size=12), wraplength=820, justify="left").grid(
            row=1, column=0, sticky="w", padx=24, pady=(0, 8))

        add = ctk.CTkFrame(page, fg_color="transparent")
        add.grid(row=2, column=0, sticky="ew", padx=24, pady=4)
        add.grid_columnconfigure(0, weight=1)
        self.mem_entry = ctk.CTkEntry(add, placeholder_text="e.g. 'My thesis focuses on silk fibroin wound dressings' or 'Always prefer SI units'", height=40)
        self.mem_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.mem_entry.bind("<Return>", lambda e: self._mem_add())
        ctk.CTkButton(add, text="➕ Save note", width=110, height=40, command=self._mem_add).grid(row=0, column=1)

        self.mem_scroll = ctk.CTkScrollableFrame(page, label_text="Saved notes")
        self.mem_scroll.grid(row=3, column=0, sticky="nsew", padx=24, pady=(8, 6))
        self.mem_scroll.grid_columnconfigure(0, weight=1)

        bottom = ctk.CTkFrame(page, fg_color="transparent")
        bottom.grid(row=4, column=0, sticky="ew", padx=24, pady=(0, 14))
        self.mem_qa_lbl = ctk.CTkLabel(bottom, text="", text_color="gray", font=ctk.CTkFont(size=12))
        self.mem_qa_lbl.pack(side="left")
        ctk.CTkButton(bottom, text="🗑 Clear learned Q&A", fg_color="gray30", hover_color="gray40",
                      command=self._mem_clear_qa).pack(side="right")

        # Training row — generate few-shot exemplars from the library
        train = ctk.CTkFrame(page)
        train.grid(row=5, column=0, sticky="ew", padx=24, pady=(0, 14))
        train.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(train, text="🎓 Train the AI", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(8, 0))
        self.mem_ex_lbl = ctk.CTkLabel(train, text="", text_color="gray", font=ctk.CTkFont(size=11))
        self.mem_ex_lbl.grid(row=0, column=1, sticky="e", padx=12, pady=(8, 0))
        ctk.CTkLabel(train, text="Generates high-quality example Q&A from your papers, so chat answers copy that style.",
                     text_color="gray", font=ctk.CTkFont(size=11), wraplength=820, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 4))
        self.train_count = ctk.CTkSegmentedButton(train, values=["25", "50", "100"])
        self.train_count.set("50")
        self.train_count.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 10))
        ctk.CTkButton(train, text="🎓 Train now", command=lambda: self.train_from_library(int(self.train_count.get())),
                      font=ctk.CTkFont(weight="bold")).grid(row=2, column=2, sticky="e", padx=12, pady=(0, 10))
        ctk.CTkButton(train, text="↺ Reset to gold", fg_color="gray30", hover_color="gray40",
                      command=self._reset_exemplars).grid(row=2, column=1, sticky="e", padx=4, pady=(0, 10))

        self._render_memory()
        return page

    def _reset_exemplars(self):
        if messagebox.askyesno("Reset exemplars", "Reset to the built-in gold examples (removes generated ones)?"):
            self.exemplars.reset_to_gold()
            self._render_memory()

    def _mem_add(self):
        txt = self.mem_entry.get().strip()
        if txt:
            self.memory.add_note(txt)
            self.mem_entry.delete(0, "end")
            self._render_memory()
            self.set_status("Note saved to memory.", GREEN)

    def _mem_clear_qa(self):
        if messagebox.askyesno("Clear learned Q&A", "Forget all auto-learned chat answers? (Saved notes are kept.)"):
            self.memory.clear_qa()
            self._render_memory()

    def _render_memory(self):
        if "Memory" not in self.pages:
            return
        for w in self.mem_scroll.winfo_children():
            w.destroy()
        notes = self.memory.notes()
        if not notes:
            ctk.CTkLabel(self.mem_scroll, text="No notes yet. Add facts about your research above.",
                         text_color="gray").grid(row=0, column=0, pady=20)
        for i, n in enumerate(notes):
            row = ctk.CTkFrame(self.mem_scroll, fg_color=CARD, corner_radius=8)
            row.grid(row=i, column=0, sticky="ew", pady=4, padx=4)
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text="• " + n["text"], anchor="w", justify="left", wraplength=760,
                         font=ctk.CTkFont(size=13)).grid(row=0, column=0, sticky="ew", padx=12, pady=8)
            ctk.CTkButton(row, text="🗑", width=36, fg_color=RED, hover_color="#8e0000",
                          command=lambda idx=i: self._mem_del(idx)).grid(row=0, column=1, padx=(4, 8))
        self.mem_qa_lbl.configure(text=f"{len(self.memory.data.get('qa', []))} answers learned from your chats")
        if hasattr(self, "mem_ex_lbl"):
            self.mem_ex_lbl.configure(text=f"{self.exemplars.count()} training exemplars")

    def _mem_del(self, idx):
        self.memory.delete_note(idx)
        self._render_memory()

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: HELP / FAQ
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_help(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(page, text="❓ Help & FAQ", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 4))

        self.faq_search = ctk.CTkEntry(page, placeholder_text="Search help…  (e.g. export, folder, slow)",
                                       height=38)
        self.faq_search.grid(row=1, column=0, sticky="ew", padx=24, pady=(4, 8))
        self.faq_search.bind("<KeyRelease>", lambda e: self._render_faq())

        self.faq_scroll = ctk.CTkScrollableFrame(page, label_text="Frequently Asked Questions")
        self.faq_scroll.grid(row=2, column=0, sticky="nsew", padx=24, pady=(4, 16))
        self.faq_scroll.grid_columnconfigure(0, weight=1)
        self._render_faq()
        return page

    def _render_faq(self):
        for w in self.faq_scroll.winfo_children():
            w.destroy()
        term = self.faq_search.get().lower().strip() if hasattr(self, "faq_search") else ""
        shown = 0
        for entry in FAQ_ENTRIES:
            if term and term not in entry["q"].lower() and term not in entry["a"].lower() \
               and not any(term in k for k in entry["keywords"]):
                continue
            card = ctk.CTkFrame(self.faq_scroll, fg_color=CARD, corner_radius=8)
            card.grid(row=shown, column=0, sticky="ew", pady=5, padx=4)
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text="❔  " + entry["q"], anchor="w", justify="left",
                         font=ctk.CTkFont(size=14, weight="bold"), wraplength=780).grid(
                row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
            ctk.CTkLabel(card, text=entry["a"], anchor="w", justify="left",
                         font=ctk.CTkFont(size=12), text_color="gray80", wraplength=780).grid(
                row=1, column=0, sticky="ew", padx=14, pady=(0, 10))
            shown += 1
        if shown == 0:
            ctk.CTkLabel(self.faq_scroll, text="No matching help topics.", text_color="gray").grid(
                row=0, column=0, pady=20)

    # ═════════════════════════════════════════════════════════════════════════════
    # PAGE: SETTINGS
    # ═════════════════════════════════════════════════════════════════════════════
    def _page_settings(self):
        page = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        c = self.config_data

        ctk.CTkLabel(page, text="⚙️ Settings", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 12))

        # --- LLM ---
        llm_f = ctk.CTkFrame(page)
        llm_f.grid(row=1, column=0, sticky="ew", padx=24, pady=8)
        llm_f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(llm_f, text="Local AI (Ollama)", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))

        ctk.CTkLabel(llm_f, text="Ollama URL").grid(row=1, column=0, sticky="w", padx=12, pady=4)
        self.set_ollama_url = ctk.CTkEntry(llm_f)
        self.set_ollama_url.insert(0, c["llm"]["ollama_url"])
        self.set_ollama_url.grid(row=1, column=1, sticky="ew", padx=12, pady=4)

        ctk.CTkLabel(llm_f, text="Active model").grid(row=2, column=0, sticky="w", padx=12, pady=4)
        self.set_model = ctk.CTkOptionMenu(llm_f, values=[c["llm"]["ollama_model"]])
        self.set_model.set(c["llm"]["ollama_model"])
        self.set_model.grid(row=2, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkButton(llm_f, text="🔄 Refresh models", width=140,
                      command=self.refresh_settings_models).grid(row=3, column=1, sticky="e", padx=12, pady=4)

        ctk.CTkLabel(llm_f, text="Temperature").grid(row=4, column=0, sticky="w", padx=12, pady=4)
        self.set_temp = ctk.CTkSlider(llm_f, from_=0, to=1, number_of_steps=20)
        self.set_temp.set(c["llm"]["temperature"])
        self.set_temp.grid(row=4, column=1, sticky="ew", padx=12, pady=4)

        ctk.CTkLabel(llm_f, text="Default provider").grid(row=5, column=0, sticky="w", padx=12, pady=(4, 10))
        self._prov_labels = PROVIDER_LABELS
        self._prov_rev = {v: k for k, v in PROVIDER_LABELS.items()}
        self.set_provider = ctk.CTkOptionMenu(llm_f, values=list(PROVIDER_LABELS.values()))
        self.set_provider.set(PROVIDER_LABELS.get(c["llm"].get("provider", "auto")))
        self.set_provider.grid(row=5, column=1, sticky="ew", padx=12, pady=(4, 10))

        # --- Cloud AI providers ---
        groq_f = ctk.CTkFrame(page)
        groq_f.grid(row=2, column=0, sticky="ew", padx=24, pady=8)
        groq_f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(groq_f, text="Cloud AI Providers (optional API keys)",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 2))
        ctk.CTkLabel(groq_f, text="Add a key to use that provider. Groq = free tier; Claude/GPT/Gemini = paid.",
                     text_color="gray", font=ctk.CTkFont(size=11)).grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 4))

        ctk.CTkLabel(groq_f, text="Groq key").grid(row=2, column=0, sticky="w", padx=12, pady=3)
        self.set_groq_key = ctk.CTkEntry(groq_f, show="•", placeholder_text="console.groq.com (free)")
        self.set_groq_key.insert(0, c["llm"]["groq_api_key"])
        self.set_groq_key.grid(row=2, column=1, sticky="ew", padx=12, pady=3)
        self.set_groq_model = ctk.CTkOptionMenu(groq_f, width=200, values=[
            "llama-3.1-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768", "gemma2-9b-it"])
        self.set_groq_model.set(c["llm"]["groq_model"])
        self.set_groq_model.grid(row=2, column=2, padx=(0, 12), pady=3)

        ctk.CTkLabel(groq_f, text="Claude key").grid(row=3, column=0, sticky="w", padx=12, pady=3)
        self.set_anthropic_key = ctk.CTkEntry(groq_f, show="•", placeholder_text="console.anthropic.com")
        self.set_anthropic_key.insert(0, c["llm"].get("anthropic_api_key", ""))
        self.set_anthropic_key.grid(row=3, column=1, sticky="ew", padx=12, pady=3)
        self.set_anthropic_model = ctk.CTkOptionMenu(groq_f, width=200, values=[
            "claude-3-5-sonnet-latest", "claude-3-5-haiku-latest", "claude-3-opus-latest"])
        self.set_anthropic_model.set(c["llm"].get("anthropic_model", "claude-3-5-sonnet-latest"))
        self.set_anthropic_model.grid(row=3, column=2, padx=(0, 12), pady=3)

        ctk.CTkLabel(groq_f, text="OpenAI key").grid(row=4, column=0, sticky="w", padx=12, pady=3)
        self.set_openai_key = ctk.CTkEntry(groq_f, show="•", placeholder_text="platform.openai.com")
        self.set_openai_key.insert(0, c["llm"].get("openai_api_key", ""))
        self.set_openai_key.grid(row=4, column=1, sticky="ew", padx=12, pady=3)
        self.set_openai_model = ctk.CTkOptionMenu(groq_f, width=200, values=[
            "gpt-4o-mini", "gpt-4o", "gpt-4.1", "gpt-4.1-mini"])
        self.set_openai_model.set(c["llm"].get("openai_model", "gpt-4o-mini"))
        self.set_openai_model.grid(row=4, column=2, padx=(0, 12), pady=3)

        ctk.CTkLabel(groq_f, text="Gemini key").grid(row=5, column=0, sticky="w", padx=12, pady=(3, 10))
        self.set_gemini_key = ctk.CTkEntry(groq_f, show="•", placeholder_text="aistudio.google.com")
        self.set_gemini_key.insert(0, c["llm"].get("gemini_api_key", ""))
        self.set_gemini_key.grid(row=5, column=1, sticky="ew", padx=12, pady=(3, 10))
        self.set_gemini_model = ctk.CTkOptionMenu(groq_f, width=200, values=[
            "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash", "gemini-1.5-pro", "gemini-1.5-flash"])
        self.set_gemini_model.set(c["llm"].get("gemini_model", "gemini-2.5-flash"))
        self.set_gemini_model.grid(row=5, column=2, padx=(0, 12), pady=(3, 10))

        # --- PubMed ---
        pm_f = ctk.CTkFrame(page)
        pm_f.grid(row=3, column=0, sticky="ew", padx=24, pady=8)
        pm_f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(pm_f, text="PubMed", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))
        ctk.CTkLabel(pm_f, text="Your email").grid(row=1, column=0, sticky="w", padx=12, pady=4)
        self.set_pm_email = ctk.CTkEntry(pm_f)
        self.set_pm_email.insert(0, c["pubmed"]["email"])
        self.set_pm_email.grid(row=1, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkLabel(pm_f, text="API key (optional)").grid(row=2, column=0, sticky="w", padx=12, pady=4)
        self.set_pm_key = ctk.CTkEntry(pm_f, show="•")
        self.set_pm_key.insert(0, c["pubmed"]["api_key"])
        self.set_pm_key.grid(row=2, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkLabel(pm_f, text="Custom DOI resolver").grid(row=3, column=0, sticky="w", padx=12, pady=(4, 10))
        self.set_resolver = ctk.CTkEntry(pm_f, placeholder_text="e.g. your library OpenURL resolver, https://host/{doi}")
        self.set_resolver.insert(0, c["pubmed"].get("custom_resolver", ""))
        self.set_resolver.grid(row=3, column=1, sticky="ew", padx=12, pady=(4, 4))
        ctk.CTkLabel(pm_f, text="Used only if no open-access PDF is found. {doi} is substituted (else appended). "
                              "Use a source you're licensed for (institution/library).",
                     text_color="gray", font=ctk.CTkFont(size=10), wraplength=820, justify="left").grid(
            row=4, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 10))

        # --- Retrieval ---
        ret_f = ctk.CTkFrame(page)
        ret_f.grid(row=4, column=0, sticky="ew", padx=24, pady=8)
        ret_f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(ret_f, text="Retrieval", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))
        ctk.CTkLabel(ret_f, text="Chunks per query (top_k)").grid(row=1, column=0, sticky="w", padx=12, pady=4)
        self.set_topk = ctk.CTkSlider(ret_f, from_=3, to=15, number_of_steps=12)
        self.set_topk.set(c["retrieval"]["top_k"])
        self.set_topk.grid(row=1, column=1, sticky="ew", padx=12, pady=(4, 6))
        ctk.CTkButton(ret_f, text="🔄 Rebuild search index", width=190, fg_color="gray30",
                      hover_color="gray40", command=self.reindex_library).grid(
            row=2, column=0, sticky="w", padx=12, pady=(2, 10))
        ctk.CTkLabel(ret_f, text="Use if chat finds nothing (rebuilds embeddings).",
                     text_color="gray", font=ctk.CTkFont(size=10)).grid(
            row=2, column=1, sticky="w", padx=12, pady=(2, 10))

        # --- Answer quality + Instructions ---
        ans = self.config_data.get("answer", {})
        an_f = ctk.CTkFrame(page)
        an_f.grid(row=5, column=0, sticky="ew", padx=24, pady=8)
        an_f.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(an_f, text="Answer Quality", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))
        self.set_self_refine = ctk.CTkSwitch(an_f, text="Self-refine answers (AI double-checks itself — slower, more accurate)")
        if ans.get("self_refine"): self.set_self_refine.select()
        self.set_self_refine.grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_use_memory = ctk.CTkSwitch(an_f, text="Use saved memory to inform answers")
        if ans.get("use_memory", True): self.set_use_memory.select()
        self.set_use_memory.grid(row=2, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_learn = ctk.CTkSwitch(an_f, text="Learn from my chats (remember Q&A)")
        if ans.get("learn_from_chat", True): self.set_learn.select()
        self.set_learn.grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_deep = ctk.CTkSwitch(an_f, text="Deep read (retrieve more context per question — slower, more thorough)")
        if ans.get("deep_read"): self.set_deep.select()
        self.set_deep.grid(row=4, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_hyde = ctk.CTkSwitch(an_f, text="HYDE retrieval (AI drafts a hypothetical answer to find better matches — +1 call)")
        if ans.get("hyde"): self.set_hyde.select()
        self.set_hyde.grid(row=5, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_flashrank = ctk.CTkSwitch(an_f, text="FlashRank reranker (cross-encoder, sharper relevance — small CPU model)")
        if ans.get("flashrank"): self.set_flashrank.select()
        self.set_flashrank.grid(row=6, column=0, columnspan=2, sticky="w", padx=12, pady=3)
        self.set_ocr = ctk.CTkSwitch(an_f, text="OCR scanned PDFs (needs Tesseract installed — slow, off unless you have image-only PDFs)")
        if self.config_data.get("retrieval", {}).get("ocr"): self.set_ocr.select()
        self.set_ocr.grid(row=7, column=0, columnspan=2, sticky="w", padx=12, pady=3)

        ctk.CTkLabel(an_f, text="Instruction set — how the AI reads papers, reasons, and writes (academic tone, no hallucination):",
                     font=ctk.CTkFont(size=12), text_color="gray", wraplength=820, justify="left").grid(
            row=8, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 2))
        self.set_instructions = ctk.CTkTextbox(an_f, height=170, wrap="word", font=ctk.CTkFont(size=11))
        self.set_instructions.grid(row=9, column=0, columnspan=2, sticky="ew", padx=12, pady=4)
        self.set_instructions.insert("1.0", load_instructions(INSTRUCTIONS_FILE))
        ctk.CTkButton(an_f, text="↺ Reset to default instructions", fg_color="gray30", hover_color="gray40",
                      command=self._reset_instructions).grid(row=10, column=0, sticky="w", padx=12, pady=(2, 12))

        # --- Appearance ---
        ap_f = ctk.CTkFrame(page)
        ap_f.grid(row=6, column=0, sticky="ew", padx=24, pady=8)
        ap_f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(ap_f, text="Appearance", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))
        ctk.CTkLabel(ap_f, text="Theme").grid(row=1, column=0, sticky="w", padx=12, pady=4)
        self.set_appearance = ctk.CTkOptionMenu(ap_f, values=["Dark", "Light", "System"],
                                                command=self._on_appearance_change)
        self.set_appearance.set(c.get("ui", {}).get("appearance", "dark").capitalize())
        self.set_appearance.grid(row=1, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkLabel(ap_f, text="Accent colour").grid(row=2, column=0, sticky="w", padx=12, pady=4)
        self.set_accent = ctk.CTkOptionMenu(ap_f, values=list(ACCENT_PALETTE.keys()))
        self.set_accent.set(c.get("ui", {}).get("accent", "Blue"))
        self.set_accent.grid(row=2, column=1, sticky="ew", padx=12, pady=(4, 4))
        ctk.CTkLabel(ap_f, text="Accent colour applies after restart.", text_color="gray",
                     font=ctk.CTkFont(size=11)).grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 10))

        # --- Folders (storage locations) ---
        pa = self.config_data.get("paths", {})
        pf = ctk.CTkFrame(page)
        pf.grid(row=7, column=0, sticky="ew", padx=24, pady=8)
        pf.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(pf, text="Storage Folders", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 2))
        ctk.CTkLabel(pf, text=f"Currently: data → {DATA_DIR}   |   cache → {CACHE_DIR}",
                     text_color="gray", font=ctk.CTkFont(size=10), wraplength=820, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 6))

        ctk.CTkLabel(pf, text="Data folder (papers, exports, memory)").grid(row=2, column=0, sticky="w", padx=12, pady=4)
        self.set_data_dir = ctk.CTkEntry(pf, placeholder_text="(default: next to the app)")
        self.set_data_dir.insert(0, pa.get("data_dir", ""))
        self.set_data_dir.grid(row=2, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkButton(pf, text="📁 Browse", width=90, fg_color="gray30",
                      command=lambda: self._pick_dir(self.set_data_dir)).grid(row=2, column=2, padx=(0, 12))

        ctk.CTkLabel(pf, text="Cache folder (search index)").grid(row=3, column=0, sticky="w", padx=12, pady=4)
        self.set_cache_dir = ctk.CTkEntry(pf, placeholder_text="(default: inside the data folder)")
        self.set_cache_dir.insert(0, pa.get("cache_dir", ""))
        self.set_cache_dir.grid(row=3, column=1, sticky="ew", padx=12, pady=4)
        ctk.CTkButton(pf, text="📁 Browse", width=90, fg_color="gray30",
                      command=lambda: self._pick_dir(self.set_cache_dir)).grid(row=3, column=2, padx=(0, 12))
        ctk.CTkLabel(pf, text="Folder changes apply after restarting the app. Existing files are not moved automatically.",
                     text_color="gray", font=ctk.CTkFont(size=10), wraplength=820, justify="left").grid(
            row=4, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 10))

        ctk.CTkButton(page, text="💾 Save Settings", height=44,
                      font=ctk.CTkFont(size=15, weight="bold"), command=self.save_settings).grid(
            row=8, column=0, padx=24, pady=16, sticky="w")
        return page

    def _pick_dir(self, entry):
        d = filedialog.askdirectory(title="Choose folder")
        if d:
            entry.delete(0, "end")
            entry.insert(0, d)

    def _reset_instructions(self):
        self.set_instructions.delete("1.0", "end")
        self.set_instructions.insert("1.0", DEFAULT_INSTRUCTIONS)

    def refresh_settings_models(self):
        if "Settings" not in self.pages:
            return
        def work():
            url = self.set_ollama_url.get().strip()
            return list_ollama_models(url)
        def done(models):
            if models:
                self.set_model.configure(values=models)
                if self.set_model.get() not in models:
                    self.set_model.set(models[0])
            else:
                self.set_status("No Ollama models found — is Ollama running?", RED)
        self.run_async(work, done)

    def save_settings(self):
        self.config_data["llm"]["ollama_url"] = self.set_ollama_url.get().strip()
        self.config_data["llm"]["ollama_model"] = self.set_model.get()
        self.config_data["llm"]["temperature"] = round(float(self.set_temp.get()), 2)
        self.config_data["llm"]["provider"] = self._prov_rev.get(self.set_provider.get(), "auto")
        self.config_data["llm"]["groq_api_key"] = self.set_groq_key.get().strip()
        self.config_data["llm"]["groq_model"] = self.set_groq_model.get()
        self.config_data["llm"]["anthropic_api_key"] = self.set_anthropic_key.get().strip()
        self.config_data["llm"]["anthropic_model"] = self.set_anthropic_model.get()
        self.config_data["llm"]["openai_api_key"] = self.set_openai_key.get().strip()
        self.config_data["llm"]["openai_model"] = self.set_openai_model.get()
        self.config_data["llm"]["gemini_api_key"] = self.set_gemini_key.get().strip()
        self.config_data["llm"]["gemini_model"] = self.set_gemini_model.get()
        self.config_data["pubmed"]["email"] = self.set_pm_email.get().strip()
        self.config_data["pubmed"]["api_key"] = self.set_pm_key.get().strip()
        self.config_data["pubmed"]["custom_resolver"] = self.set_resolver.get().strip()
        self.config_data["retrieval"]["top_k"] = int(self.set_topk.get())
        self.config_data.setdefault("paths", {})
        self.config_data["paths"]["data_dir"] = self.set_data_dir.get().strip()
        self.config_data["paths"]["cache_dir"] = self.set_cache_dir.get().strip()
        self.config_data.setdefault("ui", {})["appearance"] = self.set_appearance.get().lower()
        self.config_data.setdefault("ui", {})["accent"] = self.set_accent.get()
        self.config_data.setdefault("answer", {})
        self.config_data["answer"]["self_refine"] = bool(self.set_self_refine.get())
        self.config_data["answer"]["use_memory"] = bool(self.set_use_memory.get())
        self.config_data["answer"]["learn_from_chat"] = bool(self.set_learn.get())
        self.config_data["answer"]["deep_read"] = bool(self.set_deep.get())
        self.config_data["answer"]["hyde"] = bool(self.set_hyde.get())
        self.config_data["answer"]["flashrank"] = bool(self.set_flashrank.get())
        self.config_data["retrieval"]["ocr"] = bool(self.set_ocr.get())
        save_config(self.config_data)
        # Save the instruction set to its own file
        save_instructions(INSTRUCTIONS_FILE, self.set_instructions.get("1.0", "end"))
        self._reload_managers()
        self._refresh_status_badge()
        self.set_status("✓ Settings saved.", GREEN)
        messagebox.showinfo("Saved", "Settings saved and applied.\n(Accent colour changes apply next launch.)")


def main():
    app = ResearchPal()
    app.mainloop()


if __name__ == "__main__":
    main()

"""ResearchPal — Local AI Research Assistant"""

import json
import os
from pathlib import Path

import streamlit as st

# ── Paths ────────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
PAPERS_DIR = DATA_DIR / "papers"
EXPORTS_DIR = DATA_DIR / "exports"
CONFIG_FILE = BASE_DIR / "config.json"
DB_PATH = str(DATA_DIR / "history.db")
CHROMA_PATH = str(DATA_DIR / "chroma_db")

for d in [DATA_DIR, PAPERS_DIR, EXPORTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ── Config ───────────────────────────────────────────────────────────────────

def _default_config():
    return {
        "llm": {
            "ollama_model": "llama3.1:8b",
            "ollama_url": "http://localhost:11434",
            "groq_api_key": "",
            "groq_model": "llama-3.1-70b-versatile",
            "temperature": 0.3,
        },
        "retrieval": {"chunk_size": 1000, "chunk_overlap": 200, "top_k": 5},
        "pubmed": {"email": "researcher@example.com", "api_key": ""},
    }


def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return _default_config()


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


# ── Streamlit page setup ─────────────────────────────────────────────────────

st.set_page_config(
    page_title="ResearchPal",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
    .block-container { padding-top: 1.5rem; }
    .stTabs [data-baseweb="tab"] { font-size: 0.95rem; padding: 6px 14px; }
    .rp-badge {
        display:inline-block; padding:2px 8px; border-radius:12px;
        font-size:0.8rem; font-weight:600;
    }
    .rp-online  { background:#d4edda; color:#155724; }
    .rp-offline { background:#f8d7da; color:#721c24; }
    .rp-groq    { background:#cce5ff; color:#004085; }
</style>
""",
    unsafe_allow_html=True,
)

# ── Session state ────────────────────────────────────────────────────────────

if "config" not in st.session_state:
    st.session_state.config = load_config()
if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []
if "search_results" not in st.session_state:
    st.session_state.search_results = []
if "analysis_results" not in st.session_state:
    st.session_state.analysis_results = []
if "review_text" not in st.session_state:
    st.session_state.review_text = ""

# ── Cached resources ─────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Loading embedding model (first run may take a moment)…")
def _get_rag():
    from modules.rag_engine import RAGEngine
    return RAGEngine(st.session_state.config["retrieval"], CHROMA_PATH)


@st.cache_resource(show_spinner="Connecting to LLM…")
def _get_llm():
    from modules.llm_manager import LLMManager
    return LLMManager(st.session_state.config["llm"])


@st.cache_resource
def _get_history():
    from modules.history_manager import HistoryManager
    return HistoryManager(DB_PATH)


def get_rag():       return _get_rag()
def get_llm():       return _get_llm()
def get_history():   return _get_history()

def get_pdf_proc():
    from modules.pdf_processor import PDFProcessor
    return PDFProcessor(st.session_state.config["retrieval"])

def get_fetcher():
    from modules.paper_fetcher import PaperFetcher
    return PaperFetcher(st.session_state.config["pubmed"])

def get_summarizer():
    from modules.summarizer import Summarizer
    return Summarizer(get_llm())

def get_exporter():
    from modules.exporter import Exporter
    return Exporter(str(EXPORTS_DIR))

# ── Sidebar ──────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown("## 🔬 ResearchPal")
    st.caption("Local AI Research Assistant")
    st.divider()

    # LLM status
    try:
        status = get_llm().get_status()
        mode = status["mode"]
        model = status["model"]
        if mode == "ollama":
            badge = f'<span class="rp-badge rp-online">● Ollama — {model}</span>'
        elif mode == "groq":
            badge = f'<span class="rp-badge rp-groq">● Groq — {model}</span>'
        else:
            badge = '<span class="rp-badge rp-offline">● No LLM — check Settings</span>'
        st.markdown(badge, unsafe_allow_html=True)
    except Exception:
        st.markdown('<span class="rp-badge rp-offline">● LLM loading…</span>', unsafe_allow_html=True)
        status = {"available": False}

    st.divider()

    # Library stats
    papers = sorted(PAPERS_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    st.metric("Papers in Library", len(papers))

    st.divider()

    # Chat history
    st.markdown("**Chat History**")
    hist = get_history()
    sessions = hist.list_sessions()

    if sessions:
        labels = [f"{s['name']} — {s['date']}" for s in sessions]
        sel = st.selectbox("Load session", ["— new chat —"] + labels, key="sess_sel")
        if sel != "— new chat —" and st.button("Load", key="load_sess"):
            idx = labels.index(sel)
            st.session_state.chat_messages = hist.load_session(sessions[idx]["id"])
            st.rerun()

    if st.button("🗑 Clear chat", key="clear_chat"):
        st.session_state.chat_messages = []
        st.rerun()

# ── Tabs ─────────────────────────────────────────────────────────────────────

tab_lib, tab_chat, tab_fetch, tab_batch, tab_export, tab_settings = st.tabs(
    ["📚 Library", "💬 Chat", "🔍 Fetch Papers", "📊 Batch Analysis", "📝 Export", "⚙️ Settings"]
)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — LIBRARY
# ═══════════════════════════════════════════════════════════════════════════════
with tab_lib:
    st.header("📚 Paper Library")

    col_up, col_stats = st.columns([3, 1])

    with col_up:
        st.subheader("Upload Papers")
        uploads = st.file_uploader(
            "Drag & drop PDF files here (up to 50 at once)",
            type=["pdf"],
            accept_multiple_files=True,
            key="uploader",
        )

        if uploads:
            prog = st.progress(0)
            msg_ph = st.empty()
            rag = get_rag()
            proc = get_pdf_proc()
            added = 0

            for i, f in enumerate(uploads):
                dest = PAPERS_DIR / f.name
                msg_ph.info(f"Processing {f.name} …")
                dest.write_bytes(f.read())
                try:
                    docs = proc.process_pdf(str(dest))
                    rag.add_documents(docs, source=f.name)
                    added += 1
                except Exception as e:
                    st.warning(f"⚠ {f.name}: {e}")
                prog.progress((i + 1) / len(uploads))

            msg_ph.success(f"✓ Added {added} / {len(uploads)} papers to library.")
            st.rerun()

    with col_stats:
        papers = list(PAPERS_DIR.glob("*.pdf"))
        st.metric("Total Papers", len(papers))
        mb = sum(p.stat().st_size for p in papers) / 1e6
        st.metric("Total Size", f"{mb:.1f} MB")

    st.divider()
    st.subheader("Your Papers")

    q = st.text_input("🔍 Filter papers", placeholder="Type to search…", key="lib_search")
    papers = sorted(PAPERS_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)

    if not papers:
        st.info("No papers yet. Upload PDFs above or fetch from PubMed / arXiv in the Fetch Papers tab.")
    else:
        for p in papers:
            if q.lower() in p.stem.lower() or not q:
                with st.expander(f"📄 {p.stem}"):
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        try:
                            meta = get_pdf_proc().get_metadata(str(p))
                            if meta.get("title"):
                                st.write(f"**Title:** {meta['title']}")
                            if meta.get("authors"):
                                st.write(f"**Authors:** {meta['authors']}")
                            if meta.get("abstract"):
                                st.write(f"**Abstract:** {meta['abstract'][:300]}…")
                        except Exception:
                            st.caption("(metadata unavailable)")
                    with c2:
                        if st.button("🗑 Delete", key=f"del_{p.name}"):
                            try:
                                get_rag().remove_document(p.name)
                            except Exception:
                                pass
                            p.unlink()
                            st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — CHAT
# ═══════════════════════════════════════════════════════════════════════════════
with tab_chat:
    st.header("💬 Chat with Your Papers")

    papers = list(PAPERS_DIR.glob("*.pdf"))

    chat_col, opt_col = st.columns([3, 1])

    with opt_col:
        st.subheader("Options")
        use_all = st.checkbox("Use all papers", value=True)
        if not use_all and papers:
            selected_papers = st.multiselect(
                "Select papers",
                [p.name for p in papers],
                default=[p.name for p in papers[:5]],
            )
        else:
            selected_papers = [p.name for p in papers]

        show_sources = st.checkbox("Show source excerpts", value=True)
        st.divider()

        if st.session_state.chat_messages:
            sname = st.text_input("Session name", value="My Session", key="sname")
            if st.button("💾 Save session"):
                hist.save_session(sname, st.session_state.chat_messages)
                st.success("Saved!")

    with chat_col:
        # Show messages
        for msg in st.session_state.chat_messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if show_sources and msg.get("sources"):
                    with st.expander("📎 Sources"):
                        for s in msg["sources"]:
                            st.caption(
                                f"**{s['source']}** p.{s.get('page','?')} "
                                f"(relevance {s.get('score', '?')}) — {s['excerpt'][:200]}…"
                            )

        # Input
        if not papers:
            st.info("Add papers to your library to start chatting.")
        elif not status.get("available"):
            st.warning("No LLM configured. Go to ⚙️ Settings tab.")
        else:
            if prompt := st.chat_input("Ask a question about your papers…"):
                st.session_state.chat_messages.append({"role": "user", "content": prompt})
                with st.chat_message("user"):
                    st.markdown(prompt)

                with st.chat_message("assistant"):
                    with st.spinner("Searching papers and thinking…"):
                        rag = get_rag()
                        llm = get_llm()
                        response, sources = rag.query(
                            prompt,
                            filter_sources=selected_papers if not use_all else None,
                            llm_manager=llm,
                        )
                    st.markdown(response)
                    if show_sources and sources:
                        with st.expander("📎 Sources"):
                            for s in sources:
                                st.caption(
                                    f"**{s['source']}** p.{s.get('page','?')} "
                                    f"(relevance {s.get('score', '?')}) — _{s['excerpt'][:200]}…_"
                                )

                st.session_state.chat_messages.append(
                    {"role": "assistant", "content": response, "sources": sources}
                )

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — FETCH PAPERS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_fetch:
    st.header("🔍 Fetch Papers Online")

    fc1, fc2 = st.columns([3, 1])
    with fc1:
        search_term = st.text_input(
            "Search query",
            placeholder="e.g. chitosan nanoparticles wound healing",
            key="fetch_query",
        )
    with fc2:
        sources_sel = st.multiselect("Sources", ["PubMed", "arXiv", "bioRxiv"], default=["PubMed", "arXiv"])
        max_res = st.slider("Max results per source", 5, 30, 15)

    if st.button("🔍 Search", type="primary", key="do_search") and search_term:
        fetcher = get_fetcher()
        all_results = []
        with st.spinner("Searching…"):
            if "PubMed" in sources_sel:
                all_results += fetcher.search_pubmed(search_term, max_results=max_res)
            if "arXiv" in sources_sel:
                all_results += fetcher.search_arxiv(search_term, max_results=max_res)
            if "bioRxiv" in sources_sel:
                all_results += fetcher.search_biorxiv(search_term, max_results=max_res)
        st.session_state.search_results = all_results

    if st.session_state.search_results:
        res = st.session_state.search_results
        st.write(f"**{len(res)} results found**")

        if st.button("📥 Download all open-access PDFs"):
            fetcher = get_fetcher()
            rag = get_rag()
            proc = get_pdf_proc()
            prog = st.progress(0)
            dl = 0
            for i, r in enumerate(res):
                if r.get("pdf_url"):
                    try:
                        path = fetcher.download_pdf(r["pdf_url"], r["title"], str(PAPERS_DIR))
                        if path:
                            docs = proc.process_pdf(path)
                            rag.add_documents(docs, source=os.path.basename(path))
                            dl += 1
                    except Exception:
                        pass
                prog.progress((i + 1) / len(res))
            st.success(f"Downloaded {dl} PDFs to library.")

        st.divider()
        for i, r in enumerate(res):
            badge = {"PubMed": "🟢", "arXiv": "🔵", "bioRxiv": "🟠"}.get(r["source"], "⚪")
            with st.expander(f"{badge} [{r['source']}] **{r['title'][:100]}**"):
                c1, c2 = st.columns([4, 1])
                with c1:
                    if r.get("authors"):
                        st.write(f"**Authors:** {', '.join(r['authors'][:5])}")
                    if r.get("year"):
                        st.write(f"**Year:** {r['year']}")
                    if r.get("abstract"):
                        st.write(f"**Abstract:** {r['abstract'][:500]}…")
                    if r.get("doi"):
                        st.write(f"**DOI:** `{r['doi']}`")
                with c2:
                    if r.get("url"):
                        st.link_button("🔗 Open", r["url"])
                    if r.get("pdf_url"):
                        if st.button("📥 Add to Library", key=f"dl_{i}"):
                            with st.spinner("Downloading…"):
                                try:
                                    fetcher = get_fetcher()
                                    path = fetcher.download_pdf(r["pdf_url"], r["title"], str(PAPERS_DIR))
                                    if path:
                                        proc = get_pdf_proc()
                                        rag = get_rag()
                                        docs = proc.process_pdf(path)
                                        rag.add_documents(docs, source=os.path.basename(path))
                                        st.success("Added!")
                                    else:
                                        st.error("Download failed (may need manual download).")
                                except Exception as e:
                                    st.error(f"Error: {e}")
                    else:
                        st.caption("Not open access")

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 4 — BATCH ANALYSIS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_batch:
    st.header("📊 Batch Analysis")

    papers = list(PAPERS_DIR.glob("*.pdf"))
    if not papers:
        st.info("Add papers to your library first.")
    else:
        ba_left, ba_right = st.columns([1, 2])

        with ba_left:
            st.subheader("Setup")
            paper_names = [p.name for p in papers]
            sel = st.multiselect(
                f"Papers ({len(paper_names)} available)",
                paper_names,
                default=paper_names,
                key="batch_sel",
            )
            st.caption(f"{len(sel)} selected")

            analysis_type = st.radio(
                "Analysis type",
                [
                    "📋 Comprehensive Summary",
                    "🎯 PICO Extraction",
                    "🏷 Theme Analysis",
                    "🔭 Research Gaps",
                    "📊 Comparison Matrix",
                    "✍️ Literature Review (AI-generated)",
                ],
                key="analysis_type",
            )

            if "Literature Review" in analysis_type:
                review_topic = st.text_input(
                    "Review topic",
                    placeholder="e.g. chitosan-based hydrogels for wound healing",
                    key="review_topic",
                )

            run_btn = st.button("▶ Run Analysis", type="primary", disabled=not sel)

        with ba_right:
            if run_btn:
                if not status.get("available"):
                    st.error("No LLM configured. Go to ⚙️ Settings.")
                else:
                    summarizer = get_summarizer()
                    proc = get_pdf_proc()
                    results = []
                    prog = st.progress(0)
                    ph = st.empty()

                    for i, name in enumerate(sel):
                        ph.info(f"Analysing {i+1}/{len(sel)}: {name}")
                        ppath = PAPERS_DIR / name
                        try:
                            text = proc.extract_text(str(ppath))
                            atype = analysis_type

                            if "Summary" in atype:
                                r = summarizer.summarize_paper(text, name)
                            elif "PICO" in atype:
                                r = summarizer.extract_pico(text, name)
                            elif "Theme" in atype:
                                r = summarizer.extract_themes(text, name)
                            elif "Gap" in atype:
                                r = summarizer.find_gaps(text, name)
                            elif "Matrix" in atype:
                                r = summarizer.extract_for_matrix(text, name)
                            else:
                                r = summarizer.summarize_paper(text, name)

                            results.append(r)
                        except Exception as e:
                            results.append({"paper": name, "error": str(e)})
                        prog.progress((i + 1) / len(sel))

                    ph.success(f"✓ Analysis complete for {len(results)} papers.")
                    st.session_state.analysis_results = results

                    if "Literature Review" in analysis_type and results:
                        ph2 = st.empty()
                        ph2.info("Generating literature review…")
                        try:
                            topic = st.session_state.get("review_topic", "")
                            rev = summarizer.generate_literature_review(results, topic or "research papers")
                            st.session_state.review_text = rev
                            ph2.success("Literature review generated!")
                        except Exception as e:
                            ph2.warning(f"Review generation failed: {e}")

            # Display results
            if st.session_state.analysis_results:
                results = st.session_state.analysis_results
                atype = st.session_state.get("analysis_type", "")

                if "Matrix" in atype:
                    summarizer = get_summarizer()
                    df = summarizer.results_to_dataframe(results)
                    if not df.empty:
                        st.dataframe(df, use_container_width=True)
                        import pandas as pd
                        csv = df.to_csv(index=False)
                        st.download_button("⬇ Download CSV", csv, "comparison_matrix.csv", "text/csv")
                else:
                    for r in results:
                        if "error" in r:
                            st.error(f"**{r['paper']}**: {r['error']}")
                        else:
                            with st.expander(f"📄 {r.get('paper', 'Paper')}"):
                                skip = {"paper", "raw"}
                                for k, v in r.items():
                                    if k not in skip and str(v).strip():
                                        st.markdown(f"**{k}:** {v}")

                if st.session_state.review_text:
                    st.divider()
                    st.subheader("✍️ Generated Literature Review")
                    st.markdown(st.session_state.review_text)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 5 — EXPORT
# ═══════════════════════════════════════════════════════════════════════════════
with tab_export:
    st.header("📝 Export Results")

    e1, e2 = st.columns(2)
    with e1:
        what = st.radio(
            "What to export",
            ["Batch Analysis Results", "Chat Transcript", "All Paper Summaries"],
        )
        fmt = st.radio("Format", ["Word (.docx)", "PDF"], horizontal=True)
        citation = st.selectbox("Citation style", ["APA", "Vancouver", "Harvard", "IEEE"])
        include_abs = st.checkbox("Include abstracts in export", value=True)

    with e2:
        doc_title = st.text_input("Document title", value="Literature Review Summary")
        author_name = st.text_input("Your name", value="")
        institution = st.text_input("Institution / University", value="")

    if st.button("📤 Generate Document", type="primary"):
        exporter = get_exporter()
        file_path = None

        with st.spinner("Generating document…"):
            try:
                if what == "Batch Analysis Results":
                    if not st.session_state.analysis_results:
                        st.warning("Run a Batch Analysis first.")
                    else:
                        file_path = exporter.export_analysis(
                            st.session_state.analysis_results,
                            doc_title, author_name, institution,
                            fmt, citation, include_abs,
                            review_text=st.session_state.review_text,
                        )

                elif what == "Chat Transcript":
                    if not st.session_state.chat_messages:
                        st.warning("No chat messages to export.")
                    else:
                        file_path = exporter.export_chat(
                            st.session_state.chat_messages,
                            doc_title, author_name, institution,
                            fmt, citation,
                        )

                else:  # All Paper Summaries
                    papers = list(PAPERS_DIR.glob("*.pdf"))
                    if not papers:
                        st.warning("No papers in library.")
                    else:
                        summarizer = get_summarizer()
                        proc = get_pdf_proc()
                        summaries = []
                        prog = st.progress(0)
                        for i, p in enumerate(papers):
                            text = proc.extract_text(str(p))
                            s = summarizer.summarize_paper(text, p.name)
                            summaries.append(s)
                            prog.progress((i + 1) / len(papers))
                        file_path = exporter.export_analysis(
                            summaries, doc_title, author_name, institution,
                            fmt, citation, include_abs,
                        )

            except Exception as e:
                st.error(f"Export error: {e}")

        if file_path and os.path.exists(file_path):
            ext = "docx" if "Word" in fmt else "pdf"
            mime = (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if ext == "docx"
                else "application/pdf"
            )
            with open(file_path, "rb") as fh:
                st.download_button(
                    label=f"⬇ Download {os.path.basename(file_path)}",
                    data=fh.read(),
                    file_name=os.path.basename(file_path),
                    mime=mime,
                )
            st.success("Document ready — click above to download.")

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 6 — SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_settings:
    st.header("⚙️ Settings")
    cfg = st.session_state.config

    with st.expander("🤖 LLM Configuration", expanded=True):
        st.subheader("Local AI (Ollama) — recommended")
        st.markdown(
            "Install Ollama from **[ollama.ai](https://ollama.ai)**, "
            "then run in your terminal: `ollama pull llama3.1:8b`"
        )

        from modules.llm_manager import check_ollama_running, list_ollama_models

        ollama_url = st.text_input("Ollama URL", value=cfg["llm"].get("ollama_url", "http://localhost:11434"))

        if check_ollama_running(ollama_url):
            avail = list_ollama_models(ollama_url)
            st.success(f"✓ Ollama connected — {len(avail)} models available")
            if avail:
                cur = cfg["llm"].get("ollama_model", "llama3.1:8b")
                idx = avail.index(cur) if cur in avail else 0
                ollama_model = st.selectbox("Active model", avail, index=idx)
            else:
                st.warning("No models found. Run: `ollama pull llama3.1:8b`")
                ollama_model = cfg["llm"].get("ollama_model", "llama3.1:8b")
        else:
            st.warning("⚠ Ollama not running. Start Ollama or use Groq below.")
            ollama_model = st.text_input("Model name", value=cfg["llm"].get("ollama_model", "llama3.1:8b"))

        st.divider()
        st.subheader("Cloud Fallback (Groq — free tier)")
        st.markdown("Get a free API key at **[console.groq.com](https://console.groq.com)**")
        groq_key = st.text_input("Groq API Key", value=cfg["llm"].get("groq_api_key", ""), type="password")
        groq_model = st.selectbox(
            "Groq Model",
            ["llama-3.1-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768", "gemma2-9b-it"],
            index=0,
        )
        temperature = st.slider("Temperature (0 = precise, 1 = creative)", 0.0, 1.0, cfg["llm"].get("temperature", 0.3), 0.05)

    with st.expander("🔬 PubMed Settings"):
        st.caption("PubMed requires an email address. An API key increases rate limits (free).")
        pm_email = st.text_input("Your email", value=cfg["pubmed"].get("email", ""))
        pm_key = st.text_input(
            "PubMed API Key (optional)", value=cfg["pubmed"].get("api_key", ""), type="password"
        )
        st.markdown("[Get free NCBI API key →](https://www.ncbi.nlm.nih.gov/account/)")

    with st.expander("📖 RAG / Retrieval Settings"):
        chunk_size = st.slider("Chunk size (characters)", 500, 3000, cfg["retrieval"].get("chunk_size", 1000), 100)
        chunk_overlap = st.slider("Chunk overlap", 50, 500, cfg["retrieval"].get("chunk_overlap", 200), 50)
        top_k = st.slider("Chunks to retrieve per query", 3, 15, cfg["retrieval"].get("top_k", 5))

    if st.button("💾 Save Settings", type="primary"):
        new_cfg = {
            "llm": {
                "ollama_model": ollama_model,
                "ollama_url": ollama_url,
                "groq_api_key": groq_key,
                "groq_model": groq_model,
                "temperature": temperature,
            },
            "retrieval": {"chunk_size": chunk_size, "chunk_overlap": chunk_overlap, "top_k": top_k},
            "pubmed": {"email": pm_email, "api_key": pm_key},
        }
        save_config(new_cfg)
        st.session_state.config = new_cfg
        # Clear cached resources so they reload with new config
        _get_llm.clear()
        _get_rag.clear()
        st.success("✓ Settings saved. App will reload LLM on next use.")
        st.rerun()

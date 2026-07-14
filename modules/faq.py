"""Built-in FAQ + offline quick-answers for app-usage questions.

Answers common 'how do I…' questions instantly without calling the LLM.
"""

FAQ_ENTRIES = [
    {
        "q": "How do I add papers / upload PDFs?",
        "keywords": ["upload", "add paper", "add pdf", "import", "load pdf", "add file"],
        "a": "Go to the Library tab. Click 'Upload PDFs' to pick files (up to 50 at once), "
             "or 'Add Folder' to import every PDF inside a folder and its subfolders. "
             "You can also use the Fetch tab to download open-access papers from PubMed / arXiv / bioRxiv.",
    },
    {
        "q": "How do I add a whole folder of papers?",
        "keywords": ["folder", "directory", "bulk", "all my papers", "whole folder"],
        "a": "Library tab → 'Add Folder' → choose a folder. Every PDF inside it (including subfolders) "
             "is imported and indexed automatically.",
    },
    {
        "q": "How do I ask questions about my papers?",
        "keywords": ["chat", "ask question", "query", "how to chat", "ask papers"],
        "a": "Open the Chat tab and type your question. The app searches all indexed papers and answers "
             "with citations to the source paper and page number. Save useful chats with the Save button.",
    },
    {
        "q": "How do I summarize many papers at once?",
        "keywords": ["summarize", "batch", "many papers", "50 papers", "bulk summary", "summarise"],
        "a": "Batch Analysis tab → select papers (or 'Select all') → choose an analysis type "
             "(Comprehensive Summary, PICO, Themes, Research Gaps, Comparison Matrix, or Literature Review) "
             "→ click Run Analysis. Then go to Export to save the results.",
    },
    {
        "q": "How do I export to Word or PDF?",
        "keywords": ["export", "word", "docx", "pdf", "save document", "download report", "table"],
        "a": "Export tab → pick what to export, the format (Word / PDF / Word Comparison Table), "
             "a citation style (APA / Vancouver / Harvard / IEEE), then 'Generate Document'. "
             "The Exports folder opens automatically when it is done.",
    },
    {
        "q": "How do I make a comparison table of papers?",
        "keywords": ["comparison table", "compare papers", "matrix", "table of papers", "side by side"],
        "a": "First run Batch Analysis with type 'Comparison Matrix'. Then go to Export, choose "
             "'Word Comparison Table' as the format, and Generate. You get a real Word table with one row per paper.",
    },
    {
        "q": "How do I download papers from the internet?",
        "keywords": ["download", "pubmed", "arxiv", "biorxiv", "fetch", "find papers", "online"],
        "a": "Fetch tab → type a topic → tick PubMed / arXiv / bioRxiv → Search. Click 'Add' on any result "
             "to download its open-access PDF into your library, or 'Download all open-access'.",
    },
    {
        "q": "It is slow. How do I make answers faster?",
        "keywords": ["slow", "fast", "speed", "lag", "takes long", "faster"],
        "a": "Your GPU has 4 GB, so use the small model: Settings → Active model → 'llama3.2:3b' → Save. "
             "When online, add a free Groq key in Settings for the fastest, highest-quality answers.",
    },
    {
        "q": "How do I switch between offline and online AI?",
        "keywords": ["offline", "online", "groq", "internet", "cloud", "no internet"],
        "a": "Offline uses Ollama (local). For online cloud AI, add a free Groq API key in Settings "
             "(get one at console.groq.com). The app uses Ollama by default and Groq if a key is set and you go online.",
    },
    {
        "q": "Where are my files and data stored?",
        "keywords": ["where", "data", "stored", "files location", "save location", "folder location"],
        "a": "Everything stays on your PC next to ResearchPal.exe in the 'data' folder: data\\papers (your PDFs), "
             "data\\exports (Word/PDF output), data\\chroma_db (search index), data\\history.db (saved chats).",
    },
    {
        "q": "How do I change to light or dark mode?",
        "keywords": ["light mode", "dark mode", "theme", "appearance", "color", "bright"],
        "a": "Use the Light / Dark / System switch at the bottom of the left sidebar, or change the accent "
             "colour in Settings → Appearance.",
    },
    {
        "q": "The AI says 'No LLM' or won't answer.",
        "keywords": ["no llm", "not working", "error", "won't answer", "ollama not", "connect"],
        "a": "Open Ollama once from the Start menu, then reopen ResearchPal. If it still fails, add a Groq key "
             "in Settings as a fallback. Check the status badge in the sidebar — green means the AI is ready.",
    },
]


def match_faq(question: str):
    """Return the best FAQ answer if the question clearly matches one, else None."""
    if not question:
        return None
    q = question.lower()
    best, best_score = None, 0
    for entry in FAQ_ENTRIES:
        score = sum(1 for kw in entry["keywords"] if kw in q)
        # bonus if the question is short and app-usage-like
        if score > best_score:
            best, best_score = entry, score
    if best and best_score >= 1 and any(
        w in q for w in ["how", "where", "what", "can i", "do i", "is there", "slow", "fast", "error"]
    ):
        return best["a"]
    return None

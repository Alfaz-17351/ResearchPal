import fitz  # PyMuPDF
import re
from pathlib import Path
from typing import List, Dict

SUPPORTED_EXTS = {".pdf", ".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".csv"}


class PDFProcessor:
    def __init__(self, config: dict):
        self.chunk_size = config.get("chunk_size", 1000)
        self.chunk_overlap = config.get("chunk_overlap", 200)
        self.ocr = config.get("ocr", False)
        self._tess = None

    def _tesseract_ok(self) -> bool:
        if self._tess is None:
            try:
                import pytesseract
                pytesseract.get_tesseract_version()
                self._tess = True
            except Exception:
                self._tess = False
        return self._tess

    def _ocr_page(self, page) -> str:
        try:
            import pytesseract
            from PIL import Image
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            return pytesseract.image_to_string(img)
        except Exception:
            return ""

    # ── extraction (multi-format) ──────────────────────────────────────────────
    def extract_text(self, path: str) -> str:
        ext = Path(path).suffix.lower()
        if ext == ".pdf":
            doc = fitz.open(path)
            pages = [p.get_text() for p in doc]
            doc.close()
            return "\n".join(pages).strip()
        if ext == ".docx":
            return self._extract_docx(path)
        if ext in (".html", ".htm"):
            raw = Path(path).read_text(encoding="utf-8", errors="ignore")
            raw = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
            return re.sub(r"<[^>]+>", " ", raw)
        # txt / md / csv / fallback
        return Path(path).read_text(encoding="utf-8", errors="ignore")

    def _extract_docx(self, path: str) -> str:
        from docx import Document
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n\n".join(parts)

    def get_metadata(self, path: str) -> Dict:
        ext = Path(path).suffix.lower()
        if ext != ".pdf":
            head = self.extract_text(path)[:1200]
            title = ""
            for line in head.split("\n"):
                line = line.strip()
                if 20 < len(line) < 200:
                    title = line
                    break
            return {"title": title or Path(path).stem, "authors": "", "abstract": ""}

        doc = fitz.open(path)
        meta = doc.metadata or {}
        first_pages = ""
        for i, page in enumerate(doc):
            if i >= 2:
                break
            first_pages += page.get_text()
        doc.close()

        title = meta.get("title", "").strip()
        authors = meta.get("author", "").strip()
        abstract = ""
        if not title:
            for line in first_pages.split("\n")[:15]:
                line = line.strip()
                if 20 < len(line) < 200 and not line.startswith("http"):
                    title = line
                    break
        m = re.search(r"abstract\s*[:\n](.*?)(?:introduction|keywords|1\s*\.|background)",
                      first_pages, re.IGNORECASE | re.DOTALL)
        if m:
            abstract = m.group(1).strip()[:600]
        return {"title": title or Path(path).stem, "authors": authors, "abstract": abstract}

    # ── processing ─────────────────────────────────────────────────────────────
    def process_file(self, path: str) -> List[Dict]:
        filename = Path(path).name
        meta = self.get_metadata(path)
        ext = Path(path).suffix.lower()

        if ext == ".pdf":
            doc = fitz.open(path)
            full_text = ""
            ocr_ok = self.ocr and self._tesseract_ok()
            for page_num, page in enumerate(doc):
                txt = page.get_text()
                # OCR pages that are image-only (scanned) if enabled + Tesseract present
                if ocr_ok and len(txt.strip()) < 30:
                    txt = self._ocr_page(page) or txt
                full_text += f"\n[Page {page_num + 1}]\n{txt}"
            doc.close()
        else:
            full_text = self.extract_text(path)

        return self._chunk_text(full_text, filename, meta)

    # backwards-compatible alias
    def process_pdf(self, path: str) -> List[Dict]:
        return self.process_file(path)

    # ── semantic (paragraph / heading-aware) chunking ──────────────────────────
    def _chunk_text(self, text: str, source: str, metadata: Dict) -> List[Dict]:
        target = max(self.chunk_size // 6, 120)       # words per chunk
        overlap_w = max(self.chunk_overlap // 6, 20)

        blocks = re.split(r"\n\s*\n", text)            # paragraphs / sections
        chunks: List[Dict] = []
        cur: List[str] = []
        cur_words = 0
        page = 1
        cid = 0

        def emit():
            nonlocal cur, cur_words, cid
            ctext = " ".join(cur).strip()
            if not ctext:
                return
            pm = re.findall(r"\[Page (\d+)\]", ctext)
            pg = int(pm[0]) if pm else page
            ctext = re.sub(r"\[Page \d+\]", "", ctext).strip()
            chunks.append({
                "text": ctext, "source": source, "page": pg, "chunk_id": cid,
                "title": metadata.get("title", source), "authors": metadata.get("authors", ""),
            })
            cid += 1

        for blk in blocks:
            blk = blk.strip()
            if not blk:
                continue
            pm = re.findall(r"\[Page (\d+)\]", blk)
            if pm:
                page = int(pm[-1])

            words = blk.split()
            # very large single block: hard-split it
            if len(words) > target * 1.6:
                if cur:
                    emit(); cur, cur_words = [], 0
                for i in range(0, len(words), target):
                    cur = words[i:i + target]
                    cur_words = len(cur)
                    emit()
                cur, cur_words = [], 0
                continue

            if cur_words + len(words) > target and cur:
                emit()
                tail = " ".join(cur).split()[-overlap_w:]
                cur = [" ".join(tail)]
                cur_words = len(tail)

            cur.append(blk)
            cur_words += len(words)

        emit()
        return chunks

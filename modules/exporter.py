import os
from datetime import datetime
from typing import List, Dict

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_ORIENT


class Exporter:
    def __init__(self, exports_dir: str):
        self.exports_dir = exports_dir
        os.makedirs(exports_dir, exist_ok=True)

    # ── Public API ───────────────────────────────────────────────────────────

    def export_analysis(
        self,
        results: List[Dict],
        title: str,
        author: str,
        institution: str,
        fmt: str,
        citation_style: str,
        include_abstracts: bool = True,
        review_text: str = "",
    ) -> str:
        if "Word" in fmt:
            return self._analysis_docx(results, title, author, institution, include_abstracts, review_text)
        return self._analysis_pdf(results, title, author, institution, include_abstracts, review_text)

    def export_chat(
        self,
        messages: List[Dict],
        title: str,
        author: str,
        institution: str,
        fmt: str,
        citation_style: str,
    ) -> str:
        if "Word" in fmt:
            return self._chat_docx(messages, title, author, institution)
        return self._chat_pdf(messages, title, author, institution)

    def export_comparison_table(
        self,
        results: List[Dict],
        title: str,
        author: str,
        institution: str,
        citation_style: str = "APA",
    ) -> str:
        """Build a landscape Word doc with one comparison table: a row per paper."""
        doc = Document()

        # Landscape for a wide table
        sec = doc.sections[0]
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = sec.page_height, sec.page_width
        sec.left_margin = sec.right_margin = Inches(0.6)

        h = doc.add_heading(title or "Comparison of Papers", level=1)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if author or institution:
            sub = doc.add_paragraph(" | ".join(x for x in [author, institution] if x))
            sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_paragraph(f"Generated {datetime.now().strftime('%B %d, %Y')} · ResearchPal · {len(results)} papers")

        # Decide columns from the data
        skip = {"paper", "raw", "error"}
        preferred = ["Title", "Authors", "Year", "Objective", "Aim", "Study Design", "Design",
                     "Sample", "Population", "Methods", "Materials", "Key Results", "Findings",
                     "Outcomes", "Conclusion", "Limitations"]
        present = []
        for r in results:
            for k in r:
                if k not in skip and k not in present and str(r.get(k, "")).strip():
                    present.append(k)
        columns = [c for c in preferred if c in present]
        for c in present:
            if c not in columns:
                columns.append(c)
        columns = columns[:6] if columns else ["Summary"]

        headers = ["#", "Paper"] + columns
        table = doc.add_table(rows=1, cols=len(headers))
        try:
            table.style = "Light Grid Accent 1"
        except Exception:
            table.style = "Table Grid"

        # Header row
        hdr = table.rows[0].cells
        for j, head in enumerate(headers):
            hdr[j].text = head
            for p in hdr[j].paragraphs:
                for run in p.runs:
                    run.font.bold = True
                    run.font.size = Pt(9)

        # Data rows
        for i, r in enumerate(results, 1):
            cells = table.add_row().cells
            cells[0].text = str(i)
            cells[1].text = self._short(r.get("paper", f"Paper {i}"))
            for j, col in enumerate(columns, start=2):
                val = str(r.get(col, "")).strip()
                if col == "Summary" and not val:
                    val = str(r.get("raw", "")).strip()
                cells[j].text = val[:500] if val else "—"
            for c in cells:
                for p in c.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8)

        path = self._filepath("Comparison_Table", "docx")
        doc.save(path)
        return path

    def export_comparison_xlsx(
        self, results: List[Dict], title: str, author: str = "", institution: str = "",
        citation_style: str = "APA",
    ) -> str:
        """One Excel sheet: a row per paper, comparison columns."""
        import re as _re
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        _ill = _re.compile(r"[\000-\010]|[\013-\014]|[\016-\037]")
        _clean = lambda s: _ill.sub("", str(s))

        skip = {"paper", "raw", "error"}
        preferred = ["Title", "Authors", "Year", "Objective", "Aim", "Study Design", "Design",
                     "Sample", "Population", "Methods", "Materials", "Key Results", "Findings",
                     "Outcomes", "Conclusion", "Limitations"]
        present = []
        for r in results:
            for k in r:
                if k not in skip and k not in present and str(r.get(k, "")).strip():
                    present.append(k)
        columns = [c for c in preferred if c in present] + [c for c in present if c not in preferred]
        columns = columns[:8] if columns else ["Summary"]

        wb = Workbook()
        ws = wb.active
        ws.title = "Comparison"
        headers = ["#", "Paper"] + columns
        ws.append(headers)
        hf = PatternFill("solid", fgColor="1F6AA5")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = hf
            cell.alignment = Alignment(wrap_text=True, vertical="center")

        for i, r in enumerate(results, 1):
            row = [i, self._short(r.get("paper", f"Paper {i}"))]
            for col in columns:
                val = str(r.get(col, "")).strip() or (str(r.get("raw", "")).strip() if col == "Summary" else "")
                row.append(_clean(val[:1000]))
            ws.append(row)

        ws.freeze_panes = "A2"
        for col in ws.columns:
            w = min(max((len(str(c.value or "")) for c in col), default=10) + 2, 55)
            ws.column_dimensions[col[0].column_letter].width = w
        for r_ in range(2, ws.max_row + 1):
            for c_ in ws[r_]:
                c_.alignment = Alignment(wrap_text=True, vertical="top")

        path = self._filepath("Comparison_Table", "xlsx")
        wb.save(path)
        return path

    @staticmethod
    def _short(name: str) -> str:
        name = os.path.splitext(os.path.basename(str(name)))[0]
        return name[:60]

    # ── Word exports ─────────────────────────────────────────────────────────

    def _analysis_docx(
        self,
        results: List[Dict],
        title: str,
        author: str,
        institution: str,
        include_abstracts: bool,
        review_text: str,
    ) -> str:
        doc = Document()
        self._title_page(doc, title, author, institution)

        # Table of contents
        doc.add_heading("Contents", level=1)
        for i, r in enumerate(results, 1):
            doc.add_paragraph(f"{i}. {r.get('paper', f'Paper {i}')}")
        if review_text:
            doc.add_paragraph(f"{len(results) + 1}. Generated Literature Review")
        doc.add_page_break()

        # Paper summaries
        for i, r in enumerate(results, 1):
            if "error" in r:
                doc.add_heading(f"{i}. {r['paper']} — ERROR", level=2)
                doc.add_paragraph(r["error"])
                continue

            doc.add_heading(f"{i}. {r.get('paper', f'Paper {i}')}", level=2)

            skip = {"paper", "raw"}
            for key, value in r.items():
                if key in skip or not str(value).strip():
                    continue
                p = doc.add_paragraph()
                run = p.add_run(f"{key}: ")
                run.bold = True
                run.font.size = Pt(11)
                p.add_run(str(value))

            doc.add_paragraph("")

        # Optional literature review section
        if review_text:
            doc.add_page_break()
            doc.add_heading("Generated Literature Review", level=1)
            doc.add_paragraph(review_text)

        # References
        doc.add_page_break()
        doc.add_heading("References", level=1)
        for i, r in enumerate(results, 1):
            if "error" not in r:
                authors = r.get("Authors", r.get("First Author", ""))
                year = r.get("Year", "n.d.")
                title_text = r.get("Title", r.get("paper", f"Paper {i}"))
                doc.add_paragraph(f"[{i}] {authors} ({year}). {title_text}.")

        path = self._filepath("Analysis", "docx")
        doc.save(path)
        return path

    def _chat_docx(
        self, messages: List[Dict], title: str, author: str, institution: str
    ) -> str:
        doc = Document()
        self._title_page(doc, title, author, institution)
        doc.add_heading("Chat Transcript", level=1)

        for msg in messages:
            role = msg["role"].capitalize()
            p = doc.add_paragraph()
            run = p.add_run(f"{role}: ")
            run.bold = True
            if role == "Assistant":
                run.font.color.rgb = RGBColor(0x1F, 0x77, 0xB4)
            p.add_run(msg["content"])
            doc.add_paragraph("")

        path = self._filepath("Chat", "docx")
        doc.save(path)
        return path

    # ── PDF exports ──────────────────────────────────────────────────────────

    def _analysis_pdf(
        self,
        results: List[Dict],
        title: str,
        author: str,
        institution: str,
        include_abstracts: bool,
        review_text: str,
    ) -> str:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        # Title page
        pdf.set_font("Helvetica", "B", 20)
        self._mc(pdf, 10, self._safe(title), "C")
        if author:
            pdf.set_font("Helvetica", "", 12)
            self._mc(pdf, 8, f"By: {self._safe(author)}", "C")
        if institution:
            pdf.set_font("Helvetica", "", 11)
            self._mc(pdf, 7, self._safe(institution), "C")
        pdf.set_font("Helvetica", "I", 10)
        self._mc(pdf, 7, f"Generated: {datetime.now().strftime('%B %d, %Y')} | ResearchPal", "C")
        pdf.add_page()

        skip = {"paper", "raw"}
        for i, r in enumerate(results, 1):
            if "error" in r:
                pdf.set_font("Helvetica", "B", 13)
                self._mc(pdf, 8, f"{i}. {self._safe(r['paper'])} [ERROR]")
                continue

            pdf.set_font("Helvetica", "B", 13)
            self._mc(pdf, 8, f"{i}. {self._safe(r.get('paper', f'Paper {i}'))}")
            pdf.ln(2)

            for key, value in r.items():
                if key in skip or not str(value).strip():
                    continue
                pdf.set_font("Helvetica", "B", 10)
                self._mc(pdf, 6, f"{key}:")
                pdf.set_font("Helvetica", "", 10)
                self._mc(pdf, 6, self._safe(str(value)[:600]))
            pdf.ln(6)

        if review_text:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 14)
            self._mc(pdf, 8, "Generated Literature Review")
            pdf.set_font("Helvetica", "", 11)
            self._mc(pdf, 7, self._safe(review_text))

        path = self._filepath("Analysis", "pdf")
        pdf.output(path)
        return path

    def _chat_pdf(
        self, messages: List[Dict], title: str, author: str, institution: str
    ) -> str:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        pdf.set_font("Helvetica", "B", 16)
        self._mc(pdf, 10, self._safe(title), "C")
        pdf.ln(8)

        for msg in messages:
            role = msg["role"].capitalize()
            pdf.set_font("Helvetica", "B", 11)
            self._mc(pdf, 7, f"{role}:")
            pdf.set_font("Helvetica", "", 10)
            self._mc(pdf, 6, self._safe(msg["content"][:1200]))
            pdf.ln(4)

        path = self._filepath("Chat", "pdf")
        pdf.output(path)
        return path

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _title_page(self, doc: Document, title: str, author: str, institution: str):
        for _ in range(3):
            doc.add_paragraph("")

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(title)
        r.bold = True
        r.font.size = Pt(22)

        if author:
            ap = doc.add_paragraph()
            ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ap.add_run(f"Prepared by: {author}").font.size = Pt(13)

        if institution:
            ip = doc.add_paragraph()
            ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ip.add_run(institution).font.size = Pt(12)

        dp = doc.add_paragraph()
        dp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        dp.add_run(
            f"Generated: {datetime.now().strftime('%B %d, %Y')}  |  ResearchPal"
        ).font.size = Pt(11)

        doc.add_page_break()

    def _mc(self, pdf, h: float, text: str, align: str = "L"):
        """Safe multi_cell: reset X to left margin and use full effective width.
        Avoids fpdf2 'Not enough horizontal space' after centered cells."""
        pdf.set_x(pdf.l_margin)
        width = pdf.epw if pdf.epw > 0 else 0
        pdf.multi_cell(width, h, text if text else " ", align=align)

    def _safe(self, text: str) -> str:
        return text.encode("latin-1", errors="replace").decode("latin-1")

    def _filepath(self, prefix: str, ext: str) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return os.path.join(self.exports_dir, f"ResearchPal_{prefix}_{ts}.{ext}")

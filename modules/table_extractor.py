"""Extract tables from PDFs (via PyMuPDF) and write them to Excel (.xlsx)."""

import os
import re
import fitz
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

# Control chars openpyxl/Excel forbid in cells
_ILLEGAL = re.compile(r"[\000-\010]|[\013-\014]|[\016-\037]")


def _clean(s) -> str:
    return _ILLEGAL.sub("", "" if s is None else str(s)).strip()


def extract_tables(pdf_path: str):
    """Return list of {page, index, data(DataFrame-like rows), n_cols}."""
    out = []
    doc = fitz.open(pdf_path)
    try:
        for pno in range(len(doc)):
            page = doc[pno]
            try:
                finder = page.find_tables()
            except Exception:
                continue
            for ti, tbl in enumerate(finder.tables):
                try:
                    rows = tbl.extract()  # list of rows (list of cell strings)
                except Exception:
                    continue
                # keep only real tables
                rows = [[_clean(c) for c in r] for r in rows]
                if len(rows) >= 2 and max((len(r) for r in rows), default=0) >= 2:
                    out.append({"page": pno + 1, "index": ti + 1, "rows": rows})
    finally:
        doc.close()
    return out


def tables_to_xlsx(tables, out_path: str, source_name: str = "") -> str:
    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="1F6AA5")
    header_font = Font(bold=True, color="FFFFFF")

    if not tables:
        ws = wb.create_sheet("No tables")
        ws["A1"] = f"No tables detected in {source_name or 'this PDF'}."
        wb.save(out_path)
        return out_path

    for t in tables:
        name = f"p{t['page']}_t{t['index']}"[:31]
        ws = wb.create_sheet(name)
        rows = t["rows"]
        for ri, row in enumerate(rows):
            ws.append(row)
            if ri == 0:
                for cell in ws[ws.max_row]:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(wrap_text=True, vertical="center")
        # auto width (capped)
        for col in ws.columns:
            width = min(max((len(str(c.value or "")) for c in col), default=8) + 2, 50)
            ws.column_dimensions[col[0].column_letter].width = width

    wb.save(out_path)
    return out_path


def extract_to_xlsx(pdf_path: str, out_dir: str) -> tuple:
    """Convenience: extract + save. Returns (xlsx_path, table_count)."""
    tables = extract_tables(pdf_path)
    base = os.path.splitext(os.path.basename(pdf_path))[0][:50]
    out_path = os.path.join(out_dir, f"Tables_{base}.xlsx")
    tables_to_xlsx(tables, out_path, base)
    return out_path, len(tables)

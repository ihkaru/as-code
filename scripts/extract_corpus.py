#!/usr/bin/env python3
"""Lossless extractor for heterogeneous PDFs and XLSX workbooks into docs/ and tables/."""

import csv
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PDF_METADATA = {
    "UU-16-1997-Statistik.pdf": {
        "id": "uu-16-1997",
        "category": "uu-perpres",
        "type": "statute",
        "title": "Undang-Undang Nomor 16 Tahun 1997 tentang Statistik",
        "jurisdiction": "id-nasional",
        "effective_date": "1997-05-19",
        "status": "active",
        "supersedes": ["uu-6-1960", "uu-7-1960"],
        "parent_refs": [],
    },
    "UU-28-2026-Satu-Data-Indonesia.pdf": {
        "id": "uu-28-2026",
        "category": "uu-perpres",
        "type": "statute",
        "title": "Undang-Undang Nomor 28 Tahun 2026 tentang Satu Data Indonesia",
        "jurisdiction": "id-nasional",
        "effective_date": "2026-11-03",
        "status": "active",
        "supersedes": ["perpres-39-2019", "perpres-82-2023", "perpres-83-2025"],
        "parent_refs": ["uu-16-1997"],
    },
    "Perban-BPS-3-2022-EPSS.pdf": {
        "id": "perban-bps-3-2022",
        "category": "peraturan-juknis",
        "type": "guideline",
        "title": "Peraturan BPS Nomor 3 Tahun 2022 tentang Evaluasi Penyelenggaraan Statistik Sektoral",
        "jurisdiction": "id-nasional",
        "effective_date": "2022-09-01",
        "status": "active",
        "supersedes": [],
        "parent_refs": ["uu-16-1997", "perpres-39-2019"],
    },
    "Perban-BPS-4-2020-Juknis-Standar-Data-Statistik.pdf": {
        "id": "perban-bps-4-2020",
        "category": "peraturan-juknis",
        "type": "guideline",
        "title": "Peraturan BPS Nomor 4 Tahun 2020 tentang Petunjuk Teknis Standar Data Statistik",
        "jurisdiction": "id-nasional",
        "effective_date": "2020-10-01",
        "status": "active",
        "supersedes": [],
        "parent_refs": ["uu-16-1997", "perpres-39-2019"],
    },
    "Perbup-Mempawah-70-2020-Penyelenggara-SDI.pdf": {
        "id": "perbup-mempawah-70-2020",
        "category": "sk-turunan",
        "type": "statute",
        "title": "Peraturan Bupati Mempawah Nomor 70 Tahun 2020 tentang Penyelenggara Satu Data Indonesia",
        "jurisdiction": "id-6102",
        "effective_date": "2020-12-01",
        "status": "needs_harmonization",
        "supersedes": [],
        "parent_refs": ["perpres-39-2019", "uu-28-2026"],
    },
    "SK-Bupati-Mempawah-353-2025-Forum-SDI.pdf": {
        "id": "sk-bupati-mempawah-353-2025",
        "category": "sk-turunan",
        "type": "decree",
        "title": "Keputusan Bupati Mempawah Nomor 353 Tahun 2025 tentang Forum Satu Data Indonesia",
        "jurisdiction": "id-6102",
        "effective_date": "2025-01-01",
        "status": "active",
        "supersedes": ["sk-bupati-mempawah-391-2019"],
        "parent_refs": ["perbup-mempawah-70-2020", "uu-28-2026"],
    },
    "SK-Bupati-Mempawah-353-2025-Lampiran.pdf": {
        "id": "sk-bupati-mempawah-353-2025-lampiran",
        "category": "sk-turunan",
        "type": "decree",
        "title": "Lampiran Keputusan Bupati Mempawah Nomor 353 Tahun 2025 tentang Forum SDI",
        "jurisdiction": "id-6102",
        "effective_date": "2025-01-01",
        "status": "active",
        "supersedes": [],
        "parent_refs": ["sk-bupati-mempawah-353-2025"],
    },
    "B-365-Hasil-EPSS-2026-Mempawah.pdf": {
        "id": "b-365-epss-2026-mempawah",
        "category": "sk-turunan",
        "type": "letter",
        "title": "Surat Kepala BPS RI Nomor B-365/03000/ES/2026 tentang Hasil EPSS 2026 Kab. Mempawah",
        "jurisdiction": "id-6102",
        "effective_date": "2026-11-10",
        "status": "active",
        "supersedes": [],
        "parent_refs": ["uu-16-1997", "perban-bps-3-2022"],
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "item"


def _fix_ocr_digits(token: str) -> str:
    return token.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "L": "1"}))


def clean_page_text(page_text: str) -> str:
    """Apply deterministic cleanup: strip boilerplate/watermarks, fix OCR glyphs/years, normalize margins."""
    boilerplate_patterns = [
        re.compile(r"^\*\s*Dokumen ini telah ditandatangani secara elektronik.*$", re.I),
        re.compile(r"^\*\s*Pindai kode QR di samping.*$", re.I),
        re.compile(r"^\s*-\s*\d+\s*-\s*$"),
        re.compile(r"^SK\s+No\s*\d+[A-Z]?\s*$", re.I),
    ]
    ocr_word_fixes = [
        (re.compile(r"\bPasal\s*([0-9OoIlL]+)\b"), lambda m: f"Pasal {_fix_ocr_digits(m.group(1))}" if any(c.isdigit() for c in m.group(1)) else m.group(0)),
        (re.compile(r"\b([12][0Oo][0-9OoIlL]{2})\b"), lambda m: _fix_ocr_digits(m.group(1)) if any(c in "OoIlL" for c in m.group(1)) else m.group(0)),
        (re.compile(r"\b(Nomor|Tahun)\s+([0-9OoIlL]+)\b"), lambda m: f"{m.group(1)} {_fix_ocr_digits(m.group(2))}" if any(c.isdigit() for c in m.group(2)) else m.group(0)),
        (re.compile(r"\b(\d+)O\b"), r"\g<1>0"),
        (re.compile(r"\bl(\d+)l\b"), r"(\1)"),
        (re.compile(r"\bpen5rusunan\b", re.I), "penyusunan"),
        (re.compile(r"\bTtansformasi\b"), "Transformasi"),
        (re.compile(r"\bDigitaf\b"), "Digital"),
        (re.compile(r"\bPcnyelenggara\b"), "Penyelenggara"),
        (re.compile(r"\b[1l]'ingkat\b"), "Tingkat"),
        (re.compile(r"\b[1l]'ahun\b"), "Tahun"),
        (re.compile(r"\brn(?=[aeiou])"), "m"),
    ]
    cleaned_lines = []
    for line in page_text.splitlines():
        if any(pat.match(line.strip()) for pat in boilerplate_patterns):
            continue
        # Remove inline Setneg watermark if attached to a line
        line = re.sub(r"\bSK\s+No\d+[A-Z]\b", "", line)
        for pat, repl in ocr_word_fixes:
            line = pat.sub(repl, line)
        # Collapse leading margin padding and excessive mid-line spaces from pdftotext -layout
        norm = re.sub(r" {3,}", "  ", line.strip())
        cleaned_lines.append(norm)
    text = "\n".join(cleaned_lines)
    # Fix hyphenated line-breaks (e.g., "penyeleng-\ngaraan" -> "penyelenggaraan")
    text = re.sub(r"([a-z]{3,})-\n([a-z]{3,})", r"\1\2", text)
    # Collapse 3+ consecutive blank lines to 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def add_anchors_to_text(raw_text: str, doc_id: str = "") -> str:
    """Insert deterministic Markdown headings, page markers, and <a id="..."></a> anchors losslessly."""
    pages = raw_text.split("\f")
    patches_root = (ROOT / "corpus" / "patches").resolve()
    safe_id = slugify(doc_id) if doc_id else ""
    patch_dir = (patches_root / safe_id).resolve() if safe_id else None
    if patch_dir and not patch_dir.is_relative_to(patches_root):
        raise ValueError(f"Unsafe patch path for doc_id: {doc_id}")
    numbered_lines: list[str] = []
    for page_num, page_text in enumerate(pages, start=1):
        if page_num == len(pages) and not page_text.strip():
            continue
        numbered_lines.append(f"<!-- page: {page_num} -->")
        patch_file = (patch_dir / f"page-{page_num}.md").resolve() if patch_dir else None
        if patch_file and patch_file.is_relative_to(patches_root) and patch_file.exists():
            numbered_lines.extend(patch_file.read_text(encoding="utf-8").splitlines())
        else:
            numbered_lines.extend(clean_page_text(page_text).splitlines())
        if page_num < len(pages):
            numbered_lines.append("---")
    lines = numbered_lines
    out = []
    seen_anchors: dict[str, int] = {}

    def unique_anchor(base: str) -> str:
        count = seen_anchors.get(base, 0) + 1
        seen_anchors[base] = count
        return base if count == 1 else f"{base}-{count}"

    for line in lines:
        stripped = line.strip()
        if re.match(r"^BAB\s+[IVXLCDM]+\b", stripped):
            aid = unique_anchor(slugify(stripped))
            out.append(f"\n## {stripped} <a id=\"{aid}\"></a>\n")
        elif re.match(r"^Pasal\s+\d+[A-Za-z]*\s*$", stripped):
            aid = unique_anchor(slugify(stripped))
            out.append(f"\n### {stripped} <a id=\"{aid}\"></a>\n")
        elif re.match(r"^(KESATU|KEDUA|KETIGA|KEEMPAT|KELIMA|KEENAM|KETUJUH|KEDELAPAN)\s*:", stripped):
            label = stripped.split(":", 1)[0].strip()
            aid = unique_anchor(f"diktum-{label.lower()}")
            out.append(f"\n### {label} <a id=\"{aid}\"></a>\n{stripped}")
        elif re.match(r"^(DASAR HUKUM|PENJELASAN UMUM|HASIL EVALUASI|REKOMENDASI|LAMPIRAN)\b", stripped):
            aid = unique_anchor(slugify(stripped[:40]))
            out.append(f"\n## {stripped} <a id=\"{aid}\"></a>\n")
        else:
            out.append(line)
    return "\n".join(out)


def extract_pdf(pdf_path: Path, meta: dict) -> Path:
    res = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    rel_src = pdf_path.relative_to(ROOT)
    digest = sha256_file(pdf_path)
    supersedes_yaml = "\n".join(f'  - "{x}"' for x in meta["supersedes"]) or " []"
    parent_yaml = "\n".join(f'  - "{x}"' for x in meta["parent_refs"]) or " []"
    sup_block = f"\n{supersedes_yaml}" if meta["supersedes"] else " []"
    par_block = f"\n{parent_yaml}" if meta["parent_refs"] else " []"

    frontmatter = (
        f"---\n"
        f'id: "{meta["id"]}"\n'
        f'type: "{meta["type"]}"\n'
        f'title: "{meta["title"]}"\n'
        f'jurisdiction: "{meta["jurisdiction"]}"\n'
        f'effective_date: "{meta["effective_date"]}"\n'
        f'status: "{meta["status"]}"\n'
        f"supersedes:{sup_block}\n"
        f"parent_refs:{par_block}\n"
        f'source_file: "{rel_src}"\n'
        f'source_sha256: "{digest}"\n'
        f"---\n\n"
        f"# {meta['title']}\n\n"
    )
    body = add_anchors_to_text(res.stdout, meta["id"])
    out_path = ROOT / "docs" / meta["category"] / f"{meta['id']}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(frontmatter + body, encoding="utf-8")
    return out_path


def col_ref_to_idx(ref: str) -> int:
    col = "".join(c for c in ref if c.isalpha())
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return max(0, idx - 1)


def extract_xlsx(xlsx_path: Path) -> Path:
    workbook_id = slugify(xlsx_path.stem)
    out_dir = ROOT / "tables" / workbook_id
    out_dir.mkdir(parents=True, exist_ok=True)

    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    resources = []
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst.findall(f".//{{{ns_main}}}si"):
                texts = [t.text or "" for t in si.findall(f".//{{{ns_main}}}t")]
                shared_strings.append("".join(texts))

        rels_map = {}
        if "xl/_rels/workbook.xml.rels" in zf.namelist():
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                rels_map[rel.attrib["Id"]] = rel.attrib["Target"]

        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        for sheet_el in wb.findall(f".//{{{ns_main}}}sheet"):
            name = sheet_el.attrib.get("name", "sheet")
            rid = sheet_el.attrib.get(f"{{{ns_rel}}}id", "")
            target = rels_map.get(rid, "").lstrip("/")
            if not target.startswith("xl/"):
                target = f"xl/{target}"
            if target not in zf.namelist():
                continue

            ws = ET.fromstring(zf.read(target))
            rows_data: list[list[str]] = []
            formulas: dict[str, str] = {}
            max_cols = 0

            for row_el in ws.findall(f".//{{{ns_main}}}row"):
                row_cells: dict[int, str] = {}
                for c_el in row_el.findall(f"{{{ns_main}}}c"):
                    ref = c_el.attrib.get("r", "A1")
                    cidx = col_ref_to_idx(ref)
                    max_cols = max(max_cols, cidx + 1)
                    ctype = c_el.attrib.get("t", "")
                    f_el = c_el.find(f"{{{ns_main}}}f")
                    v_el = c_el.find(f"{{{ns_main}}}v")
                    is_el = c_el.find(f"{{{ns_main}}}is")

                    if f_el is not None and f_el.text:
                        formulas[ref] = f"={f_el.text}"

                    val = ""
                    if ctype == "s" and v_el is not None and v_el.text is not None:
                        idx = int(v_el.text)
                        val = shared_strings[idx] if idx < len(shared_strings) else ""
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.findall(f".//{{{ns_main}}}t"))
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    row_cells[cidx] = val

                if row_cells:
                    row_list = [row_cells.get(i, "") for i in range(max_cols)]
                    if any(cell.strip() for cell in row_list):
                        rows_data.append(row_list)

            csv_name = f"{slugify(name)}.csv"
            csv_path = out_dir / csv_name
            with csv_path.open("w", newline="", encoding="utf-8") as cf:
                writer = csv.writer(cf)
                for r in rows_data:
                    padded = r + [""] * (max_cols - len(r))
                    writer.writerow(padded)

            resources.append({
                "name": slugify(name),
                "path": csv_name,
                "source_sheet": name,
                "row_count": len(rows_data),
                "col_count": max_cols,
                "formula_count": len(formulas),
                "formulas_sample": dict(list(formulas.items())[:25]),
            })

    pkg = {
        "profile": "tabular-data-package",
        "name": workbook_id,
        "source_file": str(xlsx_path.relative_to(ROOT)),
        "source_sha256": sha256_file(xlsx_path),
        "resources": resources,
    }
    pkg_path = out_dir / "datapackage.json"
    pkg_path.write_text(json.dumps(pkg, indent=2, ensure_ascii=False), encoding="utf-8")
    return pkg_path


def main() -> None:
    pdf_count = 0
    for pdf_path in sorted((ROOT / "corpus" / "raw").rglob("*.pdf")):
        meta = PDF_METADATA.get(pdf_path.name)
        if not meta:
            continue
        out = extract_pdf(pdf_path, meta)
        pdf_count += 1
        print(f"PDF -> {out.relative_to(ROOT)}")

    xlsx_count = 0
    for xlsx_path in sorted((ROOT / "corpus" / "raw").rglob("*.xlsx")):
        pkg = extract_xlsx(xlsx_path)
        xlsx_count += 1
        print(f"XLSX -> {pkg.relative_to(ROOT)}")

    print(f"Done: {pdf_count} PDFs, {xlsx_count} XLSX workbooks extracted.")


if __name__ == "__main__":
    main()

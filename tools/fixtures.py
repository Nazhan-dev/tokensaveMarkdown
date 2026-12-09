"""Build small, valid test documents without extra writer dependencies.

Used by ``scripts/make_samples.py`` and the test suite. DOCX and PDF are
written directly as OOXML and PDF syntax so no writer library is required.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"


# --------------------------------------------------------------------------- DOCX


def build_docx(
    path: Path,
    title: str,
    paragraphs: list[str],
    bullets: list[str] | None = None,
    table: list[list[str]] | None = None,
) -> Path:
    body: list[str] = [_docx_paragraph(title, "Heading1")]
    body.extend(_docx_paragraph(text) for text in paragraphs)
    body.extend(_docx_paragraph(item, "ListBullet") for item in (bullets or []))
    if table:
        body.append(_docx_table(table))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:body>'
        + "".join(body)
        + "<w:sectPr/></w:body></w:document>"
    )

    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="ListBullet">'
        '<w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/></w:style>'
        "</w:styles>"
    )

    numbering = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:numbering xmlns:w="{W_NS}">'
        '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0">'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/>'
        '<w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr>'
        "</w:lvl></w:abstractNum>"
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        "</w:numbering>"
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{CT_NS}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
        "</Types>"
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )

    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
        "</Relationships>"
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", document_rels)
        archive.writestr("word/styles.xml", styles)
        archive.writestr("word/numbering.xml", numbering)
    return path


def _docx_paragraph(text: str, style: str | None = None) -> str:
    ppr = ""
    if style == "ListBullet":
        ppr = (
            '<w:pPr><w:pStyle w:val="ListBullet"/>'
            '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
        )
    elif style:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
    return (
        f"<w:p>{ppr}<w:r><w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r></w:p>"
    )


def _docx_table(rows: list[list[str]]) -> str:
    trs = []
    for row in rows:
        cells = "".join(
            "<w:tc><w:p><w:r><w:t xml:space=\"preserve\">"
            + escape(str(cell))
            + "</w:t></w:r></w:p></w:tc>"
            for cell in row
        )
        trs.append(f"<w:tr>{cells}</w:tr>")
    return "<w:tbl>" + "".join(trs) + "</w:tbl>"


# --------------------------------------------------------------------------- PDF


def build_pdf(path: Path, pages: list[list[str]], title: str | None = None) -> Path:
    """Write a minimal valid PDF with Helvetica text and no images."""
    streams = [_pdf_text_stream(lines) for lines in pages] or [_pdf_text_stream([])]
    return _write_pdf(path, streams, title)


def build_pdf_table(path: Path, rows: list[list[str]], title: str | None = None) -> Path:
    """Write a one-page PDF containing a ruled grid table."""
    return _write_pdf(path, [_pdf_table_stream(rows or [[""]])], title)


def _write_pdf(path: Path, streams: list[bytes], title: str | None) -> Path:
    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    page_numbers = [4 + 2 * index for index in range(len(streams))]
    kids = " ".join(f"{number} 0 R" for number in page_numbers)
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(streams)} >>".encode("latin-1")
    )
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )

    for index, stream in enumerate(streams):
        page_number = 4 + 2 * index
        content_number = page_number + 1
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                "/Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {content_number} 0 R >>"
            ).encode("latin-1")
        )
        objects.append(stream)

    info_number = len(objects) + 1
    if title:
        objects.append(
            f"<< /Title ({_pdf_escape(title)}) /Producer (TokenSave fixtures) >>".encode(
                "latin-1"
            )
        )

    data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0] * (len(objects) + 1)
    for number, body in enumerate(objects, start=1):
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"

    xref_offset = len(data)
    data += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    data += b"0000000000 65535 f \n"
    for number in range(1, len(objects) + 1):
        data += f"{offsets[number]:010d} 00000 n \n".encode("ascii")

    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R"
    if title:
        trailer += f" /Info {info_number} 0 R"
    trailer += " >>\n"
    data += trailer.encode("ascii")
    data += f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii")

    path.write_bytes(bytes(data))
    return path


def _pdf_text_stream(lines: list[str]) -> bytes:
    if not lines:
        return b"<< /Length 0 >>\nstream\n\nendstream"
    commands = ["BT", "/F1 12 Tf", "72 720 Td", "16 TL"]
    for line in lines:
        commands.append(f"({_pdf_escape(line)}) Tj T*")
    commands.append("ET")
    payload = "\n".join(commands).encode("latin-1", errors="replace")
    return (
        b"<< /Length " + str(len(payload)).encode("ascii") + b" >>\nstream\n" + payload + b"\nendstream"
    )


def _pdf_table_stream(rows: list[list[str]]) -> bytes:
    x0, top, row_height, col_width = 72.0, 700.0, 24.0, 110.0
    columns = max(len(row) for row in rows)
    width = col_width * columns
    height = row_height * len(rows)
    bottom = top - height

    commands = [f"{x0} {bottom} {width} {height} re S"]
    for index in range(1, len(rows)):
        y = top - index * row_height
        commands.append(f"{x0} {y} m {x0 + width} {y} l S")
    for index in range(1, columns):
        x = x0 + index * col_width
        commands.append(f"{x} {bottom} m {x} {top} l S")

    for row_index, row in enumerate(rows):
        baseline = top - row_index * row_height - 16
        for col_index, cell in enumerate(row):
            x = x0 + col_index * col_width + 5
            commands.append(
                f"BT /F1 10 Tf {x} {baseline} Td ({_pdf_escape(str(cell))}) Tj ET"
            )

    payload = "\n".join(commands).encode("latin-1", errors="replace")
    return (
        b"<< /Length " + str(len(payload)).encode("ascii") + b" >>\nstream\n" + payload + b"\nendstream"
    )


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


# --------------------------------------------------------------------------- PPTX / XLSX


def build_pptx(path: Path, slides: list[dict]) -> Path:
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    for data in slides:
        if data.get("table"):
            slide = presentation.slides.add_slide(presentation.slide_layouts[5])
            slide.shapes.title.text = data.get("title", "")
            rows = data["table"]
            shape = slide.shapes.add_table(
                len(rows), len(rows[0]), Inches(0.6), Inches(1.8), Inches(8.6), Inches(3.2)
            )
            for row_index, row in enumerate(rows):
                for col_index, value in enumerate(row):
                    shape.table.cell(row_index, col_index).text = str(value)
        else:
            slide = presentation.slides.add_slide(presentation.slide_layouts[1])
            slide.shapes.title.text = data.get("title", "")
            bullets = data.get("bullets") or []
            body = slide.placeholders[1].text_frame
            if bullets:
                body.text = bullets[0]
                for bullet in bullets[1:]:
                    paragraph = body.add_paragraph()
                    paragraph.text = bullet
            else:
                body.text = ""
    presentation.save(path)
    return path


def build_xlsx(path: Path, sheets: list[tuple[str, list[list[object]]]]) -> Path:
    from openpyxl import Workbook

    workbook = Workbook()
    default = workbook.active
    for index, (name, rows) in enumerate(sheets):
        sheet = default if index == 0 else workbook.create_sheet()
        sheet.title = name
        for row in rows:
            sheet.append(row)
    workbook.save(path)
    return path


# --------------------------------------------------------------------------- HTML


def build_html(path: Path, title: str, body: str) -> Path:
    path.write_text(
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<title>{escape(title)}</title></head><body>{body}</body></html>\n",
        encoding="utf-8",
    )
    return path

"""Build the editable English contribution from report.md and the four SVG sources.

Optional authoring dependencies: python-docx, Playwright and Microsoft Edge.
No browser, renderer, or third-party package is needed for the software cases.
"""
import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Mm, Pt, RGBColor
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = "https://github.com/MXH814/self-correcting-robotic-clothes-folding-system"
BLACK = RGBColor(0, 0, 0)
WIDTHS = {
    "Stop check": [49, 55, 66],
    "Detector on B": [43, 34, 47, 46],
    "Browser measurement": [72, 33, 26, 39],
    "Development stage": [40, 54, 76],
    "Earlier limitation": [40, 51, 79],
    "Decision": [42, 45, 83],
    "Case": [15, 51, 104],
    "Test": [44, 59, 67],
    "Source": [60, 55, 55],
    "Contact": [21, 24, 17, 15, 23, 28, 22, 20],
}


def font(item, size=None, bold=None):
    item.font.name = "Times New Roman"
    item.font.color.rgb = BLACK
    if size is not None:
        item.font.size = Pt(size)
    if bold is not None:
        item.font.bold = bold
    props = item.element.get_or_add_rPr()
    face = props.find(qn("w:rFonts"))
    for key in list(face.attrib):
        if "theme" in key.lower():
            del face.attrib[key]
    face.set(qn("w:eastAsia"), "宋体")
    face.set(qn("w:cs"), "Times New Roman")
    for prop in props.findall(qn("w:color")):
        prop.attrib.clear()
        prop.set(qn("w:val"), "000000")


def write(paragraph, line, version, size=12, bold=False):
    for chunk in re.split(r"(\[[^\]]+\]\([^)]+\))", line):
        if not chunk:
            continue
        matched = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", chunk)
        run = paragraph.add_run(matched[1] if matched else chunk)
        font(run, size, bold)
        if matched:
            url = matched[2]
            if not url.startswith("https://"):
                target = (HERE / url).resolve(strict=True)
                url = BASE + "/blob/" + version + "/" + quote(target.relative_to(ROOT).as_posix())
            run.underline = True
            link = OxmlElement("w:hyperlink")
            link.set(qn("r:id"), paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True))
            link.append(run._r)
            paragraph._p.append(link)


def scaffold(doc):
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(20)
    section.top_margin = section.bottom_margin = Mm(20)
    section.header_distance = section.footer_distance = Mm(10)
    for style in doc.styles:
        if hasattr(style, "font"):
            font(style)
    for name, size in (("Normal", 12), ("Title", 19), ("Heading 1", 16),
                       ("Heading 2", 16), ("Heading 3", 13)):
        style = doc.styles[name]
        font(style, size, name != "Normal")
        fmt = style.paragraph_format
        fmt.line_spacing, fmt.space_before = 1.1, Pt(6 if name == "Heading 3" else 0)
        fmt.space_after = Pt(6)
        fmt.keep_with_next = name != "Normal"
        for border in style.element.xpath("./w:pPr/w:pBdr"):
            border.getparent().remove(border)
    for area, left, right in (
        (section.header, "System Analysis and Design", "Assignment 3, Group 3"),
        (section.footer, "Integration draft, 16 December 2026", "Page "),
    ):
        p = area.paragraphs[0]
        p.style = "Normal"
        p.paragraph_format.tab_stops.add_tab_stop(Mm(170), WD_TAB_ALIGNMENT.RIGHT)
        font(p.add_run(left + "\t" + right), 10)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    number = p.add_run("1")
    font(number, 10)
    field.append(number._r)
    p._p.append(field)
    doc.core_properties.title = "Self-Correcting Robotic Clothes Folding System"
    doc.core_properties.author = "Group 3"
    doc.core_properties.subject = "Design refinement, prototype and evaluation"


def table(doc, lines, version):
    rows = [[field.strip() for field in line.strip("|").split("|")] for line in lines]
    widths = WIDTHS[rows[0][0]]
    assert sum(widths) == 170 and all(len(row) == len(widths) for row in rows)
    align = [s.endswith(":") for s in rows.pop(1)]
    item = doc.add_table(rows=0, cols=len(widths))
    item.autofit = False
    for col, width in zip(item.columns, widths):
        col.width = Mm(width)
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "bottom", "insideH"):
        rule = OxmlElement("w:" + side)
        for k, v in {"val": "single", "sz": "6" if side != "insideH" else "4", "color": "000000"}.items():
            rule.set(qn("w:" + k), v)
        borders.append(rule)
    item._tbl.tblPr.append(borders)
    for index, row in enumerate(rows):
        tr = item.add_row()
        props = tr._tr.get_or_add_trPr()
        props.append(OxmlElement("w:cantSplit"))
        if not index:
            props.append(OxmlElement("w:tblHeader"))
        for i, (cell, value) in enumerate(zip(tr.cells, row)):
            cell.width = Mm(widths[i])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if align[i] else WD_ALIGN_PARAGRAPH.LEFT
            fmt = p.paragraph_format
            fmt.space_before = fmt.space_after = Pt(3 if len(widths) > 3 else 4)
            fmt.line_spacing = 1.04
            fmt.keep_with_next = index == 0
            write(p, value, version, 10.5 if len(widths) > 4 else 11, not index)


def figures(directory):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=2)
        for stem in ("logical", "deployment", "technology", "sequence"):
            page.goto((HERE / (stem + ".svg")).as_uri())
            page.evaluate("document.fonts.ready")
            page.locator("svg").screenshot(path=str(directory / (stem + ".png")))
        browser.close()


def build(output, version):
    doc = Document()
    scaffold(doc)
    lines = iter((HERE / "report.md").read_text(encoding="utf8").splitlines())
    with TemporaryDirectory() as tmp:
        pictures = Path(tmp)
        figures(pictures)
        for line in lines:
            if not line or line.startswith("Group 3, Assignment 3."):
                continue
            if line.startswith("#"):
                prefix, content = line.split(" ", 1)
                level = len(prefix) - 1
                p = doc.add_heading("", level)
                if level in (1, 2) and content != "1 Summary":
                    p.paragraph_format.page_break_before = True
                write(p, content, version, [19, 16, 16, 13][level], True)
            elif line.startswith("!["):
                alt, image = re.fullmatch(r"!\[([^\]]+)\]\(([^)]+)\)", line).groups()
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                shape = p.add_run().add_picture(str(pictures / Path(image).with_suffix(".png")), width=Mm(170))
                shape._inline.docPr.set("descr", alt)
            elif line.startswith("|"):
                data = [line]
                for row in lines:
                    if not row:
                        break
                    assert row.startswith("|")
                    data.append(row)
                table(doc, data, version)
            elif line.startswith("```"):
                code = []
                for command in lines:
                    if command.startswith("```"):
                        break
                    code.append(command)
                p = doc.add_paragraph()
                p.paragraph_format.keep_together = True
                p.paragraph_format.left_indent = Mm(5)
                write(p, "\n".join(code), version, 11)
            else:
                write(doc.add_paragraph(), line, version)
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("xb") as stream:
        doc.save(stream)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--revision", required=True, help="Full Git revision containing the linked evidence")
    args = cli.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.revision):
        cli.error("Use a full Git commit SHA.")
    build(args.out, args.revision)

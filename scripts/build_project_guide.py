from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output" / "DASF_Project_Guide"
SCREEN_DIR = OUT_DIR / "screenshots"
OUTPUT = OUT_DIR / "DASF_Project_Website_Complete_Guide.docx"

# compact_reference_guide preset, with a named brand-palette override derived
# from the DASF user interface. Geometry and spacing remain preset-exact.
BRAND_GREEN = "0F6B52"
DARK_GREEN = "102A23"
PALE_GREEN = "EAF3EF"
LIGHT_GRAY = "F2F4F7"
MID_GRAY = "66736F"
INK = "17231F"
WHITE = "FFFFFF"
GOLD = "A86409"
RED = "9B1C1C"
TABLE_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
CELL_START_END_DXA = 120
CELL_TOP_BOTTOM_DXA = 80


def rgb(hex_value: str) -> RGBColor:
    return RGBColor.from_string(hex_value)


def set_run_font(run, size: float | None = None, color: str | None = None,
                 bold: bool | None = None, italic: bool | None = None,
                 name: str = "Calibri") -> None:
    run.font.name = name
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:ascii"), name)
    run._element.rPr.rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = rgb(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = CELL_TOP_BOTTOM_DXA,
                     start: int = CELL_START_END_DXA,
                     bottom: int = CELL_TOP_BOTTOM_DXA,
                     end: int = CELL_START_END_DXA) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa: int) -> None:
    cell.width = Inches(width_dxa / 1440)
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_borders(table, color: str = "D6DEDA", size: int = 6) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = borders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            borders.append(el)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)


def fix_table_geometry(table, widths_dxa: list[int]) -> None:
    if sum(widths_dxa) != TABLE_WIDTH_DXA:
        raise ValueError(f"Column widths must sum to {TABLE_WIDTH_DXA}")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(TABLE_WIDTH_DXA))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            set_cell_width(cell, widths_dxa[index])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("Page ")
    set_run_font(run, 9, MID_GRAY)
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char1, instr, fld_char2])


def set_bottom_border(paragraph, color: str = "CBD8D2", size: int = 8) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "5")
    bottom.set(qn("w:color"), color)
    p_bdr.append(bottom)


def configure_styles(doc: Document) -> None:
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal.font.size = Pt(11)
    normal.font.color.rgb = rgb(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    normal.paragraph_format.widow_control = True

    heading_specs = {
        "Heading 1": (16, BRAND_GREEN, 18, 10),
        "Heading 2": (13, BRAND_GREEN, 14, 7),
        "Heading 3": (12, DARK_GREEN, 10, 5),
    }
    for style_name, (size, color, before, after) in heading_specs.items():
        style = styles[style_name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.widow_control = True

    caption = styles["Caption"]
    caption.font.name = "Calibri"
    caption._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    caption._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    caption.font.size = Pt(9)
    caption.font.italic = True
    caption.font.color.rgb = rgb(MID_GRAY)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_before = Pt(3)
    caption.paragraph_format.space_after = Pt(8)
    caption.paragraph_format.keep_with_next = False


def add_numbering(doc: Document) -> tuple[int, int]:
    numbering = doc.part.numbering_part.element
    existing_abstract = [int(x.get(qn("w:abstractNumId"))) for x in numbering.findall(qn("w:abstractNum"))]
    abstract_id = max(existing_abstract, default=0) + 1

    def make_abstract(num_id: int, fmt: str, text: str, font: str | None = None) -> None:
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(num_id))
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "singleLevel")
        abstract.append(multi)
        lvl = OxmlElement("w:lvl")
        lvl.set(qn("w:ilvl"), "0")
        start = OxmlElement("w:start")
        start.set(qn("w:val"), "1")
        lvl.append(start)
        num_fmt = OxmlElement("w:numFmt")
        num_fmt.set(qn("w:val"), fmt)
        lvl.append(num_fmt)
        lvl_text = OxmlElement("w:lvlText")
        lvl_text.set(qn("w:val"), text)
        lvl.append(lvl_text)
        suff = OxmlElement("w:suff")
        suff.set(qn("w:val"), "tab")
        lvl.append(suff)
        p_pr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), "540")
        tabs.append(tab)
        p_pr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "540")
        ind.set(qn("w:hanging"), "270")
        p_pr.append(ind)
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "80")
        spacing.set(qn("w:line"), "300")
        spacing.set(qn("w:lineRule"), "auto")
        p_pr.append(spacing)
        lvl.append(p_pr)
        if font:
            r_pr = OxmlElement("w:rPr")
            r_fonts = OxmlElement("w:rFonts")
            r_fonts.set(qn("w:ascii"), font)
            r_fonts.set(qn("w:hAnsi"), font)
            r_pr.append(r_fonts)
            lvl.append(r_pr)
        abstract.append(lvl)
        numbering.append(abstract)

    make_abstract(abstract_id, "bullet", "•", "Calibri")
    make_abstract(abstract_id + 1, "decimal", "%1.")

    existing_num = [int(x.get(qn("w:numId"))) for x in numbering.findall(qn("w:num"))]
    first_num_id = max(existing_num, default=0) + 1
    for index, abs_id in enumerate((abstract_id, abstract_id + 1)):
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(first_num_id + index))
        abstract_ref = OxmlElement("w:abstractNumId")
        abstract_ref.set(qn("w:val"), str(abs_id))
        num.append(abstract_ref)
        numbering.append(num)
    return first_num_id, first_num_id + 1


def apply_numbering(paragraph, num_id: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = p_pr.find(qn("w:numPr"))
    if num_pr is None:
        num_pr = OxmlElement("w:numPr")
        p_pr.append(num_pr)
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num = OxmlElement("w:numId")
    num.set(qn("w:val"), str(num_id))
    num_pr.extend([ilvl, num])


def restart_numbering(doc: Document, base_num_id: int) -> int:
    numbering = doc.part.numbering_part.element
    base = None
    for candidate in numbering.findall(qn("w:num")):
        if candidate.get(qn("w:numId")) == str(base_num_id):
            base = candidate
            break
    if base is None:
        raise ValueError(f"Unknown numbering id: {base_num_id}")
    abstract_ref = base.find(qn("w:abstractNumId"))
    abstract_id = abstract_ref.get(qn("w:val"))
    existing = [int(x.get(qn("w:numId"))) for x in numbering.findall(qn("w:num"))]
    new_id = max(existing, default=0) + 1
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(new_id))
    new_ref = OxmlElement("w:abstractNumId")
    new_ref.set(qn("w:val"), abstract_id)
    num.append(new_ref)
    level_override = OxmlElement("w:lvlOverride")
    level_override.set(qn("w:ilvl"), "0")
    start_override = OxmlElement("w:startOverride")
    start_override.set(qn("w:val"), "1")
    level_override.append(start_override)
    num.append(level_override)
    numbering.append(num)
    return new_id


def add_bullet(doc: Document, text: str, bullet_num_id: int, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph()
    apply_numbering(p, bullet_num_id)
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run_font(r1, bold=True)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run_font(r2)
    else:
        set_run_font(p.add_run(text))


def add_numbered(doc: Document, text: str, decimal_num_id: int) -> None:
    p = doc.add_paragraph()
    apply_numbering(p, decimal_num_id)
    set_run_font(p.add_run(text))


def add_kicker(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text.upper())
    set_run_font(r, 9, BRAND_GREEN, bold=True)


def add_body(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run_font(r1, bold=True)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run_font(r2)
    else:
        set_run_font(p.add_run(text))


def add_callout(doc: Document, title: str, body: str, fill: str = PALE_GREEN,
                title_color: str = BRAND_GREEN) -> None:
    table = doc.add_table(rows=1, cols=1)
    fix_table_geometry(table, [TABLE_WIDTH_DXA])
    set_table_borders(table, color=fill, size=4)
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    set_run_font(r, 11, title_color, bold=True)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    set_run_font(p2.add_run(body), 10.5, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_figure(doc: Document, filename: str, caption: str, width: float = 6.5) -> None:
    path = SCREEN_DIR / filename
    if not path.exists():
        raise FileNotFoundError(path)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_picture(str(path), width=Inches(width))
    cap = doc.add_paragraph(style="Caption")
    cap.add_run(caption)


def add_comparison_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[int]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    fix_table_geometry(table, widths)
    set_table_borders(table)
    header_row = table.rows[0]
    set_repeat_table_header(header_row)
    prevent_row_split(header_row)
    for index, text in enumerate(headers):
        cell = header_row.cells[index]
        set_cell_shading(cell, "E8EEF5")
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_run_font(p.add_run(text), 10, DARK_GREEN, bold=True)
    for row_values in rows:
        row = table.add_row()
        prevent_row_split(row)
        for index, text in enumerate(row_values):
            cell = row.cells[index]
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            set_run_font(p.add_run(text), 9.5, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_page_break(doc: Document) -> None:
    # Sections flow naturally so a table or callout that needs one extra row
    # does not leave an almost-empty continuation page behind.
    return None


def configure_page(section) -> None:
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)


def configure_header_footer(section) -> None:
    section.different_first_page_header_footer = True
    header = section.header
    p = header.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(p.add_run("DASF PROJECT GUIDE"), 9, BRAND_GREEN, bold=True)
    set_bottom_border(p, "CBD8D2", 6)
    footer = section.footer
    fp = footer.paragraphs[0]
    fp.paragraph_format.space_before = Pt(2)
    set_bottom_border(fp, "CBD8D2", 4)
    add_page_field(fp)

    first_footer = section.first_page_footer
    pff = first_footer.paragraphs[0]
    pff.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(pff.add_run("Research prototype · Not a medical device"), 9, MID_GRAY)


def add_cover(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(38)
    p.paragraph_format.space_after = Pt(12)
    r = p.add_run("DASF")
    set_run_font(r, 18, BRAND_GREEN, bold=True)
    p2 = doc.add_paragraph()
    p2.paragraph_format.space_before = Pt(52)
    p2.paragraph_format.space_after = Pt(10)
    r2 = p2.add_run("Dynamic Agentic Scout Framework")
    set_run_font(r2, 31, DARK_GREEN, bold=True)
    p3 = doc.add_paragraph()
    p3.paragraph_format.space_after = Pt(24)
    r3 = p3.add_run("Complete Project Website, UI & Functionality Guide")
    set_run_font(r3, 16, BRAND_GREEN, bold=True)
    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(0)
    rule.paragraph_format.space_after = Pt(28)
    set_bottom_border(rule, BRAND_GREEN, 12)
    p4 = doc.add_paragraph()
    p4.paragraph_format.space_after = Pt(20)
    r4 = p4.add_run(
        "A plain-language walkthrough of the problem, the solution, both execution modes, "
        "dynamic agent orchestration, every major interface module, basic testing, architecture, "
        "privacy boundaries, and the current verified status."
    )
    set_run_font(r4, 13, INK)
    add_callout(
        doc,
        "The one-sentence explanation",
        "DASF first decides how a deidentified clinical research case should be analyzed, then creates only the bounded specialist team that case needs, reconciles the findings, and shows the full evidence trail.",
        fill=PALE_GREEN,
    )
    p5 = doc.add_paragraph()
    p5.paragraph_format.space_before = Pt(60)
    p5.paragraph_format.space_after = Pt(3)
    set_run_font(p5.add_run("Prepared for the DASF project team"), 11, DARK_GREEN, bold=True)
    p6 = doc.add_paragraph()
    p6.paragraph_format.space_after = Pt(0)
    set_run_font(p6.add_run(date(2026, 8, 26).strftime("%d %B %Y")), 10, MID_GRAY)


def build_document() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    configure_styles(doc)
    for section in doc.sections:
        configure_page(section)
        configure_header_footer(section)
    bullet_id, decimal_id = add_numbering(doc)

    add_cover(doc)
    doc.add_page_break()

    add_kicker(doc, "01 · Project overview")
    doc.add_heading("The problem, in simple terms", level=1)
    add_body(
        doc,
        "Clinical research cases are rarely neat. Information can be missing, measurements can use inconsistent units, symptoms can span several specialties, and the correct analytical method is not always obvious. A conventional application often starts with one fixed model and immediately asks what disease or score it predicts. That can create false certainty when the data does not actually support that model."
    )
    add_body(
        doc,
        "The project therefore tackles a more fundamental question: before interpreting the evidence, how should this particular case be analyzed?"
    )
    doc.add_heading("How DASF solves it", level=2)
    for text in [
        "Accepts structured fields, symptoms, conditions, a deidentified note, and optional timestamped observations.",
        "Profiles completeness, units/ranges, uncertainty, modality coverage, complexity, temporal coverage, and rare-case signals.",
        "Selects one analytical paradigm—supervised, unsupervised, statistical, rule-based, or causal—before prediction.",
        "Builds a case-specific blueprint containing core guardrails plus only the useful domain specialists.",
        "Executes every approved agent independently with bounded inputs and tools, then retires it after its finding is committed.",
        "Uses a separate consensus engine to reconcile conflicts, abstentions, and four analytics tiers.",
        "Shows the route, roster, execution events, evidence influence, confidence factors, rejected alternatives, and safety gates.",
        "Stores a local audit record so a previous run can be reopened and reviewed.",
    ]:
        add_bullet(doc, text, bullet_id)
    add_callout(
        doc,
        "What the system does not do",
        "It does not diagnose a patient, prescribe treatment, suggest a medication or dose, replace a clinician, or claim emergency-care authority. It is a research and education prototype for transparent evidence support.",
        fill="FDEEEE",
        title_color=RED,
    )
    doc.add_heading("Current implementation status", level=2)
    add_comparison_table(
        doc,
        ["Area", "Verified status", "Evidence"],
        [
            ["Website", "Working locally", "Guided UI, two modes, streaming trace, results, history"],
            ["Automated tests", "14 passed", "Profiler, router, agents, API, provider, fallback and blocking"],
            ["Code checks", "Passed", "Ruff and JavaScript syntax checks"],
            ["Benchmark models", "Ready", "UCI heart and early-diabetes logistic baselines"],
            ["Live AI path", "Verified", "gpt-5.6-luna, low reasoning, independent calls and fallback"],
        ],
        [1800, 1800, 5760],
    )
    add_page_break(doc)

    add_kicker(doc, "02 · End-to-end behavior")
    doc.add_heading("What happens after a user enters a case", level=1)
    steps = [
        "Intake validates a bounded, deidentified request.",
        "The Data Profiler evaluates quality, completeness, uncertainty, ranges, modalities, temporal coverage, and rare-case signals.",
        "Deterministic safety rules run before any optional AI request.",
        "The Paradigm Router scores five possible methods and records why the alternatives lost.",
        "The Blueprint Generator combines mandatory guardrails with case-specific specialists and validates every role/tool against an allowlist.",
        "The Coordinator provisions the approved roster and executes the agents independently.",
        "The Consensus Engine produces descriptive, diagnostic-hypothesis, predictive, and clinician-review tiers while keeping conflicts and abstentions visible.",
        "The Explainability Engine builds the decision trace, confidence decomposition, model influence, rejected alternatives, and consistency checks.",
        "A complete JSON audit record is written locally and the UI renders the result.",
    ]
    for step in steps:
        add_numbered(doc, step, decimal_id)
    doc.add_heading("Two execution modes", level=2)
    add_comparison_table(
        doc,
        ["Question", "Deterministic mode", "AI agent team mode"],
        [
            ["External calls", "None", "Planner + one call per approved agent + bounded consensus writer"],
            ["Core engine", "Local rules, models and specialist functions", "Same local engine remains authoritative"],
            ["AI model", "Not used", "OpenAI gpt-5.6-luna with low reasoning"],
            ["Transparency", "Every local lifecycle event is shown", "Each Luna request, provider result and fallback is shown"],
            ["Privacy step", "Always local", "Per-run deidentification confirmation required"],
            ["Failure behavior", "Explicit abstention or warning", "Unsafe/failed AI text is rejected; local baseline remains"],
        ],
        [1650, 3500, 4210],
    )
    add_callout(
        doc,
        "Why this is genuinely dynamic",
        "The system does not display a fixed fake roster. It scores the case, selects a paradigm, evaluates specialist triggers, generates a blueprint, approves only allowlisted roles, provisions them, records their lifecycle, and rejects agents that the evidence cannot support. Different cases therefore produce different methods, rosters, abstentions and explanations.",
    )
    add_page_break(doc)

    add_kicker(doc, "03 · Website walkthrough")
    doc.add_heading("Case setup and first screen", level=1)
    add_body(
        doc,
        "The left workspace collects the evidence. A user can begin with a synthetic demonstration case or enter a new deidentified case. The main canvas explains the research boundary and previews the four major phases: profile, route, provision, and reconcile/explain."
    )
    add_figure(
        doc,
        "01-case-setup-and-modes.png",
        "Figure 1. Initial DASF workspace: deidentified case setup, synthetic examples, model/provider status, research boundary, and the end-to-end workflow preview.",
    )
    doc.add_heading("What the input supports", level=2)
    for text in [
        "Basic context: title, age, sex at birth, symptoms and known conditions.",
        "Common observations: blood pressure, heart rate, oxygen saturation, glucose, BMI, cholesterol and maximum heart rate.",
        "Expandable benchmark fields for compatible public-data models.",
        "A deidentified clinical note for context, uncertainty and the research question.",
        "Advanced JSON for richer observations, timelines and research scenarios.",
    ]:
        add_bullet(doc, text, bullet_id)
    add_page_break(doc)

    add_kicker(doc, "04 · Choosing an execution mode")
    doc.add_heading("Deterministic versus transparent AI-agent mode", level=1)
    add_body(
        doc,
        "The mode selector makes the choice explicit for every run. Deterministic mode stays completely local. Selecting AI agent team reveals exactly what can be sent externally, which model and reasoning level are configured, and a mandatory deidentification confirmation."
    )
    add_figure(
        doc,
        "02-ai-mode-data-boundary.png",
        "Figure 2. AI-agent mode is selected. The UI discloses the external-data boundary, model (gpt-5.6-luna), low reasoning, deidentification requirement, and deterministic safety fallback before the run can start.",
    )
    add_callout(
        doc,
        "API-key protection",
        "The OpenAI key is read only by the backend from the Git-ignored .env file. It is never returned to the browser, placed in the page, stored in browser storage, or included in screenshots and audit output.",
    )
    add_page_break(doc)

    add_kicker(doc, "05 · Completed run")
    doc.add_heading("Summary, route and pipeline", level=1)
    add_body(
        doc,
        "After analysis, the result opens with the selected paradigm, number of provisioned agents, evidence confidence, runtime, and a six-stage pipeline strip. The expanded transparency panel begins with the real backend trace."
    )
    add_figure(
        doc,
        "03-run-summary-and-pipeline.png",
        "Figure 3. A completed deterministic anomaly-cluster review: unsupervised route, eight approved agents, 69% evidence confidence, 81 ms runtime, pipeline status, and the beginning of the 36-event execution trace.",
    )
    doc.add_heading("How to interpret these headline numbers", level=2)
    for text in [
        "Routing fit is the router's support for the selected analytical method; it is not diagnostic confidence.",
        "Evidence confidence combines quality, completeness, uncertainty, agreement, conflict and abstention factors.",
        "Runtime measures this application run and varies by machine, mode, number of agents and provider latency.",
        "Agent count is the approved roster for this case, not a fixed decorative number.",
    ]:
        add_bullet(doc, text, bullet_id)
    add_page_break(doc)

    add_kicker(doc, "06 · Dynamic team generation")
    doc.add_heading("Generated agent blueprint", level=1)
    add_body(
        doc,
        "Core guardrails are always present: data quality, clinical safety, clinical reasoning and safe next-action translation. Additional specialists appear only when case features and routing signals justify them. Every card shows why the role was selected, the fields it may read, its bounded tools, its source, status and visible conclusion."
    )
    add_figure(
        doc,
        "05-generated-agent-blueprint.png",
        "Figure 4. The generated roster distinguishes core guardrails from case-specific specialists. The screenshot also shows the data profile and the scored paradigm alternatives above the roster.",
    )
    doc.add_heading("Examples of conditional specialists", level=2)
    add_comparison_table(
        doc,
        ["Specialist", "Typical trigger", "Purpose"],
        [
            ["Cardiology Scout", "Cardiac symptoms or heart-specific fields", "Reconcile heart evidence and compatible model context"],
            ["Metabolic Scout", "Metabolic symptoms or observations", "Review diabetes/metabolic evidence and model context"],
            ["Rare-Case Scout", "High rare-case routing signal", "Flag atypical or unresolved patterns—not disease probability"],
            ["Anomaly Scout", "Unsupervised route", "Compare unusual feature combinations without assigning a label"],
            ["Temporal Scout", "Timestamped observations", "Review trajectories, change and temporal coverage"],
            ["Causal Review Agent", "Intervention-aware timeline", "Check assumptions for before/after or causal analysis"],
            ["Multimorbidity Integrator", "Several coexisting conditions", "Reconcile cross-condition evidence and contradictions"],
        ],
        [1800, 2940, 4620],
    )
    add_page_break(doc)

    add_kicker(doc, "07 · Four analytics tiers")
    doc.add_heading("One run, four separate questions", level=1)
    add_body(
        doc,
        "Each tier can complete, remain partial, abstain, or escalate independently. This prevents a missing predictive model from hiding useful descriptive information or allowing an unsupported prediction."
    )
    add_figure(
        doc,
        "06-four-tier-analytics.png",
        "Figure 5. The four-tier result. Here the descriptive and evidence-support tiers complete, prediction explicitly abstains because model coverage is insufficient, and the final tier limits itself to clinician verification and targeted data completion.",
    )
    add_comparison_table(
        doc,
        ["Tier", "Question answered", "Allowed output"],
        [
            ["1 · Descriptive", "What does the case contain?", "Quality, completeness, modalities, ranges and observed patterns"],
            ["2 · Diagnostic-hypothesis", "What may the evidence support?", "Bounded hypotheses and contradictions; no established diagnosis"],
            ["3 · Predictive", "Can a compatible model produce a research score?", "Dataset-specific score with model card, or explicit abstention"],
            ["4 · Clinician-review", "What should be reviewed next?", "Safety escalation, data acquisition and clinician-review actions only"],
        ],
        [1800, 3420, 4140],
    )
    add_page_break(doc)

    add_kicker(doc, "08 · Explainability and auditability")
    doc.add_heading("Why the result can be inspected", level=1)
    add_body(
        doc,
        "The explainability module exposes what influenced the result without pretending to reveal private model chain-of-thought. It separates associative model influence from causal claims and makes negative evidence visible."
    )
    add_figure(
        doc,
        "07-explainability-and-safety-gates.png",
        "Figure 6. Explainability view: feature influence or abstention, confidence decomposition, the selected and rejected routing alternatives, and machine-verifiable cross-tier safety checks.",
    )
    doc.add_heading("What remains visible", level=2)
    for text in [
        "Permitted input field names and bounded tool identifiers for every agent.",
        "Planner, provisioning, running, completed, skipped, failed and retired lifecycle events.",
        "Provider/model/effort metadata and whether a finding came from deterministic or AI execution.",
        "Latency, fallback reasons, visible outputs, conflicts and abstentions.",
        "Input hash, module versions, provider metadata and the persisted local audit ID.",
    ]:
        add_bullet(doc, text, bullet_id)
    add_page_break(doc)

    add_kicker(doc, "09 · Local history")
    doc.add_heading("Reopen and compare previous runs", level=1)
    add_body(
        doc,
        "Every completed run is saved locally as a JSON audit record and appears in Recent research runs. The list shows the case title, execution mode, selected paradigm, confidence and timestamp. Opening a row restores the full structured result and trace."
    )
    add_figure(
        doc,
        "08-local-audit-history.png",
        "Figure 7. Local audit history across multiple synthetic scenarios and paradigms. The stored records are ignored by Git and are intended for reproducibility and review.",
    )
    add_callout(
        doc,
        "Audit does not mean production governance",
        "A production clinical system would still require authentication, encryption, access control, retention policy, key management, monitoring, institutional review and a formal data-protection assessment.",
        fill="FFF6E6",
        title_color=GOLD,
    )
    add_page_break(doc)

    add_kicker(doc, "10 · Basic test guide")
    doc.add_heading("How to see the project working", level=1)
    add_callout(
        doc,
        "Fastest start",
        "From PowerShell in the project folder, run: powershell -ExecutionPolicy Bypass -File .\\scripts\\start.ps1 — then open http://127.0.0.1:8000. API documentation is available at http://127.0.0.1:8000/docs.",
    )
    doc.add_heading("First five-minute test", level=2)
    basic_test_num_id = restart_numbering(doc, decimal_id)
    for text in [
        "Leave Deterministic selected. This makes no external API request.",
        "Choose Synthetic cardiometabolic review from Demonstration case.",
        "Click Run deterministic analysis.",
        "Confirm the page shows the supervised route, a generated roster, four tiers, explainability and a local audit ID.",
        "Expand Execution transparency and inspect the planner, routing, agent and consensus events.",
        "Open Recent research runs and reopen the completed case.",
    ]:
        add_numbered(doc, text, basic_test_num_id)
    doc.add_heading("Four useful demonstration cases", level=2)
    add_comparison_table(
        doc,
        ["Case", "Expected route", "What it demonstrates"],
        [
            ["Cardiometabolic review", "Supervised", "Compatible model coverage plus heart/metabolic specialists"],
            ["Anomaly-cluster review", "Unsupervised", "Rare/unresolved pattern, anomaly team and predictive abstention"],
            ["Emergency-rule demonstration", "Rule-based", "Safety precedence and restricted next actions"],
            ["Before/after causal review", "Causal", "Timeline-aware assumption checks and cautious interpretation"],
        ],
        [2500, 1800, 5060],
    )
    doc.add_heading("Testing AI-agent mode", level=2)
    ai_test_num_id = restart_numbering(doc, decimal_id)
    for text in [
        "Use only synthetic or fully deidentified evidence.",
        "Select AI agent team and read the External AI data use panel.",
        "Confirm deidentification for that run, then start the transparent AI team.",
        "Watch the trace show planning, each independent Luna-low specialist call, local validation and any fallback.",
        "Compare the result with deterministic mode: scores, routing, safety and tool permissions remain locally authoritative.",
    ]:
        add_numbered(doc, text, ai_test_num_id)
    add_page_break(doc)

    add_kicker(doc, "11 · AI architecture")
    doc.add_heading("How the Luna-low agent team actually works", level=1)
    add_body(
        doc,
        "The application does not ask one opaque model call to invent and run a hidden autonomous hierarchy. Local code orchestrates a transparent sequence of independent, schema-constrained Responses API calls."
    )
    ai_arch_num_id = restart_numbering(doc, decimal_id)
    for text in [
        "Local intake, profiling, safety and routing run first.",
        "A Luna-low planning call may propose optional specialist roles using only allowed role identifiers and bounded context.",
        "The local blueprint engine combines those proposals with deterministic triggers and rejects anything outside the role/tool allowlists.",
        "A deterministic baseline is computed for every approved agent before AI enrichment.",
        "Each approved specialist receives its own gpt-5.6-luna request with reasoning.effort=low, a small structured-output schema and store=false.",
        "Local validators reject output that crosses diagnosis, certainty, medication, dosage, procedure or treatment boundaries.",
        "If a request fails or a narrative is unsafe, the UI records the failure and retains that specialist's deterministic baseline.",
        "A final bounded Luna call may improve wording for the tier narratives; local scores, safety, routing and confidence cannot be changed.",
    ]:
        add_numbered(doc, text, ai_arch_num_id)
    doc.add_heading("Authoritative components", level=2)
    add_comparison_table(
        doc,
        ["Local code owns", "Luna may assist with"],
        [
            ["Emergency rules and treatment boundary", "Proposing allowlisted optional roles"],
            ["Paradigm scores and rejection reasons", "Evidence-grounded specialist narration"],
            ["Model feature mapping and probabilities", "Readable structured summaries"],
            ["Role/tool permissions and concurrency", "Bounded consensus wording"],
            ["Confidence, conflicts, abstention and persistence", "No direct action outside the response schema"],
        ],
        [4680, 4680],
    )
    add_callout(
        doc,
        "Verified live behavior",
        "A real synthetic AI-agent run completed with one planning call, nine independent specialist calls and one consensus call. Eight AI narratives passed local validation; one temporal narrative was rejected and visibly fell back to its deterministic baseline. The run recorded 40 execution events and completed in about 16.8 seconds.",
    )
    add_page_break(doc)

    add_kicker(doc, "12 · Technology and repository")
    doc.add_heading("Implementation map", level=1)
    add_comparison_table(
        doc,
        ["Layer", "Main location", "Responsibility"],
        [
            ["API", "src/dasf/api.py", "FastAPI health, analysis, streaming and run-history endpoints"],
            ["Schemas", "src/dasf/schemas.py", "Bounded Pydantic requests, results and provider structures"],
            ["Profiler/router", "profiler.py · router.py", "Evidence quality and five-paradigm selection"],
            ["Blueprint/agents", "blueprint.py · agents.py", "Dynamic role triggers, allowlists and bounded executors"],
            ["Coordinator", "orchestrator.py", "Lifecycle, concurrency, failure isolation and trace emission"],
            ["AI provider", "providers.py", "OpenAI Responses calls, Luna-low parameters and validation"],
            ["Consensus/explain", "consensus.py · explainability.py", "Four tiers, conflict handling and audit explanations"],
            ["Persistence", "repository.py", "Atomic local JSON audit records"],
            ["Frontend", "frontend/", "Dependency-free responsive single-page workbench"],
            ["Models/data", "data/models · data/samples", "Benchmark artifacts, model cards and synthetic demos"],
            ["Verification", "tests/ · docs/validation.md", "Unit/API tests and documented validation boundary"],
        ],
        [1600, 2500, 5260],
    )
    doc.add_heading("Useful commands", level=2)
    commands = [
        "dasf serve",
        "dasf analyze --sample complex-cardiometabolic --mode deterministic",
        "dasf analyze --sample complex-cardiometabolic --mode ai-agents",
        "dasf doctor",
        "pytest",
        "ruff check .",
        "python scripts\\evaluate_pipeline.py",
    ]
    for command in commands:
        p = doc.add_paragraph()
        apply_numbering(p, bullet_id)
        r = p.add_run(command)
        set_run_font(r, 10, DARK_GREEN, bold=True, name="Consolas")
    doc.add_heading("Public benchmark boundary", level=2)
    add_body(
        doc,
        "The project includes reproducible research baselines for UCI Heart Disease and UCI Early Stage Diabetes. The fixed-seed reference holdouts recorded ROC AUC 0.9422 and 0.9647 respectively, but these are cohort-specific software-pipeline measurements—not clinical validation or individual diagnostic performance. The open MIMIC-IV-ED demo is used only for schema and temporal-ingestion smoke tests."
    )
    add_page_break(doc)

    add_kicker(doc, "13 · Safety, privacy and limitations")
    doc.add_heading("Hard safety rules", level=1)
    for text in [
        "Emergency signals create a prominent escalation state and override ordinary next-step text.",
        "The application never recommends a medication, dose, procedure, stopping care or a treatment order.",
        "Prediction abstains when compatible model artifacts or required fields are unavailable.",
        "Research probabilities are described as dataset-specific scores, never as an individual diagnosis.",
        "The rare-case signal is only a routing heuristic—not a disease probability.",
        "Notes and AI text cannot override system rules, schemas, scores or tool permissions.",
        "Provider failure and unsafe output produce visible fallback; they do not silently invent a result.",
    ]:
        add_bullet(doc, text, bullet_id)
    doc.add_heading("Privacy defaults", level=2)
    for text in [
        "Deterministic mode makes zero OpenAI calls even when a key is configured.",
        "AI mode requires explicit selection and a per-run confirmation that the evidence is deidentified.",
        "The case title, case ID and API key are omitted from AI requests.",
        "The server blocks likely direct identifiers before an AI transmission.",
        "OpenAI requests use store=false; local run files are ignored by Git.",
    ]:
        add_bullet(doc, text, bullet_id)
    doc.add_heading("Known limitations", level=2)
    for text in [
        "Small historical UCI cohorts, domain shift and no prospective or external clinical validation.",
        "No governed live guideline-retrieval corpus and no production EHR/FHIR integration.",
        "No imaging model; radiology remains a blueprint capability that must abstain.",
        "Illustrative emergency rules are incomplete and cannot replace clinical triage.",
        "LLM narrative faithfulness is schema-bounded but not clinically validated.",
        "No authentication, tenancy, HIPAA certification, regulatory clearance or production security posture.",
    ]:
        add_bullet(doc, text, bullet_id)
    add_callout(
        doc,
        "Correct intended use",
        "Use DASF to demonstrate transparent, reproducible, case-adaptive analytics on synthetic or approved deidentified research data. A qualified clinician or researcher must independently verify every output. Do not use it for self-diagnosis, emergency decisions or patient treatment.",
        fill="FDEEEE",
        title_color=RED,
    )
    add_page_break(doc)

    add_kicker(doc, "14 · Demonstration script and glossary")
    doc.add_heading("Suggested seven-minute project demonstration", level=1)
    demo_steps = [
        "Explain the problem: fixed models may be inappropriate when the case is incomplete, unusual or multimodal.",
        "Show the case setup and select a synthetic example.",
        "Run deterministic mode first to prove the complete system works without AI.",
        "Point to the profile and paradigm scores; explain why alternative routes were rejected.",
        "Show the generated roster and one specialist's permitted inputs, tools, selection reason and conclusion.",
        "Show the four tiers, emphasizing prediction abstention when coverage is insufficient.",
        "Show explainability, safety checks and the audit history.",
        "Switch to AI-agent mode and explain the deidentification boundary, independent Luna-low calls and deterministic fallback without entering real patient identifiers.",
    ]
    demo_num_id = restart_numbering(doc, decimal_id)
    for step in demo_steps:
        add_numbered(doc, step, demo_num_id)
    doc.add_heading("Plain-language glossary", level=2)
    add_comparison_table(
        doc,
        ["Term", "Meaning in this project"],
        [
            ["Paradigm", "The analytical method chosen before interpreting or predicting"],
            ["Blueprint", "The approved plan describing which agents exist, why and with what permissions"],
            ["Agent", "A bounded specialist function or independent schema-constrained AI request"],
            ["Consensus", "The separate component that reconciles findings, conflicts and abstentions"],
            ["Abstention", "An explicit decision not to produce an unsupported result"],
            ["Fallback", "Retention of the local deterministic baseline after an AI failure or rejection"],
            ["Evidence confidence", "A transparent quality/agreement score—not diagnostic certainty"],
            ["Rare-case signal", "A routing heuristic for atypical or unresolved cases—not a probability"],
            ["Audit trace", "The recorded stages, roles, inputs, tools, outputs, decisions and timings"],
        ],
        [2200, 7160],
    )
    doc.add_heading("The project in one final sentence", level=2)
    add_callout(
        doc,
        "DASF makes the analytical process inspectable",
        "It profiles the evidence, chooses the most defensible method, creates a bounded case-specific team, reconciles four result tiers, and exposes every important decision—while keeping safety, scores, permissions and fallback under deterministic local control.",
    )

    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    path = build_document()
    print(path)

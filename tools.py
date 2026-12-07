import contextvars
import os
import re
from datetime import datetime
from pathlib import Path

import httpx
from langchain_community.tools import WikipediaQueryRun
from langchain_community.utilities import WikipediaAPIWrapper, DuckDuckGoSearchAPIWrapper
from langchain_core.tools import tool
from pydantic import BaseModel, Field

# Every file the agent creates lands here. The app shows it in the chat and you decide whether to keep it.
GENERATED_DIR = Path(__file__).parent / "generated"

# Where the current conversation saves its files. The web app points this at a private folder per visitor.
OUTPUT_DIR = contextvars.ContextVar("OUTPUT_DIR", default=GENERATED_DIR)

NAVY = "0B1A33"
TEAL = "2DD4BF"


def _new_path(name: str, ext: str) -> Path:
    """Safe, unique file path inside the current output folder."""
    out = OUTPUT_DIR.get()
    out.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9 _-]", "", name).strip().replace(" ", "_") or "file"
    path = out / f"{base[:60]}.{ext}"
    if path.exists():
        path = out / f"{base[:60]}_{datetime.now().strftime('%H%M%S')}.{ext}"
    return path


# ---------- Web search ----------
ddg_main = DuckDuckGoSearchAPIWrapper(backend="duckduckgo", max_results=5)
ddg_backup = DuckDuckGoSearchAPIWrapper(backend="auto", max_results=5)


@tool
def web_search(query: str) -> str:
    """Search the web for current information. Input is a single search query string."""
    for wrapper in (ddg_main, ddg_backup):
        try:
            return wrapper.run(query)
        except Exception:
            continue
    return "The web search returned no results. Try Wikipedia or answer from general knowledge."


search_tool = web_search


# ---------- Wikipedia ----------
api_wrapper = WikipediaAPIWrapper(top_k_results=1, doc_content_chars_max=100)
wiki_tool = WikipediaQueryRun(api_wrapper=api_wrapper)


# ---------- Academic papers (OpenAlex, free, no API key) ----------
def _rebuild_abstract(inverted_index) -> str:
    """OpenAlex stores abstracts as {word: [positions]}; rebuild the normal text."""
    if not inverted_index:
        return "No abstract available."
    positions = {}
    for word, idxs in inverted_index.items():
        for i in idxs:
            positions[i] = word
    return " ".join(positions[i] for i in sorted(positions))


@tool
def search_papers(query: str) -> str:
    """Search real academic papers and articles. Returns title, authors, year, journal,
    citation count, DOI link and abstract for each paper. Input is a short search query in English."""
    url = "https://api.openalex.org/works"
    params = {
        "search": query,
        "per-page": 5,
        "select": "title,authorships,publication_year,doi,cited_by_count,"
                  "abstract_inverted_index,primary_location",
    }
    try:
        response = httpx.get(url, params=params, timeout=20, follow_redirects=True)
        response.raise_for_status()
        works = response.json().get("results", [])
    except Exception as e:
        return f"Paper search failed ({e}). Tell the user and try web_search instead."

    if not works:
        return "No papers found for this query. Try different keywords."

    blocks = []
    for w in works:
        authors = [a["author"]["display_name"] for a in w.get("authorships", [])]
        author_text = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
        source = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "Unknown venue")
        abstract = _rebuild_abstract(w.get("abstract_inverted_index"))[:700]
        blocks.append(
            f"Title: {w.get('title')}\n"
            f"Authors: {author_text or 'Unknown'}\n"
            f"Year: {w.get('publication_year')}\n"
            f"Venue: {source}\n"
            f"Cited by: {w.get('cited_by_count')}\n"
            f"DOI: {w.get('doi') or 'not available'}\n"
            f"Abstract: {abstract}"
        )
    return "\n\n---\n\n".join(blocks)


# ---------- Read a web page ----------
@tool
def read_webpage(url: str) -> str:
    """Download a web page or article and return its main text (first ~6000 characters).
    Input is a full URL starting with http."""
    try:
        response = httpx.get(
            url, timeout=20, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (research-agent)"},
        )
        response.raise_for_status()
    except Exception as e:
        return f"Could not open the page ({e})."
    html = response.text
    html = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:6000] or "The page had no readable text."


# ======================================================================
#  File creation: PowerPoint, Word, image
# ======================================================================
class SlideSpec(BaseModel):
    title: str = Field(description="Short slide title")
    bullets: list[str] = Field(description="3 to 5 short bullet points (max ~15 words each)")
    notes: str = Field(default="", description="Optional speaker notes")


@tool
def create_powerpoint(
    title: str,
    slides: list[SlideSpec],
    subtitle: str = "",
    sources: list[str] = [],
    filename: str = "presentation",
) -> str:
    """Create a PowerPoint (.pptx) presentation file. Write the full content yourself:
    a title, optional subtitle, 5-10 content slides (each with a title and 3-5 short bullets),
    and a list of sources (Author (Year). Title. Venue. DOI) for a final Sources slide."""
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Inches, Pt
    except ImportError:
        return "python-pptx is not installed. Tell the user to run: pip install python-pptx"

    def rgb(hex_):
        return RGBColor.from_string(hex_)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def background(slide):
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = rgb(NAVY)

    def textbox(slide, x, y, w, h, text, size, color, bold=False, align=PP_ALIGN.LEFT, font="Calibri Light"):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align
        run = p.add_run()
        run.text = text
        run.font.size, run.font.bold, run.font.name = Pt(size), bold, font
        run.font.color.rgb = rgb(color)
        return tb

    def accent(slide, x, y, w):
        bar = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(0.06))
        bar.fill.solid()
        bar.fill.fore_color.rgb = rgb(TEAL)
        bar.line.fill.background()

    # Title slide
    s = prs.slides.add_slide(blank)
    background(s)
    textbox(s, 0.9, 2.5, 11.5, 1.6, title, 44, "FFFFFF")
    accent(s, 0.95, 4.15, 1.6)
    if subtitle:
        textbox(s, 0.9, 4.4, 11.5, 1.0, subtitle, 20, "9FB0D0")

    # Content slides
    for n, spec in enumerate(slides, start=2):
        s = prs.slides.add_slide(blank)
        background(s)
        textbox(s, 0.9, 0.6, 11.5, 1.0, spec.title, 32, "FFFFFF")
        accent(s, 0.95, 1.5, 1.2)
        tb = s.shapes.add_textbox(Inches(0.9), Inches(1.95), Inches(11.5), Inches(4.8))
        tf = tb.text_frame
        tf.word_wrap = True
        for i, bullet in enumerate(spec.bullets):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(14)
            run = p.add_run()
            run.text = "•  " + bullet
            run.font.size, run.font.name = Pt(22), "Calibri"
            run.font.color.rgb = rgb("D6DEEF")
        textbox(s, 12.0, 6.85, 1.0, 0.4, str(n), 12, "6B7BA0", align=PP_ALIGN.RIGHT)
        if spec.notes:
            s.notes_slide.notes_text_frame.text = spec.notes

    # Sources slide
    if sources:
        s = prs.slides.add_slide(blank)
        background(s)
        textbox(s, 0.9, 0.6, 11.5, 1.0, "Sources", 32, "FFFFFF")
        accent(s, 0.95, 1.5, 1.2)
        tb = s.shapes.add_textbox(Inches(0.9), Inches(1.95), Inches(11.5), Inches(4.9))
        tf = tb.text_frame
        tf.word_wrap = True
        for i, src in enumerate(sources[:12]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(8)
            run = p.add_run()
            run.text = src
            run.font.size, run.font.name = Pt(13), "Calibri"
            run.font.color.rgb = rgb("A9B8D6")

    path = _new_path(filename, "pptx")
    prs.save(path)
    return f"FILE_CREATED: {path.name} (PowerPoint, {len(slides)} content slides). It is attached below your reply."


class SectionSpec(BaseModel):
    heading: str = Field(description="Section heading")
    paragraphs: list[str] = Field(description="One or more paragraphs of text for this section")
    bullets: list[str] = Field(default=[], description="Optional bullet points shown after the paragraphs")


@tool
def create_word_document(
    title: str,
    sections: list[SectionSpec],
    subtitle: str = "",
    sources: list[str] = [],
    filename: str = "document",
) -> str:
    """Create a Word (.docx) document. Write the full content yourself: a title, optional subtitle,
    several sections (heading + paragraphs, optional bullets), and a list of sources
    (Author (Year). Title. Venue. DOI) for a final Sources section."""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor, Cm
    except ImportError:
        return "python-docx is not installed. Tell the user to run: pip install python-docx"

    navy = RGBColor.from_string(NAVY)
    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.5)
        section.top_margin = section.bottom_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.2

    h = doc.add_paragraph()
    r = h.add_run(title)
    r.font.size, r.font.bold, r.font.color.rgb = Pt(28), True, navy
    if subtitle:
        p = doc.add_paragraph()
        r = p.add_run(subtitle)
        r.font.size, r.font.color.rgb = Pt(13), RGBColor.from_string("5B6B8C")

    for sec in sections:
        hp = doc.add_paragraph()
        hp.paragraph_format.space_before = Pt(14)
        hr = hp.add_run(sec.heading)
        hr.font.size, hr.font.bold, hr.font.color.rgb = Pt(16), True, navy
        for para in sec.paragraphs:
            doc.add_paragraph(para)
        for b in sec.bullets:
            doc.add_paragraph(b, style="List Bullet")

    if sources:
        hp = doc.add_paragraph()
        hp.paragraph_format.space_before = Pt(18)
        hr = hp.add_run("Sources")
        hr.font.size, hr.font.bold, hr.font.color.rgb = Pt(16), True, navy
        for src in sources:
            p = doc.add_paragraph(src)
            p.runs[0].font.size = Pt(10)

    path = _new_path(filename, "docx")
    doc.save(path)
    return f"FILE_CREATED: {path.name} (Word document, {len(sections)} sections). It is attached below your reply."

"""Kaynaklı raporlar: türe göre farklı içerik ve ortak A4 tasarım (HTML, PDF, DOCX).

Rapordaki her cümle, tarih ve tutar belgelerden olduğu gibi alınır; yeni metin üretilmez.
Türler aynı özet bulgularından farklı seçim ve düzen yapar:
- executive (Yönetici Özeti): kısaca, önemli rakamlar, öne çıkan yükümlülükler, tarihler.
- technical (Teknik İnceleme): belge ve bölüm bazında tüm seçilmiş cümleler, yöntem notu.
- decision (Karar ve Aksiyon Notu): süre/tarih sütunlu yükümlülük tablosu, yaptırımlar, karar alanı.
"""
from base64 import b64encode
from datetime import date
from html import escape
from io import BytesIO
import re
from typing import Literal

import fitz
from pydantic import BaseModel, Field
from .resources import resource_path

TEMPLATES = {"executive": "Yönetici Özeti", "technical": "Teknik İnceleme Raporu", "decision": "Karar ve Aksiyon Notu"}
BANDS = {"executive": "#1D4ED8", "technical": "#4B5563", "decision": "#B45309"}
FOOTNOTE = "Kaynak cümleleri belgelerden birebir alınmıştır; yorum içermez."


class ReportItem(BaseModel):
    text: str = Field(default="", max_length=12000)
    source: str = Field(default="", max_length=512)
    location: str = Field(default="", max_length=512)
    original: str = Field(default="", max_length=12000)
    origin: Literal["source", "user", "system"] = "user"
    references: list[dict[str, str]] = Field(default_factory=list, max_length=30)
    author: str = Field(default="", max_length=100)
    role: str = Field(default="", max_length=100)
    when: str = Field(default="", max_length=120)    # cümleden olduğu gibi çıkarılan süre/tarih
    value: str = Field(default="", max_length=120)   # cümleden olduğu gibi çıkarılan tutar/oran


class ReportSection(BaseModel):
    title: str = Field(max_length=200)
    kind: Literal["section", "summary", "figures", "duties", "timeline", "actions", "risks", "user", "decision", "system"] = "section"
    items: list[ReportItem] = Field(default_factory=list, max_length=100)


class Report(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    date: str = Field(max_length=40)
    documents: list[str] = Field(max_length=20)
    sections: list[ReportSection] = Field(max_length=64)  # Chapter-by-chapter summaries need more than 16.
    template: Literal["executive", "technical", "decision"] = "executive"
    author: str = Field(default="", max_length=100)


# ---------- cümleden olduğu gibi çıkarma ----------
MONTHS = r"(?:Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık|January|February|March|April|May|June|July|August|September|October|November|December)"
NUMBER_WORD = r"(?:\d+(?:[.,]\d+)?|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on(?: beş| iki| altı)?|yirmi|otuz|kırk|elli|altmış|yetmiş|seksen|doksan|yüz)"
DATE = re.compile(rf"\b\d{{1,2}}\s+{MONTHS}\s+\d{{4}}\b|\b\d{{1,2}}[./]\d{{1,2}}[./]\d{{4}}\b", re.I)
DURATION = re.compile(rf"\b(?:en az |en geç |her )?{NUMBER_WORD}\s+(?:iş\s+)?(?:gün|hafta|ay|yıl|saat|dakika)(?:\w*)(?:\s+(?:içinde|süreyle|önce|boyunca))?", re.I)
AMOUNT = re.compile(r"\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\s*(?:Türk Lirası|TL|USD|EUR|MWh|kWh)|\b\d+(?:,\d+)?\s*(?:Türk Lirası|TL|MWh|kWh|MB|GB)\b|yüzde\s+\d+(?:,\d+)?|%\s?\d+(?:,\d+)?", re.I)
DUTY = re.compile(r"yükümlü|zorunlu|gerekir|gereklidir|sorumludur|\w+(?:ecek|acak)(?:tır|tir)\b|\w+m(?:alı|eli)dır\b|\bshall\b|\bmust\b|\brequired\b", re.I)
RISK = re.compile(r"ceza|yaptırım|yasak|feshed|fesih|indirim talep|tazminat|itiraz|askıya|kapatılacak|gecikme faizi|penalt|\bfine\b", re.I)


def _first(pattern, text):
    match = pattern.search(text)
    return match.group(0).strip() if match else ""


def _item(finding, **extra):
    return ReportItem(text=finding["text"], original=finding["text"], origin="source", source=finding.get("source", ""),
                      location=finding.get("location", ""), references=finding.get("references", []), **extra)


def _system(text):
    return ReportItem(text=text, original=text, origin="system")


def _pick(findings, test, limit, used):
    chosen = []
    for f in findings:
        if f["text"] in used or not test(f["text"]):
            continue
        chosen.append(f)
        used.add(f["text"])
        if len(chosen) == limit:
            break
    return chosen


def create_report(template, summary, documents, warnings, topic="", cancelled=lambda: False):
    from .rag_core import ProcessingCancelled
    if template not in TEMPLATES:
        raise ValueError('Geçersiz rapor türü.')
    findings = summary["findings"]
    overview = summary.get("overview") or findings[:2]
    sections: list[ReportSection] = []
    used: set[str] = set()

    if template == "executive":
        lead = [f for f in overview if f["text"] not in used][:2]
        used.update(f["text"] for f in lead)
        figures = _pick(findings, lambda t: AMOUNT.search(t) or DURATION.search(t), 4, used)
        duties = _pick(findings, DUTY.search, 4, used)
        dates = _pick(findings, DATE.search, 3, used)
        sections += [ReportSection(title="Kısaca", kind="summary", items=[_item(f) for f in lead]),
                     ReportSection(title="Önemli rakamlar", kind="figures",
                                   items=[_item(f, value=_first(AMOUNT, f["text"]) or _first(DURATION, f["text"])) for f in figures]),
                     ReportSection(title="Öne çıkan yükümlülükler", kind="duties", items=[_item(f) for f in duties]),
                     ReportSection(title="Önemli tarihler", kind="timeline", items=[_item(f, when=_first(DATE, f["text"])) for f in dates])]
    elif template == "technical":
        if summary.get("coverage"):
            sections.append(ReportSection(title="Kapsam ve yöntem", kind="system", items=[
                _system("Cümleler belgelerin bölüm yapısı korunarak seçilmiş ve belge sırasıyla verilmiştir. "
                        "Rapor yorum veya çıkarım içermez; kritik bilgiler özgün belgeden doğrulanmalıdır."),
                _system(summary["coverage"])]))
        for chapter in summary.get("chapters") or []:
            if cancelled():
                raise ProcessingCancelled()
            items = [_item(f) for sub in chapter["subsections"] for f in sub["findings"]][:100]
            if items:
                span = f" ({chapter['span']})" if chapter.get("span") and chapter["span"] != chapter["title"] else ""
                sections.append(ReportSection(title=(chapter["title"] + span)[:200], kind="section", items=items))
        if len(sections) <= 1:  # bölüm yapısı yoksa düz liste
            sections.append(ReportSection(title="Seçilmiş cümleler", kind="section", items=[_item(f) for f in findings[:100]]))
    else:  # decision
        actions = _pick(findings, lambda t: (DUTY.search(t) or DATE.search(t) or DURATION.search(t)) and not RISK.search(t), 15, used)
        risks = _pick(findings, RISK.search, 6, used)
        sections += [ReportSection(title="Yükümlülükler ve süreler", kind="actions",
                                   items=[_item(f, when=_first(DATE, f["text"]) or _first(DURATION, f["text"])) for f in actions]),
                     ReportSection(title="Yaptırımlar ve haklar", kind="risks", items=[_item(f) for f in risks]),
                     ReportSection(title="Karar", kind="decision", items=[ReportItem()])]

    sections = [s for s in sections if s.items]
    sections.append(ReportSection(title="Değerlendirme", kind="user", items=[ReportItem()]))
    if warnings:
        note = f"{len(set(warnings))} belge işleme uyarısı var (taranmış ya da okunamayan sayfalar); ayrıntılar uygulamada görülebilir."
        sections.append(ReportSection(title="İşleme notu", kind="system", items=[_system(note)]))
    return Report(title=topic.strip() or TEMPLATES[template], date=date.today().isoformat(), documents=documents,
                  sections=sections[:64], template=template)


# ---------- ortak hazırlık ----------
def _logo_bytes():
    for name in ("web/assets/arca-simge.png", "frontend/src/assets/arca-simge.png", "web/assets/arca-logo.png", "frontend/src/assets/arca-logo.png"):
        path = resource_path(name)
        if path.is_file():
            return path.read_bytes()
    return b""


def _label(item: ReportItem) -> str:
    if item.origin == "source":
        return "" if item.text == item.original else "Kullanıcı tarafından düzenlenmiş kaynak metni — özgün kaynakla doğrulayın"
    if item.origin == "system":
        return "" if item.text == item.original else "Kullanıcı tarafından düzenlenmiş işleme bilgisi"
    who = " · ".join(x for x in (item.author, item.role) if x)
    return who


def _date_tr(value: str) -> str:
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value.strip())
    return f"{match.group(3)}.{match.group(2)}.{match.group(1)}" if match else value


class _Refs:
    """Kaynak numaraları: aynı belge+konum aynı numarayı alır."""
    def __init__(self):
        self.order: list[tuple[str, str]] = []

    def number(self, item: ReportItem):
        refs = [(r.get("source", ""), r.get("location", "")) for r in item.references if r.get("source")]
        if not refs and item.source:
            refs = [(item.source, item.location)]
        numbers = []
        for ref in refs[:3]:
            if ref not in self.order:
                self.order.append(ref)
            numbers.append(self.order.index(ref) + 1)
        return numbers


def _check_size(report):
    if sum(len(i.text) + len(i.original) for s in report.sections for i in s.items) > 300000:
        raise ValueError("Rapor 300.000 karakter sınırını aşıyor.")


# ---------- HTML (PDF de bu HTML'den üretilir) ----------
CSS = """
@page { size: A4; margin: 18mm 18mm 20mm; }
body { font-family: "Segoe UI", Arial, sans-serif; color: #0F172A; font-size: 10.5pt; line-height: 1.5; margin: 0; background: #fff; }
main { max-width: 800px; margin: auto; padding: 0 24px 24px; }
.band { height: 8px; }
table { border-collapse: collapse; width: 100%; }
.top td { vertical-align: middle; padding: 18px 0 10px; }
.brand { font-size: 13pt; font-weight: bold; letter-spacing: 1px; }
.sub { font-size: 8.5pt; color: #5B6474; }
.type { font-size: 8.5pt; font-weight: bold; letter-spacing: 1px; text-align: right; }
.logo { width: 26px; height: auto; vertical-align: middle; margin-right: 8px; }
h1 { font-size: 22pt; line-height: 1.2; margin: 6px 0 4px; }
.meta { font-size: 8.5pt; color: #5B6474; margin: 0 0 14px; }
h2 { font-size: 11.5pt; margin: 18px 0 6px; padding-bottom: 4px; border-bottom: 1px solid #E3E6EB; page-break-after: avoid; break-after: avoid; }
p { margin: 4px 0; white-space: pre-wrap; overflow-wrap: anywhere; orphans: 3; widows: 3; }
.box { background-color: #F3F6FE; padding: 10px 12px; }
.figs td { width: 25%; border: 1px solid #E3E6EB; padding: 8px 9px; vertical-align: top; }
.fig { font-size: 15pt; font-weight: bold; }
.snip { font-size: 8.5pt; color: #475569; }
.data th { text-align: left; font-size: 7.5pt; color: #5B6474; letter-spacing: .5px; padding: 5px 6px; border-bottom: 1.5px solid #0F172A; }
.data td { padding: 6px; border-bottom: 1px solid #E3E6EB; vertical-align: top; font-size: 9.5pt; }
.when { font-weight: bold; color: #9A3412; white-space: nowrap; }
.risk { background-color: #FEF2F2; padding: 6px 10px; margin: 4px 0; }
.lines { border-bottom: 1px dotted #94A3B8; height: 18px; }
.sign td { width: 50%; padding: 18px 12px 0 0; font-size: 8.5pt; color: #475569; }
.sign span { display: block; border-top: 1px solid #94A3B8; padding-top: 3px; margin-top: 24px; }
small { font-size: 8pt; color: #5B6474; }
sup { font-size: 7pt; }
.refs { font-size: 8pt; color: #475569; }
.foot { margin-top: 18px; padding-top: 8px; border-top: 1px solid #E3E6EB; font-size: 8pt; color: #94A3B8; }
@media print { main { padding: 0; max-width: none; } }
"""


def render_html(report: Report):
    _check_size(report)
    color = BANDS.get(report.template, BANDS["executive"])
    logo = _logo_bytes()
    image = f'<img class="logo" src="data:image/png;base64,{b64encode(logo).decode()}" alt="ARCA" />' if logo else ""
    refs = _Refs()

    def sup(item):
        numbers = refs.number(item)
        return f'<sup style="color:{color}">{",".join(map(str, numbers))}</sup>' if numbers else ""

    def text(item):
        label = _label(item)
        note = f'<br><small>{escape(label)}</small>' if label else ""
        return f"{escape(item.text)}{sup(item)}{note}"

    body = []
    for section in report.sections:
        items = [i for i in section.items if i.text.strip() or section.kind in ("user", "decision")]
        if not items:
            continue
        h = f"<h2>{escape(section.title)}</h2>"
        if section.kind == "summary":
            body.append(h + '<div class="box">' + "".join(f"<p>{text(i)}</p>" for i in items) + "</div>")
        elif section.kind == "figures":
            cells = "".join(f'<td><div class="fig" style="color:{color}">{escape(i.value or "")}</div>'
                            f'<div class="snip">“{escape(i.text)}”{sup(i)}</div></td>' for i in items)
            body.append(h + f'<table class="figs"><tr>{cells}</tr></table>')
        elif section.kind == "timeline":
            rows = "".join(f'<tr><td class="when" style="width:120px">{escape(i.when)}</td><td>{text(i)}</td></tr>' for i in items)
            body.append(h + f'<table class="data">{rows}</table>')
        elif section.kind == "actions":
            # PDF motoru yüzde genişlikleri desteklemediği için sütunlar sabit genişlikte.
            widths = (225, 80, 75, 62)  # toplam + hücre dolguları ≤ 495 pt içerik genişliği
            head = "".join(f'<th width="{w}" style="width:{w}px">{name}</th>' for w, name in
                           zip(widths, ("KAYNAK CÜMLESİ", "SÜRE / TARİH", "KAYNAK", "SORUMLU · ☐")))
            rows = "".join(f'<tr><td width="{widths[0]}" style="width:{widths[0]}px">{text(i)}</td>'
                           f'<td class="when" width="{widths[1]}" style="width:{widths[1]}px">{escape(i.when)}</td>'
                           f'<td width="{widths[2]}" style="width:{widths[2]}px"><small>{escape(i.source)}<br>{escape(i.location)}</small></td>'
                           f'<td width="{widths[3]}" style="width:{widths[3]}px"><small>....................</small><br>☐</td></tr>'
                           for i in items)
            body.append(h + f'<table class="data"><tr>{head}</tr>{rows}</table>'
                            '<small>“Süre / tarih” cümleden olduğu gibi çıkarılmıştır. “Sorumlu” ve onay kutusu sizin doldurmanız içindir.</small>')
        elif section.kind == "risks":
            body.append(h + "".join(f'<div class="risk">{text(i)} <small>— {escape(i.source)} · {escape(i.location)}</small></div>' for i in items))
        elif section.kind in ("user", "decision"):
            filled = [i for i in items if i.text.strip()]
            parts = [f"<p>{escape(i.text)}</p>" + (f"<small>{escape(_label(i))}</small>" if _label(i) else "") for i in filled]
            if not filled:
                parts = ['<div class="lines"></div><div class="lines"></div>']
            if section.kind == "decision":
                parts.append('<table class="sign"><tr><td>Hazırlayan<span>Ad Soyad · İmza · Tarih</span></td>'
                             '<td>Onaylayan<span>Ad Soyad · İmza · Tarih</span></td></tr></table>')
            body.append(h + "".join(parts))
        elif section.kind == "system":
            body.append(h + "".join(f"<p><small>{escape(i.text)}</small>{('<br><small>' + escape(_label(i)) + '</small>') if _label(i) else ''}</p>" for i in items))
        else:  # section, duties
            body.append(h + "".join(f"<p>{text(i)}</p>" for i in items))

    grouped: dict[str, list[str]] = {}
    for number, (source, location) in enumerate(refs.order, 1):
        grouped.setdefault(source, []).append(f"[{number}] {location}")
    references = "".join(f'<p class="refs"><strong>{escape(s)}</strong> — {escape("; ".join(locs))}</p>' for s, locs in grouped.items())
    author = f" · Hazırlayan: {escape(report.author)}" if report.author else ""
    return (f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">'
            f'<title>{escape(report.title)}</title><style>{CSS}</style></head><body>'
            f'<div class="band" style="background-color:{color}"></div><main>'
            f'<table class="top"><tr><td>{image}<span class="brand">ARCA</span> <span class="sub">Doküman Stüdyosu</span></td>'
            f'<td class="type" style="color:{color}">{escape(TEMPLATES.get(report.template, "").upper())}<br>'
            f'<span class="sub">{escape(_date_tr(report.date))}</span></td></tr></table>'
            f'<h1>{escape(report.title)}</h1>'
            f'<p class="meta">Kaynak belgeler: {escape(", ".join(report.documents))}{author}</p>'
            + "".join(body)
            + (f'<h2>Kaynaklar</h2>{references}' if references else "")
            + f'<p class="foot">{FOOTNOTE} · ARCA Doküman Stüdyosu</p></main></body></html>')


def _unicode_font():
    """Alt bilgi için Türkçe karakterli bir sistem fontu (Windows); yoksa None."""
    import os
    for path in (os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", name) for name in ("segoeui.ttf", "arial.ttf")):
        if os.path.isfile(path):
            return path
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial Unicode.ttf"):
        if os.path.isfile(path):
            return path
    return None


def render_pdf(report: Report):
    html = render_html(report)
    # Şerit ve son not sayfa sayfa çizilir; HTML'deki kopyaları PDF'te gizlenir.
    story = fitz.Story(html=html, user_css="main{padding:0;} .band{display:none;} .foot{display:none;}")
    color = tuple(int(BANDS.get(report.template, BANDS["executive"])[i:i + 2], 16) / 255 for i in (1, 3, 5))
    font_file = _unicode_font()

    def rectfn(number, filled):
        if number >= 150:
            raise ValueError("Rapor 150 sayfa çıktı sınırını aşıyor.")
        return fitz.paper_rect("a4"), fitz.Rect(50, 46, 545, 790), None

    document = story.write_with_links(rectfn)
    try:
        for page in document:
            page.draw_rect(fitz.Rect(0, 0, page.rect.width, 8), color=None, fill=color)  # tür rengi şerit
            page.draw_line((50, 806), (545, 806), color=(.89, .9, .92), width=.6)
            if font_file:  # yerleşik PDF fontunda ı, ş, ğ, İ yok; Türkçe not yalnızca Unicode fontla yazılır
                page.insert_font(fontname="arca", fontfile=font_file)
                page.insert_text((50, 820), FOOTNOTE + " · ARCA Doküman Stüdyosu", fontname="arca", fontsize=7.5, color=(.58, .64, .72))
            label = f"{page.number + 1} / {len(document)}"
            page.insert_text((545 - fitz.get_text_length(label, fontsize=8), 820), label, fontsize=8, color=(.36, .39, .45))
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()


# ---------- DOCX ----------
def render_docx(report: Report):
    _check_size(report)
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor, Cm

    hexcolor = BANDS.get(report.template, BANDS["executive"]).lstrip("#")
    rgb = RGBColor.from_string(hexcolor)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.9)
    section.top_margin, section.bottom_margin = Cm(1.6), Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name = "Segoe UI"
    normal.font.size = Pt(10.5)

    def shade(cell, fill):
        properties = cell._tc.get_or_add_tcPr()
        element = OxmlElement("w:shd")
        element.set(qn("w:val"), "clear")
        element.set(qn("w:color"), "auto")
        element.set(qn("w:fill"), fill)
        properties.append(element)

    # Tür rengi şerit + başlık satırı
    band = doc.add_table(rows=1, cols=1)
    shade(band.rows[0].cells[0], hexcolor)
    band.rows[0].height = Cm(0.25)
    band.rows[0].cells[0].paragraphs[0].paragraph_format.space_after = Pt(0)
    head = doc.add_table(rows=1, cols=2)
    head.alignment = WD_TABLE_ALIGNMENT.CENTER
    left, right = head.rows[0].cells
    run_par = left.paragraphs[0]
    logo = _logo_bytes()
    if logo:
        run_par.add_run().add_picture(BytesIO(logo), width=Cm(0.7))
        run_par.add_run("  ")
    brand = run_par.add_run("ARCA ")
    brand.bold = True
    brand.font.size = Pt(13)
    sub = run_par.add_run("Doküman Stüdyosu")
    sub.font.size = Pt(8.5)
    sub.font.color.rgb = RGBColor(0x5B, 0x64, 0x74)
    rp = right.paragraphs[0]
    rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    kind = rp.add_run(TEMPLATES.get(report.template, "").upper())
    kind.bold = True
    kind.font.size = Pt(8.5)
    kind.font.color.rgb = rgb
    rp.add_run("\n" + _date_tr(report.date)).font.size = Pt(8.5)

    doc.add_heading(report.title, level=0)
    meta = doc.add_paragraph("Kaynak belgeler: " + ", ".join(report.documents) + (f" · Hazırlayan: {report.author}" if report.author else ""))
    meta.runs[0].font.size = Pt(8.5)
    meta.runs[0].font.color.rgb = RGBColor(0x5B, 0x64, 0x74)

    refs = _Refs()

    def add_text(paragraph, item):
        paragraph.add_run(item.text)
        numbers = refs.number(item)
        if numbers:
            marker = paragraph.add_run(",".join(map(str, numbers)))
            marker.font.superscript = True
            marker.font.color.rgb = rgb
        label = _label(item)
        if label:
            note = paragraph.add_run("\n" + label)
            note.font.size = Pt(8)
            note.italic = True

    for sec in report.sections:
        items = [i for i in sec.items if i.text.strip() or sec.kind in ("user", "decision")]
        if not items:
            continue
        doc.add_heading(sec.title, level=2)
        if sec.kind == "figures":
            table = doc.add_table(rows=1, cols=len(items))
            table.style = "Table Grid"
            for cell, item in zip(table.rows[0].cells, items):
                value = cell.paragraphs[0].add_run(item.value)
                value.bold = True
                value.font.size = Pt(14)
                value.font.color.rgb = rgb
                add_text(cell.add_paragraph(), item)
                for run in cell.paragraphs[-1].runs:
                    run.font.size = Pt(8.5)
        elif sec.kind in ("timeline", "actions"):
            columns = ["Kaynak cümlesi", "Süre / tarih", "Kaynak", "Sorumlu", "Tamam"] if sec.kind == "actions" else ["Tarih", "Kaynak cümlesi"]
            table = doc.add_table(rows=1, cols=len(columns))
            table.style = "Table Grid"
            for cell, name in zip(table.rows[0].cells, columns):
                cell.paragraphs[0].add_run(name).bold = True
                shade(cell, "F1F3F6")
            for item in items:
                cells = table.add_row().cells
                if sec.kind == "actions":
                    add_text(cells[0].paragraphs[0], item)
                    cells[1].paragraphs[0].add_run(item.when).bold = True
                    cells[2].paragraphs[0].add_run(f"{item.source}\n{item.location}").font.size = Pt(8)
                    cells[4].paragraphs[0].add_run("☐")
                else:
                    cells[0].paragraphs[0].add_run(item.when).bold = True
                    add_text(cells[1].paragraphs[0], item)
        elif sec.kind == "summary":
            table = doc.add_table(rows=1, cols=1)
            shade(table.rows[0].cells[0], "F3F6FE")
            cell = table.rows[0].cells[0]
            for n, item in enumerate(items):
                add_text(cell.paragraphs[0] if n == 0 else cell.add_paragraph(), item)
        elif sec.kind in ("user", "decision"):
            filled = [i for i in items if i.text.strip()]
            for item in filled:
                paragraph = doc.add_paragraph(item.text)
                if _label(item):
                    paragraph.add_run("\n" + _label(item)).italic = True
            if not filled:
                doc.add_paragraph("_" * 90)
                doc.add_paragraph("_" * 90)
            if sec.kind == "decision":
                sign = doc.add_table(rows=1, cols=2)
                for cell, who in zip(sign.rows[0].cells, ("Hazırlayan", "Onaylayan")):
                    cell.paragraphs[0].add_run(who + "\n\n\n______________________\nAd Soyad · İmza · Tarih").font.size = Pt(8.5)
        elif sec.kind == "system":
            for item in items:
                paragraph = doc.add_paragraph()
                run = paragraph.add_run(item.text)
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x5B, 0x64, 0x74)
        else:
            style = "List Bullet" if sec.kind in ("duties", "risks") else None
            for item in items:
                add_text(doc.add_paragraph(style=style) if style else doc.add_paragraph(), item)

    if refs.order:
        doc.add_heading("Kaynaklar", level=2)
        for number, (source, location) in enumerate(refs.order, 1):
            run = doc.add_paragraph().add_run(f"[{number}] {source} — {location}")
            run.font.size = Pt(8)
    footer = section.footer.paragraphs[0]
    footer.text = FOOTNOTE + " · ARCA Doküman Stüdyosu"
    footer.runs[0].font.size = Pt(7.5)
    footer.runs[0].font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()

"""Offline reports: shared escaped HTML, paginated PDF using existing PyMuPDF."""
from base64 import b64encode
from datetime import date
from html import escape
from typing import Literal

import fitz
from pydantic import BaseModel, Field
from .resources import resource_path

TEMPLATES = {"executive": "Yönetici Özeti", "technical": "Teknik İnceleme Raporu", "decision": "Karar ve Aksiyon Notu"}


class ReportItem(BaseModel):
    text: str = Field(default="", max_length=12000)
    source: str = Field(default="", max_length=512)
    location: str = Field(default="", max_length=512)
    original: str = Field(default="", max_length=12000)
    origin: Literal["source", "user", "system"] = "user"
    references: list[dict[str, str]] = Field(default_factory=list, max_length=30)
    author: str = Field(default="", max_length=100)
    role: str = Field(default="", max_length=100)


class ReportSection(BaseModel):
    title: str = Field(max_length=200)
    items: list[ReportItem] = Field(default_factory=list, max_length=100)


class Report(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    date: str = Field(max_length=40)
    documents: list[str] = Field(max_length=20)
    sections: list[ReportSection] = Field(max_length=64)  # Chapter-by-chapter summaries need more than 16.


def create_report(template, summary, documents, warnings, topic="", cancelled=lambda: False):
    from .rag_core import ProcessingCancelled
    if template not in TEMPLATES:
        raise ValueError('Geçersiz rapor türü.')
    findings = summary['findings']
    # The title describes the report; it must never remove sourced findings.
    related = findings
    sections = []
    overview = related[:3]
    remaining = related[3:]
    for title, selection in (('Yönetici özeti · seçilmiş kaynak cümleleri', overview),
                             ('Gereklilikler ve sorumluluklar', [f for f in remaining if f['category'] == 'Gereklilikler ve sorumluluklar']),
                             ('Önemli tarihler, süreler ve sayılar', [f for f in remaining if f['category'] == 'Önemli tarihler, süreler ve sayılar']),
                             ('Temel bulgular', [f for f in remaining if f['category'] == 'Temel konular'])):
        if cancelled():
            raise ProcessingCancelled()
        items = [ReportItem(**f, original=f['text'], origin='source') for f in selection]
        if items:
            sections.append(ReportSection(title=title, items=items))
    sections.append(ReportSection(title="Kullanıcı ve rol değerlendirmeleri", items=[ReportItem()]))
    if warnings:
        note = f"{len(set(warnings))} belge işleme uyarısı var; ayrıntılar uygulamada görülebilir."
        sections.append(ReportSection(title="İşleme notu", items=[ReportItem(text=note, original=note, origin='system')]))
    return Report(title=topic.strip() or TEMPLATES[template], date=date.today().isoformat(), documents=documents, sections=sections)


def render_html(report: Report):
    if sum(len(i.text) + len(i.original) for s in report.sections for i in s.items) > 300000:
        raise ValueError("Rapor 300.000 karakter sınırını aşıyor.")
    logo = resource_path("web/assets/arca-logo.png")
    if not logo.is_file():
        logo = resource_path("frontend/src/assets/arca-logo.png")
    image = f'<img class="logo" src="data:image/png;base64,{b64encode(logo.read_bytes()).decode()}" alt="ARCA" />'
    sections, references = [], []
    for section in report.sections:
        items = []
        for item in section.items:
            if not item.text.strip():
                continue
            label = "Kullanıcı girişi"
            if item.origin == "source":
                label = "Kaynak cümlesi" if item.text == item.original else "Kullanıcı tarafından düzenlenmiş kaynak metni — özgün kaynakla doğrulayın"
            elif item.origin == "system":
                label = "İşleme bilgisi" if item.text == item.original else "Kullanıcı tarafından düzenlenmiş işleme bilgisi"
            if item.origin == 'user':
                label += (' · ' + item.author if item.author else '') + (' · ' + item.role if item.role else '')
            citations = [f"{ref.get('source', '')} | {ref.get('location', '')}" for ref in item.references if ref.get('source')]
            if not citations and item.source:
                citations = [f"{item.source} | {item.location}"]
            for ref in citations:
                if ref not in references:
                    references.append(ref)
            citation = '; '.join(f'[{references.index(ref) + 1}] {ref}' for ref in citations)
            items.append(f'<div class="item"><p>{escape(item.text)}</p><small>{escape(label)}{(" · " + escape(citation)) if citation else ""}</small></div>')
        if items:
            sections.append(f'<section><h2>{escape(section.title)}</h2>{"".join(items)}</section>')
    grouped = {}
    for number, reference in enumerate(references, 1):
        source, _, location = reference.partition(' | ')
        grouped.setdefault(source, []).append(f'[{number}] {location}')
    bibliography = ''.join(f'<li><strong>{escape(source)}</strong> — {escape("; ".join(locations))}</li>' for source, locations in grouped.items())
    css = '''@page {size:A4; margin:20mm;} body{font-family:Arial,sans-serif;color:#23334a;font-size:11pt;line-height:1.55;margin:0;} main{max-width:800px;margin:auto;padding:24px;} .logo{width:140px;} h1{color:#124e8c;font-size:24pt;} h2{color:#124e8c;font-size:15pt;page-break-after:avoid;break-after:avoid;} p{white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0;orphans:3;widows:3;} small{color:#536477;font-size:9pt;} .item{margin-bottom:16px;} header{border-bottom:2px solid #1764ac;padding-bottom:14px;} .notice{background:#edf5fc;padding:10px;font-size:9pt;} li{overflow-wrap:anywhere;} @media(max-width:600px){main{padding:14px;} h1{font-size:20pt;}} @media print{main{padding:0;max-width:none;}}'''
    bibliography_html = f'<h2>Kaynakça</h2><ul>{bibliography}</ul>' if references else ''
    return f'''<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'"><title>{escape(report.title)}</title><style>{css}</style></head><body><main><header>{image}<h1>{escape(report.title)}</h1><p>Hazırlanma tarihi: {escape(report.date)}</p></header><p class="notice">Bu rapor kaynak cümlelerini ve kullanıcı değerlendirmelerini ayrı gösterir; yeni analiz üretmez. Kritik bilgileri özgün belgeden kontrol edin.</p><h2>İncelenen belgeler</h2><ul>{''.join('<li>'+escape(d)+'</li>' for d in report.documents)}</ul>{''.join(sections)}{bibliography_html}</main></body></html>'''


def render_pdf(report: Report):
    html = render_html(report)
    story = fitz.Story(html=html, user_css="body{font-family:sans-serif;font-size:10pt;} main{padding:0;} .item{page-break-inside:auto;} p{overflow-wrap:break-word;}")
    def rectfn(number, filled):
        if number >= 150:
            raise ValueError("Rapor 150 sayfa çıktı sınırını aşıyor.")
        return fitz.paper_rect("a4"), fitz.Rect(48, 42, 547, 788), None
    document = story.write_with_links(rectfn)
    try:
        for page in document:
            page.insert_text((48, 819), f"ARCA Document Studio  |  {page.number + 1} / {len(document)}", fontsize=9, color=(.12, .3, .5))
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()

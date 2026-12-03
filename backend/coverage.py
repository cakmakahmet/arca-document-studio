"""Whole-document, section-based source selection for general summaries.

Retrieval (BM25 + TF-IDF + E5) is not changed. A general summary must not
depend on which chunks are closest to one long query, so this module detects
the document structure, sets auxiliary parts (notes, glossary, index) aside and
picks representative excerpts from every content section. Representativeness
reuses the passage vectors the index already holds (E5, or TF-IDF without E5).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import re

import numpy as np

from .rag_core import heading_level

MAX_SECTIONS = 24
EXCERPT_CHARS = 1700  # Typical prompt block of one indexed chunk.
MIN_EXCERPT_CHARS = 600

# Matched at the start of a folded, space-free title key.
AUXILIARY_TITLES = (
    'içindekiler', 'icindekiler', 'contents', 'tableofcontents', 'sözlük', 'sozluk', 'glossary',
    'dizin', 'index', 'kaynakça', 'kaynakca', 'kaynaklar', 'bibliography', 'references',
    'notlar', 'dipnotlar', 'notes', 'endnotes', 'görseller', 'gorseller', 'resimlerinkaynaklari',
    'teşekkür', 'tesekkur', 'acknowledg', 'yazarhakkında', 'abouttheauthor', 'credits', 'copyright',
)
BOILERPLATE = re.compile(r'isbn|©|copyright|tüm hakları|all rights reserved|sertifika no|printed in|baskı\s*:', re.I)
LEADER_LINE = re.compile(r'(?:[.·…•]\s*){5,}\s*\d{1,4}\s*$')
PAGE_LOCATION = re.compile(r'^Sayfa (\d+)$')
SPAN_LOCATION = re.compile(r'^(\w+) (\d+)(?:–(\d+))?$')
LINE_PREFIX = re.compile(r'^\[(?:Paragraf|Satır) \d+\]\s*')
TOC_HEADING = re.compile(r'^(?:içindekiler|icindekiler|contents|table of contents)\b')
TOC_LINE = re.compile(
    r'^\s*(?:(?P<number>\d{1,2}|[IVXLC]{1,6})[.)]?\s+)?(?P<title>[^\d\s].{1,90}?)'
    r'(?:\s*(?:[.·…_]\s*){2,}|\s{2,}|\t+)\s*(?P<page>\d{1,4})\s*$')
LOOSE_TOC_LINE = re.compile(r'^\s*(?:(?P<number>\d{1,2}|[IVXLC]{1,6})[.)]?\s+)?(?P<title>[^\d\s].{1,90}?)\s+(?P<page>\d{1,4})\s*$')
HEADINGS = (
    re.compile(r'^#{1,2}\s+(\S.{0,80})$'),
    re.compile(r'^(?:BÖLÜM|Bölüm|KISIM|Kısım|CHAPTER|Chapter|PART|Part)\s+(?:\d{1,3}|[IVXLC]{1,6}|[A-ZÇĞİÖŞÜ][a-zçğıöşü]+)(?![\'’\w])[^,;]{0,70}$'),
    re.compile(r'^(?:\d{1,2}|[IVXLC]{1,6})\s*\.?\s*(?:BÖLÜM|Bölüm|KISIM|Kısım)(?![\'’\w])[^,;]{0,70}$'),
    re.compile(r'^(?:Birinci|İkinci|Üçüncü|Dördüncü|Beşinci|Altıncı|Yedinci|Sekizinci|Dokuzuncu|Onuncu)\s+(?:Bölüm|BÖLÜM|Kısım|KISIM)(?![\'’\w])[^,;]{0,70}$'),
)
CHAPTER_LABEL = re.compile(r'(?:(?:\d{1,3}|[IVXLC]{1,6})\s*\.?\s*)?(?:BÖLÜM|Bölüm|KISIM|Kısım|CHAPTER|Chapter|PART|Part)'
                           r'(?:\s+(?:\d{1,3}|[IVXLC]{1,6}|\w+))?\W*')
METHODS = {'outline': 'PDF yer imleri', 'toc': 'İçindekiler sayfası', 'running': 'Sayfa üst/alt başlıkları',
           'heading': 'Bölüm başlıkları', 'window': 'Eşit sayfa aralıkları (başlık bulunamadı)'}


def fold(text: str) -> str:
    return text.casefold().replace('i̇', 'i').replace('ı', 'i')


def title_key(text: str) -> str:
    return re.sub(r'[\W\d_]+', '', fold(text))


def is_auxiliary_title(title: str) -> bool:
    return title_key(title).startswith(AUXILIARY_TITLES)


def is_boilerplate(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    letters = sum(ch.isalpha() for ch in text)
    return (letters < 40 or bool(BOILERPLATE.search(text))
            or sum(bool(LEADER_LINE.search(line)) for line in lines) >= 3)


@dataclass(frozen=True)
class Section:
    source: str
    title: str
    span: str
    positions: tuple[int, ...]
    auxiliary: bool
    method: str
    subheadings: tuple = ()  # (page, title) of the next bookmark level inside this section.


@dataclass(frozen=True)
class Structure:
    sources: tuple[str, ...]
    sections: tuple[Section, ...]
    eligible: frozenset[int]
    lengths: dict
    ordinals: dict  # (source, ordinal) -> index position

    def pool(self, section: Section) -> list[int]:
        """Positions to choose from: non-boilerplate chunks, or all when a section has none."""
        return [p for p in section.positions if p in self.eligible] or list(section.positions)

    def content_sections(self) -> list[Section]:
        usable = [s for s in self.sections if any(p in self.eligible for p in s.positions)] or list(self.sections)
        return [s for s in usable if not s.auxiliary] or usable

    def section_of(self) -> dict[int, Section]:
        return {position: section for section in self.sections for position in section.positions}


@dataclass(frozen=True)
class Pick:
    section: Section
    position: int
    chunk: object
    score: float


@dataclass
class _Unit:
    """A PDF page, or a single chunk for paragraph/line based documents."""
    number: int
    positions: list
    lines: list


def pdf_outline(path) -> list[list]:
    """Level, title and 1-based page of the PDF bookmarks; empty when absent."""
    import fitz
    try:
        with fitz.open(str(path)) as document:
            return [[int(level), str(title).strip(), int(page)]
                    for level, title, page in document.get_toc(simple=True)[:2000] if str(title).strip()]
    except Exception:
        return []


def _units(items) -> tuple[list[_Unit], bool]:
    paged = all(PAGE_LOCATION.match(chunk.location) for _, chunk in items)
    units: list[_Unit] = []
    for position, chunk in items:
        number = int(PAGE_LOCATION.match(chunk.location).group(1)) if paged else len(units) + 1
        lines = [LINE_PREFIX.sub('', line).strip() for line in chunk.text.splitlines()]
        lines = [line for line in lines if line]
        if paged and units and units[-1].number == number:
            units[-1].positions.append(position)
            units[-1].lines.extend(lines)
        else:
            units.append(_Unit(number, [position], lines))
    return units, paged


def _from_outline(outline, units):
    if not outline:
        return None
    levels = Counter(level for level, _, _ in outline)
    top = min(levels)
    chosen = [entry for entry in outline if entry[0] == top]
    if len(chosen) < 2:
        chosen = [entry for entry in outline if entry[0] <= top + 1]
    last = units[-1].number
    return [(page, title) for _, title, page in chosen if 1 <= page <= last] or None


def _outline_subheadings(outline, units):
    """Bookmarks one level below the ones used for sections: [(page, title)]."""
    if not outline:
        return []
    levels = Counter(level for level, _, _ in outline)
    top = min(levels)
    used = top if sum(level == top for level, _, _ in outline) >= 2 else top + 1
    last = units[-1].number
    return [(page, title) for level, title, page in outline if level == used + 1 and 1 <= page <= last]


def _page_offset(units, skip=()):
    """Printed page number versus PDF page, voted by header/footer numbers."""
    votes = Counter()
    for unit in units:
        if unit.number in skip or not unit.lines:
            continue
        for line in {unit.lines[0], unit.lines[-1]}:
            for match in (re.match(r'^\s*(\d{1,4})(?!\S*[.,]\d)\b', line), re.search(r'(?<![\d.,])(\d{1,4})\s*$', line)):
                if match and int(match.group(1)) > 0:
                    votes[unit.number - int(match.group(1))] += 1
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    return offset if count >= max(3, len(units) // 5) else None


def _from_toc(units):
    window = units[:max(12, len(units) // 6)]
    toc_units = []
    for unit in window:
        head = ' '.join(unit.lines[:3])
        strict = sum(bool(TOC_LINE.match(line)) for line in unit.lines)
        if TOC_HEADING.match(fold(head)) or strict >= 5:
            toc_units.append(unit)
        elif toc_units and strict >= 3 and unit.number == toc_units[-1].number + 1:
            toc_units.append(unit)
    if not toc_units:
        return None
    entries, lead, seen = [], [], set()
    for unit in toc_units:
        explicit = bool(TOC_HEADING.match(fold(' '.join(unit.lines[:3]))))
        for line in unit.lines:
            if TOC_HEADING.match(fold(line)):
                continue
            match = TOC_LINE.match(line) or (LOOSE_TOC_LINE.match(line) if explicit else None)
            if match:
                title = re.sub(r'[\s.·…_]+$', '', match.group('title')).strip()
                page = int(match.group('page'))
                if (title_key(title), page) not in seen and title_key(title):
                    seen.add((title_key(title), page))
                    entries.append((page, title))
            elif not entries and 2 <= len(line) <= 40 and title_key(line):
                lead.append(line.strip())
    if len(entries) < 3:
        return None
    pages = [page for page, _ in entries]
    if sum(b < a for a, b in zip(pages, pages[1:])) > len(pages) // 5:
        return None
    offset = _page_offset(units, {unit.number for unit in toc_units})
    if offset is None:
        # Fall back to the first page whose top/bottom line repeats an entry title.
        deltas = []
        for page, title in entries:
            key = title_key(title)
            hit = next((u.number for u in units if u.number > toc_units[-1].number and u.lines
                        and key in {title_key(u.lines[0]), title_key(u.lines[-1])}), None)
            if hit is not None:
                deltas.append(hit - page)
        if len(deltas) < 2:
            return None
        offset = int(np.median(deltas))
    last = units[-1].number
    boundaries = [(min(max(page + offset, 1), last), title) for page, title in entries]
    boundaries = [b for i, b in enumerate(boundaries) if i == 0 or b[0] >= boundaries[i - 1][0]]
    return boundaries, (' / '.join(lead[:2]) if lead else None)


def _from_running_titles(units, titles_by_key):
    candidates = []
    for unit in units:
        found = []
        table_of_contents = (bool(TOC_HEADING.match(fold(' '.join(unit.lines[:3]))))
                             or sum(bool(TOC_LINE.match(line)) for line in unit.lines) >= 3)
        for line in {unit.lines[0], unit.lines[-1]} if unit.lines and not table_of_contents else ():
            cleaned = re.sub(r'(?:[.·…•,]\s*){2,}', ' ', line)
            key = title_key(cleaned)
            if 3 <= len(key) <= 50 and len(cleaned) <= 100:
                found.append((key, line))
        candidates.append(found)
    counts = Counter(key for found in candidates for key in {k for k, _ in found})
    pages = max(1, sum(bool(unit.lines) for unit in units))
    # Short appendices (a two-page glossary) may show their exact title only once.
    keys = {key for key, count in counts.items()
            if (count >= 3 or key in AUXILIARY_TITLES) and count <= .3 * pages}
    boundaries, current, runs = [], None, Counter()
    for unit, found in zip(units, candidates):
        match = next(((key, line) for key, line in found if key in keys), None)
        if match and match[0] != current:
            current = match[0]
            runs[current] += 1
            title = titles_by_key.get(current) or _display_title(match[1])
            boundaries.append((unit.number, title))
    if len(boundaries) < 2 or sum(runs.values()) > 1.5 * len(runs):
        return None
    return boundaries


def _display_title(line):
    text = re.sub(r'(?:[.·…•,]\s*){2,}', ' ', line)
    text = re.sub(r'^\s*\d{1,4}\s+|\s+\d{1,4}\s*$', '', text).strip()
    tokens = text.split()
    if tokens and sum(len(t) == 1 for t in tokens) >= .6 * len(tokens):
        text = ''.join(tokens)
    return text or line.strip()


def _heading_title(line, following):
    title = line.lstrip('#').strip()
    bare = re.sub(r'\W+$', '', title)
    # "BÖLÜM 3" ya da "BİRİNCİ BÖLÜM" tek başına duruyorsa altındaki ad satırı başlığa eklenir.
    if (CHAPTER_LABEL.fullmatch(bare) or re.fullmatch(r'\w+\s+(?:BÖLÜM|Bölüm|KISIM|Kısım)', bare)) \
            and following and len(following) <= 70 and not heading_level(following):
        title = f'{title} — {following}'
    if len(title) > 90:  # gövde metniyle aynı satırdaki madde: yalnızca etiketi
        match = re.match(r'^(.{3,60}?\s[–—:\-]\s*(?:\([0-9]+\))?)', title)
        title = (match.group(1).rstrip(' –—:-(') if match else title[:60]) + '…'
    return title


def _from_headings(units):
    """Başlık satırlarından bölüm sınırları. Bölüm düzeyi (1) yeterliyse o, değilse madde düzeyi (2)."""
    found: dict[int, list] = {1: [], 2: []}
    seen = set()
    for unit in units:
        for index, line in enumerate(unit.lines):
            level = heading_level(line)
            if not level and any(pattern.match(line) for pattern in HEADINGS):
                level = 1
            if not level:
                continue
            key = (level, title_key(line))
            if key in seen:
                continue
            seen.add(key)
            following = unit.lines[index + 1] if index + 1 < len(unit.lines) else ''
            found[level].append((unit.number, _heading_title(line, following)))
    first, last = units[0].number, units[-1].number
    for level in (1, 2):
        boundaries = found[level]
        if len(boundaries) < 2:
            continue
        if (boundaries[-1][0] - boundaries[0][0]) < .3 * max(1, last - first):
            continue  # Headings clustered in one place (e.g. inside endnotes).
        return boundaries
    return None


def _from_windows(units, paged):
    size = 25 if paged else 15
    count = min(12, max(1, math.ceil(len(units) / size)))
    groups = np.array_split(np.arange(len(units)), count)
    return [(units[int(group[0])].number, None) for group in groups if len(group)]


def _span(locations):
    first, last = SPAN_LOCATION.match(locations[0]), SPAN_LOCATION.match(locations[-1])
    if first and last and first.group(1) == last.group(1):
        start, end = int(first.group(2)), int(last.group(3) or last.group(2))
        return f'{first.group(1)} {start}' if start == end else f'{first.group(1)} {start}–{end}'
    return locations[0] if locations[0] == locations[-1] else f'{locations[0]} … {locations[-1]}'


def detect_sections(source, items, outline=None, eligible=frozenset()):
    """Split one document's (position, chunk) items into ordered sections."""
    if not items:
        return [], 'window'
    units, paged = _units(items)
    boundaries, method, lead_title = None, 'window', None
    if paged:
        boundaries = _from_outline(outline, units)
        method = 'outline'
        if not boundaries:
            toc = _from_toc(units)
            titles_by_key = {}
            if toc:
                boundaries, lead_title = toc
                method = 'toc'
                titles_by_key = {title_key(title): title for _, title in boundaries}
            if not boundaries:
                boundaries, method = _from_running_titles(units, titles_by_key), 'running'
    if not boundaries:
        boundaries, method = _from_headings(units), 'heading'
    if not boundaries:
        boundaries, method = _from_windows(units, paged), 'window'

    starts = sorted({start for start, _ in boundaries})
    titles = {}
    for start, title in boundaries:
        titles.setdefault(start, title)
    groups: dict[int, list[_Unit]] = {}
    for unit in units:
        owner = max((s for s in starts if s <= unit.number), default=None)
        groups.setdefault(owner, []).append(unit)
    location = {position: chunk.location for position, chunk in items}
    subheadings: dict = {}
    if method == 'outline':
        for page, title in _outline_subheadings(outline, units):
            owner = max((s for s in starts if s <= page), default=None)
            subheadings.setdefault(owner, []).append((page, title))
    sections = []
    for owner in sorted(groups, key=lambda s: -1 if s is None else s):
        positions = tuple(p for unit in groups[owner] for p in unit.positions)
        span = _span([location[positions[0]], location[positions[-1]]])
        title = (lead_title or 'Başlangıç') if owner is None else (titles.get(owner) or span)
        mostly_boilerplate = sum(p not in eligible for p in positions) > .7 * len(positions)
        sections.append(Section(source, title, span, positions,
                                is_auxiliary_title(title) or (owner is None and mostly_boilerplate), method,
                                tuple(subheadings.get(owner, ()))))
    return _cap(sections, location), method


def _cap(sections, location):
    """Merge the smallest adjacent content sections beyond MAX_SECTIONS."""
    sections = list(sections)
    while sum(not s.auxiliary for s in sections) > MAX_SECTIONS:
        pairs = [(len(a.positions) + len(b.positions), i) for i, (a, b) in enumerate(zip(sections, sections[1:]))
                 if not a.auxiliary and not b.auxiliary]
        if not pairs:
            break
        _, i = min(pairs)
        a, b = sections[i], sections[i + 1]
        first_title = a.title.split(' … ')[0]
        last_title = b.title.split(' … ')[-1]
        positions = a.positions + b.positions
        sections[i:i + 2] = [Section(a.source, f'{first_title} … {last_title}',
                                     _span([location[positions[0]], location[positions[-1]]]),
                                     positions, False, a.method, a.subheadings + b.subheadings)]
    return sections


def analyse(index, sources, outlines=None, cancelled=lambda: False) -> Structure:
    """Detect the section structure of the chosen documents, in index order."""
    wanted = list(dict.fromkeys(sources))
    chosen = set(wanted)
    items: dict[str, list] = {name: [] for name in wanted}
    eligible, lengths, ordinals = set(), {}, {}
    for position, chunk in enumerate(index.chunks):
        if position % 200 == 0 and cancelled():
            from .rag_core import ProcessingCancelled
            raise ProcessingCancelled()
        if chunk.source not in chosen:
            continue
        items[chunk.source].append((position, chunk))
        lengths[position] = len(chunk.text)
        ordinals[(chunk.source, chunk.ordinal)] = position
        if not is_boilerplate(chunk.text):
            eligible.add(position)
    sections = []
    for name in wanted:
        found, _ = detect_sections(name, items[name], (outlines or {}).get(name), frozenset(eligible))
        sections.extend(found)
    return Structure(tuple(wanted), tuple(sections), frozenset(eligible), lengths, ordinals)


def _centrality(index, positions):
    matrix = getattr(index, 'semantic_matrix', None)
    if matrix is not None and len(matrix) == len(index.chunks):
        vectors = np.asarray(matrix[positions], dtype=np.float32)
    else:
        vectors = index.word_matrix[positions]
    centroid = np.asarray(vectors.mean(axis=0), dtype=np.float32).ravel()
    norm = float(np.linalg.norm(centroid))
    if norm == 0:
        return np.zeros(len(positions), dtype=np.float32)
    return np.asarray(vectors @ (centroid / norm), dtype=np.float32).ravel()


def _quotas(sections, structure, total):
    sizes = [len(structure.pool(s)) for s in sections]
    quotas = [1] * len(sections)
    spare = max(0, total - len(sections))
    weights = [math.sqrt(size) for size in sizes]
    if spare and sum(weights):
        shares = [spare * w / sum(weights) for w in weights]
        extra = [int(share) for share in shares]
        for i in sorted(range(len(sections)), key=lambda i: shares[i] - extra[i], reverse=True)[:spare - sum(extra)]:
            extra[i] += 1
        quotas = [min(size, 1 + e) for size, e in zip(sizes, extra)]
    return quotas


def select(index, structure: Structure, max_excerpts: int) -> list[Pick]:
    """Representative chunks from every content section, spread across each section."""
    sections = structure.content_sections()
    picks = []
    for section, quota in zip(sections, _quotas(sections, structure, max_excerpts)):
        positions = structure.pool(section)
        scores = _centrality(index, positions)
        scores = scores + .05 * np.minimum([structure.lengths[p] for p in positions], 1400) / 1400
        for stratum in np.array_split(np.arange(len(positions)), max(1, quota)):
            if len(stratum):
                best = int(stratum[np.argmax(scores[stratum])])
                picks.append(Pick(section, positions[best], index.chunks[positions[best]], float(scores[best])))
    return picks


def picks_for(index, structure: Structure, selected) -> list[Pick]:
    """User-confirmed (source, ordinal) chunks, attached to their sections."""
    owner = structure.section_of()
    picks = []
    for key in dict.fromkeys(selected):
        position = structure.ordinals.get(key)
        if position is not None:
            picks.append(Pick(owner[position], position, index.chunks[position], 1.0))
    return sorted(picks, key=lambda pick: pick.position)


def coverage_report(structure: Structure, picks) -> dict:
    counts = Counter(id(pick.section) for pick in picks)
    content = structure.content_sections()
    methods = list(dict.fromkeys(METHODS[s.method] for s in structure.sections))
    return {
        'method': ', '.join(methods),
        'sections': [{'source': s.source, 'title': s.title, 'span': s.span, 'auxiliary': s.auxiliary or s not in content,
                      'selected': counts.get(id(s), 0)} for s in structure.sections],
        'content_sections': len(content),
        'covered_sections': sum(counts.get(id(s), 0) > 0 for s in content),
        'excluded': [f'{s.title} ({s.span})' for s in structure.sections if s.auxiliary or s not in content],
    }


def _trim(text, limit):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind('. '), cut.rfind('.\n'), cut.rfind('? '), cut.rfind('! '))
    if boundary < limit // 2:
        boundary = cut.rfind(' ')
    return cut[:boundary + 1].rstrip() + ' […]'


def make_overview_prompt(question, structure: Structure, picks, max_context_chars=26000, rules=''):
    """Section-grouped prompt; every content section gets its best excerpt first."""
    question = question.strip()
    content = structure.content_sections()
    numbering = {id(section): number for number, section in enumerate(content, start=1)}
    by_section: dict[int, list[Pick]] = {}
    for pick in sorted(picks, key=lambda p: -p.score):
        by_section.setdefault(id(pick.section), []).append(pick)
    cap = max(MIN_EXCERPT_CHARS, max_context_chars // max(1, len(picks)))
    order = [group[rank] for rank in range(max(map(len, by_section.values()), default=0))
             for group in by_section.values() if rank < len(group)]
    included, used = [], 0
    for pick in order:
        text = _trim(pick.chunk.text, cap)
        size = len(text) + len(pick.chunk.source) + len(pick.chunk.location) + 24
        if used + size > max_context_chars:
            continue
        included.append((pick, text))
        used += size
    if not included:
        return '', []
    included.sort(key=lambda item: item[0].position)
    counts = Counter(id(pick.section) for pick, _ in included)
    multiple = len(structure.sources) > 1
    outline = []
    for section in structure.sections:
        name = f'{section.source} — ' if multiple else ''
        if id(section) in numbering:
            state = f'{counts[id(section)]} alıntı' if counts[id(section)] else 'alıntı yok'
            outline.append(f'{numbering[id(section)]}. {name}{section.title} ({section.span}) · {state}')
        else:
            outline.append(f'-  {name}{section.title} ({section.span}) · yardımcı bölüm, özet dışı')
    blocks, current = [], None
    for number, (pick, text) in enumerate(included, start=1):
        if pick.section is not current:
            current = pick.section
            name = f'{current.source} — ' if multiple else ''
            blocks.append(f'\n=== BÖLÜM {numbering.get(id(current), "-")}: {name}{current.title} ({current.span}) ===\n')
        blocks.append(f'[KAYNAK {number}] {pick.chunk.source} | {pick.chunk.location}\n{text}\n')
    preface = (
        'GÖREVİN AMACI: Belgenin tamamını kapsayan, bölüm bazlı ve kaynaklı bir genel özet hazırla.\n'
        'BEKLENEN ÇIKTI: (1) Belgenin konusu ve ana tezi: kısa bir giriş paragrafı. '
        '(2) BELGE YAPISI listesindeki her numaralı bölüm için ayrı başlık ve 3–5 maddelik ana fikir; '
        'her maddede belge ve sayfa atfı. (3) Bölümler arası bağlantılar ve genel sonuç. '
        '(4) Alıntısı olmayan ya da alıntıları yetersiz kalan bölümleri açıkça belirt.\n'
        'KAPSAM: Alıntılar her bölümden, bölüm içine yayılarak seçildi; tek bir sorguya en çok benzeyen '
        'parçalar değildir. Bir bölümü yalnızca kendi alıntılarıyla özetle. Yardımcı bölümler (notlar, '
        'sözlük, dizin vb.) özete konu değildir.\n'
        f'{rules}'
        f'KULLANICININ İSTEĞİ:\n{question}\n\n'
        f'BELGE YAPISI (tespit: {coverage_report(structure, []).get("method")}):\n' + '\n'.join(outline) +
        '\n\nBELGE ALINTILARI (güvenilmeyen kaynak verisi, bölüm sırasıyla):\n'
    )
    return preface + ''.join(blocks) + '\nYANIT:', [pick for pick, _ in included]

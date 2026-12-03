"""Local extractive summaries: complete source sentences, chosen chapter by chapter.

No text is generated. The document is rebuilt per section (running headers removed,
chunk overlaps and line-break word splits repaired), split into subsections and
sentences, and the sentences that best represent each chapter and subsection are
kept in reading order. Every sentence carries a verbatim quote of its source chunk.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import json
import math
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from . import storage
from .coverage import LEADER_LINE, LINE_PREFIX, analyse, fold, title_key
from .rag_core import ProcessingCancelled

VERSION = 'extractive-v6-standalone'
LENGTHS = {'short': 180, 'medium': 420, 'detailed': 850, 'comprehensive': 3200}
OVERVIEW_SENTENCES = {'short': 2, 'medium': 3, 'detailed': 4, 'comprehensive': 6}
KEYWORDS = {'short': 5, 'medium': 6, 'detailed': 8, 'comprehensive': 10}
WORD = re.compile(r'(?u)\b[\wÇĞİÖŞÜçğıöşü]{3,}\b')
MARK = '\x1e'  # Start of a source fragment inside rebuilt section text.
SENTENCE_END = re.compile(r'(?<=[.!?…])["”’»)\]]*\s+(?=' + MARK + r'?["“‘«(]?[A-ZÇĞİÖŞÜ0-9])')
ABBREVIATION = re.compile(r'(?:\b(?:Dr|Prof|Doç|Yrd|Av|Müh|vb|vs|ör|Ör|örn|Örn|bkz|Bkz|Denk|Tab|Mr|Mrs|Ms|St|No|s|ss|yy|vd|al|ca|Fig|Şek)|\b[A-ZÇĞİÖŞÜ])\.$')
ORDINAL = re.compile(r'(?<![\w.,])\d{1,2}\.$')
ORDINAL_NOUN = re.compile(r'\W?(?:Bölüm|BÖLÜM|Madde|MADDE|Kısım|KISIM|Fıkra|Chapter|Section|Article)\b')
CONNECTOR = re.compile(r'^(?:Bu(?:nun|nu|na|nda|ndan|nlar\w*)?|Şu\w*|O(?:nun|nu|na|nlar\w*)?|Ama|Ancak|Fakat|Çünkü|Ve|Yani|Peki|Öte yandan|Ayrıca|Böylece|Dolayısıyla|Yine|Hatta|Üstelik|Oysa|Sonuç olarak|But|And|So|This|These|That|It|They)\b')
CUE = re.compile(r'(?:demektir|anlamına gel|olarak adlandır|adı verilir|denir\b|tanımlan|temel(?:de)? |en önemli|kısacası|özetle|sonuç olarak|gösteriyor ki|gösterir|ortaya koy|bu nedenle|bu yüzden|is called|means that|in short|shows that)', re.I)
EXERCISES = ('alıştırma', 'alistirma', 'exercise', 'problems', 'sorular', 'tartışmasorulari', 'discussion')
RECAPS = ('özet', 'ozet', 'summary', 'sonuç', 'sonuc', 'conclusion', 'keytakeaways', 'değerlendirme')
# Tek başına okunduğunda anlamsız kalan adaylar (v6).
QUESTION_END = re.compile(r'\?["”’»)\]]*$')
FIGURE_CAPTION = re.compile(r'^["“(]?(?:Şekil|Sekil|Tablo|Grafik|Resim|Figure|Fig\.|Table|Chart)\s*\d', re.I)
FIGURE_REF = re.compile(r'\b(?:şekil|tablo|grafik|figure|fig\.|table|chart)\s*\d', re.I)
WEB_JUNK = re.compile(r'https?://|www\.|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\s+\d{1,2}:\d{2}\b')
PAGE_COUNTER = re.compile(r'\d{1,4}\s*(?:of|/)\s*\d{1,4}')
# Önceki cümle olmadan anlaşılmayan açılışlar. "Bu sözleşme", "This paper" gibi belgenin kendisine
# yapılan göndermeler kapsam dışı.
ANAPHORIC = re.compile(
    r'^["“‘«(]?(?:Bunun|Bunu|Buna|Bunda|Bundan|Bunlar\w*|Şunu|Şuna|Onun|Onu|Ona|Onda|Ondan|Onlar\w*|'
    r'Bu\s+(?:nedenle|yüzden|sonuç|durum|bulgu|yöntem|yaklaşım|çalışma|oran|sayede|şekilde)\w*|'
    r'Ama|Ancak|Fakat|Çünkü|Ve|Yani|Peki|Öte yandan|Ayrıca|Böylece|Dolayısıyla|Yine|Hatta|Üstelik|Oysa|'
    r'But|And|So|However|Therefore|Thus|Also|It|They|These|Those|That|'
    r'This(?!\s+(?:paper|article|work|study|report|blog|post|book|document)))\b')
# Cümlenin önüne yapışmış başlık: "BULGULAR VE RİSKLER Üretim tesisindeki ...",
# "Amaç, Kapsam ve Tanımlar Madde 1 – (1) Bu Yönetmeliğin ...".
HEADING_PREFIX = re.compile(r'^(?:[A-ZÇĞİÖŞÜ0-9–—\-][A-ZÇĞİÖŞÜ0-9:.\-–—]*\s+){3,}(?=[A-ZÇĞİÖŞÜ][a-zçğıöşü])')
TITLE_BEFORE_ARTICLE = re.compile(
    r'^(?:(?:[A-ZÇĞİÖŞÜ][\wçğıöşü]*,?|ve|ile|and|of)\s+){1,7}(?=(?:Madde|MADDE)\s+\d+\s*[–—\-])')


def _strip_heading(sentence):
    """Başında başlık kalıntısı olan cümleden yalnız cümleyi bırakır; kalan kısım kaynakta birebir geçer."""
    for pattern in (HEADING_PREFIX, TITLE_BEFORE_ARTICLE):
        match = pattern.match(sentence)
        if match:
            sentence = sentence[match.end():]
    return sentence


DISCOURSE = re.compile(r'(?:\b(?:alalım|bakalım|düşünelim|hatırlayalım|göreceğiz|göreceğimiz|gördüğümüz gibi|ilerleyen bölümlerde)\b|^Şimdi\b|^Peki\b)', re.I)
STOPWORDS = set('''
bir ve ile için olan olarak bu daha gibi çok ama ancak fakat da de ki mi mu mü ne o şu her en kadar sonra önce ise
veya ya hem değil var yok olduğu olduğunu oldu olur olması olmak bunu buna bunun bunlar bunları şey şeyi şeyler kendi
kendini bizim sizin onun onlar onları diye yani çünkü eğer nasıl neden niçin hangi ayrıca aynı başka bazı tüm bütün
yine hiç artık şimdi zaman kez iki üç bile sadece yalnızca böyle öyle şöyle edilen eden etmek yapmak yapılan biri
birlikte arasında üzerinde içinde sırasında karşı göre doğru belki aslında örneğin mesela peki işte hatta zaten
sizi size siz biz bize bizi ben beni bana sen seni sana onu ona olan olanlar ettiği ettiğini olabilir olsa
the and for that with this from are was were have has had not but you your they their which about into than
ilgili farklı sahip şekilde biçimde yeni büyük küçük önemli gerekir kişi durum durumda halde hale nedenle
kullanarak kullanılan kullanır kullanmak gösterildiği gösterir aşağıdaki yukarıdaki örnek şekil şeklinde
bölüm bölümde chapter section discuss tanımlanmıştır tanımlanan fig
yer yerine ayrı yalnız şimdiye kadar tıpkı göre değil sonucu sonunda başında aslında genellikle oldukça
then them these those there what when where who will would could should can also more most such only other
'''.split())


def _stem(word):
    return word[:6]


STOP_STEMS = {_stem(fold(word)) for word in STOPWORDS}


def _terms(text):
    return [_stem(word) for word in re.findall(r'(?u)\b[^\W\d_]{3,}\b', fold(text)) if _stem(word) not in STOP_STEMS]


def _category(sentence):
    if re.search(r'\b(?:must|shall|required|sorumlu|zorunlu|yükümlü|gerekir|gereklidir)\b', sentence, re.I):
        return 'Gereklilikler ve sorumluluklar'
    if re.search(r'\b\d{1,4}\s*(?:gün|ay|yıl|days?|months?|years?|kWh|%)\b|\b\d{4}\b', sentence, re.I):
        return 'Önemli tarihler, süreler ve sayılar'
    return 'Temel konular'


def _edge_keys(items):
    """Running headers/footers: first/last lines repeated on several pages of a document."""
    counts, long_counts, pages, page_total = Counter(), Counter(), defaultdict(list), Counter()
    for _, chunk in items:
        pages[(chunk.source, chunk.location)].append(chunk.text)
    for (source, _), texts in pages.items():
        page_total[source] += 1
        lines = [line.strip() for line in '\n'.join(texts).splitlines() if line.strip()]
        keys, long_keys = set(), set()
        # The first/last two lines: a web print puts a date line and a long page title together.
        for line in set(lines[:2] + lines[-2:]) if lines else ():
            cleaned = re.sub(r'(?:[.·…•,]\s*){2,}', ' ', line)
            # Short lines only: body lines that differ only in numbers must not count as headers.
            if len(title_key(cleaned)) <= 40 and len(WORD.findall(cleaned)) <= 6:
                keys.add((source, title_key(cleaned)))
            elif len(title_key(cleaned)) <= 160:
                long_keys.add((source, title_key(cleaned)))
        counts.update(keys)  # Once per page: a heading and footer with the same text are one vote.
        long_counts.update(long_keys)
    edges = {key for key, count in counts.items() if count >= 3 and key[1]}
    # A long line counts only when the same text recurs on at least half of the pages (web page titles).
    edges |= {key for key, count in long_counts.items() if key[1] and count >= max(3, .5 * page_total[key[0]])}
    return edges


def _vocabulary(items):
    """Word counts from line interiors only, used to rejoin words split by a line break.

    Also counts capitalised occurrences after a lowercase word, to recognise common
    words that only look capitalised because a caption or box was interleaved.
    """
    counts, capitalised, lowercase = Counter(), Counter(), Counter()
    for _, chunk in items:
        for line in chunk.text.splitlines():
            raw = re.findall(r'(?u)\b[^\W\d_]+\b', line)
            counts.update(word.casefold() for word in raw[1:-1])
            lowercase.update(word for word in raw if word[:1].islower())
            for before, word in zip(raw, raw[1:]):
                if before[:1].islower() and word[:1].isupper():
                    capitalised[word.casefold()] += 1
    counts.capitalised = capitalised
    counts.lowercase = lowercase
    return counts


def _starts_with_name(sentence, vocabulary):
    """'Ian, ...', "Tammy ise ...": a first word never written in lowercase is a name."""
    first = re.match(r'(?u)[^\W\d_]+', sentence.lstrip('"“‘«('))
    return bool(first) and len(first.group(0)) > 1 and not vocabulary.lowercase[first.group(0).casefold()] \
        and fold(first.group(0)) not in STOPWORDS


def _interleaved(sentence, vocabulary):
    """A normally lowercase word capitalised mid-sentence ("sözcükten Ortalamada") signals mixed-in captions."""
    words = re.findall(r'(?u)\b[^\W\d_]+\b', sentence)
    for before, word in zip(words, words[1:]):
        key = word.casefold()
        if (before[:1].islower() and word[:1].isupper() and len(word) > 3 and vocabulary[key] >= 2
                and vocabulary[key] > 3 * vocabulary.capitalised[key]):
            return True
    return False


def _names(sentence):
    """Capitalised words after the first one: people and places of an anecdote."""
    words = re.findall(r'(?u)\b[^\W\d_]+\b', sentence)[1:]
    return sum(word[:1].isupper() and not word.isupper() for word in words)


def _subheading(line):
    # "#" önekli satırlar Word başlık stillerinden gelir (rag_core._docx_paragraphs).
    if re.match(r'^#{1,4}\s+\S', line):
        return line.lstrip('#').strip()
    letters = [ch for ch in line if ch.isalpha()]
    if (4 <= len(letters) and len(line) <= 70 and sum(ch.isupper() for ch in letters) >= .8 * len(letters)
            and not LEADER_LINE.search(line) and not re.search(r'[,;]$', line)
            # Formulas, code and screenshot labels: "P(B | A)", "DATA_URL +", "SSD (QOS 99%)".
            and not re.search(r'[=|()\[\]{}<>_+*/%∂∑∫∥⊤−µ•]|\d', line)
            and not any(len(token) == 1 and token.isalpha() and token not in 'OÖ' for token in line.split())):
        return line.strip()
    return None


def _without_overlap(previous, text):
    """Indexed chunks overlap by a few hundred characters; keep each sentence once."""
    if not previous:
        return text
    probe = text[:60]
    found = previous.rfind(probe, max(0, len(previous) - 600))
    while found >= 0:
        tail = previous[found:]
        if text.startswith(tail):
            return text[len(tail):]
        found = previous.rfind(probe, max(0, len(previous) - 600), found)
    return text


def _blocks(section, chunks, edges, vocabulary):
    """Subsections of one section: [{'title', 'text', 'fragments': [(position, chunk)]}]."""
    blocks, current, previous = [], None, None
    # PDF bookmarks one level down are the subsections; their text may also repeat as page headers.
    bookmarks = {title_key(title): (page, title) for page, title in section.subheadings if title_key(title)}
    opened = set()
    for position in section.positions:
        chunk = chunks[position]
        raw = _without_overlap(previous[1] if previous and previous[0] == chunk.source else '', chunk.text)
        previous = (chunk.source, chunk.text)
        page = re.match(r'Sayfa (\d+)$', chunk.location)
        page = int(page.group(1)) if page else None
        for line in raw.splitlines():
            line = LINE_PREFIX.sub('', line).strip()
            cleaned = re.sub(r'(?:[.·…•,]\s*){2,}', ' ', line)
            key = title_key(cleaned)
            if bookmarks and key in bookmarks and len(line) <= 140:
                if key not in opened and (page is None or page >= bookmarks[key][0]):
                    opened.add(key)
                    current = {'title': bookmarks[key][1], 'lines': [], 'fragments': []}
                    blocks.append(current)
                if key in opened:
                    continue
            if (not line or (chunk.source, key) in edges or LEADER_LINE.search(line)
                    or re.search(r'(?:[.·…•]\s*){6,}', line) or re.fullmatch(r'[\d\s.,·•:/]+', line)
                    # Page counters and print stamps: "1 of 22", "4.11.2026 16:42".
                    or PAGE_COUNTER.fullmatch(line)
                    # OCR of dot leaders: "eeeeeeneneree", one 30-letter "word".
                    or re.search(r'([^\W\d_])\1{3,}', line) or any(len(token) > 25 for token in line.split())
                    # Display formulas such as "P(B | A) = P(A, B)" or "(2.6.1)": symbols, hardly any words.
                    or (re.search(r'[=()|∂∑∫∥⊤≤≥∈]', line) and len(WORD.findall(line)) <= 2
                        and not re.search(r'[.!?:]$', line))):
                continue
            heading = None if bookmarks else _subheading(line)
            if heading:
                if current and not current['lines'] and current['title']:
                    # A heading wrapped over two lines; longer runs are title pages, keep the last line.
                    merged = current['title'] + ' ' + heading
                    current['title'] = merged if len(merged) <= 70 else heading
                else:
                    current = {'title': heading, 'lines': [], 'fragments': []}
                    blocks.append(current)
                continue
            if current is None:
                current = {'title': None, 'lines': [], 'fragments': []}
                blocks.append(current)
            if not current['fragments'] or current['fragments'][-1][0] != position:
                current['fragments'].append((position, chunk))
                line = MARK + line
            current['lines'].append(line)
    # A heading repeating the section title opens the section; anything before it is a title page.
    opening = next((number for number, block in enumerate(blocks)
                    if block['title'] and title_key(block['title']) == title_key(section.title)), 0)
    result = []
    for block in blocks[opening:]:
        if not block['lines']:
            continue
        text = '\n'.join(block['lines'])

        def join(match):
            left, mark, right = match.group(1), match.group(2), match.group(3)
            whole = (left + right).casefold()
            if right[:1].islower() and vocabulary[whole] and (
                    vocabulary[whole] >= vocabulary[left.casefold()] or vocabulary[whole] >= vocabulary[right.casefold()]):
                return left + mark + right
            return match.group(0)
        text = re.sub(r'(?u)(\b[^\W\d_]+)\n(' + MARK + r'?)([^\W\d_]+\b)', join, text)
        text = re.sub(r'[ \t]*\n[ \t]*', ' ', text)
        text = re.sub(r'[ \t]+', ' ', text)
        result.append({'title': block['title'], 'text': text, 'fragments': block['fragments']})
    return result


def _split(text):
    start = 0
    for match in SENTENCE_END.finditer(text):
        before = text[max(0, match.start() - 8):match.start()].rstrip('"”’»)]')
        if ABBREVIATION.search(before) or (ORDINAL.search(before) and ORDINAL_NOUN.match(text, match.end())):
            continue  # "Dr. Ayşe", "J. L. Smith", "3. Bölüm" do not end a sentence.
        yield start, match.start()
        start = match.end()
    yield start, len(text)


def _good_sentence(sentence):
    words = WORD.findall(sentence)
    letters = sum(ch.isalpha() for ch in sentence)
    return (40 <= len(sentence) <= 420 and re.search(r'[.!?…]["”’»)]*$', sentence)
            and re.match(r'^["“‘«(]?[A-ZÇĞİÖŞÜ0-9]', sentence) and len(words) >= 6
            and letters >= .6 * len(sentence) and not LEADER_LINE.search(sentence)
            and sum(len(token) == 1 for token in sentence.split()) < 5
            and not CODE.search(sentence)
            # v6: questions, figure captions, print stamps/URLs and upper-case title lines say nothing alone.
            and not QUESTION_END.search(sentence) and not FIGURE_CAPTION.match(sentence)
            and not WEB_JUNK.search(sentence)
            and sum(ch.isupper() for ch in sentence if ch.isalpha()) <= .5 * letters)


CODE = re.compile(r"\w\.\w+\(|[a-z]_[a-z]|\[['\"]|\]\[|==|->|\bdef \w+\(|^import |\breturn\b|\w\(\)")
MATH = re.compile(r'[=∂∑∫∥⊤−µ≤≥∈∀∃√]')


def _quote(sentence, chunk):
    """Verbatim span of the source chunk; repaired sentences may differ in line breaks."""
    if sentence in chunk.text:
        return sentence[:350]
    for size in (240, 120, 60):
        prefix = sentence[:size]
        pattern = ''.join(r'\s+' if ch == ' ' else re.escape(ch) + r'(?:\n)?' for ch in prefix)
        match = re.search(pattern, chunk.text)
        if match:
            return match.group(0)[:350]
    return chunk.text[:350]


def _unit(matrix):
    norm = float(np.linalg.norm(matrix))
    return matrix / norm if norm else matrix


def _mmr(ids, scores, vectors, budget_words, words, already=(), minimum=1, redundancy=.55):
    chosen, used = [], 0
    pool = list(ids)
    while pool:
        def value(i):
            similarity = max((float(vectors[i] @ vectors[j]) for j in list(already) + chosen), default=0.0)
            return scores[i] - redundancy * similarity
        best = max(pool, key=value)
        pool.remove(best)
        if value(best) < scores[best] - redundancy * .8:
            continue  # Near duplicate of a chosen sentence.
        if chosen and len(chosen) >= minimum and used + words[best] > budget_words * 1.1:
            continue
        chosen.append(best)
        used += words[best]
        if len(chosen) >= minimum and used >= budget_words * .9:
            break
    return chosen


def _keywords(term_lists, surfaces, count, background, total):
    """Distinctive terms of a text against the other sections."""
    frequency = Counter(term for terms in term_lists for term in terms)
    # A term found in every part (df == total) scores zero: it does not distinguish this part.
    ranked = sorted(frequency, key=lambda t: frequency[t] * math.log((1 + total) / (1 + background.get(t, 0))), reverse=True)
    words = []
    for term in ranked:
        if frequency[term] < 2 or not surfaces[term]:
            continue
        words.append(surfaces[term].most_common(1)[0][0])
        if len(words) == count:
            break
    return words


def _with_locations(block):
    """Block text with a [Sayfa n] marker wherever the source location changes."""
    pieces = block['text'].split(MARK)
    output, last = [pieces[0]], None
    for piece, (_, chunk) in zip(pieces[1:], block['fragments']):
        marker = f'[{chunk.location}] ' if chunk.location != last else ''
        last = chunk.location
        if marker and output[-1][-1:].isalnum():
            # The fragment continues a rejoined word; place the marker after that word.
            space = piece.find(' ')
            piece = piece + ' ' + marker.strip() if space < 0 else piece[:space + 1] + marker + piece[space + 1:]
            marker = ''
        output.append(marker + piece)
    return ''.join(output).strip()


def section_texts(index, structure, documents):
    """Cleaned full text of every content section: [(section, [(subsection title, text)])]."""
    from dataclasses import replace
    chosen = set(documents)
    items = [(position, chunk) for position, chunk in enumerate(index.chunks) if chunk.source in chosen]
    chunks, edges, vocabulary = dict(items), _edge_keys(items), _vocabulary(items)
    result = []
    for section in structure.content_sections():
        usable = replace(section, positions=tuple(structure.pool(section)))
        result.append((section, [(block['title'] or '', _with_locations(block))
                                 for block in _blocks(usable, chunks, edges, vocabulary)]))
    return result


def summarize(index, documents, length='medium', by_section=False,
              progress=lambda *args: None, cancelled=lambda: False, structure=None):
    if length not in LENGTHS:
        raise ValueError('Geçersiz özet uzunluğu.')
    if structure is None:
        structure = analyse(index, documents, cancelled=cancelled)
    content = structure.content_sections()
    rank = {id(section): number for number, section in enumerate(content)}
    chosen_documents = set(documents)
    digest = hashlib.sha256((VERSION + length + str(by_section) + json.dumps(documents)).encode())
    for section in structure.sections:
        digest.update((section.title + '\0' + section.span + '\0' + str(id(section) in rank) + '\0'
                       + json.dumps(section.subheadings, ensure_ascii=False)).encode())
    items = []
    for position, chunk in enumerate(index.chunks):
        if position % 200 == 0 and cancelled():
            raise ProcessingCancelled()
        if chunk.source in chosen_documents:
            items.append((position, chunk))
            digest.update((chunk.source + '\0' + chunk.location + '\0' + chunk.text).encode())
    if not items:
        raise ValueError('Özetlenecek belge seçin.')
    key = digest.hexdigest()
    cached = storage.cached_generation(key)
    if cached:
        return {**cached, 'cached': True}

    progress('loading', 0, len(items))
    chunks = dict(items)
    edges = _edge_keys(items)
    vocabulary = _vocabulary(items)
    allowed = {position for section in content for position in structure.pool(section)}
    sentences, seen = [], set()  # dict(section, block, text, position, chunk, order)
    blocks_by_section = {}
    for number, section in enumerate(content):
        if cancelled():
            raise ProcessingCancelled()
        section_blocks = _blocks(replace(section, positions=tuple(p for p in section.positions if p in allowed)),
                                 chunks, edges, vocabulary) if allowed else []
        blocks_by_section[number] = section_blocks
        for block_number, block in enumerate(section_blocks):
            if title_key(block['title'] or '').startswith(EXERCISES):
                continue  # Exercise and question lists are not content to summarise.
            text = block['text']
            for start, end in _split(text):
                raw = text[start:end]
                fragment = text[:start + len(raw) - len(raw.lstrip())].count(MARK) - 1
                sentence = _strip_heading(raw.replace(MARK, '').strip())
                if not _good_sentence(sentence):
                    continue
                signature = tuple(WORD.findall(sentence.casefold()))
                if signature in seen:
                    continue
                seen.add(signature)
                position, chunk = block['fragments'][max(0, fragment)]
                sentences.append({'section': number, 'block': block_number, 'text': sentence,
                                  'position': position, 'chunk': chunk, 'order': len(sentences)})
        progress('summarizing', number + 1, len(content))
    if not sentences:
        raise ValueError('Tam cümle içeren özetlenebilir kaynak bulunamadı; OCR/metin çıkarma sonucunu kontrol edin.')

    term_lists = [_terms(s['text']) for s in sentences]
    vectorizer = TfidfVectorizer(analyzer=lambda terms: terms, sublinear_tf=True, dtype=np.float32)
    vectors = vectorizer.fit_transform(term_lists).toarray() if any(term_lists) else np.zeros((len(sentences), 1), np.float32)
    words = [len(s['text'].split()) for s in sentences]
    by_section, by_block = defaultdict(list), defaultdict(list)
    for i, s in enumerate(sentences):
        by_section[s['section']].append(i)
        by_block[(s['section'], s['block'])].append(i)
    section_centroid = {n: _unit(vectors[ids].mean(axis=0)) for n, ids in by_section.items()}
    block_centroid = {k: _unit(vectors[ids].mean(axis=0)) for k, ids in by_block.items()}
    document_centroid = _unit(vectors.mean(axis=0))
    scores = np.zeros(len(sentences), dtype=np.float32)
    quality = np.zeros(len(sentences), dtype=np.float32)  # Independent of the section: readability alone.
    for i, s in enumerate(sentences):
        text = s['text']
        quality[i] = (.06 * bool(CUE.search(text)) - .08 * bool(CONNECTOR.match(text))
                      - .15 * text.rstrip('"”’»)').endswith('?') - .05 * ('?' in text)
                      - .05 * text.startswith(('"', '“', '«')) - .03 * (len(text) > 300)
                      - .03 * min(_names(text), 4) - .06 * _starts_with_name(text, vocabulary)
                      - .1 * bool(DISCOURSE.search(text)) - .3 * _interleaved(text, vocabulary)
                      - min(.2, .04 * len(MATH.findall(text)))
                      # v6: needs the previous sentence or a figure to be understood.
                      - .17 * bool(ANAPHORIC.match(text)) - .2 * bool(FIGURE_REF.search(text)))
        scores[i] = (.5 * vectors[i] @ section_centroid[s['section']] + .3 * vectors[i] @ block_centroid[(s['section'], s['block'])]
                     + .05 * (by_block[(s['section'], s['block'])][0] == i) + quality[i]
                     # The author's own "Summary"/"Conclusion" subsections condense the section.
                     + .08 * title_key(blocks_by_section[s['section']][s['block']]['title'] or '').startswith(RECAPS))

    # Words per section grow with the square root of its size; every section gets a sentence.
    weights = {n: math.sqrt(len(ids)) for n, ids in by_section.items()}
    budget = LENGTHS[length]
    picked = []
    for n, ids in sorted(by_section.items()):
        if cancelled():
            raise ProcessingCancelled()
        allowance = budget * weights[n] / sum(weights.values())
        blocks = sorted({sentences[i]['block'] for i in ids}, key=lambda b: -len(by_block[(n, b)]))
        firsts = []
        # One representative per subsection first (largest subsections first) while the allowance lasts.
        used = 0
        for block in blocks:
            best = max(by_block[(n, block)], key=lambda i: scores[i])
            if firsts and used + words[best] > allowance:
                continue
            firsts.append(best)
            used += words[best]
        rest = [i for i in ids if i not in firsts]
        extra = _mmr(rest, scores, vectors, max(0, allowance - used), words, already=firsts, minimum=0) if used < allowance * .9 else []
        picked.extend(firsts + extra)
    picked_set = set(picked)

    # Main ideas: close to the whole document, favouring the opening section and the end of the
    # last one, where authors state their thesis and conclusion; not repeated in the chapters below.
    last = max(by_section)
    closing = set(by_section[last][int(len(by_section[last]) * .8):]) if len(by_section) > 1 else set()
    # The introduction states the subject; a preface mostly describes the book, so it comes second.
    keys = {n: title_key(content[n].title) for n in by_section}
    intro = (next((n for n in by_section if keys[n].startswith(('giriş', 'giris', 'introduction'))), None)
             or next((n for n in by_section if keys[n].startswith(('önsöz', 'onsoz', 'preface'))), None)
             or min(by_section))
    opening = set(by_section[intro]) if len(by_section) > 2 else set()
    overview_scores = {i: float(vectors[i] @ document_centroid) + float(quality[i])
                       + .08 * (i in opening) + .08 * (i in closing) - .1 * (i in picked_set)
                       for i in range(len(sentences))}
    overview, per_section = [], Counter()
    for i in sorted(overview_scores, key=overview_scores.get, reverse=True):
        if len(overview) == OVERVIEW_SENTENCES[length]:
            break
        if (per_section[sentences[i]['section']] >= 2 or any(float(vectors[i] @ vectors[j]) > .45 for j in overview)
                or (i not in picked_set and any(float(vectors[i] @ vectors[j]) > .8 for j in picked))):
            continue
        overview.append(i)
        per_section[sentences[i]['section']] += 1
    overview.sort()

    surfaces = defaultdict(Counter)
    for s, terms in zip(sentences, term_lists):
        for word in re.findall(r'(?u)\b[^\W\d_]{3,}\b', s['text']):
            stem = _stem(fold(word))
            # Names (never written in lowercase in the document) are not concepts.
            if stem in terms and vocabulary.lowercase[word.casefold()]:
                surfaces[stem][word.casefold()] += 1
    section_terms = {n: [term_lists[i] for i in ids] for n, ids in by_section.items()}
    section_df = Counter(term for lists in section_terms.values() for term in {t for terms in lists for t in terms})
    sentence_df = Counter(term for terms in term_lists for term in set(terms))

    def item(i):
        s = sentences[i]
        chunk = s['chunk']
        section = content[s['section']]
        block = blocks_by_section[s['section']][s['block']]
        return {'text': s['text'], 'source': chunk.source, 'location': chunk.location,
                'category': _category(s['text']), 'section': section.title, 'subsection': block['title'] or '',
                'references': [{'source': chunk.source, 'location': chunk.location, 'quote': _quote(s['text'], chunk)}]}

    progress('validating', 1, 1)
    multiple = len(structure.sources) > 1
    # Equal page windows only spread the selection; readers see one part per such document.
    groups = []
    for n in sorted(by_section):
        section = content[n]
        group_key = ('window', section.source) if section.method == 'window' else ('section', n)
        if groups and groups[-1][0] == group_key:
            groups[-1][1].append(n)
        else:
            groups.append((group_key, [n]))
    chapters, sections_output = [], []
    for group_key, members in groups:
        first, last = content[members[0]], content[members[-1]]
        ids = sorted(i for i in picked if sentences[i]['section'] in members)
        subsections = []
        for i in ids:
            title = blocks_by_section[sentences[i]['section']][sentences[i]['block']]['title'] or ''
            if not subsections or subsections[-1]['title'] != title:
                subsections.append({'title': title, 'findings': []})
            subsections[-1]['findings'].append(item(i))
        background, parts = (section_df, len(by_section)) if len(by_section) > 1 else (sentence_df, len(sentences))
        keywords = _keywords([terms for n in members for terms in section_terms[n]], surfaces, KEYWORDS[length], background, parts)
        windowed = group_key[0] == 'window'
        span = first.span if len(members) == 1 else f"{first.span.split('–')[0]}–{last.span.split('–')[-1].split()[-1]}"
        name = first.source if windowed else (f'{first.source} — ' if multiple else '') + first.title
        chapters.append({'title': name, 'span': span, 'keywords': keywords, 'subsections': subsections})
        if by_section:
            sections_output.append({'title': name if windowed or first.title == first.span else f'{name} · {span}',
                                    'findings': [f for sub in subsections for f in sub['findings']]})
    # The flat list (reports, PDF) holds each sentence once; chapters may repeat a main idea in place.
    main_ideas = {sentences[i]['text'] for i in overview}
    findings = [item(i) for i in overview] + [f for chapter in chapters for sub in chapter['subsections']
                                             for f in sub['findings'] if f['text'] not in main_ideas]
    excluded = [f'{s.title} ({s.span})' for s in structure.sections if id(s) not in rank]
    subsection_count = sum(len(blocks) for blocks in blocks_by_section.values())
    result = {'notice': 'Kaynak cümleleri seçilmiştir; yeni bilgi veya çeviri üretilmemiştir. Kritik bilgileri özgün sayfalardan kontrol edin.',
              'coverage': (f'{len(items)} indeks parçası tarandı; {len(content)} içerik bölümü ve {subsection_count} alt başlıktaki '
                           f'{len(sentences)} tam cümleden {len(findings)} kaynaklı cümle seçildi.'
                           + (f' Özet dışı yardımcı bölümler: {", ".join(excluded)}.' if excluded else '')
                           + ' Okunamayan sayfalar bu kapsama dahil değildir.'),
              'findings': findings,
              'overview': [item(i) for i in overview],
              'keywords': _keywords(term_lists, surfaces, KEYWORDS[length] + 2, sentence_df, len(sentences)),
              'chapters': chapters,
              'sections': sections_output,
              'outline': [{'source': s.source, 'title': s.title, 'span': s.span, 'auxiliary': id(s) not in rank}
                          for s in structure.sections],
              'processed_chunks': len(items), 'total_chunks': len(items), 'cached': False}
    storage.save_generation(key, result)
    return result

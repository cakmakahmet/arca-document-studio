/** Bir kaynak parçasında aramayla en çok örtüşen cümleyi bulur ve eşleşen kelimeleri işaretler.
 *  Metin değiştirilmez; yalnızca hangi kısmın öne çıkarılacağı seçilir. */

export interface Part { t: string; m: boolean; }
export interface Focus { context: string; hit: Part[]; more: boolean; }

const STOP = new Set(['için', 'olan', 'olarak', 'veya', 'ile', 'gibi', 'daha', 'kadar', 'nedir', 'nasıl', 'hangi', 'neler', 'mıdır', 'midir', 'the', 'and', 'for', 'what', 'how']);

export function fold(text: string): string {
  return text.toLocaleLowerCase('tr-TR').normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/ı/g, 'i');
}

function stems(query: string): string[] {
  return [...new Set(fold(query).match(/[\p{L}\p{N}]{3,}/gu) ?? [])]
    .filter(w => !STOP.has(w))
    .map(w => w.slice(0, Math.max(3, Math.min(w.length, 5))));
}

function segments(text: string): string[] {
  return text.split(/\n+/).flatMap(line => line.split(/(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ0-9“"(])/u)).map(s => s.trim()).filter(Boolean);
}

/** Kelime başlarında kök eşleşmelerini işaretler. */
function mark(segment: string, keys: string[]): Part[] {
  const parts: Part[] = [];
  const re = /[\p{L}\p{N}]+|[^\p{L}\p{N}]+/gu;
  for (const token of segment.match(re) ?? []) {
    const hit = /[\p{L}\p{N}]/u.test(token) && keys.some(k => fold(token).startsWith(k));
    const last = parts[parts.length - 1];
    if (last && last.m === hit) last.t += token; else parts.push({ t: token, m: hit });
  }
  return parts;
}

export function focus(text: string, query: string): Focus {
  const keys = stems(query);
  const segs = segments(text);
  if (!segs.length) return { context: '', hit: [{ t: text, m: false }], more: false };
  let best = 0, bestScore = -1;
  segs.forEach((s, i) => {
    const words = fold(s).match(/[\p{L}\p{N}]+/gu) ?? [];
    const found = keys.filter(k => words.some(w => w.startsWith(k))).length;
    // Başlık gibi çok kısa satırlar ve kesik başlangıçlar biraz geri düşer.
    const score = found - (s.length < 25 ? 0.5 : 0) - (/^[a-zçğıöşü]/.test(s) && i === 0 ? 0.3 : 0);
    if (score > bestScore) { bestScore = score; best = i; }
  });
  const prev = best > 0 ? segs[best - 1] : '';
  // Önceki satır kısa bir başlıksa bağlam olarak gösterilir.
  const context = prev && prev.length <= 90 ? prev : '';
  return { context, hit: mark(segs[best], keys), more: segs.length > 1 };
}

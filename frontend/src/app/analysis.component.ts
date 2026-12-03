import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, SearchResponse, Source, errorText } from './api.service';
import { StateService } from './state.service';
import { HighlightsComponent } from './highlights.component';
import { ReportComponent } from './report.component';
import { PromptComponent } from './prompt.component';
import { AskComponent } from './ask.component';
import { Focus, focus } from './focus';

type Tab = 'search' | 'ask' | 'highlights' | 'report' | 'prompt';
const CHATTY = /\b(özetle|özet çıkar|yaz(ar mısın|ın)?|e-?posta|mail|anlat|merhaba|nasılsın|yorumla|çevir)\b/i;

export function cleanText(text: string): string {
  // Konum işaretleri ve Word başlık stillerinden gelen "#" önekleri gösterilmez.
  return text.replace(/\[(?:Satır|Paragraf|Sayfa)[^\]]*\]\s*/g, '').replace(/^#{1,4}\s+/gm, '').trim();
}

@Component({
  selector: 'app-analysis',
  standalone: true,
  imports: [FormsModule, HighlightsComponent, ReportComponent, PromptComponent, AskComponent],
  template: `
  <div class="page">
    <h1>Analiz</h1>

    <section class="card tight set" aria-label="Çalışma seti">
      <span class="small strong muted">Arama yapılan belgeler ({{ state.worksetNames().length }})</span>
      @for (n of state.worksetNames(); track n) { <span class="chip"><span class="dot ok"></span>{{ n }}</span> }
      @if (!state.workset()) { <span class="small muted">Henüz belge seçilmedi.</span> }
      <span class="spacer"></span>
      <button type="button" class="btn" (click)="state.openSelector()">{{ state.workset() ? 'Belgeleri değiştir' : 'Belge seç' }}</button>
    </section>

    @if (state.workset()?.warnings?.length) {
      <details class="warnbox"><summary>Bu belgelerde {{ state.workset()!.warnings.length }} işleme notu var (taranmış ya da okunamayan sayfalar)</summary>
        @for (w of state.workset()!.warnings; track $index) { <p class="xs">{{ w }}</p> }
      </details>
    }

    <section class="card flat">
      <div class="tabs" role="tablist" aria-label="Ne yapmak istiyorsunuz">
        @for (t of tabs; track t.id) {
          <button type="button" role="tab" class="tab" [attr.aria-selected]="tab() === t.id" (click)="tab.set(t.id)">
            <strong>{{ t.name }}</strong><span>{{ t.hint }}</span>
          </button>
        }
      </div>

      <div class="panel">
        @if (!state.workset()) {
          <div class="empty">
            <h2>Önce arama yapılacak belgeleri seçin</h2>
            <p class="small muted">Kütüphanenizden bir veya birkaç belge seçin. İlk kez kullanılan belgeler bir kez hazırlanır.</p>
            <button type="button" class="btn primary" (click)="state.openSelector()">Belge seç</button>
          </div>
        } @else {
          @switch (tab()) {
            @case ('search') {
              <form class="ask" (submit)="search(); $event.preventDefault()">
                <label for="q" class="strong">Belgelerde neyi arıyorsunuz?</label>
                <div class="row">
                  <input id="q" class="input grow" name="q" maxlength="4000" [ngModel]="query()" (ngModelChange)="query.set($event)"
                         placeholder="Örn. kritik hatalara yanıt süresi" autocomplete="off" />
                  <button type="submit" class="btn primary" [disabled]="!query().trim() || busy()">Belgede ara</button>
                </div>
                <p class="small tip">İpucu: Belgede geçmesini beklediğiniz kelimelerle tek bir konu yazın. Örneğin “ceza” yerine “eğitim vermeyen işverene idari para cezası”.</p>
                @if (chatty()) {
                  <p class="warnbox">Bu sekme belgede arar, cevap yazmaz. Soru sorup kaynaklı bir cevap almak için <button type="button" class="linkish" (click)="tab.set('ask')">Soru sor</button> sekmesini kullanın.</p>
                }
                <details class="small adv"><summary>Gelişmiş</summary>
                  <label class="row">Gösterilecek sonuç sayısı
                    <select class="select narrow" name="k" [ngModel]="topK()" (ngModelChange)="topK.set(+$event)">
                      @for (n of [5, 8, 12, 20]; track n) { <option [value]="n">{{ n }}</option> }
                    </select></label>
                </details>
              </form>

              @if (busy()) { <div class="progress indeterminate"><div></div></div> }
              @if (error()) { <p class="errbox">{{ error() }}</p> }
              @if (result(); as r) {
                <div class="res-head">
                  <h2>{{ r.sources.length ? 'Belgelerde bulunan ' + r.sources.length + ' ilgili yer' : 'İlgili yer bulunamadı' }}</h2>
                  <p class="small muted">{{ r.sources.length ? 'Bunlar ARCA\\'nın yazdığı cevaplar değil, belgelerden birebir alıntılardır.' : 'Farklı kelimelerle ya da daha belirli bir konuyla yeniden deneyin.' }}</p>
                  @if (r.weak_match) { <p class="warnbox">Eşleşmeler zayıf. Sonuçları kullanmadan önce kontrol edin ya da aramayı daraltın.</p> }
                </div>
                @for (s of r.sources; track s.number) {
                  <article class="result">
                    <span class="num">{{ s.number }}</span>
                    <div class="body">
                      <span class="small muted"><strong class="doc">{{ s.source }}</strong> · {{ s.location }}@if (s.section) { · {{ s.section }} }</span>
                      @if (expanded().has(s.number)) {
                        <blockquote>“{{ clean(s.text) }}”</blockquote>
                      } @else {
                        @if (focusOf(s); as f) {
                          @if (f.context) { <span class="ctx">{{ f.context }}</span> }
                          <blockquote>“@for (p of f.hit; track $index) {@if (p.m) {<mark>{{ p.t }}</mark>} @else {{{ p.t }}}}”</blockquote>
                        }
                      }
                      <div class="row actions">
                        @if (focusOf(s).more) { <button type="button" class="btn ghost sm" (click)="expand(s.number)">{{ expanded().has(s.number) ? 'Yalnızca ilgili cümle' : 'Çevresiyle göster' }}</button> }
                        <button type="button" class="btn ghost sm" (click)="copy(s)">Kopyala</button>
                        <button type="button" class="btn ghost sm" (click)="togglePrompt(s)">{{ inPrompt(s) ? '✓ Prompt\\'a eklendi' : 'Prompt\\'a ekle' }}</button>
                      </div>
                    </div>
                  </article>
                }
              }
            }
            @case ('ask') { <app-ask (openReport)="tab.set('report')" /> }
            @case ('highlights') { <app-highlights /> }
            @case ('report') { <app-report /> }
            @case ('prompt') { <app-prompt /> }
          }
        }
      </div>
    </section>
  </div>`,
  styles: [`
    .set { flex-direction: row; flex-wrap: wrap; align-items: center; gap: 10px; }
    .strong { font-weight: 600; }
    .flat { padding: 0; gap: 0; }
    .panel { padding: 18px 20px; display: flex; flex-direction: column; gap: 14px; }
    .empty { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; padding: 12px 0; }
    .ask { display: flex; flex-direction: column; gap: 8px; }
    .grow { flex: 1 1 320px; width: auto; }
    .tip { color: var(--text-2); }
    .adv summary { cursor: pointer; color: var(--accent); }
    .narrow { width: auto; min-height: 36px; }
    .res-head { display: flex; flex-direction: column; gap: 4px; padding-top: 6px; border-top: 1px solid var(--soft); }
    .doc { color: var(--text); font-weight: 600; }
    .ctx { font-size: 12px; font-weight: 600; letter-spacing: .02em; color: var(--muted); }
    mark { background: #FDF3C4; color: inherit; padding: 0 1px; border-radius: 2px; }
    .actions { gap: 4px; }
    .linkish { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; cursor: pointer; font: inherit; }
  `]
})
export class AnalysisComponent {
  state = inject(StateService);
  private api = inject(ApiService);
  clean = cleanText;
  tabs: { id: Tab; name: string; hint: string }[] = [
    { id: 'search', name: 'Belgede ara', hint: 'İlgili cümleleri konumuyla bul' },
    { id: 'ask', name: 'Soru sor', hint: 'Yapay zekâ alıntılardan cevap yazar' },
    { id: 'highlights', name: 'Öne çıkanlar', hint: 'Belgenin önemli cümlelerini seç' },
    { id: 'report', name: 'Rapor', hint: 'Seçili belgelerden rapor hazırla' },
    { id: 'prompt', name: 'Prompt hazırla', hint: 'Başka bir yapay zekâ için kaynaklı istem' }
  ];
  tab = signal<Tab>('search');
  query = signal('');
  topK = signal(8);
  busy = signal(false);
  error = signal('');
  result = signal<SearchResponse | null>(null);
  expanded = signal<Set<number>>(new Set());
  chatty = computed(() => CHATTY.test(this.query()));

  search() {
    const ws = this.state.workset();
    if (!ws || !this.query().trim()) return;
    this.busy.set(true); this.error.set(''); this.expanded.set(new Set());
    this.api.search(ws.session_id, this.query().trim(), this.topK()).subscribe({
      next: r => { this.busy.set(false); this.lastQuery = this.query().trim(); this.result.set(r); },
      error: e => { this.busy.set(false); this.error.set(errorText(e, 'Arama yapılamadı.'));
        if (e.status === 404) this.state.notify('Çalışma seti süresi doldu; belgeleri yeniden seçin.', true); }
    });
  }
  private focusCache = new Map<string, Focus>();
  private focusQuery = '';
  /** Parça içinde aramayla en çok örtüşen cümle; arama değişene kadar önbellekte. */
  focusOf(s: Source): Focus {
    const q = this.lastQuery;
    if (q !== this.focusQuery) { this.focusCache.clear(); this.focusQuery = q; }
    const k = `${s.source}#${s.ordinal}`;
    let f = this.focusCache.get(k);
    if (!f) { f = focus(cleanText(s.text), q); this.focusCache.set(k, f); }
    return f;
  }
  private lastQuery = '';
  expand(n: number) { this.expanded.update(s => { const x = new Set(s); x.has(n) ? x.delete(n) : x.add(n); return x; }); }
  async copy(s: Source) {
    const text = this.expanded().has(s.number) ? cleanText(s.text) : this.focusOf(s).hit.map(p => p.t).join('');
    try { await navigator.clipboard.writeText(`“${text}” (${s.source}, ${s.location})`); this.state.notify('Alıntı kaynağıyla kopyalandı.'); }
    catch { this.state.notify('Kopyalanamadı; metni seçerek kopyalayabilirsiniz.', true); }
  }
  inPrompt(s: Source) { return this.state.promptSources().some(p => p.source === s.source && p.ordinal === s.ordinal); }
  togglePrompt(s: Source) {
    this.state.promptSources.update(list => this.inPrompt(s) ? list.filter(p => !(p.source === s.source && p.ordinal === s.ordinal)) : [...list, s]);
  }
}

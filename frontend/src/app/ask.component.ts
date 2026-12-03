import { Component, OnInit, computed, inject, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, AskResponse, AskSentence, ModelSettings, Source, errorText } from './api.service';
import { StateService } from './state.service';
import { cleanText } from './analysis.component';

const STATUS: Record<AskSentence['status'], { mark: string; cls: string; note: string }> = {
  dayanakli: { mark: '✓', cls: 'ok', note: '' },
  bilgi: { mark: 'i', cls: 'info', note: '' },
  zayif: { mark: '!', cls: 'weak', note: 'Kaynağı zayıf: alıntıyla tam örtüşmüyor. Kullanmadan önce kontrol edin.' },
  kaynaksiz: { mark: '!', cls: 'none', note: 'Bu bilgi alıntılarda yok. Yapay zekâ eklemiş olabilir; kullanmadan önce belgeden kontrol edin.' }
};

/** Analiz › Soru sor: alıntılardan yapay zekâ cevabı; model cevap veremezse alıntılar (LLM'siz sonuç). */
@Component({
  selector: 'app-ask',
  standalone: true,
  imports: [FormsModule],
  template: `
  <form class="ask" (submit)="ask(); $event.preventDefault()">
    <label for="ask-q" class="strong">Belgelere ne sormak istiyorsunuz?</label>
    <div class="row">
      <input id="ask-q" class="input grow" name="q" maxlength="2000" [ngModel]="question()" (ngModelChange)="question.set($event)"
             placeholder="Örn. Kritik hatalarda yanıt süresi ne, uyulmazsa ne olur?" autocomplete="off" />
      <button type="submit" class="btn primary" [disabled]="!question().trim() || busy()">Sor</button>
    </div>
    <p class="small tip">Soruyu normal cümleyle yazabilirsiniz. ARCA önce belgelerde ilgili yerleri bulur, yapay zekâ yalnızca o alıntılardan cevap yazar.</p>
  </form>

  @if (settings(); as st) {
    @if (!st.enabled || !anyKey()) {
      <div class="info row">
        <span class="grow">Yapay zekâ ile soru sorma {{ st.enabled ? 'için anahtar yok' : 'kapalı' }}. Sorarsanız ARCA yalnızca belgelerden alıntı gösterir.</span>
        @if (!anyKey()) { <button type="button" class="btn sm" (click)="state.go('keys')">Ücretsiz anahtar al</button> }
        @else { <button type="button" class="btn sm" (click)="state.go('settings')">Ayarlar</button> }
      </div>
    }
  }

  @if (busy()) {
    <div class="progress indeterminate" role="progressbar" aria-label="Cevap hazırlanıyor"><div></div></div>
    <p class="small muted">ARCA ilgili yerleri buluyor, yapay zekâ cevap yazıyor…</p>
  }
  @if (error()) { <p class="errbox">{{ error() }}</p> }

  @if (result(); as r) {
    @if (r.answer) {
      <article class="answer" aria-label="Yapay zekâ cevabı">
        <header class="row">
          <span class="badge new">Yapay zekâ cevabı</span>
          <span class="small muted">{{ r.provider }} yazdı · {{ r.seconds }} sn · {{ r.sources.length }} alıntıdan</span>
          <span class="spacer"></span>
          <button type="button" class="btn sm" (click)="copy(r)">Kopyala</button>
          <button type="button" class="btn sm" (click)="addToReport(r)">Rapora ekle</button>
        </header>
        <div class="sentences">
          @for (s of r.sentences; track $index) {
            <div class="sentence" [class]="'sentence ' + status(s).cls">
              <span class="mark" aria-hidden="true">{{ status(s).mark }}</span>
              <div class="body">
                <p>{{ s.text }}
                  @for (c of s.citations; track c) {
                    <button type="button" class="cite" (click)="jump(c)" [attr.aria-label]="c + ' numaralı alıntıya git'">{{ c }}</button>
                  }
                </p>
                @if (status(s).note) { <span class="note">{{ status(s).note }}</span> }
              </div>
            </div>
          }
        </div>
        <footer class="legend">
          <span><span class="dot ok"></span>Kaynakta var</span>
          <span><span class="dot warn"></span>Kaynağı zayıf, kontrol edin</span>
          <span><span class="dot bad"></span>Kaynakta yok, yapay zekâ eklemiş</span>
        </footer>
      </article>
    } @else if (r.sources.length) {
      <div class="fallback" role="status">
        <strong>Yapay zekâ şu anda cevap veremiyor; belgelerde bulunan yerler aşağıda.</strong>
        <span>{{ reasonText(r) }}</span>
        @if (r.attempts.length) { <span class="xs">{{ attemptsText(r) }}@if (renewal()) { · ilk yenilenme yaklaşık {{ renewal() }} sonra }</span> }
        @if (anyKey()) {
          <div class="row">
            <button type="button" class="btn primary sm" (click)="state.go('keys')">Kendi ücretsiz anahtarımı al</button>
            <span class="small">Beklemek istemiyorsanız: yaklaşık 2 dakika, kredi kartı istenmez.</span>
          </div>
        }
      </div>
    }

    @if (r.sources.length) {
      <div class="res-head">
        <h2>{{ r.answer ? 'Cevabın dayandığı ' + r.sources.length + ' alıntı' : 'Belgelerde bulunan ' + r.sources.length + ' ilgili yer' }}</h2>
        <p class="small muted">Belgelerden birebir.{{ r.answer ? ' Cevaptaki numaralar bunları gösterir.' : ' Bunlar ARCA\\'nın yazdığı cevaplar değildir.' }}</p>
        @if (r.weak_match) { <p class="warnbox">Eşleşmeler zayıf. Soruyu belgede geçen kelimelerle yeniden yazmayı deneyin.</p> }
      </div>
      @for (s of r.sources; track s.number) {
        <article class="result" [id]="'alinti-' + s.number" [class.flash]="flash() === s.number">
          <span class="num">{{ s.number }}</span>
          <div class="body">
            <span class="small muted"><strong class="doc">{{ s.source }}</strong> · {{ s.location }}@if (s.section) { · {{ s.section }} }</span>
            <blockquote>“{{ clean(s.text) }}”</blockquote>
          </div>
        </article>
      }
      @if (r.answer) {
        <p class="xs muted">Sorunuz ve bu {{ r.sources.length }} alıntı {{ r.provider }} hizmetine gönderildi; belgenin tamamı gönderilmez. Bir sağlayıcının kotası dolarsa ARCA sıradakine kendisi geçer.
          <button type="button" class="linkish" (click)="state.go('settings')">Ayarlar</button></p>
      }
    } @else {
      <div class="res-head">
        <h2>İlgili yer bulunamadı</h2>
        <p class="small muted">{{ r.reason || 'Farklı kelimelerle ya da daha belirli bir konuyla yeniden deneyin.' }}</p>
      </div>
    }
  }`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 14px; }
    .ask { display: flex; flex-direction: column; gap: 8px; }
    .strong { font-weight: 600; }
    .grow { flex: 1 1 320px; width: auto; }
    .tip { color: var(--text-2); }
    .answer { border: 1px solid var(--accent-line); border-radius: var(--radius); background: #FBFCFF; display: flex; flex-direction: column; }
    .answer > header { padding: 12px 16px; border-bottom: 1px solid #E3E9F8; }
    .sentences { padding: 12px 16px; display: flex; flex-direction: column; gap: 8px; }
    .sentence { display: flex; gap: 10px; align-items: flex-start; padding: 8px 10px; border-radius: 8px; }
    .sentence .mark { flex: 0 0 22px; height: 22px; border-radius: 11px; color: #fff; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; margin-top: 2px; }
    .sentence .body { flex: 1 1 auto; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
    .sentence p { font-size: 15px; line-height: 1.6; overflow-wrap: anywhere; }
    .sentence .note { font-size: 12px; font-weight: 600; }
    .ok .mark { background: #15803D; }
    .info .mark { background: #64748B; }
    .weak { background: var(--warn-bg); } .weak .mark { background: #B45309; } .weak .note { color: var(--warn); }
    .none { background: var(--bad-bg); } .none .mark { background: var(--bad); } .none .note { color: var(--bad); }
    .cite { display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 22px; padding: 0 6px; margin-left: 3px; border: 0; border-radius: 5px; background: var(--accent-soft); color: var(--accent); font-size: 12px; font-weight: 700; cursor: pointer; vertical-align: 1px; }
    .cite:hover { background: var(--accent-line); }
    .legend { display: flex; flex-wrap: wrap; gap: 14px; padding: 10px 16px; border-top: 1px solid #E3E9F8; font-size: 12px; color: var(--text-2); }
    .legend > span { display: inline-flex; align-items: center; gap: 6px; }
    .dot.bad { background: var(--bad); }
    .fallback { display: flex; flex-direction: column; gap: 6px; padding: 14px 16px; border-radius: var(--radius); background: #FFFBEB; border: 1px solid #F3D9A4; color: #78350F; font-size: 13px; line-height: 1.5; }
    .fallback strong { font-size: 15px; font-weight: 600; }
    .res-head { display: flex; flex-direction: column; gap: 4px; padding-top: 6px; border-top: 1px solid var(--soft); }
    .doc { color: var(--text); font-weight: 600; }
    .flash { outline: 2px solid var(--accent); outline-offset: 2px; }
    .linkish { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; cursor: pointer; font: inherit; }
  `]
})
export class AskComponent implements OnInit {
  openReport = output<void>();
  state = inject(StateService);
  private api = inject(ApiService);
  clean = cleanText;
  question = signal('');
  busy = signal(false);
  error = signal('');
  result = signal<AskResponse | null>(null);
  settings = signal<ModelSettings | null>(null);
  flash = signal<number | null>(null);
  anyKey = computed(() => (this.settings()?.providers ?? []).some(p => p.has_key));
  /** Bekleyen sağlayıcılardan en erken yenilenecek olanın kalan süresi. */
  renewal = computed(() => {
    const waits = (this.settings()?.providers ?? []).filter(p => p.has_key && p.paused_seconds > 0).map(p => p.paused_seconds);
    return waits.length ? duration(Math.min(...waits)) : '';
  });

  ngOnInit() { this.loadSettings(); }
  private loadSettings() { this.api.modelSettings().subscribe({ next: s => this.settings.set(s), error: () => {} }); }

  status(s: AskSentence) { return STATUS[s.status] ?? STATUS.bilgi; }

  ask() {
    const ws = this.state.workset();
    const q = this.question().trim();
    if (!ws || !q || this.busy()) return;
    this.busy.set(true); this.error.set(''); this.result.set(null);
    this.api.ask(ws.session_id, q).subscribe({
      next: r => { this.busy.set(false); this.result.set(r); if (!r.answer) this.loadSettings(); },
      error: e => { this.busy.set(false); this.error.set(errorText(e, 'Soru gönderilemedi.'));
        if (e.status === 404) this.state.notify('Çalışma seti süresi doldu; belgeleri yeniden seçin.', true); }
    });
  }

  reasonText(r: AskResponse): string {
    const outcomes = r.attempts.map(a => a.outcome);
    if (!outcomes.length) return r.reason || 'Yapay zekâ bağlantısı kurulmamış.';
    if (outcomes.every(o => o.includes('kota') || o.includes('beklemede') || o.includes('hız')))
      return 'Ücretsiz kota doldu. Kota yenilenince ARCA yapay zekâyla yeniden cevap yazar; beklemek için bir şey yapmanız gerekmez.';
    if (outcomes.some(o => o.includes('bağlantı') || o.includes('zaman')))
      return 'Yapay zekâ hizmetine ulaşılamadı. İnternet bağlantınızı kontrol edin; ARCA bir dakika sonra yeniden dener.';
    return r.reason || 'Yapay zekâ hizmeti şu anda cevap vermiyor.';
  }
  attemptsText(r: AskResponse) { return r.attempts.map(a => `${a.provider}: ${a.outcome}`).join(' · '); }

  jump(n: number) {
    document.getElementById('alinti-' + n)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    this.flash.set(n);
    setTimeout(() => this.flash.set(null), 1600);
  }

  addToReport(r: AskResponse) {
    if (!r.answer) return;
    const current = this.state.reportDraft();
    if (current && current.sections.length >= 64) {
      this.state.notify('Raporda en fazla 64 bölüm olabilir. Önce bir bölümü kaldırın.', true);
      return;
    }
    const labels = { dayanakli: 'Kaynakta var', zayif: 'Kaynağı zayıf; kontrol edin', kaynaksiz: 'Kaynakta yok; kullanmadan önce kontrol edin', bilgi: 'Bilgi' };
    const items = (r.sentences?.length ? r.sentences : [{ text: r.answer, citations: [], status: 'kaynaksiz' as const, support: 0 }]).map(s => ({
      text: `${s.text} [${labels[s.status]}]`, original: s.text, origin: 'user' as const,
      source: '', location: '', author: `Yapay zekâ: ${r.provider ?? ''}`, role: 'Belgeden birebir alıntı değildir; kaynaklardan kontrol edin.',
      references: r.sources.filter(source => s.citations.includes(source.number)).map(source => ({ source: source.source, location: source.location, quote: source.text }))
    }));
    const section = { title: `Soru: ${r.question}`.slice(0, 200), kind: 'user', items };
    const documents = [...new Set([...(current?.documents ?? []), ...r.sources.map(s => s.source)])];
    if (items.length > 100 || documents.length > 20) {
      this.state.notify('Bu cevap rapor sınırlarını aşıyor. Kaynaklarıyla kopyalayabilirsiniz.', true);
      return;
    }
    this.state.reportDraft.set(current ? { ...current, documents, sections: [...current.sections, section] } : {
      title: 'Yapay zekâ soru ve cevapları', date: new Date().toLocaleDateString('sv-SE'), documents, sections: [section], template: 'executive'
    });
    this.state.notify('Cevap, kaynakları ve kontrol uyarılarıyla rapora eklendi.');
    this.openReport.emit();
  }

  async copy(r: AskResponse) {
    const sources = r.sources.map((s: Source) => `[${s.number}] ${s.source}, ${s.location}`).join('\n');
    const text = `${r.answer}\n\nKaynaklar:\n${sources}\n\n(Yapay zekâ yazdı: ${r.provider}. Kaynaksız işaretli cümleleri belgeden kontrol edin.)`;
    try { await navigator.clipboard.writeText(text); this.state.notify('Cevap kaynaklarıyla kopyalandı.'); }
    catch { this.state.notify('Kopyalanamadı; metni seçerek kopyalayabilirsiniz.', true); }
  }
}

export function duration(seconds: number): string {
  if (seconds < 90) return `${Math.max(1, Math.round(seconds))} sn`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} dk`;
  return `${Math.round(seconds / 3600)} saat`;
}

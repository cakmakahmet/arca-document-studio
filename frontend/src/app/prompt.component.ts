import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, downloadBlob, errorText } from './api.service';
import { StateService } from './state.service';
import { cleanText } from './analysis.component';

@Component({
  selector: 'app-prompt',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="pr">
    <div class="left">
      <p class="small muted">ARCA metin yazmaz; bulunan kaynaklarla bir yapay zekâ asistanına yapıştıracağınız hazır istemi oluşturur.</p>
      <label class="field"><span>Asistandan ne istiyorsunuz?</span>
        <textarea class="textarea" rows="3" maxlength="4000" [ngModel]="question()" (ngModelChange)="question.set($event)"
          placeholder="Örn. Hizmet sağlayıcının hata yanıt sürelerini ve ihlal halinde müşterinin haklarını madde madde açıkla."></textarea></label>
      <div class="field"><span>Kaynaklar <span class="muted normal">· Belgede ara sekmesinde “Prompt'a ekle” dedikleriniz</span></span>
        @for (s of state.promptSources(); track s.source + s.ordinal) {
          <label class="src small"><input type="checkbox" [checked]="!skip().has(key(s))" (change)="flip(key(s))" />
            <span class="ellipsis"><strong>{{ s.source }}</strong> · {{ s.location }} — {{ clean(s.text) }}</span></label>
        } @empty { <p class="small muted">Henüz kaynak eklenmedi. Önce “Belgede ara” sekmesinde arayıp sonuçlardan “Prompt'a ekle”yi seçin.</p> }
      </div>
      <div class="row">
        <button type="button" class="btn primary" [disabled]="!question().trim() || !chosen().length || busy()" (click)="build()">İstemi hazırla</button>
        @if (state.promptSources().length) { <button type="button" class="btn ghost sm" (click)="state.promptSources.set([])">Kaynakları temizle</button> }
      </div>
      @if (error()) { <p class="errbox">{{ error() }}</p> }
    </div>
    <div class="right">
      <pre aria-label="Hazır istem">{{ prompt() || 'İstem burada görünecek.' }}</pre>
      <div class="row">
        <button type="button" class="btn primary" [disabled]="!prompt()" (click)="copy()">Kopyala</button>
        <button type="button" class="btn" [disabled]="!prompt()" (click)="download()">.txt indir</button>
        <span class="xs warn">Yapıştırdığınız serviste kaynak metinleri de paylaşılır; yalnızca kurumunuzun izin verdiği araçları kullanın.</span>
      </div>
    </div>
  </div>`,
  styles: [`
    .pr { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
    .left { flex: 1 1 360px; min-width: 0; display: flex; flex-direction: column; gap: 14px; }
    .right { flex: 1 1 420px; min-width: 0; display: flex; flex-direction: column; gap: 10px; }
    .normal { font-weight: 400; }
    .src { display: flex; gap: 10px; align-items: center; min-height: 40px; padding: 0 10px; border-radius: 8px; background: #F8FAFC; }
    .ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    pre { margin: 0; height: 420px; overflow: auto; padding: 16px; border-radius: 10px; background: #0F172A; color: #E2E8F0; font: 12px/1.6 var(--mono); white-space: pre-wrap; }
    .warn { color: var(--warn); flex: 1 1 220px; }
  `]
})
export class PromptComponent {
  state = inject(StateService);
  private api = inject(ApiService);
  clean = cleanText;
  question = signal('');
  prompt = signal('');
  busy = signal(false);
  error = signal('');
  skip = signal<Set<string>>(new Set());

  key(s: { source: string; ordinal: number }) { return `${s.source}#${s.ordinal}`; }
  flip(k: string) { this.skip.update(x => { const n = new Set(x); n.has(k) ? n.delete(k) : n.add(k); return n; }); }
  chosen() { return this.state.promptSources().filter(s => !this.skip().has(this.key(s))); }

  build() {
    const ws = this.state.workset();
    if (!ws) return;
    this.busy.set(true); this.error.set('');
    this.api.prompt(ws.session_id, this.question().trim(), this.chosen().map(s => ({ source: s.source, ordinal: s.ordinal }))).subscribe({
      next: r => { this.busy.set(false); this.prompt.set(r.prompt); if (r.omitted_count) this.state.notify(`${r.omitted_count} kaynak uzunluk sınırı nedeniyle isteme eklenmedi.`, true); },
      error: e => { this.busy.set(false); this.error.set(errorText(e, 'İstem hazırlanamadı.')); }
    });
  }
  async copy() {
    try { await navigator.clipboard.writeText(this.prompt()); this.state.notify('İstem kopyalandı.'); }
    catch { this.state.notify('Kopyalanamadı; metni seçerek kopyalayabilirsiniz.', true); }
  }
  download() { downloadBlob(new Blob([this.prompt()], { type: 'text/plain;charset=utf-8' }), 'ARCA_Istem.txt'); }
}

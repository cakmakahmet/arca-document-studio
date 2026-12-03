import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription } from 'rxjs';
import { ApiService, Finding, Report, Summary, downloadBlob, errorText } from './api.service';
import { StateService, jobLine } from './state.service';

@Component({
  selector: 'app-highlights',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="hl">
    <p class="small muted">Belgelerin her bölümünü en iyi temsil eden cümleler belgeden olduğu gibi seçilir; yeni metin yazılmaz. Kritik bilgileri özgün belgeden kontrol edin.</p>
    <div class="row controls">
      <label class="field"><span>Uzunluk</span>
        <select class="select" [ngModel]="length()" (ngModelChange)="length.set($event)">
          <option value="short">Kısa</option><option value="medium">Orta</option><option value="detailed">Ayrıntılı</option><option value="comprehensive">Kapsamlı</option>
        </select></label>
      <fieldset class="docs"><legend class="small strong">Belgeler</legend>
        @for (n of state.worksetNames(); track n) {
          <label class="small"><input type="checkbox" [checked]="docs().includes(n)" (change)="toggle(n)" /> {{ n }}</label>
        }
      </fieldset>
      <button type="button" class="btn primary" [disabled]="busy() || !docs().length" (click)="run()">Öne çıkanları bul</button>
      @if (busy()) { <button type="button" class="btn" (click)="cancel()">İptal</button> }
    </div>
    @if (busy()) { <p class="small" role="status">{{ status() }}</p><div class="progress indeterminate"><div></div></div> }
    @if (error()) { <p class="errbox">{{ error() }}</p> }

    @if (summary(); as s) {
      <p class="info">{{ s.coverage }}</p>
      @if (s.overview?.length) {
        <section class="block"><h2>Ana fikirler</h2>
          @for (f of s.overview!; track $index) { <blockquote class="quote">{{ f.text }} <cite>{{ f.source }} · {{ f.location }}</cite></blockquote> }
        </section>
      }
      @if (s.keywords?.length) { <p class="small"><strong>Anahtar kavramlar:</strong> {{ s.keywords!.join(', ') }}</p> }
      @for (c of s.chapters ?? []; track $index) {
        <section class="block chapter">
          <h2>{{ c.title }} <span class="small muted">{{ c.span }}</span></h2>
          @for (sub of c.subsections; track $index) {
            @if (sub.title) { <h3>{{ sub.title }}</h3> }
            <ul class="findings">@for (f of sub.findings; track $index) { <li>{{ f.text }} <cite>{{ f.location }}</cite></li> }</ul>
          }
        </section>
      }
      @if (s.warnings.length) { <details class="warnbox"><summary>İşleme notları ({{ s.warnings.length }})</summary>@for (w of s.warnings; track $index) { <p class="xs">{{ w }}</p> }</details> }
      <div class="row"><button type="button" class="btn" (click)="pdf()">PDF indir</button></div>
    }
  </div>`,
  styles: [`
    .hl { display: flex; flex-direction: column; gap: 14px; }
    .controls { align-items: flex-end; gap: 16px; }
    .docs { border: 1px solid var(--border); border-radius: 8px; padding: 6px 12px; display: flex; flex-wrap: wrap; gap: 4px 16px; max-width: 560px; }
    .strong { font-weight: 600; }
    .block { display: flex; flex-direction: column; gap: 8px; }
    .chapter { border-top: 1px solid var(--soft); padding-top: 12px; }
    .quote { margin: 0; padding: 10px 14px; background: var(--accent-softer); border-radius: 8px; line-height: 1.6; }
    cite { display: inline; font-style: normal; font-size: 12px; color: var(--muted); margin-left: 4px; }
    .findings { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 6px; line-height: 1.6; }
  `]
})
export class HighlightsComponent implements OnDestroy {
  state = inject(StateService);
  private api = inject(ApiService);
  length = signal('medium');
  docs = signal<string[]>([...this.state.worksetNames()]);
  busy = signal(false);
  status = signal('');
  error = signal('');
  summary = signal<Summary | null>(null);
  private jobId = '';
  private watch?: Subscription;

  toggle(n: string) { this.docs.update(d => d.includes(n) ? d.filter(x => x !== n) : [...d, n]); }

  run() {
    const ws = this.state.workset();
    if (!ws) return;
    this.busy.set(true); this.error.set(''); this.summary.set(null); this.status.set('Başlatılıyor…');
    this.api.summaryJob(ws.session_id, this.docs(), this.length()).subscribe({
      next: started => {
        this.jobId = started.job_id;
        this.watch = this.api.watch(started.job_id, 1200).subscribe({
          next: job => {
            this.status.set(jobLine(job));
            if (job.stage === 'completed') { this.busy.set(false); this.summary.set(job.result); }
            else if (job.stage === 'failed' || job.stage === 'cancelled') { this.busy.set(false); this.error.set(job.stage === 'failed' ? job.error || 'Öne çıkanlar bulunamadı.' : 'İşlem iptal edildi.'); }
          },
          error: e => { this.busy.set(false); this.error.set(errorText(e, 'İşlem durumu alınamadı.')); }
        });
      },
      error: e => { this.busy.set(false); this.error.set(errorText(e, 'İşlem başlatılamadı.')); }
    });
  }
  cancel() { if (this.jobId) this.api.cancel(this.jobId).subscribe({ error: () => {} }); }
  ngOnDestroy() { this.watch?.unsubscribe(); }

  pdf() {
    const s = this.summary();
    if (!s) return;
    const src = (f: Finding) => ({ ...f, original: f.text, origin: 'source' as const });
    const sections: Report['sections'] = [];
    if (s.overview?.length) sections.push({ title: 'Ana fikirler', items: s.overview.map(src) });
    for (const c of s.chapters ?? []) sections.push({ title: `${c.title} (${c.span})`.slice(0, 200), items: c.subsections.flatMap(x => x.findings.map(src)).slice(0, 100) });
    const report: Report = { title: this.docs().length === 1 ? `${this.docs()[0]} — Öne çıkanlar` : 'Öne çıkanlar', date: new Date().toISOString().slice(0, 10),
      documents: [...this.docs()], sections: sections.slice(0, 64), template: 'technical' };
    this.api.exportReport(report, 'pdf').subscribe({ next: b => downloadBlob(b, 'ARCA_One_Cikanlar.pdf'),
      error: () => this.state.notify('PDF oluşturulamadı.', true) });
  }
}

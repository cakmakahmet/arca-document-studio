import { Component, OnInit, OnDestroy, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { Subscription } from 'rxjs';
import { ApiService, Report, ReportItem, downloadBlob, errorText } from './api.service';
import { StateService, jobLine } from './state.service';

const TYPES = [
  { id: 'executive', name: 'Yönetici Özeti', hint: 'Tek sayfa: öne çıkan cümleler, önemli rakamlar ve tarihler.' },
  { id: 'technical', name: 'Teknik İnceleme Raporu', hint: 'Belge belge ve bölüm bölüm tüm seçilmiş cümleler; işleme notları ve yöntem.' },
  { id: 'decision', name: 'Karar ve Aksiyon Notu', hint: 'Yükümlülükler, süreler ve yaptırımlar tablosu; karar ve imza alanı.' }
];

@Component({
  selector: 'app-report',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="rp">
    <div class="grid-2 head">
      <label class="field"><span>Rapor konusu</span>
        <input class="input" maxlength="300" [ngModel]="topic()" (ngModelChange)="topic.set($event)" placeholder="Örn. Tedarik ve uyum yükümlülükleri" /></label>
      <label class="field"><span>Rapor türü</span>
        <select class="select" [ngModel]="type()" (ngModelChange)="type.set($event)">
          @for (t of types; track t.id) { <option [value]="t.id">{{ t.name }}</option> }
        </select></label>
    </div>
    <p class="small hint"><strong>{{ typeInfo().name }}:</strong> {{ typeInfo().hint }}</p>
    <p class="info">Rapordaki kaynak cümleleri belgelerden birebir alınır. Bir cümleyi değiştirirseniz <strong>Düzenlendi</strong> olarak işaretlenir ve özgün hâli saklanır. Kendi yorumlarınız ayrı bölümde, adınızla durur.</p>
    <div class="row">
      <button type="button" class="btn primary" [disabled]="busy()" (click)="generate()">{{ report() ? 'Raporu yeniden hazırla' : 'Raporu hazırla' }}</button>
      @if (busy()) { <button type="button" class="btn" (click)="cancel()">İptal</button> <span class="small" role="status">{{ status() }}</span> }
    </div>
    @if (busy()) { <div class="progress indeterminate"><div></div></div> }
    @if (error()) { <p class="errbox">{{ error() }}</p> }

    @if (report(); as r) {
      <div class="work">
        <div class="editor">
          <label class="field"><span>Başlık</span><input class="input" maxlength="300" [(ngModel)]="r.title" (ngModelChange)="dirty()" /></label>
          @for (s of r.sections; track $index; let si = $index) {
            <section class="sec">
              <header class="row"><h3>{{ s.title }}</h3><span class="spacer"></span>
                <button type="button" class="btn ghost sm danger" (click)="removeSection(si)">Bölümü kaldır</button></header>
              @for (it of s.items; track $index; let ii = $index) {
                <div class="item">
                  @if (it.origin === 'user') {
                    <div class="grid-2">
                      <label class="field"><span>Ad Soyad</span><input class="input" maxlength="100" [(ngModel)]="it.author" (ngModelChange)="dirty()" /></label>
                      <label class="field"><span>Görev</span><input class="input" maxlength="100" [(ngModel)]="it.role" (ngModelChange)="dirty()" placeholder="Örn. Hukuk müşaviri" /></label>
                    </div>
                    <label class="field"><span>Değerlendirme</span><textarea class="textarea" rows="3" maxlength="12000" [(ngModel)]="it.text" (ngModelChange)="dirty()"
                      placeholder="Bulgular hakkındaki görüşünüz. Bu metin raporda kaynak cümlelerinden ayrı gösterilir."></textarea></label>
                  } @else {
                    <div class="row meta">
                      @if (it.source) { <span class="xs muted">{{ it.source }} · {{ it.location }}</span> }
                      @if (it.when) { <span class="badge new">{{ it.when }}</span> }
                      @if (it.value) { <span class="badge new">{{ it.value }}</span> }
                      @if (it.origin === 'source' && it.text !== it.original) {
                        <span class="badge warn">Düzenlendi</span>
                        <button type="button" class="btn ghost sm" (click)="it.text = it.original; dirty()">Özgün hâline dön</button>
                      }
                      @if (it.origin === 'system') { <span class="badge idle">İşleme bilgisi</span> }
                    </div>
                    <textarea class="textarea" rows="2" maxlength="12000" [(ngModel)]="it.text" (ngModelChange)="dirty()" [attr.aria-label]="s.title + ' ' + (ii + 1)"></textarea>
                  }
                </div>
              }
            </section>
          }
        </div>
        <div class="preview">
          <div class="row">
            <span class="small strong muted">Önizleme</span><span class="spacer"></span>
            <button type="button" class="btn primary sm" (click)="exportAs('pdf')">PDF indir</button>
            <button type="button" class="btn sm" (click)="exportAs('docx')">Word (.docx)</button>
            <button type="button" class="btn sm" (click)="exportAs('html')">HTML</button>
          </div>
          @if (preview()) { <iframe title="Rapor önizlemesi" sandbox="" [srcdoc]="preview()"></iframe> }
          @else { <div class="stale"><p class="small muted">İçerik değişti.</p><button type="button" class="btn sm" (click)="refresh()">Önizlemeyi güncelle</button></div> }
        </div>
      </div>
    }
  </div>`,
  styles: [`
    .rp { display: flex; flex-direction: column; gap: 12px; }
    .hint { color: var(--text-2); margin-top: -4px; }
    .strong { font-weight: 600; }
    .work { display: flex; flex-wrap: wrap; gap: 20px; align-items: flex-start; }
    .editor { flex: 1 1 420px; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
    .sec { border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px; display: flex; flex-direction: column; gap: 10px; }
    .item { display: flex; flex-direction: column; gap: 6px; padding-top: 8px; border-top: 1px solid var(--soft); }
    .meta { gap: 8px; }
    .preview { flex: 1 1 380px; min-width: 0; display: flex; flex-direction: column; gap: 10px; position: sticky; top: 16px; }
    iframe { width: 100%; height: 760px; border: 1px solid var(--border); border-radius: 10px; background: #E9ECF0; }
    .stale { height: 200px; border: 1px dashed var(--border-strong); border-radius: 10px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; }
  `]
})
export class ReportComponent implements OnInit, OnDestroy {
  state = inject(StateService);
  private api = inject(ApiService);
  private sanitizer = inject(DomSanitizer);
  types = TYPES;
  topic = signal('');
  type = signal('executive');
  typeInfo = computed(() => TYPES.find(t => t.id === this.type())!);
  busy = signal(false);
  status = signal('');
  error = signal('');
  report = this.state.reportDraft;
  preview = signal<SafeHtml | null>(null);
  private jobId = '';
  private watch?: Subscription;
  private timer?: ReturnType<typeof setTimeout>;

  ngOnInit() { if (this.report()) this.refresh(); }

  generate() {
    const ws = this.state.workset();
    if (!ws) return;
    this.busy.set(true); this.error.set(''); this.status.set('Başlatılıyor…');
    this.api.reportJob(ws.session_id, this.state.worksetNames(), this.type(), this.topic()).subscribe({
      next: started => {
        this.jobId = started.job_id;
        this.watch = this.api.watch(started.job_id, 1200).subscribe({
          next: job => {
            this.status.set(jobLine(job));
            if (job.stage === 'completed') { this.busy.set(false); this.report.set(job.result as Report); this.refresh(); }
            else if (job.stage === 'failed' || job.stage === 'cancelled') { this.busy.set(false); this.error.set(job.stage === 'failed' ? job.error || 'Rapor hazırlanamadı.' : 'İşlem iptal edildi.'); }
          },
          error: e => { this.busy.set(false); this.error.set(errorText(e, 'İşlem durumu alınamadı.')); }
        });
      },
      error: e => { this.busy.set(false); this.error.set(errorText(e, 'Rapor başlatılamadı.')); }
    });
  }
  cancel() { if (this.jobId) this.api.cancel(this.jobId).subscribe({ error: () => {} }); }
  ngOnDestroy() { this.watch?.unsubscribe(); clearTimeout(this.timer); }

  dirty() {
    this.preview.set(null);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.refresh(), 900);
  }
  removeSection(i: number) { this.report()?.sections.splice(i, 1); this.dirty(); }
  refresh() {
    const r = this.report();
    if (!r) return;
    this.api.previewReport(this.clean(r)).subscribe({
      next: html => this.preview.set(this.sanitizer.bypassSecurityTrustHtml(html)),
      error: e => this.error.set(errorText(e, 'Önizleme oluşturulamadı.'))
    });
  }
  exportAs(format: 'pdf' | 'docx' | 'html') {
    const r = this.report();
    if (!r) return;
    this.api.exportReport(this.clean(r), format).subscribe({
      next: b => downloadBlob(b, `ARCA_Rapor.${format}`),
      error: async e => { let msg = 'Çıktı oluşturulamadı.'; try { msg = JSON.parse(await e.error.text()).detail ?? msg; } catch { } this.state.notify(msg, true); }
    });
  }
  /** Gönderilmeden önce boş kullanıcı alanları düzgünleştirilir. */
  private clean(r: Report): Report {
    return { ...r, sections: r.sections.map(s => ({ ...s, items: s.items.map((i: ReportItem) => ({ ...i, author: i.author ?? '', role: i.role ?? '' })) })) };
  }
}

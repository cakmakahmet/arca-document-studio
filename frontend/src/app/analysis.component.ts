import { Component, Input, OnChanges, OnDestroy, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { TextareaModule } from 'primeng/textarea';
import { Subscription, timer, exhaustMap } from 'rxjs';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { IndexedDocument, DocumentService } from './document.service';

interface Finding { text: string; source: string; location: string; category?:string; references?:{source:string;location:string;quote:string}[]; }
interface Chapter { title: string; span: string; keywords: string[]; subsections: {title:string; findings:Finding[]}[]; }
interface Summary { notice: string; coverage: string; findings: Finding[]; warnings: string[]; sections: {title:string; findings:Finding[]}[];
  overview?: Finding[]; keywords?: string[]; chapters?: Chapter[]; }
interface PackagePrompt { title: string; text: string; characters: number; }
interface PromptPackage { mode: string; size: string; prompts: PackagePrompt[]; source_characters: number; notice: string; }
interface Item extends Finding { original: string; origin: 'source' | 'user' | 'system'; author?:string; role?:string; }
interface Report { title: string; date: string; documents: string[]; sections: {title:string;items:Item[]}[]; }

@Component({
  selector: 'app-analysis', standalone: true,
  imports: [FormsModule, ButtonModule, SelectModule, TextareaModule],
  template: `
  <section class="analysis">
    <h1>{{mode === 'summary' ? 'Belge Özetleme' : 'Rapor Oluşturucu'}}</h1>
    <p>Kaynak metindeki tam cümleler seçilir; yeni bilgi veya çeviri üretilmez. Kritik hükümleri özgün sayfalardan kontrol edin.</p>
    @if (!sessionId) { <p role="status">Önce Belgelerim bölümünden belgelerinizi indeksleyin.</p> }
    <fieldset [disabled]="busy || !sessionId"><legend>İncelenecek belgeler</legend>
      @for (document of documents; track document.name) {
        <label class="document"><input type="checkbox" [checked]="selected.includes(document.name)" (change)="toggle(document.name)" /> {{document.name}}</label>
      }
    </fieldset>
    <div class="controls">
      <label>Özet uzunluğu <p-select [options]="lengths" optionLabel="label" optionValue="value" [(ngModel)]="length" [disabled]="busy" /></label>
      @if (mode === 'summary') { <label><input type="checkbox" [(ngModel)]="bySection" [disabled]="busy" /> Bölüm özetlerini göster</label> }
      @if (mode === 'report') { <label>Rapor konusu <input [(ngModel)]="topic" maxlength="300" [disabled]="busy" placeholder="Örn. Bilgi güvenliği sorumlulukları" /></label><label>Şablon <p-select [options]="templates" optionLabel="label" optionValue="value" [(ngModel)]="template" [disabled]="busy" /></label> }
      <p-button [label]="mode === 'summary' ? 'Özet Oluştur' : 'Rapor Oluştur'" icon="pi pi-bolt" [loading]="busy" [disabled]="!sessionId || !selected.length || busy" (onClick)="generate()" />
    </div>
    @if (busy) { <p role="status">{{status}}</p> }
    @if (jobId) { <p-button label="İşlemi İptal Et" severity="secondary" (onClick)="cancel()" /> }
    @if (error) { <p class="error" role="alert">{{error}}</p> }
    @if (mode === 'summary' && summary) {
      <p class="notice">{{summary.notice}} {{summary.coverage}}</p>
      @if (summary.warnings.length) {<details><summary>Belge İşleme Uyarıları · {{summary.warnings.length}} bildirim</summary>@for(warning of uniqueWarnings; track warning) {<p class="notice">{{warning}}</p>}</details>}
      @if (summary.chapters?.length) {
        @if (summary.overview?.length) {<h2>Ana fikirler</h2>@for(item of summary.overview; track $index) {<blockquote>{{item.text}} <small>{{item.location}}</small></blockquote>}}
        @if (summary.keywords?.length) {<p class="keywords"><strong>Anahtar kavramlar:</strong> {{summary.keywords!.join(', ')}}</p>}
        @for (chapter of summary.chapters!.slice(0, sectionLimit); track $index) {
          <section class="chapter"><h2>{{chapter.title}} <small class="span">{{chapter.span}}</small></h2>
            @if (chapter.keywords.length) {<p class="keywords"><strong>Kavramlar:</strong> {{chapter.keywords.join(', ')}}</p>}
            @for (sub of chapter.subsections; track $index) {
              @if (sub.title) {<h3>{{sub.title}}</h3>}
              <p class="paragraph">@for(item of sub.findings; track $index) {<span [title]="item.references?.[0]?.quote ?? ''">{{item.text}} <small class="cite">[{{item.location}}]</small> </span>}</p>
            }
          </section>
        }
        @if(summary.chapters!.length > sectionLimit){<p-button label="Daha Fazla Bölüm Göster" [outlined]="true" (onClick)="sectionLimit = sectionLimit + 20" />}
      } @else {
        @for (group of summaryGroups; track group.title) {<h2>{{group.title}}</h2>@for(item of group.items; track $index) {<blockquote>{{item.text}}<details><summary>Kaynakları ve kanıtları göster</summary>@for(ref of item.references ?? []; track $index) {<cite>{{ref.source}} · {{ref.location}}</cite><p>{{ref.quote}}</p>}</details></blockquote>}}
        @for (section of summary.sections.slice(0, sectionLimit); track $index) { <h3>{{section.title}}</h3>@for(item of section.findings; track $index) { <p>{{item.text}} <small>{{item.location}}</small></p> } }
        @if(summary.sections.length > sectionLimit){<p-button label="Daha Fazla Bölüm Göster" [outlined]="true" (onClick)="sectionLimit = sectionLimit + 20" />}
      }
      <div class="controls"><p-button label="PDF İndir" icon="pi pi-file-pdf" [disabled]="busy || !summary" (onClick)="downloadSummary()" /></div>
    }
    @if (mode === 'summary' && sessionId) {
      <section class="package">
        <h2>Hibrit Özet Paketi <small class="span">harici yapay zekâ için hazır prompt</small></h2>
        <p>Uygulama yapay zekâ çalıştırmaz. Belgenin bölüm yapısını, kapsamlı kaynak cümlelerini ve bölüm metinlerini, kendi seçtiğiniz bir yapay zekâ servisine yapıştırabileceğiniz hazır promptlara dönüştürür. Böylece kaynaklı ve akıcı bir kapsamlı özet yazdırabilirsiniz.</p>
        <div class="controls">
          <label>Paket türü <p-select [options]="packageModes" optionLabel="label" optionValue="value" [(ngModel)]="packageMode" [disabled]="busy" /></label>
          <label>Hedef model bağlamı <p-select [options]="packageSizes" optionLabel="label" optionValue="value" [(ngModel)]="packageSize" [disabled]="busy" /></label>
          <p-button label="Paketi Hazırla" icon="pi pi-box" [loading]="packageBusy" [disabled]="!selected.length || busy || packageBusy" (onClick)="preparePackage()" />
        </div>
        @if (promptPackage) {
          <p class="notice">{{promptPackage.notice}}</p>
          @if (promptPackage.prompts.length > 1) {<p>Promptları sırayla yapıştırın; her bölüm özetini son adımdaki ilgili yere ekleyin.</p>}
          @for (prompt of promptPackage.prompts; track $index) {
            <details [open]="promptPackage.prompts.length === 1"><summary>{{$index + 1}}. {{prompt.title}} · {{prompt.characters.toLocaleString('tr-TR')}} karakter</summary>
              <textarea pTextarea rows="14" readonly [value]="prompt.text"></textarea>
              <p-button label="Kopyala" icon="pi pi-copy" size="small" (onClick)="copyPrompt(prompt.text)" />
            </details>
          }
        }
      </section>
    }
    @if (mode === 'report' && report) {
      <div class="controls">
        <p-button label="Rapor Önizle" icon="pi pi-eye" [outlined]="true" (onClick)="refreshPreview()" />
        <p-button label="PDF İndir" icon="pi pi-file-pdf" [disabled]="busy" (onClick)="download('pdf')" />
        <p-button label="HTML İndir" icon="pi pi-download" [disabled]="busy" (onClick)="download('html')" />
      </div>
      <p class="notice">Boş alanlar çıktıya alınmaz. Değiştirdiğiniz kaynaklı açıklamalar kullanıcı düzenlemesi olarak işaretlenir. HTML dosyası çevrimdışı paylaşılabilir.</p>
      <label class="field">Rapor başlığı <input [(ngModel)]="report.title" (ngModelChange)="previewHtml = null" maxlength="300" /></label>
      <label class="field">Hazırlanma tarihi <input type="date" [(ngModel)]="report.date" (ngModelChange)="previewHtml = null" /></label>
      @for (section of report.sections; track $index; let sectionIndex = $index) {
        <section class="editor"><label class="field">Bölüm başlığı <input [(ngModel)]="section.title" (ngModelChange)="previewHtml = null" maxlength="200" /></label>
          @for (item of section.items; track $index) {
            @if(item.origin === 'user') {<div class="controls"><label>Değerlendiren <input [(ngModel)]="item.author" maxlength="100" (ngModelChange)="previewHtml = null" /></label><label>Rol / birim <input [(ngModel)]="item.role" maxlength="100" (ngModelChange)="previewHtml = null" /></label></div>}
            <label class="field"><small>{{label(item)}} {{item.source}} {{item.location}}</small><textarea pTextarea [(ngModel)]="item.text" (ngModelChange)="previewHtml = null" rows="3" maxlength="12000"></textarea></label>
          }
          <p-button label="Metin ekle" size="small" [text]="true" (onClick)="addItem(sectionIndex)" />
          <p-button label="Bölümü kaldır" size="small" severity="secondary" [text]="true" (onClick)="removeSection(sectionIndex)" />
        </section>
      }
      @if (previewHtml) { <iframe class="preview-frame" title="PDF ile aynı içerikte rapor önizlemesi" sandbox="" [srcdoc]="previewHtml"></iframe> }
      @else { <p class="notice">Güncel içerik için Rapor Önizle’ye basın. PDF düzenlenmiş güncel içerikten hazırlanır.</p> }
    }
  </section>`,
  styles: [`:host{display:block}:host([hidden]){display:none}.analysis{background:white;padding:28px;border:1px solid #e4eaf1;border-radius:16px;color:#23334a}h1,h2,h3{color:#145a98}.controls{display:flex;gap:16px;align-items:end;flex-wrap:wrap;margin:20px 0}.controls label{display:grid;gap:7px}fieldset{border:1px solid #dae4ed;border-radius:8px}.document{display:block;padding:6px;overflow-wrap:anywhere}.field{display:grid;gap:8px;margin:12px 0}input:not([type=checkbox]),textarea{font:inherit;border:1px solid #cbd5e1;border-radius:7px;padding:10px;width:100%;box-sizing:border-box}.editor{border-top:1px solid #dae4ed;padding:12px 0}.notice{background:#edf5fc;padding:14px}.error{color:#9c382a}blockquote{margin:16px 0;padding:12px 18px;border-left:3px solid #2681c4;white-space:pre-wrap}cite,small{display:block;color:#607389;font-size:12px;margin-top:6px}.preview{border:1px solid #cbd5e1;padding:28px;margin-top:24px;max-width:800px}.preview img{width:140px}.preview-frame{width:100%;height:850px;border:1px solid #cbd5e1;margin-top:20px}details{overflow-wrap:anywhere}.report-text{white-space:pre-wrap;overflow-wrap:anywhere}.chapter{border-top:1px solid #dae4ed;margin-top:18px}.span{color:#607389;font-size:13px;font-weight:normal}.keywords{color:#36506a;font-size:14px}.paragraph{line-height:1.7}.cite{display:inline;margin:0}.package{border-top:2px solid #dae4ed;margin-top:28px;padding-top:8px}.package details{margin:10px 0}.package textarea{margin:8px 0;font-size:13px}`]
})
export class AnalysisComponent implements OnChanges, OnDestroy {
  @Input() mode: 'summary' | 'report' = 'summary';
  @Input() sessionId: string | null = null;
  @Input() documents: IndexedDocument[] = [];
  private http = inject(HttpClient);
  private documentsApi = inject(DocumentService);
  private sanitizer = inject(DomSanitizer);
  private polling?: Subscription;
  jobId: string | null = null;
  previewHtml: SafeHtml | null = null;
  topic = "";
  sectionLimit = 20;
  selected: string[] = [];
  length = 'medium'; bySection = false; template = 'executive';
  busy = false; error = ''; status = ''; preview = true;
  summary: Summary | null = null; report: Report | null = null;
  private summaryDocuments: string[] = [];
  private previousSession: string | null = null;
  lengths = [{label:'Kısa',value:'short'},{label:'Orta',value:'medium'},{label:'Ayrıntılı',value:'detailed'},{label:'Kapsamlı',value:'comprehensive'}];
  packageModes = [{label:'Tek prompt',value:'single'},{label:'Bölüm bölüm paket (tam metin)',value:'sections'}];
  packageSizes = [{label:'Küçük · yaklaşık 30 bin karakter',value:'compact'},{label:'Orta · yaklaşık 60 bin karakter',value:'standard'},{label:'Büyük · yaklaşık 150 bin karakter',value:'large'}];
  packageMode = 'single'; packageSize = 'standard'; packageBusy = false; promptPackage: PromptPackage | null = null;
  preparePackage(): void {
    if (!this.sessionId || this.packageBusy) return;
    this.packageBusy = true; this.error = ''; this.promptPackage = null;
    this.http.post<PromptPackage>('/api/summary/package', {session_id:this.sessionId, documents:[...this.selected], size:this.packageSize, mode:this.packageMode}).subscribe({
      next: result => {this.packageBusy = false; this.promptPackage = result;},
      error: e => {this.packageBusy = false; this.error = typeof e.error?.detail === 'string' ? e.error.detail : 'Prompt paketi hazırlanamadı.';}});
  }
  async copyPrompt(text: string): Promise<void> { try { await navigator.clipboard.writeText(text); } catch { this.error = 'Kopyalanamadı; metni seçerek kopyalayabilirsiniz.'; } }
  templates = [{label:'Yönetici Özeti',value:'executive'},{label:'Teknik İnceleme Raporu',value:'technical'},{label:'Karar ve Aksiyon Notu',value:'decision'}];
  ngOnChanges(): void {
    if (this.sessionId !== this.previousSession) {
      this.previousSession = this.sessionId;
      this.cancel(); this.previewHtml = null; this.selected = this.documents.map(d => d.name); this.summary = null; this.summaryDocuments = []; this.report = null; this.promptPackage = null;
    }
  }
  toggle(name: string): void { this.selected = this.selected.includes(name) ? this.selected.filter(n => n !== name) : [...this.selected, name]; }
  generate(): void {
    if (this.jobId || this.busy) return;
    this.busy = true; this.error = ''; this.status = 'Belge analizi hazırlanıyor.'; this.previewHtml = null;
    const mode = this.mode, session = this.sessionId, selectedDocuments = [...this.selected];
    this.http.post<{job_id:string}>(mode === 'summary' ? '/api/summary/jobs' : '/api/reports/jobs', {
      session_id:session, documents:selectedDocuments, length:this.length, by_section:this.bySection, template:this.template, topic:this.topic
    }).subscribe({next: started => {
      this.jobId = started.job_id;
      this.polling = timer(0, 2000).pipe(exhaustMap(() => this.documentsApi.job(started.job_id))).subscribe({next: job => {
        const stages:Record<string,string> = {queued:'Belge analizi işlem sırası bekleniyor',loading:'Belge hazırlanıyor',summarizing:'Kaynak cümleleri taranıyor',validating:'Kaynaklar doğrulanıyor',reporting:'Rapor düzenleniyor'};
        const count = job.pages && job.stage === 'summarizing' ? ` · ${job.page} / ${job.pages} indeks parçası` : '';
        this.status = `${stages[job.stage] ?? job.stage}${count}`;
        if (['completed','failed','cancelled'].includes(job.stage)) {
          this.polling?.unsubscribe(); this.busy = false; this.jobId = null;
          if (session !== this.sessionId) return;
          if (job.stage === 'completed') { if (mode === 'summary') {this.summary = job.result; this.summaryDocuments = selectedDocuments;} else {this.report = job.result; this.refreshPreview();} }
          else this.error = job.stage === 'cancelled' ? 'İşlem iptal edildi. Tamamlanmamış sonuç gösterilmedi.' : job.error;
        }
      }, error: e => {this.polling?.unsubscribe(); this.cancel(); this.busy = false; this.error = 'İşlem durumu alınamadı. İptal isteği gönderildi.';}});
    }, error: e => {this.busy = false; this.error = typeof e.error?.detail === 'string' ? e.error.detail : 'İşlem başlatılamadı.';}});
  }
  cancel(): void { if(this.jobId) this.http.delete(`/api/jobs/${this.jobId}`).subscribe({next:()=>{this.status='İptal ediliyor…';if(this.polling?.closed)this.jobId=null;},error:()=>this.error='İptal isteği gönderilemedi.'}); }
  ngOnDestroy(): void {this.cancel(); this.polling?.unsubscribe();}
  get uniqueWarnings(): string[] {return [...new Set(this.summary?.warnings ?? [])];}
  get summaryGroups(): {title:string;items:Finding[]}[] {
    const groups = new Map<string,Finding[]>();
    for(const item of this.summary?.findings ?? []) {const key = item.category ?? 'Genel özet'; groups.set(key,[...(groups.get(key) ?? []),item]);}
    return [...groups].map(([title,items])=>({title,items}));
  }
  removeSection(index:number):void {this.report?.sections.splice(index,1);this.previewHtml=null;}
  refreshPreview(): void {
    if(!this.report || this.busy) return;
    const snapshot = JSON.stringify(this.report); this.status='Önizleme hazırlanıyor.'; this.busy=true;
    this.http.post('/api/reports/export/html',this.report,{responseType:'text'}).subscribe({next:html=>{this.busy=false;if(JSON.stringify(this.report) === snapshot)this.previewHtml=this.sanitizer.bypassSecurityTrustHtml(html);},error:e=>{this.busy=false;this.error=typeof e.error?.detail==='string'?e.error.detail:'Önizleme oluşturulamadı.';}});
  }

  label(item: Item): string {
    if (item.origin === 'user') return 'Kullanıcı girişi';
    if (item.text !== item.original) return 'Kullanıcı tarafından düzenlendi — kaynakla doğrulayın';
    return item.origin === 'source' ? 'Kaynak cümlesi — özgün kaynakla doğrulayın' : 'İşleme bilgisi';
  }
  hasText(items: Item[]): boolean {return items.some(i => i.text.trim());}
  get references(): string[] {return [...new Set(this.report?.sections.flatMap(s => s.items.filter(i => i.text.trim() && i.source).map(i => `${i.source} | ${i.location}`)) ?? [])];}
  addItem(index: number): void { this.previewHtml=null; if (this.report && this.report.sections[index].items.length < 100) this.report.sections[index].items.push({text:'',original:'',source:'',location:'',origin:'user'}); }
  download(format: 'pdf' | 'html'): void {
    this.busy = true; this.error = ''; this.status = 'Rapor çıktısı hazırlanıyor.';
    this.http.post(`/api/reports/export/${format}`, this.report, {responseType:'blob'}).subscribe({next: blob => {
      this.busy = false; const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = `ARCA_Rapor.${format}`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, error: async e => {this.busy = false; try {this.error = JSON.parse(await e.error.text()).detail;} catch {this.error = 'Çıktı oluşturulamadı.';}}});
  }

  downloadSummary(): void {
    if (!this.summary || this.busy) return;
    const summary = this.summary;
    const sections: Report['sections'] = [{title: 'Özet bilgisi', items: [
      {text: `${summary.notice} ${summary.coverage}`.trim(), original: `${summary.notice} ${summary.coverage}`.trim(), source: '', location: '', origin: 'system'}
    ]}];
    const source = (item: Finding) => ({...item, original: item.text, origin: 'source' as const});
    if (summary.chapters?.length) {
      if (summary.overview?.length) sections.push({title: 'Ana fikirler', items: summary.overview.map(source)});
      for (const chapter of summary.chapters) {
        const keywords = chapter.keywords.length ? [{text: 'Kavramlar: ' + chapter.keywords.join(', '), original: 'Kavramlar: ' + chapter.keywords.join(', '), source: '', location: '', origin: 'system' as const}] : [];
        sections.push({title: `${chapter.title} (${chapter.span})`.slice(0, 200), items: [...keywords, ...chapter.subsections.flatMap(sub => sub.findings.map(source))].slice(0, 100)});
      }
    } else for (const group of this.summaryGroups) {
      sections.push({title: group.title, items: group.items.map(source)});
    }
    if (!summary.chapters?.length) for (const section of summary.sections) {
      sections.push({title: section.title, items: section.findings.map(item => ({
        ...item, original: item.text, origin: 'source' as const
      }))});
    }
    if (summary.warnings.length) sections.push({title: 'Belge işleme uyarıları', items: [...new Set(summary.warnings)].map(text => ({text, original: text, source: '', location: '', origin: 'system' as const}))});
    const report: Report = {
      title: this.summaryDocuments.length === 1 ? `${this.summaryDocuments[0]} — Belge Özeti` : 'Belge Özeti',
      date: new Date().toISOString().slice(0, 10), documents: [...this.summaryDocuments], sections
    };
    this.busy = true; this.error = ''; this.status = 'Özet PDF olarak hazırlanıyor.';
    this.http.post('/api/reports/export/pdf', report, {responseType: 'blob'}).subscribe({next: blob => {
      this.busy = false; const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'ARCA_Belge_Ozeti.pdf'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, error: async e => {this.busy = false; try {this.error = JSON.parse(await e.error.text()).detail;} catch {this.error = 'Özet PDF oluşturulamadı.';}}});
  }
}

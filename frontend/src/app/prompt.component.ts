import { Component, Input, OnChanges, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { Coverage, DocumentService, DocumentSource, IndexedDocument } from './document.service';

@Component({
  selector:'app-prompt', standalone:true, imports:[FormsModule,ButtonModule],
  template:`<section class="prompt">
    <h1>Prompt Oluşturucu</h1>
    <p>Yapılmasını istediğiniz işi yazın. İlgili kaynakları bulun, promptu inceleyip düzenleyin ve kopyalayın.</p>
    @if(!sessionId){<p class="notice">Önce Belgelerim bölümünde belgeleri indeksleyin.</p>}
    <label for="task">İsteğiniz</label>
    <textarea id="task" [(ngModel)]="task" (ngModelChange)="reset()" rows="4" maxlength="4000" placeholder="Örn. Bu iki prosedürün farklarını karşılaştıracak kaynaklı prompt hazırla."></textarea>
    <label class="option"><input type="checkbox" [(ngModel)]="overview" (ngModelChange)="reset()" /> Belgenin tamamını kapsa (bölüm bazlı genel özet)</label>
    <small class="hint">İşaretli değilse “kitabın genel özeti” gibi istekler de otomatik olarak bu moda geçer; diğer istekler en ilgili kaynakları arar.</small>
    <div class="actions"><p-button label="İlgili Kaynakları Bul" icon="pi pi-search" [disabled]="!sessionId || !task.trim() || busy" [loading]="busy" (onClick)="find()" />
    <p-button label="Kaynaklı Prompt Hazırla" icon="pi pi-file-edit" [disabled]="!sessionId || !task.trim() || !selected.length || busy" (onClick)="prepare()" /></div>
    @if(coverage){<div class="notice"><strong>Genel özet modu:</strong> {{coverage.content_sections}} içerik bölümünün {{coverage.covered_sections}} tanesinden {{sources.length}} kaynak seçildi (bölüm tespiti: {{coverage.method}}).
      @if(coverage.excluded.length){<br />Özet dışı yardımcı bölümler: {{coverage.excluded.join(', ')}}}</div>}
    @if(sources.length){<details open><summary>Seçili kaynaklar · {{selected.length}} / {{sources.length}}</summary>
      @for(source of sources;track source.source + source.ordinal; let i = $index){
        @if(source.section && source.section !== sources[i - 1]?.section){<h3 class="section">{{source.section}} <small>{{source.section_span}}</small></h3>}
        <label class="source"><input type="checkbox" [checked]="selected.includes(source)" (change)="toggle(source)" />{{source.source}} · {{source.location}}<small>{{source.text}}</small></label>}</details>}
    @if(error){<p class="error" role="alert">{{error}}</p>}
    @if(prompt){<label for="prepared">Düzenlenebilir prompt</label><textarea id="prepared" [(ngModel)]="prompt" rows="18"></textarea>
      <p class="notice">Bu promptu harici bir servise kendiniz yapıştırırsanız kaynak metinleri o servise aktarılır. Uygulama hiçbir yere otomatik göndermez.</p>
      <p-button label="Promptu Kopyala" icon="pi pi-copy" (onClick)="copy()" />}
  </section>`,
  styles:[`:host{display:block}:host([hidden]){display:none}.prompt{padding:26px;background:white;border:1px solid #e4eaf1;border-radius:16px;color:#23334a}h1{color:#145a98}label{display:block;margin:14px 0 7px}textarea{font:inherit;width:100%;box-sizing:border-box;padding:12px;border:1px solid #cbd8e5;border-radius:8px;resize:vertical}.actions{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.source{padding:10px;border-bottom:1px solid #e4eaf1;overflow-wrap:anywhere}.source small{display:block;max-height:90px;overflow:auto;white-space:pre-wrap;color:#52687d}.notice{background:#edf5fc;padding:12px;line-height:1.5}.option{display:flex;gap:8px;align-items:center}.hint{color:#52687d}.section{color:#145a98;font-size:15px;margin:16px 0 4px}.section small{color:#52687d;font-weight:normal}.error{color:#a33328}`]
})
export class PromptComponent implements OnChanges {
  @Input() sessionId:string|null=null;
  @Input() documents:IndexedDocument[]=[];
  @Input() importedSources:DocumentSource[]=[];
  private http=inject(HttpClient);
  private api=inject(DocumentService);
  task='';prompt='';sources:DocumentSource[]=[];selected:DocumentSource[]=[];busy=false;error='';
  overview=false;coverage:Coverage|null=null;
  // A whole-document summary needs room for excerpts from every section.
  private get mode(){return this.overview?'overview' as const:'auto' as const;}
  private contextLimit=48000;
  ngOnChanges():void {if(this.importedSources.length){this.sources=this.importedSources;this.selected=[...this.sources];this.coverage=null;}}
  reset():void {this.prompt='';}
  toggle(source:DocumentSource):void {this.selected=this.selected.includes(source)?this.selected.filter(s=>s!==source):[...this.selected,source];}
  find():void {if(!this.sessionId)return;this.busy=true;this.error='';this.prompt='';this.api.search(this.sessionId,this.task,8,this.contextLimit,this.documents.map(d=>d.name),this.mode).subscribe({next:r=>{this.sources=r.sources;this.selected=[...r.sources];this.coverage=r.coverage??null;this.busy=false;if(!r.sources.length)this.error='İlgili kaynak bulunamadı. İsteğinizi daha belirgin yazın.';},error:()=>{this.busy=false;this.error='Kaynaklar aranamadı.';}});}
  prepare():void {if(!this.sessionId)return;this.busy=true;this.error='';const mode=this.coverage?'overview':this.mode;this.http.post<{prompt:string}>('/api/prompts',{session_id:this.sessionId,question:this.task,mode,sources:this.selected.map(s=>({source:s.source,ordinal:s.ordinal})),context_limit:mode==='overview'?this.contextLimit:26000}).subscribe({next:r=>{this.prompt=r.prompt;this.busy=false;},error:()=>{this.busy=false;this.error='Prompt hazırlanamadı.';}});}
  async copy():Promise<void>{try{await navigator.clipboard.writeText(this.prompt);}catch{this.error='Kopyalanamadı; metni seçerek kopyalayabilirsiniz.';}}
}

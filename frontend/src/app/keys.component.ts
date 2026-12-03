import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, errorText } from './api.service';
import { StateService } from './state.service';

interface Guide {
  id: string; name: string; tag: string; need: string; button: string; url: string; urlText: string; prefix: string; steps: string[];
}

const GUIDES: Guide[] = [
  { id: 'groq', name: 'Groq', tag: 'En hızlı', need: 'Google hesabı ya da e-posta ile giriş', button: 'Groq anahtar sayfasını aç',
    url: 'https://console.groq.com/keys', urlText: 'console.groq.com/keys', prefix: 'gsk_',
    steps: [
      'Düğmeye tıklayın; açılan sayfada Google hesabınızla ya da e-postanızla giriş yapın.',
      '“Create API Key” düğmesine basın, ad olarak “ARCA” yazın ve onaylayın.',
      'Ekranda {gsk_} ile başlayan anahtar görünür; yanındaki kopyala simgesine basın. Anahtar yalnızca bir kez gösterilir.',
      'Aşağıdaki kutuya yapıştırıp “Kaydet ve dene”ye basın. “Bağlantı çalışıyor” yazısını görünce hazırsınız.'
    ] },
  { id: 'gemini', name: 'Google Gemini', tag: 'Türkçesi iyi', need: 'Google hesabı gerekir', button: 'Google AI Studio anahtar sayfasını aç',
    url: 'https://aistudio.google.com/apikey', urlText: 'aistudio.google.com/apikey', prefix: 'AIza',
    steps: [
      'Düğmeye tıklayın ve Google hesabınızla giriş yapın; ilk girişte kullanım koşullarını onaylayın.',
      '“Create API key” düğmesine basın. Proje sorulursa yeni proje oluşturmayı seçin.',
      '{AIza} ile başlayan anahtarı kopyalayın.',
      'Aşağıdaki kutuya yapıştırıp “Kaydet ve dene”ye basın.'
    ] }
];

/** Kendi ücretsiz anahtarını alma rehberi: bağlantı, adımlar, yapıştır → kaydet ve dene. */
@Component({
  selector: 'app-keys',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="page">
    <button type="button" class="linkish back" (click)="state.go('settings')">‹ Ayarlar</button>
    <div class="head">
      <h1>Kendi ücretsiz anahtarınızı alın</h1>
      <p>Ortak kota dolduğunda beklemeden devam etmek için. Yaklaşık 2 dakika sürer, kredi kartı istenmez. Birini almanız yeterli; ikisini de alırsanız ARCA biri dolunca ötekine kendisi geçer.</p>
    </div>

    <div class="grid">
      @for (g of guides; track g.id) {
        <section class="card">
          <div class="title">
            <div class="row"><h2 class="big">{{ g.name }}</h2><span class="badge idle">{{ g.tag }}</span></div>
            <span class="small muted">{{ g.need }}</span>
          </div>
          <div class="open">
            <a class="btn primary" [href]="g.url" target="_blank" rel="noopener noreferrer">{{ g.button }}
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7"/><path d="M8 7h9v9"/></svg></a>
            <span class="xs muted">{{ g.urlText }}</span>
          </div>
          <ol class="steps">
            @for (s of g.steps; track $index) { <li>@for (part of split(s); track $index) {@if ($index % 2) {<code>{{ part }}</code>} @else {{{ part }}}}</li> }
          </ol>
          <form class="paste" (submit)="save(g); $event.preventDefault()">
            <label class="field grow"><span>Anahtarı buraya yapıştırın</span>
              <input type="password" autocomplete="off" spellcheck="false" [name]="g.id"
                     class="input mono" [placeholder]="g.prefix + ' ile başlar'" [ngModel]="value(g.id)" (ngModelChange)="setValue(g.id, $event)" /></label>
            <button type="submit" class="btn" [disabled]="!value(g.id).trim() || busy() !== null">{{ busy() === g.id ? 'Deneniyor…' : 'Kaydet ve dene' }}</button>
          </form>
          @if (hint(g); as h) { <p class="xs warn">{{ h }}</p> }
          @if (results()[g.id]; as r) { <p [class]="r.ok ? 'okbox' : 'errbox'" role="status">{{ r.message }}</p> }
        </section>
      }
    </div>

    <section class="card">
      <h2>Bilmeniz gerekenler</h2>
      <ul class="small list">
        <li>Anahtar size özeldir; kimseyle paylaşmayın, e-postayla göndermeyin.</li>
        <li>ARCA anahtarı bu bilgisayarda Windows şifrelemesiyle saklar. Önce sizin anahtarınız kullanılır, dolunca ortak anahtara geçilir.</li>
        <li>Ücretsiz katmanda sağlayıcı gönderilen alıntıları ürünlerini geliştirmek için kullanabilir. Gizli belgelerde kullanmayın.</li>
      </ul>
    </section>
  </div>`,
  styles: [`
    .back { align-self: flex-start; font-size: 14px; }
    .head { display: flex; flex-direction: column; gap: 6px; max-width: 900px; }
    .head p { color: var(--text-2); }
    .big { font-size: 19px; font-weight: 700; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }
    .title { display: flex; flex-direction: column; gap: 4px; }
    .open { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
    .steps { margin: 0; padding-left: 22px; display: flex; flex-direction: column; gap: 8px; font-size: 14px; line-height: 1.5; }
    .paste { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; padding-top: 12px; border-top: 1px solid var(--soft); }
    .grow { flex: 1 1 220px; }
    .okbox { background: var(--ok-bg); border-radius: var(--radius-sm); padding: 10px 12px; font-size: 13px; color: var(--ok); }
    .warn { color: var(--warn); }
    code, .mono::placeholder { font-family: var(--mono); }
    code { background: var(--soft); padding: 1px 5px; border-radius: 4px; font-size: 13px; }
    .list { margin: 0; padding-left: 20px; line-height: 1.7; color: var(--text-2); }
    .linkish { border: 0; background: none; padding: 0; color: var(--accent); cursor: pointer; font: inherit; }
  `]
})
export class KeysComponent {
  state = inject(StateService);
  private api = inject(ApiService);
  guides = GUIDES;
  private values = signal<Record<string, string>>({});
  busy = signal<string | null>(null);
  results = signal<Record<string, { ok: boolean; message: string }>>({});

  /** "a {kod} b" → ['a ', 'kod', ' b']: tek sıradakiler kod olarak gösterilir. */
  split(text: string) { return text.split(/[{}]/); }
  value(id: string) { return this.values()[id] ?? ''; }
  setValue(id: string, v: string) { this.values.update(x => ({ ...x, [id]: v })); }
  /** Yanlış kutuya yapıştırılan anahtarı fark eder. */
  hint(g: Guide): string {
    const v = this.value(g.id).trim();
    if (!v || v.startsWith(g.prefix)) return '';
    const other = this.guides.find(x => x.id !== g.id && v.startsWith(x.prefix));
    return other ? `Bu bir ${other.name} anahtarına benziyor; ${other.name} kutusuna yapıştırın.` : `${g.name} anahtarları genelde ${g.prefix} ile başlar.`;
  }

  save(g: Guide) {
    const key = this.value(g.id).trim();
    if (!key || this.busy()) return;
    this.busy.set(g.id);
    this.api.saveModelSettings({ providers: { [g.id]: { key } } }).subscribe({
      next: () => this.api.testModel(g.id).subscribe({
        next: r => {
          this.busy.set(null);
          this.results.update(x => ({ ...x, [g.id]: r.ok ? { ok: true, message: `${r.message} Artık önce sizin anahtarınız kullanılacak.` } : r }));
          if (r.ok) { this.setValue(g.id, ''); this.state.notify(`${g.name} anahtarınız eklendi.`); }
          else if (/geçersiz/.test(r.message)) this.api.saveModelSettings({ providers: { [g.id]: { key: '' } } }).subscribe({ error: () => {} });
        },
        error: e => { this.busy.set(null); this.results.update(x => ({ ...x, [g.id]: { ok: false, message: errorText(e, 'Anahtar denenemedi.') } })); }
      }),
      error: e => { this.busy.set(null); this.results.update(x => ({ ...x, [g.id]: { ok: false, message: errorText(e, 'Anahtar kaydedilemedi.') } })); }
    });
  }
}

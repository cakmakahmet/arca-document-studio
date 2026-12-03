import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { ApiService, ModelProvider, ModelSettings, errorText } from './api.service';
import { StateService } from './state.service';
import { duration } from './ask.component';

/** Ayarlar: yapay zekâ aç/kapa, sağlayıcı sırası ve durumu, kişisel anahtar, gizlilik. */
@Component({
  selector: 'app-settings',
  standalone: true,
  template: `
  <div class="page narrow">
    <h1>Ayarlar</h1>
    @if (error()) { <p class="errbox">{{ error() }}</p> }

    @if (settings(); as st) {
      <section class="card">
        <div class="row">
          <div class="grow">
            <h2 class="big">Yapay zekâ ile soru sorma</h2>
            <p class="small muted">Açıkken Analiz'de “Soru sor” sekmesi yapay zekâyla cevap yazar. Kapalıyken ARCA yalnızca belgelerden alıntı gösterir; hiçbir şey dışarı gönderilmez.</p>
          </div>
          <label class="switch">
            <input type="checkbox" [checked]="st.enabled" (change)="toggle($any($event.target).checked)" [disabled]="busy()" />
            {{ st.enabled ? 'Açık' : 'Kapalı' }}
          </label>
        </div>
      </section>

      <section class="card">
        <div>
          <h2 class="big">Sağlayıcılar</h2>
          <p class="small muted">Yukarıdan aşağı sırayla denenir. Birinin kotası dolar ya da hata verirse ARCA sıradakine kendisi geçer; kota yenilenince yeniden sıraya alır.</p>
        </div>
        @for (p of st.providers; track p.id; let i = $index) {
          <article class="prov">
            <span class="num">{{ i + 1 }}</span>
            <div class="grow">
              <strong>{{ p.name }}</strong>
              <span class="small muted">{{ p.model }}</span>
              <span class="xs muted">{{ keyNote(p) }}</span>
            </div>
            <span class="badge" [class]="'badge ' + state_(p).cls"><span class="dot" [class]="'dot ' + state_(p).dot"></span>{{ state_(p).text }}</span>
            @if (!p.id.endsWith('-ortak')) {
              <div class="row tight">
                <button type="button" class="icon-btn bordered" aria-label="Yukarı taşı" [disabled]="busy() || isFirst(p)" (click)="move(p, -1)">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 15l6-6 6 6"/></svg></button>
                <button type="button" class="icon-btn bordered" aria-label="Aşağı taşı" [disabled]="busy() || isLast(p)" (click)="move(p, 1)">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>
              </div>
            }
          </article>
        }
        <p class="xs muted">Hepsinin kotası doluysa ARCA yapay zekâsız devam eder ve belgelerden bulunan yerleri gösterir.</p>
      </section>

      <section class="card">
        <div class="row">
          <div class="grow">
            <h2 class="big">Kendi anahtarınız (isteğe bağlı)</h2>
            <p class="small muted">Ortak kota sık doluyorsa kendi ücretsiz anahtarınızı ekleyin. Önce sizinki kullanılır, dolunca ortak anahtara geçilir.</p>
            @if (own().length) {
              @for (p of own(); track p.id) {
                <p class="small">{{ p.name }}: anahtar eklendi ({{ p.key_hint || 'gizli' }}) ·
                  <button type="button" class="linkish" [disabled]="busy()" (click)="remove(p)">Kaldır</button></p>
              }
            } @else { <p class="small">Henüz eklenmedi.</p> }
          </div>
          <button type="button" class="btn primary" (click)="state.go('keys')">Anahtar al ve ekle</button>
        </div>
      </section>

      <section class="card">
        <h2 class="big">Neler gönderilir</h2>
        <ul class="small list">
          <li>Gönderilen: sorunuz, belgelerde bulunan en fazla 6 alıntı (yaklaşık 6.000 karakter) ve alıntıların belge adı ile konumu.</li>
          <li>Gönderilmeyen: belgenin tamamı, kütüphanedeki diğer belgeler, bilgisayarınızdaki dosyalar.</li>
          <li>Kendi anahtarınız bu bilgisayarda Windows şifrelemesiyle saklanır.</li>
        </ul>
        <p class="warnbox">Ücretsiz katmanlarda sağlayıcı gönderilen içeriği ürünlerini geliştirmek için kullanabilir. Gizli ya da kişisel veri içeren belgelerde bu özelliği kapatın.</p>
      </section>
    } @else if (!error()) {
      <div class="progress indeterminate"><div></div></div>
    }
  </div>`,
  styles: [`
    .narrow { max-width: 940px; }
    .big { font-size: 18px; }
    .grow { flex: 1 1 320px; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
    .switch { display: inline-flex; align-items: center; gap: 10px; min-height: 44px; font-size: 14px; font-weight: 600; cursor: pointer; }
    .switch input { width: 20px; height: 20px; accent-color: var(--accent); }
    .prov { border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 14px; display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
    .num { flex: 0 0 30px; height: 30px; border-radius: 15px; background: var(--soft); color: var(--text-2); font-weight: 700; font-size: 13px; display: flex; align-items: center; justify-content: center; }
    .tight { gap: 4px; }
    .bordered { border: 1px solid var(--border-strong); background: var(--surface); }
    .bordered:disabled { opacity: .4; cursor: not-allowed; }
    .list { margin: 0; padding-left: 20px; line-height: 1.7; color: var(--text-2); }
    .linkish { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; cursor: pointer; font: inherit; }
  `]
})
export class SettingsComponent implements OnInit {
  state = inject(StateService);
  private api = inject(ApiService);
  settings = signal<ModelSettings | null>(null);
  busy = signal(false);
  error = signal('');
  own = computed(() => (this.settings()?.providers ?? []).filter(p => p.key_origin === 'kullanici'));
  /** Sıralanabilir temel sağlayıcı kimlikleri (ortak anahtar satırı kendi sağlayıcısının arkasında durur). */
  private order = computed(() => [...new Set((this.settings()?.providers ?? []).map(p => p.id.replace(/-ortak$/, '')))]);

  ngOnInit() {
    this.api.modelSettings().subscribe({ next: s => this.settings.set(s), error: e => this.error.set(errorText(e, 'Ayarlar okunamadı.')) });
  }

  keyNote(p: ModelProvider): string {
    if (p.key_origin === 'kullanici') return `Kendi anahtarınız (${p.key_hint || 'gizli'})`;
    if (p.key_origin === 'kurulum') return 'Ortak anahtar · uygulamayla birlikte geldi, ayar gerekmez.';
    return 'Anahtar yok; bu sağlayıcı atlanır.';
  }
  state_(p: ModelProvider): { text: string; cls: string; dot: string } {
    if (!p.has_key) return { text: 'Anahtar yok', cls: 'idle', dot: 'idle' };
    if (p.paused_seconds > 0) return { text: `${pauseLabel(p.pause_reason)} · ${duration(p.paused_seconds)} sonra`, cls: 'warn', dot: 'warn' };
    const first = (this.settings()?.providers ?? []).find(x => x.has_key && x.paused_seconds <= 0);
    return { text: first?.id === p.id ? 'Hazır · şu an bu kullanılıyor' : 'Hazır', cls: 'ok', dot: 'ok' };
  }
  isFirst(p: ModelProvider) { return this.order()[0] === p.id; }
  isLast(p: ModelProvider) { return this.order().at(-1) === p.id; }

  toggle(enabled: boolean) { this.save({ enabled }); }
  move(p: ModelProvider, step: number) {
    const order = [...this.order()];
    const i = order.indexOf(p.id), j = i + step;
    if (i < 0 || j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    this.save({ order });
  }
  remove(p: ModelProvider) { this.save({ providers: { [p.id]: { key: '' } } }, 'Anahtarınız kaldırıldı.'); }

  private save(change: Parameters<ApiService['saveModelSettings']>[0], done = 'Kaydedildi.') {
    this.busy.set(true);
    this.api.saveModelSettings(change).subscribe({
      next: s => { this.busy.set(false); this.settings.set(s); this.state.notify(done); },
      error: e => { this.busy.set(false); this.state.notify(errorText(e, 'Kaydedilemedi.'), true); }
    });
  }
}

function pauseLabel(reason: string): string {
  if (reason.includes('kota')) return 'Kota doldu';
  if (reason.includes('hız')) return 'Kısa bekleme';
  if (reason.includes('anahtar')) return 'Anahtar geçersiz';
  if (reason.includes('bağlantı') || reason.includes('zaman')) return 'Ulaşılamadı';
  return 'Beklemede';
}

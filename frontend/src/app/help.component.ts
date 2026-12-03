import { Component, Input, inject } from '@angular/core';
import { StateService } from './state.service';

@Component({
  selector: 'app-help',
  standalone: true,
  template: `
  <div [class.first-run]="firstRun">
  <div class="help page">
    <header class="hero">
      @if (firstRun) { <span class="eyebrow">ARCA DOKÜMAN STÜDYOSU</span> }
      <h1>Belgelerinizde aradığınızı, sayfasıyla birlikte bulur.</h1>
      <p>ARCA Doküman Stüdyosu aradığınız konuyu belgelerinizde bulur ve ilgili cümleleri hangi belgenin hangi sayfasında geçtiğini göstererek getirir. “Soru sor” sekmesinde, bulunan alıntılardan yapay zekâya kaynaklı kısa bir cevap yazdırabilirsiniz.</p>
    </header>

    <section class="grid-3" aria-label="Üç adımda kullanım">
      @for (s of steps; track s.n) {
        <article class="card">
          <span class="step">{{ s.n }}</span>
          <h2>{{ s.title }}</h2>
          <p class="small muted">{{ s.text }}</p>
        </article>
      }
    </section>

    <section class="card">
      <h2>İndeksleme neden gerekli?</h2>
      <p class="small muted">Kalın bir kitabın arkasındaki dizini düşünün: hangi kelimenin hangi sayfada geçtiğini gösterir. ARCA her belgeyi bir kez okuyup böyle bir dizin hazırlar. Böylece her aramada belgeyi baştan okumaz, ilgili yeri saniyeler içinde bulur. Taranmış PDF'lerde sayfalar önce metne çevrildiği için bu adım daha uzun sürer.</p>
      <div class="flow" aria-hidden="true">
        <div><strong>Belge</strong><span>yüzlerce sayfa</span></div><span>→</span>
        <div class="hi"><strong>Dizin</strong><span>bir kez hazırlanır</span></div><span>→</span>
        <div><strong>Arama</strong><span>saniyeler içinde</span></div>
      </div>
    </section>

    <section class="card">
      <h2>Aradığınızı net yazın, sonuç daha isabetli gelsin</h2>
      <p class="small muted">ARCA yazdığınız kelimeleri belgelerde arar. Belgede geçmesini beklediğiniz kelimelerle tek bir konuyu ne kadar açık yazarsanız doğru sayfayı o kadar üstte bulur.</p>
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th scope="col">Yerine</th><th scope="col">Şöyle yazın</th></tr></thead>
          <tbody>
            @for (q of queries; track q.weak) {
              <tr><td class="weak">“{{ q.weak }}”</td><td><span class="good">“{{ q.good }}”</span><br><span class="xs muted">{{ q.why }}</span></td></tr>
            }
          </tbody>
        </table>
      </div>
      <ul class="tips small">
        <li>Belgede geçmesini beklediğiniz kelimeleri kullanın.</li>
        <li>Her aramada tek bir konu sorun.</li>
        <li>Biliyorsanız madde, bölüm ya da belge adını ekleyin.</li>
      </ul>
    </section>

    <section class="grid-2">
      <div class="card">
        <h2 class="ok-title">ARCA Doküman Stüdyosu neler yapabilir?</h2>
        <ul class="list ok">@for (t of can; track t) { <li>{{ t }}</li> }</ul>
      </div>
      <div class="card">
        <h2 class="no-title">ARCA Doküman Stüdyosu neler yapamaz?</h2>
        <ul class="list no">@for (t of cannot; track t) { <li>{{ t }}</li> }</ul>
      </div>
    </section>

    @if (firstRun) {
      <div class="row">
        <button type="button" class="btn primary" (click)="start('library')">İlk belgemi ekle</button>
        <button type="button" class="btn ghost" (click)="start('overview')">Şimdilik geç</button>
        <span class="small muted">Bu rehbere daha sonra Yardım menüsünden ulaşabilirsiniz.</span>
      </div>
    }
  </div>
  </div>`,
  styles: [`
    .first-run { min-height: 100vh; display: flex; justify-content: center; padding: 48px 24px; }
    .first-run .help { max-width: 1040px; width: 100%; }
    .hero { display: flex; flex-direction: column; gap: 8px; }
    .hero h1 { font-size: 32px; line-height: 1.2; }
    .hero p { color: var(--text-2); max-width: 780px; }
    .eyebrow { font-size: 13px; font-weight: 700; letter-spacing: .06em; color: var(--accent); }
    .step { width: 36px; height: 36px; border-radius: 18px; background: var(--accent-soft); color: var(--accent); font-weight: 700; display: flex; align-items: center; justify-content: center; }
    .flow { display: flex; align-items: center; gap: 12px; font-size: 13px; color: #94A3B8; }
    .flow div { flex: 1 1 0; padding: 12px; border: 1px solid var(--border); border-radius: 10px; text-align: center; display: flex; flex-direction: column; color: var(--muted); }
    .flow div strong { color: var(--text); font-size: 14px; }
    .flow .hi { border-color: var(--accent-line); background: var(--accent-softer); }
    .flow .hi strong { color: var(--accent); }
    .weak { color: #9A3412; }
    .good { color: var(--ok); font-weight: 500; }
    .tips { margin: 0; padding-left: 18px; color: var(--text-2); display: flex; flex-wrap: wrap; gap: 4px 28px; }
    .list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; font-size: 14px; }
    .list li { display: flex; gap: 10px; }
    .list.ok li::before { content: "✓"; color: var(--ok); font-weight: 700; }
    .list.no li::before { content: "–"; color: #9A3412; font-weight: 700; }
    .ok-title { color: var(--ok); }
    .no-title { color: #9A3412; }
  `]
})
export class HelpComponent {
  @Input() firstRun = false;
  private state = inject(StateService);
  steps = [
    { n: 1, title: 'Belgelerinizi ekleyin', text: 'PDF, Word veya metin dosyalarınızı kütüphaneye yükleyin ve klasörlere ayırın. Belgeler bu bilgisayarda saklanır.' },
    { n: 2, title: 'Çalışacağınız belgeleri seçin', text: 'Seçtiğiniz belgeler aranabilir hale getirilir (indekslenir). Bu yalnızca ilk seferde biraz zaman alır.' },
    { n: 3, title: 'Belgede arayın', text: 'Bir konu yazın. ARCA ilgili cümleleri belge ve konum bilgisiyle getirir; kaynağını açıp kontrol edebilirsiniz.' }
  ];
  queries = [
    { weak: 'ceza', good: 'eğitim vermeyen işverene uygulanan idari para cezası', why: 'Tek kelime her yerde geçer; konuyu daraltın.' },
    { weak: 'bunu özetle', good: 'sözleşmenin fesih şartları', why: '“Belgede ara” metin yazmaz; konuyu yazın. Cevap için “Soru sor” sekmesini kullanın.' },
    { weak: 'ne zaman başlıyor?', good: 'iki aşamalı doğrulamanın başlangıç tarihi', why: 'Neyin tarihini aradığınızı belirtin.' }
  ];
  can = [
    'Aradığınız konuyu belgelerde bulur ve ilgili cümleleri getirir.',
    'Her sonucun hangi belgenin hangi konumunda geçtiğini gösterir.',
    'Belgenin önemli cümlelerini seçerek öne çıkarır.',
    'Seçili belgelerden kaynaklı rapor hazırlar (PDF, Word, HTML).',
    'Soru sor sekmesinde, bulunan alıntılardan kaynak numaralı kısa cevap yazdırır ve her cümlenin kaynakta olup olmadığını işaretler.',
    'Arama, öne çıkanlar ve raporlar internet olmadan, yalnızca bu bilgisayarda çalışır.'
  ];
  cannot = [
    'Belgede ara, öne çıkanlar ve raporlar kendi cümlesini yazmaz; yalnızca Soru sor yapay zekâ kullanır.',
    'Soru sorarken internet gerekir; bulunan alıntılar yapay zekâ hizmetine gönderilir. Gizli belgelerde kullanmayın.',
    'Yapay zekâ hata yapabilir; işaretli cümleleri belgeden kontrol edin.',
    'Sohbet etmez; önceki sorunuzu hatırlamaz.',
    'Belgelerde olmayan bir bilgiyi bilemez.',
    'Taranmış ve bozuk sayfalarda hata yapabilir; bunları ayrıca işaretler.'
  ];
  start(page: 'library' | 'overview') { this.state.finishOnboarding(); this.state.go(page); }
}

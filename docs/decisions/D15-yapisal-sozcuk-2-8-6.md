# D15 — Alternatif B yapısal sözcük düzeni: 2 + 8 + 6

Eski kayıt etiketi D14 idi (2026-12-04); 2026-12-08 dönüştürücü kapsamı D14 olarak korunduğundan çakışmayı gidermek için editoryal olarak D15 yapıldı. Karar tarihi ve içeriği değişmedi.

Tarih: 2026-12-04. Durum: **KABUL EDİLDİ** (bit düzeni ve serileştirme ilkeleri; kullanıcı kararı). Kazanç: **DOĞRULANMADI**. Ayrıntılı kurallar: [P-Rust Alternatif B — 2+8+6](../spec/P-RUST-B-sozcuk-2-8-6.md). Tartışma: [2026-12-04 bit düzeni değerlendirmesi](../research/2026-12-04-bit-duzeni-degerlendirmesi.md).

## Soru

[D13-K4](D13-rust-tek-hedef.md) alternatif B'deki "atomik 16-bit sözlük token'ları" Rust için nasıl düzenlenmeli: 16 bit hangi alanlara bölünmeli ve yapı (iç içelik, zincir, `;`/kuyruk) akışta nasıl taşınmalı?

## Adaylar

| Aday | Düzen | Kaynak |
|---|---|---|
| A | Düz 8 + 8 (aile + tür) | Gemini'nin reddettiği referans |
| B | 4 + 6 + 6: aile(4) + yapı(6) + akış(2: LEAF/OPEN/CHAIN/CLOSE_TAIL) + bayrak(4) | [Gemini önerisi](../research/archive/gemini-2026-12-04-4-6-6-onerisi.txt) |
| C | 2 + 8 + 6: sınıf(2) + global tür(8) + türe özgü değiştirici(6); yapı serileştirme kurallarıyla | Claude önerisi |

## Kanıt

Yalnız gramer analizi ve tek bir örnek üzerinde elle sayım yapıldı. Deney, eğitim veya gerçek tokenizer ölçümü **yapılmadı**. BPE token sayıları tahmindir.

## Sonuç ve seçim

**C (2 + 8 + 6) seçildi.** Gerekçe:

1. **B'nin akış alanı eksik bir parantez kodlamasıdır.** OPEN ve CHAIN aynı anda gerekir (`.map(|x| …).collect()`), çok seviyeli kapanışı ve hem açan hem son olan düğümü ifade edemez. CLOSE_TAIL, "son eleman" kararını içerikten önce ister. C'de bunların yerini kaynak sırası, gramerden bilinen arite ve içerikten sonra yazılan END alır.
2. **B'nin bağımsız bool bayrakları sırayı ve tekrarı taşıyamaz.** `x.await?` ile `x?.await`'i, `x??`'i, `&raw`'ı ve `pub(in …)`'yu ayırt edemez; `let` üzerindeki `mut` bayrağı `let (mut a, b)`'yi bozar. C sıralı numaralandırma ve tek kanonik kaçış kullanır.
3. **B'nin aile alanı fazlalıktır.** Tür aileyi belirler, gramer kısıtlı çözümlemede konum da aileyi sabitler. C'de aile, türün aralığıdır.
4. **Token sayısını bit düzeni belirlemez.** B örneğindeki düşük sayı, isimlerin farklı yöntemle sayılmasından ve düşürülen bilgiden (`Result` argümanları, liste sonları, uydurma `OK_WRAP`) geliyordu. Aynı bilgi ve aynı isim yöntemiyle iki şema neredeyse eşittir. C'nin üstünlüğü eksiksiz ve kanonik olmasıdır, sıkıştırma oranı değil.

Sohbetteki ilk C önerisine göre tek fark: blok-benzeri ifadelerdeki `;` biti kaldırıldı. Son olmayan blok-benzeri ifadede `;` artık içerikten sonra açık `SEMI` ile, son ifadede `END[;]` ile yazılır. Böylece model `;` kararını hiçbir yerde önceden vermez.

## Reddedilenler

- **A (8 + 8 aile + tür):** Aile için 8 bit fazlalık. (Global tür + değiştirici anlamında 8 + 8 ise C'ye yakındır; C, 2 biti sınıf ayrımına ayırır.)
- **B (4 + 6 + 6):** yukarıdaki 1–3.
- **Gemini'nin örtük `;` için zorunlu SEMI önerisi** (sonraki deyim `-`, `*`, `&`, `(`, `[` ile başlarsa): Bu akışta gerekmez. Tekli ve ikili işleçler, `CALL` ile `TUPLE`/`PAREN`, `INDEX` ile `ARRAY` ayrı sözcüklerdir; belirsizlik oluşmaz.
- **Dosyaya özel sembol numaraları (`#db`) ana akış olarak:** İsimdeki anlam ve ön eğitim bilgisi kaybolur. Bunun yerine sınıf `10` ölçülecek bir deney olarak ayrıldı (O3).

## Etkilenenler

- D13-K4 alternatif B'nin biçimi bu kararla tanımlanır. **v0.1 değişmez:** model birimi alternatif A (K4, K12), depolama rowan CST + LEB128 (K11).
- Geçiş raporu açık konu A8 (B ne zaman denenecek): biçim belirlendi, zamanlama aynı kalır (v0.1 çalıştıktan sonra).
- Açık konu A1 (taban model) B ölçümünün ön koşuludur, çünkü ölçüm gerçek tokenizer ister.

## Riskler

- Boşluk-önekli metin dizisi kuralı seçilen tokenizer'da tutmayabilir. Fallback: kontrol sınıfında `RUN` ayırıcısı.
- Kısalma beklenenden az çıkabilir; metin dizileri (isim, yol, literal) gerçek kodda baskın olabilir.
- Yeni embedding'ler ön eğitim almamıştır. Başlatma ve faktörizasyon (S9) bu riski azaltır, ortadan kaldırmaz.

## Fallback tetikleyicisi ve yeniden değerlendirme

- Spec §8 ölçümünde B, metin BPE'ye göre anlamlı kısalma göstermezse veya kaynak → B → kaynak dönüşümü %100 özdeşliği sağlayamazsa B ertelenir ve A ile devam edilir.
- Taban model/tokenizer seçildiğinde (A1) ve ilk ölçüm raporlandığında karar yeniden gözden geçirilir. O1–O4 seçenekleri yalnız ölçümle kabul edilir.

# 7. Başarı ihtimali ve ekonomik etki senaryoları

## Başarı ihtimali (öznel tahmin, ölçülmemiş)

| Bileşen / iddia | Tahmini başarı | Gerekçe |
|---|---|---|
| Deterministik çekirdek (kodlayıcı, P, emitter), tek dil, alt küme | %85–90 | Derleyici mühendisliği; bilinen teknikler |
| Aynısı 17 dil, gerçek projeler, tam doğruluk | %20–30 | Semantik farklar ve ekosistem eşleme |
| Gösterimde doğruluk kaybı olmadan ≥%10 token kazancı | %70 | SimPy ve Token Sugar sonuçları |
| Gösterimde ≥%30 kazanç | %30–35 | Anlamsal makrolar ve kanonikleştirme işe yararsa |
| Bağlam seçici ve düzenleme katmanı kazançları | %80 | Kanıtlanmış; ayırt edici değil |
| Açık modelde unutma olmadan köprü | %50–60 | ZeTT ve ICAE umut verici; kod düzenlemede denenmemiş |
| Yeni modele birkaç günde taşıma | %40 | Teorisi var, ölçekte kanıtı yok |
| Modelin bit dilinde metin kadar iyi yazması | %35–45 | En belirsiz halka |

- **Dar ürün** (1–3 dil, açık modeller, girdi sıkıştırma + yapısal düzenleme + gösterim, net ≥%10 verim): **%50–60**
- **Tam vizyon** (17 dil, tüm LLM'lere uyarlanabilir, net kazanç ve eşit doğruluk): **%15–25**

Halkalar zincir gibi bağlıdır; ancak kısmi başarı da ölçekte değerlidir. En belirsiz iki halka (bit dilinde yazma, modeller arası taşıma) küçük bir açık modelde birkaç haftalık deneyle ölçülebilir. Ağırlığa dokunmayan katmanın teknik ihtimali yüksektir; ağırlığa dokunan katmanın kapalı modellere girmesi iş ortaklığına bağlıdır.

## Açıklanmış veriler (Kasım 2026 itibarıyla)

- Google: Mayıs 2026'da tüm yüzeylerde ayda 3,2 katrilyon token; Ekim 2026'da birinci taraf API'lerde dakikada ~32 milyar token.
- Microsoft: Foundry geliri yıllık 3 katın üzerinde; 2026 sermaye harcaması beklentisi 170 milyar $; talep kapasiteyi aşıyor.
- Amazon: Bedrock token hacmi yıllık ~17 kat; AWS yapay zekâ gelir çalıştırma oranı 15 milyar $'ın üzerinde.
- OpenRouter: programlama 2025 boyunca tokenların %11'inden %50'nin üzerine çıktı.
- Gartner: 2026 küresel yapay zekâ harcaması 2,67 trilyon $, ~1,5 trilyon $ altyapı.
- Trendyol: kodların %20'si otonom yapay zekâ tarafından yazılıyor; ~2.000 kişilik mühendislik ekibi.
- Turkcell: kod üretiminin %25'i yapay zekâ destekli.

## Varsayımlar

1. Küresel token hacmi Google'ın 3–5 katı: ayda ~12 katrilyon.
2. Küresel kod payı %25.
3. Ortalama maliyet 1 milyon token başına 1 $.
4. Sistem yalnız kod tokenlarına uygulanır.

## Küresel senaryo

1,44 × 10¹⁷ token/yıl × %25 = 3,6 × 10¹⁶ kod tokenı ≈ **yılda ~36 milyar $**.

| Verim kazancı | Yıllık tasarruf |
|---|---|
| %2 | ~0,7 milyar $ |
| %10 | ~3,6 milyar $ |
| %20 | ~7,2 milyar $ |
| %30 | ~10,8 milyar $ |

## Şirket senaryoları (%10 kazanç)

| Şirket | Hesap | Yıllık değer |
|---|---|---|
| Google | 3,2 katrilyon/ay × 12 × %20 kod × 1 $/M ≈ 7,7 milyar $ | ~770 milyon $ |
| Amazon (AWS AI) | 15 milyar $ × %30 kod payı | ~450 milyon $ kapasite karşılığı |
| Microsoft | 170 milyar $ capex × %25 kod payı | ~4 milyar $ capex karşılığı (kaba üst sınır) |

Talep kapasiteyi aştığı için doğru bakış kapasitedir: %10 verim, aynı GPU'larla %10 daha fazla müşteri.

## Türkiye senaryoları

Ek varsayım: yoğun ajan kullanan mühendis iş gününde ~20 milyon token, yılda 220 iş günü, 1 milyon token başına 2 $.

| Şirket | Yıllık kod token harcaması | %10 | %25 |
|---|---|---|---|
| Trendyol (2.000 mühendis) | ~17,6 milyon $ | ~1,8 milyon $ | ~4,4 milyon $ |
| Turkcell (~1.500 geliştirici, varsayım) | ~13 milyon $ | ~1,3 milyon $ | ~3,3 milyon $ |

Trendyol LLM'in e-ticaret metni trafiği bu sistemin kapsamı dışındadır.

## Hesaba girmeyen etkiler

1. **Geliştirici zamanı:** Düşük gecikmenin değeri token tasarrufunu kat kat aşabilir.
2. **Enerji:** Daha az hesap doğrudan elektrik ve soğutma tasarrufudur.
3. **Jevons paradoksu:** Token ucuzladıkça kullanım artar; değer "harcanmayan para"dan çok "aynı parayla daha fazla iş" olarak görünür.

**Kesinlik:** Büyüklük mertebesi hesabıdır. Küresel hacim ve ortalama fiyat varsayımları 2–3 kat oynayabilir; sonuç her durumda küresel ölçekte yılda milyarlarca dolar düzeyinde kalır.

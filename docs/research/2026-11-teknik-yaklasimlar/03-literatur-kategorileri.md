# 3. Literatür kategorileri ve sıralama

Rakamlar kaynak çalışmaların kendi koşullarındaki sonuçlarıdır; bu projede tekrarlanmış ölçümler değildir.

## Kategori 1 — Gösterimi değiştirerek verim

- **SimPy** (AI-oriented grammar): Python AST'si korunup yazım sadeleştirildi. Token kullanımı CodeLlama'da %13,5, GPT-4'te %10,4 azaldı; performans eşdeğer veya daha iyi. En iyi durumda %34,7 azalma.
- **Token Sugar:** Sık ve uzun kalıplar geri dönüştürülebilir kısaltmalarla değiştirildi; üretimde %11,2'ye varan tasarruf, Pass@1 neredeyse aynı.
- **GrammarCoder:** Gramer kuralı dizisi olarak kod; milyar ölçekli modellerde sözdizimi doğruluğunu koruyor, anlamsal ayrımı iyileştiriyor.
- **Çıkarım:** Sözdizimi düzeyinde gerçekçi kazanç %10–35, doğruluk korunarak. Ölçekte çok değerli. Daha fazlası anlamsal makrolar ve kanonikleştirme gerektirir.
- **Başarı ihtimali:** orta-yüksek, düşük risk.

## Kategori 2 — Çıktı tarafı: düzenleme biçimi ve hızlı apply

- Düzenlemelerde sonraki kodun büyük kısmı (bir örnekte ~%70) önceki koddan aynen gelir.
- Prompt Lookup Decoding ayrı taslak model olmadan girdiyi n-gram eşleşmesiyle taslak olarak kullanır (speculative edits). Blazedit tüm dosya düzenlemede 7,7 kata kadar hızlanma bildirir; Cursor ayrı apply modeliyle ~1000 token/s düzeyinde tam dosya düzenleme yapar.
- Diff-XYZ: search-replace biçimi büyük modellerde çoğu görevde en iyi; küçük modellerde udiff varyantları öne çıkar.
- **Başarı ihtimali:** yüksek; kanıtlanmış ve modelden bağımsız.

## Kategori 3 — Modeli yeni gösterime bağlayan ara katmanlar

- **Sözlük genişletme:** Yeni embedding'leri mevcutların ortalamasıyla başlatmak dağılım kaymasını sınırlar; modeli öğretmen kullanan KL tabanlı self-distillation daha iyi başlatır.
- **ZeTT (Zero-Shot Tokenizer Transfer):** Tokenizer'dan embedding tahmin eden hypernetwork; kodda orijinal performansa yaklaşırken diziyi kısaltır, kalan fark 1 milyar tokendan az eğitimle kapanır, ince ayarlı varyantlara ek eğitimsiz uygulanır.
- **ICAE:** ~%1 ek parametreyle 4 kat bağlam sıkıştırma; yalnız girdi tarafı.
- **Model stitching:** Residual stream'ler arası afin eşlemeler özellikleri modeller arasında ucuzca taşır.
- **Başarı ihtimali:** girdi tarafında orta-yüksek; çıktı tarafında (bit dilinde yazma) orta-düşük.

## Kategori 4 — Bilgiyi koruma dayanağı

- "Do Llamas Work in English?": iç işleyiş girdi, kavram ve çıktı uzayı evrelerine ayrılır; orta katmanlar biçimden bağımsızdır. Projektör ve hypernetwork yaklaşımlarının dayanağı.

## Kategori 5 — Üretimi hızlandıran mimari değişiklikler

- Çok tokenlı tahmin (4 token) büyük batch'lerde bile çıkarımda 3 kata kadar hız.
- Apple'ın mevcut modele sonradan eklenen yöntemi kod ve matematikte ~5 kat hız, kalite kaybı olmadan.
- Yapısal ve öngörülebilir bir dil çoklu token tahminini daha isabetli kılar.
- **Başarı ihtimali:** model erişimi varsa yüksek.

## Kategori 6 — Gizli uzayda akıl yürütme ve kavram modelleri

- Coconut: son hidden state doğrudan sonraki girdi embedding'i olarak kullanılır.
- Large Concept Model: dilden ve modaliteden bağımsız cümle embedding uzayında üretim.
- Bit dilinin en uç hali; araştırma aşamasında.
- **Başarı ihtimali:** kısa vadede düşük, uzun vadede ilginç.

## Sıralama

| Sıra | Yaklaşım | Beklenen kazanç | Risk |
|---|---|---|---|
| 1 | Düzenleme biçimi ve spekülatif apply | Hızda birkaç kat | Düşük |
| 2 | P grafiğiyle girdi sıkıştırma (projektör / ICAE benzeri) | Girdide ~4 kat | Orta |
| 3 | ZeTT tarzı hypernetwork ile taşınabilir sözlük | Taşınabilir %10–35 | Orta |
| 4 | Çok tokenlı tahmin | Çıktıda 3–5 kat | Model erişimi gerekir |
| 5 | Saf binary / 16 bit dil | %10–35, eğitim maliyetli | Yüksek |
| 6 | Kavram uzayında üretim | Belirsiz | Çok yüksek |

## Kaynaklar

- SimPy: arxiv.org/abs/2404.16333
- Token Sugar: arxiv.org/abs/2512.08266
- GrammarCoder: arxiv.org/abs/2503.05507
- EfficientEdit (edit-oriented speculative decoding): arxiv.org/abs/2506.02780
- QiMeng-PRepair (speculative edits / prompt lookup): arxiv.org/abs/2604.05963
- Blazedit: huggingface.co/blog/ganler/blazedit
- Cursor Instant Apply: cursor.com/blog/instant-apply
- Diff-XYZ: arxiv.org/abs/2510.12487
- To Diff or Not to Diff (AdaEdit): arxiv.org/abs/2604.27296
- Hewitt, yeni embedding başlatma: nlp.stanford.edu/~johnhew/vocab-expansion.html
- KL tabanlı self-distillation ile sözlük genişletme: arxiv.org/abs/2508.15807
- ZeTT: arxiv.org/abs/2405.07883
- ICAE: arxiv.org/abs/2307.06945
- Model stitching ile özellik aktarımı: arxiv.org/abs/2506.06609
- Do Llamas Work in English?: arxiv.org/abs/2402.10588
- Multi-token prediction: arxiv.org/abs/2404.19737
- Your LLM Knows the Future (Apple): arxiv.org/abs/2507.11851
- Coconut: arxiv.org/abs/2412.06769
- Large Concept Models: arxiv.org/abs/2412.08821

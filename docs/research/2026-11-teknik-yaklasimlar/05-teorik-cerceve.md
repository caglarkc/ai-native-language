# 5. Teorik çerçeve

## 1. Kolmogorov karmaşıklığı ve değişmezlik teoremi

K(x), x'i üreten en kısa programın uzunluğudur. Değişmezlik teoremi: Turing-tam herhangi iki dil U ve V için K_U(x) ≤ K_V(x) + c; c, V'nin U'da yazılmış yorumlayıcısının uzunluğudur ve x'ten bağımsızdır.

Sonuç: Turing-tam diller arasında asimptotik sıkıştırma kazancı yoktur, yalnız sabit fark vardır. "Evrensel olarak daha kısa dil" mümkün değildir; kazanç belirli bir program dağılımı üzerinde elde edilir.

## 2. Shannon, kaynak kodlama ve "dil modeli = sıkıştırıcı"

Dağılım P altında optimal kod uzunluğu −log P(x) bittir; aritmetik kodlama bu sınıra ulaşır. Bir programın modele maliyeti, modelin verdiği toplam negatif log-olasılıktır.

Formel iddia: T bir gösterim dönüşümü ise kazanç ancak E[|T(x)|] < E[|x|] olur **ve** modelin T(x) üzerindeki token başına entropisi orantısız artmazsa gerçekleşir. Entropi azaltılamaz, yalnız yeniden dağıtılır. Kazanç kaynakları: artıklığı atmak ve modelin önceliğini daha iyi kullanmak.

**Proje hedefi:** Hem Kolmogorov anlamında kısa (artıklık ve tekrar atılmış), hem Shannon anlamında model dağılımına uyan bir kodlama. Ağırlıklı dönüşümler bu ikisini birleştirir (bkz. [04](04-teknik-mimari.md)).

## 3. Chomsky hiyerarşisi ve gramer kısıtı

Sözdizimi büyük ölçüde bağlamdan bağımsızdır (Tip-2, pushdown otomatı); tip kontrolü ve isim bağlama bağlama duyarlıdır. Gramer kısıtlı decoding yalnız Tip-2 katmanını garanti eder.

Bağlam duyarlı kısıtları sözdizimine gömmek: değişken referansını kapsamdaki adaylar arasından indeksle yazmak (de Bruijn) "tanımsız değişken" hatasını sözdizimsel olarak imkânsız kılar. Model imkânsız seçeneklere olasılık harcamaz; hem doğruluk hem entropi kazancı.

## 4. Rice teoremi ve kanonikleştirmenin sınırı

Programların anlamsal, önemsiz olmayan her özelliği karar verilemezdir; program eşdeğerliği de. Tam kanonikleştirme imkânsızdır.

Yapılabilecek: karar verilebilir alt teori. Sonlanan ve konfluent (Church-Rosser) bir yeniden yazma sisteminde her terimin benzersiz normal formu vardır. E-graph'lar konfluent olmayan kural kümelerinde tüm eşdeğer formları tutup maliyete göre seçer. Tasarım sorusu: hangi eşdeğerlikler karar verilebilir alt teoride tutulacak?

## 5. Çeviri doğruluğu: semantik koruma ve tam soyutlama

Derleyici doğruluğu (CompCert): kaynak programın gözlemlenebilir davranışı hedefin davranışlarını kapsar. Daha güçlü ölçüt **tam soyutlama**: kaynakta ayırt edilemeyen iki program hedefte de hiçbir bağlamca ayırt edilemez.

Örnek gerilim: P'de taşma soyutsa ama Java'da sarmalanıyor, Rust'ta debug modunda panik veriyorsa, aynı P programı iki hedefte farklı davranır. Ortak dil semantiği bu farkları ya açıkça modellemeli ya da "tanımsız" bırakıp hedefe göre daraltmalıdır.

## 6. Transformer'ların hesaplama gücü

Sabit derinlikli transformer'lar chain-of-thought olmadan kabaca TC⁰ devre sınıfıyla sınırlıdır; ara adım üretmek ifade gücünü artırır.

Gerilim: gösterimi yoğunlaştırıp token sayısını azaltmak modelin hesaplama yapabileceği adım sayısını da azaltabilir. Sıkıştırma ile hesaplama arasında temel bir ödünleşim vardır; yoğunluk düzeyi deneyle belirlenmelidir.

## 7. Ağırlıklı ağaç dönüştürücüler

Dönüşüm kuralları semiring üzerinde ağırlık taşır: olasılık semiring'i (×, +) veya tropikal semiring (min, +). Kodlayıcının görevi "en kısa form" değil "modelin en kolay tahmin edeceği form" olur. Ayrıntılar: [04 — Ağırlıklı dönüşümler](04-teknik-mimari.md#ağırlıklı-dönüşümler).

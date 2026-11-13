# F02-T03: önerilen bağımsız fixture ve oracle'lar

Tüm satırlar **not_run**. Tasarım incelemesi ürün testi değildir. Fixture'ların ve seed'lerin gerçek artefaktları daha sonra ilgili görev tarafından sürümlenir; aşağıdaki girdiler test sahiplerine bağlayıcı örneklerdir.

| Grup / sahip | Girdi ve beklenen sonuç | Bağımsız oracle |
|---|---|---|
| T01–T03 / F04 | geçerli minimal P; Unicode/uzun literal, büyük kimlik; eksik bölüm, bozuk checksum, taşan uzunluk, unknown kritik işlem ve sınır+1 girdisi | yayımlanmış byte vektörü, bağımsız decoder; bozuk girdide açık ret ve sınırlı kaynak |
| T04 / F04–F05 | 32 bit max+1, sıfıra bölme, kısa devre ve yan etkili iki argüman | Java 21 derleyici/runtime'ın dönüş, istisna ve sıralı gözlenebilir olay izi |
| T05 / F05 | aynı Java proje girdisini R ile no-op ve R olmadan emit | ayrı byte eşitliği ve derlenmiş davranış/iz karşılaştırması; ikisi ayrı sonuç |
| T06 / F05 | shadowing, overload, eksik bağımlılık ve çok modüllü build | javac gerçek bağlama/diagnostics; çözümlenmemiş bağlama açık ret |
| T07–T08 / F06 | aynı tipli adayların permütasyonu, 500+ aday, ad/tip/kapsam/kullanım değişimi | bağımsız kalıcı kimlik tablosu; yanlış kimlik ve stale cache sıfır |
| T09 / F04,F13 | iki editten ikinci hatalı; stale revision, çift istek, iptal, çökme ve disk dolması | commit öncesi snapshot özeti ve kurtarma sonrası tek geçerli revizyon |
| T10 / F06,F08 | uyumlu ve uyumsuz checkpoint/codebook/profil, model mode geçişleri | kayıtlı bundle karşılaştırması, uyumsuzda model çalıştırmadan ret |
| T15 / F06 | başarısız revizyon rollback sonrası tanı, çoktan çoğa ve eşleşmeyen konum | orijinal mesaj ve başarısız revizyon eşlemesi; unknown korunur |
| T21 / F13–F14 | eski paket, uyumsuz model ve codec, migration/rollback | önce/sonra özeti ve bağımsız restore; uyumsuz kombinasyonda aktif yazım yok |

F09/G09 gerçek Spring/Thymeleaf/H2 beslenme senaryosunu bağımsız davranış testiyle saf P yolu üzerinden gerektirir. Kaynak fallback bu koşulu karşılamaz. Minimal Java alt kümesi G09 kapsamını kaldırmaz; F05–F09 gerekli genişlemeleri ve gerçek build doğrulamasını tamamlamakla yükümlüdür.

## Önceden belirlenmiş örnekler

Tüm örneklerin durumu `not_run`; seed kullanılmayan deterministik vektörlerdir. Başarısızlık artefaktı girdi özeti, bağımsız oracle sonucu, gerçek sonuç, bundle ve commit kimliklerini taşır.

1. `minimal-package.hex` iki critical bölüm ve `return 42` taşır; bağımsız paketi ayıran araç section ve footer SHA'yı doğrular, bundle resolver sıfır özetli bundle'ı `INCOMPATIBLE_BUNDLE` diye reddeder. Tek byte değiştirilip checksum güncellenmezse `INTEGRITY_FAILURE`; `section length=2^64−1` için ayrımcı kontrol `INVALID_FORMAT`/`RESOURCE_LIMIT` ve hiçbir büyük allocation olmamasıdır. F04/T01–T03.
2. Java `int f(){return 2147483647+1;}` → `-2147483648`; `int f(){return -2147483648 / -1;}` → `-2147483648`; `1/0` → `ArithmeticException`. Orijinal javac/runtime ve çekirdek interpreter karşılaştırılır. F04/F05/T04.
3. `false && sideEffect()` için yan etki çağrısı yok; `f(first(),second())` iz `first,second,f` sıradadır. Orijinal runtime izleri P ve emit edilmiş Java ile karşılaştırılır. F04/F05/T04–T05.
4. Aynı tip ve kapsamda `a`, `b` kimliklerini aday tablosunda `[a,b]` ve `[b,a]` dizilerine çevir; semanticId `b` her iki tabloda aynı kalır, index 1'den 0'a değişir. Aynı index'in sessizce başka kimliğe bağlanması başarısızdır. F06/T07.
5. Aktif revizyon r1 iken tx-A iki edit içerir, ikinci edit invalid: active r1 kalır ve başarısız revision/diagnostic saklanır. tx-B r1'den başarılı r2 üretir; başka r1 işlemi `STALE_REVISION`; aynı tx-B hash tekrarı aynı sonucu döner, değişik payload `CONFLICT`. Commit öncesi iptal ve crash r1, commit sonrası crash r2 kurtarır. F04/F13/T09/T15.
6. Trace `(failedRev,nodeA,sourceHash,0,5)` ve `(failedRev,nodeB,sourceHash,0,5)` → iki aday; farklı `activeRev` ile eşleme yok/unknown. Özgün compiler mesajı aynı kalır. F06/T15.
7. Bundle tuple'da sadece codebook hash değişsin: model başlatılmadan `INCOMPATIBLE_BUNDLE`; uygun açık migration yoksa decoder sessiz dönüştürmez. Tam kayıtlı önceki bundle ve snapshot rollback sonrası birlikte doğrulanır. F04/F13–F14/T10,T21.

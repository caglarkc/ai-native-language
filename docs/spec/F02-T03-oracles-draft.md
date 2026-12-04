> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# F02-T03: önerilen bağımsız fixture ve oracle'lar

Tüm satırlar **not_run**. Tasarım incelemesi ürün testi değildir. Fixture'ların ve seed'lerin gerçek artefaktları daha sonra ilgili görev tarafından sürümlenir; aşağıdaki girdiler test sahiplerine bağlayıcı örneklerdir.

| Grup / sahip | Girdi ve beklenen sonuç | Bağımsız oracle |
|---|---|---|
| T01–T03 / F04 | geçerli minimal P; Unicode/uzun literal, büyük kimlik; eksik bölüm, bozuk checksum, taşan uzunluk, unknown kritik işlem ve sınır+1 girdisi | yayımlanmış byte vektörü, bağımsız decoder; bozuk girdide açık ret ve sınırlı kaynak |
| T04 / F04–F05 | 32 bit max+1, sıfıra bölme ve kısa devre (minimum); yan etkili iki argüman yalnız F05 effect genişlemesi sonrası | Java 21 derleyici/runtime'ın dönüş ve istisnası; effect genişlemesinde sıralı yan etki izi |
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
3. Asgari pure/exception profilde `false && (1/0==0)` normal `false`, `f(1/0, 2)` `ArithmeticException` üretir; yalnız saf/exception izleri karşılaştırılır. `f(first(),second())` mutable log `first,second,f` testi yalnız F05'te sürümlü effect/IO genişlemesi tanımlanıp doğrulandıktan sonra uygulanır; minimum profilde mutasyon açık rettir. F04/F05/T04–T05.
4. Aynı tip ve kapsamda `a`, `b` kimliklerini aday tablosunda `[a,b]` ve `[b,a]` dizilerine çevir; semanticId `b` her iki tabloda aynı kalır, index 1'den 0'a değişir. Aynı index'in sessizce başka kimliğe bağlanması başarısızdır. F06/T07.
5. Aktif revizyon r1 iken tx-A iki edit içerir, ikinci edit invalid: active r1 kalır ve başarısız revision/diagnostic saklanır. tx-B r1'den başarılı r2 üretir; başka r1 işlemi `STALE_REVISION`; aynı tx-B hash tekrarı aynı sonucu döner, değişik payload `CONFLICT`. Append başlamadan kazanılan iptal/crash r1; başarılı WAL fsync sonrası crash r2 kurtarır. Append başlangıcı ile fsync dönüşü arasındaki cevaplanmamış crash'te valid tam COMMIT varsa r2, yoksa r1 kurtarılır. F04/F13/T09/T15.
6. Trace `(failedRev,nodeA,sourceHash,0,5)` ve `(failedRev,nodeB,sourceHash,0,5)` → iki aday; farklı `activeRev` ile eşleme yok/unknown. Özgün compiler mesajı aynı kalır. F06/T15.
7. Bundle tuple'da sadece codebook hash değişsin: model başlatılmadan `INCOMPATIBLE_BUNDLE`; uygun açık migration yoksa decoder sessiz dönüştürmez. Tam kayıtlı önceki bundle ve snapshot rollback sonrası birlikte doğrulanır. F04/F13–F14/T10,T21.

8. `rollback` için aynı `(projectId,transactionId,program)` ve iki farklı targetRevision iki farklı payload hash üretir; ikinci istek `CONFLICT`. WAL append başlamadan crash eski revision ve karar yok; append ile fsync dönüşü arasında crash valid tam COMMIT varsa yeni, yoksa eski revision üretir; başarılı fsync sonrası pointer güncellemesinden önce crash replay ile yeni revision ve aynı ledger sonucunu üretir; tekrar istek aynı result döner. F04/F13/T09,T21.
9. Aynı P'nin sadece operation ID ve result ID'si değiştirilmiş iki sürümünün event akışları farklıdır; her akış özgün P'ye birebir decode olur. Ayrı role/scope/type olan iki ref ayrı CandidateTable ister; yanlış tablo/indis `INVALID_PROGRAM`. Opcode attribute/ref uyuşmazlığı ve literal değer/tablo uyuşmazlığı da ret. F06/T07,T10.
10. Model/checkpoint/codebook hiç yokken geçerli core bundle ile P decode/validate/emit başarılı olmalı; aynı ortamda model işi eksik ModelBundle nedeniyle `INCOMPATIBLE_BUNDLE`. Bunlar bağımsız F04/F05/F06 test tasarımlarıdır, not_run.
11. import/decode stage'inin lease süresi dolunca aktivasyon `STALE_REVISION`; migration target core ve kaynak revision doğrulandıktan sonra yalnız typed activation yoluyla aktif olur; stale/mismatched lease/core, yetersiz yetki veya iptal hiçbir aktif P değişikliği yapmaz. F04/F05/F13.

12. Yeni snapshot ve core manifest dosyası fsync edilmiş, fakat yeni dosya adı/parent dizin fsync edilmemiş durumda güç kesilirse WAL COMMIT yazılmamış olmalı, recovery eski snapshot'ı seçmeli. Tüm dosya ve ilgili parent dizin fsync sonrası COMMIT fsync tamamlandığında pointer güncellenmeden çökme simüle edilir; recovery yeni dosya adını ve içeriğini bulup hash doğrulamalı ve yeni revision+ledger'ı birlikte yeniden kurmalıdır. Yeni oluşturulan WAL dosya ve ata dizin girdileri için de aynı sıra zorunludur. F04/F13 T09/T21, not_run.
13. Operation eksik veya payload başka operasyon alanları içeriyorsa `INVALID_FORMAT`; bilinmeyen operation `UNSUPPORTED_FEATURE`, route/operation eşleşmezse `INVALID_FORMAT`. Hash aynı açık operation alanını içerir; `rollback` ve başka işlem için aynı transactionId aynı yük metniyle dahi `CONFLICT`. F03/F04 API oracle, not_run.
14. F06 olay doğrulayıcısı opcode mode yanlış, position 999, yanlış expectedType ve eksik candidateTable gibi her bozuk akışı reddetmeli; bunlar mevcut statik örnek geri kurma helper'ının kapsamı değildir. F06/T07,T10, not_run.

15. İptal ve COMMIT append aynı kilit altında yarıştırılır: iptal append öncesi kazanırsa eski revision ve `cancelled`; append başlamış ve karar henüz bilinmiyorsa `COMMIT_PENDING`. fsync dönüşünden önce güç kesintisinde hem tam valid COMMIT bulunan hem bulunmayan recovery fixture'ları ayrı çalıştırılır; yalnız ilkinde yeni revision ve aynı ledger sonucu görünür. fsync başarılı döndükten sonraki crash her zaman yeni revision ile sonuçlanır. F04/F13 T09/T21, not_run.

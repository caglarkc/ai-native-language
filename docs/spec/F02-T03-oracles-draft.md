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

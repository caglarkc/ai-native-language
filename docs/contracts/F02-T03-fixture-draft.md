> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# F02-T03 referans fixture bağımlılık sözleşmesi 0.1

Tarih 2026-11-13. Kaynaklarla doğrulanan sürüm varlığı ve deklarasyonlar çalışma kanıtı değildir. Aday fixture Java 21, Spring Boot 4.0.9, Thymeleaf, dosya tabanlı H2 ile spor uygulamasıdır; F00 senaryoları ve G09 şartı korunur.

| Bileşen | Seçilmiş tam koordinat | Kaynak / sınır |
|---|---|---|
| Dil ve JDK | Java dil 21, Eclipse Temurin JDK `21.0.13+9` | [JLS 21](https://docs.oracle.com/javase/specs/jls/se21/html/); JDK dağıtımı ve patch dil sürümünden ayrı |
| Build | Apache Maven 3.9.11 | [Maven 3.9.11](https://maven.apache.org/docs/3.9.11/release-notes.html); Boot'un minimumu ≥3.6.3, seçili sürüm minimumdan ayrı |
| Framework | `org.springframework.boot:spring-boot-dependencies:4.0.9`, Spring Framework 7.0.10 | [Boot 4.0.9 gereksinimleri](https://docs.spring.io/spring-boot/4.0/system-requirements.html): Java 17–27, Spring Framework ≥7.0.10, Maven ≥3.6.3 |
| HTML | `org.thymeleaf:thymeleaf:3.1.5.RELEASE` ve `org.thymeleaf:thymeleaf-spring6:3.1.5.RELEASE` | [Boot yönetilen koordinatları](https://docs.spring.io/spring-boot/4.0/appendix/dependency-versions/coordinates.html) |
| Kalıcılık | `com.h2database:h2:2.4.240`, dosya tabanlı | aynı Boot yönetilen koordinatları; yeniden başlatma ve migrasyon davranışı henüz test edilmedi |

Boot yönetilen sürümleri ilan eder; bu, belirli uygulamada Spring 7 ile `thymeleaf-spring6` adaptörünün tüm özelliklerinin, H2 dosya kalıcılığının veya projenin bağımsız çalıştığının kanıtı değildir. Thymeleaf'in [Spring 7 destek işi](https://github.com/thymeleaf/thymeleaf/issues/1065) takip edilir; yalnız isme bakarak uyumsuzluk kararı verilmez. F03 mevcut JDK/Maven ve çözülen artefaktların checksum manifestini üretir; F05 effective dependency graph, annotation/codegen ve çözümlenmiş tipleri sınar; F09 gerçek UI render, kalıcılık/yeniden başlatma/migration ve saf P üzerinden build/işlevleri sınar. Test başarısızsa ilgili fixture yolu açık kalır ve uygun ADR revizyonu yapılır; fallback kaynak kodu G09 saf P sayılmaz. Bu adımlar not_run; indirme, kurulum veya çalışma yapılmadı. Resmi koordinat tablosu artefaktın bireysel SHA-256 özetini burada vermiyor; fiilen çözülen dosyalar F03'te checksum'lanmadan bundle'a kanıtlanmış hash yazılamaz.

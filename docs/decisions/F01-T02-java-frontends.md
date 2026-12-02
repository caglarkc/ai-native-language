> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# D03 ve D04 — Java frontend ve uygulama dili araştırması

Durum: açık. [F01-T02 #13](https://github.com/caglarkc/ai-native-language/issues/13); kanıt `docs/evidence/F01-T02-java-frontends.md`.

## D03

Java 21 `JavacTask`/`Trees` gerçek derleyici tip/bağlama bilgisini verir ([JDK Compiler Tree API](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.compiler/com/sun/source/util/JavacTask.html)). Küçük fixture'da overload/generic ve scope ayrımı görüldü. Javac AST kaynak koruyan yazıcı olarak gösterilmedi; orijinal dosya baytlarını saklamak AST roundtrip değildir.

OpenRewrite [Lossless Semantic Tree](https://docs.openrewrite.org/concepts-and-explanations/lossless-semantic-trees) adayında iki küçük kaynak parse→print bayt eşitliği ve aynı çağrı tipleri gözlendi. Eksik bağımlılıkta parser yine LST basıp sıfır kodla dönebildi; çağrı türleri null kaldı. Deneyin fixture özel kabul kontrolü bu durumu reddeder; genel doğrulayıcı henüz yoktur. Bozuk sözdizimi ParseError olarak geldi. Manuel sınıf yolu Maven effective dependency graph kanıtı değildir. Gerçek projelerde build/classpath, annotation processing, codegen, daha fazla semantik ve edit sonrası basma sonraki ayırt edici deneydir. Seçim dondurulmadı.

## D04

Adaylar çekirdek için Rust/C++/JVM, Java frontend için JVM ve model için Python'dur. [Java Compiler API](https://docs.oracle.com/en/java/javase/21/docs/api/java.compiler/javax/tools/JavaCompiler.html), JVM üzerinde javac entegrasyonunu gösterir; bu tek örnek çekirdek dilinin en iyi uygulama dilini kanıtlamaz. Sonraki deney aynı şema için binding, FFI maliyeti ve hata/iptal sınırlarını ölçer. Mimari seçilmedi.

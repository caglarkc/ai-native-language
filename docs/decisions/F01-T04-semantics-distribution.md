> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# D08 ve D11 — Semantik ve yerel dağıtım araştırması

Durum: **açık araştırma seçenekleri; mimari dondurulmadı**. [F01-T04 issue #17](https://github.com/caglarkc/ai-native-language/issues/17), [envanter ve kaynak sınırları](../evidence/F01-T04-semantics.md). Ürün uygulaması ve uygunluk testleri yapılmadı.

## D08 — Ortak semantik ve runtime

Seçenekler: (1) açıkça parametrelenmiş ortak işlemleri hedefin native işlemlerine indirme; (2) kaynak dilin gereken davranışı için sürümlü runtime köprüsü; (3) anlamı kanıtlanamayan yapıyı açıkça reddetme; uygun durumlarda ayrı sayılan kaynak fallback'i. Bir dilin bütün bir alanının tek mekanizmayla desteklenmesi varsayılmaz; matristeki hücre sınıfı, o alanda araştırılması gereken baskın adaydır. Dil profili sayı genişliği, taşma, bölüm/NaN, metin birimi, sıralama, kimlik, yaşam süresi, etki, eşzamanlılık ve ABI koşullarını belirtmelidir. Kaynak profilindeki garanti edilmeyen davranış deterministik kaynak sonucu gibi sunulmaz. P ve bildirilen bağımlılıklardan R olmadan emit zorunluluğu ve 17 hedef korunur.

Ortak çekirdek için belirli bit genişlikli aritmetik, açık overflow modu ve sıralanmış etki işlemleri adaydır; gerekli semantiğin hedefte native karşılanıp karşılanmadığı veya köprü gerektirdiği çift ve özellik bazında sınanır. Köprünün gecikme, bellek, dağıtım ve bağımlılık maliyeti toplam maliyete girer. C/C++ UB, örneğin signed overflow veya data race, eşdeğerlik oracle'ı olarak kullanılmaz ([C N3220 çalışma taslağı](https://www.open-std.org/jtc1/sc22/wg14/www/docs/n3220.pdf), [C++23 N4950 çalışma taslağı](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2023/n4950.pdf)). Bunlar yayınlanmış standart yerine çalışma taslaklarıdır; farklar F02'de doğrulanır. [JLS 21](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.7) değerlendirme sırasına, [Go memory model](https://go.dev/ref/mem) eşzamanlılık sınırına örnektir.

Ayırt edici deney: dondurulmuş sürümlerde kaynak compiler/runtime ve bağımsız olay izi oracle'ı ile negatif bölüm, sınır taşması, NaN/-0, bozuk metin, yan etki/exception sırası, kimlik/alias, cleanup, happens-before ve ABI callback/layout örneklerini çalıştır; native, köprü ve ret sonuçlarını ayrı bildir. Referansın izin verdiği davranış kümesini koru; rastgele scheduler çıktısının bire bir eşitliğini uygunluk sanma. Olası başarısızlık köprü/semantik düzeltmesi veya açık red ile işlenir, sessiz yaklaşım değildir.

## D11 — Yerel ürün ve dağıtım

Sözleşme yerel öncelikli Linux x86-64 ve macOS arm64 hostlar ile CLI, SDK, API ve inceleme UI gerektirir. Hedef program platformları hosttan ayrı tanımlanır; Assembly'nin mevcut adayı yalnız Linux x86-64/SysV/ELF/GNU as'dır. macOS Assembly hedefi belirlenmedi. [x86-64 psABI](https://gitlab.com/x86-psABIs/x86-64-ABI), [Intel ISA el kitabı](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html) ve [GNU assembler](https://sourceware.org/binutils/docs/as.html) farklı sözleşmelerdir; hiçbiri tek başına platform uyumu kanıtı değildir.

Adaylar: doğrudan yerel kütüphane/CLI çağrısı, aynı sözleşmeyi sağlayan kullanıcıya ait yerel süreç üzerinden API, yerel UI'nin bu sürece bağlanması. Yönetilen servis ayrı değerlendirmedir ve varsayılmaz. Tek süreç daha basit kurulum ve düşük IPC yükü sunabilir; ayrı süreç izolasyon ve farklı dil istemcilerini kolaylaştırabilir, fakat yaşam döngüsü, uyumluluk ve yerel erişim kontrollerini gerektirir. Bu trade-off'lar henüz ölçülmedi.

Sonraki deney, her iki hostta çevrimdışı temiz kurulum ve başlatma, API/SDK/CLI aynı hatalar, UI inceleme/iptal/çakışma, süreç ölümü sonrası işlem kurtarma, port/izin izolasyonu, paket boyutu ve gecikme ölçer. UI veya platform eksikse tam ürün işi açık kalır. OS sürümü, dağıtım paketleri, runtime bağımlılıkları ve bakım stratejisi F02'de sabitlenecek; burada kullanıcı kapsamı değiştirilmemiştir.

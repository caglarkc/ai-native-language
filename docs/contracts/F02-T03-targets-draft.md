> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# Hedef sürüm/platform sözleşmesi 0.1 — F02-T03

2026-11-13 kaynak gözlemi, bağımsız incelenmiş 0.1 sözleşmesi: Bu tablo F00 adaylarına ilişkin sürüm kararlarını kaydeder; tek başına dil desteği veya 17×17 transfer kanıtı değildir. İlk referans hedef ortamı Linux Ubuntu 24.04.5 x86-64'dür; Assembly ayrıca ELF/SysV AMD64 belirtir. macOS arm64 ve Linux x86-64 **ürün hostları** ayrı test edilir; üretilen hedef bu hostlarla aynı olmak zorunda değildir. Kaynaklar sürüm varlığını gösterir, seçili araçların belirli host ve özellik kombinasyonunu burada test etmez. [Dil başına sürümlü tür/kontrol/bağlama/etki ve native/köprü/ret sınırları](../profiles/F02-T03-target-profiles-v0.1.md) bu seçimlerin parçasıdır; bunlar henüz uygulama desteği değildir; F12 profilleri dört ayrı import/edit/emit/transfer durumunu ve her yönü ayrı kanıtlamakla yükümlüdür.

| Hedef | Dil ve kesin araç / runtime seçimi | Resmi kaynak ve açık sınır |
|---|---|---|
| JavaScript | ECMAScript 2026, ECMA-262 17. baskı; Node 26.13.1 | [standart](https://ecma-international.org/publications-and-standards/standards/ecma-262/), [Node sürümü](https://nodejs.org/en/blog/release/v26.13.1/); tüm ES2026 özelliklerinin Node'da eşdeğerliği varsayılmaz |
| Python | Python 3.15.2, CPython 3.15.2 | [Python](https://www.python.org/downloads/release/python-3152/) |
| TypeScript | TypeScript 6.0.3, Node 26.13.1 | [sürüm](https://github.com/microsoft/TypeScript/releases/tag/v6.0.3); target ve kütüphane seçenekleri proje manifestiyle tanımlanır |
| Java | Java 21; Temurin JDK 21.0.13+9 | [JLS](https://docs.oracle.com/javase/specs/jls/se21/html/), [JDK](https://github.com/adoptium/temurin21-binaries/releases) |
| C# | C# 14; .NET SDK 10.0.100 ve runtime 10.0.0 | [dil](https://learn.microsoft.com/en-us/dotnet/csharp/whats-new/csharp-14), [sürüm](https://github.com/dotnet/core/blob/main/release-notes/10.0/10.0.0/10.0.0.md); tarihsel başlangıç sürümü güvenlik güncellemesi gerektirebilir |
| C++ | C++23, GCC 16.1 | [sürüm](https://gcc.gnu.org/pipermail/gcc-announce/2026/000190.html), [uygulama durumu](https://gcc.gnu.org/projects/cxx-status.html); eksik deneysel özellikler ret ve F12 işi, C++20'ye kapsam daraltma yok |
| C | C23, GCC 16.1 | [sürüm](https://gcc.gnu.org/pipermail/gcc-announce/2026/000190.html), [uygulama durumu](https://gcc.gnu.org/projects/c-status.html); tanımsız davranış eşdeğerlik oracle'ı olamaz |
| Rust | Rust 1.100.0, edition 2024 | [sürüm](https://blog.rust-lang.org/2026/11/12/Rust-1.100.0/); resmi duyuru arama önizlemesinde doğrulandı; doğrudan açma hatası ayrıca kaydedildi |
| PHP | PHP 8.5.12 | [resmi indirmeler](https://www.php.net/downloads.php?source=Y) |
| Go | Go 1.27.4 | [sürüm paketleri](https://go.dev/dl/) |
| Kotlin | Kotlin 2.4.21, JVM 21 | [sürüm](https://kotlinlang.org/docs/releases.html); JVM kombinasyonu ayrıca test gerektirir |
| Lua | Lua 5.5.1 referans runtime | [sürüm geçmişi](https://www.lua.org/versions.html) |
| Assembly | x86-64, System V AMD64 ABI, Ubuntu 24.04.5 Linux ELF, GNU as 2.46 AT&T | [binutils](https://sourceware.org/pipermail/binutils/2026-February/148149.html), [ABI](https://gitlab.com/x86-psABIs/x86-64-ABI); macOS assembly profil iddiası yok |
| Swift | Swift 6.4.1, Ubuntu 24.04 x86-64 | [resmi dağıtım](https://www.swift.org/install/linux/ubuntu/24_04/) |
| Ruby | CRuby 4.0.9 | [sürüm](https://www.ruby-lang.org/en/news/2026/10/23/ruby-4-0-9-released/) |
| Dart | Dart SDK/VM 3.14.0 | [sürüm notları](https://dart.dev/changelog) |
| R | R 4.6.2 | [resmi kaynak](https://cran.r-project.org/sources.html) |

F12 her dil için platformun lib/ABI ve desteklenen özelliklerini gerçek araçlarla doğrular. Makine öğrenimi ve ortak dilin kendi host kapsamı ayrı: Ubuntu 24.04.5 x86-64 ve macOS 26.6 arm64 seçimi [Ubuntu](https://wiki.ubuntu.com/Releases), [Apple](https://developer.apple.com/documentation/macos-release-notes) ile sürüm varlığı açısından incelenir; temiz kurulum, platform ve donanım uyumu F13 testidir. Seçimler F00 matrisindeki F02-T03 alanlarında kaydedilir; F00 adayları ve doğrulanmamış yetenek kayıtları korunur.

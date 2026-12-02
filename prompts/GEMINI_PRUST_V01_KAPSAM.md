# Görev: P-Rust v0.1 kapsam belgesini hazırla

Sen bir derleyici ve dil tasarımı uzmanısın. "AI Native Language" projesi için P-Rust v0.1 kapsam kararlarını vereceksin. Çıktın ayrıca Claude tarafından teknik olarak denetlenecek; bu yüzden her kararı gerekçelendir ve emin olmadığın yerleri açıkça belirt.

## Proje bağlamı ve sabit kararlar (bunları DEĞİŞTİRME)

1. **Tek dil, tek hedef: Rust.** Çok dilli ortak program yaklaşımı bırakıldı.
2. **P-Rust** bu projeye özgü bir temsildir (var olan bir dil değil). Rust ile aynı anlamı taşır, biçimi yapısal ve ikilidir. Model metni karakter karakter yazmak yerine yapısal düzenleme aksiyonları üretir; isimler sembol tablosundan referansla çağrılır; sonuç deterministik olarak Rust kaynağına geri yazılır.
3. **Rust ⇄ P-Rust dönüşümü 1:1 ve kayıpsızdır** (yorumlar ve biçim dahil roundtrip). Amaç: mevcut Rust kodunu otomatik eğitim verisine çevirmek ve modelin Rust ön eğitim bilgisini korumak.
4. Derleyicinin çıkardığı tür/ömür bilgisi modelin çıktısında yazılmaz; yan kanalda bağlam ve maske olarak tutulur.
5. **Makro politikası:** varsayılan olarak makro çağrısı = makro adı + değiştirilmemiş token ağacı, tek opak düğüm, Rust'a aynen geri yazılır. `macro_rules!` tanımları, proc-macro'lar ve öznitelikler (`#[derive]` vb.) de opak taşınır. İstisna: argümanları ifade listesi olan yaygın std makrolarında argümanlar P-Rust ifadesi olarak ayrıştırılır ("yarı opak"); ayrıştırma başarısızsa düğüm opak kalır. Makro açılımı rust-analyzer'dan yalnız bilgi amaçlı alınır.
6. **Depolama ve model birimi:** depolama LEB128 kompakt ikili paket. Model giriş/çıkışı mevcut taban model tokenizer'ı üzerinde yapısal düzenleme aksiyonları + sembol tablosu referansları; ilk sürümde yeni token eklenmez. (16-bit atomik sözlük ve koşullu alanlı olay akışı sonraki alternatifler.)
7. **Araç zinciri:** P-Rust araçları bir Rust crate'i. Kayıpsız sözdizimi için `ra_ap_syntax` (rowan CST); `syn` kullanılmaz çünkü yorum ve biçim kaybeder. Kapsam/tür bilgisi rust-analyzer (`ra_ap_*`) ile. Kısıtlı çözümleme LLGuidance (Rust). Not: XGrammar Rust değil, C++ çekirdek + Python bağlamalarıdır. Doğrulayıcı: `cargo check` → `cargo test`. Python yalnız eğitim tarafında.
8. Tam tip-kısıtlı çözümleme (PLDI 2025, Mündler vd.) yalnız TypeScript için uygulanmıştır; Rust için hazır değildir, v0.1 kapsamında değildir. Eğitimsiz katman: gramer maskesi + kapsam/tür maskesi + `cargo check` geri beslemeli onarım döngüsü.
9. **Eğitim:** Google Colab, 40–48 GB VRAM GPU. Sıra: LoRA SFT → GRPO + RLVR (derleyici ödüllü, kademeli: ayrıştırma → check → test). Yerel geliştirme makinesi Apple M4, 16 GB, CUDA yok.

## Senden istenen kararlar

### A. Toolchain sabitlemesi
- Sabitlenecek kesin `rustc` sürümü ve edition (2024 edition varsayılıyor). Bugünün (Aralık 2026) güncel kararlı sürümünü **internetten doğrula** ve kaynağını yaz; tahmin etme.
- Sabitlenecek `ra_ap_syntax` / `ra_ap_*` sürümü ve LLGuidance sürümü (yine doğrulanmış kaynakla). Bu crate'lerin sık sürüm çıkardığını ve API kararsızlığını hesaba kat.
- `rust-toolchain.toml` içeriği önerisi.

### B. Rust dil alt kümesi (v0.1)
Her özellik için üç kategoriden birini seç ve tek cümle gerekçe ver:
- **Tam yapısal** (P-Rust düğümü, model içini düzenleyebilir)
- **Opak** (taşınır ve roundtrip edilir ama model yalnız bütün olarak değiştirir)
- **Ret** (v0.1 girdisinde varsa açık hata)

En az şunları sınıflandır: modüller/`use`, fonksiyonlar, closure'lar, `struct`/`enum`/`union`, `trait`/`impl` (generic ve associated type dahil), generic'ler ve `where` kuralları, açık lifetime'lar, referanslar/sahiplik/`move`, pattern'ler ve `match`, `if let`/`let else`, döngüler ve etiketli `break`, `Result`/`Option`/`?`, `const`/`static`, `unsafe` blok ve fonksiyonlar, raw pointer'lar, `async`/`await`, `dyn Trait`/`impl Trait`, iç içe modüller, öznitelikler (`#[cfg]`, `#[test]`, `#[derive]` vb.), `extern`/FFI, inline `asm!`, doc yorumları ve normal yorumlar.

### C. Makro listesi
- "Yarı opak" (argümanları ayrıştırılan) std makrolarının **kesin listesi**: her biri için argüman biçimi (ör. format string + ifade listesi, ifade listesi, `vec![x; n]` biçimi gibi özel durumlar).
- Format string'lerin (`"{}"`, `{name}`, `{:?}` gibi) P-Rust'ta nasıl temsil edileceği: opak literal mi, yapısal mı?
- Opak kalacak önemli makro örnekleri ve neden.
- `#[derive(...)]` için: opak öznitelik mi, yoksa derive listesi yapısal mı?

### D. Düzenleme aksiyonları (v0.1)
Modelin üreteceği yapısal aksiyon kümesi: ad, parametreler, hedef adresleme biçimi (ör. öğe yolu `crate::mod::Tip::fonksiyon` + düğüm yolu). En az: okuma, öğe ekleme/değiştirme/silme, ifade/ifade bloğu düzenleme, imza değiştirme, `use` yönetimi, yeniden adlandırma. Her aksiyonun geçersiz olduğu durumları belirt.

### E. LEB128 kayıt düzeni
Üst düzey ikili düzen taslağı: başlık/sürüm alanı, sembol tablosu, düğüm kodlaması, opak token ağacı ve yorum/biçim (trivia) bilgisinin nerede tutulduğu. Bit düzeyinde ayrıntı gerekmez; bölümler ve alanlar yeterli.

### F. Test ve kabul ölçütleri
v0.1'in "tamam" sayılması için: roundtrip byte eşitliği testi, hangi açık kaynak Rust crate'leriyle (lisansı uygun, küçük–orta boy) test edileceği, `cargo check` başarı oranı eşiği.

## Çıktı biçimi

1. Her bölüm (A–F) ayrı başlık altında.
2. B bölümü bir tablo olsun: Özellik | Kategori | Gerekçe.
3. Sürüm numaraları ve dış iddialar için kaynak bağlantısı ver. Doğrulayamadığın her şeyi **"DOĞRULANMADI"** diye işaretle.
4. En sonda "Sabit kararlara itirazlarım" başlığı altında, yukarıdaki sabit kararlardan teknik olarak sorunlu gördüklerini ayrı ve kısa yaz. Ana kararlarını yine sabit kararlara uygun ver.
5. Uydurma crate, makale veya sürüm adı kullanma.

# D13 — Tek hedef dil: Rust ve P-Rust yönü

Tarih: 2026-12-02. Durum: **KİLİTLİ**. Yön kararı (K1) kullanıcıya aittir; K3, K4 ve K8–K13 kullanıcının yetkisiyle Claude tarafından verilmiştir. Uygulama ayrıntıları: [P-Rust v0.1 kilitli kapsam](../spec/P-RUST-v0.1.md). Tartışma ve açık konular: [Rust geçiş raporu](../research/2026-12-02-rust-gecis-raporu.md).

Bu karar, F00–F03 dönemine ait çok dilli plan, ADR'ler (D01–D12) ve görev takibinin yerine geçer. Eski belgeler silinmedi; her birinin başına "ESKİ — DEĞİŞTİRİLDİ" etiketi kondu. Envanter: [LEGACY.md](../LEGACY.md).

## Neyi değiştirir

- 17 hedefli ortak program yaklaşımı ve "güncel öncelik JavaScript" kararı yerine **tek dil, tek hedef: Rust**.
- F02-T01 D04'te reddedilen "Rust çekirdek" alternatifi artık seçilen yöndür.
- D01–D03 (Java 21 prototip profili, JVM frontend) bu yön için geçerliliğini yitirir.
- Mevcut çok dilli importer/emitter kodu ve JavaScript çalışması **arşivlenir, silinmez**.

## K1 — Hedef

Rust, kararlı toolchain **1.100.1**, üretilen kod için **2024 edition**. Ayrıntı: P-Rust v0.1 §A.

## K2 — P-Rust

P-Rust, bu projeye özgü bir temsil adıdır (var olan bir dil değildir). Rust ile **aynı anlamı** taşır, biçimi yapısal ve ikilidir. Bağlayıcı kurallar:

- Rust kaynağı ⇄ P-Rust dönüşümü **1:1 ve kayıpsızdır** (yorum ve biçim dahil roundtrip). Böylece mevcut lisansı uygun Rust kodu otomatik olarak eğitim verisine çevrilebilir ve modelin Rust ön eğitim bilgisi korunur.
- Çekirdek semantik Rust'a özgüdür: sahiplik/ödünç alma, `Result`/`Option`/`?`, `struct`/`enum`/`trait`/`impl`, `match`.
- Derleyicinin çıkardığı bilgi (tür, ömür) modelin çıktısında yazılmaz; yan kanalda bağlam ve maske olarak tutulur.

## K3 — Makrolar (kullanıcı Claude'a bıraktı; seçim: varsayılan opak, bilinen std makrolarında yarı opak)

- **Varsayılan:** makro çağrısı, makro adı + değiştirilmemiş token ağacı olarak tek bir düğümde saklanır ve Rust'a aynen geri yazılır. `macro_rules!` tanımları, proc-macro'lar ve `#[derive(...)]` gibi öznitelikler de bu şekilde taşınır. Model bunları yalnız düğümün tamamını değiştirerek düzenler.
- **İstisna:** argümanları ifade listesi olan yaygın std makroları (`println!`, `format!`, `vec!`, `assert!`, `assert_eq!`, `panic!` vb.) için argümanlar P-Rust ifadesi olarak ayrıştırılır, böylece model içlerini yapısal düzenleyebilir. Ayrıştırma başarısızsa düğüm opak kalır.
- Makro açılımı rust-analyzer'dan yalnız bilgi amaçlı (bağlam/maske) alınır, P-Rust'a yazılmaz.
- Gerekçe: makroları tam açmak kayıpsız roundtrip'i bozar; tamamen opak bırakmak ise en sık kullanılan makrolarda modelin yapısal düzenleme avantajını yok eder.

## K4 — Depolama ve model birimi (kullanıcı Claude'a bıraktı)

- **Aktif varsayım (A):** depolama LEB128 kompakt ikili paket; model giriş/çıkışı mevcut taban model tokenizer'ı üzerinde **yapısal düzenleme aksiyonları + sembol tablosu referansları**. İlk sürümde yeni token eklenmez.
- **Not edilen alternatif (B):** atomik 16-bit sözlük tokenları; yeni embedding'ler FOCUS ile başlatılır. Token/hız kazancı beklentisi bu alternatife bağlıdır (bkz. K12).
- **Not edilen alternatif (C):** koşullu alan başlıklı / çarpanlı olay akışı.
- B ve C, A çalışır hale geldikten sonra aynı görev ve eşit hesapla denenir.

## K5 — Araç zinciri

- P-Rust araçları bir **Rust crate'i** olarak yazılır.
- Kayıpsız sözdizimi: `ra_ap_syntax` (sürüm sabitlenir). `syn` kaynak koruma için kullanılmaz (yorum/biçim kaybeder).
- Kapsam ve tür bilgisi: rust-analyzer (`ra_ap_*`) → kapsamdaki isim ve beklenen tür maskeleri.
- Kısıtlı çözümleme: LLGuidance (Rust). XGrammar C++/Python olduğundan yalnız Python servis tarafında opsiyoneldir.
- Doğrulayıcı: `cargo check` → `cargo test`.
- Python yalnız model eğitimi ve servis tarafında kalır.
- Tam tip-kısıtlı çözümleme (PLDI 2025 yaklaşımı) Rust için hazır değildir; ayrı bir araştırma işi olarak sonraya bırakılır. Eğitimsiz katman: gramer maskesi + kapsam/tür maskesi + `cargo check` geri beslemeli onarım döngüsü.

## K6 — Eğitim ve bütçe

- Eğitim **Google Colab** üzerinde, 40–48 GB VRAM'li GPU'larla yapılır. Süre ve harcama kullanıcı tarafından duruma göre belirlenir.
- Yerel makine (Apple M4, 16 GB, CUDA yok): geliştirme, araç zinciri ve küçük çıkarım denemeleri.
- Sıra: LoRA SFT → GRPO + RLVR (derleyici ödüllü).
- Colab notları: oturum süresi sınırlı olduğundan sık checkpoint (Drive) alınır; ortama `rustup` ile toolchain kurulur; ödül kademeli verilir (ayrıştırma → `cargo check` → `cargo test`); derleme için ortak `target` dizini ve küçük crate'ler kullanılır; üretilen kod sandbox'ta çalıştırılır.

## K7 — Kapı koşulu

P-Rust'ın düz Rust (+ yapısal düzenleme) karşısında doğruluk ve verimlilikte üstün olacağı **varsayımıyla ilerlenir**. Karşılaştırma ölçümü ileride yapılır ve sonucu kaydedilir, ancak çalışmayı bloke etmez. Varsayım tutmazsa proje yönü yeniden değerlendirilir.

## K8 — P-Rust v0.1 kapsamı

Gemini'nin v0.1 taslağı denetlenip düzeltilerek [P-Rust v0.1](../spec/P-RUST-v0.1.md) olarak kilitlendi. Bağlayıcı metin odur.

## K9 — Düzenlenen düğümlerin biçimi

Dokunulmayan bölge byte-byte korunur; yeni/değişen öğe deterministik biçimlendirilir ve tek başına `rustfmt` uyumludur. (Gemini itirazı 1 kabul edildi.)

## K10 — Maske hesaplama zamanı

rust-analyzer her aksiyondan önce bir kez sorgulanır; token döngüsünde çağrılmaz. Maskeler LLGuidance gramerine önceden enjekte edilir. (Gemini itirazı 2 kabul edildi.)

## K11 — Kayıt düzeni kayıpsız sözdizim ağacıdır

Depolama, rowan'ın kayıpsız ağacını (her düğüm ve token) saklar; yapısal görünüm onun üzerine kurulan indekstir. Gerekçe: Gemini taslağındaki "yapısal düğüm + trivia" düzeni byte eşitliğini garanti etmiyordu (parantez, sondaki virgül, `r#`, literal yazımı).

## K12 — Kazanç beklentisinin aşamalanması

v0.1'de model mevcut tokenizer'ı kullandığından büyük token sıkıştırması beklenmez. v0.1 kazancı: hedefli düğüm düzenleme ve `cargo check` geçiş oranı. Token ve hız kazancı alternatif B (16-bit sözlük) ile ikinci aşamada hedeflenir. (Gemini itirazı 3 kabul edildi; K7 kapı varsayımı değişmez.)

## K13 — Güvenlik ve eğitim hattı kuralları

- `rename_symbol`, opak makro veya etkin olmayan `#[cfg]` dalındaki kullanımlarda reddeder (Gemini itirazı 5).
- Colab ödül hattı: önceden derlenmiş bağımlılık, `--offline`, ortak `target`, paralel CPU havuzu, sandbox (Gemini itirazı 4).
- Ödül hiçbir zaman yalnız linter tabanlı olmaz.
- Proje düzeyi kapsama alındı: `Cargo.toml` (`manage_dependency`), çok dosyalı modüller (`create_module_file`), `build.rs`, `tests/`.

## Açık kalanlar

[Rust geçiş raporu §6](../research/2026-12-02-rust-gecis-raporu.md) listesinde tutulur (taban model seçimi, veri kaynağı ve lisansı, yeni faz/kapı planı, CI, `ra_ap_*` sürüm numarası vb.).

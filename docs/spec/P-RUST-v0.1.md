# P-Rust v0.1 — Kilitli kapsam belgesi

Tarih: 2026-12-02. Durum: **KİLİTLİ (v0.1)**. Karar kaydı: [D13](../decisions/D13-rust-tek-hedef.md). Gerekçeler ve tartışma: [Rust geçiş raporu](../research/2026-12-02-rust-gecis-raporu.md). Taslak kaynağı: [Gemini v0.1 önerisi](../research/archive/gemini-2026-12-02-prust-v01-kapsam.txt) (Claude denetiminden geçirildi; aşağıdaki metin bağlayıcıdır, taslak değildir).

Bu belgede değişiklik yalnız yeni sürümle (v0.2 …) yapılır. "DOĞRULANMADI" etiketli maddeler ilk uygulama adımında doğrulanıp bu belgeye işlenir.

---

## A. Toolchain

| Bileşen | Sabit değer | Durum |
|---|---|---|
| `rustc` | **1.100.1** (27 Kasım 2026 yama sürümü; 1.100.0 = 12 Kasım 2026) | Doğrulandı (Rust Blog) |
| Edition (üretilen kod) | **2024** | Doğrulandı |
| Girdi edition'ları (roundtrip) | 2021 ve 2024 kabul edilir; dosyanın edition'ı başlıkta saklanır | Karar |
| `llguidance` | **=1.9.1** (30 Eylül 2026; Aralık 2026 itibarıyla son sürüm) | Doğrulandı (PyPI/piwheels, GitHub issue kayıtları) |
| `ra_ap_*` (rust-analyzer) | Hepsi **aynı tam sürüm** (`=0.0.N`); N, ilk `Cargo.lock` kilitlenirken o günün son sürümü olarak seçilip buraya yazılır | **DOĞRULANMADI** (Gemini'nin önerdiği 0.0.364 teyit edilemedi) |
| `toml_edit` | Cargo.toml'u kayıpsız düzenlemek için; sürüm ilk kilitlemede sabitlenir | **DOĞRULANMADI** |

Kurallar:
- `Cargo.lock` depoya girer. Tüm `ra_ap_*` crate'leri `=` ile aynı sürüme sabitlenir.
- `ra_ap_*` tipleri çekirdeğe sızmaz; `p_rust_ra_adapter` crate'i arkasında tutulur.
- `llguidance` bir `ConstraintEngine` trait'i arkasında tutulur.
- Not: Rust 1.100, 2015/2018/2021 edition'larında never-type fallback'ini `()` → `!` yaptı. 2021 edition'lı test crate'lerinde bu davranış değişikliği göz önünde tutulur.

`rust-toolchain.toml`:
```toml
[toolchain]
channel = "1.100.1"
profile = "minimal"
components = ["rustfmt", "clippy", "rust-src"]
targets = ["aarch64-apple-darwin", "x86_64-unknown-linux-gnu"]
```
`rust-src`, rust-analyzer'ın `core/alloc/std` tiplerini çözümlemesi için zorunludur. İki hedef: yerel geliştirme (Apple M4) ve Colab/CI (Linux x86-64).

---

## B. Dil alt kümesi

Kategoriler: **Yapısal** (P-Rust düğümü, model içini düzenler) · **Opak** (kayıpsız taşınır, yalnız bütün olarak değiştirilir) · **Ret** (açık hata).

| Özellik | Kategori | Gerekçe |
|---|---|---|
| Modüller, `use`, iç içe `mod {}` | Yapısal | Gezinme, sembol çözümleme, import yönetimi. |
| Dosya modülleri (`mod foo;` → `foo.rs` / `foo/mod.rs`) | Yapısal | Gerçek crate'ler çok dosyalıdır; dosya tablosu ile taşınır. |
| Fonksiyonlar | Yapısal | Birincil düzenleme birimi. |
| Closure'lar, `move` closure'lar, async closure'lar | Yapısal | Iterator zincirleri ve callback'ler Rust'ın çekirdek kalıbı. |
| `struct`, `enum` | Yapısal | Veri modelleme omurgası. |
| `union` | Opak | FFI/düşük seviye; düzenleme getirisi düşük. |
| `trait`, `impl` (generic, associated type dahil) | Yapısal | Polimorfizm ve std entegrasyonu. |
| Generic'ler, `where` | Yapısal | İmzaların ayrılmaz parçası. |
| Açık lifetime'lar (`'a`, `'static`, `for<'a>`) | Yapısal | Kaynakta yazılı olanlar taşınır; çıkarılanlar yazılmaz. |
| Referanslar, sahiplik, `mut`, `move` | Yapısal | Temel değer semantiği. |
| `!` (never type, 1.100'de her konumda kararlı) | Yapısal | Artık sıradan bir tip konumu. |
| `type` takma adları | Yapısal | Yaygın ve basit. |
| `impl Trait`, `dyn Trait`, `use<..>` kesin yakalama | Yapısal | Modern API imzaları; `use<..>` 2024 edition sözdizimi. |
| Pattern'ler, `match` | Yapısal | ADT kontrol akışı. |
| `if let`, `let … else`, `if let … && …` zincirleri | Yapısal | 2024 edition'da standart erken dönüş kalıpları. |
| Döngüler, etiketli `break`/`continue` | Yapısal | Temel yineleme. |
| `Result`, `Option`, `?` | Yapısal | Standart hata yayılımı. |
| `const`, `static`, `const fn`, `const { }` blokları | Yapısal | Sabitler ve derleme zamanı ifadeleri. |
| Raw identifier'lar (`r#type`) | Yapısal | Token yazımı kayıpsız saklanır. |
| `async fn`, `async {}`, `.await` | Yapısal | Yalın sözdizimi, yaygın kullanım. |
| `unsafe` blok/fn/trait/impl | Opak | Bellek güvenliği invariant'ları doğrulanamaz. Bilinçli sınır: `itoa` gibi crate'lerin büyük kısmı opak kalır. |
| Raw pointer tipleri | Opak | `unsafe`/FFI sınırında. |
| `extern` blokları, `unsafe extern`, FFI | Opak | ABI hassas. |
| Öznitelikler (`#[cfg]`, `#[test]`, `#[derive]`, `#[unsafe(no_mangle)]` …) | Opak | Sabit makro/öznitelik politikası; yeni öğe eklerken öznitelik verilebilir (bkz. D). |
| Doc ve normal yorumlar | Opak (trivia) | Kayıpsız roundtrip; doc yorumu bütün blok olarak güncellenir. |
| `asm!`, `global_asm!` | Ret | Platforma özgü, v0.1'de doğrulanamaz. |
| `#![feature(...)]` ve tüm kararsız sözdizimi | Ret | v0.1 kararlı 1.100.1 ile sınırlı. |

Proje dosyaları:
- **`Cargo.toml`**: `toml_edit` ile kayıpsız ayrıştırılır. `[dependencies]`, `[dev-dependencies]` yapısal (aksiyon: `manage_dependency`); dosyanın geri kalanı kayıpsız opak.
- **`build.rs`**: normal Rust dosyası olarak ele alınır.
- **`tests/`, `examples/`, `benches/`**: dosya tablosunda ayrı kök olarak taşınır.
- **Proc-macro crate'leri** (`proc-macro = true`): v0.1'de içe aktarılır, ancak makro gövdesi sıradan Rust kodu olduğu için normal kurallar uygulanır; makronun *kullanım yerleri* opaktır.

---

## C. Makrolar

Varsayılan: makro çağrısı = makro yolu + değiştirilmemiş token ağacı, opak alt ağaç. `macro_rules!` tanımları, proc-macro'lar ve öznitelikler opak.

**Yarı opak std makroları** (argümanlar P-Rust ifadesi olarak ayrıştırılır; ayrıştırma başarısızsa otomatik tam opak, roundtrip korunur):

| Grup | Makrolar | Argüman biçimi |
|---|---|---|
| Biçimli çıktı | `format!`, `print!`, `println!`, `eprint!`, `eprintln!`, `format_args!` | `(fmt_lit, expr*, (ident = expr)*)` |
| Hedefli yazım | `write!`, `writeln!` | `(dst_expr, fmt_lit, expr*, (ident = expr)*)` |
| Panik / yer tutucu | `panic!`, `todo!`, `unimplemented!`, `unreachable!` | `()` veya `(fmt_lit, …)` |
| Doğrulama | `assert!`, `debug_assert!` | `(cond)` veya `(cond, fmt_lit, …)` |
| Eşitlik doğrulama | `assert_eq!`, `assert_ne!`, `debug_assert_eq!`, `debug_assert_ne!` | `(left, right)` veya `(left, right, fmt_lit, …)` |
| Hata ayıklama | `dbg!` | `(expr*)` |
| Vektör | `vec!` | `VecList(expr*)` veya `VecRepeat{elem, count}` |

Ayraç türü (`[]`, `()`, `{}`) ve ayırıcılar token düzeyinde korunur.

**Format string'ler:** opak literal + literal içindeki `{ident}` yakalamalarının sembol tablosuna bağlanması. `rename_symbol` bu yakalamaları da günceller.

**Opak kalan önemli örnekler:** `matches!` (pattern alır), `cfg!` (predicate DSL), `include_str!`/`include_bytes!`/`include!`/`env!`/`option_env!`/`concat!`, `thread_local!`, `bitflags!`, `json!`, `select!`, tüm `macro_rules!` ve proc-macro çağrıları.

**`#[derive(...)]`:** opak öznitelik; türetilen trait listesi rust-analyzer'dan okunup yan kanala yazılır.

**Makro açılımı** yalnız bilgi amaçlı (yan kanal); P-Rust'a yazılmaz.

**Terim notu:** Eski plandaki "makro sözlüğü" (D09, öğrenilen kısaltmalar) Rust makrolarıyla ilgisizdir. Karışıklığı önlemek için o kavram bundan sonra **"kısaltma sözlüğü"** diye anılır ve v0.1 kapsamında değildir.

---

## D. Düzenleme aksiyonları

Adresleme:
- `base_revision`: program revizyonu; eskiyse ret.
- `item_path`: `crate::<mod>::<Öğe>`; `impl` için `crate::<mod>::<impl [Trait for] Tip [#n]>::<metot>`; belirsizlikte `(file_id, item_ordinal)` zorunlu.
- `node_path` + `expected_hash`: öğe içi göreli yol (`body.stmt[2].expr.arm[0].body`) ve hedef düğümün kanonik özeti.

| Aksiyon | Parametreler | Açık ret durumları |
|---|---|---|
| `read_item` | `item_path`, `include_trivia` | Çözümlenemeyen/belirsiz yol. |
| `read_node` | `item_path`, `node_path` | Geçersiz yol. |
| `insert_item` | `base_revision`, `parent_path` (modül veya `impl`), `position`, `item_ast` (**öznitelikler dahil**, ör. `#[test]`) | Eski revizyon; ebeveyn yok; ad/imza çakışması; Ret yapı. |
| `replace_item` | `base_revision`, `item_path`, `expected_hash`, `new_item_ast` | Eski revizyon; hash uyuşmazlığı; ayrıştırılamayan veya Ret yapı. |
| `delete_item` | `base_revision`, `item_path`, `expected_hash` | Eski revizyon; hash uyuşmazlığı; hedef yok. Kalan referanslar aksiyonu değil sonraki `cargo check`'i başarısız kılar. |
| `edit_block` | `base_revision`, `item_path`, `node_path`, `expected_hash`, `op` (`insert_stmt`/`replace_stmt`/`delete_stmt`/`replace_expr`) | Opak alt ağaç içinde hedef; aralık dışı indeks; gramer dışı içerik. |
| `update_signature` | `base_revision`, `item_path`, `expected_hash`, isteğe bağlı `visibility`/`is_async`/`generics`/`params`/`return_type`/`where_clause` | Hedef fonksiyon değil; opak sınır ihlali (`unsafe fn`, `extern`); tekrarlı parametre adı. |
| `manage_use` | `base_revision`, `mod_path`, `op` (`add`/`remove`/`replace`) | Modül yok; kaldırılacak/değiştirilecek öğe yok; geçersiz `use_tree`. |
| `rename_symbol` | `base_revision`, `symbol_id`, `new_name` | Geçersiz tanımlayıcı/anahtar sözcük; gölgeleme veya çakışma; **sembolün herhangi bir kullanımı opak makro içinde veya etkin olmayan `#[cfg]` dalında ise ret** (sessiz kısmi güncelleme yok). |
| `replace_opaque` | `base_revision`, `item_path`, `node_path`, `expected_hash`, `raw_rust_tokens` | Hedef opak değil; dengeli token ağacı olarak ayrıştırılamıyor; Ret yapı. |
| `manage_dependency` | `base_revision`, `section` (`dependencies`/`dev-dependencies`), `op` (`add`/`remove`/`set_version`/`set_features`), `name`, `spec` | Geçersiz crate adı/sürüm; `Cargo.toml` biçim hatası. |
| `create_module_file` | `base_revision`, `parent_mod_path`, `name`, `items` | Modül zaten var; dosya yolu çakışması. (`mod name;` bildirimini ve yeni dosyayı birlikte oluşturur.) |

**Biçimlendirme kuralı (D13-K9):** Dokunulmayan bölgeler byte-byte aynı kalır. Yeni veya değiştirilmiş öğelerin trivia'sı deterministik dahili biçimlendiriciyle üretilir. Kabul ölçütü: düzenlenen öğe tek başına `rustfmt`'ten geçirildiğinde değişmemelidir.

**Çalışma zamanı kuralı (D13-K10):** rust-analyzer her token adımında değil, **her aksiyondan önce bir kez** sorgulanır. Kapsamdaki isimler ve beklenen tipler LLGuidance gramerine önceden enjekte edilir. `compute_mask` logit hesaplamasıyla paralel, arka planda çalışır.

---

## E. İkili kayıt düzeni (LEB128)

**Temel ilke (D13-K11): kayıpsız sözdizim ağacı (rowan green tree) olduğu gibi saklanır.** Her düğüm (tür + çocuklar) ve her token (tür + metin, trivia dahil) kaydedilir. Yapısal görünüm, sembol tablosu ve opaklık bu ağacın üzerine kurulan indekslerdir. Böylece byte eşitliği, ayrı bir yeniden kurma kuralına bağlı olmadan yapısal olarak garanti edilir. (Gemini taslağındaki "yalnız yapısal düğüm + trivia" düzeni parantez, sondaki virgül, `r#` ve literal yazımlarını kaybedebileceği için reddedildi.)

Tüm tamsayılar ULEB128 (gerekirse SLEB128).

1. **Başlık:** `magic = "PRUST01\0"`; `format_major/minor = 0/1`; `toolchain_fingerprint` (rustc + ra_ap sürümü); bölüm dizini: `(kind, flags, offset, len, sha256)`.
2. **`STRING_POOL`:** tekilleştirilmiş UTF-8 dizileri (token metinleri, tanımlayıcılar, literal yazımları, yollar).
3. **`FILE_TABLE`:** crate kökü, her dosyanın göreli yolu, edition'ı, kök düğüm kimliği; `Cargo.toml` girişi.
4. **`CST`:** pre-order düz dizi. Düğüm: `kind`, `child_count`. Token: `kind`, `text_str_id`. Trivia (boşluk, satır sonu, yorumlar) da token olarak yer alır.
5. **`STRUCT_INDEX`:** yapısal düğüm kimliği → CST konumu; `opaque` bayrağı ve opaklık türü (`MacroCall`, `MacroRules`, `Attribute`, `Unsafe`, `Extern`, `Union`, `RawPtr`); yarı opak makrolar için ayrıştırılmış argüman eşlemesi; format string yakalamaları.
6. **`SYMBOL_TABLE`:** `symbol_id`, ad, kanonik yol, tür (`Module`, `Fn`, `Struct`, `Enum`, `Trait`, `Impl`, `Local`, `Param`, `Const`, `Static`, `TypeAlias`), görünürlük, üst kapsam, tanım düğümü, kullanım listesi.
7. **`MANIFEST`:** `Cargo.toml`'un kayıpsız baytları + yapısal bağımlılık tablosu.
8. **`SEMANTIC_CACHE`** (kritik değil): çıkarılmış tipler, ömür özetleri, makro açılım önizlemesi, derive listeleri. Roundtrip buna bağlı değildir; sürüm uyuşmazsa yeniden üretilir.

Başlıktaki özetler bozuk veya yarım dosyaları reddeder.

---

## F. Test ve kabul ölçütleri

1. **Roundtrip:** desteklenen her dosya için `original == emit(decode(encode(import(original))))`, **%100 byte eşitliği** (yorum, boşluk, `CRLF`, literal yazımı dahil).
2. **Ret testleri:** `asm!` ve `#![feature]` içeren fixture'larda %100 açık hata kodu, sıfır sessiz bozulma.
3. **Test crate'leri** (MIT OR Apache-2.0; commit SHA test manifestinde sabitlenir): `itoa` (opak `unsafe`), `semver` (saf yapısal), `bitflags` (yoğun `macro_rules!`), `serde_json` (generic/trait/`?`, 2021 edition), `toml` (çok modüllü). Bunlarda `asm!` çıkarsa ilgili dosya kapsam dışı olarak raporlanır.
4. **Deterministik aksiyon paketi** (model yok): 12 aksiyon türü için en az 60 pozitif + 36 negatif senaryo. Pozitiflerde **düzenleme sonrası** `cargo check` ve ilgili `cargo test` geçer, düzenlenen öğe rustfmt kuralını sağlar. Negatiflerde %100 açık ret ve geri alma bütünlüğü.
5. **Codec sağlamlığı:** kesik dosya, bozuk özet, geçersiz LEB128/UTF-8, aşırı iç içelik fuzz girdilerinde sıfır panic.
6. **Eğitimsiz model baseline'ı** (gramer + kapsam maskesi + en fazla 3 `cargo check` onarım turu): 30–50 pilot görevde ön kayıtlı hedef **≥%80 `cargo check` geçişi**. Bu bir hedeftir, ölçülmüş sonuç değildir (**DOĞRULANMADI**). Ölçümde aynı görevlerde "düz Rust + yapısal aksiyon" ile karşılaştırma da raporlanır (D13-K7; bloke etmez).

Not: Değiştirilmemiş roundtrip sonrası `cargo test`, byte'lar aynı olduğu için ayrı bir kabul ölçütü sayılmaz; yalnız duman testi olarak çalıştırılır.

---

## G. Eğitim ve ödül hattı (v0.1 için bağlayıcı kurallar)

- Ortam: Google Colab, 40–48 GB VRAM. Sıra: LoRA SFT → GRPO + RLVR.
- Ödül kademeli: ayrıştırma/aksiyon geçerliliği → `cargo check` → `cargo test`. **Yalnız linter ödülü kullanılmaz** (reward hacking riski).
- Colab CPU darboğazına karşı: bağımlılıklar önceden derlenir, `--offline` ve ortak `target` dizini, küçük görev crate'leri, CPU üzerinde paralel değerlendirme havuzu; üretilen kod sandbox'ta çalışır; sık checkpoint (Drive).
- EGCA (yürütme izine dayalı kredi ataması) ve EAGLE-3 v0.1 kapsamında değildir; sonraki sürüm adaylarıdır.

# Rust ↔ P-Rust dönüştürücüsü — tam plan

CPU öncelikli ortak sıra: [CPU önce entegrasyon planı](../CPU-ONCE-PLANI.md).

Tarih: 2026-12-08. Durum: **AKTİF PLAN**. Bağlayıcı kararlar: [D13](../../decisions/D13-rust-tek-hedef.md), [D14](../../decisions/D14-donusturucu-kapsami.md). Kilitli biçim temeli: [P-Rust v0.1](../../spec/P-RUST-v0.1.md); bu planın genişletmeleri **P-Rust v0.2** olarak yazılır (DN-02).
Görev durumu: [gorevler.json](gorevler.json). Yürütme promptları: [prompts/donusturucu/](../../../prompts/donusturucu/).

Bu plan yalnız **dönüştürücüyü** kapsar: içe alma, paketleme, dışa çıkarma, yeniden içe alma, semantik isim katmanı ve bunların testleri. Model eğitimi ve düzenleme aksiyonlarının motoru ayrı kollardır. Test için gereken asgari düzenleme (alfa-yeniden adlandırma) bu plandadır.

---

## 0. "Eksiksiz" ne demek — ölçülebilir tanım

Dönüştürücü aşağıdaki dört özelliği sağladığında bitmiş sayılır. Her biri §9'daki testlerle kanıtlanır.

1. **Kayıpsızlık (mutlak):** Kapsamdaki her dosya ağacı `T` için `export(import(T)) == T`. Karşılaştırma, §3.4'te tanımlanan dosya ağacı eşitliğine göre yapılır: bayt içerik, göreli yol, dosya türü, çalıştırma biti ve symlink hedefi. İstisna yoktur. Bir dosya hiçbir yapısal seviyede kayıpsız temsil edilemiyorsa ham bayt olarak taşınır. Bu nedenle içe alma, okunabilir hiçbir girdide başarısız olmaz.
2. **Derinlik:** Her `.rs` dosyası, kayıpsızlığı *encode sırasında doğrulanmış* en derin seviyede saklanır. Hedef, stable Rust kaynaklarında CST seviyesinin ≥ %99,9 olmasıdır (§9.6). Daha sığ seviyeye düşen her dosya, nedeniyle raporlanır.
3. **Semantik kapsama:** Her tanımlayıcı geçişi ya bir sembole bağlanır ya da sınıflandırılmış bir "çözülemedi" nedeni taşır. Bağlama doğruluğu bağımsız kâhinlerle (oracle) ölçülür (§9.5).
4. **Kimlik kararlılığı ve yeniden içe alma:** `.rs` dosyaları dışarıda değiştirildikten sonra yeniden içe alma, sıfırdan içe almayla bayt düzeyinde aynı paketi üretir. Değişmeyen öğelerin sembol kimlikleri korunur (§6).

Ek özellikler:
- **Determinizm:** Aynı girdi ve aynı araç sürümü her zaman aynı paket baytlarını verir. Bu, macOS ve Linux'ta ve farklı iş parçacığı sayılarında da geçerlidir.
- **Sağlamlık:** Bozuk veya kötü niyetli paket girdilerinde çözücü sıfır panic verir.
- **Ölçek:** Projenin en büyük workspace'i (rust-lang/rust) Colab makinesinde tek seferde içe alınabilir. Süre ve bellek ölçülür ve raporlanır (§9.7).

---

## 1. Kavramlar

| Terim | Anlam |
|---|---|
| **Proje** | Bir kök dizin altındaki dosya ağacı. Genellikle bir Cargo paketi veya workspace'tir, ama Cargo olmayan dosyalar da projenin parçasıdır. |
| **Paket** (`.prust`) | Projenin tek dosyalık ikili temsili (P-Rust v0.2 konteyneri). |
| **Seviye** | Bir dosyanın paket içindeki temsil derinliği (§4). |
| **Kanonik ağaç** | Yol, tür, mod ve içerik dörtlüsünden oluşan, sıralı dosya ağacı modeli. Eşitlik bunun üzerinden tanımlanır. |
| **Sembol** | Tanımlanmış bir isim varlığı (§5). |
| **Geçiş** (occurrence) | Bir tanımlayıcı token'ının bir sembolle ilişkisi: tanım, okuma, yazma, çağrı… |
| **Revizyon** | Paketin içerik özetine dayalı sürüm kimliği. |
| **Kâhin** (oracle) | Dönüştürücüden bağımsız doğruluk kaynağı: orijinal baytlar, rustc, rustdoc JSON, bağımsız Python çözücü. |

---

## 2. Mimari

### 2.1 Crate yapısı

Yeni Cargo workspace'i depo kökünde **`prust/`** altında kurulur. Eski `language_core/` Python kodu yalnız referanstır ve dokunulmaz.

| Crate | Sorumluluk | Bağımlılık sınırı |
|---|---|---|
| `prust-format` | Konteyner: başlık, bölüm dizini, LEB128, string havuzu, özetler, okuma/yazma, sabit tür tablosu (`kinds.rs`), sürüm uyumluluğu | **`ra_ap_*` yok.** Saf, küçük, fuzz edilebilir. |
| `prust-tree` | Bellekteki kayıpsız ağaç modeli, yapısal indeks, opaklık sınıflandırması, düğüm yolları ve kanonik hash | `prust-format` |
| `prust-ra-adapter` | `ra_ap_syntax` ile ayrıştırma ve `SyntaxKind` → sabit tür eşlemesi; `ra_ap_load-cargo`/`hir`/`ide-db` ile semantik çıkarım. **`ra_ap_*` tipleri bu crate dışına sızmaz.** | `ra_ap_*` |
| `prust-lex` | Token seviyesi temsil ve yedek yol (`ra_ap_rustc_lexer`) | — |
| `prust-project` | Dosya ağacı yakalama ve geri yazma, metadata, Cargo modeli (`cargo_metadata`, `toml_edit`), dosyalar arası bağlantılar | `prust-format` |
| `prust-sema` | Sembol tablosu, kapsam ağacı, geçişler, cfg işaretleri, yedek sözdizimsel çözümleyici | `prust-tree`, `prust-ra-adapter` |
| `prust-ids` | Kararlı kimlikler, revizyonlar, yeniden içe almada eşleme | `prust-tree`, `prust-sema` |
| `prust-core` | İçe alma, dışa çıkarma ve yeniden içe alma hatları; seviye merdiveni; encode sırasında doğrulama | hepsi |
| `prust-cli` | `prust import / export / verify / reimport / inspect / diff / stats / rename-test` | `prust-core` |
| `prust-corpus` | Külliyat çalıştırıcı: parçalara bölme, devam ettirme, rapor toplama | `prust-core` |
| `reference/py-decoder/` | **Bağımsız** Python çözücü; yalnız spec'ten yazılır (clean room) | stdlib |

### 2.2 Veri akışı

```
İÇE ALMA
  dosya ağacı ──► prust-project (yürü, metadata, sınıflandır)
      ├─ .rs ────► seviye merdiveni: RA-CST → doğrula → [başarısız] token → doğrula → [başarısız] ham
      ├─ Cargo.toml ► toml_edit indeksi + kayıpsız bayt
      └─ diğer ───► ham blob (içerik adresli, tekilleştirilmiş)
  workspace ──► prust-sema (RA yükle → her NAME/NAME_REF sınıflandır → semboller/geçişler/kapsamlar)
  hepsi ──────► prust-ids (kararlı kimlikler) ──► prust-format (deterministik yaz) ──► .prust

DIŞA ÇIKARMA
  .prust ──► doğrula (özetler) ──► her dosyayı seviyesine göre üret ──► ağaca atomik yaz ──► ağaç özeti = başlıktaki özet

YENİDEN İÇE ALMA
  eski .prust + değişmiş ağaç ──► değişen dosyaları bul (içerik özeti)
      ──► yalnız onları yeniden ayrıştır ──► semantiği güncelle ──► kimlikleri eşle (§6)
      ──► yeni .prust (+ eski→yeni kimlik eşleme raporu)
  Değişmez kural: reimport(eski, T') ile import(T') aynı baytları üretir.
  Fark yalnız kimlik geçmişi yan kaydındadır.
```

### 2.3 Tasarım ilkeleri

- **Encode sırasında doğrulama:** Her dosya encode edildikten hemen sonra bellekte geri üretilip orijinalle karşılaştırılır. Eşit değilse bir alt seviyeye inilir. Kayıpsızlık testlere bırakılmaz, yapı gereği sağlanır.
- **Determinizm:** Hiçbir çıktı hash-map iterasyon sırasına bağlı olmaz. Yollar bayt sırasıyla sıralanır, kimlikler içerikten türetilir, paralel işler sırasıyla birleştirilir, zaman damgası yazılmaz.
- **Saflık:** `prust-format` ve `prust-tree` I/O yapmaz. Bu sayede fuzz ve property testleri kolaydır.
- **Sınır katmanı:** rust-analyzer sürümü değiştiğinde yalnız `prust-ra-adapter` ve sabit tür eşlemesi etkilenir.
- **Panic yok:** Kütüphane kodunda `unwrap`/`expect`/indeks panikleri yasaktır. Hatalar tiplidir ve bir kodla dönülür (§7.4).

---

## 3. P-Rust v0.2 konteyneri (DN-02 ile spec'e yazılır)

v0.1 §E korunur. Aşağıdakiler eklenir veya değişir.

### 3.1 Sabit tür tablosu
- P-Rust kendi tür numaralarını tanımlar: `prust_kind: u16`. `ra_ap_syntax::SyntaxKind` numaraları pakete **hiç yazılmaz**.
- Tablo `prust-format/src/kinds.rs` içinde ve spec ekinde yaşar. **Yalnız eklenebilir** (append-only): bir numara bir kez atandıktan sonra anlamı değişmez.
- rust-analyzer sürümü yükseldiğinde eşleme tablosu güncellenir. Yeni bir RA türü, yeni bir P-Rust numarası alır.
- `ERROR` (ayrıştırma hatası) ve `UNKNOWN_KIND` (eşlemesi olmayan tür) ayrı numaralardır. `UNKNOWN_KIND`, encode sırasında doğrulama başarısızlığı sayılmaz ama raporlanır.

### 3.2 Bölümler
| # | Bölüm | Not |
|---|---|---|
| 1 | `HEADER` | magic `PRUST02\0`, format sürümü, `toolchain_fingerprint` (rustc, `ra_ap`, kind tablosu sürümü), `tree_digest` (§3.4), bölüm dizini (tür, bayraklar, ofset, uzunluk, sha256) |
| 2 | `STRING_POOL` | Tekilleştirilmiş UTF-8 metinler. Ağır projeler için parçalara bölünebilir (shard indeksi). |
| 3 | `BLOB_STORE` | Ham baytlar: UTF-8 olmayan dosyalar, ikili varlıklar, L0 dosyalar. İçerik adreslidir (blake3/sha256) ve tekilleştirilir. Büyük blob parçalara bölünür. |
| 4 | `FILE_TABLE` | Her girdi: yol (**ham bayt**; UTF-8 olmayan yollar dahil), tür (dosya/dizin/symlink), mod bitleri, symlink hedefi (ham bayt), seviye (L0/L1/L2), edition, kök düğüm veya blob kimliği, içerik özeti. Boş dizinler de girdidir. |
| 5 | `CST` | v0.1 §E.4 gibi, dosya başına parça (chunk). Pre-order: düğüm = (`prust_kind`, `child_count`), token = (`prust_kind`, `str_id`). |
| 6 | `TOKENS` | L1 dosyalar: (`prust_kind`, `str_id`) dizisi. |
| 7 | `STRUCT_INDEX` | v0.1 §E.5. Opaklık türlerine eklenenler: `InlineAsm`, `NightlySyntax`, `ParseError`, `EditionLegacy`. |
| 8 | `PROJECT_MODEL` | Cargo workspace modeli: paketler, hedefler (lib/bin/test/bench/example/build.rs), edition'lar, özellikler, yol bağımlılıkları, dosya→crate/modül eşlemesi, dosyalar arası bağlantılar (`mod`, `#[path]`, `include!`, `include_str!`, `include_bytes!`, `#[doc = include_str!]`). |
| 9 | `MANIFEST` | v0.1 §E.7; workspace'teki **her** `Cargo.toml` için. `Cargo.lock`, `.cargo/config.toml` ve `rust-toolchain(.toml)` ham bayt olarak tutulur ve indekslenir. |
| 10 | `SYMBOL_TABLE` | §5 |
| 11 | `OCCURRENCES` | §5 |
| 12 | `SCOPES` | §5 |
| 13 | `SEMANTIC_CACHE` | Türler, imzalar, derive listeleri, makro açılım önizlemesi. Kritik değildir: yoksa veya sürümü uyuşmuyorsa yeniden üretilir. |
| 14 | `IMPORT_REPORT` | Seviye dağılımı, düşüş nedenleri, çözülemeyen geçiş nedenleri, araç sürümleri. Deterministiktir; süre bilgisi buraya değil yan rapora yazılır. |

### 3.3 Yakalama kapsamı ve hariç tutma
- Varsayılan olarak kök altındaki her şey yakalanır. **Varsayılan hariç tutulanlar:** `.git/` ve Cargo'nun `target/` dizinleri (workspace kökündeki `target/` ve `CARGO_TARGET_DIR` ile gösterilen dizin).
- Hariç tutma listesi başlığa yazılır. Liste değiştirilebilir ama paketin içinde her zaman açıkça kayıtlıdır.
- `.gitignore` varsayılan olarak **uygulanmaz**, çünkü proje "ne varsa"dır. İsteğe bağlı `--respect-gitignore` bayrağı sunulur.
- Hard link'ler ayrı dosya olarak, zaman damgaları ve sahiplik (uid/gid) bilgisi **taşınmaz**. Bu bilinçli bir sınırdır ve spec'e yazılır.
- Özel dosyalar (FIFO, soket, cihaz) içe almada raporlanır ve atlanır. Bu, kayıpsızlık istisnası olarak raporda açıkça görünür.

### 3.4 Ağaç eşitliği ve `tree_digest`
- Kanonik ağaç: girdiler yola göre bayt sırasıyla dizilir. Her girdi için (yol, tür, `mode & 0o111` çalıştırma biti, içerik özeti veya symlink hedefi) alınır.
- `tree_digest` bu dizinin sha256 özetidir. Export sonrası yeniden hesaplanır ve başlıktakiyle karşılaştırılır.
- Windows/macOS'ta büyük-küçük harf duyarsız dosya sistemlerinde çakışan yollar içe almada tespit edilir ve export'ta açık hata verir. Bu durum testlerde ayrıca ele alınır.

### 3.5 Sürümleme
- `format_major` değişirse eski okuyucu reddeder. `format_minor` değişirse bilinmeyen bölümler atlanır (bölüm bayrağı `critical=0` ise).
- Kind tablosu sürümü başlıktadır. Okuyucu daha yeni bir tabloyu tanımıyorsa ve dosyada bilinmeyen tür varsa reddeder.

---

## 4. Seviye merdiveni (kayıpsızlık güvencesi)

| Seviye | İçerik | Ne zaman |
|---|---|---|
| **L2 — CST** | Kayıpsız sözdizim ağacı (rowan); trivia, hata düğümleri ve makro token ağaçları dahil | Varsayılan. Dosyanın edition'ı ile RA ayrıştırır ve geri üretim baytı baytına eşit çıkar. |
| **L1 — Token** | `rustc_lexer` token dizisi (trivia dahil) | L2 doğrulaması başarısızsa: RA ayrıştırıcı hatası, aşırı iç içelik veya yığın taşması koruması devreye girdiyse |
| **L0 — Ham** | Baytlar olduğu gibi `BLOB_STORE`'da | UTF-8 değilse, lexer başarısızsa veya her iki doğrulama da başarısızsa |

Kurallar:
- Hatalı sözdizimi (ör. rustc `tests/ui`'daki kasıtlı hatalar) **L2'de kalabilir**. RA hata toleranslıdır ve `ERROR` düğümleriyle kayıpsızdır. Bu dosyalar `ParseError` opaklığıyla işaretlenir.
- Nightly sözdizimi: RA tanıyorsa yapısal olarak, tanımıyorsa `ERROR`/opak olarak L2'de taşınır.
- BOM (`\u{FEFF}`) ve shebang (`#!`) satırları CST'de ayrı token olarak tutulur. RA'nın bunları nasıl ele aldığı DN-20'de doğrulanır; gerekirse adaptörde önek token olarak işlenir.
- Derin iç içelik: ayrıştırma ayrı bir iş parçacığında, büyük yığınla yapılır. `prust-format` okuyucusu özyinelemesizdir (açık yığınla çalışır). İç içelik sınırı aşılırsa dosya L1'e iner ve nedeni raporlanır.
- Her düşüş `IMPORT_REPORT`'a şu bilgilerle yazılır: dosya, hedeflenen seviye, ulaşılan seviye, neden kodu ve minimal fark konumu.

---

## 5. Semantik katman — değişkenler ve tüm isimler

### 5.1 Sembol türleri (`SymbolKind`)
`Crate`, `ExternCrate`, `Module`, `Fn`, `Method`, `AssocFn`, `Struct`, `Union`, `Enum`, `Variant`, `Field` (adlı), `TupleField` (indeks), `Trait`, `TraitAlias`, `Impl`, `TypeAlias`, `AssocType`, `AssocConst`, `Const`, `Static`, `Local` (let/pattern binding, `@` binding dahil), `Param`, `SelfParam`, `ClosureParam`, `Label`, `Lifetime`, `TypeParam`, `ConstParam`, `MacroRules`, `ProcMacro` (bang/attr/derive), `BuiltinMacro`, `MacroMetavar` (`$x`), `BuiltinType`, `BuiltinAttr`, `ToolModule` (`rustfmt::`, `clippy::`), `DeriveHelper`, `ExternBlockItem`, `UseAlias` (`as`), `ExternalItem` (başka bir crate'teki öğe: crate adı + sürüm + kanonik yol).

### 5.2 Sembol kaydı
`symbol_id`, `kind`, ad (`str_id`), kanonik yol, tanım düğümü (dosya + CST konumu; dış öğeler için yok), üst kapsam, görünürlük, `cfg` durumu (aktif/pasif/bilinmiyor), bayraklar (`mut`, `ref`, `async`, `unsafe`, `const`), çözüm kaynağı (`RA` / `Syntactic` / `External`).

### 5.3 Geçiş kaydı (`OCCURRENCES`)
`token konumu (dosya, CST token sırası)`, `symbol_id` ya da `unresolved_reason`, rol (`Def`, `Read`, `Write`, `ReadWrite`, `Borrow`, `MutBorrow`, `Call`, `Import`, `ReExport`, `TypeRef`, `TraitRef`, `PatternBind`, `FieldInit`, `FieldShorthand`, `FormatCapture`, `IntraDocLink`, `MacroInput`), bağlam bayrakları (`in_macro_call`, `in_opaque`, `in_inactive_cfg`, `in_doc`).

`unresolved_reason` kodları: `OpaqueMacro`, `InactiveCfg`, `MissingDependency`, `ProcMacroDisabled`, `BuildScriptOutput` (OUT_DIR içeriği), `RaUnresolved`, `RaPanic`, `L1orL0File`, `Hygiene`, `GeneratedName` (`paste!`, `concat_idents!`).

### 5.4 Kapsam ağacı (`SCOPES`)
Crate → modül → öğe → blok → match kolu, closure ve `let` sonrası alt kapsamlar. Her kapsam, içinde tanımlı sembolleri ve gölgeleme zincirini (aynı adın önceki bağlaması) tutar. Bu yapı, modelin "kapsamdaki isimler" maskesinin (D13-K10) kaynağıdır.

### 5.5 Çıkarım yöntemi (birincil)
1. `ra_ap_load_cargo::load_workspace` ile workspace yüklenir. Ayarlar: `cargo_metadata` çevrimdışı; proc-macro sunucusu ve build script çalıştırma **yapılandırılabilir** (§10.4 güvenlik).
2. Her L2 dosyasında her `NAME`, `NAME_REF` ve `LIFETIME` token'ı `ide_db::defs::{NameClass, NameRefClass}::classify` ile `Definition`'a çözülür. `Definition` sembol kimliğine eşlenir.
3. Yerel değişkenler `hir::Local` ile tanımlanır. Kimlik: (sahip öğe kimliği, ad, aynı adın öğe içindeki sırası).
4. Format string yakalamaları için `ide_db::syntax_helpers::format_string`, intra-doc linkler için `ide_db::documentation` / `doc_links` kullanılır.
5. Rol (okuma/yazma vb.) `ide_db::search::ReferenceCategory` ve sözdizim bağlamından çıkarılır.
6. Türler `hir::Semantics::type_of_*` ile alınıp `SEMANTIC_CACHE`'e yazılır. Kayıt kapsamı: bağlama türleri ve imzalar; isteğe bağlı olarak ifade başına tür.
7. `ide::StaticIndex` (SCIP/LSIF dışa aktarımının kullandığı yapı) **çapraz kontrol** olarak çalıştırılır.

### 5.6 Cfg
- Varsayılan analiz yapılandırması: ana makine hedefi + varsayılan özellikler.
- Pasif `#[cfg]` dallarındaki isimler `InactiveCfg` olarak işaretlenir ve **yine de sözdizimsel çözümleyiciyle** yerel bağlamaya bağlanmaya çalışılır. Bu bağlama `Syntactic` kaynaklı sayılır.
- İsteğe bağlı çoklu yapılandırma: `--cfg-matrix` ile ek özellik ve hedef kombinasyonları analiz edilir, birleşim yazılır. Kombinasyon sayısı sınırlıdır; seçim `cargo hack --feature-powerset` mantığıyla yapılır.

### 5.7 Makrolar ve hijyen
- Opak makro çağrılarındaki token'lar `in_opaque` olarak işaretlenir. RA açılımından bağlantı bulunursa *bilgi amaçlı* `SEMANTIC_CACHE`'e yazılır, geçiş kaydına yazılmaz (D13-K3).
- Yarı opak std makrolarının argümanları normal geçiş olarak çözülür.
- `macro_rules!` gövdesindeki `$x` metadeğişkenleri `MacroMetavar` sembolüdür; tanım ve kullanım makro tanımı içinde bağlanır.

### 5.8 Çözülemeyen durumlarda yedek yollar
1. **RA workspace yüklenemezse** (bozuk manifest, eksik bağımlılık): tek dosya/tek crate modunda `ra_ap_hir` ile "detached file" analizi yapılır, dış bağımlılıklar `MissingDependency` olarak işaretlenir.
2. **RA panic verirse:** analiz crate başına izole edilir (`catch_unwind` + yeniden başlatma). Başarısız crate'in geçişleri `RaPanic` olarak işaretlenir ve hata minimal örnek olarak kaydedilir.
3. **Yedek sözdizimsel çözümleyici** (`prust-sema/syntactic`): yerel değişken, parametre, etiket, lifetime, generic parametre ve aynı dosyadaki öğeler için Rust kapsam kurallarına göre bağlama. Her zaman çalışır; RA sonuçlarıyla karşılaştırılarak kendisi de test edilir.
4. **SCIP yolu:** `rust-analyzer scip` ikili dosyası çalıştırılıp `scip` crate'iyle okunur. RA kütüphane API'si bir sürümde kırılırsa geçici birincil yol olur.

---

## 6. Kararlı kimlikler ve yeniden içe alma

### 6.1 Kimlik şeması
- **Öğe sembolleri:** `blake3(crate_key ‖ kanonik_yol ‖ ad_alanı ‖ ayırıcı)` değerinin ilk 64 biti. `crate_key` = paket adı + hedef türü. Ayırıcı, aynı yolda birden çok öğe olduğunda (ör. birden çok `impl` bloğu) kaynak sırasıdır.
- **`impl` blokları:** `impl [Trait for] Tip` metni normalize edilerek yola katılır. Aynı imzalı bloklar için `#n` eklenir (v0.1 §D adreslemesiyle aynı).
- **Yerel semboller:** (sahip öğe kimliği, ad, aynı adın sahip öğe içindeki tanım sırası).
- **Düğüm kimlikleri:** (dosya kimliği, öğe kimliği, öğe içi göreli yol). Göreli yol ile v0.1'deki `node_path` aynıdır.
- **Revizyon:** `tree_digest` + araç parmak izi.

### 6.2 Yeniden içe alma algoritması
1. Değişen, eklenen, silinen ve taşınan dosyalar içerik özetiyle bulunur. Taşıma tespiti: aynı özet, farklı yol.
2. Yalnız değişen dosyalar yeniden ayrıştırılır. Semantik katman, etkilenen crate'ler için RA'nın artımlı veritabanıyla güncellenir.
3. Kimlikler §6.1'e göre yeniden hesaplanır. Yol tabanlı oldukları için değişmeyen öğeler aynı kimliği alır.
4. Eski→yeni eşleme raporu (yan kayıt) üretilir: korunan, yeni, silinen ve "muhtemelen yeniden adlandırılmış" kimlikler. Yeniden adlandırma tahmini GumTree tarzı ağaç eşleme ve gövde hash benzerliğiyle yapılır. Bu yalnız rapordur, kimliği değiştirmez.
5. **Değişmez:** çıktı paketi, aynı ağacın sıfırdan içe alınmasıyla bayt düzeyinde aynıdır.

### 6.3 Yedek yollar
- Yol tabanlı kimlikler modül taşımada kırılırsa ve bu kabul edilemez bulunursa (DN-50 ölçümü): kimliğe içerik özeti eklenir ve taşıma eşlemesi rapora yazılır.
- Artımlı RA güncellemesi tutarsız sonuç verirse: etkilenen crate'ler sıfırdan analiz edilir. Değişmez §6.2.5 bunu yakalar.

---

## 7. İçe alma, dışa çıkarma ve doğrulama ayrıntıları

### 7.1 İçe alma adımları
1. Kök doğrulama; hariç tutma listesi.
2. Ağacı yürüme (`walkdir`, symlink'leri **izlemeden**). Her girdi için `lstat` ve ham yol baytları alınır.
3. Dosya sınıflandırma:
   - `.rs` → merdiven,
   - `Cargo.toml` → manifest,
   - `Cargo.lock` / `.cargo/config*` / `rust-toolchain*` → ham + indeks,
   - diğer → ham.
4. Workspace keşfi: `cargo metadata --offline --no-deps`. Başarısız olursa manifestler doğrudan `toml_edit` ile ayrıştırılır. Edition belirleme sırası: paket edition'ı → workspace mirası → 2015 varsayılanı.
5. Dosyalar arası bağlantılar: `mod` çözümleme (`foo.rs`, `foo/mod.rs`, `#[path]`, `cfg_attr(path)`), `include!` ailesi. Hedef yoksa bağlantı `missing` olarak işaretlenir.
6. Paralel ayrıştırma (`rayon`) + encode sırasında doğrulama.
7. Semantik katman (§5). `--no-sema` ile atlanabilir; roundtrip buna bağlı değildir.
8. Kimlikler, ardından deterministik yazım, ardından `tree_digest`.

### 7.2 Dışa çıkarma
- Hedef dizin boş olmalıdır ya da `--force` ile mevcut ağaç önce kanonik ağaçla karşılaştırılır.
- Önce geçici bir dizine yazılır, sonra yeniden adlandırılır (atomik). Mod bitleri ve symlink'ler uygulanır.
- Sonunda `tree_digest` yeniden hesaplanır. Uyuşmazlık sıfır olmayan çıkış koduyla hata verir.

### 7.3 `prust verify`
Paket bütünlüğü (özetler), her dosyanın geri üretimi ve `tree_digest` kontrol edilir. Kaynak ağaç verilirse ağaç eşitliği de kontrol edilir. Rapor JSON'dur.

### 7.4 Hata kodları
`E_IO_*`, `E_FORMAT_*` (magic, sürüm, özet, LEB128, UTF-8, sınır aşımı), `E_PROJECT_*` (yol çakışması, özel dosya), `E_EXPORT_*`. Uyarılar: `W_LEVEL_DOWNGRADE_*`, `W_SEMA_*`.

---

## 8. Mevcut kütüphaneler ve araçlar

Sürümler DN-01'de seçilir ve `Cargo.lock` ile spec'e yazılır. Tablodaki hiçbir sürüm numarası bu belge için doğrulanmış değildir.

### 8.1 Sözdizimi
| Araç | Kullanım | Not / risk |
|---|---|---|
| `ra_ap_syntax`, `ra_ap_parser`, `ra_ap_edition` | **Birincil** L2 ayrıştırıcı; kayıpsız rowan ağacı, hata toleransı, edition farkındalığı | Haftalık sürüm. `=0.0.N` ile sabitlenir ve adaptör arkasında tutulur. |
| `ra_ap_rustc_lexer` (veya `rustc-ap-rustc_lexer`) | L1 token seviyesi | Yalnız sözcük düzeyi; çok sağlam. |
| `tree-sitter` + `tree-sitter-rust` | **Alternatif L2 / çapraz kontrol**: bayt aralıklarıyla kayıpsız CST | RA bir yapı sınıfında sistematik başarısız olursa devreye girer. Dilbilgisi RA'dan farklıdır, ayrı bir kind tablosu gerekir. |
| `syn` + `proc-macro2` | **Kayıpsız temsil için kullanılmaz.** Yarı opak makro argümanlarının "Rust ifadesi mi" doğrulamasında ikincil kontrol. | Yorum ve biçim kaybeder. |
| `rustc_parse` (`rustc_private`, nightly) | Yalnız **kâhin**: rustc'nin kabul ettiği/reddettiği sözdizimini RA ile karşılaştırmak | Nightly ve kararsız; ürün koduna girmez. |
| `rustfmt` | Düzenlenen öğe kabul kuralı (K9) ve test | — |

### 8.2 Semantik
| Araç | Kullanım |
|---|---|
| `ra_ap_load-cargo`, `ra_ap_project_model`, `ra_ap_vfs`, `ra_ap_paths`, `ra_ap_cfg` | Workspace yükleme |
| `ra_ap_hir`, `ra_ap_ide_db` (`defs::NameClass/NameRefClass`, `search`), `ra_ap_ide` (`StaticIndex`, `find_all_refs`, `rename`) | Birincil çözümleme |
| `rust-analyzer scip` + `scip` crate | Yedek ve çapraz kontrol |
| `rustdoc --output-format json` + `rustdoc-types` | Öğe düzeyi kâhin: herkese açık öğe yolları ve kimlikler |
| `rustc_private` sürücüsü (`rustc_interface`, `rustc_hir`, `rustc_resolve` çıktıları) | Tanım→kullanım kâhini (örneklem üzerinde) |
| `rust-analyzer analysis-stats` | Büyük projelerde RA bellek ve süre ön ölçümü |

### 8.3 Proje ve dosya sistemi
`cargo_metadata`, `guppy` (workspace grafiği, isteğe bağlı), `toml_edit`, `cargo-util-schemas`, `walkdir` (veya `ignore`, `--respect-gitignore` için), `std::os::unix::fs` (mod, symlink), `os_str_bytes`/`OsStrExt` (ham yol baytları; **`camino` kullanılmaz**, çünkü yalnız UTF-8 yol kabul eder), `tempfile`, `fs-err`.

### 8.4 Biçim ve performans
`leb128` veya elle yazılmış LEB128 (küçük ve fuzz edilir), `sha2`, `blake3`, `memmap2` (büyük paket okuma), `rayon`, `bytes`; isteğe bağlı `zstd` (bölüm sıkıştırma; deterministik olması için seviye ve sürüm sabitlenir). Alternatif konteynerler (`rkyv`, `postcard`, `capnp`) yalnız §11'deki performans yedeği olarak değerlendirilir.

### 8.5 Fark ve eşleme
`similar` / `imara-diff` (metin farkı, raporlar), GumTree algoritması (yeniden adlandırma tahmini; `difftastic` ve `diffsitter` fikir kaynağı), Merkle ağaç hash'i.

### 8.6 Test
`proptest`, `arbitrary`, `cargo-fuzz` (libFuzzer), `afl.rs` (alternatif fuzzer), `insta` (snapshot), `snapbox`/`trycmd` (CLI), `cargo-nextest`, `cargo-llvm-cov` (kapsama), `cargo-mutants` (mutasyon testi: testlerimiz gerçekten hata yakalıyor mu), `criterion` (benchmark), `dhat`/`heaptrack` (bellek).

### 8.7 Külliyat ve ekosistem ölçeği
- crates.io veritabanı dökümü (`https://static.crates.io/db-dump.tar.gz`), `crates.io-index` (sparse) + `crates-index` / `tame-index` crate'leri.
- `.crate` indirme: `https://static.crates.io/crates/{ad}/{ad}-{sürüm}.crate` (sha256'sı indekste kayıtlı).
- **crater** ve **rustwide**: rust-lang'in tüm ekosistemi deneme altyapısı. Sandbox'lı derleme ve toplu çalıştırma için örnek alınır veya doğrudan kullanılır.
- Bağımlılıklar için `cargo fetch` / `cargo vendor`; derleme önbelleği için `sccache`.
- Uç durum kaynakları: `rust-lang/rust` (`tests/ui`, `library/`, `compiler/`), rust-analyzer'ın `test_data`, `tree-sitter-rust` korpusu, rustfmt'nin `tests/` dizini.

---

## 9. Test planı

Her test seviyesinin bir **kâhini** vardır. Dönüştürücünün kendi çıktısı hiçbir zaman tek doğruluk kaynağı olmaz.

### 9.1 T0 — Birim ve property testleri
- LEB128 encode/decode: tüm `u64` kenar değerleri ve proptest ile rastgele değerler; aşırı uzun ve aşırı büyük kodlamalar reddedilir.
- String havuzu, blob deposu, bölüm dizini, özetler.
- Kind tablosu: RA'nın her `SyntaxKind` değeri eşlenmiş mi (derleme zamanı kontrolü + test).
- Ağaç yürüyücüsü, mod bitleri, symlink'ler, ham yollar.
- **Mutasyon testi:** `prust-format` ve `prust-tree` için `cargo-mutants` hayatta kalan mutant oranı ≤ %5.

### 9.2 T1 — Altın vektörler (elle sabitlenmiş)
- Spec'teki her bölüm ve kayıt türü için **en az bir** elle hesaplanmış hex dökümü: boş proje, tek boş `.rs`, `fn main(){}`, yorum içeren dosya, CRLF, BOM, ham dosya, symlink, boş dizin, UTF-8 olmayan yol.
- Vektörler spec ekinde yer alır ve **iki bağımsız uygulamayla** doğrulanır: Rust kodlayıcı ve clean-room Python çözücü (DN-11).
- Python çözücü her T3 paketini de çözüp `tree_digest`'i bağımsız hesaplar.

### 9.3 T2 — Uç durum fixture kataloğu (≥ 400 fixture)
Bağımsız test ajanı yazar (DN-23). Her fixture'ın beklentisi (seviye, opaklık sınıfı, beklenen semboller/geçişler) elle yazılır. Kategoriler:

- **Bayt/kodlama:** boş dosya, yalnız boşluk, BOM, shebang, `#![...]` ile shebang ayrımı, CRLF / LF / tek başına CR / karışık, son satır sonu yok, sekmeler, NUL içeren dosya (ham), geçersiz UTF-8 (`.rs` uzantılı), 10 MB üretilmiş tablo dosyası.
- **Unicode tanımlayıcılar:** Türkçe (`ğüşıöçİ`), Çince, Arapça (RTL), birleştirici işaretler, NFC/NFD farkı, karışık betikler (confusable), emoji içeren string ve yorumlar.
- **Literaller:** ham string `r#"…"#` (çoklu `#`), byte string, C string `c"…"`, char kaçışları, sayılarda sonek ve alt çizgi, hex/oct/bin, `1.`, `1e10f32`, tuple indeksi `x.0.1`, rezerve önekler (2021+), `gen` (2024), ham lifetime `'r#a`.
- **Yorumlar:** iç içe blok yorumlar, `//!`, `/*! */`, `///`, `/** */`, `#[doc = "…"]`, `#[doc = include_str!(…)]`.
- **Edition'lar:** 2015 (`async`/`dyn`/`try` tanımlayıcı olarak, çıplak trait objeleri, `try!`), 2018, 2021, 2024. Aynı dosyanın edition'a göre farklı ayrıştırılması.
- **Öğeler:** hepsi (B tablosu), GAT, HRTB, const generic ifadeleri `{N + 1}`, `impl Trait` her konumda, `use<..>`, async closure, let zincirleri, let-else, etiketli blok `break`, inline const, `!` tipi.
- **Makrolar:** tüm `macro_rules!` fragman türleri, tekrarlar, iç içe makrolar, ayraç türleri, yarı opak std makroları ve onların başarısız ayrıştırma örnekleri, proc-macro bang/attr/derive kullanımı, `cfg_attr`, `#[path]`, `include!`.
- **Opak:** `unsafe` her biçimde, `union`, raw pointer, `extern`/`unsafe extern`, `asm!`, `global_asm!`, `naked_asm!`, `#![feature(...)]` + nightly sözdizimi (try blokları, `yield`, box pattern, `decl_macro`).
- **Hatalı kod:** kapanmamış parantez, eksik `;`, yarıda kesilmiş dosya, rustc `tests/ui` tarzı kasıtlı hatalar.
- **Derinlik ve boyut:** 10 000 seviye iç içe ifade, 100 000 öğeli dizi, tek satırda 1 MB.
- **Proje:** workspace (virtual manifest, `workspace = true` mirası, `exclude`, iç içe üye olmayan crate), yol bağımlılıkları, `[patch]`, `build.rs`, `OUT_DIR` + `include!(concat!(env!("OUT_DIR"),…))`, `tests/`, `examples/`, `benches/`, `autobins = false`, `src/bin/*.rs`, `include_str!`/`include_bytes!` ile okunan dosyalar, ikili varlıklar (png), boş dizinler, çalıştırılabilir betikler, symlink (dosya, dizin, kırık, döngü), UTF-8 olmayan dosya adı, büyük-küçük harf çakışması, `.cargo/config.toml`, `rust-toolchain.toml`, vendor dizini.
- **Semantik:** gölgeleme zincirleri, aynı adlı yerel ve öğe, glob import çakışması, `pub use` yeniden ihracı, trait metot çözümü, ilişkili tür/const, `Self`, closure yakalama, format yakalaması `{x}`, intra-doc link, makro metadeğişkeni, hijyen (makro içinde tanımlanan `let`), etiketler ve lifetime'lar, `cfg` ile iki tanım.

### 9.4 T3 — Roundtrip külliyat kampanyası (Colab)
| Katman | İçerik | Ölçüt |
|---|---|---|
| K-a | T2 fixture'ları | %100 ağaç eşitliği; beklenen seviye ve opaklık %100 |
| K-b | crates.io'daki **her crate'in en son sürümü** (yank edilmemiş). Sayı çalışma gününde db dump'tan alınır ve kayda yazılır. | %100 ağaç eşitliği; L2 oranı raporlanır (§9.6); Python çözücüyle bağımsız digest %100 |
| K-c | Büyük workspace'ler, commit SHA'ları sabitlenmiş: `rust-lang/rust` (tamamı, `tests/ui` dahil), `rust-lang/rust-analyzer`, `rust-lang/cargo`, `tokio`, `bevy`, `servo`, `deno`, `zed`, `polars`, `wasmtime` | %100 ağaç eşitliği; süre ve tepe bellek |
| K-d | Tarihsel sürümler: en çok indirilen 1000 crate'in tüm sürümleri | %100 ağaç eşitliği (edition ve eski sözdizimi çeşitliliği için) |

Her katmanda, encode sırasında doğrulamadan **bağımsız** olarak dışa çıkarılıp diskteki dosyalarla karşılaştırma da yapılır.

### 9.5 T4 — Semantik doğruluk
| Test | Kâhin | Ön kayıtlı hedef |
|---|---|---|
| Beklenen sembol/geçiş fixture'ları (T2 semantik kategorisi) | Elle yazılmış beklenti | %100 |
| **Alfa-yeniden adlandırma değişmezi:** her sembolü (yerel, alan, fonksiyon…) P-Rust üzerinden yeni, çakışmayan bir ada çevir → dışa çıkar → `cargo check` + `cargo test` → eski ada geri çevir → bayt eşitliği | Derleyici + orijinal baytlar | İzin verilen yeniden adlandırmaların ≥ %99,5'i geçer. Reddedilenler (opak, pasif cfg, makro) nedenleriyle sayılır. |
| Tanım→kullanım karşılaştırması | `rustc_private` sürücüsü (örneklem: K-b'den 2 000 crate + K-c'nin tamamı) | Kâhinin çözdüğü geçişlerde uyum ≥ %99,5; her uyuşmazlık sınıflandırılır |
| Öğe yolları | rustdoc JSON | Herkese açık öğelerde %100 yol eşleşmesi |
| RA kütüphane yolu ↔ `StaticIndex` / SCIP çapraz kontrolü | — | Fark sıfır; farklar hata kaydı açar |
| Sözdizimsel yedek çözümleyici ↔ RA (yerel değişkenler) | RA | ≥ %99 uyum |
| Kapsama | — | Ön kayıtlı hedef: L2 dosyalarındaki tanımlayıcı geçişlerinin ≥ %98'i çözülür. Kalanlar nedenlere göre raporlanır. |

Alfa-yeniden adlandırma testi, dış kodu derlemeyi gerektirir. Bu nedenle bağımlılıkları önceden çekilmiş ve sandbox'lı bir alt kümede yapılır: K-b'den derlenebilir 5 000 crate örneklemi ve K-c'nin derlenebilir olanları.

### 9.6 T5 — Seviye dağılımı
- K-b ve K-c'deki **stable** (nightly özelliği olmayan) `.rs` dosyalarında L2 oranı ≥ %99,9.
- Tüm külliyatta L0 ve L1'e düşen her dosya için neden kodu kaydedilir. Hiçbir düşüş "bilinmeyen neden" olarak kalmaz.
- rustc `tests/ui` ayrıca raporlanır (kasıtlı hatalı kod içerir).

### 9.7 T6 — Performans ve ölçek
- İş hacmi (sözdizimsel içe alma, MB/s, çekirdek başına) ve semantik içe alma süresi; K-c'nin her projesi için tepe RSS.
- Paket boyutu / kaynak boyutu oranı (sıkıştırmalı ve sıkıştırmasız).
- Hedefler DN-64 başında ilk ölçümle **ön kayda alınır**. Aşılamazsa §11 yedekleri devreye girer.
- Determinizm: K-c projeleri macOS (yerel) ve Linux'ta (Colab), 1 ve N iş parçacığıyla içe alınır. Paket baytları özdeş olmalıdır. §5.6 ana makine hedefi varsayımı ile bu koşulun ilişkisi açık bir DN-02 spec sorusudur. DN-65 aynı analiz hedefi ve seçeneklerini kaydeder, karşılaştırılan paket sözleşmesini açıkça belirtir. Çözüm DN-02 incelemesinde tanımlanır.

### 9.8 T7 — Yeniden içe alma ve kimlik kararlılığı
- **Git geçmişi tekrarı:** K-c'den 5 proje ve K-b'den git deposu olan 200 crate. Son 500 commit sırayla `reimport` edilir (küçük projelerde tüm geçmiş). Her adımda:
  - (a) `reimport` çıktısı ile sıfırdan `import` çıktısı bayt eşitliği: %100;
  - (b) commit'te dokunulmayan dosyalardaki tüm sembol kimlikleri korunur: %100;
  - (c) değişen dosyalarda değişmeyen öğelerin kimlikleri korunur: ≥ %99, istisnalar sınıflandırılır.
- **Sentetik mutasyonlar:** öğe ekle/sil/taşı, dosya ekle/sil/yeniden adlandır, modül taşı, yeniden adlandırma, yorum değişikliği, biçimlendirme (`cargo fmt`) — her biri fixture olarak.

### 9.9 T8 — Codec sağlamlığı (fuzz)
- `cargo-fuzz` hedefleri: `decode_package`, `decode_section_*`, `leb128`, `verify`, `import_single_file` (rastgele bayt → merdiven → roundtrip eşitliği).
- Tohum külliyatı: T1 vektörleri ve küçük gerçek paketler.
- Ölçüt: Colab'da her hedef için ≥ 24 CPU-saat, sıfır panic, sıfır roundtrip eşitsizliği. Bulunan her çökme minimal fixture'a dönüştürülür.

### 9.10 T9 — CLI ve uçtan uca
`snapbox` ile her alt komut: başarı, hata kodları, JSON rapor şeması. Uçtan uca akış: içe al → düzenleme (alfa-yeniden adlandırma) → dışa çıkar → `cargo test` → `.rs` dosyasını dışarıdan değiştir → `reimport` → eşitlik.

### 9.11 Kanıt ve raporlama
- Her kampanya `docs/evidence/donusturucu/<tarih>-<kampanya>/` altına yazılır:
  - `manifest.json`: külliyat listesi; crate adı, sürüm ve sha256 (kaynak kodun kendisi değil),
  - `summary.json`,
  - `failures.jsonl`,
  - araç sürümleri,
  - makine bilgisi.
- Ham külliyat ve paketler Git'e girmez (AGENTS.md). Büyükler için sürüm + checksum manifesti tutulur.
- Çalıştırılmamış test "geçti" sayılmaz. Kısmi kampanya, kapsamıyla birlikte "kısmi" olarak raporlanır.

---

## 10. Colab test makinesi işletimi

### 10.1 Çalışma zamanı seçimi (yürütücü karar verir ve kaydeder)
- Dönüştürücü testleri **GPU gerektirmez**. Varsayılan öneri: mevcut en yüksek RAM'li **CPU** çalışma zamanı ve en büyük disk.
- rust-lang/rust semantik analizi RA ile onlarca GB RAM isteyebilir. DN-60'ta `analysis-stats` ile ölçülür.
- GPU çalışma zamanı yalnız daha fazla RAM/CPU sunuyorsa seçilir; seçim gerekçesi kayda yazılır.

### 10.2 Aktarım yolları (yürütücü seçer, uçtan uca test eder)
| Yol | Nasıl | Artı / eksi |
|---|---|---|
| **A (önerilen): public repo'dan klon + Colab'da derleme** | `git clone https://github.com/caglarkc/ai-native-language` + `rustup` ile 1.100.1 kurulumu | Sır gerekmez. Derleme süresi uzun ama önbelleklenebilir. |
| **B: GitHub Actions'ta derlenmiş Linux ikilisi** | CI, `x86_64-unknown-linux-gnu` için `prust` ikilisini artefakt veya pre-release olarak yayımlar; Colab public URL'den indirir ve sha256'yı doğrular | Hızlı başlangıç. Release adımı PR akışıyla eklenmelidir. |
| **C: Google Drive bağlama** | Külliyat ara sonuçları, checkpoint'ler ve rapor dönüşü için | Drive bağlama OAuth onayını **kullanıcı** verir. Ajan kimlik bilgisi girmez. |
| **Sonuç dönüşü** | Özet JSON ve raporlar Drive'a yazılır veya tarayıcıdan indirilip yerel depoya PR ile eklenir. Colab'dan Git'e push yapılmaz (token gerekirdi). | — |

Seçilen yol, **duman testi** ile kanıtlanır: bilinen bir fixture paketi Colab'da içe alınır, `tree_digest` yerel değerle karşılaştırılır, sonuç geri getirilir ve yerelde doğrulanır.

### 10.3 Uzun kampanyalar
- `prust-corpus` işi parçalara (shard) böler, örneğin 500 crate'lik parçalar. Her parçanın sonucu Drive'a yazılır ve **devam ettirilebilir**: tamamlanan parçalar atlanır.
- Disk yönetimi: crate indir → işle → sil (akış halinde). Ham külliyat tutulmaz, yalnız manifest ve sonuç tutulur.
- Oturum düştüğünde kaldığı parçadan devam edilir. Her parçanın girdi listesi ve araç sürümü sabittir.

### 10.4 Güvenlik
- Külliyattaki `build.rs` ve proc-macro'lar **güvenilmeyen koddur**. Bunlar yerel Mac'te **asla** çalıştırılmaz.
- Colab'da varsayılan olarak semantik analiz `build.rs` ve proc-macro çalıştırmadan yapılır. Bu yolla çözülemeyen geçişler `ProcMacroDisabled` / `BuildScriptOutput` olarak raporlanır.
- Derleme gerektiren testler (T4 alfa-yeniden adlandırma) için mümkünse sandbox kullanılır: rustwide/Docker yoksa en azından ayrı kullanıcı, ağ kapalı (`--offline`) ve süre sınırı. Kullanılan yalıtım düzeyi kayda yazılır.
- Ajan Google, GitHub veya başka bir giriş için şifre ya da token girmez. Oturum açma ve OAuth onayı kullanıcıdan istenir.

---

## 11. Başarısızlık durumunda alternatif yollar

| Risk / başarısızlık | Belirti | Plan B | Plan C |
|---|---|---|---|
| RA belirli bir yapıyı kayıpsız tutmuyor | L2 doğrulama düşüşleri bir sınıfta yoğunlaşıyor | Adaptörde ön/son işlem (BOM, shebang, CR); RA'ya hata raporu | O sınıf için tree-sitter-rust L2 yolu (ayrı kind ad alanı) |
| RA ayrıştırıcısında yığın taşması | Çok derin dosyalarda çökme | Büyük yığınlı iş parçacığı | L1'e düşme (zaten tanımlı) |
| `ra_ap_*` API değişimi sürüm yükseltmeyi kırıyor | Derleme hatası | Sürüm sabit kalır; yükseltme ayrı PR ile yapılır | SCIP CLI yolu (§5.8.4) |
| RA semantik bellek tüketimi büyük workspace'te makineyi aşıyor | OOM | Crate başına yükleme, LRU kapasitesi, proc-macro/build script kapalı, `cargo check` kapalı | Bağımlılık sırasıyla parçalı analiz + dış sembol bağlantılarıyla birleştirme |
| RA çözümleme doğruluğu kâhinle uyuşmuyor | T4 uyum hedef altı | Uyuşmazlık sınıflarına göre adaptör düzeltmeleri; yedek çözümleyici | Kâhinin sonucu `SEMANTIC_CACHE`'e "doğrulanmış" bayrağıyla yazılır (yalnız analiz modu) |
| Yol tabanlı kimlikler taşımada kırılıyor | T7(c) hedef altı | İçerik özeti + taşıma eşlemesi | GumTree eşlemesiyle kimlik devri (rapor değil kimlik) — spec değişikliği gerekir |
| Paket boyutu veya hız hedef dışı | T6 | String havuzu parçalama, `zstd` bölüm sıkıştırma, `memmap2` | Bölümleri `rkyv`/`postcard` ile serileştirme (yalnız ölçüm sonrası, D-kaydıyla) |
| Determinizm kırılıyor | T6 bayt farkı | Kaynağı bul: sıralama, paralel birleştirme, platform yol farkları | — (kabul edilemez, düzeltilene kadar engeller) |
| Colab oturum ve disk sınırları | Kampanya bitmiyor | Daha küçük parçalar, akış, Drive checkpoint | Kullanıcıdan daha büyük çalışma zamanı istemek (ücretli olabilir; kararı kullanıcı verir) |
| Python referans çözücü ile Rust uyuşmuyor | T1/T3 digest farkı | Spec belirsizliği mi, uygulama hatası mı? Spec düzeltmesi v0.2.x ile yapılır | — |
| Fuzz sürekli yeni çökme buluyor | T8 | Her çökme → fixture → düzeltme döngüsü | Çözücü yalnız güvenli alt kümeyle sınırlanır (sınır değerleri düşürülür) |
| UTF-8 olmayan yollar veya büyük-küçük harf çakışması bir platformda yazılamıyor | Export hatası | Açık hata + raporlama (spec sınırı) | — |

Bir yedek yol devreye girdiğinde bir karar kaydı (`docs/decisions/D14-x` veya spec v0.2.x notu) yazılır. Yedeğe geçmek sessizce yapılmaz.

---

## 12. Aşamalar ve görevler

Ayrıntılı görev listesi, bağımlılıklar ve kabul ölçütleri: [gorevler.json](gorevler.json). Özet:

| Aşama | Görevler | Çıkış koşulu |
|---|---|---|
| **M0 Hazırlık** | DN-00 ortam + iskelet + CI · DN-01 sürüm keşfi + fizibilite denemesi · DN-02 spec v0.2 | Spec v0.2 incelendi ve merge edildi; CI yeşil; RA ile ilk 1 000 dosya fizibilite raporu |
| **M1 Biçim çekirdeği** | DN-10 `prust-format` · DN-11 Python referans çözücü + altın vektörler · DN-12 codec fuzz | T0 + T1 yeşil; fuzz 1 CPU-saat temiz (yerel) |
| **M2 Sözdizimi** | DN-20 RA adaptörü + kind tablosu · DN-21 merdiven + doğrulama · DN-22 yapısal indeks + opaklık · DN-23 fixture kataloğu | T2 sözdizimsel kategorilerde %100 |
| **M3 Proje** | DN-30 ağaç yakalama · DN-31 Cargo modeli + bağlantılar · DN-32 export · DN-33 CLI | T2 proje kategorisi %100; **ilk uçtan uca roundtrip** |
| **M4 Semantik** | DN-40 RA yükleyici · DN-41 sembol/geçiş/kapsam · DN-42 cfg · DN-43 yedek çözümleyiciler · DN-44 kâhinler + alfa-yeniden adlandırma · DN-45 tür yan kanalı | T2 semantik kategorisi %100; T4 yerel örneklemde hedefler |
| **M5 Kimlik** | DN-50 kimlik şeması · DN-51 reimport · DN-52 git geçmişi tekrarı | T7 yerel örneklemde hedefler |
| **M6 Ölçek** | DN-60 Colab kurulumu + aktarım · DN-61 külliyat edinme · DN-62 roundtrip kampanyası · DN-63 semantik kampanya · DN-64 performans · DN-65 platformlar arası determinizm · DN-66 uzun fuzz | §9'daki tüm ön kayıtlı hedefler veya sınıflandırılmış istisna raporları |
| **M7 Kapanış** | DN-70 bağımsız denetim + sürüm 1.0 | Denetçi her kampanyanın bir parçasını yeniden çalıştırıp aynı sonucu aldı |

**Paralellik (D14-K4):** Önce DN-00 → DN-01 → DN-02 yürütülür. M1 ve DN-23, kendi JSON bağımlılıkları karşılandığında başlar. M2 ve M3 kısmen paralel yürür: DN-30 yalnız `prust-format`'a bağlıdır. M4, M2'nin adaptörüne bağlıdır. DN-60, DN-10 tamamlandıktan sonra başlayabilir. DN-61 ise DN-60 tamamlandıktan sonra başlar (DN-10 → DN-60 → DN-61).

**Düzeltme döngüsü (her kampanyada):** başarısızlık → imzaya göre gruplama (`failures.jsonl` → kova) → kova başına minimal örnek (lisans uyumlu ya da elle yeniden yazılmış) → T2'ye fixture olarak eklenir → düzeltme PR'ı → kampanyanın ilgili parçaları yeniden çalıştırılır → kova kapanır. Kova durumu `docs/evidence/donusturucu/triage.md`'de tutulur.

---

## 13. Kapsam dışı (bu plan)

- Model eğitimi, model görünümü (modele verilen metinsel serileştirme), LLGuidance gramerleri. Bunlar ayrı kollardır; bu plan onlara sembol tablosu ve kapsam ağacı sağlar.
- v0.1 §D'deki düzenleme aksiyonlarının tam motoru. Yalnız alfa-yeniden adlandırma (test için) bu plandadır.
- Makro açılımının P-Rust'a yazılması (D13-K3 gereği yapılmaz).

## 14. Bitti tanımı

1. §0'daki dört özellik ve ek özellikler, §9'daki ön kayıtlı hedeflerle kanıtlandı. Hedefi tutmayan her ölçüm sınıflandırılmış istisna raporuna ve kullanıcı kararına bağlandı.
2. Tüm görevler `gorevler.json`'da `done` durumunda ve kanıt bağlantılarıyla kayıtlı.
3. Spec v0.2 kilitli; kind tablosu ve altın vektörler yayımlı.
4. Bağımsız denetçi raporu (DN-70) merge edildi.

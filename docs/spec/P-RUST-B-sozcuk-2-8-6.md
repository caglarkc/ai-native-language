# P-Rust Alternatif B — 16-bit yapısal sözcük düzeni (2 + 8 + 6)

Tarih: 2026-12-04. Durum: **KABUL EDİLDİ — bit düzeni ve serileştirme ilkeleri** (kullanıcı kararı). Tür numaraları, şema ayrıntıları ve her türlü token/hız kazancı **DOĞRULANMADI**; §8'deki ölçümle kesinleşir. Karar kaydı: [D14](../decisions/D14-yapisal-sozcuk-2-8-6.md). Tartışma: [2026-12-04 bit düzeni değerlendirmesi](../research/2026-12-04-bit-duzeni-degerlendirmesi.md).

Bu belge [D13-K4](../decisions/D13-rust-tek-hedef.md) alternatif B'nin ("atomik 16-bit sözlük tokenları") biçimini tanımlar. Şunları **değiştirmez**:

- v0.1'de model birimi hâlâ alternatif A'dır: mevcut tokenizer + yapısal aksiyonlar (D13-K4, K12).
- Depolama hâlâ rowan kayıpsız ağacı + LEB128'dir (D13-K11, [P-Rust v0.1 §E](P-RUST-v0.1.md)).
- v0.1'in dil alt kümesi, opaklık sınırları ve ret kuralları aynen geçerlidir ([P-Rust v0.1 §B–C](P-RUST-v0.1.md)).

---

## 1. Üç katman

| Katman | Ne | Biçim |
|---|---|---|
| Depolama | Kayıpsız sözdizim ağacı (yorum, boşluk, ayraç biçimi dahil) | rowan CST + LEB128 (değişmez) |
| **Yapısal sözcük** | Modelin gördüğü yapı birimlerinin kalıcı kimliği | **16 bit, 2 + 8 + 6** (bu belge) |
| Model token kimliği | Taban model sözlüğüne eklenen yoğun tablo | Yalnız gerçekten kullanılan sözcükler; 16-bit kimlik → yoğun kimlik eşlemesi |

Model görünümü kanoniktir: trivia ve biçim bilgisi depolamada kalır, modelin ürettiği yeni/değişen öğeler D13-K9 deterministik biçimlendirmesiyle yazılır. Model akışı, depolanan ağacın üzerine kurulan bir görünümdür (D13-K11).

---

## 2. Serileştirme ilkeleri

**S1 — Akış Rust kaynak sırasıdır.** Öğeler ve deyimler anahtar kelimeyle başlar (zaten kaynak sırası). İfadelerde tekli işleçler önde (`PREFIX`), ikili işleçler arada (`BIN_OP`, `CAST`, `RANGE`), sonekler sonda (`.METHOD`, `CALL`, `.FIELD`, `.TUPLE_IDX`, `INDEX`, `.AWAIT`, `.TRY`). Öncelik ve birleşme Rust referansındaki tablodur. Sonek, kendinden hemen önce tamamlanan en içteki birincil ifadeye bağlanır; bu Rust'ın sonek önceliğiyle aynıdır (`-x.abs()` = `-(x.abs())`, `&x?` = `&(x?)`). Kaynaktaki parantezler `PAREN … END` olarak açıktır. Zincirler ayrı bir CHAIN işareti olmadan soldan sağa akar.

**S2 — Sabit arite kapanış istemez.** Gramerin çocuk sayısını bildiği düğümler (`let`, `if`, ikili işlem, `as`, `&`, `return` …) END kullanmaz.

**S3 — Değişken uzunluklu listeler END ile biter.** END, içerik yazıldıktan sonra yazılır; model "son eleman" kararını önceden vermez. END zorunlu listeler: blok deyimleri, `match` kolları, çağrı/metot argümanları, generic argümanlar (`GARGS`), sınırlar (bounds), struct literal alanları, dizi/tuple elemanları, closure parametreleri, `use` ağacı listeleri, `mod`/`impl`/`trait` öğe listeleri, `where` yüklemleri. **İstisna:** kendi içine yuvalanamayan ve her elemanı kendi işaretiyle başlayan listeler END almaz, bir sonraki işaretsiz sözcükte biter: `PARAM`/`SELF_PARAM`, `FIELD` (tanım), `VARIANT`, `GPARAM_*`. (`match` kolları yuvalanabildiği için istisna değildir.)

**S4 — Birleştirme sıralı numaralandırmadır; kodlama kanoniktir.** Birden çok ekin birleştiği alanlar bağımsız bool'lar değil, sırayı taşıyan numaralandırmalardır (ör. sonek alanı `{yok, ?, .await, .await?}`). Kodlayıcı her zaman azami birleştirmeyi yapar; aynı kaynağın tek bir sözcük dizisi vardır. Alana sığmayan durumlar bağımsız sözcüklerle yazılır (§5).

**S5 — `;` ve kuyruk dönüşü.**
- `let` her zaman `;` ile biter (örtük).
- Bloğun son ifadesi olmayan, blok-benzeri olmayan ifade deyiminde `;` örtüktür.
- Bloğun son ifadesi: `END[;]` → ifade `;` ile biter; `END` → kuyruk ifadesidir (bloğun değeri).
- Son olmayan blok-benzeri ifade (`BLOCK`, `IF`, `MATCH`, `LOOP`, `WHILE`, `FOR`, `ASYNC_BLOCK`, `CONST_BLOCK`, `{}` ayraçlı makro çağrısı) varsayılan olarak `;` almaz; kaynakta `;` varsa ifadeden sonra açık `SEMI` yazılır. Bu kural da kararı içerik yazıldıktan sonraya bırakır.
- Boş deyim (`;;`) gibi kalan durumlar `SEMI` ile yazılır.
- Not: Metin Rust'taki `f(x)` / `-y` belirsizliği bu akışta oluşmaz; ikili `BIN_OP[-]` ile tekli `PREFIX[-]`, `CALL` ile `TUPLE`/`PAREN`, `INDEX` ile `ARRAY` ayrı sözcüklerdir.

**S6 — İsim, yol ve literal'ler taban BPE ile yazılır (metin dizisi).**
- Tanımlayıcılar, yollar (`std::collections::HashMap`), sayı literal'leri, ömür ve etiketler (`'a`) taban modelin tokenizer'ıyla metin olarak yazılır. Dosyaya özel sembol numarası kullanılmaz (sınıf `10` deneyi hariç, §3).
- Dizi başı: metni boşlukla başlayan bir BPE token'ı yeni dizi başlatır; devam token'ları boşluksuzdur. Dizi sonu: bir sonraki yapısal sözcük veya boşlukla başlayan token.
- String, char ve byte literal'leri kendi tırnaklarıyla (raw string'ler kendi `#` sınırlayıcısıyla) sınırlıdır.
- Dizinin sınıfı sözcükseldir: rakam → sayı, tırnak → string/char, `'` + harf → ömür/etiket, diğer → yol/isim. Generic argümanlar diziye dahil değildir (`GARGS`).
- Kapsamdaki isimleri LLGuidance kapsam maskesi kısıtlar (D13-K5, K10).
- **DOĞRULANMADI:** seçilecek taban tokenizer'ın boşluk-önekli token kuralını sağladığı. Sağlamazsa kontrol sınıfında açık bir dizi ayırıcı (`RUN`) kullanılır.

**S7 — Opsiyonel çocuklar.** Opsiyonel bir çocuğun ilk sözcüğü, ardından gelebilecek kardeşin ilk sözcüğüyle karışamıyorsa varlığı örtüktür (ör. `FN` içinde `RET`, `WHERE`, `GPARAM_*`). Karışabiliyorsa (ikisi de metin dizisiyle başlayabiliyorsa) varlık değiştirici bitinde tutulur: `LET` tipi/ilk değeri/else'i, `IF` else'i, `ARM` guard'ı, `IMPL` trait'i, `RANGE` uçları, `CLOSURE` dönüş tipi, `RETURN`/`BREAK` değeri.

**S8 — Opak içerik.** `OPAQUE[tür]` ve ardından dengeli ayraçlı ham metin (taban BPE). Dengeli ayrıştırılamayan içerik reddedilir (v0.1 kuralı). Yarı opak std makroları `STD_MACRO[makro]` ile argümanları yapısal yazılır; ayrıştırma başarısızsa `OPAQUE[MacroCall]`.

**S9 — Embedding ve başlangıç.**
- Faktörize embedding: `E(sözcük) = E_tür[sınıf, tür] + Σ E_alan[şema, alan, değer]`. Nadir kombinasyonlar ortak bileşenleri paylaşır; seyreklik sorunu bu şekilde önlenir.
- Yeni embedding'ler anahtar kelime token'larının embedding'lerinden başlatılır (ör. `FN[pub, async]` ← "pub", "async", "fn"); FOCUS tarzı başlatma D13-K4-B ile uyumludur.
- Çıkış: ilk sürümde yoğun tablo üzerinde tek softmax. Faktörize çıkış başlığı ayrı deneydir (§7, O4).

---

## 3. Bit düzeni

```text
 15 14 │ 13 ──────────────── 6 │ 5 ───────────── 0
 SINIF │       TÜR (8 bit)      │ DEĞİŞTİRİCİ (6 bit, türe özgü şema)
```

**Sınıf (2 bit):**

| Değer | Anlamı |
|---|---|
| `00` | Düğüm (sözdizim yapısı) |
| `01` | Kontrol: `END`, `SEMI`, düzenleme aksiyonları ([P-Rust v0.1 §D](P-RUST-v0.1.md)), aksiyon parametre işaretleri, gerekirse `RUN` |
| `10` | Yedek: yerel sembol referansı deneyi (14 bit; ör. kapsam içi tazelik sırası indeksi). Etkin değil (§7, O3) |
| `11` | Yedek: genişleme (ör. 32-bit kimlik için ikinci sözcük) |

**Tür (8 bit, global):** Aile ayrı bir alan değildir; türün aralığından çıkar. Gemini'nin 4 bitlik aile alanı bu yüzden gereksizdir: tür aileyi belirler ve gramer kısıtlı çözümlemede konum zaten aileyi sabitler.

| Aralık | Aile | İlk tür listesi (numaralar uygulamada atanır) |
|---|---|---|
| `0x00–1F` | Öğe | `FN`, `STRUCT`, `ENUM`, `VARIANT`, `FIELD`, `TRAIT`, `IMPL`, `TYPE_ALIAS`, `ASSOC_TYPE`, `CONST`, `STATIC`, `MOD`, `USE`, `EXTERN_CRATE` |
| `0x20–2F` | Deyim | `LET` (ifade deyimi ve öğe deyimi ayrı sözcük almaz) |
| `0x30–6F` | İfade | `BLOCK`, `ASYNC_BLOCK`, `CONST_BLOCK`, `IF`, `LET_COND`, `MATCH`, `ARM`, `LOOP`, `WHILE`, `FOR`, `RETURN`, `BREAK`, `CONTINUE`, `CLOSURE`, `PREFIX`, `BIN_OP`, `CAST`, `RANGE`, `PAREN`, `TUPLE`, `ARRAY`, `ARRAY_REPEAT`, `STRUCT_LIT`, `STRUCT_LIT_FIELD`, `STRUCT_LIT_BASE`, `UNDERSCORE`; sonekler: `.METHOD`, `CALL`, `.FIELD`, `.TUPLE_IDX`, `INDEX`, `.AWAIT`, `.TRY` |
| `0x70–8F` | Desen | `WILD`, `IDENT_PAT`, `TUPLE_PAT`, `TUPLE_STRUCT_PAT`, `STRUCT_PAT`, `STRUCT_PAT_FIELD`, `SLICE_PAT`, `REST_PAT`, `OR_PAT`, `RANGE_PAT`, `REF_PAT`, `PAREN_PAT` (literal ve yol desenleri metin dizisidir) |
| `0x90–AF` | Tip | `TY_REF`, `TY_ARRAY`, `TY_SLICE`, `TY_TUPLE`, `TY_FN_PTR`, `TY_FN_SUGAR` (`Fn(A) -> B`), `TY_IMPL`, `TY_DYN`, `TY_NEVER`, `TY_INFER`, `TY_PAREN`, `GARGS`, `ASSOC_ARG` (yol tipleri metin dizisi + isteğe bağlı `GARGS`) |
| `0xB0–CF` | İmza / jenerik | `PARAM`, `SELF_PARAM`, `RET`, `GPARAM_TYPE`, `GPARAM_LIFETIME`, `GPARAM_CONST`, `BOUNDS`, `WHERE`, `WHERE_PRED`, `HRTB` (`for<'a>`), `USE_CAPTURE` (`use<..>`), `USE_LIST`, `USE_GLOB`, `USE_RENAME` |
| `0xD0–DF` | Makro / opak | `STD_MACRO`, `OPAQUE` |
| `0xE0–FF` | Yedek | — |

Tahmini tür sayısı 120–150'dir (**DOĞRULANMADI**); 256'lık alan yeterlidir.

---

## 4. Değiştirici şemaları (6 bit)

Ortak alanlar:
- **görünürlük (3 bit):** 0 yok · 1 `pub` · 2 `pub(crate)` · 3 `pub(super)` · 4 `pub(self)` · 5 `pub(in …)` (ardından yol metin dizisi) · 6–7 yedek.
- **sonek (2 bit):** 0 yok · 1 `?` · 2 `.await` · 3 `.await?`.

| Tür | Değiştirici bitleri |
|---|---|
| `FN` | görünürlük(3) · `const` · `async` · `unsafe` |
| `STRUCT` | görünürlük(3) · biçim(2: adlı / tuple / birim) |
| `ENUM`, `TYPE_ALIAS`, `CONST`, `USE`, `FIELD` | görünürlük(3) |
| `STATIC` | görünürlük(3) · `mut` |
| `MOD` | görünürlük(3) · dosya modülü (`mod x;`) |
| `TRAIT` | görünürlük(3) · `unsafe` · `auto` |
| `VARIANT` | biçim(2: adlı / tuple / birim) · ayrımcı değer var (`= n`) |
| `IMPL` | `unsafe` · negatif (`!Trait`) · trait'li (`impl Trait for T`) |
| `LET` | tip var · ilk değer var · `else` var |
| `IDENT_PAT` | `ref` · `mut` · `@` alt deseni var |
| `SELF_PARAM` | biçim(3: `self` / `&self` / `&mut self` / `mut self` / `self: T`) · açık ömür var |
| `PREFIX` | işleç(3): `&` · `&mut` · `&raw const` · `&raw mut` · `*` · `-` · `!` |
| `BIN_OP` | işleç(5): 18 ikili (`+ - * / % && \|\| & \| ^ << >> == != < <= > >=`) · 10 bileşik atama · `=` |
| `.METHOD`, `CALL` | sonek(2) · argümansız |
| `.FIELD`, `INDEX` | sonek(2) |
| `.TUPLE_IDX` | indeks(4: 0–15) · sonek(2) |
| `IF` | `else` var |
| `ARM` | guard var |
| `CLOSURE` | `move` · `async` · dönüş tipi var |
| `RETURN`, `BREAK` | değer var |
| `RANGE`, `RANGE_PAT` | kapsayıcı (`..=`) · başlangıç var · bitiş var |
| `TY_REF` | `mut` (açık ömür sözcüksel olarak ayrışır) |
| `STD_MACRO` | makro(5: [v0.1 §C](P-RUST-v0.1.md)'deki 20 makro) · `vec!` biçimi (liste / tekrar) |
| `OPAQUE` | tür(3: `MacroCall`, `MacroRules`, `Attribute`, `Unsafe`, `Extern`, `Union`, `RawPtr`) |
| `END` (kontrol) | önceki ifade `;` ile bitti |
| Diğerleri | 0 (yedek) |

Blok-benzeri ifadelerde `;` biti **yoktur**; `;` S5'e göre `SEMI` veya `END[;]` ile yazılır.

---

## 5. Kanonik kodlama ve kaçışlar

| Kaynak | Sözcükler |
|---|---|
| `x.foo().await?` | `␣x .METHOD[argsız, .await?] ␣foo` |
| `x.foo()?.await` | `␣x .METHOD[argsız, ?] ␣foo .AWAIT` |
| `f()??` | `␣f CALL[argsız, ?] .TRY` |
| `x?` | `␣x .TRY` (birleşilecek sonek yok) |
| `&&x`, `**x` | `PREFIX[&] PREFIX[&] ␣x`, `PREFIX[*] PREFIX[*] ␣x` |
| `pub(in crate::a) fn` | `FN[pub(in …)] ␣crate::a …` |
| `a + b * c` | `␣a BIN_OP[+] ␣b BIN_OP[*] ␣c` (öncelik Rust tablosundan) |
| `(a + b) * c` | `PAREN ␣a BIN_OP[+] ␣b END BIN_OP[*] ␣c` |

Çözücü, Rust'ın sözdizimsel olarak gerektirdiği yerlerde (ör. deyim başındaki blok-benzeri ifadeye sonek eklenmesi) parantezi kanonik olarak ekler.

---

## 6. Örnek

```rust
pub async fn kontrol(db: &mut Db) -> Result<usize, Hata> {
    let sayi = db.kayitlar().await?.len();
    Ok(sayi)
}
```

```text
FN[pub,async] ␣kontrol
PARAM ␣db TY_REF[mut] ␣Db
RET ␣Result GARGS ␣usize ␣Hata END
BLOCK
  LET[ilk değer] ␣sayi ␣db .METHOD[argsız, .await?] ␣kayitlar .METHOD[argsız] ␣len
  ␣Ok CALL ␣sayi END
END
```

- 13 yapısal sözcük + 12 metin dizisi = 25 birim. `PARAM` listesi S3 istisnasıyla END'siz biter; `let` sonundaki `;` örtük; son `END` kuyruk dönüşünü belirtir.
- Metin dizileri BPE'de birden çok parçaya bölünebilir (Türkçe isimlerde daha sık). Tahmini toplam ~31 token, metin BPE'de ~40+ token. **Her iki sayı da tahmindir, ölçülmedi.**
- Karşılaştırma notu: 4+6+6 örneğinin 20 birimi isimleri tek birim saymış, `Result` argümanlarını ve liste sonlarını düşürmüş, `Ok(..)` için Rust'ta olmayan bir yapı (`OK_WRAP`) uydurmuştu. Aynı bilgi ve aynı isim yöntemiyle iki şema neredeyse eşit sayıda birim üretir; bit düzeni token sayısını belirlemez (bkz. [değerlendirme §6](../research/2026-12-04-bit-duzeni-degerlendirmesi.md)).

---

## 7. Ölçülecek seçenekler (karar verilmedi)

| # | Seçenek | Beklenen etki | Not |
|---|---|---|---|
| O1 | `FN` gövdesi örtük: `unsafe` biti v0.1'de "gövdesiz" (trait bildirimi) anlamında kullanılır; `BLOCK` sözcüğü düşer | Fonksiyon başına −1 | `unsafe fn` v0.1'de zaten opak. Sonraki sürümde `unsafe` yapısal olursa geri alınır. |
| O2 | Birleşik kapanış `END×k` (k = 1–4) | `}}` yoğun kodda kısalma | Modelin derinlik sayması gerekir; isabet ayrıca ölçülür. |
| O3 | Sınıf `10` yerel sembol referansı | Tekrarlanan isimlerde kısalma | Ölçüme isim tablosunun maliyeti dahil edilir; ön eğitim isim bilgisinin kaybı ayrıca ölçülür. |
| O4 | Faktörize çıkış başlığı (tür → değiştirici) | Daha küçük softmax, nadir kombinasyonlarda daha iyi genelleme | Tek softmax baseline'ıyla karşılaştırılır. |

---

## 8. Ölçüm ve kabul

- **Corpus:** [P-Rust v0.1 §F-3](P-RUST-v0.1.md) test crate'leri (`semver`, `serde_json`, `toml`, `bitflags`, `itoa`); commit SHA'ları sabit.
- **Tokenizer:** seçilecek taban modelin gerçek tokenizer'ı (D13 açık konu A1). Tahmini BPE sayısı kanıt sayılmaz.
- **Metrikler:** öğe başına dizi uzunluğu (metin BPE'ye karşı B, O1–O3 ayrı ayrı); kullanılan sözcük sayısı; sözcük frekans dağılımı ve nadir sözcük payı; kaçış oranı (§5); metin dizisi payı.
- **Kabul (biçim doğruluğu):** desteklenen her öğe için kaynak → B → kaynak dönüşümü yorum/trivia dışında sözdizimsel olarak özdeş (%100). Başarısızlıklar raporlanır, ölçümden çıkarılmaz.
- **Kazanç:** raporlanır, D13-K7 gibi bloke etmez. B'nin metin BPE'ye göre anlamlı kısalma göstermemesi D14'teki yeniden değerlendirme tetikleyicisidir.

---

## 9. Açık konular

- Tür numaralarının atanması ve şema tablosunun makine okunur kaynağı (Rust crate'inde tek doğruluk kaynağı).
- Taban tokenizer seçimi ve S6 boşluk-önek kuralının doğrulanması.
- LLGuidance gramerinin bu akış için yazılması (sözcük + metin dizisi karışık gramer).
- Edition 2021 girdilerinde model görünümünün 2024 kanonik biçimine dönüşmesi.
- Kontrol sınıfında aksiyon parametrelerinin (`item_path`, `expected_hash` …) kodlanması.

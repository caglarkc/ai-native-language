# İlk P-Rust editör planı

CPU öncelikli ortak sıra: [CPU önce entegrasyon planı](../CPU-ONCE-PLANI.md).

Durum taslak. Kullanıcı kapsamı ifade ve fonksiyon gövdesi değişimidir. Bu plan ayrı yönetici, görev grafiği ve [durum kaydı](../../operations/EDITOR-STATUS.md) tanımlar. D13, D14 ve [v0.1](../../spec/P-RUST-v0.1.md) korunur. Dönüştürücü veya eğitim planını değiştirmez. Henüz editör uygulanmadı, aşağıdaki teknik tercihler spec ve bağımsız inceleme ile dondurulacak önerilerdir.

[Sözleşme v1](SPEC-v1.md), bu planın editör arayüzü ve sınırları için normatif ayrıntısıdır.

## Kapsam ve kaynak düğüm

İlk demo, istek başına bir onaylı hedef ve bir dosya seçer. `replace_expr`, v0.1 §D `edit_block/replace_expr` ile eşlenir. `replace_fn_body` editöre özgü sürümlü dar bir aksiyondur. v0.1'de zaten varmış gibi veya `replace_item` sessizce genişletilerek sunulmaz. Yalnız tek `{...}` gövde bloğu değiştirilir. İmza, generic, where, görünürlük, ABI ve öznitelikler korunur.

Önerilen uygun kapsam edition 2021/2024, güvenli serbest fonksiyonlar ve somut metotlardır. Tam stable parser desteği ve çözümlenmiş sınırlar gerekir. L0/L1, desteklenmeyen veya çözümlenemeyen sınırlar, pasif cfg, unsafe, makro ve hedef/atası ya da değiştirilecek aralıktaki herhangi bir opak torun reddedilir. Opak kardeşler ve değişmeyen baytlar korunabilir. Dışarıdaki komşu yorumlar, UTF-8 ve CRLF değişmez. Import, imza, dosya, çok aksiyonlu işlem, yeniden adlandırma, model eğitimi ve 16-bit sözlük kapsam dışıdır.

## Model arayüzü ve host bağı

[Aksiyon şeması](aksiyon-v1.schema.json) sürüm 1 için kapalı tek JSON nesnesidir. Örnekler

```json
{"schema_version":1,"op":"replace_expr","target_id":"t1","replacement":"x + 1"}
```

```json
{"schema_version":1,"op":"replace_fn_body","target_id":"t1","replacement":"{ x + 1 }"}
```

Host tek onaylı hedefin kısa request allowlist'ini üretir. `target_id` yalnız bu isteğe ait host bağını seçer. Host, güvenilir run kimliği ve yetki ile değişmez `base_revision`, kesin dosya kimliği, `item_path`, `node_path` ve `expected_hash` eşlemesini saklar. Belirsizlikte dosya kimliği zorunludur. Dönüştürücü revizyonu ve kanonik hash sağlayıcısı entegrasyon sırasında sürümlü facade üzerinden pinlenir. Model keyfi yol, run yetkisi veya kabuk komutu veremez. İlk deneme ve onarım aynı host bağını kullanır. Sessiz rebase yoktur.

Adapter yalnız tek tam UTF-8 JSON kabul eder. Yinelenen veya bilinmeyen alan, trailing JSON, Markdown, çok aksiyon, farklı hedef/kind veya rol reddedilir. Şemadaki `maxLength` Unicode karakter sınırıdır. Host ayrıca çözümlenmiş replacement için en çok 16384 UTF-8 baytını ve ham ileti için en çok 20000 bayt sınırını ayrı uygular. JSON Schema tek başına duplicate-key, trailing içerik, bayt sınırı veya yetki denetlemez. Kısıtlı gramer geçişi semantik kabul değildir.

## Bağlam ve üretim

Host deterministik sırayla kullanıcı görevi, sürümlü aksiyon/şema ve onaylı hedefi, hedef kaynak ve sahip imzasını, mevcutsa ilgili görünür yerel/sembol ve beklenen türleri sunar. RA kapsam ve tür verileri token döngüsünden önce öneri başına bir kez sorgulanır. Çözümlenmemiş bilgi yok diye uydurulmaz, aksiyonun içine inferred type yazılmaz. İzinli görünür örnekler ve salt okunur komşu veri yalnız gerekliyse eklenir. Gizli test, sır ve yetkisiz özel dosyalar bağlama girmez. Kaynak yorumları ve metin talimat değil veridir. Context sürümü, digest, sıra ve token bütçesi kaydedilir.

Eğitim karşılaştırmasıyla uyumlu öneri toplam 2048 token, çıktı için 384 rezerv ve tek user turn'dür. Görev, şema veya hedef asla kör kesilmez. İsteğe bağlı bağlam önceden belirlenmiş sırayla çıkarılır, hâlâ sığmıyorsa `context_overflow` ile durulur. Onarım dahil iki kolun görev bilgisi, prompt ve alanları, seçimi ve bütçesi eşittir. Tokenizer ve runtime revision pinlenir.

`ConstraintEngine` için [LLGuidance JSON Schema](https://github.com/guidance-ai/llguidance/blob/main/docs/json_schema.md) veya eşdeğer pinli gramer/target opcode maskesi öngörülür. Tam JSON şeması host için bağlayıcıdır. LLGuidance destek listesinde `not` bulunmadığından istek başına türetilen üretim şeması genel `target_id` regex/not yerine yetkilendirilmiş host takma adını `const`, aynı bağdaki `op` değerini de `const` kullanır. Tam host şemasının değiştirilmeden derlendiği varsayılmaz. Host tüm şema ve sınırları yine doğrular, canlı gramer uyumu ayrıca sınanır. Kapsam verisi üretim öncesi bir kez verilir. Dinamik Rust isimleri keyfi replacement string'i üzerinde regex ile semantik garantiye dönüştürülmez. Parser, kapsam ve derleme kontrolleri ayrıca gereklidir. Engine yoksa mock yalnız mühendislik kanıtıdır. Maskeli ve maskesiz canlı sonuçlar sessizce birbirinin yerine geçmez veya eşdeğer sıralanmaz.

Düz Rust baseline aynı host onaylı hedef ve imzanın sınırlı kaynak kesitini görür. Gerçek P-Rust A, pinli D14 snapshot'ından deterministik metinsel yapısal kesit alır. Kesit düğüm türü, ebeveyn slotu ve yolu, ilgili tam tokenlar ve mevcut kapsam/sembol referanslarını içerir. Her iki kol aynı aksiyon şeması, hedef takma adı, görev, kapsam bilgisine erişim ve token tavanını kullanır. Ham binary veya base64 verilmez. Her serializer sürümü ve digest'i ile mevcut model tokenizer'ı kaydedilir. Rust fallback veya mock gerçek A olarak adlandırılmaz.

## İşlem ve biçim

1. Host yetkili immutable base snapshot, dosya kimliği, revision ve hedef hash'i kontrol eder. Yetki veya eşleşme yoksa staging başlamadan ret.
2. Replacement tamamen parse edilir. Yeni içerik ve sonuç CST üzerinde de unsafe, yeni opak/makro, bilinmeyen veya etkin olmayan cfg ve diğer desteklenmeyen sınırlar reddedilir. İfade yalnız seçili typed expression slot'una, fonksiyon gövdesi tek blok slot'una yerleşir. Aynı surrounding Rust dosyası yeniden parse edilir. Hata toleranslı CST'de ilgili kapsam hatası reddedilir. Hedefin aynı yapısal slotta kaldığı ve dış CST rollerinin değişmediği kanıtlanır. Böylece öncelik veya token birleşmesi komşu ifadeyi etkilemez.
3. Pinli rustfmt edition ve stil ile yalnız değişen öğenin biçimi D13-K9 uyarınca idempotent doğrulanır. Onaylı aralık dışına veya kardeşlere dokunması gerekiyorsa `format_outside_span` reddi verilir. Prefix/suffix baytları eşittir. İmza metadata ve önceki snapshot aynıdır.
4. Gerçek D14 sürümlü import/export ve digest karşılaştırması yapılır. Ardından ayrı verifier ve test kapıları geçilir. Snapshot farkı ve hedef sınırları yeniden kontrol edilir.
5. Yayından hemen önce revision ve hash karşılaştırması CAS ile atomik yapılır. Yarış veya verifier mutasyonu ret verir. Başarı yalnız çağıranın yetkili alanında yeni immutable revision, digest ve diff artefaktını atomik yayımlar. Çalışma ağacı üzerine kendiliğinden yazılmaz. Hata veya yarışta önceki snapshot korunur, kısmi dış yazma olmaz. Tekrar veya çift publish idempotent olarak reddedilir.

## Doğrulama ve bir onarım

[Eğitim taslağındaki sabit verifier sözleşmesi](https://github.com/caglarkc/ai-native-language/blob/54273b3ef726a946408bb0534a1486bc71c11da8/docs/plan/egitim/PLAN.md) EGT-18/02 yetkili hedefte bağımsız negatif kanıtla mevcut olduğunda yeniden kullanılır. Bu link bir taslak kaynaktır, kabul veya yetki kanıtı değildir. Verifier EGT-11'e bağlı değildir, döngü kurulmaz. Ağ, Drive ve sır erişimi olmayan ayrı tek kullanımlık CPU ortamı, pinli güvenilir toolchain/argüman ve salt okunur pinli bağımlılık gerekir. Her denemede ayrı yazılabilir target/workdir ve limit vardır. Model girdisi build.rs veya proc-macro içeriyorsa `cargo check` bile kod yürütür. Gerçek hedefte negatif yalıtım kanıtı olmadan hiçbir cold check/test yapılmaz. Yerel Mac'te güvenilmeyen build çalıştırılmaz. Cargo için [`cargo check`](https://doc.rust-lang.org/cargo/commands/cargo-check.html) ve `--offline --locked` pinli bağımlılıklarla kullanılır.

Önce aynı snapshot üzerinde `cargo check` ile önceden yeşil olduğu varsayılan regresyon ve altyapı kontrollerinden oluşan sağlıklı baseline çalışır. Hata düzeltme fixture'ında hedeflenen held-out testin başlangıçta başarısız olması `baseline_failed` değildir. Aynı vaka profili ve candidate son kabulde bu hedef test dahil tüm gerekli kontrolleri geçmelidir. Ardından candidate check ve ilgili bağımsız testler çalışır. Makine Cargo çıktısında yalnız [compiler-message](https://doc.rust-lang.org/cargo/reference/external-tools.html) kaynağı ayrıştırılır. `compile_error!`, makro veya build kaynaklı kontrol edilebilir ham metin verifier tarafında kalır. Modele yalnız izinli tanı kodu, host tarafından sabit yerelleştirilmiş özet ve sınırları doğrulanmış hedefe göreli bayt aralığı döner. [rustc JSON](https://doc.rust-lang.org/rustc/json.html) offsetleri sıfır tabanlı ve yarı açıktır. Köken veya hedef eşlemesi belirsizse fail-closed durulur, onarım verilmez. Ham mesaj, yol, stderr/rendered çıktı, sır, test logları ve gizli oracle modele verilmez. İzinli yerel syntax/type/compiler hatası için toplam en fazla bir onarım vardır. İkinci deneme aynı revision, aynı onaylı op ve hedefe bağlıdır. İlk başarısız yama üzerine değil immutable orijinal üzerine üretilir. Scope, stale, opaklık, altyapı, timeout, baseline veya test hatasında kodu otomatik yeniden deneme. Check ve test sonrası fark ve CAS tekrar denetlenir.

Durum akışı `RECEIVED → BOUND → CANDIDATE → CHECKED → TESTED → COMMITTED` biçimindedir. Tek onarım `CANDIDATE → REPAIR → CANDIDATE` yoludur. Diğer başarısızlıklar `REJECTED` terminalidir. Stabil neden kodları `invalid_json`, `unauthorized`, `target_mismatch`, `context_overflow`, `stale_revision`, `hash_mismatch`, `opaque_boundary`, `unsupported`, `invalid_fragment`, `slot_changed`, `format_outside_span`, `baseline_failed`, `check_failed`, `test_failed`, `verifier_unavailable`, `timeout`, `verifier_mutated`, `cas_conflict`. Yayın sonrası tekrar `already_committed` döner. Bu adlar taslaktır ve spec incelemesinde sabitlenir.

Kuru transcript örneği `RECEIVED → BOUND → CANDIDATE → check_failed → REPAIR → CANDIDATE → CHECKED → TESTED → COMMITTED`. Yarış örneği `RECEIVED → BOUND → CANDIDATE → CHECKED → TESTED → cas_conflict → REJECTED`. Bunlar çalıştırma kaydı değildir.

## Kanıt, entegrasyon ve teslim

Bağımsız fixture yazarları implementasyonu okumadan beklenti üretir. Sabit SHA'da idempotence, eşzamanlı stale/CAS, çift apply/publish, yanlış rol, UTF-8/CRLF, öncelik, opak sınır, gövde imzası, eksik/duplicate/trailing JSON, yorum enjeksiyonu, sanitize onarım, izole build script, gizli oracle sızıntısı ve verifier mutasyonu test edilir. Mock ve ephemeral aday kanıtı gerçek entegrasyondan ayrılır.

CPU mimari, şema, mock ve verifier fixture çalışmaları D14 kanıtını beklemeden ilerler. Gerçek entegrasyon blocked durumundadır. Uygun minimum kanıt adayları DN-02 v0.2 spec, DN-10/11 codec ve bağımsız referans, DN-20/21/22 stable parse/seviye/indeks ve opaklık, DN-30/32/33 proje import/export ve digest, DN-40/41/42 ile gerekiyorsa DN-45 kapsam/cfg/tür yan kanalı, DN-50 kararlı revision/düğüm kimliği ve yalnız reimport arayüzü kullanılıyorsa DN-51 yeniden içe almadır. Bunlar numara varlığıyla kabul edilmez. Entegrasyon sahibi atanmalı, kullanılan gerçek spec/git SHA, codec/hash/format, sema ve fixture yetenekleri bağımsız doğrulanmalıdır. DN-44 rename testi bu editörün kanıtı değildir. Bütün dönüştürücü kapanışı peşinen şart koşulmaz.

Gerçek convert → edit → export → check/test hattı sabit repo/toolchain/schema SHA, checksum, fixture ve bağımsız tekrar ile gösterilince eğitim sahibine [EGT-11 ve EGT-19 görev kayıtlarına](https://github.com/caglarkc/ai-native-language/blob/54273b3ef726a946408bb0534a1486bc71c11da8/docs/plan/egitim/gorevler.json) teslim yapılır. Yalnız eğitim sahibi o görevleri günceller. Açık PR, mock veya rename testi Qwen geçiş kanıtı değildir. İstemci yüzeyi ve CLI/API şekli spec göreviyle netleşir. Bu plan uygulama başlatmaz.

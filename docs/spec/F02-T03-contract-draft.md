# F02-T03: sözleşme taslağı, alt paket A

Durum: inceleme taslağı; schema 0.1 dondurulmuş değildir. Temel: plan 1.1, ADR D01–D12, main `d5f930442f41575b4e6fff6dc9293d81d3a5020b`. Bu belge uygulama veya geçilmiş test kanıtı değildir. Bu alt paket API, işlem ve hata sınırlarını ön incelemeye açar; binary tel biçimi, tam çekirdek semantiği, Java profili, 17 sürüm/platform ve fixture uyumu tamamlanmadan T03 veya G02 kapatılamaz.

## Ortak API zarfı 0.1 (öneri)

Her istek `apiVersion` (tam `0.1`), `requestId` (istemcinin seçtiği benzersiz kimlik), `limits` (bayt, düğüm, derinlik, duvar süresi ve çıktı baytı üst sınırları) taşır. Bir sınır sıfırsa işlem o kaynağı kullanamaz; belirtilmemiş değer kullanılamaz. Sunucunun daha sıkı sınırı varsa az olan uygulanır; hesaplama/ayırmadan önce taşma kontrol edilir. Yanıt `apiVersion`, `requestId`, `status` (`ok`, `error`, `cancelled`), `diagnostics` ve yalnız başarıda `result` içerir. Sınırların birimleri sırasıyla bayt, sayı, sayı, milisaniye ve bayttır. Uygulama seçilen etkin sınırları yanıtlar. İptal isteği aynı requestId'yi hedefler; işin geri alınamaz commit noktası geçilmeden iptal `cancelled`, geçildikten sonra gerçekleşmiş sonucu ve revizyonu döndürür. API sürümü uyuşmazlığında iş yapılmaz.

| İşlem | İstek, ortak zarf dışında | Başarılı sonuç | Yan etki |
|---|---|---|---|
| importProject | proje girdileri, build manifesti, profil ve bundle | P revizyonu, bağımlılıklar, opsiyonel R/trace | geçici oluşturma, açık commit yok |
| validateProgram | P revizyonu, profil, bundle | geçerlilik ve tanılar | yok |
| encode | P revizyonu, codec sürümü, isteğe bağlı R/trace | paket baytları ve özet | yok |
| decode | paket baytları, kabul edilen sürümler | P, isteğe bağlı R/trace | yok |
| buildContext | P revizyonu, kapsam, bundle | olaylar, adayların gerçek kimlikleri, cache bağımlılıkları | yalnız yeniden üretilebilir cache |
| proposeEdit | P revizyonu, istek, context ve model bundle | önkoşullu edit önerisi, maliyet/köken | aktif P değiştirilmez |
| applyTransaction | başlangıç revizyonu, transactionId, editler | yeni revizyon veya tanılı başarısız sürüm | karşılaştır-ve-commit |
| emitProject | P revizyonu, hedef profil, bağımlılıklar | deterministik kaynak artefaktları ve trace | aktif P değiştirilmez |
| runChecks | artefakt özeti, kontrol listesi, çalışma sınırları | özgün çıktılar, sonuçlar, süre/iptal | izole kontrol artefaktları |
| mapDiagnostics | tanılar, trace ve tanıya ait revizyon | özgün tanı ve sıfır veya daha çok aday konum | yok |
| rollback | beklenen aktif revizyon, hedef snapshot, transactionId | yeni aktif revizyon | karşılaştır-ve-commit |
| migrate | girdi revizyonu ve kaynak/hedef bundle | yeni P ve migration raporu | aktif P değiştirilmez |

Hatalar: `UNSUPPORTED_VERSION`, `INVALID_FORMAT`, `INTEGRITY_FAILURE`, `RESOURCE_LIMIT`, `UNSUPPORTED_FEATURE`, `UNRESOLVED_BINDING`, `INVALID_PROGRAM`, `STALE_REVISION`, `CONFLICT`, `CANCELLED`, `IO_FAILURE`, `INCOMPATIBLE_BUNDLE`, `INTERNAL_ERROR`. Hata, kod, açıklama, kaynak işlem ve varsa özgün tanı/revizyon taşır; kodlar birbirinin yerine geçmez. Güvenilmeyen girdinin neden olduğu hata `INTERNAL_ERROR` değildir. API yöntemi ve alan ayrıntıları tel biçimi netleşince aynı pakette incelenmelidir.

## İşlemler ve izler

Edit, başlangıç P revizyonu ve benzersiz transactionId içerir. İzole geçici P üzerinde tüm editler sırayla uygulanır, yapısal/tip/bağlama ve profil kontrolleri geçerse aktif revizyon hâlâ başlangıç revizyonuysa tek atomik commit yapılır. Stale ise hiçbir edit görünür olmaz. Aynı transactionId ve aynı içerik için kaydedilmiş sonuç döndürülür; farklı içerik `CONFLICT` verir. İptal, hata veya commit öncesi çökme aktif P'yi değiştirmez; disk dolması/yarım yazım kurtarmada önceki tamamlanmış snapshot seçilir. Başarısız geçici revizyon ve tanıları erişim sınırları içinde saklanır; bunun başarısız olması aktif P'yi değiştirmez ve ayrıca raporlanır. Rollback eski kimliği yeniden kullanmak yerine yeni revizyon oluşturur ve aynı stale/idempotency kurallarına uyar. Depolama düzeyinde dayanıklılık uygulama ve kurtarma testlerinde ayrıca gösterilmelidir.

Trace, P revizyonu ve kaynak artefakt özetiyle anahtarlanan çoktan çoğa düğüm–kaynak aralığı ilişkisidir. Tanı yalnız kendi revizyonunun trace'iyle eşlenir; sonuç sıfır ise `unknown`, çoksa tüm adaylar döner. Özgün derleyici mesajı korunur; konum nedensellik iddiası değildir. Rollback sonrası başarısız revizyonun tanısı yeni aktif P ile eşlenmez.

## Model ve sürüm sınırı

Kalıcı sembol kimliği, aday listesindeki geçici indis, model olayı pozisyonu ve depolanan bayt ofseti farklı alanlardır; dönüşümleri bağlamın ve revizyonun parçasıdır. Aday permütasyonunda gerçek kimlik değişmez; ad, tip, kapsam veya kullanım değiştiğinde bağımlı sembol cache'i ve gerektiğinde KV öneği yenilenir. Cache anahtarı P revizyonu, profil, kapsama ait bağımlılıklar, model/checkpoint ve codebook sürümlerini içerir. Eksik bağımlılık veya eşleşmeyen anahtar cache miss'tir. Birlikte sürümlü bundle şema semantiği, codec, profil, codebook, model/checkpoint ve compiler/runtime kimliği ve içerik özetlerini içerir; desteklenen kombinasyonlar kayıtlıdır, uyuşmazlık sessizce dönüştürülmez. Migration kaynak/hedef bundle, dönüşüm sürümü ve girdi/çıktı özetlerini kaydeder; kayıplı veya desteklenmeyen dönüşüm açıkça reddedilir. Yayın/rollback uyumlu bundle olarak yapılır.

BPE kontrolü, atomik 16 bit ve koşullu alan/pointer aynı P'nin alternatif adapter'larıdır; biri bu sözleşmeyle kazanan ilan edilmez. 0.6B yerel harness kontrolüdür, yeterli ürün modeli veya güçlü baseline değildir.

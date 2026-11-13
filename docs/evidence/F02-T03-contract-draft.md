# F02-T03 — inceleme kanıtı

Başlangıç main `d5f930442f41575b4e6fff6dc9293d81d3a5020b`; [issue #25](https://github.com/caglarkc/ai-native-language/issues/25). Şema, API, Java profili, bundle ve hedef/fixture sözleşmeleri bağımsız ajan incelemesinden geçmiş normatif tasarım 0.1'dir; T03 `completed`, incelenen içerik commit `4670eedba182c96d060ee74b4526ccff686940bb`, G02 `not_run`. [İki ajan inceleme kaydı](https://github.com/caglarkc/ai-native-language/pull/26#issuecomment-6841771708) ayrı insan onayı değildir; CI, merge ve diğer F02 görevleri tamamlanmadan G02 geçmez.

- [Şema sözleşmesi](../spec/F02-T03-schema-proposal.md): binary framing, tipli P ve operation/region, sınırlar, bilinmeyen uzantılar, R/trace ve örnek byte vektörü.
- [API sözleşmesi](../spec/F02-T03-contract-draft.md), [model ve bundle](../spec/F02-T03-bundle-draft.md), [Java profili](../profiles/F02-T03-java21-draft.md) ve [öngörülen bağımsız oracle'lar](../spec/F02-T03-oracles-draft.md).
- [17 hedef/platform](../contracts/F02-T03-targets-draft.md) ve [fixture bağımlılıkları](../contracts/F02-T03-fixture-draft.md) resmi kaynaklarla adayları kaydeder; seçili sürümün varlığı kurulum veya davranış kanıtı değildir. Java, Spring, H2 ve Thymeleaf kombinasyonu F03/F05/F09'da ayrıca incelenecek. F00 capability durumları unverified ve G12 not_run kalır.
- Statik kontrol: `python3 scripts/validate_plan.py`, `python3 scripts/validate_f00_scope.py`, `python3 scripts/validate_f02_contract_draft.py` ve `git diff --check` geçti; yeni statik kontrol öneri paketinin framing, uzunluk, JSON ve SHA alanlarını ve 17 hedef kaydını inceler. Bu kontroller ürün codec/semantik testleri değildir; gelecekteki oracle'lar not_run.

D02 üç adayı karşılaştırma için korunur; 0.6B sadece harness kontrolüdür. G09 gerçek fixture için saf P yolunu gerektirir; minimal Java alt kümesi bu kapsamı kaldırmaz. Yeni ürün uygulaması, model eğitimi, GPU kiralama veya ücretli harcama yok. Gerçek model/derleyici artefaktları mevcut olmadığından bunlara hash uydurulmadı; çalıştırma sırasında sürümlü ve doğrulanmış bundle gerekir.

## f7598b4 bağımsız inceleme bulguları ve düzeltme

İki bağımsız incelemede dört P1 ve üç P2 kabul edildi; bunlar review edilmiş head üzerinde bulgudur, çözüm yeni head'de yeniden incelenmeden PASS sayılmaz.

- P1 olay kaybı: opcode yüküne operation ID, result ID/type ve tam yapı eklendi; iki farklı P için somut event fixture'ı ve geri kurma statik kontrolü eklendi.
- P1 rollback hash: işlem adı ve bütün payload kanonik hash'e dahil, targetRevision değişiminde CONFLICT ve statik hash karşı örneği eklendi.
- P1 crash/idempotency: snapshot ve tek dayanıklı WAL kararında pointer, payload hash, sonuç/ledger birlikte; karar sonrası replay ve aynı transaction sonucu, commit pending ve crash oracle tanımlandı.
- P1 deterministik emit: CoreBundle ile ModelBundle ayrıldı; model/codebook olmadan P decode/emit ve model işi için ayrı doğrulama tanımlandı.
- P2 bağlam/attribute: her reference için role/scope/type/revision anahtarlı CandidateTable; opcode attribute ile tekrar reference tam eşitliği ve hata davranışı eklendi.
- P2 staging: proje namespace, 24 saat lease, R/trace edinimi, unique revision, typed stage/migration aktivasyonu, stale/core kontrolü tanımlandı.
- P2 17 profil ve Java oracle: [hedef profilleri](../profiles/F02-T03-target-profiles-v0.1.md) alan/etki/native/bridge/reject, sürüm ve F12 sahiplerini ayırır; Java saf/exception oracle minimum profilde, mutable log testi açık F05 genişletme önkoşuluna bağlıdır. Tam 79 gereksinim ve 289 yön yükümlülüğü korunur.

`python3 scripts/validate_f02_contract_draft.py` statik örnek framing, iki event roundtrip ve rollback hedef hash farkını kontrol eder; product interpreter/codec veya crash testi değildir. Önceki f7598b4 incelemesi tasarımı dondurmayı reddetmiştir; düzeltmelerin bağımsız tekrar incelemesi beklenir.

## a3dcbee yeniden inceleme delta düzeltmesi

Profil incelemesi `a3dcbeed717e902facaa58ed53ae2d4e0858d35e` üzerinde önceki iki P2'nin kapandığını ve yeni bulgu olmadığını bildirdi; core incelemesi eski dört P1/P2 düzeltmelerini uygun bulurken iki yeni bulgu bildirdi. Bu kayıt yeni head için inceleme PASS'i değildir.

- P1: Snapshot ve bundle dosyalarının fsync'i yanında nihai ad/rename parent dizinleri ve yeni WAL dizin girdileri COMMIT fsync öncesi kalıcılaştırılır. Başarısızsa karar yazılmaz; commit öncesi ve sonrası crash pencereleri T09/T21 not_run oracle'ına eklendi.
- P2: 12 API işlemi için required `operation` discriminator, tam izinli isimler, payload ve route eşleşmesi, yanlış/eksik/unknown hata davranışı ve hash ile aynı alanın kullanılması yazıldı.
- Statik helper yalnız iki örnek geri kurma, bir attribute mismatch negatif örneği ve rollback hash farkını inceler; genel event doğrulayıcı değildir. Yanlış mode, position, expectedType ve missing table gibi durumlar F06 için açık not_run negatif oracle'lardır. Java T04 tablosunda yan etkili argüman testi F05 genişleme koşuluyla hizalandı.

Yeni head için bağımsız core delta incelemesi ve CI beklenir; T03 in_review, G02 not_run.

## 32ee0eb dar çökme penceresi düzeltmesi

Core delta incelemesi `32ee0eb7df763a3f415b8d426eecb556e30d9cc5` için önce PASS bildirdi; daha sonra yönetici ve incelemeci COMMIT append ile fsync dönüşü arasındaki P2 çökme belirsizliğini doğruladı. İptal yalnız append başlamadan eski sonucu garanti eder; append sonrası belirsizlik `COMMIT_PENDING`/recovery ile çözülür, recovery valid tam COMMIT varsa yeni, yoksa eski snapshot seçer; başarılı fsync dönüşü yeni durumu garanti eder. İki crash penceresi için T09/T21 not_run oracle eklendi. Yeni head dar delta incelemesi bekler; ürün crash testi yapılmadı.

## Nihai inceleme ve durum

[Bağımsız ajan inceleme kaydı](https://github.com/caglarkc/ai-native-language/pull/26#issuecomment-6841771708): schema_review GPT-6.1 Terra/high core `32ee0eb7df763a3f415b8d426eecb556e30d9cc5` incelemesi ve `4670eedba182c96d060ee74b4526ccff686940bb` crash delta PASS; profile_review GPT-6.1 Terra/high profil `a3dcbeed717e902facaa58ed53ae2d4e0858d35e` PASS. Açık P1/P2 bildirilmedi, ayrı insan onayı yoktur. Durum ve sözleşme başlıkları metadata güncellemesidir; kod veya ürün test sonucu değildir. CI/merge bekler; T04 hazır, G02 not_run.

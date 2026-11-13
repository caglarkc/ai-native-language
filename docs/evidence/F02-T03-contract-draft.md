# F02-T03 — inceleme kanıtı

Başlangıç main `d5f930442f41575b4e6fff6dc9293d81d3a5020b`; [issue #25](https://github.com/caglarkc/ai-native-language/issues/25). Şema, API, Java profili, bundle ve hedef/fixture sözleşmeleri tasarımdır; T03 `in_review`, commit alanı null ve G02 `not_run`. Bağımsız inceleme, CI ve diğer F02 görevleri tamamlanmadan G02 geçmez.

- [Şema önerisi](../spec/F02-T03-schema-proposal.md): binary framing, tipli P ve operation/region, sınırlar, bilinmeyen uzantılar, R/trace ve örnek byte vektörü.
- [API sözleşmesi](../spec/F02-T03-contract-draft.md), [model ve bundle](../spec/F02-T03-bundle-draft.md), [Java profili](../profiles/F02-T03-java21-draft.md) ve [öngörülen bağımsız oracle'lar](../spec/F02-T03-oracles-draft.md).
- [17 hedef/platform](../contracts/F02-T03-targets-draft.md) ve [fixture bağımlılıkları](../contracts/F02-T03-fixture-draft.md) resmi kaynaklarla adayları kaydeder; seçili sürümün varlığı kurulum veya davranış kanıtı değildir. Java, Spring, H2 ve Thymeleaf kombinasyonu F03/F05/F09'da ayrıca incelenecek. F00 capability durumları unverified ve G12 not_run kalır.
- Statik kontrol: `python3 scripts/validate_plan.py`, `python3 scripts/validate_f00_scope.py`, `python3 scripts/validate_f02_contract_draft.py` ve `git diff --check` geçti; yeni statik kontrol öneri paketinin framing, uzunluk, JSON ve SHA alanlarını ve 17 hedef kaydını inceler. Bu kontroller ürün codec/semantik testleri değildir; gelecekteki oracle'lar not_run.

D02 üç adayı karşılaştırma için korunur; 0.6B sadece harness kontrolüdür. G09 gerçek fixture için saf P yolunu gerektirir; minimal Java alt kümesi bu kapsamı kaldırmaz. Yeni ürün uygulaması, model eğitimi, GPU kiralama veya ücretli harcama yok. Gerçek model/derleyici artefaktları mevcut olmadığından bunlara hash uydurulmadı; çalıştırma sırasında sürümlü ve doğrulanmış bundle gerekir.

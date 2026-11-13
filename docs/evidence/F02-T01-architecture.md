# F02-T01 — Karar kanıtı ve sınırları

Başlangıç main `d872833820322cd3f5d05805ad8969c950101ac1`; [issue #21](https://github.com/caglarkc/ai-native-language/issues/21). [ADR paketi 0.1](../decisions/F02-T01-architecture.md), G01'de incelenmiş F01 kanıtlarını kullanarak prototip kararlarını ve bilinçli ertelenmiş ampirik seçimleri ayırır. D01–D12'nin her birinde kapsam, alternatif ve gerekçe, mevcut kanıt bağlantısı, önkoşul ve geri dönüş tetikleyicisi bulunur. Bu çalışma yeni deney veya ürün testi yapmadı; F01'in gözlemleri genelleştirilmedi.

Özellikle D02 için BPE/16 bit/koşullu temsil arasında kazanan, D05 için yeterli ürün modeli veya güçlü baseline, D06 için üretim serving ve D07 için pointer başarısı henüz kanıtlanmadı. Java frontend gerçek proje kapsamı, 17 hedef ve 289 yön, tam eğitim kaynakları ve veri hakları açıktır. T02 plan 1.1, T03 şema/API/profil ve T04 split/kör manifest ayrı, henüz yapılmamış işlerdir; G02 `not_run`. R01 kapanmaz. Yeni ücret, indirme, eğitim veya çalıştırılmış ürün testi yoktur.

Bağımsız GPT-6.1 Terra/high ajanı içerik head `7f94bda09fb98c636e39c24461310da1b8195e0c` için [incelemeyi](https://github.com/caglarkc/ai-native-language/pull/22#issuecomment-6841459805) geçti; bu ayrı insan onayı değildir. Plan bütünlüğü ve diff incelemesi, mimarinin ya da ürünün davranışsal doğrulaması değildir.

Bağımsız incelemenin iki bulgusu düzeltildi: D09 split mühürleme sahibi F02-T04 olarak belirtildi ve F07 için mühürlü split/kökenin korunması ve doğrulanması ayrıldı; D12 sıfır başarı oranı ile başarı başına maliyet/sürenin tanımsızlığı ayrıldı. Düzeltmeler yeni sabit-head incelemesinde geçti; açık P1/P2 yok.

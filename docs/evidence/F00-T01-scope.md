# F00-T01 kapsam sözleşmesi kanıtı

- Başlangıç main: `1edd2eaf59c8cd477ee5088289c0209579765cf4`.
- İş: [F00-T01 #3](https://github.com/caglarkc/ai-native-language/issues/3).
- Çıktılar: `docs/contracts/requirements.json`, `docs/contracts/language-platform-matrix.json`.
- `python3 scripts/validate_f00_scope.py`: PASS; üç senaryo, 17 benzersiz hedef, aday profiller, dört doğrulanmamış yetenek ve gereksinim/görev/test referansları kontrol edildi.
- `python3 scripts/validate_plan.py`: PASS; 16 faz, 76 görev, 16 kapı ve 17 hedef. Bu yalnız plan bütünlüğü kontrolüdür.
- Bu kontroller ürün davranışını, sürüm uyumluluğunu, model başarısını veya G00'ı doğrulamaz. Bağımsız inceleme ve PR CI bekleniyor.
- İlk bağımsız ajan incelemesinde `REQ-02` ve `REQ-05` uygulama sahipliği eşlemesinin eksik/yanlış olduğu bildirildi. Düzeltmede F09-T01 yürütme zinciri, F09-T02 orkestrasyon ve F10-T01 pilot görevi ile senaryo kabul sahipliği açıklandı. Son head yeniden bağımsız inceleme bekler.
- Bağımsız GPT-6.1 Terra/high ajanı düzeltilmiş `bdce0471f2fe0537f63d1803e23c94d180566708` head için PASS bildirdi: [inceleme kaydı](https://github.com/caglarkc/ai-native-language/pull/4#issuecomment-6837614923). Bu ayrı bir insan GitHub onayı değildir. Sonraki commit görev durumu ve kanıt metadata güncellemesidir; son head ayrıca kontrol edilecektir.

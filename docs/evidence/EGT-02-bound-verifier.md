# EGT-02 — bağımsız panel ve verifier kanıtı (inceleme adayı)

İş #95. EGT-18 verifier kodu `57cb99a0b3aa556ad0adc1a6075690a599fa7686` üzerinde bağımsız custodian tarafından, model çıktısı kullanılmadan sınandı. Bu kayıt model eğitimi, karşılaştırma veya gerçek P-Rust kabulü değildir. Aynı hesapta süreçsel görev ayrımı vardır; ayrı insan ya da ayrı hesap onayı iddia edilmez. CI/merge ve bağımsız inceleme tamamlanmadan görev durumu değiştirilmez.

Özel panel sonuçlara bakılmadan 40 özgün görevle kilitlendi; beş davranış sınıfında 8'er görev vardır. Her görevde tek hedefli 21 `replace_expr` ve 19 `replace_fn_body` bulunur; sabit özgün kaynak revizyonu ve UTF-8 span kısıtı uygulanır. Görev başına 32 vaka vardır. Beklenenler host custodian alanındadır; uygulayıcı/eğitimci yalnız son karşılaştırma için izinli görev girdilerini alır. Aynı hesap izinleri süreçsel en az dağıtım sınırıdır. Salted özel canonical panel + bağlı deneme manifesti commitment: `ede84dad17409982e968aee98d49bd121ebf7c1e68779b236300290c68478e6f`. Nonce ve ham panel özel kalır.

Ön tarama 780 panel içi, 5760 train/dev karşı ve 59040 pinli HumanEvalPack Rust alan karşılaştırmasında normalize token `SequenceMatcher(autojunk=False)` ≥0.90 için sıfır hit; azami sırasıyla 0.888889, 0.784314 ve 0.469697. Train/dev aileleri ve belirgin davranış türevleri incelendi; bu sınırlı tarama bütün anlamsal sızıntının veya bilinmeyen ön eğitim kapsamının yokluğunu kanıtlamaz. Reddedilen önceki adaylar özel alanda korunur.

Gerçek VZ üzerinde bağlanmış 40/40 referans PASS/PASS ve beş sınıftan 5/5 sabit yanlış kaynak PASS/FAIL verdi. Her deneme opak ID, sabit prompt/kaynak/tek span/driver, host expected commitment ve verifier/asset profile bağlandı; 32 kesin vaka ID'si ve u32 sonucu doğrulandı. İkinci deterministik Python hesaplaması Rust referansını yürütmeden beklenenleri üretir; ortak görev tanımından gelen ortak hata olasılığı sıfırlanmış değildir. Tek span kapısı uygulandıktan sonra yalnız doğrulanmış eylem genel verifier köprüsüne aktarıldı.

Önceki verifier bağlamında bir referans sözdizimi FAIL/FAIL verdi; düzeltilmiş aday yeniden tarandı ve yeni bağlandı. Ayrı bir yanlış kontrol ile tanısı disk rezervinde guest öncesi reddedildi; davranış reddi sayılmadı. Bu eski bağlam sonuçları yeni 40/5 sonuçlarına taşınmadı.

Bağımsız sentetik kontroller: [#98](https://github.com/caglarkc/ai-native-language/pull/98) doğrulayıcı üzerinde üç geçersiz manifest guest öncesi reddi, iki gerçek guest'te loopback dışında arayüz bulunmaması, seçili virtiofs/9p mount ve sahte host canary yokluğu, önceki guest dosyası yokluğu. Aynı sabit SHA'da ayrı bir gerçek guest'te iki bilinen Drive yolu ve seçili Google Drive/virtiofs/9p mount'ları yoktu. Bu gözlemler genel izolasyon garantisi değildir. Host overlay kontrolünde check alanında driver/vaka yokluğu ve final overlay'de sentetik expected canary yokluğu sınandı; eksik, yinelenen, fazla ID ve bozuk değer için 4/4 ret. `PYTHONDONTWRITEBYTECODE=1 python3 scripts/egt18/test_manifest.py` 8 test geçti. Gerçek guest'ler tek kullanımlıktır; host üzerinde model kaynaklı Rust yürütülmedi.

Custodian, APFS clone doğrulayıcısının merge edilmiş `bf4e598af09fa7c4f0f34a62630a87b7e1cb40c7` üzerinde `scripts/egt18` dosyalarının 40+5 denemelerindeki `57cb99a0b3aa556ad0adc1a6075690a599fa7686` ile byte-eşit olduğunu ve asset hash'lerini doğruladı. Bu son kimlikte `PYTHONDONTWRITEBYTECODE=1 python3 scripts/egt18/independent-smoke.py` tekrarında üç manifest guest öncesi reddedildi, iki taze pasif guest geçti; ayrı Drive yolu/seçili mount kontrolü üçüncü guest'te PASS/PASS verdi. Bu kontroller yalnız açıklanan yapılandırma ve yolları kapsar.

Sabit asset SHA-256: kernel `9704c5270982d8e4fabf85a9aa3a0457c130c582be47ec1b8396e784486a779a`; base `4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801`; launcher `431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532`. Verifier kaynak SHA-256:

| Kaynak | SHA-256 |
| --- | --- |
| `trial.py` | `2a9e0ac14b9fd24ec9b0e2e5be9e66faac8d6a3e76d3a0ffddf03625d863ec77` |
| `runner.py` | `c6907902c80bd1742a5fb9415d5f25da9f7e403ef7b56de5b8436165897f97e6` |
| `blackbox.py` | `dec87a27a6c5636b6a6f8b6083471e841498710b82efdf62e530dbe4eacb14f6` |
| `manifest.py` | `3e6a511904ad2d737a03410d7201decad636eae25ed377ab4af244bd05aaa2a4` |
| `overlay.py` | `6d60f2934dbde585b17f47fe4ce815408c824639e515b1c763a96237c03873e1` |
| `result.py` | `9788a1062d6eb67ef469f4c2e91dc9bdc55de65ec589b78fcbe1c8a6232dbadb` |
| `disk_budget.py` | `1f73987a49dbcd02ca635d178a4b2d837f6d187789a13253eec5f868e8cd59dc` |
| `clone_staging.py` | `e3bb460b8c34a56d2b5ffe1b6a205cacb86ad98c8f956d38f6a6a81fed5f9399` |

EGT-01 açık 144 kaynak sonrası tek guest compile `PASS/NOT_RUN`: manifest SHA-256 `40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42`, aggregate SHA-256 `9dd2916e7732c8d65edf33fc4c26334e5a889b6a1053f37772feca2773e652f4`. Bu yalnız derlemedir, davranış testi değildir.

EGT-09 CPU sözleşmesi ([#97](https://github.com/caglarkc/ai-native-language/pull/97), `2e093f6b`) tek kind/path/span ve özgün snapshot'ı doğrular; sentetik testte gerçek EGT-18 manifest adaptörünü çağırır. Bu, gerçek model veya guest orkestrasyonunun kanıtı değildir.

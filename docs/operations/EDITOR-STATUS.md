# İlk editör durumu

Bu kayıt yalnız taslak planı gösterir. 11 görevden 10'u `planned`, EDT-07 `blocked` durumundadır. Kanıt listeleri boştur. Ürün uygulaması, model üretimi, gerçek verifier veya entegrasyon testi başlatılmadı.

EDT-00 spec ve EDT-01 bağımsız fixture hazırlığı JSON bağımlılıkları bakımından hazırdır. EDT-07 gerçek D14 artefaktları, ayrı verifier hedef kanıtı ve atanmış entegrasyon sahibini bekler. Dönüştürücünün rename testi veya açık PR editör kanıtı değildir. Eğitim taslağındaki verifier ve EGT-11/19 de kabul edilmiş sayılmaz.

Yeni oturum [planı](../plan/editor/PLAN.md), [görevleri](../plan/editor/gorevler.json) ve [yönetici promptunu](../../prompts/editor/YURUTUCU_BASLANGIC.md) okur. Remote, checkout, açık PR, sabit SHA, aktif yazıcı ve yetkileri yeniden doğrular. Aktif görevleri, failure reason, kanıt, gerçek entegrasyon sahibi ve sıradaki bağımlılıksız işi bu kayda işler.

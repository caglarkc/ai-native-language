# Eğitim durumu ve devam kaydı

İki aşamalı plan başlangıcı. EGT-00/01 kanıtı PR #72'de, EGT-18 araştırması [iş #73 ve VZ denemesinde](../evidence/EGT-18-vz-probe.md) kayıtlıdır. Görevlerin güncel durumu görev JSON'undadır. Demo için Mistral-Nemo-Instruct-2407 önerildi. Qwen/Qwen4-35B-A3B kullanıcı tarafından ikinci aşama hedefi seçildi. Hiçbir model ağırlığı indirilmedi, eğitim veya model testi yapılmadı.

A100 veya G4 birincil kullanım için kullanıcıca kabul edildi. [Canlı gözlem](2026-12-18-colab-donanim-gozlemi.md) G4 yerine A100 80 GiB gösterdi. Bu gözlem herhangi bir profilin eğitim için fit olduğunu kanıtlamaz. A100 40 GiB dahil her gerçek tahsis ayrıca sınanır. G4 belleği ölçülmedi ve aktif eğitim oturumu yoktur. Kullanıcı yaklaşık 20 saat bekliyor, ayrı harcama yetkisi verilmedi. F00 geçerlidir. T4 veya L4 yalnız ana hat sonrası ayrı sınırlı taşınabilirlik smoke önerisidir.

CPU hazırlık görevleri bağımsız başlayabilir. Gerçek P-Rust kabulü EGT-11'de harici dönüştürücü ve downstream editör sözleşmesini bekler. Entegrasyon sahibi henüz atanmadı. Qwen geçişi EGT-10/11 ve kullanıcı go ister. [Plan](../plan/egitim/PLAN.md), [görevler](../plan/egitim/gorevler.json), [D16](../decisions/D16-egitim-adayi-ve-colab.md) ve [inceleme promptu](../../prompts/egitim/BAGIMSIZ_PLAN_INCELEME.md) temel kaynaklardır. Yeni oturum canlı durum ve yetkileri doğrular.

EGT-03'ün dar CPU ortam/checkpoint kanıtı PR #78'de bağımsız inceleme ve CI ile merge edildi; gerçek Colab profil ve model doğrulaması sonraki kapılardadır. EGT-18 [sentetik VZ ve black-box köprü kanıtı](../evidence/EGT-18-trusted-cargo-smoke.md) dar setup/self-smoke kapsamında kabul edildi; gerçek panel ve model çıktıları denenmedi. EGT-02 bağımsız yalıtım, canary ve emanetçi kabulü bekliyor.

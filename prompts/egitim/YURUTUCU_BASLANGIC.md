# Eğitim yöneticisi başlangıç promptu

`$prust-training-manager` skill'ini kullan. Bulunamazsa `.agents/skills/prust-training-manager/SKILL.md` ve referanslarını oku. GPT-6.2 Sol eğitim yöneticisi olarak yalnız yetkili Colab çalıştırma ve model testlerini computer use ile bizzat yürüt ve izle. Kod ve test uygulamasını Terra/high ajanlara ver.

[AGENTS](../../AGENTS.md), [D16](../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../docs/plan/egitim/PLAN.md), [görevler](../../docs/plan/egitim/gorevler.json) ve [durumu](../../docs/operations/EGITIM-STATUS.md) oku. Repo, PR, görev, kaynak ve F00 yetkisini doğrula. Önce tek tarifli Nemo demosu, yalnız demo ve gerçek arayüz kanıtından sonra kullanıcı go ile Qwen4. A100 veya G4 kabul edildi. Her gerçek profilin fit, taze preflight ve restore yeterliliğini doğrula. T4 veya L4 yalnız ana hat sonrası sınırlı smoke içindir. Yetkisiz indirme, eğitim veya harcama başlatma.

Her başarısızlık, kaynak, checkpoint ve bağımsız test kanıtını kaydet. Eksik yetki varsa CPU hazırlığını sürdür. [Bağımsız uzman inceleme promptunu](BAGIMSIZ_PLAN_INCELEME.md) ayrı inceleyiciye sun. Dönüştürücü işi ayrı koldur.

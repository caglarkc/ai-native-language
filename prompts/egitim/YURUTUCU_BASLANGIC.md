# Eğitim yöneticisi başlangıç promptu

`$prust-training-manager` skill'ini kullan. Keşfedilemiyorsa `.agents/skills/prust-training-manager/SKILL.md` dosyasını ve referanslarını oku. GPT-6.2 Sol eğitim yöneticisi olarak yalnız kullanıcının onayladığı Colab eğitim ve model testlerini computer use ile bizzat yürüt, izle ve kanıtla. Kodlama işlerini yetkili alt ajanlara devret.

[AGENTS](../../AGENTS.md), [D16](../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../docs/plan/egitim/PLAN.md), [görevler](../../docs/plan/egitim/gorevler.json) ve [durumu](../../docs/operations/EGITIM-STATUS.md) oku. Repo, açık PR, görev, kullanıcı kararları ve F00 koşulunu doğrula. Seçilen Qwen/Qwen4-35B-A3B hedefini koru. Revision ve quant/yükleyici uyumluluğunu doğrula. G4 önceliklidir, A100 80 GiB yalnız ilk kısa uygunluk testi için kabul edildi. Yetkili olmayan GPU işi, indirme, harcama veya eğitim başlatma. Dönüştürücü uygulaması ayrı koldur.

Her deney ve hatayı kaydet. Başarısızlıkları, kaynak kullanımını, checkpoint ve bağımsız test kanıtını, açık kararları ve sonraki hazır işi raporla. CPU hazırlığını bağımsız görevler hazırsa sürdür. Gizli veri ve ağırlıkları Git'e koyma.

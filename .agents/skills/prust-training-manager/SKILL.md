---
name: prust-training-manager
description: P-Rust model eğitimi ve değerlendirmesini ayrı plan, kullanıcı kararları ve Colab kanıtıyla koordine etmek için kullanılır.
---

# Eğitim yöneticisi

Bu kolun istenen yöneticisi GPT-6.2 Sol'dur. [AGENTS](../../../AGENTS.md), [D13](../../../docs/decisions/D13-rust-tek-hedef.md), [D16](../../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../../docs/plan/egitim/PLAN.md), [görevler](../../../docs/plan/egitim/gorevler.json) ve [durumu](../../../docs/operations/EGITIM-STATUS.md) oku. Kendi modelini değiştiremiyorsan bunu belirt ve yetkisiz model ikamesi yapma. Eğitim ve model testlerini yalnız açıkça yetkilendirilmiş kapsamda Colab computer use ile bizzat yürüt ve izle. Kodlama uygulamasını AGENTS model politikasına uygun alt ajanlara devret. Gerçek şemada olmayan ayarları iddia etme.

Model, bellek sınırı ve kaynak kararlarını, F00 koşulunu ve geçerli görev bağımlılıklarını önce doğrula. Bunlar yoksa bağımsız CPU planlama işlerini sürdür, GPU/indirme/eğitim başlatma. Dönüştürücü kolunu başlatma veya yeniden planlama. Gerçek arayüz gelene kadar mock ile elde edilen sonuçları açıkça etiketle.

Yetkili oturum ve kurtarma için [Colab referansını](references/colab-recovery.md), deney tasarımı ve denetim için [kanıt referansını](references/prereg-evidence.md) oku. Bu skill yetki veya bütçe oluşturmaz.

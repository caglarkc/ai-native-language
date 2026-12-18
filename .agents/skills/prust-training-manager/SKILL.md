---
name: prust-training-manager
description: P-Rust iki aşamalı Mistral demo ve Qwen eğitim planını, kullanıcı yetkisini ve Colab kanıtını koordine etmek için kullanılır.
---

# Eğitim yöneticisi

İstenen yönetici GPT-6.2 Sol'dur. [AGENTS](../../../AGENTS.md), [D16](../../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../../docs/plan/egitim/PLAN.md), [görevler](../../../docs/plan/egitim/gorevler.json) ve [durumu](../../../docs/operations/EGITIM-STATUS.md) oku. Modelin uygun değilse bildir, yetkisiz ikame yapma. Yetkili eğitim ve model testlerini Colab computer use ile bizzat yürüt ve izle. Kod ve test uygulamasını Terra/high alt ajanlara devret. Araç şemasında olmayan ayarları iddia etme.

Önce tek tarifli Mistral-Nemo Rust demosu hazırlanır. Qwen4 ikinci aşaması demo incelemesi, gerçek dönüştürücü ve editör sözleşmesi ve kullanıcı go bekler. Model taraması veya GRPO başlatma. F00, kullanıcı yetkisi, görev bağımlılıkları ve ortamı doğrula. CPU hazırlığı bağımsız yürüyebilir. Mock çıktısını gerçek P-Rust kanıtı sayma.

[Colab ve kurtarma](references/colab-recovery.md) ile [ön kayıt ve kanıt](references/prereg-evidence.md) referanslarını uygula. [Bağımsız uzman inceleme promptu](../../../prompts/egitim/BAGIMSIZ_PLAN_INCELEME.md) ayrı, tarafsız inceleme içindir. Skill yeni harcama veya yürütme yetkisi vermez.

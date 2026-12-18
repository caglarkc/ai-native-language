# D16 — İki aşamalı eğitim ve Colab yönü

2026-12-18 kullanıcı yönü. Önce küçük bir demo ve test paketi hazırlanır. Demo incelendikten sonra kullanıcı devam kararı verirse Qwen4 aşamasına geçilir. [D13](D13-rust-tek-hedef.md), [D14](D14-donusturucu-kapsami.md), D15 ve v0.1 dosyaları değiştirilmez.

## Model ve yönetim

Kullanıcının yetkilendirdiği seçim kapsamında demo için [Mistral-Nemo-Instruct-2407](https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407) önerildi. 12B dense, BF16 safetensors ve Apache-2.0 lisanslı bir instruction modelidir. [Mistral açıklaması](https://mistral.ai/news/mistral-nemo/) çok dilli ve kod verisinden bahseder. Rust üstünlüğü iddia edilmez. Demo tek GPU'da frozen BF16 backbone, PEFT LoRA ve TRL SFT kullanır. Somut model/tokenizer revision ve sürümler uygulamadan önce pinlenir.

Kullanıcı ikinci aşama hedefi olarak [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) seçti. Demoda Qwen indirilmez veya eğitilmez. İkinci aşamada yeni checkpoint ve adapter, ayrı uygunluk testi ve kullanıcı devam kararı gerekir. [Unsloth 4-bit türevi](https://huggingface.co/unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit) ve [eğitim rehberi](https://unsloth.ai/docs/models/qwen4/train) henüz bu projede sınanmamış aday yoldur. İki modelin adapter'ları aktarılmaz.

Eğitim yöneticisi GPT-6.2 Sol'dur. Yetkili Colab eğitim ve model testlerini computer use ile bizzat yürütür. Kod ve test uygulamasını AGENTS politikasındaki Terra/high alt ajanlara devreder. Kullanıcı G4'ü öncelikli istedi. [Canlı gözlem](../operations/2026-12-18-colab-donanim-gozlemi.md) G4 yerine A100 80 GiB verdi. Kullanıcı bu profili yalnız ilk kısa uygunluk testi için kabul etti. Eski A100 40 GiB gözlemi eşdeğer onay değildir. G4 gerçek tahsisi ölçülmedi. Daha uzun demo veya farklı profil için geçerli yetki ve F00 koşulları doğrulanır.

Kullanıcı yaklaşık 20 saat bekliyor ve bu planlama için ayrı parasal bütçe vermedi. Önerilen sayaç tüm denemeler, kesintiler, devamlar ve kendi tahsisli boşta oturumlarımızın duvar süresidir. 20 saate gelmeden durulur. Mevcut gözlem süresi kesin kaydedilmediği için belirsizlik olarak dahil edilir. Ön ödemeli CU da kaynak kullanımıdır. Satın alma veya geniş ücret yetkisi çıkarılmaz. [Plan](../plan/egitim/PLAN.md) altı saatlik demo penceresini önerir, bu bir yetki veya süre garantisi değildir.

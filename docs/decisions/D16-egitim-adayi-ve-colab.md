# D16 — Eğitim adayı ve Colab yönü

Durum 2026-12-18 itibarıyla kullanıcı hedef modeli ve kısa uygunluk testi profilini seçti, checkpoint ve kaynak koşulları açık. Bu kayıt [D13](D13-rust-tek-hedef.md) ve [v0.1](../spec/P-RUST-v0.1.md) dosyalarını değiştirmez.

## Kullanıcı yönü

Ayrı yönetici GPT-6.2 Sol olsun. Colab'ı computer use ile kullanarak onaylı eğitim ve model testlerini kendisi yürütsün ve izlesin. Uygulama görevlerini AGENTS politikasındaki kodlama alt ajanlarına versin. Kullanıcı hedefi `Qwen/Qwen4-35B-A3B` olarak seçti. G4 önceliklidir. A100 80 GiB yalnız ilk kısa uygunluk testi için kabul edildi. Bu talep GPU başlatma, checkpoint indirme, harcama veya eğitim yetkisi değildir.

## Seçilen hedef ve önerilen artefakt

Seçilen hedef resmi [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) modelidir. İlk eğitim artefaktı olarak [Unsloth 4-bit türevi](https://huggingface.co/unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit) önerilir. Değişmez checkpoint revision ve quant/yükleyici uyumluluğu EGT-04–06 kapsamında doğrulanacaktır. Resmi model post-trained ve Apache-2.0 lisanslıdır. [Qwen4 kaynakları](https://github.com/QwenLM/Qwen4) ve [mimari açıklaması](https://huggingface.co/blog/qwen4) yaklaşık 35B gövdeye ek 20,5B PLE embedding ve yaklaşık 3,8B aktif parametre tarif eder. Aktif parametre sayısı bellekte bulunması gereken ağırlıkları sınırlamaz. 4-bit dosyaların bildirilen 45,4 GB büyüklüğü çalışma zamanı VRAM ölçümü değildir. Yaklaşık 40 GB'ta host offload fizibilitesi ölçülmeden varsayılmaz. BF16 türevinde yaklaşık 113,7 GB checkpoint, 96 GB'ta tümünün GPU'da tutulmasını dahi olanaksız kılar. Bu değerler kaynak ve sürümle tekrar doğrulanmalıdır.

[Transformers Qwen4 dokümanındaki](https://huggingface.co/docs/transformers/main/en/model_doc/qwen4) 27B örneği, 18 Aralık itibarıyla indirilebilir resmi checkpoint olarak doğrulanmadı. Onay veya otomatik alternatif sayılmaz. Daha küçük resmi bir Qwen yalnız açıkça etiketlenmiş isteğe bağlı araç zinciri denemesidir. Hedef modelin değiştirilmesi kullanıcı kararıdır.

## Donanım ve açık kararlar

[18 Aralık gözlemi](../operations/2026-12-18-colab-donanim-gozlemi.md) G4 isteğine karşılık 80 GiB A100 fallback gösterdi. G4 kapasitesi ölçülmedi. Kullanıcı A100 80 GiB profilini yalnız ilk kısa uygunluk testi için kabul etti. A100 40 GiB eşdeğer olarak onaylanmadı.

[Google Cloud G4](https://docs.cloud.google.com/compute/docs/accelerator-optimized-machines#g4-vms) tam RTX PRO 6000 Blackwell için 96 GB ve kesirli yapılandırmalar tarif eder. Bu, [Colab](https://research.google.com/colaboratory/faq.html) üzerinde GPU türü, bellek, oturum veya erişim garantisi değildir. D13'ün 40–48 GB tasarım zarfı ile gerçek çalışma zamanı tahsisi ayrı kaydedilir. İlk yetkili oturumda indirmeden önce GPU adı, toplam/boş bellek, sürücü, CUDA capability, RAM, disk ve birimler ölçülür. G4 kullanılabilirliği ve gerçek tahsisi açık kalır. A100 80 GiB kabulü kapsamlı eğitim yetkisi değildir.

Kullanıcı donanım gözleminden sonra Qwen4-35B-A3B hedefini seçti. Somut checkpoint revision ve eğitim artefaktı henüz sabitlenmedi. Kullanıcı yaklaşık 20 saatlik çalışma süresi bekliyor ve bu planlama için ayrı parasal bütçe vermedi. Koruyucu öneri, tüm deneme, hata, devam ve kendi oturumlarımızdaki boşta beklemeyi kapsayan toplam tahsisli duvar süresini saymak ve 20 saate gelmeden durmaktır. Ön ödemeli CU da kaynaktır. Satın alma veya geniş ücret yetkisi çıkarılmaz. F00 kararı ve AGENTS bütçe sınırları geçerlidir. [Eğitim planı](../plan/egitim/PLAN.md) teknik önerileri ve koşullu deneyleri içerir.

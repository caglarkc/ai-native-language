# Colab çalıştırma ve kurtarma

[D16](../../../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../../../docs/plan/egitim/PLAN.md), [Colab FAQ](https://research.google.com/colaboratory/faq.html) ve [Trainer checkpoint rehberi](https://huggingface.co/docs/transformers/en/trainer_recipes) geçerlidir. F00 ve kullanıcı yetkisini kontrol et. Kullanıcı A100 veya G4 ailesini kabul etti. Gerçek tahsis için fit, taze preflight, restore ve mevcut kaynak yetkisi doğrulanır. OAuth/giriş için computer use takeover kullan. Kimlik bilgisi girme, yalnız proje alanını kullan.

İndirmeden önce run ID, GPU adı/toplam ve boş bellek, sürücü, CUDA capability, RAM, disk, kullanıcı yetkisi ve kaynak sınırı kaydet. Nemo için pinli revision'dan yalnız config/tokenizer/index ve indeksli HF shard allowlist kullan. Generation config ve special tokens map de allowlist içindedir. Consolidated kopyayı indirme. Oturum başı ve sonunda erişilebiliyorsa CU bakiyesini özel kaydet, kaynak tükenmeden dur. Tahsisli duvar süresini kesinti ve boşta süre dahil kaydet. İlk gözlem süresi için güvenli üst sınır kurulamıyorsa kalan pencereyi kullanıcıyla yeniden belirle. Önerilen toplam 20 saat sınırına gelmeden, kayıt için yeterli süre bırakarak dur.

Her checkpoint model/tokenizer revision ve hash, kod commit'i, ortam, veri/split, config, seed/RNG, optimizer, scheduler, global step ve sampler state ile bağlanır. Staging kopyasını doğrula, immutable kopya ve checksum sonrası commit marker yaz. Önceki iyi checkpoint'i koru. Adapter export warm start'tır, tam resume değildir. Yalnız ayrık ve atılacak sentetik smoke'ta kontrollü kesinti, taze runtime restore ve önceden belirlenmiş toleransla kesintisiz birkaç adım karşılaştırması yap. Eksik marker ve bozuk hash testleri başarısız olmalı. Sentetik adapter ve optimizer asıl eğitime aktarılmaz. Uzun çalışmaya restore kanıtı ve EGT-17 profil/yetki/ölçülmüş ETA kapısı olmadan geçme. Profil veya yazılım değişirse yeni preflight ve restore paritesi gerekir.

| Tetikleyici | İlk işlem ve sınır |
|---|---|
| Profil farklı veya bellek yetersiz | A100/G4 ve gerçek VRAM ile yetkiyi kontrol et. Yeni profilde fit ve restore testini tekrarla. Sınırlar karşılanmazsa dur. |
| UI/transport kopması | Aynı PID ve run ID çalışıyor mu kontrol et. Aktifse yeniden bağlan, ikinci koşu açma. |
| VM kaybı veya kapasite yok | Son iyi marker ve hash'i doğrula. Yetkili profilde süre varsa aynı run'a devam et, yoksa dur. |
| CUDA veya host OOM | Peak VRAM/RAM ve hata kaydet. Model, precision ve hiperparametre değiştirme. Sınırlı tek çevresel tekrar başarısızsa dur. |
| Disk, indirme, Drive veya hash hatası | Boş alan ve checksum doğrula. Eksik kopyayı kullanma. Yalnız kendi staging dosyanı temizle. OAuth için kullanıcıya takeover ver. |
| pip/kernel uyuşmazlığı | Pinleri ve hatayı kaydet. Yalnız aynı pinli ortamda tek çevresel tekrar yap, sürerse dur. |
| Nonfinite loss veya durmuş adım | Durdur, hata ve son iyi checkpoint'i koru. Aktif PID'yi kontrol et. Hiperparametre kurtarma denemesi açma. |
| Pencere veya kota bitiyor | Checkpoint süresi için erkenden dur. Yeni kayıt tamamlanmazsa önceki doğrulanmış checkpoint'i koru. |

Bir çevresel tekrar üst sınırdır ve başarısızlık olarak raporlanır. Yeni run, model, quant, seed veya yöntem sessizce seçilmez. Anti-idle, zorunlu taşıma veya yeni hesap kullanma. Yalnız kendi süreç ve kaynaklarını kapat.

# Colab çalıştırma ve kurtarma

Kaynaklar [D16](../../../../docs/decisions/D16-egitim-adayi-ve-colab.md), [plan](../../../../docs/plan/egitim/PLAN.md), [Colab FAQ](https://research.google.com/colaboratory/faq.html) ve [Trainer checkpoint rehberi](https://huggingface.co/docs/transformers/en/trainer_recipes). Kullanıcı yetkisi ve F00 koşulu doğrulanmadan çalışma başlatma. Ön ödemeli CU tüketimi de kaynaktır. OAuth/giriş için computer use takeover kullan, kimlik bilgisi veya token girme. Yalnız onaylı proje klasörünü kullan.

İndirmeden önce run ID, yetki ve kaynak sınırı, `nvidia-smi` GPU adı/toplam ve boş bellek/driver, torch CUDA capability, RAM, disk ve birimleri kaydet. Gerçekte ayrılan donanım G4 adıyla garanti edilmez. Kullanıcının sınırı veya onayıyla uyuşmuyorsa dur. Yaklaşık 20 saat önerilen toplam sınırdır. Kendi oturumlarında tüm tahsis edilmiş duvar süresini, başarısızlık, devam ve boşta geçen süre dahil topla ve sınıra gelmeden dur. Satın alma veya geniş ücret yetkisi çıkarma.

Her checkpoint model, tokenizer, base/quant revision ve hash, kod commit'i, bağımlılıklar, CUDA/driver, veri ve split hash'leri, config, seed/RNG, optimizer, scheduler, global step ve sampler state ile bağlanır. Yerel staging sonrası immutable kopya ve checksum doğrulaması tamamlanınca commit marker yaz. Önceki iyi checkpoint'i koru. Adapter export warm start'tır, tam optimizer/RNG resume değildir. GRPO rollout grup/faz sınırı ve idempotent reward logları tekrar sayımı önler. Uzun koşudan önce kontrollü kesinti ve yeni runtime restore ile kesintisiz birkaç adımı önceden ilan edilmiş toleransla karşılaştır.

Transport kopmasında önce aynı PID/run hâlâ çalışıyor mu kontrol et, ikinci iş başlatma. VM recycle veya kapasite kaybında son doğrulanmış checkpoint'ten yalnız yetki ve tahsis uygunsa devam et. VRAM/host OOM, nonfinite loss, kernel veya pip uyumsuzluğu, disk/Drive kotası, bozuk checkpoint ve süre sınırında hata ve kaynak ölçümlerini koru. Önceden kayıtlı sonlu yeniden denemeler ve tek değişkenli tanılar tükenirse dur. Bozuk checkpoint yerine önceki iyi sürümü doğrula. Otomatik model, precision, hesap veya cihaz değiştirme. Eski CI başarıları eğitim kanıtı değildir. Anti-idle, zorunlu taşıma, yeni hesap veya yetkisiz kullanıcı oturumu müdahalesi yapma. Yalnız kendi iş süreç ve kaynaklarını kapat.

## Tetikleyici ve sınırlandırılmış müdahale

Her trial öncesi ön kayıtlı sayı ve süre sınırını belirle. Öneri en fazla üç micro deneme ve 30 dakikadır. Hiçbir tekrar toplam tahsis penceresini aşamaz. Tekrarlar başarısız sonuç olarak korunur.

| Tetikleyici | İlk işlem | Sınırlı kurtarma veya durma |
|---|---|---|
| G4 yok veya profil uyuşmuyor | Tahsis ve kullanıcı iznini kontrol et | Yalnız A100 80 GiB ilk kısa preflight için kabul edilmiş. A100 40 GiB veya geniş eğitim için dur, izinli alternatif varsayma |
| UI kayboldu veya bağlantı koptu | Aynı run ID ve PID aktif mi gözle | Aktifse yeniden bağlan ve ikinci iş açma. VM yoksa son doğrulanmış checkpoint ile yetkili yeniden başlatma değerlendir |
| VM geri alındı veya kapasite yok | Oturum ve son marker/hash durumunu doğrula | Onaylı profil ve süre içinde son iyi kayıttan devam et. Yoksa bekleme süresini de say ve dur |
| CUDA OOM | Hata, allocated/reserved peak ve giriş uzunluğunu kaydet | Yalnız ön kayıtlı tek knob ve deneme sınırı ile kısa tekrar. Model/precision sessiz değiştirilmez |
| Host OOM | RAM, offload ve süreç durumunu kaydet | Son iyi kayda dön. Önceden ilanlı tek knob yeterli değilse dur |
| Disk, indirme veya Drive kota/hash sorunu | Boş alan, tamamlanma ve checksum doğrula | Kısmi artefaktı kullanma. Yalnız kendi staging çıktısını temizle, kullanıcı verisini koru. Kota/yetki sürerse dur |
| OAuth veya Drive erişimi yok | Gizli bilgi girmeden durumu göster | Kullanıcıya takeover devret. Yetki verilmezse bekleyen işi durdur |
| pip, CUDA veya kernel uyuşmazlığı | Pin ve gerçek sürümleri kaydet | Taze ortamda yalnız pinli çözümü sınırlı tekrar et. Devam ederse dur ve bağımsız kod ajanına devret |
| NaN veya nonfinite loss | Anında durdur, trial ve son iyi checkpoint'i koru | Seed ve veriyi sabitleyip ön kayıtlı tek değişkenli tanı yap. Tekrar sınırında dur |
| İlerleme durmuş | PID, adım/log zamanı ve kaynakları kontrol et | Önceden kaydedilmiş watchdog süresi sonunda güvenli durdur. Çift çalışma veya anti-idle yapma |
| Süre penceresi dolmak üzere | Kalan duvar süresi ve checkpoint ETA'sını kontrol et | Son iyi checkpoint korunacak kadar erken dur. Kaydetme tamamlanamazsa önceki doğrulanmış kayda dön |

İlk smoke yalıtılmış onaylı ortamda birkaç sabit örnek, tek learner ve sınırlı adımla yapılır. Loglarda run/step ve kaynak ölçümleri bulunur. Uzun koşudan önce kontrollü kill ile eksik staging, bozuk hash ve eski marker negatif testlerini çalıştır. Yeni runtime'da son iyi checkpoint'i doğrula, optimizer/scheduler/RNG/sampler ve global step geri yükle, kesintisiz referansla ön kayıtlı toleransta birkaç adımı karşılaştır. GRPO'da yarım rollout grubunu yeniden sayma. Restore başarısızsa uzun koşuya geçme. Checkpoint yazma süresini pencereden ayır ve son güvenli durdurma zamanını önceden hesapla.

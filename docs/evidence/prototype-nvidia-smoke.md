# Deneysel prototip: tek NVIDIA endpoint denemesi

13 Kasım 2026'da kullanıcı yetkisiyle `nvidia/nemotron-3.5-super-vl-120b-a12b` modeline [NVIDIA entegrasyon endpoint'i](https://integrate.api.nvidia.com/v1/chat/completions) üzerinden **bir** istek gönderildi. Sınır `max_tokens=500`, `reasoning_effort=none`, akış kapalıydı. Modele yalnız sentetik boş P grafiği, genel prototip sistemi ve iki tamsayı üzerinde aritmetik isteyen Türkçe görev verildi. Özel kaynak, sealed veri veya kullanıcı anahtarı model girdisi olarak gönderilmedi. Anahtar yalnız tek seferlik bellek içi aktarımda kullanıldı; anahtar, HTTP yetki başlığı ve ham istek kaydedilmedi.

Model çıktısı yapılandırılmış P önerisi olarak doğrulandı, Java diff'i gösterildi; dört sentetik örnek bağımsız grafik değerlendirmesinde geçti. Ardından ayrı `apply` işlemi yapıldı ve üretilen Java 21 kaynağı `javac -proc:none --release 21` ile derlenip aynı dört örnekle çalıştırıldı. Toplam gözlenen süre **2.804 saniye**; ağ çağrısı, doğrulama ve yerel derleme/çalıştırmayı içerir, yalnız model gecikmesi değildir. Bu tek örnek modelin genel kalitesini, tüm Java'yı veya G03'ü kanıtlamaz.

[NVIDIA katalog kartında](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) ücretsiz endpoint kullanılabilirliği belirtilir. Bu koşu sırasında hesap faturası, kalan kredi veya gerçek giriş/çıkış tokenları bağımsız ölçülmedi; dolayısıyla gerçekleşen maliyet veya token sayısı iddia edilmez. İşlem yeniden denenmedi; ek çağrı için ayrıca yetki gerekir.

Task-owned yerel sonuçlar `.agent-local/prototype-nvidia-obsjyd9t/` altında tutulur; Git'e alınmaz. SHA-256:

| Artefakt | SHA-256 |
| --- | --- |
| `program.p` | `884cb7825c698a8b55b37d92172a824d328f13c955db44c93c3f68952e40a6ab` |
| `proposal.json` | `4d51d6bfc080080ca79fef414ee7ff7c0ad3f06328a068a31ee13cfbaffd33f2` |
| `Program.java` | `7315b4827247b384cb81d30c14aaca35dfbbd2a37a33fcff73b298f669307612` |
| `result.json` | `8a1b6f578cd37d5b0df6aae63f739a2b8fb31df888a0ae434cc9cb21b38429ce` |

Geçici FIFO, runner, derlenmiş class ve smoke kaynak dosyası iş bittikten sonra kaldırıldı. Gerçek ham model HTTP yanıtı veya token kullanım makbuzu saklanmadı; `proposal.json`, doğrulanmış model önerisinin normalize edilmiş temsilidir.

## İnceleme ve CI notu

Bağımsız ajan `72f01a967d8daeeaa34ee30b6653a01f7710c793` üzerinde 11 test, saklı program/öneri/Java hashleri ve dört ek Java davranışı için PASS bildirdi. Ham HTTP yanıtı veya sağlayıcı usage makbuzu olmadığı için gerçek model çağrısı bu kayıtta yalnız uygulayıcı ajan ve yöneticinin gözlemine atfedilir; bağımsız inceleme o çağrının ham HTTP kaydını doğrulamadı. Hesap faturası ve token kullanımı bilinmiyor; atıflı ajan incelemesi ayrı insan onayı değildir.

[PR39 Plan integrity ilk koşusu](https://github.com/caglarkc/ai-native-language/actions/runs/43387268810/attempts/1) `test_signal_cancel` için boş stdout'un JSON olarak ayrıştırılmasıyla FAIL verdi (19 testten 1 hata). Aynı head'de yalnız başarısız işin ikinci koşusu SUCCESS oldu; ilk hata ve nedeni belirsizliği silinmez. Eski test, SQLite WAL dosyası görülünce 100 ms bekleyip SIGTERM gönderiyordu; WAL `Ledger` kurulurken oluşur, signal handler daha sonra `Ledger.run` içinde kurulur. Kontrollü sentetik deneyde `Ledger.run` öncesi gecikme eklenip WAL sonrası SIGTERM verildiğinde süreç -15 ile ve sıfır stdout/stderr ile bitti: bu mekanizmanın mümkün olduğunu gösterir, fakat CI logu sinyalin tam anını veya child exit kodunu kaydetmediğinden ilk CI hatasının kök nedeni kanıtlanmış değildir.

Test fixture'ı dar kapsamda düzeltildi: watchdog'un başlattığı gerçek child hazır işareti bırakmadan SIGTERM gönderilmez. Child yalnız `Ledger.run` signal handler'ları kurulduktan sonra başlatıldığı için işaret handler/yürütme readiness kanıtıdır; gelmezse test hata verir. Üretim metrics kodu değiştirilmedi. `test_signal_cancel` 10 ayrı süreçte 10/10 PASS, prototip 11 test PASS; plan ve F00 veri politikası doğrulayıcıları PASS.

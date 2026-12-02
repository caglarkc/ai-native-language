> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# F02-T01 — Mimari kararlar D01–D12

Sürüm: ADR paketi 0.1, 2026-11-13. Durum: **incelemede**; yalnız Java 21 araştırma/prototip mimarisi ve belirtilen ürün değişmezleri için. Başlangıç main `d872833820322cd3f5d05805ad8969c950101ac1`; [issue #21](https://github.com/caglarkc/ai-native-language/issues/21). G01 araştırma kapısı geçti; bu kararlar ürün uygunluğu veya G02 geçişi değildir. Her kararın sahibi teknik liderdir; değişiklik sürümlü ADR ve etkilenen kapıların yeniden koşulmasını gerektirir. 0.1 burada karar paketinin sürümüdür; henüz şema, API, codebook, profil veya veri mühürü değildir.

## Bağlayıcı sınır ve uygulama sırası

P açık yürütme semantiği taşıyan kalıcı ortak programdır; R kaynak biçimi, yorum ve köken için yardımcıdır. Desteklenen P, bildirilmiş bağımlılıklarıyla R olmadan hedefe üretilebilir. Depolama, semantik ve model olayı ayrı sürümlenir. Desteklenmeyen anlam sessizce yaklaşık çevrilmez: doğrulanmış köprü veya açık ret; kaynak fallback'i ayrı kaydedilir ve saf P başarısı değildir. Türkçe istek, yeni algoritma/özellik ve 17 hedefin dört ayrı yeteneği ürün hedefinde kalır. Bu kararlar yalnız 0.1 için uygulanabilir seçimlerdir; 17 dil desteği iddiası değildir.

T02 plan ve iş sahiplerini; T03 şema/API/hata, codebook/model/derleyici birlikte sürümünü ve minimum Java profilini; T04 repo/zaman ayrımını ve kör manifesti ayrı teslim eder. G02 bunlar ve deney protokolü tutarlı incelenmeden geçmez. F03 ve sonraki uygulama kapı önkoşullarını atlamaz. Aşağıdaki ileri testler planlanmış, çalıştırılmış test değildir.

## D01 — Semantik yapı

**Seçim:** Prototip için uygulama altyapısından bağımsız, tipli yüksek seviyeli grafik/bölge ve dil profilleriyle tanımlanan küçük özel semantik çekirdek; bağlama, etkiler ve bildirilen bağımlılıklar açık. Kaynak sadakati R'de tutulur; semantik R'ye dayanmaz. Java 21 doğrulanmış bir dil profili olarak çekirdeği sınayacaktır. Semantik sınır T03'te tarif edilir, uygulama F04'tedir.

**Alternatif ve gerekçe:** MLIR dialect altyapısını ilk prototipin zorunlu depolama/çalışma standardı seçmiyoruz: F01 fixture sayımı kaynak eşlemesi, istisna ve bağımlılık karşılaştırması veya MLIR maliyetini ölçmedi. Bu, MLIR'ın teknik olarak yetersiz olduğunu göstermez. Altyapı değişebilir; P'nin anlamı değişmemelidir. [F01 araştırması](F01-T01-representation.md), [deney sınırı](../evidence/F01-T01-representation.md).

**Önkoşul ve geri dönüş:** T03 semantik ve migration sözleşmesini belirler; F04 bağımsız semantik/bağlama, roundtrip ve R'siz üretim oracle'larıyla doğrular. Tip/scope, exception/etki veya kaynak eşlemesi örnekleri korunamazsa karşı örneği küçült, özel çekirdeği düzelt veya aynı fixture'larla MLIR'ı karşılaştır; anlamsal değişikliğe yeni sürüm ve migration ver.

## D02 — Binary ve model birimi

**Seçim:** Semantik P, sürümlü kalıcı codec ve model olayları ayrı arayüzlerdir. 0.1, adayların aynı P ve aynı görev üzerinde değiştirilebilir adapter'larla denenmesini öngörür. BPE kontrolü, atomik 16 bit ve koşullu alan/pointer kolları korunur; tek bir üretim kazananı seçilmez. Alan başlıkları, literal, metadata ve pointer maliyeti dahil edilir.

**Alternatif ve gerekçe:** En az byte veya token sayan gösterimi şimdi sabitlemek reddedilir; F01 yalnız küçük ve temsile yanlı sentetik depolama sayımlarıdır, öğrenme veya GPU/süre karşılaştırması değildir. [F01 adayları](F01-T01-representation.md), [ham kapsam](../evidence/F01-T01-representation.md).

**Önkoşul ve geri dönüş:** T03 sürüm ve uyumluluk arayüzü, F04 codec doğruluğu, F06 olay protokolü, F07 mühürlü veriden sonra F08 aynı örnek/eşit hesap karşılaştırmasını hazırlar. Doğruluk, bağlama veya maliyet aleyhine sonuçta aday kapatılır/değiştirilir, aynı P korunur; eski codec için sürümlü migration/geri okuma gerekir. F08 öncesi kazanım ilanı yok.

## D03 — Java frontend

**Seçim:** Java 21 üzerinde JVM referans yolu: javac tip/bağlama ve build girdileri, OpenRewrite LST kaynak koruma adayı; üretim kabulü eksiksiz bağlama ve açık diagnostics kontrolüne bağlıdır. R'siz P üretimi ve R ile değişikliksiz byte eşitliği ayrı test edilir. Eksik bağımlılık veya çözümlenmemiş tip başarı sayılmaz.

**Alternatif ve gerekçe:** Yalnız javac AST'nin kaynak koruduğunu varsaymak veya yalnız LST parse exit koduna güvenmek reddedilir: iki küçük dosyada LST byte eşitliği görüldü fakat eksik bağımlılıkta sıfır exit ve null tip gözlendi. Genel doğrulayıcı ve gerçek build entegrasyonu gösterilmedi; elle kurulan classpath effective graph değildir. [Araştırma](F01-T02-java-frontends.md), [kanıt](../evidence/F01-T02-java-frontends.md).

**Önkoşul ve geri dönüş:** T03 Java profil/sürüm ve hata sözleşmesi; F05 gerçek build/classpath, annotation processing, codegen, edit sonrası çıktı ve bağımsız derleyici davranışını sınar. Bağlama veya kaynak kaybı olursa girdiyi reddet, fixture küçült, frontend bileşenini değiştir veya destek sınırını açıkla; P semantiğini ve R'siz hedefi koru.

## D04 — Uygulama dili ve sınırlar

**Seçim:** İlk referans çekirdek ve Java frontend JVM üzerinde, model deneyleri Python ekosisteminde; aralarında sürümlü veri/protokol sınırı. Bu, tek süreç veya süreçler arası taşıma seçimini zorunlu kılmaz. F02-T03 sözleşmelerinden önce çekirdek kodu uygulanmaz.

**Alternatif ve gerekçe:** İlk günden Rust veya C++ çekirdek ve ek FFI sınırlarını zorunlu kılmak reddedilir; F01 javac/OpenRewrite JVM entegrasyonunu gösterdi, fakat çekirdek dil performansı veya FFI maliyeti ölçmedi. JVM seçimi prototip karmaşıklığı için geri alınabilir varsayımdır, hız üstünlüğü iddiası değildir. [Araştırma](F01-T02-java-frontends.md).

**Önkoşul ve geri dönüş:** T02 sınırların sahiplerini, T03 iptal/hata ve sürüm uyumluluğunu belirtir. F03/F04 gerçek profil, bellek, binding ve iptal davranışını ölçer; gereksinim veya bütçe karşılanmazsa aynı şema/oracle ile Rust/C++ deneyine dön ve sürümlü taşıma planı hazırla.

## D05 — Model referansı ve aday seçimi

**Seçim:** Yerel uyumluluk ve harness geliştirmesinde Qwen3-0.6B/MLX düşük maliyetli kontrol yoludur; 1.7B karşılaştırma adayı ve güçlü adil baseline ihtiyacı korunur. Ürün modeli ve güçlü baseline henüz seçilmiş veya yeterli değildir. Lisans, revision, hash ve kullanım hakkı her kullanım için doğrulanır.

**Alternatif ve gerekçe:** 0.6B'yi ürün adayı olarak yeterli ilan etmek veya dört soruluk sonuçla daha büyük modeli elemek reddedilir: her iki model 1/4 exact; görevler dar, üretim bütçesi ve bağımsız ön-kayıt sınırlı. Düşük bellek bu koşullarda yalnız harness tercihidir. [Araştırma](F01-T03-model-serving.md), [ölçüm ve başarısızlıklar](../evidence/F01-T03-model-serving.md).

**Önkoşul ve geri dönüş:** F07 temiz ayrım ve F08 önceden kayıtlı Türkçe, genel kod, yeni algoritma, bağlam ve maliyet değerlendirmesi; güçlü adil baseline ayrıca tanımlanır. Yetersiz öğrenme veya haklar varsa kontrol modelini değiştir/aday genişlet; ürün yeterliliği G08/G10 koşullarına kadar açık kalır.

## D06 — Uyarlama ve sunum

**Seçim:** Önce basit, sürümlü referans forward: yeni giriş embedding'i ve çıkış head'i, frozen gövde ve checkpoint restore; aynı P olay sözleşmesi, model ve codebook sürümleriyle bağlanır. Desteklenmeyen şekil/hata açıkça bildirilir; başarısız özel serving standart üretim yoluna sessizce dönmez. Adapter/LoRA ve kısmi açma sonraki sıralı adaylardır.

**Alternatif ve gerekçe:** Mevcut MLX-LM generate'in özel head'i sunduğunu varsaymak veya üretim serving/öğrenme başarısını ilan etmek reddedilir. 4×16 sentetik örnekte gradient ve restore görüldü; tek-token VJP hatalı, özel serving entegre değil, gerçek görev/uzun bağlam denenmedi. [Kanıt](../evidence/F01-T03-model-serving.md).

**Önkoşul ve geri dönüş:** T03 protokol ve hata sürümü, F06 gerçek olaylarda referans inference/restore, şekil ve semantik oracle'ları; F08 öğrenme ve genelleme testleri. Desteklenmeyen şekil veya hatalı restore'da açık ret ve kayıtta desteklenen referans yol; tek-token için önceden kayıtlı ayırt edici deneme veya uyumlu implementasyon. Hiçbiri kaynak fallback'ini saf P yapmaz.

## D07 — Sembol ve cache

**Seçim:** Kanonik sembol kimliği P'nin sürümlü kimlik/bağlama sözleşmesine aittir; geçici aday sırası veya pointer indeksi değildir. Bağlam üreticisi scope/tip, isim ve kullanım bilgisini aday görünümü olarak sağlar; pointer skorlaması ve açık referans üretimi karşılaştırılabilir yollar olarak tasarlanır. Cache, ilgili P sürümü, profil, kapsam ve model/codebook sürümü ile geçerlilik kontrolüne tabidir; geçersizse yeniden hesaplanır.

**Alternatif ve gerekçe:** Aday indeksini kalıcı kimlik saymak veya yalnız tip maskesini yeterli görmek reddedilir: permütasyon ve yanıltıcı aynı tip adaylar kanıtlanmadı. Pointer/encoder/cache henüz uygulanmadı. [F01 model araştırması](F01-T03-model-serving.md).

**Önkoşul ve geri dönüş:** T03 kimlik ve hata sözleşmesi; F06 bağımsız bağlama oracle'ıyla aday permütasyonu, yeni adlar, aynı tip yanıltıcılar, büyük tablo ve stale cache testleri. Pointer başarısızsa aday bilgisini genişlet veya açık referans yolunu kullan; geçerli kimlikleri indekslerle yeniden yorumlama.

## D08 — Semantik ve runtime profili

**Seçim:** Minimum Java 21 prototipi, T03'te somut ve testlenebilir sınırları yazılacak küçük alt kümedir; sabit genişlikli sayılar/taşma, sıralı etkiler ve bağımlılıkların açık semantiği aday çekirdektir. Her özellik/çift için kanıtlı native lowering, sürümlü doğrulanmış runtime köprüsü veya açık ret seçilir. C/C++ tanımsız davranışı deterministik oracle sayılmaz.

**Alternatif ve gerekçe:** Tüm dillerde aynı native işlemin eşdeğer olduğunu veya kaynak fallback'inin P olduğunu varsaymak reddedilir. 79×17 kayıtta 1.322 açık, 289 yön değerlendirilmemiştir; 21 profil adayı destek kanıtı değildir. [Semantik araştırması](F01-T04-semantics-distribution.md), [envanter](../evidence/F01-T04-semantics.md).

**Önkoşul ve geri dönüş:** T03 minimum profil ve reddedilen durumları tanımlar; F05 kaynak compiler/bağımsız davranış izlemleriyle Java kapsamını sınar; F12 her hedef/transferi ayrı doğrular. Taşma, exception/etki sırası, kimlik, metin veya ABI uymazsa köprüyü/çekirdeği düzelt veya özelliği açık reddet; 17 hedef ve dört yetenek ürün işinde açık kalır.

## D09 — Soyutlama sözlüğü

**Seçim:** İlk semantik çekirdek küçük sabit, parametreli temel işlemlerle tanımlanır; öğrenilmiş makro zorunlu değildir. Sonraki makrolar sürümlü, temel işlemlere açılabilir ve yalnız izinli eğitim verisinden keşfedilebilir.

**Alternatif ve gerekçe:** Şimdi sabit makro sözlüğünü veya makro kullanımının verim sağladığını ilan etmek reddedilir; F01 makrolu/makrosuz yeni bileşim, bağımsız davranış ve düzenleme maliyeti denemedi. [Araştırma](F01-T01-representation.md).

**Önkoşul ve geri dönüş:** T03 açılma ve sürüm sözleşmesi; F02-T04 split mühürleme; F07 mühürlü split ve kökeni koruyup doğrular; F11 yeni bileşim ve bağımsız iz/maliyet karşılaştırması. Semantik sapma veya genelleme kaybında makroyu temel işlemlere aç, sözlüğü küçült ve etkilenen testleri tekrar çalıştır.

## D10 — Veri ve değerlendirme

**Seçim:** Kaynak başına hak, revision ve hash kaydı; repo ve zaman ayrımı ve kilitli kör final. F02-T04 sızıntı denetimli manifesti mühürlemeden F07 dönüşümü, codebook/makro keşfi veya eğitim başlamaz. Temiz sentetik veri yetersiz gerçek veriyi destekleyebilir, gerçek görev başarısı yerine geçmez. Özel veri/üçüncü tarafa aktarım/yayın yetkisi ayrıca gerekir.

**Alternatif ve gerekçe:** Rastgele satır bölmesi, hakları belirsiz veri ve final üzerinde ayar reddedilir; bunlar repo veya zaman üzerinden sızıntıyı önlemez. Mevcut sentetik 4×16 profil genel veri maliyetini ve haklarını kanıtlamaz. [F01 kararı](F01-T05-data-budget.md), [veri politikası](../contracts/data-policy.json).

**Önkoşul ve geri dönüş:** T04 kaynak envanteri, repo/zaman split ve kör manifesti ile sızıntı kontrolünü yapar; F07 dönüşüm kökenini sürdürür. Sızıntı bulunursa etkilenen sonucu/checkpoint iddiasını geçersizleştir, temiz split ve eğitimle tekrarla; final ayar için açılmışsa yeni kör paket gereklidir (FB13).

## D11 — Ürün yüzeyleri ve dağıtım

**Seçim:** Yerel öncelikli CLI, SDK, API ve inceleme UI; macOS arm64 ve Linux x86-64 host hedefleri. Yerel API ortak sözleşmeyle sunulur, UI onu kullanır; doğrudan kütüphane veya yerel süreç taşıması uygulama ve ölçümle seçilebilir. Yönetilen servis gerektirilmez. Host ve hedef platformlar ayrı kaydedilir.

**Alternatif ve gerekçe:** Yalnız yönetilen servis veya CLI ile tam ürün ilanı reddedilir; gizlilik/çevrimdışı çalışma ve dört yüzey sözleşmesi vardır. Ayrı süreç veya tek süreç performansı ölçülmedi; yalnız mevcut macOS ortamında araştırma çalıştı, Linux çalışma kanıtı yoktur. [Dağıtım araştırması](F01-T04-semantics-distribution.md), [kapsam](../contracts/requirements.json).

**Önkoşul ve geri dönüş:** T03 sürümlü API/hata sınırı, T02 sahipler ve paketleme planı; F13 iki hostta temiz çevrimdışı kurulum, UI/iptal/çakışma ve kurtarma testi. IPC/izin veya kurulum başarısızsa yerel taşıma yöntemini değiştir, eksik host/yüzeyi açık tut; CLI varlığı UI tamamlanması değildir.

## D12 — Başarı ve bütçe

**Seçim:** [F00 kabul politikası](../contracts/acceptance-policy.json) değişmeden uygulanır: bağımsız doğruluk, saf P oranı, güçlü baseline karşısında eşleştirilmiş noninferiority, başarılı görev başına toplam GPU ve süre, p95 ve timeout koşulları birlikte. Tüm başarısız, iptal, fallback, küçük model, retrieval, test ve onarım maliyetleri sayılır. Yeni nakit harcama sınırı sıfırdır; tam eğitim kaynak/maliyeti bilinmiyorken başlatılmaz.

**Alternatif ve gerekçe:** Daha az tokenı tek başına başarı saymak, GPU kernel süresi diye tüm süreç duvarını kullanmak veya M4 profilini CUDA throughput'a dönüştürmek reddedilir. Tek 4×16 head koşusu yaklaşık 6 saniye süreç ve 3,31 GB MLX allocator gözlemidir; sistem toplam RAM ve tam eğitim değildir. Tarihli fiyat senaryosu gerçek bütçe değildir. [Ölçüm](../evidence/F01-T05-budget.md), [bütçe modeli](../evidence/F01-T05/budget-model.json).

**Önkoşul ve geri dönüş:** T02 deney sorumluluklarını, T04 temiz split'i belirler; F03 ölçüm harness'i ve F08–F10 bağımsız karşılaştırmalar gereklidir. Eksik/karşılaştırılamaz ölçüm inconclusive veya not_run'dır; değerlendirilebilir denemelerde sıfır başarı oranı 0’dır; başarılı görev sayısı 0 ise başarı başına maliyet ve süre tanımsızdır. Kaynak yetersizse önceden kayıtlı küçük ayırt edici deney; ücretli kaynak için ayrı yetki ve tam maliyet kanıtı gerekir. Sonuç görüldükten sonra eşik gevşetilmez.

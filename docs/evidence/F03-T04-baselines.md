# F03-T04 sentetik DEV hazırlık kanıtı

## Araç hakları (testten önce)
13 Kasım 2026: [F03-T02 Temurin hak incelemesi](F03-T02-rights.md) aynı mevcut JDK ile yalnız proje tarafından yazılmış sentetik Java derleme/çalıştırma kontrolleri için uygulanır. JDK indirme/yeniden dağıtma, model ve özel veri kullanımına izin çıkarılmaz. `javac -proc:none --release 21` ve boş, sabit classpath kullanılır. Bu karar testten önce kaydedildi.

## Kapsam
Dört yeni sentetik DEV görevi, modelce görülebilir minimum testler ve ayrı yazılan oracle; mühürlü finalden bağımsızdır. Bunlar ürün veya güçlü baseline başarı kanıtı değildir. G03 `not_run`; uygulama, temiz ortam tekrar ve bağımsız inceleme bekliyor. Model veya GPU çalıştırılmadı.

## Yerel hazırlık doğrulaması

- Bu kaydın hak kararı sonrasında mevcut Temurin `21.0.13+9` ile `JAVA_HOME=<repo>/.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home python3 baseline/oracles/test_controller.py`: 2 test PASS (dört oracle-only self-test çözümü, dört starter başarısızlığı, üç canary). Referans çözümleri yalnız oracle öz-testinde ve model inputu dışındadır; model üretimi değildir.
- Aynı JDK ile ayrı controller koşusu başlangıç kaynaklarında `access` 1/16, `price` 7/9, `planner` 5/5 ve `names` 5/5 vaka başarısız buldu. Bu beklenen başarısızlıklar görevlerin tamamlandığı anlamına gelmez; oracle öz-test geçişiyle karıştırılmamalı.
- `python3 scripts/validate_plan.py`: PASS, yalnız yönetişim/plan tutarlılığı. Temiz ortam tekrarı yapılmadı. Kaynaklar salt izinli dosya adıyla ve `-proc:none`, boş classpath ile derlenir. Dış kontrolcü vaka kimliği/normal return ve sonuç değerini karşılaştırır; yalnız stdout PASS başarısızdır; `System.exit(0)` eksik kayıtla başarısızdır. Aynı JVM'de kötücül reflection/native/OS erişimine karşı tam güvenlik sınırı yoktur. Bu nedenle model kaynaklarını çalıştırmak için ayrıca izolasyon gerekir; bu testler yalnız güvenilir sentetik fixture kodunda yapıldı.
- Sıra açıklığı: F03-T04'e özel hak kaydı öncesinde hazırlık ajanı mevcut JDK ile salt-okunur `javap` ve `java_home -V` gözlemleri yaptı. Bu çalışmada varsayılan `java -version` sistem başlatıcısı da gerçek JDK bulunamadı hatası verdi; önceki F03-T02/T03 lisansları zaten incelenmiş olsa da F03-T04 kapsam kaydı bu gözlemlerden sonra yazıldı. Buradaki gerçek sentetik derleme/çalıştırma hak kaydından sonradır.
- Model adapter, gerçek diff/LST kolu, model lisansı/manifesti, model çıktısı izolasyonu, temiz ortam ve gerçek deney henüz yok. Ön kayıt taslaktır; sonuca göre eşik değişikliği yapılmadı. Yeni indirme, GPU, model veya ücretli kaynak yok.

## Oracle incelemesi ve P2 düzeltmeleri

Bağımsız inceleme `d8d7290d5d94dde46bc5894eb7d6913e61986f37` üzerinde iki somut boşluk buldu: planner oracle'ının tüm root girdileri `r` idi ve `NameDisplay.display(null)` sınanmıyordu. Yönetici ayrıca `Locale.ROOT` davranışının varsayılan dile bağımlı kalabileceğini belirtti. Bunlar gizli DEV oracle kapsamındaki eksiklerdir; G03 sonucu değildir.

- Planner'a ayrı root ile dallı graph, erişilebilir cycle ve eksik root vakaları eklendi. Gerçek `root` girdisi yerine sabit `r` kullanan mutant sırasıyla `ignored/r`, `r`, `r` üretti ve üç yeni vakada reddedildi.
- Display null-mutantı `bad` üretti; beklenen boş dizgeyle karşılaştırmada reddedildi.
- Unicode girdisi ayrıca JVM varsayılan dilini test sırasında `tr-TR` yapıp sonunda eski değere döndürerek çağrılıyor. Parametresiz `toLowerCase()` mutantı `[i, z, é, ı]` üretti; beklenen `[i, i̇, z, é]` ile karşılaştırmada reddedildi. Bu makinede önceki unicode vakası da aynı mutantı reddetti; önceden var olan davranış makine diline bağlı olduğundan yeni test bunu deterministik kılar.
- `JAVA_HOME=<repo>/.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home python3 baseline/oracles/test_controller.py`: 3 test PASS; dört oracle-only doğru çözüm ve önceki üç canary yeniden geçti, üç inceleme mutantı ayrıca reddedildi. Genişleyen başlangıç kontrolleri planner 8/8, names 7/7 başarısız; önceki sayımlar önceki sürüm içindir. Yeni model/GPU/indirme yok; yalıtım sınırı değişmedi. Bu düzeltmeler yeni head bağımsız incelemesi gerektirir.

## Bağımsız oracle incelemesi ve adapter geliştirme ara kaydı

Bağımsız `baseline_review` ajanı `782832686937c3e5e006bf687ed6c7a68c4a87f4` üzerinde önceki planner ve null P2 düzeltmelerini ve Türkçe varsayılan dil mutantını doğruladı: bu dar DEV oracle incelemesi PASS; planner doğru çözümü 8/8, names doğru çözümü 7/7. Bu bir **ajan incelemesidir**, ayrı insan onayı değildir. Baseline, model ya da G03 incelemesi değildir.

Hak kaydı [F03-T04 hakları](F03-T04-rights.md) sentetik yerel araç kullanımından önce yazıldı. 13 Kasım: `python3 -m unittest baseline.tests.test_diff baseline.tests.test_lst` 3 test PASS; izinli source diff, yanlış preimage, yol dışına çıkma ve hardlink reddi; sentetik LST method body değiştirme, method ekleme, yeniden derleme ve eski preimage reddi sınandı. İlk `LstEdit` derlemesi `J` → `Block` tip hatasıyla başarısız oldu; tür düzeltildikten sonra sonraki derleme ve bu test çalışması tamamlandı. Bunlar dört görev çalışması veya bütün LST işlemlerinin, sandbox'ın, maliyet kaydının veya clean tekrarın kanıtı değildir.

Diff adapter yalnız seri kontrol edilen, başka yazıcı erişimi olmayan disposable dizin içinde kullanıma taslak adaydır; çok dosya yazım sırasında I/O hatasında rollback ve yarış güvenliği henüz uygulanmadı. LST iskeleti yalnız method body ve method ekleme destekler; statement ve yeni sınıf, onaylı wrapper, binding ve yorum korunumu testleri açık. Model adapter, sandbox ve global bütçe entegrasyonu tamamlanmadı. Bu ara kayıtla inference, üretilmiş Java yürütme veya G03 kabulü açılmaz.

## Devam eden adapter ve izolasyon çalışması

- Gerçek OpenRewrite statement replace ilk denemesi yanlış cursor koordinatı nedeniyle `JavaTemplate coordinates were never matched` ile başarısız oldu; block cursor düzeltildi. Ardından sentetik fixture'da body ve statement değiştirme, method ekleme, yeni sınıf parse/oluşturma, mevcut dosyaya yeniden oluşturmanın reddi ve üretilen iki sınıfın `javac -proc:none` derlemesi geçti. Bunlar sentetik kontrollü örneklerdir; model çıktısı, dört görev, cross-file binding ve izolasyon kabulü değildir.
- Model adapteri fake MLX modülüyle, input allowlist/symlink/hardlink kontrolleri ve global/per-task Ledger arayüzü CPU sentetik süreçlerle sınandı. GPU beyanlı sentetik süreç testi gerçek GPU kullanmaz. Ortak defter kesilmiş/eksik synchronized receipt durumunda maliyeti bilinmeyen kabul eder. Bu ara kod, bağımsız inceleme veya model adaptörü fiili MLX çalışması değildir.
- Dar macOS `sandbox-exec` profilinde güvenilir Java canary başlamadan `-6` ile sonlandı; güvenlik canary sonuçları yok. Process-fork izni ayrı teşhis olarak eklendiğinde de -6 olduğu için kaldırıldı. `-Xint` ve `-XX:-UsePerfData` varyantları, sistem yollarına daraltma ve JDK/system map-executable varyantları da başlangıcı çözmedi. PID 80180 ve 81831 için hedefli sandbox log sorgusu ihlal kaydı bulamadı. Geniş kullanıcı dizini izni verilmedi. Bu başarısız test fail-closed'dur; kullanıcı kaynakları veya model tarafından üretilmiş Java yürütülmedi. sandbox-exec deprecated ve çekirdek kusurlarına karşı garanti değildir. Güvenli yürütme sağlanmadıkça F03-T04 deneyine geçilemez.

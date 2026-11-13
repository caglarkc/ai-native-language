# F03-T04 guarded execution — taslak kanıt sözleşmesi

Bu dosya yetki vermez. `baseline/sandbox/guard.py` ve `baseline/review_guard.py` koşulsuz ret vermeye devam eder; değişiklik, kanıt doğrulayıcısı ve bağımsız inceleme olmadan gerçek model veya üretilmiş kod çalıştırılmaz. Testlerdeki process-local patch üretim yetkisi değildir.

## Sabitleme ve uzak kaynak

1. Kod, bağımlılıklar/haklar, prompt oluşturucu, dört DEV başlangıç dosyası ve görünür testler, bağımsız oracle, bütçe, sandbox, model ayarları ve bu sözleşme tek bir tam Git commit `C` içinde belirlenir. Manifest çıktıları ve ön kayıt ilgili içerik hashlerine bağlanır; kör final veri veya özel yol envanteri dahil edilmez. Kod/fixture/protokol değişirse yeni `C` ve yeniden inceleme gerekir.
2. PR36 canlı uzak head'i `C` olmalı; doğru origin, base, branch, açık PR ve yerel tracked/untracked temizliği yeniden okunmalı. Salt eşitlik, CI sonucu veya bir hesap yorumu tek başına review ya da sandbox onayı değildir. Ön kayıt ve inceleme, `C` oluştuktan sonra PR'ın dışındaki inceleme kaydında commit SHA ile bağlanabilir; kendi hashini commit içine yazma döngüsü kurulmaz.
3. Uzak kaynak, haklar ve model provenance incelemesi kayıtlarına ve sandbox/runner incelemesine güvenilir yöntemle erişim, sabit kimlik ve SHA eşleştirmesi yapılmalı. Reviewer kimliği, tarih, kesin commit ve kapsam ayrı tutulmalı; aynı hesaplı ajan incelemesi ayrı insan onayı değildir. Yetkisiz, eksik, belirsiz, yalnız testten üretilmiş veya değişmiş kayıt ret olmalı. Bu gerçek remote doğrulama ve trust anchor henüz uygulanmadı.

## Sandbox/runner kapsamı

- Sabit makinede/JDK'da güvenilir fixture ile derleme, görünür test, oracle success/fail, gerçek timeout, çıktının sınırı ve RSS gözlemi; gerçek Ledger/watchdog süreç grubu temizliği ile masraf kayıtları bulunmalı. Trusted canary güvenilmeyen modele ilişkin mutlak güvenlik ispatı değildir.
- İzole profilde ağ/DNS/localhost/Unix socket, başka süreç, alt süreç, task-owned dışı canary, kaynak/oracle yazma ve path/symlink/hardlink kaçışlarına ilişkin negatif denemelerin sonuçları, hangi koşunun hangi commit/JDK/profilde yapıldığı ve bilinen eksikler gözden geçirilmeli. Kişisel gerçek secrets/final dosyaları test için okunmaz.
- Java/javac sabit seçenekleri, boş classpath ve kaynak allowlist'i, observer receipt'i ile worker PID/nonce/request SHA eşleşmesi, timeout/cleanup bilinmezliğinde fail-closed, yalnız görünür feedback ve terminal oracle ayrımı ayrıca doğrulanmalı. Aynı UID, OS/kernel kusurları, örneklemeli RSS gecikmesi ve ani native allocation için hard cap bulunmadığı açıklanmalı; bunlara dair değerlendirme açık bırakılmamalı.
- `require_ready` ve `require_reviewed` ancak bu dış kaynaklı kanıtları ve bağlandıkları `C`'yi doğrulayan, bağımsız incelenmiş bir uygulama ile açılabilir. Eksik/ulaşılamayan/doğrulanamayan kanıt, farklı head, kirli kod, farklı host/JDK/profil, iptal veya belirsiz process cleanup ret olmalı. Ortam değişkeni, kullanıcı yazdığı JSON, eski PR snapshot veya yerel test patch'i yetki olamaz. Güvenilir aynı UID sınırı aşılmış varsayılmaz.

## Prompt ve örnekleme dondurma

- `baseline/context.py` içindeki `SYSTEM_COMMON`, `SYSTEM_A`, `SYSTEM_B` ve payload biçimi, `baseline/inputs.py` allowlist'i ve tüm DEV `PROMPT.md`/kaynak/`VisibleTest.java` dosyalarının hashleri `C` ile sabitlenir. İki kola aynı görev kaynakları, prompt, görünür test ve typed locator bilgisi verilir; yalnız istenen çıktı biçimi farklıdır. Ham çözüm, oracle kaynak/vaka/cevabı ve final veri model bağlamına girmez.
- `baseline/model_requests.py` ve model worker'daki sabit 9B model, seed 42, greedy temperature 0, batch 1, 4096 input/1024 output token sınırı, thinking kapalı ve çağrı başına sıfır cache aynı committe incelenir. Uzun input kesilmeden reddedilir. Sağlayıcı metadata Base/instruct uyuşmazlığı ve dönüşüm kaynağının bilinmezliği korunur; güç ve yerel uyumluluk deneyden önce varsayılmaz.
- Oracle yalnız terminal sonucu üretir; compile/test hatasının görünür feedback'i en fazla üç onarımda kullanılabilir. Başarısız, zaman aşımı veya belirsiz maliyetler silinmez; görev sırası, A/B sırası ve 1800 wall/600 GPU-process-wall global sınırları ön kayıtta sabittir. Prompt veya ayar değişimi mevcut `C` incelemesini geçersiz kılar.

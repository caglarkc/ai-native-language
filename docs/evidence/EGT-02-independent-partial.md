# EGT-02 — bağımsız verifier gözlemleri (kısmi)

İş #95. Bu kayıt mühürlü panel veya EGT-02 kabulü değildir. Bağımsız testçi, EGT-18 kabul edilmiş main `6b5b91cf9d407f24b917a0ba676602d29380cbd4` üzerinde, model çıktısı olmadan mevcut VZ varlıklarıyla sentetik denemeleri tekrarladı. Aynı kullanıcı hesabındaki roller süreçsel ayrıdır; bu ayrı hesap veya insan onayı iddiası değildir.

Denemeler öncesi kernel SHA-256 `9704c5270982d8e4fabf85a9aa3a0457c130c582be47ec1b8396e784486a779a`, base `4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801` ve launcher `431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532` EGT-18 kaydıyla eşleşti. Başlangıç boş alan 6 GiB eşiğinin üzerindeydi; koşucu her denemede kendi disk rezervi ve boot öncesi boş alan kapısını uyguladı.

`python3 scripts/egt18/blackbox-smoke.py .agent-local/vz-b .agent-local/vz-b/launcher 4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801 431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532` dört gerçek guest sonucunda sırasıyla check `PASS/NOT_RUN`, doğru final `PASS/PASS`, yanlış final `PASS/FAIL`, ikinci açık fixture `PASS/PASS` verdi.

`python3 scripts/egt18/independent-smoke.py` ile bağımsız sentetik kontroller tekrarlandı: bozuk JSON, yanlış revision ve yanlış hash 3/3 guest başlatılmadan reddedildi; iki taze guest'te pasif gözlemler 2/2 geçti. `/sys/class/net` yalnız loopback içerdi; `/proc/mounts` içinde `virtiofs` veya `9p` bulunmadı; hostta oluşturulan zararsız sahte credential canary yolu guest'te görünmedi; ilk guest'in `/tmp` içindeki sabit test işareti ikinci taze guest'te bulunmadı. Host canary deneme sonunda silindi. Sabit driver şablonu hash ile denetlenir; çalışma anındaki sentetik canary yolu yerleştirildikten sonra oluşan driver hash'i köprüye pinlenir. Bu kontroller diğer mount türlerinin veya bütün sırların yokluğunu ya da hipervizör kaçışına karşı güvenliği kanıtlamaz.

## Açık kapılar

- Korumalı yerel alanda 40 görev adayı ve host-only oracle üretildi; 40/40 referans 32'şer vaka ile gerçek guest'te geçti. Bu adaylar mühürlenmedi: bağımsız anlamsal ayrılık, görev niteliği ve panel kapsamı incelemesi tamamlanmadı. Önceki reddedilmiş adaylar özel alanda korundu.
- Bu bağımsız turda check overlay'de sürücü/vaka yokluğu, final overlay'de beklenen canary yokluğu ve bozuk ID retleri ayrıca çalıştırılmadı. EGT-18 uygulayıcı testleri bu bağımsız kanıtın yerine geçmez.
- Gizli içerik yalnız gözden geçirilmiş, araç veya sohbet kayıtlarına çözülmüş görev/vaka/expected basmayan üretim ve saklama akışıyla oluşturulmalı. Gitignore ve aynı hesap altında 0700 erişimi süreçsel dağıtım sınırıdır, aynı hesaplı diğer süreçlere karşı güvenlik sınırı değildir.
- EGT-02 `planned` kalır. Model eğitimi, model testi veya gerçek P-Rust kabulü bu gözlemlerden çıkarılmaz.

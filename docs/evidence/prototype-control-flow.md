# Deneysel PXP2 kontrol akışı

Kullanıcının prototip önceliğiyle F02 0.1 tasarımından esinlenen ayrı PXP2 grafiği eklendi. PXP1 depolaması korunur, sessiz migration yoktur; PXP2, F02 AIPRG01 codec veya tam SSA/transaction uygulaması değildir. İçerik Java kaynak blob'u olarak saklanmaz. Snapshot içi 128-bit kimlik tekilliği, tipli blok parametreleri, blok-içi tanım sırası, dal/call imzası ve erişilebilirlik doğrulanır. Önizleme P'yi değiştirmez; ayrı apply optimistic başlangıç revision ve program kimliğini doğrular.

Sentetik `example-cfg.json`, döngü, koşullu dal ve iç çağrı içeren 1..n toplama algoritmasıdır. Java 21 derleme/çalıştırma ve ayrı sınırlı yorumlayıcı, negatif/sıfır/pozitif ve i32 taşma örneklerinde beklenen sonuçları verdi. Ek testler negatif bölme/kalan, `MIN_VALUE / -1`, sıfıra bölme, bool karşılaştırma ve aynı bloğa eşzamanlı parametre aktarımını Java üzerinde sınar. Bu testler gerçek model kalitesi, güvenlik izolasyonu veya G03 kabulü değildir; üretilen Java sonsuz çalışabilir.

Yeni model/API çağrısı, model indirme, GPU veya yeni ücretli işlem yapılmadı. Model prompt'u yeni grafiğe uyarlanmıştır; 6000 bayt/512 token sınırları nedeniyle büyük graph çıktıları mümkün olmayabilir ve gerçek sağlayıcıyla PXP2 henüz denenmedi. PR36/F03 dalı ayrı korunur.

Yerel toplu doğrulama: `JAVA_HOME=<mevcut JDK21> PYTHONDONTWRITEBYTECODE=1 python3 -W error::ResourceWarning -m unittest discover -s tests/prototype -v` → 17/17 PASS; Java 21 derleme/çalıştırma dahil. Plan ve F00 veri politikası validator PASS. PR CI işine prototip test adımı eklendi; CI sonucu ayrıca beklenir. Önceki PXP1 testi ve saklama biçimi tekrar sınandı, gerçek PXP1 dosyasını PXP2'ye otomatik çevirdiği iddia edilmez.

## İlk gerçek PXP2 denemesi ve kontrollü sınır değişikliği

NVIDIA `nvidia/nemotron-3.5-super-vl-120b-a12b` ücretsiz endpoint beyanı kapsamında bir sentetik boş PXP2/toplama isteği 500 output token ve `reasoning_effort=none` ile bir kez denendi. Yanıt `finish_reason=length` nedeniyle reddedildi; geçerli öneri, preview, apply veya javac/java oluşmadı, otomatik tekrar yapılmadı. Runner 35.735 s gösterdi; saat gizli anahtar bekleme aşamasından önce başladığından bu değer saf API gecikmesi değildir. Hesabın fatura, kredi ve gerçek token kullanımı ölçülmedi. Task-owned hata kaydı `.agent-local/pxp2-nvidia-od1lsetl/result.json` içinde; anahtar/header/ham istek/ham model yanıtı kaydedilmedi.

Kontrollü iyileştirme: yalnız `nvidia` için açık `--max-completion-tokens` üst sınırı 2048, NVIDIA timeout 180 s; genel sağlayıcı üst sınırı ve her ikisinin varsayılanı 512 kalır. Bu bir parasal tavan değildir. Yeni gerçek denemeye kadar sonuç bilinmiyor; bir sonraki yetkilendirilmiş deneme yalnız aynı sentetik görevle ve tek istekle sınırlıdır.

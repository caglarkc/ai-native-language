# Deneysel uçtan uca Java prototipi

Türkçe bir istekten ortak program üzerinde **öneri** alır, Java farkını gösterir; yalnız ayrı `apply` komutu kabul edilen öneriyi kalıcı programa uygular. P, Java kaynak metni değil; fonksiyon, parametre, değişken tanımı, dönüş ve ifadelerden oluşan yapılandırılmış program grafiğidir. Değişken ifadeleri bildirimlere ad ile bağlanır. Binary dosyada sürüm imzası, uzunluk, SHA-256 ve kanonik JSON grafik içeriği bulunur; deterministik Java emitter yalnız bu grafikten üretir. Bu deneysel kod, ana planın F02 binary codec veya tam SSA/tablo sözleşmesi değildir.

Yerel fixture ile API çağrısı olmadan deneyin (çıktı dosyalarını kendi seçtiğiniz boş bir dizine koyun):

```sh
python3 -m prototype init /path/to/program.p
python3 -m prototype propose /path/to/program.p --request 'İki sayıyı topla' --fixture prototype/example-graph.json --output /path/to/proposal.json
python3 -m prototype apply /path/to/program.p /path/to/proposal.json
python3 -m prototype emit /path/to/program.p --output /path/to/Program.java
```

Fixture önceden hazırlanmış bir grafiktir; model cevabı veya Türkçe isteğin model tarafından anlaşıldığı kanıtı değildir. `propose` mevcut P'yi değiştirmez. `apply` başlangıç revizyonu uyuşmazsa reddeder; `init`, `propose` ve `emit` mevcut hedefin üstüne yazmaz.

Gerçek, OpenAI Chat Completions uyumlu bir sağlayıcı için aşağıdaki değişkenleri kendi ortamınızda ayarlayın: `PROTOTYPE_API_URL` tam HTTPS chat completions adresi, `PROTOTYPE_MODEL` sağlayıcının model adı ve `PROTOTYPE_API_KEY` erişim anahtarıdır. Sonra `--fixture ...` yerine `--api` verin. Anahtarı komut argümanı veya dosyaya yazmayın. `--api` açıkça seçilmedikçe ağ çağrısı yapılmaz; sağlayıcı/model seçimi ve ilgili maliyet kullanıcıya aittir. Yönlendirme izlenmez. API bağlantısı gerçek sağlayıcıyla henüz denenmemiştir; yerel test yalnız taklit edilmiş HTTP yanıtını sınar.

API isteğinin tamamı, sistem ve kullanıcı içeriği dahil, en fazla 6000 UTF-8 bayttır; aşılırsa ağ çağrısından önce reddedilir. `--max-completion-tokens 500` gibi bir seçenek çıktı sınırını 1–512 aralığında belirler; varsayılan 512'dir. Sağlayıcının `max_completion_tokens` alanını desteklemesi gerekir; otomatik alternatif parametreye geçilmez. Tek yanıt istenir ve eksik, kesilmiş veya belirsiz yanıt kabul edilmez. Bayt sayısı token sayısı değildir ve bu sınırlar **parasal üst sınır garantilemez**: sağlayıcının token sayımı, gizli çıktı tokenları, ek ücretleri ve istenen limite uyumu farklı olabilir; ağ hatasında da istek faturalanmış olabilir. Çağırmadan önce seçilen sağlayıcının güncel fiyatını ve hesap harcama limitini doğrulayın; bu araç bakiye veya hesap bütçesini denetlemez ve otomatik tekrar yapmaz.

`--api --provider nvidia --max-completion-tokens 500` seçeneği, sabit `nvidia/nemotron-3.5-super-vl-120b-a12b` modelini ve NVIDIA entegrasyon adresini kullanır; `PROTOTYPE_API_KEY` gerekir. NVIDIA yolunda token sınırı `max_tokens`, düşünme modu `reasoning_effort: none` olarak gönderilir; genel OpenAI uyumlu yol değişmez. [NVIDIA model API tanımı](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-super-vl-120b-a12b-infer) bu alanları belirtir. Ücretsiz endpoint kullanılabilirliği hesap/kota koşullarına bağlıdır; hata veya ücret/kredi uyarısında işlem durur, başka sağlayıcıya geçilmez.

Desteklenen çekirdek: tek sınıf, `public static int` fonksiyonları, `i32` parametreler, immutable `let`, son `return`, tamsayı sabiti, ad referansı ve `+ - * / %` ifadeleri. Adlarda ASCII harfleri, `_`, Türkçe `çğıöşüÇĞİÖŞÜ` ve ilk karakter dışında ASCII rakamlar kabul edilir; Java anahtar sözcükleri reddedilir. Bu, Java'nın tüm Unicode identifier kümesi değildir. Yalnız doğrulanan grafik kabul edilir; çağrı, dallanma, döngü, string, nesne, çok dosya, import, ileri tipler ve genel Java henüz desteklenmez. Program değişikliği `replaceProgram` ile atomiktir ve eski revizyona bağlıdır; F02 transaction kimliği, WAL, 128-bit düğüm kimliği, SSA, codec ve bağımsız semantic oracle henüz uygulanmamıştır. Çıktı güvenlik açısından doğrulanır fakat kullanıcı yine öneriyi incelemelidir. G03 ve diğer ana plan kapıları geçilmemiştir.

13 Kasım 2026'da tek bir sentetik görevle NVIDIA endpoint'i denendi: `nvidia/nemotron-3.5-super-vl-120b-a12b`, en çok 500 çıktı tokenı ve `reasoning_effort=none`. Modelin P önerisi önizlendi, dört örnek doğrulandı, ayrı apply ardından Java 21 derlenip çalıştırıldı; toplam süre 2.804 saniyeydi. Katalog ücretsiz endpoint belirtir, fakat bu koşunun gerçek token kullanımı ve hesap faturası ölçülmedi. Ayrıntılar ve çıktı hashleri [deneme kaydında](../docs/evidence/prototype-nvidia-smoke.md); tek örnek genel model kalitesi veya G03 kabulü değildir.

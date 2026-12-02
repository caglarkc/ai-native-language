> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# D10 ve D12 — veri ve bütçe araştırması

Durum: araştırma önerisi; ürün kararı veya G01 kabulü değil. [Ölçüm ve fiyat senaryoları](../evidence/F01-T05-budget.md).

## D10 — Veri ve değerlendirme

Adaylar lisanslı gerçek kaynak ve kökeni açık sentetik veri. Bu profilin dört dizisi bizzat scriptte oluşturulmuş, kişisel olmayan sentetik veridir; model dosyalarının Apache-2.0 sabit revision ve işlem bazlı hak kayıtları [F01-T03](../evidence/F01-T03/pre-download.md). Bunlar özel kullanıcı verisi, transfer veya ağırlık yayını izni değildir. F02 aşamasında aday kaynakların lisansı, kullanım amacı, sürümü ve hashleri ile repo/zaman temelli ayrımlar kaydedilmeli, final değerlendirme mühürlenmeli ve F07 dönüşümünden önce sızıntı engeli doğrulanmalıdır. Yetersiz gerçek veri durumunda temiz sentetik veri ve insan doğrulaması adaydır; sentetik kolaylık gerçek görev kalitesi kanıtı değildir. F07 dönüşümü, benchmark ve özel veri hakları henüz tamamlanmadı. Sonraki ayırt edici adım kaynak envanteri ve sızıntı testidir; hakları veya ayrımı kanıtlanamayan veri kullanılmaz.

## D12 — Başarı ve bütçe

F00 eşikleri ve başarısız koşular dahil maliyet muhasebesi geçerlidir. Sabit yerel profilde 4×16 sentetik batch, 10 adım, dondurulmuş 0.6B gövde için gerçek süre/bellek gözlemi alınmıştır; bu biçimin dışına genellenmez. MLX allocator ve süreç RSS ayrı ölçümlerdir; 5.981 saniyelik tüm çocuk duvarı GPU kernel zamanı değildir. Gerçek CUDA throughput, tam eğitim süresi, veri hazırlama ve değerlendirme maliyeti bilinmiyor. Mevcut cihaz ve ortam yeniden kullanıldı; sıfır yeni nakit harcama, sıfır elektrik veya sahiplik maliyeti demek değildir.

Alternatifler ölçülmüş yerel profil ve ayrı yetkiyle gelecekte ölçülecek hedef GPU profilidir; M4 süresini CUDA performansına dönüştürmek reddedilir. [Tarihli senaryolar](../evidence/F01-T05/budget-model.json) varsayımsal faturalı saat ve depolama değişkenlerinden hesaplanır; eğitim fiyat teklifi değildir. Kapsamlı eğitim öncesinde haklar, hedef donanımda yetkili ölçüm, gerçek veri boyutu, checkpoint büyümesi, başarısızlık/tekrar ve değerlendirme maliyetleri ile toplam bütçe ayrıca belirlenmelidir. Kanıt yetersizse daha büyük eğitim yerine ayırt edici küçük deney; yeni ücretli kaynak için ayrı yetki gerekir.

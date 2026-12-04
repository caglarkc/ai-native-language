> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# F02-T04 veri split manifesti — bağımsız incelemeden geçti

Bu sürümlü indeks gerçek kaynak dosyaları ve emanetçi özetini birbirine bağlar; bütünlük özeti gizli içeriği açmaz. Temel main `3054d3b5eca18c77a3a63d854d5aa69c47f35e2f`. Kaynak seçimi ve yöntem [ön kayıtta](F02-T04-preregister.md); [public kaynaklar](F02-T04-public-sources.json); [kör rezerv özeti](F02-T04-sealed-summary.json); [emanetçi denetim kanıtı](F02-T04-custodian-evidence.md). [Bağımsız T04/G02 ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/28#issuecomment-6842007712) ve yönetici kararına göre T04 tamamlandı, G02 geçti; PR metadata/CI ve merge bekler.

| Bölüm | Aile | Dosya | Revision zamanı UTC |
|---|---:|---:|---|
| train | 1 gerçek | 1 | 2022 |
| validation | 1 gerçek | 1 | 2023 |
| pilot kaynak rezervi | 1 gerçek | 1 | 2024 |
| final kaynak rezervi | 3 gerçek | 12 | 2025 sonrası |
| bilinen dev | F01/F02 kapsamı | 44 | final dışı |

Her kaynak için lisans, izin ve hash kaydı ilgili manifesttedir. Public üç dosyanın yerel ve sabit upstream baytları, LICENSE/NOTICE hashleri ve üç Git revision zamanı yeniden doğrulandı. Üç upstream GitHub fork işareti taşımıyor; bu tek başına türev geçmişinin eksiksiz kanıtı değil. Final kaynak kimlikleri ve yollara erişim yalnız emanetçi iş akışındadır; public dosya/aile opaque kimlikleri, sha256 ve sayım özetlerini içerir. Final kaynak havuzu SHA-256 mühür sürümü 3 `5ba41c188d7115ad2e06088011785fe48cf4ffc14d07775187268b5b2746291c`; materyal envanter özeti `11bf2eeb7196c07d090be23c12782440bf7ef0ef756cbc4c05f08494a8da3e18`. Sürüm 1 ve 2 iptal edilmiş, payload envanteri değişmemiştir. Emanetçinin ayrı gerçek içerik incelemesi ve 732 karşılaştırması [kanıtta](F02-T04-custodian-evidence.md) sınırlamalarıyla kayıtlıdır. İlk hak inceleme sırası ihlaliyle 4 dosya karantinada ve rezerv dışındadır; ilk edinim zamanı bilinmez, kaynak atfı sonradan yeniden kurulmuştur.

## Roller ve yeniden doğrulama

Emanetçi rezerv içeriği, ayrıntılı kaynak/hak kayıtları ve bu içerikle eşleşme detaylarına erişir. Geliştiriciler, yönetici ve genel incelemeci yalnız public özet, kayıtlı hash ve sayımları görür. Paylaşılan hesap/dosya sisteminde bu süreç kontrollü rol ayrımıdır; teknik erişim kontrolü, ayrı insan onayı veya adversarial gizlilik değildir. Kaynak kullanımı yalnız hak matrisine ve T04/F07 önkoşullarına göre; üçüncü taraf aktarımı, yeniden dağıtım ve ağırlık yayını pending kalır. Emanetçi erişim ve mühür kayıtlarını tutar. Her yeni kaynak, dönüşüm, augmentation, makro/codebook ve eğitim öncesinde F07 bütünlük, hak, soy ve sızıntı kontrolünü tekrarlar; yalnız train allowlist eğitim girdisi olabilir. Model ön eğitim verisi bilinmeyebilir.

Mühür/hak/kaynak uyuşmazlığı, splitler arası eşleşme, açık izin eksikliği veya final içeriğinin ayar için kullanımı etkilenen veriyi karantinaya alır. Sızıntıda sonuç ve etkilenen checkpoint iddiası geçersizdir; yeni bağımsız kör rezerv ile FB13 uygulanır. Commit zamanı güvenilir zaman damgası veya kaynak ilk yaratım tarihi değildir. Token denetimi eşik altı veya semantik kopyalamayı dışlamaz; kısa JSON yaprakları ve ikili P fixture semantik olarak temiz ilan edilmez. Final görev oracle'ı hazırlanmadı veya çalıştırılmadı.

96 görevlik pilot F07'de 32/32/32 hazırlanır; bugünkü üç public dosya bu görevler değildir. Final örneklem N F10'da güç analizi ve repo korelasyonu ile belirlenir; 12 kaynak dosyası istatistiksel yeterlilik iddiası değildir. Yetersizlikte önceden kayıtlı seçim kuralları ve final sonuçlar görülmeden yeni kör rezerv ve mühür gerekir.

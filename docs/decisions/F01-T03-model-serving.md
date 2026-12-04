> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# D05–D07: Model, uyarlama ve sembol yolu (araştırma kararı)

Durum: **öneri; ürün veya G01 kabulü değil**. [Deney ve sınırlar](../evidence/F01-T03-model-serving.md), [issue #15](https://github.com/caglarkc/ai-native-language/issues/15).

## D05 — Açık ağırlıklı model

Qwen3 ailesi içindeki 0.6B ve 1.7B Apache-2.0 adayları aynı özgün, kişisel olmayan dört kısa Türkçe/Java sorusunda, aynı greedy ayarla ölçülür. Bu keşif amaçlı geliştirme örneğinin soru/oracle zamanlaması bağımsız ön-kayıtla doğrulanmadı; güçlü baseline, genelleme ölçüsü veya kör final benchmark değildir. Sonraki altyapı/özel başlık araştırması için geçici 0.6B önerilir: bu dört exact-yanıt görevinde iki aday 1/4 ile eşitken ölçülen bellek ve sonraki üç yanıt süreleri daha düşüktür. Bu son derece sınırlı veri kalite eşitliği kanıtlamaz; 1.7B korunmuş bir karşılaştırma adayıdır ve güçlü adil baseline gereği daha geniş testte yeniden incelenmelidir. Gerçek ürün kararı ayrılmış Türkçe/kod ve yeni algoritma görevleri, eşit hesap, yeterli örneklem ve maliyet ölçümü gerektirir. P'nin R olmadan üretimi ve 17 hedef şartı değişmez.

## D06 — Uyarlama ve yerel serving

MLX-LM referans local inference yolu her iki Qwen3 üzerinde bu donanımda çalıştırıldı; özel embedding + ayrı küçük head, frozen Qwen gövdesinden geçerek sentetik kaybın gradyanıyla güncellendi ve tensor checkpoint kaydedilip yüklenerek eşitliği kontrol edildi. Bu birkaç örneğe uyumdur, üretim eğitimi veya özel token protokolü değil. Tek-token attention VJP hatası, yüksek öğrenme hızında kayıp artışı ve kontrolsüz iki değişkenli tekrar eksikliği açık kalır. MLX-LM'in standart `generate` yolu özelleştirilmiş head'i otomatik sunmaz; kodda özel referans forward kullanıldı, özel serving/adapter entegrasyonu, uzun bağlam ve diğer donanım denenmedi. Sonraki aşamada açık sürümlü input/output sözlüğü ve başlıkları bağlayan basit referans inference, checkpoint restore ve semantik test gerekir; desteklenmezse o yol açık kalır.

## D07 — Sembol temsili

Pointer/adayı getirimi henüz uygulanmış veya ölçülmüş değildir. Öneri: kapsam ve türle filtrelenmiş aday tablosu, isim/kullanım encoder'ı ve dinamik aday skoru; ham aday indeksleri kanonik kimlik değildir. Ayırt edici sonraki deney: aynı tür yanıltıcı adaylar, görülmemiş adlar ve permütasyonla sentetik görevleri sabit split altında pointer ile açık referans üretimine karşı karşılaştır; büyük tablo ölçeklemesi ve referans çözümlemesini bağımsız oracle ile ölç. Başarısızsa kapsamı genişlet veya açık referans üretimine dön; ürün semantiği değişmez.

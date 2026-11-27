# Teknik yaklaşım araştırması (Kasım 2026)

Bu klasör, 20–27 Kasım 2026 tarihlerinde yapılan mimari değerlendirme ve beyin fırtınası oturumlarının kaydıdır.

**Statü:** Araştırma notu. ADR, kabul edilmiş karar veya kanıtlanmış uygulama sonucu değildir. Ana plan, görev durumları ve kapılar bu kayıtla değişmez. Buradaki öneriler ilgili karar (D01–D12) süreçlerine aday girdi olarak taşınabilir; seçim deney ve ADR ile yapılır.

## İçindekiler

1. [Değerlendirme ve temel riskler](01-degerlendirme-ve-riskler.md)
2. [Modelden bağımsız mimari: eklenti, köprü ve dağıtım](02-model-bagimsiz-mimari.md)
3. [Literatür kategorileri ve sıralama](03-literatur-kategorileri.md)
4. [Beş bileşenli teknik mimari](04-teknik-mimari.md)
5. [Teorik çerçeve](05-teorik-cerceve.md)
6. [Alternatif bakış açıları](06-alternatif-bakis-acilari.md)
7. [Başarı ihtimali ve ekonomik etki senaryoları](07-basari-ve-ekonomik-etki.md)

Sunum: [AI-Native-Language-Teknik-Yaklasimlar.pdf](AI-Native-Language-Teknik-Yaklasimlar.pdf) (11 sayfa; kategori 1–6, sıralama, birleşik mimari, kaynaklar).

## Özet

- Değer, tek bir "bit dili" fikrinden değil katmanların birleşiminden gelir: girdi sıkıştırma, kısa ve kavram odaklı gösterim, yapısal düzenleme + spekülatif apply, modeller arası taşınabilirlik ve doğrulama.
- Küresel ölçekte küçük yüzdeler bile çok büyük maliyet ve enerji karşılığına sahiptir; gösterim düzeyindeki %10–35 kazanç tek başına ürün gerekçesidir.
- Modelin ön eğitim bilgisi korunmalıdır: gövde donuk kalır, yeni gösterim modelin kavram uzayına ince giriş/çıkış katmanlarıyla bağlanır.
- Ağırlığa dokunmayan katman (kodlayıcı, bağlam seçici, düzenleme işlemleri, doğrulayıcı) MCP olarak her modelde çalışabilir; bit tokenları, projektör, gramer maskesi ve spekülatif apply çıkarım sunucusunda modül gerektirir.
- İlk belirleyici deneyler eğitimsiz format karşılaştırması ile küçük açık modelde köprü/taşıma ölçümüdür.

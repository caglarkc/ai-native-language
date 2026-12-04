> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../docs/decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../docs/spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../docs/LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# Alt ajan görev sözleşmesi

Yönetici her atamada aşağıdaki alanları somut olarak doldurur.

- Rol ve görev kimliği:
- Model: gpt-6.1-terra; reasoning: high; Fast: istenen ve gözlenen durum ayrı:
- GitHub issue ve branch:
- Başlangıç commit SHA ve çalışma dizini:
- Okunacak plan bölümü, ADR, dosya ve gerekli bağlam:
- Amaç ve beklenen davranış:
- Kapsam dahilindeki dosyalar/API'ler:
- Kapsam dışı işler:
- Önkoşullar ve bağımlılıklar:
- Yetki: salt okunur / tek yazıcı kilidi sahibi:
- Kabul koşulları ve test/oracle:
- Süre, araç, GPU ve deneme bütçesi:
- Fallback ve durdurma tetikleyicisi:
- Teslim: commit/diff, araştırma kaynakları, test komutları ve çıktıları, kanıt dosyaları, riskler ve açık işler:

AGENTS.md'yi oku. Görev sınırını veya modeli kendiliğinden değiştirme. Yazıcı iznin yoksa dosya/Git durumunu değiştirme; önerini koordinatöre raporla. Kodun çalışması gereken durumlarda mock veya sabit çıktı ile teslim yapma. Hiçbir sonucu çalıştırılmış gibi uydurma.

İnceleme ajanı farklı bir bağlamda gerçek diff'i inceler; uygulayıcının açıklamasını doğruluk kanıtı saymaz. Entegrasyon ajanı yalnız geçerli review ve kontrol sonucuyla merge yapar.

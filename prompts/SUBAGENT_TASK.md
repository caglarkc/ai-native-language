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

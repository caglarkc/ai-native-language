# 6. Alternatif bakış açıları (beyin fırtınası)

Farklı disiplinlerden sisteme tutulan mercekler. Değerlendirilmemiş fikirlerdir.

1. **Video codec: anahtar kare + delta.** Model projeyi bir kez anahtar kare olarak görür, sonra yalnız deltaları. "Hareket vektörü" karşılığı refactor işlemleri: "fonksiyon şu modüle taşındı" tek işlem, 200 satırlık diff değil.
2. **Veritabanı: program bir veritabanı, düzenleme bir sorgu.** Kod ilişkisel/Datalog tabanı gibi düşünülür (CodeQL'e yakın). Model tek tek düzenleme yerine sorgu yazar: "X'i çağıran ve Y döndüren tüm fonksiyonlara timeout parametresi ekle." Geniş refactor'larda büyüklük mertebesinde token kazancı.
3. **İçerik adresli kod: kodun DNS'i.** Unison'daki gibi tanımlar içerik hash'iyle adreslenir. Küresel ölçekte sık fonksiyonlar küresel kimlik alır; bir kez doğrulanmış kod tek token olur.
4. **Dilbilim: eklemeli dil tasarımı.** Türkçe gibi kök + ek yapısı: temel yapı + değiştirici ekler (`döngü + paralel + erken_çıkış`). Küçük sözlük, bileşimsel olarak büyük ifade gücü; model ekleri öğrenir.
5. **Biyoloji: genetik kod ve hata düzeltme.** Kodon tablosundaki artıklık gibi bilinçli hata algılama (Hamming mantığı); yanlış token yapısal olarak hemen yakalanır. Sıkıştırmanın tersi yönde bilinçli ödünleşim.
6. **Bilişsel bilim: chunking.** Satranç ustalarının parça kütüphanesi gibi hiyerarşik makrolar; model düşük seviyeye yalnız gerektiğinde iner.
7. **Hiperboyutlu hesaplama (VSA).** Bind/bundle işlemleriyle bir AST alt ağacı tek yüksek boyutlu vektöre kodlanıp geri çözülebilir; model köprüsünün girdi tarafı için tek yumuşak token.
8. **Kanıt taşıyan kod.** Model kodla birlikte kısa sertifika üretir ("bu döngü sonlanır çünkü şu değişken azalıyor"); doğrulayıcı ucuza kontrol eder, pahalı test/SMT aşamaları kısalır.
9. **Difüzyon: paralel üretim.** İskelet önce, bağımsız alt ağaçlar paralel doldurulur; yapısal dil düz metinden daha uygun zemin.
10. **Mekanizma tasarımı: bağlam için açık artırma.** Düğümler alakalarına göre teklif verir, bütçe en yüksek değere dağıtılır; farklı sinyalleri ortak bir para biriminde birleştirir.

**En yüksek potansiyel (ilk görüş):** 2 (sorgu olarak düzenleme), 3 (içerik adresli küresel kod), 4 (eklemeli tasarım).

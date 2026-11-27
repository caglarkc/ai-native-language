# 1. Değerlendirme ve temel riskler

## Projenin iddiası

Model, kaynak metin yerine anlamı taşıyan yoğun bir ortak gösterimi (P ve onun bit kodlaması) okur ve yazar; hedef dillerin kaynak kodu deterministik emitter'larla üretilir. Beklenen kazanç: daha az token, daha düşük gecikme, daha düşük maliyet ve doğrulanabilir değişiklikler.

## Temel riskler

1. **Ön eğitim bilgisinin kaybı.** Öncü modeller kodlama becerisini trilyonlarca token metin kaynak üzerinden öğrendi. Bu bilgiyle bağı kopan yeni bir gösterim, becerinin büyük kısmını devre dışı bırakır. Tasarımın merkezi kısıtı bu bilginin korunmasıdır (bkz. [02](02-model-bagimsiz-mimari.md)).
2. **Model hızı yarışı.** Öncü modeller hızla ucuzlayıp iyileşiyor. Belirli bir modele yapılan ağırlık uyarlaması (fine-tuning, LoRA) yeni modele kendiliğinden taşınmaz. Uyarlama tarifinin her yeni modele kısa sürede uygulanabilmesi gerekir.
3. **Token kazancının mekanizması.** Hesap maliyeti token türüne değil token sayısına bağlıdır. BPE kod üzerinde zaten verimlidir; isimler, metin değerleri ve mantık her gösterimde token tutar. Gerçek kazanç artıklığı atmaktan ve modelin önceliğine daha iyi uymaktan gelir (bkz. [05](05-teorik-cerceve.md)).
4. **Maliyetin yeri.** Gerçek projelerde maliyetin büyük kısmı girdi bağlamındadır; gecikmeyi ise çıktı token sayısı belirler. Bu yüzden bağlam seçimi ve "yalnız değişeni yazmak" en az gösterim kadar önemlidir.
5. **Çıktı biçimi sinyali (eo68).** Mevcut deneyde diff kolu 77, PXP2 kolu 1.539 çıktı tokenı üretti ve hiçbir istek kabul edilmedi. Sorun gösterimin kendisinden çok tüm programın yeniden yazdırılmasıdır.
6. **Evrensel ara dil.** UNCOL'dan (1958) bu yana denenen fikir çekirdek algoritmik alt kümede çalışır (Haxe örneği). Bellek modeli, istisna/async, generic'ler, string ve sayı semantiği ile kütüphane/framework eşleme deterministik çeviriyle çözülmez.
7. **Okunabilirlik ve içe aktarma.** Hedef dilin alışılmış tarzında olmayan çıktı benimsenmez. 17 dilden yorum ve biçim dahil kayıpsız içe aktarma kendi başına büyük bir iştir.

## Ölçek notu

Küresel token tüketimi ölçeğinde %2'lik verim artışı bile çok büyük maliyet ve enerji tasarrufu demektir. Gösterim düzeyindeki %10–35 kazanç küçük sayılmamalıdır; kazançlar katmanlar arasında birikir (bkz. [07](07-basari-ve-ekonomik-etki.md)).

## Güçlü taraf

Tipli, doğrulanabilir program grafiği modelden bağımsız değer üretir: uygulamadan önce tip ve yapı doğrulaması, interpreter'ın test oracle'ı olarak kullanımı, kesin çağrı ve bağımlılık indeksi, atomik ve geri alınabilir değişiklik.

## İlk belirleyici deney (eğitimsiz)

30–50 gerçek düzenleme görevi; aynı tokenizer ve modellerle tam dosya, unified diff, search/replace, AST işlemleri ve kısa DSL karşılaştırılır. Ölçüm: girdi/çıktı token, toplam NLL, başarı, süre. Sonuç, ağırlık uyarlamasına yatırımın gerekçesini belirler.

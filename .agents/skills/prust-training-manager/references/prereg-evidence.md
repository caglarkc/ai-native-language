# Ön kayıt ve kanıt

[Plan](../../../../docs/plan/egitim/PLAN.md), [görevler](../../../../docs/plan/egitim/gorevler.json), [durum](../../../../docs/operations/EGITIM-STATUS.md) ve [D13](../../../../docs/decisions/D13-rust-tek-hedef.md) kaynaklardır. Her EXP ve trial için hipotez, model/checkpoint/revision, precision, veri hakları ve split hash'leri, görevler, context seçimi, decoding, seed, repair limiti, metrikler, kaynak tavanı ve başarısızlık/durdurma koşulunu ölçümden önce sabitle. Micro smoke, pilot ve olası genişleme ayrı kaynak sınırı ve yetki ister. Hiçbir başarısız, CPU veya offload denemesini dışlama.

Paired aynı görevlerde doğruluk ve bağımsız held-out testleri birincildir. Geçerli aksiyon, compile ve test başarısı ayrı paydalarla raporlanır. Paired fark, güven aralığı ve küçük örneklem belirsizliği gösterilir. Peak allocated/reserved VRAM, RAM, throughput, süre, CU ve parasal maliyeti kaydet. D13'ün eğitimsiz 30–50 görev, en çok üç onarım ve ≥%80 check hedefi ölçüm değildir. SFT ile GRPO karşılaştırması temsil değişimini, Rust ile P-Rust karşılaştırması eğitim farkını karıştırmamalıdır. Geçersiz veya eşleşmeyen deneyden kazanç çıkarma.

İzolasyon ve kâhinleri test et. Reward/dev testlerini mühürlü final testlerinden ayır. Derleme/test yan etkilerini görev ve trial başına izole et, ağ ve sırları kapat. Onaylı izolasyon yoksa kod çalıştırma durur. Reward sahte pozitif/negatif, kötü biçim, yanlış semantik, leakage, resume ve checkpoint uyumluluğu negatif testleri kaydedilir. Ayrı Terra/high ajan fixture ve tekrar kanıtını sabit SHA'da inceler. Yönetici Colab'da yetkili eğitim ve model testlerini doğrudan yürütür. Aynı hesap incelemesi insan onayı değildir. Kısmi ve çalıştırılmayan testleri doğru etiketle, her deneme ve devam noktasını durum kaydına aktar.

## Run ve geçiş kayıtları

- Run kimliği, bağlı issue/PR, manager, tarih, açık kullanıcı yetkisi, donanım profili, toplam tahsis süresi ve kalan pencere.
- Model ve tokenizer immutable revision/hash, tam loader/quant preset değeri, LoRA modülleri, frozen parametre denetimi, commit ve ortam manifesti.
- Veri lisansı/provenance, split hash ve sızıntı kanıtı, şema/adapter/fixture sürümü, template ve assistant mask testi, supervision ve toplam token sayıları.
- Her kol için seed, decoding, onarım limiti, task ID ve payda, ölçülen bellek/zaman/CU, hata ve tüm başarısız denemeler.
- Checkpoint staging, hash ve commit marker, optimizer/scheduler/RNG/sampler, restore toleransı, rollout grup sınırı ve bağımsız tekrar sonucu.
- Kapı kararı, sabit SHA ve CI, koşulmayan testler, açık engeller, sonraki hazır görev ve SFT-only veya GRPO sonucunun ayrı durumu.

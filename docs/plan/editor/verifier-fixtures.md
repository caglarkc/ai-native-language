# EDT-05: Bağımsız offline verifier fixture sözleşmesi

Kaynak: EGT-18 `6b5b91cf9d407f24b917a0ba676602d29380cbd4`, `docs/evidence/EGT-18-trusted-cargo-smoke.md`. Bu paket sentetik ve pasiftir; guest, Cargo, ağ veya model kodu çalıştırmaz. Gerçek yalıtım, D14 ve EDT-07/08 kanıtı değildir.

Host tek güvenilir fixture/revision/kaynak özeti, `src/lib.rs` ve orijinal byte aralığını seçer. Host yalnız replacement verisinden manifest üretir; model manifest rolü reddedilir. Köprü yalnız tek işlemi üretir; EGT-18 manifest ayrıştırıcısı çok işlemi desteklese de editör yetkisi genişlemez. Model yol, test, sürücü veya oracle seçmez. Manifest 32 KiB, kaynak ve düzenlenmiş kaynak 64 KiB; seri sonuç 128 KiB; UTF-8 sınırları ve değişmez bağ fail-closed doğrulanır. EGT manifest integer kontrolü editör aksiyon şemasına sayı yazımı kuralı eklemez.

Check `mode=check`, boş inputs, expected ve driver None ile çağrılır ve yalnız PASS/NOT_RUN veya FAIL/NOT_RUN döner. Bu API compiler tanısı veya kaynak aralığı sağlamaz: gerçek check başarısızlığından onarım açılmaz. Gelecekte EDT-06'nın güvenilir tanı zarfı yalnız allowlisted kod ve doğrulanmış hedefe göreli kapsam taşımalı; ham mesaj, yol, stderr, test logu ve oracle taşımamalıdır. Bu paket sanitizer uygulamaz.

Final sürücü ve girdi yalnız emanetçiden gelir; beklenen değerler host emanetçisinde kalır. Check/model, ham final girdi/çıktıları ve beklenenleri görmez; dış sonuç genel pass/fail olur. Bu davranış gerçek süreç yalıtımının kanıtı değildir.

Negatif gözlem matrisi (tamamı sentetik beklenti): yanlış rol/şema/revision/hash, bilinmeyen alan, fazla işlem, yol veya yetkisiz aralık; bozuk UTF-8, duplicate, limit aşımı ve intent değişikliği: verifier çağrısı 0, yayın 0. Check başarısızlığı, test başarısızlığı, bridge yokluğu, timeout veya mutasyon: terminal, yayın 0. Ağ, Drive, mount ve sır erişimi olmaması ve her trial için ayrı yazma alanı gerçek hedefte bağımsız canary ile sınanacak beklentilerdir; bu testler bunları simüle veya kanıtlamaz.

`python3 scripts/editor/test_verifier_contract.py` yalnız manifest ve sonuç ayrıştırıcısının zararsız sentetik kontrollerini çalıştırır; EGT kodunun sabitlenen sürüme eşitliği ayrıca entegrasyon incelemesinde doğrulanmalıdır. Herhangi bir mock sonucu ürün veya gerçek yalıtım testi olarak sayılmaz.

Test-only çağrı sayacı, hatalı ön kapı için verifier/yayın `0/0`; check_failed, test_failed, unavailable, timeout ve mutated olaylarında `1/0` ve terminal sonuç bekler. Bu bir sentetik olay kaydedicisidir; gerçek süreç veya erişim kontrolü çalıştırmaz.

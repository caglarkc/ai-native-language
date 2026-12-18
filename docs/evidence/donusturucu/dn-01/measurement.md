# DN-01 rust-analyzer fizibilite ölçümü

**Aday:** `6b0ef90e23ee18ef2fdb37a249f53fe6085d2fea`. [Çalıştırma 50404762666](https://github.com/caglarkc/ai-native-language/actions/runs/50404762666), GitHub Actions `ubuntu-latest`, x86_64; `rustc 1.100.1`, `ra_ap_syntax =0.0.372`. `cargo build --locked --workspace --all-targets` başarılı; aynı derleme `NameClass`, `NameRefClass`, `StaticIndex` tip imzalarını kontrol etti. Ardından `cd prust && python3 ../scripts/donusturucu/dn01_sample.py` çalıştı. 7,87 saniye indirme ve karşılaştırma süresidir; derleme süresi değildir.

**Girdi:** rust-lang/rust commit `c09d69fa8ef5a1470c4bba70b1f875733113d014`. `tests/ui/` ve `compiler/` ağaçları ayrı alınır, `.rs` blob yolları UTF-8 yolun SHA-256 değerine göre sıralanır, her katmandan ilk 500 seçilir. API ağaçları kesikse işlem durur; sabit seçimin temsili rastgele örneklem olduğu iddia edilmez. Yalnız seçili tekil bloblar geçici ortamda indirilir; dört deneme sonrası indirme hatası sonuç sayılır. Manifest [candidate-6b0ef90.json](candidate-6b0ef90.json): her yol, indirilen bayt özeti ve sonuç. Ham kaynaklar Git'e girmez.

| Katman | Seçilen | Eşit | Farklı | İndirme / okuma / UTF-8 / panic / işlenmemiş |
|---|---:|---:|---:|---:|
| tests/ui | 500 | 500 | 0 | 0 |
| compiler | 500 | 500 | 0 | 0 |
| Toplam | 1000 | 1000 | 0 | 0 |

Her dosya `Edition2024` ile `SourceFile::parse` edilir; CST metninin UTF-8 baytları özgün dosyayla karşılaştırılır. `1000/1000` girdi ve çıktı satırı alındı, süreç çıkışı 0. Bu yalnız metin eşitliği ölçümüdür: sözdizimi doğruluğu, gerçek crate edition'ı, anlamsal çözümleme veya proje roundtrip'i kanıtlanmaz; tests/ui kasıtlı hatalı kod da içerir. Ayrıştırma hata sayıları ayrı ölçülmedi.

Elle kurulmuş dört kısa prob: BOM, shebang, tek başına CR ve CRLF; dördünde de metin baytları eşit. Bu tekil örnekler tüm kenar durumların kanıtı değildir. Ölçüm oranı %99'un üzerinde olduğundan planın tree-sitter karşılaştırma yedeği tetiklenmedi.

Önceki [pilot 50404413424](https://github.com/caglarkc/ai-native-language/actions/runs/50404413424), commit `b847440d4891a74235024c71f8318819dc4ec098`, 1000/1000 eşit ve 11,8 saniye verdi. Bu pilot `Edition::CURRENT` kullandı; manifestteki `edition: 2024` etiketi sabit bir edition seçimini kanıtlamaz. Dört probun tümü `equal`, `probe_exit=0` idi; [pilot manifesti](pilot-b847440.json) korunmuştur. Aynı committe Rust CI biçim kontrolü başarısız oldu ([kayıt](https://github.com/caglarkc/ai-native-language/actions/runs/50404413357)); sonradan düzeltildi.

Bu adaydan sonraki kaynak değişiklikleri için yeni CI gerekir; bu ölçüm sonucu sonraki head'in CI sonucu olarak sunulmaz.

Ölçüm betiğinin sonraki revizyonu `different`, `invalid_utf8` ve `panic` sonuçlarını ölçüm sonucu sayar; indirme/okuma hatası, bilinmeyen veya eksik/fazla çıktı ve bozuk prob çalışması raporu korur ve başarısız çıkar. Eşitlik oranı tüm seçilen dosyalar üzerinden hesaplanır. %99 altı sonuç aynı örneklemde tree-sitter karşılaştırmasını kapanış önkoşulu olarak işaretler; betik %100 eşitlik zorlamaz. Bu davranış önceki aday raporlarına geriye dönük uygulanmış değildir.

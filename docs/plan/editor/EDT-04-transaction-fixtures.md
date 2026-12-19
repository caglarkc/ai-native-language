# EDT-04 işlem sınırı: yürütülmemiş test taslağı

Bu matris test beklentisidir. Modül normal girişe bağlandı; kısmi sentetik test kanıtı ve sınırlar [durum kaydında](../../operations/EDITOR-STATUS.md) belirtilir. EDT-01 manifestinden sekiz vaka çalıştırıldı; tam manifest çalıştırılmadı. `SlotGate`, `CandidateChecks` ve `AtomicStore` güvenilir arayüzlerdir; basit mock implementasyonlar parser, verifier, izolasyon veya atomik yayın kanıtı değildir. Test sürücüsü bağımsız EDT-01 manifestinden uygun vakaları seçip beklentilerle karşılaştırmalıdır.

| Durum | Girdi/önkoşul | Beklenen sonuç | Yayın |
| --- | --- | --- | --- |
| CRLF ifade | UTF-8 `// ü\r\nlet x = OLD;\r\n`, seçili `OLD`, ifade `new` | prefix/suffix baytları aynı, yeni immutable revision | 1 |
| Fonksiyon gövdesi | Yalnız `{...}` slotu, imza/öznitelik aynı | tek blok, dış CST rolü ve komşu yorumlar aynı | 1 |
| Öncelik/komşu token | ifade yerine çevresel parse rolünü değiştiren fragment | `slot_changed` | 0 |
| Opak torun/ata | hedef veya değiştirme aralığında makro/opaque | `opaque_boundary` | 0 |
| Desteklenmeyen | unsafe, pasif/bilinmeyen cfg veya L0/L1 | `unsupported` | 0 |
| Biçim sınırı | pinli formatter hedef dışını değiştirir | `format_outside_span` | 0 |
| İdempotence | aynı aday iki kez pinli edition/stil ile biçimlenir | ikinci sonuç aynı baytlar | 1 |
| UTF-8 sınırı | byte offset çok baytlı karakterin ortasında | ret, store çağrısı 0 | 0 |
| Bozuk fragment | tam parse edilemeyen ya da çoklu ifade/blok | `invalid_fragment` | 0 |
| Baseline/check/test reddi | geçerli aday, bir kontrol başarısız | kararlı ret; kısmi yazı yok | 0 |
| Değişen revision/hash | bağ alındıktan sonra rakip yayın veya target değişimi | atomik CAS reddi; rakip sürüm korunur | 0 |
| Tekrar | aynı run daha önce yayınlandı | `already_committed` | 0 |
| Yarış | aynı revision/hash ile iki farklı run eşzamanlı yayın | tam bir başarı; diğeri CAS reddi | toplam 1 |
| Tek onarım | ilk aday kontrol hatası, ikinci aday | ikinci aday ilk adaydan değil aynı immutable orijinalden yapılır | en çok 1 |

Entegrasyonda pinli `ra_ap_syntax` yalnız `prust-ra-adapter` içinde kalır; core dar typed-slot/rol kanıtı tüketir. Formatter gerçek pinli binary ve edition/stil ile çalıştırılır; mock formatter veya token sayacı bu kanıt değildir. Aday üretimi ardından baseline/check/test ve son revision+target hash kontrolü yayınla atomik olmalıdır. D14 import/export/digest ve gerçek verifier ancak EDT-07 koşulları sağlandığında kanıtlanır. Gerçek D14 ve verifier bağlantıları ile manifest kapsamının tamamı ayrı kanıt bekler.

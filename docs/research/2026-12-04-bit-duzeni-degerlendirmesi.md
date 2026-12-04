# 16-bit yapısal sözcük düzeni değerlendirmesi — 2026-12-04

Bu rapor, D13 alternatif B için 16-bit düzen tartışmasını kaydeder. Bağlayıcı sonuç: [D14](../decisions/D14-yapisal-sozcuk-2-8-6.md) ve [P-Rust Alternatif B spec'i](../spec/P-RUST-B-sozcuk-2-8-6.md).

Katılımcılar: kullanıcı (karar), Gemini (4+6+6 önerisi ve 2+8+6 değerlendirmesi), Claude (değerlendirme ve 2+8+6 önerisi). Ham metinler: [Gemini 4+6+6 önerisi](archive/gemini-2026-12-04-4-6-6-onerisi.txt) · [Gemini'nin 2+8+6 değerlendirmesi](archive/gemini-2026-12-04-2-8-6-degerlendirmesi.txt).

**Kanıt düzeyi:** Gramer analizi ve tek bir örnek üzerinde elle sayım. Gerçek tokenizer kullanılmadı; bütün BPE sayıları tahmindir.

---

## 1. Gemini'nin 4+6+6 önerisi (özet)

- Rust 2024 grameri ~115–125 yapısal düğüm, 8 aile.
- Düz 8+8 "israf": 256 aile yuvasına karşı 8 aile.
- Düzen: aile(4) + yapı(6) + akış(2: LEAF/OPEN/CHAIN/CLOSE_TAIL) + bayrak(4: türe göre `pub`/`async`/`const`, `&`/`&mut`/`*` + `?` + `.await`, `let` için `mut`/tip/else/`;`).
- Örnek fonksiyon "6 yapısal satır"; `}` harcamadan kapanış, soldan sağa zincir.

## 2. Claude'un değerlendirmesi

**Doğru bulunanlar:** Zincir sorunu gerçek: ön-sıralı serileştirmede `?` en başa gelir, rowan ağacında da `TRY_EXPR` en dıştadır. Sık ekleri birleştirmek mantıklı. Aile sayımları syn enum'larıyla kabaca uyumlu, ama yardımcı düğümler (`MatchArm`, `GenericArgList`, `WhereClause` …) sayılmamış. Belge içinde 8 ile 10 aile arasında tutarsızlık var.

**Hatalı veya zayıf bulunanlar:**

1. *"8+8 israf" model açısından yanlış.* Model bitleri görmez; kullanılmayan kimliklerin modele maliyeti yoktur. 4 bitlik aile alanı fazlalıktır: tür aileyi belirler, gramer kısıtlı çözümlemede konum da aileyi sabitler.
2. *Akış alanı eksik bir parantez kodlaması.* OPEN+CHAIN çakışması (`.map(|x| …).collect()`), çok seviyeli kapanış, hem açan hem son olan düğüm (kuyruktaki `if`) ifade edilemez. CLOSE_TAIL "son eleman" kararını içerikten önce ister; bu, eleştirilen `?` sorununun aynısıdır.
3. *Bayraklar sıra, tekrar ve kaçış taşımıyor.* `x.await?` ile `x?.await` ayrılamaz. `x??`, `**x`, `&raw const`, `pub(in path)` sığmaz. `mut` desene aittir (`let (mut a, b)`). `let` her zaman `;` alır.
4. *Birleşik bayraklar seyrek sözlük üretir.* Çözüm faktörize embedding'dir.
5. *Örnek yanlış sayılmış.* "6 satır" aslında 20 birimdir ve klasik AST tahmini (~19) ile aynıdır. `OK_WRAP` Rust'ta olmayan bir yapı; `Ok` gölgelenebilir veya `Result::Ok` yazılabilir.
6. *İsim/yol/literal hiç ele alınmamış.* `#db` gibi dosyaya özel numaralar programlar arasında anlam taşımaz.
7. *Proje bağlamı:* 4+6+6 depolama olamaz (D13-K11 kayıpsız CST). Yalnız model sözlüğü (alternatif B) için değerlendirilebilir.

## 3. 2+8+6 önerisi (özet)

Sınıf(2) + global tür(8) + türe özgü değiştirici(6). Yapı bitlerle değil serileştirme kurallarıyla taşınır: kaynak sırası, gramerden bilinen arite, değişken listelerde içerikten sonra yazılan END, sırayı taşıyan numaralandırmalar ve tek kanonik kodlama. İsimler taban BPE ile yazılır; sınıf `10` yerel referans deneyine ayrılır. Ayrıntı: [spec](../spec/P-RUST-B-sozcuk-2-8-6.md).

## 4. Gemini'nin yanıtı

Gemini 2+8+6'yı "açık ara daha sağlam" bulup kendi önerisini geri çekti. İki ekleme yaptı:

- Örtük `;` için "LR(1) belirsizliği" uyarısı ve zorunlu SEMI önerisi (bkz. §6).
- Dört yönlü tahmini tablo: düz BPE ~42–45, 4+6+6 ~20–22, 2+8+6 (BPE isimler) ~31, 2+8+6 + sınıf 10 ~25; sınıf 10 ile "%34–42" kazanç.

## 5. Token sayımı tartışması

Kullanıcı sorusu: 2+8+6 daha fazla token üretti; ölçüm mü yanlış?

**Yanıt:** Aritmetik doğru, karşılaştırma eşit değil.

| İsim kodlaması | 4+6+6 | 2+8+6 |
|---|---|---|
| İsim = 1 birim (sembol numarası) | 20 | 25 |
| İsim = BPE parçaları (Gemini'nin tahminleriyle) | ~26 | ~31 |

Aradaki 5 birim:

| Parça | 4+6+6 | 2+8+6 | Değerlendirme |
|---|---|---|---|
| `Result<usize, Hata>` | `RESULT` (1) | `␣Result GARGS … END` (3) | `RESULT` arite varsayıyor; `io::Result<T>` tek argümanlı, alias'lar farklı. 1:1 bozulur. |
| `Ok(sayi)` | `OK_WRAP` (1) | `␣Ok CALL … END` (3) | Rust'ta böyle bir yapı yok. |
| Gövde açma/kapama | 0 | `BLOCK` + `END` (2) | CLOSE_TAIL burada tesadüfen yetiyor, genelde bozuk. |
| `db` | `VAR` + `#db` (2) | `␣db` (1) | 2+8+6'da isim tanıtıcısı gerekmez. |

Net +5 birimin hemen hepsi 4+6+6'nın düşürdüğü veya yanlış varsaydığı bilgidir. 2+8+6'da gerçekten kısaltılabilecek iki birim, spec'te ölçülecek seçenek olarak kaydedildi: örtük fonksiyon gövdesi (O1) ve birleşik kapanış (O2).

**Sonuç:** Token sayısını bit düzeni değil, serileştirme kuralları ve birleştirme kararları belirler. Aynı bilgiyle iki şema neredeyse eşittir. 2+8+6'nın üstünlüğü eksiksiz ve kanonik olmasıdır.

## 6. Gemini'nin iki eklemesine yanıt

- **Örtük `;` belirsizliği bu akışta oluşmaz.** İkili `BIN_OP[-]` ile tekli `PREFIX[-]`, `CALL` ile `TUPLE`/`PAREN`, `INDEX` ile `ARRAY` ayrı sözcüklerdir; metin Rust'taki belirsizlik token düzeyinde çözülmüş olur.
- **Sınıf 10'un "%34–42" kazancı şişirilmiş.** İsim tablosunun maliyeti sayılmamış. Örnekte 10 farklı isimden yalnız 2'si tekrarlanıyor; tablo maliyetiyle bu fonksiyonda kazanç neredeyse sıfırdır. Büyük dosyalarda kazanç olabilir; ölçülmeden bilinmez (spec O3).

## 7. Karar

Kullanıcı 2+8+6'yı kabul etti (2026-12-04). Kayıt: [D14](../decisions/D14-yapisal-sozcuk-2-8-6.md). Sonraki adım: taban tokenizer seçildiğinde spec §8 ölçümü.

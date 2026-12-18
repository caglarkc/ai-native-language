# Rust'a geçiş raporu — 2026-12-02

Bu rapor, projenin çok dilli ortak program yaklaşımından **tek dil, tek hedef Rust (P-Rust)** yönüne geçişinde konuşulan, doğrulanan ve kararlaştırılan her şeyi kaydeder. Bağlayıcı belgeler: [D13 karar kaydı](../decisions/D13-rust-tek-hedef.md) ve [P-Rust v0.1 kilitli kapsam](../spec/P-RUST-v0.1.md).

Katılımcılar: kullanıcı (yön ve bütçe kararları), Gemini (öneri ve taslaklar), Claude (değerlendirme, doğrulama, kullanıcının devrettiği son kararlar).

---

## 1. Karar zinciri

1. **Gemini'nin ilk önerisi:** JavaScript yerine Rust'a odaklanmak; Rust'a özgü "P-Rust" temsili; LEB128 ikili paket; CODESTRUCT tarzı yapısal düzenleme; kapsam/tür maskeli sembol tablosu; XGrammar 2 + PLDI 2025 tip-kısıtlı çözümleme; DoRA/LoRA+/PiSSA + FOCUS; GRPO + RLVR.
2. **Claude'un ilk değerlendirmesi:** Rust'ı pilot hedef seçmek doğru; ancak P-Rust çok dilli ortak program mimarisiyle çelişiyor; birkaç teknik hata var (aşağıda §2).
3. **Kullanıcı kararı:** çok dilli yapı bırakılır; **tek dil ve tek hedef Rust**. Bu kararla mimari çelişki ortadan kalktı.
4. **Kullanıcının sesli görüşmede verdiği kararlar:**
   - Makro politikası ve depolama/token biçimi Claude'a bırakıldı.
   - Bütçe: eğitim **Google Colab**'da, **40–48 GB VRAM**'li GPU'larla; süre ve harcama duruma göre.
   - Kapı: P-Rust'ın düz Rust'ı geçeceği **varsayılarak** ilerlenir; geçemezse projenin temel iddiası düşer ve yön yeniden düşünülür.
5. **Claude'un seçimleri:** makrolar varsayılan opak, yaygın std makrolarında yarı opak; depolama LEB128, model mevcut tokenizer + yapısal aksiyonlar (16-bit ve koşullu alan alternatif olarak not edildi).
6. **Gemini'ye kapsam istemi** hazırlandı ([prompts/GEMINI_PRUST_V01_KAPSAM.md](../../prompts/GEMINI_PRUST_V01_KAPSAM.md)); Gemini v0.1 kapsam taslağını üretti ([arşiv](archive/gemini-2026-12-02-prust-v01-kapsam.txt)).
7. **Claude denetimi:** sürümler doğrulandı, Gemini'nin beş itirazı kabul edildi, dört eksik bulundu (§4).
8. **Kullanıcı:** "tüm son kararlar senin; kilitle, kaydet, eski çok dilli yapıyı kaldır veya etiketle". Sonuç: D13 kilitlendi, P-Rust v0.1 kilitlendi, eski yapı etiketlendi ([LEGACY.md](../LEGACY.md)).

---

## 2. Gemini'nin ilk önerisinin değerlendirmesi

| İddia | Sonuç |
|---|---|
| Rust'ın tip sistemi, `Result/Option` ve `rustc`/`cargo test` geri bildirimi RLVR için güçlü zemin | **Doğru.** Deterministik derleyici ödülü en güçlü gerekçe. |
| XGrammar 2 var | **Doğru.** arXiv 2601.04426 (Ocak 2026); SGLang, vLLM, TensorRT-LLM entegre. |
| "XGrammar 2 de Rust tabanlı, aynı süreçte FFI'sız çalışır" | **Yanlış.** XGrammar'ın çekirdeği C++, Python bağlamalı. Rust'ta doğal çalışan LLGuidance. |
| PLDI 2025 tip-kısıtlı çözümleme derleme hatalarını yarıdan fazla azaltır | **Kısmen.** Makale gerçek (Mündler vd.), ancak formalizasyon basit tipli dilde, pratik uygulama **yalnız TypeScript**. Rust'a hazır karşılığı yok; trait çözümü ve borrow checker önek üzerinde pratik olarak denetlenemez. |
| CODESTRUCT | **Doğru.** ACL 2026; SWE-Bench Verified'da Pass@1 +%1,2–5,0, token −%12–38. |
| GRPO PPO'ya göre %35–50 daha az VRAM | **Büyük ölçüde doğru.** Critic ağı kaldırıldığı için kaynaklar ~%40–60 tasarruf bildiriyor. Bedeli: prompt başına G adet üretim. |
| Parser için `syn` | **Yanlış araç.** `syn` normal yorumları ve biçimi korumaz; kayıpsız ağaç için `ra_ap_syntax` (rowan). |
| 16 GB donanımda DoRA/LoRA+ + GRPO | **Pratik değil.** Yerel makine Apple M4, 16 GB, CUDA yok → kullanıcı Colab kararını verdi. |
| LEB128, 16-bit, koşullu alanlar kesin seçim gibi sunuldu | Eski planda ölçülecek adaylardı; yeni kararda LEB128 depolama seçildi, 16-bit/koşullu alan alternatif. |

---

## 3. Doğrulanan dış bilgiler (Aralık 2026)

- **Rust 1.100.0**: 12 Kasım 2026; never type (`!`) her konumda kararlı; `Infallible` artık `!` takma adı; 2015/2018/2021 edition'larında never-type fallback `()` → `!` değişti.
- **Rust 1.100.1**: 27 Kasım 2026; Iterator çıkarım regresyonunu düzelten yama. → sabit sürüm.
- **llguidance 1.9.1**: 30 Eylül 2026; Aralık 2026'da hâlâ son sürüm (Gemini "Kasım" demişti; sürüm doğru, tarih yanlış). Belge notu: büyük tokenizer/gramerlerde `compute_mask` >1 ms sürebilir, arka planda çalıştırılmalı.
- **ra_ap_syntax 0.0.364**: **DOĞRULANAMADI.** İlk `Cargo.lock` kilitlenirken belirlenecek.
- **EGCA** (Execution-Grounded Credit Assignment): gerçek; arXiv 2603.16158, ICLR 2026 SPOT workshop; kod yayımlanmamış; referans çözüm ve yürütme izi gerektirir.

---

## 4. Gemini P-Rust v0.1 taslağının denetimi

**Kabul edilenler:** toolchain önerisi, dil alt kümesi tablosunun büyük kısmı, yarı opak makro listesi, format string yaklaşımı, `#[derive]` kararı, adresleme biçimi ve 10 aksiyon, test crate'leri, fuzz ölçütleri.

**Gemini'nin beş itirazı — hepsi kabul edildi:**
1. Düzenlenen düğümde byte eşitliği değil, rustfmt uyumu (→ D13-K9).
2. rust-analyzer token döngüsünde değil, aksiyon öncesi bir kez (→ K10).
3. v0.1'de büyük token sıkıştırması beklenmez; kazanç hedefli düzenleme ve check geçiş oranından (→ K12). **Önemli:** kullanıcının "bite dönüştürmek verimliliği çok artıracak" beklentisi alternatif B aşamasına bağlıdır, v0.1'e değil.
4. Colab CPU'su `cargo` için darboğaz; önceden derleme ve paralel havuz gerekli (→ K13).
5. Opak makro ve `#[cfg]` dallarında `rename_symbol` güvenli ret (→ K13).

**Claude'un bulduğu eksikler — düzeltildi:**
1. **Kayıt düzeni byte eşitliğini garanti etmiyordu** (ciddi). Düzeltme: rowan kayıpsız ağacı olduğu gibi saklanır (→ K11, spec §E).
2. **Proje düzeyi yoktu.** Eklendi: `Cargo.toml` (`toml_edit`, `manage_dependency`), dosya modülleri (`create_module_file`), `build.rs`, `tests/`.
3. **Rust 2024 özellikleri eksikti.** Eklendi: let chains, async closure'lar, `use<..>`, `unsafe extern`, `#[unsafe(...)]`, `!`, `type` takma adları, `const {}`, raw identifier'lar.
4. **Küçükler:** `insert_item` öznitelik kabul eder (test eklenebilsin); değiştirilmemiş roundtrip sonrası `cargo test` ayrı ölçüt değil; `unsafe` opaklığı `itoa`'yı büyük ölçüde opak bırakır (bilinçli sınır); 2021 edition girdileri roundtrip için kabul edilir.

---

## 5. Eski teknik araştırma raporunun (Gemini, çok dilli dönem) değerlendirmesi

Kaynak: [archive/gemini-2026-12-02-teknik-arastirma.txt](archive/gemini-2026-12-02-teknik-arastirma.txt). Rapor AIPRG01 JSON paketi, Node/Java oracle'ları ve F-fazları için yazılmıştır; bu kısımlar artık geçersizdir.

| Teknik | Rust yönünde durum |
|---|---|
| CODESTRUCT | Kullanılır: P-Rust aksiyon arayüzünün ve karşılaştırma baseline'ının temeli. |
| GRPO + RLVR | Kullanılır (v0.1 eğitim hattı). "Yalnız linter ödülü reward hacking yapar" uyarısı bağlayıcı kurala dönüştürüldü. |
| EGCA | Sonraki sürüm adayı (referans iz altyapısı gerekir). |
| DoRA / LoRA+ / PiSSA / ReFT | v0.1'de düz LoRA baseline; diğerleri sonra karşılaştırılır. |
| LLGuidance | Kullanılır. XGrammar 2 yalnız Python servis tarafında opsiyonel. |
| PLDI 2025 tip-kısıtlı çözümleme | v0.1 dışı; Rust için ayrı araştırma. Raporun "P statik tipli olduğu için biçilmiş kaftan" ve "küçük modeli 70B seviyesine çeker" ifadeleri abartılıdır. |
| MTP, EAGLE-3 | Sonraki sürüm (çıkarım hızı). |
| FOCUS / ZeTT, Bolmo, SuperBPE, H-Net, BLT | Yalnız alternatif B (16-bit/byte) aşamasıyla ilgili. |
| Stitch / Babble | Eski "makro sözlüğü" (D09) içindi; Rust makrolarıyla ilgisiz. Kavram "kısaltma sözlüğü" olarak yeniden adlandırıldı, v0.1 dışı. |
| Diffusion kod modelleri | Kapsam dışı. |

---

## 6. Açık kalan konular

Bu bölüm 2026-12-02 tarihli anlık kayıttır. Sonraki kararlar ve güncel açık noktalar için [güncel durum](../operations/STATUS.md) ve [karar indeksi](../decisions/README.md) geçerlidir.

| # | Konu | Durum / öneri |
|---|---|---|
| A1 | **Taban model seçimi** (boyut, aile, lisans) | Konuşulmadı. Colab 40–48 GB'a sığan, Rust'ta güçlü, açık ağırlıklı bir kod modeli; aday listesi güncel kaynaklarla ayrıca doğrulanmalı. |
| A2 | **Eğitim verisi** (Rust kaynak korpusu, lisans filtresi, test görevleri) | Açık. P-Rust kayıpsız olduğundan lisansı uygun Rust kodu otomatik çevrilebilir; kaynak ve lisans politikası belirlenmeli. |
| A3 | **Pilot görev kümesi** (30–50 görev) ve karşılaştırma protokolü | Açık; spec §F-6 hedefi ön kayıtlı, ölçülmedi. |
| A4 | **Yeni faz/kapı planı** | Eski 16 faz/76 görev planı ESKİ etiketli. Rust için yeni plan ve görev takibi yazılmalı; o zamana kadar `scripts/validate_plan.py` eski planı doğrulamaya devam eder. |
| A5 | **CI** | Mevcut iş akışları (Java/plan bütünlüğü) çalışmaya devam ediyor. Rust crate geldiğinde `cargo check/test`, roundtrip ve fuzz işleri eklenmeli; eski Java işleri kaldırılabilir. |
| A6 | `ra_ap_*` ve `toml_edit` kesin sürümleri | İlk `Cargo.lock` kilitlemede belirlenip spec'e işlenecek. |
| A7 | Colab GPU tipi, oturum süresi, bütçe | Kullanıcı duruma göre belirleyecek. |
| A8 | Alternatif B (16-bit sözlük) ne zaman denenecek | v0.1 çalıştıktan sonra; K12 beklentisi buna bağlı. |
| A9 | Eski kodun fiziksel arşivlenmesi | Şimdilik yerinde ve etiketli (CI bağımlılığı nedeniyle). Yeni plan ve CI hazır olunca `archive/` altına taşınabilir. |
| A10 | `AGENTS.md` ve yönetici/alt ajan istemleri | Git/PR disiplini geçerli; eski plana atıflar ESKİ etiketli. Yeni plana göre güncellenmeli. |
| A11 | Varsayımın ölçümü (K7) | Bloke etmez; ilk model ölçümünde "düz Rust + yapısal aksiyon" ile karşılaştırma raporlanacak. |

---

## 7. Varsayımlar ve riskler

- **K7 kapı varsayımı:** P-Rust'ın düz Rust'tan üstün olacağı kanıtlanmadı. v0.1'de üstünlük token sayısından değil düzenleme isabetinden beklenir.
- **rust-analyzer API kararsızlığı:** haftalık sürüm, `0.0.x`; adapter crate ile izole edilir.
- **Colab:** oturum kesintileri ve sınırlı CPU; checkpoint ve önceden derleme zorunlu.
- **Opaklık sınırları:** `unsafe`, öznitelikler ve özel makrolar ağırlıklı kodda modelin yapısal düzenleme alanı daralır.

---

## Kaynaklar

- XGrammar 2: https://arxiv.org/abs/2601.04426 · https://blog.mlc.ai/2026/05/04/xgrammar-2-fast-customizable-structured-generation
- Type-Constrained Code Generation (PLDI 2025): https://arxiv.org/abs/2504.09246 · https://github.com/eth-sri/type-constrained-code-generation
- CODESTRUCT: https://arxiv.org/abs/2604.05407
- Rust 1.100.1: https://blog.rust-lang.org/2026/11/27/Rust-1.100.1/
- Rust 1.100 (never type): https://phoronix.com/news/Rust-1.100-Released
- llguidance: https://crates.io/crates/llguidance · https://pypi.org/project/llguidance/
- EGCA: https://arxiv.org/abs/2603.16158

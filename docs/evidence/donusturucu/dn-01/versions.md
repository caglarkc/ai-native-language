# DN-01 sürüm keşfi (2026-12-18 UTC)

Kaynak: crates.io sürüm API'si; seçilen sürümlerin tamamı sorguda yanked=false. Cargo 1.100.1 ile kilit çözümü başarılı; asgari Rust bilgisi yalnız yayınlanan metadata'dır, derleme kanıtı değildir. Aday sürümler [6b0ef90e CI çalıştırmasında](https://github.com/caglarkc/ai-native-language/actions/runs/50404762666) derlendi.

| Paket | Tam sürüm | Yayın tarihi UTC | rust_version | Birincil kaynak |
|---|---|---|---|---|
| ra_ap_syntax | 0.0.372 | 2026-12-15 | 1.98 | [crates.io](https://crates.io/api/v1/crates/ra_ap_syntax/0.0.372) |
| ra_ap_ide_db | 0.0.372 | 2026-12-15 | 1.98 | [crates.io](https://crates.io/api/v1/crates/ra_ap_ide_db/0.0.372) |
| ra_ap_ide | 0.0.372 | 2026-12-15 | 1.98 | [crates.io](https://crates.io/api/v1/crates/ra_ap_ide/0.0.372) |
| toml_edit | 0.25.22+spec-1.1.0 | 2026-12-17 | 1.85 | [crates.io](https://crates.io/api/v1/crates/toml_edit/0.25.22%2Bspec-1.1.0) |
| cargo_metadata | 0.23.1 | 2025-11-12 | 1.86 | [crates.io](https://crates.io/api/v1/crates/cargo_metadata/0.23.1) |
| tree-sitter-rust | 0.24.2 | 2026-03-27 | belirtilmemiş | [crates.io](https://crates.io/api/v1/crates/tree-sitter-rust/0.24.2) |
| blake3 | 1.8.9 | 2026-12-01 | belirtilmemiş | [crates.io](https://crates.io/api/v1/crates/blake3/1.8.9) |
| sha2 | 0.11.3 | 2026-11-30 | 1.88 | [crates.io](https://crates.io/api/v1/crates/sha2/0.11.3) |

P-Rust v0.1 §A için doğrulanmamış `ra_ap_*` önerisi =0.0.372, `toml_edit` önerisi =0.25.22 (kilitte build metadata dahil). `ra_ap_rustc_lexer` ayrı sürüm şeması kullanır; =0.0.372 yayını yoktur, bu görevde doğrudan seçilmedi. Ortak RA sürümü kuralının bu paket için yorumu DN-02'ye açık sorudur; sessizce ayrı sürüm sabitlenmedi.

API kaynakları: [NameClass](https://docs.rs/ra_ap_ide_db/0.0.372/ra_ap_ide_db/defs/enum.NameClass.html), [NameRefClass](https://docs.rs/ra_ap_ide_db/0.0.372/ra_ap_ide_db/defs/enum.NameRefClass.html), [StaticIndex](https://docs.rs/ra_ap_ide/0.0.372/ra_ap_ide/struct.StaticIndex.html). Bunlar genel tipler olarak belgelenmiş; işlevsel semantik ya da kararlılık iddiası değildir. Ölçüm örneğindeki tip imzaları aynı CI derlemesinde sınandı.

İlk pilot commit `b847440d4891a74235024c71f8318819dc4ec098` Rust CI [50404413357](https://github.com/caglarkc/ai-native-language/actions/runs/50404413357) biçimlendirme kontrolünde başarısız oldu; düzeltme sonraki committe yapılmıştır. Bu başarısızlık ölçümden çıkarılmaz.

# DN-31: iki sahipli fixture için metadata gözlemi

Bu kanıt gerçek Cargo metadata çıktısını mevcut tipli `metadata::attach` katmanına bağlar. DN-31'in tüm kabulü, DN-33 veya T9 roundtrip kanıtı değildir. Fixture kaynakları derlenmedi ve çalıştırılmadı; `cargo test` veya `cargo build` kullanılmadı.

- Girdi: `8318f3ebb256178e7b7efc6d2d3209683871fa81` üzerindeki `tests/prust-fixtures/project/roundtrip-package-assertion` ve `roundtrip-workspace-path-dependency` recipe ve expect kayıtları. Bunlar katalogda özgün/elle yazılmış proje fixture'ları olarak tanımlanmıştır (`tests/prust-fixtures/PROJECT_COVERAGE.md`). Bu kanıt için ayrı bir lisans dosyası saptanmadı; dış kaynak eklenmedi.
- Araç: kurulu `cargo 1.100.1 (3acc79c0c 2026-11-05)` ve aynı toolchain rustc. Mevcut `cargo_metadata 0.23.1` ve `toml_edit 0.25.22` rlib'leri kullanıldı; bağımlılık kurulmadı.
- İki pozitif fixture çağrısı: `cargo metadata --offline --locked --no-deps --format-version 1 --manifest-path <fixture>/Cargo.toml`. Çıkış kodları 0, ham stdout JSON `version` değerleri sayısal 1. Ham stdout ve mutlak geçici yollar saklanmadı.
- `python3 scripts/donusturucu/capture_metadata_evidence.py` sabit recipe/expect girdilerini karşılaştırır, PRUST-TREE-02 önimgesini ve özetini hesaplar, izinli geçici alana yalnız bu iki girdiyi açar, aynı yol/tür/mod/dosya baytlarını metadata öncesi ve sonrasında doğrular ve ham stdout'u doğrudan Rust doğrulayıcıya verir. Geçici alan otomatik temizlenir. Script `rustup which --toolchain 1.100.1` ile kurulu araçları bulur; belirtilen mevcut macOS aarch64 önceden derlenmiş rlib dosyalarını gerektirir, bulunmazsa başarısız olur. Sabit recipe ile expect bayt karşılaştırması tüm manifest ve lock hash’lerini de bağlar.

| Fixture | Ağaç SHA-256 | Cargo / attach sonucu |
| --- | --- | --- |
| package assertion | `921fb5a7c400872e78d09be9108d1697524daa43a6e3c5128f675b9e626d9f35` | 1 paket, 1 lib hedefi, edition 2021 |
| workspace path dependency | `0300618ac90f440f3a1ecd1f1be6008da582908634ef05cf7686a4769ce8b564` | 2 paket, 2 lib hedefi, edition 2021; consumer `producer = ../producer` kenarı |

Her iki preimage expect kaydıyla bayt düzeyinde ve SHA-256 özetiyle eşleşti; taranan ağaçlar metadata öncesi ve sonrası eşitti. Rust doğrulayıcı package ID, statik edition provenance, hedef ad/tür/kök/edition, consumer'ın statik kenarı ve Cargo metadata bağımlılık yolunu kontrol etti. Metadata çalışma zamanı sonucu dönüştürücü import/export veya Cargo test sonucu değildir.

Manifest ve lock SHA-256 sabitleri:

| Fixture / yol | SHA-256 |
| --- | --- |
| package `Cargo.toml` | `0d8504c52a1c149041797b274ff19f7878a1249b5e6ad25815dd59834ad193a9` |
| package `Cargo.lock` | `64aceab8495ac0dde5c9f9a081807830db902f475068d93990090243905a3137` |
| workspace `Cargo.toml` | `3226677d21bf85e10dc40dc515524d2f46df4748aa3c6d4bcaa7ddbda81849ea` |
| workspace `Cargo.lock` | `e180e48180529f016bf4ae911165ccc81829295541a2eaf8b8c81478562d9d96` |
| workspace `consumer/Cargo.toml` | `30c415eda483aa7df37964b258bf6b3456d574008f5f588da47667ea25d09552` |
| workspace `producer/Cargo.toml` | `6a594c3034478e11087b5824b37da357a166a4097fd4dd574cc4dbc5af7523cc` |

Ek normal başarısızlık gözlemi: aynı workspace geçici kökünde oluşturulmamış `missing/Cargo.toml` için aynı metadata seçenekleriyle Cargo 101 döndürdü. Yalnız bu başarısızlıktan sonra sürücü `attach(..., None)` çağırdı; `Fallback::Missing` ve pozitif workspace ile tam aynı statik `Project` doğrulandı. Bu, sürücü seviyesinde fallback kanıtıdır; üretim CLI acquisition bağlantısı veya DN-31/T9 kabulü değildir.

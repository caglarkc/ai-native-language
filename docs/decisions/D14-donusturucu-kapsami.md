# D14 — Rust ↔ P-Rust dönüştürücüsünün kapsamı

Tarih: 2026-12-08. Durum: **KİLİTLİ**. Kararlar kullanıcıya aittir (2026-12-08 oturumu). Uygulama planı: [Dönüştürücü planı](../plan/donusturucu/PLAN.md). Üst karar: [D13](D13-rust-tek-hedef.md).

Bu karar [P-Rust v0.1](../spec/P-RUST-v0.1.md) belgesindeki dönüştürücüyle ilgili sınırları genişletir. Genişletme, P-Rust **v0.2** spec'iyle işlenir (plan görevi DN-02). v0.2 yayımlanana kadar bu belge ile v0.1 çelişirse bu belge geçerlidir.

## K1 — Hiçbir geçerli Rust projesi reddedilmez

- İçe alma, dosya ağacı okunabilen her projeyi kabul eder. Kapsam: 2015/2018/2021/2024 edition'ları, `asm!`/`global_asm!`/`naked_asm!`, `#![feature(...)]` ve nightly sözdizimi, sözdizimi hatalı dosyalar ve UTF-8 olmayan `.rs` dosyaları.
- Her dosya, **kayıpsız geri üretildiği doğrulanan en derin temsil seviyesinde** saklanır (CST → token → ham bayt). Bu seviyeler için bkz. plan §4.
- v0.1'deki "Ret" kategorisi içe almada kalkar. Bu yapılar **opak** olarak taşınır. Düzenleme aksiyonları bu bölgelerin içine giremez; bölge yalnız bütün olarak değiştirilir.
- v0.1 §F.2'deki ret testleri, "opak taşıma + düzenleme reddi" testlerine dönüşür.

## K2 — Tam semantik isim katmanı

- Projedeki her tanımlayıcı geçişi bir sembole bağlanır ya da neden bağlanamadığı kaydedilir. Kapsam: yerel değişken, parametre, `self`, alan, tuple indeksi, metot, ilişkili öğe, tür, trait, generic/lifetime/const parametresi, etiket, modül, crate, makro ve metadeğişkeni, format string yakalaması, intra-doc link.
- Sembol tablosu kapsam ağacını, gölgelemeyi, tanım→kullanım bağlantılarını ve kullanım türünü (okuma/yazma/çağrı/import…) içerir. Bu bağlantılar dosyalar ve crate'ler arasında da kurulur.
- Birincil kaynak rust-analyzer'dır (`ra_ap_*`). Çözülemeyen her geçiş, nedeniyle birlikte işaretlenir: opak makro, etkin olmayan `#[cfg]`, eksik bağımlılık, rust-analyzer hatası. Sessiz boşluk olmaz.
- Çıkarılmış türler yan kanala (`SEMANTIC_CACHE`) yazılır. Roundtrip bu katmana bağlı değildir.

## K3 — Test kapsamı: eksiksiz, kullanıcının Colab makinesinde

- Büyük ölçekli testler, kullanıcının erişim vereceği Colab makinesinde çalışır. Yürütücü ajan makineye computer use ile erişir.
- Hangi çalışma zamanının (CPU/GPU, RAM, disk) seçileceğine ve dosyaların oraya nasıl aktarılacağına yürütücü ajan karar verir. Seçtiği yolu kendisi test edip kanıtlar.
- Kapsam "eksiksiz"dir:
  - crates.io'daki her crate'in en son sürümü,
  - büyük workspace'ler (rust-lang/rust, `tests/ui` dahil),
  - elle yazılmış uç durum fixture'ları,
  - git geçmişi üzerinden yeniden içe alma testleri.

  Sayılar ve eşikler planın §9'unda ön kayıtlıdır.
- Kimlik bilgisi (Google/GitHub girişi, token) ajan tarafından girilmez. Giriş ve OAuth onayını kullanıcı yapar.

## K4 — Paralel çalışma için worktree izni

- Bu planın görevleri için kullanıcı **worktree kullanımına açıkça izin verdi** (2026-12-08). AGENTS.md'deki "worktree yalnız açık istekle" kuralı bu izinle karşılanır.
- Her worktree'nin tek bir yazıcısı vardır. Branch, PR ve merge işlerini entegrasyon ajanı koordine eder. Main'e doğrudan push ve force push yapılmaz.

## Değişmeyenler

D13-K1 (Rust 1.100.1, edition 2024 üretimi), K2 (1:1 kayıpsız), K3 (makro politikası), K5 (araç zinciri: Rust crate, `ra_ap_syntax`, rust-analyzer), K9 (dokunulmayan bölge byte-byte) ve K11 (kayıt düzeni kayıpsız sözdizim ağacı) aynen geçerlidir.

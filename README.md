# AI Native Language — P-Rust

Yapay zekâ modellerinin Rust kodunu metin olarak değil, **yapısal ve ikili bir temsil (P-Rust)** üzerinden okuyup düzenlediği bir sistem için araştırma ve geliştirme deposu.

**Yön (2026-12-02, kilitli):** tek dil, tek hedef **Rust**. P-Rust, Rust ile aynı anlamı taşıyan, Rust kaynağına 1:1 ve kayıpsız dönüşen yapısal bir temsildir. Model, düzenlemeleri yapısal aksiyonlar ve sembol referanslarıyla üretir; sonuç deterministik olarak Rust'a geri yazılır ve `cargo check`/`cargo test` ile doğrulanır.

## Bağlayıcı belgeler

- [D13 — Tek hedef dil: Rust ve P-Rust yönü](docs/decisions/D13-rust-tek-hedef.md) — kilitli kararlar.
- [P-Rust v0.1 kapsam belgesi](docs/spec/P-RUST-v0.1.md) — toolchain (Rust 1.100.1, edition 2024), dil alt kümesi, makro politikası, düzenleme aksiyonları, ikili kayıt düzeni, kabul ölçütleri, eğitim hattı kuralları.
- [Rust geçiş raporu](docs/research/2026-12-02-rust-gecis-raporu.md) — konuşulan her şey, doğrulamalar, açık konular.
- [Durum kaydı](docs/operations/STATUS.md).

## Durum

- Kararlar ve v0.1 kapsamı kilitli; **uygulama henüz başlamadı.**
- Sıradaki iş: P-Rust Rust crate iskeleti (`ra_ap_syntax` ile kayıpsız roundtrip, LEB128 codec, `cargo check/test` doğrulayıcısı).
- Eğitim: Google Colab (40–48 GB VRAM), LoRA SFT → GRPO + RLVR. Henüz başlamadı.
- Token veya hız kazancı kanıtlanmış değildir. v0.1'in beklenen kazancı hedefli düzenleme ve derleme geçiş oranıdır; token kazancı ikinci aşamadaki 16-bit sözlük alternatifine bağlıdır.

## Eski yapı

Çok dilli (17 hedefli) ortak program dönemine ait kod, plan, ADR ve belgeler silinmedi; **ESKİ — DEĞİŞTİRİLDİ** olarak etiketlendi. Envanter: [docs/LEGACY.md](docs/LEGACY.md).

## Çalışma kuralları

[AGENTS.md](AGENTS.md) ve [GitHub akışı](docs/operations/WORKFLOW.md) geçerlidir. Mevcut CI (eski plan bütünlüğü ve Java işleri) Rust CI eklenene kadar çalışmaya devam eder: `python3 scripts/validate_plan.py`.

Repo özeldir; lisans kararı verilmedi.

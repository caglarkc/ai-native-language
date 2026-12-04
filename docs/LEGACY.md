# Eski yapı envanteri — çok dilli dönem

**Durum: ESKİ — DEĞİŞTİRİLDİ (2026-12-02).** Proje, 17 hedefli ortak program yaklaşımından **tek dil, tek hedef Rust (P-Rust)** yönüne geçti. Bağlayıcı belgeler: [D13](decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](spec/P-RUST-v0.1.md), [geçiş raporu](research/2026-12-02-rust-gecis-raporu.md).

Aşağıdakiler **silinmedi**; tarihsel kayıt olarak ve mevcut CI işleri kırılmasın diye yerinde tutuluyor. Hiçbiri yeni yön için bağlayıcı değildir. Fiziksel arşivleme (ör. `archive/` altına taşıma) yeni Rust planı ve CI hazır olduğunda yapılacak (rapor §6, A9).

## Kod ve deneyler

| Yol | İçerik |
|---|---|
| `language_core/` | 17 dil importer/emitter'ı, P/0.1–0.2 çekirdeği, AIPRG01 codec, JS/TS çalışma zamanı. (`emit_rust*`, `import_rust_project_v02.py` yalnız referans; P-Rust araç zinciri yeni bir Rust crate'i olarak yazılacak.) |
| `baseline/`, `metrics/` | Eski baseline ajanı ve CPU metrik düzeneği. |
| `experiments/` | F01–F03 deneyleri (Java, javac/OpenRewrite, model serving). |
| `prototype/`, `tests/prototype/`, `tests/java-smoke/`, `tests/eo68/`, `tests/metrics/`, `tests/test_f02_split_verify.py` | Java 21 prototipi ve testleri. |
| `environment/` | Java temiz ortam Docker imajı. |
| `scripts/validate_*.py`, `scripts/java-smoke.sh`, `scripts/test-metrics.sh` | Eski plan/F00/F01 doğrulayıcıları (CI'da çalışmaya devam ediyor). |
| `.github/workflows/java-clean.yml`, `plan-integrity.yml` | Eski CI işleri; Rust CI eklendiğinde yeniden düzenlenecek. |

## Belgeler

| Yol | İçerik |
|---|---|
| `docs/plan/` | 16 faz, 76 görev, 17 hedefli ana plan ve görev takibi. |
| `docs/decisions/F01-*.md`, `F02-T01-architecture.md` | D01–D12 ADR'leri (Java 21 prototip, JVM frontend, çok dilli P). |
| `docs/profiles/`, `docs/contracts/`, `docs/data/` | Hedef dil profilleri, sözleşmeler (JSON dahil: `capability-matrix.json`, `language-platform-matrix.json`, `requirements.json` …), veri bölme kayıtları. |
| `docs/spec/F02-T03-*`, `docs/spec/core-v02-proposal.md` | P/0.1–0.2 şema ve sözleşme taslakları. (`docs/spec/P-RUST-v0.1.md` yenidir ve bağlayıcıdır.) |
| `docs/evidence/` | F00–F03 kanıt kayıtları. |
| `docs/operations/JAVASCRIPT_WORKFLOW.md`, `JAVA_BUILD_CONTEXT.md` | Eski iş akışları. |
| `prompts/MANAGER_START.md`, `prompts/SUBAGENT_TASK.md` | Eski plana göre yazılmış yönetici/alt ajan istemleri. |
| `docs/research/archive/` (2026-12-02 öncesi dosyalar) | Konsey arşivi; `provenance.json` ile özetlenmiş, değiştirilmez. |

Markdown belgelerin başına aynı etiket eklendi. JSON dosyaları etiket taşıyamadığı için bu envanterle işaretlenir (görev takibi JSON'una `legacy_notice` alanı eklendi).

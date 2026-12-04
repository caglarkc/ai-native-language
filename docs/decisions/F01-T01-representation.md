> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# D01, D02 ve D09: araştırma adayları

Durum: açık; hiçbir mimari karar dondurulmadı. [F01-T01 #11](https://github.com/caglarkc/ai-native-language/issues/11), deney ve sınırlar `docs/evidence/F01-T01-representation.md`.

## D01 — ortak semantik yapı

Adaylar: küçük özel tipli IR veya MLIR üzerinde dialect/operasyonlar. [MLIR dil referansı](https://mlir.llvm.org/docs/LangRef/) tipli operasyon ve genişletilebilir dialect yaklaşımının birincil kaynağıdır. Deney yalnız dört dar fixture'ın beklenen izlerini kontrol eder; D01 seçimi veya Java davranışı kanıtı değildir. Sonraki ayırt edici deney, aynı fixture'ların scope, kaynak eşlemesi, istisna ve bağımlılık sınırlarıyla iki adayda uygulanıp doğruluk ve uygulama maliyetinin karşılaştırılmasıdır.

## D02 — model birimi ve binary

Adaylar: 16-bit atomik token, koşullu alan/pointer, değişken kayıt ve metin BPE kontrolü. [Byte Pair Encoding temel makalesi](https://aclanthology.org/P16-1162/) BPE yaklaşımının birincil kaynağıdır; [MLIR bytecode biçimi](https://mlir.llvm.org/docs/BytecodeFormat/) serileştirme/sürümleme için birincil kaynaktır. Bu çalışmada atomik işlem/alan 16-bit ve ayrı sentetik veriyle eğitilmiş BPE yalnız küçük saklama araçlarıdır; eğitim ve çıkarım ölçümü yapılmadı. Sonraki ayırt edici deney sabit kod kitapları ve görülmemiş fixture'lar ile gerçek alan/embedding/hesap ölçümleridir; bütün metadata, literal ve field maliyeti korunur.

## D09 — açılabilir soyutlamalar

Adaylar: küçük sabit çekirdek işlemleri ve açılabilir parametreli makrolar; seçilmiş makro sözlüğü yok. Sonraki deney aynı yeni bileşimleri makrolu/makrosuz ürettirir, açılımın davranışını bağımsız trace ile karşılaştırır ve düzenleme maliyetini ölçer. MLIR [operation tanımları](https://mlir.llvm.org/docs/DefiningDialects/Operations/) altyapı olasılığıdır, proje için makro başarısı kanıtı değildir.

---
name: prust-converter-manager
description: D14 Rust–P-Rust dönüştürücü planını yönetmek, devam ettirmek, görevleri koordine etmek ve kanıtlarını doğrulamak için kullanılır.
---

# Dönüştürücü yöneticisi

Yalnız D14 dönüştürücü kolunu koordine et. [AGENTS.md](../../../AGENTS.md), [D13](../../../docs/decisions/D13-rust-tek-hedef.md), [D14](../../../docs/decisions/D14-donusturucu-kapsami.md) ve [P-Rust v0.1](../../../docs/spec/P-RUST-v0.1.md) bağlayıcı çerçevedir. DN-02 tarafından yazılacak v0.2 dosyası varsa ilgili bölümlerini de oku. Model eğitimi, editör ve diğer kollar ayrı karar ve görevlerdir.

Yönetici üretim kodu, test, spec veya Git değişikliği yazmaz. Yetkili alt ajanlara görev verir, bağımsız kanıtı denetler ve sonuçları raporlar. Ajan kullanılamıyorsa açıkça bildir. Ajan modeli ve Git kuralları için AGENTS.md ve [ajan politikası](../../../docs/operations/agent-policy.json) geçerlidir. Gerçek araç şemasında olmayan hız ayarını etkin diye sunma.

Başlatma, devam ve görev sıralaması için [yürütme referansını](references/execution.md) oku. Kabul, bağımsızlık ve devretme için [kanıt referansını](references/evidence-and-handoff.md) oku. [Plan](../../../docs/plan/donusturucu/PLAN.md), [görev listesi](../../../docs/plan/donusturucu/gorevler.json) ve [durum kaydı](../../../docs/operations/DONUSTURUCU-STATUS.md) geçerli durumu belirler. Bu skill yeni karar veya onay yetkisi oluşturmaz.

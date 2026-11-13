# G02 tutarlılık değerlendirmesi — not_run

G02 kararı bağımsız inceleme ve yönetici değerlendirmesi gerektirir; bu dosya hazır kanıt indeksidir, kapı geçişi değildir.

- Plan 1.1 ve bağımlılıklar: [F02-T02](F02-T02-plan-revision.md), [ana plan](../plan/ortak-dil-tam-proje-plani.md).
- ADR D01–D12: [F02-T01](../decisions/F02-T01-architecture.md), G01 araştırma sınırı [G01](G01-index.md).
- Şema/API, model bundle, Java profil ve oracle sınırları: [F02-T03](F02-T03-contract-draft.md), [Java 21](../profiles/F02-T03-java21-draft.md), [oracle tasarımları](../spec/F02-T03-oracles-draft.md). G09 kapsamı minimum profilin ötesindedir.
- Veri split ve deney ön kaydı: [F02-T04](F02-T04-split.md), [split manifesti](../data/F02-T04-dataset-split-manifest.md). Pilot 96 görev F07'de hazırlanır; final N F10'da güç analiziyle belirlenir; F14 gizli oracle ve ürün değerlendirmesi daha sonra yapılır.

Kontrol soruları: plan/sözleşme/profil/versiyonlar ve sınırlar uyumlu mu; veri hakları ve source/repo/zaman sızıntı denetimi tamam ve mühür doğrulanmış mı; gizli rezerv sızıntısı olmadan prosedürel körlük ve gerçek sınırlamalar açık mı; deney sırası, F07 önkoşulu, değişim/FB13 ve F10 örneklem kararı korunuyor mu? Eksik kanıt PASS değildir. Bu dizin ürün testi veya model eğitimi sonucu değildir.

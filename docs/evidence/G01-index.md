# G01 araştırma kapısı — bağımsız incelemeyle geçti

G01 kriteri D01–D12 için kanıt, adaylar ve geçerli karar veya ayırt edici sonraki deneydir. Yönetici bu sınırlı araştırma kapısını, sabit `c83d9333cf57e2d2df11638eefdfc50c500c5029` üzerinden [bağımsız Terra/high ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/20#issuecomment-6841347175) ile kabul etti. Bu ayrı insan onayı, ürün veya mimari tamamlanması değildir; G02–G15 not_run. Her kararın sınırları ve sonraki deneyi ilgili kayıtta geçerlidir.

- D01, D02, D09: [temsil](../decisions/F01-T01-representation.md) ve [kanıt](F01-T01-representation.md).
- D03, D04: [Java frontend](../decisions/F01-T02-java-frontends.md) ve [kanıt](F01-T02-java-frontends.md).
- D05, D06, D07: [model](../decisions/F01-T03-model-serving.md) ve [kanıt](F01-T03-model-serving.md).
- D08, D11: [semantik ve dağıtım](../decisions/F01-T04-semantics-distribution.md) ve [kanıt](F01-T04-semantics.md).
- D10, D12: [veri ve bütçe](../decisions/F01-T05-data-budget.md) ve [kanıt](F01-T05-budget.md).

F01-T04 1.322 alt gereksinim boşluğu ve 289 değerlendirilmemiş aktarım yönü, F01-T03 1/4 exact sonuçlar, tek token VJP hatası ve özel serving eksikliği, R01, tam eğitim süresi/maliyeti ve veri emeği bilinmezleri, veri hakları ve yayın yetkisi açık kalır. F02 kaynak ve repo/zaman split mühürlemesi F07 dönüşümünden önce tamamlanmalıdır.

Bağımsız tekrar 5.531 sn süreç duvar üst sınırı, 2.924 sn çocuk CPU, 3,312,016,140 bayt MLX allocator peak, 1,557,184,512 bayt süreç RSS raporladı; orijinal checkpoint hash değişmedi. Ham inceleme logu arşivlenmiş sayılmaz; GPU kernel süresi ve sistem toplam RAM ölçülmedi. T05 kaynak profil ve koşullu maliyetler [kanıtta](F01-T05-budget.md); A100 senaryoları $2.09/GPU-saat üzerinden hesaplanır.

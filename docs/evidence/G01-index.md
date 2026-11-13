# G01 değerlendirme indeksi — kapı çalıştırılmadı

Bu indeks yalnız kanıt bulmayı kolaylaştırır; G01 not_run. Her karar önerisi, sınırlama ve ayırt edici sonraki deney ilgili kayıtta gözden geçirilmelidir.

- D01, D02, D09: [temsil](../decisions/F01-T01-representation.md) ve [kanıt](F01-T01-representation.md).
- D03, D04: [Java frontend](../decisions/F01-T02-java-frontends.md) ve [kanıt](F01-T02-java-frontends.md).
- D05, D06, D07: [model](../decisions/F01-T03-model-serving.md) ve [kanıt](F01-T03-model-serving.md).
- D08, D11: [semantik ve dağıtım](../decisions/F01-T04-semantics-distribution.md) ve [kanıt](F01-T04-semantics.md).
- D10, D12: [veri ve bütçe](../decisions/F01-T05-data-budget.md) ve [kanıt](F01-T05-budget.md).

F01-T04 1.322 alt gereksinim boşluğu, F01-T03 1/4 exact sonuçlar ve VJP hatası, F01-T05 dış GPU maliyeti ve veri emeği bilinmezleri açık kalır. Bu eksiklerin kapı etkisi bağımsız G01 değerlendirmesinin konusudur.

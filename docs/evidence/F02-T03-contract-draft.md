# F02-T03 alt paket A — inceleme kanıtı

Başlangıç main `d5f930442f41575b4e6fff6dc9293d81d3a5020b`; [issue #25](https://github.com/caglarkc/ai-native-language/issues/25). [API ve işlem taslağı](../spec/F02-T03-contract-draft.md) ile [gelecekteki oracle tasarımı](../spec/F02-T03-oracles-draft.md) bağımsız incelenebilir ilk alt pakettir; bunlar ürün davranışı veya dondurulmuş şema iddiası değildir. T03 `in_review`, commit alanı null, G02 `not_run`; T04 planlı.

Açık işler: P'nin tüm alanları ve binary byte düzeyi tanımı; Java 21 minimum profil; resmi kaynakla 17 hedef için kesin sürüm/OS/araç zinciri; host sürümleri ve Spring Boot/Thymeleaf/H2 fixture uyumu; somut bundle uyumluluk ve migration matrisi. Bu işler tamamlanmadan T03 kabul edilmez. Temsil adayları ve 17 hedef korunur. Test fixture'ları yalnız tasarım; ürün testi, model eğitimi, indirme veya yeni harcama yok.

Plan ve kapsam statik doğrulaması PR açıklamasında kaydedilir; bunlar semantik veya ürün uygunluğu kanıtı değildir.

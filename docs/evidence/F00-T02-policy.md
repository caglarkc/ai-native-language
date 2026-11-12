# F00-T02 kabul ve bütçe sözleşmesi kanıtı

- Başlangıç main: `3793eadf4bc403f506154180e516c87de54f17d7`; [F00-T01 merge sonrası kayıt](https://github.com/caglarkc/ai-native-language/pull/4#issuecomment-6837628515).
- İş: [F00-T02 #5](https://github.com/caglarkc/ai-native-language/issues/5). Çıktı: `docs/contracts/acceptance-policy.json`.
- `python3 scripts/validate_f00_acceptance.py`: PASS; kaydedilen eşikler ve kaynak sınırları kontrol edildi.
- `python3 scripts/validate_f00_scope.py` ve `python3 scripts/validate_plan.py`: PASS; 16 faz, 76 görev, 16 kapı ve 17 hedef.
- Politika ölçüm öncesi karardır; hiçbir araştırma veya ürün sonucu çalıştırılmış sayılmaz. G00 not_run; bağımsız inceleme ve PR CI bekleniyor.
- İlk bağımsız inceleme, A/B kaynak tabanlı kolların saf P paydasına yanlış bağlanmasını engelleyici bulgu olarak belirledi. Her kolun kendi bağımsız kabul edilen başarıları payda yapılacak şekilde düzeltildi; ürün fallback maliyeti sayılır ama saf P başarısı sayılmaz. A/B, fallback ve sıfır başarı örnekleri eklendi; son head yeniden inceleme bekler.
- Bağımsız GPT-6.1 Terra/high ajanı düzeltilmiş `b79ce64f2fb1524b32006bfc6a294961763a2aed` için PASS bildirdi: [inceleme kaydı](https://github.com/caglarkc/ai-native-language/pull/6#issuecomment-6837658770). Bu ayrı insan GitHub onayı değildir. Sonraki commit durum/kanıt metadata güncellemesidir; son head ayrıca kontrol edilecektir.

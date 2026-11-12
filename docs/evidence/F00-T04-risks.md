# F00-T04 başlangıç ve risk kaydı kanıtı

- Başlangıç main: `44be97a412efebff98f11e67f3cd52b13d205af3`; [T03 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/8#issuecomment-6837700972).
- İş: [F00-T04 #9](https://github.com/caglarkc/ai-native-language/issues/9). Çıktılar: `docs/contracts/risk-register.json`, `docs/evidence/G00-review.md`.
- `python3 scripts/validate_f00_risks.py`: PASS; açık risk ve D01–D12 sahipliği doğrulandı. Ayrı başlangıç kontrolünde F00 dışı görevler planned ve tüm kapılar not_run bulundu.
- `python3 scripts/validate_f00_data_policy.py`, `python3 scripts/validate_f00_acceptance.py`, `python3 scripts/validate_f00_scope.py`, `python3 scripts/validate_plan.py`: PASS; plan 16 faz / 76 görev / 16 kapı / 17 hedef.
- Bu kontroller riskleri çözmez, ürün testlerini çalıştırmaz veya G00 kararını vermez; bağımsız görev ve kapı incelemesi ile CI bekleniyor.
- Bağımsız GPT-6.1 Terra/high ajanı `2db0d31bdf142d57ad4982781f392e52ca435727` için T04 ve G00 PASS bildirdi: [inceleme](https://github.com/caglarkc/ai-native-language/pull/10#issuecomment-6837726845). Sonraki commit durum/kanıt metadata kaydıdır ve ayrı kontrol edilir.

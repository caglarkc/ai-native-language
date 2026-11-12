# F00-T03 veri ve teslim hakları kanıtı

- Başlangıç main: `49ec2756a3d34790703d0046f6db52ceefa48144`; [F00-T02 merge sonrası kayıt](https://github.com/caglarkc/ai-native-language/pull/6#issuecomment-6837671885).
- İş: [F00-T03 #7](https://github.com/caglarkc/ai-native-language/issues/7). Çıktı: `docs/contracts/data-policy.json`.
- `python3 scripts/validate_f00_data_policy.py`: PASS; politika alanları, ayrı izinler ve pending adaylar kontrol edildi.
- `python3 scripts/validate_f00_acceptance.py`, `python3 scripts/validate_f00_scope.py`, `python3 scripts/validate_plan.py`: PASS. Plan: 16 faz, 76 görev, 16 kapı, 17 hedef.
- Kontroller kaynakların hukuki kullanım hakkını, veri kalitesini veya ürün davranışını doğrulamaz. Hiçbir dış artefakt seçilmedi; G00 not_run; bağımsız inceleme ve CI bekleniyor.

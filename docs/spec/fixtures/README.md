# Şema byte vektörü — 0.1, not_run

`minimal-p.json` kanonik P payload'ıdır; sondaki satır sonu dosya gösterimi içindir, payload'a dahil değildir. `minimal-package.hex` codec sözleşmesi bytes'ı hex gösterir. Uzunluk 1823 bayt, dosya SHA-256 `9130b82969963d93853e774bf3f651fa4df2cb138736cd49d4c96be3ea4f25a7`. Manifestte sıfır bundle hash'i bilerek çözümlenmeyen fixture kimliğidir: codec testinde geçerli yapı, bundle uyumu testinde `INCOMPATIBLE_BUNDLE` beklenir. Sıfır gerçek yayımlanmış artefakt değildir. Beklenen program davranışı `42`; G04/G05 bağımsız interpreter ve Java oracle'ları henüz çalıştırılmadı. Bu vektör statik sözleşme örneğidir, ürün testi değildir.

`minimal-events-a.json` ve `minimal-events-b.json` iki ayrı tam P ve olay akışıdır; const operation ID'si ve sonuç ID'si farklıdır. Statik kontrol örnekleri olaydan geri kurup iki program ve olay akışının ayrı olduğunu doğrular; gerçek model adapter, cache ve semantic davranışı F06 testidir ve not_run kalır.

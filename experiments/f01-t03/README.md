> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../../docs/decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../../docs/spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../../docs/LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# Yeniden üretim ve sınırlar

`docs/evidence/F01-T03/pre-download.md` kaynak hakları, pin ve deney girdileri (bağımsız ön-kayıt zamanlaması doğrulanmadı); `wheels.json` tam çözümlenmiş wheel/hash envanteridir. Önce ayni lisans/izinleri ve diski doğrulayın; internet/girdi kurallarını ihlal etmeyin. Ortam değişkenleri repo kökü altına sabitlenmelidir:

```sh
export PIP_CACHE_DIR="$PWD/.agent-local/f01-t03/pip-cache"
export XDG_CACHE_HOME="$PWD/.agent-local/f01-t03/xdg"
export HF_HOME="$PWD/.agent-local/f01-t03/hf"
export TMPDIR="$PWD/.agent-local/f01-t03/tmp"
python3 -m venv .agent-local/f01-t03/venv
# wheels.json'daki dosya sürümlerini ve hashleri doğruladıktan sonra:
.agent-local/f01-t03/venv/bin/python -m pip install --no-index --find-links .agent-local/f01-t03/wheels 'mlx-lm==0.32.2' 'mlx==0.32.4'
python3 experiments/f01-t03/fetch.py Qwen/Qwen3-0.6B c1899de289a04d12100db370d81485cdf75e47ca .agent-local/f01-t03/model-0.6b
.agent-local/f01-t03/venv/bin/python experiments/f01-t03/watchdog.py .agent-local/f01-t03/repro-watchdog.json .agent-local/f01-t03/venv/bin/python experiments/f01-t03/micro.py .agent-local/f01-t03/model-0.6b .agent-local/f01-t03/repro-run.json
```

İkinci model `Qwen/Qwen3-1.7B` revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e` ile aynı biçimde yüklenir. Doğrulama için sonuç dosyalarını çalışma kanıtlarının üzerine yazmayın. `fetch.py` indirmeden sonra hash doğrular; hak incelemesi ve manifestte yer alan sağlayıcı SHA öncesi çalıştırma gerekir. İlk indirme başarısızsa kısmi dosya/deneme kaydını koruyun. Orijinal model ağırlıkları ve sentetik checkpointler Git dışında kalır. Varyant head denemeleri yeniden çalıştırmak yeni deney/bütçe olarak değerlendirilmelidir; v1–v4 geçmiş kayıtlarıdır. Watchdog GPU kernel süresini ölçmez. Bunlar ürün benchmarkı değildir.

Gelecekte bağımsız doğrulanabilir ön-kayıt için tam protokolü, soruları, oracle'ları, ayarları ve çalıştırılacak kod snapshot'ını deneyden önce commit edip remote'a push edin; o sabit commit'i koşu kaydında belirtin. Hak ve bütçe koşulları ayrıca kullanım öncesi doğrulanır. Bağımsız inceleme tamamlanana kadar tekrara gerekli model ağırlıkları, bağımlılıklar ve checkpointler dahil artefaktları yetkili repo içi alanda saklayın; sonrasında yalnız gereksiz, yeniden üretilebilir dosyaları güvenle temizleyin. Bu ileriye dönük işlem, geçmiş deneyin zamanlamasını geriye dönük doğrulamaz.

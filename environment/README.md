# Java geliştirme kontrolü

Tek komut (mevcut Java 21 JDK ile):

```sh
JAVA_HOME=/path/to/jdk scripts/test-java.sh
```

Çıktı repo içindeki yeni ve boş `.agent-local` dizinine yazılır ve komut bitince silinir. Dış Java bağımlılığı, Maven veya model gerektirmez. Örnek overload, generic bağlama, kapsam ve çalışma zamanı davranışını denetler; proje derleyicisi veya ürün testleri değildir. Kilitli yerel araç macOS aarch64 Temurin 21.0.13+9; Linux amd64 container image digest'i `toolchain.lock` ve Dockerfile'da sabittir. Kendi JDK'nızla komut çalışabilir ancak kilitli araçla eşdeğerlik iddiası yoktur.

CI, image'ı yalnız Dockerfile içeren allowlist bağlamıyla kurar, yalnız test dosyasını ve betiği salt okunur bağlar, boş ayrı çıktı diziniyle ağsız container çalıştırır. Yerelde Docker varsa aynı işlem için workflow'daki adımları kullanın. F05/G09 için gereken ek bağımlılıklar ve gerçek ürün ortamı ayrıca seçilir ve doğrulanır; bu kilit onları kapsamaz.

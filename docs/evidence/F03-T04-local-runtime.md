# Yerel derleme ve runtime envanteri

Kaynaklar ve JDK/venv/Python ağaçları `F03-T04-runtime-manifest.json` ile sabitlenir. Yerel JDK 21, sabit 41 JAR ve `javac -proc:none --release 21 -encoding UTF-8` ile üç kaynak derlendi. Bağımsız ikinci geçici dizindeki derleme aynı envanteri verdi. Runtime denetimi tüm dosya adlarını, tür, izin ve içerik hashlerini kanonik ağaç hash'ine bağlar; ek/eksik dosya ve link farkı reddedilir.

| Sınıf dosyası | SHA-256 |
| --- | --- |
| `LstEdit$1.class` | `3ea474f4bfc1f95688a594a90edbe29f42450f49bbf06dde5e5e43da75139519` |
| `LstEdit$2.class` | `15d308de942b0ba1c4021b23ddc50e46bdc1f0a92a63a544149d186d9812220c` |
| `LstEdit.class` | `043b11e04c37f1976b738ba7771212a844439ad97dd603de0c8dfe54c1a6c8de` |
| `LstInspect$1.class` | `59fd359cddabab4eba18602673edbfc0cbd8c8912966e9f05676156cf1678457` |
| `LstInspect.class` | `7557e8a898f31f0b6867db894924457557f2568a6e51d9d6098f5d54eb008e81` |
| `LstNewClass.class` | `aba8dfc9dbd5771f5bbfcc08f292dec2caf8ed15af148a8c149d5cdc3e7035a7` |

Bu gözlem, sistem kütüphanelerini veya aynı hesaplı kötü niyetli yarışları doğrulamaz. Yerel modelin yüklenmesi, inference, GPU kullanımı ve baseline kalitesi ölçülmedi.

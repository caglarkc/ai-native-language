# EGT-18 — ilk VZ önyükleme denemesi

İş #73. Bu yalnız güvenilir önyükleme araştırmasıdır; doğrulayıcı, köprü, cargo çalışması veya yalıtım kabulü değildir. EGT-18 açık kalır ve bağımsız negatif kontroller EGT-02'ye aittir.

18 Aralık 2026: macOS 26.6.2 ARM64, Xcode Swift, `kern.hv_support: 1`, başlangıç boş alan 8.2 GiB. Projeye ait indirilen Alpine virt 3.25.1 aarch64 ISO SHA-256 `cf1d3e11b10a910f56c09f5c72209f895ad568cc1bf05518958c3d1675bd4ebd`; yayın checksum eşleşti. GPG yayın imzası başarılı, imza anahtarının parmak izi Alpine yayın sayfasındaki `0482D84022F52DF1C4E7CD43293ACD0907D9495A` ile eşleşti. Kernel ve initramfs imzalı ISO'dan çıkarıldı. `hdiutil attach` imajı bağlayamadı; sistem `tar` arşivi okuyabildi.

`scripts/egt18/boot-smoke.swift` 2 CPU, 1 GiB bellek, seri çıkış, ağ ve paylaşılan dizin aygıtı olmayan config kullanır. ISO varsa salt okunur blok aygıtıdır. Ad-hoc imzalanmış launcher'da `com.apple.security.virtualization` görüldü; config doğrulaması geçti. İlk deneme geçersiz `/dev/null` seri girişinde başladı ve exception ile durdu; giriş kaldırıldı. ISO ile ve ayrı ISO olmaksızın kernel+initramfs ile iki deneme de `VZErrorDomain Code=1`, `Internal Virtualization error`, `The virtual machine failed to start` verdi. Guest çalışmadı; neden belirlenmedi. Hiçbir model çıktısı veya güvenilmeyen kod çalıştırılmadı.

`kern.hv_vmm_present: 0`. Virtualization XPC süreci loglarında error/fail/denied/sandbox/hypervisor/entitlement/fatal filtresi ek neden vermedi. Bu işin 122 MiB yeniden üretilebilir indirme ve derlemesi temizlendi; `statvfs` kullanılabilir boş alanı 6500175872 bayt, 6 GiB eşik 6442450944 bayttır. Test için yalnız doğrulanmış, güvenilir kernel ve initramfs kullanılabilir. Her iki denemede guest boot başarısız; self-smoke çalıştırılmadı. Mevcut QEMU bulunmadı; uygun yalıtılmış alternatif doğrulanmadı.

Devam için VZ başlatma hatası gerçek host üzerinde çözülmeli, ardından pinli çevrimdışı toolchain, tek kullanımlık konuk çalışma alanı, sınırlı manifest köprüsü ve uygulayıcı smoke kurulup doğrulanmalı. Bu dosya ve probe üretim kullanımına yetki vermez.

# EGT-18 — APFS clone sentetik depolama ölçümü

İş #101. Canonical `main` 4b9bf9cb16f30d4f7606a8df9e1a82247fe92afa, macOS APFS ve aynı cihazda, yalnız `.agent-local/vz-b` içindeki pinli base dosyasıyla denendi. Ne VM ne model/panel çalıştırıldı. Kaynak SHA-256 `4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801`; boyut 296652864 bayt, işlem öncesi sahipli mantıksal toplam 334966624 bayt.

0700 yeni owned dizin içinde `fclonefileat` ve `CLONE_NOFOLLOW_ANY` ile aynı cihazda ayrı inode yaratıldı; var olan hedef tekrar istendiğinde `EEXIST` döndü. 48 bayt sabit sentetik gzip eklendi ve fsync yapıldı. Kaynak hash'i ve clone prefix hash'i eşleşti ve değişmedi; clone mantıksal boyutu tam kaynak+48 bayttı. Clone dahil teorik sahipli toplam 631619536 bayt, 4 GiB sınırının altındaydı.

`statvfs` kullanılabilir bayt: önce 6726746112; clone sonrası 6726729728; append/fsync sonrası 6726365184; yalnız kendi temp temizliği sonrası 6726762496. Her ölçüm 6442450944 baytlık 6 GiB sınırının üstündeydi. Bu tek ölçüm, başka süreçlerin veya gelecekteki APFS metadata/CoW tüketiminin üst sınırı değildir. Gerçek verifier çalışması bu probe'dan çıkarılamaz.

Ardından aday `staged_clone` fonksiyonu aynı doğrulanmış kaynak ve 45 bayt açık sentetik gzip ile yalnız depolama testi yaptı: başlangıç boş alan 6728720384 bayt; aday boyutu 296652909 bayt; context çıkışında yalnız kendi geçici clone'u silindi. Guest/model çalıştırılmadı. Testler normal ve `python -O` altında 12/12 geçti; CI içindeki APFS syscall testleri mock'tur. Tam verifier kaynak SHA değiştiğinden eski EGT-02 gözlemleri yeni kimliğe aktarılmamış, bağımsız inceleme ve ayrı gerçek smoke beklenmektedir.

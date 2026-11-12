# GitHub ve ajan iş akışı

1. En erken açık fazdaki hazır görevi ana plan ve görev JSON'undan seç.
2. Aynı görev için açık issue/PR varsa yeniden kullan; yoksa görev şablonuyla issue aç.
3. Başlangıç main commit'ini ve dosya sahipliğini kaydet. Branch adında görev kimliğini kullan.
4. Tek yazıcı kilidi al. Aynı checkout'ta ikinci branch veya index işlemi başlatma.
5. Gerekli araştırma/kod ve testleri tamamla; kanıtları docs/evidence içinde küçük raporlar olarak tut. Büyük log/data/weight dosyaları için artefakt bağlantısı ve checksum kullan.
6. PR'a görev durumu ve STATUS güncellemesini dahil et. Yapılan iş ürün kapısını kapatmıyorsa bunu açık yaz.
7. plan-integrity kontrolü ve faza uygun gerçek testler çalışsın. Hazırlık CI'si ürün doğruluğu kanıtı değildir.
8. Bağımsız ajan gerçek diff ve kabul koşullarını incelesin. Bulgular ve düzeltmeleri PR'da izlenebilir olsun.
9. Yetkili entegrasyon ajanı temiz PR'ı merge etsin (varsayılan merge commit; farklı yöntem seçilirse güvenli branch temizliğini ayrıca doğrula). Main'e dönüp gerekli smoke kontrolünü yapsın.
10. İşe ait geçici branch, merge/push ile korunmuşsa ve başka iş için gerekmiyorsa güvenli temizlensin.

## Dal adları

- research/F01-T01-representation
- feat/F04-T03-codec
- fix/F06-T03-cache-invalidation
- test/F14-T01-final-benchmark
- docs/F02-T02-plan-revision

## PR ve durum politikası

GitHub PR numarası ve görev kimliği birbirinin yerine geçmez. Bir fazda birden fazla PR olabilir. Çok geniş PR gerekiyorsa iş önce review edilebilir alt parçalara ayrılır; bunların ana görev bağımlılıkları korunur.

Görev durumları: planned, ready, in_progress, in_review, blocked, rework, completed. Gate durumları: not_run, passed, failed, blocked. Completed görev ve passed gate için evidence boş olamaz.

Görev ve gate kanıtı tam olarak hangi commit/model/codebook/data sürümünün kontrol edildiğini gösterir. Sonraki dokümantasyon commit'i önceki kod commit'ine ait test kanıtını geçersiz kılmaz; kod/şema değişirse ilgili kanıt yenilenir.

## Yazıcı kilidi

Koordinatör tek yazıcı atamasını açık mesajla yapar; entegrasyon ajanı STATUS kaydında aktif yazıcıyı tutar. Yerel oturuma ait hızlı kilit .agent-local altında olabilir; bu klasör Git'e girmez. Kilit sahibinin ölmesi halinde önce git status, çalışan süreçler ve korunmamış değişiklikler incelenir; kör silme yapılmaz.

## Koruma ve yetki

Main korumasının gerçek durumu GitHub'dan kontrol edilir. Hesap planı koruma kurallarına izin vermiyorsa bu eksik kaydedilir ve PR/CI disiplini operasyonel olarak korunur. Koruma mevcutmuş gibi raporlanmaz. Gerekli kuralı sağlayamayan görevde kapsam dışı hesap veya fatura değişikliği yapılmaz.

## Merge sonrası kayıt

PR içinde test edilen head SHA ve o anda doğrulanmış önceki main SHA kaydedilir. Henüz oluşmamış merge SHA veya çalışmamış smoke sonucu yazılmaz. Merge sonrası gerçek main SHA ve smoke sonucu PR takip yorumuna eklenir; sonraki durum PR’ı bu kanıta bağlantı verir. Böylece sonsuz kayıt commit’i döngüsü yaratılmaz.

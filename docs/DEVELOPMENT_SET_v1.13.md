# pln3113_nip — Geliştirme seti v1.13

Kaynak: 02UrbanPlanning (zero2urbanplanning v0.2.0) ile Plan Çiz'in karşılaştırması (12 Kasım 2026).
Hedef: zero2'de çalışan ve NİP 1/5000 ölçeğine uyan geliştirmeleri Plan Çiz'e Türkçe ve MPYY'ye uygun
olarak almak. Her madde testle doğrulanan kabul ölçütleriyle biter; set bitince `pf verify pln3113_nip`
iki QGIS sürümünde geçer, yol ağı dayanıklılık testi (5 tohum × 80 işlem) yerel = tam kurmayı korur.

Dosya sahipliği (paralel çalışma için ayrık): her maddenin dosyaları aşağıda. `dock.py` bağlantısını
master yapar; maddeler arayüz parçasını ayrı modülde ya da dock'un çağıracağı işlevle verir.

## 1. Ada hafızası
Sorun: yol ya da kavşak çözümü bir adayı tamamen örtünce ada silinir (`_adalari_uydur`, "yutulan ada").
Yol başka yere taşınınca ya da çözüm kaldırılınca aynı yerde fonksiyonsuz yeni ada oluşur; fonksiyon,
plan nitelikleri ve AdaNo kaybolur. Ctrl+Z zinciri yalnız geri almayı kurtarır.

Uygulama: silinen ve birleşmede kaybolan adalar nitelikleriyle hatırlanır (en çok 200, en yeni sonda).
Yeni fonksiyonsuz blok oluşacağı zaman hafızada kesişim/birleşim ≥ 0,9 olan kayıt varsa ada o kaydın
katmanına (resmî şemada fonksiyon tablosu) o niteliklerle yazılır; AdaNo boşsa geri verilir. Hafıza plan
gpkg'sinde MPYY dışı bir tabloda durur (e-Plan aktarımına girmez); gpkg yoksa bellekte.
Dosyalar: core/mpyy_road.py (`_adalari_uydur` çevresi), yeni core/ada_hafizasi.py, tests/test_ada_hafizasi_qgis.py.

Kabul:
- Yolu adanın tamamen üstüne çiz (ada silinir), yolu sil/taşı: ada aynı fonksiyon, nitelik ve AdaNo ile döner.
- Dönel kavşak çözümü adayı yutar, çözüm kaldırılır: ada döner.
- Yerel ve tam kurma aynı sonucu verir. Hafıza kaydı e-Plan aktarımında görünmez.
- Birleşik ve resmî şemanın ikisinde de geçer.

## 2. Plan denetimi: tıklanabilir liste ve ağ denetimleri
e-Plan ön denetiminin sonucu düz metin kutusu yerine bir pencerede listelenir: seviye (hata, uyarı, not),
tür, katman, açıklama; satıra tıklayınca harita nesneye yaklaşır ve nesne seçilir; seviyeye göre süzme;
metni panoya kopyalama. Yeni ağ ve ada denetimleri:
- yakalanmamış yol ucu: başka bir aksa 0,1–5 m kala duran ya da onu 5 m'den az geçen uç;
- üst üste binen ya da bir bölümü ortak olan akslar;
- cephesiz ada: hiçbir yol platformuna ya da ada kenarına değmeyen kullanım adası (açık yeşil, orman,
  tarım, su yüzeyi, mera, doğal karakter vb. hariç);
- ince ada: alanı 200 m²'nin altında ya da en dar genişliği 6 m'nin altında olan ada;
- kullanım ile yol kademesi: kentsel çalışma/sanayi/depolama yalnız 2. derece yola cephe veriyorsa not;
  eğitim tesisi otoyola cephe veriyorsa uyarı, 1. derece yola cephe veriyorsa not; konut otoyola
  doğrudan cephe veriyorsa uyarı;
- fonksiyonsuz ada (uyarı), numarasız ada (not).
Eşikler QgsSettings'ten okunur (`pln3113_nip/denetim/...`).
Dosyalar: yeni core/plan_denetimi.py, core/eplan_denetim.py (yeni denetimleri çağırır, her bulgu
geometri taşır), yeni maptools/denetim_penceresi.py, tests/test_plan_denetimi_qgis.py.

Kabul: bilinen hatalı küçük planda her denetim türü beklenen nesneyi bulur, temiz planda bulgu yok;
pencere satırı seçince ilgili nesne katmanda seçili ve tuval kapsamı nesneyi içeriyor.

## 3. Çizim yardımcıları
- Dik yol: aksa tıkla, sonra nokta: noktadan aksa dik inen yol; ya da aks üzerindeki noktadan verilen
  uzunlukta dik yol (sol/sağ tıklama yönüne göre).
- Uzat/kırp tek araç: uca yakın tıklanır; uç bir aksı geçmişse fazlası kırpılır, geçmemişse ilk kestiği
  aksa uzar.
- Adayı N eşit alanlı parçaya böl: ada ve doğrultu (adanın uzun kenarı ya da çizilen yön); parçalar aynı
  niteliklerle ayrı ada; alanlar %1 içinde eşit.
- Plan sınırını ötele: PlanSiniri verilen mesafede içe/dışa; sonuç yeni çizgi (ör. koruma kuşağı ya da
  statü sınırı olarak kullanılır), plan sınırı değişmez.
- Ölçme: mesafe aracı son parçanın uzunluğunu ve yön açısını (kuzeyden, saat yönü) da gösterir.
- Yol Çiz açı kilidi adımı ayarlanabilir (15°, 30°, 45°; varsayılan 45° korunur).
Dosyalar: core/plan_araclari.py, maptools/plan_araclari_tool.py, maptools/mpyy_road_tool.py
(yalnız `_kilitle` ve adım ayarı), tests/test_plan_araclari_qgis.py (ekleme).

Kabul: her geometri işlevi sınanır (dik yolun açısı 90° ± 0,01°, kırpma sonrası uç kesişimde, eşit
bölmede alan farkı < %1, ötelenmiş sınırın her noktası sınırdan verilen mesafede); her araç tek Ctrl+Z ile
geri alınır.

## 4. Çekiç (T) biçimli dönüş cebi
Çıkmaz uçta daire yanında çekiç biçimi: kollar aksa dik, uzunluk ve kol genişliği ayarlanabilir
(varsayılan kol yarı uzunluğu 9,0 m, en az kol genişliği 6,1 m: IFC 2021 D103.4 çekiç dönüş alanı;
dairenin mevcut kaynağı korunur). Yolorta `DonusCebi` alanı yarıçapı, yeni alan `DonusCebiTipi`
("Daire", "Cekic") biçimi taşır; eski planlarda alan yoksa daire varsayılır. Yol Çiz panelinde biçim
seçimi.
Dosyalar: core/mpyy_road.py (`donus_cebi_ekle`, profil alanları), maptools/mpyy_road_panel.py,
core/nip_workspace.py (alan tanımı, gerekiyorsa), tests/test_yol_agi_qgis.py (ekleme).

Kabul: çekiç kolları aksa dik (± 0,5°), kol genişliği ≥ 6,1 m, platform tek parça, ada kenarı cebi
izler, yerel = tam kurma; eski (alansız) planda daire davranışı değişmez.

## 5. Donatı erişim denetimi
Yaya erişimi yol ağı üzerinden: akslar (otoyol hariç) düğümlenir, QGIS ağ grafiği kurulur. Donatı
adaları (Ek-2 kategorileri: eğitim, sağlık, açık-yeşil, ibadet, sosyal-kültürel) cephelerinden, konut
adaları iç noktasından en yakın yola yürüyerek bağlanır. Her kategori için erişim mesafesi tablosu
(planlamacı değiştirebilir; varsayılanların kaynağı kod ve rehberde yazılı). Çıktılar: erişilen konut
alanı ve nüfusun payı (plan bilançosunun ada nüfusuyla), donatı başına 2SFCA sunum endeksi (m²/kişi
standarda oranı; 1 = standart karşılanıyor), erişilemeyen konut adaları katmanı, erişim alanı katmanı.
Dosyalar: yeni core/erisim.py, tests/test_erisim_qgis.py; arayüz için `erisim_hesapla(...)` ve sonuç
katmanı işlevleri (dock bağlantısı master'da).

Kabul: el hesabıyla bilinen ızgara planda ağ mesafesi ±1 m, kapsama payı ve 2SFCA değeri elle hesaplanan
değerle aynı; otoyol yürünmez; bağlantısız konut adası "erişilemez" olur.

## 6. Planlama birimleri
Bilanço zaten bir bölge katmanı alıyor. Eksik olan: birimi çizme ya da seçili adalardan türetme (adalar
artı aralarındaki yollar), birim katmanının plan gpkg'sinde MPYY dışı tablo olarak oluşması, soldan sağa
numaralama, her adanın en çok örtüştüğü birime atanması ve birim başına bilanço tablosu (alan, kullanım
dağılımı, alt-üst nüfus, Ek-2 açığı) ile Excel çıktısı.
Dosyalar: yeni core/planlama_birimi.py, tests/test_planlama_birimi_qgis.py.

Kabul: seçili adalardan türetilen birim adaları ve aradaki yolları kapsar, dışarıya taşmaz; birim
toplamları plan toplamına eşit (birim dışı satırıyla); numaralar sıra kuralına uyar.

## 7. Plan sürümleri
"Sürüm kaydet": plan gpkg'sinin ada ve yol katmanları (kaydedilmemiş düzenlemeler dahil) tarih-saatli
ayrı gpkg'ye (`<plan>_surum_YYYYAAGG_SSDD.gpkg`) yazılır. "Sürümle karşılaştır": seçilen sürümle şimdiki
plan `plan_farki` ile karşılaştırılır (kullanım geçişleri, değişen adalar katmanı, Excel); ayrıca
eklenen ve kalkan adalar ile AdaNo eşleşmesi.
Dosyalar: yeni core/plan_surumu.py, tests/test_plan_surumu_qgis.py.

Kabul: kaydedilen sürüm açılınca nesne sayısı ve alanlar kaydetme anındakiyle aynı (kaydedilmemiş
düzenleme dahil); bilinen bir değişiklik (bir adanın fonksiyonu, bir yeni ada) farkta doğru alanla çıkar.

## 8. Dayanıklılık kontrolleri (zero2'de bulunan hatalar)
Her biri pln3113'te denenir; hata varsa düzeltilir ve testlenir, yoksa test olarak kalır:
- boş hücrenin "NULL" metni olarak okunması (QGIS 3.x);
- tuval KRS'si plan KRS'sinden farklıyken yol çizme, yakalama ve kavşak seçimi;
- başka bir planın katmanları kaldırılınca canlı izleyicinin durması;
- eklenti kaldırıldığında bağlı sinyal kalmaması.

## Dışarıda bırakılanlar
Parsel, yapı, vaziyet planı, kütle karşılaştırması (uygulama imar planı ölçeği); zoning code önayarları
(MPYY'de karşılığı yok). Sağ giriş–sağ çıkış, çok şeritli dönel, katlı kesişme, kavşak aralığı,
yuvarlak köşeli yol, açı kilidi, stil boyacısı, pafta ve bilanço Excel'i zaten var.

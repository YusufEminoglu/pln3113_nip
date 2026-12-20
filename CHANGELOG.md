# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.34.0] - 2026-12-20

### Eklendi
- **Başka katmandan statü getir (`core/plan_araclari.py` `katmandan_statu_al`, `statu_onerisi`, `plan_katmani_mi`; `maptools/statu_getir_penceresi.py`; Plan Çiz > Statü ata menüsünün başı):** başka bir poligon katmanındaki nesneler (kurum verisi, meri plan, çizilmiş sınır) seçilen statü olarak plana yazılır. Geometri olduğu gibi alınır, fonksiyon ve MPYY türü statünün kendisidir; adalara dokunulmaz, tek Ctrl+Z. Seçim varsa yalnız seçili nesneler; isteğe bağlı tek statü olarak birleştirme ve plan onama sınırıyla kırpma. Statü listesi aramalıdır; nitelik değerlerinde statü adı varsa ("KENTSEL SİT", "Kentsel sit alanı") o statü önerilir. Planın kendi katmanları kaynak olamaz.

### Düzeltildi
- **Yapıştırılan statü altındaki adaları kesiyordu (`core/ada_ustte.py` `siniflanmamis_mi`, `ayir`; `maptools/ada_ustte_izleyici.py`):** başka katmandan kopyalanıp birleşik alan katmanına yapıştırılan poligonun fonksiyonu boş olduğu için "Yeni ada üstte" onu ada sayıyor, altındaki adalardan ortak alanı hemen kesiyordu; fonksiyon sonradan statü (ör. kentsel sit alanı) yapılınca sit sınırının içindeki ada parçaları kaybolmuş oluyordu. Fonksiyonu boş yapıştırılan nesne artık beklemeye alınır ve iletiyle bildirilir: fonksiyonu bir ada kullanımı olursa kesim o komut bitince yapılır (ayrı Ctrl+Z adımı), statü olursa hiçbir adaya dokunulmaz. Bekleyen nesneyi başka bir yeni ada da kesmez; kaydetme ya da vazgeçme bekleyenleri bırakır.

## [1.33.0] - 2026-12-20

### Değişti
- **Yeni eklenti simgesi ve panel rozeti (`icons/icon.png`, `icons/avatar.png`; kaynaklar `icons/icon.svg`, `icons/avatar.svg`; üretici `tools/ikon_uret.py`):** kavram "Stüdyo Paftası": kardeş PLN4141'in havadaki mezuniyet kepinin (mezun adayı, üst ölçek) bir alt basamağı, 3. sınıf 1/5000 NİP stüdyosu. Ailenin petrol yeşili kaidesi üzerinde Ek-1e renkli NİP paftası (konut, park, donatı, ticaret; siyah yol platformu ve yol genişlik sembolü), konut adasında üç kademeli kil maket blok, pergel ve üçgen ölçek cetveli; yazı yok. Panel başlığındaki rozet aynı sahnenin yuvarlak hâli (önceki karakter görselinin yerine).

## [1.32.0] - 2026-12-20

### Düzeltildi
- **Statüler adaların altında kalıyordu (`core/nip_birlesik.py` `statuleri_uste_al`, `alan_kademesi`):** birleşik alan katmanında çizim sırası yoktu; statüler (Kontrol'de çakışma sayılmaz) nesnelerin okunma sırasına göre adaların altında kalabiliyor, paftada hiç görünmüyordu (ör. kentsel sit sınırı). Alan stili artık üç kademeyle çizilir: önce adalar (arazi kullanımı), sonra opak dolgulu statüler (afet tehlikeli alan, askerî yasak bölge, OSB ve serbest bölge, milli park, kaptaj, sulak alan ...), en üstte sınır ya da seyrek taramayla çizilen statüler (sit alanı, plan onama sınırı, müdahale sınırları, koruma ve idari sınırlar ...). Hızlı çizim ve ultra kipte de aynı; kayıtlı projelerde açılışta kurulur.
- **Resmî şemada alanlar noktaları ve çizgileri örtüyordu (`core/nip_workspace.py` `RESMI_GRUP_SIRASI`, `resmi_katman_sirasini_duzelt`):** katman ağacında gruplar Alanlar, Çizgiler, Noktalar sırasıyla kuruluyordu (üstteki grup üstte çizilir). Sıra Noktalar, Çizgiler, Alanlar oldu; Alanlar grubunda statü katmanları adaların üstünde, sınır statüleri en üstte. Kayıtlı projelerde açılışta bir kez düzelir (katmanlar yerinde kalır).
- **Seçim vurgusu statüler arasında (`core/secim_vurgusu.py` `_ortuculer`):** resmî şemada seçili bir statü (ör. sit alanı) üstündeki başka bir statünün çizgileri altında yarı görünür kalıyordu; üstündeki statü katmanları sınırla çizilse de örtücü sayılır, seçim en üste çizilir.
- **MPYY lejantı sunum katmanları (`core/mpyy_lejant.py`):** yalnız SINIRLAR grubu üste alınıyordu; sit, afet ve koruma alanları başka gruplarda adaların altında kalabiliyordu. Sunum katmanları da aynı kademeyle dizilir.

## [1.31.0] - 2026-12-20

### Değişti
- **Yol genişlik sembolü (`core/yol_genislik_sembolu.py` `CAP_ORANI`, `CERCEVE_ORANI`, `HALE_ORANI`):** çapı yol genişliğinin 1,65 katı oldu (önceden 1,50; 12 m yolda 19,80 m). Daire çerçevesi ve küsurat çizgisi sabit 0,3 mm yerine çapın %1,5'i (en az 0,1 mm), yazı halesi sabit 0,5 mm yerine yazı boyunun %6'sı: sembol bütünüyle ölçeklenir, 1/5000 paftada ~4 mm'lik dairede çerçeve kalın, rakamlar haleyle boğuk çıkmaz. Dairenin içindeki yol çizgileri 0,3 mm kalır (dışarıdaki yol çizgileriyle birleşir). Kayıtlı projelerde eski sembol açılışta yenilenir (`eski_orani_yenile`).
- **MPYY lejantıyla pafta lejantı yeniler (`core/pafta.py` `mpyy_lejantini_hazirla`):** sunum grubu varsa da planın kaydedilmiş haliyle yeniden kurulur; plan değiştiyse lejant güncel olur (1.30'da çökme yüzünden yalnız yoksa kuruluyordu).
- **Pafta: ada kenarı ve yol aksı varsayılan basılmaz (`core/pafta.py` `ciktida_gizle`, `CIKTIDA_GIZLI_TURLER`; Plan Çiz > 7. Çıktı, "Ada kenarı ve yol aksıyla" kutusu, varsayılan kapalı):** Çizgiler katmanının ADA KENARI (yalnız geometri bölmesi için; MPYY'de sembolü yok) ve YOL ORTA AKSI kuralları pafta haritasında katman stili geçersiz kılmasıyla kapatılır, lejant satırları da çıkar. Yol genişlik sembolü basılır. Plan stili, katman ağacı ve ekran değişmez; MPYY lejantının sunum katmanlarında da çalışır. Elle düzende tasarımcıda haritanın "Katman stillerini kilitle"si kaldırılırsa yeniden görünür.
- **Taramalar vektör (`core/sld_font_markers.py` `taramalari_vektore`, `resources/tarama_svg.json`; üretici `tests/_tarama_vektor_uret.py`):** e-Plan taramaları 96 dpi PNG karolardır (1/5000'de piksel başına ~0,26 mm); 300 dpi paftada bitmap büyütülüyor, çizgiler bulanık, çaprazlar basamaklı çıkıyordu. 93 karonun 92'si vektör SVG karoya çevrildi: tam satır ve sütun çizgileri (ızgara, şerit) ile noktalar birebir dikdörtgen, çaprazlar potrace ile düz çizgi; karo kenarları sarmalı izlendiği için ek yeri yok. Stil kurulurken 190 tarama katmanı aynı karonun gömülü SVG dolgusuyla değişir (karo genişliği zemin metresinde, açı aynı); vektörü aslından kötü çıkan tek karo (15x15 sık çapraz ızgara) PNG kalır. Kayıtlı projelerde açılışta çevrilir. Hızlı çizim ve ultra kip sade rengi SVG karonun zemininden alır; seçim vurgusu vektör taramalı katmanda da seçili adayı sarı gösterir.
- **Çıktı her biçimde aynı ölçüde (`core/sld_font_markers.py` `pikselden_mm`):** e-Plan SLD'lerinde birimi yazılmamış çizgi kalınlıkları, ofsetler ve kesik desenleri QGIS'te piksel oluyordu (ör. MANİA SINIRI, SU ULAŞIM BAĞLANTISI, afet ve risk alanı kenarları, tarama işaretlerinin kenarları); piksel aygıta bağlı olduğu için 300 dpi PNG'de ekrandakinin üçte biri, PDF'te başka kalınlıkta basılıyordu. 96 dpi karşılığıyla milimetreye çevrilir (birleşik ve resmî şema); ekran görünümü aynı kalır. Kayıtlı projelerde açılışta çevrilir (`birlesik_katmanlarini_izle`).

### Düzeltildi
- **Boş geometride çökme (`core/guvenli_dizin.py` `dizine_ekle`; ağ durumu görevi `maptools/yol_agi_izleyici.py`):** QGIS 3.44'te `QgsSpatialIndex.addFeature(kimlik, kutu)` boş geometrinin null kutusunu (ör. `LineString EMPTY`; `hasGeometry()` yine doğru döner) ya da sonlu olmayan kutuyu almaz, R*-ağacı bölünürken QGIS düşer. 1.30'da bir öğrencinin planında arka plandaki yol ağı durumu görevi bu yüzden düştü (`ag_durumu_geometrilerden`). Kutuyla dizine ekleyen 23 yer (yol ağı motoru, MERİ aktarımı, plan denetimi, kavşak araçları, irdeleme, kırılganlık endeksi) geçersiz kutuyu atlar; ağ durumu boş aksları hiç taramaz.
- **Kural ağaçlarında aynı bellek bozulması (`core/kural_kopyasi.py` `cpp_kopya`; tam stil, daraltılmış stil, yol genişlik sembolü ve yazıları, ada numarası ve sınır yazıları, erişim stili):** MPYY lejantındaki kök neden eklentinin öbür kural kuruluşlarında da vardı: Python'da kurulan `QgsRuleBasedRenderer.Rule` / `QgsRuleBasedLabeling.Rule` ağaca giriyor, ağaç C++'ta silinince (proje kapanınca, katman ya da stil değişince) SIP habersiz kalıyor, bellek bozuluyordu. Örneğin eski projede açılışta yenilenen yol genişlik sembolü proje kapatılırken QGIS'i düşürebiliyordu (testte 16 koşuda 12). Bütün kurallar Python'da kurulup ağaca C++ kopyasıyla girer (16 kuruluş); aynı koşullarda 32 koşuda çökme yok.
- **Eklenti kapanırken çökme (`maptools/ada_ustte_izleyici.py`):** Yeni ada üstte izleyicisi silinmiş katmanın sinyalinden ayrılmaya çalışıyordu; projeyle yüklenen katman silinince SIP haberdar olmayabildiği için bu, hata yerine erişim ihlali veriyordu. İzleyici katmanın `willBeDeleted` sinyaliyle kaydı düşürür, yalnız projede yaşayan katmandan ayrılır.
- **MPYY lejantını art arda kurup kaldırırken çökme (`core/mpyy_lejant.py` `duz_renderer`):** sunum stilinin düzleştirilmesi Python'da `QgsRuleBasedRenderer.Rule` kuruyordu. SIP bunları türetilmiş sınıf olarak ayırır; C++ `Rule` yıkıcısı sanal olmadığı için renderer silinince SIP haberdar olmaz ve özyinelemeli iç fonksiyonun döngüde tuttuğu sarmalayıcı sonradan çöp toplanırken serbest bırakılmış (çoğu kez yeniden kullanılmış) belleğe yazar; QGIS rastgele yerde düşer. Düzleştirme artık XML üzerinden yapılır (`save` → DOM → `QgsFeatureRenderer.load`), Python'da kural nesnesi kurulmaz.

## [1.30.0] - 2026-12-20

### Eklendi
- **Çıktı biçimleri (`core/pafta.py` `paftalari_disa_aktar`, `goruntu_yaz`, `svg_yaz`, `html_yaz`; Plan Çiz > 7. Çıktı ve sürümler, Biçim listesi):** paftalar PDF, PNG, JPG/JPEG, TIFF, SVG ya da HTML yazılır. Raster çıktılar 300 dpi'dır, yanlarına dünya dosyası (.pgw, .jgw, .tfw) yazılır, TIFF GeoTIFF'tir; sayfa yaklaşık 150 MP'yi aşarsa DPI düşürülür (`raster_dpi`) ve ileti çubuğunda söylenir. HTML bütün paftaların ekran çözünürlüğündeki PNG'lerini gömülü tek sayfadır (plan adı, ölçek, tarih, ölçekli baskı için PDF notu).
- **Özel boy, tek sayfa (`ozel_kagit`, `rulo_uyarisi`; kağıt listesinde "Özel boy (tek sayfa)"):** plan sınırının tamamı ölçek bozulmadan tek sayfaya sığar; sayfa, sınır kutusunun ölçekteki boyu, kenar payı ve lejant şeridi kadar büyütülür, 10 mm'ye yuvarlanır. Kısa kenar 914/1067 mm plotter rulosundan genişse uyarılır; PDF sayfa sınırını (5080 mm) aşarsa açık hata ve paftalı çıktı önerisi.
- **Pafta anahtarı (`_pafta_anahtari`):** birden çok paftada her paftanın şeridinde bütün paftaların ızgarası, kırmızıyla plan sınırı ve o paftanın yeri (gri).
- **Düzeni elle ayarla (`elle_duzen`; yeni düğme):** tek düzen kurulur, Düzen Tasarımcısı'nda açılır; sayfa, çerçeve ve içerik elle değişir, ölçek değişmez.
- **MPYY lejantıyla (`mpyy_lejantini_hazirla`; kutu, varsayılan açık):** MPYY 1.1.7 lejantı yoksa pafta ve elle düzenden önce kurulur, gizliyse görünür yapılır; varsa yeniden kurulmaz (sunum grubunu üst üste kurmak QGIS'i düşürebiliyor, bkz. Bilinen sorunlar).

### Değişti
- **Ölçek kilidi (`olcegi_kilitle`):** her pafta düzeninde harita ölçeği veri tanımlı olarak plan ölçeğine (1/5000, 1/10000, 1/25000) sabitlenir; düzen elle düzenlenirken ölçek değişmez. Raster dünya dosyası için düzenin referans haritası pafta haritasıdır.

### Bilinen sorunlar
- MPYY lejantını art arda kurup kaldırmak ("MPYY uyumlu lejant oluştur" / "MPYY lejantını kaldır") QGIS'i ender ve rastgele düşürebilir (1.27.0'dan beri; döngüde 5-36 tur). Bir kez kurmak güvenlidir. İnceleniyor.

## [1.29.0] - 2026-12-19

### Eklendi
- **Açık uçlu yoğunluk gir (`core/yogunluk_araclari.py` `acik_uclu_bos_adalar`, `acik_uclu_yaz`; `maptools/yogunluk_penceresi.py`; Plan Çiz > 6. Plan bilançosu):** seyrek (50 kişi/ha altı) ve çok yüksek (gelişmede 401, mevcutta 601 kişi/ha üstü) kademelerin Ek-1e aralığının bir ucu açıktır. Pencere YogunlukDeger'i boş bu adaları gelişme konut, mevcut konut ve karma alan için ayrı ayrı (gelişme ve mevcut seyrek ayrı satır) ada sayısıyla listeler; her satıra bir kişi/ha değeri girilir ve o adaların hepsine yazılır. Değer kademenin aralığında olmalı (seyrek 1-50, çok yüksek alt sınırdan yukarı); 0 bırakılan satır yazılmaz, dolu değerler değişmez; tek Ctrl+Z.

### Değişti
- **Açık uçlu kademede YogunlukDeger boşsa UYARI (`core/plan_bilancosu.py` `ACIK_UCLU_UYARI`, `core/plan_denetimi.py`):** önceden not olan bulgu artık uyarıdır (hata değil): seyrek ve çok yüksek kademeli konut adası (gelişme ve mevcut) ve açık uçlu KarmaKademe'li karma alan, değer girilmediği için nüfusu belirsiz. Adalar tek bulguda toplanır, metin "Açık uçlu yoğunluk gir"i gösterir. Öbür kademelerde boş değer not kalır.
- **Aralık eşikleri düğmesi kavşak denetimini de çalıştırır (`core/eplan_denetim.py` `kavsak_denetimi`; Plan Çiz > 3. Kavşak çözümü, altıncı simge):** pencerenin "Kaydet ve denetle" düğmesi eşikleri kaydeder ve yalnız kavşak denetimlerini (ana yolda kavşak aralığı, otoyolda hemzemin kesişme) hemen çalıştırır; e-Plan ön denetimine gitmek gerekmez. Bulgular ön denetimle aynı pencerede listelenir, satır haritada gösterilir, "Yeniden denetle" listeyi yeniler. İptal eşikleri değiştirmez, denetim çalışmaz.

## [1.28.0] - 2026-12-19

### Eklendi
- **Yeni ada üstte: alttakini kes (`core/ada_ustte.py`, `maptools/ada_ustte_izleyici.py`; Plan Çiz > 2. Çizim yardımcıları, üçüncü sıranın sonu):** başka bir katmandan kopyalanıp plana yapıştırılan ya da QGIS'in poligon ekleme aracıyla çizilen ada olduğu gibi kalır; örtüştüğü mevcut adalardan ortak alan çıkarılır, ada-ada çakışması doğmaz. Kesilen ada birden çok parçaya ayrılırsa en büyük parça adanın kendisinde (AdaNo ile) kalır, diğerleri aynı niteliklerle ayrı ada olur; 50 m²'den küçük kırıntı ada olmaz (yol motorunun kuralı). Yalnız adalar kesilir: yol platformu ve plan sınırı kesilmez. Tamamen örtülen ada silinmez, dokunulmaz ve uyarılır. Aynı anda yapıştırılan adalar birbirini kesmez. Kesim ayrı geri alma adımıdır (ilk Ctrl+Z kesimi, ikincisi yapıştırmayı geri alır). Açık/kapalı düğme; varsayılan açık, ayar hatırlanır. Resmî şemada fonksiyon tabloları ve ara katman da kesilir.

### Değişti
- **Eklentinin düzenleme komutları işaretli açılır (`core/mpyy_road.py` `eklenti_komutu_ac`):** yol ağı, ada bölme, kavşak adası gibi eklenti işlemlerinin eklediği adalar "yeni ada üstte" kesimine girmez; yalnız QGIS'in kendi komutları (yapıştırma, nesne ekleme) kesimi tetikler.

## [1.27.0] - 2026-12-18

### Eklendi
- **MPYY uyumlu lejant oluştur (`core/mpyy_lejant.py`; Plan Çiz > 7. Çıktı ve sürümler):** birleşik planın lejantı fonksiyon formundaki seçim zinciriyle kurulur: üst konu grubu > alt sınıf > plan fonksiyonu (MPYY 1.1.7, Ek-1e kataloğu sırası). Katman ağacının en üstüne "MPYY 1.1.7 Lejantı" grubu açılır; her üst konu grubu bir grup, her alt sınıf bir katmandır (alt sınıfta birden çok geometri varsa, ör. KARAYOLLARI, alt sınıf grubu ve geometri katmanları). Lejantta yalnız planda çizilmiş fonksiyonlar, tür başlığı olmadan tek düzeyde durur. İsteğe bağlıdır; varsayılan görünüm değişmez.
- **Sunum katmanları** aynı GeoPackage tablosunun süzgeçli, salt okunur görünümleridir: veri kopyalanmaz, üç birleşik katman ve veritabanı değişmez. Çizim plan katmanlarınınkiyle aynıdır (testte piksel farkı 0). Sunum açıkken plan katmanları gizlenir; katman sırası noktalar, çizgiler, sınır alanları, öbür alanlardır. "MPYY lejantını kaldır" grubu siler, görünürlüğü ve katman sırasını eski haline getirir. Kaydedilmemiş düzenleme varken araç açık bir uyarı verir.
- **Pafta:** sunum grubu görünürken pafta lejantı aynı üst grup > alt sınıf ağacıyla kurulur (`core/pafta.py`).

### Değişti
- **Sunum katmanları plan katmanı sayılmaz (`core/nip_birlesik.py` `SUNUM_PROPERTY`, `_sunum_mu`):** sürükle-bırak düzeni, form bağlantısı onarımı ve ada kenarı koruması bu işaretli katmanları atlar.

## [1.26.4] - 2026-12-17

### Değişti
- **Ultra hızlı taslak kipinde Yol sil (`maptools/plan_araclari_tool.py`):** araç ağı her tıklamada yeniden kurmaz; yalnız aksı siler ve silmeyi bekleyen değişiklik sayar (Yol Çiz'deki gibi). Platform, kavşaklar ve adalar 'Ağı kur' ile tek seferde kurulur.
- **Yol sil ipucu:** birden çok yol için Yolorta'da seçip Delete'e basılabileceği yazılır; canlı izleyici silmeleri toplar ve ağı bir kez kurar.

### Düzeltildi
- **Ultra hızlı taslak kipinde QGIS'in Delete komutuyla silinen yol akslarının platformu ve ada kenarları sessizce yerinde kalıyordu (`core/ultra_mod.py`):** canlı izleyici bu kipte kapalı olduğu için silme sayılmıyor, kip kapanırken 'Ağı kur' sorusu gelmiyordu. Silinen Yolorta aksları (ada kenarı değil) artık bekleyen değişiklik sayılır; durum satırı ve kapanış sorusu "bekleyen yol değişikliği" der.

## [1.26.3] - 2026-12-16

### Eklendi
- **Konut yoğunluğu ve Ada künyesi: YogunlukDeger girilse de MPYY aralığı (`core/plan_bilancosu.py` `mevzuat_nufusu`, `deger_durumu`; `core/irdeleme.py`):** her konut ve karma adada kademenin Ek-1e aralığı (kişi/ha), bu aralığın sınırlarına göre mevzuat alt ve üst nüfusu ve YogunlukDeger'in durumu (kademe aralığında, altında, üstünde, girilmedi). Hesap nüfusu eskisi gibi YogunlukDeger'le kalır. Özet: planın mevzuat aralığına göre nüfusu (alt - üst; üst sınırı olmayan kademe belirtilir) ve aralık dışı değerli adalar.
- **Ada künyesi:** kişi başı erişilebilir yeşil sütunu ("Kişi başı erişilebilir yeşil" irdelemesiyle aynı) ve "yol parçasına yüklenen emisyon" katmanı (her adanın araç yolculuğu ve CO2'si ön cephesinin bağlandığı yol parçasına; varsayım olarak işaretli).
- **Sürükle-bırak:** fonksiyon kataloğu olmayan ya da QGIS "Katmanları paketle" ile tablo adları değişmiş (Alanlar, Çizgiler ...) plan dosyası bırakılınca sessiz kalınmaz; dosya başına bir kez "Veritabanını onar ve içe aktar" önerisi (`nip_birlesik.paket_ipucu`).

### Değişti
- **Ağ sayfası OD aracının engel eşiği 1,35 yerine 1,5 (`algorithms/alg_od_matrix.py` `ENGEL_ESIGI`):** İrdeleme OD matrisinin dolambaç eşiğiyle aynı (Hess ve ark. 1997; Dill 2004); düzenli ızgarada köşegen çiftlerin yarısını engel saymaz. Arzu hattı lejantı eşiği değerden yazar.

## [1.26.2] - 2026-12-16

1.26.1 etiketlendi ama Hub güvenlik taraması (bandit B608, tablo adıyla kurulan SQL) yüzünden yayımlanmadı; 1.26.2 aynı içeriği taramadan geçen kodla taşır.

### Eklendi
- **Plan Çiz > 5. Onarım ve denetim > "🎨 Stilleri ve formları yenile" (`core/nip_birlesik.py` `proje_stillerini_yenile`, `dock.py`):** öğrencinin bozduğu semboloji, etiketler, form, değer listeleri, varsayılan değerler, ⚠ Kontrol ve ölçü alanları projedeki plan katmanlarında yerinde yeniden kurulur; veri değişmez, stil dosyanın varsayılan stili olarak da yazılır. Resmî şemada resmî lejant kurulur. Katalog tabloları yoksa uyarır ve onarımı önerir.

### Düzeltildi
- **Veritabanını onar ve içe aktar, QGIS "Katmanları paketle" ile kaydedilmiş dosyada "Dosyada plan tablosu yok" diyerek duruyordu (`core/plan_birlestir.py`):** tablo adları katman adına dönmüş (Alanlar, Çizgiler, Noktalar) ve fonksiyon kataloğu pakete girmemiş dosyada plan tabloları içeriklerinden (geometri türü, fonksiyon ve mpyy_tur sütunları) tanınır, doğru adlarla aktarılır ("Tablo adı" bulgusu). Kataloğu olmayan birleşik dosya resmî şema sanılmaz.

## [1.26.0] - 2026-12-16

### Eklendi
- **İrdeleme "Ada künyesi" (Konut grubu; `core/irdeleme.py`, yeni `core/ada_kunyesi.py`):** planın bütün adaları için tek satır, katman (adlı stiller), tablo ve Excel. Nüfus brüt yapı alanı x YogunlukDeger (boşsa kademe ortası, uyarıyla), istihdam ve günlük araç/yaya yolculuğu NİP & DOP'un işlevleriyle (kurallar kutusu açıksa onun değerleri), DOP sınıfı ve DOP esas alanına girişi, brüt yapı bileşeni ve konut adasına düşen donatı ve iç yol payı (plan bilançosuyla aynı), Ek-2 Kıyas sekmelerindeki meri plan ve mevcut durum katmanlarına göre alan ağırlıklı nüfus artışı, okul çağı nüfusu, su, atık su, katı atık, tahmini otomobil ve genel otopark, taşıt-km ve CO2/NOx/PM2,5, en yakın toplanma alanına ağ mesafesi. Su, atık, yolculuk uzunluğu ve salım katsayıları literatür değeri, kaynaklarıyla (İller Bankası 2013, TÜİK 2024, JICA ve İBB, EMEP/EEA 2023); Ayarlar'da "Ada künyesi varsayımları" ve teslim raporunun Varsayımlar bölümünde.
- `nip_calculator.ada_dop_sinifi`, `ada_istihdam`, `ada_yolculuk`: NİP & DOP motorunun ada başına kural uygulaması tek işlevde (motor ve ada künyesi aynı işlevi kullanır); `ek2_kiyas_qgis.katman_nip_hesabi` ada satırlarını da verir.

### Değişti
- **İrdeleme "Afet toplanma ve barınma alanları" (`core/irdeleme.py`, `core/kullanim_sinifi.py`, `dock.py`):**
  - Parklar (park, çocuk bahçesi, oyun alanı, rekreasyon, meydan ...) varsayılan olarak toplanma alanıdır; mezarlık, kent ormanı, ağaçlandırma, pasif ve ekolojik yeşil sayılmaz. Ayar "Parkları toplanma alanı say" (eski `afet_yesil_dahil` anahtarı motor ayarında okunur; projede saklanan 1.25 değeri okunmaz).
  - MPYY "AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI" artık toplanma alanı sayılmaz: hizmet ve lojistik alanıdır, sayısı yalnız bilgi olarak yazılır.
  - Yeni: geçici barınma (çadırkent) alanları. Büyüklük eşiğini (varsayılan 10 ha) aşan parklar ve adında BARINMA ya da ÇADIRKENT geçen ayrılmış alanlar. Barınma kapasitesi (alan / 45 m²/kişi), konut nüfusunu karşılama oranı, konut adalarından en yakın barınma alanına ağ mesafesi (nüfus ağırlıklı ortalama ve en büyük), 2 km'den uzak nüfus payı, en yakına atanan nüfusla yük; "Afet geçici barınma alanları" katmanı, konut katmanında `barinma_m` sütunu. Eşiği aşan park yoksa bulgu (en büyük park ve park toplamıyla).
  - Ölçütler literatürden, kaynağıyla; her çıktıda "Mevzuatta sabit değil; literatür değeri (kaynak)". Toplanma 1,5 m²/kişi brüt (JICA ve İBB 2002, Vol. 2 s. 10-26) ve 500 m (Çınar, Akgün ve Maral 2018, Planlama 28(2); 1.25'teki JICA atfı düzeltildi). Barınma 45 m²/kişi (Sphere Handbook 2018, Shelter std. 2), 10 ha (Japonya MLIT geniş alan tahliye yeri normu; Türk mevzuatı değil), 2 km (NILIM benzetmesi, yalnız bilgi).
  - İrdeleme Ayarlar'da üç yeni kutu: barınma alanı eşiği (ha), barınma kişi başı (m²/kişi), barınma mesafesi (m); ipuçlarında alternatif değerler ve kaynakları.
- **Etki çapı tam daire (`core/irdeleme.py`; İrdeleme ve Plan Çiz donatı erişimi):** "MPYY etki çapı" katmanı artık donatı poligonunun tamponu değil, ön cephe bulucunun adaya verdiği tek noktalı (klasik) ön cepheden mevzuat yarıçapında tam dairedir (ada yola uzaksa ada içindeki noktadan). Katman adı "(daire)"; pedshed paydası da aynı daire.
- **İrdeleme Ayarlar Ağ sayfasının kutularıyla (`dock.py`):** "İzokron" ve "OD matrisi" başlıkları; Ağ sayfasındaki adlarla "Yürüme eşikleri (m)", "İzokron yöntemi", "En kısa yol rotalarını üret", "Arzu hatları ve engeller". Değerler İrdeleme için ayrı saklanır. OD irdelemesine kuş uçuşu arzu hatları katmanı eklendi (`od_rotalar`, `od_arzu_hatlari`). İzokron yöntemi ipucundaki yanlış varsayılan (içbükey zarf) düzeltildi: varsayılan ağ ızgarası.
- Plan teslim raporunun Varsayımlar bölümünde afet toplanma ve barınma ölçütleri kaynaklarıyla (`core/teslim_raporu.py`, `afet_varsayim_satirlari`).
- Veri ön kontrolü afet lojistik merkezini tanınmayan ad saymaz.

## [1.25.0] - 2026-12-16

1.24.0 etiketlendi ama eklenti deposuna yüklenmedi; 1.25.0 onun bütün içeriğini de taşır.

### Eklendi
- **İrdeleme "Afet toplanma alanı erişimi" (`core/irdeleme.py`, `core/kullanim_sinifi.py`, `dock.py`):** toplanma alanlarına yürüme hizmet alanı (yeşil erişimiyle aynı motor: bütün cephe girişleri, halka/disk stilleri, donatı başına ve kuş uçuşu etki çapı katmanları), erişen nüfus payı, erişemeyen konut adaları, kişi başı erişilebilir toplanma alanı, kapasite (alan / m² kişi başı) ve paylaşımlı yük. Planda toplanma alanı yoksa hata değil bulgu. Toplanma alanı: adında TOPLANMA geçen alan ve MPYY afet arama kurtarma hizmet lojistik alanı; açık-yeşil alanlar ayarla eklenir (varsayılan kapalı). Ayarlar: eşik 500 m, kişi başı 1,5 m², "Açık-yeşil alanları da toplanma alanı say". Eşik ve kişi başı alan mevzuatta sabit değildir (JICA ve İBB 2002, AFAD uygulaması); her çıktıda varsayım olarak işaretlenir. MPYY kataloğunda itfaiye fonksiyonu olmadığından itfaiye erişimi eklenmedi.
- **Veri ön kontrolü (`core/on_kontrol.py`):** geçersiz ve boş geometri, KRS uyuşmazlığı ve metrik olmayan KRS, alt türü belirsiz eğitim ve ibadet adaları (kullanılan mesafeyle), tanınmayan fonksiyon adları. İrdeleme başında bir kez hesaplanır, her sonuca tekil uyarı olarak eklenir, Excel'de "Veri ön kontrolü" sayfası; İrdeleme sayfasında "Ön kontrol" düğmesi ve özet satırı. Geçersiz ada geometrisi hesapta bellekte onarılır, plan dosyası değişmez.
- **Plan teslim raporu (`core/teslim_raporu.py`, Plan Çiz > Çıktı ve sürümler > "Plan teslim raporu…"):** tek dosya, yazdırılabilir HTML (satır içi stil ve harita görüntüsü, dış kaynak yok, A4 baskı düzeni) ve aynı içerikte çok sayfalı Excel. Bölümler: künye ve harita, plan bilançosu, nüfus ve yoğunluk (planlama birimi bazında), DOP (yüzde 45 tavanı), Ek-2 yeterliliği, Ek-2 Kıyas, İrdeleme özetleri, plan denetimi bulguları, varsayımlar. Eksik irdelemeler önce çalıştırılır; denetim bölümü kayıt listesinden üretilir, yeni denetimler kendiliğinden girer.
- **Plan denetimi "yoğunluk değeri" bulgusu (`core/plan_denetimi.py`, `core/plan_bilancosu.py`):** öznitelik tablosuna elle yazılan değerler denetlenir: konut adasında kademe dışı, sıfır, eksi ya da sayı olmayan YogunlukDeger; kademesi ve değeri boş konut adası; karma adada KarmaKademe ile YogunlukDeger uyuşmazlığı, geçersiz KarmaKademe; KonutPayi 0-100 dışında ya da oran gibi girilmiş. Ölçüt plan bilançosuyla aynı.
- **Plan denetimi "lejant uyumu" bulgusu (`core/lejant_denetimi.py`, `maptools/denetim_penceresi.py`):** plan katmanlarının sembolleri resmî MPYY gösterimleriyle (eklentinin kurduğu stil, resmî şemada e-Plan SLD) karşılaştırılır: lejantta olmayan kullanım, rengi, taraması ya da sembolü farklı kullanım, katalogda olmayan fonksiyon, resmî lejantı kullanmayan katman. Bulgu listesinde "Resmî lejantı uygula" düğmesi.
- **Plan bilançosunda genel otopark:** plandaki otopark alanı ve varsayıma dayalı tahmini ihtiyaç (200 otomobil/1000 kişi, yüzde 15 genel otoparkta, 20 m²/araç; Otopark Yönetmeliği md. 3, 4, 6: genel otopark planla belirlenir, plan ölçeğinde m²/kişi standardı yoktur). Yasal standart değildir ve öyle yazılır. "Otopark varsayımları…" penceresi; Plan raporu Excel'inde "Otopark (varsayım)" sayfası. NİP & DOP ve Ek-2'ye girmez (Ek-2 teknik altyapı "yol ve otopark hariç").
- **`core/gunluk.py`:** yutulan hataların izi "PLN3113 NİP" günlüğüne yazılır.

### Değişti
- Sosyal-kültürel erişim mesafesi (mevzuatta yok) sosyal donatı, OD, E2SFCA ve Plan Çiz donatı erişiminde "mevzuatta mesafe yok; varsayım (Ayarlar'dan değişir)" olarak işaretlenir: özet satırı, uyarı ve "Mesafe dayanağı" / "Eşik dayanağı" sütunu.
- Alt türü belirsiz eğitim ve ibadet adaları yeşil, sosyal, izokron, OD, E2SFCA ve Plan Çiz erişim sonuçlarında kullanılan mesafeyle uyarılır.
- Panelin geniş hata bloklarında programlama hataları öğrenciye ham metin yerine "Beklenmeyen bir hata" olarak gösterilir, iz günlüğe yazılır; sayı listesi ayrıştırmaları yalnız Processing hatasını yakalar.
- `katman_nufusu`, NİP motorunun tam özetini veren `katman_nip_ozeti`'ni kullanır.

### Düzeltildi
- **Ek-2 Kıyas "Plan farkı" (meri - revizyon karşılaştırması) düğmesi hata veriyordu (`dock.py`, `core/plan_farki.py`):** 1.21.0'da sekmelerin sınır kutusu katman kutusundan seçim kutusuna (plandan / katman / sınır yok) dönünce düğme hâlâ `currentLayer()` çağırıyor, `'QComboBox' object has no attribute 'currentLayer'` hatasıyla hiçbir şey yapmıyordu. Düğme artık Ek-2 hesabıyla aynı sınırı kullanır (`_ek2_sinir_degeri`): plan onama sınırı plandan, seçilen katman ya da sınır yok. `plan_farki` sınırı katman ya da `QgsGeometry` olarak alır.

- Sessizce yutulan hatalar (yol ağı durumu, İrdeleme durum satırı, Ek-2 plan sınırı, panel kapatma, `plan_hazir_mi`) artık günlüğe yazılır.

### Test
- Yeni `test_dugme_tiklama_qgis`: paneldeki her düğmeye plan yokken ve plan yüklüyken tıklanır; iz, günlükteki programlama hatası ve ekrandaki Python hata metni testi düşürür (eski "Plan farkı" hatasını yakaladığı doğrulandı).
- Yeni `test_teslim_raporu` (saf), `test_teslim_raporu_qgis`, `test_on_kontrol` (saf), `test_lejant_denetimi` (saf); `test_irdeleme_qgis` el hesabı afet planı ve ön kontrol; `test_plan_denetimi_qgis` yoğunluk değeri ve lejant uyumu; `test_plan_bilancosu` ve `test_plan_araclari_qgis` otopark; `test_erisim_qgis`, `test_irdeleme_ag_qgis` dayanak sütunları.
- `test_ek2_kiyas_qgis`: Plan farkı düğmesi plan onama sınırı (plandan) seçiliyken uyarısız çalışır, katman ekler, alan sınırla kırpılır. `test_plan_araclari_qgis`: `plan_farki` geometri sınırı.

## [1.24.0] - 2026-12-16

### Eklendi
- **Donatı cephesinden büyüyen hizmet alanı, ArcGIS Pro hizmet alanı çözümlemesi gibi (`core/on_cephe.py`, `core/hizmet_alani.py`, `core/irdeleme.py`, `core/erisim.py`, `core/ag_analiz.py`, `algorithms/alg_service_areas.py`):** park, okul, sağlık gibi donatı adaları tek ön cephe noktasından değil, yola bakan bütün cephelerinden başlar. Yeni `cephe_girisleri` / `cephe_girisleri_toplu` poligon sınırını 20 m aralıkla örnekler (en çok 240 nokta), yola 100 m (ön cephe aracının azami mesafesi) içinde kalan her noktayı en yakın yol aksına oturtur (aynı kenar ve kesir tek giriş) ve klasik ön cephe noktasını her zaman ilk giriş yapar. Girişlerin hepsi çok kaynaklı başlangıçtır (bağlanma yürüyüşü kadar ofsetle): İrdeleme'de yeşil, sosyal, E2SFCA, kişi başı yeşil, okul kapasitesi, ticaret, izokron ve OD, Plan Çiz donatı erişimi (`erisim_hesapla`) aynı girişleri kullanır, böylece bütün sayılar tutarlıdır (konutun donatıya mesafesi girişlerin en yakınıdır; OD kuş uçuşu da en yakın giriştendir; `od_hesapla` çok girişli hedefi destekler). Konut adası tek ön cephe noktası olarak kalır (nüfus bölünmez, çift sayılmaz). Yeni ayar `cephe_giris_adimi_m` (varsayılan 20 m; 0: eski tek nokta).
- **Hizmet alanı bantlarında tesis poligonu, halka/disk stili ve bölünmüş donatı başına katman (`core/irdeleme.py`, `core/hizmet_alani.py`):** tesis poligonu ilk bandın içindedir (her bant poligonla birleşir) ve pedshed dairesi artık ön cephe noktası çevresindeki daire değil, poligonun kuş uçuşu tamponudur. "Hizmet alanı (birleşik)" katmanı bantları halka olarak çizmeyi sürdürür ("Halka (bant)" stili) ve ikinci adlı stil "Disk (kümülatif)" her bandı iç bandı da örten disk olarak boyar (geometri üreteci iç halkaları `aggregate` ile toplar, dış disk altta çizilir). "Hizmet alanı (donatı başına)" katmanı bölünmüştür: her konum ağ maliyetiyle en yakın donatıya verilir (yeni `YayaGrafi.bolgeler`: çok kaynaklı Dijkstra kazananı kenar örneklerine, `IzgaraAlani` hücrelerine yayılır ve GDAL Polygonize ile bölge poligonu olur; her yöntemde birleşik alan bu bölgelerle kesilir, tesis poligonu kendi parçasında kalır), nesneler çakışmaz ve birleşik alanı örter. Pedshed oranı donatının bağımsız havza alanı / poligon tamponu olarak kalır (yeni `tam_alan_ha` alanı bağımsız alanı verir, `alan_ha` bölünmüş parçadır). "MPYY etki çapı" katmanı "MPYY etki çapı (çokgen)" oldu: girişler bütün cephe olduğundan etki alanı da donatı poligonunun yarıçap kadar tamponudur; ön cephe noktası dairesi kalktı.
- **"Yoldan taşma (m)" ayarı (`core/irdeleme.py`, `core/erisim.py`, `dock.py`, `maptools/erisim_penceresi.py`):** ağ ızgarası yönteminde hizmet alanının yoldan en çok ne kadar taşacağı (Esri'deki kırpma mesafesi; eskiden sabit `ERISIM_M` 50 m). İrdeleme Ayarlar'da (`yoldan_tasma_m`, varsayılan 50, 5 ile 300 arası, projede saklı) ve Plan Çiz Donatı erişimi penceresinde (QgsSettings `pln3113_nip/erisim/yoldan_tasma_m`, yalnız ağ ızgarasında açık) vardır. Yol tamponu genişliği ayrı ayar olarak kalır.
- **"Ön cephe servis noktaları" katmanında donatının bütün cephe girişleri (`core/irdeleme.py`):** katman yalnız klasik ön cephe noktasını gösteriyordu; hesap ise bütün girişleri kullanıyordu. Artık donatı adası için klasik nokta "Donatı", öteki girişler "Donatı girişi" sınıfıyla (açık mavi) yazılır, her girişin yola mesafesiyle; konut adası tek nokta kalır, aynı nokta iki kez yazılmaz.
- **Ağ sayfası 4. İzokron: "Çokgen tesis: bütün cephe" seçeneği (`algorithms/alg_service_areas.py`):** poligon donatı katmanında (varsayılan açık) İrdeleme ile aynı çok girişli kural, tesis poligonu ilk bandın içinde ve poligon tamponu dairesi; kapalıyken eski sınır noktası kuralı. Nokta donatıda ve OD, ön cephe araçlarında girdi anlamı değişmedi.
- **Hizmet alanı yöntemi 3, "Ağ ızgarası (Valhalla yöntemi)" (`core/hizmet_alani.py`, `core/irdeleme.py`, `core/erisim.py`, `algorithms/alg_service_areas.py`, `dock.py`, `maptools/erisim_penceresi.py`):** içbükey zarf yalnız erişilen sokak köşe noktalarından kurulduğu için (seyrek, ızgara ağda yaklaşık 150 m arayla) bloklar üzerinde uzun üçgenler çiziyordu. Yeni yöntem Dijkstra'dan sonra erişilen kenarları 10 m aralıkla örnekler (örnek maliyeti = kenar başı maliyet + kenar boyunca mesafe, kısmi kenar eşikte kesilir), numpy ile 10 m hücreli ızgaraya yayar (hücre = 50 m içindeki örneklerin maliyet + kuş uçuşu mesafe en küçüğü) ve GDAL `ContourGenerateEx` (POLYGONIZE) ile eşik konturunu poligon yapar; yarım hücre Douglas-Peucker ve 2 hücreden küçük kırıntı atma uygulanır. `havza_geometrisi(..., yontem=3, izgara=...)` öteki yöntemlerle aynı yapıyı döndürür. İrdeleme (varsayılan), Plan Çiz erişim penceresi (varsayılan), Ağ sayfası izokron aracı (varsayılan yol tamponu kalır, 4. seçenek) kullanır; hücre boyu ve ağdan çıkma payı Processing aracında gelişmiş parametredir. Sentetik 100 ha planda kategori başına 0,2 s altında; konut adası erişir/erişemez sayıları değişmez (ağ mesafesine bağlı).

### Değişti
- **Donatı tarafı mesafeler ve erişim sayıları (tek ön cephe noktasından bütün cephe girişlerine):** her donatı için konutların mesafesi girişlerin en yakınıdır, bu yüzden mesafeler kısalır ya da aynı kalır; el hesabı planında K1 -> park 320 -> 270 m, K2 -> park 420 -> 370 m, K2 -> eğitim 420 -> 370 m, K1 -> ticaret 420 -> 370 m, K2 -> ticaret 320 -> 270 m (park izokronunda ilk bantta erişen nüfus %33,3 -> %83,3), otoyol yürünür olsaydı K3 -> park 770 -> 620 m (park girişi otoyola oturur). Hizmet alanı katmanlarındaki adlar: "MPYY etki çapı" -> "MPYY etki çapı (çokgen)"; "donatı başına" katmanı bölünmüş.
- **İrdeleme ve Plan Çiz varsayılan hizmet alanı yöntemi içbükey zarftan ağ ızgarasına (3):** içbükey zarf, yol tamponu ve dışbükey zarf seçilebilir kalır; ağ ızgarası zaten düzgün kontur verdiğinden `_puruzsuz` yuvarlaması uygulanmaz.
- **İrdeleme OD matrisi: güzergâh doğrusallığı sınıfları (`core/irdeleme.py`, `dock.py`):** "engel" ölçütü sapma oranı (ağ mesafesi / kuş uçuşu) 1,35 ve üstüydü; düzenli ızgara ağda 110 çiftin 49'unu işaretliyordu. Yaya güzergâh doğrusallığı yazınına göre (Hess ve ark. 1997; Dill 2004: 1,5 ve altı kabul edilebilir) eşik varsayılan 1,5 oldu ve yeni İrdeleme ayarı "Güzergâh doğrusallığı eşiği" olarak proje dosyasıyla saklanır (`guzergah_dolambac_esigi`). Çiftler "doğrudan (< 1,2)", "kabul edilebilir (1,2 ile eşik arası)" ve "dolambaçlı (eşik ve üstü)" sınıflanır: tabloda "Güzergâh" sütunu, rota katmanında `guzergah` alanı ve "Güzergâh sınıfı" stili, özette üç sayı. `engel` alanı dolambaçlıyı gösterir. Ağ sayfası OD aracının 1,35 eşiği değişmedi. Sentetik planda işaretli çift 49'dan (sapma 1,35 ve üstü) 5'e (1,5 ve üstü) indi; 39 doğrudan, 66 kabul edilebilir. Bütün cephe girişleriyle (yukarıda) 47 doğrudan, 56 kabul edilebilir, 7 dolambaçlı.
- **İrdeleme okul kapasitesi (`core/irdeleme.py`, `core/tire_constants.py`):** Ek-2 alt kullanım standartları (m²/kişi) toplam nüfus başınadır; talep yürüme eşiği içindeki sakinler olarak kaldı ve yaş payı uygulanmadı (çift sayım olurdu). Varsayılan stil ve etiket artık "Paylaşımlı yük" (konutun nüfusu erişebildiği aynı kademe okullar arasında kapasiteyle orantılı bölünür); basit yük "üst sınır" olarak ayrı stilde. Özet paylaşımlı ve basit aşırı yüklü okul sayısını ve eşik içinde okula erişemeyen nüfusu verir. Yeni bilgi sütunu "Tahmini öğrenci": paylaşımlı nüfus çarpı okul çağı payı (`OKUL_CAGI_PAYLARI`: anaokulu 3-5, ilkokul 6-9, ortaokul 10-13, lise 14-17 yaş, yaklaşık TÜİK ADNKS 2024; `okul_cagi_paylari` ayarıyla değişir). MEB m²/öğrenci ya da derslik standardı eklentide yok; öğrenci kapasitesine karşı yük hesaplanmaz. Sentetik planda "4 okulun dördü kapasite üstünde" yerine paylaşımlı yükle 0 / 4; bütün cephe girişleriyle erişen nüfus arttığından 1 / 4.

### Düzeltildi
- **`test_perf_b_qgis` kavşak bölgesi genişleme sınaması:** sınama ortadaki düğümü (`dugumler[len // 2]`) seçiyordu; ızgara ağda bu düğüm yerel pencereden uzak kalıyor, bölge pencereye değmiyor, genişleme olmuyor ve "alan büyür" koşulu düşüyordu (geometri eskiyle aynıydı; kod doğru). Sınama pencereye en yakın düğümü seçer ve bölge yarıçapını bölge pencereden taşana dek büyütür. Kod değişmedi.
- **İrdeleme okul kademesi eşlemesi:** "İlkokul" gibi büyük İ'li adlar `lower()` ile "i̇lkokul" olup eşleşmiyordu; harfler önce ASCII i'ye indirilir (`_okul_cagi_payi`).

### Test
- `test_irdeleme_ag_qgis`: servis noktaları katmanında konut başına tek nokta, donatı girişleri ayrı sınıf, yinelenen nokta yok.
- `test_hizmet_izgara_qgis` (44/44): cephe girişleri (köşe/cephe parkı >= 2 giriş, ilki klasik ön cephe noktası, dört yüzün girişi, yola 100 m'den uzak tesis girişsiz), park blokta 20 m içeride iken dört yüzün orta sokak noktasına maliyet <= adım + bağlanma (20 + 20 m) ve 60 m ilk bandın parkı dört yüzünden saran poligonu (tek ön cephe noktasında üçü dışarıda), yoldan taşma payı, en yakın donatı bölgeleri (iki park, çakışma yok, birleşimi örter), İrdeleme'de donatı başına katman çakışmaz ve birleşik diski örter, "Halka (bant)" ve "Disk (kümülatif)" stilleri (disk ifadesi kümülatif), konut tek giriş, donatı >= 2 giriş, `cephe_giris_adimi_m` = 0.
- `test_irdeleme_ag_qgis` (49/49): Ağ 4. İzokron poligon donatı + "bütün cephe" = İrdeleme alanı (yol tamponu ve ağ ızgarası); OD çok girişli hedef; `test_erisim_qgis` (43/43): yoldan taşma ayarı, penceredeki kutu; `test_irdeleme_qgis` (56/56). Değişen beklentiler: mesafeler 320 -> 270, 420 -> 370, 1120 -> 1070 m, ticaret sınıfları, otoyolsuz karşı sınama 770 -> 620 m (yukarıdaki "Değişti" maddesi); OD'de aynı sokak noktasına oturan bitişik çiftte rota uzunluğu 0 olduğundan rota çizgisi yoktur.
- Yeni `test_hizmet_izgara_qgis`: sokak noktaları poligonda, yola 50 m'den uzak blok içi dışarıda, bant alanları artar ve iç içe, alan erişilen yolun 50 m tamponunu aşmaz, ölçek bağımsızlığı, halkalar çakışmaz (halka alanları toplamı = birleşim), 1 km x 1 km planda süre. `test_irdeleme_ag_qgis` Ağ izokron aracının yöntem 3 poligonunun İrdeleme ile aynı olduğunu da sınar; `test_erisim_qgis` yeni varsayılanı.
- `test_irdeleme` (güzergâh sınıfı sınırları, okul çağı payları), `test_irdeleme_ag_qgis` (OD sınıfları, eşik ayarı, 1 ve altı reddi), `test_irdeleme_qgis` (paylaşımlı yük varsayılan stil, öğrenci), `test_perf_b_qgis` 62/62.

## [1.23.0] - 2026-12-16

### Düzeltildi
- **Yoğunluk şeridi karma palet simgelerinde açılmıyordu (`dock.py`, `maptools/plan_araclari_tool.py`, `core/yogunluk_araclari.py`):** ticaret-konut, turizm-ticaret-konut gibi karma simge seçiliyken şerit yalnız konut kademesi bulunursa açılıyordu. Şimdi karma kipinde açılır: kademe yazısının yerinde küçük bir kademe kutusu (gelişme ve mevcut konutun dokuz kademesi, aralığıyla; varsayılan Orta 121–250), kaydırıcı ve kutu seçilen kademeye bağlı, konut payı düğmesi görünür (%30). Karma adayı paletle boyamak fonksiyonla aynı geri alma adımında `KarmaKademe` (seçilen kademe), `KonutPayi` (sıfırdan büyükse) ve yalnız "YogunlukDeger de yaz" açıkken, seçilen kademenin aralığındaysa `YogunlukDeger` yazar; aralık dışı değer yazılmaz ve uyarılır. Birleşik ve resmî şemada alanlar yoksa eklenir (`karma_alanlari_tamamla`, resmîde yeni karma tablosuna da). Öner, karma adaların konut payı kadar kısmını zaten hesaba katıyordu (`KarmaKademe` dolu, `YogunlukDeger` boş karma ada önerilir); düğme ipucu bunu söyler. Karma kipinde kademe kutusu kendi satırındadır; kaydırıcı satırı konut kipindekiyle aynıdır (konut şeridi 1.22.1 ile aynı).
- **Plan Çiz "Donatı erişimi" hizmet alanı yöntemi:** varsayılan yol tamponuydu, İrdeleme içbükey zarf kullanıyordu. Artık Plan Çiz de içbükey zarf kullanır; pencerede yol tamponu, içbükey zarf ve dışbükey zarf seçilir, yol tamponu genişliğiyle birlikte `QgsSettings`'te (`pln3113_nip/erisim/hizmet_yontemi`, `hizmet_tamponu_m`) hatırlanır. Sonuç katmanları İrdeleme ile aynıdır: erişemeyen konut adaları ve her donatı kategorisi için birleşik, donatı başına (gizli) ve MPYY etki çapı (gizli) katmanları; tek `irdeleme._hizmet_katmanlari` uygulaması kullanılır. Eski tek "Donatı erişim alanları" katmanı ve `KategoriSonucu.erisim_alani` kalktı; `erisim_katmanlari` önce erişemeyen adalar katmanını döndürür, İrdeleme için `eksik_adalar_katmani` ayrıldı.
- **Plan bilançosu planlama birimi kutusu:** plan dışı her poligon (meri plan, fiziki mevcut durum, çalışma alanı sınırı) seçilebiliyordu. Artık yalnız birim benzeri katmanlar listelenir: eklentinin Planlama birimleri katmanı, `BirimNo` ya da `Adi` + `Turu` alanı olan poligonlar ve adında birim, mahalle ya da bölge geçenler. Boş seçim yine plan geneli.
- **Nüfus sayfası yüzde yazımı:** "Geriye dönük sınama hatası: %-4,1" artık "-%4,1" yazılır (eksi işareti yüzde işaretinden önce; `arayuz.yuzde`). Aynı yardımcıya geçenler: projeksiyon yöntemlerinin artış oranı ve İller Bankası uyarı metinleri, `nufus_projeksiyonu` geri test günlüğü ("+%1,20" biçimi), senaryo karşılaştırmasının donatı açığı kapanma yüzdeleri. `yuzde` artı işaretli yazım için `isaret=True` aldı.

### Test
- `test_karma_yogunluk_qgis` (karma şerit kipi, boyama yazımı, kademe sınırı, resmî şema), `test_erisim_qgis` (varsayılan içbükey zarf, üç katman, pencere ve ayar), `test_planlama_birimi_qgis` (birim kutusu süzgeci), `test_arayuz` ve `test_projection` (eksi yüzde yazımı).

## [1.22.1] - 2026-12-16

1.22.0 etiketi yayımlanmadı: QGIS Hub güvenlik taraması dock.py içindeki boş bir try/except bloğunu engelliyordu (contextlib.suppress ile değiştirildi, davranış aynı). 1.22.1 aynı içeriği taşır.

### Eklendi
- **İrdeleme: "Merkezilik", "İzokron" ve "OD matrisi" düğmeleri (`core/irdeleme.py`, `core/ag_analiz.py`):** Ağ sayfasındaki araçlar plan veritabanından tek tıkla da çalışır, katman seçilmez. Merkezilik yaya ağında (otoyol hariç) aradalık ve yakınlığı 800 m ve bütün ağ için verir (Ağ sayfası 2. araçla aynı değerler; dört adlı stil, en yüksek 15 aks tablosu). İzokron her Ek-2 donatı kategorisinin (eğitim, sağlık, açık-yeşil, ibadet, sosyal-kültürel) birleşik yürüme izokronunu 400, 800 ve 1.200 m bantlarında çizer (bant başına alan, pedshed oranı, erişen nüfus payı; mesafe bandına göre boyalı katman). OD her konut adasından her kategorinin en yakın donatısına ağ rotasını, mesafe matrisini ve sapma oranını verir (rota katmanı, konut adası mesafe katmanı, tablo). Gruplar: merkezilik Ağ, izokron ve OD Erişim; dock düğme adları "Merkezilik", "İzokron", "OD matrisi" (340 px'te iki düğme yan yana).
- **Yeni ortak çekirdekler:** `core/on_cephe.py` (ön cephe bulucu işlevi), `core/hizmet_alani.py` (yaya grafı, hizmet alanı poligonu, pedshed), `core/ag_analiz.py` (merkezilik ve OD). Processing algoritmaları (`on_cephe_ve_servis_noktasi_bulucu`, `nip_hizmet_izokron`) bu işlevleri çağırır; çıktıları ve ayarları değişmedi.
- **İrdeleme ayarları:** "İzokron bantları (m)" (varsayılan 400, 800, 1200) ve "Hizmet alanı" (yol tamponu, içbükey zarf, dışbükey zarf; varsayılan Ağ sayfasının yol tamponu, 35 m). Proje dosyasıyla saklanır.
- **Test:** `test_irdeleme_ag_qgis` (26 sınama): ön cephe noktaları algoritmayla aynı, hizmet alanı izokron algoritmasının poligonuyla aynı (simetrik fark 0 m²), merkezilik ve OD değerleri Ağ araçlarıyla eşit, irdeleme ve erişim hesabı `erisim.sinir_noktalari`na başvurmaz, yol tamponu blok içini örtmez, içbükey zarf örter, yeni kodların el hesabı sayıları.

### Değişti
- **İrdeleme hizmet alanı katmanları (yeşil, sosyal donatı, izokron):** her kategori için üç katman: "hizmet alanı (birleşik)" (donatıların bant alanları birleştirilir, bantlar çakışmayan halkalar, açık), "hizmet alanı (donatı başına)" (donatı ve bant başına nesne, ada no, pedshed oranı; gizli) ve "MPYY etki çapı" (ön cephe noktası çevresinde kuş uçuşu daire; gizli). Yeşil ve sosyalde bantlar MPYY eşiğinin 1/3, 2/3 ve tamamıdır. İrdeleme'nin varsayılan hizmet alanı yöntemi içbükey zarf oldu (Ağ sayfası izokron aracının varsayılanı yol tamponu olarak kaldı); zarf yöntemlerinde keskin uçlar 10 m buffer(+)/buffer(-) ile yuvarlanır. Pedshed oranı donatı başına katmanda ve izokron tablosunda ("Pedshed (donatı ort.)") görünür; izokron tablosundan "Erişilen yol (km)" sütunu çıktı. Konut erişir/erişemez sayıları aynı (ağ mesafesi).
- **Ağ analizlerinin ada noktaları (İrdeleme ve Plan Çiz "Donatı erişimi"):** konut, donatı ve ticaret adalarının başlangıç ve hedef noktası artık Ağ sayfasındaki ön cephe aracının servis noktasıdır (ada başına tek nokta; yola en yakın dış kenarın orta noktası, azami 100 m). Önceden konut iç noktadan (`pointOnSurface`), donatı ise sınır örneklemesinden (köşeler ve 40 m aralık) ağa bağlanıyor, donatıya 30 m'ye kadar yürüme bağışlanıyordu. Konut nüfusu servis noktasında toplanır, bölünmez ve çift sayılmaz. Mesafe iki servis noktasının yola yürüyüşünü içerir; ön cephesi yola 100 m'den uzak ada ağ dışıdır ve uyarılır. Aynı kural `erisim_hesapla`da da geçerlidir; "sosyal" irdeleme ile Plan Çiz aynı sonucu verir.
- **Hizmet alanı (yeşil, sosyal donatı, erişim alanı):** önceden erişilen yol parçaları sabit 45 m tamponlanıyordu (`ERISIM_ALANI_PAYI`). Şimdi Ağ sayfası izokron aracının yapısı kullanılır: erişim mesafesinde kırpılan yol parçaları, seçilen yönteme göre poligon (varsayılan yol tamponu 35 m; içbükey ve dışbükey zarf ayardan). Ağ grafı `planx_engine` ile kurulur (kesişmeler düğümlenir); eski QgsGraph tabanlı `erisim.YayaAgi` sınıfı yerinde durur ama bu iki yolda kullanılmaz.
- **Sayılar (sentetik 100 ha plan, önce → sonra):** yeşile erişen nüfus %69,4 → %78,0 (erişemeyen konut adası 3 → 1); eğitim erişen nüfus %73,2 → %65,1, ibadet %8,8 → %22,6; E2SFCA eğitim A nüfus ağırlıklı ortalama 0,95 → 0,99, açık-yeşil 0,84 → 0,96; ticaret 0-400 m payı %56,8 → %41,9. Değişim yönü adaya göre değişir: konut yürüyüşü iç noktadan 60 m kadarken 10 m'ye iner, donatı artık tek girişten girilir. El hesabı planında (`test_irdeleme_qgis`, `test_erisim_qgis`) mesafeler 10 m uzar (310 → 320, 410 → 420, 1.110 → 1.120, 620 → 770 m); sınıflar ve paylar aynıdır.
- **`tumunu_calistir`:** 12 irdeleme, sentetik 100 ha planda 0,9 s.

## [1.21.0] - 2026-12-15

### Eklendi
- **Plan yol ağını hazırla (`core/yol_agi_hazirla.py`):** öğrencilerin yol akslarındaki geçersiz geometriler ağ araçlarını (PlanX Prepare Network dahil) durduruyordu. Tek adım Yolorta akslarını onarır, temizler ve düğümler; plan veritabanına dokunmaz, sonuç "Hazır yol ağı" bellek katmanıdır. Eğri parçalı çizgi (CompoundCurve, CircularString) en çok 2 cm sapmayla düzleştirilir, çok parçalı çizgi ayrılır, Z ve M atılır, geçersiz ve kendine değen çizgi değme noktasından bölünür, yinelenen köşe ile boş ve sıfır uzunluklu çizgi atılır; toleranstan (varsayılan 0,5 m) yakın uçlar birleştirilir, başka bir aksın içine toleranstan yakın kalan uç o aksa oturtulur; iki ucu aynı kopya akslardan yol sınıfı yüksek olanı kalır; akslar kesişimlerde düğümlenir. Otoyolun bir yolu ortak köşesiz kestiği katlı geçişte düğüm açılmaz (otoyol uçtan değiyorsa kavşak kalır); `otoyol_haric` otoyolu hiç almaz. Rapor: düzleştirilen eğri, onarılan geçersiz, ayrılan çok parçalı, atılan, ayıklanan kopya, birleştirilen uç, bölünen çizgi, sonuç parça ve bileşen sayısı ile Türkçe özet. Çıktı `kaynak_fid`, `YolTip`, `YolGenisligi`, `mpyy_tur`, `fonksiyon`, `uzunluk_m` ve `bilesen` sütunlarını taşır.
- **Ağ sayfası, "Plandan yol ağı hazırla" düğmesi:** sayfanın başında; İptal düğmeli ilerleme penceresiyle çalışır, katmanı "Ulaşım ve ağ analizleri" grubunun "Ağ" alt grubuna ekler ve sayfadaki yol ağı kutularında seçer (A/B sekmesinde mevcut ağ kutusu).
- **Processing algoritması "Plan yol ağını hazırla" (`pln3113:nip_yol_agi_hazirla`):** girdi Yolorta katmanı (boşsa plan), tolerans ve otoyolu alma seçeneği; çıktı katman, özet metni, parça ve bileşen sayısı.

### Değişti
- **Ek-2 Kıyas, sınır kutuları:** her sekmenin sınır kutusu artık "Plan onama sınırı (plandan)" (planda PlanSiniri varsa; `core/plan_bilancosu._onama_siniri`), "Sınır yok (katmanın tamamı)" ve projedeki poligon katmanlarını sunar. Öğrenci planında onama sınırı plan veritabanının içindedir ve ayrı katman olarak seçilemiyordu. Sayfa açılınca, proje okununca ve katman eklenince varsayılan seçilir: revizyon ve meri plan sekmelerinde plan onama sınırı; mevcut durum sekmesinde adında "çalışma alanı" geçen (ya da `pln3113_nip/calisma_alani` özelliği işaretli) katman, yoksa plan onama sınırı ve "Çalışma alanı sınırı bulunamadı; plan onama sınırı kullanıldı, isterseniz değiştirin." notu. Elle seçilen sınır projeyle saklanır ve kendiliğinden seçimle ezilmez. `senaryo_olustur` sınır olarak katmanın koordinat sisteminde bir `QgsGeometry` de alır (`sinir_adi` ile künye adı).
- **İrdeleme, Birim Ek-2:** planlama birimi çizilmemişse plan onama sınırı tek birim sayılır ve uyarılır (önceden çalışmıyordu). Plan bilançosu ve NİP & DOP birimsiz planı zaten tek havuz olarak hesaplar.
- **Donatı erişimi (Plan Çiz) ve İrdeleme'nin sosyal donatı erişimi (`erisim.yurunebilir_akslar`):** yaya ağı artık aynı hazırlık adımından geçer (otoyol hariç); bozuk akslı planlarda da çalışır ve yapılan düzeltmeler sonuç uyarılarında yazılır. Temiz planda sonuçlar değişmez (`test_erisim_qgis` aynı).
- **İrdeleme:** bütün ağ irdelemeleri (ulaşım ağı, erişim, E2SFCA, ticaret, kişi başı yeşil, okul kapasitesi) yol akslarını önce bu adımdan geçirir; düzeltme yapıldıysa sonuç uyarılarına "Yol ağı hesaptan önce hazırlandı" satırı eklenir. Plan veritabanı değişmez.

### Düzeltildi
- **Ek-2 Kıyas, "Plandan" düğmesi (`_on_ek2_plandan`, `ek2_kiyas_qgis.katman_nufusu`):** düğme hangi sekmede olursa olsun revizyon planının üst nüfusunu yazıyordu (meri planın kutusuna 12.042). Artık sekmede seçili katmana bakar: planın kendi ada katmanıysa plan bilançosundan, başka katmansa (meri plan, fiziki mevcut durum) katmandaki yoğunluklardan NİP & DOP motoruyla (sekmenin sınırı ve kullanım sütunuyla) hesaplanır. Konutu olmayan katmanda kutu değişmez, "nüfusu elle girin" uyarısı çıkar.
- **Yoğunluk şeridi, "Yalnız yoğunluk" kipi (`yogunluk_araclari.kademe_uyarisi`):** kaydırıcı değeri (ör. orta kademeden 227) başka kademedeki adaya (ör. Düşük 51-120) sessizce yazılıyordu. Tıklanan adanın kademe aralığı (karma adada KarmaKademe; yoksa kısıt yok) değeri kapsamıyorsa yazılmaz, uyarı çubuğu ada, kademe ve aralığı söyler. Palette fonksiyonla birlikte yazma etkilenmez.
- **Plan bilançosu, planlama birimi kutusu (`plan_bilancosu`, `_bil_bolge_istisnalari`):** birim olarak planın kendi poligon katmanı (Alanlar, Meri plan ...) seçilirse her nesne ayrı birim sayılıp donatı ve yol payı dağıtılamıyor, üst nüfus sessizce düşüyordu. Payın yarısından fazlası konutsuz birimlerde kalırsa katman adıyla tek uyarı verilir ve Planlama birimleri katmanı önerilir; kutuda planın kendi ada, çizgi ve nokta katmanları artık listelenmez (boş = plan geneli).

## [1.20.0] - 2026-12-15

### Düzeltildi
- **Eklenti kaldırılırken ya da proje temizlendikten sonra çökme (`nip_birlesik.baglantilari_coz`):** lejant izlemenin bağlantıları çözülürken silinmiş katmanın ya da zamanlayıcının sinyaline dokunuluyor, bu ara sıra QGIS'i erişim ihlaliyle çökertiyordu. Bağlantı artık sinyalin sahibiyle kaydedilir; sahibi silinmişse çözülmez (bağlantı nesneyle zaten düşmüştür).

### Değişti
- **Yol genişlik sembolü:** çapı yol genişliğinin 1,50 katı oldu (önceden 1,40; 12 m yolda 18 m). Kayıtlı projelerde stil sembolün eski ifadesini taşıdığı için plan açılınca eski orandaki sembol ve yazıları güncel orana çevrilir (`yol_genislik_sembolu.eski_orani_yenile`; birleşik şema); resmî şemada yükleme sembolü zaten yeniden kurar.

### Eklendi
- **İrdeleme sayfası (panel, 7. sayfa, NİP & DOP'tan sonra):** plan veritabanından tek tıkla ağ, erişim, konut ve ilişki irdelemeleri. Gruplu düğmeler ve "Tümünü çalıştır" İptal düğmeli ilerleme penceresiyle koşar; katmanlar İrdeleme grubuna eklenir. Sonuç kutusunda oturum sonuçları için açılır kutu, iki sütunlu özet, uyarı listesi, kaydırılabilir tablo, "Excel'e kaydet…" ve "Katmanları göster" vardır. Kapalı başlayan Ayarlar kutusu (nüfus, azalma yöntemi, yeşil erişim yarıçapı, otoyolu dışlama) proje dosyasında `pln3113/irdeleme/` altında saklanır. Sonraki sayfaların gezinme ipucu numaraları ve rehber bölüm numaraları (0.8 İrdeleme; Ek-2 Kıyas 0.9, Saha/Yapı 0.10, Ağ 0.11, sözlük 0.12) bir kayar. Ağ sayfasının başına dış katmanlar için olduğunu söyleyen bir ipucu eklendi.

## [1.19.1] - 2026-12-15

İlk 1.19.0 etiketi yayımlanmadı: metadata sürüm notundaki yüzde işareti QGIS eklenti yöneticisinin ayrıştırıcısını bozuyordu. 1.19.1 aynı içeriği taşır.

### Eklendi
- **Karma alanda konut payı (karar K6b):** ticaret-konut gibi karma adanın yalnız konut payı kadarı konut sayılır. Yeni `KonutPayi` alanı (yüzde) boşsa MPYY md. 21 onuncu fıkraya göre %30 varsayılır ve varsayılan adalar tek uyarıda listelenir. Konut kısmı donatı ve iç yol payını konut gibi alır (eski K6'da karma alan pay almazdı): nüfus = brüt konut alanı x yoğunluk. Plan bilançosu ve NİP & DOP aynı kuralı kullanır; Excel Nüfus sayfasında "Konut payı (%)" sütunu vardır. Sayılar değişir: 1 ha karma ada, YogunlukDeger 300 artık %30 payla ve pay alarak yaklaşık 159 kişidir (eskiden 300).
- **KarmaKademe alanı ve "Karma adalara yoğunluk ata":** karma alanın yoğunluğu YogunlukDeger'den, o da yoksa yeni `KarmaKademe` alanındaki konut kademesinden alınır. Plan Çiz sayfasındaki düğme her karma adaya en yakın beş konut adasının (en çok 500 m) en sık kademesini yazar; Shift dolu olanların üzerine yazar; tek adımda geri alınır. İki alan işleyiş alanıdır (ElleKenar gibi): eski veritabanına eklenir, e-Plan'a gitmez.
- **Yoğunluk şeridi (hızlı fonksiyon paleti):** konut kademesi seçiliyken iki satırlık simgeli şerit açılır: kademe aralığına sınırlı yoğunluk kaydırıcısı ve değer kutusu, kalem (tıklanan adaya YogunlukDeger de yaz), damla (yalnız yoğunluk kipi), karma konut payı düğmesi (%30); hedef nüfus ve planın üst nüfusuyla farkı (aralıktaysa yeşil); ampul (Öner) ve onay (Öneriyi uygula). Öneri, YogunlukDeger'i boş konut adalarına hedefi tutturacak ortak kademe noktasını hesaplar, ulaşılamıyorsa en yakın sınırı ve farkı söyler; özeti tek satır, ayrıntısı ipucundadır. Hepsi istek üzerine çalışır, yazma tek adımda geri alınır.

### Düzeltildi
- **DOP, fonksiyonsuz ada:** fonksiyonu seçilmemiş ada ne kamu kesintisi ne özel tahsis sayıldığı halde DOP esas alanında kalıyor, paydaya girip paya girmediği için oranı düşürüyordu. Artık esas alandan düşülür, DOP tablosunda "Fonksiyonsuz Adalar (Hesap Dışı)" satırı olarak gösterilir ve uyarılır (panel, Excel ve `pln3113:nip_nufus`).
- **DOP, tanınmayan fonksiyon:** hiçbir sınıflandırma kuralına uymayan fonksiyon adı varsayılan olarak kamu kesintisi sayılır; bu artık adlarıyla uyarılır ve Hesap kuralları tablosunun DOP sınıfı sütunu gösterilir (`kullanim_sinifi.dop_taninmadi_mi`).
- **Plan bilançosu:** yol katmanları bulunamazsa iç yol payı sessizce 0 alınıyordu; artık uyarılır. Yoğunluk kodu sütunu olmayan konut katmanında kademe NİP & DOP'taki gibi adından, yoksa orta kademeden alınır (karar K8); iki hesap aynı nüfusu verir.
- **Plan bilançosu, plan sınırı dışına uzayan yol platformu (`core/plan_bilancosu.py`, `_onama_siniri`, `_sinirda_alan`):** "Yolları plan sınırında kes" kapalıyken (varsayılan) platform sınırın ~70 m ötesine uzar; bilanço bütün platformu sayıp planı ve iç yol payını şişiriyor, NİP & DOP ise sınırda kestiği için iki sayfanın nüfusu ayrışıyordu. Bilanço artık plan onama sınırı (PlanSiniri) varsa platformu sınırda keser; ölçü sınır imzasıyla önbelleğe alınır, sınır yoksa eskisi gibi. Çizim motorunun ayarına dokunulmadı.
- **Yolsuz ada kenarı adayı bölmüyordu (`core/plan_araclari.py`, `ada_bol`, `elle_ada_kenari_ekle`):** yol platformunda kırpılan çizginin ucu ada sınırından ~1e-7 m ayrık kalıyor, düğümleme bunu değme saymıyor, uç sarkık kalıyor ve ada sessizce bölünmeden kenar katmanda kalıyordu. Uçlar artık ada sınırına yaslanır (`_uclari_sinira_yasla`, 1 cm). Çizgi adanın içinden geçip uçları bir kenara değdiği halde ada yine bölünemezse hata yutulmaz: kenar katmandan kaldırılır ve neden araç iletisinde gösterilir; sonuç sözlüğüne `bolunemeyen` eklendi.

## [1.18.0] - 2026-12-14

### Eklendi
- **Veritabanını onar ve içe aktar (Veritabanı > 3; `core/plan_onar.py`, `maptools/plan_onar_penceresi.py`):** öğrencilerin gönderdiği eski, elle birleştirilmiş ya da bozulmuş plan GeoPackage'ları artık elle onarılmaz. Seçilen şemanın (birleşik ya da resmî MPYY 1.1.7) boş veritabanı *Veritabanını oluştur* ile aynı biçimde (katalog, formlar, stiller, ölçek kaydı) kurulur ve dosyanın verisi `plan_birlestir.tara` tek dosya kipinde onarılarak yazılır: boş ve geçersiz geometri, çok parçalı nesne, birebir kopya, çift aks, ada kenarından dönmüş sahte aks, türü fonksiyonuyla uyuşmayan nesne, `layer`/`path` kalıntı sütunları, eksik sütunlar ve ölçek kaydı.
  - Türü boşalmış nesnenin fonksiyonu güncel katalogda yoksa tür dosyanın kendi kataloğundan yazılır; boş üst grup ve alt sınıf katalogdan doldurulur.
  - Hedef şema seçilebilir; dosyanınkinden farklıysa veri dönüştürülür (birleşik → resmî: her nesne `mpyy_tur` tablosuna; resmî → birleşik: tür, fonksiyon, üst grup ve alt sınıf yazılarak). Yolorta enkesiti iki yönde korunur.
  - Onarılmış plan boş veritabanıyla aynı grup, hiyerarşi ve katman adlarıyla yüklenir; eski dosyanın katmanları projeden kaldırılır, yol ağı akslardan yeniden kurulur, bulgular *Onarım bulguları* katmanına ve `_onarim_raporu.txt` dosyasına yazılır. Kaynak dosyaya dokunulmaz (`tests/test_plan_onar_qgis.py`, 51 denetim).
  - Sınıf dosyalarında denendi: Kasım 2026 dosyası (17 çift aks, 5 boş çizgi) ve elle birleştirilmiş sınıf planı (945 sahte aks; elle yapılan onarımla aynı sonuç).

### Düzeltildi
- **İlan edilen çalışma alanlarının (OSB, TGB, serbest bölge, endüstri bölgesi) sınır işareti 1/5.000'e uymuyordu (`core/nip_workspace.py`, `sinir_isaretini_kucult`):** e-Plan SLD'si bu sınırların glifini öteki NİP sınırlarının dört katı (60 m) verir; MPYY Studio'nun Ek-1e kataloğu (6 mm dişli, 0,3 mm kesik çizgi) uygulanamadığında 1/5.000'de 16 mm'lik glifler komşu adaların üstüne taşıyordu. Katalog uygulanamazsa glif ve aralığı öteki sınırlarla aynı boya iner; katalog dişlilerine dokunulmaz.
- Birleştirme ve onarımda kaynak sütun adı hedeften yalnız büyük/küçük harfle ayrılıyorsa (`Ilkod` / `IlKod`) değer artık atılmaz.

### Değişti
- *Planları birleştir* Veritabanı sayfasında 4. kutu oldu; dosya içinde aynı yere iki kez çizilmiş aksı da ayıklar (önceden yalnız aksları birden çok dosyadan gelen planda).

## [1.17.4] - 2026-12-14

### Düzeltildi
- **Sürükle-bırakla açılan planda fonksiyon atanmıyor, yol ve yolsuz ada kenarı adayı kapatmıyordu (`core/nip_birlesik.py`, `surukle_birak_izle`, `birlesik_dosyayi_duzenle`):** GeoPackage QGIS'e sürüklenince katmanlar dosyadaki varsayılan stille gelir. Kasım 2026 dosyalarının stilinde tür varsayılanı katalogu adıyla okur (`get_feature('nip_fonksiyon_katalogu', ...)`); katalog projede yoksa her nitelik ve geometri düzenlemesi `mpyy_tur`'u boşaltıyordu. Sürüklenen birleşik plan dosyası artık kaldırılıp `load_birlesik_layers` ile (grup, katman adları, katalog tabloları, kimlikle bağlı varsayılanlar, ada kenarı koruması) yeniden açılır; türü boşalmış nesneler dosyanın kataloğundan onarılır (`katalogdan_tur_onar`). Aynı dosya ikinci kez sürüklenirse yalnız kopya kaldırılır; proje dosyasından açılan düzgün katmanlara dokunulmaz, sürüklenip kaydedilmiş (katalog bağı kopuk) projeler açılınca düzelir; kaydedilmemiş düzenleme varsa katman kaldırılmaz (`tests/test_surukle_birak_qgis.py`).

## [1.17.3] - 2026-12-13

### Değişti
- Nüfus projeksiyonu, dağıtım ve kırılganlık araçlarının yardım metinleri, panel alt yazısı, README, CITATION ve kullanım rehberi sadeleştirildi; yöntem kaynakları (UNDRR, OECD/JRC) korunur. Ortak taban sınıfın adı `NufusBaseAlgorithm`.

## [1.17.2] - 2026-12-13

### Düzeltildi
- **Ölçek kaydı olmayan eski planlar kendiliğinden düzelmiyordu (`core/plan_olcegi.py`, `gpkg_kayitli_olcek`):** 1.15.4'ten önce kurulan GeoPackage'ların `mpyy_metadata` tablosunda `plan_olcegi` sütunu yoktur; 1.17.1 bu dosyaları "kayıt yok" sayıp 1/25.000'e kaymış projeyi olduğu gibi bırakıyordu. Sütunsuz dosyada kaydedilmiş stildeki ölçek, o da yoksa 1/5.000 esas alınır; kaymış proje açılınca 1/5.000'e döner (`tests/test_plan_olcegi_qgis.py`).

## [1.17.1] - 2026-12-13

### Düzeltildi
- **Plan ölçeği fare tekerleğiyle kayıp sembolleri 5 kat büyütüyordu (`ui_theme.py`, `core/plan_olcegi.py`, `dock.py`):** Plan Çiz panelini fare tekerleğiyle kaydırırken imleç *7. Çıktı ve sürümler* kutusundaki *Ölçek* açılır kutusunun üstünden geçince ölçek odaklanmadan `1/5.000` → `1/10.000` → `1/25.000`'e kayıyor, bütün merkez sembolleri, taramalar ve yazılar sessizce 5 kat büyüyüp `.qgz` projesiyle kalıcılaşıyordu.
  - Paneldeki bütün açılır kutu ve sayı kutularına (`QComboBox`, `QSpinBox`, `QDoubleSpinBox`) odaksız tekerlek koruması (`tekerlek_korumasi`, `StrongFocus`) takıldı: kutu tıklanıp odaklanmadıkça fare tekerleği değeri değiştirmez, panel kaydırması sürer.
  - Açık planın ölçeğini veritabanındaki kayıtlı ölçekten (`mpyy_metadata.plan_olcegi`) farklı bir ölçeğe çevirmek onay ister (`_olcek_degisimi_onayla`); onaylanmazsa kutu eski ölçeğe döner, onaylanırsa yeni ölçek GeoPackage'a da yazılır (`gpkg_olcegi_yaz`).
  - GeoPackage'taki kayıtlı ölçek (`gpkg_kayitli_olcek`) esas alınır: proje açılınca ya da plan katmanı eklenince katman/proje ölçeği veritabanındaki kayıttan farklıysa (`veritabani_olcegini_uygula`) semboller ve etiketler asıl ölçeğe kendiliğinden yeniden kurulur ve ileti çubuğunda bildirilir (`tests/test_plan_olcegi_qgis.py`).

## [1.17.0] - 2026-12-12

### Eklendi
- **Elle birleştirilmiş dosyayı onarma (Planları birleştir, `core/plan_birlestir.py`):** QGIS "Vektör katmanlarını birleştir" ile toplanmış tek dosya listeye eklenebilir. `layer` sütunundaki her parça ayrı kaynak sayılır (`_parcalara_ayir`); çift aks, dikiş ve ada çakışması parçalar arasında denetlenir, birleştirmeden sonra eklenen satırlar (`layer` boş) en sonda ayrı kaynaktır. Rapor parçaları adıyla anar. Sınıfın birleşik planında elle onarımın sonucunu verir: 945 sahte aks, 13 boş geometri, 5 çift aks ayıklanır, 32 dikiş ucu bağlanır (`tests/test_plan_birlestir_qgis.py`).
- **Yakalama mesafesi kutusu (Planları birleştir penceresi):** Dikişte açık aks ucunun taşındığı en büyük uzaklık; varsayılan ölçeğe göre (1/5.000'de 2 m).

### Düzeltildi
- **Sahte aks tanıma (Planları birleştir):** Ada kenarından yol ortasına dönmüş aks yalnız `AdaKenariCizgiTip` doluysa tanınıyordu; toplu değişiklikte bu alan boşalabildiği için sınıf dosyasındaki 945 sahte aksın hiçbiri yakalanmıyordu. Şerit sayısı boş aks artık bir ada kenarının üstündeyse ya da elle birleştirilmiş dosyaya birleştirmeden sonra eklenmişse sahte sayılır; öteki şeritsiz akslar uyarılır. Enkesit sütunları sonradan açılmış eski planlarda yalnız ada kenarı kuralı uygulanır.

## [1.16.1] - 2026-12-12

### Düzeltildi
- **Yolsuz ada kenarının üstünden geçen yol kenarı kesmiyordu (`core/mpyy_road.py`, `elle_kenarlari_kirp`):** Yol motoru elle kenarı görmediği için sonradan üstünden çizilen yolun platformunda kenar parçası kalıyor, e-Plan'a da gidiyordu. Yol aracının yolu (`yol_ekle`, yolun kendi düzenleme adımında) ve her ağ kurma (canlı yerel kurma, Yol Ağını Onar; `yol_agini_guncelle`) artık kenarın platformdaki kısmını keser; iki yandaki parçalar aynı niteliklerle kalır, yolun öte yanına taşan kısa serbest uç atılır. Ctrl+Z yolu ve kesimi birlikte geri alır.

### Eklendi
- **Açık uç uyarısı (yolsuz ada kenarı):** Ucu yolun ada kenarına, başka bir ada kenarına ya da plan sınırına değmeyen kenar bloğu kapatmaz; araç kaç ucun açık kaldığını uyarıyla söyler (`acik_uc`). Rehbere kenar taşınınca ya da silinince adaların nasıl güncelleneceği eklendi (`tests/test_elle_ada_kenari_qgis.py`).

## [1.16.0] - 2026-12-12

### Eklendi
- **Yolsuz ada kenarı (Plan Çiz > Hatlar ve yolsuz ada kenarı, `plan_araclari.elle_ada_kenari_ekle`):** Yol olmayan yerde (yeşil alan, dere, kullanım sınırı) adayı kapatan ada kenarı çizilir: ADA KENARI (ÖNERİLEN), `ElleKenar = 1`. Yol platformunun içindeki kısım ve yolun öte yanına taşan kısa uç atılır; çizginin baştan sona kestiği ada bölünür, kapattığı blok fonksiyonsuz ada olur. Yol motoru (Yol Ağını Onar, yol çizimi, kavşak) bu kenarı görmez, silmez ya da yeniden kurmaz; ada üretimi (`adalari_olustur`) onu kapatıcı çizgi sayar. `ElleKenar` işleyiş alanıdır, e-Plan'a gitmez; eski veritabanlarına kendiliğinden eklenir (`tests/test_elle_ada_kenari_qgis.py`).
- **Planları birleştir (Veritabanı > 3. Planları birleştir, `core/plan_birlestir.py`, `maptools/plan_birlestir_penceresi.py`):** Ayrı GeoPackage'larda çizilmiş planlar (aynı şema: birleşik ya da resmî MPYY; 1/5.000, 1/10.000, 1/25.000) yeni bir plan dosyasında toplanır; kaynak dosyalara dokunulmaz. Listedeki sıra önceliktir. Tarama dosya başına şema, koordinat sistemi (farklıysa dönüştürülür), ölçek, kaydedilmemiş düzenleme, boş / tek noktaya çökmüş / geçersiz geometri, tek parçalı tabloya gidecek çok parçalı nesne ve fonksiyon kataloğu tutarlılığını (sahte aks, ada kenarına yazılmış yol fonksiyonu, katalog dışı fonksiyon, fonksiyonsuz ada) denetler; dosyalar arasında birebir kopya, iki kez çizilmiş aks (dosya içinde de), dikişte açık aks ucu (aksa taşınır), ada çakışması (seçenekle öncelikli dosyaya göre kesilir), plan sınırı birleşimi ve yinelenen ada / birim numarasını bulur. Bulgular hata, uyarı, düzeltildi ve not düzeyinde listelenir, satır haritada yaklaşır; hata kalırsa onayla birleştirilir. Kavşak çözümleri, planlama birimleri ve ada hafızası da taşınır; kaynaklardaki ek sütunlar (ör. `AdaNo`) açılır, sanal alanlar (Kontrol, uzunluk) ve QGIS birleştirme artıkları (`layer`, `path`) atılır. Bulgular `pln_birlestirme_raporu` tablosuna ve metin rapora yazılır. Birleşik plan projeye yüklenip yol ağı akslardan yeniden kurulur; projede başka plan açıksa onarım yapılmaz, nedeni söylenir (`tests/test_plan_birlestir_qgis.py`).

### Düzeltildi
- **Test (`tests/test_perf_a1_qgis.py`):** 1.15.5'te tür ifadesi bilerek değiştiği için kod varsayılanları karşılaştırmasının beklenen sayısı eskimişti; tür karşılaştırma dışında, kod alanları aynı değeri vermeye devam ediyor.
- **Plan Çiz paneli dar ekranda taşıyordu (`dock.py`):** 1.15.5'te eklenen Hatlar ikon satırı 1366x728 ekranda paneli 294 px'e genişletiyordu (sınır 258 px); ikonlar dörderli satırlara dizildi, yolsuz ada kenarı düğmesi kutunun üstünde tam genişlikte.
- **Toplu fonksiyon değişikliğinde ada kenarı yol ortasına dönüyordu (`core/nip_birlesik.py`):** Birleşik şemada öznitelik tablosunda bütün çizgiler seçilip fonksiyon yol yapılınca (ör. `BİRİNCİ DERECE YOL`) ada kenarları da `Yolorta` oluyor, canlı izleyici bunların çevresine yeni yol kuruyordu; ada kenarlarının altında fazladan akslar kalıyordu. Ada kenarının türü ve kod alanları artık yalnız ada kenarı fonksiyonuyla değişir; başka türün fonksiyonu yazılırsa fonksiyonu geri yazılır ve uyarı verilir. Eski sürümde kurulmuş planlar proje açılırken korumayı alır; Ctrl+Z toplu değişikliği yine geri alır (`ada_kenarini_koru`, `tests/test_toplu_fonksiyon_qgis.py`).

## [1.15.5] - 2026-12-09

### Eklendi
- **Düzenlenebilir hızlı fonksiyon paleti (Plan Çiz):** Varsayılan 27 kullanım (5 grup) aynen korunur; palet kutusuna eklenen **Düzenle…** düğmesiyle katalogdaki tüm 106 ada kullanımı arama kutusu ve e-Plan sembol önizlemeleriyle seçilip çıkarılabilir. Seçim `QSettings` içinde saklanır, palet canlı yenilenir ve **Varsayılana döndür** ile varsayılana dönülebilir.
- **Çizgisel kullanımlar / Hatlar (Plan Çiz → 1. Yolları çiz ve düzenle):** Demiryolu, hızlı tren hattı, raylı toplu taşıma hattı, enerji nakil hattı, boru hattı, içme suyu ana iletim hattı için 6 hızlı düğme ve **Diğer hatlar** menüsü (havaray, havai hat, triyaj, tünel, deniz/su ulaşımı, soğutma suyu hattı, kıyı kenar çizgisi, sahil şeridi, mania sınırı — toplam 16 çizgisel MPYY kullanımı) eklendi (`hat_fonksiyonlari`, `hat_ekle`, `hat_simgesi`). Birleşik şemada `nip_cizgi`, resmî şemada ilgili MPYY tablosuna yazılır; karayolu ağına ve adalara karışmaz.

- **Çift tıkla çizim tamamlama (Plan Çiz):** Yol çizimi (`MPYY Yol Çiz`, `Köşeleri yuvarlatılmış yol`) ve çizgi/poligon araçlarında (`Hatlar`, `Ada böl`, `Statü`, `Kavşak adası`, `Mesafe`/`Alan ölç`) sol fare çift tıklaması çizimi tamamlar (sağ tık ve `Enter` korunur).

### Düzeltildi
- **Ultra hızlı taslak kipinde `Ağı kur` hatası (`dock.py`):** `_on_ultra_agi_kur` içindeki yanlış yöntem adı (`_on_mpyy_yol_onar`) `_on_mpyy_agi_kur` olarak düzeltildi.
- **Palet sembol eşleştirmesi (`palet_sembolu`):** Katalogdaki alt tür kodları (`kosullar`, ör. `CalismaTip = 'SanayiAlani'`) SLD alt kurallarıyla doğrudan eşleştirilerek palete eklenen her kullanımın kendi e-Plan sembolüyle görünmesi sağlandı; palet simgeleri önbelleklendi.
- **Birleşik şemada `mpyy_tur` koruması (`core/nip_birlesik.py`):** `nip_fonksiyon_katalogu` projede yüklü değilken yapılan düzenlemelerde mevcut `mpyy_tur` değerinin `NULL` olarak silinmesi giderildi (`fonksiyon` boşaltıldığında `mpyy_tur` yine temizlenir).

## [1.15.4] - 2026-12-03

### Eklendi
- **Plan ölçeği desteği (`1/5.000`, `1/10.000`, `1/25.000`):** Veritabanı ve Plan Çiz sayfaları ile NİP Çizim Veritabanı Processing aracına ölçek seçimi eklendi (`core/plan_olcegi.py`; varsayılan `1/5.000` ve tüm mevcut projeler aynen korunur).
  - Harita birimli (`MetersInMapUnits` / `MapUnits`) merkez sembolleri, taramalar, sınır desenleri, sınır yazıları ve ada numaraları seçilen ölçekle orantılı ölçeklenir; kâğıt birimindeki (`mm`) çizgiler korunur.
  - Yol genişlik sembolü ve Ultra Hızlı Taslak Kipi görünürlük eşikleri ölçeğe uyarlanır (`1/25.000` planda sırasıyla `75.000` ve `50.000`).
  - Plan Çiz'de ölçek değiştirildiğinde açık planın sembolleri ve etiketleri canlı olarak güncellenir; paftalar seçilen ölçekte üretilir.
  - Seçilen ölçek GeoPackage `mpyy_metadata` tablosunda ve QGIS projesinde saklanır, yeniden açıldığında ve resmî MPYY 1.1.7 dışa aktarımında hatırlanır.

## [1.15.3] - 2026-11-23

### Eklendi
- **Ultra hızlı taslak kipi (Plan Çiz):** Büyük planlarda ve 5.000 nesne üstü harici meri/kadastro katmanlarında en yüksek çizim ve harita gezinme hızı için geçici taslak kipi (`core/ultra_mod.py`).
  - Plan katmanlarında kenarsız düz dolgu, C++ ekran geometri sadeleştirmesi (`QgsVectorSimplifyMethod`, 2 px eşik) ve 1:10.000'den uzak ölçeklerde yol platformu (`DigerYolNesneleri`) ile ada kenarı (`AdaKenari`) gizleme.
  - 5.000 nesne üstü harici katmanlarda sembolojiye dokunmadan C++ geometri sadeleştirme ve geçici etiket gizleme.
  - `Kontrol` sanal alanı işlevlerini (`nip_checks`), seçim vurgusu tuval sonrası GEOS taramasını, otomatik plan bilançosunu ve lejant daraltmayı geçici duraklatma (öznitelik tablosu ve form anında açılır).
  - Taslak yol çizimi: yeni yollar yalnızca `Yolorta` aksı olarak anında eklenir (canlı yol izleyicisi duraklatılır); paneldeki **Ağı kur** düğmesiyle veya kip kapatılırken onay verilince platform, kavşaklar, ada kenarları ve adalar tek seferde kurulur.
  - Proje kaydı (`.qgz`), pafta, e-Plan aktarımı, sürüm kaydı, düzen tasarımcısı ve Plan/e-Plan Denetimi her zaman tam stil, orijinal sadeleştirme/etiket ayarları ve tam `Kontrol` ile çalışır.

## [1.15.2] - 2026-11-23

### Değişti
- Büyük plan ve meri plan açılış performansı: panel açılışında yalnızca etkin sayfa hazırlanır; gizli sekmelerin katman/sütun taramaları sekme ilk kez açıldığında çalışır.
- Kurallar tablosu tek fonksiyon sütununda doğrudan `uniqueValues` ile (0 `getFeatures`), çok sütunda `NoGeometry` ve `SubsetOfAttributes` ile (`Kontrol` sanal alanını tetiklemeden) okunur; DOP sınıfı sütunundaki kalıcı `QComboBox` widget'ları `QStyledItemDelegate` ile değiştirildi.
- Yol ağı durum denetimi (`ag_durumu`) ana iş parçacığını kilitlemeden `QgsTask` (`QgsVectorLayerFeatureSource`) ile arka planda yürütülür ve panel kapanınca güvenle iptal edilir.
- Canlı yol ağı izleyicisi salt okunur (yalnız inceleme) katmanlarda açılışta aksları okumaz; düzenleme başladığında (`editingStarted`) önbelleği kurar.
- Seçim vurgusu seçili nesne yokken erken çıkar ve katman/renderer taramalarını önbellekler; tema renkleri palete göre önbelleklenir; lejant izleme zaten güncel katmanlarda imzayı yeniden taramaz.
- Eklentinin oluşturduğu tüm mekânsal GeoPackage tabloları (`ada_hafizasi`, `kavsak_cozumu`, `planlama_birimi`, `plan_surumu`) `SPATIAL_INDEX=YES` ile üretilir.

### Eklendi
- Büyük katman korumaları (`5.000` nesne üstü): otomatik kural taraması duraklatılır (elle "Katmandan oku" her zaman çalışır); büyük planlarda tek tık **Hızlı çizimi aç** önerisi ve R-tree mekânsal indeksi eksik GeoPackage katmanlarında tek tık **Mekânsal indeks oluştur** uyarısı sunulur.

### Düzeltildi
- Kopyalanan, taşınan ya da yeniden adlandırılan birleşik GeoPackage dosyalarında açılır listelerin (fonksiyon kataloğu, üst grup, alt sınıf) eski dosya yoluna bağlı kalıp boş görünmesi sorunu giderildi; katman eklenirken listeler kendi GeoPackage dosyasına bağlanır.

## [1.15.1] - 2026-11-21

### Düzeltildi
- Plan Çiz: hızlı paletle ya da formda TEKNİK ALTYAPI ALANI, İÇME SUYU TESİSLERİ ALANI veya ATIKSU TESİSLERİ
  ALANI verilip alt türü (AltyapiTur, IcmesuTur, AtiksuTur) seçilmemiş ada haritadan kayboluyordu; seçim ve
  bilgi (i) aracı da onu bulamıyordu. Ada ve geometrisi yerindeydi: e-Plan stilinde bu türlerin yalnız alt
  türlü kuralları vardı, QGIS hiçbir kurala uymayan nesneyi çizmiyor ve araçlarda atlıyordu. Her türe
  "alt türü seçilmemiş" yedek kuralı eklendi (türün e-Plan sembolü); eski stille kaydedilmiş projeler açılışta
  ya da ilk düzenlemede kendiliğinden düzelir.

### Eklendi
- Hızlı fonksiyon paletinde Teknik altyapı grubu: su deposu, içme suyu arıtma, içme suyu terfi, atıksu arıtma,
  atıksu terfi, elektronik haberleşme. Düğme alt tür kodunu da yazar, ada doğru e-Plan sembolüyle çizilir.

## [1.15.0] - 2026-11-17

Plan Çiz dışındaki dokuz sayfa Plan Çiz'in düzeyine getirildi. Dört bağımsız denetimin (ağ ve erişim; nüfus, NİP &
DOP ve Ek-2; veri hazırlama; öğrenci deneyimi) bulguları değer testleriyle düzeltildi; mevzuat yorumu gerektiren
kararlar `docs/DEVELOPMENT_SET_v1.15.md` içinde K1-K8 olarak kayıtlıdır.

### Eklendi
- Analiz araçları İptal düğmeli bir ilerleme penceresinde çalışır; algoritmanın uyarıları sonuç penceresinde görünür, iptal edilen koşu katman eklemez, aynı adlı eski çıktının yerine geçer.
- Ek-2 standart grubu için tek bir "İlçe projeksiyon nüfusu" girdisi (varsayılanı hedef + kırsal nüfus); NİP & DOP, Ek-2 Kıyas, plan bilançosu ve donatı erişimi aynı grubu kullanır. Proje açılınca projeden okunur; Nüfus sayfasındaki aktarma bu değeri yazar.
- Her sayfanın üstünde kısa bir tanım ve rehberin o sayfaya ait bölümünü açan Rehber düğmesi; rehbere Yollar ve Nüfus sayfalarının adım adım anlatımı eklendi, bütün formüller KaTeX ile yazıldı.

### Değişti
- Bütün sayfalar Plan Çiz düzeninde: numaralı adımlar, ana düğme girdilerin hemen altında ve 1366×728 ekranda kaydırmadan görünür, sonuçlar ilk çalıştırmada açılır. Panel Plan Çiz sayfasında açılır; her girdinin ipucu var, birimler m, sayılar Türkçe biçimde, etiketler Türkçe ve cümle düzeninde.
- Sütun tahmini ortaklaştı: ad önce tam, sonra büyük-küçük harf ve Türkçe harf duyarsız aranır ("KAPASİTE", "NÜFUS"); sütun türüne bakılır, alan, m2, area gibi ölçü sütunları kapasite ya da nüfus için kendiliğinden seçilmez; uygun sütun yoksa kutu boş kalır ve sayfa seçilmesini ister.
- NİP & DOP nüfusu plan bilançosuyla aynı hesaplanır: brüt yapı alanı (konut + yerel donatı + iç yol payı) × Ek-1e kademesi; YogunlukDeger okunur. Yol aksı seçilmezse iç yol payı planın Yolorta'sından alınır.
- Ek-1e'nin açık uçlu kademelerinde uydurma sınırlar kalktı: seyrek 0-50, çok yüksek 401 (mevcut konutta 601); "Çok Yüksek" artık 251-400 sayılmaz. Kademe dışı YogunlukDeger ve kademesiz konut adı uyarılır (K3, K8).
- Kullanım sınıfı bütün sayfalarda tek işlevden gelir. MİA, lojistik, toplu işyerleri, yükseköğretim, terminal, günübirlik tesis, endüstriyel gelişme bölgesi, tuzla, rafineri, türbin, doğalgaz ve regülatör, gar ve raylı sistem, havaray ve havai hat istasyonları, toplu taşıma aktarma alanı, şarj istasyonu, fuar, tehlikeli atık tesisi, hayvan barınağı ve kamu hizmet alanı DOP'ta kamu kesintisi sayılmaz, tahsis edilir; kumsal-plaj, makilik-fundalık ve kullanımı devam ettirilerek korunacak alanlar harice ayrılır (K1, K5, K7).
- Karma alanlarda (ticaret-konut) nüfus alan × YogunlukDeger'dir; boşsa 0 sayılır ve adalar adlarıyla uyarılır (K6). Fonksiyonu konut dışına çevrilen adadaki eski yoğunluk kodu nüfus vermez.
- Açık-yeşil göstergesi Ek-2 açık-yeşil yeterliliğini gösterir; uydurma %75 eşiği ve "zorunludur" metni kalktı (K2). Etkileşimli raporda brüt yoğunluk Ek-1e tanımıyla hesaplanır.
- Ağ araçları (2SFCA, izokron, OD, merkezilik) maliyet sütunu açıkça seçilmedikçe yol uzunluğuyla çalışır; eskimiş hazır sütunlar geometriyle denetlenip uyarılır. Noktalar en yakın yol kenarına bağlanır ve bağlanma mesafesi eklenir; kesişen sokaklar düğümlenir; poligon donatıya sınırından erişilir; yola 150 m'den uzak nokta ve kopuk ağ uyarılır. 2SFCA ve izokron yürüme analizidir, tek yön kuralı uygulanmaz. 2SFCA'da nüfus sütunu zorunludur.
- Yollar: 1. aşamanın kesiti Plan Çiz ile aynıdır (taşıt yolu aksa ortalı, kaldırımlar kendi yanında); Kavşak Kırpma ve Yolorta'dan Platform Plan Çiz kurucusuyla ve onun hızında çalışır (312 parçada 92 s yerine ~10 s), tek geri alma adımı ekler, iptal hiçbir şeyi değiştirmez.
- Saha/Yapı: KAKS ve ortalama kat brüt inşaat alanından; istihdam ada başına bir kez; MİA, ofis, toplu işyerleri, lojistik ve yükseköğretim gibi iş alanları istihdam alır; kullanım ve kat sütunu seçilir, "2,5" kat okunur; panel algoritmanın KRS denetimini ve uyarılarını kullanır.
- Processing grupları tutarlı, her aracın yardım metni var; veritabanı aracı birleşik şemayı da üretir; NİP aracında hedef nüfus zorunludur.
- Kullanımdan kalkmış QGIS yöntemleri temizlendi (138 QgsField(QVariant) çağrısı, 32 katman süzgeci); QGIS 3.44'te DeprecationWarning kalmadı.

### Düzeltildi
- 2SFCA, izokron, OD ve merkezilik yol katmanındaki eski hazır maliyet sütunlarını (ör. birleştirilip bölünmüş yolda her parçaya kopyalanmış cost_fwd) gerçek maliyet sanıyordu; öğrenci verisinde 2SFCA 1.447 adanın yalnız 7'sini kapsıyordu, şimdi 863'ünü.
- Merkezilikte yarıçap aradalığı (betweenness) sınırlamıyordu; panel yarıçap kutusunu yok sayıyordu.
- OD ulaşılamayan çiftleri sessizce atıyordu ve aynı katmanda eşleri siliyordu; köken başına tek ağaçla 1.447 × 7 rotalı OD 317 s yerine ~11 s.
- Ön cephe bellek katmanında poligon başına birden çok nokta üretiyordu; A/B karşılaştırmasında aynı ağ değişiklik gösteriyordu; merkezilik ve Space Syntax stilleri nesnelerin çoğunu çizmiyordu; EPSG:3857'de mesafeler yer metresi değildi.
- 2SFCA'da aynı yerdeki iki donatıdan biri aşırı yüklü, öbürü kullanılmıyor görünüyordu; iptal yarım katman bırakıyordu. Araç kendi çıktısında yeniden koşunca özet eski değeri gösteriyordu.
- Kohortta 75-79 yaş grubunun hayatta kalma oranı yanlıştı (2045'te 80+ %20 düşük); kırılganlık EPSG:3857'de mesafe ve yoğunluğu yanlış ölçüyordu; eksik gösterge nötr puan alır.
- Nüfus girişinde "87571.0" 875.710 okunuyordu; yüksek göç hızı uyarılmıyordu; kural kutusu açılınca yaya yolculukları değişiyordu; sınır kutusu analiz katmanını kendiliğinden seçebiliyordu; adalar sınırdan büyükken uyarı yoktu.
- Saha/Yapı'da 3 katlı blok 2,5 katlı, 40 m²'lik 30 dükkân 0 işli görünüyordu; "KULLANIM" sütunu bulunamayınca bütün plan 0 nüfus alıyordu; önceki çıktının üzerinde yeniden koşu eski değerleri bırakıyordu; "Yapı Adaları" bina katmanı sanılabiliyordu.
- Geometri onarımı onarılan poligonu düşürüyordu; kopya ayıklama öznitelikleri farklı kopyayı ve benzemeyen poligonu siliyordu.
- Yolların 1. aşamasında sol ve sağ kaldırım yer değiştiriyordu; "12,5" genişlik 12 okunuyordu.
- Özel KRS sessizce EPSG:5253 oluyordu; e-Plan aktarımı aynı dosyayı farklı yazımda tanımayıp kendi girdisini silebiliyordu.
- Rehber ve panel metinleri kodla uyuşmuyordu (çıktı adları, yöntemler, olmayan araçlar); ünlem ve abartılı ifadeler kalktı.

## [1.14.2] - 2026-11-16

### Düzeltildi
- Kavşak çözümü aracı açıkken bir çizim yardımcısı ya da palet düğmesine basılınca Python hatası çıkıyor ve araç açılmıyordu (v1.12'den beri).
- Köşeleri yuvarlatılmış yol çizilirken imleç son parçanın doğrultusunda geri dönünce önizleme sıfıra bölme hatası veriyordu (v1.12'den beri).
- Henüz oluşturulmamış kavşak çözümü ve ada hafızası tabloları her yol işleminde aranırken QGIS günlüğüne "Cannot find layer" uyarısı yazılıyordu; artık tablo yoksa açılmaya çalışılmaz.
- Kavşak çözümü tablosu, kavşak adası alanı, katman seçici süzgeçleri ve stil kaydı QGIS 3.44'te kullanımdan kalkmış yöntemlerle yazılıyordu; günlükteki uyarılar giderildi.

## [1.14.1] - 2026-11-16

### Değişti
- Canlı izleyici yolun eski enkesitini hatırlar: enkesit değişince yalnız eşleşmesi gerçekten değişen yollar yeniden kurulur, köşe yarıçapı ya da kaldırım küçülünce eski köşe dolguları da temizlenir. Büyük planlarda enkesit değişikliği yaklaşık iki kat hızlı; yerel kurma tam kurmaya önceki sürümden daha yakın sonuç verir.
- Büyük planlarda yerel kurma, iki denetim kurması yalnız birkaç küçük parçanın (parça başına en çok 1 m², toplam 2 m²) türünde ayrışırsa bütün ağı yeniden kurmaz; parçalar geniş kurmanın türlerini alır, sonuç yeniden denetlenir ve durum QGIS günlüğüne (PLN3113 NİP) yazılır. 300 ha'lık planda bir dakikayı aşan beklemeler böylece birkaç saniyeye indi.
- Yol ağının yerel kurması ağ boyu birleşik taşıt yolunu ve kaldırımı bir kez birleştirir, adaları yalnız düzenlenen yerin çevresinde arar; sonuç aynıdır.

### Düzeltildi
- Canlı izleyici yolun tipi (YolTip) değişince de yol ağını yeniden kurar; fonksiyonu değiştirilen yolun platformu eski yol tipiyle kalmaz.
- Fonksiyonu yol olmayan bir fonksiyona (ör. demiryolu) çevrilen aksın platformu kaldırılır; aks yola geri çevrilince platform yeniden kurulur.
- Yerel kurmada ada, plan sınırına uzanan dev bir yüze ya da yalnız kenarından değen komşu bloğa taşınmaz.
- Yol silinince ya da taşınınca yeni ada olan blok, içinde duran adaların üstüne yazılmaz; bloğun boş kalan kısmı fonksiyonsuz ada olur.

## [1.14.0] - 2026-11-16

### Eklendi
- Plan Çiz'e "Hızlı çizim" anahtarı eklendi. Açıkken plan katmanları taramasız, simgesiz ve yazısız sade bir görünümle çizilir; 150-500 ha planda ekran çizimi yaklaşık beş kat hızlanır. Pafta, düzen, e-Plan aktarımı, sürüm kaydı ve proje kaydı her zaman tam stille yapılır; hızlı çizim açıkken ilk kez çizilen kullanım türleri de tam stile girer.

### Değişti
- Büyük planlarda (140 ha ve üstü) çizim sırasındaki donmalar giderildi. Plan büyüdükçe her düzenlemeden sonra bütün plan yeniden okunuyor ve her nesnenin Kontrol denetimi yeniden hesaplanıyordu; 150 ha'lık bir planda açılış dört dakikayı, yol düzenlemesinden sonraki donma üç dakikayı bulabiliyordu. Aşağıdaki değişikliklerin hiçbiri plan çıktısını (platform, ada, kavşak adası, öznitelik, lejant, Kontrol yazısı, bilanço) değiştirmez.
- Lejant daraltma yalnız tür ve kod sütunlarını okur ve kullanılan kurallar değişmediyse stile dokunmaz; plan açılışı, kaydetme ve düzenleme sonrasındaki bekleme ortadan kalktı.
- Alan katmanının stili kavşak adası türünü doğrudan okur; harita çizilirken adaların Kontrol denetimi hesaplanmaz. Fonksiyonu verilmiş adalara da her planda yakalanılabilir.
- Kontrol alanı artımlı bir dizinle hesaplanır: düzenlenen nesne yalnız kendisi yeniden okunur; yol platformu, plan sınırı ve fonksiyon kataloğu bir kez hazırlanır. Yol aksının platform oranı artık bütün platform birleştirilmeden, yalnız aksın değdiği parçalarla bulunur.
- Yol Çiz bir yol ekleyince yeni adalar bütün planda değil yolun çevresinde aranır; sonuç bütün planın taranmasıyla aynıdır. Yoldan sonra yalnız bu penceredeki fonksiyonsuz adalar seçili gelir; planın başka yerinde eksik kalmış bir adayı "Adaları oluştur" düğmesi üretir.
- Yol ağı bir aks, enkesit ya da kavşak çözümü değişince daha hızlı güncellenir: akslar işlem başına bir kez okunur, kavşak düğümleri yalnız değişen yerin çevresinde hesaplanır.
- Canlı izleyici Yol Çiz çizgisinden ve kendi kurduğu yolların kaydından sonra ağı ikinci kez kurmaz; uzun süren bir kurmadan sonra art arda yapılan aks düzenlemelerini tek kurmada birleştirir. Yol motoru çalışırken açık öznitelik tablosu ve form yeniden kurulmaz.
- Kavşak çözümü ve Kavşak / Aks Taşı araçlarında ve Plan Çiz yardımcılarında imleç hareketi katmanları sorgulamaz; Yol Çiz aracı büyük planda da anında açılır.
- Plan bilançosu son kayıttan 3 saniye sonra ve yalnız Plan Çiz sayfası açıkken yenilenir; değişmeyen adaların alanı yeniden ölçülmez.
- Yol genişlik sembolü ve yazıları 1:15.000'den uzak ölçeklerde çizilmez; 1:10.000 ve daha yakında (1:5000 pafta dahil) görünüm aynıdır.
- Yol ağı uyarısı yalnız planın yol katmanı yüklenince denetlenir; analiz sonuç katmanları eklenince yol ağı yeniden okunmaz.
- Varsayılan kavşak köşe yarıçapı 8 m'den 3 m'ye indi (Yol Çiz profili, yeni Yolorta'nın `KoseYaricapi` alanı, yol ağını kurma ve Processing "MPYY yol platformu"). Onaylı 1/1000 uygulama imar planlarında ada köşesi yaylarının ortancası 2-3 m; 8 m plan pratiğinin üst ondalığındaydı. Yolorta'sında `KoseYaricapi` yazılı planlar değişmez.
- Köşe dolgusu kabulü artık kesin bir kurala dayanır: dolgu kavşak bölgesindeki bir adanın %95'ini örterse (ada yok olur, iç yarıçap < R) ya da adayı ikiye bölerse reddedilir, köşe sivri kalır. Alan sınırı (6,5 R²) ikincil sınır olarak kaldı. Böyle bir köşe olunca yol ağı kurma uyarısı köşe sayısını ve yok olacak adalarda güvenli yarıçapı söyler.
- Yerel yeniden kurma (aks düzenlenince yalnız çevresi) düz devam eşleşmesi değişen zincirleri bütünüyle pencereye alır ve pencereyi iki kat payla bir kez daha kurup karşılaştırır; içi farklıysa bütün ağı kurar. Yerel kurma bu denetim yüzünden biraz yavaşladı.

### Düzeltildi
- Seçili plan alanları yeniden QGIS'in klasik sarısıyla görünür. e-Plan taramaları seçim rengini örtüyordu; QGIS 3.34 ve sonrasında taramalı alanlara proje seçim renginde dolgu (plan onama sınırı gibi yalnız sınırla çizilenlere sarı kenar) kurulur, üstteki katmanların örttüğü seçim (resmî şemada ada kenarı gibi) haritada en üste çizilir. Seçimsiz çizim, pafta ve e-Plan çıktısı değişmez.
- Yalnız birkaç sütun okuması gereken istekler (lejant, Yol Çiz, canlı izleyici, ada üretimi, Ek-2 değer listesi, planlama birimi, e-Plan ön denetimi) geometrisiz okuma bayrağı sonradan verildiği için bütün sütunları okuyup Kontrol'ü hesaplatıyordu.
- Geometrisi boş bir alan nesnesi Kontrol hesaplanırken QGIS'i kapatmaz.
- Düzenleme sırasında fonksiyonu değiştirilen nesnenin komşularındaki çakışma uyarısı kaydetmeyi beklemeden güncellenir.
- Kavşak çözümü ve Kavşak / Aks Taşı araçları açıkken yol katmanının KRS'si değişirse tıklama ve imleç yeni KRS'ye göre çalışır.
- Düz devam eden yol parçaları kendini kesen ya da bir düğüme geri dönen tek aksa birleşebiliyordu (Balat'ta 592 m); bu aksın platformu yarım kalıyor, yol eksik çıkıyordu. Zincir artık yalnız yalın çizgi olarak büyür.
- Platformu aksı örtmeyen yol sessizce yarım yazılıyordu: artık yazılmaz, yol ağı kurma uyarısında "platform aksın … m'sini örtmüyor" olarak bildirilir; kurma sonunda her aksın örtüldüğü ayrıca denetlenir; Processing algoritmaları böyle bir aksı atlayıp uyarır, işlemi kesmez.
- Yerel yeniden kurma, düzenleme pencere dışındaki bir zincirin üyeliğini değiştirdiğinde tam kurmadan yüzlerce m² farklı platform ve ada veriyordu (Antalya, Balat örnekleri regresyon testinde).

## [1.13.1] - 2026-11-13

- Kaynak kod ve hata bildirimi bağlantıları (repository, tracker) herkese açık GitLab deposuna taşındı: https://gitlab.com/geophilo1/pln3113_nip

## [1.13.0] - 2026-11-12

### Eklendi
- Ada hafızası: bir yol ya da kavşak çözümü adayı tamamen örtüp silerse ada nitelikleriyle (fonksiyon, plan nitelikleri, AdaNo) plan dosyasındaki `pln_ada_hafizasi` tablosuna yazılır. Yol taşınınca ya da silinince, çözüm kaldırılınca aynı yerde (kesişim/birleşim ≥ 0,9) açılan blok fonksiyonsuz ada olmaz, eski adası geri gelir; resmî şemada kendi fonksiyon tablosuna. AdaNo başka adada kullanılıyorsa boş kalır. Tablo e-Plan aktarımına girmez.
- Çekiç (T) biçimli dönüş cebi: Yol Çiz panelinde daire ya da çekiç seçilir. Kollar aksa diktir; kol yarı uzunluğu varsayılan 9 m, kol genişliği en az 6,1 m (IFC 2021 D103.4). Yolorta'ya `DonusCebiTipi` ve `DonusCebiKolGenisligi` alanları eklendi; alanı olmayan eski planlarda cep daire kalır.
- Planı denetle (5. bölüm) ve e-Plan ön denetimi bulguları tıklanabilir bir listede açılır: satıra tıklayınca nesne seçilir ve harita ona yaklaşır; seviye süzgeci, yeniden denetle, panoya kopyala. Yeni denetimler: yakalanmamış yol ucu, örtüşen aks, cephesiz ada, ince ada, kullanım ile yol kademesi (sanayi ve ticaret yalnız ikinci derece yola, eğitim ve konut otoyola cephe), fonksiyonsuz ve numarasız ada. Eşikler `pln3113_nip/denetim/` ayarlarında.
- Çizim yardımcılarının üçüncü sırası: dik yol (noktadan aksa ya da aksın üzerinden verilen uzunlukta), adayı N eşit alanlı parçaya bölme (uzun eksene dik), plan sınırını içe ya da dışa öteleme (geçici "Ötelenmiş sınır" çizgisi). "Yolu uzat" artık uzat/kırp: kavşağı geçen uç kırpılır. Mesafe aracı son parçanın uzunluğunu ve yön açısını da yazar. Yol Çiz'de Shift açı adımı seçilebilir (15°, 30°, 45°, 90°).
- Donatı erişimi (6. bölüm): konut adalarından eğitim, sağlık, açık-yeşil, ibadet ve sosyal-kültürel donatılara yol ağı üzerinden yürüme erişimi; otoyol yürünmez. Mesafeler MPYY md. 12'den (ilkokul, ASM, çocuk bahçesi 500 m; ortaokul 1.000 m; lise 2.500 m; semt camisi 400 m, küçük cami 250 m); sosyal-kültürel 1.000 m mevzuatta olmayan bir öneridir. Sonuç: erişen nüfus ve alan payı, 2SFCA sunum endeksi (Luo ve Wang 2003; 1 = Ek-2 standardı), erişim alanı ve erişemeyen adalar katmanları.
- Planlama birimleri (6. bölüm): birim katmanı plan dosyasında e-Plan'a gitmeyen ayrı tablo; seçili adalardan birim (adalar ve aralarındaki yollar, seçilmeyen adalara taşmaz), numaralama, birim bilançosu Excel'i (alan, kullanım, alt-üst nüfus, Ek-2 açığı; birim dışı satırıyla toplam plana eşit).
- Meri planı aktarma (Yol Araçları sayfası, "Meri planı aktar…" ve Processing'de "Meri planı aktar"): var olan bir planı (imar adası poligonları ve serbest metin fonksiyonu, niteliksiz yol aksları, plan onama sınırı, isteğe bağlı statü katmanları) birleşik veritabanına aktarır. Fonksiyonlar otomatik eşlenir ve düzenlenebilir bir tabloda gösterilir (JSON olarak kaydedilir, yedek alandan yoğunluk kademesi okunur). Kopya adalar ayıklanır, çakışmada küçük alan üstte sayılır, Önlemli Alan ve OSB statü olarak yazılır. Yol aksları uçlarından bağlanır, kesişimlerde bölünür; genişlik iki yandaki ada kenarları arasındaki boşluktan ölçülüp standart genişliğe yuvarlanır, yol tipi genişlikten verilir. Platform, kavşaklar ve ada kenarı eklentinin motoruyla kurulur; meri fonksiyonları bloklara aktarılır, birden çok kullanımlı blok meri sınırlarından bölünür. Rapor: eşleme, eşleşmeyenler, varsayılan yoğunluk alan konut adaları, alan farkı, plan denetimi ve e-Plan ön denetimi özeti. İptal edilirse yarım veritabanı kalmaz.
- Plan sürümleri (7. bölüm): "Sürüm kaydet" planın şimdiki halini (kaydedilmemiş düzenlemeler dahil) tarih-saatli ayrı GeoPackage'a yazar; "Sürümle karşılaştır" kullanım geçişlerini, eklenen ve kalkan adaları, ada numarası eşleşmesini katman ve Excel olarak verir.

### Değişti
- Plan bilançosunda ada (ve yol) artık en çok örtüştüğü planlama birimine sayılır (önceden iç noktasının düştüğü birime); birim bilançosuyla aynı kural. Planlama birimiyle hesaplanan bilançonun sonuçları bu yüzden biraz değişebilir.
- e-Plan ön denetiminde üst üste binen ya da bir bölümü ortak Yolorta aksları hatadır; önceden hazır görünen bir plan bu yüzden hazır değil çıkabilir.
- Plan açılınca proje KRS'si planın metrik KRS'si olur; Plan Çiz araçlarının yakalama toleransları tuval birimiyle ölçülür.
- Plan bilançosu yol aksının yalnız genişlik ve tip alanlarını okur (Kontrol alanı hesaplanmaz); büyük planda daha hızlı.

### Düzeltildi
- Canlı yol ağı izleyicisi açıkken plan katmanları kaldırılınca (projeden bir planı çıkarmak) QGIS çöküyordu: katman silinirken sinyal bağlantısı kendi yuvasının içinden çözülüyordu. İzlenen plan kaldırılınca izleyici projede kalan plana geçer.
- Eklenti kaldırılınca canlı izleyici kapanmıyor, yol motorunda ölü kanca kalıyordu.
- Eğik çıkmaz yolda daire dönüş cebinin çevresinde ada kenarı parça parça kalıyor, platformun dışında kenar parçaları ve yerel ≠ tam kurma farkı oluyordu.
- 3B (Z değerli) geometriler Z'siz plan tablolarına yazılırken sağlayıcı tarafından reddediliyordu (ör. CAD'den dışa aktarılmış adalar); Z ve M artık yazarken atılır.
- Düzenleme kipinde Yol Çiz'den sonra tek Ctrl+Z zinciri yarıda kalabiliyordu (son düzenleme tarihi etiketsiz adım olarak yazılıyordu).

## [1.12.0] - 2026-11-10

### Eklendi
- Kavisli yol çizimi: "Yay ile yol çiz" (başlangıç, yay üzerinde bir nokta, bitiş; üç noktadan geçen çember yayı) ve "Köşeleri yuvarlatılmış yol" (kırık çizginin her köşesi R yarıçaplı teğet yaya çevrilir, kısa parçada yarıçap küçülür; R hatırlanır). İki kipte de yakalama, uçların akslara bağlanması ve kavşak açılması düz yoldaki gibidir.
- Çok şeritli dönel kavşak: ölçü penceresinde dolaşım yolu şerit sayısı ve "Çok şeritli" düğmesi (50 m dış çap, 2 × 4,5 m dolaşım yolu; Özinal ve Uz 2021: çok şeritli dış çap İngiltere 36–100 m, ABD 46–91 m, Almanya 40 m'den; dolaşım yolu şerit başına 3,5–4,9 m). İki şeritli halkada kollar ayırıcı adanın yanında iki şeride genişler. Şerit sayısıyla uyuşmayan çap ya da dolaşım yolu pencerede ve atamada uyarılır.
- e-Plan ön denetiminde kavşak aralığı: birinci ve ikinci derece yolda ardışık kavşaklar (refüj açıklıkları) eşikten yakınsa uyarı. Katlı kesişme ve refüjlü yolda sağ giriş – sağ çıkış sayılmaz. Eşikler Plan Çiz'den ayarlanır; varsayılanlar (200 m, 100 m) Karayolları Kenarında Yapılacak ve Açılacak Tesisler Hakkında Yönetmelik md. 17'den benzetmedir, kentsel arter için resmî bir eşik bulunamadı.
- Kavşak adalarının ayrı lejant satırları resmî şemada da (AcikYesilAlan katmanı).

### Değişti
- Plan Çiz'de yol çizme ve düzenleme (MPYY Yol Çiz, yay, köşeleri yuvarlatılmış yol, Kavşak / Aks Taşı), "Seçili adalara fonksiyon ver" ve "Adaları numarala" simge düğmeleri oldu.
- Plan Çiz sayfası yeniden düzenlendi: 1 yolları çiz ve düzenle (yol genişlik sembolü bu bölümde), 2 çizim yardımcıları, 3 kavşak çözümü, 4 adalar (seçili adalara fonksiyon ver, hızlı fonksiyon paleti, stil boyacısı, statü), 5 onarım, 6 plan bilançosu, 7 çıktı (plan paftaları).
- Kavşak çözümü menü yerine simge düğmeleriyle seçilir: sağ giriş – sağ çıkış, kanalize, dönel, katlı kesişme, çözümü kaldır ve kavşak aralığı eşikleri. Etkin düğmeye yeniden basmak aracı kapatır.

### Düzeltildi
- Kanalize kavşağın damla adası yan yolun aksına hizalı değildi, hafif eğik duruyordu. İki nedeni vardı: damla sonu varsayılan olarak eksenden 1 m sola kaydırılıyordu (KGM el kitabı kopyalarındaki değer) ve damla aksı değil, düğümden aksın ilk noktasına giden doğruyu izliyordu (kol düğümden sonra kırılınca eksenden sapıyordu). Damla artık aksın üzerinde kurulur, kaydırmanın varsayılanı 0'dır (pencerede KGM'nin 1 m'si seçilebilir); önceden kayıtlı 1 m bir kez sıfırlanır. Daha önce atanmış damlalar çözüm yeniden atanınca düzelir.
- Dönel kavşak ve katlı kesişme atanınca düğümün çevresindeki ada kenarları (Çizgiler katmanındaki cephe çizgileri) siliniyor, yerine yenisi yazılmıyordu; çözüm kaldırılınca geri geliyordu. Izgaralı kesişim çizgiyi geometri koleksiyonu olarak döndürüyor, çizgi parçalayıcı koleksiyonu tanımıyordu. Platform parçaları arasındaki çatlaklar da artık yolun içinde ada kenarı çizmez. Bölgedeki çıkmaz yolun ucuna da ada kenarı çizilmez (yol açık biter).
- Yerel kurma penceresinin sınırı bir refüj burnunu ortadan kestiğinde burnun yarısı taşıt yolu kalıyordu. Refüjlü varsayılan kavşakların açıklık ve burun bölgesi artık pencereye bütün olarak girer.
- Kanalize ve dönel kavşakta kaldırım darlığı uyarısı halkanın şerit sayısını hesaba katar.

## [1.11.0] - 2026-11-10

### Eklendi
- Yol Ağını Onar ve kavşak çözümü atama/kaldırma uzun sürerse iptal düğmeli bir ilerleme penceresi açılır (kısa işlemde görünmez). İptal edilince ağ, adalar ve çözüm kayıtları işlemden önceki haline döner; katmanlar düzenlemede değilse kaydedilmez, düzenlemedeyse geri alma yığını değişmez.
- e-Plan ön denetimi otoyolun (erişme kontrollü karayolu) hemzemin buluştuğu düğümleri uyarır: başka bir yolla buluşup katlı kesişme çözümü verilmemiş her düğüm. Kanalize, dönel ya da sağ giriş – sağ çıkış çözümü verilmiş düğüm de hemzemin bağlantıdır ve ayrı açıklamayla uyarılır; yalnız otoyolların buluştuğu düğüm de uyarılır (otoyol kavşağı bağlantı kollarıyla katlı kurulur). Uyarı planı hazır olmaktan çıkarmaz.
- Pafta lejantında ve katman lejantında kavşak adaları ayrı satırdır: dönel kavşak orta adası, dönel kavşak ayırıcı adası, kanalize kavşak damla adası ve elle çizilen kavşak adası. Hepsi PASİF YEŞİL ALAN olarak kalır, aynı sembolle çizilir; kavşak adası olmayan pasif yeşil alan kendi satırındadır. Lejant yalnız çizilen türleri gösterir.

### Değişti
- Kavşak çözümü atama ve kaldırma tek Ctrl+Z ile geri alınır: çözüm kaydı, kavşak adaları ve platform birlikte; Ctrl+Y birlikte yineler. Yol katmanı düzenlemedeyken çözüm tablosu da düzenlemede kalır ve yol katmanıyla birlikte kaydedilir ya da bırakılır. Önceden çözüm kaydı hemen kaydediliyor, Ctrl+Z yalnız platformu geri alıyordu.
- Atama ya da kaldırma sırasında bir hata olursa yarım iş kalmaz: bütün katmanlar işlemden önceki haline döner.
- Dönel kavşağın kollarındaki adalar "Ayırıcı ada" türüyle (KavsakTuru) yazılır; önceden kanalize kavşağın damlasıyla aynı türdeydi ("Damla adası"). Eski planlardaki ayırıcı adalar damla satırında görünür; dönel kavşak çözümü yeniden atanınca yeni türü alır.

### Düzeltildi
- L köşesi (iki yol aynı düğümde uç uca birleşir) bazı kurmalarda sarılmıyor, dış köşede kaldırım çentiği kalıyordu. İki nedeni vardı:
  - Platformda parçalar arasında kalan sıfır kalınlıklı bir yarık, dış köşe çentiğini üçgen olmaktan çıkarıyordu. Uzaktaki bir aks değişince tam kurma bile köşeyi farklı kurabiliyordu. Çentik artık küçük bir açılışla yarıktan arındırılır.
  - 1 µm ızgaralı geometri farkı, çatlak taşıyan platformda GEOS hatası verip sessizce boş sonuç döndürüyordu; köşenin kapanış dolgusu kayboluyordu. Bu daha çok yerel kurmanın kırpılmış platformunda görülüyordu. Izgaralı fark ve kesişim artık hata olursa kayan noktada yeniden hesaplanır.
- Bir aksın enkesiti değişip yol zincirden ayrılınca, komşu yolun bütün kaldırımı tam kurmada kayboluyordu. Kaldırımdan çıkarılan engel (var olan platform ile taşıt yolunun birleşimi) geçersiz olunca geometri farkı sessizce boş dönüyordu. Fark ve kesişim GEOS hatasında girdiler onarılarak yeniden hesaplanır.
- Bu düzeltmelerle 1.10.0'da bilinen kalıntı olarak yazılan yerel ve tam kurma farkı giderildi. Gerçek planın kopyasında 5 tohumla 400 rastgele işlem yapıldı ve her işlemden sonra yerel kurma tam kurmayla karşılaştırıldı: 399 işlemde birebir aynı, birinde 2,3 m² fark; hatasız.

## [1.10.0] - 2026-11-10

### Eklendi
- Dönel kavşak çözümü (Kavşak çözümü menüsü). Düğümün çevresi dolaşım halkası ve kollardan yeniden kurulur. Merkez ada ve her kolda bir ayırıcı ada PASİF YEŞİL ALAN olarak yazılır ve platformdan oyulur. Kol ağızları giriş yarıçapıyla yuvarlanır, bordür onunla eş merkezlidir. Kaldırım halkanın çevresinden dolanır, ada kenarı platformun yeni dış çizgisini izler. Ayırıcı adanın iki yanında birer şerit kalacak şekilde kol genişletilir. Kolun refüjü ayırıcı adanın ucunda biter.
- Ölçüler bir pencerede değiştirilebilir ve son girilenler hatırlanır. Varsayılanlar tek şeritli kentsel dönel kavşak içindir: dıştan dışa çap 36 m, dolaşım yolu 6 m (merkez ada 24 m), giriş/çıkış yarıçapı 15 m, ayırıcı ada 15 m. Aralıklar Özinal ve Uz (2021, Politeknik Dergisi 24(1)) derlemesindeki ülke kılavuzlarından alınmıştır. Pencere merkez ada çapını ve dış çap / merkez ada oranını gösterir; önerilen oran 1,4–1,5'tir.
- Dönel kavşak komşu kavşağa taşmaz. Seçilen çap komşu kavşağın bölgesine ulaşıyorsa açık bir hata verir.

### Düzeltildi
- Gerçek planda dönel kavşakla birlikte koşturulan dayanıklılık testinde (4 tohum, 320 rastgele işlem) bulunanlar:
  - Bir dönel kavşak ya da katlı kesişme, düğüm çevresini yerel kurmanın penceresinden büyük bir bölgede yeniden yazıyordu. Bu, komşu kavşağın damla adasını oyulmadan bırakıyordu. Yerel kurmanın penceresi artık değdiği çözümlerin bölgelerini ve adalarını tamamen kapsar.
  - Bir çözümün yeni adası, aynı kavşağa daha önce elle çizilmiş kavşak adasının (ör. çizim yardımcısının dönel kavşak orta adası) üstüne yazılıyordu. Çakışan eski kavşak adası artık kaldırılır.
  - Kavşak bölgesinde kalan küçük bir ada parçası tamamen platformun altında kalınca silinmiyordu. Artık silinir ve ileti çubuğunda bildirilir (Ctrl+Z ile geri alınır). Adalar kavşak adalarıyla da çakışmaz.
  - Düğümü kalmayan bir çözüm (ör. yol silindi) her yeniden kurmada uyarı veriyordu ve kalıntı bırakabiliyordu. Artık adalarıyla birlikte kaldırılır ve bildirilir. Çözüm taşındığında ya da kaldırıldığında ağın tamamı kurulur.
  - Çözüm, atandığı andaki bölge yarıçapını saklar; düğümün kolları sonradan değişse de yerel kurma bölgenin tamamını kapsar.
- Bilinen kalıntı: L köşesinde (iki yol uç uca dönerek birleşir), çevresindeki rastgele düzenlemelerden sonra yerel kurma tam kurmadan birkaç on m² farklı kaldırım bırakabiliyor. 320 işlemde bir kez görüldü; Yol Ağını Onar ile düzelir.

### Değişti
- Kanalize ve dönel kavşakta adanın yanında yolun dar kaldığı uyarısı yalnız çözüm atanırken verilir; artık her yeniden kurmada yinelenmez. Kol başına yinelenen aynı uyarı tek gösterilir.

## [1.9.0] - 2026-11-10

### Eklendi
- Kavşak çözümü (Plan Çiz). Ağ kurulurken her kesişim tam erişimli hemzemin kavşak olarak kurulur. Bir düğümün gerçek kavşak tipi sonradan "Düğüme çözüm ata" menüsünden seçilir ve düğüme tıklanarak verilir; imleç düğüme yaklaşınca düğüm işaretlenir. Çözüm GeoPackage'ta MPYY dışı `pln_kavsak_cozumu` tablosunda saklanır ve e-Plan'a aktarılmaz. Ağ her yeniden kurulduğunda (tam ya da yerel) çözüm düğüme yeniden uygulanır. "Çözümü kaldır" düğümü varsayılan kavşağa döndürür.
- İlk kavşak tipi sağ giriş – sağ çıkış. Ana yolun refüjü düğümde kesintisiz geçer; yan yollar yalnız kendi taraflarındaki taşıt yoluna bağlanır. Sola dönüşe ve karşıya geçişe izin verilmez. Dört kollu kavşakta iki yan kol da kendi tarafına bağlanır. Refüjlü bir ana yolun düz geçmediği düğümde açık bir hata verir.
- Kanalize kavşak. Yan yolların her birine bir damla adası kurulur ve PASİF YEŞİL ALAN olarak yazılır (KavsakTuru = Damla adası). Damla yan yol ekseni üzerindedir. Geniş başı ana yolun taşıt yolu kenarından geride, sonu sola kaydırılmış ve dar biter. Varsayılan ölçüler KGM Karayolu Tasarım El Kitabı'nın eşdüzey kavşak damla değerleridir: baş ana yol kenarından 3 m (2–4 m) geride, baş yarıçapı 1,5 m, uzunluk 25 m, son yarıçapı 0,75 m, son kaydırması 1 m. Ölçüler bir pencerede değiştirilebilir ve son girilenler hatırlanır. Damlanın iki yanında birer şerit kalacak şekilde yan yolun taşıt yolu kaldırımdan genişletilir ve damlanın ucundan sonra 15 m'de normal genişliğe döner. Kaldırım 1,5 m'nin altına inerse uyarılır. Ana yolun refüjü tam erişimdeki gibi açılır. Dört kollu kavşakta iki damla birbirinin 180° dönmüşüdür (sağdan akan trafik). Çözüm yeniden atanınca ya da kaldırılınca eski damlalar silinir.
- Katlı kesişme (alt/üst geçit, bağlantı yok). Bu düğümde kavşak kurulmaz. Üstten geçen yolun platformu ve refüjü kesintisiz kalır, alttaki yol onun altında kalır. Üstteki yol, yol sınıfı yüksek olandır (otoyol, birinci derece, ikinci derece); sınıflar eşitse geniş olan üste geçer. Köşeler yuvarlanmaz, ada kenarları keskin köşeyle kapanır ve adalar köşeyi geri alır. Yalnız iki yolun birbirini düz kestiği dört kollu düğüme verilebilir. Otoyolun hemzemin kesiştiği düğümler için düşünülmüştür.
- Kavşak çözümü düğümü izler. Düğüm Kavşak / Aks Taşı ya da düğüm aracıyla kaydırılırsa çözüm ağ kurulmadan önce 15 m içindeki en yakın boş düğüme taşınır. Kanalize kavşağın damlaları yeni düğüme göre yeniden kurulur.

### Değişti
- Varsayılan kavşakta refüj açıklığı artık tam genişlikte. T kavşağında yan yolun aksı ana yolun aksında bittiği için refüj önceden yalnız aksa kadar oyuluyor ve açıklıkta bir çentik kalıyordu. Açıklığın iki ucundaki refüj burnu yarım daireyle biter.
- Yol Çiz yolu yazdıktan sonra çevresini yerel olarak yeniden kurar. Böylece refüj açıklığı, burunlar, kavşak çözümleri ve kapanan dönüş cepleri hemen doğru çıkar. Yol, bölme ve yeniden kurma tek Ctrl+Z ile geri alınır.

### Düzeltildi
- Aradaki yol silinip bloklar birleştiğinde, bloğu alan ada aynı blokta duran öbür adaların üstüne biniyordu. Bu adalar bir bloğu paylaşan ve bloğa bağlanmayan adalardı, örneğin bir blokta yan yana park ve eğitim alanı. Gerçek bir planda rastgele düzenlemelerle yapılan dayanıklılık testinde 18.293 m² çakışma olarak bulundu. Bloğu alan ada artık bloktaki öbür adaların yerini kendi geometrisinden çıkarır.
- Bölünmemiş iki aksın X biçiminde kesiştiği nokta düğüm sayılmıyordu. Bu yüzden QGIS'in kendi araçlarıyla çizilen akslarda ağ ilk kurulduğunda refüj açıklığı ve burunlar uygulanmıyordu.
- Refüj burnu, genişlikleri farklı refüjlerde en geniş refüjün yarıçapıyla kuruluyordu. Artık her refüj kendi genişliğiyle tam yarım daire burun alır.
- Yol Çiz'in sonunda ve ağ kurulurken yol aksları bütün sütunlarıyla okunuyordu. Bu, nesne başına yaklaşık 50 ms süren Kontrol sanal alanını boşuna hesaplatıyordu. Artık yalnız gereken sütunlar okunur.
- DOP hesabı fonksiyonu seçilmemiş adayı kamu donatısı sayıyordu; gerçek bir planın provasında 1,14 ha'lık fonksiyonsuz ada kamu kesintisine giriyordu. Fonksiyonsuz ada artık ne kamu ne özel sayılır. "Hesaba Katılmayan / Eksik Veri Ada Sayısı" satırı fonksiyonsuz adaları da sayar.
- e-Plan ön denetimi plan onama sınırı (PlanSiniri) olmayan planı hazır sayıyordu. Artık bu bir hatadır. Sınırın zorunlu Pin ve PlanAdi alanları da denetlenir.
- e-Plan ön denetiminde yol enkesiti alanları alan başına ayrı uyarı veriyordu (dokuz uyarı). Bunlar artık tek uyarıda toplanır.

## [1.8.0] - 2026-11-09

### Eklendi
- Çıkmaz sokak sonunda dönüş cebi. Yol Çiz panelinde "Çıkmaz uçta dönüş cebi" yarıçapı var; değer Yolorta'nın DonusCebi alanına yazılır. Başka bir yola değmeyen aks ucunda taşıt yolu bu yarıçapla daireye açılır ve kaldırım çevresinden dolanır. Cebin yola bağlandığı boyun kavşak köşe yarıçapıyla yuvarlanır. Ada kenarı tek çizgi olarak cebin çevresinden geçer. Ağ yeniden kurulduğunda cep de korunur. Kavşağa bağlanan uçta cep açılmaz; Yol Çiz ile cepli uca yeni yol bağlanınca cep kalkar.
- Tek adımda geri alma. Bir yol işleminin bütün katmanlardaki adımları birlikte geri alınır: yol çizme, ağ güncelleme ve düğümlerde bölme. Ağı yeniden kurduran aks düzenlemesi de aynı adımda geri gelir. Bir Ctrl+Z aksı, platformu ve adaları önceki haline döndürür, bir Ctrl+Y hepsini yineler. Bu, hangi katmanda Ctrl+Z'ye basıldığından bağımsız çalışır ve resmî şemada da geçerlidir. İşlem düzenleme kipinde olmayan bir katmanı kaydetmişse aks geri alınır ve canlı izleyici ağı yeniden kurar.

### Değişti
- Kavşak köşe yarıçapı artık kavşakta buluşan yolların en büyüğüdür; önceden son çizilen yolunki kullanılıyordu. Bir ara sokak ana yola bağlandığında köşe, ana yolun geniş yarıçapıyla yuvarlanır. Asimetrik kaldırımda her köşenin bordürü o köşedeki kaldırımla eş merkezli kurulur. Buluşan yollardan birinin yarıçapı 0 ise köşe yuvarlanmaz.
- 15°'ye kadar dar açılı kavşakların köşeleri de yuvarlanır; önceden 25°'nin altındaki köşe dolgusu reddediliyordu.

### Düzeltildi
- Aradaki yol silinip iki blok birleştiğinde adalar artık çakışmıyor. Önceden adalardan biri birleşen bloğun tamamını alıyor, öbürü eski şekliyle üstünde kalıyordu. Şimdi büyük ada bloğu alır, öbür ada kendi kısmını korur ve eski yol şeridi bloğu alan adaya katılır.

## [1.7.0] - 2026-11-09

### Eklendi
- **Plan bilançosu** (Plan Çiz, 6): konut adalarının nüfusu planın kendisinden. Brüt nüfus yoğunluğu (MPYY Ek-1e açıklama 1) bir hektar brüt yapı alanına düşen nüfustur; brüt yapı alanı = konut adası + kendi kullanımı için yerel donatı (Ek-2 kategorileri), yeşil alan ve iç yolların (ikinci derece yollar, kavşak adaları) konut alanına oranla dağıtılan payı. Planlama birimi katmanı seçilirse pay yalnız aynı birim içinde dağıtılır. Alt-üst nüfus yoğunluk kademesinin sınırlarından; YogunlukDeger girilmiş adada o değer (seyrek kademede alt, çok yüksek kademede üst sınır yoktur, uyarılır). Karşılaştırma için yalnız konut alanı üzerinden nüfus da verilir. Özet canlıdır: plan katmanları kaydedildikçe yenilenir; Ek-2 açığı olan kategoriler yazılır. Plan açıklama raporu tabloları Excel'e (arazi kullanım dağılımı, yoğunluk ve nüfus, Ek-2).
- Ek-2 Kıyas, gelişmiş eşleştirme: varsayılan eşleştirme otomatiktir. "Gelişmiş eşleştirme (elle)" açılınca senaryo katmanlarının seçili sütunlarındaki benzersiz kullanım değerleri, senaryo başına adetleriyle hesaplamadan önce listelenir ve her biri bir Ek-2 satırına ya da Ek-2 dışına elle eşlenir. İlk seçenek "Otomatik: ..." otomatik eşleşmeyi gösterir ve elle seçimi kaldırır; elle eşlenenler kalın. Kip kapalıyken elle seçimler kullanılmaz ama projeyle saklı kalır. Otomatiğe dön; elle eşleşmeleri CSV olarak dışa ve içe aktarma (başka projede kullanmak için).
- Ek-2 Kıyas: her senaryoda "Plandan" düğmesi senaryo nüfusunu planın üst nüfusuyla doldurur; "Meri → revizyon farkı" iki planı çakıştırır, kullanımı değişen alanları haritaya ayrı katman olarak ekler, kullanım geçiş matrisini ve kullanım farkını Excel'e yazar.
- **Pafta (PDF)** (Plan Çiz, 7): plan onama sınırını 1/5000'de kaplayan A0-A3 paftalar; harita tam 1/5000, lejant yalnız çizilen türlerle, kuzey oku, ölçek çubuğu ve künye. Her pafta PDF yazılır ve Düzen Yöneticisi'ne eklenir.
- **Ada numaralandırma** (Plan Çiz, 2): soldan sağa, yukarıdan aşağıya AdaNo; önek ve planlama birimine göre önek. Var olan numaralar korunur, bölünen adanın yeni parçası sıradaki numarayı alır; Shift ile baştan. Etiket ve göster/gizle.
- **e-Plan ön denetimi** (Veritabanı): aktarımdan önce kod listesi değerleri, eksik zorunlu öznitelik, fonksiyonu seçilmemiş adalar, tek parçalı tabloya gidecek çok parçalı nesneler, koordinat sistemi, geçersiz geometri, çakışma ve boşluk; e-Plan'a gitmeyecek ek alanlar listelenir.
- **Hızlı fonksiyon paleti** (Plan Çiz): gruplu 21 kullanım, simgeleri e-Plan sembolünden: gelişme konut alanının beş yoğunluk kademesi, yerleşik (mevcut) konut alanının beş kademesi, NİP Ek-2 donatıları (eğitim, sağlık, sosyal tesis, kültürel tesis, ibadet, park ve yeşil alan, semt spor, teknik altyapı) ve çalışma (ticaret, ticaret-konut, belediye hizmet). Simgeye tıklayıp adalara tıklayınca o kullanım verilir, önceki kullanımın kodları silinir.
- Onarım: "Yolları plan sınırında kes" (yol platformu ve ada kenarları plan onama sınırının dışına taşmaz; projeyle saklanır). Eski sürümle çizilmiş ağ (kesişimlerde bölünmemiş akslar, platformsuz akslar) proje açılınca uyarılır ve Yol Ağını Onar önerilir.

- **Statü (sınır)** (Plan Çiz): üç müdahale sınırı simgesi, plan notlarındaki kısa adlarıyla: Y (yeniden düzenlenecek alan sınırı), K (mevcut plandaki durumu korunacak alan sınırı), S (sağlıklaştırma alanı sınırı). Üçü de mevcut yapılaşmaya esas onaylı alt ölçekli plan (1/5000 NİP, 1/1000 UİP) kararlarına göre tanımlanır: K bu kararların genel olarak korunması (korunan plan kararıdır; doğal, kültürel ya da arkeolojik koruma değildir), Y kapsamlı biçimde değiştirilmesi, S dokunun iyileştirilmesi amacıyla değiştirilmesi. Dördüncü düğme "Statü ata" öbür statüleri (askeri yasak ve güvenlik bölgesi, sit alanları, koruma kuşakları, afete maruz bölge, özel proje alanı, etaplama, kentsel dönüşüm sınırları ...) türlerine göre gruplu bir menüden verir. Haritada ada seçiliyse statü seçili adalardan kurulur, değilse sınırı çizilir; adalara dokunulmaz.

### Düzeltildi
- **Statüler arazi kullanımı sayılıyordu.** Ada sözcük eşleşmesiyle sınıflandırıldığı için "SAĞLIKLAŞTIRMA ALANI SINIRI" Ek-2'de sağlık donatısı ve DOP içi, "TOPLU KONUT ALANI SINIRI" konut (nüfus), "MİLLİ PARK" ve "TABİAT PARKI" park sayılıyordu. Artık statü (Ek-1e kataloğunda arazi kullanımı olmayan türler ve sınır adları) NİP & DOP hesabına, Ek-2 kıyasına, plan bilançosuna ve meri-revizyon farkına girmez, sayılmadığı uyarılır; Kontrol'de çakışma sayılmaz. Arazi kullanımı türleri (MOSAIC_TYPES) QGIS'siz bir modüle taşındı (core/mpyy_turleri.py); statü denetimi core/statu.py.
- Kontrol: yol platformunun küçük parçaları (refüj ucu, kavşak köşesi) ve kavşak adaları artık "çok küçük parça" uyarısı vermez.
- Birleşik şemada niteliği (Nitelik) seçilmemiş plan onama sınırı haritada hiç görünmüyordu; artık plan sınırı gibi çizilir.

## [1.6.0] - 2026-11-09

### Eklendi
- **Çizim yardımcıları** (Plan Çiz, 4): iki sırada altışar simge düğmesi, planX CAD araçlarından plan veri modeline uyarlandı. Yol ve kavşak: Dönel kavşak (tıklanan kavşak düğümünde verilen yarıçapta orta ada), Kavşak adası (platform içinde elle çizilen yönlendirme adası), Paralel yol (kaynak yolun enkesitiyle, verilen mesafede; kesiştiği yollarla bağlanır), Yolu uzat (uç, doğrultusunda ilk kestiği yola), Enkesit aktar (yol tipi, şerit, refüj, kaldırım, köşe yarıçapı; birleşik şemada yol fonksiyonu da), Yol sil. Ada ve ölçme: Ada böl (parçalar aynı niteliklerle ayrı satır), Ada birleştir (komşu adalar, ilk tıklananın nitelikleri), Yeşil şerit (ada kenarında verilen genişlikte PASİF YEŞİL ALAN), Mesafe ölç, Alan ölç, Ada bilgisi. Ölçü kutusu yalnız ölçü isteyen araçta görünür (yarıçap 8 m, mesafe 100 m, şerit 5 m).
- **Kavşak alanları pasif yeşil alan.** Mevzuatta kavşak bir arazi kullanımı olmadığı için dönel kavşak orta adası ve kavşak adaları PASİF YEŞİL ALAN (AcikYesilAlan, YesilTip = PasifYesilAlan) olarak yazılır; kavşak bilgisi ayrı nitelikte durur (KavsakTuru: "Dönel kavşak orta adası", "Kavşak adası"). Ada yol platformundan oyulur; yol ağı yeniden kurulunca (tam ve yerel) oyuk kalır, ada çoğalmaz. Resmî şemada AcikYesilAlan tablosuna yazılır; KavsakTuru alanı yoksa eklenir.
- **Stil boyacısı** (Plan Çiz, 5): önce kaynak adaya, sonra istenen kadar adaya tıklanır; fonksiyon, tür kodları ve plan nitelikleri (emsal, yükseklik, yoğunluk ...) aktarılır, hedefin önceki kullanımının kodları silinir. Adanın kendi adı, çizim bilgisi ve kavşak bilgisi aktarılmaz. Resmî şemada ada kaynağın tablosuna geçer. Sağ tık: yeni kaynak. Fonksiyonsuz adadan stil alınmaz.
- `adalara_fonksiyon_ver` belirli adalara (seçimsiz) ve ek niteliklerle çalışır; stil boyacısı ve kavşak adaları bunu kullanır.

## [1.5.0] - 2026-11-09

### Eklendi
- Kullanım rehberi yeniden eklentiyle gelir (`docs/kullanim_rehberi.html`): Yardım düğmeleri çevrimdışı da açılan bu kopyayı açar, yoksa geophilo.com'daki sayfayı.
- **Yol genişlik sembolü (Ek-1e NİP).** Aksın üzerinde, gerçek ölçüde daire: çapı yol genişliğinin 1,40 katı (12 m yolda 16,8 m), katmandaki öbür çizgilerin üstünde. Dairenin içinde yol "röntgenlenir": taşıt yolunun siyah dolgusu beyaz görünür, yalnız yolun çizgileri (taşıt yolu, refüj ve cephe kenarları) ince kalır. Genişliğin tam kısmı sol ortada, küsurat sağ üstte altı çizili yazılır (12,50 m: 12 ve 50; tam sayıda 00: 12 ve 00); yazılar beyaz haleli. Sembol ayrı bir nokta değil, Yolorta parçasının iki alanıdır (SembolKonumu, SembolDurumu): aksa yapışıktır, yol düzenlenince onunla gider; çizgiler yolun kendi enkesitinden üretilir. Plan Çiz sayfasında "3. Yol genişlik sembolü" simge düğmeleri: Ata (düz devam eden aynı genişlikli akslar bir yol sayılır; genişliği komşusundan farklı her yolun en uzun parçasının ortasına; aynı genişlikteki yol grubunda en uzun yola bir sembol), Göster / Gizle, Elle ekle (tıklanan yere), Elle kaldır (otomatik atama bir daha koymaz). Aks üzerindeki "12 m" genişlik etiketi kaldırıldı. Eski veritabanları açılınca alanlar ve stil kendiliğinden eklenir.
- **Yollar düğümden düğüme.** Her kesişim bir düğümdür, Yolorta iki düğüm arasındaki parçalardan oluşur: MPYY Yol Çiz yeni aksı ve kestiği aksları kesişimlerde böler; QGIS araçlarıyla çizilen aks, Kavşak / Aks Taşı ve Yol Ağını Onar da aynı bölmeyi yapar. Parçalar aksın niteliklerini (fonksiyon, enkesit, çizim bilgisi) taşır. Platform kurulurken parçalar düz devam ettikleri yerde (aynı enkesit, sapma en çok 60°) yeniden tek aks olur: platform, kavşaklar ve ada kenarları parçalı ağda bütün aksla birebir aynı çıkar; yerel kurma tam kurmayla aynı sırayı izler. Enkesit artık iki kavşak arasındaki parça için ayrı verilebilir.
- Ek-1e NİP yol gösterimi: taşıt yolu siyah dolgu, refüj ve kaldırım 0,3 mm siyah kenar çizgisi, cephe çizgisi (ada kenarı) 0,8 mm siyah; e-Plan SLD'sinin metre birimli 1 ve 0,5 değerleri yerine (eklenti bunları mm'ye çevirdiği için kaldırım 1 mm, cephe 0,5 mm çiziliyordu). Yol aracının yazdığı AdaKenari `CizgiKalinligi` 0,8.
- İkinci derece yolda refüj yok (Ek-1e NİP): enkesit panelinde İkinci Derece Yol seçilince refüj 0'a iner ve kapanır; Yolorta'da refüj girilmiş 2. derece yol Kontrol alanında "2. derece yolda refüj olmaz (Ek-1e)" uyarısı verir (resmî ve birleşik şema).
- **Ek-2 Kıyas Tablosu** (panelde yeni sayfa): fiziki mevcut durum, meri plan ve revizyon planında sosyal ve teknik altyapı alanlarının EK-2 kıyası. Her senaryo kendi katmanı, sınırı ve o sınırdaki nüfusla hesaplanır; nüfus grubu o nüfustan seçilir (sınırların yüzölçümü aynı olmak zorunda değildir). Ayrıntılı tablo EK-2'nin alt kullanımlarını (anaokulu, ilkokul, ortaokul, liseler, park, çocuk bahçesi, aile sağlık merkezi, ibadet yerleri ...), NİP tablosu altı ana kullanımı verir: alan, adet, kişi başı alan, ihtiyaç ve fark, asgari birim alanı sağlayan ve sağlamayan adet. Asgari birim alanlar EK-2 tablosundan (aralığın alt sınırı; anaokulu 501.000+ grubunda 2.000, büyük ibadet yeri 150.001 ve üstünde 15.000 m²); ünit ya da yatak başına tanımlı asgariler denetlenmez. Kullanım adı -> EK-2 satırı eşleşmeleri düzenlenebilir ve projeyle saklanır. Excel çıktısı (openpyxl yoksa CSV).
- DOP ve Kamu-Özel tablosunda yol alanının kırılımı: yol alanı çizilmiş platformdan ölçüldüyse "Net Yol ve Ulaşım Ağı Alanı" satırının altında taşıt yolu, refüj ve kaldırım alanları (m², ha, plan alanına oranı, yol platformu içindeki payı; kaldırımda kişi başı alan). Ada katmanındaki TAŞIT YOLU / REFÜJ / KALDIRIM poligonlarından ve ayrı yol platformu katmanının DigerYolNesneTip alanından okunur; türü boş platform parçası "türü belirsiz" satırına yazılır ve uyarılır. Panel ve `pln3113:nip_nufus` aynı satırları üretir.
- Veritabanı sayfasında üç şema seçeneğinin (Resmî MPYY, Birleşik MPYY, PLN3113 Yerel) panel simgeleriyle aynı üslupta kendi simgesi var; birleşik modelin simgesi alan, çizgi ve noktanın tek katman yığınında birleştiğini gösterir.
- Panelin dokuz sayfasının her birinin kendi simgesi var (önceden Nüfus ile Rehber, Plan Çiz ile NİP & DOP aynı simgeyi kullanıyordu); simgeler aynı üslupta, açık ve koyu temada okunur.
- **Plan Çiz sayfası.** Panelde planı baştan sona çizdiren yeni sayfa: 1. Yolları çiz ve düzenle (MPYY Yol Çiz ve enkesit paneli, Kavşak / Aks Taşı, canlı güncelleme), 2. Adalara fonksiyon ver, Onarım (Yol Ağını Onar). Eski Yol/Kavşak sayfası "Yollar" oldu: Yolorta'dan Platform, elle çizilmiş kenarlardan ada ve MPYY dışı aks katmanları için eski üç aşama. Panel 9 sayfa.
- **Kavşak / Aks Taşı** (Yol sekmesi): var olan yol ağını tutup kaydırma. Bir kavşağa tıklayıp sürükleyince oradan geçen bütün Yolorta aksları o noktada birlikte kayar (kesişimde düğüm yoksa eklenir); aksın başka bir yerine tıklayıp sürükleyince oraya düğüm eklenir ve aks oradan bükülür. Sürüklerken akslar önizlenir; bırakınca değişen aksların çevresi yeniden kurulur, adalar yeni şekle uyar. Esc iptal eder. Canlı güncelleme kapalı olsa da çalışır.
- QGIS'in kendi çizim araçlarıyla ya da yapıştırarak eklenen Yolorta da plana dönüşür: canlı izleyici yeni aksın çevresini kurar, böldüğü bloklar ada olur. Aks kurulmadan kaydedilirse bütün ağ kurulur.
- **Adalar kendiliğinden ve tek "fonksiyon ver" akışı.** MPYY Yol Çiz bir yol ekleyince ve yol ağı güncellenince kapanan her blok fonksiyonu seçilmemiş ada olur; bir adanın zaten kapladığı blok eklenmez. Panelde "Seçili adalara fonksiyon ver": haritada seçili adalara Ek-1e listesinden plan fonksiyonu verilir, iki şemada aynı iş. Birleşik şemada fonksiyon, üst grup, alt sınıf, MPYY türü ve tür kodları adaya yazılır. Resmî (88 tablolu) şemada fonksiyonu seçilmemiş adalar projedeki tek "İmar Adaları" ara katmanında durur, fonksiyon verilince fonksiyonun MPYY tablosuna tür koduyla geçer; fonksiyonu değişen ada tablodan tabloya geçer, ortak nitelikleri korunur. "Ada Kenarlarından Adaları Oluştur" yalnız elle çizilmiş ada kenarları için gerekir; Yollar sayfasındaki "MPYY toplu araçlar" bölümünde durur.
- Resmî şemada canlı yol ağı adaları da izler: aks düzenlenince fonksiyon tablolarındaki ve ara katmandaki adalar yeni bloklara uyar. Yalnız adası değişebilecek tablolar düzenlemeye açılır.
- **MPYY Yol Çiz yakalaması.** Projenin yakalama ayarından bağımsız, yalnız Yolorta akslarına: köşe, kenar ve kesişim, 15 piksel; imleçte QGIS yakalama göstergesi. Yeni aksın ucu bordüre ya da ada kenarına değil aksa oturur. Shift basılıyken parça önceki parçaya ya da ilk noktanın yakalandığı aksa göre 45°'lik adımlarla kilitlenir; imleç bir aksın üzerindeyse kilitli doğru o aksı keser. Çizim bitince aksa 0,5 m kala biten uç aksa (aks ucuna 0,5 m içindeyse o uca) birleştirilir, 2 m kısa kalan uç aksa uzatılır; ileti çubuğu yapılan bağlantıyı yazar.

### Değişti
- Canlı yol ağı yalnız değişen aksın çevresini yeniden kurar. Aks düğümü taşınınca, enkesiti değişince ya da yol silinince pencere, aksın eski ve yeni platformu ile başka akslarla kesiştiği her kavşağın bölgesidir. Pencereye değen akslar ayrı kurulur, pencerenin içi gerçek katmanlarda bununla değiştirilir, sınırdaki parçalar ve ada kenarları yeniden birleşir; pencereye değen adalar yeni bloklara uyar. Sonuç tam kurmayla aynıdır (platform, ada kenarı ve ada farkı 0,1 m²'nin altında). Pencere ağın yarısından büyükse ya da aksın eski hali bilinmiyorsa bütün ağ kurulur; "Yol Ağını Onar" (eski adı "Yol Ağını Yeniden Kur") düğmesi her zaman bütün ağı kurar; ipucu ne zaman gerektiğini anlatır. 16 aks ve 64 kavşaklı ağda bir aksı bükmek 1,3 s (tam kurma 2,9 s).
- Yol ağının tam kurulması hızlandı. 16 aks ve 64 kavşakta 17,6 s yerine 2,9 s, 30 aks ve 225 kavşakta 220 s yerine 18 s sürüyor. Kavşakta birleşen parçalar ağ boyunca zincirlenip bütün ağı kaplayan tek bir taşıt yolu poligonuna dönüşüyordu, sonraki her kavşak bu poligonu yeniden tamponluyordu. Birleştirme artık kurmanın sonunda bir kez yapılır, kavşak hesapları kavşağın çevresine kırpılır. Yol motoru nesneleri yalnız gereken sütunlarla okur; bütün sütunlarla okumak her nesnede Kontrol sanal alanını (~50 ms) hesaplatıyordu.

### Düzeltildi
- Yolun böldüğü ada tek satırda çok parçalı poligon olarak kalıyordu (ör. T adası iki parçaya ayrılınca). Artık QGIS'in nesne bölmesi gibi: en büyük parça adanın kendisinde kalır, her diğer parça aynı niteliklerle ayrı ada olur. Bloğa bağlı adada da elle çizilmiş (bloğa denk gelmeyen) adada da; resmî şemanın tek parçalı tablolarında küçük parça artık atılmaz.
- Ek-2 Kıyas sayfası katman ve eşleşme açılır listelerini paneli tutan lambda'larla bağlıyordu: panel kapandıktan sonra projeye katman eklenince ya da proje temizlenince QGIS çökebiliyordu. Bağlantılar panelin kendi yöntemlerine (gecikmeli) taşındı.
- Yolorta çizim yardımı (gri aks) 0,35 mm'den 0,2 mm'ye: 1:5000'de 4 m refüjün beyaz şeridi aksın altında kaybolmasın. Yol genişliği etiketi yazı ailesini açıkça Arial seçer.
- Merkez sembolleri MPYY'deki büyüklüğe getirildi ("Sembol büyüklükleri: Çevre Düzeni Planı için 5 mm, Nazım İmar Planı için 7 mm, Uygulama İmar Planı için 10 mm"): e-Plan SLD'lerinde aynı sembol 15 mm (kimisi 4 ya da 10 mm) çiziliyordu. MPYY Studio'nun ölçtüğü mürekkep boyutlarıyla resimli sembolün görünen kısa kenarı 7 mm (1:5000'de 35 m) olur; "PARK" gibi yazı işaretlerinin yazı yüksekliği 3 mm (önceden çok büyüktü). MPYY Studio kurulu değilse yazı tipi boyutu 7 mm alınır. Nokta sembolleri de 7 mm.
- MPYY Yol Çiz: ilk nokta bir aksın kenarına yakalanınca "Match.edgePoints(): too many arguments" hatası veriyordu (açı kilidi yönü okunurken).
- e-Plan merkez sembolleri, taramalar ve sınır desenlerinin işaret aralıkları kâğıt biriminde (mm, punto, piksel) kalıyordu: harita yakınlaştıkça değil ekrana göre sabit çiziliyor, küçük adada taşıyor, yakın ölçekte kayboluyor, desen işaretleri birbirine biniyordu. Bunlar 1:5000 pafta ölçüsüyle zemin metresine çevrilir (1 mm = 5 m); Yolorta genişlik yazısı da zemin metresinde. Çizgi kalınlıkları baskı ölçüsü olarak kalır. Var olan veritabanları açılınca yeni stille çizilir.
- Enkesit kaydırıcıları: paneli tekerlekle kaydırırken imlecin altındaki kaydırıcı ya da sayı kutusu değeri istemeden değiştiriyordu; tekerlek artık yalnız tıklanıp seçilen denetimde çalışır. Kaydırıcı çubuğuna tıklamak değeri tıklanan yere götürür (önceden 1 m adım atıyordu); çubuğun altında metre çizgileri var.
- Kavşak / Aks Taşı aksı katmana yazamazsa ağı değiştirmeden açık hata verir.
- Kavşak köşe yarıçapı yeniden kurmada kayboluyordu: MPYY Yol Çiz paneldeki yarıçapla (ör. 1 m) kuruyor, ama canlı güncelleme, Kavşak / Aks Taşı ve Yol Ağını Onar her kavşağı 8 m (bordür 8 m + kaldırım) ile yeniden kuruyordu, çünkü yarıçap yolda saklanmıyordu. Yolorta'ya "Kavşak köşe yarıçapı (m)" alanı (KoseYaricapi, varsayılan 8, XSD dışı, e-Plan aktarımında atılır) eklendi; Yol Çiz paneldeki değeri yazar, yeniden kurma her yolun kendi değerini kullanır, alan değişince ağ güncellenir. Eski veritabanlarına sütun açılışta eklenir; önceden çizilmiş yollarda boş kalır ve 8 m sayılır. Bir kavşakta sonra çizilen yolun yarıçapı kullanılır.
- Silinmiş bir GeoPackage'ın yerine aynı adla yeni NİP veritabanı oluşturulunca veritabanı bozuluyor, katmanlar yüklenmiyordu ("trigger ... already exists"): QGIS'in açık dosyanın yanında tuttuğu -wal günlüğü kalıyor, SQLite eski planın sayfalarını yeni dosyaya uyguluyordu. Oluşturma artık kalan -wal ve -shm dosyalarını siler, silinemiyorsa açık bir uyarıyla durur; hedef dosyadan projede açık katman varsa oluşturmaz.
- Birleşik şemada yol motoru bir türün nesnelerini fid ile isteyince fid süzgeci tür ifadesiyle eziliyor, katmandaki bütün o tür nesneler dönüyordu.
- Refüjlü yollardan kurulan ağda kavşakların bir kısmında dört bordür köşesinden yalnız ikisi yuvarlanıyordu (Tire örneğinde 16 kavşaktan 8'i). Platform bileşenleri ayrı tamponlardan üretildiği için ortak kenarları bit düzeyinde çakışmıyor, kayan noktalı kesişim ve fark bu kenarlarda kimi zaman poligon parçası düşürüyordu: bir yolun refüjü uzak bir kavşakta kayboluyor, kavşak kutusu ikiye bölünüyordu. Yol motoru kesişim ve farkı 1 µm ızgarada (sabit hassasiyetli bindirme) yapar; kavşak kutusu sıfır kalınlıklı çatlaklardan bölünmez. Eğik kavşakta bordür dolgusu platformun içindeyken alansız dönen kesişime karşı koruma eklendi.
- Canlı güncellemede ada kenarı halkası, köşe yayının ucunda kalan birkaç santimlik açıkla kapanmadan kalabiliyordu; pencere sınırında birleşen kenarlar halkaya kapanır.

### Testler
- `tests/test_yol_agi_qgis.py`: adaların kendiliğinden oluşması, iki şemada fonksiyon verme (resmî şemada tablodan tabloya), canlı ağda tablodaki adanın yeni bloğa uyması, Yol Çiz uç bağlama, yalnız aksa yakalama ve Shift açı kilidi; yerel kurma = tam kurma (aks bükme, silme, enkesit değişimi), canlı izleyicinin yerel kurması ve geri alma, 17° döndürülmüş refüjlü ağda dokuz kavşağın her birinde dört bordür köşesi, 16 akslı ağda süre.

## [1.4.0] - 2026-11-08

### Eklendi
- **Birleşik MPYY şeması** (veritabanı sayfasında üçüncü seçenek): resmî MPYY 1.1.7 şeması geometri başına tek katmanda, `nip_alan`, `nip_cizgi`, `nip_nokta`. Her nesneye Ek-1e'den plan fonksiyonu yerel 5000 şablonundaki gibi alt alta üç açılır listeyle seçilir: üst konu grubu, alt sınıf, plan fonksiyonu (214 satır; her liste bir öncekine göre süzülür); MPYY nesne türü (`mpyy_tur`) ve tür kodları (ör. EgitimTesisTip = EgitimAlani) fonksiyondan kendiliğinden dolar, form yalnız o türün alanlarını gösterir. Stil, her türün resmî e-Plan SLD'sinin tür kuralı altında birleşimidir; lejant yalnız çizilmiş türleri ve kullanılan alt kuralları gösterir, çizildikçe güncellenir. Kontrol sütunu, MPYY Yol Çiz, kavşak yuvarlama, Yolorta'dan Platform ve NİP Denetimi bu şemayla da çalışır.
- **Birleşik → Resmî MPYY 1.1.7 aktarımı** (`pln3113:nip_birlesik_disa_aktar`, panelde "Resmî MPYY'ye aktar (e-Plan)"): nesneleri XSD tablolarına dağıtır; plan fonksiyonu, Kontrol ve Yolorta enkesit alanları atılır, tek parçalı XSD tiplerinde çok parçalı geometri bölünür.
- Yolorta'ya (resmî ve birleşik şemada) yol enkesiti alanları: sol ve sağ şerit sayısı, şerit, refüj, sol ve sağ kaldırım genişliği. YolGenisligi bunlardan hesaplanır; MPYY Yol Çiz bu alanları doldurur, Yolorta'dan Platform enkesiti bu alanlardan okur. Bu alanlar XSD dışıdır, e-Plan aktarımında atılır.
- Yolorta aksına genişlik etiketi ("12 m").
- Birleşik şemada yeni nesnede üst konu grubu "ALAN KULLANIMLARI" seçili gelir; çizgide alt sınıf "KARAYOLLARI" ve plan fonksiyonu "BİRİNCİ DERECE YOL" (Yolorta, YolTip 1DereceYol). Hepsi değiştirilebilir.
- Lejant, form grupları ve Kontrol mesajları Türkçe resmî adlarla: tür adı katalogdan ("EĞİTİM TESİSLERİ ALANI", "MEVCUT KONUT ALANI"), alt kural Ek-1e fonksiyon adıyla ("PARK VE YEŞİL ALAN").
- Kontrol, üst grup ya da alt sınıf seçilen plan fonksiyonuyla uyuşmadığında uyarır.
- Birleşik şemada "Alan (ha)" ve "Uzunluk (m)" sanal sütunları; çizen, ilk çizim ve son düzenleme alanları (yerel 5000 şablonundaki gibi).
- Birleşik veritabanı yüklenince projede yakalama kapalıysa açılır (köşe, kenar ve kesişim, 12 piksel) ve topolojik düzenleme etkinleşir; komşu adalar boşluk ve bindirme olmadan bağlanır.
- e-Plan merkez sembolleri küçük adalarda poligon sınırında kırpılmaz.
- e-Plan SLD'lerindeki `wkt://` çizgi işaretleri (tarama çizgileri; sınır boyunca "KA", askerî bölge harfleri gibi) gömülü SVG işaretine çevrilir; sınır işaretleri SLD'deki aralıkla dizilir (QGIS aralığı 0 bırakıp işaretleri üst üste basıyor, sınır kalın bir şerit gibi görünüyordu). Bakanlığın yayımlamadığı merkez sembolleri (`mpyy-eksik-sembol`, ör. kentsel arkeolojik sit, askerî alan, tsunami) MPYY Studio'nun Ek-1e katalog görseliyle gösterilir; katalogda olmayanlar gri "?". SLD'lerdeki `uom="metre"` boyutları MPYY Studio ile aynı kuralla milimetre olarak alınır.
- Kavşak yuvarlandıktan sonra kavşak bölgesinde birbirine değen aynı türden platform parçaları (taşıt yolu, kaldırım, refüj) tek poligonda birleştirilir; kavşağın içinde parça sınırı çizgisi kalmaz.
- Yolorta formunda şerit sayıları kaydırıcı, şerit genişliği standart değerlerden açılır liste (2,75-4,00 m); refüj ve kaldırım sayı kutusu.
- Yolorta'dan Platform aracında kaldırım ve refüj değerleri yalnız Yolorta'nın enkesit alanları boşsa kullanılır (varsayılan kaldırım 2 m).
- Yolorta'da yol genişliği enkesitten hesaplanır ve formda salt okunurdur. Yeni Yolorta varsayılan enkesitle gelir: sol 1 + sağ 1 şerit, şerit genişliği 3,50 m, refüj 0, sol ve sağ kaldırım 2 m (YolGenisligi 11 m). Refüj 0 iken refüj poligonu üretilmez. Enkesit alanları tabloda YolGenisligi'nden önce gelir (resmî ve birleşik şemada).

- Kamu-özel ve DOP hesabı çizilmiş yol platformunu kullanır: ada katmanındaki TAŞIT YOLU, KALDIRIM ve REFÜJ poligonları ada sayılmaz, yol alanına yazılır; panelde ve `nip_nufus` algoritmasında isteğe bağlı "Yol platformu poligonları" katmanı (resmî şemada DigerYolNesneleri, birleşik şemada alan katmanı, yalnız yol parçaları). Ölçülen yol alanı varsa yol, sınır boşluğundan ya da %18 tahminden değil bu poligonlardan alınır; sınır yokken plan alanı adalar + yol platformudur ve DOP "tahmini" sayılmaz. Sınır içinde ne adaya ne yola ait boşluk %2'yi aşarsa uyarılır.

- **Yol aksı planın iskeleti: düğüm taşı, ağ ve adalar izlesin.** Çizgiler katmanında Düğüm Aracı ile bir yol aksının düğümü taşınınca, çift tıklayıp yeni düğüm eklenince ya da enkesit alanları değişince (veya bir yol silinince) platform, kavşaklar ve ada kenarları akslardan kendiliğinden yeniden kurulur (Yol sekmesinde "Aks düzenlenince ağı güncelle", varsayılan açık; elle "Yol Ağını Yeniden Kur"). Yollarla çevrili bir bloğa denk gelen ada yeni bloğun şeklini alır, fonksiyonu ve bilgileri korunur; yolun böldüğü yeni bloklar fonksiyonu seçilmemiş ada olur; bir bloğa denk gelmeyen elle çizilmiş kullanım poligonlarının yalnız yol platformuna taşan kısmı kesilir. Tire örneğinde 7 yol, 13 kavşaklı ağ ~1,5 s'de yeniden kurulur. Resmî şemada adalar fonksiyon tablolarına dağıldığı için yalnız yol ağı kurulur.
- Yol motoru toplu yazımda Kontrol hesaplarını askıya alır ve "güncellemede uygula" varsayılanlarını geçici kapatır (değişen nesnelerin son düzenleme tarihi sonda bir kez yazılır): her geometri değişikliği Kontrol sanal alanını yeniden hesaplatıyordu; ağın yeniden kurulması 72 s'den 1,6 s'ye indi, MPYY Yol Çiz de hızlandı.
- **Ada kenarlarından imar adaları** (Yol sekmesinde "Ada Kenarlarından Adaları Oluştur"): ada kenarlarının çevrelediği alanlar imar adası poligonu olur; yol platformu ada sayılmaz, ada ile platform ortak sınırı paylaşır (adalar + yol = plan sınırı, boşluk ve bindirme yok). Plan onama sınırı (PlanSiniri) varsa yol ağının kenarındaki açık adalar onunla kapanır; yalnız sınırla çevrili, hiç ada kenarına değmeyen alan ada sayılmaz. Birleşik şemada adalar alan katmanına fonksiyonu boş olarak eklenir (katman düzenleme kipinde kalır; Kontrol "plan fonksiyonu seçilmedi" der), resmî şemada geçici "İmar Adaları" katmanına yazılır. Önceden çizilmiş adalar yeniden eklenmez; kısmen örtüşen adadan ortak kısım çıkarılır.
- MPYY Yol Çiz enkesiti artık açılır pencere değil, panelin Yol sekmesinde açılan bir bölüm: düğmeye basınca bölüm açılır ve çizim başlar, tekrar basınca kapanır (başka bir harita aracı seçilince de kapanır). Şerit sayısı, şerit genişliği, refüj, sol ve sağ kaldırım ve kavşak köşe yarıçapı kaydırıcıyla, hassas değer yanındaki kutuyla girilir; kutu kaydırıcı aralığının dışına da çıkabilir. Üstte enkesit gerçek oranlarla çizilir. Değerler çizim sırasında değiştirilebilir, haritadaki platform önizlemesi hemen güncellenir. "Sol ve sağ kaldırım eşit" seçeneği vardır; son enkesit hatırlanır.

### Düzeltildi
- Kavşakta birleşen parçaların çatlaklarını kapatan 1 cm'lik kapanış, GEOS tamponunun karmaşık birleşimlerde parça düşürmesi yüzünden alan kaybettirebiliyordu (bükülen bir yolda tek kavşakta ~9700 m² platform kayboldu). Kapanış artık alan kaybettirirse ya da geçersiz sonuç verirse uygulanmaz.
- İki refüjlü yol kesişince kavşakta kırıntılar kalıyordu: refüjün altına denk gelen kaldırım şeridi (~10 m²), kavşağın ortasında refüjlerin kesiştiği kare (~6 m²) ve bu karenin açtığı boşluktan çıkan minik "ada". Kavşak kutusu artık iki yolun taşıt yolu + refüj ortak alanıdır ve tamamen taşıt yoludur; refüjler karşı yolun bordür hizasında biter, eski kaldırım yeni yolun bütün yol içinin geçtiği yerde açılır.
- MPYY Yol Çiz ve ada oluşturma nesneleri katmanın varsayılanlarıyla üretir: çizen, ilk çizim ve son düzenleme dolu gelir; tür ve plan fonksiyonu önce yazıldığı için ada kenarına ya da platforma Yolorta enkesit değeri yazılmaz.
- Ada oluşturma katmanı kendisi düzenlemeye açtıysa sonunda kaydeder; adalar fid alır (MPYY Yol Çiz gibi). Katman zaten düzenleniyorsa bekleyen değişiklikler kullanıcı yerine kaydedilmez. 50 m²'den küçük ada kırıntısı üretilmez.
- Tek kapalı polyline ile çizilen döngü yolda (bir adanın çevresini tek seferde çizmek) tek taraflı tampon halkanın içini de dolduruyordu: ada yerine taşıt yolu oluşuyor, ada kenarlarından hiç ada çıkmıyordu. Döngü akslarda şeritler halkanın içi ve dışına göre kurulur; çizim yönü fark etmez.
- Fonksiyonu seçilmemiş nesneler (ör. ada kenarlarından üretilen adalar) haritada görünmüyordu: stil yalnız türü belli nesneleri çiziyordu, ilk tıklamada eklenen adalar görünmediği için ikinci tıklama "zaten çizili" diyordu. Birleşik şemanın üç katmanında "FONKSİYONU SEÇİLMEMİŞ" kuralı (turuncu kesik çizgi) var; yeni adalar ayrıca seçili gelir.
- Ada kenarı seçimi: Çizgiler katmanında ada kenarı seçiliyse yalnız seçili kenarların sınırladığı adalar oluşturulur; seçim yoksa yollarla çevrili bütün alanlar.
- Yol sekmesindeki eski 1-3. aşama araçları (MPYY dışı çizgi katmanları için) kapalı başlayan "Eski yol araçları" grubuna alındı; MPYY katmanlarında aynı işi MPYY Yol Çiz, Yolorta'dan Platform ve Ada Kenarlarından Adaları Oluştur yapar. Processing algoritmaları yerinde.
- Ada oluşturma artık plan onama sınırı gerektirmez: yollarla her yandan çevrili alanlar, ada kenarı halkalarının kusursuz birleşmesine bakılmadan platformun içindeki boşluklardan bulunur. Sınır yalnız yol ağının kenarında açık kalan alanları kapatmak için isteğe bağlıdır.
- e-Plan merkez sembolleri haritada kara daire olarak çiziliyordu: QGIS'in SLD içe aktarıcısı `ttf://Aile#0xKOD` sembollerini tanımaz. Semboller artık SLD'den okunup QGIS yazı tipi işaretine çevrilir. Yazı tipleri MPYY Studio eklentisinden yüklenir (`plugin_dependencies=MPYY Studio`); eklenti kurulu değilse uyarı verilir. Yazı tiplerinin yeniden dağıtım hakkı doğrulanmadığı için pln3113_nip onları içermez.
- e-Plan'ın Yolorta SLD'si aks çizmediği için Yolorta katmanı stilsiz kalıyordu; SLD'si yüklenemeyen türler sade bir yedek stille (Yolorta: gri kesik-noktalı aks) gösterilir.
- Kavşak yuvarlamada kavşak içinde dış kenar çizgileri kalıyordu: parçalar arasındaki sıfır kalınlıklı çatlaklar köşe kollarını "sınırda" gösteriyordu, dar açıda bordür dolgusu ada köşesinin ötesine taşıyordu. Ada köşesi artık bordürden önce hesaplanır, çatlaklar 1 cm'lik kapanışla kapatılır, 0,5 m'den kısa kenar artıkları silinir.
- L kavşakta (iki yol aynı noktada düz uçla bittiğinde) dış köşeye içe oyuk bir yay oyuluyor, kenar çizgisi dış sınırın bir kısmını kaplamıyordu. Dış köşe çentiği artık doldurulur; köşe sivri kalır, kenar dış sınırı tam kaplar.
- Eğik kavşaklarda (ör. 75°, 60°) bordür köşeleri yuvarlanmıyordu: kapanışın eğik kenarlarda bıraktığı kıl inceliğindeki şeritler dolguyu kavşak bölgesinin sınırına bağlıyor, dolgu reddediliyordu.
- Kentsel sit ve diğer sit, idari sınırların SLD glifi köşelerde taşıyor ve ölçekle küçülmüyordu. Bu sınırlar artık MPYY Studio'nun Ek-1e katalog ölçüleriyle çizilir: çizgi + nokta öbeği, 1:5000'e göre zemin metresi. KS, KA, TS gibi yazılar sınır boyunca tekrarlanır.
- Yol sayfası, 1. aşama: paneldeki kaldırım ve refüj genişlikleri algoritmaya gönderilmiyordu; sütun seçilmediğinde bordür çizgisi hiç üretilmiyordu. Algoritmaya varsayılan kaldırım ve refüj parametreleri eklendi.
- Yol sayfası, 2. aşama (Kavşak Kırpma) kavşak çevresinde yalnızca 20 m'lik bir boşluk açıyordu; köşe yayı olmadığı için sınırlar kapanmıyor, 3. aşama poligon üretemiyordu. Aşama artık MPYY Yol Çiz'in kavşak motorunu kullanır: platform 1. aşamanın ölçüleriyle kurulur, kavşak içindeki çizgiler silinir, ada köşesi R, bordür R + kaldırım yarıçapıyla yuvarlanır. Çıktı her ada için kapalı dış sınır, sürekli bordür ve refüj kenarlarıdır; panelde parametre "Köşe (ada) yarıçapı" (varsayılan 8 m).
- Hızlı kontrol işlevi her katman için nesne sayısı sorgulayarak 88 katmanlı resmî veritabanında SQLite bağlantı sınırına dayanıyordu ("unable to open database file"); önbellek artık yalnız sinyallerle yenilenir.

## [1.3.0] - 2026-11-07

### Eklendi
- MPYY 1.1.7 NİP katmanlarında **⚠ Kontrol** sütunu: geçersiz geometri, 50 m²'den küçük parça, 1 m'den kısa çizgi, boş zorunlu öznitelik, aynı katmanda ya da arazi kullanım katmanları ve yol platformu (DigerYolNesneleri) arasında çakışma (ortak alan ≥ 1 m²), plan sınırı dışına taşma ve platformu üretilmemiş Yolorta nesne başına yazılır. Kayıt engellenmez: uyarı (soft) kısıtı formda, koşullu stil öznitelik tablosunda sorunlu satırı gösterir. Kurallar GeoPackage'taki varsayılan katman stiline kaydedilir; veri tablolarına sütun eklenmez. Yükleyici, katman başvurularını katman kimliğiyle yeniler.
- **MPYY Yol Çiz** harita aracı (Yol/Kavşak sayfası): yol profili girilir, orta aks çizilir; Yolorta, DigerYolNesneleri (taşıt yolu, refüj, kaldırım) ve AdaKenari birlikte yazılır, kesişen yollarda kavşak açılır.
- **Kavşak köşesi yuvarlama:** MPYY Yol Çiz ve Yolorta'dan Platform, yeni yolun var olan yolu kestiği her kavşakta ada kenarını R (varsayılan 8 m), bordürü eş merkezli R + kaldırım yarıçapıyla yuvarlar. Bordür dolgusu kaldırımdan taşıt yoluna, ada köşesi dolgusu kaldırıma katılır; ada kenarında köşe kolları silinip yay eklenir ve kollarla tek çizgi olur. Refüj korunur; kavşak bölgesine sığmayan ya da 3R²'den büyük dolgular (dar ada, yakın yol uçları) uygulanmaz. Tire'de 32 aks ve 28 kavşaklı bir bölgede platform parçaları çakışmasız ve geçerli kaldı.
- Processing: `pln3113:nip_mpyy_denetim` (bütün GeoPackage'ın topoloji ve öznitelik denetimi; bulgular tek katmanda, panelde "NİP Denetimi" düğmesi) ve `pln3113:nip_mpyy_yol_platform` (var olan Yolorta akslarından platform).
- Eklenti yüklüyken çakışma ve platform kontrolleri uzamsal dizinli `nip_cakisma` ve `nip_platform_orani` ifade işlevleriyle yapılır (katman başına dizin, düzenleme ve kayıtta yenilenir; geçersiz geometri onarılarak karşılaştırılır). Tire NİP verisinde (2250 ada) Kontrol sütunlu öznitelik tablosunun açılışı 41,9 s'den 2,6 s'ye indi. GeoPackage'a kaydedilen varsayılan stil eklentisiz açılışta çalışsın diye yalnız yerleşik QGIS işlevlerini kullanır.
- NİP Denetimi katmanları varsayılan stil olmadan ve yalnız gereken sütunlarla okur (Tire verisinde 99 s yerine 4 s).
- `tests/test_mpyy_checks_qgis.py`: kontrol metinleri, uyarı kısıtı, platform alanları, X kavşağında çakışmasızlık, denetim bulguları ve harita aracı için değer testleri (QGIS 3.44 ve 4.2).

## [1.2.2] - 2026-11-04

Bu sürüm Ek-2 donatı bilançosunun sonuçlarını değiştirir. 1.2.x ile üretilmiş Ek-2 tablolarını yeniden hesaplayın.

### Düzeltildi
- Ek-2 değerleri Mekânsal Planlar Yapım Yönetmeliği (RG 14.06.2014/29030) md. 11 ve EK-2 tablosunun (Değişik: RG 17.05.2017/30069) mevzuat.gov.tr'deki resmî metniyle karşılaştırıldı ve nüfus gruplarına bağlandı. Standart, ilçe projeksiyon nüfusunun grubundan alınır (EK-2 Açıklama 1; 0-75.000, 75.001-150.000, 150.001-500.000, 501.000+): eğitim 6,5 / 6,5 / 6,6 / 6,6; sağlık 1,5 / 1,5 / 1,5 / 1,6; sosyal ve kültürel 0,75 / 1 / 1,25 / 1,5 (önceden her nüfusta 1,0); açık ve yeşil alan 10; teknik altyapı 1 / 1,25 / 1,5 / 2 (önceden her nüfusta 1,25); ibadet 0,5 / 0,5 / 0,75 / 0,75 m²/kişi. Önceki sabit değerler yalnız 75.001-150.000 grubuna denk geliyordu.
- Semt spor alanı artık açık ve yeşil alan standardına sayılır (EK-2 Açıklama 9). Genel spor alanı, spor kompleksi ve pasif yeşil/refüj için EK-2'de kişi başı satır yoktur; bilançoya girmez.
- Adında "ÖZEL" geçen eğitim, sağlık, sosyal ve kültürel tesisler kişi başı standarda sayılır (EK-2 Açıklama 8); DOP hesabında bu alanlar yine özel tahsistir. Sayıldıklarında uyarı verilir ve Ek-2 tablosunda özel alan ayrıca gösterilir.
- Otopark teknik altyapı standardına sayılmaz (EK-2: "yol ve otopark hariç"). Yalın "Otopark" fonksiyonu yanlışlıkla park/yeşil alan olarak tanınıyordu.
- Açık ve yeşil alanlarda kamuya ait, DOP'a tabi alanların payı %75'in altına düştüğünde uyarı verilir (EK-2 Açıklama 9).
- NİP hesap motoruna isteğe bağlı ilçe projeksiyon nüfusu (`ek2_nufus`) eklendi; verilmezse projeksiyon nüfusu kullanılır. Ek-2 raporu nüfus grubunu yazar.

### Değişti
- Kohort aracının varsayılan değerleri resmî TÜİK tablolarından hesaplandı (Türkiye geneli): Sx ve doğumdan 0-4'e yaşama oranı "Hayat Tabloları, 2023-2025" bülteninin (no. 58232) "Cinsiyete göre Türkiye tek yaş hayat tablosu" tablosundan; yaşa özel doğurganlık hızları "Doğum İstatistikleri, 2025" bülteninin (no. 58018) "Yaşa özel doğurganlık hızları" tablosundan (TDH 1,42); doğumda cinsiyet oranı aynı bültenin "Cinsiyet ve aya göre doğumlar" tablosundan (105,62). Kaynak, tablo adı, yıl ve adres `core/data/kohort_varsayilan.json` içindedir. Göç yaş profili model değeri olarak kaldı.
- Kırılganlık endeksinin pay/payda yöntemi için kaynak gösterildi: UNDRR terminolojisi (afet riski tehlike, maruziyet, kırılganlık ve kapasitenin fonksiyonu; BM Genel Kurulu A/71/644, 2016; Sendai Çerçevesi 2015-2030) ve OECD/JRC (2008) "Handbook on Constructing Composite Indicators: Methodology and User Guide". Yöntem için kişi ya da stüdyo atfı kaldırıldı.

## [1.2.1] - 2026-11-04

### Değişti
- Qt6 / QGIS 4 uyumluluğu: Qt ve QGIS enum değerleri hem QGIS 3.28+ hem QGIS 4'ün kabul ettiği kapsamlı biçimde yazıldı (örneğin `QgsUnitTypes.DistanceUnit.DistanceMeters`), QGIS 4'te bulunmayan `QVariant.Type` dalları kaldırıldı; davranış değişmedi.

## [1.2.0] - 2026-11-04

Bu sürüm, Space Syntax ve nüfus hesaplarında sonuçları değiştiren düzeltmeler içerir. 1.1.6 ile üretilmiş NAIN, NACH, senaryo farkı ve nüfus çıktılarını yeniden hesaplayın.

### Eklendi
- Processing araç kutusunda yeni grup: "07. Nüfus Projeksiyonu, Dağıtım ve Kırılganlık". Dört aracın hepsi paneldeki Nüfus sayfasından da açılabilir.
- **Nüfus projeksiyonu** (`pln3113:nufus_projeksiyonu`): aritmetik, geometrik, İller Bankası, en küçük kareler (doğrusal regresyon), 2. derece polinom ve lojistik yöntemler; her yöntem için R² ve geriye dönük sınama hatası; sonuçlar özet tablo ve yıllık seri tablosu olarak yazılır.
- İller Bankası yönteminde yıllık artış hızı varsayılan olarak %1-%3 aralığına çekilir ve çekildiğinde uyarı verilir. Lojistik yöntemde K verilmezse hatayı en küçükleyen K aranır, arama sınırına dayanırsa uyarı verilir; Pearl-Reed üç nokta biçimi isteğe bağlıdır.
- Paneldeki Nüfus sayfasında projeksiyon hesaplanabilir ve sonuç NİP hedef nüfus kutusuna (50 milyona kadar) aktarılabilir; hedef nüfusu elle girmek de mümkündür.
- **Kohort-bileşen projeksiyonu** (`pln3113:kohort_projeksiyonu`): 17 beş yaşlık grup, iki cinsiyet, beşer yıllık adımlar; doğumlar 0-4 yaş grubuna doğumdan 0-4'e yaşama oranıyla aktarılır; beşlik adıma düşmeyen hedef yıllar için ara değer hesaplanır.
- Kohort aracının varsayılan Sx, ASFR ve göç yaş profili kaynak notlarıyla birlikte `core/data/kohort_varsayilan.json` dosyasındadır. Bunlar resmî TÜİK tablosu değil, model yer tutucularıdır (Sx: TÜİK doğumda beklenen yaşam süresine, erkek 75,9 ve kadın 81,3 yıl, ayarlanmış Gompertz-Makeham tablosu; ASFR: toplam doğurganlık hızı 1,51'e ölçeklenmiş desen) ve resmî tablolarla değiştirilmelidir.
- Kohort aracında net göç yıllık oran ya da yıllık kişi sayısı olarak girilir ve yaş profiline göre dağıtılır; çıktılar yaş piramidi tablosu ile bağımlılık oranları, yaşlanma endeksi, medyan yaş, doğum ve net göçü içeren gösterge tablosudur.
- **Ekonomik taban göçü**: nüfus projeksiyonu aracında yeni istihdam, "çalışan başına nüfus" katsayısıyla (varsayılan 2,7 kişi/çalışan) göç eden nüfusa çevrilir ve her yöntemin sonucuna eklenir.
- **Mahalle dağıtımı** (`pln3113:mahalle_dagitimi`): hedef nüfusun mahallelere oransal, planlama bölgesi payına göre ya da kapasite sınırlı (kapasitesi dolan mahallenin fazla payı diğer mahallelere yeniden dağıtılır) biçimde dağıtılması; en büyük kalan yöntemiyle tam sayıya yuvarlama toplamı korur; sonuç anahtar alanla katmana bağlanır.
- **Kırılganlık endeksi** (`pln3113:kirilganlik_endeksi`): göstergeler 1-5 puanlanır; kırılganlığı artıran göstergeler pay, uyum kapasitesini gösterenler paydada yer alır (pay/payda yöntemi). Deprem (K_D), sel ve taşkın (K_Y) ve aşırı sıcak (K_S) için hazır endeksler ile özel endeks (K_O) tanımlanabilir; bileşik endeksin varsayılan ağırlıkları K_D 0,40, K_Y 0,35, K_S 0,25 ve K_O 0,25'tir.
- Kırılganlık aracında kategori değerleri mevcut Türkçe ad eşleştirmesiyle (`norm_tr`) eşleşir; değeri olmayan gösterge 1 (çarpımda etkisiz) puan alır ve bölgenin eksik gösterge sayısına yazılır; nüfus göstergesi yoğunlukla (kişi/ha) puanlanır; sel endeksinde düşük göreli yükseklik ve düşük eğim kırılganlığı artıracak yönde puanlanır.
- Kırılganlık sınıfları Jenks (doğal kırılma), eşit sayılı (quantile), eşit aralıklı ya da geometrik aralıklı olarak ayrılabilir; sonuç anahtar alanla katmana bağlanır ve HTML raporundaki metinler kaçışlanır.

### Düzeltildi
- Space Syntax motoru PlanX 4.23.0 sürümüne güncellendi: NAIN artık NC^1.2/(TD+2) ile hesaplanır ve seçim (choice) yönlü segment uçları üzerinden sayılır, böylece çıkmaz sokak segmentleri seçim değeri almaz. A/B senaryo karşılaştırmasının eşikleri yeni ölçeğe göre yeniden belirlendi (|ΔNACH| 0,077, |ΔNAIN| 0,047, yeni yol NACH 0,734 ve NAIN 0,391).
- Space Syntax yarıçapları yer metresi olarak uygulanır.
- Space Syntax ve NİP nüfus araçları iptal edildiğinde yarım kalmış sonuç yazmaz.
- Ağ analizlerinde NULL, sıfır ya da negatif maliyet değeri uzunlukla değiştirilmez; işlem durur.
- NİP nüfus aracında plan sınırı ya da yol katmanı adalardan farklı bir koordinat sisteminde olduğunda ada katmanının koordinat sistemine dönüştürülür; daha önce bu durumda tüm adalar elenebiliyor ya da yol uzunlukları yanlış birimde hesaplanıyordu.
- NİP nüfus aracında alanlar her zaman elipsoid üzerinde m² olarak ölçülür: proje elipsoidi "Yok" ise koordinat sisteminin elipsoidi, o da yoksa WGS 84 elipsoidi (EPSG:7030) kullanılır.
- Hesaptan çıkarılan adaların sayısı (boş geometri, sıfır alan, plan sınırı dışı) ve fonksiyonu boş adalar uyarı olarak bildirilir. 2SFCA aracında nüfusu boş (NULL) talep noktaları 0 kişi, kapasitesi boş donatılar varsayılan kapasiteyle hesaba girer ve sayıları uyarı olarak verilir.
- Ağ analizleri, erişim havzası ve saha/bina analizi fit (feet) birimli projeksiyonları da reddeder; metre birimli projeksiyon gerekir.
- Plan sınırı verilmeden yasal DOP değerlendirmesi ("yasal sınırı aşıyor") yapılmaz; sınırsız hesap "TAHMİNİ DOP ORANI" olarak etiketlenir. Tahmini yol payı (varsayılan 0,18) parametre olarak değiştirilebilir.
- DOP için %45 değeri panelde hedef olarak değil "yasal tavan" olarak gösterilir.
- Erişim havzası aracında içbükey zarf (concave hull) seçeneği çalışmıyordu, her zaman dışbükey zarfa düşüyordu; artık seçilen zarf üretilir.
- OD matrisi rotaları ters yöndeki kenarlarda doğru yönde çizilir (önceden zikzak çiziyordu).
- Ek-2 bilançosunda spor alanları yeşil alan standardına, adında "ÖZEL" geçen tesisler (ör. özel sağlık) kamu donatı standardına sayılmaz; bu tesisler DOP hesabında da kamu donatısı değil özel tahsis olarak değerlendirilir, bu yüzden ÖZEL tesis içeren planlarda DOP oranı 1.1.6'ya göre düşebilir. Ek-2 değerleri değişmedi; yürürlükteki yönetmelik metniyle karşılaştırarak kullanın.
- Tire'ye özgü sabitler (kırsal nüfus eki, nüfus kıyaslama değerleri, "Tire NİP" adları) koddan çıkarıldı; kırsal nüfus eki ve kıyaslama ön ayarı parametre olarak girilir, Tire yalnızca örnek ön ayar olarak kalır.
- İnteraktif NİP & DOP raporunda katman ve fonksiyon adları HTML'e kaçışlanarak yazılır; panel, raporun plotly, Leaflet ve OpenStreetMap karolarını herkese açık sunuculardan yüklediğini belirtir.

### Değişti
- Panel ve menü adlarında PLN3113 adı kullanılır.
- Panel daraltıldı (en az genişlik yaklaşık 205 piksel; 340 piksel genişlikte hiçbir sayfa yatay kaydırma çubuğu istemez) ve renkler QGIS temasından alınır. QGIS'in varsayılan, Night Mapping ve Blend of Gray temalarında ölçülen metin kontrastı en az 5:1'dir.
- "Üstel" projeksiyon yöntemi kaldırıldı: iki gözlem noktasında geometrik yöntemle aynı sonucu verir.
- Processing araç sayısı 15'ten 19'a çıktı.
- Nüfus, DOP, Ek-2, projeksiyon ve Space Syntax değerleri için sayısal sınamalar eklendi.

## [1.1.6] - 2026-10-28

- Help opens the online guide on geophilo.com instead of a copy bundled in the plugin package; the plugin no longer ships documentation HTML.

## [1.1.5] - 2026-10-27

- Hub listing text rewritten; author Geophilo; university affiliation removed; documentation links use the standard geophilo.com pages (manual.html, guide/); manual HTML no longer ships in the plugin package.

## [1.1.4] - 2026-10-18
### Değişti
- GitHub depo adı ve tüm kaynak bağlantıları paket/klasör adıyla aynı olacak şekilde `YusufEminoglu/pln3113_nip` olarak güncellendi.

## [1.1.3] - 2026-10-18
### Değişti
- Metodoloji kılavuzu genişletildi: modüller ve analitik araçlar adım adım anlatıldı, çıktı sütunları için sözlük eklendi.
- Açıklama, etiketler ve README Türkiye'deki tüm şehir ve bölge planlama stüdyoları için genelleştirildi.

## [1.1.2] - 2026-10-18
### Düzeltildi
- Yürüme izokronlarında lejant ve renk skalası kullanıcının girdiği mesafe aralıklarıyla (örn. 200, 400, 600 m) birebir eşleşir.
- İçbükey gövde (Concave Hull) tek doğrultuda dizilmiş noktalarda bozuk geometri üretmez; büyük poligonlar küçükleri örtmeyecek sırayla çizilir.

## [1.1.1] - 2026-10-18
### Fixed
- Dışarıdan halihazır/CAD katmanı yüklendiğinde Windows GDI tanıtıcı sınırının (10.000 nesne) aşılmasını önleyen çökme koruması (`_load_rules_table_from_layer` benzersiz değer taraması sınırlandırıldı ve sinyal blokajı eklendi).
- Geometrisiz (NoGeometry) özet ve matris tablolarında (`alg_scenario_compare`, `alg_service_areas`, `alg_od_matrix`, `alg_nip_population`) projeksiyonlu CRS yerine boş `QgsCoordinateReferenceSystem()` atanarak katman ekleme anındaki harita kapsam dönüşüm çökmesi engellendi.
- Dock arayüzündeki sürüm rozeti `metadata.txt` dosyasından dinamik okunur hale getirildi (`v1.1.1`).
- Mükerrer katman kaydını önleyen `_safe_add_map_layer` koruması eklendi.

## [1.1.0] - 2026-10-17
### Added
- Kentsel Ağ ve Mekânsal Erişim Analizleri Süiti (PlanX Çekirdeği): Space Syntax (açısal segment NAIN/NACH), Primal Ağ Merkeziliği (Betweenness, Closeness, Straightness), OD Matrisi & Detour Engel Analizi, Hassas Yol Ağı Hizmet Alanları ve İzokronları (Pedshed), 2SFCA/E2SFCA Donatı Yeterliliği, A/B Senaryo Karşılaştırması (Mevcut vs Meri) ve Ön Cephe Servis Noktası Bulucu.
- 7 alt sekmeli gelişmiş Ağ ve Ulaşım Analizleri Dock arayüzü ve otomatik tematik harita sembolojileri.

## [1.0.0] - 2026-10-17
### Added
- İlk resmi sürüm (PLN3113 Şehir Planlama Projesi III Stüdyosu).
- 1/5000 Nazım İmar Planı (NİP) katmanlarında otomatik geometri onarımı ve mükerrer poligon ayıklama (QGIS Processing).
- Mekânsal Planlar Yapım Yönetmeliği (MPYY) Ek-2 donatı standartları uyarınca kişi başına asgari m² analizi ve açık/fazla hesaplaması.
- Dinamik kurallar tablosu: DOP içi / nDOP ve Kamu / Özel tahsis yönetimi.
- Kadastro ve bina bazlı TAKS, KAKS, Ortalama Kat Adedi, Açık Alan Oranı, Spacematrix (FSI, GSI, OSR) ve Yapı Nizamı (A4) metrikleri.
- Kentsel Ağ ve Mekânsal Erişim Analizleri Süiti (PlanX Çekirdeği): Space Syntax (açısal segment NAIN/NACH), Primal Ağ Merkeziliği (Betweenness, Closeness, Straightness), OD Matrisi & Detour Engel Analizi, Hassas Yol Ağı Hizmet Alanları ve İzokronları (Pedshed), 2SFCA/E2SFCA Donatı Yeterliliği, A/B Senaryo Karşılaştırması (Mevcut vs Meri) ve Ön Cephe Servis Noktası Bulucu.
- 1-tıkla otomatik tematik harita katmanları ve görsel stil motoru.
- Kapsamlı HTML formatında teorik metodoloji rehberi (`teorik_rehber.html`).
- God of War temalı stüdyo koordinatör avatarı ve modern ŞBP arayüz teması.

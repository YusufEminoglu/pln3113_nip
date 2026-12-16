# -*- coding: utf-8 -*-
"""QGIS testleri: hizmet alanı yöntem 3, ağ ızgarası (Valhalla yöntemi), core/hizmet_alani.py.

Basit bir ızgara yol ağında (200 m aralıklı akslar):
- poligon erişilen sokak noktalarını örter; yola 50 m'den uzak blok içini örtmez;
- bant alanları artar ve bantlar iç içedir;
- hiçbir yerde ağdan eşik kadar yürünüp 50 m (erişim payı) daha gidilenden fazlası yoktur;
- ölçek (katman birimi != metre) sonucu değiştirmez;
- İrdeleme birleşik katmanında halkalar çakışmaz (halka alanları toplamı = birleşim);
- süre: 1 km x 1 km plan, 800 m eşik, bir saniyenin altında.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_hizmet_izgara_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

import numpy as np  # noqa: E402
from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _akslar(adim=200.0, n=3, olcek=1.0):
    """n x n blok, ``adim`` metre aralıklı yatay ve dikey akslar (katman birimi: metre x olcek)."""
    uz = adim * n
    ek = [adim * i for i in range(n + 1)]
    cizgiler = [np.array([[0.0, y * olcek], [uz * olcek, y * olcek]]) for y in ek]
    cizgiler += [np.array([[x * olcek, 0.0], [x * olcek, uz * olcek]]) for x in ek]
    return cizgiler


def _nokta(x, y):
    return QgsGeometry.fromPointXY(QgsPointXY(x, y))


def test_izgara_ozellikleri():
    from pln3113_nip.core.hizmet_alani import ERISIM_M, HUCRE_M, YayaGrafi

    print("Ağ ızgarası: 3 x 3 blok, 200 m aralıklı akslar, kaynak (100, 0)")
    ag = YayaGrafi(_akslar())
    er, uzak = ag.baglan([(100.0, 0.0)])
    bantlar = [200.0, 400.0, 600.0]
    h = ag.hizmet_alani(er, bantlar, [(100.0, 0.0)], yontem=3)
    g = {b: h[b].geometri for b in bantlar}
    _ok("üç bantta da poligon var, alan ve pedshed hesaplanır", not uzak and all(
        g[b] is not None and h[b].alan_m2 > 0 and h[b].pedshed > 0 for b in bantlar),
        str([round(h[b].alan_m2) for b in bantlar]))
    # ağ mesafesi 250 m (100 + 150 yukarı): 400 m bandında; 700 m uzaktaki köşe 400'de yok
    _ok("erişilen sokak noktaları poligonda (400 m bandı): (0, 150) ağ mesafesi 250, (300, 0) mesafesi 200",
        g[400.0].contains(_nokta(0.0, 150.0)) and g[400.0].contains(_nokta(300.0, 0.0)))
    _ok("ağ mesafesi eşiği aşan sokak noktası dışarıda: (600, 600) ağ mesafesi 1100",
        not g[600.0].contains(_nokta(600.0, 600.0)) and not g[400.0].contains(_nokta(600.0, 0.0)))
    blok = _nokta(100.0, 100.0)
    _ok(f"blok ortası yola 100 m (> {ERISIM_M:g} m erişim payı): poligon dışı (600 m bandında bile)",
        not g[600.0].contains(blok))
    _ok("blok kenarı (yola 30 m içeride) dahil: (100, 30) 200 m bandında",
        g[200.0].contains(_nokta(100.0, 30.0)))
    a = [h[b].alan_m2 for b in bantlar]
    _ok("bant alanları artar", a[0] < a[1] < a[2], str([round(x) for x in a]))
    tasan = max(g[200.0].difference(g[400.0]).area(), g[400.0].difference(g[600.0]).area())
    _ok("bantlar iç içe (küçük bant büyüğün içinde; sadeleştirme payı)", tasan < 0.01 * a[1], f"{tasan:.1f} m²")
    # ağdan en fazla (eşik + erişim payı + yarım hücre) uzakta
    for b in bantlar:
        tampon = ag.hizmet_alani(er, [b], [(100.0, 0.0)], yontem=0, tampon_m=ERISIM_M + HUCRE_M)[b].geometri
        disarda = g[b].difference(tampon).area()
        _ok(f"{b:g} m: alan, erişilen yol parçalarının 50 m (+ hücre) tamponunu aşmaz", disarda < 1.0,
            f"{disarda:.2f} m²")
    # bu bandın alanı, erişilen sokak boyunun 2 x 50 m şeridinden azdır (50 m payı ağ mesafesinden de yer)
    ust = h[400.0].yol_uzunlugu_m * 2 * ERISIM_M + np.pi * ERISIM_M ** 2
    _ok("alan üst sınırı: yol uzunluğu x 100 m şerit", h[400.0].alan_m2 <= ust, f"{h[400.0].alan_m2:.0f} <= {ust:.0f}")


def test_olcek_ve_donatisiz():
    from pln3113_nip.core.hizmet_alani import YayaGrafi, havza_geometrisi

    print("Ölçek ve kenar durumları")
    ag1 = YayaGrafi(_akslar(), olcek=1.0)
    ag2 = YayaGrafi(_akslar(olcek=2.0), olcek=2.0)
    h1 = ag1.hizmet_alani(ag1.baglan([(100.0, 0.0)])[0], [400.0], [(100.0, 0.0)], yontem=3)[400.0]
    # ikinci ağda katman birimi 0,5 m: ağ koordinatları 2 ile çarpılmış, (100, 0) noktası (200, 0) olmalı
    h2 = ag2.hizmet_alani(ag2.baglan([(200.0, 0.0)])[0], [400.0], [(200.0, 0.0)], yontem=3)[400.0]
    oran = h2.alan_m2 / h1.alan_m2
    _ok("katman birimi metre değilse (olcek 2) alan m² olarak aynı (±%2)", abs(oran - 1.0) < 0.02, f"oran {oran:.4f}")
    _ok("ızgara verilmeden yöntem 3: yol tamponuna döner (poligon üretir)",
        havza_geometrisi([QgsGeometry.fromPolylineXY([QgsPointXY(0, 0), QgsPointXY(100, 0)])], [], 100.0, 1.0, 3)
        is not None)
    _ok("parça yoksa None", havza_geometrisi([], [], 100.0, 1.0, 3) is None)
    # kısa eşik: ağdan erişim payı kadar çıkan şerit, uzun üçgen yok
    ag = YayaGrafi(_akslar())
    er, _ = ag.baglan([(100.0, 0.0)])
    kucuk = ag.hizmet_alani(er, [30.0], [(100.0, 0.0)], yontem=3)[30.0]
    _ok("30 m eşik: küçük ve yalnız kaynak çevresinde (alan < 3000 m²)", 0 < kucuk.alan_m2 < 3000.0,
        f"{kucuk.alan_m2:.0f} m²")


def test_yontem_adi_ve_varsayilan():
    from pln3113_nip.core import erisim as er
    from pln3113_nip.core import hizmet_alani as ha
    from pln3113_nip.core import irdeleme as ir

    print("Yöntem listesi ve varsayılanlar")
    _ok("YONTEMLER 0-3, dördüncüsü ağ ızgarası", [k for k, _a in ha.YONTEMLER] == [0, 1, 2, 3]
        and ha.yontem_adi(3).startswith("Ağ ızgarası"))
    _ok("İrdeleme ve Plan Çiz varsayılanı 3", ir.VARSAYILAN_AYARLAR["hizmet_alani_yontemi"] == 3
        and er.VARSAYILAN_HIZMET_YONTEMI == 3 and ha.VARSAYILAN_YONTEM == 3)


def test_irdeleme_halkalar(tmpdir):
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.tests.test_irdeleme_ag_qgis import _grid_plani

    print("İrdeleme birleşik katmanı (yöntem 3): halkalar çakışmaz")
    _grid_plani(tmpdir, "izgara_halka")
    y = ir.calistir("yesil", ayarlar={"hizmet_alani_yontemi": 3})
    birlesik = next(k for k in y.katmanlar if "hizmet alanı (birleşik)" in k.name())
    halkalar = sorted(((f["mesafe_m"], f.geometry(), f["kumulatif_ha"]) for f in birlesik.getFeatures()),
                      key=lambda s: s[0])
    toplam = sum(g.area() for _b, g, _k in halkalar)
    birlesim = QgsGeometry.unaryUnion([g for _b, g, _k in halkalar])
    _ok("birden çok halka; halka alanları toplamı = birleşim alanı (çakışma yok)",
        len(halkalar) >= 2 and abs(toplam - birlesim.area()) < 1e-6 * max(1.0, toplam), f"{toplam:.1f} {birlesim.area():.1f}")
    _ok("kümülatif alan (ha) bant bant artar ve son değer halka toplamıdır",
        all(halkalar[i][2] <= halkalar[i + 1][2] for i in range(len(halkalar) - 1))
        and abs(halkalar[-1][2] - toplam / 1e4) < 2e-3, str([k for _b, _g, k in halkalar]))
    per = next(k for k in y.katmanlar if "(donatı başına)" in k.name())
    _ok("donatı başına katmanda her bant ayrı nesne, pedshed dolu",
        per.featureCount() >= 3 and all(f["pedshed"] is not None and f["pedshed"] > 0 for f in per.getFeatures()))


def _park(x0, y0, x1, y1):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(x0, y0), QgsPointXY(x1, y0), QgsPointXY(x1, y1),
                                       QgsPointXY(x0, y1), QgsPointXY(x0, y0)]])


def test_cephe_girisleri_ve_ilk_bant():
    """Esri kuralı: bantlar tesis geometrisinin çevresinde adım adım büyür (yola bakan bütün cephe başlangıç)."""
    from pln3113_nip.core.on_cephe import GIRIS_ADIMI_M, cephe_girisleri, giris_erisimi, on_cephe_bul
    from pln3113_nip.core.hizmet_alani import YayaGrafi

    print("Cephe girişleri: 200 m blok, park blokta 20 m içeride (220..380 x 20..180)")
    ag = YayaGrafi(_akslar())
    park = _park(220, 20, 380, 180)
    klasik = on_cephe_bul([park], ag.index).noktalar[0]
    gl = cephe_girisleri(park, ag.index)
    _ok("köşe/cephe parkı: giriş sayısı >= 2 ve ilki klasik ön cephe noktası", len(gl) >= 2
        and gl[0].nokta == klasik.nokta and gl[0].kenar == klasik.kenar, str(len(gl)))
    sinir = QgsGeometry(park.constGet().boundary())
    _ok("her giriş park sınırı üzerinde ve yola <= 100 m", all(
        sinir.distance(_nokta(*g.nokta)) < 1e-6 and g.mesafe <= 100.0 for g in gl))
    _ok("dört yüzün de girişi var (dört ayrı yol kenarı)", len({g.kenar for g in gl}) >= 4, str(len({g.kenar for g in gl})))
    _ok("adım 0: yalnız klasik nokta (eski davranış)", len(cephe_girisleri(park, ag.index, adim_m=0)) == 1)
    yok = cephe_girisleri(_park(2000, 2000, 2100, 2100), ag.index)
    _ok("yola 100 m'den uzak tesis: giriş yok (ağ dışı)", yok == [])

    orta = [(300.0, 0.0), (400.0, 100.0), (300.0, 200.0), (200.0, 100.0)]      # dört yüzün karşısındaki sokak noktaları
    hedef = [ag.baglan([p])[0][0][0] for p in orta]
    m_cok = ag.mesafeler([giris_erisimi(gl)], hedef)[0]
    m_tek = ag.mesafeler([klasik.erisim()], hedef)[0]
    _ok("dört yüzün orta sokak noktasına maliyet <= adım + bağlanma (20 + 20 m)",
        bool((m_cok <= GIRIS_ADIMI_M + 20.0 + 1e-6).all()), str([round(float(x), 1) for x in m_cok]))
    _ok("tek ön cephe noktasında en az iki yüze 40 m'den uzak (eski davranış: bantlar bir köşeden başlıyordu)",
        int((m_tek > 40.0 + 1e-6).sum()) >= 2, str([round(float(x), 1) for x in m_tek]))
    h = ag.hizmet_alani([giris_erisimi(gl)], [60.0], [g.nokta for g in gl], yontem=3, tesis_geom=[park])[60.0]
    h1 = ag.hizmet_alani([klasik.erisim()], [60.0], [klasik.nokta], yontem=3, tesis_geom=[park])[60.0]
    ic = [h.geometri.contains(_nokta(*p)) for p in orta]
    ic1 = [h1.geometri.contains(_nokta(*p)) for p in orta]
    _ok("60 m ilk bant parkı dört yüzünden de sarar (orta sokak noktaları içeride), tek noktada değil",
        all(ic) and sum(ic1) < 4, f"{ic} / {ic1}")
    _ok("park poligonu ilk bandın içinde (Esri) ve pedshed dairesi poligon tamponu",
        h.geometri.contains(park.pointOnSurface()) and h.daire_m2 > park.buffer(60.0, 64).area() * 0.99, f"{h.daire_m2:.0f}")
    _ok("yoldan taşma payı ayarlanır: 10 m taşma 50 m taşmadan dar",
        ag.hizmet_alani([giris_erisimi(gl)], [200.0], None, yontem=3, erisim_m=10.0)[200.0].alan_m2
        < ag.hizmet_alani([giris_erisimi(gl)], [200.0], None, yontem=3, erisim_m=50.0)[200.0].alan_m2)


def test_bolgeler_cakismaz():
    from pln3113_nip.core.on_cephe import cephe_girisleri, giris_erisimi
    from pln3113_nip.core.hizmet_alani import YayaGrafi

    print("En yakın donatı bölgeleri: iki park, çakışma yok, birleşimi örter")
    ag = YayaGrafi(_akslar())
    a, b = _park(20, 20, 180, 180), _park(420, 420, 580, 580)
    er = [giris_erisimi(cephe_girisleri(g, ag.index)) for g in (a, b)]
    u = ag.hizmet_alani(er, [500.0], None, yontem=3, tesis_geom=[a, b])[500.0].geometri
    r = ag.bolgeler(er, 500.0)
    parcalar = [QgsGeometry.unaryUnion([u.intersection(r[k]), (a, b)[k]]) for k in (0, 1)]    # bölge x alan, tesis kendi parçasında
    ortak = parcalar[0].intersection(parcalar[1]).area()
    toplam = sum(p.area() for p in parcalar)
    _ok("iki bölge de var; parçalar çakışmaz (< 1 m²)", set(r) == {0, 1} and ortak < 1.0, f"{ortak:.3f}")
    _ok("parçaların toplamı birleşik alanı örter (fark < %0,1)", abs(toplam - u.area()) < 1e-3 * u.area(),
        f"{toplam:.1f} / {u.area():.1f}")
    _ok("her park kendi bölgesinde: A (0, 100) sokak noktası A'nın, B (600, 500) B'nin", r[0].contains(_nokta(0.0, 100.0))
        and r[1].contains(_nokta(600.0, 500.0)))
    _ok("iki parkın ortasındaki (400, 200) kavşak (eşit uzaklık) iki bölgenin birleşiminde: bölge boşluğu yok",
        QgsGeometry.unaryUnion([r[0], r[1]]).contains(_nokta(400.0, 200.0)))


def _iki_park_plani(tmpdir, ad="iki_park"):
    """_grid_plani gibi 3 x 3 blok; (0, 1) ve (2, 1) blokları park, ortadaki (1, 1) ve ötekiler konut."""
    from pln3113_nip.tests.test_irdeleme_qgis import ORTA, PARK, _plan
    yollar = [([(0, y), (600, y)], "İKİNCİ DERECE YOL", "2DereceYol") for y in (0, 200, 400, 600)]
    yollar += [([(x, 0), (x, 600)], "İKİNCİ DERECE YOL", "2DereceYol") for x in (0, 200, 400, 600)]
    kutular, atama = {}, []
    for i in range(3):
        for j in range(3):
            bad = f"B{i}{j}"
            kutular[bad] = (20 + 200 * i, 20 + 200 * j, 180 + 200 * i, 180 + 200 * j)
            atama.append((bad, PARK, None) if (i, j) in ((0, 1), (2, 1)) else (bad, ORTA, {"YogunlukDeger": 200.0}))
    return _plan(tmpdir, ad, yollar, kutular, atama)


def test_irdeleme_bolunmus_ve_disk(tmpdir):
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils

    from pln3113_nip.core import irdeleme as ir

    print("İrdeleme: donatı başına katman bölünmüş (çakışmaz), birleşik katmanda halka ve disk stilleri, giriş sayıları")
    _iki_park_plani(tmpdir)
    c = ir._Baglam(QgsProject.instance(), ir._ayarlari_birlestir(None))
    c.hazirla()
    _ = c.ag
    _ok("konut adası tek ön cephe noktası; donatı adası iki ve daha çok giriş (ilki klasik)",
        all(len(k.girisler) == 1 and len(k.erisim) == 1 for k in c.konutlar)
        and len(c.tesisler) == 2 and all(len(t.girisler) >= 2 and t.girisler[0] is t.on_cephe and len(t.erisim) == len(t.girisler)
                                          for t in c.tesisler),
        str([len(t.girisler) for t in c.tesisler]))
    c1 = ir._Baglam(QgsProject.instance(), ir._ayarlari_birlestir({"cephe_giris_adimi_m": 0}))
    c1.hazirla()
    _ = c1.ag
    _ok("cephe_giris_adimi_m = 0: donatı da tek giriş (eski davranışa dönüş)", all(len(t.erisim) == 1 for t in c1.tesisler))

    y = ir.calistir("yesil")
    birlesik = next(k for k in y.katmanlar if "(birleşik)" in k.name())
    per = next(k for k in y.katmanlar if "(donatı başına)" in k.name())
    cember = next(k for k in y.katmanlar if "MPYY etki çapı" in k.name())
    bantlar = sorted({f["mesafe_m"] for f in per.getFeatures()})
    # 1.26: etki çapı donatının tek noktalı (klasik) ön cephesinden tam dairedir (alan π r², merkez ön cephe)
    _ok("donatı başına: 2 park x bantlar nesne; etki çapı katmanı 'daire' adlı, ön cepheden tam daire",
        per.featureCount() == 2 * len(bantlar) and "(daire)" in cember.name()
        and all(abs(f.geometry().area() - 3.14159265 * f["yaricap_m"] ** 2) < 0.002 * 3.14159265 * f["yaricap_m"] ** 2
                for f in cember.getFeatures())
        and sorted((round(f.geometry().boundingBox().center().x(), 1), round(f.geometry().boundingBox().center().y(), 1))
                   for f in cember.getFeatures())
        == sorted((round(t.on_cephe.nokta[0], 1), round(t.on_cephe.nokta[1], 1)) for t in c.tesisler),
        f"{per.featureCount()} {len(bantlar)}")
    halkalar = {f["mesafe_m"]: f.geometry() for f in birlesik.getFeatures()}
    disk, onceki = {}, None
    for b in sorted(halkalar):
        disk[b] = halkalar[b] if onceki is None else QgsGeometry.unaryUnion([halkalar[b], onceki])
        onceki = disk[b]
    for b in bantlar:
        parca = [f.geometry() for f in per.getFeatures() if f["mesafe_m"] == b]
        ortak = parca[0].intersection(parca[1]).area() if len(parca) == 2 else -1.0
        toplam = sum(g.area() for g in parca)
        _ok(f"{b:g} m: iki parkın parçaları çakışmaz ve toplamı birleşik diski örter",
            len(parca) == 2 and ortak < 1.0 and abs(toplam - disk[b].area()) < 2e-3 * disk[b].area(),
            f"ortak {ortak:.2f} m², parçalar {toplam:.0f} / disk {disk[b].area():.0f}")
    f0 = min(birlesik.getFeatures(), key=lambda f: f["mesafe_m"]).geometry()
    stiller = birlesik.styleManager().styles()
    _ok("birleşik katmanda adlı stiller: Halka (bant) ve Disk (kümülatif)", set(stiller) == {"Halka (bant)", "Disk (kümülatif)"},
        str(stiller))
    QgsProject.instance().addMapLayer(birlesik, False)
    try:
        ctx = QgsExpressionContext()
        for sc in QgsExpressionContextUtils.globalProjectLayerScopes(birlesik):
            ctx.appendScope(sc)
        sonuncu = None
        artti = True
        for f in sorted(birlesik.getFeatures(), key=lambda f: f["mesafe_m"]):
            ctx.setFeature(f)
            g = QgsExpression(ir._DISK_IFADESI).evaluate(ctx)
            alan = g.area() if isinstance(g, QgsGeometry) else -1.0
            artti = (artti and alan > 0 and abs(alan - disk[f["mesafe_m"]].area()) < 1e-6 * max(1.0, alan)
                     and (sonuncu is None or alan > sonuncu))
            sonuncu = alan
        _ok("Disk stilinin geometri ifadesi kümülatif: her bantta iç halkalar dahil, alanlar artar", artti)
    finally:
        QgsProject.instance().removeMapLayer(birlesik.id())
    parklar = [t.geom for t in c.tesisler]
    _ok("ilk bant halkası iki parkın poligonunu da içerir (Esri: tesis ilk bandın içinde)",
        all(f0.contains(p.pointOnSurface()) for p in parklar))


def test_sure():
    from pln3113_nip.core.hizmet_alani import YayaGrafi

    print("Süre: 1 km x 1 km plan, 100 m aralıklı akslar, 800 m eşik")
    ag = YayaGrafi(_akslar(adim=100.0, n=10))
    er, _ = ag.baglan([(500.0, 500.0)])
    ag.hizmet_alani(er, [400.0, 800.0], [(500.0, 500.0)], yontem=3)     # ısınma
    t0 = time.perf_counter()
    h = ag.hizmet_alani(er, [400.0, 800.0], [(500.0, 500.0)], yontem=3)
    dt = time.perf_counter() - t0
    _ok("iki bant 1 s altında", dt < 1.0 and h[800.0].alan_m2 > h[400.0].alan_m2 > 0, f"{dt:.2f} s")


def run_all(tmpdir):
    test_izgara_ozellikleri()
    test_olcek_ve_donatisiz()
    test_yontem_adi_ve_varsayilan()
    test_irdeleme_halkalar(tmpdir)
    test_cephe_girisleri_ve_ilk_bant()
    test_bolgeler_cakismaz()
    test_irdeleme_bolunmus_ve_disk(tmpdir)
    test_sure()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-izg-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-izg-")
    try:
        return run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

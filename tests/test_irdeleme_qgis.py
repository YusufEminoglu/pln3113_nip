# -*- coding: utf-8 -*-
"""QGIS değer testleri: İrdeleme motoru (core/irdeleme.py).

El hesabı planı (birleşik şema, test_erisim_qgis ile aynı, koordinatlar X0, Y0'a göre, adalar 100 x 100 m):
- S1: y = 0, x 0..1200 (ikinci derece); x = 600'de güneye çıkmaz yol; S2: y = 500, x 0..250; S2 yalnız
  x = 250'deki otoyolla S1'e bağlı (otoyol yürünmez). Konut K1 x 0..100 (200 kişi/ha), K2 x 700..800
  (300 kişi/ha), K3 x 50..150, y 510..610 (100 kişi/ha); park P x 300..400; eğitim E x 1100..1200;
  ticaret T x 400..500 (hepsi y 10..110).
- Brüt yapı alanı çarpanı 5/3: nüfus K1 333,3, K2 500, K3 166,7. Konut adası tek ön cephe servis noktası alır (aksa 10 m;
  core/on_cephe.py); donatı ve ticaret adası yola bakan bütün cephe girişlerinden (20 m aralık) başlar, mesafe girişlerin
  en yakınıyla ölçülür: K1 -> park 270 m, K2 -> park 370 m, K2 -> eğitim 370 m, K1 -> ticaret 370 m, K2 -> ticaret 270 m,
  K3 hiçbirine (otoyol yürünmez). (Tek ön cephe noktasında 320 / 420 / 420 / 420 / 320 m idi.) (v1.22'ye kadar konut iç noktadan
  yürüdüğü için 310 / 410 m çıkardı; sınıflar ve payların hiçbiri değişmedi.)
- Ulaşım ağı (otoyol dahil): 2.150 m; kavşak (derece >= 3) 2; çıkmaz uç 4; tek bileşen; kavşaklar arası tek zincir 350 m.
- Park 800 m: K1 ve K2 erişir (5/6), park arzı 10.000 m² / 10 = 1.000 kişi, A = 1.000 / 833,3 = 1,2 (W ne olursa).
- Yalıtılmış çift: konut 100 x 100 (200 kişi/ha) ve park 50 x 50: brüt 12.500 m², nüfus 250, arz 2.500 / 10 = 250, A = 1.
- Afet planı (_afet_plani): tek yol y = 0, x 0..1000; konut K1 x 0..100 ve K2 x 800..900 (200 kişi/ha), afet toplanma
  alanı A x 150..250 ("AFET TOPLANMA ALANI", serbest metin), park P x 600..700 (hepsi y 10..110). Yerel donatı yalnız
  park (1 ha; toplanma alanı Ek-2 donatısı değildir): brüt 1,5 ha, nüfus 300 + 300. Mesafe (konut ön cephesi 10 m +
  yol + girişin yola 10 m'si): K1 -> A 10 + 100 + 10 = 120 m, K2 -> A 10 + 600 + 10 = 620 m (500 m eşiği dışında),
  K2 -> P 10 + 150 + 10 = 170 m, K1 -> P 570 m. Parklar sayılmazsa (yalnız ayrılmış alan): erişen nüfus %50,
  erişemeyen 1 / 2, K1 kişi başı 10.000 / 300 = 33,33 m², kapasite 10.000 / 1,5 = 6.667 kişi, paylaşımlı yük
  300 / 6.667 = 0,045. Varsayılan (park da toplanma, 1.26): K2 parka erişir: %100, iki alan, her biri 33,33 m²/kişi.
  Kişi başı ölçüt 40 m²: kapasite 250, yük 300 / 250 = 1,2 (aşırı yüklü), K1 "Alan yetersiz" (33,3 < 40).
  Barınma: P 1 ha < 10 ha eşiği -> barınma alanı yok (bulgu). Eşik 0,5 ha: P barınma; kapasite 10.000 / 45 = 222,2
  kişi, karşılama 222,2 / 600 = %37,0; ağ mesafesi K1 570, K2 170 m, nüfus ağırlıklı ortalama 370, en büyük 570;
  en yakına atanan 600, yük 2,7. 30 m²/kişi: 333 kişi (%55,6). A lojistik merkezi olursa toplanma sayılmaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_irdeleme_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsFeedback, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
PARK = "PARK VE YEŞİL ALAN"
EGITIM = "EĞİTİM ALANI"
TICARET = "TİCARET ALANI"
OTOYOL_FONK = "ERİŞME KONTROLLÜ KARAYOLU (OTOYOL)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _cizgi(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _kare(x1, y1, x2, y2):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in
                                       ((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))]])


def _yakin(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


def _plan(tmpdir, ad, yollar, kutular, atama):
    """Birleşik plan: ``yollar`` [(noktalar, fonksiyon, YolTip)], ``kutular`` {ad: (x1, y1, x2, y2)},
    ``atama`` [(ad, fonksiyon, ek_nitelik)]. Dönüş (alan, cizgi, {ad: fid})."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver

    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, crs="EPSG:5253", schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    ca = cizgi.fields()
    cizgi.startEditing()
    for pts, fonk, tip in yollar:
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(
            cizgi, _cizgi(pts), {ca.indexOf("fonksiyon"): fonk, ca.indexOf("YolTip"): tip}))
    cizgi.commitChanges()
    alan.startEditing()
    for _ad, kutu in kutular.items():
        alan.addFeature(QgsVectorLayerUtils.createFeature(alan, _kare(*kutu), {}))
    alan.commitChanges()
    fid = {}
    for f in alan.getFeatures():
        m = f.geometry().centroid().asPoint()
        for ad_, kutu in kutular.items():
            if abs(m.x() - X0 - (kutu[0] + kutu[2]) / 2) < 1 and abs(m.y() - Y0 - (kutu[1] + kutu[3]) / 2) < 1:
                fid[ad_] = f.id()
    for ad_, fonk, ek in atama:
        adalara_fonksiyon_ver(fonk, project, hedefler=[(alan, [fid[ad_]])], ek_nitelik=ek)
    return alan, cizgi, fid


def _el_plani(tmpdir, ad="el"):
    yollar = [([(0, 0), (1200, 0)], "İKİNCİ DERECE YOL", "2DereceYol"),
              ([(600, 0), (600, -200)], "İKİNCİ DERECE YOL", "2DereceYol"),
              ([(0, 500), (250, 500)], "İKİNCİ DERECE YOL", "2DereceYol"),
              ([(250, 0), (250, 500)], OTOYOL_FONK, "ErismeKontrolluKarayoluOtoyol")]
    kutular = {"K1": (0, 10, 100, 110), "K2": (700, 10, 800, 110), "K3": (50, 510, 150, 610),
               "P": (300, 10, 400, 110), "E": (1100, 10, 1200, 110), "T": (400, 10, 500, 110)}
    atama = [("K1", ORTA, {"YogunlukDeger": 200.0}), ("K2", ORTA, {"YogunlukDeger": 300.0}),
             ("K3", ORTA, {"YogunlukDeger": 100.0}), ("P", PARK, None), ("E", EGITIM, None), ("T", TICARET, None)]
    return _plan(tmpdir, ad, yollar, kutular, atama)


def _yalitilmis_plan(tmpdir):
    yollar = [([(0, 0), (400, 0)], "İKİNCİ DERECE YOL", "2DereceYol")]
    kutular = {"K": (0, 10, 100, 110), "P": (150, 10, 200, 60)}
    atama = [("K", ORTA, {"YogunlukDeger": 200.0}), ("P", PARK, None)]
    return _plan(tmpdir, "cift", yollar, kutular, atama)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull())


def _ozet(s):
    return dict(s.ozet)


def _katman(s, parca):
    return next((k for k in s.katmanlar if parca in k.name()), None)


def _degerler(katman, alan):
    return [f[alan] for f in katman.getFeatures()]


def _satir(katman, **ara):
    """Alan değerleri eşleşen ilk nesne."""
    for f in katman.getFeatures():
        if all(f[k] == v for k, v in ara.items()):
            return f
    return None


def test_hazir_degil(tmpdir):
    from pln3113_nip.core import irdeleme as ir

    print("Plan hazır mı: boş proje")
    QgsProject.instance().clear()
    ok, neden = ir.plan_hazir_mi()
    _ok("boş projede hazır değil, neden Türkçe", not ok and "Plan veritabanı açık değil" in neden, neden)
    try:
        ir.calistir("konut")
        _ok("boş projede calistir IrdelemeHatasi", False, "hata yok")
    except ir.IrdelemeHatasi as e:
        _ok("boş projede calistir IrdelemeHatasi", "Plan veritabanı açık değil" in str(e), str(e))
    try:
        ir.tumunu_calistir()
        _ok("boş projede tumunu_calistir IrdelemeHatasi", False)
    except ir.IrdelemeHatasi:
        _ok("boş projede tumunu_calistir IrdelemeHatasi", True)
    # yalnız ada katmanı olan, Yolorta'sız (aksız) plan
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    gpkg = os.path.join(tmpdir, "aksiz.gpkg")
    create_nip_workspace(gpkg, crs="EPSG:5253", schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=QgsProject.instance())
    ok, neden = ir.plan_hazir_mi()
    _ok("aksı olmayan planda hazır değil, 'yol aksı' denir", not ok and "yol aksı" in neden, neden)
    QgsProject.instance().clear()
    del nb


def test_el_hesabi(tmpdir):
    import time

    from pln3113_nip.core import irdeleme as ir

    print("El hesabı planı: her irdeleme, anahtar sayılar")
    alan, cizgi, fid = _el_plani(tmpdir)
    ok, neden = ir.plan_hazir_mi()
    _ok("plan hazır", ok, neden)
    _ok("IRDELEMELER: on dört kod (ada künyesi Konut grubunda), grup adları", [k for k, *_ in ir.IRDELEMELER] ==
        ["ulasim", "merkezilik", "yesil", "sosyal", "e2sfca", "yesil_kisibasi", "izokron", "od", "afet", "konut",
         "ada_kunyesi", "okul_kapasite", "ticaret", "birim_ek2"]
        and {g for *_, g in ir.IRDELEMELER} == {"Ağ", "Erişim", "Konut", "İlişkiler"})
    esik = {"e2sfca_esik_m": {"acik_yesil": 800.0}}

    # --- ulaşım -----------------------------------------------------------
    t0 = time.perf_counter()
    u = ir.calistir("ulasim")
    sure = time.perf_counter() - t0
    oz = _ozet(u)
    _ok("ulaşım: katmanlar (noktalar, NACH/NAIN, ağ), adlar 'İrdeleme · ' ile", len(u.katmanlar) == 3
        and all(k.name().startswith("İrdeleme · ") and k.featureCount() > 0 for k in u.katmanlar),
        ", ".join(k.name() for k in u.katmanlar))
    ag = _katman(u, "Yol ağı")
    _ok("ağ: 2.150 m aks, yol tipine göre kategorili",
        _yakin(sum(_degerler(ag, "uzunluk_m")), 2150.0, 0.5) and ag.renderer().classAttribute() == "yol_tipi"
        and {c.value() for c in ag.renderer().categories()} == {"2DereceYol", "ErismeKontrolluKarayoluOtoyol"},
        f"{sum(_degerler(ag, 'uzunluk_m')):.1f} m")
    _ok("kavşak 2, çıkmaz 4 (sınır yok: hepsi çıkmaz), tek bileşen, kavşaklar arası aks 350 m",
        oz["Kavşak sayısı (derece ≥ 3)"] == "2" and oz["Çıkmaz uç sayısı"] == "4"
        and oz["Ağ bileşeni sayısı"] == "1" and oz["Ortalama ada kenarı (kavşaklar arası aks)"] == "350 m",
        str({k: oz[k] for k in ("Kavşak sayısı (derece ≥ 3)", "Çıkmaz uç sayısı", "Ağ bileşeni sayısı")}))
    _ok("sınır yoksa uyarı; kopuk parça yok", any("PlanSiniri" in w for w in u.uyarilar)
        and _katman(u, "Kopuk") is None, str(u.uyarilar))
    nach = _katman(u, "NACH")
    stiller = set(nach.styleManager().styles())
    _ok("NACH/NAIN: n ve 800 m yarıçaplı dört adlı stil, değerler sonlu ve >= 0",
        stiller == {"NACH (n)", "NAIN (n)", "NACH (800 m)", "NAIN (800 m)"}
        and all(v is not None and 0 <= v < 100 for a in ("NACH_n", "NAIN_n", "NACH_800", "NAIN_800")
                for v in _degerler(nach, a)), str(stiller))
    _ok("ulaşım tablosu: yol tipi başına bir satır; küçük plan < 2 s", len(u.tablo) == 2 and sure < 2.0,
        f"{sure:.2f} s")

    # --- yeşil ------------------------------------------------------------
    y = ir.calistir("yesil", ayarlar=esik)
    oz = _ozet(y)
    ada = _katman(y, "Konut adaları")
    erisim = {f["ada_no"] or f.id(): f["erisim"] for f in ada.getFeatures()}
    _ok("yeşil 800 m: erişen nüfus %83,3, erişemeyen 167 (K3), 1 / 3 ada",
        oz["Erişen nüfus payı"] == "%83,3" and oz["Erişemeyen nüfus"] == "167" and oz["Erişemeyen konut adası"] == "1 / 3",
        str(oz))
    _ok("yeşil: iki konut erişir, K3 erişemez (otoyol yürünmez); hizmet alanı katmanı park için bir poligon",
        sorted(erisim.values()) == ["Erişemez", "Erişir", "Erişir"]
        and _katman(y, "hizmet alanı (birleşik)").featureCount() == 3
        and _katman(y, "hizmet alanı (donatı başına)").featureCount() == 3 and _katman(y, "MPYY etki çapı").featureCount() == 1,
        str(erisim))
    _ok("yeşil: tablo ve MPYY md. 12 varsayılan 500 m (ayar verilmeyince)",
        len(y.tablo) == 3 and ir.calistir("yesil").ozet[2][1] == "500 m")

    # --- sosyal -----------------------------------------------------------
    so = ir.calistir("sosyal")
    oz = _ozet(so)
    dayanak = so.tablo_basliklari.index("Mesafe dayanağı")
    _ok("sosyal: tabloda mesafe dayanağı sütunu; sosyal-kültürel satırı varsayım, ötekiler MPYY md. 12",
        so.tablo_basliklari[-1] == "Mesafe dayanağı"
        and next(r for r in so.tablo if r[0].startswith("Sosyal"))[dayanak].startswith("Varsayım: mevzuatta mesafe yok")
        and next(r for r in so.tablo if r[0].startswith("Eğitim"))[dayanak] == "MPYY md. 12",
        str([r[dayanak] for r in so.tablo]))
    _ok("kademesi belirsiz eğitim: erişim sonuçlarında hangi mesafeyle denetlendiği yazılı (ön kontrol, tekil)",
        all(sum("1 eğitim adasının alt türü" in u and "ilkokul kademesiyle 500 m" in u for u in r.uyarilar) == 1
            for r in (so, ir.calistir("yesil"), ir.calistir("od"))), str(so.uyarilar))
    _ok("sosyal: erisim_hesapla sarmalandı, eğitim erişen nüfus %50,0, sağlık 0; açık-yeşil dışarıda",
        oz["Eğitim tesisi: erişen nüfus"] == "%50,0" and oz["Sağlık tesisi: erişen nüfus"] == "%0,0"
        and not any("Açık-yeşil" in k for k in oz) and len(so.tablo) == 4 and len(so.katmanlar) == 4
        and so.katmanlar[0].name().startswith("İrdeleme · "), str(oz)[:200])

    # --- E2SFCA -----------------------------------------------------------
    for yontem in ("bant", "klasik", "gauss"):
        e = ir.calistir("e2sfca", ayarlar={**esik, "azalma": yontem})
        ada = _katman(e, "erişilebilirlik")
        k1 = next(f for f in ada.getFeatures() if f["nufus"] and _yakin(f["nufus"], 333.3, 0.2))
        k2 = next(f for f in ada.getFeatures() if _yakin(f["nufus"], 500.0, 0.2))
        k3 = next(f for f in ada.getFeatures() if _yakin(f["nufus"], 166.7, 0.2))
        # park: iki konut aynı bantta (310 ve 410 m, 800 m eşiği): W aynı; A = arz / nüfus = 1000 / 833,3 = 1,2
        # Gauss'ta iki mesafe farklı W verse de A_i R_j W_i = W_i S / sum(P W): 1,2 olmaz; yalnız bant ve klasik
        if yontem != "gauss":
            _ok(f"E2SFCA ({yontem}): park A = 1,2 (K1, K2), K3 = 0",
                _yakin(k1["A_acik_yesil"], 1.2, 2e-3) and _yakin(k2["A_acik_yesil"], 1.2, 2e-3)
                and k3["A_acik_yesil"] == 0.0, f"{k1['A_acik_yesil']} {k2['A_acik_yesil']} {k3['A_acik_yesil']}")
            _ok(f"E2SFCA ({yontem}): eğitim A(K2) = (10.000 / 6,5) / 500 = 3,077 (tek talep, W ne olursa)",
                _yakin(k2["A_egitim"], 10000 / 6.5 / 500.0, 5e-3), f"{k2['A_egitim']}")
        else:
            g1, g2 = k1["A_acik_yesil"], k2["A_acik_yesil"]
            _ok("E2SFCA (gauss): K1 (310 m) K2'den (410 m) daha yüksek; arz korunur: sum P A = 1.000",
                g1 > g2 > 0 and _yakin(g1 * 333.33 + g2 * 500, 1000.0, 1.0), f"{g1} {g2}")
    don = _katman(e, "donatı yükü")
    _ok("E2SFCA donatı yükü katmanı: park + eğitim (+ boş kategori yok), yük oranı ağırlıklı talep/arz",
        don.featureCount() == 2 and all(f["yuk_orani"] > 0 for f in don.getFeatures()),
        str([(f["fonksiyon"], f["yuk_orani"]) for f in don.getFeatures()]))
    e = ir.calistir("e2sfca", ayarlar={**esik, "azalma": "klasik"})
    park_yuk = _satir(_katman(e, "donatı yükü"), kategori="Açık-yeşil alan (park, çocuk bahçesi)")
    _ok("klasik 2SFCA: park yükü L = 833,3 / 1.000 = 0,833; hizmet nüfusu 833,3",
        park_yuk is not None and _yakin(park_yuk["yuk_orani"], 0.8333, 2e-3) and _yakin(park_yuk["hizmet_nufusu"], 833.3, 0.2),
        f"{park_yuk['yuk_orani'] if park_yuk else None}")
    ada = _katman(e, "erişilebilirlik")
    _ok("E2SFCA konut katmanı: kategori adına göre adlı stiller (+ En düşük kategori), tablo satırları",
        "En düşük kategori" in ada.styleManager().styles() and "Eğitim tesisi" in ada.styleManager().styles()
        and len(e.tablo) == 3 * 2 + 2, f"{sorted(ada.styleManager().styles())} {len(e.tablo)}")
    try:
        ir.calistir("e2sfca", ayarlar={"azalma": "yok"})
        _ok("geçersiz azalma yöntemi reddedilir", False)
    except ir.IrdelemeHatasi:
        _ok("geçersiz azalma yöntemi reddedilir", True)

    # --- konut ------------------------------------------------------------
    k = ir.calistir("konut")
    kl = k.katmanlar[0]
    f1 = next(f for f in kl.getFeatures() if _yakin(f["ust_nufus"], 333.3, 0.2))
    _ok("konut: üç ada, kademe Orta, brüt yoğunluk 200 = YogunlukDeger, net yoğunluk 333,3, üst nüfus 333,3",
        kl.featureCount() == 3 and f1["kademe"] == "Orta" and f1["tur"] == "Konut"
        and _yakin(f1["brut_yogunluk"], 200.0, 0.2) and _yakin(f1["net_yogunluk"], 333.3, 0.2)
        and _yakin(f1["konut_alani_ha"], 1.0, 1e-3) and _yakin(f1["brut_alan_ha"], 1.667, 2e-3),
        f"{f1['kademe']} {f1['brut_yogunluk']} {f1['net_yogunluk']} {f1['brut_alan_ha']}")
    yonetici = kl.styleManager()
    _ok("konut: adlı stiller Kademe (varsayılan), Net yoğunluk, Üst nüfus; etiketler 'ada no / üst nüfus'",
        yonetici.currentStyle() == "Kademe" and {"Kademe", "Net yoğunluk", "Üst nüfus", "Brüt yoğunluk"}
        <= set(yonetici.styles()) and kl.renderer().classAttribute() == "kademe" and kl.labelsEnabled()
        and "ust_nufus" in kl.labeling().settings().fieldName, str(yonetici.styles()))
    yonetici.setCurrentStyle("Net yoğunluk")
    ad1 = kl.renderer().classAttribute()
    yonetici.setCurrentStyle("Üst nüfus")
    ad2 = kl.renderer().classAttribute()
    yonetici.setCurrentStyle("Kademe")
    _ok("konut: stil değişince çizim alanı değişir", ad1 == "net_yogunluk" and ad2 == "ust_nufus"
        and kl.renderer().classAttribute() == "kademe", f"{ad1} {ad2}")
    _ok("konut özeti: üst nüfus 1.000, tablo 3 satır", _ozet(k)["Üst nüfus"] == "1.000" and len(k.tablo) == 3,
        str(_ozet(k)["Üst nüfus"]))

    # --- kişi başı yeşil ---------------------------------------------------
    yk = ir.calistir("yesil_kisibasi")
    kl = yk.katmanlar[0]
    f1 = next(f for f in kl.getFeatures() if _yakin(f["nufus"], 333.3, 0.2))
    f3 = next(f for f in kl.getFeatures() if _yakin(f["nufus"], 166.7, 0.2))
    _ok("kişi başı yeşil (500 m): K1 ve K2 12 m²/kişi (10.000 / 833,3), K3 0; nüfus ağırlıklı 10,0",
        _yakin(f1["kisi_basi_m2"], 12.0, 0.02) and f1["yesil_ada_sayisi"] == 1 and _yakin(f1["erisilebilir_yesil_m2"], 10000, 1)
        and f3["kisi_basi_m2"] == 0.0 and _ozet(yk)["Kişi başı erişilebilir yeşil (nüfus ağırlıklı)"] == "10,0 m²/kişi"
        and _ozet(yk)["Yeşile yürüyerek erişemeyen nüfus"] == "167", str(_ozet(yk)))

    # --- okul kapasitesi ----------------------------------------------------
    ok_ = ir.calistir("okul_kapasite")
    okl = ok_.katmanlar[0]
    o = next(okl.getFeatures())
    _ok("okul: alt türü belirsiz eğitim alanı 10.000 m² / 6,5 = 1.538 kişi; eşik içi nüfus 500 (K2); yük 0,325; asgari sağlıyor",
        okl.featureCount() == 1 and _yakin(o["kapasite_kisi"], 1538.5, 0.2) and _yakin(o["talep_nufus"], 500.0, 0.2)
        and _yakin(o["yuk_orani"], 0.325, 1e-3) and o["asgari"] == "Sağlıyor"
        and "Asgari alan" in okl.styleManager().styles(), f"{o['kapasite_kisi']} {o['talep_nufus']} {o['yuk_orani']}")

    ozo = _ozet(ok_)
    _ok("okul: Paylaşımlı yük varsayılan stil, basit yük 'üst sınır' olarak ayrı; tek okulda paylaşımlı = basit",
        okl.renderer().classAttribute() == "paylasimli_yuk" and "Yük oranı (basit)" in okl.styleManager().styles()
        and _yakin(o["paylasimli_yuk"], o["yuk_orani"], 1e-3)
        and ozo["Aşırı yüklü okul (paylaşımlı yük > 1)"] == "0 / 1" and ozo["Eşik içinde okula erişemeyen nüfus"] == "500",
        str(ozo))
    from pln3113_nip.core.tire_constants import OKUL_CAGI_PAYLARI
    _ok("okul: alt türü belirsiz okulda öğrenci = paylaşımlı nüfus x dört kademe payı toplamı; talep nüfusa pay uygulanmaz",
        _yakin(o["ogrenci"], o["talep_nufus"] * sum(OKUL_CAGI_PAYLARI.values()), 1.0) and _yakin(o["talep_nufus"], 500.0, 0.2),
        f"{o['ogrenci']}")

    # --- ticaret ------------------------------------------------------------
    ti = ir.calistir("ticaret")
    tl = _katman(ti, "Ticarete")
    k1 = next(f for f in tl.getFeatures() if _yakin(f["nufus"], 333.3, 0.2))
    k2 = next(f for f in tl.getFeatures() if _yakin(f["nufus"], 500.0, 0.2))
    k3 = next(f for f in tl.getFeatures() if _yakin(f["nufus"], 166.7, 0.2))
    _ok("ticaret (T'nin bütün cephe girişleriyle): K1 370 m (0-400; tek ön cephe noktasında 420 m ile 400-800 idi), K2 270 m "
        "(0-400), K3 bağlantısız (800 m üstü); 0-400 m nüfus payı K1 + K2 = %83,3",
        _yakin(k1["mesafe_m"], 370.0, 2.0) and _yakin(k2["mesafe_m"], 270.0, 2.0) and _bos(k3["mesafe_m"])
        and k1["sinif"] == "0 - 400 m" and k2["sinif"] == "0 - 400 m" and k3["sinif"] == "800 m üstü"
        and _ozet(ti)["0 - 400 m: nüfus payı"].startswith("%83,3"),
        f"{k1['mesafe_m']} {k2['mesafe_m']} {k3['mesafe_m']} {_ozet(ti)}")

    # --- birim Ek-2 ---------------------------------------------------------
    try:
        ir.calistir("birim_ek2")
        _ok("birim yokken birim_ek2 IrdelemeHatasi", False)
    except ir.IrdelemeHatasi as hata:
        _ok("birim yokken birim_ek2 IrdelemeHatasi", "birim" in str(hata).lower(), str(hata))
    # --- afet (el planında ayrılmış afet alanı yok; park varsayılan toplanma: K1 ve K2 erişir) -------------
    af = ir.calistir("afet", ayarlar={"afet_yesil_toplanma": False})
    _ok("afet, açık-yeşil sayılmazsa toplanma alanı yok -> hata değil, bulgu; erişen nüfus %0, hepsi Erişemez",
        _ozet(af)["Afet toplanma alanı"] == "yok (bulgu)" and _ozet(af)["Erişen nüfus payı"] == "%0,0"
        and any(u.startswith("Bulgu: planda afet toplanma alanı yok") for u in af.uyarilar)
        and len(af.katmanlar) == 1 and set(_degerler(af.katmanlar[0], "durum")) == {"Erişemez"}, str(_ozet(af)))
    afy = ir.calistir("afet")
    _ok("afet (varsayılan): park toplanma alanı; K1 270 m, K2 370 m erişir, K3 erişemez (%83,3)",
        _ozet(afy)["Erişen nüfus payı"] == "%83,3" and _ozet(afy)["Erişemeyen konut adası"] == "1 / 3"
        and sorted(round(m) for m in _degerler(afy.katmanlar[0], "mesafe_m") if not _bos(m)) == [270, 370],
        str(_ozet(afy)))

    hepsi = ir.tumunu_calistir()
    _ok("tumunu_calistir: on dört sonuç, birim yok için uyarı satırı (boş katman), diğerleri katmanlı",
        len(hepsi) == 14 and not hepsi[-1].katmanlar and "Çalıştırılamadı" in hepsi[-1].uyarilar[0]
        and all(s.katmanlar for s in hepsi[:-1]), str([(s.kod, len(s.katmanlar)) for s in hepsi]))
    # Birim yok ama plan onama sınırı var: sınır tek birim sayılır, uyarılır
    from pln3113_nip.core import plan_bilancosu as pbl
    asil_sinir = pbl._onama_siniri
    pbl._onama_siniri = lambda project, krs: _kare(-50, -300, 1300, 700)
    try:
        tek = ir.calistir("birim_ek2")
    finally:
        pbl._onama_siniri = asil_sinir
    _ok("birim yok, sınır var: sınır tek birim, uyarılır",
        tek.katmanlar and tek.katmanlar[0].featureCount() == 1
        and any("tek birim" in u for u in tek.uyarilar), str(tek.uyarilar))
    from pln3113_nip.core import planlama_birimi as pb
    bk = pb.birim_katmani(QgsProject.instance())
    pb.birim_ekle(bk, _kare(-50, -300, 1300, 700), "Tüm plan", "Mahalle")
    be = ir.calistir("birim_ek2")
    bl = be.katmanlar[0]
    b = next(bl.getFeatures())
    _ok("birim Ek-2: tek birim; eğitim 10.000 / (1.000 x 6,5) = 1,538, açık-yeşil 10.000 / 10.000 = 1,0, sağlık 0",
        bl.featureCount() == 1 and _yakin(b["oran_egitim"], 1.538, 2e-3) and _yakin(b["oran_yesil"], 1.0, 2e-3)
        and b["oran_saglik"] == 0.0 and b["en_dusuk_oran"] == 0.0 and b["en_dusuk_kategori"] == "Sağlık"
        and "En düşük karşılama" in bl.styleManager().styles(), f"{b['oran_egitim']} {b['oran_yesil']} {b['en_dusuk_kategori']}")
    _ok("birim Ek-2: özet açığı olan birim 1 / 1, tablo birim + birim dışı",
        _ozet(be)["Ek-2 açığı olan birim"] == "1 / 1" and len(be.tablo) == 2, str(_ozet(be)))
    return hepsi


def _afet_plani(tmpdir, ad="afet"):
    yollar = [([(0, 0), (1000, 0)], "İKİNCİ DERECE YOL", "2DereceYol")]
    kutular = {"K1": (0, 10, 100, 110), "K2": (800, 10, 900, 110), "A": (150, 10, 250, 110), "P": (600, 10, 700, 110)}
    atama = [("K1", ORTA, {"YogunlukDeger": 200.0}), ("K2", ORTA, {"YogunlukDeger": 200.0}), ("P", PARK, None)]
    alan, cizgi, fid = _plan(tmpdir, ad, yollar, kutular, atama)
    # Toplanma alanı katalogda yok: planlamacı fonksiyonu serbest metinle yazar
    alan.startEditing()
    alan.changeAttributeValue(fid["A"], alan.fields().indexOf("fonksiyon"), "AFET TOPLANMA ALANI")
    alan.commitChanges()
    return alan, cizgi, fid


def test_afet(tmpdir):
    from pln3113_nip.core import irdeleme as ir

    print("Afet toplanma ve barınma alanları: el hesabı")
    _afet_plani(tmpdir)
    # yalnız ayrılmış alan (1.25 varsayılanı; parklar sayılmaz)
    s = ir.calistir("afet", ayarlar={"afet_yesil_toplanma": False})
    oz = _ozet(s)
    ada = _katman(s, "Konut adaları afet")
    k1 = _satir(ada, durum="Yeterli")
    k2 = _satir(ada, durum="Erişemez")
    _ok("afet (parklar sayılmaz): bir ayrılmış alan; erişen nüfus %50, erişemeyen 300, 1 / 2 ada",
        oz["Afet toplanma alanı"] == "1 (afet toplanma alanı 1)" and oz["Erişen nüfus payı"] == "%50,0"
        and oz["Erişemeyen nüfus"] == "300" and oz["Erişemeyen konut adası"] == "1 / 2", str(oz))
    _ok("afet: K1 -> A 120 m, kişi başı 33,33 m²; K2 erişemez (620 m > 500 m)",
        k1 is not None and _yakin(k1["mesafe_m"], 120.0, 1.0) and _yakin(k1["kisi_basi_m2"], 33.33, 0.01)
        and _yakin(k1["nufus"], 300.0, 0.1) and k2 is not None and _bos(k2["mesafe_m"]) and k2["kisi_basi_m2"] == 0.0,
        f"{k1['mesafe_m'] if k1 else None} {k1['kisi_basi_m2'] if k1 else None}")
    al = _katman(s, "Afet toplanma alanları (kapasite)")
    a = next(al.getFeatures())
    _ok("afet: kapasite 10.000 / 1,5 = 6.667 kişi, eşik içi talep 300, paylaşımlı yük 0,045",
        al.featureCount() == 1 and _yakin(a["kapasite_kisi"], 6666.7, 0.1) and _yakin(a["talep_nufus"], 300.0, 0.1)
        and _yakin(a["paylasimli_yuk"], 0.045, 1e-3) and a["tur"] == "Afet toplanma alanı"
        and oz["Toplam kapasite (alan / kişi başı ölçüt)"] == "6.667 kişi", f"{a['kapasite_kisi']} {a['paylasimli_yuk']}")
    _ok("afet: yeşil ile aynı makine (birleşik halka, donatı başına, etki çapı) ve literatür uyarısı (kaynaklı)",
        _katman(s, "hizmet alanı (birleşik)").featureCount() == 3 and _katman(s, "hizmet alanı (donatı başına)") is not None
        and _katman(s, "etki çapı, kuş uçuşu") is not None and "Disk (kümülatif)" in
        _katman(s, "hizmet alanı (birleşik)").styleManager().styles()
        and any(u.startswith(ir.AFET_UYARI_ONEKI) and "JICA" in u for u in s.uyarilar)
        and any(u.startswith(ir.AFET_UYARI_ONEKI) and "Sphere" in u for u in s.uyarilar)
        and oz["Yürüme eşiği (literatür, Ayarlar)"] == "500 m", [k.name() for k in s.katmanlar])
    cap = next(_katman(s, "etki çapı, kuş uçuşu (daire)").getFeatures())
    kutu = cap.geometry().boundingBox()
    _ok("etki çapı tam daire: ön cepheden 500 m, alan π x 500² = 78,54 ha, 1.000 x 1.000 m, merkez A'nın ön cephesi",
        _yakin(cap["alan_ha"], 78.54, 0.05) and _yakin(kutu.width(), 1000.0, 1.0) and _yakin(kutu.height(), 1000.0, 1.0)
        and _yakin(kutu.center().x() - X0, 200.0, 1.0) and _yakin(kutu.center().y() - Y0, 10.0, 1.0),
        f"{cap['alan_ha']} {kutu.width()} {kutu.height()} {kutu.center().x() - X0} {kutu.center().y() - Y0}")
    _ok("afet tablosu: iki konut + bir toplanma alanı satırı, barınma mesafesi sütunu",
        len(s.tablo) == 3 and s.tablo[-1][0] == "Toplanma alanı" and len(s.tablo_basliklari) == 10
        and all(len(r) == 10 for r in s.tablo))

    # varsayılan: park da toplanma alanı; 1 ha park 10 ha eşiğinin altında, barınma yok (bulgu)
    y = ir.calistir("afet")
    oy = _ozet(y)
    _ok("afet (varsayılan): park toplanma alanı; iki alan, K2 parka 170 m, erişen %100, nüfus ağırlıklı 33,3 m²/kişi",
        oy["Afet toplanma alanı"] == "2 (afet toplanma alanı 1, açık-yeşil alan 1)" and oy["Erişen nüfus payı"] == "%100,0"
        and _yakin(_satir(_katman(y, "Konut adaları afet"), alan_sayisi=1, durum="Yeterli")["mesafe_m"], 120.0, 1.0)
        and sorted(round(m) for m in _degerler(_katman(y, "Konut adaları afet"), "mesafe_m")) == [120, 170]
        and oy["Kişi başı erişilebilir toplanma alanı (nüfus ağırlıklı)"] == "33,3 m²/kişi", str(oy))
    _ok("afet (varsayılan): 10 ha ve üstü park yok -> barınma bulgusu, en büyük park 1,00 ha, kapasite 0",
        oy["Barınma alanı (eşik literatür, Ayarlar)"] == "yok, ≥ 10 ha (bulgu)"
        and oy["Barınma kapasitesi (alan / kişi başı ölçüt)"] == "0 kişi (45 m²/kişi)"
        and oy["Barınma kapasitesinin konut nüfusunu karşılama oranı"] == "%0,0"
        and any(u.startswith("Bulgu: planda 10 ha") and "1,00 ha" in u for u in y.uyarilar)
        and _katman(y, "barınma") is None and all(_bos(m) for m in _degerler(_katman(y, "Konut adaları afet"),
                                                                             "barinma_m")), str(oy))
    # barınma eşiği 0,5 ha: park P (10.000 m²; elipsoit ölçüsü 1 ha'nın kıl altında) geçici barınma alanı
    b = ir.calistir("afet", ayarlar={"afet_barinma_esik_ha": 0.5})
    ob = _ozet(b)
    bk = _katman(b, "Afet geçici barınma alanları")
    bf = next(bk.getFeatures()) if bk else None
    _ok("barınma (0,5 ha): P barınma alanı; kapasite 10.000 / 45 = 222,2 kişi, en yakına atanan 600, yük 2,7",
        bk is not None and bk.featureCount() == 1 and _yakin(bf["kapasite_kisi"], 222.2, 0.1)
        and _yakin(bf["atanan_nufus"], 600.0, 0.1) and bf["atanan_ada"] == 2 and _yakin(bf["yuk"], 2.7, 1e-3)
        and _yakin(bf["alan_ha"], 1.0, 1e-3) and bf["tur"] == "Açık-yeşil alan", str(ob))
    _ok("barınma (0,5 ha): karşılama %37,0; ağ mesafesi K1 570 m, K2 170 m; ortalama 370, en büyük 570; 2 km'den uzak %0",
        ob["Barınma alanı (eşik literatür, Ayarlar)"] == "1 (≥ 0,5 ha)"
        and ob["Barınma kapasitesi (alan / kişi başı ölçüt)"] == "222 kişi (45 m²/kişi)"
        and ob["Barınma kapasitesinin konut nüfusunu karşılama oranı"] == "%37,0"
        and ob["Barınma alanına ağ mesafesi (nüfus ağırlıklı ortalama)"] == "370 m"
        and ob["Barınma alanına ağ mesafesi (en büyük)"] == "570 m"
        and ob["Barınma alanına 2.000 m'den uzak nüfus payı (benzetme)"] == "%0,0"
        and ob["Aşırı yüklü barınma alanı (en yakına atanan nüfus / kapasite > 1)"] == "1 / 1"
        and sorted(round(m) for m in _degerler(_katman(b, "Konut adaları afet"), "barinma_m")) == [170, 570]
        and any(r[0] == "Barınma alanı" for r in b.tablo), str(ob))
    b = ir.calistir("afet", ayarlar={"afet_barinma_esik_ha": 0.5, "afet_barinma_kisi_basi_m2": 30.0,
                                     "afet_barinma_mesafe_m": 400.0})
    ob = _ozet(b)
    _ok("barınma, 30 m²/kişi ve 400 m: kapasite 333 kişi (%55,6), K1 (570 m) 400 m'den uzak: %50",
        ob["Barınma kapasitesi (alan / kişi başı ölçüt)"] == "333 kişi (30 m²/kişi)"
        and ob["Barınma kapasitesinin konut nüfusunu karşılama oranı"] == "%55,6"
        and ob["Barınma alanına 400 m'den uzak nüfus payı (benzetme)"] == "%50,0", str(ob))
    d = ir.calistir("afet", ayarlar={"afet_kisi_basi_m2": 40.0, "afet_yesil_toplanma": False})
    od = _ozet(d)
    a = next(_katman(d, "kapasite").getFeatures())
    _ok("afet, 40 m²/kişi: kapasite 250, yük 1,2 (aşırı yüklü), K1 'Alan yetersiz'",
        _yakin(a["kapasite_kisi"], 250.0, 0.1) and _yakin(a["paylasimli_yuk"], 1.2, 1e-3)
        and od["Aşırı yüklü toplanma alanı (paylaşımlı yük > 1)"] == "1 / 1"
        and _satir(_katman(d, "Konut adaları afet"), durum="Alan yetersiz") is not None, str(od))
    d = ir.calistir("afet", ayarlar={"afet_esik_m": 700.0, "afet_yesil_toplanma": False})
    _ok("afet, eşik 700 m: K2 de A'ya erişir (620 m), erişen %100", _ozet(d)["Erişen nüfus payı"] == "%100,0", str(_ozet(d)))
    # 1.25 anahtarı hâlâ okunur
    e = ir.calistir("afet", ayarlar={"afet_yesil_dahil": False})
    _ok("eski ayar afet_yesil_dahil=False: parklar sayılmaz", _ozet(e)["Erişen nüfus payı"] == "%50,0", str(_ozet(e)))
    for kotu in ({"afet_esik_m": -5}, {"afet_barinma_esik_ha": -1}, {"afet_barinma_kisi_basi_m2": "x"}):
        try:
            ir.calistir("afet", ayarlar=kotu)
            _ok(f"geçersiz afet ayarı reddedilir: {kotu}", False)
        except ir.IrdelemeHatasi:
            _ok(f"geçersiz afet ayarı reddedilir: {kotu}", True)
    # MPYY katalog adı (afet hizmet / lojistik merkezi) toplanma alanı DEĞİL: yalnız bilgi
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    alan, _c, fid = _afet_plani(tmpdir, "afet2")
    adalara_fonksiyon_ver("AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI", QgsProject.instance(),
                          hedefler=[(alan, [fid["A"]])])
    lj = ir.calistir("afet")
    olj = _ozet(lj)
    _ok("afet: MPYY afet hizmet (lojistik) alanı toplanma sayılmaz; yalnız park: K2 170 m erişir, K1 570 m erişemez (%50)",
        olj["Erişen nüfus payı"] == "%50,0" and olj["Afet toplanma alanı"] == "1 (açık-yeşil alan 1)"
        and olj["Afet hizmet (lojistik) alanı, sayılmadı (bilgi)"] == "1"
        and next(_katman(lj, "kapasite").getFeatures())["tur"] == "Açık-yeşil alan"
        and any("LOJİSTİK" in u and "sayılmadı" in u for u in lj.uyarilar), str(olj))
    lj0 = ir.calistir("afet", ayarlar={"afet_yesil_toplanma": False})
    _ok("afet: lojistik alanı ve parklar sayılmazsa toplanma alanı yok (bulgu)",
        _ozet(lj0)["Afet toplanma alanı"] == "yok (bulgu)", str(_ozet(lj0)))


def test_ada_kunyesi(tmpdir):
    from qgis.core import NULL

    from pln3113_nip.core import ada_kunyesi as ak
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.core.ek2_kiyas_qgis import katman_nip_hesabi
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu

    print("Ada künyesi: el planı (afet planı; K2'nin YogunlukDeger'i boş)")
    alan, _c, fid = _afet_plani(tmpdir, "kunye")
    alan.startEditing()
    alan.changeAttributeValue(fid["K2"], alan.fields().indexOf("YogunlukDeger"), NULL)
    alan.commitChanges()
    s = ir.calistir("ada_kunyesi", ayarlar={"kiyas_katmanlari": {"meri": (alan.id(), "fonksiyon")}})
    k = _katman(s, "Ada künyesi")
    satir = {f["kaynak_fid"]: f for f in k.getFeatures()}
    k1, k2, a, p = (satir[fid[x]] for x in ("K1", "K2", "A", "P"))
    _ok("künye: bütün adalar (4), tablo ada başına tek satır, başlık sayısı satır uzunluğuna eşit",
        k.featureCount() == 4 and len(s.tablo) == 4 and all(len(r) == len(s.tablo_basliklari) for r in s.tablo),
        str(k.featureCount()))
    _ok("künye: K1 YogunlukDeger 200 -> nüfus = üst nüfus (brüt x 200), kaynak YogunlukDeger",
        k1["yogunluk_kaynagi"] == "YogunlukDeger" and _yakin(k1["yogunluk"], 200.0, 1e-6)
        and _yakin(k1["nufus"], k1["ust_nufus"], 0.1) and _yakin(k1["nufus"], k1["brut_m2"] * 200.0 / 1e4, 0.2),
        f"{k1['nufus']} {k1['ust_nufus']}")
    _ok("künye: K2 YogunlukDeger boş -> kademe ortası (alt + üst) / 2, uyarılır",
        k2["yogunluk_kaynagi"] == "kademe ortası" and k2["alt_nufus"] < k2["ust_nufus"]
        and _yakin(k2["nufus"], (k2["alt_nufus"] + k2["ust_nufus"]) / 2.0, 0.2)
        and any(u.startswith("YogunlukDeger boş: kademe ortası") for u in s.uyarilar),
        f"{k2['alt_nufus']} {k2['nufus']} {k2['ust_nufus']}")
    # NİP & DOP motoruyla birebir: istihdam, yolculuk, DOP türü, üst nüfus (meri olarak aynı katman verildi)
    items = {it["fid"]: it for it in katman_nip_hesabi(alan, "fonksiyon")[0]}
    ayni = all(satir[i]["istihdam"] == items[i]["istihdam"] and _yakin(satir[i]["arac_yolculuk"], items[i]["gunluk_arac"], 0.05)
               and _yakin(satir[i]["yaya_yolculuk"], items[i]["gunluk_yaya"], 0.05)
               and satir[i]["dop_sinifi"].startswith(ak.dop_sinifi_adi(items[i]["dop_turu"]))
               for i in items)
    _ok("künye: istihdam, araç ve yaya yolculuğu, DOP sınıfı NİP & DOP motoruyla birebir aynı", ayni,
        str([(i, satir[i]["istihdam"], items[i]["istihdam"], satir[i]["dop_sinifi"], items[i]["dop_turu"]) for i in items]))
    b = plan_bilancosu()
    bk = {kk.anahtar[1]: kk for kk in b.konut}
    _ok("künye: brüt yapı bileşenleri plan bilançosuyla aynı (konut, park yerel donatı payı, toplanma alanı girmez); "
        "konut alanı + donatı payı + yol payı = brüt",
        k1["brut_bileseni"] == "konut" and p["brut_bileseni"] == "yerel donatı payı" and a["brut_bileseni"] == "girmez"
        and _yakin(k1["brut_m2"], bk[fid["K1"]].brut_m2, 0.1)
        and _yakin(bk[fid["K1"]].konut_alani_m2 + k1["donati_payi_m2"] + k1["yol_payi_m2"], k1["brut_m2"], 0.2)
        and k1["donati_payi_m2"] > 0 and _bos(p["brut_m2"]),
        f"{k1['brut_bileseni']} {p['brut_bileseni']} {a['brut_bileseni']} {k1['donati_payi_m2']} {k1['yol_payi_m2']}")
    _ok("künye: meri (aynı katman) alan ağırlıklı nüfus = NİP üst nüfusu; artış = üst - meri; mevcut seçilmedi",
        _yakin(k1["meri_nufus"], items[fid["K1"]]["ust_nufus"], 0.5)
        and _yakin(k1["artis_meri"], k1["ust_nufus"] - k1["meri_nufus"], 0.2)
        and _yakin(p["meri_nufus"], 0.0, 1e-6) and _bos(k1["fiziki_nufus"])
        and any("Fiziki mevcut durum katmanı seçilmedi" in u for u in s.uyarilar), f"{k1['meri_nufus']}")
    _ok("künye: en yakın toplanma alanı (parklar dahil): K1 -> A 120 m, K2 -> P 170 m; donatıda boş",
        _yakin(k1["toplanma_m"], 120.0, 1.0) and _yakin(k2["toplanma_m"], 170.0, 1.0) and _bos(p["toplanma_m"]),
        f"{k1['toplanma_m']} {k2['toplanma_m']}")
    _ok("künye: YogunlukDeger girilse de mevzuat aralığı: K1 (200, orta 121-250) aralıkta, mevzuat nüfusu brüt x "
        "121 ile brüt x 250; K2 boş: girilmedi",
        k1["deger_durumu"] == "kademe aralığında" and _yakin(k1["mevzuat_alt_nufus"], k1["brut_m2"] * 121.0 / 1e4, 0.2)
        and _yakin(k1["mevzuat_ust_nufus"], k1["brut_m2"] * 250.0 / 1e4, 0.2) and k2["deger_durumu"] == "girilmedi"
        and _yakin(k2["mevzuat_ust_nufus"], k2["ust_nufus"], 0.2),
        f"{k1['deger_durumu']} {k1['mevzuat_alt_nufus']} {k1['mevzuat_ust_nufus']} {k2['deger_durumu']}")
    aks = _katman(s, "yol parçasına yüklenen emisyon")
    _ok("künye: kişi başı yeşil (Kişi başı erişilebilir yeşil ile aynı) ve emisyonun ön cephe yol parçasına yüklenmesi",
        k1["kisi_basi_yesil_m2"] is not None and _yakin(
            k1["kisi_basi_yesil_m2"], next(f["kisi_basi_m2"] for f in ir.calistir("yesil_kisibasi").katmanlar[0]
                                           .getFeatures() if _yakin(f["nufus"], k1["ust_nufus"], 0.2)), 0.01)
        and aks is not None and _yakin(sum(f["co2_kg_gun"] for f in aks.getFeatures()),
                                       sum(f["co2_kg_gun"] for f in k.getFeatures() if f["arac_yolculuk"] > 0), 0.1),
        f"{k1['kisi_basi_yesil_m2']} {aks.featureCount() if aks else None}")
    ko = ir.calistir("konut")
    oz_ko = _ozet(ko)
    kk = {f["ada_no"] if f["ada_no"] else f["fonksiyon"]: f for f in ko.katmanlar[0].getFeatures()}
    k1k = next(f for f in ko.katmanlar[0].getFeatures() if _yakin(f["yogunluk_deger"] or 0, 200.0, 1e-6))
    _ok("konut yoğunluğu: hesap nüfusu YogunlukDeger'le, yanında mevzuat alt-üst nüfusu ve değer durumu; özet satırı",
        _yakin(k1k["alt_nufus"], k1k["ust_nufus"], 0.1) and k1k["mevzuat_alt_nufus"] < k1k["alt_nufus"]
        < k1k["mevzuat_ust_nufus"] and k1k["deger_durumu"] == "kademe aralığında"
        and _yakin(k1k["mevzuat_alt_ha"], 121.0, 1e-6) and _yakin(k1k["mevzuat_ust_ha"], 250.0, 1e-6)
        and oz_ko["YogunlukDeger kademe aralığı dışında"] == "0 ada"
        and "Mevzuat aralığına göre nüfus (MPYY Ek-1e kademe sınırları)" in oz_ko
        and ko.tablo_basliklari[14].startswith("Mevzuat alt") and len(ko.tablo[0]) == len(ko.tablo_basliklari),
        f"{k1k['alt_nufus']} {k1k['mevzuat_alt_nufus']} {k1k['mevzuat_ust_nufus']} {oz_ko} {len(kk)}")
    kat = ak.KUNYE_VARSAYILANLARI
    _ok("künye: CO2 = araç yolculuğu x 10 km x 182 g/km; su = nüfus x 120 l; okul çağı = nüfus x paylar toplamı",
        _yakin(k1["co2_kg_gun"], k1["arac_yolculuk"] * 10.0 * 0.182, 0.02)
        and _yakin(k1["su_m3_gun"], k1["nufus"] * kat["su_l_kisi_gun"] / 1000.0, 0.02)
        and _yakin(k1["okul_cagi"], k1["nufus"] * 0.22, 0.2)
        and any(u.startswith(ak.UYARI_ONEKI) and "EMEP/EEA" in u for u in s.uyarilar),
        f"{k1['co2_kg_gun']} {k1['arac_yolculuk']}")
    _ok("künye: adlı stiller (nüfus, istihdam, DOP sınıfı, brüt yapı bileşeni, meri artışı, CO2)",
        {"Nüfus (YogunlukDeger)", "İstihdam", "DOP sınıfı", "Brüt yapı bileşeni", "Nüfus artışı (meri plana göre)",
         "CO2 (kg/gün)"} <= set(k.styleManager().styles()), str(k.styleManager().styles()))
    # kurallar tablosu: parka 100 m²/çalışan verilirse künye 10.000 / 100 = 100 kişi yazar
    from pln3113_nip.core.tire_constants import norm_tr
    kural = {"employment": {norm_tr(p["fonksiyon"]): {"include": True, "m2_per_worker": 100.0, "eff": 1.0}}}
    s2 = ir.calistir("ada_kunyesi", ayarlar={"nip_kurallari": kural})
    p2 = next(f for f in _katman(s2, "Ada künyesi").getFeatures() if f["kaynak_fid"] == fid["P"])
    _ok("künye: NİP & DOP kurallar tablosu verilirse onun değeri (park 100 m²/çalışan -> yaklaşık 100 kişi)",
        p["istihdam"] == 0 and 99 <= p2["istihdam"] <= 100 and any("kurallar kutusundaki" in u for u in s2.uyarilar), str(p2["istihdam"]))
    s3 = ir.calistir("ada_kunyesi", ayarlar={"kunye_katsayilari": {"yolculuk_km": 5.0}})
    k13 = next(f for f in _katman(s3, "Ada künyesi").getFeatures() if f["kaynak_fid"] == fid["K1"])
    _ok("künye: katsayı ayarı (5 km) emisyonu yarıya indirir", _yakin(k13["co2_kg_gun"], k1["co2_kg_gun"] / 2.0, 0.02),
        f"{k13['co2_kg_gun']}")


def test_on_kontrol(tmpdir):
    from pln3113_nip.core import irdeleme as ir

    print("Veri ön kontrolü: geçersiz geometri bellekte onarılır, kademesiz eğitim, tanınmayan ad")
    alan, _cizgi, fid = _el_plani(tmpdir, "onk")
    # papyon (kendini kesen) konut adası: geçersiz; ve tanınmayan bir fonksiyon adı
    papyon = QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in
                                         ((900, 10), (1000, 110), (1000, 10), (900, 110), (900, 10))]])
    alan.startEditing()
    f = QgsVectorLayerUtils.createFeature(alan, papyon, {alan.fields().indexOf("fonksiyon"): ORTA,
                                                         alan.fields().indexOf("YogunlukDeger"): 200.0})
    alan.addFeature(f)
    g = QgsVectorLayerUtils.createFeature(alan, _kare(1300, 10, 1350, 60), {alan.fields().indexOf("fonksiyon"): "XYZ KULLANIMI"})
    alan.addFeature(g)
    alan.commitChanges()
    papyon_f = next(x for x in alan.getFeatures() if not x.geometry().isGeosValid())
    ok = ir.on_kontrol_calistir()
    s = dict(ok.satirlar())
    _ok("ön kontrol: papyon ada geçersiz (AdaNo yoksa #fid), kademesiz eğitim 1 (500 m), tanınmayan ad, KRS uygun",
        f"(#{papyon_f.id()})" in s["Geçersiz geometri (bellekte onarıldı)"] and s["Alt türü belirsiz eğitim adası"].startswith("1 (")
        and "500 m" in s["Alt türü belirsiz eğitim adası"] and "XYZ KULLANIMI" in s["Tanınmayan fonksiyon adı"]
        and s["KRS (uyuşmazlık, metrik olmayan)"] == "uygun" and s["Boş geometri"] == "yok", str(s))
    hepsi = ir.tumunu_calistir()
    sayilar = [sum(u.startswith("Veri ön kontrolü: ") and "geçersiz geometri" in u for u in r.uyarilar) for r in hepsi
               if r.katmanlar]
    _ok("ön kontrol her sonuçta bir kez (tekil) uyarı ve satır olarak", sayilar and set(sayilar) == {1}
        and all(r.on_kontrol == ok.satirlar() for r in hepsi), str(sayilar))
    papyon_f = alan.getFeature(papyon_f.id())
    _ok("geçersiz geometri plan dosyasında değişmedi (yalnız bellekte onarıldı)", not papyon_f.geometry().isGeosValid())
    konut = next(r for r in hepsi if r.kod == "konut")
    _ok("onarılan papyon konut adası hesaba girer (dört konut adası)", konut.katmanlar[0].featureCount() == 4,
        str(konut.katmanlar[0].featureCount()))
    yol = os.path.join(tmpdir, "onk.xlsx")
    yazilan = ir.excel_yaz(yol, hepsi[:3])
    if yazilan.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(yazilan)
        ozet = [[c.value for c in r] for r in wb["Özet"].iter_rows(min_row=2)]
        ok_satir = [r for r in ozet if r[0] == "Veri ön kontrolü"]
        _ok("Excel: 'Veri ön kontrolü' sayfası ve Özet'te bir kez (sonuç uyarılarında yinelenmez)",
            "Veri ön kontrolü" in wb.sheetnames and len([r for r in ok_satir if r[1] == "Uyarı"]) == len(
                [u for u in hepsi[0].uyarilar if u.startswith("Veri ön kontrolü: ")])
            and not any(r[0] != "Veri ön kontrolü" and str(r[2]).startswith("Veri ön kontrolü") for r in ozet),
            str(wb.sheetnames))
    else:
        _ok("CSV: ön kontrol dosyası", os.path.exists(yazilan.replace("_ozet.csv", "_on_kontrol.csv")), yazilan)


def test_yalitilmis_cift(tmpdir):
    from pln3113_nip.core import irdeleme as ir

    print("Yalıtılmış konut-park çifti: arz = talep -> A = 1")
    _yalitilmis_plan(tmpdir)
    for yontem in ir.AZALMA_YONTEMLERI:
        e = ir.calistir("e2sfca", ayarlar={"azalma": yontem})
        f = next(_katman(e, "erişilebilirlik").getFeatures())
        _ok(f"E2SFCA ({yontem}): nüfus 250, A(park) = 1,000", _yakin(f["nufus"], 250.0, 0.1)
            and _yakin(f["A_acik_yesil"], 1.0, 1e-3), f"{f['nufus']} {f['A_acik_yesil']}")
    d = next(_katman(e, "donatı yükü").getFeatures())
    _ok("donatı: kapasite 250 kişi (2.500 m² / 10)", _yakin(d["kapasite_kisi"], 250.0, 0.1), f"{d['kapasite_kisi']}")
    yk = ir.calistir("yesil_kisibasi")
    f = next(yk.katmanlar[0].getFeatures())
    _ok("kişi başı yeşil: 2.500 m² / 250 kişi = 10 m²/kişi = Ek-2 standardı", _yakin(f["kisi_basi_m2"], 10.0, 0.01)
        and _yakin(f["standarda_oran"], 1.0, 1e-3), f"{f['kisi_basi_m2']}")


def test_kopuk_ve_iptal(tmpdir):
    from pln3113_nip.core import irdeleme as ir

    print("Kopuk ağ parçası, iptal, projeye ekleme, Excel")
    alan, cizgi, fid = _el_plani(tmpdir, "el2")
    ca = cizgi.fields()
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(
        cizgi, _cizgi([(3000, 3000), (3200, 3000)]), {ca.indexOf("fonksiyon"): "İKİNCİ DERECE YOL",
                                                      ca.indexOf("YolTip"): "2DereceYol"}))
    cizgi.commitChanges()
    u = ir.calistir("ulasim")
    kopuk = _katman(u, "Kopuk")
    _ok("ayrık aks: iki bileşen, uyarı, kopuk parçalar katmanı tek aks",
        _ozet(u)["Ağ bileşeni sayısı"] == "2" and kopuk is not None and kopuk.featureCount() == 1
        and any("2 ayrı parça" in w for w in u.uyarilar), str(u.uyarilar))

    fb = QgsFeedback()
    fb.cancel()
    for kod in ("ulasim", "e2sfca", "konut"):
        try:
            ir.calistir(kod, geri_bildirim=fb)
            _ok(f"iptal edilmiş geri bildirimle {kod} IrdelemeIptal", False, "iptal edilmedi")
        except ir.IrdelemeIptal:
            _ok(f"iptal edilmiş geri bildirimle {kod} IrdelemeIptal", True)
    # çalışırken iptal: ilerleme %5'i geçince iptal
    fb = QgsFeedback()
    ilerleme = []
    fb.progressChanged.connect(lambda p: (ilerleme.append(p), fb.cancel() if p >= 5 else None))
    try:
        ir.calistir("e2sfca", geri_bildirim=fb)
        _ok("hesap sırasında iptal IrdelemeIptal", False)
    except ir.IrdelemeIptal:
        _ok("hesap sırasında iptal IrdelemeIptal", True, f"son ilerleme {ilerleme[-1] if ilerleme else None}")
    fb = QgsFeedback()
    ilerleme = []
    fb.progressChanged.connect(ilerleme.append)
    ir.calistir("e2sfca", geri_bildirim=fb)
    _ok("tamamlanınca ilerleme 100'e ulaşır", bool(ilerleme) and ilerleme[-1] == 100.0, str(ilerleme[-3:]))
    try:
        ir.calistir("yok")
        _ok("bilinmeyen kod IrdelemeHatasi", False)
    except ir.IrdelemeHatasi:
        _ok("bilinmeyen kod IrdelemeHatasi", True)

    # projeye ekle: eskiler kalkar
    project = QgsProject.instance()
    s1, s2 = ir.calistir("ulasim"), ir.calistir("konut")
    ir.projeye_ekle([s1, s2])
    grup = project.layerTreeRoot().findGroup("İrdeleme")
    ilk = len(grup.findLayers())
    ir.projeye_ekle([ir.calistir("ulasim")])
    sonra = len(grup.findLayers())
    kodlar = sorted(k.layer().customProperty(ir.OZELLIK) for k in grup.findLayers())
    _ok("projeye ekle: 'İrdeleme' grubu; aynı koddaki eski katmanlar kalkar (sayı değişmez)",
        grup is not None and ilk == len(s1.katmanlar) + len(s2.katmanlar) == sonra
        and kodlar.count("ulasim") == len(s1.katmanlar), f"{ilk} {sonra} {kodlar}")
    nach = next(d for d in grup.findLayers() if "NACH" in d.layer().name())
    _ok("NACH katmanı varsayılan gizli, konut katmanı açık", not nach.itemVisibilityChecked()
        and next(d for d in grup.findLayers() if "Konut yoğunluğu" in d.layer().name()).itemVisibilityChecked())
    n = len(grup.findLayers())
    ir.projeye_ekle([s2])      # aynı sonuç ikinci kez: katmanlar yinelenmez
    _ok("aynı sonucu iki kez eklemek katmanı yinelemez, silinmiş katmanla da çökmez",
        len(grup.findLayers()) == n and len({d.layer().id() for d in grup.findLayers()}) == n)
    ir.projeye_ekle([ir.calistir("yesil")], grup_adi="Başka")
    _ok("grup adı verilebilir", project.layerTreeRoot().findGroup("Başka") is not None)

    # Excel
    yol = os.path.join(tmpdir, "irdeleme.xlsx")
    yazilan = ir.excel_yaz(yol, [s1, s2])   # katmanları silinmiş sonuçlarda da yazılır (tablo ve özet)
    ozet_var = os.path.exists(yazilan)
    if yazilan.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(yazilan)
        sayfalar = wb.sheetnames
        _ok("Excel: Özet + veri ön kontrolü + sonuç başına sayfa", ozet_var and sayfalar[0] == "Özet"
            and sayfalar[1] == "Veri ön kontrolü" and len(sayfalar) == 4
            and wb["Özet"].max_row > 5, str(sayfalar))
    else:
        _ok("CSV yedeği: özet ve her sonuç için dosya", ozet_var and yazilan.endswith("_ozet.csv")
            and os.path.exists(yazilan.replace("_ozet.csv", "_ulasim.csv"))
            and os.path.exists(yazilan.replace("_ozet.csv", "_konut.csv")), yazilan)


def run_all(tmpdir):
    test_hazir_degil(tmpdir)
    test_el_hesabi(tmpdir)
    test_yalitilmis_cift(tmpdir)
    test_kopuk_ve_iptal(tmpdir)
    test_afet(tmpdir)
    test_ada_kunyesi(tmpdir)
    test_on_kontrol(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-irdeleme-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-irdeleme-")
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

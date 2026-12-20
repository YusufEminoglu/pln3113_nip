# -*- coding: utf-8 -*-
"""QGIS değer testleri: İrdeleme motoru ile Ağ sayfası araçlarının aynı sonucu vermesi.

İrdeleme (core/irdeleme.py) ve Plan Çiz donatı erişimi (core/erisim.py) ağ analizlerini Ağ sayfası araçlarıyla
aynı motorla, aynı girdiyle kurar: ada başlangıç ve hedef noktası "ön cephe" aracının işlevi (core/on_cephe.py),
hizmet alanı "4. İzokron" aracının kurduğu alan (core/hizmet_alani.py), merkezilik ve OD "2." ve "3." araçlar.

- Ön cephe noktaları, ön cephe algoritmasının çıktısıyla aynıdır; irdeleme ve erişim hesabı sınır örneklemesine
  (erisim.sinir_noktalari) hiç başvurmaz.
- Hizmet alanı poligonu (yol tamponu ve içbükey zarf) izokron algoritmasının birleşik havzasıyla aynıdır;
  yol tamponu blok içini örtmez, içbükey zarf yol ağıyla çevrili blok içlerini örter.
- Merkezilik değerleri ve OD mesafeleri ile rotaları Ağ araçlarıyla eşittir.
- Yeni kodlar (merkezilik, izokron, od): katmanlar, stiller, el hesabı sayıları.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_irdeleme_ag_qgis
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

import numpy as np  # noqa: E402
from qgis.core import (QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProcessingContext,  # noqa: E402
                       QgsProcessingFeedback, QgsProcessingUtils, QgsProject, QgsVectorLayer)

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _kos(alg, params):
    import processing
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    res = processing.run(alg, params, context=ctx, feedback=QgsProcessingFeedback())
    out = {"ctx": ctx}
    for k, v in res.items():
        lyr = QgsProcessingUtils.mapLayerFromString(v, ctx) if isinstance(v, str) else None
        out[k] = lyr if lyr is not None else v
    return out


def _katman(tur, crs, alanlar=()):
    return QgsVectorLayer(f"{tur}?crs={crs.authid()}" + "".join(f"&field={a}" for a in alanlar), "k", "memory")


def _doldur(k, satirlar):
    fs = []
    for g, d in satirlar:
        f = QgsFeature(k.fields())
        f.setGeometry(g)
        f.setAttributes(list(d))
        fs.append(f)
    k.dataProvider().addFeatures(fs)
    return k


def _baglam():
    from pln3113_nip.core import irdeleme as ir
    c = ir._Baglam(QgsProject.instance(), ir._ayarlari_birlestir(None))
    c.hazirla()
    return c


def _yollar(c):
    """Hazırlanmış yaya ağı (yol_agi_hazirla, otoyol hariç) çizgi katmanı olarak: Ağ araçlarının girdisi."""
    return _doldur(_katman("LineString", c.krs),
                   [(QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p]), [])
                    for p in c._yaya_akslari()])


def _nokta_katmani(c, noktalar, ad="idx:integer"):
    return _doldur(_katman("Point", c.krs, [ad]),
                   [(QgsGeometry.fromPointXY(QgsPointXY(*p)), [i]) for i, p in noktalar])


def _grid_plani(tmpdir, ad="grid"):
    """3 x 3 blok, 200 m ızgara akslar (x, y = 0, 200, 400, 600); ortadaki blok park, ötekiler konut (200 kişi/ha)."""
    from pln3113_nip.tests.test_irdeleme_qgis import EGITIM, ORTA, PARK, _plan
    yollar = [([(0, y), (600, y)], "İKİNCİ DERECE YOL", "2DereceYol") for y in (0, 200, 400, 600)]
    yollar += [([(x, 0), (x, 600)], "İKİNCİ DERECE YOL", "2DereceYol") for x in (0, 200, 400, 600)]
    kutular, atama = {}, []
    for i in range(3):
        for j in range(3):
            bad = f"B{i}{j}"
            kutular[bad] = (20 + 200 * i, 20 + 200 * j, 180 + 200 * i, 180 + 200 * j)
            if (i, j) == (1, 1):
                atama.append((bad, PARK, None))
            elif (i, j) == (2, 2):
                atama.append((bad, EGITIM, None))
            else:
                atama.append((bad, ORTA, {"YogunlukDeger": 200.0}))
    return _plan(tmpdir, ad, yollar, kutular, atama)


def test_on_cephe(tmpdir):
    from pln3113_nip.algorithms.alg_on_cephe_bulucu import OnCepheBulucuAlgorithm
    from pln3113_nip.core import erisim as er
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.core import on_cephe as oc_mod
    from pln3113_nip.tests.test_irdeleme_qgis import _el_plani

    print("Ön cephe: İrdeleme ve erişim noktaları Ağ sayfasındaki aracın çıktısıdır")
    _el_plani(tmpdir, "oc")
    c = _baglam()
    _ = c.ag
    konutlar = c.konutlar
    yollar = _yollar(c)
    poly = _doldur(_katman("Polygon", c.krs, ["idx:integer"]), [(k.geom, [i]) for i, k in enumerate(konutlar)])
    r = _kos(OnCepheBulucuAlgorithm(), {"INPUT_POLYGONS": poly, "INPUT_ROADS": yollar, "MAX_DISTANCE": 100.0,
                                         "OUTPUT_LINES": "memory:", "OUTPUT_POINTS": "memory:"})
    alg = {int(f["idx"]): f.geometry().asPoint() for f in r["OUTPUT_POINTS"].getFeatures()}
    fark = max(float(np.hypot(alg[i].x() - k.on_cephe.nokta[0], alg[i].y() - k.on_cephe.nokta[1]))
               for i, k in enumerate(konutlar))
    _ok("konut ön cephe noktaları ön cephe algoritmasının noktalarıyla aynı (0 m)", len(alg) == len(konutlar) == 3
        and fark < 1e-6, f"{fark}")
    # ada ağırlık merkezi ya da iç nokta değil: servis noktası ada sınırındadır
    _ok("servis noktası ada sınırı üzerinde (iç nokta ya da ağırlık merkezi değil)",
        all(QgsGeometry(k.geom.constGet().boundary()).distance(QgsGeometry.fromPointXY(QgsPointXY(*k.on_cephe.nokta))) < 1e-6
            and k.geom.centroid().distance(QgsGeometry.fromPointXY(QgsPointXY(*k.on_cephe.nokta))) > 10
            for k in konutlar))
    _ok("konut adası: tek ön cephe noktası, nüfusu bölünmez (tek erişim girişi); donatı adası: ilk giriş klasik ön cephe "
        "noktası, cephe girişleri onun ardından (yola bakan bütün cephe)",
        all(len(k.erisim) == 1 and len(k.girisler) == 1 for k in konutlar)
        and all(len(t.erisim) >= 1 and t.girisler[0] is t.on_cephe and len(t.erisim) == len(t.girisler)
                for t in c.tesisler) and any(len(t.erisim) >= 2 for t in c.tesisler))

    # İrdeleme ve erişim hesabı sınır örneklemesine (erisim.sinir_noktalari) ve iç noktaya başvurmaz
    asil, cagri = er.sinir_noktalari, []
    er.sinir_noktalari = lambda *a, **k: cagri.append(1) or asil(*a, **k)
    sayac = []
    asil_bul = oc_mod.on_cephe_bul
    oc_mod.on_cephe_bul = lambda *a, **k: sayac.append(1) or asil_bul(*a, **k)
    try:
        ir.calistir("yesil")
        ir.calistir("e2sfca")
        ir.calistir("sosyal")
        ir.calistir("od")
        er.erisim_hesapla()
    finally:
        er.sinir_noktalari = asil
        oc_mod.on_cephe_bul = asil_bul
    _ok("yeşil, e2sfca, sosyal, od ve erisim_hesapla ön cephe işlevini çağırır, sinir_noktalari'na hiç başvurmaz",
        len(sayac) >= 5 and not cagri, f"on_cephe_bul {len(sayac)}, sinir_noktalari {len(cagri)}")
    e = er.erisim_hesapla()
    ada = {a.anahtar[1]: a for a in e.adalar}
    c2 = _baglam()
    c2.ag
    eslesti = all(abs(ada[k.anahtar[1]].on_cephe.nokta[0] - k.on_cephe.nokta[0]) < 1e-6
                  and abs(ada[k.anahtar[1]].on_cephe.nokta[1] - k.on_cephe.nokta[1]) < 1e-6 for k in c2.konutlar)
    _ok("Plan Çiz erişimi (erisim_hesapla) ve İrdeleme aynı ön cephe noktalarını kullanır", eslesti)
    # her iki yer aynı sonucu verir: sosyal irdeleme = erisim_hesapla
    so = ir.calistir("sosyal", ayarlar={"nufus": "ust"})
    egitim = next(k for k in e.kategoriler if k.anahtar == "egitim")
    _ok("İrdeleme 'sosyal' ile erisim_hesapla aynı erişen nüfus payını verir",
        dict(so.ozet)["Eğitim tesisi: erişen nüfus"] == "%" + f"{100 * egitim.nufus_payi:.1f}".replace(".", ","),
        f"{dict(so.ozet)['Eğitim tesisi: erişen nüfus']} {egitim.nufus_payi:.4f}")


def test_hizmet_alani_ag_ile_ayni(tmpdir):
    from pln3113_nip.algorithms.alg_service_areas import ALL_LABEL, ServiceAreasAlgorithm
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.core.on_cephe import on_cephe_bul  # noqa: F401

    print("Hizmet alanı: Ağ sayfası izokron aracının poligonu (3 x 3 ızgara plan)")
    _grid_plani(tmpdir, "grid_a")
    c = _baglam()
    ag = c.ag
    yollar = _yollar(c)
    park = [t for t in c.tesisler if t.kat == "acik_yesil"]
    nokta = _nokta_katmani(c, [(i, t.on_cephe.nokta) for i, t in enumerate(park)])
    bantlar = (200.0, 400.0, 600.0)
    for yontem, ad in ((0, "yol tamponu"), (1, "içbükey zarf"), (3, "ağ ızgarası")):
        r = _kos(ServiceAreasAlgorithm(), {"NETWORK": yollar, "FACILITIES": nokta, "BREAKS": "200, 400, 600",
                                           "METHOD": yontem, "COMBINE": 0, "AREAS": "memory:", "CIRCLES": "memory:",
                                           "EDGES": "memory:", "SUMMARY": "memory:"})
        alg = {f["mesafe_m"]: f for f in r["AREAS"].getFeatures() if f["donati"] == ALL_LABEL}
        h = ag.hizmet_alani([t.on_cephe.erisim() for t in park], bantlar, [t.on_cephe.nokta for t in park], yontem, 35.0)
        fark = max(alg[b].geometry().symDifference(h[b].geometri).area() for b in bantlar)
        _ok(f"{ad}: üç bantta izokron algoritmasının poligonuyla aynı (simetrik fark < 1 m²), pedshed eşit",
            fark < 1.0 and all(abs(alg[b]["pedshed"] - round(h[b].pedshed, 3)) < 1e-9 for b in bantlar)
            and all(h[b].alan_m2 > 0 for b in bantlar), f"fark {fark:.3f} m², alanlar "
            f"{[round(h[b].alan_m2) for b in bantlar]}")
        if yontem == 0:
            tampon_alani = h[400.0].geometri
        elif yontem == 1:
            zarf_alani = h[400.0].geometri
    blok = QgsGeometry.fromPointXY(QgsPointXY(*_blok_merkezi(c, "B10")))
    _ok("yol tamponu blok içini örtmez (blok ortası yola 100 m); içbükey zarf yol ağıyla çevrili blok içini örter",
        not tampon_alani.contains(blok) and zarf_alani.contains(blok),
        f"tampon örter: {tampon_alani.contains(blok)}, zarf örter: {zarf_alani.contains(blok)}")
    # yöntem ayarı İrdeleme'ye ulaşır: yol tamponunda birleşik halkaların birleşimi Ağ aracının alanıyla aynı
    def _birlesik(**ayar):
        y = ir.calistir("yesil", ayarlar=ayar)
        k = next(k for k in y.katmanlar if "hizmet alanı (birleşik)" in k.name())
        return QgsGeometry.unaryUnion([f.geometry() for f in k.getFeatures()]), k
    g0, k0 = _birlesik(hizmet_alani_yontemi=0)
    beklenen = ag.hizmet_alani([t.erisim for t in park], [500.0], [g.nokta for t in park for g in t.girisler], 0, 35.0,
                               tesis_geom=[t.geom for t in park])[500.0].geometri
    _ok("yeşil hizmet alanı (yol tamponu, 3 halka birleşimi) = Ağ izokron alanı, sabit 45 m tampon değil",
        g0.symDifference(beklenen).area() < 1.0, f"{g0.area() / 1e4:.2f} ha")
    g1, _k1 = _birlesik()
    gz, _kz = _birlesik(hizmet_alani_yontemi=1)
    _ok("İrdeleme varsayılanı ağ ızgarası (3): yol tamponundan farklı; blok ortası yola 100 m olduğundan örtülmez "
        "(erişim payı 50 m); içbükey zarf (1) seçilebilir ve blok içini örter",
        ir.VARSAYILAN_AYARLAR["hizmet_alani_yontemi"] == 3 and abs(g1.area() - g0.area()) > 1.0
        and not g1.contains(blok) and gz.contains(blok), f"{g1.area() / 1e4:.2f} ha")
    g35, g70 = _birlesik(hizmet_alani_yontemi=0, hizmet_alani_tampon_m=35.0)[0], _birlesik(
        hizmet_alani_yontemi=0, hizmet_alani_tampon_m=70.0)[0]
    _ok("tampon ayarı çalışır: 70 m tamponlu alan 35 m'den geniş", g70.area() > g35.area() * 1.2,
        f"{g35.area() / 1e4:.1f} ha, {g70.area() / 1e4:.1f} ha")


def test_alg_cokgen_tesis(tmpdir):
    from pln3113_nip.algorithms.alg_service_areas import ALL_LABEL, ServiceAreasAlgorithm

    print("Ağ sayfası 4. İzokron: poligon donatıda 'Çokgen tesis: bütün cephe' İrdeleme ile aynı alanı verir")
    _grid_plani(tmpdir, "grid_p")
    c = _baglam()
    ag = c.ag
    yollar = _yollar(c)
    park = [t for t in c.tesisler if t.kat == "acik_yesil"]
    poli = _doldur(_katman("Polygon", c.krs, ["idx:integer"]), [(t.geom, [i]) for i, t in enumerate(park)])
    bantlar = (200.0, 400.0, 600.0)
    for yontem, ad in ((0, "yol tamponu"), (3, "ağ ızgarası")):
        r = _kos(ServiceAreasAlgorithm(), {"NETWORK": yollar, "FACILITIES": poli, "BREAKS": "200, 400, 600",
                                           "METHOD": yontem, "COMBINE": 0, "CEPHE": True, "AREAS": "memory:",
                                           "CIRCLES": "memory:", "EDGES": "memory:", "SUMMARY": "memory:"})
        alg = {f["mesafe_m"]: f for f in r["AREAS"].getFeatures() if f["donati"] == ALL_LABEL}
        h = ag.hizmet_alani([t.erisim for t in park], bantlar, [g.nokta for t in park for g in t.girisler], yontem, 35.0,
                            tesis_geom=[t.geom for t in park], cap_merkezleri=[t.on_cephe.nokta for t in park])
        fark = max(alg[b].geometry().symDifference(h[b].geometri).area() for b in bantlar)
        _ok(f"{ad}: poligon donatı + bütün cephe = İrdeleme hizmet alanı (simetrik fark < 1 m²), pedshed eşit; tesis poligonu içinde",
            fark < 1.0 and all(abs(alg[b]["pedshed"] - round(h[b].pedshed, 3)) < 1e-9 for b in bantlar)
            and alg[bantlar[0]].geometry().contains(park[0].geom.pointOnSurface()), f"fark {fark:.3f} m²")
    r0 = _kos(ServiceAreasAlgorithm(), {"NETWORK": yollar, "FACILITIES": poli, "BREAKS": "200", "METHOD": 3, "COMBINE": 0,
                                        "CEPHE": False, "AREAS": "memory:", "CIRCLES": "memory:", "EDGES": "memory:",
                                        "SUMMARY": "memory:"})
    kapali = next(r0["AREAS"].getFeatures()).geometry()
    _ok("seçenek kapalıyken eski kural (sınır noktaları): tesis poligonu alana katılmaz",
        not kapali.contains(park[0].geom.pointOnSurface()))


def test_uc_katman(tmpdir):
    import math
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.tests.test_irdeleme_qgis import _katman as ir_katman

    print("Hizmet alanı üç katman: birleşik (halkalar), donatı başına, MPYY etki çapı (3 x 3 ızgara plan)")
    _grid_plani(tmpdir, "grid_c")
    for kod in ("yesil", "sosyal", "izokron"):
        s = ir.calistir(kod)
        birlesik = [k for k in s.katmanlar if "hizmet alanı (birleşik)" in k.name()]
        per = [k for k in s.katmanlar if "hizmet alanı (donatı başına)" in k.name()]
        cember = [k for k in s.katmanlar if "MPYY etki çapı" in k.name()]
        _ok(f"{kod}: kategori başına üç katman (birleşik, donatı başına, etki çapı); birleşik açık, ötekiler gizli",
            len(birlesik) == len(per) == len(cember) >= 1 and not birlesik[0].customProperty(ir.GIZLI_OZELLIK)
            and all(k.customProperty(ir.GIZLI_OZELLIK) for k in per + cember),
            ", ".join(k.name() for k in s.katmanlar))
        for b in birlesik:
            ringler = [f.geometry() for f in b.getFeatures()]
            birim = QgsGeometry.unaryUnion(ringler)
            toplam = sum(g.area() for g in ringler)
            _ok(f"{kod}: {b.name()} halkalar çakışmaz (halka alanları toplamı = birleşim alanı)",
                len(ringler) >= 1 and abs(toplam - birim.area()) <= max(1.0, 1e-6 * birim.area()),
                f"{toplam:.1f} / {birim.area():.1f}")
        _ok(f"{kod}: birleşik katman mesafe bandına göre aralıklı stil",
            all(k.renderer().classAttribute() == "mesafe_m" for k in birlesik))
    # yeşil: tek park, 3 bant (167 / 333 / 500 m): donatı başına 3 nesne, daire yarıçapı 500 m, pedshed alanda
    y = ir.calistir("yesil")
    per = ir_katman(y, "donatı başına")
    cember = ir_katman(y, "etki çapı")
    f = next(cember.getFeatures())
    c_t = _baglam()
    _ = c_t.ag
    park = next(t for t in c_t.tesisler if t.kat == "acik_yesil")
    merkez = f.geometry().boundingBox().center()
    _ok("yeşil: donatı başına 3 bant nesnesi (1 park x 3), etki çapı tam daire (π x 500²), merkezi parkın tek noktalı "
        "ön cephesi",
        per.featureCount() == 3 and cember.featureCount() == 1 and f["yaricap_m"] == 500.0
        and abs(f.geometry().area() - math.pi * 500.0 ** 2) < 0.001 * math.pi * 500.0 ** 2
        and abs(merkez.x() - park.on_cephe.nokta[0]) < 0.5 and abs(merkez.y() - park.on_cephe.nokta[1]) < 0.5,
        f"{f.geometry().area():.0f} {merkez.x():.1f},{merkez.y():.1f} / {park.on_cephe.nokta}")
    dis = max(per.getFeatures(), key=lambda x: x["mesafe_m"])
    _ok("pedshed oranı donatı başına alanda: ağ alanı / daire alanı", abs(dis["pedshed"] - dis["alan_ha"] / dis["daire_ha"]) < 2e-3
        # ada_no alanı var (bu parkta boş: QGIS 3 boşu NULL QVariant, QGIS 4 None döndürür)
        and "ada_no" in dis.fields().names() and any("Pedshed" in k for k, _v in y.ozet), f"{dis['pedshed']}")
    iz = ir.calistir("izokron")
    _ok("izokron tablosunda donatı başına pedshed sütunu; etki çapı katmanı her bant için daire",
        iz.tablo_basliklari[-1] == "Pedshed (donatı ort.)" and all(r[-1] is not None for r in iz.tablo)
        and ir_katman(iz, "MPYY etki çapı").featureCount() == 3 and sorted(
            f["yaricap_m"] for f in ir_katman(iz, "MPYY etki çapı").getFeatures()) == [400.0, 800.0, 1200.0])


def _blok_merkezi(c, ad):
    """Izgara planında blok ortası (B<i><j>): koordinatlar X0, Y0'a göre."""
    from pln3113_nip.tests.test_irdeleme_qgis import X0, Y0
    i, j = int(ad[1]), int(ad[2])
    return X0 + 100 + 200 * i, Y0 + 100 + 200 * j


def test_merkezilik_ve_od(tmpdir):
    from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
    from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.core.ag_analiz import merkezilik, od_hesapla
    from pln3113_nip.core.erisim import KATEGORILER

    print("Merkezilik ve OD: Ağ sayfası araçlarıyla aynı değerler (3 x 3 ızgara plan)")
    _grid_plani(tmpdir, "grid_b")
    c = _baglam()
    ag = c.ag
    yollar = _yollar(c)
    r = _kos(NetworkCentralityAlgorithm(), {"NETWORK": yollar, "COST_FIELD": None, "RADIUS": 800.0, "SAMPLES": 0,
                                            "EDGES": "memory:"})
    alg_e = list(r["EDGES"].getFeatures())
    m = merkezilik(ag, 800.0)
    bc = np.asarray([f["betweenness"] for f in alg_e])
    clo = np.asarray([f["clo_mean"] for f in alg_e])
    _ok("merkezilik: kenar sayısı ve aradalık ile yakınlık değerleri Ağ aracıyla aynı (yuvarlama içinde)",
        len(alg_e) == len(m["betweenness"]) and np.abs(bc - np.round(m["betweenness"], 4)).max() < 1e-9
        and np.abs(clo - np.round(m["clo_mean"], 6)).max() < 1e-9 and bc.max() > 0,
        f"{len(alg_e)} kenar, en yüksek aradalık {bc.max():.1f}")

    s = ir.calistir("merkezilik")
    katman = s.katmanlar[0]
    stiller = set(katman.styleManager().styles())
    _ok("merkezilik irdelemesi: tek çizgi katmanı, 800 m ve bütün ağ için aradalık ve yakınlık adlı stilleri",
        len(s.katmanlar) == 1 and katman.featureCount() == len(alg_e)
        and stiller == {"Aradalık (800 m)", "Yakınlık (800 m)", "Aradalık (n)", "Yakınlık (n)"}
        and katman.name().startswith("İrdeleme · "), str(stiller))
    betn = max(f["betn_800"] for f in katman.getFeatures())
    _ok("merkezilik: normalleştirilmiş aradalığın en yükseği 1; tablo en yüksek 15 aks; özet dolu",
        abs(betn - 1.0) < 1e-3 and 0 < len(s.tablo) <= 15 and len(s.ozet) >= 4, f"{betn} {len(s.tablo)}")

    # OD: konut ön cephe noktalarından park ve eğitim ön cephe noktalarına
    konutlar = c.konutlar
    for _e, anahtar, _ad in KATEGORILER:
        aktif = [t for t in c.tesisler if t.kat == anahtar and t.erisim]
        if not aktif:
            continue
        orij = _nokta_katmani(c, [(i, k.on_cephe.nokta) for i, k in enumerate(konutlar)])
        hedef = _nokta_katmani(c, [(j, t.on_cephe.nokta) for j, t in enumerate(aktif)])
        r = _kos(ODCostMatrixAlgorithm(), {"NETWORK": yollar, "ORIGINS": orij, "ORIGIN_ID": "idx",
                                           "DESTINATIONS": hedef, "DEST_ID": "idx", "COST_FIELD": None, "CUTOFF": 0.0,
                                           "BARRIER_RATIO": 1.35, "OUTPUT_MATRIX": "memory:",
                                           "OUTPUT_ROUTES": "memory:"})
        alg_m = {(int(f["origin_id"]), int(f["dest_id"])): f["net_cost"] for f in r["OUTPUT_MATRIX"].getFeatures()}
        alg_r = {(int(f["origin_id"]), int(f["dest_id"])): f.geometry().length() for f in r["OUTPUT_ROUTES"].getFeatures()}
        od = od_hesapla(ag, [k.erisim for k in konutlar], [t.on_cephe.erisim() for t in aktif], "hepsi")
        od_cok = od_hesapla(ag, [k.erisim for k in konutlar], [t.erisim for t in aktif], "hepsi")
        en = max(abs(alg_m[(i, j)] - float(od["mesafe"][i, j])) for i in range(len(konutlar)) for j in range(len(aktif)))
        rota = max(abs(alg_r[(i, j)] - float(np.hypot(*np.diff(od["rotalar"][(i, j)], axis=0).T).sum()))
                   for (i, j) in alg_r)
        _ok(f"OD ({anahtar}): ağ mesafesi ve rota uzunluğu Ağ OD aracıyla aynı (matris 0,01 m yuvarlama)",
            en < 0.006 and rota < 0.01 and len(alg_r) == len(konutlar) * len(aktif), f"{en:.4f} {rota:.4f}")
        # Donatı hedefinin bütün cephe girişleri: mesafe tek ön cephe noktasından fazla olamaz, rota kazanan girişe gider
        _ok(f"OD ({anahtar}): çok girişli hedef mesafesi tek giriş mesafesinden büyük değil; rota uzunluğu = mesafe - iki yürüyüş",
            bool((od_cok["mesafe"] <= od["mesafe"] + 1e-6).all()) and set(od_cok["rotalar"]) <= set(od["rotalar"]),
            f"{float((od['mesafe'] - od_cok['mesafe']).max()):.1f} m kazanç")

    from pln3113_nip.algorithms.alg_od_matrix import ENGEL_ESIGI, ODCostMatrixAlgorithm
    alg = ODCostMatrixAlgorithm()
    alg.initAlgorithm()
    _ok("Ağ sayfası OD engel eşiği = İrdeleme dolambaç eşiği (1,5), Processing varsayılanı da",
        ENGEL_ESIGI == ir.DOLAMBAC_ESIGI == 1.5
        and alg.parameterDefinition(alg.BARRIER_RATIO).defaultValue() == 1.5)
    o = ir.calistir("od")
    rota_k = next(k for k in o.katmanlar if "OD rotaları" in k.name())
    konut_k = next(k for k in o.katmanlar if "OD:" in k.name())
    # park: 7 konut, eğitim: 7 konut; her konut için kategori başına bir rota. Servis noktaları aynı sokak noktasına oturan
    # bitişik çiftte (konut 4 ve park girişi) rota uzunluğu 0'dır: rota çizgisi yok (mesafe tabloda 40 m = iki yürüyüş)
    _ok("od: kategori başına her konut adası için bir rota (7 konut x 2 kategori; bitişik çiftte sıfır uzunluklu rota yok), kategorili stil",
        rota_k.featureCount() in (13, 14) and rota_k.renderer().classAttribute() == "kategori"
        and {c_.value() for c_ in rota_k.renderer().categories()} == {"acik_yesil", "egitim"}, str(rota_k.featureCount()))
    f0 = next(rota_k.getFeatures())
    _ok("od: rota uzunluğu = ağ mesafesi - iki servis noktasının yola yürüyüşü (2 x 20 m)",
        all(abs(f.geometry().length() - (f["net_m"] - 40.0)) < 0.5 for f in rota_k.getFeatures()),
        f"{f0['net_m']} {f0.geometry().length():.1f}")
    _ok("od: konut katmanı adlı stiller (En uzak kategori, kategori adı), mesafe alanları dolu; tablo her çift için satır",
        {"En uzak kategori", "Açık-yeşil alan"} <= set(konut_k.styleManager().styles())
        and all(f["m_acik_yesil"] is not None for f in konut_k.getFeatures())
        and len(o.tablo) == 14 and dict(o.ozet)["OD çifti (konut x kategori)"] == "14", str(len(o.tablo)))

    # güzergâh doğrusallığı: sınıf alanı sapma oranından türer, eşik ayardan gelir
    sap = [r[7] for r in o.tablo]
    gi = o.tablo_basliklari.index("Güzergâh")      # son sütun eşik dayanağıdır (MPYY md. 12 / varsayım)
    sinif = [r[gi] for r in o.tablo]
    n_dol = sum(x >= 1.5 for x in sap)
    ozet = dict(o.ozet)
    _ok("od: güzergâh sınıfı sapma oranından (doğrudan < 1,2 <= kabul edilebilir < 1,5 <= dolambaçlı); özet sayıları tabloyla aynı",
        all(sn == ir.guzergah_sinifi(x) for x, sn in zip(sap, sinif)) and sum(sn == "dolambaçlı" for sn in sinif) == n_dol
        and ozet["Dolambaçlı güzergâh (sapma >= 1,50)"] == str(n_dol)
        and ozet["Doğrudan güzergâh (sapma < 1,20)"] == str(sum(sn == "doğrudan" for sn in sinif)),
        f"{sorted(set(sinif))} {n_dol}")
    _ok("od: tabloda eşik dayanağı sütunu (bu planda yalnız MPYY md. 12 kategorileri)",
        o.tablo_basliklari[-1] == "Eşik dayanağı" and {r[-1] for r in o.tablo} == {"MPYY md. 12"})
    _ok("od: rota katmanında 'guzergah' alanı, engel = dolambaçlı, 'Güzergâh sınıfı' adlı stil",
        all((f["guzergah"] == "dolambaçlı") == (f["engel"] == 1) for f in rota_k.getFeatures())
        and "Güzergâh sınıfı" in rota_k.styleManager().styles())
    arzu_k = next((k for k in o.katmanlar if "OD arzu hatları" in k.name()), None)
    _ok("od: arzu hatları (Ağ sayfası OD aracı gibi): her çift için iki noktalı kuş uçuşu çizgi, uzunluğu = kuş uçuşu",
        arzu_k is not None and arzu_k.featureCount() == 14
        and all(len(f.geometry().asPolyline()) == 2 and abs(f.geometry().length() - f["kus_ucusu_m"]) < 0.5
                for f in arzu_k.getFeatures())
        and "Güzergâh sınıfı" in arzu_k.styleManager().styles(), str(arzu_k.featureCount() if arzu_k else None))
    o3 = ir.calistir("od", ayarlar={"od_rotalar": False, "od_arzu_hatlari": False})
    adlar3 = [k.name() for k in o3.katmanlar]
    _ok("od: rota ve arzu hattı kutuları kapalıysa o katmanlar üretilmez; tablo ve konut katmanı aynı",
        not any("OD rotaları" in a or "arzu hatları" in a for a in adlar3) and len(o3.tablo) == 14
        and any("OD:" in a for a in adlar3), str(adlar3))
    o2 = ir.calistir("od", ayarlar={"guzergah_dolambac_esigi": 1.01})
    _ok("od: eşik ayarı sınıflamayı değiştirir (1,01: bütün sapmalı çiftler dolambaçlı)",
        sum(r[gi] == "dolambaçlı" for r in o2.tablo) >= n_dol and sum(r[gi] == "dolambaçlı" for r in o2.tablo) == sum(x >= 1.01 for x in [r[7] for r in o2.tablo]),
        str(dict(o2.ozet)))
    try:
        ir.calistir("od", ayarlar={"guzergah_dolambac_esigi": 0.9})
        hata = False
    except ir.IrdelemeHatasi:
        hata = True
    _ok("od: eşik 1 ya da altı reddedilir", hata)


def test_izokron_el_hesabi(tmpdir):
    from pln3113_nip.algorithms.alg_service_areas import ALL_LABEL, ServiceAreasAlgorithm
    from pln3113_nip.core import irdeleme as ir
    from pln3113_nip.tests.test_irdeleme_qgis import _katman as ir_katman
    from pln3113_nip.tests.test_irdeleme_qgis import _el_plani

    print("İzokron irdelemesi: el hesabı planı (K1 320 m, K2 420 m parka)")
    _el_plani(tmpdir, "izo")
    c = _baglam()
    _ = c.ag
    s = ir.calistir("izokron")
    park = ir_katman(s, "Açık-yeşil")
    egitim = ir_katman(s, "Eğitim")
    _ok("izokron: eğitim ve park için ayrı katman (sağlık, ibadet, sosyal-kültürel yok); yalnız ilki açık, "
        "servis noktaları katmanı gizli",
        park is not None and egitim is not None and ir_katman(s, "Ön cephe") is not None
        and len(s.katmanlar) == 7 and s.katmanlar[-1].customProperty(ir.GIZLI_OZELLIK)
        and park.customProperty(ir.GIZLI_OZELLIK) and not egitim.customProperty(ir.GIZLI_OZELLIK),
        ", ".join(k.name() for k in s.katmanlar))
    on_k = ir_katman(s, "Ön cephe")
    turler = [f["tur"] for f in on_k.getFeatures()]
    park_giris = [f for f in on_k.getFeatures() if f["tur"] == "Donatı girişi" and "Açık" in f["kategori"]]
    _ok("servis noktaları: konut adası başına tek nokta; donatının klasik ön cephesi ve cephe girişleri ayrı sınıf, "
        "aynı nokta iki kez yazılmaz",
        turler.count("Konut") <= 3 and turler.count("Donatı") >= 1 and len(park_giris) >= 2
        and len({(round(f.geometry().asPoint().x(), 3), round(f.geometry().asPoint().y(), 3), f["ada_no"])
                 for f in on_k.getFeatures()}) == on_k.featureCount(),
        f"{turler.count('Konut')} konut, {turler.count('Donatı')} donatı, {turler.count('Donatı girişi')} giriş")
    satir = {r[1]: r for r in s.tablo if r[0].startswith("Açık")}
    # Park girişleri bütün cephe boyunca: park (300..400 x 10..110) yola 10 m; K1 en yakın girişe 10 + 250 + 10 = 270 m
    # (eski tek ön cephe noktasında 320 m), K2 10 + 350 + 10 = 370 m (eskiden 420 m, 400 m bandının dışındaydı)
    _ok("park izokronu: 400, 800, 1.200 m bantları; erişen nüfus 83,3 / 83,3 / 83,3 % (bütün cephe girişleriyle K1 270 m, "
        "K2 370 m; tek ön cephe noktasında 320 / 420 m ve ilk bantta %33,3 idi; K3 otoyolsuz yok)",
        sorted(f["mesafe_m"] for f in park.getFeatures()) == [400.0, 800.0, 1200.0]
        and [satir[k][7] for k in ("400 m", "800 m", "1.200 m")] == [83.3, 83.3, 83.3], str(satir))
    _ok("park izokronu birleşik: halka olarak bant sırasıyla, mesafeye göre aralıklı stil",
        [f["mesafe_m"] for f in park.getFeatures()] == [400.0, 800.0, 1200.0]
        and park.renderer().classAttribute() == "mesafe_m" and len(park.renderer().ranges()) == 3)
    poli = _doldur(_katman("Polygon", c.krs, ["idx:integer"]), [(t.geom, [0]) for t in c.tesisler if t.kat == "acik_yesil"])
    yollar = _yollar(c)
    r = _kos(ServiceAreasAlgorithm(), {"NETWORK": yollar, "FACILITIES": poli, "BREAKS": "400, 800, 1200", "CEPHE": True,
                                       "METHOD": 0, "COMBINE": 0, "AREAS": "memory:", "CIRCLES": "memory:",
                                       "EDGES": "memory:", "SUMMARY": "memory:"})
    alg = {f["mesafe_m"]: f for f in r["AREAS"].getFeatures() if f["donati"] == ALL_LABEL}
    s0 = ir.calistir("izokron", ayarlar={"hizmet_alani_yontemi": 0})
    p0 = ir_katman(s0, "Açık-yeşil")
    halkalar = {f["mesafe_m"]: f.geometry() for f in p0.getFeatures()}
    fark = max(QgsGeometry.unaryUnion([g for b, g in halkalar.items() if b <= esik]).symDifference(
        alg[esik].geometry()).area() for esik in halkalar)
    _ok("izokron irdelemesi (yol tamponu): halkaların birikimi Ağ sayfası izokron aracının (poligon donatı, bütün cephe) "
        "poligonuyla aynı, pedshed eşit",
        fark < 1.0 and all(abs(next(f for f in p0.getFeatures() if f["mesafe_m"] == b)["pedshed"]
                               - alg[b]["pedshed"]) < 2e-3 for b in halkalar), f"fark {fark:.3f} m²")
    # bantlar ayardan
    s2 = ir.calistir("izokron", ayarlar={"izokron_bantlari_m": (300.0, 600.0)})
    _ok("izokron bantları ayardan: 300 ve 600 m", sorted({f["mesafe_m"] for f in ir_katman(s2, "Açık-yeşil").getFeatures()})
        == [300.0, 600.0])
    try:
        ir.calistir("izokron", ayarlar={"hizmet_alani_yontemi": 7})
        _ok("geçersiz hizmet alanı yöntemi reddedilir", False)
    except ir.IrdelemeHatasi:
        _ok("geçersiz hizmet alanı yöntemi reddedilir", True)


def run_all(tmpdir):
    test_on_cephe(tmpdir)
    test_hizmet_alani_ag_ile_ayni(tmpdir)
    test_alg_cokgen_tesis(tmpdir)
    test_uc_katman(tmpdir)
    test_merkezilik_ve_od(tmpdir)
    test_izokron_el_hesabi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-irdag-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    Processing.initialize()
    tmpdir = tempfile.mkdtemp(prefix="nip-irdag-")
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

# -*- coding: utf-8 -*-
"""QGIS testleri: plan yol ağını hazırla (core/yol_agi_hazirla.py, algoritma, İrdeleme bağlantısı).

Bozuk sentetik aks katmanı (koordinatlar X0, Y0'a göre, EPSG:5253):
- B1: y = 0, x 0..200 (12 m); aynı geometrinin kopyası (8 m) ve uçları 0,1 ve 0,2 m kayık ters kopyası.
- Yay: CompoundCurve, (200, 0) -> (300, 100), B1'in ucundan başlar.
- Çok parçalı: (300, 100)-(300, 200) ve (300, 200)-(300, 300) tek nesnede.
- Kendine değen: (300, 300), (400, 300), (400, 300), (400, 400), (350, 400), (350, 300) (yinelenen köşe; ucu kendi
  içinde, (350, 300)).
- Sıfır uzunluklu çizgi, boş geometri.
- C1: (0, 0)-(0, -100); C2: (0,2, -100)-(100, -100): uçlar 0,2 m açık.
- X1: (100, -50)-(100, 50) B1'i ortak köşesiz keser (T değil, X).
- O1: otoyol (150, -50)-(150, 50) B1'i ortak köşesiz keser (katlı geçiş, düğüm açılmaz).
- O2: otoyol (30, 0)-(30, 80) B1'in içine ucuyla değer (kavşak, düğüm kalır).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_yol_agi_hazirla_qgis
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

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsFeedback,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
OTOYOL = "ErismeKontrolluKarayoluOtoyol"
SENTETIK_PLAN = r"C:\Users\yusuf\qgis_test\ders_sentetik\out\sentetik_nip.qgz"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _wkt_kaydir(wkt: str) -> str:
    """Göreli koordinatlı WKT'yi X0, Y0'a taşır (sayı çiftleri)."""
    import re

    def f(m):
        return f"{X0 + float(m.group(1)):.4f} {Y0 + float(m.group(2)):.4f}"
    return re.sub(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", f, wkt)


def _kusurlu_katman():
    k = QgsVectorLayer("LineString?crs=EPSG:5253&field=YolTip:string&field=YolGenisligi:double"
                       "&field=mpyy_tur:string&field=fonksiyon:string&field=ad:string", "Yolorta_bozuk", "memory")
    satirlar = [
        ("LineString(0 0, 200 0)", "2DereceYol", 12.0, "B1"),
        ("LineString(0 0, 200 0)", "2DereceYol", 8.0, "B1_kopya"),
        ("LineString(200 0.2, 0 0.1)", "2DereceYol", 8.0, "B1_ters_kayik"),
        ("CompoundCurve(CircularString(200 0, 270.7107 29.2893, 300 100))", "1DereceYol", 16.0, "yay"),
        ("MultiLineString((300 100, 300 200),(300 200, 300 300))", "2DereceYol", 10.0, "cok_parca"),
        ("LineString(300 300, 400 300, 400 300, 400 400, 350 400, 350 300)", "2DereceYol", 10.0, "kendine_degen"),
        ("LineString(50 50, 50 50)", "2DereceYol", 10.0, "sifir_uzunluk"),
        (None, "2DereceYol", 10.0, "bos"),
        ("LineString(0 0, 0 -100)", "2DereceYol", 10.0, "C1"),
        ("LineString(0.2 -100, 100 -100)", "2DereceYol", 10.0, "C2"),
        ("LineString(100 -50, 100 50)", "2DereceYol", 10.0, "X1"),
        ("LineString(150 -50, 150 50)", OTOYOL, 30.0, "O1"),
        ("LineString(30 0, 30 80)", OTOYOL, 30.0, "O2"),
    ]
    ozel = []
    for wkt, tip, gen, ad in satirlar:
        f = QgsFeature(k.fields())
        if wkt is not None:
            f.setGeometry(QgsGeometry.fromWkt(_wkt_kaydir(wkt)))
        f.setAttributes([tip, gen, "Yolorta", "ULAŞIM", ad])
        ozel.append(f)
    k.dataProvider().addFeatures(ozel)
    return k


def _uclar_yakin(katman, x, y, tol=0.15):
    """(x, y)'ye ucu ``tol`` içinde olan parça sayısı (göreli koordinat)."""
    sayi = 0
    for f in katman.getFeatures():
        p = f.geometry().asPolyline()
        for q in (p[0], p[-1]):
            if abs(q.x() - X0 - x) <= tol and abs(q.y() - Y0 - y) <= tol:
                sayi += 1
    return sayi


def _bilesen(katman, tol=0.01):
    from pln3113_nip.core.planx_engine import graphs
    import numpy as np
    koord = [np.asarray([(q.x(), q.y()) for q in f.geometry().asPolyline()]) for f in katman.getFeatures()]
    graf = graphs.build_node_graph(koord, tolerance=tol)
    return graphs.weak_components(graf)[1]


def test_bozuk_katman():
    from pln3113_nip.core.yol_agi_hazirla import yol_agi_hazirla
    k = _kusurlu_katman()
    on = k.featureCount()
    katman, r = yol_agi_hazirla(kaynak=k, tolerans_m=0.5)
    print("   ", r["ozet_metni"])
    _ok("katman bellek katmanı 'Hazır yol ağı', metre KRS'li", katman.name() == "Hazır yol ağı"
        and katman.providerType() == "memory" and katman.crs().authid() == "EPSG:5253")
    _ok("her parça tek parçalı, eğrisiz, iki boyutlu LineString",
        all(f.geometry().wkbType() == QgsWkbTypes.Type.LineString for f in katman.getFeatures()))
    _ok("eğri düzleştirildi (1)", r["egri_duzlestirilen"] == 1, str(r["egri_duzlestirilen"]))
    yay = next(f for f in katman.getFeatures() if f["kaynak_fid"] == next(
        g.id() for g in k.getFeatures() if g["ad"] == "yay"))
    _ok("yay çok köşeli çizgi oldu, uzunluğu yaya yakın (157 m)", len(yay.geometry().asPolyline()) > 8
        and abs(yay.geometry().length() - 157.08) < 0.5, f"{yay.geometry().length():.2f}")
    _ok("yay özellikleri taşındı (YolTip, YolGenisligi, mpyy_tur, fonksiyon)",
        yay["YolTip"] == "1DereceYol" and yay["YolGenisligi"] == 16.0 and yay["mpyy_tur"] == "Yolorta"
        and yay["fonksiyon"] == "ULAŞIM")
    _ok("çok parçalıdan ayrıldı (1 nesne) ve iki parça kaldı", r["cokparcadan_ayrilan"] == 1 and sum(
        1 for f in katman.getFeatures() if f["kaynak_fid"] == next(
            g.id() for g in k.getFeatures() if g["ad"] == "cok_parca")) == 2)
    kd = next(g.id() for g in k.getFeatures() if g["ad"] == "kendine_degen")
    parcalar = [f for f in katman.getFeatures() if f["kaynak_fid"] == kd]
    _ok("kendine değen çizgi değme noktasında bölündü (2 parça), yinelenen köşe temizlendi",
        len(parcalar) == 2 and r["kopya_kose"] >= 1 and r["onarilan_gecersiz"] >= 1,
        f"{len(parcalar)} parça, kopya_kose={r['kopya_kose']}, onarilan={r['onarilan_gecersiz']}")
    _ok("sıfır uzunluklu ve boş geometri atıldı (2)", r["atilan_bos_sifir"] == 2, str(r["atilan_bos_sifir"]))
    b1 = [f for f in katman.getFeatures() if f["YolGenisligi"] == 12.0 and abs(f.geometry().boundingBox().yMaximum() - Y0) < 0.05]
    _ok("kopya ve kayık ters kopya ayıklandı (2); geniş olan (12 m) kaldı",
        r["ayiklanan_kopya"] == 2 and b1 and not any(f["YolGenisligi"] == 8.0 for f in katman.getFeatures()),
        f"ayiklanan={r['ayiklanan_kopya']}")
    _ok("açık uçlar (0,2 m ve kayık kopya uçları) birleştirildi", r["birlestirilen_uc"] >= 3,
        str(r["birlestirilen_uc"]))
    _ok("C1 ve C2 aynı düğümde: (0, -100)'de iki uç", _uclar_yakin(katman, 0.1, -100) == 2)
    _ok("X kesişimi düğümlendi: (100, 0)'da dört kol", _uclar_yakin(katman, 100, 0) == 4,
        str(_uclar_yakin(katman, 100, 0)))
    _ok("otoyol kesişimi (150, 0) düğümlenmedi: o noktada hiçbir parça ucu yok",
        _uclar_yakin(katman, 150, 0) == 0 and r["otoyol_ayri_kesisim"] == 1, str(r["otoyol_ayri_kesisim"]))
    _ok("otoyol ucu kavşağı (30, 0) düğüm kaldı: üç kol", _uclar_yakin(katman, 30, 0) == 3,
        str(_uclar_yakin(katman, 30, 0)))
    _ok("bileşenler: ana ağ + katlı geçen otoyol = 2", r["bilesen_sayisi"] == 2 == _bilesen(katman),
        f"rapor {r['bilesen_sayisi']}, graf {_bilesen(katman)}")
    otoyol_parca = [f for f in katman.getFeatures() if f["YolTip"] == OTOYOL]
    _ok("katlı geçen otoyol tek parça kaldı", sum(1 for f in otoyol_parca if f.geometry().length() > 99) == 1)
    _ok("sonuç parça sayısı katmanla aynı, bileşen sütunu 1..2", r["sonuc_parca"] == katman.featureCount()
        and {f["bilesen"] for f in katman.getFeatures()} == {1, 2})
    _ok("kaynak katman değişmedi (13 nesne, yay hâlâ eğri)", k.featureCount() == on == 13 and any(
        f.hasGeometry() and f.geometry().constGet().hasCurvedSegments() for f in k.getFeatures()))

    # Otoyol hariç: yaya ağı
    katman_y, ry = yol_agi_hazirla(kaynak=k, tolerans_m=0.5, otoyol_haric=True)
    _ok("otoyol hariç: otoyol yok, tek bileşen", ry["otoyol_cikarilan"] == 2 and ry["bilesen_sayisi"] == 1
        and not any(f["YolTip"] == OTOYOL for f in katman_y.getFeatures()),
        f"çıkarılan={ry['otoyol_cikarilan']} bileşen={ry['bilesen_sayisi']}")
    _ok("otoyol hariçte B1 yine X1'de bölündü, (30, 0)'da düğüm yok", _uclar_yakin(katman_y, 100, 0) == 4
        and _uclar_yakin(katman_y, 30, 0) == 0)

    # Tolerans kapalıyken açık uç kalır
    katman_0, r0 = yol_agi_hazirla(kaynak=k, tolerans_m=0.0)
    _ok("tolerans 0: uç birleştirme yok, C2 kopuk kalır", r0["birlestirilen_uc"] == 0
        and r0["bilesen_sayisi"] > r["bilesen_sayisi"], f"bileşen {r0['bilesen_sayisi']}")

    # İptal
    fb = QgsFeedback()
    fb.cancel()
    from pln3113_nip.core.yol_agi_hazirla import YolAgiHatasi, YolAgiIptal
    try:
        yol_agi_hazirla(kaynak=k, geri_bildirim=fb)
        iptal = False
    except YolAgiIptal:
        iptal = True
    _ok("iptal edilen geri bildirim YolAgiIptal verir", iptal)
    bos = QgsVectorLayer("LineString?crs=EPSG:5253&field=YolTip:string", "bos", "memory")
    try:
        yol_agi_hazirla(kaynak=bos)
        hata = False
    except YolAgiHatasi:
        hata = True
    _ok("yol aksı olmayan katman YolAgiHatasi verir", hata)
    cografi = QgsVectorLayer("LineString?crs=EPSG:4326", "cografi", "memory")
    try:
        yol_agi_hazirla(kaynak=cografi)
        hata = False
    except YolAgiHatasi as e:
        hata = "metre" in str(e)
    _ok("coğrafi KRS reddedilir", hata)


def test_ag_algoritmalari():
    """Hazır ağ eklentinin ağ algoritmalarınca kabul edilir; ham bozuk katman edilmez ya da yanlış bağlanır."""
    import processing
    from pln3113_nip.core.yol_agi_hazirla import yol_agi_hazirla
    k = _kusurlu_katman()
    katman, _r = yol_agi_hazirla(kaynak=k, tolerans_m=0.5, otoyol_haric=True)
    try:
        res = processing.run("pln3113:nip_yol_agi_hazirla", {"INPUT": k, "TOLERANCE": 0.5, "OTOYOL_HARIC": False,
                                                              "OUTPUT": "memory:"})
        _ok("Processing algoritması çalışır: çıktı katman, rapor metni, parça ve bileşen sayısı",
            res["OUTPUT"].featureCount() == res["SEGMENT_SAYISI"] > 10 and res["BILESEN_SAYISI"] == 2
            and "Yol ağı hazır" in res["RAPOR"], f"{res['SEGMENT_SAYISI']}, {res['BILESEN_SAYISI']}")
    except Exception as e:  # noqa: BLE001
        _ok("Processing algoritması çalışır", False, repr(e))
    try:
        res = processing.run("pln3113:nip_space_syntax", {"NETWORK": katman, "OUTPUT": "memory:"})
        _ok("Space Syntax hazır ağı kabul eder", res["OUTPUT"].featureCount() > 0)
    except Exception as e:  # noqa: BLE001
        sd = processing.createAlgorithmDialog if False else None  # noqa: F841
        _ok("Space Syntax hazır ağı kabul eder", False, repr(e)[:200])


def test_planx():
    """PlanX 'Prepare Network' hazır ağı kabul eder (PlanX kuruluysa; PLANX_YOLU ortam değişkeni PlanX
    klasörünün üst klasörünü verir)."""
    import importlib
    ek = os.environ.get("PLANX_YOLU")
    if ek and ek not in sys.path:
        sys.path.insert(0, ek)
    try:
        importlib.import_module("planx.algorithms.alg_prepare_network")
        from planx.provider import PlanXProvider
    except Exception:  # noqa: BLE001
        print("  [SKIP] PlanX kurulu değil: Prepare Network denemesi atlandı")
        return
    import processing
    from pln3113_nip.core.yol_agi_hazirla import yol_agi_hazirla
    reg = QgsApplication.processingRegistry()
    saglayici = None
    if reg.algorithmById("planx:preparenetwork") is None:
        saglayici = PlanXProvider()
        reg.addProvider(saglayici)
    try:
        ham = _kusurlu_katman()
        try:
            processing.run("planx:preparenetwork", {"INPUT": ham, "OUTPUT": "memory:"})
            print("    ham bozuk katman PlanX'te hata vermedi")
        except Exception as e:  # noqa: BLE001
            print("    ham bozuk katman PlanX'te:", str(e).strip().splitlines()[0][:160])
        katman, r = yol_agi_hazirla(kaynak=ham, tolerans_m=0.5, otoyol_haric=True)
        res = processing.run("planx:preparenetwork", {"INPUT": katman, "OUTPUT": "memory:"})
        bil = len({f["component"] for f in res["OUTPUT"].getFeatures()})
        _ok("PlanX Prepare Network hazır (otoyolsuz) ağı kabul eder; parça sayısı değişmez (zaten düğümlü)",
            res["OUTPUT"].featureCount() == katman.featureCount(),
            f"{res['OUTPUT'].featureCount()} / {katman.featureCount()}")
        _ok("PlanX çıktısında bileşen sayısı bizimkiyle aynı", bil == r["bilesen_sayisi"], f"{bil} / {r['bilesen_sayisi']}")
        katman2, r2 = yol_agi_hazirla(kaynak=ham, tolerans_m=0.5)
        res2 = processing.run("planx:preparenetwork", {"INPUT": katman2, "OUTPUT": "memory:"})
        _ok("PlanX otoyol dahil ağı kabul eder; katlı geçişi kendisi düğümler (sınır: +2 parça)",
            res2["OUTPUT"].featureCount() == katman2.featureCount() + r2["otoyol_ayri_kesisim"] * 2,
            f"{res2['OUTPUT'].featureCount()} / {katman2.featureCount()}")
    finally:
        if saglayici is not None:
            reg.removeProvider(saglayici)


def test_sentetik_plan():
    """100 ha sentetik plan: hazırlık temiz planda bir şeyi bozmaz, süre ve irdeleme uyarısı."""
    if not os.path.exists(SENTETIK_PLAN):
        print("  [SKIP] sentetik plan bu makinede yok")
        return
    from pln3113_nip.core import irdeleme, nip_birlesik
    from pln3113_nip.core.yol_agi_hazirla import yol_agi_hazirla
    p = QgsProject.instance()
    p.clear()
    if not p.read(SENTETIK_PLAN):
        _ok("sentetik plan açıldı", False)
        return
    nip_birlesik.birlesik_katmanlarini_izle()
    t0 = time.perf_counter()
    katman, r = yol_agi_hazirla(p)
    sure = time.perf_counter() - t0
    print(f"    {r['ozet_metni']}  ({sure:.2f} s; {r['uzunluk_km']:.2f} km)")
    _ok("100 ha plan: akslar hazırlandı", katman.featureCount() > 0 and r["sonuc_parca"] == katman.featureCount())
    _ok("100 ha plan: süre 5 sn altında", sure < 5.0, f"{sure:.2f} s")
    _ok("100 ha plan: temiz planda eğri, geçersiz, kopya, sıfır uzunluk yok",
        all(r[a] == 0 for a in ("egri_duzlestirilen", "onarilan_gecersiz", "ayiklanan_kopya", "atilan_bos_sifir",
                               "cokparcadan_ayrilan")), r["ozet_metni"])
    t0 = time.perf_counter()
    s = irdeleme.calistir("ulasim", p)
    print(f"    irdeleme ulasim: {time.perf_counter() - t0:.2f} s")
    _ok("irdeleme: temiz planda hazırlık uyarısı eklenmez",
        not any("hesaptan önce hazırlandı" in u for u in s.uyarilar), str(s.uyarilar))


def run_all(tmpdir):
    test_bozuk_katman()
    test_ag_algoritmalari()
    test_planx()
    test_irdeleme_uyarisi()
    test_erisim_hazirlik()
    test_sentetik_plan()
    test_dock()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def _bozuk_plan(tmp):
    """Yolorta'sında sıfır uzunluklu aks, eğri ve T kavşağı olan boş birleşik plan; proje döner."""
    from qgis.core import QgsVectorLayerUtils
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmp, "bozuk.gpkg")
    create_nip_workspace(gpkg, crs="EPSG:5253", schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    ca = cizgi.fields()
    cizgi.startEditing()
    for wkt in ("LineString(0 0, 600 0)", "CompoundCurve(CircularString(600 0, 650 50, 700 0))",
                "LineString(600 0, 600 -100)", "LineString(600 0, 600 0)"):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(
            cizgi, QgsGeometry.fromWkt(_wkt_kaydir(wkt)),
            {ca.indexOf("fonksiyon"): "İKİNCİ DERECE YOL", ca.indexOf("YolTip"): "2DereceYol"}))
    cizgi.commitChanges()
    return project


def test_erisim_hazirlik():
    """Donatı erişimi (Plan Çiz ve İrdeleme'nin sosyal donatısı) yaya ağını aynı hazırlıktan geçirir."""
    from pln3113_nip.core import erisim as er
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    tmp = tempfile.mkdtemp(prefix="nip-yah-er-")
    try:
        project = _bozuk_plan(tmp)
        yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        rapor = {}
        akslar = er.yurunebilir_akslar(yollar["Yolorta"], project, rapor)
        _ok("erişim: geçersiz aks onarılır, sıfır uzunluklu aks atılır, kalan akslar geçerli",
            not eksik and akslar and rapor.get("atilan_bos_sifir", 0) >= 1 and rapor.get("onarilan_gecersiz", 0) >= 1
            and all(g.isGeosValid() and g.length() > 0 for g in akslar), f"{len(akslar)} aks {rapor}")
        krs = yollar["Yolorta"].crs() if hasattr(yollar["Yolorta"], "crs") else None
        ag = er.YayaAgi(akslar, krs or QgsProject.instance().crs(), [], 1.0)
        _ok("erişim: hazır akslardan yaya ağı kurulur", len(ag.xy) > 0, f"{len(ag.xy)} düğüm")
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)


def test_irdeleme_uyarisi():
    """Bozuk Yolorta'lı planda irdeleme hazırlık düzeltmelerini uyarı satırı olarak bildirir."""
    from pln3113_nip.core import irdeleme
    tmp = tempfile.mkdtemp(prefix="nip-yah-")
    try:
        project = _bozuk_plan(tmp)
        s = irdeleme.calistir("ulasim", project)
        satir = [u for u in s.uyarilar if "hesaptan önce hazırlandı" in u]
        _ok("irdeleme: geçersiz ve sıfır uzunluklu aks uyarı satırında", len(satir) == 1
            and "geçersiz çizgi onarıldı" in satir[0] and "atıldı" in satir[0], str(s.uyarilar))
        _ok("irdeleme: ağ kuruldu (ulaşım ağı katmanı var)", any("Yol ağı" in k.name() for k in s.katmanlar))
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)


def test_dock():
    """Ağ sayfasındaki "Plandan yol ağı hazırla": katman Ulaşım ve ağ analizleri / Ağ grubunda, kutularda seçili."""
    from pln3113_nip.tests.test_dock_qgis import Rig
    tmp = tempfile.mkdtemp(prefix="nip-yah-dock-")
    rig = None
    try:
        project = _bozuk_plan(tmp)
        rig = Rig()
        d = rig.dock
        _ok("dock: düğme Ağ sayfasının başında", d.btn_yol_agi_hazirla.text() == "Plandan yol ağı hazırla")
        d._on_yol_agi_hazirla()
        katmanlar = project.mapLayersByName("Hazır yol ağı")
        _ok("dock: 'Hazır yol ağı' katmanı eklendi", len(katmanlar) == 1 and katmanlar[0].featureCount() >= 3)
        if katmanlar:
            k = katmanlar[0]
            grup = project.layerTreeRoot().findGroup(d.AG_GRUBU)
            alt = grup.findGroup("Ağ") if grup is not None else None
            _ok("dock: katman 'Ulaşım ve ağ analizleri / Ağ' grubunda", alt is not None and alt.findLayer(k.id()) is not None)
            kutular = [getattr(d, a) for a in d._YOL_AGI_KUTULARI]
            _ok("dock: yol ağı kutularında seçili (A/B'nin B'si hariç)", all(c.currentLayer() is k for c in kutular)
                and d.cmb_scen_road_b.currentLayer() is not k)
            _ok("dock: özet etiketi görünür ve rapor metnini taşır", not d.lbl_yol_agi_ozet.isHidden()
                and "Yol ağı hazır" in d.lbl_yol_agi_ozet.text(), d.lbl_yol_agi_ozet.text()[:80])
            d._on_yol_agi_hazirla()
            _ok("dock: ikinci koşu öncekinin yerine geçer", len(project.mapLayersByName("Hazır yol ağı")) == 1)
        project.clear()
        rig.boxes.shown.clear()
        d._on_yol_agi_hazirla()
        _ok("dock: plan yokken uyarı penceresi, katman eklenmez", any(b[0] == "warning" for b in rig.boxes.shown)
            and not project.mapLayersByName("Hazır yol ağı"), str(rig.boxes.shown))
    finally:
        if rig is not None:
            rig.close()
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-yah-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    plugins_dir = os.path.join(QgsApplication.prefixPath(), "python", "plugins")
    if os.path.exists(plugins_dir) and plugins_dir not in sys.path:
        sys.path.append(plugins_dir)
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    reg = QgsApplication.processingRegistry()
    if reg.providerById("native") is None:
        reg.addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    provider = None
    if reg.providerById("pln3113") is None:
        from pln3113_nip.provider import NipProvider
        provider = NipProvider()
        reg.addProvider(provider)
    try:
        return run_all(profile.name)
    finally:
        QgsProject.instance().clear()
        if provider is not None:
            reg.removeProvider(provider)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

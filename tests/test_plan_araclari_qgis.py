# -*- coding: utf-8 -*-
"""QGIS değer testleri: Plan Çiz yardımcı araçları ve stil boyacısı.

- Dönel kavşak ve kavşak adası PASİF YEŞİL ALAN olur, kavşak bilgisi KavsakTuru'nda; ada yol
  platformundan oyulur ve yol ağı yeniden kurulunca (tam ve yerel) oyuk kalır, ada çoğalmaz.
- Stil boyacısı fonksiyonu ve plan niteliklerini aktarır, adanın adını aktarmaz; önceki kullanımın
  kodları silinir. Resmî şemada ada stilin tablosuna geçer.
- Paralel yol, yolu uzatma, enkesit aktarma, yol silme; ada bölme, birleştirme, yeşil şerit; bilgi.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_araclari_qgis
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

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []
COK_YUKSEK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ÇOK YÜKSEK (401 KİŞİ/HA ÜSTÜNDE)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) in ("", "NULL", "None")


def _platform(alan):
    return QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])


def test_kavsak_adalari(tmpdir):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara, _line

    print("Dönel kavşak ve kavşak adası: pasif yeşil alan, platformdan oyulur")
    alan, cizgi, _ = _izgara(tmpdir, "kavsak", 3)
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    orta = QgsPointXY(X0 + 50 + ARALIK, Y0 + 50 + ARALIK)
    daire, merkez = pa.donel_kavsak_adasi(k["Yolorta"], QgsPointXY(orta.x() + 4, orta.y() - 3), 4.0)
    s = pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
    ada = [f for f in alan.getFeatures() if f["KavsakTuru"] == pa.DONEL_KAVSAK]
    _ok("dönel kavşak: tıklanan yere en yakın düğümde 4 m'lik orta ada, PASİF YEŞİL ALAN, kavşak bilgisi ayrı nitelikte",
        merkez.distance(orta) < 1e-6 and len(ada) == 1 and ada[0]["fonksiyon"] == pa.PASIF_YESIL
        and ada[0]["mpyy_tur"] == "AcikYesilAlan" and ada[0]["YesilTip"] == "PasifYesilAlan"
        and abs(s["oyulan_m2"] - daire.area()) < 0.5, str(s))
    _ok("orta ada yol platformundan oyuldu (çakışma yok)", _platform(alan).intersection(daire).area() < 0.01)
    ucgen = QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + 50 + 2 * ARALIK + x, Y0 + 50 + ARALIK + y)
                                        for x, y in ((-2, 2), (2, 2), (0, -2), (-2, 2))]])
    pa.kavsak_adasi_ekle(ucgen, pa.KAVSAK_ADASI)
    adalar_once = sum(1 for f in alan.getFeatures() if not f["mpyy_tur"])
    s = yol_agini_guncelle()
    kavsaklar = [f for f in alan.getFeatures() if not _bos(f["KavsakTuru"])]
    _ok("yol ağı baştan kurulunca adalar yerinde kalır, platformdan oyuk kalır, yeni ada üretilmez",
        len(kavsaklar) == 2 and _platform(alan).intersection(daire).area() < 0.01
        and _platform(alan).intersection(ucgen).area() < 0.01 and s["yeni_ada"] == 0
        and sum(1 for f in alan.getFeatures() if not f["mpyy_tur"]) == adalar_once
        and all(abs(f.geometry().area() - g.area()) < 0.5 for f, g in zip(
            sorted(kavsaklar, key=lambda f: f.geometry().area()), sorted([ucgen, daire], key=lambda g: g.area()))),
        f"{len(kavsaklar)} {s['yeni_ada']}")
    # Yakındaki aks bükülünce yerel kurma da oyuğu korur.
    from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik
    from pln3113_nip.tests.test_yol_agi_qgis import _orta_dikey
    hedef, c, y1, y2 = _orta_dikey(cizgi, 0.5)
    eski = {hedef.id(): (QgsGeometry(hedef.geometry()), yari_genislik(profil_alanlardan(hedef)))}
    cizgi.startEditing()
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c + 10, (y1 + y2) / 2), (c, y2)]))
    cizgi.commitChanges()
    s = yol_agini_guncelle(eski=eski)
    _ok("yerel kurma (pencere orta adaya değer) da oyuğu korur", s["yerel"] and
        _platform(alan).intersection(daire).area() < 0.01, str({a: v for a, v in s.items() if a != "hata"}))
    return alan, cizgi


def test_stil_boyacisi(alan):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver

    print("Stil boyacısı")
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    a, b, c = adalar[0], adalar[1], adalar[2]
    adalara_fonksiyon_ver(COK_YUKSEK, hedefler=[(alan, [a.id()])],
                          ek_nitelik={"Emsal": 2.5, "YapiYuksekligi": 30.0, "Adi": "A Adası"})
    adalara_fonksiyon_ver("EĞİTİM ALANI", hedefler=[(alan, [c.id()])])
    kaynak = alan.getFeature(a.id())
    kaynak_kodu = kaynak["GelismeKonutAlaniYogunluk"]
    stil = pa.stil_al(alan, kaynak)
    pa.stil_uygula(stil, alan, b.id())
    pa.stil_uygula(stil, alan, c.id())
    sonuc = [alan.getFeature(i) for i in (b.id(), c.id())]
    _ok("fonksiyonsuz adaya ve eğitim adasına stil aktarıldı: fonksiyon, tür kodu, emsal, yükseklik",
        all(f["fonksiyon"] == stil["fonksiyon"] and f["mpyy_tur"] == "GelismeKonut"
            and f["GelismeKonutAlaniYogunluk"] == kaynak_kodu and f["Emsal"] == 2.5 and f["YapiYuksekligi"] == 30.0
            for f in sonuc), str([(f["fonksiyon"], f["Emsal"]) for f in sonuc]))
    _ok("adanın adı aktarılmaz, önceki kullanımın kodu (EgitimTesisTip) silinir",
        all(_bos(f["Adi"]) for f in sonuc) and _bos(sonuc[1]["EgitimTesisTip"]), str(sonuc[1]["EgitimTesisTip"]))
    try:
        pa.stil_al(alan, alan.getFeature(adalar[3].id()))
        hata = None
    except ValueError as exc:
        hata = str(exc)
    _ok("fonksiyonsuz adadan stil alınmaz (açık uyarı)", hata is not None and "fonksiyon" in hata, str(hata))
    katman, f = pa.ada_bul(alan.getFeature(a.id()).geometry().pointOnSurface().asPoint())
    _ok("ada_bul tıklanan adayı bulur; bilgi özeti fonksiyon, alan ve emsali verir",
        f is not None and f.id() == a.id() and "Emsal: 2.5" in pa.ada_bilgisi(katman, f)
        and stil["fonksiyon"] in pa.ada_bilgisi(katman, f), pa.ada_bilgisi(katman, f) if f else "")


def test_yol_araclari(alan, cizgi):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.mpyy_road import YolProfili
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _line

    print("Yol araçları: paralel yol, uzat, enkesit aktar, sil")
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    yolorta = k["Yolorta"]
    # Alttaki yatay yolun paraleli, 40 m yukarıda, yalnız iki dikey yol arasında (x = 60..190).
    taban = _line([(60, 50), (190, 50)])
    par = pa.paralel_aks(taban, QgsPointXY(X0 + 100, Y0 + 70), 40.0)
    _ok("paralel aks tıklanan yanda, 40 m uzakta", abs(par.distance(taban) - 40.0) < 1e-6
        and par.boundingBox().yMinimum() > Y0 + 50, f"{par.distance(taban):.3f}")
    once = sum(1 for _ in yolorta.getFeatures())
    pa.yol_ekle_parcala(par, YolProfili())
    _ok("paralel yol platformuyla yazıldı", _platform(alan).contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 90)))
        and sum(1 for _ in yolorta.getFeatures()) == once + 1)
    # Uç dikey yollara 10 m kısa: uzatınca iki ucu da dikey akslara değer.
    yeni = max(yolorta.getFeatures(), key=lambda f: f.id())
    akslar = [f.geometry() for f in yolorta.getFeatures() if f.id() != yeni.id()]
    g, uzama = pa.aks_uzat(yeni.geometry(), akslar, QgsPointXY(X0 + 62, Y0 + 90))
    g, uzama2 = pa.aks_uzat(g, akslar, QgsPointXY(X0 + 188, Y0 + 90))
    pl = g.asPolyline()
    _ok("yolu uzat: iki uç doğrultusunda ilk kesilen aksa (sol 10 m; sağdaki dikey aks önceki testte bükülü)",
        abs(uzama - 10.0) < 1e-6 and uzama2 > 10.0
        and all(min(a.distance(QgsGeometry.fromPointXY(QgsPointXY(u))) for a in akslar) < 1e-6 for u in (pl[0], pl[-1])),
        f"{uzama:.3f} {uzama2:.3f}")
    # Enkesit aktar: 1. derece refüjlü enkesit bir parçadan diğerine.
    hedef, d = pa.en_yakin_aks(yolorta, QgsPointXY(X0 + 125, Y0 + 50.5), 2.0)
    kaynak, _d = pa.en_yakin_aks(yolorta, QgsPointXY(X0 + 125, Y0 + 200.5), 2.0)
    yolorta_alt = getattr(yolorta, "layer", yolorta)
    yolorta_alt.startEditing()
    for ad, v in (("fonksiyon", "BİRİNCİ DERECE YOL"), ("YolTip", "1DereceYol"), ("SolSeritSayisi", 2),
                  ("SagSeritSayisi", 2), ("RefujGenisligi", 4.0)):
        yolorta_alt.changeAttributeValue(kaynak.id(), yolorta_alt.fields().indexOf(ad), v)
    yolorta_alt.commitChanges()
    kaynak = yolorta_alt.getFeature(kaynak.id())
    pa.enkesit_uygula(yolorta, hedef.id(), pa.enkesit_al(yolorta_alt, kaynak))
    h = yolorta_alt.getFeature(hedef.id())
    _ok("enkesit aktar: yol tipi, şerit, refüj ve genişlik aynı", h["YolTip"] == "1DereceYol" and h["RefujGenisligi"] == 4.0
        and h["SolSeritSayisi"] == 2 and h["YolGenisligi"] == kaynak["YolGenisligi"], f"{h['YolGenisligi']}")
    pa.yol_sil(yolorta, max(yolorta.getFeatures(), key=lambda f: f.id()).id())
    s = yol_agini_guncelle()
    _ok("yol sil: aks silinince ağ kurulur, paralel yolun platformu kalkar",
        not _platform(alan).contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 90))) and not s["hata"],
        str(s["hata"]))


def test_ada_araclari(alan):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _line

    print("Ada araçları: böl, birleştir, yeşil şerit")
    ada = next(f for f in alan.getFeatures() if not f["mpyy_tur"]
               and f.geometry().contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 275))))
    alan_once = ada.geometry().area()
    n = pa.ada_bol(alan, ada.id(), _line([(125, 190), (125, 360)]))
    parcalar = [f for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().intersects(ada.geometry())
                and f.geometry().intersection(ada.geometry()).area() > 10]
    _ok("ada böl: iki ayrı satır, alan korunur", n == 2 and len(parcalar) == 2
        and abs(sum(f.geometry().area() for f in parcalar) - alan_once) < 1.0,
        f"{n} {[round(f.geometry().area()) for f in parcalar]} / {round(alan_once)}")
    birlesik = pa.ada_birlestir(alan, [p.id() for p in parcalar])
    _ok("ada birleştir: komşu iki ada tek adada, alan korunur", abs(birlesik.area() - alan_once) < 1.0
        and sum(1 for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().intersects(ada.geometry())
                and f.geometry().intersection(ada.geometry()).area() > 10) == 1, f"{birlesik.area():.1f}")
    s = pa.yesil_serit(alan, parcalar[0].id(), 5.0)
    yesil = [f for f in alan.getFeatures() if f["fonksiyon"] == pa.PASIF_YESIL and _bos(f["KavsakTuru"])
             and f.geometry().intersects(ada.geometry())]
    _ok("yeşil şerit: ada kenarında 5 m pasif yeşil şerit, ada içe küçülür, toplam alan aynı",
        len(yesil) == 1 and abs(s["serit_m2"] + s["ada_m2"] - alan_once) < 1.0 and s["serit_m2"] > 0, str(s))


def test_resmi_stil(tmpdir):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _line

    print("Resmî şema: stil boyacısı ve kavşak adası")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_stil.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    alanlar = yo.fields()
    uzun = 2 * ARALIK + 100
    yo.startEditing()
    for i in range(3):
        c = 50 + i * ARALIK
        for pts in ([(-50, c), (uzun, c)], [(c, -50), (c, uzun)]):
            yo.addFeature(QgsVectorLayerUtils.createFeature(yo, _line(pts), {alanlar.indexOf("YolTip"): "2DereceYol"}))
    yo.commitChanges()
    yol_agini_guncelle()
    ara = imar_adalari_katmani(project, olustur=False)
    adalar = sorted(ara.getFeatures(), key=lambda f: f.id())
    sonuc = adalara_fonksiyon_ver(COK_YUKSEK, project, hedefler=[(ara, [adalar[0].id()])],
                                  ek_nitelik={"YogunlukDeger": 450.0})
    konut = find_mpyy_layer("GelismeKonut", project)
    kaynak = next(konut.getFeatures())
    stil = pa.stil_al(konut, kaynak)
    pa.stil_uygula(stil, ara, adalar[1].id(), project)
    yeni = [f for f in konut.getFeatures()]
    _ok("tablodan adanın fonksiyonu okunur; stil ara katmandaki adayı GelismeKonut tablosuna taşır, yoğunluk değeri de geçer",
        sonuc["ada"] == 1 and stil["fonksiyon"] == COK_YUKSEK and len(yeni) == 2
        and all(f["YogunlukDeger"] == 450.0 for f in yeni) and ara.featureCount() == 2, f"{stil['fonksiyon']} {len(yeni)}")
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    daire, _m = pa.donel_kavsak_adasi(k["Yolorta"], QgsPointXY(X0 + 50 + ARALIK, Y0 + 50 + ARALIK), 4.0)
    pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK, project)
    yesil = find_mpyy_layer("AcikYesilAlan", project)
    yol_agini_guncelle()
    diger = find_mpyy_layer("DigerYolNesneleri", project)
    platform = QgsGeometry.unaryUnion([f.geometry() for f in diger.getFeatures()])
    _ok("resmî şemada orta ada AcikYesilAlan tablosunda (PasifYesilAlan, KavsakTuru), ağ kurulunca oyuk kalır",
        any(f["KavsakTuru"] == pa.DONEL_KAVSAK and f["YesilTip"] == "PasifYesilAlan" for f in yesil.getFeatures())
        and platform.intersection(daire).area() < 0.01)
    project.clear()


def test_harita_araclari(tmpdir):
    """Gerçek fare olaylarıyla: dönel kavşak, stil boyacısı (kaynak + iki ada), ada böl, mesafe."""
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, QPoint, QSize, Qt
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.maptools.plan_araclari_tool import ARACLAR, SIRA_1, SIRA_2, PlanAraci, arac_simgesi
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _iface, _izgara

    print("Harita araçları (fare olaylarıyla)")
    alan, cizgi, _ = _izgara(tmpdir, "harita", 3)
    iface = _iface()
    canvas = iface.mapCanvas()
    canvas.resize(QSize(1000, 1000))
    canvas.setDestinationCrs(cizgi.crs())
    canvas.setLayers([cizgi, alan])
    canvas.setExtent(alan.extent())
    canvas.refresh()

    def tikla(arac, x, y, dugme=Qt.MouseButton.LeftButton):
        p = canvas.getCoordinateTransform().transform(QgsPointXY(X0 + x, Y0 + y))
        e = QgsMapMouseEvent(canvas, QEvent.Type.MouseButtonRelease, QPoint(int(round(p.x())), int(round(p.y()))),
                             dugme, dugme, Qt.KeyboardModifier.NoModifier)
        arac.canvasReleaseEvent(e)

    _ok("12 araç iki sırada, her birinin simgesi var; stil boyacısı ayrı",
        len(SIRA_1) == 6 and len(SIRA_2) == 6 and len(set(SIRA_1 + SIRA_2)) == 12 and "boyaci" in ARACLAR
        and all(not arac_simgesi(k).isNull() for k in ARACLAR))
    donel = PlanAraci(iface, "donel", lambda: 6.0)
    donel.activate()
    tikla(donel, 50 + ARALIK + 3, 50 + ARALIK + 2)
    ada = [f for f in alan.getFeatures() if f["KavsakTuru"] == pa.DONEL_KAVSAK]
    _ok("dönel kavşak aracı: tıklayınca 6 m'lik orta ada", len(ada) == 1
        and abs(ada[0].geometry().area() - 3.14159 * 36) < 2.0, str([round(f.geometry().area(), 1) for f in ada]))
    donel.deactivate()

    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.geometry().centroid().asPoint().x()
                    * 1e6 + f.geometry().centroid().asPoint().y())
    kaynak, hedef1, hedef2 = adalar[0], adalar[1], adalar[2]
    adalara_fonksiyon_ver(COK_YUKSEK, hedefler=[(alan, [kaynak.id()])], ek_nitelik={"Emsal": 3.0})
    boyaci = PlanAraci(iface, "boyaci")
    boyaci.activate()
    for f in (kaynak, hedef1, hedef2):
        p = f.geometry().pointOnSurface().asPoint()
        tikla(boyaci, p.x() - X0, p.y() - Y0)
    boyanan = [alan.getFeature(f.id()) for f in (hedef1, hedef2)]
    _ok("stil boyacısı: kaynağa, sonra iki adaya tıklanınca ikisi de çok yüksek yoğunluk konut, emsal 3",
        all(f["fonksiyon"] == COK_YUKSEK and f["Emsal"] == 3.0 for f in boyanan),
        str([(f["fonksiyon"], f["Emsal"]) for f in boyanan]))
    tikla(boyaci, 0, 0, Qt.MouseButton.RightButton)
    _ok("sağ tık boyacıda yeni kaynak ister", boyaci.kaynak is None)
    boyaci.deactivate()

    bol = PlanAraci(iface, "ada_bol")
    bol.activate()
    c = adalar[3].geometry().centroid().asPoint()
    alan_once = adalar[3].geometry().area()
    tikla(bol, c.x() - X0, c.y() - Y0 - 80)
    tikla(bol, c.x() - X0, c.y() - Y0 + 80)
    tikla(bol, 0, 0, Qt.MouseButton.RightButton)
    parcalar = [f for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().intersects(adalar[3].geometry())
                and f.geometry().intersection(adalar[3].geometry()).area() > 10]
    _ok("ada böl aracı: iki tıklık çizgi, sağ tık: iki ada", len(parcalar) == 2
        and abs(sum(f.geometry().area() for f in parcalar) - alan_once) < 1.0, str(len(parcalar)))
    bol.deactivate()
    olc = PlanAraci(iface, "mesafe")
    mesajlar = []
    olc.mesaj.connect(mesajlar.append)
    olc.activate()
    tikla(olc, 0, 0)
    tikla(olc, 30, 40)
    olc.canvasMoveEvent(QgsMapMouseEvent(canvas, QEvent.Type.MouseMove, QPoint(10, 10), Qt.MouseButton.NoButton,
                                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    _ok("mesafe ölç: iki nokta arası 50 m durum çubuğunda (imleçle canlı uzar)",
        any(m.startswith("Mesafe: ") and abs(float(m.split()[1]) - 50.0) < 1.0 for m in mesajlar)  # piksele yuvarlanan tık
        and abs(float(mesajlar[-1].split()[1]) - 50.0) > 1.0, str(mesajlar[-3:]))
    olc.deactivate()
    canvas.setLayers([])


def run_all(tmpdir):
    alan, cizgi = test_kavsak_adalari(tmpdir)
    test_stil_boyacisi(alan)
    test_yol_araclari(alan, cizgi)
    test_ada_araclari(alan)
    test_resmi_stil(tmpdir)
    test_harita_araclari(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-plan-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-plan-")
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

# -*- coding: utf-8 -*-
"""QGIS değer testleri: Plan Çiz yardımcı araçları ve stil boyacısı.

- Dönel kavşak ve kavşak adası PASİF YEŞİL ALAN olur, kavşak bilgisi KavsakTuru'nda; ada yol
  platformundan oyulur ve yol ağı yeniden kurulunca (tam ve yerel) oyuk kalır, ada çoğalmaz.
- Stil boyacısı fonksiyonu ve plan niteliklerini aktarır, adanın adını aktarmaz; önceki kullanımın
  kodları silinir. Resmî şemada ada stilin tablosuna geçer.
- Paralel yol, yolu uzatma, enkesit aktarma, yol silme; ada bölme, birleştirme, yeşil şerit; bilgi.
- v1.13 çizim yardımcıları: dik yol, uzat/kırp, adayı eşit böl, plan sınırını ötele, ölçmede son parça
  ve yön; Yol Çiz açı kilidi adımı. Her araç tek Ctrl+Z ile geri alınır.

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
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _line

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

    from pln3113_nip.maptools.plan_araclari_tool import PALET, palet_simgesi, palet_sembolu, simge_ortalama_rengi
    renkler = {f: simge_ortalama_rengi(palet_simgesi(f)) for _k, f in PALET}
    from pln3113_nip.core.ek2_kiyas import esle
    from pln3113_nip.maptools.plan_araclari_tool import PALET_GRUPLARI
    ek2 = dict(PALET_GRUPLARI)["Ek-2 donatı (NİP)"]
    _ok("palet: 27 düğmenin fonksiyonu katalogda, her birinin e-Plan sembolü var, simgeler ayırt edilir; Ek-2 grubu altı "
        "NİP kategorisinin hepsini kapsar", all(pa.fonksiyon_satiri(pa.palet_coz(f)[0]) is not None and palet_sembolu(f) is not None
                                                 for f in renkler) and len(set(renkler.values())) >= 12
        and {esle(f)[0] for _k, f in ek2} == {"EGITIM", "SAGLIK", "SOSYAL_KULTUREL", "IBADET", "YESIL_ALAN",
                                              "TEKNIK_ALTYAPI"}, f"{len(set(renkler.values()))} renk")
    egitim = PlanAraci(iface, "boyaci", palet="EĞİTİM ALANI")
    egitim.activate()
    p = hedef1.geometry().pointOnSurface().asPoint()
    tikla(egitim, p.x() - X0, p.y() - Y0)
    h = alan.getFeature(hedef1.id())
    _ok("palet fırçası: tıklanan konut adası EĞİTİM ALANI olur, konut kodu ve emsal silinir",
        h["fonksiyon"] == "EĞİTİM ALANI" and h["EgitimTesisTip"] == "EgitimAlani"
        and _bos(h["GelismeKonutAlaniYogunluk"]) and _bos(h["Emsal"]), f"{h['fonksiyon']} {h['Emsal']}")
    egitim.deactivate()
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


def test_plan_bilancosu(tmpdir):
    from pln3113_nip.core.ek2_kiyas import esle
    from pln3113_nip.core.plan_bilancosu import ek2_ozeti, plan_bilancosu, rapor_yaz
    from pln3113_nip.maptools.mpyy_road_tool import ada_fonksiyonlari, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Plan bilançosu: brüt yapı alanından alt-üst nüfus")
    alan, cizgi, _ = _izgara(tmpdir, "bilanco", 3)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    orta = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
    park = "PARK VE YEŞİL ALAN"  # yerel donatı (mesire, rekreasyon gibi kent ölçekli yeşil brüt alana girmez)
    assert (esle(park) or ("",))[0] == "YESIL_ALAN" and park in {s["fonksiyon"] for s in ada_fonksiyonlari()}
    adalara_fonksiyon_ver(orta, hedefler=[(alan, [adalar[0].id(), adalar[1].id()])])
    adalara_fonksiyon_ver(orta, hedefler=[(alan, [adalar[2].id()])], ek_nitelik={"YogunlukDeger": 300.0})
    adalara_fonksiyon_ver(park, hedefler=[(alan, [adalar[3].id()])])
    b = plan_bilancosu()
    konut_m2 = sum(k.alan_m2 for k in b.konut)
    pay = b.donati_m2 + b.ic_yol_m2
    oran = 1 + pay / konut_m2
    _ok("üç konut adası; park yerel donatı, bütün yollar ikinci derece (iç yol)",
        len(b.konut) == 3 and abs(b.donati_m2 - b.kullanim[park][0]) < 1e-6 and abs(b.ic_yol_m2 - b.yol_m2) < 1e-3
        and b.yol_m2 > 0, f"konut {konut_m2:.0f} donatı {b.donati_m2:.0f} yol {b.yol_m2:.0f}")
    beklenen_alt = sum(k.alan_m2 * oran / 10000 * (300 if k.deger else 121) for k in b.konut)
    beklenen_ust = sum(k.alan_m2 * oran / 10000 * (300 if k.deger else 250) for k in b.konut)
    _ok("alt-üst nüfus = brüt yapı alanı (konut + park + yol payı) x yoğunluk; YogunlukDeger 300 kademeyi geçer",
        abs(b.alt_nufus - beklenen_alt) < 0.5 and abs(b.ust_nufus - beklenen_ust) < 0.5
        and abs(b.brut_m2 - (konut_m2 + pay)) < 0.5, f"{b.alt_nufus:.0f}-{b.ust_nufus:.0f}")
    _ok("karşılaştırma: yalnız konut adası üzerinden nüfus daha az",
        b.ust_nufus_konut < b.ust_nufus and abs(b.ust_nufus_konut * oran - b.ust_nufus) < 0.5)
    b2 = plan_bilancosu(donati_dahil=False, yol_dahil=False)
    _ok("donatı ve yol payı kapatılınca brüt = konut alanı", abs(b2.brut_m2 - konut_m2) < 0.5
        and abs(b2.ust_nufus - b.ust_nufus_konut) < 0.5)
    # Planlama birimi yalnız park adasını kapsıyor: o birimde konut yok, payı dağıtılamaz ve uyarılır.
    from qgis.core import QgsFeature, QgsVectorLayer
    birim = QgsVectorLayer("Polygon?crs=EPSG:5253&field=ad:string", "birim", "memory")
    f = QgsFeature(birim.fields())
    f.setGeometry(alan.getFeature(adalar[3].id()).geometry().buffer(1.0, 4))
    birim.dataProvider().addFeature(f)
    b3 = plan_bilancosu(bolge_katmani=birim)
    _ok("planlama birimi: konutsuz birimin donatı payı dağıtılmaz, uyarılır; konutlar kendi (birim dışı) payını alır",
        any("konut adası yok" in u for u in b3.uyarilar) and b3.brut_m2 < b.brut_m2,
        f"{b3.brut_m2:.0f} < {b.brut_m2:.0f} {[u[:40] for u in b3.uyarilar]}")
    ozet = ek2_ozeti(b)
    yesil = next(r for r in ozet if r[0].startswith("AÇIK"))
    _ok("Ek-2 özeti plan nüfusuyla: yeşil alan satırı parkın alanını taşır", abs(yesil[1] - b.kullanim[park][0]) < 1.0
        and yesil[2] > 0, str([(r[0][:12], round(r[3])) for r in ozet]))
    yol = rapor_yaz(os.path.join(tmpdir, "plan_raporu"), b, ozet)
    import openpyxl
    wb = openpyxl.load_workbook(yol)
    nufus = wb["Nüfus"]
    sutun = [c.value for c in nufus[1]].index("Üst nüfus") + 1  # sütun sırası değişebilir (Konut payı eklendi)
    _ok("plan raporu Excel: arazi kullanımı, nüfus, Ek-2 ve otopark sayfaları; nüfus toplamı bilançoyla aynı",
        wb.sheetnames == ["Arazi kullanımı", "Nüfus", "Ek-2 (NİP)", "Otopark (varsayım)"]
        and nufus.cell(nufus.max_row, sutun).value == round(b.ust_nufus), str(wb.sheetnames))
    from pln3113_nip.core.plan_bilancosu import otopark_ozeti
    oto = {r[0]: r[1] for r in wb["Otopark (varsayım)"].iter_rows(values_only=True) if r and r[0]}
    oz = otopark_ozeti(b)
    _ok("otopark sayfası: planda otopark yok, ihtiyaç üst nüfus x 200/1000 x %15 x 20 m²",
        oto["Plandaki otopark alanı"] == 0 and oto["Tahmini ihtiyaç"] == round(b.ust_nufus * 0.2 * 0.15 * 20)
        and oto["Tahmini ihtiyaç"] == round(oz["ihtiyac_m2"]) and "yasal gereklilik değildir" in oto["Kaynak ve not"],
        str(oto))


def test_panel_bilanco():
    """Panel: Hesapla özeti yazar; Ek-2 Kıyas'ta "Plandan" senaryo nüfusunu planın üst nüfusuyla doldurur."""
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu
    from pln3113_nip.tests.test_dock_qgis import Rig, pump

    print("Panel: plan bilançosu ve Ek-2 'Plandan'")
    beklenen = plan_bilancosu()
    rig = Rig()
    try:
        dock = rig.dock
        dock.btn_bilanco.click()
        pump(0.1)
        metin = dock.lbl_bilanco.text()
        ust = f"{beklenen.ust_nufus:,.0f}".replace(",", ".")
        _ok("Hesapla: konut ve brüt alan, alt-üst nüfus, Ek-2 açığı", ust in metin and "brüt yapı alanı" in metin
            and "Ek-2" in metin, metin[:160])
        _ok("özette genel otopark satırı varsayımıyla ve 'yasal standart değil' notuyla",
            "Genel otopark: planda" in metin and "yasal standart değil" in metin and "200 otomobil/1000 kişi" in metin,
            metin[-260:])
        from unittest import mock
        from qgis.PyQt.QtWidgets import QDialog
        with mock.patch.object(QDialog, "exec", lambda _self: 0):  # kipli pencere testi bekletmesin (vazgeç)
            dock.btn_otopark_varsayim.click()
        pencere = getattr(dock, "_otopark_penceresi", None)
        from qgis.PyQt.QtWidgets import QDoubleSpinBox
        kutular = pencere.findChildren(QDoubleSpinBox) if pencere is not None else []
        _ok("Otopark varsayımları penceresi dört kutuyla, varsayılan değerler ve ipuçlarıyla kurulur",
            len(kutular) == 4 and sorted(k.value() for k in kutular) == [0.0, 15.0, 20.0, 200.0]
            and all(k.toolTip() for k in kutular), str([k.value() for k in kutular]))
        pencere.close()
        from qgis.PyQt.QtWidgets import QAbstractButton
        dugme = next(d for d in dock.findChildren(QAbstractButton) if d.property("ek2_senaryo") == "revizyon")
        dugme.click()
        pump(0.1)
        _ok("Ek-2 'Plandan': revizyon senaryosunun nüfusu planın üst nüfusu",
            dock._ek2_girdiler["revizyon"]["nufus"].value() == int(round(beklenen.ust_nufus)),
            str(dock._ek2_girdiler["revizyon"]["nufus"].value()))
        from pln3113_nip.maptools.plan_araclari_tool import PALET
        palet = [k for k in dock._plan_dugmeleri if k.startswith("palet:")]
        kavsak = [k for k in dock._plan_dugmeleri if k.startswith("kavsak:")]
        _ok("Plan Çiz'de 15 çizim yardımcısı (üç sıra), stil boyacısı, 27 palet düğmesi (5 gelişme, 5 yerleşik konut, "
            "8 Ek-2 donatı, 3 çalışma, 6 teknik altyapı) ve 5 kavşak çözümü düğmesi (4 tip ve kaldır)", len(PALET) == 27 and len(palet) == 27
            and len(kavsak) == 5 and len(dock._plan_dugmeleri) == 16 + 27 + 5, str(len(dock._plan_dugmeleri)))
        # Canlı: bir konut adasına YogunlukDeger 400 girilip kaydedilince özet kendiliğinden yenilenir
        # (Plan Çiz sayfası görünürken, son kayıttan 3 sn sonra).
        from pln3113_nip.core import plan_araclari as pa
        dock.set_page(dock.main_stack.indexOf(dock._plan_sayfasi))
        alan = pa.ada_katmanlari()[0]
        konut = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut" and _bos(f["YogunlukDeger"]))
        alan.startEditing()
        alan.changeAttributeValue(konut.id(), alan.fields().indexOf("YogunlukDeger"), 400.0)
        alan.commitChanges()
        pump(3.5)
        yeni = f"{plan_bilancosu().ust_nufus:,.0f}".replace(",", ".")
        _ok("canlı özet: plan katmanı kaydedilince nüfus kendiliğinden yenilenir", yeni != ust
            and yeni in dock.lbl_bilanco.text(), f"{ust} -> {yeni}")
    finally:
        rig.close()
        # Eklenti kaldırılırken Kontrol'ün nip_* işlevleri de kaldırılır; sonraki testler için geri kayıt.
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_ada_no(tmpdir):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.ada_no import ADA_NO, etiket_kur, numarala
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _izgara, _line

    print("Ada numaralandırma")
    alan, cizgi, _ = _izgara(tmpdir, "adano", 3)
    s = numarala(onek="A")
    adalar = [f for f in alan.getFeatures() if not f["mpyy_tur"]]

    def no_ile(no):
        return next(f for f in alan.getFeatures() if f[ADA_NO] == no)
    c = {f[ADA_NO]: f.geometry().centroid().asPoint() for f in adalar}
    _ok("4 ada A1-A4: soldan sağa, yukarıdan aşağıya (A1 sol üst, A2 sağ üst, A3 sol alt)",
        s["numaralanan"] == 4 and set(c) == {"A1", "A2", "A3", "A4"} and c["A1"].x() < c["A2"].x()
        and c["A1"].y() > c["A3"].y() and abs(c["A1"].y() - c["A2"].y()) < 1, str({k: (round(v.x() - X0), round(v.y() - Y0)) for k, v in c.items()}))
    a2 = no_ile("A2")
    pa.ada_bol(alan, a2.id(), _line([(c["A2"].x() - X0, 190), (c["A2"].x() - X0, 360)]))
    parcalar = [f for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().intersects(a2.geometry())
                and f.geometry().intersection(a2.geometry()).area() > 10]
    _ok("bölünen adanın büyük parçası numarayı korur, yeni parça numarasız",
        sorted(str(f[ADA_NO]) for f in parcalar) in (["A2", "NULL"], ["A2", "None"]), str([f[ADA_NO] for f in parcalar]))
    s2 = numarala(onek="A")
    _ok("yeniden numaralandırma yalnız boş adaya sıradaki numarayı verir (A5), diğerleri korunur",
        s2["numaralanan"] == 1 and s2["korunan"] == 4 and any(f[ADA_NO] == "A5" for f in alan.getFeatures()))
    daire = QgsGeometry.fromPointXY(QgsPointXY(X0 + 200, Y0 + 200)).buffer(4, 16)
    pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
    numarala(onek="A")
    _ok("kavşak adası numaralanmaz", all(_bos(f[ADA_NO]) for f in alan.getFeatures() if not _bos(f["KavsakTuru"])))
    from qgis.core import QgsPalLayerSettings, QgsRuleBasedLabeling
    once = alan.labeling().rootRule().clone() if isinstance(alan.labeling(), QgsRuleBasedLabeling) else None
    if once is None:  # katmanda etiket yoksa bir tane konur: korunduğu sınansın
        once = QgsRuleBasedLabeling.Rule(None)
        k = QgsRuleBasedLabeling.Rule(QgsPalLayerSettings())
        k.setDescription("ÖNCEKİ")
        once.appendChild(k)
        alan.setLabeling(QgsRuleBasedLabeling(once.clone()))
        alan.setLabelsEnabled(True)
    onceki = [r.description() for r in once.children()]
    etiket_kur(alan)
    etiket_kur(alan)  # ikinci kez: kural çoğalmaz
    kurallar = [r.description() for r in alan.labeling().rootRule().children()]
    _ok("ada no etiketi kural olarak eklenir, öbür etiket kuralları korunur, ikinci kurulumda çoğalmaz",
        kurallar.count("ADA NO") == 1 and all(o in kurallar for o in onceki) and len(kurallar) == len(onceki) + 1,
        f"{len(onceki)} -> {len(kurallar)}")


def test_plan_farki(tmpdir):
    from qgis.core import QgsFeature, QgsRectangle, QgsVectorLayer
    from pln3113_nip.core.plan_farki import BOS, excel_yaz, fark_katmani, plan_farki

    print("Meri - revizyon farkı")
    X, Y = 500000.0, 4200000.0

    def katman(ad, nesneler):
        k = QgsVectorLayer("Polygon?crs=EPSG:5253&field=kullanim:string", ad, "memory")
        for (x0, y0, x1, y1), a in nesneler:
            f = QgsFeature(k.fields())
            f.setGeometry(QgsGeometry.fromRect(QgsRectangle(X + x0, Y + y0, X + x1, Y + y1)))
            f.setAttributes([a])
            k.dataProvider().addFeature(f)
        return k
    meri = katman("meri", [((0, 0, 100, 100), "KONUT"), ((100, 0, 200, 100), "TARIM")])
    rev = katman("rev", [((0, 0, 100, 100), "KONUT"), ((100, 0, 150, 100), "KONUT"), ((150, 0, 200, 100), "PARK"),
                         ((200, 0, 250, 100), "PARK")])
    fark = plan_farki(meri, "kullanim", rev, "kullanim")
    g = {k: round(v) for k, v in fark.gecis.items()}
    _ok("geçişler: konut kalır 1 ha, tarım→konut 0,5 ha, tarım→park 0,5 ha, yeni park 0,5 ha",
        abs(g.get(("KONUT", "KONUT"), 0) - 10000) < 30 and abs(g.get(("TARIM", "KONUT"), 0) - 5000) < 20
        and abs(g.get(("TARIM", "PARK"), 0) - 5000) < 20 and abs(g.get((BOS, "PARK"), 0) - 5000) < 20, str(g))
    _ok("değişen alan 1,5 ha; kullanım farkı tarım -1 ha", abs(fark.degisen_m2 - 15000) < 50
        and any(a == "TARIM" and abs(d + 10000) < 30 for a, _m, _r, d in fark.kullanim_farki()))
    kesik = plan_farki(meri, "kullanim", rev, "kullanim",
                       QgsGeometry.fromRect(QgsRectangle(X, Y, X + 125, Y + 100)))
    _ok("sınır geometri olarak verilebilir (plan onama sınırı): x 125'te kesilir, değişen 0,25 ha",
        abs(kesik.degisen_m2 - 2500) < 20 and abs(kesik.toplam_m2 - 12500) < 50,
        f"{kesik.degisen_m2:.0f} {kesik.toplam_m2:.0f}")
    k = fark_katmani(fark, rev.crs())
    _ok("değişiklik katmanı: 3 değişen parça, geçişe göre kategorili", k.featureCount() == 3
        and len(k.renderer().categories()) == 3, str(k.featureCount()))
    import openpyxl
    wb = openpyxl.load_workbook(excel_yaz(os.path.join(tmpdir, "fark"), fark))
    _ok("Excel: kullanım farkı, geçiş matrisi, değişen alanlar", wb.sheetnames == [
        "Kullanım farkı", "Geçiş matrisi (ha)", "Değişen alanlar"])


def test_yol_agi_kalanlar(tmpdir):
    from qgis.core import QgsRectangle
    from pln3113_nip.maptools.yol_agi_izleyici import SINIRDA_KES_OZELLIGI, ag_durumu, yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara, _line

    print("Yol ağı: eski veri uyarısı, plan sınırında kesme, küçük parça Kontrolü")
    alan, cizgi, _ = _izgara(tmpdir, "kalan", 3)
    _ok("güncel ağda uyarı yok", ag_durumu() is None, str(ag_durumu()))
    cizgi.startEditing()  # eski sürüm gibi: bölünmemiş uzun aks (ağ izleyicisiz eklenir)
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line([(125, -50), (125, 400)]),
                                                       {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    durum = ag_durumu()
    _ok("kesişimlerde bölünmemiş aks: 'Yol Ağını Onar' uyarısı", durum is not None and "bölünmemiş" in durum, str(durum))
    yol_agini_guncelle()
    _ok("onarımdan sonra uyarı kalkar", ag_durumu() is None, str(ag_durumu()))
    # Plan sınırı ağın içinde: kesme açıkken platform ve ada kenarı sınırda biter.
    sinir = QgsGeometry.fromRect(QgsRectangle(X0 + 0, Y0 + 0, X0 + 2 * ARALIK + 50, Y0 + 2 * ARALIK + 50))
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, sinir, {alan.fields().indexOf("fonksiyon"): "PLAN ONAMA SINIRI"}))
    alan.commitChanges()
    QgsProject.instance().writeEntry(*SINIRDA_KES_OZELLIGI, True)
    yol_agini_guncelle()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    kenar = QgsGeometry.unaryUnion([f.geometry() for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"])
    _ok("sınırda kesme: platform ve ada kenarları sınırın dışına taşmaz",
        platform.difference(sinir.buffer(0.01, 2)).area() < 0.01 and kenar.difference(sinir.buffer(0.01, 2)).length() < 0.01,
        f"{platform.difference(sinir).area():.2f} m² {kenar.difference(sinir).length():.2f} m")
    QgsProject.instance().writeEntry(*SINIRDA_KES_OZELLIGI, False)
    yol_agini_guncelle()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    _ok("kesme kapalıyken platform sınırın dışına uzanır", platform.difference(sinir).area() > 100)
    # 20 m²'lik refüj parçası ve 20 m²'lik konut adası: yalnız konut uyarı alır.
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    kare = QgsGeometry.fromRect(QgsRectangle(X0 + 600, Y0 + 600, X0 + 605, Y0 + 604))
    kare2 = QgsGeometry.fromRect(QgsRectangle(X0 + 620, Y0 + 600, X0 + 625, Y0 + 604))
    alan.startEditing()
    refuj = QgsVectorLayerUtils.createFeature(alan, kare, {alan.fields().indexOf("fonksiyon"): "REFÜJ"})
    alan.addFeature(refuj)
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, kare2, {}))
    alan.commitChanges()
    def bul(g):  # katman çok parçalı: equals yerine konum ve alan
        return next(f for f in alan.getFeatures() if f.geometry().intersects(g.centroid())
                    and abs(f.geometry().area() - g.area()) < 0.01)
    kucuk_konut = bul(kare2)
    adalara_fonksiyon_ver("GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)",
                          hedefler=[(alan, [kucuk_konut.id()])])
    yol_parca = bul(kare)
    konut_parca = alan.getFeature(kucuk_konut.id())
    _ok("Kontrol: 20 m² yol platformu parçası 'çok küçük parça' almaz, 20 m² konut adası alır",
        yol_parca["mpyy_tur"] == "DigerYolNesneleri" and "çok küçük" not in str(yol_parca["Kontrol"])
        and "çok küçük" in str(konut_parca["Kontrol"]), f"{yol_parca['mpyy_tur']} | {konut_parca['Kontrol']}")


def test_statuler(tmpdir):
    """Statü arazi kullanımı değildir: bilançoya, Ek-2'ye, plan farkına girmez; Kontrol'de çakışma sayılmaz."""
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.ek2_kiyas_qgis import senaryo_alanlari
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu
    from pln3113_nip.core.plan_farki import plan_farki
    from pln3113_nip.core.statu import MUDAHALE
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _izgara

    print("Statüler: müdahale sınırları ve diğerleri")
    alan, cizgi, _ = _izgara(tmpdir, "statu", 3)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    orta = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
    adalara_fonksiyon_ver(orta, hedefler=[(alan, [adalar[0].id(), adalar[1].id()])])
    adalara_fonksiyon_ver("PARK VE YEŞİL ALAN", hedefler=[(alan, [adalar[2].id()])])
    once = plan_bilancosu()
    once_ek2 = sorted(a for a, _m in senaryo_alanlari(alan, "fonksiyon")[0])
    adlar = {f for _h, f in MUDAHALE}
    _ok("statü listesi: üç müdahale sınırı, askeri yasak bölge, sit, afete maruz, özel proje, etaplama var; "
        "arazi kullanımı (ör. ASKERİ ALAN) yok", adlar <= {s["fonksiyon"] for s in pa.statu_fonksiyonlari()}
        and {"ASKERİ YASAK VE GÜVENLİK BÖLGESİ", "KENTSEL SİT ALANI", "AFETE MARUZ BÖLGE", "ÖZEL PROJE ALANI SINIRI",
             "ETAPLAMA SINIRI"} <= {s["fonksiyon"] for s in pa.statu_fonksiyonlari()}
        and "ASKERİ ALAN" not in {s["fonksiyon"] for s in pa.statu_fonksiyonlari()})
    # Seçili iki konut adasından K statüsü
    alan.selectByIds([adalar[0].id(), adalar[1].id()])
    birlesim = pa.secili_adalarin_birlesimi()
    k = pa.statu_ekle("MEVCUT PLANDAKİ DURUMU KORUNACAK ALAN SINIRI", birlesim)
    alan.removeSelection()
    sts = [f for f in alan.getFeatures() if f["mpyy_tur"] == "MudahaleSiniri"]
    _ok("K statüsü seçili adalardan: MudahaleSiniri, kod alanı dolu, alan iki adanın toplamı",
        len(sts) == 1 and str(sts[0]["MudahaleSiniriTip"]) not in ("", "NULL", "None")
        and abs(k["alan_m2"] - (adalar[0].geometry().area() + adalar[1].geometry().area())) < 1.0,
        f"{sts[0]['MudahaleSiniriTip'] if sts else None} {k['alan_m2']}")
    # Elle çizilmiş sağlıklaştırma ve sit alanı (adaları ve yolu kaplar)
    kapsam = QgsGeometry.fromRect(alan.extent())
    pa.statu_ekle("SAĞLIKLAŞTIRMA ALANI SINIRI", kapsam)
    pa.statu_ekle("KENTSEL SİT ALANI", kapsam)
    sonra = plan_bilancosu()
    _ok("plan bilançosu statülerden etkilenmez (konut, donatı, nüfus, kullanım dağılımı aynı)",
        abs(sonra.ust_nufus - once.ust_nufus) < 1e-6 and abs(sonra.donati_m2 - once.donati_m2) < 1e-6
        and set(sonra.kullanim) == set(once.kullanim), f"{once.ust_nufus:.0f} / {sonra.ust_nufus:.0f}")
    alanlar_ek2, _s, uyarilar = senaryo_alanlari(alan, "fonksiyon")
    _ok("Ek-2 kıyası statüleri saymaz (sağlıklaştırma 'sağlık' donatısı olmaz) ve uyarır",
        sorted(a for a, _m in alanlar_ek2) == once_ek2 and any("statü" in u for u in uyarilar), str(uyarilar))
    fark = plan_farki(alan, "fonksiyon", alan, "fonksiyon")
    _ok("plan farkında statüler yok", not any(m in adlar or "SİT" in m for (m, _r) in fark.gecis), str(list(fark.gecis)[:4]))
    konut = alan.getFeature(adalar[0].id())
    _ok("Kontrol: statünün altındaki ada çakışma sayılmaz", "çakışma" not in str(konut["Kontrol"]),
        str(konut["Kontrol"]))
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine, build_distance_area
    da = build_distance_area(alan.crs(), QgsProject.instance().transformContext())[0]
    nesneler = [f for f in alan.getFeatures() if f.hasGeometry() and f["mpyy_tur"] != "DigerYolNesneleri"]
    _i, ozet = NipCalculatorEngine.calculate(nesneler, alan.fields(), "fonksiyon", 65000, da)
    statusuz = [f for f in nesneler if f["mpyy_tur"] not in ("MudahaleSiniri", "SitAlanlari")]
    _i2, ozet2 = NipCalculatorEngine.calculate(statusuz, alan.fields(), "fonksiyon", 65000, da)
    _ok("NİP & DOP hesabı: statüler alana, nüfusa ve DOP'a girmez, uyarılır",
        abs(ozet["toplam_ust_nufus"] - ozet2["toplam_ust_nufus"]) < 1e-6
        and any("statü" in str(u) for u in ozet.get("uyarilar", [])),
        f"{ozet['toplam_ust_nufus']} / {ozet2['toplam_ust_nufus']}")
    statu_kontrol = [str(f["Kontrol"]) for f in alan.getFeatures() if f["mpyy_tur"] in ("MudahaleSiniri", "SitAlanlari")]
    _ok("Kontrol: statü nesnesi ada ve yolla çakışma uyarısı almaz", statu_kontrol and
        all("çakışma" not in k for k in statu_kontrol), str(statu_kontrol[:2]))


def _gx(x, y):
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0
    return QgsPointXY(X0 + x, Y0 + y)


def _orneklem(cizgi, adim=0.5):
    """Çizginin köşeleri ve her ``adim`` metrede bir noktası."""
    pts = [QgsPointXY(v.x(), v.y()) for v in cizgi.vertices()]
    d = 0.0
    while d < cizgi.length():
        pts.append(QgsPointXY(cizgi.interpolate(d).asPoint()))
        d += adim
    return pts


def test_cizim_yardimcilari_saf():
    """v1.13 çizim yardımcılarının saf geometri işlevleri."""
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.tests.test_yol_agi_qgis import _line

    print("Çizim yardımcıları (saf işlevler): dik yol, uzat/kırp, eşit böl, sınır ötele, ölçme")
    # Dik yol: döndürülmüş, kırık aks; noktadan aksa inen dik ve aks üzerinden verilen uzunlukta dik.
    aks = _line([(0, 0), (120, 0), (200, 60)], aci=23.0)
    p = QgsPointXY(_line([(60, 35)], aci=23.0).vertexAt(0))
    dik = pa.dik_aks(aks, p)
    ayak = QgsPointXY(dik.vertexAt(0))
    _ok("dik yol: noktadan aksa inen dik, ayak aks üzerinde, açı 90° ± 0,01°",
        aks.distance(QgsGeometry.fromPointXY(ayak)) < 1e-6 and abs(pa.kesisme_acisi(dik, aks, ayak) - 90.0) < 0.01
        and abs(dik.length() - 35.0) < 1e-6 and QgsPointXY(dik.vertexAt(1)).distance(p) < 1e-9,
        f"{pa.kesisme_acisi(dik, aks, ayak):.6f}° {dik.length():.4f} m")
    uzerinde = QgsPointXY(_line([(160, 30)], aci=23.0).vertexAt(0))  # ikinci (eğik) parça üzerinde
    yan = QgsPointXY(_line([(130, 60)], aci=23.0).vertexAt(0))
    stub = pa.dik_aks(aks, uzerinde, 40.0, yan)
    uc = QgsPointXY(stub.vertexAt(1))
    _ok("dik yol: aks üzerinden tıklanan yana 40 m, açı 90° ± 0,01°",
        abs(stub.length() - 40.0) < 1e-6 and abs(pa.kesisme_acisi(stub, aks, uzerinde) - 90.0) < 0.01
        and uc.distance(yan) < QgsPointXY(stub.vertexAt(0)).distance(yan),
        f"{pa.kesisme_acisi(stub, aks, uzerinde):.6f}°")
    hatalar = []
    for args in ((QgsPointXY(_line([(-30, 20)], aci=23.0).vertexAt(0)),), (uzerinde, 0.0, yan), (uzerinde, 40.0, None)):
        try:
            pa.dik_aks(aks, *args)
        except ValueError as exc:
            hatalar.append(str(exc))
    _ok("dik yol: ayak aksın dışına düşerse, aks üzerinde uzunluk ya da yan yoksa açık uyarı", len(hatalar) == 3,
        " | ".join(hatalar))

    # Uzat / kırp
    v1, v2 = _line([(100, -50), (100, 0)]), _line([(100, 0), (100, 50)])
    sol = _line([(0, -50), (0, 50)])
    tasan = _line([(10, 0), (112, 0)])
    g, islem, m = pa.aks_uzat_kirp(tasan, [QgsGeometry.unaryUnion([v1, v2]), sol], _gx(111, 1), 20.0)
    yeni_uc = QgsPointXY(g.vertexAt(g.constGet().nCoordinates() - 1))
    _ok("kırp: uç aksı 12 m geçmiş (sınır 20 m): fazlalık kırpılır, yeni uç kesişimde",
        islem == "kirpildi" and abs(m - 12.0) < 1e-6 and yeni_uc.distance(_gx(100, 0)) < 1e-6
        and QgsPointXY(g.vertexAt(0)).distance(_gx(10, 0)) < 1e-9, f"{islem} {m:.4f}")
    g, islem, m = pa.aks_uzat_kirp(tasan, [QgsGeometry.unaryUnion([v1, v2]), sol], _gx(11, 1), 20.0)
    _ok("uzat/kırp: aksı geçmemiş öbür uç ilk kestiği aksa uzar (10 m)",
        islem == "uzatildi" and abs(m - 10.0) < 1e-6 and QgsPointXY(g.vertexAt(0)).distance(_gx(0, 0)) < 1e-6,
        f"{islem} {m:.4f}")
    try:
        pa.aks_uzat_kirp(tasan, [QgsGeometry.unaryUnion([v1, v2])], _gx(111, 1), 5.0)
        hata = None
    except ValueError as exc:
        hata = str(exc)
    _ok("kırp: fazlalık sınırdan uzunsa kırpılmaz (önünde aks yoksa uzatma da yapılmaz, uyarı)", hata is not None,
        str(hata))
    kisa = _line([(10, 0), (80, 0)])
    g1, islem1, m1 = pa.aks_uzat_kirp(kisa, [v1, v2, sol], _gx(79, 0), 20.0)
    g2, m2 = pa.aks_uzat(kisa, [v1, v2, sol], _gx(79, 0))
    _ok("uzat: eski davranış aynı (aks_uzat ile aynı sonuç)", islem1 == "uzatildi" and g1.equals(g2)
        and abs(m1 - m2) < 1e-9 and abs(m1 - 20.0) < 1e-6, f"{m1:.3f}")
    gelen, parca = _line([(0, 0), (100, 0)]), _line([(100, 0), (108, 0)])
    g, islem, m = pa.aks_uzat_kirp(parca, [v1, v2, gelen, sol], _gx(107, 0), 20.0)
    _ok("kırp: düğümlerde bölünmüş ağda kavşağı geçen 8 m'lik taşma parçası bütünüyle kalkar",
        g is None and islem == "silindi" and abs(m - 8.0) < 1e-6, f"{islem} {m}")
    cikmaz = _line([(100, 0), (100, 8)])  # T kavşaktan dik çıkan kısa çıkmaz: sürdüren aks yok, kalkmaz
    try:
        _g, islem, _m = pa.aks_uzat_kirp(cikmaz, [gelen, _line([(100, 0), (250, 0)]), _line([(-50, 30), (300, 30)])],
                                          _gx(100, 7), 20.0)
    except ValueError as exc:
        islem = str(exc)
    _ok("kırp: dik çıkan kısa çıkmaz taşma sayılmaz (önündeki aksa uzar)", islem == "uzatildi", islem)

    # Eşit böl
    for ad, geom, n in (("dikdörtgen", QgsGeometry.fromPolygonXY([[_gx(0, 0), _gx(180, 0), _gx(180, 70), _gx(0, 70),
                                                                    _gx(0, 0)]]), 4),
                        ("döndürülmüş yamuk", QgsGeometry.fromPolygonXY([[QgsPointXY(_line([xy], aci=31).vertexAt(0))
                                                                          for xy in ((0, 0), (200, 0), (170, 90),
                                                                                     (20, 60), (0, 0))]]), 3),
                        ("L biçimli ada", QgsGeometry.fromPolygonXY([[_gx(0, 0), _gx(160, 0), _gx(160, 40), _gx(60, 40),
                                                                       _gx(60, 120), _gx(0, 120), _gx(0, 0)]]), 5)):
        parcalar = pa.esit_parcalar(geom, n)
        alanlar = [p.area() for p in parcalar]
        fark = (max(alanlar) - min(alanlar)) / (sum(alanlar) / n)
        ortusme = max((parcalar[i].intersection(parcalar[j]).area() for i in range(n) for j in range(i + 1, n)),
                      default=0.0)
        _ok(f"eşit böl ({ad}, {n} parça): alan farkı < %1, toplam korunur, parçalar örtüşmez",
            len(parcalar) == n and fark < 0.01 and abs(sum(alanlar) - geom.area()) < 0.01 and ortusme < 0.01,
            f"fark %{fark * 100:.4f}")
    dikd = pa.esit_parcalar(QgsGeometry.fromPolygonXY([[_gx(0, 0), _gx(180, 0), _gx(180, 70), _gx(0, 70),
                                                        _gx(0, 0)]]), 3)
    _ok("eşit böl: kesimler uzun kenara dik (180 x 70 adada şeritler 60 x 70)",
        all(abs(p.boundingBox().width() - 60.0) < 0.01 and abs(p.boundingBox().height() - 70.0) < 0.01 for p in dikd),
        str([(round(p.boundingBox().width(), 2), round(p.boundingBox().height(), 2)) for p in dikd]))

    # Sınırı ötele: L biçimli sınır (içbükey köşeli), içe ve dışa
    sinir = QgsGeometry.fromPolygonXY([[_gx(0, 0), _gx(300, 0), _gx(300, 120), _gx(120, 120), _gx(120, 260),
                                        _gx(0, 260), _gx(0, 0)]])
    kenar = QgsGeometry.fromPolylineXY(sinir.asPolygon()[0])
    for d in (10.0, -10.0, 25.0, -40.0):
        cizgiler = pa.sinir_otele(sinir, d)
        uzak = [kenar.distance(QgsGeometry.fromPointXY(q)) for c in cizgiler for q in _orneklem(c)]
        icte = all(sinir.contains(QgsGeometry.fromPointXY(QgsPointXY(c.vertexAt(0)))) == (d > 0) for c in cizgiler)
        _ok(f"sınırı ötele {d:+g} m: her nokta sınırdan {abs(d):g} m ± 0,05 m, {'içte' if d > 0 else 'dışta'}",
            cizgiler and max(abs(u - abs(d)) for u in uzak) <= 0.05 and icte and all(c.isGeosValid() or True
                                                                                     for c in cizgiler),
            f"{len(uzak)} nokta, en büyük sapma {max(abs(u - abs(d)) for u in uzak):.4f} m")
    try:
        pa.sinir_otele(sinir, 200.0)
        hata = None
    except ValueError as exc:
        hata = str(exc)
    _ok("sınırı ötele: sınır kaybolacak kadar içe ötelenmez (uyarı)", hata is not None, str(hata))

    # Ölçme
    o = pa.olcum([_gx(0, 0), _gx(30, 40), _gx(30, 0)])
    _ok("ölçme: toplam 90 m, son parça 40 m, yön 180° (güney)", abs(o["uzunluk"] - 90.0) < 1e-9
        and abs(o["son_parca"] - 40.0) < 1e-9 and abs(o["yon"] - 180.0) < 1e-9, str(o))
    yonler = [pa.yon_acisi(_gx(0, 0), _gx(x, y)) for x, y in ((0, 1), (1, 1), (1, 0), (0, -1), (-1, 0), (-1, 1))]
    _ok("yön açısı kuzeyden saat yönünde 0-360°: K 0, KD 45, D 90, G 180, B 270, KB 315",
        all(abs(a - b) < 1e-9 for a, b in zip(yonler, (0, 45, 90, 180, 270, 315))), str(yonler))
    _ok("ölçme metni: toplam, son parça ve yön", pa.olcum_metni([_gx(0, 0), _gx(30, 40)])
        == "Mesafe: 50.00 m · son parça 50.00 m, yön 36.9°", pa.olcum_metni([_gx(0, 0), _gx(30, 40)]))


def test_aci_adimi():
    import math
    from qgis.core import QgsPointLocator, QgsSettings
    from pln3113_nip.maptools import mpyy_road_tool as mrt

    print("Yol Çiz açı kilidi adımı")
    ayar = QgsSettings()
    ayar.remove(mrt.ACI_ADIMI_ANAHTARI)
    varsayilan = mrt.aci_adimi()

    class _Sahte:
        noktalar = [QgsPointXY(0, 0)]
        _ilk_yon = None

    def kilit(derece_imlec):
        r = math.radians(derece_imlec)
        q = mrt.MpyyYolCizimAraci._kilitle(_Sahte(), QgsPointXY(100 * math.cos(r), 100 * math.sin(r)),
                                           QgsPointLocator.Match())
        return round(math.degrees(math.atan2(q.y(), q.x())), 6)

    once = kilit(20.0)
    mrt.aci_adimi_kaydet(15)
    on_bes = (mrt.aci_adimi(), kilit(20.0), kilit(37.0))
    mrt.aci_adimi_kaydet(30)
    otuz = kilit(20.0)
    mrt.aci_adimi_kaydet(90)
    doksan = kilit(50.0)
    ayar.setValue(mrt.ACI_ADIMI_ANAHTARI, 37)
    gecersiz = mrt.aci_adimi()
    try:
        mrt.aci_adimi_kaydet(37)
        hata = None
    except ValueError as exc:
        hata = str(exc)
    ayar.remove(mrt.ACI_ADIMI_ANAHTARI)
    _ok("açı adımı: varsayılan 45° (20° imleç 0°'ye kilitlenir); 15° adımda 20° → 15°, 37° → 30°; 30° adımda "
        "20° → 30°; 90° adımda 50° → 90°; geçersiz ayar 45° okunur, geçersiz değer kaydedilmez",
        varsayilan == 45 and once == 0.0 and on_bes == (15, 15.0, 30.0) and otuz == 30.0 and doksan == 90.0
        and gecersiz == 45 and hata is not None, f"{varsayilan} {once} {on_bes} {otuz} {doksan} {gecersiz}")


def test_cizim_yardimcilari_plan(tmpdir):
    """Plan katmanlarında: eşit böl (nitelik, AdaNo, tek Ctrl+Z), sınırı ötele (plan sınırı değişmez, tek Ctrl+Z),
    dik yol (enkesit, T kavşak)."""
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.mpyy_road import profil_alanlardan
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Çizim yardımcıları (plan katmanlarında)")
    alan, cizgi, _ = _izgara(tmpdir, "yardimci", 3)
    ada = next(f for f in alan.getFeatures() if not f["mpyy_tur"]
               and f.geometry().contains(QgsGeometry.fromPointXY(_gx(125, 125))))
    adalara_fonksiyon_ver(COK_YUKSEK, hedefler=[(alan, [ada.id()])], ek_nitelik={"Emsal": 2.0})
    from pln3113_nip.core.ada_no import ADA_NO, numarala
    numarala(onek="A")
    ada_no = alan.getFeature(ada.id())[ADA_NO]
    alan.startEditing()
    once_sayi, once_geom = alan.featureCount(), QgsGeometry(alan.getFeature(ada.id()).geometry())
    yigin = alan.undoStack().index()
    alanlar = pa.ada_esit_bol(alan, ada.id(), 3)
    parcalar = [f for f in alan.getFeatures() if not f["mpyy_tur"] or f["fonksiyon"] == COK_YUKSEK]
    parcalar = [f for f in parcalar if f.geometry().intersection(once_geom).area() > 1.0]
    fark = (max(alanlar) - min(alanlar)) / (sum(alanlar) / 3)
    _ok("eşit böl: üç ada, alan farkı < %1, nitelikler (fonksiyon, emsal) aynı, AdaNo yalnız birinde",
        len(parcalar) == 3 and fark < 0.01 and all(f["fonksiyon"] == COK_YUKSEK and f["Emsal"] == 2.0 for f in parcalar)
        and [f[ADA_NO] for f in parcalar].count(ada_no) == 1 and sum(1 for f in parcalar if _bos(f[ADA_NO])) == 2
        and abs(sum(f.geometry().area() for f in parcalar) - once_geom.area()) < 0.5,
        f"%{fark * 100:.4f} {ada_no} {[str(f[ADA_NO]) for f in parcalar]}")
    _ok("eşit böl: tek geri alma adımı", alan.undoStack().index() == yigin + 1)
    alan.undoStack().undo()
    _ok("eşit böl: tek Ctrl+Z adayı geri getirir", alan.featureCount() == once_sayi
        and alan.getFeature(ada.id()).geometry().equals(once_geom))
    alan.rollBack()

    # Plan sınırı (birleşik şemada alan katmanında mpyy_tur = PlanSiniri)
    sinir_g = QgsGeometry.fromPolygonXY([[_gx(0, 0), _gx(400, 0), _gx(400, 400), _gx(0, 400), _gx(0, 0)]])
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, sinir_g, {alan.fields().indexOf("mpyy_tur"): "PlanSiniri"}))
    alan.commitChanges()
    sinir = pa.plan_siniri()
    s = pa.otelenmis_sinir_ekle(-15.0)
    katman = s["katman"]
    cizgi_o = next(katman.getFeatures()).geometry()
    uzak = [QgsGeometry.fromPolylineXY(sinir_g.asPolygon()[0]).distance(QgsGeometry.fromPointXY(q))
            for q in _orneklem(cizgi_o)]
    sinir_sonra = [f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "PlanSiniri"]
    _ok("sınırı ötele: plan sınırı bulunur, 15 m dışa ötelenmiş çizgi geçici katmanda, her nokta 15 ± 0,05 m; "
        "plan sınırı değişmez",
        sinir is not None and sinir.symDifference(sinir_g).area() < 0.01 and katman.providerType() == "memory"
        and katman.name() == pa.OTELENMIS_SINIR and s["cizgi"] == 1 and max(abs(u - 15.0) for u in uzak) <= 0.05
        and len(sinir_sonra) == 1 and sinir_sonra[0].symDifference(sinir_g).area() < 0.01 and next(katman.getFeatures())["mesafe_m"] == -15.0,
        f"sapma {max(abs(u - 15.0) for u in uzak):.4f} m, {s}")
    katman.startEditing()
    s2 = pa.otelenmis_sinir_ekle(20.0)
    yeni_say = katman.featureCount()
    katman.undoStack().undo()
    _ok("sınırı ötele: aynı katmana eklenir; düzenlemedeyken tek Ctrl+Z ile geri alınır",
        s2["katman"] is katman and yeni_say == 2 and katman.featureCount() == 1, f"{yeni_say} → {katman.featureCount()}")
    katman.rollBack()

    # Dik yol: alttaki yatay yoldan adanın içine dik yol; aks enkesitini alır, T kavşakta bağlanır.
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    yolorta = k["Yolorta"]
    kaynak, _d = pa.en_yakin_aks(yolorta, _gx(125, 50.5), 2.0)
    yeni = pa.dik_aks(kaynak.geometry(), _gx(125, 120))
    once = sum(1 for _ in yolorta.getFeatures())
    pa.yol_ekle_parcala(yeni, profil_alanlardan(kaynak))
    yollar = list(yolorta.getFeatures())
    dik = [f for f in yollar if f.geometry().distance(QgsGeometry.fromPointXY(_gx(125, 100))) < 1e-6]
    dugum = [f for f in yollar if f.geometry().distance(QgsGeometry.fromPointXY(_gx(125, 50))) < 1e-6]
    _ok("dik yol: aksa 90° ± 0,01°, kaynak enkesitinde, ayakta T kavşak (kaynak aks bölünür)",
        len(dik) == 1 and abs(pa.kesisme_acisi(dik[0].geometry(), kaynak.geometry(), _gx(125, 50)) - 90.0) < 0.01
        and dik[0]["YolGenisligi"] == kaynak["YolGenisligi"] and len(yollar) == once + 2 and len(dugum) == 3,
        f"{len(yollar) - once} yeni parça, düğümde {len(dugum)}")
    return alan, cizgi


def test_cizim_yardimcilari_harita(tmpdir):
    """Harita araçları fare olaylarıyla: dik yol (iki ve üç tık), uzat/kırp, eşit böl, sınırı ötele, mesafe;
    canlı izleyici açıkken dik yol ve uzat tek Ctrl+Z ile geri alınır."""
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, QEventLoop, QPoint, QSize, Qt, QTimer
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.plan_araclari_tool import ARACLAR, SIRA_3, PlanAraci, arac_simgesi
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici
    from pln3113_nip.tests.test_yol_agi_qgis import Y0, _iface, _izgara

    print("Çizim yardımcıları (harita araçları, fare olaylarıyla)")
    alan, cizgi, _ = _izgara(tmpdir, "yardimci_harita", 3)
    iface = _iface()
    canvas = iface.mapCanvas()
    canvas.resize(QSize(1000, 1000))
    canvas.setDestinationCrs(cizgi.crs())
    canvas.setLayers([cizgi, alan])
    canvas.setExtent(alan.extent())
    canvas.refresh()
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    yolorta = k["Yolorta"]

    def ekran(x, y):
        p = canvas.getCoordinateTransform().transform(_gx(x, y))
        return QPoint(int(round(p.x())), int(round(p.y())))

    def tikla(arac, x, y, dugme=Qt.MouseButton.LeftButton):
        arac.canvasReleaseEvent(QgsMapMouseEvent(canvas, QEvent.Type.MouseButtonRelease, ekran(x, y), dugme, dugme,
                                                 Qt.KeyboardModifier.NoModifier))

    def uyarilar():
        return [a for ad, a in iface.messageBar().log if ad in ("pushWarning", "pushCritical")]

    def bekle(ms=900):
        dongu = QEventLoop()
        QTimer.singleShot(ms, dongu.quit)
        dongu.exec()

    def yollar():
        return [QgsGeometry(f.geometry()) for f in yolorta.getFeatures()]

    def platform():
        return _platform(alan)

    _ok("üçüncü sıra: dik yol, eşit böl, sınırı ötele; ölçüleri ve simgeleri var; uzat aracı 'uzat' adını korur",
        SIRA_3 == ("dik_yol", "esit_bol", "sinir_otele") and all(ARACLAR[kd][3] for kd in SIRA_3)
        and ARACLAR["uzat"][3] == "Kırpma sınırı" and all(not arac_simgesi(kd).isNull() for kd in SIRA_3 + ("uzat",)))

    # Dik yol: aksa, sonra noktaya (iki tık)
    dik = PlanAraci(iface, "dik_yol", lambda: 30.0)
    dik.activate()
    tikla(dik, 125, 50)
    dik.canvasMoveEvent(QgsMapMouseEvent(canvas, QEvent.Type.MouseMove, ekran(125, 110), Qt.MouseButton.NoButton,
                                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    onizleme = dik.rb.asGeometry()
    tikla(dik, 125, 110)
    yeni = [f for f in yolorta.getFeatures() if f.geometry().distance(QgsGeometry.fromPointXY(_gx(125, 80))) < 1.0]
    kaynak_g = QgsGeometry.fromPolylineXY([_gx(50, 50), _gx(200, 50)])
    _ok("dik yol aracı (iki tık): imleçte önizleme, noktadan aksa 90° ± 0,01° yol",
        not onizleme.isEmpty() and len(yeni) == 1 and dik.kaynak is None and not uyarilar()
        and abs(pa.kesisme_acisi(yeni[0].geometry(), kaynak_g, _gx(125, 50)) - 90.0) < 0.01,
        f"{len(yeni)} {uyarilar()[-1:] if uyarilar() else ''}")
    # Aks üzerinden (üç tık): aks, aks üzerindeki nokta, yan; 30 m
    tikla(dik, 275, 350)
    tikla(dik, 275, 350)
    tikla(dik, 260, 320)
    yeni = [f for f in yolorta.getFeatures() if f.geometry().distance(QgsGeometry.fromPointXY(_gx(275, 335))) < 1.0]
    _ok("dik yol aracı (üç tık): aks üzerinden tıklanan yana 30 m dik yol",
        len(yeni) == 1 and abs(yeni[0].geometry().length() - 30.0) < 1e-6
        and yeni[0].geometry().boundingBox().yMaximum() <= Y0 + 350 + 1e-6, str([f.geometry().length() for f in yeni]))
    dik.deactivate()

    # Uzat / kırp: kavşağı 12 m geçen yol (düğümlerde bölününce taşma parçası olur) ve kısa kalan yol.
    pa.yol_ekle_parcala(QgsGeometry.fromPolylineXY([_gx(260, 240), _gx(260, 362)]),
                        profil_alanlardan_ilk(yolorta))
    uzat = PlanAraci(iface, "uzat", lambda: 20.0)
    uzat.activate()
    tikla(uzat, 260, 361)
    uc_kalmadi = not any(g.distance(QgsGeometry.fromPointXY(_gx(260, 362))) < 0.5 for g in yollar())
    tikla(uzat, 260, 241)
    uzayan = [g for g in yollar() if g.distance(QgsGeometry.fromPointXY(_gx(260, 220))) < 1e-6]
    _ok("uzat/kırp aracı: kavşağı geçen 12 m taşma kalkar; boşta kalan alt uç alttaki yola uzar",
        uc_kalmadi and len(uzayan) == 1 and not uyarilar(), str(uyarilar()[-1:]))
    uzat.deactivate()

    # Eşit böl
    ada = next(f for f in alan.getFeatures() if not f["mpyy_tur"]
               and f.geometry().contains(QgsGeometry.fromPointXY(_gx(125, 275))))
    alan_once = ada.geometry().area()
    esit = PlanAraci(iface, "esit_bol", lambda: 4.0)
    esit.activate()
    tikla(esit, 125, 275)
    parcalar = [f.geometry().area() for f in alan.getFeatures() if not f["mpyy_tur"]
                and f.geometry().intersection(ada.geometry()).area() > 1.0]
    _ok("eşit böl aracı: tıklanan ada dört eşit parçaya (fark < %1)", len(parcalar) == 4
        and (max(parcalar) - min(parcalar)) / (alan_once / 4) < 0.01 and abs(sum(parcalar) - alan_once) < 0.5,
        str([round(a, 1) for a in parcalar]))
    esit.deactivate()

    # Sınırı ötele: içine tıklanınca içe, dışına tıklanınca dışa
    sinir_g = QgsGeometry.fromPolygonXY([[_gx(-20, -20), _gx(420, -20), _gx(420, 420), _gx(-20, 420), _gx(-20, -20)]])
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, sinir_g, {alan.fields().indexOf("mpyy_tur"): "PlanSiniri"}))
    alan.commitChanges()
    otele = PlanAraci(iface, "sinir_otele", lambda: 10.0)
    otele.activate()
    tikla(otele, 200, 200)
    tikla(otele, 430, 200)
    katman = pa.otelenmis_sinir_katmani(olustur=False)
    uzunluklar = sorted(round(f.geometry().length(), 1) for f in katman.getFeatures()) if katman else []
    _ok("sınırı ötele aracı: içe tık 10 m içe (1680 m), dışa tık 10 m dışa (çevre ≈ 1822,8 m), plan sınırı aynı",
        len(uzunluklar) == 2 and abs(uzunluklar[0] - 1680.0) < 0.1 and abs(uzunluklar[1] - (1760 + 20 * 3.14159)) < 0.5
        and [f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "PlanSiniri"][0].symDifference(sinir_g).area() < 0.01,
        str(uzunluklar))
    otele.deactivate()

    # Mesafe: son parça ve yön
    olc = PlanAraci(iface, "mesafe")
    mesajlar = []
    olc.mesaj.connect(mesajlar.append)
    olc.activate()
    tikla(olc, 0, 0)
    tikla(olc, 0, 40)
    olc.canvasMoveEvent(QgsMapMouseEvent(canvas, QEvent.Type.MouseMove, ekran(30, 40), Qt.MouseButton.NoButton,
                                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    son = mesajlar[-1]
    sayilar = son.replace("Mesafe: ", "").replace(" m · son parça ", "|").replace(" m, yön ", "|").rstrip("°").split("|")
    _ok("mesafe aracı: toplam 70 m, son parça 30 m, yön 90° (doğu) durum çubuğunda",
        len(sayilar) == 3 and abs(float(sayilar[0]) - 70.0) < 1.0 and abs(float(sayilar[1]) - 30.0) < 1.0
        and abs(float(sayilar[2]) - 90.0) < 2.0, son)
    olc.deactivate()

    # Tek Ctrl+Z: katmanlar düzenlemede, canlı izleyici açık
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    izleyici.etkin(True)
    alan.startEditing()
    cizgi.startEditing()
    once = (sorted(round(g.length(), 3) for g in yollar()), platform())
    dik = PlanAraci(iface, "dik_yol", lambda: 30.0)
    dik.activate()
    tikla(dik, 275, 200)
    tikla(dik, 275, 260)
    bekle()
    sonra = (sorted(round(g.length(), 3) for g in yollar()), platform())
    cizgi.undoStack().undo()
    bekle()
    geri = (sorted(round(g.length(), 3) for g in yollar()), platform())
    _ok("dik yol: tek Ctrl+Z aksı, bölünen kaynak aksı ve platformu geri alır",
        sonra[0] != once[0] and geri[0] == once[0] and geri[1].symDifference(once[1]).area() < 0.01,
        f"{len(once[0])}/{len(sonra[0])}/{len(geri[0])} fark {geri[1].symDifference(once[1]).area():.3f}")
    dik.deactivate()
    uzat = PlanAraci(iface, "uzat", lambda: 20.0)
    uzat.activate()
    once = (sorted(round(g.length(), 3) for g in yollar()), platform())
    tikla(uzat, 125, 111)  # ilk dik yolun boşta kalan ucu: üstteki yola uzar
    bekle()
    sonra = (sorted(round(g.length(), 3) for g in yollar()), platform())
    cizgi.undoStack().undo()
    bekle()
    geri = (sorted(round(g.length(), 3) for g in yollar()), platform())
    _ok("uzat: tek Ctrl+Z aksı ve platformu geri alır", sonra[0] != once[0] and geri[0] == once[0]
        and geri[1].symDifference(once[1]).area() < 0.01 and not uyarilar(),
        f"{len(once[0])}/{len(sonra[0])}/{len(geri[0])} fark {geri[1].symDifference(once[1]).area():.3f} "
        f"{uyarilar()[-1:]}")
    uzat.deactivate()
    izleyici.etkin(False)
    cizgi.rollBack()
    alan.rollBack()
    canvas.setLayers([])


def profil_alanlardan_ilk(yolorta):
    from pln3113_nip.core.mpyy_road import profil_alanlardan
    return profil_alanlardan(next(yolorta.getFeatures()))


def run_all(tmpdir):
    alan, cizgi = test_kavsak_adalari(tmpdir)
    test_stil_boyacisi(alan)
    test_yol_araclari(alan, cizgi)
    test_ada_araclari(alan)
    test_resmi_stil(tmpdir)
    test_harita_araclari(tmpdir)
    test_plan_bilancosu(tmpdir)
    test_panel_bilanco()
    test_ada_no(tmpdir)
    test_plan_farki(tmpdir)
    test_yol_agi_kalanlar(tmpdir)
    test_statuler(tmpdir)
    test_cizim_yardimcilari_saf()
    test_aci_adimi()
    test_cizim_yardimcilari_plan(tmpdir)
    test_cizim_yardimcilari_harita(tmpdir)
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

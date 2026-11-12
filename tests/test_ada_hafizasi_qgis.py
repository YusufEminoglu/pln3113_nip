# -*- coding: utf-8 -*-
"""QGIS değer testleri: ada hafızası (yolun ya da kavşak çözümünün yuttuğu ada geri gelir).

- Hafıza birimi: GeoPackage tablosunda ve bellekte kayıt, aynı yerdeki eski kaydın yenilenmesi,
  200 kayıt sınırı, tarih/saat niteliklerinin saklanması, IoU ≥ 0,9 eşleşme.
- Birleşik şema: geniş yol adanın tamamen üstüne çizilir (ada silinir, hafızaya girer); yol
  taşınınca (yerel kurma) ve silinince (tam kurma) ada aynı fonksiyon, nitelik ve AdaNo ile döner;
  yerel kurmanın sonucu tam kurmayla aynı. Hafıza tablosu e-Plan aktarımında ve ön denetiminde yok.
- Dönel kavşak çözümü adayı yutar, çözüm kaldırılınca ada döner.
- Resmî şema: fonksiyon tablosundaki ada kendi tablosuna döner (ara katmana düşmez); tablo
  projede yoksa ara katmana AdaNo ile yazılır.
- Geri alma: Ctrl+Z yutmayı geri alınca kayıt kalır ama ada çoğalmaz; geri getirme Ctrl+Z ile
  geri alınır, yol yeniden silinince ada yine döner.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_ada_hafizasi_qgis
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
KONUT = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) in ("", "NULL", "None")


def _iou(a, b):
    from pln3113_nip.core.mpyy_road import _ortusme
    return _ortusme(a, b)


def _bekle(ms=1200):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    dongu = QEventLoop()
    QTimer.singleShot(ms, dongu.quit)
    dongu.exec()


# Küçük ağ: y = 0 ve y = 40'ta uzun yatay yollar, x = 0, 40, 400, 800'de dikey yollar. x = 0..40
# arasındaki küçük blok (≈ 29 x 29 m) testin adasıdır; ağ yerel kurmanın penceresinden geniştir.
DIKEYLER = (0, 40, 400, 800)


def _ag_birlesik(tmpdir, ad):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.ada_no import ada_no_alani_tamamla
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import _line

    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    ada_no_alani_tamamla(alan)
    al = cizgi.fields()
    cizgi.startEditing()
    for pts in [[(-600, 0), (1200, 0)], [(-600, 40), (1200, 40)]] + [[(x, -400), (x, 440)] for x in DIKEYLER]:
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), {al.indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    return gpkg, alan, cizgi


def _kucuk_ada(alan):
    from pln3113_nip.tests.test_yol_agi_qgis import X0
    return next(f for f in alan.getFeatures() if not f["mpyy_tur"]
                and abs(f.geometry().centroid().asPoint().x() - X0 - 20) < 3)


def _konut_ver(alan, fid, ada_no):
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    adalara_fonksiyon_ver(KONUT, hedefler=[(alan, [fid])])
    acik = alan.isEditable()
    if not acik:
        alan.startEditing()
    alan.changeAttributeValue(fid, alan.fields().indexOf("AdaNo"), ada_no)
    if not acik:
        alan.commitChanges()
    return alan.getFeature(fid)


GENIS = dict(serit_sayisi=3, serit_genisligi=4.0, sol_kaldirim=3.0, sag_kaldirim=3.0)  # 30 m: küçük bloğu örter


def _yol_ciz(aks, profil):
    """MPYY Yol Çiz'in yaptığı: yol yazılır, düğümlerde bölünür, çevresi yerel kurulur (tek geri alma etiketi)."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import izleme_disi, yol_agini_guncelle
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    yo = k["Yolorta"]
    with m.geri_alma_etiketi():
        m.yol_ekle(aks, profil, yo, k["DigerYolNesneleri"], k["AdaKenari"])
        kutu = aks.boundingBox()
        kutu.grow(1.0)
        with izleme_disi():
            m.dugumlerde_bol(yo, [f.id() for f in yo.getFeatures() if f.geometry().boundingBox().intersects(kutu)])
        temas = aks.buffer(0.05, 4)
        eski = {f.id(): (QgsGeometry(f.geometry()), m.yari_genislik(m.profil_alanlardan(f)))
                for f in yo.getFeatures() if f.geometry().intersects(temas)}
        with izleme_disi():
            return yol_agini_guncelle(eski=eski)


def _genis_yol_fidleri(cizgi, x=20.0):
    from pln3113_nip.tests.test_yol_agi_qgis import X0
    return [f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
            and abs(f.geometry().boundingBox().xMinimum() - X0 - x) < 0.01 and f.geometry().boundingBox().width() < 0.01]


def _adalar(alan):
    """Adalar (yol platformu ve plan sınırı dışı): {fid: (tür, fonksiyon, AdaNo, geometri)}."""
    return {f.id(): (f["mpyy_tur"] or "", f["fonksiyon"] or "", None if _bos(f["AdaNo"]) else str(f["AdaNo"]),
                     QgsGeometry(f.geometry()))
            for f in alan.getFeatures() if f["mpyy_tur"] not in ("DigerYolNesneleri", "PlanSiniri")}


def _konutlar(alan):
    return [f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut"]


# ---------------------------------------------------------------------------
def test_hafiza_birimi(tmpdir):
    from qgis.PyQt.QtCore import QDateTime
    from pln3113_nip.core import ada_hafizasi as ah

    print("Ada hafızası: kayıt, yenileme, sınır, eşleşme")
    kare = QgsGeometry.fromWkt("POLYGON((0 0, 100 0, 100 100, 0 100, 0 0))")
    kayma = QgsGeometry.fromWkt("POLYGON((2 0, 102 0, 102 100, 2 100, 2 0))")  # IoU ≈ 0,96
    uzak = QgsGeometry.fromWkt("POLYGON((30 0, 130 0, 130 100, 30 100, 30 0))")  # IoU ≈ 0,54
    zaman = QDateTime.fromString("2026-11-12T10:20:30.000", "yyyy-MM-ddTHH:mm:ss.zzz")
    gpkg = os.path.join(tmpdir, "hafiza_birim.gpkg")
    from pln3113_nip.core.nip_workspace import create_nip_workspace
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    for ad, h in (("GeoPackage", ah.AdaHafizasi(gpkg=gpkg)), ("bellek", ah.AdaHafizasi(anahtar="test-bellek"))):
        h.hatirla("nip_alan", kare, {"mpyy_tur": "GelismeKonut", "AdaNo": "7", "ilk_tarih": zaman, "Emsal": 1.5,
                                     "bos": None})
        okunan = (ah.AdaHafizasi(gpkg=gpkg) if h.gpkg else ah.AdaHafizasi(anahtar="test-bellek")).kayitlar()
        k = okunan[-1] if okunan else {}
        _ok(f"{ad}: kayıt nitelikleriyle okunur (tarih/saat dahil)", len(okunan) == 1
            and k["nitelik"]["AdaNo"] == "7" and k["nitelik"]["Emsal"] == 1.5 and k["nitelik"]["bos"] is None
            and isinstance(k["nitelik"]["ilk_tarih"], QDateTime) and k["nitelik"]["ilk_tarih"] == zaman,
            str(k.get("nitelik")))
        bulunan = h.bul(kayma)
        _ok(f"{ad}: IoU ≥ 0,9 olan blok kayda uyar, IoU 0,54 uymaz",
            bulunan is not None and h.bul(uzak) is None)
        h.hatirla("nip_alan", kayma, {"mpyy_tur": "AcikYesilAlan", "AdaNo": "8"})
        h.hatirla("BaskaTablo", kare, {"AdaNo": "9"})
        h2 = ah.AdaHafizasi(gpkg=gpkg) if h.gpkg else ah.AdaHafizasi(anahtar="test-bellek")
        kayitlar = h2.kayitlar()
        _ok(f"{ad}: aynı katmanda aynı yerdeki eski kayıt yenisiyle değişir; başka katmanınki kalır; en yenisi bulunur",
            len(kayitlar) == 2 and h2.bul(kare)["nitelik"]["AdaNo"] == "9"
            and [k["katman"] for k in kayitlar] == ["nip_alan", "BaskaTablo"],
            str([(k["katman"], k["nitelik"].get("AdaNo")) for k in kayitlar]))
        for i in range(ah.EN_COK + 5):
            g = QgsGeometry.fromWkt(f"POLYGON(({i * 200} 1000, {i * 200 + 50} 1000, {i * 200 + 50} 1050, {i * 200} 1050, {i * 200} 1000))")
            h.hatirla("nip_alan", g, {"AdaNo": str(i)})
        h3 = ah.AdaHafizasi(gpkg=gpkg) if h.gpkg else ah.AdaHafizasi(anahtar="test-bellek")
        kayitlar = h3.kayitlar()
        _ok(f"{ad}: en çok 200 kayıt, en eskiler atılır, en yeni sonda",
            len(kayitlar) == ah.EN_COK and kayitlar[-1]["nitelik"]["AdaNo"] == str(ah.EN_COK + 4)
            and all(k["katman"] == "nip_alan" for k in kayitlar), f"{len(kayitlar)} {kayitlar[-1]['nitelik']}")
        h3.temizle()


def test_birlesik_yol_ustune(tmpdir):
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.ada_hafizasi import TABLO, plan_hafizasi
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import _line

    print("Birleşik şema: yol adanın üstüne çizilir, sonra taşınır / silinir")
    gpkg, alan, cizgi = _ag_birlesik(tmpdir, "hafiza_birlesik")
    ada = _kucuk_ada(alan)
    ilk = _konut_ver(alan, ada.id(), "A-7")
    ilk_g = QgsGeometry(ilk.geometry())
    kod_ilk = ilk["GelismeKonutAlaniYogunluk"]
    s = _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(**GENIS))
    kayit = plan_hafizasi(cizgi).kayitlar()
    _ok("geniş yol adanın tamamen üstüne çizilince ada silinir ve hafızaya girer",
        s.get("yutulan_ada") == 1 and not _konutlar(alan) and len(kayit) == 1 and kayit[0]["katman"] == "nip_alan"
        and kayit[0]["nitelik"].get("AdaNo") == "A-7", f"{ {a: v for a, v in s.items() if a != 'hata'} } {len(kayit)}")

    # Yolu taşı: x = 20'den x = 120'ye (yerel kurma), küçük blok yeniden açılır.
    fidler = _genis_yol_fidleri(cizgi)
    eski = {}
    for f in cizgi.getFeatures():
        if f.id() in fidler:
            eski[f.id()] = (QgsGeometry(f.geometry()), m.yari_genislik(m.profil_alanlardan(f)))
    cizgi.startEditing()
    for fid in fidler:
        g = cizgi.getFeature(fid).geometry()
        g.translate(100, 0)
        cizgi.changeGeometry(fid, g)
    cizgi.commitChanges()
    s = yol_agini_guncelle(eski=eski)
    konut = _konutlar(alan)
    k = konut[0] if konut else None
    _ok("yol taşınınca (yerel kurma) ada aynı fonksiyon, kod ve AdaNo ile döner, fonksiyonsuz ada açılmaz",
        s.get("yerel") and s.get("hafizadan_ada") == 1 and len(konut) == 1 and k["fonksiyon"] == KONUT
        and k["GelismeKonutAlaniYogunluk"] == kod_ilk and k["AdaNo"] == "A-7" and _iou(k.geometry(), ilk_g) > 0.9
        and not any(not f["mpyy_tur"] and _iou(f.geometry(), ilk_g) > 0.5 for f in alan.getFeatures()),
        f"{ {a: v for a, v in s.items() if a != 'hata'} } konut {len(konut)}")
    yerel = _adalar(alan)
    s_tam = yol_agini_guncelle()
    tam = _adalar(alan)
    fark = sum(yerel[i][3].symDifference(tam[i][3]).area() for i in yerel if i in tam)
    _ok("yerel kurmanın adaları tam kurmayla aynı (fid, tür, fonksiyon, AdaNo, geometri); tam kurma yeniden getirmez",
        set(yerel) == set(tam) and all(yerel[i][:3] == tam[i][:3] for i in yerel) and fark < 0.05
        and not s_tam.get("hafizadan_ada") and not s_tam.get("yeni_ada"), f"fark {fark:.3f} {s_tam.get('yeni_ada')}")

    # Yol yeniden üstüne çizilir, sonra silinir (Yol Ağını Onar gibi tam kurma).
    _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(**GENIS))
    yutuldu = not _konutlar(alan)
    cizgi.startEditing()
    cizgi.deleteFeatures(_genis_yol_fidleri(cizgi))
    cizgi.commitChanges()
    s = yol_agini_guncelle()
    konut = _konutlar(alan)
    _ok("yol silinince (tam kurma) ada yine nitelikleriyle döner",
        yutuldu and s.get("hafizadan_ada") == 1 and len(konut) == 1 and konut[0]["AdaNo"] == "A-7"
        and konut[0]["fonksiyon"] == KONUT, f"yutuldu {yutuldu} {s.get('hafizadan_ada')} {len(konut)}")

    # AdaNo başka adada kullanılıyorsa geri verilmez.
    _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(**GENIS))
    baska = next(f for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().area() > 2000)
    alan.startEditing()
    alan.changeAttributeValue(baska.id(), alan.fields().indexOf("AdaNo"), "A-7")
    alan.commitChanges()
    cizgi.startEditing()
    cizgi.deleteFeatures(_genis_yol_fidleri(cizgi))
    cizgi.commitChanges()
    yol_agini_guncelle()
    konut = _konutlar(alan)
    _ok("AdaNo başka bir adada kullanılıyorsa geri gelen adanın AdaNo'su boş kalır, fonksiyonu döner",
        len(konut) == 1 and _bos(konut[0]["AdaNo"]) and konut[0]["fonksiyon"] == KONUT,
        str([(f["AdaNo"], f["fonksiyon"]) for f in konut]))

    # e-Plan: birleşikten resmîye aktarımda ve ön denetimde hafıza tablosu görünmez.
    from osgeo import ogr
    from qgis.core import QgsProcessingContext, QgsProcessingFeedback
    from pln3113_nip.algorithms.alg_birlesik_disa_aktar import BirlesikDisaAktarAlgorithm
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim, rapor_metni
    kaynak = ogr.Open(gpkg)
    kaynakta = TABLO in [kaynak.GetLayer(i).GetName() for i in range(kaynak.GetLayerCount())]
    kaynak = None
    cikti = os.path.join(tmpdir, "hafiza_eplan.gpkg")
    alg = BirlesikDisaAktarAlgorithm()
    alg.initAlgorithm()
    sonuc, ok = alg.run({"INPUT": gpkg, "OUTPUT": cikti}, QgsProcessingContext(), QgsProcessingFeedback())
    hedef = ogr.Open(cikti)
    tablolar = [hedef.GetLayer(i).GetName() for i in range(hedef.GetLayerCount())] if hedef else []
    hedef = None
    denetim = eplan_on_denetim(gpkg=gpkg)
    metin = rapor_metni(denetim, en_cok=1000) + " ".join(str(b) for b in denetim["bulgular"])
    _ok("hafıza tablosu plan GeoPackage'ında var, e-Plan aktarımında (resmî gpkg) yok, ön denetimde geçmez",
        kaynakta and ok and len(tablolar) > 10 and TABLO not in tablolar and TABLO not in metin,
        f"kaynakta {kaynakta} aktarım {ok} {len(tablolar)} tablo")
    project = QgsProject.instance()
    _ok("hafıza tablosu projeye katman olarak eklenmez",
        not any(TABLO in k.source() for k in project.mapLayers().values()))


def test_donel_kavsak(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.ada_no import ada_no_alani_tamamla
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _line

    print("Dönel kavşak çözümü adayı yutar, çözüm kaldırılınca ada döner")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "hafiza_donel.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    ada_no_alani_tamamla(alan)
    al = cizgi.fields()
    cizgi.startEditing()
    for pts in ([(-100, 0), (100, 0)], [(0, -100), (0, 100)]):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), {al.indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    # Plan sınırı kuzeydoğuda düğüme 25 m: köşede küçük bir blok kalır.
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, QgsGeometry.fromRect(_line([(-100, -100), (25, 25)]).boundingBox()),
                                                      {alan.fields().indexOf("mpyy_tur"): "PlanSiniri"}))
    alan.commitChanges()
    yol_agini_guncelle()
    ada = min((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.geometry().area())
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    adalara_fonksiyon_ver("PARK VE YEŞİL ALAN", hedefler=[(alan, [ada.id()])])
    alan.startEditing()
    alan.changeAttributeValue(ada.id(), alan.fields().indexOf("AdaNo"), "P-3")
    alan.commitChanges()
    ilk = alan.getFeature(ada.id())
    tur = ilk["mpyy_tur"]

    def parklar():
        return [f for f in alan.getFeatures() if f["mpyy_tur"] == tur and _bos(f["KavsakTuru"])]
    r = kc.cozum_ata(kc.DONEL, QgsPointXY(X0, Y0), {"dis_cap": 76.0, "dolasim": 9.0, "serit": 2})
    _ok("76 m dönel kavşak köşedeki küçük adayı yutar (uyarıda bildirilir)",
        not parklar() and any("hafızaya" in u for u in r["uyari"]), str(r["uyari"])[:200])
    kc.cozum_kaldir(QgsPointXY(X0, Y0))
    park = parklar()
    _ok("çözüm kaldırılınca ada aynı fonksiyon ve AdaNo ile döner",
        len(park) == 1 and park[0]["AdaNo"] == "P-3" and park[0]["fonksiyon"] == ilk["fonksiyon"]
        and _iou(park[0].geometry(), ilk.geometry()) > 0.9,
        str([(f["AdaNo"], round(f.geometry().area())) for f in park]) + f" ilk {round(ilk.geometry().area())}")


def test_resmi_sema(tmpdir):
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.ada_hafizasi import plan_hafizasi
    from pln3113_nip.core.ada_no import ada_no_alani_tamamla
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import X0, _line

    print("Resmî şema: fonksiyon tablosundaki ada kendi tablosuna döner")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "hafiza_resmi.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    al = yo.fields()
    yo.startEditing()
    for pts in [[(-600, 0), (1200, 0)], [(-600, 40), (1200, 40)]] + [[(x, -400), (x, 440)] for x in DIKEYLER]:
        yo.addFeature(QgsVectorLayerUtils.createFeature(yo, _line(pts), {al.indexOf("YolTip"): "2DereceYol"}))
    yo.commitChanges()
    yol_agini_guncelle()
    ara = imar_adalari_katmani(project, olustur=False)
    kucuk = next(f for f in ara.getFeatures() if abs(f.geometry().centroid().asPoint().x() - X0 - 20) < 3)
    adalara_fonksiyon_ver(KONUT, project, hedefler=[(ara, [kucuk.id()])])
    konut = find_mpyy_layer("GelismeKonut", project)
    ada_no_alani_tamamla(konut)
    f0 = next(konut.getFeatures())
    konut.startEditing()
    konut.changeAttributeValue(f0.id(), konut.fields().indexOf("AdaNo"), "15")
    konut.commitChanges()
    f0 = konut.getFeature(f0.id())
    kodlar = {a: f0[a] for a in f0.fields().names() if a.startswith("GelismeKonut")}
    ara_once = ara.featureCount()
    s = _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(yol_tipi="2DereceYol", **GENIS))
    kayit = plan_hafizasi(yo).kayitlar()
    _ok("resmî şema: yol adanın üstüne çizilince GelismeKonut tablosundaki ada silinir, kayıt tablo adıyla",
        konut.featureCount() == 0 and len(kayit) == 1 and kayit[0]["katman"] == "GelismeKonut",
        f"{konut.featureCount()} {[k['katman'] for k in kayit]} {s.get('yutulan_ada')}")
    fidler = [f.id() for f in yo.getFeatures() if abs(f.geometry().boundingBox().xMinimum() - X0 - 20) < 0.01
              and f.geometry().boundingBox().width() < 0.01]
    eski = {f.id(): (QgsGeometry(f.geometry()), m.yari_genislik(m.profil_alanlardan(f)))
            for f in yo.getFeatures() if f.id() in fidler}
    yo.startEditing()
    yo.deleteFeatures(fidler)
    yo.commitChanges()
    s = yol_agini_guncelle(eski=eski)
    geri = list(konut.getFeatures())
    g = geri[0] if geri else None
    _ok("yol silinince ada GelismeKonut tablosuna (ara katmana değil) kodları ve AdaNo ile döner; tablo kaydedilir",
        s.get("hafizadan_ada") == 1 and len(geri) == 1 and g["AdaNo"] == "15"
        and all(g[a] == v for a, v in kodlar.items()) and ara.featureCount() == ara_once
        and not konut.isEditable() and _iou(g.geometry(), f0.geometry()) > 0.9,
        f"{s.get('hafizadan_ada')} {len(geri)} ara {ara.featureCount()}/{ara_once} {kodlar}")

    # Tablo projede yoksa ada ara katmana AdaNo ile düşer.
    _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(yol_tipi="2DereceYol", **GENIS))
    project.removeMapLayer(konut.id())
    QgsApplication.processEvents()
    fidler = [f.id() for f in yo.getFeatures() if abs(f.geometry().boundingBox().xMinimum() - X0 - 20) < 0.01
              and f.geometry().boundingBox().width() < 0.01]
    yo.startEditing()
    yo.deleteFeatures(fidler)
    yo.commitChanges()
    s = yol_agini_guncelle()
    yeni = [f for f in ara.getFeatures() if abs(f.geometry().centroid().asPoint().x() - X0 - 20) < 3]
    _ok("fonksiyon tablosu projede yoksa ada ara katmana AdaNo ile yazılır",
        s.get("hafizadan_ada") == 1 and len(yeni) == 1 and str(yeni[0]["ada_no"]) == "15",
        f"{s.get('hafizadan_ada')} {[f['ada_no'] for f in yeni]}")
    project.clear()
    QgsApplication.processEvents()


def test_geri_alma(tmpdir):
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.ada_hafizasi import plan_hafizasi
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici, izleme_disi, yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import _line

    print("Geri alma: hafıza Ctrl+Z zinciriyle tutarlı")
    gpkg, alan, cizgi = _ag_birlesik(tmpdir, "hafiza_geri")
    ada = _kucuk_ada(alan)
    ilk = _konut_ver(alan, ada.id(), "G-1")
    once = _adalar(alan)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    hatalar = []
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    alan.startEditing()
    cizgi.startEditing()
    _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(**GENIS))
    _bekle()
    yutuldu = not _konutlar(alan)
    cizgi.undoStack().undo()  # tek Ctrl+Z: yol, bölme ve ağ kurması birlikte
    _bekle()
    konut = _konutlar(alan)
    kayit = plan_hafizasi(cizgi).kayitlar()
    _ok("Ctrl+Z yutmayı geri alır: ada aynı fid ve nitelikle döner, hafıza kaydı kalır",
        yutuldu and len(konut) == 1 and konut[0].id() == ilk.id() and konut[0]["AdaNo"] == "G-1"
        and len(kayit) == 1 and not _genis_yol_fidleri(cizgi), f"yutuldu {yutuldu} {len(konut)} kayıt {len(kayit)}")
    with izleme_disi():
        s = yol_agini_guncelle()
    sonra = _adalar(alan)
    _ok("kalan kayıt zararsız: tam kurma adayı çoğaltmaz, fonksiyonsuz ada açmaz, adalar Ctrl+Z öncesiyle aynı",
        not s.get("hafizadan_ada") and not s.get("yeni_ada") and set(sonra) == set(once)
        and all(sonra[i][:3] == once[i][:3] for i in once), f"{s.get('hafizadan_ada')} {s.get('yeni_ada')} {len(sonra)}/{len(once)}")

    # Yeniden çiz, sonra sil (izleyici kurar): ada döner; Ctrl+Z geri getirmeyi geri alır; yeniden silince yine döner.
    _yol_ciz(_line([(20, -60), (20, 100)]), m.YolProfili(**GENIS))
    _bekle()
    cizgi.beginEditCommand("yol sil")
    cizgi.deleteFeatures(_genis_yol_fidleri(cizgi))
    cizgi.endEditCommand()
    _bekle(2000)
    geri_geldi = [(f["AdaNo"], f["fonksiyon"]) for f in _konutlar(alan)]
    cizgi.undoStack().undo()
    _bekle()
    geri_alindi = not _konutlar(alan) and bool(_genis_yol_fidleri(cizgi))
    cizgi.beginEditCommand("yol sil")
    cizgi.deleteFeatures(_genis_yol_fidleri(cizgi))
    cizgi.endEditCommand()
    _bekle(2000)
    yine = [(f["AdaNo"], f["fonksiyon"]) for f in _konutlar(alan)]
    _ok("yol silinince ada döner; Ctrl+Z bunu geri alır (yol ve yutulmuş hal); yeniden silinince ada yine döner",
        geri_geldi == [("G-1", KONUT)] and geri_alindi and yine == [("G-1", KONUT)] and not hatalar,
        f"{geri_geldi} {geri_alindi} {yine} {hatalar}")
    izleyici.etkin(False)
    cizgi.rollBack()
    alan.rollBack()
    _ok("düzenleme bırakılınca ada ilk haliyle yerinde", any(f["AdaNo"] == "G-1" for f in _konutlar(alan)))


def run_all(tmpdir):
    test_hafiza_birimi(tmpdir)
    test_birlesik_yol_ustune(tmpdir)
    test_donel_kavsak(tmpdir)
    test_resmi_sema(tmpdir)
    test_geri_alma(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-hafiza-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-hafiza-")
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

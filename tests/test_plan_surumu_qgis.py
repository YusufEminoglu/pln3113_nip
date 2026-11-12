# -*- coding: utf-8 -*-
"""QGIS değer testleri: plan sürümleri (madde 7).

- Sürüm kaydet: katman nesnelerinden okunur, kaydedilmemiş düzenleme dahil; açılan sürümde nesne sayısı
  ve alanlar kayıt anındakiyle aynı. Ad <plan>_surum_YYYYAAGG_SSDD.gpkg; aynı dakikada ikinci kayıt
  çakışmaz. Sürüm projeye eklenmez, plan katmanı düzenlemede kalır.
- Sürümle karşılaştır: bir adanın fonksiyonu, bir yeni ada, bir silinen ada ve bir numara değişimi
  farkta doğru alanla çıkar; ada eşleşmesi (IoU), katmanlar, Excel.
- Resmî şemada duman testi.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_surumu_qgis
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsDistanceArea, QgsGeometry, QgsProject, QgsRectangle,  # noqa: E402
                       QgsVectorLayer, QgsVectorLayerUtils)

_RESULTS = []
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
PARK = "PARK VE YEŞİL ALAN"
EGITIM = "EĞİTİM ALANI"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _sirala(nesneler):
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, Y0
    return sorted(nesneler, key=lambda f: (-round((f.geometry().centroid().asPoint().y() - Y0) / ARALIK),
                                           f.geometry().centroid().asPoint().x()))


def _olcer(katman):
    da = QgsDistanceArea()
    da.setSourceCrs(katman.crs(), QgsProject.instance().transformContext())
    da.setEllipsoid("GRS80")
    return da


def _alanlar(katman):
    from pln3113_nip.core.nip_checks import _is_expression_origin
    f = katman.fields()
    return [f.at(i).name() for i in range(f.count())
            if f.at(i).name().lower() != "fid" and not _is_expression_origin(f.fieldOrigin(i))]


def _surum(yol, tablo):
    return QgsVectorLayer(f"{yol}|layername={tablo}", tablo, "ogr")


def test_birlesik(tmpdir):
    from pln3113_nip.core import plan_surumu as ps
    from pln3113_nip.core.ada_no import numarala
    from pln3113_nip.core.plan_farki import BOS, fark_katmani
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _izgara

    print("Plan sürümleri (birleşik şema)")
    alan, cizgi, _ = _izgara(tmpdir, "plan", 4)
    project = QgsProject.instance()
    gpkg = alan.source().split("|")[0]
    adalar = _sirala([f for f in alan.getFeatures() if not f["mpyy_tur"]])
    ids = [f.id() for f in adalar]
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, ids[0:3])])
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, [ids[3]])])
    numarala(onek="A")
    # Kaydedilmemiş düzenleme: ada 4 eğitim olur, yol çizgisinden biri silinir (düzenleme açık kalır).
    alan.startEditing()
    adalara_fonksiyon_ver(EGITIM, hedefler=[(alan, [ids[4]])])
    cizgi.startEditing()
    silinen_cizgi = next(f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")
    cizgi.deleteFeature(silinen_cizgi)
    _ok("kayıttan önce alan ve çizgi katmanında kaydedilmemiş düzenleme var",
        alan.isModified() and cizgi.isModified())
    sayi_alan, sayi_cizgi = alan.featureCount(), cizgi.featureCount()
    zaman = datetime(2026, 11, 12, 10, 30)
    yol = ps.surum_kaydet(project, zaman=zaman)
    beklenen = os.path.join(os.path.dirname(gpkg), "plan_surum_20261112_1030.gpkg")
    _ok("ad <plan>_surum_YYYYAAGG_SSDD.gpkg, planın yanında", os.path.normcase(yol) == os.path.normcase(beklenen), yol)
    va, vc = _surum(yol, "nip_alan"), _surum(yol, "nip_cizgi")
    _ok("sürümde nesne sayıları kayıt anındaki gibi (kaydedilmemiş silme dahil)",
        va.featureCount() == sayi_alan and vc.featureCount() == sayi_cizgi,
        f"alan {va.featureCount()}/{sayi_alan} çizgi {vc.featureCount()}/{sayi_cizgi}")
    _ok("sürümde alanlar kayıt anındaki gibi (fid ve hesaplanan alanlar hariç)",
        _alanlar(va) == _alanlar(alan) and _alanlar(vc) == _alanlar(cizgi),
        str(set(_alanlar(alan)) ^ set(_alanlar(va))))
    _ok("kaydedilmemiş fonksiyon değişikliği sürümde (ada 4 eğitim)",
        sum(1 for f in va.getFeatures() if f["fonksiyon"] == EGITIM) == 1)
    _ok("plan katmanları düzenlemede kalır, sürüm projeye eklenmez",
        alan.isEditable() and alan.isModified() and not any(
            yol.lower() in k.source().lower() for k in project.mapLayers().values()))
    bilgi = ps.surum_bilgisi(yol)
    _ok("sürüm bilgisi: şema, kaynak, nesne sayıları", bilgi.get("sema") == "mpyy_birlesik"
        and bilgi.get("tablolar", {}).get("nip_alan") == sayi_alan, str(bilgi))
    alan.commitChanges()
    cizgi.commitChanges()

    # Bilinen değişiklikler (kaydedilmemiş): ada 0 konut -> park, ada 1 silinir, yeni park adası, ada 2 numarası.
    da = _olcer(alan)
    g0 = alan.getFeature(ids[0]).geometry()
    g1, no1 = alan.getFeature(ids[1]).geometry(), alan.getFeature(ids[1])["AdaNo"]
    no2 = alan.getFeature(ids[2])["AdaNo"]
    alan.startEditing()
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, [ids[0]])])
    alan.deleteFeature(ids[1])
    alan.changeAttributeValue(ids[2], alan.fields().indexOf("AdaNo"), "X9")
    yeni_g = QgsGeometry.fromRect(QgsRectangle(X0 + 700, Y0 + 100, X0 + 780, Y0 + 150))
    f = QgsVectorLayerUtils.createFeature(alan, yeni_g, {alan.fields().indexOf("fonksiyon"): PARK,
                                                         alan.fields().indexOf("mpyy_tur"): "AcikYesilAlan",
                                                         alan.fields().indexOf("AdaNo"): "A99"})
    alan.addFeature(f)
    # Aynı dakikada ikinci kayıt; gpkg yoluyla çağrı (projedeki katmanlar okunur).
    yol2 = ps.surum_kaydet(gpkg, zaman=zaman)
    _ok("aynı dakikada ikinci kayıt çakışmaz (_2)", yol2 != yol and yol2.endswith("_surum_20261112_1030_2.gpkg")
        and _surum(yol2, "nip_alan").featureCount() == alan.featureCount(), os.path.basename(yol2))
    liste = ps.surumler(gpkg)
    _ok("surumler: iki sürüm, yeniden eskiye, tarihli", [os.path.basename(y) for y, _t in liste]
        == [os.path.basename(yol2), os.path.basename(yol)] and all(t == zaman for _y, t in liste),
        str([(os.path.basename(y), t) for y, t in liste]))

    s = ps.surumle_karsilastir(yol, project)
    fark = s["fark"]
    a0, a1, ay = da.measureArea(g0), da.measureArea(g1), da.measureArea(yeni_g)
    _ok("fonksiyonu değişen ada: konut -> park geçişi adanın alanıyla",
        abs(fark.gecis.get((ORTA, PARK), 0) - a0) < 1.0, f"{fark.gecis.get((ORTA, PARK), 0):.1f} / {a0:.1f}")
    _ok("silinen ada: konut -> kullanımı yok, adanın alanıyla",
        abs(fark.gecis.get((ORTA, BOS), 0) - a1) < 1.0, f"{fark.gecis.get((ORTA, BOS), 0):.1f} / {a1:.1f}")
    _ok("yeni ada: kullanımı yok -> park, adanın alanıyla",
        abs(fark.gecis.get((BOS, PARK), 0) - ay) < 1.0, f"{fark.gecis.get((BOS, PARK), 0):.1f} / {ay:.1f}")
    _ok("değişmeyen adalar ve yol aynı kalır; değişen alan = üç değişikliğin toplamı",
        abs(fark.degisen_m2 - (a0 + a1 + ay)) < 2.0, f"{fark.degisen_m2:.1f} / {a0 + a1 + ay:.1f}")
    _ok("kalkan ada: konut, numarası ve alanıyla", len(s["kalkan"]) == 1 and s["kalkan"][0]["kullanim"] == ORTA
        and s["kalkan"][0]["AdaNo"] == str(no1) and abs(s["kalkan"][0]["alan_m2"] - a1) < 0.01,
        str([(a["kullanim"], a["AdaNo"]) for a in s["kalkan"]]))
    _ok("eklenen ada: park, numarası ve alanıyla", len(s["eklenen"]) == 1 and s["eklenen"][0]["kullanim"] == PARK
        and s["eklenen"][0]["AdaNo"] == "A99" and abs(s["eklenen"][0]["alan_m2"] - ay) < 0.01)
    degisen = [e for e in s["eslesen"] if e["eski_kullanim"] != e["yeni_kullanim"]]
    no_degisen = [e for e in s["eslesen"] if e["eski_no"] != e["yeni_no"]]
    _ok("eşleşme (IoU): 8 ada eşlendi; kullanımı değişen 1 (numarası aynı), numarası değişen 1 (A? -> X9)",
        len(s["eslesen"]) == 8 and len(degisen) == 1 and degisen[0]["eski_no"] == degisen[0]["yeni_no"]
        and len(no_degisen) == 1 and no_degisen[0]["eski_no"] == str(no2) and no_degisen[0]["yeni_no"] == "X9"
        and all(e["iou"] > 0.99 for e in s["eslesen"]) and s["ozet"]["kullanimi_degisen"] == 1
        and s["ozet"]["numarasi_degisen"] == 1, str(s["ozet"]))
    k = ps.ada_katmani(s)
    durumlar = sorted(f["durum"] for f in k.getFeatures())
    _ok("ada değişiklik katmanı: eklenen, kalkan, kullanımı ve numarası değişen",
        durumlar == sorted(["eklenen", "kalkan", "kullanımı değişti", "numarası değişti"]), str(durumlar))
    fk = fark_katmani(fark, s["krs"])
    _ok("plan_farki.fark_katmani yeniden kullanılır: 3 değişen parça", fk.featureCount() == 3, str(fk.featureCount()))
    import openpyxl
    wb = openpyxl.load_workbook(ps.excel_yaz(os.path.join(tmpdir, "surum_farki"), s))
    _ok("Excel: plan_farki sayfaları + eklenen, kalkan, ada eşleşmesi", wb.sheetnames == [
        "Kullanım farkı", "Geçiş matrisi (ha)", "Değişen alanlar", "Eklenen adalar", "Kalkan adalar",
        "Ada eşleşmesi"] and wb["Ada eşleşmesi"].max_row == 9, str(wb.sheetnames))
    s2 = ps.surumle_karsilastir(yol2, project)
    _ok("son sürümle karşılaştırma: değişiklik yok", s2["fark"].degisen_m2 < 1.0 and not s2["eklenen"]
        and not s2["kalkan"] and s2["ozet"]["kullanimi_degisen"] == 0, str(s2["ozet"]))
    alan.rollBack()
    project.clear()


def test_resmi(tmpdir):
    from pln3113_nip.core import plan_surumu as ps
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _line

    print("Plan sürümleri (resmî şema, duman)")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_plan.gpkg")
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
    adalar = _sirala(ara.getFeatures())
    adalara_fonksiyon_ver(ORTA, project, hedefler=[(ara, [adalar[0].id()])])
    konut = find_mpyy_layer("GelismeKonut", project)
    diger = find_mpyy_layer("DigerYolNesneleri", project)
    yol = ps.surum_kaydet(project)
    _ok("resmî: sürüm adı ve tablolar (konut 1, ara katman 3, Yolorta, platform, ada kenarı)",
        re.search(r"resmi_plan_surum_\d{8}_\d{4}\.gpkg$", yol) is not None
        and _surum(yol, "GelismeKonut").featureCount() == 1 and _surum(yol, ps.ARA_TABLO).featureCount() == 3
        and _surum(yol, "Yolorta").featureCount() == yo.featureCount()
        and _surum(yol, "DigerYolNesneleri").featureCount() == diger.featureCount()
        and _surum(yol, "AdaKenari").featureCount() == find_mpyy_layer("AdaKenari", project).featureCount(),
        os.path.basename(yol))
    _ok("resmî: alanlar kayıt anındaki gibi", _alanlar(_surum(yol, "Yolorta")) == _alanlar(yo)
        and _alanlar(_surum(yol, "GelismeKonut")) == _alanlar(konut))
    hedef = next(f for f in ara.getFeatures())
    alan_m2 = _olcer(ara).measureArea(hedef.geometry())
    adalara_fonksiyon_ver(ORTA, project, hedefler=[(ara, [hedef.id()])])
    s = ps.surumle_karsilastir(yol, project)
    _ok("resmî: ara katmandan konut tablosuna geçen ada eşlenir, kullanımı değişir (alanıyla), eklenen/kalkan yok",
        not s["eklenen"] and not s["kalkan"] and s["ozet"]["kullanimi_degisen"] == 1
        and abs(s["fark"].gecis.get((ps.FONKSIYONSUZ, ORTA), 0) - alan_m2) < 1.0,
        f"{s['ozet']} {s['fark'].gecis.get((ps.FONKSIYONSUZ, ORTA), 0):.1f}/{alan_m2:.1f}")
    project.clear()


def run_all(tmpdir):
    test_birlesik(tmpdir)
    test_resmi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-surum-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-surum-")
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

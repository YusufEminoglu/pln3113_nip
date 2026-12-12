# -*- coding: utf-8 -*-
"""QGIS testi: ayrı dosyalarda çizilmiş planların taranıp birleştirilmesi (core.plan_birlestir).

Kurgu: bir plan iki öğrenci arasında bölünmüş (A batı, B doğu; birleşik şema, 1/5.000).
- A: yatay ana yol (x -50..300) + dikey yol, iki ada, plan sınırı, sahte aks (ada kenarından dönmüş),
  yol fonksiyonu yazılmış ada kenarı, geçersiz (kendini kesen) ada, birebir iki kez çizilmiş ada.
- B: ana yolun devamı 1,5 m boşlukla (x 301.5..600), A'nın dikey yolunun aynısı (çift aks), A'nın
  adasıyla 20 m² çakışan ada, A ile aynı AdaNo, kendi plan sınırı; EPSG:5254'te (dönüştürülmeli).
- C: resmî MPYY şemasında boş dosya (dışarıda kalmalı).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_birlestir_qgis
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

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,  # noqa: E402
                       QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer, QgsVectorLayerUtils)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _poly(pts):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in pts + [pts[0]]]])


def _kutu(x1, y1, x2, y2):
    return _poly([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])


def _fonk(sinif, tur):
    from pln3113_nip.core.nip_birlesik import katalog_satirlari
    return next(s["fonksiyon"] for s in katalog_satirlari() if s["geometri"] == sinif and s["mpyy_tur"] == tur)


def _plan(tmp, ad, cizim, krs="EPSG:5253"):
    """Yeni birleşik plan: cizim(alan, cizgi) nesneleri ekler; yol ağı kurulur, kaydedilir, proje boşaltılır."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    project = QgsProject.instance()
    gpkg = os.path.join(tmp, f"{ad}.gpkg")
    create_nip_workspace(gpkg, crs=krs, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    from pln3113_nip.core.ada_no import ada_no_alani_tamamla
    ada_no_alani_tamamla(alan)
    don = None
    if krs != "EPSG:5253":
        don = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:5253"), QgsCoordinateReferenceSystem(krs),
                                     project)

    def ekle(katman, g, degerler):
        g = QgsGeometry(g)
        if don is not None:
            g.transform(don)
        alanlar = katman.fields()
        f = QgsVectorLayerUtils.createFeature(katman, g, {alanlar.indexOf(k): v for k, v in degerler.items()})
        katman.addFeature(f)
    alan.startEditing()
    cizgi.startEditing()
    sonra = cizim(alan, cizgi, ekle)
    alan.commitChanges()
    cizgi.commitChanges()
    yol_agini_guncelle()
    if sonra:
        sonra(alan, cizgi)
    project.clear()
    return gpkg


def run_all(tmp):
    from pln3113_nip.core import plan_birlestir as pb
    from pln3113_nip.core.nip_workspace import create_nip_workspace
    from pln3113_nip.core.plan_denetimi import HATA, UYARI

    yol2, konut, sinir = "İKİNCİ DERECE YOL", _fonk("alan", "GelismeKonut"), _fonk("alan", "PlanSiniri")
    egitim = _fonk("alan", "EgitimTesisAlani")

    def a_ciz(alan, cizgi, ekle):
        ekle(cizgi, _line([(-50, 100), (300, 100)]), {"fonksiyon": yol2})
        ekle(cizgi, _line([(150, -50), (150, 300)]), {"fonksiyon": yol2})
        ekle(alan, _kutu(-60, -60, 300, 320), {"fonksiyon": sinir})
        ekle(alan, _kutu(10, 120, 130, 220), {"fonksiyon": konut, "AdaNo": "101"})
        ekle(alan, _kutu(170, 120, 290, 220), {"fonksiyon": egitim, "AdaNo": "102"})
        ekle(alan, _kutu(10, 10, 130, 80), {"fonksiyon": konut, "AdaNo": "103"})
        ekle(alan, _kutu(10, 10, 130, 80), {"fonksiyon": konut, "AdaNo": "103"})  # birebir kopya
        ekle(alan, _poly([(170, 10), (290, 80), (290, 10), (170, 80)]), {"fonksiyon": konut})  # kendini kesen

    def a_boz(alan, cizgi):
        # Bugünkü hata: iki ada kenarı yol ortasına dönmüş, bir ada kenarına yol fonksiyonu yazılmış.
        from qgis.core import QgsVectorDataProvider  # noqa: F401
        kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
        pr = cizgi.dataProvider()
        i_t, i_f = cizgi.fields().indexOf("mpyy_tur"), cizgi.fields().indexOf("fonksiyon")
        pr.changeAttributeValues({kenar[0].id(): {i_t: "Yolorta", i_f: "BİRİNCİ DERECE YOL"},
                                  kenar[1].id(): {i_t: "Yolorta", i_f: "BİRİNCİ DERECE YOL"},
                                  kenar[2].id(): {i_f: "BİRİNCİ DERECE YOL"}})

    def b_ciz(alan, cizgi, ekle):
        ekle(cizgi, _line([(301.5, 100), (600, 100)]), {"fonksiyon": yol2})  # 1,5 m dikiş boşluğu
        ekle(cizgi, _line([(150, -50), (150, 300)]), {"fonksiyon": yol2})    # A'daki aksın aynısı
        ekle(cizgi, _line([(450, -50), (450, 300)]), {"fonksiyon": yol2})
        ekle(alan, _kutu(300, -60, 610, 320), {"fonksiyon": sinir})
        ekle(alan, _kutu(310, 120, 430, 220), {"fonksiyon": konut, "AdaNo": "101"})  # aynı AdaNo
        ekle(alan, _kutu(126, 10, 146, 80), {"fonksiyon": egitim})  # A'nın adasıyla 4 x 70 = 280 m² çakışma

    print("Kısa aks çift sayılmaz")
    from pln3113_nip.core.plan_birlestir import Kayit, _aks_denetimi, _Bulgular, Kaynak, Ayarlar
    capraz = Kayit("Yolorta", 0, 1, {}, _line([(0, 0), (1000, 1000)]))
    kisa = Kayit("Yolorta", 1, 2, {}, _line([(800, 100), (800.8, 100)]))
    _aks_denetimi({"Yolorta": [capraz, kisa]}, "mpyy_117", [Kaynak("a", "a"), Kaynak("b", "b")], _Bulgular(), 1.0,
                  Ayarlar(uclari_yakala=False))
    _ok("uzaktaki kısa aks alınır (yalnız kutusu öteki aksın kutusunda)", kisa.alindi)

    a = _plan(tmp, "ogrenci_a", a_ciz)
    a_boz_yol = a

    def bozuk_yaz():
        lyr = QgsVectorLayer(f"{a_boz_yol}|layername=nip_cizgi", "c", "ogr")
        a_boz(None, lyr)
    bozuk_yaz()
    b = _plan(tmp, "ogrenci_b", b_ciz, krs="EPSG:5254")
    c = os.path.join(tmp, "resmi.gpkg")
    create_nip_workspace(c, schema_type="mpyy_117")

    altlik = os.path.join(tmp, "altlik.gpkg")
    from qgis.core import QgsVectorFileWriter, QgsFields, QgsWkbTypes, QgsCoordinateTransformContext
    sec = QgsVectorFileWriter.SaveVectorOptions()
    sec.driverName, sec.layerName = "GPKG", "parseller"
    yz = QgsVectorFileWriter.create(altlik, QgsFields(), QgsWkbTypes.Type.Polygon,
                                    QgsCoordinateReferenceSystem("EPSG:5253"), QgsCoordinateTransformContext(), sec)
    del yz
    s0 = pb.tara([altlik, a, b])
    _ok("plan olmayan GeoPackage dışarıda, ölçü şema sonraki dosyadan", s0.kaynaklar[0].disarida
        and not s0.kaynaklar[1].disarida and not s0.kaynaklar[2].disarida and s0.sema == "mpyy_birlesik",
        str([k.disarida for k in s0.kaynaklar]))
    _ok("tarama sonrası kaynak katmanlar bırakıldı", all(not k.tablolar for k in s0.kaynaklar))

    print("Tarama (çakışma kesme kapalı)")
    sonuc = pb.tara([a, b, c])
    turler = {(x["seviye"], x["tur"]) for x in sonuc.bulgular}
    for x in sonuc.bulgular:
        print("   ", pb.SEVIYE_ADI[x["seviye"]], "|", x["tur"], "|", x.get("dosya"), "|", x["aciklama"][:110])
    _ok("C (resmî şema) dışarıda", sonuc.kaynaklar[2].disarida and (HATA, "Şema") in turler)
    _ok("B dönüştürüldü (KRS)", (pb.DUZELTILDI, "Koordinat sistemi") in turler)
    _ok("sahte aks ayıklandı", (pb.DUZELTILDI, "Sahte aks") in turler)
    _ok("ada kenarı fonksiyonu geri yazıldı", (pb.DUZELTILDI, "Ada kenarı fonksiyonu") in turler)
    _ok("geçersiz ada onarıldı", (pb.DUZELTILDI, "Geçersiz geometri") in turler)
    _ok("dosya içi kopya ayıklandı", (pb.DUZELTILDI, "Kopya nesne") in turler)
    _ok("çift aks ayıklandı", (pb.DUZELTILDI, "Çift aks") in turler)
    _ok("dikişteki açık uç aksa taşındı", (pb.DUZELTILDI, "Dikiş") in turler)
    _ok("ada çakışması hata (kesme kapalı)", (HATA, "Ada çakışması") in turler)
    _ok("AdaNo tekrarı uyarı", (UYARI, "Ada numarası") in turler)
    _ok("plan sınırları birleştirildi", (pb.DUZELTILDI, "Plan sınırı") in turler)
    _ok("hata varken zorlamadan birleştirilmez", _hata_verir(lambda: pb.birlestir(sonuc, os.path.join(tmp, "x.gpkg"))))
    _ok("kaynak dosyanın üzerine yazılmaz", _hata_verir(lambda: pb.birlestir(sonuc, a, zorla=True)))

    print("Tarama (çakışma kesme açık) ve birleştirme")
    sonuc = pb.tara([a, b, c], pb.Ayarlar(ada_cakismasini_kes=True))
    turler = {(x["seviye"], x["tur"]) for x in sonuc.bulgular}
    _ok("çakışma kesildi", (pb.DUZELTILDI, "Ada çakışması") in turler and (HATA, "Ada çakışması") not in turler)
    cikti = os.path.join(tmp, "birlesik.gpkg")
    out = pb.birlestir(sonuc, cikti, zorla=True)  # yalnız C'nin şema hatası kalır
    _ok("birleşik plan ve rapor yazıldı", os.path.exists(cikti) and os.path.exists(out["rapor"]), str(out["tablolar"]))
    cizgi = QgsVectorLayer(f"{cikti}|layername=nip_cizgi", "c", "ogr")
    alan = QgsVectorLayer(f"{cikti}|layername=nip_alan", "a", "ogr")
    _ok("birleşik plan KRS'si ilk dosyanınki", cizgi.crs().authid() == "EPSG:5253", cizgi.crs().authid())
    aks = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("sahte aks birleşik planda yok", all(not f["AdaKenariCizgiTip"] for f in aks))
    dikey = [f for f in aks if abs(f.geometry().boundingBox().xMinimum() - (X0 + 150)) < 0.01
             and f.geometry().boundingBox().width() < 0.01]
    _ok("ortak dikey aks bir kez", len({round(f.geometry().length(), 1) for f in dikey}) >= 1
        and sum(f.geometry().length() for f in dikey) < 351, f"{sum(f.geometry().length() for f in dikey):.1f} m")
    uc = QgsGeometry.fromPointXY(QgsPointXY(X0 + 300, Y0 + 100))
    _ok("B'nin ana yolu A'nın ucuna bağlandı", any(f.geometry().distance(uc) < 1e-6 and
                                                   f.geometry().boundingBox().xMaximum() > X0 + 400 for f in aks))
    kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    _ok("ada kenarlarının fonksiyonu ada kenarı", all(str(f["fonksiyon"]).startswith("ADA KENARI") for f in kenar))
    sinirlar = [f for f in alan.getFeatures() if f["mpyy_tur"] == "PlanSiniri"]
    _ok("tek plan sınırı (A ∪ B)", len(sinirlar) == 1 and abs(sinirlar[0].geometry().area() - 670 * 380) < 5,
        f"{len(sinirlar)} {[round(f.geometry().area()) for f in sinirlar]}")
    gecerli = all(f.geometry().isGeosValid() for f in alan.getFeatures())
    _ok("bütün alan geometrileri geçerli", gecerli)
    kopya = [f for f in alan.getFeatures() if f["AdaNo"] == "103"]
    _ok("kopya ada bir kez", len(kopya) == 1, str(len(kopya)))
    from pln3113_nip.core.mpyy_turleri import MOSAIC_TYPES
    adalar = [f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] in MOSAIC_TYPES
              and f["mpyy_tur"] != "DigerYolNesneleri"]
    ust_uste = sum(1 for i in range(len(adalar)) for j in range(i + 1, len(adalar))
                   if adalar[i].intersection(adalar[j]).area() > 1.0)
    _ok("birleşik planda üst üste ada kalmadı (çakışan ada kesildi)", ust_uste == 0, str(ust_uste))
    rapor = QgsVectorLayer(f"{cikti}|layername={pb.RAPOR_TABLOSU}", "r", "ogr")
    _ok("bulgular rapor tablosunda", rapor.isValid() and rapor.featureCount() == len(sonuc.bulgular),
        f"{rapor.featureCount()} / {len(sonuc.bulgular)}")
    _ok("var olan çıktının üzerine yazılmaz", _hata_verir(lambda: pb.birlestir(sonuc, cikti, zorla=True)))

    print("Başka plan açıkken yükleme")
    from pln3113_nip.core.nip_workspace import load_nip_layers
    load_nip_layers(a, project=QgsProject.instance())
    ikinci = os.path.join(tmp, "birlesik_2.gpkg")
    pb.birlestir(pb.tara([a, b], pb.Ayarlar(ada_cakismasini_kes=True)), ikinci, zorla=True)
    once_a = QgsVectorLayer(f"{a}|layername=nip_cizgi", "x", "ogr").featureCount()
    r0 = pb.birlesik_plani_yukle(ikinci)
    _ok("başka plan açıkken yol ağı onarılmaz, nedeni söylenir", r0["yol_agi"] is None and r0["onar_atlandi"]
        and "ogrenci_a.gpkg" in r0["onar_atlandi"], str(r0["onar_atlandi"]))
    _ok("kaynak plan değişmedi", QgsVectorLayer(f"{a}|layername=nip_cizgi", "x", "ogr").featureCount() == once_a)
    QgsProject.instance().clear()

    print("Projeye yükleme ve yol ağını onarma")
    r = pb.birlesik_plani_yukle(cikti)
    from pln3113_nip.core import nip_birlesik as nb
    c2 = nb.birlesik_katman("cizgi")
    yol = r["yol_agi"] or {}
    _ok("yol ağı onarıldı, hata yok", yol and not yol.get("hata"), str(yol.get("hata"))[:200])
    kenar = [f for f in c2.getFeatures(QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'AdaKenari'"))]
    _ok("dikişte ada kenarı akslardan yeniden kuruldu", len(kenar) >= 6, str(len(kenar)))
    QgsProject.instance().clear()

    print("Pencere")
    from pln3113_nip.maptools.plan_birlestir_penceresi import PlanBirlestirPenceresi
    p = PlanBirlestirPenceresi(None)
    for yol in (a, b, a):
        p._ekle(yol)
    _ok("pencere: aynı dosya iki kez eklenmez", p.dosyalar() == [a, b], str(p.dosyalar()))
    p.liste.setCurrentRow(1)
    p._tasi(-1)
    _ok("pencere: öncelik sırası değişir", p.dosyalar() == [b, a])
    p.liste.setCurrentRow(1)
    p._tasi(-1)
    p.chk_kes.setChecked(True)
    p.chk_yukle.setChecked(False)
    s2 = p.tara()
    _ok("pencere: tarama listesi dolu, birleştir açık", s2 is not None and p.tablo.rowCount() == len(s2.bulgular)
        and p.btn_birlestir.isEnabled())
    p.tablo.selectRow(0)
    p.cikti.setText(os.path.join(tmp, "pencere_birlesik"))
    out2 = p.birlestir(onayli=True)
    _ok("pencere: birleşik plan yazıldı (.gpkg eklendi)", out2 is not None
        and os.path.exists(os.path.join(tmp, "pencere_birlesik.gpkg")))
    p.chk_sinir.setChecked(False)
    _ok("pencere: seçenek değişince yeniden tarama istenir", p.sonuc is None and not p.btn_birlestir.isEnabled())
    p.deleteLater()
    return all(_RESULTS)


def _hata_verir(fn) -> bool:
    try:
        fn()
    except (ValueError, FileExistsError):
        return True
    return False


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-birlestir-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-birlestir-")
    try:
        return run_all(tmp)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\n{sum(_RESULTS)}/{len(_RESULTS)} PASS")
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

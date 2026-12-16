# -*- coding: utf-8 -*-
"""QGIS testi: sürüklenen birleşik plan dosyası "Birleşik veritabanı" yüklemesinin düzeniyle açılır.

GeoPackage QGIS'e sürüklenince katmanlar dosyadaki varsayılan stille gelir; o stilin tür varsayılanı katalogu
adıyla okur. Katalog tablosu projede yoksa her değişiklik mpyy_tur'u boşaltıyordu: fonksiyon "verildi" ama ada
boyanmadı, yeni yol ve yolsuz ada kenarı yol motoruna görünmedi (Yiğit, 14 Aralık 2026).

- Sürüklenen plan katmanları kaldırılır, dosya eklentinin grubuyla (katalog tabloları dahil) yeniden açılır.
- Katalog bağı kopukken türü boşalmış nesneler katalogdan onarılır; fonksiyon ataması türü yazar.
- Aynı dosya yeniden sürüklenirse yalnız kopya kaldırılır.
- Proje dosyasından açılan düzgün katmanlara dokunulmaz; sürüklenip kaydedilmiş (bağı kopuk) proje onarılır.
- Kaydedilmemiş düzenlemesi olan katman kaldırılmaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_surukle_birak_qgis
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

from qgis.core import (QgsApplication, QgsDefaultValue, QgsFeature, QgsGeometry, QgsPointXY,  # noqa: E402
                       QgsProject, QgsVectorLayer)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))


def _bekle(sure=0.3):
    from qgis.PyQt.QtCore import QCoreApplication
    son = time.perf_counter() + sure
    while time.perf_counter() < son:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _kare(x, y, a=50):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y), QgsPointXY(X0 + x + a, Y0 + y),
                                       QgsPointXY(X0 + x + a, Y0 + y + a), QgsPointXY(X0 + x, Y0 + y + a)]])


def _ekle(gpkg, tablo, geom, nitelik):
    """Eski (bozuk) oturumda yazılmış nesne: fonksiyon dolu, tür boş. Sağlayıcıya doğrudan yazılır."""
    lyr = QgsVectorLayer(f"{gpkg}|layername={tablo}", tablo, "ogr")
    f = QgsFeature(lyr.fields())
    f.setGeometry(geom)
    for k, v in nitelik.items():
        f.setAttribute(k, v)
    ok = lyr.dataProvider().addFeatures([f])[0]
    del lyr
    return ok


def _surukle(project, gpkg, tablolar=("nip_nokta", "nip_cizgi", "nip_alan"), grup="plan.gpkg"):
    """QGIS'in bırakma davranışı: tablolar dosya adlı bir gruba, dosyadaki varsayılan stille eklenir."""
    kok = project.layerTreeRoot()
    g = kok.findGroup(grup) or kok.insertGroup(0, grup)
    out = []
    for t in tablolar:
        lyr = QgsVectorLayer(f"{gpkg}|layername={t}", t, "ogr")
        project.addMapLayer(lyr, False)
        g.addLayer(lyr)
        out.append(lyr)
    return out


def _plan_katmanlari(project, tablo):
    from pln3113_nip.core.nip_birlesik import _gpkg_ve_tablo
    return [lyr for lyr in project.mapLayers().values()
            if isinstance(lyr, QgsVectorLayer) and _gpkg_ve_tablo(lyr.source())[1] == tablo]


def run_all(tmp):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver

    project = QgsProject.instance()
    gpkg = os.path.join(tmp, "plan.gpkg")
    nb.create_birlesik_workspace(gpkg)
    _ok("bozuk oturumun alanı yazıldı", _ekle(gpkg, "nip_alan", _kare(0, 0), {"fonksiyon": "PARK VE YEŞİL ALAN"}))
    _ok("bozuk oturumun yolu yazıldı", _ekle(gpkg, "nip_cizgi", QgsGeometry.fromPolylineXY(
        [QgsPointXY(X0 - 50, Y0 + 100), QgsPointXY(X0 + 200, Y0 + 100)]), {"fonksiyon": "BİRİNCİ DERECE YOL"}))
    _ok("fonksiyonsuz ada yazıldı", _ekle(gpkg, "nip_alan", _kare(60, 0), {}))

    # 0. Sorunun kendisi: izleyici yokken sürüklenen katmanda fonksiyon verilince tür boşalır.
    ham = _surukle(project, gpkg)
    alan = next(lyr for lyr in ham if lyr.name() == "nip_alan")
    _ok("sürüklenen katmanın katalog bağı kopuk", not nb.katalog_bagli_mi(alan, project))
    # Kasım 2026 dosyalarının (sınıfın çoğu) kayıtlı stilindeki tür varsayılanı: katalog yoksa NULL yazar.
    ti = alan.fields().indexOf("mpyy_tur")
    alan.setDefaultValueDefinition(ti, QgsDefaultValue(
        "attribute(get_feature('nip_fonksiyon_katalogu', 'anahtar', \"fonksiyon\" || '|alan'), 'mpyy_tur')", True))
    fid = next(f.id() for f in alan.getFeatures() if not f["fonksiyon"])
    alan.startEditing()
    adalara_fonksiyon_ver("TİCARET ALANI", project, hedefler=[(alan, [fid])])
    _ok("eski davranış yeniden üretildi: fonksiyon yazılır, tür boşalır",
        alan.getFeature(fid)["fonksiyon"] == "TİCARET ALANI" and not alan.getFeature(fid)["mpyy_tur"],
        repr(alan.getFeature(fid)["mpyy_tur"]))
    alan.rollBack()
    project.clear()

    # 1. Sürükle-bırak düzene alınır.
    nb.surukle_birak_izle(project)
    _surukle(project, gpkg)
    _bekle()
    kok = project.layerTreeRoot()
    grup = kok.findGroup(nb.GROUP_NAME)
    _ok("eklentinin grubu kuruldu", grup is not None)
    adlar = sorted(n.name() for n in grup.findLayers()) if grup else []
    _ok("katman adları eklentininki (katalog tabloları dahil)",
        adlar == sorted(["Alanlar", "Çizgiler", "Noktalar", "Ek-1e plan fonksiyonları", "Üst konu grupları",
                         "Alt sınıflar"]), str(adlar))
    _ok("bırakmanın açtığı grup kaldırıldı", kok.findGroup("plan.gpkg") is None)
    _ok("elle açılan kopya kalmadı", len(_plan_katmanlari(project, "nip_alan")) == 1
        and len(_plan_katmanlari(project, "nip_cizgi")) == 1)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    _ok("katalog bağı kuruldu", alan is not None and nb.katalog_bagli_mi(alan, project))
    park = next(f for f in alan.getFeatures() if f["fonksiyon"] == "PARK VE YEŞİL ALAN")
    _ok("türü boşalmış alan katalogdan onarıldı", park["mpyy_tur"] == "AcikYesilAlan", repr(park["mpyy_tur"]))
    yol = next(f for f in cizgi.getFeatures() if f["fonksiyon"] == "BİRİNCİ DERECE YOL")
    _ok("türü boşalmış yol onarıldı (Yolorta, YolTip)", yol["mpyy_tur"] == "Yolorta" and yol["YolTip"] == "1DereceYol",
        f"{yol['mpyy_tur']!r} {yol['YolTip']!r}")
    _ok("ada kenarı koruması bağlı", cizgi.id() in nb._KORUNAN_KATMANLAR)

    # 2. Fonksiyon ataması artık türü yazar.
    fid = next(f.id() for f in alan.getFeatures() if not f["fonksiyon"])
    alan.startEditing()
    adalara_fonksiyon_ver("TİCARET ALANI", project, hedefler=[(alan, [fid])])
    f = alan.getFeature(fid)
    _ok("fonksiyon ataması türü yazar", f["fonksiyon"] == "TİCARET ALANI" and f["mpyy_tur"] == "KentselCalisma",
        repr(f["mpyy_tur"]))
    _ok("değişiklik kaydedildi", alan.commitChanges())

    # 3. Aynı dosya yeniden sürüklenir: yalnız kopya kaldırılır.
    kimlik = alan.id()
    _surukle(project, gpkg, ("nip_alan",), grup="plan (2).gpkg")
    _bekle()
    _ok("ikinci sürükleme: tek alan katmanı, eklentininki kaldı",
        [lyr.id() for lyr in _plan_katmanlari(project, "nip_alan")] == [kimlik])

    # 4. Proje dosyasından açılan düzgün katmanlara dokunulmaz.
    qgz = os.path.join(tmp, "proje.qgz")
    _ok("proje kaydedildi", project.write(qgz))
    kimlikler = sorted(project.mapLayers())
    project.clear()
    _ok("proje açıldı", project.read(qgz))
    _bekle()
    _ok("proje açılışında katmanlar değişmedi", sorted(project.mapLayers()) == kimlikler)

    # 5. Sürüklenip kaydedilmiş (katalog bağı kopuk) proje açılınca düzene alınır.
    project.clear()
    nb.baglantilari_coz()
    _surukle(project, gpkg)
    qgz2 = os.path.join(tmp, "bozuk.qgz")
    project.write(qgz2)
    project.clear()
    nb.surukle_birak_izle(project)
    project.read(qgz2)
    _bekle()
    grup = project.layerTreeRoot().findGroup(nb.GROUP_NAME)
    _ok("bağı kopuk kaydedilmiş proje düzene alındı", grup is not None
        and nb.katalog_bagli_mi(nb.birlesik_katman("alan", project), project)
        and len(_plan_katmanlari(project, "nip_alan")) == 1)

    # 6. Kaydedilmemiş düzenleme varsa katman kaldırılmaz.
    project.clear()
    nb.baglantilari_coz()
    ham = _surukle(project, gpkg, ("nip_alan",))
    ham[0].startEditing()
    ham[0].changeAttributeValue(next(ham[0].getFeatures()).id(), ham[0].fields().indexOf("Adi"), "x")
    sonuc = nb.birlesik_dosyayi_duzenle(gpkg, project, [ham[0].id()])
    _ok("kaydedilmemiş düzenleme: uyarı, katman yerinde",
        sonuc and "uyari" in sonuc and project.mapLayer(ham[0].id()) is ham[0], str(sonuc))
    ham[0].rollBack()
    _ok("birleşik plan dosyası olmayan GeoPackage'a dokunulmaz",
        nb.birlesik_dosyayi_duzenle(os.path.join(tmp, "yok.gpkg"), project) is None)
    project.clear()
    nb.baglantilari_coz()

    # 7. Kataloğu silinmiş plan dosyası: sessiz kalmaz, onar penceresini önerir
    from osgeo import ogr
    katalogsuz = os.path.join(tmp, "katalogsuz.gpkg")
    shutil.copyfile(gpkg, katalogsuz)
    ds = ogr.Open(katalogsuz, 1)
    for i in range(ds.GetLayerCount() - 1, -1, -1):
        if ds.GetLayerByIndex(i).GetName() in ("nip_fonksiyon_katalogu", "nip_ust_gruplar", "nip_alt_siniflar"):
            ds.DeleteLayer(i)
    ds = None
    sonuc = nb.birlesik_dosyayi_duzenle(katalogsuz, project)
    _ok("kataloğu olmayan plan dosyası: uyarı ve 'Veritabanını onar' önerisi",
        sonuc is not None and "fonksiyon kataloğu yok" in sonuc.get("uyari", "")
        and "Veritabanını onar" in sonuc["uyari"], str(sonuc))

    # 8. 'Katmanları paketle' ile adı değişmiş tablolar: ipucu metni
    from qgis.core import QgsCoordinateTransformContext, QgsVectorFileWriter
    paket = os.path.join(tmp, "paket.gpkg")
    for i, (tablo, ad) in enumerate((("nip_alan", "Alanlar"), ("nip_cizgi", "Çizgiler"))):
        lyr = QgsVectorLayer(f"{gpkg}|layername={tablo}", ad, "ogr")
        sec = QgsVectorFileWriter.SaveVectorOptions()
        sec.driverName, sec.layerName = "GPKG", ad
        sec.actionOnExistingFile = (QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile if i == 0
                                    else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer)
        QgsVectorFileWriter.writeAsVectorFormatV3(lyr, paket, QgsCoordinateTransformContext(), sec)
        del lyr
    ipucu = nb.paket_ipucu(paket, "Alanlar")
    _ok("paketlenmiş dosya: 'Alanlar' için ipucu, tablo adları ve onar önerisi",
        ipucu is not None and "'Alanlar'" in ipucu and "Katmanları paketle" in ipucu and "Veritabanını onar" in ipucu,
        str(ipucu))
    _ok("ipucu yalnız plan tablosunda: eklentinin kendi dosyası ve var olmayan dosya için yok",
        nb.paket_ipucu(gpkg, "nip_alan") is None and nb.paket_ipucu(os.path.join(tmp, "yok.gpkg"), "x") is None)
    return all(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-surukle-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-surukle-")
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

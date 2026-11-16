# -*- coding: utf-8 -*-
"""QGIS testleri: v1.14.2 düzeltmeleri.

- Yol Çiz köşe yuvarlama: imleç son parçanın doğrultusunda geri dönünce sıfıra bölme olmaz.
- Plan Çiz: kavşak çözümü aracı açıkken bir çizim yardımcısı ya da palet düğmesine basılınca hata olmaz
  (iki araç aynı yuvayı paylaşır; kavşak aracında kod ve palet yoktur).
- Henüz oluşturulmamış pln_kavsak_cozumu ve pln_ada_hafizasi tabloları aranırken QGIS günlüğüne
  "Cannot find layer" yazılmaz.
- Katman seçici süzgeci ve stil kaydı kullanımdan kalkmış QGIS yöntemlerini çağırmaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_hata_1142_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsPointXY, QgsProject, QgsVectorLayer  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def test_kose_geri_donus():
    from pln3113_nip.core.mpyy_road import koseleri_yuvarla

    print("Köşe yuvarlama: aynı doğrultuda geri dönüş")
    noktalar = [QgsPointXY(0, 0), QgsPointXY(10, 0), QgsPointXY(5, 0)]
    try:
        sonuc = koseleri_yuvarla(noktalar, 3.0)
        hata = ""
    except ZeroDivisionError as exc:
        sonuc, hata = [], str(exc)
    _ok("geri dönen köşe sıfıra bölmez, köşe noktası kalır", not hata and any(
        abs(n.x() - 10) < 1e-9 and abs(n.y()) < 1e-9 for n in sonuc), hata or str(len(sonuc)))
    sonuc = koseleri_yuvarla([QgsPointXY(0, 0), QgsPointXY(10, 0), QgsPointXY(10, 10)], 3.0)
    _ok("dik köşe yine yuvarlanır", len(sonuc) > 3, str(len(sonuc)))


def test_kavsak_araci_sonra_yardimci():
    from pln3113_nip.core.kavsak_cozumu import DONEL, KANALIZE
    from pln3113_nip.maptools.kavsak_cozumu_tool import KavsakCozumuAraci
    from pln3113_nip.maptools.plan_araclari_tool import PlanAraci
    from pln3113_nip.tests.test_dock_qgis import Rig, pump

    print("Plan Çiz: kavşak çözümü aracı açıkken yardımcı ve palet düğmeleri")
    hatalar = []
    eski_kanca = sys.excepthook
    sys.excepthook = lambda tur, deger, iz: hatalar.append(f"{tur.__name__}: {deger}")
    rig = Rig()
    # Sınama arayüzünde durum çubuğu yok; araç mesajları QGIS'teki gibi pencerenin durum çubuğuna gider.
    rig.iface.statusBarIface = rig.window.statusBar
    try:
        dock = rig.dock
        kavsak = next(d for k, d in dock._plan_dugmeleri.items()
                      if k.startswith("kavsak:") and k.split(":", 1)[1] not in (KANALIZE, DONEL))
        yardimci = next(d for k, d in dock._plan_dugmeleri.items() if ":" not in k)
        palet = next(d for k, d in dock._plan_dugmeleri.items() if k.startswith("palet:"))
        kavsak.click()
        pump(0.1)
        _ok("kavşak çözümü aracı açıldı", isinstance(rig.canvas.mapTool(), KavsakCozumuAraci),
            type(rig.canvas.mapTool()).__name__)
        yardimci.click()
        pump(0.1)
        _ok("ardından yardımcı düğmesi hatasız açılır", not hatalar
            and isinstance(rig.canvas.mapTool(), PlanAraci), "; ".join(hatalar) or type(rig.canvas.mapTool()).__name__)
        kavsak.click()
        pump(0.1)
        palet.click()
        pump(0.1)
        _ok("kavşak aracından sonra palet düğmesi hatasız açılır", not hatalar
            and isinstance(rig.canvas.mapTool(), PlanAraci), "; ".join(hatalar) or type(rig.canvas.mapTool()).__name__)
        _ok("ölçü değeri okunurken kavşak aracı sorun çıkarmaz", isinstance(dock._plan_olcusu(), float))
    finally:
        sys.excepthook = eski_kanca
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_tablo_arama_gunlugu(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.ada_hafizasi import AdaHafizasi
    from pln3113_nip.core.nip_birlesik import create_birlesik_workspace, load_birlesik_layers

    print("Henüz olmayan tablolar aranırken QGIS günlüğü")
    gpkg = create_birlesik_workspace(str(Path(tmpdir) / "gunluk.gpkg"))
    proje = QgsProject.instance()
    proje.clear()
    load_birlesik_layers(gpkg, project=proje)
    mesajlar = []

    def _al(mesaj, *_):
        mesajlar.append(str(mesaj))

    gunluk = QgsApplication.messageLog()
    gunluk.messageReceived.connect(_al)
    try:
        QgsVectorLayer(f"{gpkg}|layername={kc.TABLO}", "deneme", "ogr")
        QgsApplication.processEvents()
        kontrol = any("Cannot find layer" in m for m in mesajlar)
        mesajlar.clear()
        sonuc = kc.cozum_katmani(proje, olustur=False)
        tablo = AdaHafizasi(gpkg)._tablo(olustur=False)
        QgsApplication.processEvents()
    finally:
        gunluk.messageReceived.disconnect(_al)
    yaziyor = [m for m in mesajlar if "Cannot find layer" in m]
    from qgis.core import Qgis
    if Qgis.versionInt() < 40000:
        _ok("sınama düzeneği: tabloyu doğrudan açmak uyarıyı günlüğe yazar", kontrol)
    else:  # QGIS 4 olmayan katmanı günlüğe yazmıyor; uyarı yalnız 3.x'te görünür
        print(f"  [INFO] QGIS {Qgis.QGIS_VERSION}: olmayan katman günlüğe yazılmıyor (düzenek denetimi atlandı)")
    _ok("kavşak çözümü ve ada hafızası tablosu yokken None döner", sonuc is None and tablo is None)
    _ok("aramalar 'Cannot find layer' yazmaz", not yaziyor, "; ".join(yaziyor))
    katman = kc.cozum_katmani(proje, olustur=True)
    _ok("istenince kavşak çözümü tablosu yine oluşturulur", katman is not None and katman.isValid())
    proje.clear()


def test_kullanimdan_kalkmis_yontemler(tmpdir):
    from qgis.gui import QgsMapLayerComboBox

    from pln3113_nip.core.compat import nokta_poligon_suzgeci, stili_veritabanina_yaz

    print("Kullanımdan kalkmış yöntemler")
    secici = QgsMapLayerComboBox()
    with warnings.catch_warnings(record=True) as kayit:
        warnings.simplefilter("always")
        secici.setFilters(nokta_poligon_suzgeci())
        katman = QgsVectorLayer("Point?crs=EPSG:5253", "nokta", "memory")
        stili_veritabanina_yaz(katman, "deneme", "deneme")
    kalkmis = [str(w.message) for w in kayit if issubclass(w.category, DeprecationWarning)]
    _ok("süzgeç ve stil kaydı uyarı vermez", not kalkmis, "; ".join(kalkmis))
    from qgis.core import QgsMapLayerProxyModel
    beklenen = int(QgsMapLayerProxyModel.Filter.PointLayer) | int(QgsMapLayerProxyModel.Filter.PolygonLayer)
    _ok("süzgeç nokta ve poligon katmanlarını seçer", int(secici.filters()) == beklenen, str(int(secici.filters())))


def run_all(tmpdir):
    for test in (test_kose_geri_donus, test_kavsak_araci_sonra_yardimci):
        test()
    test_tablo_arama_gunlugu(tmpdir)
    test_kullanimdan_kalkmis_yontemler(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-1142-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-1142-")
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

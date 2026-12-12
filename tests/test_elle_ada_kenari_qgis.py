# -*- coding: utf-8 -*-
"""QGIS testi: yolsuz (elle çizilmiş) ada kenarı.

Yol olmayan yerde adayı kapatan çizgi: AdaKenari (ÖNERİLEN), ElleKenar = 1.
- Doğusu açık blok (iki yatay yol, batıda dikey yol) elle kenarla kapanınca ada olur.
- Yol Ağını Onar (tam kurma) elle kenarı silmez; ada yerinde kalır.
- Adayı baştan sona kesen ikinci elle kenar adayı böler (parçalar aynı nitelikle).
- Yol platformunun içinde kalan kısım atılır; tamamen platformdaki çizgi reddedilir.
- Eski veritabanında ElleKenar alanı yoksa eklenir; e-Plan ön denetimi alanı XSD dışı saymaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_elle_ada_kenari_qgis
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

from qgis.core import QgsApplication, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _elle(cizgi):
    return [f for f in cizgi.getFeatures(QgsFeatureRequest().setFilterExpression(
        "\"mpyy_tur\" = 'AdaKenari' AND \"ElleKenar\" = 1"))]


def _adalar(alan):
    return [f for f in alan.getFeatures() if not f["mpyy_tur"] or f["mpyy_tur"] not in
            ("DigerYolNesneleri", "PlanSiniri")]


def run_all(tmp):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    project = QgsProject.instance()
    gpkg = os.path.join(tmp, "plan.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    _ok("yeni veritabanında ElleKenar alanı var", cizgi.fields().indexOf("ElleKenar") >= 0)
    fi = cizgi.fields().indexOf("fonksiyon")
    cizgi.startEditing()
    for pts in ([(-50, 0), (450, 0)], [(-50, 200), (450, 200)], [(0, -50), (0, 250)]):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), {fi: "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    once = len(_adalar(alan))
    print("Yolsuz ada kenarı:", once, "ada")

    try:
        pa.elle_ada_kenari_ekle(_line([(100, -3), (200, -3)]))
        reddedildi = False
    except ValueError:
        reddedildi = True
    _ok("tamamen yol platformundaki çizgi reddedilir", reddedildi)

    s = pa.hat_ekle(pa.ELLE_ADA_KENARI, _line([(300, -20), (300, 220)]))
    elle = _elle(cizgi)
    _ok("elle kenar yazıldı (AdaKenari, ÖNERİLEN, ElleKenar=1)", len(elle) == 1
        and elle[0]["fonksiyon"] == "ADA KENARI (ÖNERİLEN)" and elle[0]["AdaKenariCizgiTip"] == "Onerilen")
    ust, alt_ = elle[0].geometry().boundingBox().yMaximum() - Y0, elle[0].geometry().boundingBox().yMinimum() - Y0
    _ok("yol platformundaki uçlar kırpıldı", 180 < ust < 200 and 0 < alt_ < 20, f"{alt_:.1f}..{ust:.1f}")
    adalar = _adalar(alan)
    kapali = [f for f in adalar if f.geometry().boundingBox().xMaximum() <= X0 + 300.5
              and f.geometry().boundingBox().xMinimum() >= X0 - 0.5 and f.geometry().area() > 20000]
    _ok("açık blok kapandı: yeni ada", s["yeni_ada"] >= 1 and len(kapali) == 1,
        f"yeni {s['yeni_ada']}, {[round(f.geometry().area()) for f in adalar]}")
    ada_alani = kapali[0].geometry().area() if kapali else 0

    yol_agini_guncelle()  # Yol Ağını Onar: tam kurma
    _ok("Yol Ağını Onar elle kenarı silmez", len(_elle(cizgi)) == 1)
    kapali2 = [f for f in _adalar(alan) if abs(f.geometry().area() - ada_alani) < 50]
    _ok("ada onarımdan sonra yerinde", len(kapali2) == 1, str([round(f.geometry().area()) for f in _adalar(alan)]))

    s2 = pa.elle_ada_kenari_ekle(_line([(150, -20), (150, 220)]))
    parcalar = [f for f in _adalar(alan) if f.geometry().boundingBox().xMaximum() <= X0 + 300.5
                and f.geometry().area() > 5000]
    _ok("ikinci elle kenar adayı böler", s2["bolunen_ada"] == 1 and len(parcalar) == 2,
        f"{s2} {[round(f.geometry().area()) for f in parcalar]}")

    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    bulgular = eplan_on_denetim().get("bulgular", [])
    _ok("e-Plan ön denetimi ElleKenar'ı XSD dışı saymaz", not any("ElleKenar" in str(b.get("aciklama", ""))
                                                               for b in bulgular))

    # Eski veritabanı: alan yok -> eklenir
    from pln3113_nip.core.nip_workspace import elle_kenar_alani_tamamla
    from qgis.core import QgsVectorLayer
    eski = os.path.join(tmp, "eski.gpkg")
    create_nip_workspace(eski, schema_type="mpyy_birlesik")
    import sqlite3
    con = sqlite3.connect(eski)
    con.execute("ALTER TABLE nip_cizgi DROP COLUMN ElleKenar")
    con.commit()
    con.close()
    lyr = QgsVectorLayer(f"{eski}|layername=nip_cizgi", "c", "ogr")
    _ok("eski veritabanında alan yok (sınama düzeni)", lyr.fields().indexOf("ElleKenar") < 0)
    _ok("eski veritabanına alan eklenir", elle_kenar_alani_tamamla(lyr) and lyr.fields().indexOf("ElleKenar") >= 0)
    del lyr
    project.clear()
    return all(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-elle-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-elle-")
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

# -*- coding: utf-8 -*-
"""QGIS testi: öznitelik tablosunda çizgilerin fonksiyonu topluca değiştirilince ada kenarı yol ortasına dönmez.

Birleşik şemada Yolorta ve AdaKenari aynı çizgi tablosundadır; nesne türü fonksiyondan (güncellemede
uygulanan varsayılanla) gelir. Öğrenci bütün çizgileri seçip fonksiyonu yol yapınca ada kenarları
Yolorta'ya dönüyor, canlı izleyici bunların çevresine yeni platform ve kenar kuruyordu.

- Koruma: ada kenarının türü ve kod alanı değişmez, fonksiyonu geri yazılır.
- Eski sürümde kurulmuş (korumasız varsayılanlı) katman da proje açılırken korumayı alır.
- Canlı izleyici açıkken toplu değişiklik ve kayıt: aks ve kenar sayısı aynı kalır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_toplu_fonksiyon_qgis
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

from qgis.core import (QgsApplication, QgsDefaultValue, QgsGeometry, QgsPointXY, QgsProject,  # noqa: E402
                       QgsVectorLayerUtils)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _turler(cizgi):
    out = {}
    for f in cizgi.getFeatures():
        out[f["mpyy_tur"]] = out.get(f["mpyy_tur"], 0) + 1
    return out


def _bekle(sure=0.6):
    from qgis.PyQt.QtCore import QCoreApplication
    son = time.perf_counter() + sure
    while time.perf_counter() < son:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _hepsini_degistir(cizgi, fonk):
    """Öznitelik tablosunda bütün satırlar seçili, fonksiyon topluca değiştiriliyor."""
    fi = cizgi.fields().indexOf("fonksiyon")
    cizgi.beginEditCommand("toplu")
    for f in list(cizgi.getFeatures()):
        cizgi.changeAttributeValue(f.id(), fi, fonk)
    cizgi.endEditCommand()


def _kenar_denetle(ad, cizgi, kenar_fid):
    kenarlar = [cizgi.getFeature(i) for i in kenar_fid]
    _ok(f"{ad}: ada kenarları Yolorta'ya dönmedi", all(f["mpyy_tur"] == "AdaKenari" for f in kenarlar),
        str({f["mpyy_tur"] for f in kenarlar}))
    _ok(f"{ad}: ada kenarının fonksiyonu ve kodu korundu",
        all(f["fonksiyon"] == "ADA KENARI (ÖNERİLEN)" and f["AdaKenariCizgiTip"] == "Onerilen" for f in kenarlar),
        str({(f["fonksiyon"], f["AdaKenariCizgiTip"]) for f in kenarlar}))
    _ok(f"{ad}: ada kenarına yol kodu yazılmadı", all(not f["YolTip"] for f in kenarlar),
        str({f["YolTip"] for f in kenarlar}))
    aks = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok(f"{ad}: akslar yeni fonksiyonu aldı (1DereceYol)", aks and all(f["YolTip"] == "1DereceYol" for f in aks),
        str({f["YolTip"] for f in aks}))


def run_all(tmp):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici, yol_agini_guncelle

    project = QgsProject.instance()
    gpkg = os.path.join(tmp, "plan.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    fi = cizgi.fields().indexOf("fonksiyon")
    cizgi.startEditing()
    for pts in ([(-50, 100), (350, 100)], [(150, -50), (150, 350)]):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), {fi: "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    once = _turler(cizgi)
    kenar_fid = sorted(f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")
    print("Toplu fonksiyon değişikliği:", once)
    _ok("başlangıç: aks parçaları ve ada kenarları", once.get("Yolorta", 0) >= 2 and len(kenar_fid) >= 4)

    # 1. Koruma (izleyici kapalı): bütün çizgilerin fonksiyonu BİRİNCİ DERECE YOL.
    cizgi.startEditing()
    _hepsini_degistir(cizgi, "BİRİNCİ DERECE YOL")
    _bekle(0.2)
    _kenar_denetle("koruma", cizgi, kenar_fid)
    # Geri alma: toplu değişiklik Ctrl+Z ile geri alınabilmeli (koruma geri almayı yeniden yazmamalı).
    yigin = cizgi.undoStack()
    for _ in range(10):
        if yigin.index() == 0:
            break
        yigin.undo()
        _bekle(0.1)
    aks = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("koruma: Ctrl+Z toplu değişikliği geri alır (döngü yok)", yigin.index() == 0
        and all(f["fonksiyon"] == "İKİNCİ DERECE YOL" for f in aks), f"{yigin.index()}/{yigin.count()}")
    cizgi.rollBack()

    # 2. Eski sürümde kurulmuş katman: varsayılanlar korumasız; proje açılırken (layerWasAdded) korunur.
    ti = cizgi.fields().indexOf("mpyy_tur")
    korumali = cizgi.defaultValueDefinition(ti).expression()
    ham = korumali[korumali.index(", \"mpyy_tur\", ") + len(", \"mpyy_tur\", "):-1]
    cizgi.setDefaultValueDefinition(ti, QgsDefaultValue(ham, True))
    _ok("eski varsayılan geri kuruldu (sınama düzeni)", nb._ADA_KENARI_KOSULU not in
        cizgi.defaultValueDefinition(ti).expression())
    nb._katman_eklendi(cizgi)
    _ok("proje açılırken eski katmanın tür varsayılanı korumaya alınır",
        cizgi.defaultValueDefinition(ti).expression() == korumali)
    _ok("koruma iki kez sarmaz", nb._ada_kenari_varsayilanlari(cizgi) == 0)

    # 3. Canlı izleyici açık: toplu değişiklik, kayıt, yeniden kurma.
    izleyici = YolAgiIzleyici(gecikme_ms=50)
    izleyici.etkin(True)
    try:
        cizgi.startEditing()
        _hepsini_degistir(cizgi, "BİRİNCİ DERECE YOL")
        _bekle()
        cizgi.commitChanges()
        _bekle()
    finally:
        izleyici.etkin(False)
    sonra = _turler(cizgi)
    print("  türler:", sonra)
    _ok("izleyici: yeni aks ya da kenar türemedi (sayılar aynı)", sonra == once, f"{once} -> {sonra}")
    kenarlar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    _ok("izleyici: bütün ada kenarlarının fonksiyonu ada kenarı",
        all(f["fonksiyon"] == "ADA KENARI (ÖNERİLEN)" for f in kenarlar), str({f["fonksiyon"] for f in kenarlar}))
    nb.baglantilari_coz()
    return all(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-toplu-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-toplu-")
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

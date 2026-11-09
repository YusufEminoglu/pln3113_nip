# -*- coding: utf-8 -*-
"""QGIS değer testleri: Ek-2 kıyas tablosu (katmandan senaryo alanları, sınır, Excel çıktısı).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_ek2_kiyas_qgis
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

from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsRectangle, QgsVectorLayer  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _kare(x, y, w, h):
    return QgsGeometry.fromRect(QgsRectangle(X0 + x, Y0 + y, X0 + x + w, Y0 + y + h))


def _katman(nesneler, ad="plan"):
    lyr = QgsVectorLayer("Polygon?crs=EPSG:5253&field=fonksiyon:string", ad, "memory")
    for g, fonk in nesneler:
        f = QgsFeature(lyr.fields())
        f.setGeometry(g)
        f.setAttributes([fonk])
        lyr.dataProvider().addFeature(f)
    return lyr


def test_senaryo_ve_excel(tmpdir):
    from pln3113_nip.core.ek2_kiyas import nip_tablosu
    from pln3113_nip.core.ek2_kiyas_qgis import excel_yaz, senaryo_olustur

    print("Ek-2 kıyas: katmandan senaryo, sınır, Excel")
    plan = _katman([(_kare(0, 0, 100, 40), "İLKOKUL ALANI"),           # 4.000 m² < 5.000
                    (_kare(200, 0, 100, 80), "İLKOKUL ALANI"),         # 8.000 m²
                    (_kare(400, 0, 50, 40), "ANAOKULU"),               # 2.000 m²; sınırdan taşan yarısı
                    (_kare(0, 100, 300, 100), "PARK VE YEŞİL ALAN"),   # 30.000 m²
                    (_kare(0, 300, 100, 100), "GELİŞME KONUT ALANI"),  # Ek-2 dışı
                    (_kare(300, 300, 50, 50), None)])                  # kullanımı boş
    sinir = _katman([(_kare(-10, -10, 435, 500), "PLAN ONAMA SINIRI")], "sinir")  # x 425'te keser
    s, uyarilar = senaryo_olustur("revizyon", "Revizyon planı", plan, "fonksiyon", sinir, 52000)
    alanlar = {}
    for ad, alan in s.alanlar:
        alanlar.setdefault(ad, []).append(alan)
    _ok("sınır dışındaki kısım kırpılır (anaokulu 50 x 40 -> 25 x 40), elipsoit alanı ~düzlem alanı",
        abs(alanlar["ANAOKULU"][0] - 1000.0) < 15.0 and len(alanlar["İLKOKUL ALANI"]) == 2,
        str({k: [round(v) for v in a] for k, a in alanlar.items()}))
    _ok("kullanımı boş alan sayılmaz ve uyarılır", any("boş 1" in u for u in uyarilar), str(uyarilar))
    _ok("sınır alanı künyeye yazılır", s.sinir_adi == "sinir" and abs(s.sinir_alani_m2 - 435 * 500) < 2000,
        f"{s.sinir_alani_m2:.0f}")
    egitim = next(r for r in nip_tablosu([s]) if r["kategori"] == "EGITIM")["hucreler"][0]
    _ok("NİP kademesi: eğitim 3 alan, biri ilkokul asgarisinin (5.000 m²) altında, biri anaokulu asgarisinin",
        (egitim["saglayan"], egitim["saglamayan"]) == (1, 2), str(egitim))

    yol = excel_yaz(os.path.join(tmpdir, "kiyas"), [s])
    import openpyxl
    wb = openpyxl.load_workbook(yol)
    ayr = wb["Ayrıntılı (UİP kademesi)"]
    satirlar = {str(r[0].value).strip(): r for r in ayr.iter_rows(min_row=3) if r[0].value}
    ilkokul = satirlar["İlkokul"]
    _ok("Excel: üç sayfa; ayrıntılı sayfada ilkokul 12.000 m², 2 adet, 1 sağlayan, 1 sağlamayan",
        wb.sheetnames == ["Senaryolar", "Ayrıntılı (UİP kademesi)", "NİP kademesi"]
        and round(ilkokul[3].value) == 12000 and ilkokul[4].value == 2 and ilkokul[5].value == 1
        and ilkokul[6].value == 1, str([c.value for c in ilkokul[:9]]))
    _ok("Excel künyesi: nüfus grubu 0-75.000", wb["Senaryolar"]["E4"].value == "0-75.000",
        str(wb["Senaryolar"]["E4"].value))


def test_panel(tmpdir):
    print("Ek-2 kıyas paneli")
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from qgis.core import QgsProject
    rig = Rig()
    try:
        dock = rig.dock
        plan = _katman([(_kare(0, 0, 100, 60), "ORTAOKUL"), (_kare(200, 0, 100, 100), "SAĞLIK ALANI"),
                        (_kare(0, 0, 400, 200), "SAĞLIKLAŞTIRMA ALANI SINIRI")])  # statü: sayılmaz, listelenmez
        QgsProject.instance().addMapLayer(plan)
        g = dock._ek2_girdiler["meri"]
        g["katman"].setLayer(plan)
        g["nufus"].setValue(30000)
        pump(0.2)
        dock._on_ek2_hesapla()
        t = dock.tbl_ek2_nip
        satirlar = [t.item(i, 0).text().strip() for i in range(t.rowCount())]
        _ok("sütun kendiliğinden 'fonksiyon' seçilir, NİP tablosu 6 kategori ve toplam",
            g["sutun"].currentField() == "fonksiyon" and len(satirlar) == 7 and dock.btn_ek2_excel.isEnabled(),
            str(satirlar))
        _ok("gelişmiş kip kapalı: eşleşme otomatik, Eşleşmeler sekmesi gizli",
            not dock.chk_ek2_gelismis.isChecked() and not dock.wdg_ek2_gelismis.isVisibleTo(dock))
        dock.chk_ek2_gelismis.setChecked(True)
        pump(0.2)
        es = dock.tbl_ek2_eslesme
        son = es.columnCount() - 1
        satirlar_es = {es.item(i, 0).text(): i for i in range(es.rowCount())}
        secim = es.cellWidget(satirlar_es["ORTAOKUL"], son)
        _ok("gelişmiş kip: sütundaki iki benzersiz değer, senaryodaki adetleriyle; ilk seçenek 'Otomatik: ...'",
            set(satirlar_es) == {"ORTAOKUL", "SAĞLIK ALANI"} and secim.itemText(0).startswith("Otomatik:")
            and es.item(satirlar_es["ORTAOKUL"], 2).text() == "1", str(satirlar_es))
        secim.setCurrentIndex(1)  # Ek-2 dışı (elle)
        pump(0.2)
        egitim = next(i for i in range(t.rowCount()) if t.item(i, 0).text().startswith("EĞİTİM"))
        _ok("elle eşleşme tabloyu yeniler ve projeyle saklanır (ortaokul Ek-2 dışı -> eğitim 0 m²)",
            dock.tbl_ek2_nip.item(egitim, 3).text() == "0"
            and "ORTAOKUL" in QgsProject.instance().readEntry(*dock.EK2_ESLESME_OZELLIGI, "")[0],
            dock.tbl_ek2_nip.item(egitim, 3).text())
        dock.chk_ek2_gelismis.setChecked(False)
        pump(0.2)
        _ok("gelişmiş kip kapatılınca elle seçim kullanılmaz (eğitim yine sayılır), ama saklı kalır",
            dock.tbl_ek2_nip.item(egitim, 3).text() != "0"
            and "ORTAOKUL" in QgsProject.instance().readEntry(*dock.EK2_ESLESME_OZELLIGI, "")[0],
            dock.tbl_ek2_nip.item(egitim, 3).text())
        dock.chk_ek2_gelismis.setChecked(True)
        pump(0.2)
        es = dock.tbl_ek2_eslesme
        secim = es.cellWidget({es.item(i, 0).text(): i for i in range(es.rowCount())}["ORTAOKUL"], son)
        secim.setCurrentIndex(0)  # Otomatik'e dön
        pump(0.3)
        _ok("'Otomatik' seçilince elle eşleşme silinir", "ORTAOKUL" not in
            QgsProject.instance().readEntry(*dock.EK2_ESLESME_OZELLIGI, "")[0]
            and dock.tbl_ek2_nip.item(egitim, 3).text() != "0")
        dock.chk_ek2_gelismis.setChecked(False)
        QgsProject.instance().removeEntry(*dock.EK2_GELISMIS_OZELLIGI)
        QgsProject.instance().removeMapLayer(plan.id())
        QgsProject.instance().removeEntry(*dock.EK2_ESLESME_OZELLIGI)
    finally:
        rig.close()


def run_all(tmpdir):
    test_senaryo_ve_excel(tmpdir)
    test_panel(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-ek2-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-ek2-")
    try:
        return run_all(tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

# -*- coding: utf-8 -*-
"""QGIS değer testleri: Ek-2 kıyas tablosu (katmandan kıyaslanan alanlar, sınır, Excel çıktısı).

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

    print("Ek-2 kıyas: katmandan alanlar, sınır, Excel")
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


def _sinir_katmani(ad, g, tur=None):
    lyr = QgsVectorLayer("Polygon?crs=EPSG:5253&field=fonksiyon:string", ad, "memory")
    f = QgsFeature(lyr.fields())
    f.setGeometry(g)
    f.setAttributes([ad])
    lyr.dataProvider().addFeature(f)
    if tur:
        lyr.setCustomProperty("nip/mpyy_type", tur)
    return lyr


def test_sinir_otomatik(tmpdir):
    """Sınır kutuları: plan onama sınırı plandan, çalışma alanı katmanı, elle seçim, sınır yok."""
    import json
    from pln3113_nip.core.ek2_kiyas_qgis import senaryo_olustur
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from qgis.core import QgsProject
    print("Ek-2 kıyas: sınırın kendiliğinden bulunması")
    proje = QgsProject.instance()
    rig = Rig()
    ekler = []

    def ekle(lyr):
        proje.addMapLayer(lyr)
        ekler.append(lyr)
        return lyr
    try:
        dock = rig.dock
        dock.main_stack.setCurrentIndex(dock.ek2_page_index)
        g = dock._ek2_girdiler
        pump(0.2)
        _ok("planda sınır yok: üç sekmede de 'Sınır yok', plandan seçeneği listede yok",
            all(g[k]["sinir"].currentData() == dock.EK2_SINIR_YOK for k in g)
            and g["meri"]["sinir"].findData(dock.EK2_SINIR_PLANDAN) < 0,
            str([g[k]["sinir"].currentText() for k in g]))
        plan = ekle(_katman([(_kare(0, 0, 100, 40), "İLKOKUL ALANI"), (_kare(400, 0, 50, 40), "ANAOKULU"),
                             (_kare(0, 100, 300, 100), "PARK VE YEŞİL ALAN")]))
        ekle(_sinir_katmani("PLAN ONAMA SINIRI", _kare(-10, -10, 435, 500), "PlanSiniri"))
        pump(0.3)
        plandan = dock.EK2_SINIR_PLANDAN
        _ok("plan onama sınırı eklenince revizyon ve meri 'Plan onama sınırı (plandan)' olur",
            g["revizyon"]["sinir"].currentData() == plandan and g["meri"]["sinir"].currentData() == plandan
            and g["revizyon"]["sinir"].itemText(0) == "Plan onama sınırı (plandan)",
            str([g[k]["sinir"].currentText() for k in g]))
        _ok("çalışma alanı katmanı yokken fiziki de plandan sınırına düşer ve ipucu görünür",
            g["fiziki"]["sinir"].currentData() == plandan and not g["fiziki"]["ipucu"].isHidden()
            and "Çalışma alanı sınırı bulunamadı" in g["fiziki"]["ipucu"].text(), g["fiziki"]["ipucu"].text())
        g["revizyon"]["katman"].setLayer(plan)
        pump(0.2)
        g["revizyon"]["nufus"].setValue(52000)
        dock._on_ek2_hesapla()
        beklenen, _u = senaryo_olustur("revizyon", "Revizyon planı", plan, "fonksiyon",
                                       proje.mapLayersByName("PLAN ONAMA SINIRI")[0], 52000)
        s = dock._ek2_senaryolar[0]
        _ok("revizyon alanları plan onama sınırıyla kırpmaya eşit (anaokulu sınırda yarıya iner), künye adı 'Plan onama sınırı'",
            sorted(s.alanlar) == sorted(beklenen.alanlar) and s.sinir_adi == "Plan onama sınırı"
            and abs(s.sinir_alani_m2 - beklenen.sinir_alani_m2) < 1.0
            and abs(dict(s.alanlar)["ANAOKULU"] - 1000.0) < 15.0,
            str(s.alanlar))
        # Plan farkı düğmesi (1.21.0-1.24.0 arası sınır kutusu katman kutusu sanılıp AttributeError veriyordu)
        from unittest import mock
        g["meri"]["katman"].setLayer(plan)
        pump(0.2)
        uyarilar, once = [], set(proje.mapLayers())
        with mock.patch("pln3113_nip.dock.QMessageBox.warning", side_effect=lambda *a, **k: uyarilar.append(a[2])),                 mock.patch("pln3113_nip.dock.QFileDialog.getSaveFileName", return_value=("", "")):
            dock._on_ek2_fark()
        yeni = [proje.mapLayer(i) for i in set(proje.mapLayers()) - once]
        _ok("Plan farkı: plan onama sınırı (plandan) seçiliyken hata vermez, katman ekler, karşılaştırılan alan "
            "sınırla kırpılır (3,6 yerine 3,5 ha)",
            not uyarilar and len(yeni) == 1 and "karşılaştırılan alan 3,50 ha" in dock.lbl_ek2_durum.text(),
            f"{uyarilar} {dock.lbl_ek2_durum.text()}")
        for lyr in yeni:
            proje.removeMapLayer(lyr.id())
        calisma = ekle(_sinir_katmani("Çalışma alanı sınırı", _kare(-200, -200, 900, 900)))
        pump(0.3)
        _ok("'Çalışma alanı sınırı' katmanı eklenince fiziki onu seçer, ipucu kalkar; revizyon ve meri değişmez",
            g["fiziki"]["sinir"].currentData() == calisma.id() and g["fiziki"]["ipucu"].isHidden()
            and g["revizyon"]["sinir"].currentData() == plandan and g["meri"]["sinir"].currentData() == plandan,
            g["fiziki"]["sinir"].currentText())
        # elle seçim: otomatik varsayılan ezmez, projeyle saklanır
        meri = g["meri"]["sinir"]
        meri.setCurrentIndex(meri.findData(dock.EK2_SINIR_YOK))
        meri.activated.emit(meri.currentIndex())
        ekle(_sinir_katmani("Başka katman", _kare(0, 0, 10, 10)))
        pump(0.3)
        kayit = json.loads(proje.readEntry(*dock.EK2_SINIR_OZELLIGI, "")[0] or "{}")
        _ok("elle seçilen 'Sınır yok' yeni katman eklenince korunur ve projeye yazılır; öbür sekmeler otomatik kalır",
            meri.currentData() == dock.EK2_SINIR_YOK and kayit == {"meri": dock.EK2_SINIR_YOK}
            and g["revizyon"]["sinir"].currentData() == plandan, str(kayit))
        dock.chk_ek2_gelismis.setChecked(False)
        for lyr in ekler:
            proje.removeMapLayer(lyr.id())
        ekler.clear()
        pump(0.3)
        _ok("sınırlar kalkınca sınır kutuları 'Sınır yok'a döner (elle seçim de geçersiz)",
            all(g[k]["sinir"].currentData() == dock.EK2_SINIR_YOK for k in g),
            str([g[k]["sinir"].currentText() for k in g]))
        # çalışma alanı: özellikle işaretli, adı farklı katman
        isaretli = ekle(_sinir_katmani("kapsam", _kare(0, 0, 50, 50)))
        isaretli.setCustomProperty("pln3113_nip/calisma_alani", True)
        ekle(_sinir_katmani("calisma_alani_siniri", _kare(0, 0, 60, 60)))
        pump(0.3)
        _ok("pln3113_nip/calisma_alani işaretli katman ad eşleşmesinden önce gelir",
            g["fiziki"]["sinir"].currentData() == isaretli.id(), g["fiziki"]["sinir"].currentText())
    finally:
        for lyr in ekler:
            proje.removeMapLayer(lyr.id())
        proje.removeEntry(*dock.EK2_SINIR_OZELLIGI)
        rig.close()


def _yogunluklu(nesneler, ad):
    lyr = QgsVectorLayer("Polygon?crs=EPSG:5253&field=fonksiyon:string&field=YogunlukDeger:double", ad, "memory")
    for g, fonk, deger in nesneler:
        f = QgsFeature(lyr.fields())
        f.setGeometry(g)
        f.setAttributes([fonk, deger])
        lyr.dataProvider().addFeature(f)
    return lyr


def test_plandan(tmpdir):
    """Plandan düğmesi sekmede seçili katmana göre çalışır: plan katmanı -> plan bilançosu, başka katman ->
    katmandaki yoğunluklardan (NİP & DOP motoru); konutsuz katmanda kutu değişmez ve uyarı verilir."""
    print("Ek-2 kıyas: Plandan düğmesi sekmeye göre")
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from qgis.core import QgsProject
    rig = Rig()
    iletiler = []

    class _Cubuk:
        def __getattr__(self, ad):
            return lambda baslik, metin, *a, **k: iletiler.append((ad, metin))

    rig.iface.messageBar = lambda: _Cubuk()
    eski_katmanlar, eski_bilanco = pa.ada_katmanlari, rig.dock._bilanco
    plan = _yogunluklu([(_kare(0, 0, 100, 100), "GELİŞME KONUT ALANI", 200.0)], "plan_katmani")
    meri = _yogunluklu([(_kare(0, 0, 500, 200), "GELİŞME KONUT ALANI", 150.0),   # brüt 11 ha x 150 = 1.650
                        (_kare(600, 0, 100, 100), "PARK", None)], "meri_katman")
    fiziki = _yogunluklu([(_kare(0, 0, 100, 100), "PARK", None),
                          (_kare(200, 0, 100, 100), "CAMİ", None)], "fiziki_katman")
    proje = QgsProject.instance()
    for k in (plan, meri, fiziki):
        proje.addMapLayer(k)

    class _B:
        alt_nufus, ust_nufus = 5000.0, 12042.0

    try:
        dock = rig.dock
        pa.ada_katmanlari = lambda project=None: [plan]
        dock._bilanco = lambda: _B()

        def bas(kimlik):
            dock.sender = lambda: type("D", (), {"property": lambda self, ad: kimlik})()
            dock._on_ek2_plandan()

        for kimlik, katman in (("revizyon", plan), ("meri", meri), ("fiziki", fiziki)):
            g = dock._ek2_girdiler[kimlik]
            g["katman"].setLayer(katman)
            g["sutun"].setLayer(katman)
            g["sutun"].setField("fonksiyon")
            g["sinir"].setCurrentIndex(max(0, g["sinir"].findData(dock.EK2_SINIR_YOK)))
            g["nufus"].setValue(777)
        pump(0.2)
        bas("revizyon")
        _ok("plan katmanı: plan bilançosunun üst nüfusu yazılır", dock._ek2_girdiler["revizyon"]["nufus"].value() == 12042,
            str(dock._ek2_girdiler["revizyon"]["nufus"].value()))
        bas("meri")
        _ok("başka katman (meri): plan bilançosu değil, katmandaki yoğunluklardan 1.650 (10 ha konut + 1 ha park payı) x 150",
            abs(dock._ek2_girdiler["meri"]["nufus"].value() - 1650) <= 17
            and any("meri_katman katmanındaki yoğunluklardan" in m for _a, m in iletiler),
            f"{dock._ek2_girdiler['meri']['nufus'].value()} {iletiler[-1:]}")
        iletiler.clear()
        bas("fiziki")
        _ok("konutsuz katman (fiziki): kutu değişmez, 'yoğunluğu olan konut alanı yok' uyarısı",
            dock._ek2_girdiler["fiziki"]["nufus"].value() == 777
            and any(a == "pushWarning" and "yoğunluğu olan konut alanı yok" in m for a, m in iletiler), str(iletiler))
        _ok("Plandan düğmesinin ipucu fiziki sekmede sayım nüfusunu önerir",
            any("sayım nüfusunu" in b.toolTip() for b in dock.findChildren(type(dock.btn_ek2_hesapla))
                if b.text() == "Plandan" and b.property("ek2_senaryo") == "fiziki"))
    finally:
        pa.ada_katmanlari, rig.dock._bilanco = eski_katmanlar, eski_bilanco
        for k in (plan, meri, fiziki):
            proje.removeMapLayer(k.id())
        rig.close()


def run_all(tmpdir):
    test_senaryo_ve_excel(tmpdir)
    test_panel(tmpdir)
    test_sinir_otomatik(tmpdir)
    test_plandan(tmpdir)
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

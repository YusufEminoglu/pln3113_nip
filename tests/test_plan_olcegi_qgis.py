# -*- coding: utf-8 -*-
"""QGIS değer testleri: Plan ölçeği (1/5.000, 1/10.000, 1/25.000) desteği.

- Varsayılan ölçek 1/5.000 korunur (geriye dönük uyumluluk).
- 1/25.000 birleşik ve resmî MPYY 1.1.7 veritabanlarında harita birimli merkez sembolleri,
  taramalar, sınır yazıları ve ada numaraları 1/5.000'in 5 katıdır; mm çizgiler değişmez.
- Yol genişlik sembolü 1/25.000 planda 1:25.000'de görünür (en uzak ölçek 75.000), 1/5.000'de 15.000.
- GeoPackage'tan yeniden yüklenince plan ölçeği hatırlanır ve proje ölçeğine yazılır.
- Açık planda 1/5.000 -> 1/25.000 -> 1/5.000 canlı geçişi sembolleri, etiketleri ve paftayı günceller.
- Paneldeki Veritabanı ve Plan Çiz ölçek açılır listeleri tutarlı çalışır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_olcegi_qgis
"""
from __future__ import annotations

import math
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    Qgis,
    QgsApplication,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRuleBasedLabeling,
    QgsVectorLayerUtils,
)

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _merkez_isaret_boyutu(symbol) -> float | None:
    """Semboldeki ilk CentroidFill merkez işaretinin zemin metresi boyutu."""
    if symbol is None:
        return None
    for i in range(symbol.symbolLayerCount()):
        k = symbol.symbolLayer(i)
        if k.layerType() == "CentroidFill" and k.subSymbol() is not None:
            sub = k.subSymbol()
            for j in range(sub.symbolLayerCount()):
                mk = sub.symbolLayer(j)
                if mk.sizeUnit() in (Qgis.RenderUnit.MetersInMapUnits, Qgis.RenderUnit.MapUnits):
                    return float(mk.size())
    return None


def _ilk_mm_cizgi_genisligi(symbol) -> float | None:
    if symbol is None:
        return None
    for i in range(symbol.symbolLayerCount()):
        k = symbol.symbolLayer(i)
        if k.layerType() == "SimpleLine" and k.widthUnit() == Qgis.RenderUnit.Millimeters:
            return float(k.width())
        alt = _ilk_mm_cizgi_genisligi(k.subSymbol())
        if alt is not None:
            return alt
    return None


def _tur_kurali(renderer, tur: str):
    return next(r for r in renderer.rootRule().children() if f"'{tur}'" in (r.filterExpression() or ""))


def _alt_kural_sembol_boyutu(kural, etiket: str | None = None) -> float | None:
    for r in [kural] + list(kural.descendants()):
        if etiket and (r.label() or "").strip() != etiket:
            continue
        b = _merkez_isaret_boyutu(r.symbol())
        if b is not None:
            return b
    return None


def test_saf_yardimcilar():
    from pln3113_nip.core import plan_olcegi as po

    print("Saf ölçek yardımcıları")
    _ok("varsayılan ölçek 5000", po.VARSAYILAN_OLCEK == 5000 and po.olcek_gecerli(None) == 5000)
    _ok("geçersiz ölçekte 5000'e düşer", po.olcek_gecerli(-10) == 5000 and po.olcek_gecerli("abc") == 5000)
    _ok("Türkçe ölçek etiketi", po.olcek_etiketi(5000) == "1/5.000" and po.olcek_etiketi(25000) == "1/25.000")
    _ok("yol genişlik sembolü uzaklık sınırı",
        po.yol_genislik_en_uzak_olcek(5000) == 15000 and po.yol_genislik_en_uzak_olcek(25000) == 75000)
    _ok("ultra detay ölçeği",
        po.ultra_detay_olcegi_hesapla(5000) == 10000 and po.ultra_detay_olcegi_hesapla(25000) == 50000)
    _ok("varsayılan dosya adı ölçekle güncellenir",
        po.varsayilan_dosya_guncelle("C:/Projeler/1_5000_Nazim_Imar_Plani.gpkg", 25000)
        == "C:/Projeler/1_25000_Nazim_Imar_Plani.gpkg")
    _ok("özel dosya adına dokunulmaz",
        po.varsayilan_dosya_guncelle("C:/Projeler/izmir_plan.gpkg", 25000) == "C:/Projeler/izmir_plan.gpkg")


def test_birlesik_25000_ve_gecis(tmpdir):
    from pln3113_nip.core import ada_no, nip_birlesik as nb, pafta as pf, plan_olcegi as po
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK, create_nip_workspace, load_nip_layers
    from pln3113_nip.core.yol_genislik_sembolu import EN_UZAK_OLCEK, SEMBOL_ETIKETI

    print("Birleşik şema: 1/5.000 vs 1/25.000 semboller, etiketler ve pafta")
    r5 = nb.tam_renderer("alan", 5000)
    r25 = nb.tam_renderer("alan", 25000)
    b5 = _alt_kural_sembol_boyutu(_tur_kurali(r5, "EgitimTesisAlani"), "EĞİTİM ALANI")
    b25 = _alt_kural_sembol_boyutu(_tur_kurali(r25, "EgitimTesisAlani"), "EĞİTİM ALANI")
    _ok("1/25.000 merkez sembolü 1/5.000'in tam 5 katı (paftada yine 7 mm)",
        b5 is not None and b25 is not None and math.isclose(b25 / b5, 5.0, rel_tol=1e-4),
        f"5000: {b5}, 25000: {b25}")

    rc5 = nb.tam_renderer("cizgi", 5000)
    rc25 = nb.tam_renderer("cizgi", 25000)
    k5 = next(r for r in rc5.rootRule().children() if r.label() == SEMBOL_ETIKETI)
    k25 = next(r for r in rc25.rootRule().children() if r.label() == SEMBOL_ETIKETI)
    _ok("yol genişlik sembolü 1/5.000'de 15.000, 1/25.000'de 75.000 (1:25.000'de görünür)",
        k5.minimumScale() == EN_UZAK_OLCEK and k25.minimumScale() == 75000
        and k25.isScaleOK(25000) and not k25.isScaleOK(80000),
        f"5000: {k5.minimumScale()}, 25000: {k25.minimumScale()}")
    mm5 = _ilk_mm_cizgi_genisligi(k5.symbol())
    mm25 = _ilk_mm_cizgi_genisligi(k25.symbol())
    _ok("kâğıt birimindeki (mm) çizgi kalınlıkları 1/25.000'de değişmez",
        mm5 is not None and mm25 is not None and math.isclose(mm5, mm25, rel_tol=1e-6),
        f"5000: {mm5} mm, 25000: {mm25} mm")

    # 1/25.000 GeoPackage oluştur, yeniden yükle ve ölçeğin hatırlandığını sına
    project = QgsProject.instance()
    project.clear()
    gpkg25 = os.path.join(tmpdir, "plan_25000.gpkg")
    create_nip_workspace(gpkg25, schema_type=SCHEMA_BIRLESIK, olcek=25000)
    _ok("GeoPackage layer_styles ölçeği 25000 olarak saklar", po.gpkg_olcegi(gpkg25) == 25000,
        str(po.gpkg_olcegi(gpkg25)))

    load_nip_layers(gpkg25, project=project)
    alan = nb.birlesik_katman("alan", project)
    cizgi = nb.birlesik_katman("cizgi", project)
    _ok("yüklenince proje ve katman ölçeği 25000 olur",
        po.proje_olcegi(project) == 25000 and po.katman_olcegi(alan) == 25000 and po.katman_olcegi(cizgi) == 25000)

    # Eğitim adası ve plan sınırı ekle
    alan.startEditing()
    g_ada = QgsGeometry.fromPolygonXY([[QgsPointXY(500000, 4200000), QgsPointXY(501000, 4200000),
                                        QgsPointXY(501000, 4201000), QgsPointXY(500000, 4201000),
                                        QgsPointXY(500000, 4200000)]])
    g_snr = QgsGeometry.fromPolygonXY([[QgsPointXY(499500, 4199500), QgsPointXY(501500, 4199500),
                                        QgsPointXY(501500, 4201500), QgsPointXY(499500, 4201500),
                                        QgsPointXY(499500, 4199500)]])
    f_ada = QgsVectorLayerUtils.createFeature(alan, g_ada, {
        alan.fields().indexOf("fonksiyon"): "EĞİTİM ALANI",
    })
    f_snr = QgsVectorLayerUtils.createFeature(alan, g_snr, {
        alan.fields().indexOf("fonksiyon"): "PLAN ONAMA SINIRI",
        alan.fields().indexOf("PlanAdi"): "İzmir 25K Test",
    })
    alan.addFeatures([f_ada, f_snr])
    alan.commitChanges()
    nb.lejant_daralt(alan)

    egitim_25 = _alt_kural_sembol_boyutu(_tur_kurali(alan.renderer(), "EgitimTesisAlani"), "EĞİTİM ALANI")
    _ok("daraltılmış 1/25.000 katmanda eğitim sembolü 1/25.000 boyutunda",
        egitim_25 is not None and math.isclose(egitim_25, b25, rel_tol=1e-4), f"{egitim_25}")

    # Ada numarası etiketi 1/25.000'de 75 m (3 mm * 25)
    ada_no.numarala(project=project)
    ada_no.etiket_kur(alan)
    ada_kural_25 = next(
        r for r in alan.labeling().rootRule().children() if r.description() == ada_no.ETIKET
    )
    _ok("1/25.000 ada numarası etiketi 75 m (paftada 3 mm)",
        math.isclose(ada_kural_25.settings().format().size(), 75.0, rel_tol=1e-4),
        str(ada_kural_25.settings().format().size()))

    # 1/25.000 pafta PDF
    pafta_dir = os.path.join(tmpdir, "pafta25")
    yollar = pf.paftalari_yaz(project, pafta_dir, olcek=25000, kagit="A3", yatay=True, yoneticiye_ekle=True)
    duzen = project.layoutManager().layoutByName("Pafta 1")
    harita = pf.harita_ogesi(duzen) if duzen else None
    ogeler = {i.id(): i for i in duzen.items() if hasattr(i, "id")} if duzen else {}
    sb = ogeler.get("olcek_cubugu")
    baslik = ogeler.get("kunye_baslik")
    _ok("1/25.000 pafta PDF ve künye doğru",
        len(yollar) == 1 and os.path.getsize(yollar[0]) > 10 * 1024
        and harita is not None and abs(harita.scale() - 25000) <= 1.0
        and sb is not None and sb.unitsPerSegment() == 500
        and baslik is not None and baslik.text() == "1/25000 Nazım İmar Planı",
        f"ölçek={harita.scale() if harita else None}, başlık={baslik.text() if baslik else None}")

    # Canlı geçiş: 25.000 -> 5.000 -> 25.000
    gunc = po.plan_olcegini_uygula(5000, project)
    egitim_5 = _alt_kural_sembol_boyutu(_tur_kurali(alan.renderer(), "EgitimTesisAlani"), "EĞİTİM ALANI")
    ada_kural_5 = next(
        r for r in alan.labeling().rootRule().children() if r.description() == ada_no.ETIKET
    )
    cizgi_lbl_5 = [r.minimumScale() for r in cizgi.labeling().rootRule().children()]
    _ok("canlı geçiş 25.000 -> 5.000: sembol, ada etiketi ve yol etiketi sınırı 1/5.000'e döner",
        gunc >= 2 and math.isclose(egitim_5, b5, rel_tol=1e-4)
        and math.isclose(ada_kural_5.settings().format().size(), 15.0, rel_tol=1e-4)
        and all(s == EN_UZAK_OLCEK for s in cizgi_lbl_5),
        f"sembol={egitim_5}, ada={ada_kural_5.settings().format().size()}, cizgi_lbl={cizgi_lbl_5}")

    po.plan_olcegini_uygula(25000, project)
    egitim_25_b = _alt_kural_sembol_boyutu(_tur_kurali(alan.renderer(), "EgitimTesisAlani"), "EĞİTİM ALANI")
    ada_kural_25_b = next(
        r for r in alan.labeling().rootRule().children() if r.description() == ada_no.ETIKET
    )
    cizgi_lbl_25 = [r.minimumScale() for r in cizgi.labeling().rootRule().children()]
    _ok("canlı geçiş 5.000 -> 25.000 geri dönüşü tam tutar",
        math.isclose(egitim_25_b, b25, rel_tol=1e-4)
        and math.isclose(ada_kural_25_b.settings().format().size(), 75.0, rel_tol=1e-4)
        and all(s == 75000 for s in cizgi_lbl_25))
    project.clear()


def test_resmi_mpyy_ve_panel(tmpdir):
    from pln3113_nip.core import plan_olcegi as po
    from pln3113_nip.core.nip_workspace import (
        SCHEMA_MPYY_117,
        SCHEMA_YEREL_NIP,
        create_nip_workspace,
        find_mpyy_layer,
        load_nip_layers,
    )
    from pln3113_nip.tests.test_dock_qgis import Rig, pump

    print("Resmî MPYY 1.1.7 ve panel ölçek seçicileri")
    project = QgsProject.instance()
    project.clear()
    gpkg_r = os.path.join(tmpdir, "resmi_25k.gpkg")
    create_nip_workspace(gpkg_r, schema_type=SCHEMA_MPYY_117, olcek=25000)
    _ok("resmî MPYY 1.1.7 GeoPackage ölçeği 25000 saklar", po.gpkg_olcegi(gpkg_r) == 25000)
    load_nip_layers(gpkg_r, project=project)
    egitim = find_mpyy_layer("EgitimTesisAlani", project)
    yolorta = find_mpyy_layer("Yolorta", project)
    boy_25 = _alt_kural_sembol_boyutu(egitim.renderer().rootRule()) if egitim and egitim.renderer() else None
    po.plan_olcegini_uygula(5000, project)
    boy_5 = _alt_kural_sembol_boyutu(egitim.renderer().rootRule()) if egitim and egitim.renderer() else None
    _ok("resmî MPYY katmanı 25.000 -> 5.000 canlı ölçeklemede 5 kat küçülür",
        boy_25 is not None and boy_5 is not None and math.isclose(boy_25 / boy_5, 5.0, rel_tol=1e-4)
        and yolorta is not None and isinstance(yolorta.labeling(), QgsRuleBasedLabeling)
        and all(r.minimumScale() == 15000 for r in yolorta.labeling().rootRule().children()),
        f"25000: {boy_25}, 5000: {boy_5}")
    project.clear()

    rig = Rig()
    try:
        d = rig.dock
        _ok("panel varsayılan ölçekleri 1/5.000",
            d.cmb_db_olcek.currentData() == 5000 and d.cmb_plan_olcek.currentData() == 5000)
        d.cmb_db_olcek.setCurrentIndex(d.cmb_db_olcek.findData(25000))
        pump(0.05)
        _ok("Veritabanı ölçeği 1/25.000 seçilince varsayılan dosya adı güncellenir",
            "1_25000_Nazim_Imar_Plani.gpkg" in d.txt_db_path.text(), d.txt_db_path.text())
        d.cmb_db_schema.setCurrentIndex(d.cmb_db_schema.findData(SCHEMA_YEREL_NIP))
        pump(0.05)
        _ok("Yerel NİP seçilince ölçek 1/5.000'e kilitlenir",
            not d.cmb_db_olcek.isEnabled() and d.cmb_db_olcek.currentData() == 5000)
        d.cmb_db_schema.setCurrentIndex(d.cmb_db_schema.findData(SCHEMA_MPYY_117))
        pump(0.05)
        _ok("Resmî/Birleşik şemada ölçek yeniden etkin", d.cmb_db_olcek.isEnabled())
        d._olcek_degisimi_onayla = lambda _eski, _yeni: True
        d.cmb_plan_olcek.setCurrentIndex(d.cmb_plan_olcek.findData(25000))
        pump(0.05)
        _ok("Plan Çiz ölçek kutusu proje ölçeğini 25000 yapar", po.proje_olcegi(project) == 25000)
    finally:
        rig.close()


def test_tekerlek_onay_ve_veritabani(tmpdir):
    from qgis.PyQt.QtCore import QPoint, QPointF, Qt
    from qgis.PyQt.QtGui import QWheelEvent
    from qgis.PyQt.QtWidgets import QApplication

    from pln3113_nip.core import nip_birlesik as nb, plan_olcegi as po
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK, create_nip_workspace, load_nip_layers
    from pln3113_nip.tests.test_dock_qgis import Rig, pump

    print("Tekerlek koruması, ölçek değişimi onayı ve veritabanı ölçeği")

    # Eski (plan_olcegi sütunsuz) metadata tablosunda gpkg_kayitli_olcek ve gpkg_olcegi_yaz
    eski_gpkg = os.path.join(tmpdir, "eski_metadata.gpkg")
    con = sqlite3.connect(eski_gpkg)
    try:
        con.execute(
            "CREATE TABLE mpyy_metadata (dataset_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, "
            "workspace_kind TEXT NOT NULL, plan_levels TEXT NOT NULL)"
        )
        con.execute("INSERT INTO mpyy_metadata VALUES ('eski-1', 1, 'BIRLESIK', 'NIP')")
        con.commit()
    finally:
        con.close()
    _ok("plan_olcegi sütunsuz eski (1.15.4 öncesi) metadata'da kayıtlı ölçek 1/5.000",
        po.gpkg_kayitli_olcek(eski_gpkg) == 5000)
    yazildi = po.gpkg_olcegi_yaz(eski_gpkg, 10000)
    _ok("gpkg_olcegi_yaz eski metadata'da sütunu ekleyip ölçeği yazar",
        yazildi and po.gpkg_kayitli_olcek(eski_gpkg) == 10000,
        f"yazildi={yazildi}, kayitli={po.gpkg_kayitli_olcek(eski_gpkg)}")

    # 1/5.000 birleşik plan oluştur ve yükle
    project = QgsProject.instance()
    project.clear()
    gpkg5 = os.path.join(tmpdir, "plan_5000_tekerlek.gpkg")
    create_nip_workspace(gpkg5, schema_type=SCHEMA_BIRLESIK, olcek=5000)
    load_nip_layers(gpkg5, project=project)
    alan = nb.birlesik_katman("alan", project)
    _ok("1/5.000 planda gpkg_kayitli_olcek 5000", po.gpkg_kayitli_olcek(gpkg5) == 5000)

    rig = Rig()
    try:
        d = rig.dock
        pump(0.05)
        c = d.cmb_plan_olcek
        c.clearFocus()
        _ok("ölçek kutuları StrongFocus odak politikasında",
            c.focusPolicy() == Qt.FocusPolicy.StrongFocus
            and d.cmb_db_olcek.focusPolicy() == Qt.FocusPolicy.StrongFocus)

        # Odaksız cmb_plan_olcek'e iki QWheelEvent (angleDelta 0, -120)
        for _ in range(2):
            ev = QWheelEvent(
                QPointF(5, 5),
                QPointF(c.mapToGlobal(QPoint(5, 5))),
                QPoint(0, 0),
                QPoint(0, -120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(c, ev)
        pump(0.05)
        _ok("odaksız cmb_plan_olcek'e iki tekerlek olayı ölçeği ve projeyi 5000 tutar",
            c.currentData() == 5000 and po.proje_olcegi(project) == 5000 and po.katman_olcegi(alan) == 5000,
            f"kutu={c.currentData()}, proje={po.proje_olcegi(project)}, katman={po.katman_olcegi(alan)}")

        # 5000 planda onay False iken 25000 seçilir -> kutu 5000'e döner, katman 5000 kalır
        sorulan = []

        def _reddet(eski, yeni):
            sorulan.append((eski, yeni))
            return False

        d._olcek_degisimi_onayla = _reddet
        c.setCurrentIndex(c.findData(25000))
        pump(0.05)
        _ok("onay False dönerse kutu 5000'e döner, katman ve veritabanı 5000 kalır",
            sorulan == [(5000, 25000)]
            and c.currentData() == 5000
            and po.katman_olcegi(alan) == 5000
            and po.gpkg_kayitli_olcek(gpkg5) == 5000,
            f"sorulan={sorulan}, kutu={c.currentData()}, katman={po.katman_olcegi(alan)}")

        # Onay True iken 25000 -> katman 25000 ve gpkg_kayitli_olcek == 25000
        d._olcek_degisimi_onayla = lambda _eski, _yeni: True
        c.setCurrentIndex(c.findData(25000))
        pump(0.05)
        _ok("onay True iken 25000 seçilince katman ve veritabanı 25000 olur",
            c.currentData() == 25000
            and po.katman_olcegi(alan) == 25000
            and po.gpkg_kayitli_olcek(gpkg5) == 25000,
            f"kutu={c.currentData()}, katman={po.katman_olcegi(alan)}, db={po.gpkg_kayitli_olcek(gpkg5)}")

        # Sonra 5000'e geri -> 5000
        c.setCurrentIndex(c.findData(5000))
        pump(0.05)
        _ok("onayla 5000'e geri dönünce katman ve veritabanı 5000 olur",
            c.currentData() == 5000
            and po.katman_olcegi(alan) == 5000
            and po.gpkg_kayitli_olcek(gpkg5) == 5000,
            f"kutu={c.currentData()}, katman={po.katman_olcegi(alan)}, db={po.gpkg_kayitli_olcek(gpkg5)}")
    finally:
        rig.close()

    # Kendiliğinden düzelme: 5000 planda veritabanına yazmadan 25000'e kaydır -> 5000'e düzelir
    po.plan_olcegini_uygula(25000, project)
    _ok("veritabanına yazmadan 25000 uygulanınca katman 25000, veritabanı 5000 kalır",
        po.katman_olcegi(alan) == 25000 and po.proje_olcegi(project) == 25000
        and po.gpkg_kayitli_olcek(gpkg5) == 5000)
    duz = po.veritabani_olcegini_uygula(project)
    _ok("veritabani_olcegini_uygula kaymış planı 5000'e döndürür",
        duz == 5000 and po.katman_olcegi(alan) == 5000 and po.proje_olcegi(project) == 5000,
        f"duz={duz}, katman={po.katman_olcegi(alan)}, proje={po.proje_olcegi(project)}")
    _ok("veritabani_olcegini_uygula ikinci çağrıda None döner",
        po.veritabani_olcegini_uygula(project) is None)
    project.clear()

    # 1.15.4 öncesi plan: mpyy_metadata'da plan_olcegi sütunu yok; 25000'e kaymış proje 5000'e döner
    gpkg_eski = os.path.join(tmpdir, "plan_115_oncesi.gpkg")
    create_nip_workspace(gpkg_eski, schema_type=SCHEMA_BIRLESIK, olcek=5000)
    con = sqlite3.connect(gpkg_eski)
    try:
        con.execute("CREATE TABLE m2 AS SELECT dataset_id, schema_version, workspace_kind, plan_levels "
                    "FROM mpyy_metadata")
        con.execute("DROP TABLE mpyy_metadata")
        con.execute("ALTER TABLE m2 RENAME TO mpyy_metadata")
        con.commit()
    finally:
        con.close()
    load_nip_layers(gpkg_eski, project=project)
    alan_eski = nb.birlesik_katman("alan", project)
    po.plan_olcegini_uygula(25000, project)
    duz = po.veritabani_olcegini_uygula(project)
    _ok("1.15.4 öncesi planda 25000'e kaymış ölçek 5000'e döner",
        duz == 5000 and po.katman_olcegi(alan_eski) == 5000 and po.proje_olcegi(project) == 5000,
        f"duz={duz}, katman={po.katman_olcegi(alan_eski)}, proje={po.proje_olcegi(project)}")
    project.clear()


def run_all(tmpdir):
    test_saf_yardimcilar()
    test_birlesik_25000_ve_gecis(tmpdir)
    test_resmi_mpyy_ve_panel(tmpdir)
    test_tekerlek_onay_ve_veritabani(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication([], False)
    app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip_olcek_test_")
    try:
        ok = run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
        app.exitQgis()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

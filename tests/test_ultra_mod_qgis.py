# -*- coding: utf-8 -*-
"""Ultra hızlı taslak kipi (Ultra Mod) QGIS doğrulama testleri.

- U1: Plan katmanlarında kenarsız düz dolgu, 1:10.000 üstünde yol platformu/ada kenarı gizleme,
  C++ QgsVectorSimplifyMethod (eşik 2 px) ve harici büyük katmanda semboloji korunarak
  sadeleştirme + etiket gizleme; kapatınca tüm katmanların ve önceki Hızlı çizim/Canlı yol
  tercihlerinin birebir geri dönmesi.
- U2: Proje kaydı (.qgz) XML'inde tam stil, orijinal simplifyMethod ve orijinal etiket bilgisi;
  tam_kip() bağlamında (pafta, sürüm, e-Plan, düzen tasarımcısı) geçici tam durum.
- U3: Kontrol sanal alanı qgsfunction duraklatması (çakışma, plan dışı, eksik alan, platform oranı)
  ve kontrol_etkin() ile Plan Denetimi / e-Plan denetiminde eksiksiz denetim.
- U4: Taslak yol çizimi (yalnız Yolorta eklenir; platform, ada kenarı ve ada üretimi ertelenir),
  bekleyen aks sayacı ve tek tık 'Ağı kur' sonrası normal modla geometrik eşitlik.
- U6: Taslak kipinde yol silme: Yol sil aracı yalnız aksı siler, QGIS'in Delete komutuyla silinen akslar
  (ada kenarı değil) bekleyen değişiklik sayılır, kayıt sayacı şişirmez; 'Ağı kur' platformu günceller.
- U5: Seçim vurgusu askıya alma, otomatik bilanço erteleme, proje temizleme ve panel kapanışında
  sıfır artık durum / sıfır sızıntı.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_ultra_mod_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem,  # noqa: E402
                       QgsExpression, QgsExpressionContext, QgsExpressionContextUtils, QgsFeature,
                       QgsField, QgsFields, QgsGeometry, QgsPalLayerSettings, QgsPointXY, QgsProject,
                       QgsRectangle, QgsRenderContext, QgsVectorFileWriter, QgsVectorLayer,
                       QgsVectorLayerSimpleLabeling, QgsWkbTypes)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtXml import QDomDocument  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    _RESULTS.append(bool(condition))
    return bool(condition)


def _harici_etiketli_gpkg(yol: str, n: int = 20) -> QgsVectorLayer:
    from pln3113_nip.core.compat import FIELD_STRING
    crs = QgsCoordinateReferenceSystem("EPSG:5253")
    alanlar = QgsFields()
    alanlar.append(QgsField("ad", FIELD_STRING))
    sec = QgsVectorFileWriter.SaveVectorOptions()
    sec.driverName = "GPKG"
    sec.layerName = "harici_kadastro"
    sec.fileEncoding = "UTF-8"
    sec.layerOptions = ["SPATIAL_INDEX=YES"]
    yazar = QgsVectorFileWriter.create(
        yol, alanlar, QgsWkbTypes.Type.Polygon, crs, QgsProject.instance().transformContext(), sec
    )
    for i in range(n):
        x = 502000.0 + (i % 5) * 40.0
        y = 4202000.0 + (i // 5) * 40.0
        f = QgsFeature(alanlar)
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(x, y, x + 30.0, y + 30.0)))
        f.setAttribute(0, f"P{i}")
        yazar.addFeature(f)
    del yazar
    lyr = QgsVectorLayer(f"{yol}|layername=harici_kadastro", "Harici Kadastro", "ogr")
    pal = QgsPalLayerSettings()
    pal.fieldName = "ad"
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    lyr.setLabelsEnabled(True)
    return lyr


def _katman_xml_elemani(qgz_yolu: str, lid: str):
    with zipfile.ZipFile(qgz_yolu) as zf:
        qgs = next(n for n in zf.namelist() if n.endswith(".qgs"))
        xml = zf.read(qgs).decode("utf-8")
    belge = QDomDocument()
    belge.setContent(xml)
    dugumler = belge.elementsByTagName("maplayer")
    for i in range(dugumler.count()):
        e = dugumler.at(i).toElement()
        if e.firstChildElement("id").text() == lid:
            return e, xml
    return None, xml


def test_render_sadelestirme_ve_harici(tmpdir):
    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core import ultra_mod as um
    from pln3113_nip.core.compat import sadelestirme_durumu_al
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("U1: Kenarsız render, ölçek bağımlı detay gizleme, C++ sadeleştirme ve harici katman")
    QgsProject.instance().clear()
    alan, cizgi = _plan(tmpdir, "ultra_u1", 4)
    harici = _harici_etiketli_gpkg(os.path.join(tmpdir, "harici_u1.gpkg"), n=20)
    QgsProject.instance().addMapLayer(harici)

    alan_simp_once = sadelestirme_durumu_al(alan)
    harici_simp_once = sadelestirme_durumu_al(harici)
    harici_r_once = harici.renderer().type()

    rig = Rig()
    try:
        dock = rig.dock
        dock._ultra_mod.harici_esik = 10
        dock.chk_ultra_hizli.setChecked(True)
        pump(0.1)

        r_alan = alan.renderer()
        r_cizgi = cizgi.renderer()
        konut_kat = next((c for c in r_alan.categories() if c.value() == "GelismeKonut"), None)
        konut_kenarsiz = (konut_kat is not None and konut_kat.symbol() is not None
                          and konut_kat.symbol().symbolLayer(0).strokeStyle() == Qt.PenStyle.NoPen)
        kullanilan = set(r_alan.usedAttributes(QgsRenderContext()))
        _ok("ultra açılınca plan katmanı kenarsız sade kategorili, Kontrol/allattributes yok ve 1:10000 ölçek kuralı var",
            um.etkin_mi() and isinstance(r_alan, QgsCategorizedSymbolRenderer)
            and konut_kenarsiz and "Kontrol" not in kullanilan and "#!allattributes!#" not in kullanilan
            and "@map_scale > 10000" in r_alan.classAttribute()
            and "@map_scale > 10000" in r_cizgi.classAttribute(),
            f"kenarsiz={konut_kenarsiz}, alan_ifade={r_alan.classAttribute()[:60]}")

        _ok("C++ QgsVectorSimplifyMethod plan ve büyük harici katmanda etkin (eşik 2.0 px); harici etiket kapalı, semboloji aynı",
            abs(alan.simplifyMethod().threshold() - 2.0) < 1e-6
            and abs(harici.simplifyMethod().threshold() - 2.0) < 1e-6
            and not harici.labelsEnabled() and harici.renderer().type() == harici_r_once
            and dock.chk_hizli_cizim.isChecked() and not dock.chk_hizli_cizim.isEnabled()
            and not dock.chk_mpyy_canli.isChecked() and not dock.chk_mpyy_canli.isEnabled()
            and not dock.wdg_ultra_serit.isHidden())

        # U2: Proje kaydı (.qgz) XML güvenliği + tam_kip() bağlamı
        qgz = os.path.join(tmpdir, "ultra_kayit.qgz")
        QgsProject.instance().write(qgz)
        el_alan, tam_xml = _katman_xml_elemani(qgz, alan.id())
        el_harici, _ = _katman_xml_elemani(qgz, harici.id())
        _ok("proje kaydında (.qgz) tam stil, orijinal simplifyDrawingTol ve harici etiket açık yazılır; hizli_cizim özelliği yok",
            "pln3113/hizli_cizim" not in tam_xml
            and el_alan is not None and el_alan.attribute("simplifyDrawingTol") == f"{alan_simp_once['threshold']:g}"
            and el_harici is not None and el_harici.attribute("labelsEnabled") == "1"
            and el_harici.attribute("simplifyDrawingTol") == f"{harici_simp_once['threshold']:g}",
            f"alan_tol={el_alan.attribute('simplifyDrawingTol') if el_alan else None}, "
            f"harici_lbl={el_harici.attribute('labelsEnabled') if el_harici else None}")

        from pln3113_nip.core.nip_checks import kontrol_duraklatildi_mi
        with dock._tam_stille():
            icerde_tam = (not hc.acik_mi(alan) and harici.labelsEnabled()
                          and not kontrol_duraklatildi_mi() and not um.etkin_mi())
        disarda_ultra = (hc.acik_mi(alan) and not harici.labelsEnabled()
                         and kontrol_duraklatildi_mi() and um.etkin_mi())
        _ok("tam_kip() bağlamında geçici tam stil + tam Kontrol + harici etiket; çıkınca ultra geri gelir",
            icerde_tam and disarda_ultra, f"icerde={icerde_tam}, disarda={disarda_ultra}")

        # Kapatınca her şey birebir geri döner
        dock.chk_ultra_hizli.setChecked(False)
        pump(0.1)
        _ok("ultra kapatılınca plan tam stile, simplifyMethod ve harici etiket eski haline, kutular eski durumuna döner",
            not um.etkin_mi() and not hc.acik_mi(alan)
            and abs(alan.simplifyMethod().threshold() - alan_simp_once["threshold"]) < 1e-6
            and abs(harici.simplifyMethod().threshold() - harici_simp_once["threshold"]) < 1e-6
            and harici.labelsEnabled()
            and dock.chk_hizli_cizim.isEnabled() and not dock.chk_hizli_cizim.isChecked()
            and dock.chk_mpyy_canli.isEnabled() and dock.chk_mpyy_canli.isChecked()
            and dock.wdg_ultra_serit.isHidden())

        # Önce Hızlı çizim açıkken Ultra aç-kapa -> Hızlı çizim açık (kenarlı normal sade stil) kalır
        dock.chk_hizli_cizim.setChecked(True)
        pump(0.1)
        dock.chk_ultra_hizli.setChecked(True)
        pump(0.1)
        dock.chk_ultra_hizli.setChecked(False)
        pump(0.1)
        r_sonra = alan.renderer()
        konut_sonra = next((c for c in r_sonra.categories() if c.value() == "GelismeKonut"), None)
        kenarli = (konut_sonra is not None and konut_sonra.symbol() is not None
                   and konut_sonra.symbol().symbolLayer(0).strokeStyle() != Qt.PenStyle.NoPen)
        _ok("önce Hızlı çizim açıkken Ultra kapatılınca normal Hızlı çizim (ince kenarlı) korunur",
            dock.chk_hizli_cizim.isChecked() and hc.acik_mi(alan) and kenarli
            and "@map_scale" not in r_sonra.classAttribute())
        dock.chk_hizli_cizim.setChecked(False)
        pump(0.1)
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_kontrol_duraklatma(tmpdir):
    from pln3113_nip.core.nip_checks import kontrol_duraklatildi_mi, kontrol_etkin
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("U3: Kontrol sanal alanı duraklatma ve kontrol_etkin()")
    QgsProject.instance().clear()
    alan, _cizgi = _plan(tmpdir, "ultra_u3", 4)
    # Üst üste çakışan ikinci bir eğitim adası ekle -> Kontrol çakışma bildirmeli
    egitim = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "EgitimTesisAlani")
    alan.startEditing()
    kopya = QgsFeature(alan.fields())
    kopya.setGeometry(QgsGeometry(egitim.geometry()))
    for ad in ("fonksiyon", "mpyy_tur"):
        kopya.setAttribute(alan.fields().indexOf(ad), egitim[ad])
    alan.addFeature(kopya)
    alan.commitChanges()

    def _kontrol_degeri(fid):
        ctx = QgsExpressionContext()
        ctx.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(alan))
        f = alan.getFeature(fid)
        ctx.setFeature(f)
        idx = alan.fields().indexOf("Kontrol")
        ifade = QgsExpression(alan.expressionField(idx))
        return ifade.evaluate(ctx)

    normal_metin = _kontrol_degeri(egitim.id())
    rig = Rig()
    try:
        dock = rig.dock
        dock.chk_ultra_hizli.setChecked(True)
        pump(0.1)
        ultra_metin = _kontrol_degeri(egitim.id())
        with kontrol_etkin():
            denetim_metin = _kontrol_degeri(egitim.id())
        dock.chk_ultra_hizli.setChecked(False)
        pump(0.1)
        sonra_metin = _kontrol_degeri(egitim.id())
        _ok("ultra kipinde Kontrol boş/duraklatılmış döner; kontrol_etkin() ve kapanışta gerçek çakışma bulunur",
            bool(normal_metin) and "çakışma" in str(normal_metin).lower()
            and not ultra_metin
            and bool(denetim_metin) and "çakışma" in str(denetim_metin).lower()
            and bool(sonra_metin) and not kontrol_duraklatildi_mi(),
            f"normal={normal_metin!r}, ultra={ultra_metin!r}, denetim={denetim_metin!r}")
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_taslak_yol_ve_esitlik(tmpdir):
    from pln3113_nip.core.mpyy_road import YolProfili
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0

    print("U4: Taslak yol çizimi (0 platform/ada kurulumu) ve 'Ağı kur' geometrik eşitliği")

    def _iki_yol_ciz(ad: str, ultra_ac: bool):
        QgsProject.instance().clear()
        alan, cizgi = _plan(tmpdir, ad, 4)
        rig = Rig()
        try:
            dock = rig.dock
            if ultra_ac:
                dock.chk_ultra_hizli.setChecked(True)
                pump(0.1)
            katmanlar, _ = MpyyYolCizimAraci.katmanlari_bul()
            platform_once = sum(1 for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri")
            kenar_once = sum(1 for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")
            yol_once = sum(1 for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta")

            rig.canvas.setDestinationCrs(alan.crs())
            arac = MpyyYolCizimAraci(rig.iface, YolProfili())
            rig.canvas.setMapTool(arac)
            # İki yeni ara yol: ilk dikey ve yatay blokları böler
            y1 = Y0 + 50 + ARALIK * 0.5
            arac.noktalar = [QgsPointXY(X0 + 50, y1), QgsPointXY(X0 + 50 + ARALIK * 2, y1)]
            arac._bitir()
            x1 = X0 + 50 + ARALIK * 0.5
            arac.noktalar = [QgsPointXY(x1, Y0 + 50), QgsPointXY(x1, Y0 + 50 + ARALIK * 2)]
            arac._bitir()
            rig.canvas.unsetMapTool(arac)
            pump(0.1)

            platform_arada = sum(1 for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri")
            kenar_arada = sum(1 for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")
            yol_sonra = sum(1 for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta")
            bekleyen = dock._ultra_mod.bekleyen_aks
            etiket = dock.lbl_ultra_durum.text()

            if ultra_ac:
                yol_agini_guncelle()
                dock._ultra_mod.bekleyen_sifirla()
                dock.chk_ultra_hizli.setChecked(False)
                pump(0.1)

            platform_alan = sum(
                f.geometry().area() for f in alan.getFeatures()
                if f["mpyy_tur"] == "DigerYolNesneleri" and f.hasGeometry()
            )
            ada_sayisi = sum(
                1 for f in alan.getFeatures()
                if f["mpyy_tur"] not in ("DigerYolNesneleri", "PlanSiniri")
            )
            return {
                "platform_once": platform_once, "platform_arada": platform_arada,
                "kenar_once": kenar_once, "kenar_arada": kenar_arada,
                "yol_once": yol_once, "yol_sonra": yol_sonra,
                "bekleyen": bekleyen, "etiket": etiket,
                "platform_alan": platform_alan, "ada_sayisi": ada_sayisi,
            }
        finally:
            rig.close()
            from pln3113_nip.core.nip_checks import register_functions
            register_functions()

    normal = _iki_yol_ciz("ultra_u4_normal", ultra_ac=False)
    taslak = _iki_yol_ciz("ultra_u4_taslak", ultra_ac=True)
    _ok("taslak kipinde 2 yol çizilince platform ve ada kenarı sayısı değişmez, bekleyen sayaç 2 olur",
        taslak["platform_arada"] == taslak["platform_once"]
        and taslak["kenar_arada"] == taslak["kenar_once"]
        and taslak["yol_sonra"] > taslak["yol_once"]
        and taslak["bekleyen"] == 2 and "2 bekleyen yol değişikliği" in taslak["etiket"],
        f"plat={taslak['platform_once']}->{taslak['platform_arada']}, "
        f"kenar={taslak['kenar_once']}->{taslak['kenar_arada']}, bekleyen={taslak['bekleyen']}")
    _ok("'Ağı kur' sonrası platform alanı ve ada sayısı normal modla geometrik olarak eşleşir",
        taslak["ada_sayisi"] == normal["ada_sayisi"] and taslak["ada_sayisi"] > 10
        and abs(taslak["platform_alan"] - normal["platform_alan"]) < 1.0,
        f"ada={taslak['ada_sayisi']}/{normal['ada_sayisi']}, "
        f"plat_m2={taslak['platform_alan']:.1f}/{normal['platform_alan']:.1f}")


def test_taslak_yol_silme(tmpdir):
    from pln3113_nip.maptools.plan_araclari_tool import PlanAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("U6: Taslak kipinde Yol sil ve QGIS Delete ile silinen akslar bekleyen sayılır")
    QgsProject.instance().clear()
    alan, cizgi = _plan(tmpdir, "ultra_u6", 4)
    rig = Rig()

    def platform_m2():
        return sum(f.geometry().area() for f in alan.getFeatures()
                   if f["mpyy_tur"] == "DigerYolNesneleri" and f.hasGeometry())

    def turdekiler(tur):
        return sorted(f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == tur)

    try:
        dock = rig.dock
        dock.chk_ultra_hizli.setChecked(True)
        pump(0.1)
        rig.canvas.setDestinationCrs(alan.crs())
        plat_once, yol_once = platform_m2(), turdekiler("Yolorta")

        arac = PlanAraci(rig.iface, "yol_sil")
        hedef = cizgi.getFeature(yol_once[len(yol_once) // 2])
        g = hedef.geometry()
        arac._yol_tikla(g.interpolate(g.length() / 2.0).asPoint())
        pump(0.1)
        yol_arac = turdekiler("Yolorta")
        _ok("Yol sil aracı taslak kipinde yalnız aksı siler: platform aynı, bekleyen 1",
            len(yol_arac) == len(yol_once) - 1 and abs(platform_m2() - plat_once) < 1e-6
            and dock._ultra_mod.bekleyen_aks == 1,
            f"yol={len(yol_once)}->{len(yol_arac)}, bekleyen={dock._ultra_mod.bekleyen_aks}")

        kenar = turdekiler("AdaKenari")
        cizgi.startEditing()
        cizgi.deleteFeatures(yol_arac[:2] + kenar[:1])
        pump(0.1)
        duzenlemede = dock._ultra_mod.bekleyen_aks
        cizgi.commitChanges()
        pump(0.1)
        _ok("QGIS Delete ile silinen 2 aks sayılır, ada kenarı ve kayıt sayılmaz (bekleyen 3)",
            duzenlemede == 3 and dock._ultra_mod.bekleyen_aks == 3
            and "3 bekleyen yol değişikliği" in dock.lbl_ultra_durum.text(),
            f"düzenlemede={duzenlemede}, kayıttan sonra={dock._ultra_mod.bekleyen_aks}")

        yol_agini_guncelle()
        dock._ultra_mod.bekleyen_sifirla()
        dock.chk_ultra_hizli.setChecked(False)
        pump(0.1)
        plat_sonra = platform_m2()
        _ok("'Ağı kur' silinen yolların platformunu kaldırır",
            plat_sonra < plat_once - 100.0, f"platform m2 {plat_once:.0f} -> {plat_sonra:.0f}")

        cizgi.startEditing()
        cizgi.deleteFeatures(turdekiler("Yolorta")[:1])
        cizgi.commitChanges()
        pump(0.1)
        _ok("kip kapalıyken silme sayılmaz (dinleyici çözülür)", dock._ultra_mod.bekleyen_aks == 0,
            f"bekleyen={dock._ultra_mod.bekleyen_aks}")
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_yan_isler_ve_yasam_dongusu(tmpdir):
    from pln3113_nip.core import nip_checks, ultra_mod as um
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("U5: Seçim vurgusu askıda, otomatik bilanço erteli, proje temizleme ve panel kapanışı")
    QgsProject.instance().clear()
    alan, _cizgi = _plan(tmpdir, "ultra_u5", 4)
    rig = Rig()
    try:
        dock = rig.dock
        plan = next(i for i in range(dock.main_stack.count()) if dock.main_stack.widget(i) is dock._plan_sayfasi)
        dock.set_page(plan)
        pump(0.1)
        dock.btn_bilanco.click()
        pump(0.1)

        dock.chk_ultra_hizli.setChecked(True)
        pump(0.1)
        secim_askida = dock._secim_vurgusu._askida
        # Kayıt sonrası otomatik bilanço zamanlayıcısı çalışmamalı
        konut = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut")
        yi = alan.fields().indexOf("YogunlukDeger")
        alan.startEditing()
        alan.changeAttributeValue(konut.id(), yi, 380.0)
        alan.commitChanges()
        pump(0.1)
        zamanlayici_aktif = dock._bilanco_zamanlayici.isActive()
        bilanco_eski = getattr(dock, "_bilanco_eski", False)

        # Proje temizlenince ultra mod temiz kapanmalı
        QgsProject.instance().clear()
        pump(0.1)
        proje_sonra_temiz = (
            not um.etkin_mi() and not dock.chk_ultra_hizli.isChecked()
            and not nip_checks.kontrol_duraklatildi_mi()
            and not dock._secim_vurgusu._askida
            and dock.chk_mpyy_canli.isEnabled() and dock.chk_mpyy_canli.isChecked()
        )
        _ok("ultra kipinde seçim vurgusu askıda, bilanço zamanlayıcısı durur; proje temizlenince sıfırlanır",
            secim_askida and not zamanlayici_aktif and bilanco_eski and proje_sonra_temiz,
            f"secim={secim_askida}, timer={zamanlayici_aktif}, eski={bilanco_eski}, temiz={proje_sonra_temiz}")
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()

    _ok("panel kapanınca aktif UltraMod yöneticisi ve Kontrol duraklatması kalmaz",
        not um._aktif_yoneticiler() and not nip_checks.kontrol_duraklatildi_mi())


def run_all(tmpdir):
    test_render_sadelestirme_ve_harici(tmpdir)
    test_kontrol_duraklatma(tmpdir)
    test_taslak_yol_ve_esitlik(tmpdir)
    test_taslak_yol_silme(tmpdir)
    test_yan_isler_ve_yasam_dongusu(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-ultra-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    from pln3113_nip.core.nip_checks import register_functions
    register_functions()
    tmpdir = tempfile.mkdtemp(prefix="nip-ultra-")
    started = time.monotonic()
    try:
        ok = run_all(tmpdir)
    except Exception:
        import traceback
        traceback.print_exc()
        ok = False
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {time.monotonic() - started:.0f} s - {'PASS' if ok else 'FAIL'}")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

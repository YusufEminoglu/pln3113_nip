# -*- coding: utf-8 -*-
"""Büyük plan başarımı (E): panel açılışı, tembel sekmeler, delegate, QgsTask ve mekânsal indeks.

- Kurallar tablosu: tek sütunda uniqueValues (getFeatures yok), çok sütunda NoGeometry + SubsetOfAttributes
  (Kontrol sanal alanı hesaplanmaz); DOP sınıfı sütunu QStyledItemDelegate ile çalışır (kalıcı cellWidget
  yok), sütun 1 <-> sütun 2 eşleşir ve preserve_custom kullanıcı düzenlemelerini korur.
- Tembel sayfa başlatma: panel açılışında yalnız etkin sayfa hazırlanır; gizli sekmeler ilk açılışta dolar.
- Büyük katman korumaları: BUYUK_KATMAN_ESIGI üstünde otomatik kural taraması durur, elle okuma çalışır;
  büyük planda hızlı çizim önerisi ve indekssiz GeoPackage uyarısı + tek tık indeks oluşturma çalışır.
- Mekânsal indeks: SPATIAL_INDEX=NO GeoPackage algılanır ve indekslenir; eklentinin ürettiği GeoPackage
  katmanları (birleşik, ada hafızası, kavşak çözümü, planlama birimi, sürüm) R-tree indeksli oluşur.
- Arka plan ağ durumu (AgDurumuGorevi / QgsTask): ana iş parçacığını kilitlemeden sonucu etikete yazar;
  görev sürerken panel kapatılınca güvenli iptal olur (silinmiş C++ nesnesi hatası yok, görev kümesi boşalır).
- YolAgiIzleyici düzenleme duyarlılığı: salt okunur planda açılışta yol katmanı okunmaz, ilgisiz katman
  eklenince okunmaz, startEditing() ile önbellek dolar, coz() sinyalleri keser.
- Seçim vurgusu erken çıkışı, ui_theme renk önbelleği ve lejant_eksik_mi yineleme atlaması.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_e_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsFeatureRequest,  # noqa: E402
                       QgsField, QgsFields, QgsGeometry, QgsPointXY, QgsProject, QgsRectangle,
                       QgsVectorFileWriter, QgsVectorLayer, QgsWkbTypes)
from qgis.PyQt.QtCore import Qt  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    _RESULTS.append(bool(condition))
    return bool(condition)


class _OkumaSayaci:
    """QgsVectorLayer.getFeatures çağrılarını sayar."""

    def __init__(self):
        self.kayit = []

    def __enter__(self):
        self.asil = vars(QgsVectorLayer)["getFeatures"]
        kayit, asil = self.kayit, self.asil

        def sarmal(katman, *a, **k):
            istek = a[0] if a and isinstance(a[0], QgsFeatureRequest) else None
            flags = istek.flags() if istek is not None else 0
            tum = istek is None or not (flags & QgsFeatureRequest.Flag.SubsetOfAttributes)
            no_geom = istek is not None and bool(flags & QgsFeatureRequest.Flag.NoGeometry)
            kayit.append((katman.id(), tum, no_geom, katman.fields().indexOf("Kontrol") >= 0))
            return asil.__get__(katman, QgsVectorLayer)(*a, **k)

        QgsVectorLayer.getFeatures = sarmal
        return self

    def __exit__(self, *_):
        QgsVectorLayer.getFeatures = self.asil
        return False

    def sayi(self, katman):
        return sum(1 for lid, _t, _g, _k in self.kayit if lid == katman.id())

    def kontrollu(self):
        return sum(1 for _lid, tum, _g, kontrol in self.kayit if tum and kontrol)


def _harici_poligon_gpkg(yol: str, n: int = 25, spatial_index: bool = True) -> QgsVectorLayer:
    from pln3113_nip.core.compat import FIELD_STRING
    crs = QgsCoordinateReferenceSystem("EPSG:5253")
    alanlar = QgsFields()
    alanlar.append(QgsField("fonksiyon", FIELD_STRING))
    sec = QgsVectorFileWriter.SaveVectorOptions()
    sec.driverName = "GPKG"
    sec.layerName = "meri_alan"
    sec.fileEncoding = "UTF-8"
    sec.layerOptions = [f"SPATIAL_INDEX={'YES' if spatial_index else 'NO'}"]
    yazar = QgsVectorFileWriter.create(
        yol, alanlar, QgsWkbTypes.Type.Polygon, crs, QgsProject.instance().transformContext(), sec
    )
    fonklar = ["KONUT ALANI", "PARK VE YEŞİL ALAN", "EĞİTİM ALANI", "TİCARET ALANI", "SAĞLIK TESİSİ"]
    for i in range(n):
        x = 500000.0 + (i % 5) * 40.0
        y = 4200000.0 + (i // 5) * 40.0
        f = QgsFeature(alanlar)
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(x, y, x + 30.0, y + 30.0)))
        f.setAttribute(0, fonklar[i % len(fonklar)])
        yazar.addFeature(f)
    del yazar
    return QgsVectorLayer(f"{yol}|layername=meri_alan", "Meri Plan", "ogr")


def test_kurallar_ve_delegate(tmpdir):
    from pln3113_nip.dock import DOP_SINIFI_SECENEKLERI, _DopSinifiDelegate
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("E1: Kurallar tablosu hızlı okuma, Kontrol koruması ve _DopSinifiDelegate")
    QgsProject.instance().clear()
    gpkg = os.path.join(tmpdir, "harici_kurallar.gpkg")
    harici = _harici_poligon_gpkg(gpkg, n=25, spatial_index=True)
    QgsProject.instance().addMapLayer(harici)

    rig = Rig()
    try:
        dock = rig.dock
        _ok("açılışta yalnız etkin sayfa hazırlanır (NİP sayfası henüz hazırlanmadı)",
            dock.main_stack.currentIndex() in dock._hazir_sayfalar
            and dock.nip_page_index not in dock._hazir_sayfalar
            and dock.roads_page_index not in dock._hazir_sayfalar
            and dock.field_page_index not in dock._hazir_sayfalar
            and dock.network_page_index not in dock._hazir_sayfalar,
            f"hazır={sorted(dock._hazir_sayfalar)}, etkin={dock.main_stack.currentIndex()}")

        dock.set_page(dock.nip_page_index)
        pump(0.1)
        _ok("NİP sayfasına geçilince sayfa hazırlanır ve kutu kapalıyken kurallar tablosu taranmaz",
            dock.nip_page_index in dock._hazir_sayfalar and dock.tbl_rules.rowCount() == 0)

        dock.cmb_nip_layer.setLayer(harici)
        pump(0.1)
        with _OkumaSayaci() as o:
            dock.box_rules.setChecked(True)
            pump(0.1)
        _ok("harici katmanda tek sütun için uniqueValues kullanılır (0 getFeatures çağrısı)",
            o.sayi(harici) == 0 and dock.tbl_rules.rowCount() == 5,
            f"getFeatures={o.sayi(harici)}, satır={dock.tbl_rules.rowCount()}")

        _ok("sütun 2 kalıcı cellWidget barındırmaz; _DopSinifiDelegate atanmıştır",
            isinstance(dock.tbl_rules.itemDelegateForColumn(2), _DopSinifiDelegate)
            and all(dock.tbl_rules.cellWidget(r, 2) is None for r in range(dock.tbl_rules.rowCount())))

        # İki yönlü eşleme: sütun 1 <-> sütun 2 ve _get_rules_config
        item_dop = dock.tbl_rules.item(0, 1)
        item_sinif = dock.tbl_rules.item(0, 2)
        fonk0 = dock.tbl_rules.item(0, 0).text().strip()
        item_dop.setCheckState(Qt.CheckState.Unchecked)
        pump(0.05)
        kapali_idx = item_sinif.data(Qt.ItemDataRole.UserRole)
        item_sinif.setData(Qt.ItemDataRole.UserRole, 0)
        item_sinif.setText(DOP_SINIFI_SECENEKLERI[0])
        pump(0.05)
        acik_durum = item_dop.checkState() == Qt.CheckState.Checked
        from pln3113_nip.core.tire_constants import norm_tr
        fn0 = norm_tr(fonk0)
        cfg = dock._get_rules_config()
        dop0 = cfg["dop"].get(fn0) if cfg else None
        _ok("sütun 1 <-> sütun 2 iki yönlü eşlenir ve _get_rules_config doğru sözlük üretir",
            kapali_idx == 2 and acik_durum and dop0 is not None
            and dop0["include"] is True and "ÖZEL" in dop0["dop_turu"].upper(),
            f"kapali_idx={kapali_idx}, acik={acik_durum}, dop={dop0}")

        # preserve_custom=True kullanıcı değişikliğini korur
        dock.tbl_rules.item(0, 4).setText("77.5")
        dock._load_rules_table_from_layer(preserve_custom=True)
        _ok("preserve_custom=True kullanıcı özelleştirmelerini (DOP sınıfı ve std_m2) korur",
            dock.tbl_rules.item(0, 2).data(Qt.ItemDataRole.UserRole) == 0
            and dock.tbl_rules.item(0, 4).text() == "77.5")

        # Büyük katman eşiği: otomatik tarama durur, elle okuma doldurur
        eski_esik = dock.BUYUK_KATMAN_ESIGI
        try:
            dock.BUYUK_KATMAN_ESIGI = 10
            dock.tbl_rules.setRowCount(0)
            with _OkumaSayaci() as o:
                dock._load_rules_table_from_layer(preserve_custom=False, otomatik=True)
            durdu = (o.sayi(harici) == 0 and dock.tbl_rules.rowCount() == 0
                     and not dock.lbl_rules_buyuk.isHidden())
            dock.btn_load_fonks.click()
            pump(0.05)
            elle_doldu = dock.tbl_rules.rowCount() == 5 and dock.lbl_rules_buyuk.isHidden()
            _ok("BUYUK_KATMAN_ESIGI üstünde otomatik kural taraması duraklatılır; elle düğme doldurur",
                durdu and elle_doldu, f"durdu={durdu}, elle={elle_doldu}")
        finally:
            dock.BUYUK_KATMAN_ESIGI = eski_esik
    finally:
        rig.close()

    # Birleşik katman (mpyy_tur + Kontrol sanal alanı): NoGeometry + SubsetOfAttributes, Kontrol=0
    QgsProject.instance().clear()
    alan, _cizgi = _plan(tmpdir, "perf_e_birlesik", 4)
    rig2 = Rig()
    try:
        dock = rig2.dock
        dock.set_page(dock.nip_page_index)
        pump(0.1)
        dock.cmb_nip_layer.setLayer(alan)
        pump(0.1)
        with _OkumaSayaci() as o:
            dock.box_rules.setChecked(True)
            pump(0.1)
        _ok("birleşik katmanda kurallar okuması Kontrol sanal alanını hesaplatmaz (geometrisiz + alt küme)",
            o.kontrollu() == 0 and dock.tbl_rules.rowCount() >= 4,
            f"kontrollu={o.kontrollu()}, satır={dock.tbl_rules.rowCount()}")
    finally:
        rig2.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_mekansal_indeks_ve_oneriler(tmpdir):
    from pln3113_nip.core import ada_hafizasi, hizli_cizim as hc, kavsak_cozumu, plan_surumu, planlama_birimi
    from pln3113_nip.core.compat import mekansal_indeks_olustur, mekansal_indeks_var_mi
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("E2: Mekânsal indeks tespiti, tek tık indeksleme ve büyük katman önerileri")
    QgsProject.instance().clear()
    indekssiz_yol = os.path.join(tmpdir, "indekssiz.gpkg")
    indeksli_yol = os.path.join(tmpdir, "indeksli.gpkg")
    k_yok = _harici_poligon_gpkg(indekssiz_yol, n=25, spatial_index=False)
    k_var = _harici_poligon_gpkg(indeksli_yol, n=25, spatial_index=True)

    _ok("SPATIAL_INDEX=NO GeoPackage indekssiz, SPATIAL_INDEX=YES GeoPackage indeksli algılanır",
        mekansal_indeks_var_mi(k_yok) is False and mekansal_indeks_var_mi(k_var) is True,
        f"yok={mekansal_indeks_var_mi(k_yok)}, var={mekansal_indeks_var_mi(k_var)}")

    QgsProject.instance().addMapLayer(k_yok)
    rig = Rig()
    try:
        dock = rig.dock
        eski_esik = dock.BUYUK_KATMAN_ESIGI
        try:
            dock.BUYUK_KATMAN_ESIGI = 10
            dock._indeks_uyarilan.clear()
            rig.iface.messageBar().notes.clear()
            dock._buyuk_katmanlari_denetle([k_yok])
            uyarildi = k_yok.id() in dock._indeks_uyarilan and any(
                "mekânsal indeks" in " ".join(m).lower() for m in rig.iface.messageBar().notes
            )
            dock._indeks_olustur_tiklandi(k_yok.id())
            _ok("büyük indekssiz GeoPackage uyarılır ve tek tık indeks oluşturma R-tree kurar",
                uyarildi and mekansal_indeks_var_mi(k_yok) is True,
                f"uyarildi={uyarildi}, sonra={mekansal_indeks_var_mi(k_yok)}")
        finally:
            dock.BUYUK_KATMAN_ESIGI = eski_esik
    finally:
        rig.close()

    # Eklentinin ürettiği GeoPackage katmanları R-tree indeksli oluşur + büyük plan hızlı çizim önerisi
    QgsProject.instance().clear()
    alan, cizgi = _plan(tmpdir, "perf_e_indeks", 4)
    nokta = birlesik_katman("nokta")
    gpkg_plan = alan.source().split("|")[0]
    birim_k = planlama_birimi.birim_katmani(olustur=True)
    hafiza_k = ada_hafizasi.AdaHafizasi(gpkg_plan, crs=alan.crs())._tablo(olustur=True)
    kavsak_k = kavsak_cozumu.cozum_katmani(olustur=True)
    surum_yol = plan_surumu.surum_kaydet()
    surum_k = QgsVectorLayer(f"{surum_yol}|layername=nip_alan", "surum_alan", "ogr")
    indeks_durumlari = {
        "nip_alan": mekansal_indeks_var_mi(alan),
        "nip_cizgi": mekansal_indeks_var_mi(cizgi),
        "nip_nokta": mekansal_indeks_var_mi(nokta),
        "planlama_birimi": mekansal_indeks_var_mi(birim_k),
        "ada_hafizasi": mekansal_indeks_var_mi(hafiza_k),
        "kavsak_cozumu": mekansal_indeks_var_mi(kavsak_k),
        "surum": mekansal_indeks_var_mi(surum_k),
    }
    _ok("eklentinin ürettiği tüm GeoPackage katmanları mekânsal indeksli oluşur",
        all(v is True for v in indeks_durumlari.values()), str(indeks_durumlari))

    # Büyük plan hızlı çizim önerisi + tek tık açma
    rig2 = Rig()
    try:
        dock = rig2.dock
        eski_esik = dock.BUYUK_KATMAN_ESIGI
        try:
            dock.BUYUK_KATMAN_ESIGI = 5
            dock._hizli_oneri_gosterildi = False
            rig2.iface.messageBar().notes.clear()
            dock._buyuk_katmanlari_denetle()
            onerildi = dock._hizli_oneri_gosterildi and any(
                "hızlı çizim" in " ".join(m).lower() for m in rig2.iface.messageBar().notes
            )
            dock._hizli_cizimi_ac_oneriden()
            pump(0.1)
            acildi = dock.chk_hizli_cizim.isChecked() and hc.acik_mi(alan)
            dock.chk_hizli_cizim.setChecked(False)
            pump(0.1)
            _ok("büyük planda hızlı çizim önerisi çıkar ve tek tıkla sade görünüm açılır",
                onerildi and acildi, f"onerildi={onerildi}, acildi={acildi}")
        finally:
            dock.BUYUK_KATMAN_ESIGI = eski_esik
    finally:
        rig2.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_ag_gorevi_ve_iptal(tmpdir):
    from pln3113_nip.maptools import yol_agi_izleyici as yai
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("E3: AgDurumuGorevi (QgsTask) arka plan yürütmesi ve kapanışta güvenli iptal")
    QgsProject.instance().clear()
    _alan, cizgi = _plan(tmpdir, "perf_e_ag", 4)

    # Kesişen bölünmemiş iki aks ekle -> ag_durumu uyarı vermeli
    ext = cizgi.extent()
    cx, cy = ext.center().x(), ext.center().y()
    cizgi.startEditing()
    f1 = QgsFeature(cizgi.fields())
    f1.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(cx - 25, cy), QgsPointXY(cx + 25, cy)]))
    f1["mpyy_tur"] = "Yolorta"
    f2 = QgsFeature(cizgi.fields())
    f2.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(cx, cy - 25), QgsPointXY(cx, cy + 25)]))
    f2["mpyy_tur"] = "Yolorta"
    cizgi.addFeatures([f1, f2])
    cizgi.commitChanges()

    beklenen = yai.ag_durumu()
    rig = Rig()
    try:
        dock = rig.dock
        dock._ag_durumu_damga = None
        dock._ag_durumunu_goster(zorla=True)
        # Görev bitene kadar olay döngüsünü çalıştır (en çok 5 sn)
        t0 = time.monotonic()
        while (dock._ag_gorevi is not None or yai._AKTIF_AG_GOREVLER) and time.monotonic() - t0 < 5.0:
            pump(0.05)
        _ok("QgsTask arka plan görevi tamamlanıp etiketi günceller ve aktif küme boşalır",
            beklenen is not None and not dock.lbl_ag_durumu.isHidden()
            and beklenen in dock.lbl_ag_durumu.text() and not yai._AKTIF_AG_GOREVLER,
            f"beklenen={beklenen!r}, etiket={dock.lbl_ag_durumu.text()!r}, aktif={len(yai._AKTIF_AG_GOREVLER)}")
    finally:
        rig.close()

    # Görev çalışırken panel kapatılınca güvenli iptal (çökme / silinmiş nesne hatası yok)
    rig2 = Rig()
    hata = None
    try:
        dock2 = rig2.dock
        dock2._ag_durumu_damga = None
        dock2._ag_durumunu_goster(zorla=True)
        rig2.close()  # temizle() + deleteLater() görev sürerken
        t0 = time.monotonic()
        while yai._AKTIF_AG_GOREVLER and time.monotonic() - t0 < 5.0:
            pump(0.05)
    except Exception as exc:
        hata = exc
    _ok("görev sürerken panel kapanınca güvenli iptal olur ve aktif görev kümesi boşalır",
        hata is None and not yai._AKTIF_AG_GOREVLER, f"hata={hata}, aktif={len(yai._AKTIF_AG_GOREVLER)}")
    from pln3113_nip.core.nip_checks import register_functions
    register_functions()


def test_izleyici_duzenleme_duyarliligi(tmpdir):
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("E4: YolAgiIzleyici salt okunur katmanda tembel önbellek ve sinyal temizliği")
    QgsProject.instance().clear()
    _alan, cizgi = _plan(tmpdir, "perf_e_izleyici", 4)
    with _OkumaSayaci() as o:
        iz = YolAgiIzleyici()
        iz.etkin(True)
        ilgisiz = QgsVectorLayer("Point?crs=EPSG:5253", "ilgisiz_nokta", "memory")
        QgsProject.instance().addMapLayer(ilgisiz)
    okuma_salt_okunur = o.sayi(cizgi)
    hazir_once = iz._onbellek_hazir
    try:
        cizgi.startEditing()
        hazir_sonra = iz._onbellek_hazir and len(iz._onbellek) > 0
        cizgi.rollBack()
        iz.etkin(False)
        iz._onbellek.clear()
        iz._onbellek_hazir = False
        cizgi.startEditing()
        cozulmus_okuma = not iz._onbellek_hazir and len(iz._onbellek) == 0
        cizgi.rollBack()
    finally:
        iz.etkin(False)
        QgsProject.instance().removeMapLayer(ilgisiz.id())
    _ok("salt okunur planda ve ilgisiz katman eklenince 0 okuma; startEditing ile önbellek dolar; etkin(False) keser",
        okuma_salt_okunur == 0 and not hazir_once and hazir_sonra and cozulmus_okuma,
        f"salt={okuma_salt_okunur}, once={hazir_once}, sonra={hazir_sonra}, coz={cozulmus_okuma}")


def test_secim_tema_ve_lejant_onbellegi(tmpdir):
    from pln3113_nip import ui_theme
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import secim_vurgusu as sv
    from pln3113_nip.tests.test_perf_d_qgis import _plan

    print("E5: Seçim vurgusu erken çıkış, ui_theme önbelleği ve lejant yineleme atlaması")
    QgsProject.instance().clear()
    alan, _cizgi = _plan(tmpdir, "perf_e_cache", 4)

    # Seçim yokken ortulen_secimler hiçbir nesne okumadan boş döner
    from qgis.core import QgsMapSettings
    alan.removeSelection()
    ayar = QgsMapSettings()
    ayar.setLayers([alan])
    ayar.setDestinationCrs(alan.crs())
    ayar.setExtent(alan.extent())
    with _OkumaSayaci() as o:
        sonuc = sv.ortulen_secimler(ayar)
    _ok("seçili nesne yokken ortulen_secimler erken çıkar (0 getFeatures)",
        sonuc == [] and o.sayi(alan) == 0, f"sonuc={len(sonuc)}, okuma={o.sayi(alan)}")

    # ui_theme önbellek: kopya döndürür (dış mutasyon önbelleği bozmaz)
    c1 = ui_theme.hex_colors()
    eski_yuzey = c1["surface"]
    c1["surface"] = "#000000"
    c2 = ui_theme.hex_colors()
    s1 = ui_theme.studio_colors()
    s1["surface"].setNamedColor("#000000")
    s2 = ui_theme.studio_colors()
    _ok("ui_theme renk önbelleği dış mutasyona karşı korumalı",
        c2["surface"] == eski_yuzey and c2 is not c1 and s2["surface"].name().lower() == eski_yuzey.lower())

    # birlesik_katmanlarini_izle zaten güncel katmanlarda _lejant_imzasi'nı tekrar taramaz
    nb.birlesik_katmanlarini_izle()
    imza_cagri = [0]
    asil_imza = nb._lejant_imzasi

    def sayan_imza(*a, **k):
        imza_cagri[0] += 1
        return asil_imza(*a, **k)

    nb._lejant_imzasi = sayan_imza
    try:
        nb.birlesik_katmanlarini_izle()
    finally:
        nb._lejant_imzasi = asil_imza
    _ok("birlesik_katmanlarini_izle güncel katmanlarda _lejant_imzasi taramasını atlar",
        imza_cagri[0] == 0, f"imza_cagri={imza_cagri[0]}")


def run_all(tmpdir):
    test_kurallar_ve_delegate(tmpdir)
    test_mekansal_indeks_ve_oneriler(tmpdir)
    test_ag_gorevi_ve_iptal(tmpdir)
    test_izleyici_duzenleme_duyarliligi(tmpdir)
    test_secim_tema_ve_lejant_onbellegi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perf-e-")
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
    tmpdir = tempfile.mkdtemp(prefix="nip-perf-e-")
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

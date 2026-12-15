# -*- coding: utf-8 -*-
"""Arayüz tutarlılığı (v1.15 C1-C3): bütün sayfalar Plan Çiz düzeninde, girdilerin ipucu var, birim ve metin
tek dilde ve sade, her sayfanın Rehber düğmesi rehberde kendi bölümünü açar.

Gerçek panel, ekransız, 1366x728 pencerede (test_dock_qgis.Rig). Eklenti klasörünü içeren klasörden,
QGIS_CUSTOM_CONFIG_PATH geçici bir klasörle:

    python-qgis-ltr.bat -m pln3113_nip.tests.test_arayuz_tutarlilik_qgis   # QGIS 3.44
    python-qgis.bat     -m pln3113_nip.tests.test_arayuz_tutarlilik_qgis   # QGIS 4.2

Denetimler (docs/DEVELOPMENT_SET_v1.15.md, C1-C3):
- açılış sayfası Plan Çiz;
- her sayfa tanım kartıyla (nipAccentCard) başlar ve adımları numaralıdır;
- her sayfanın ana düğmesi panelin açılış genişliğinde ve 340 px'te kaydırmadan görünür;
- sonuç alanları ilk koşuya kadar kapalı, koşunca açılır;
- her girdinin (metin, sayı, açılır kutu, katman, sütun, onay kutusu, KRS) ipucu var;
- arayüz metinlerinde ve dock.py dizgelerinde ünlem, kalın etiketli satır başı (<b>…:</b>), "metre" birimi
  ve abartılı sözcük yok; Processing araçlarının etiket, seçenek, çıktı adı ve yardım metinlerinde de yok,
  İngilizce kalıntı da yok;
- her sayfanın Rehber düğmesi kullanım rehberini kendi çapasında açar.
"""
from __future__ import annotations

import ast
import contextlib
import faulthandler
import html
import importlib
import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)  # ekransız Qt'nin kendi yazı tipi yok (TRAPS 4.3)
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-arayuz-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PACKAGE = PLUGIN_DIR.name
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication  # noqa: E402

ACILIS = "Plan Çiz"
#: Sayfa -> kullanım rehberindeki çapa (docs/kullanim_rehberi.html).
REHBER_BOLUMLERI = {
    "Geometri": "t-geometri", "Veritabanı": "t-veritabani", "Plan Çiz": "t-plan-ciz", "Yollar": "t-yollar",
    "Nüfus": "t-nufus", "NİP & DOP": "t-nip-dop", "İrdeleme": "t-irdeleme", "Ek-2 Kıyas": "t-ek2", "Saha/Yapı": "t-saha", "Ağ": "t-ag",
    "Rehber": "teorik",
}
#: Sayfa -> ana düğmeler (Ağ sayfasında her sekmenin kendi düğmesi).
ANA_DUGMELER = {
    "Geometri": ("btn_run_check_validity", "btn_run_clean"),
    "Veritabanı": ("btn_create_db",),
    "Plan Çiz": ("btn_mpyy_road",),
    "Yollar": ("btn_mpyy_platform",),
    "Nüfus": ("btn_proj_run",),
    "NİP & DOP": ("btn_run_nip",),
    "İrdeleme": ("btn_irdeleme_tumu",),
    "Ek-2 Kıyas": ("btn_ek2_hesapla",),
    "Saha/Yapı": ("btn_run_field",),
    "Ağ": ("btn_run_syntax", "btn_run_cent", "btn_run_od", "btn_run_iso", "btn_run_fca", "btn_run_scen",
           "btn_run_cephe"),
    "Rehber": ("btn_rehber_ac",),
}
#: İlk koşuya kadar kapalı sonuç alanları.
SONUC_ALANLARI = ("wdg_clean_denetim", "wdg_clean_sonuc", "wdg_proj_sonuc", "wdg_nip_sonuc", "wdg_irdeleme_sonuc", "wdg_ek2_sonuc",
                  "wdg_saha_sonuc")
DAR_PANEL = 340  # test_dock_qgis.MAX_DOCK_WIDTH: panelin desteklenen en dar hali
ABARTI = ("tebrik", "kesinlikle", "1 mm bile", "başarıyla", "mükemmel", "harika", "muhteşem", "süper")


class CheckFailed(AssertionError):
    pass


def check(condition, message):
    if not condition:
        raise CheckFailed(message)


def fail_if(problems):
    if problems:
        raise CheckFailed("; ".join(problems[:10]) + (f" (+{len(problems) - 10} daha)" if len(problems) > 10 else ""))


def _dock_testi():
    return importlib.import_module(f"{PACKAGE}.tests.test_dock_qgis")


def pump(seconds=0.05):
    _dock_testi().pump(seconds)


def _sayfalar(dock):
    """(sıra, ad, sayfa) üçlüleri; sayfa seçilerek."""
    for i in range(dock.main_stack.count()):
        dock.set_page(i)
        pump(0.05)
        yield i, dock.nav_list.item(i).text(), dock.main_stack.widget(i)


def _kaydirma(dock):
    from qgis.PyQt.QtWidgets import QScrollArea
    return next(s for s in dock.findChildren(QScrollArea) if s.widget() is dock.main_stack)


# ---------------------------------------------------------------------------
# Açılış sayfası
# ---------------------------------------------------------------------------
def check_acilis_sayfasi_plan_ciz(rig_factory):
    """Panel Plan Çiz sayfasında açılır (v1.14'te NİP & DOP açılıyordu)."""
    rig = rig_factory()
    try:
        dock = rig.dock
        oge = dock.nav_list.currentItem()
        ad = oge.text() if oge is not None else ""
        check(ad == ACILIS and dock.main_stack.currentWidget() is dock._plan_sayfasi
              and dock.main_stack.currentIndex() == dock.nav_list.currentRow() == dock.plan_page_index,
              f"açılış sayfası {ad!r} (yığın {dock.main_stack.currentIndex()})")
    finally:
        rig.close()
    return f"açılışta {ad!r}"


# ---------------------------------------------------------------------------
# Tanım kartı ve numaralı adımlar
# ---------------------------------------------------------------------------
def _ilk_widget(sayfa):
    lay = sayfa.layout()
    for k in range(lay.count()):
        w = lay.itemAt(k).widget()
        if w is not None:
            return w
    return None


def check_tanim_karti_ve_numarali_adimlar(rig_factory):
    """Her sayfa tanım kartıyla (Plan Çiz'deki nipAccentCard: başlık ve açıklama) başlar; adımlar numaralıdır
    (grup kutusu ya da sekme başlığı "1. ..." ile başlar)."""
    from qgis.PyQt.QtWidgets import QFrame, QGroupBox, QLabel, QTabWidget

    rig = rig_factory()
    problems, kartlar = [], []
    try:
        for _i, ad, sayfa in _sayfalar(rig.dock):
            kart = _ilk_widget(sayfa)
            if not isinstance(kart, QFrame) or kart.objectName() != "nipAccentCard":
                problems.append(f"{ad}: sayfa tanım kartıyla başlamıyor ({type(kart).__name__})")
                continue
            metinler = [lbl.text().strip() for lbl in kart.findChildren(QLabel) if lbl.text().strip()]
            if len(metinler) < 2:
                problems.append(f"{ad}: tanım kartında başlık ve açıklama yok ({metinler})")
            kartlar.append(metinler[0] if metinler else "")
            basliklar = [k.title() for k in sayfa.findChildren(QGroupBox)]
            for sekme in sayfa.findChildren(QTabWidget):
                basliklar += [sekme.tabText(t) for t in range(sekme.count())]
            if not any(re.match(r"^1\. \S", b) for b in basliklar):
                problems.append(f"{ad}: numaralı adım yok ({basliklar[:4]})")
    finally:
        rig.close()
    fail_if(problems)
    return f"{len(kartlar)} sayfa: {', '.join(kartlar)}"


# ---------------------------------------------------------------------------
# Ana düğme kaydırmadan görünür
# ---------------------------------------------------------------------------
def _ana_dugmeleri_olc(rig, genislik):
    from qgis.PyQt.QtCore import QPoint, Qt
    from qgis.PyQt.QtWidgets import QTabWidget

    dock = rig.dock
    if genislik:
        rig.window.resizeDocks([dock], [genislik], Qt.Orientation.Horizontal)
        pump(0.3)
    kaydirma = _kaydirma(dock)
    problems, en_alt = [], (0, "")
    for _i, ad, sayfa in _sayfalar(dock):
        for attr in ANA_DUGMELER[ad]:
            dugme = getattr(dock, attr, None)
            if dugme is None or not sayfa.isAncestorOf(dugme):
                problems.append(f"{ad}: ana düğme {attr} sayfada yok")
                continue
            for sekme in sayfa.findChildren(QTabWidget):
                for t in range(sekme.count()):
                    if sekme.widget(t).isAncestorOf(dugme):
                        sekme.setCurrentIndex(t)
            pump(0.05)
            kaydirma.verticalScrollBar().setValue(0)
            pump(0.02)
            ust = dugme.mapTo(kaydirma.viewport(), QPoint(0, 0)).y()
            alt = ust + dugme.height()
            yukseklik = kaydirma.viewport().height()
            en_alt = max(en_alt, (alt, f"{ad}/{attr}"))
            if not dugme.isVisible() or ust < 0 or alt > yukseklik:
                problems.append(f"{ad}: {attr} {ust}-{alt} px, görünen alan {yukseklik} px "
                                f"(panel {dock.width()} px)")
    return problems, en_alt, (dock.width(), kaydirma.viewport().height())


def check_ana_dugme_kaydirmadan_gorunur(rig_factory):
    """1366x728 pencerede her sayfanın ana düğmesi kaydırmadan görünür: panelin açılış genişliğinde ve en dar
    halinde (340 px). v1.14'te Nüfus, NİP & DOP, Ek-2 Kıyas ve Geometri'de düğme görünen alanın altındaydı."""
    problems, ozet = [], []
    for genislik in (None, DAR_PANEL):
        rig = rig_factory()
        try:
            p, (alt, nerede), (panel, yukseklik) = _ana_dugmeleri_olc(rig, genislik)
        finally:
            rig.close()
        problems += [f"[{genislik or 'açılış'}] {x}" for x in p]
        ozet.append(f"panel {panel} px: en alttaki {nerede} {alt}/{yukseklik} px")
    fail_if(problems)
    return "; ".join(ozet)


# ---------------------------------------------------------------------------
# Sonuç alanları ilk koşuya kadar kapalı
# ---------------------------------------------------------------------------
def check_sonuc_alanlari_ilk_kosuya_kadar_kapali(rig_factory):
    """Sonuç alanları (Geometri, Nüfus, NİP & DOP, Ek-2, Saha/Yapı) panel açılınca kapalıdır; Nüfus'ta
    hesaplayınca sonuç ve Aktar düğmesi açılır."""
    from qgis.PyQt.QtWidgets import QTableWidgetItem

    rig = rig_factory()
    problems = []
    try:
        dock = rig.dock
        for attr in SONUC_ALANLARI:
            alan = getattr(dock, attr, None)
            if alan is None:
                problems.append(f"{attr} yok")
            elif alan.isVisibleTo(dock):
                problems.append(f"{attr} ilk koşudan önce açık")
        dock.set_page(dock.projection_page_index)
        tablo = dock.tbl_proj_input
        tablo.setRowCount(2)
        for r, (yil, nufus) in enumerate(((2015, 82102), (2025, 87571))):
            tablo.setItem(r, 0, QTableWidgetItem(str(yil)))
            tablo.setItem(r, 1, QTableWidgetItem(str(nufus)))
        dock.btn_proj_run.click()
        pump(0.1)
        if not (dock.wdg_proj_sonuc.isVisibleTo(dock) and dock.lbl_proj_result.text().strip()
                and dock.btn_proj_apply.isEnabled()):
            problems.append("Nüfus: hesaptan sonra sonuç alanı açılmadı")
    finally:
        rig.close()
    fail_if(problems)
    return f"{len(SONUC_ALANLARI)} sonuç alanı kapalı; projeksiyon hesaplanınca sonuç açıldı"


# ---------------------------------------------------------------------------
# Girdilerin ipucu
# ---------------------------------------------------------------------------
def _girdi_turleri():
    from qgis.gui import QgsProjectionSelectionWidget
    from qgis.PyQt.QtWidgets import QAbstractSpinBox, QCheckBox, QComboBox, QLineEdit
    return (QLineEdit, QAbstractSpinBox, QComboBox, QCheckBox, QgsProjectionSelectionWidget)


def _sinir_mi(w):
    """İpucu aranırken aşılmayan kap: grup kutusu, çerçeve (tablo, yığın, kaydırma alanı), sekme, panel."""
    from qgis.PyQt.QtWidgets import QDockWidget, QFrame, QGroupBox, QStackedWidget, QTabWidget
    return (isinstance(w, (QGroupBox, QFrame, QTabWidget, QDockWidget))
            or isinstance(w.parentWidget(), QStackedWidget))


def _ic_parca_mi(w):
    """Bileşik girdinin iç parçası mı: sayı kutusunun ya da açılır kutunun satır düzenleyicisi, KRS seçicinin
    açılır kutusu. Bunların ipucu bileşik girdidedir."""
    from qgis.gui import QgsProjectionSelectionWidget
    from qgis.PyQt.QtWidgets import QAbstractSpinBox, QComboBox
    ebeveyn = w.parentWidget()
    while ebeveyn is not None and not _sinir_mi(ebeveyn):
        if isinstance(ebeveyn, (QAbstractSpinBox, QComboBox, QgsProjectionSelectionWidget)):
            return True
        ebeveyn = ebeveyn.parentWidget()
    return False


def _etkin_ipucu(w):
    """Girdinin kendi ipucu ya da onu saran bileşik girdinin (ör. kaydırıcı ve sayı kutusu) ipucu. Grup
    kutusunun, sekme sayfasının ya da sayfanın genel ipucu sayılmaz."""
    while w is not None:
        if w.toolTip().strip():
            return w.toolTip()
        ebeveyn = w.parentWidget()
        if ebeveyn is None or _sinir_mi(ebeveyn):
            return ""
        w = ebeveyn
    return ""


def _girdi_adi(dock, w):
    for ad, deger in vars(dock).items():
        if deger is w:
            return ad
    metin = w.text() if hasattr(w, "text") and callable(w.text) else ""
    return f"{type(w).__name__} {str(metin)[:30]!r}"


def check_her_girdinin_ipucu_var(rig_factory):
    """Bütün sayfalarda her metin kutusu, sayı kutusu, açılır kutu (katman ve sütun kutuları dahil), onay
    kutusu ve KRS seçicinin ipucu vardır. v1.14'te Ağ, Saha/Yapı, Yollar ve NİP & DOP'ta 40'tan çok girdi
    ipuçsuzdu."""
    rig = rig_factory()
    problems, sayi = [], 0
    try:
        dock = rig.dock
        turler = _girdi_turleri()
        for _i, ad, sayfa in _sayfalar(dock):
            for w in sayfa.findChildren(turler):
                if _ic_parca_mi(w):
                    continue
                sayi += 1
                if not _etkin_ipucu(w):
                    problems.append(f"{ad}: {_girdi_adi(dock, w)}")
    finally:
        rig.close()
    fail_if(problems)
    return f"{sayi} girdinin hepsinde ipucu var"


# ---------------------------------------------------------------------------
# Metin: ünlem, kalın etiketli satır başı, "metre", abartı
# ---------------------------------------------------------------------------
_ETIKET = re.compile(r"<[^>]+>")
# Kalın etiketli satır başı: "<b>Başlık:</b> ..." ya da "<b>Başlık</b>: ..." her durumda; noktayla biten kalın
# başlık ("**Başlık.** cümle") yalnız aynı satırda metin sürüyorsa (ardından <br> gelen başlık satırı serbest).
_KALIN_ETIKET = re.compile(r"<b>[^<]{0,80}:\s*</b>|<b>[^<]{0,80}</b>\s*:|<b>[^<]{1,80}\.\s*</b>(?!\s*(<br\s*/?>|$))")
_UNLEM = re.compile(r"!(\s|$)")
_METRE = re.compile(r"\d\s*metre\b|\(\s*metre\s*\)|^\s*metre\s*$", re.IGNORECASE)


def _sade(metin):
    return html.unescape(_ETIKET.sub(" ", str(metin)))


def _metin_sorunlari(metin):
    """Bir arayüz metnindeki sorunlar (boş liste: sorun yok)."""
    sorunlar = []
    sade = _sade(metin).strip()
    if _UNLEM.search(sade):
        sorunlar.append("ünlem")
    if _KALIN_ETIKET.search(str(metin)):
        sorunlar.append("kalın etiketli satır başı")
    if _METRE.search(sade):
        sorunlar.append("'metre' birimi ('m' yazılır)")
    katli = sade.casefold()
    sorunlar += [f"abartı ({s})" for s in ABARTI if s in katli]
    return sorunlar


def _arayuz_metinleri(dock):
    """(nerede, metin): paneldeki bütün görünür ya da gizli metinler, ipuçları, öğe ve sekme adları."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QGroupBox, QLabel, QLineEdit,
                                     QTableWidget, QTabWidget, QTextEdit, QWidget)

    out = [("panel başlığı", dock.windowTitle())]
    for w in dock.findChildren(QWidget):
        if w.toolTip():
            out.append((f"{type(w).__name__} ipucu", w.toolTip()))
    for w in dock.findChildren(QLabel) + dock.findChildren(QAbstractButton):
        out.append((type(w).__name__, w.text()))
    for w in dock.findChildren(QGroupBox):
        out.append(("grup", w.title()))
    for w in dock.findChildren(QComboBox):
        for i in range(w.count()):
            out.append(("açılır kutu öğesi", w.itemText(i)))
            ipucu = w.itemData(i, Qt.ItemDataRole.ToolTipRole)
            if ipucu:
                out.append(("açılır kutu öğesi ipucu", str(ipucu)))
    for w in dock.findChildren(QLineEdit) + dock.findChildren(QTextEdit):
        out.append(("yer tutucu", w.placeholderText()))
    for w in dock.findChildren(QAbstractSpinBox):
        for parca in (w.suffix(), w.prefix()) if hasattr(w, "suffix") else ():
            out.append(("sayı kutusu birimi", parca))
        out.append(("sayı kutusu özel değeri", w.specialValueText()))
    for w in dock.findChildren(QTabWidget):
        for i in range(w.count()):
            out += [("sekme", w.tabText(i)), ("sekme ipucu", w.tabToolTip(i))]
    for w in dock.findChildren(QTableWidget):
        for c in range(w.columnCount()):
            oge = w.horizontalHeaderItem(c)
            if oge is not None:
                out.append(("tablo başlığı", oge.text()))
    for i in range(dock.nav_list.count()):
        oge = dock.nav_list.item(i)
        out += [("gezinme", oge.text()), ("gezinme ipucu", oge.toolTip())]
    return [(n, m) for n, m in out if m]


def _kaynak_dizgeleri(yol):
    """(satır, dizge): kaynaktaki belge dizgeleri dışındaki bütün dizgeler; f-dizgede yer tutucu {} olur."""
    agac = ast.parse(Path(yol).read_text(encoding="utf-8"))
    belge = set()
    for dugum in ast.walk(agac):
        if isinstance(dugum, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and dugum.body:
            ilk = dugum.body[0]
            if isinstance(ilk, ast.Expr) and isinstance(ilk.value, ast.Constant) and isinstance(ilk.value.value, str):
                belge.add(id(ilk.value))
    ic, out = set(), []
    for dugum in ast.walk(agac):
        if isinstance(dugum, ast.JoinedStr):
            parcalar = []
            for v in dugum.values:
                if isinstance(v, ast.Constant):
                    ic.add(id(v))
                    parcalar.append(str(v.value))
                else:
                    parcalar.append("{}")
            out.append((dugum.lineno, "".join(parcalar)))
    for dugum in ast.walk(agac):
        if (isinstance(dugum, ast.Constant) and isinstance(dugum.value, str) and id(dugum) not in belge
                and id(dugum) not in ic):
            out.append((dugum.lineno, dugum.value))
    return out


def check_metinler_sade_turkce(rig_factory):
    """Arayüzde ve dock.py dizgelerinde ünlemle biten cümle, kalın etiketli satır başı (<b>…:</b>), "metre"
    birimi (sayı kutularında da) ve "Tebrikler", "KESİNLİKLE", "1 mm bile" gibi abartı yok. v1.14'te iki uyarı
    ünlemle bitiyordu, Rehber, NİP & DOP ve Saha/Yapı'da 15 kalın etiket ve dört " metre" birimi vardı."""
    from qgis.PyQt.QtWidgets import QAbstractSpinBox

    rig = rig_factory()
    problems, sayi = [], 0
    try:
        dock = rig.dock
        metinler = _arayuz_metinleri(dock)
        sayi = len(metinler)
        for nerede, metin in metinler:
            for sorun in _metin_sorunlari(metin):
                problems.append(f"arayüz {nerede}: {sorun}: {_sade(metin).strip()[:70]!r}")
        for w in dock.findChildren(QAbstractSpinBox):
            if hasattr(w, "suffix") and "metre" in w.suffix().casefold():
                problems.append(f"sayı kutusu birimi {w.suffix()!r}")
    finally:
        rig.close()
    dizgeler = _kaynak_dizgeleri(PLUGIN_DIR / "dock.py")
    for satir, metin in dizgeler:
        for sorun in _metin_sorunlari(metin):
            problems.append(f"dock.py:{satir}: {sorun}: {_sade(metin).strip()[:70]!r}")
    fail_if(sorted(set(problems), key=problems.index))
    return f"{sayi} arayüz metni ve dock.py'deki {len(dizgeler)} dizge temiz"


# ---------------------------------------------------------------------------
# Processing araçlarının metinleri
# ---------------------------------------------------------------------------
#: Processing metinlerinde kalmaması gereken İngilizce ve eski yazımlar. Algoritma kimlikleri ve parametre adları
#: (kayıtlı modeller onlara bağlı) aranmaz; yalnız kullanıcıya görünen metin. QGIS isteğe bağlı parametreye
#: "[isteğe bağlı]" ekini kendisi koyar, "Opsiyonel" yazılmaz.
PROCESSING_YASAK = ("Opsiyonel", "(Line)", "(Lines)", "(Point)", "(Points)", "(Polygon)", "No Geometry",
                    "MultiLineString", "Street Buffer", "Concave Hull", "Convex Hull", "Decay", "Detour",
                    "Barrier", "Orijin", "Destinasyon", "Origin", "Dissolve", "Ribbon", "Fillet", "mid-street",
                    "largest overlap", "polygonize", "(Clip", "(Intersect", "(Within", "(Centroid", " vs ")


def _yasak_gecer(yasak, metin) -> bool:
    """Yasak parça metinde ayrı sözcük olarak geçiyor mu ("Orijin" geçer, Türkçe "Orijinal" geçmez)."""
    harf = r"[^\W\d_]"
    once = rf"(?<!{harf})" if yasak[:1].isalpha() else ""
    sonra = rf"(?!{harf})" if yasak[-1:].isalpha() else ""
    return re.search(once + re.escape(yasak) + sonra, metin) is not None


def _processing_metinleri():
    """(nerede, metin): eklenti sağlayıcısındaki her aracın parametre etiketleri, seçenekleri, çıktı adları ve
    yardım metni."""
    saglayici = QgsApplication.processingRegistry().providerById("pln3113")
    out = []
    for alg in sorted(saglayici.algorithms() if saglayici else [], key=lambda a: a.id()):
        ad = alg.id().split(":")[-1]
        out.append((f"{ad} adı", alg.displayName()))
        out.append((f"{ad} yardımı", alg.shortHelpString() or ""))
        for p in alg.parameterDefinitions():
            out.append((f"{ad}.{p.name()}", p.description()))
            if hasattr(p, "options") and callable(p.options):
                out += [(f"{ad}.{p.name()} seçeneği", o) for o in p.options()]
        out += [(f"{ad} çıktısı {o.name()}", o.description()) for o in alg.outputDefinitions()]
    return out


def check_processing_metinleri_sade_turkce(rig_factory):
    """Processing araçlarının parametre etiketleri, seçenekleri, çıktı adları ve yardım metinlerinde ünlem, kalın
    etiketli satır başı, "metre" birimi, abartı ve İngilizce kalıntı yok ("(Line)", "Street Buffer", "Decay
    Strength", "Opsiyonel" ...); C aşamasından önce Ağ, yol ve NİP araçlarının etiketlerinde vardı."""
    rig = rig_factory()  # eklenti yüklenince sağlayıcı kaydolur
    try:
        metinler = _processing_metinleri()
    finally:
        rig.close()
    check(len(metinler) > 200, f"yalnız {len(metinler)} Processing metni okundu (sağlayıcı kayıtlı mı?)")
    problems = []
    for nerede, metin in metinler:
        sorunlar = _metin_sorunlari(metin) + [f"İngilizce ya da eski yazım ({y.strip()})"
                                             for y in PROCESSING_YASAK if _yasak_gecer(y, metin)]
        problems += [f"{nerede}: {s}: {_sade(metin).strip()[:60]!r}" for s in sorunlar]
    fail_if(problems)
    return f"{len(metinler)} Processing metni temiz"


# ---------------------------------------------------------------------------
# Rehber düğmeleri
# ---------------------------------------------------------------------------
def check_rehber_dugmeleri_sayfanin_bolumunu_acar(rig_factory):
    """Her sayfada tek Rehber düğmesi vardır ve kullanım rehberini o sayfanın çapasında açar (eklentiyle
    gelen docs/kullanim_rehberi.html). Rehberde çapaların hepsi ya da hiçbiri yoksa (rehber henüz
    birleşmediyse) bilgi verilir; bir kısmı eksikse başarısız."""
    from qgis.PyQt.QtWidgets import QAbstractButton

    rig = rig_factory()
    acilan = _dock_testi().OFFLINE.opened
    problems, eslesen = [], []
    try:
        for _i, ad, sayfa in _sayfalar(rig.dock):
            dugmeler = [d for d in sayfa.findChildren(QAbstractButton) if d.property("rehber_bolumu")]
            if len(dugmeler) != 1:
                problems.append(f"{ad}: {len(dugmeler)} Rehber düğmesi")
                continue
            beklenen = REHBER_BOLUMLERI.get(ad)
            once = len(acilan)
            dugmeler[0].click()
            pump(0.02)
            adres = acilan[-1] if len(acilan) > once else ""
            if beklenen is None or not adres.endswith(f"#{beklenen}") or dugmeler[0].property("rehber_bolumu") != beklenen:
                problems.append(f"{ad}: rehber {adres[-40:]!r} açıldı, beklenen #{beklenen}")
            else:
                eslesen.append(f"{ad}#{beklenen}")
    finally:
        rig.close()
    rehber = PLUGIN_DIR / "docs" / "kullanim_rehberi.html"
    metin = rehber.read_text(encoding="utf-8") if rehber.is_file() else ""
    eksik = [b for b in REHBER_BOLUMLERI.values() if f'id="{b}"' not in metin]
    yeni = [b for b in REHBER_BOLUMLERI.values() if b not in ("teorik", "t-plan-ciz")]
    if eksik and set(eksik) >= set(yeni):
        print(f"  [INFO] rehberde sayfa çapaları henüz yok: {', '.join(eksik)}")
    elif eksik:
        problems.append(f"rehberde eksik çapa: {eksik}")
    fail_if(problems)
    return f"{len(eslesen)} sayfa: " + ", ".join(eslesen)


CHECKS = (
    check_acilis_sayfasi_plan_ciz,
    check_tanim_karti_ve_numarali_adimlar,
    check_ana_dugme_kaydirmadan_gorunur,
    check_sonuc_alanlari_ilk_kosuya_kadar_kapali,
    check_her_girdinin_ipucu_var,
    check_metinler_sade_turkce,
    check_processing_metinleri_sade_turkce,
    check_rehber_dugmeleri_sayfanin_bolumunu_acar,
)


def run_checks(checks=CHECKS) -> bool:
    print("=" * 70)
    print(f" {PACKAGE} - arayüz tutarlılığı (offscreen, 1366x728)")
    print("=" * 70)
    started = time.monotonic()
    dock_testi = _dock_testi()
    dock_testi.OFFLINE.install()
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms

    QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    passed = 0
    for function in checks:
        name = function.__name__[len("check_"):].replace("_", " ")
        try:
            detail = function(dock_testi.Rig)
            passed += 1
            print(f"  [PASS] {name} - {detail}", flush=True)
        except CheckFailed as exc:
            print(f"  [FAIL] {name} - {exc}", flush=True)
        except Exception as exc:
            print(f"  [FAIL] {name} - {type(exc).__name__}: {exc}", flush=True)
            traceback.print_exc(limit=5)
    if dock_testi.OFFLINE.refused:
        print(f"  [FAIL] public requests were attempted: {dock_testi.OFFLINE.refused[:3]}")
    print("-" * 70)
    ok = passed == len(checks) and not dock_testi.OFFLINE.refused
    print(f"  {passed}/{len(checks)} checks passed in {time.monotonic() - started:.0f} s - {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    faulthandler.dump_traceback_later(int(os.environ.get("NIP_HANG_DUMP_S") or 900), exit=True)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="backslashreplace")
    app = QgsApplication([], True)
    app.initQgis()
    from qgis.PyQt.QtGui import QFont

    app.setFont(QFont("Segoe UI", 9))
    try:
        ok = run_checks()
    except Exception:
        traceback.print_exc()
        ok = False
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

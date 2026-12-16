# -*- coding: utf-8 -*-
"""Paneldeki her düğmeye tıklanır: hiçbir düğme Python hatası vermez, plan yokken dostça uyarır.

Neden: Ek-2 Kıyas'taki "Plan farkı" düğmesi dört sürüm boyunca çalışmadı (QComboBox'ta ``.currentLayer()``
çağırıyordu; hata öğrenciye ham "'QComboBox' object has no attribute ..." uyarısı olarak çıkıyordu), çünkü
hiçbir test ona tıklamadı. Bu test gerçek paneli (test_dock_qgis.Rig, ekransız 1366x728) kurar, her sayfadaki
bütün QPushButton ve QToolButton'lara tıklar:

- plan yokken (boş proje): her düğme ya bir şey yapmaz ya da Türkçe bir uyarı verir; iz (traceback) yok;
- küçük bir plan yüklüyken (test_irdeleme_qgis el hesabı planı: yollar, konut, park, eğitim, ticaret adaları)
  üç tur: 1. turda dosya ve girdi pencereleri vazgeçilir, 2. turda geçici bir dosya ya da varsayılan değerle
  kabul edilir (Excel, pafta, sürüm yazımı da çalışır); 1. turda açılan sonuç düğmeleri 2. turda tıklanır.
  3. turda hâlâ gizli düğmeler (gelişmiş kip, kural tablosu, yoğunluk şeridi, saha stilleri) ataları görünür
  yapılarak tıklanır.

Pencereler gösterilmez: QMessageBox, QFileDialog, QInputDialog, QColorDialog statikleri, QDialog/QMenu exec ve
Processing iletişim kutuları yamalanır, çağrılar kaydedilir. C++ içinden açılan kipli pencere ve açılır menüler
bir bekçi zamanlayıcıyla kapatılır. Menülü araç düğmelerinde (InstantPopup) düğme yerine menünün her eylemi
tetiklenir. Tıklamadan sonra haritadaki araç bırakılır, açılan kipsiz pencereler kapanır.

Başarısızlık sayılanlar (düğmenin nesne adı ve metniyle):
- yuva (slot) içinden yükselen ve yakalanmayan her Python hatası (sys.excepthook);
- "PLN3113 NİP" günlüğüne yazılan "Beklenmeyen bir hata" (hata_goster, Kritik düzey) ve programlama hatası
  izi (AttributeError, TypeError, NameError ...; core/gunluk.hata_kaydet);
- uyarı penceresi, ileti çubuğu ya da paneldeki bir etiket metninde Python hata kalıbı ("object has no
  attribute", "NoneType", "positional argument" ...).

Tıklanmayanlar (gerekçeleriyle, ATLANANLAR): Qt ve QGIS'in kendi alt düğmeleri (sekme kaydırma okları, panel
başlığının kapat/ayır düğmeleri, KRS seçicinin ve sayı kutularının iç düğmeleri) eklentinin yuvası değildir.

Çalıştırma (eklenti klasörünü içeren klasörden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_dugme_tiklama_qgis
"""
from __future__ import annotations

import contextlib
import faulthandler
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-dugme-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PACKAGE = PLUGIN_DIR.name
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication  # noqa: E402

#: Python hata metni kalıpları: öğrenciye gösterilen bir metinde geçerse eklenti hatası sızmış demektir.
PYTHON_HATASI = re.compile(
    r"object has no attribute|is not defined|NoneType|positional argument|unexpected keyword|Traceback|"
    r"AttributeError|TypeError|NameError|UnboundLocalError|KeyError|IndexError|not subscriptable|"
    r"not callable|not iterable|unhashable|wrapped C/C\+\+ object")
PROGRAMLAMA = ("AttributeError", "TypeError", "NameError", "UnboundLocalError", "KeyError", "IndexError",
               "AssertionError", "ZeroDivisionError", "RuntimeError: wrapped C/C++")

#: Tıklanmayan düğmeler: üst sınıfı bunlardan biri olan alt düğmeler Qt'nin ya da QGIS'in kendi parçasıdır
#: (sekme çubuğu kaydırma okları, sayı kutusu okları, açılır kutu, KRS seçicinin "…" düğmesi; eklentinin
#: yuvası yoktur). Panel başlığının kapat / ayır düğmeleri (nesne adı "qt_" ile başlar) paneli kapatır.
ATLANAN_UST_SINIFLAR = ("QTabBar", "QAbstractSpinBox", "QComboBox", "QgsProjectionSelectionWidget",
                        "QgsFileWidget", "QgsMapLayerComboBox", "QgsFieldComboBox", "QScrollBar")


class Kayit:
    def __init__(self):
        self.hatalar = []        # yakalanmayan Python hataları (iz metni)
        self.gunluk = []         # (düzey, metin) "PLN3113 NİP" günlüğü
        self.pencereler = []     # açılan ve kapatılan pencereler / menüler
        self.cagrilar = []       # yamalanmış iletişim kutusu çağrıları
        self.kabul = False       # True: dosya ve girdi pencereleri kabul edilir (2. tur)
        self.gecici = None


KAYIT = Kayit()


def _excepthook(tur, deger, iz):
    KAYIT.hatalar.append("".join(traceback.format_exception(tur, deger, iz)))


def _gunluk(metin, etiket, duzey):
    if str(etiket) == "PLN3113 NİP":
        KAYIT.gunluk.append((int(duzey), str(metin)))


def _gecici_yol(oneri, uzanti=".xlsx"):
    ad = os.path.basename(str(oneri or "")) or f"cikti{uzanti}"
    return os.path.join(KAYIT.gecici, f"{len(KAYIT.cagrilar)}_{ad}")


def yamala():
    """İletişim kutularını yamalar: çağrı kaydedilir, 1. turda vazgeçilir, 2. turda kabul edilir."""
    import processing
    from qgis.PyQt.QtGui import QColor
    from qgis.PyQt.QtWidgets import QColorDialog, QDialog, QFileDialog, QInputDialog, QMenu

    def kaydet(ad):
        KAYIT.cagrilar.append(ad)

    def kayit_yolu(_p=None, _b="", oneri="", *_a, **_k):
        kaydet("QFileDialog.getSaveFileName")
        return (_gecici_yol(oneri), "") if KAYIT.kabul else ("", "")

    def acma_yolu(*_a, **_k):
        kaydet("QFileDialog.getOpenFileName")
        return ("", "")

    def acma_yollari(*_a, **_k):
        kaydet("QFileDialog.getOpenFileNames")
        return ([], "")

    def klasor(*_a, **_k):
        kaydet("QFileDialog.getExistingDirectory")
        if not KAYIT.kabul:
            return ""
        yol = tempfile.mkdtemp(dir=KAYIT.gecici)
        return yol

    QFileDialog.getSaveFileName = staticmethod(kayit_yolu)
    QFileDialog.getOpenFileName = staticmethod(acma_yolu)
    QFileDialog.getOpenFileNames = staticmethod(acma_yollari)
    QFileDialog.getExistingDirectory = staticmethod(klasor)

    def metin(*_a, **_k):
        kaydet("QInputDialog.getText")
        return ("Deneme", True) if KAYIT.kabul else ("", False)

    def oge(_p, _b, _e, ogeler, mevcut=0, *_a, **_k):
        kaydet("QInputDialog.getItem")
        ogeler = list(ogeler)
        if KAYIT.kabul and ogeler:
            return (ogeler[max(0, min(int(mevcut), len(ogeler) - 1))], True)
        return ("", False)

    def tamsayi(_p, _b, _e, deger=0, *_a, **_k):
        kaydet("QInputDialog.getInt")
        return (deger, bool(KAYIT.kabul))

    def ondalik(_p, _b, _e, deger=0.0, *_a, **_k):
        kaydet("QInputDialog.getDouble")
        return (deger, bool(KAYIT.kabul))

    QInputDialog.getText = staticmethod(metin)
    QInputDialog.getMultiLineText = staticmethod(metin)
    QInputDialog.getItem = staticmethod(oge)
    QInputDialog.getInt = staticmethod(tamsayi)
    QInputDialog.getDouble = staticmethod(ondalik)
    QColorDialog.getColor = staticmethod(lambda *_a, **_k: (kaydet("QColorDialog.getColor"), QColor())[1])

    def dialog_exec(pencere, *_a, **_k):
        kaydet(f"{type(pencere).__name__}.exec")
        return 0  # Rejected

    QDialog.exec = dialog_exec
    QDialog.exec_ = dialog_exec

    def menu_exec(menu, *_a, **_k):
        kaydet("QMenu.exec")
        return None

    QMenu.exec = menu_exec
    QMenu.exec_ = menu_exec

    def algoritma(alg_id, *_a, **_k):
        kaydet(f"processing.execAlgorithmDialog({alg_id})")
        return {}

    processing.execAlgorithmDialog = algoritma
    if hasattr(processing, "createAlgorithmDialog"):
        processing.createAlgorithmDialog = lambda alg_id, *_a, **_k: (kaydet(f"createAlgorithmDialog({alg_id})"), None)[1]


def bekci():
    """C++ içinden açılan kipli pencereleri ve açılır menüleri kapatır (iç olay döngüsünde çalışır)."""
    from qgis.PyQt.QtWidgets import QApplication, QDialog, QProgressDialog

    app = QApplication.instance()
    acilir = app.activePopupWidget()
    if acilir is not None:
        KAYIT.pencereler.append(f"açılır {type(acilir).__name__}")
        acilir.close()
    kipli = app.activeModalWidget()
    if kipli is not None and not isinstance(kipli, QProgressDialog):
        KAYIT.pencereler.append(f"kipli {type(kipli).__name__} {kipli.windowTitle()!r}")
        if isinstance(kipli, QDialog):
            kipli.reject()
        else:
            kipli.close()


def _ad_haritasi(dock):
    adlar = {}
    for ad, deger in vars(dock).items():
        with contextlib.suppress(RuntimeError, TypeError):
            adlar.setdefault(id(deger), ad)
    return adlar


def _atlanir_mi(dugme) -> str | None:
    if str(dugme.objectName()).startswith("qt_"):
        return "Qt'nin kendi düğmesi"
    ust = dugme.parentWidget()
    while ust is not None:
        siniflar = {c.__name__ for c in type(ust).__mro__}
        bulunan = siniflar.intersection(ATLANAN_UST_SINIFLAR)
        if bulunan:
            return f"{sorted(bulunan)[0]} iç düğmesi"
        ust = ust.parentWidget()
    return None


def _gorunur_yap(dugme, sayfa, zorla=False) -> bool:
    """Düğmenin bulunduğu sekme ve yığın sayfalarını açar; kullanıcı düğmeyi görebiliyor mu. ``zorla``: gizli
    ataları da (ilk koşuya kadar kapalı sonuç alanı, gelişmiş kip, açılır şerit) görünür yapılır."""
    from qgis.PyQt.QtWidgets import QStackedWidget, QTabWidget

    w = dugme
    while w is not None and w is not sayfa:
        if zorla and not w.isVisibleTo(w.parentWidget() or w):
            w.setVisible(True)
        ust = w.parentWidget()
        if isinstance(ust, QStackedWidget):
            ust.setCurrentWidget(w)
            sekmeler = ust.parentWidget()
            if isinstance(sekmeler, QTabWidget):
                sekmeler.setCurrentWidget(w)
        w = ust
    return dugme.isVisibleTo(sayfa)


def _etiketler(dock) -> dict:
    from qgis.PyQt.QtWidgets import QLabel, QTextEdit

    out = {}
    for w in dock.findChildren(QLabel):
        with contextlib.suppress(RuntimeError):
            out[id(w)] = str(w.text())
    for w in dock.findChildren(QTextEdit):
        with contextlib.suppress(RuntimeError):
            out[id(w)] = str(w.toPlainText())
    return out


class Tiklayici:
    def __init__(self, rig, kip):
        self.rig, self.dock, self.kip = rig, rig.dock, kip
        self.sorunlar, self.tiklanan, self.gizli, self.kapali, self.atlanan = [], set(), set(), set(), {}
        self.etiketler = {}  # id -> etiket (gizli ve kapalı düğmelerin adı raporda)
        self.adlar = _ad_haritasi(self.dock)

    def _etiket(self, dugme, sayfa_adi) -> str:
        ad = self.adlar.get(id(dugme)) or dugme.objectName() or type(dugme).__name__
        metin = re.sub(r"\s+", " ", str(dugme.text() or dugme.toolTip() or ""))
        metin = re.sub(r"<[^>]+>", "", metin)[:40]
        return f"{sayfa_adi} / {ad} {metin!r}"

    def _sonrasi(self, etiket, once):
        from qgis.PyQt.QtWidgets import QApplication, QDockWidget

        from .test_dock_qgis import pump

        pump(0.05)
        tuval = self.rig.canvas
        if tuval.mapTool() is not None:
            tuval.unsetMapTool(tuval.mapTool())
        for w in QApplication.topLevelWidgets():
            if w.isVisible() and w is not self.rig.window and not isinstance(w, QDockWidget) and id(w) not in once["acik"]:
                KAYIT.pencereler.append(f"kipsiz {type(w).__name__} {w.windowTitle()!r}")
                w.close()
        pump(0.02)
        for iz in KAYIT.hatalar[once["hata"]:]:
            self.sorunlar.append(f"{self.kip}: {etiket}: yakalanmayan hata: {iz.strip().splitlines()[-1][:200]}")
        for duzey, metin in KAYIT.gunluk[once["gunluk"]:]:
            if "Traceback" not in metin:
                continue
            son = [s for s in metin.strip().splitlines() if s.strip()][-1].strip()
            if "QgsProcessingException" in son:  # algoritmanın kendi Türkçe iletisi (hata_metni olduğu gibi gösterir)
                continue
            if duzey >= 2 or any(son.startswith(t) for t in PROGRAMLAMA):  # 2 = Qgis.Critical
                self.sorunlar.append(f"{self.kip}: {etiket}: günlükte iz: {son[:200]}")
        for tur, metin in self.rig.boxes.shown[once["kutu"]:]:
            if PYTHON_HATASI.search(metin) or "Beklenmeyen bir hata" in metin:
                self.sorunlar.append(f"{self.kip}: {etiket}: {tur} penceresinde hata metni: {metin[:160]!r}")
        for not_ in self.rig.iface.messageBar().notes[once["bar"]:]:
            if PYTHON_HATASI.search(" ".join(not_)):
                self.sorunlar.append(f"{self.kip}: {etiket}: ileti çubuğunda hata metni: {' '.join(not_)[:160]!r}")
        for anahtar, metin in _etiketler(self.dock).items():
            if metin != once["etiket"].get(anahtar) and PYTHON_HATASI.search(metin):
                self.sorunlar.append(f"{self.kip}: {etiket}: panel metninde hata: {metin[:160]!r}")

    def _once(self):
        from qgis.PyQt.QtWidgets import QApplication

        return {"hata": len(KAYIT.hatalar), "gunluk": len(KAYIT.gunluk), "kutu": len(self.rig.boxes.shown),
                "bar": len(self.rig.iface.messageBar().notes), "etiket": _etiketler(self.dock),
                "acik": {id(w) for w in QApplication.topLevelWidgets() if w.isVisible()}}

    def tikla(self, dugme, sayfa_adi):
        etiket = self._etiket(dugme, sayfa_adi)
        menu = dugme.menu() if hasattr(dugme, "menu") else None
        if menu is not None and menu.actions():
            for eylem in menu.actions():
                if eylem.isSeparator() or not eylem.isEnabled():
                    continue
                if eylem.menu() is not None:
                    continue
                once = self._once()
                eylem.trigger()
                self._sonrasi(f"{etiket} > {eylem.text()!r}", once)
                if eylem.isCheckable() and eylem.isChecked():
                    once = self._once()
                    eylem.trigger()
                    self._sonrasi(f"{etiket} > {eylem.text()!r} (geri)", once)
            self.tiklanan.add(id(dugme))
            return
        once = self._once()
        dugme.click()
        self._sonrasi(etiket, once)
        if dugme.isCheckable() and dugme.isChecked():  # açılan anahtar kapatılır (öbür düğmeler sade kipte koşsun)
            once = self._once()
            dugme.click()
            self._sonrasi(etiket + " (kapat)", once)
        self.tiklanan.add(id(dugme))

    def tur(self, tekrar=False, zorla=False):
        from qgis.PyQt.QtWidgets import QPushButton, QToolButton

        from .test_dock_qgis import pump

        dock = self.dock
        for i in range(dock.main_stack.count()):
            dock.set_page(i)
            pump(0.05)
            sayfa = dock.main_stack.widget(i)
            sayfa_adi = dock.nav_list.item(i).text()
            dugmeler = [d for d in sayfa.findChildren(QPushButton) + sayfa.findChildren(QToolButton)]
            for dugme in dugmeler:
                with contextlib.suppress(RuntimeError):
                    dugme.objectName()
                try:
                    neden = _atlanir_mi(dugme)
                except RuntimeError:  # önceki tıklama düğmeyi silmiş (yeniden kurulan liste)
                    continue
                if neden:
                    self.atlanan[id(dugme)] = neden
                    continue
                if tekrar and id(dugme) in self.tiklanan:
                    continue
                dock.set_page(i)
                self.etiketler[id(dugme)] = self._etiket(dugme, sayfa_adi)
                if not _gorunur_yap(dugme, sayfa, zorla=zorla):
                    self.gizli.add(id(dugme))
                    continue
                if not dugme.isEnabled():
                    self.kapali.add(id(dugme))
                    continue
                self.gizli.discard(id(dugme))
                self.kapali.discard(id(dugme))
                self.tikla(dugme, sayfa_adi)
        # header (sayfa dışı) düğmeleri
        return self


def _hazirlik():
    from .test_dock_qgis import OFFLINE, Iface

    OFFLINE.install()
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms

    QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    sys.excepthook = _excepthook
    QgsApplication.messageLog().messageReceived.connect(_gunluk)
    yamala()

    class DurumCubugu:
        def showMessage(self, *_a, **_k):  # noqa: N802 - QGIS adı
            KAYIT.cagrilar.append("iface.statusBarIface().showMessage")

        clearMessage = showMessage  # noqa: N815

    class GenisIface(Iface):
        """Sahte pencerede olmayan QGIS arayüz yöntemleri: durum çubuğu kaydedilir; öbürleri kaydedilip None döner."""

        _durum = DurumCubugu()

        def statusBarIface(self):  # noqa: N802 - QGIS adı
            return self._durum

        def __getattr__(self, ad):
            if ad.startswith("__"):
                raise AttributeError(ad)

            def kayitci(*_a, **_k):
                KAYIT.cagrilar.append(f"iface.{ad}")
                return None
            return kayitci

    from . import test_dock_qgis
    test_dock_qgis.Iface = GenisIface


def _rig():
    from .test_dock_qgis import Rig

    return Rig()


def test_plan_yok():
    """Boş proje: her düğme ya bir şey yapmaz ya da dostça uyarır; hiçbiri iz bırakmaz."""
    from qgis.core import QgsProject

    QgsProject.instance().clear()
    KAYIT.kabul = False
    rig = _rig()
    try:
        t = Tiklayici(rig, "plan yok").tur()
    finally:
        rig.close()
    return t


def _plan_kur(tmpdir):
    from .test_irdeleme_qgis import _el_plani

    return _el_plani(tmpdir, ad="dugme")


def test_plan_yuklu(tmpdir):
    """El hesabı planı yüklü: 1. tur vazgeçerek, 2. tur kabul ederek; 1. turda açılan düğmeler 2. turda."""
    from qgis.core import QgsProject

    from .test_dock_qgis import pump

    alan, _cizgi, _fid = _plan_kur(tmpdir)
    rig = _rig()
    try:
        dock = rig.dock
        with contextlib.suppress(AttributeError):
            dock.cmb_nip_layer.setLayer(alan)
        for g in getattr(dock, "_ek2_girdiler", {}).values():
            g["katman"].setLayer(alan)
            with contextlib.suppress(AttributeError):
                g["nufus"].setValue(1000)
        pump(0.3)
        KAYIT.kabul = False
        t = Tiklayici(rig, "plan yüklü, vazgeç").tur()
        KAYIT.kabul = True
        t.kip = "plan yüklü, kabul"
        ilk = set(t.tiklanan)
        t.tiklanan = set()
        t.tur()
        t.tiklanan |= ilk
        # 3. tur: hâlâ gizli düğmeler (gelişmiş kip, kural tablosu, yoğunluk şeridi, ultra kip, saha stilleri:
        # kullanıcı başka bir anahtarla ya da koşuyla açar) ataları görünür yapılarak tıklanır.
        t.kip = "plan yüklü, gizliler görünür"
        t.tur(tekrar=True, zorla=True)
    finally:
        KAYIT.kabul = False
        rig.close()
        QgsProject.instance().clear()
    return t


def run_all(tmpdir) -> bool:
    from qgis.PyQt.QtCore import QTimer

    print("=" * 70)
    print(f" {PACKAGE} - düğme tıklama (offscreen, 1366x728)")
    print("=" * 70)
    KAYIT.gecici = tmpdir
    _hazirlik()
    zamanlayici = QTimer()
    zamanlayici.setInterval(150)
    zamanlayici.timeout.connect(bekci)
    zamanlayici.start()
    sonuc = []
    for ad, islev in (("plan yok", test_plan_yok), ("plan yüklü", lambda: test_plan_yuklu(tmpdir))):
        t0 = time.monotonic()
        try:
            t = islev()
        except Exception:
            traceback.print_exc()
            print(f"  [FAIL] {ad}: test kurulamadı")
            sonuc.append(False)
            continue
        gecti = not t.sorunlar
        print(f"  [{'PASS' if gecti else 'FAIL'}] {ad}: {len(t.tiklanan)} düğme tıklandı, {len(t.gizli)} gizli, "
              f"{len(t.kapali)} kapalı, {len(t.atlanan)} atlandı (Qt/QGIS iç düğmesi); "
              f"{time.monotonic() - t0:.0f} s", flush=True)
        for s in t.sorunlar:
            print(f"      - {s}", flush=True)
        for baslik, kume in (("gizli", t.gizli), ("kapalı", t.kapali)):
            if kume:
                print(f"  [INFO] {ad}, {baslik}: " + "; ".join(sorted(t.etiketler.get(i, "?") for i in kume)))
        if ad == "plan yok" and len(t.tiklanan) < 60:
            print(f"  [FAIL] plan yok: yalnız {len(t.tiklanan)} düğme tıklandı (sayfalar kurulmadı mı?)")
            gecti = False
        sonuc.append(gecti)
    zamanlayici.stop()
    adlar = sorted(set(KAYIT.cagrilar))
    print(f"  [INFO] yamalanan çağrılar: {', '.join(adlar[:20])}{' ...' if len(adlar) > 20 else ''}")
    if KAYIT.pencereler:
        print(f"  [INFO] kapatılan pencereler: {', '.join(sorted(set(KAYIT.pencereler))[:12])}")
    from .test_dock_qgis import OFFLINE
    if OFFLINE.refused:
        print(f"  [FAIL] dış istek denendi: {OFFLINE.refused[:3]}")
        sonuc.append(False)
    print("-" * 70)
    ok = all(sonuc)
    print(f"  {sum(sonuc)}/{len(sonuc)} passed - {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    faulthandler.dump_traceback_later(int(os.environ.get("NIP_HANG_DUMP_S") or 1500), exit=True)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="backslashreplace")
    app = QgsApplication([], True)
    app.initQgis()
    from qgis.PyQt.QtGui import QFont

    app.setFont(QFont("Segoe UI", 9))
    tmpdir = tempfile.mkdtemp(prefix="nip-dugme-")
    try:
        ok = run_all(tmpdir)
    except Exception:
        traceback.print_exc()
        ok = False
    shutil.rmtree(tmpdir, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

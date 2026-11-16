# -*- coding: utf-8 -*-
"""Büyük planda çizim konforu: plan büyüdükçe öğrencinin her düzenlemede beklediği süre.

İsteğe bağlı başarım ölçümüdür; kayıtlı test takımına girmez, geçme/kalma kararı vermez. Aynı
sentetik planda ve aynı makinede temel kod ile iyileştirilmiş kodu karşılaştırmak içindir. Eklentinin
dış yüzünü (araçlar, motor, dock) kullanır; iç ayrıntılara hasattr / try ile dokunur, bulamazsa o
ölçümü "yok" diye raporlar ve sürer.

İşlemler (her büyüklükte, plan merkezine yakın ve her tekrarda başka bir yerde):
  yol_bol      Yol Çiz: adayı ikiye bölen yol (sağ tık: _yaz, _bildir -> adalari_uret, lejant)
  yol_uzat     Yol Çiz: çıkmaz yolu uzatan yol (yeni ada oluşmaz)
  dugum_izle   Köşe aracıyla kavşak düğümü taşıma (düzenleme tamponu) -> canlı izleyici -> kaydet
  kavsak_tasi  Kavşak / Aks Taşı aracıyla düğüm taşıma (bırakınca yerel kurma)
  enkesit      Yolorta kaldırım genişliği değişikliği -> canlı izleyici -> kaydet
  ada_kose     Ada köşesi taşıma (düzenleme tamponu) + kaydet
  fonksiyon    Seçili adaya fonksiyon verme (adalara_fonksiyon_ver)
  palet        Hızlı paletle adaya fonksiyon (plan_araclari.stil_uygula)
  cizim        Ekran dışı çizim: 1:5000 düzenleme alanı ve tam görünüm, katman katman; tuval yenileme;
               alan stilinin '#!allattributes!#' içermeyen (varsayım) kopyasıyla karşılaştırma
  fare_yol     Yol Çiz'de çizim sürerken 30 fare hareketi
  fare_kavsak  Kavşak çözümü aracında 30 fare hareketi
  fare_tasi    Kavşak / Aks Taşı aracında 30 fare hareketi (sürüklemeden)
  bilanco      Plan bilançosu tam hesap

Her işlemde: süre (sonuç hazır olana dek), arayüz donması (10 ms'lik nabız: en uzun boşluk ve 15 ms'yi
aşan boşlukların toplamı; işlemden sonra en az --bekle s ve olay döngüsü sakinleşene dek beklenir, böylece
lejanti_izle, izleyicinin gecikmesi, bilanço yenilemesi ve tuval çizimi de pencereye girer), Kontrol sanal
alanının kaç kez hesaplandığı (ana iş parçacığı / çizim iş parçacıkları), nip_checks işlevleri,
_LayerIndex yeniden kurmaları, tam katman okumaları, kayıtlar ve motor işlevlerinin süreleri.

Ortam dock'un kurduğu gibidir: eklenti ve paneli (canlı izleyici açık), katman ağacı (lejant),
tuval (paralel çizim, önbellek, etiketler, önizleme işleri), lejanti_izle, bir kez "Hesapla"ya basılmış
bilanço. Plan, önbelleğin kopyasından yüklenir; işlemler aynı yüklemede sırayla, birbirinden uzak yerlerde
yapılır (tekrarlar turlar halinde). Ölçüm süresi --uzun-esik'i aşan işlem yinelenmez.

Çalıştırma (eklenti klasörünün üstünden, QGIS Python'u ile; ekran açılmaz, ağa çıkılmaz):
    python-qgis-ltr.bat -m pln3113_nip.tests.bench_plan_olcek --ha 150,300,500 --tekrar 5 --json sonuc.json
    python-qgis-ltr.bat -m pln3113_nip.tests.bench_plan_olcek --hizli
    python-qgis-ltr.bat -m pln3113_nip.tests.bench_plan_olcek --tablo a.json b.json   # ayrı koşuları birleştirir
v1.13.1 kodunda çizgi katmanına dokunan işlemler 300-500 ha'da tek başına onlarca dakika sürebilir (Kontrol sanal
alanı bütün Yolorta için hesaplanır); büyüklükleri ayrı süreçlerde (--ha 500 --json c.json) ve gerekirse
--islemler / --sure-siniri-dk ile koşup --tablo ile birleştirin.
Planlar önbellekte durur (PLN_BENCH_CACHE; varsayılan C:\\Users\\YE\\PyCharmMiscProject\\_wt_pln3113\\bench_cache),
anahtar: büyüklük + tohum + üreteç sürümü. Yoksa tests/_bench_plan_uret.py ayrı bir süreçte üretir.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import importlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess  # nosec B404 - yalnız sabit argümanlı üreteç ve git çağrısı
import sys
import tempfile
import threading
import time
import traceback
from bisect import bisect_left, bisect_right
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PAKET = PLUGIN_DIR.name
VARSAYILAN_ONBELLEK = r"C:\Users\YE\PyCharmMiscProject\_wt_pln3113\bench_cache"
TUM_NITELIKLER = "#!allattributes!#"
SAYAC_ISLEVI = "pln_bench_kontrol"
# Önce kısa ve salt okuyan işlemler, sonra düzenlemeler; Yol Çiz işlemleri turun sonunda, açılan araçla art arda.
ISLEMLER = ("bilanco", "cizim", "fare_kavsak", "fare_tasi", "fonksiyon", "ada_kose", "enkesit", "dugum_izle",
            "kavsak_tasi", "palet", "yol_araci", "fare_yol", "yol_bol", "yol_uzat")
HIZLI_ISLEMLER = ("bilanco", "cizim", "fare_kavsak", "fonksiyon", "ada_kose", "enkesit", "yol_araci", "fare_yol",
                  "yol_bol")
ETIKET = {
    "yol_bol": "Yol Çiz: adayı bölen yol", "yol_uzat": "Yol Çiz: çıkmaz yolu uzatma",
    "dugum_izle": "Düğüm taşı + izleyici + kaydet", "kavsak_tasi": "Kavşak/Aks Taşı aracı",
    "enkesit": "Enkesit + izleyici + kaydet", "ada_kose": "Ada köşesi taşı + kaydet",
    "fonksiyon": "Adaya fonksiyon ver", "palet": "Paletle fonksiyon", "cizim": "Çizim (ekran dışı)",
    "fare_yol": "Fare: Yol Çiz (hareket başı)", "fare_kavsak": "Fare: Kavşak çözümü (hareket başı)",
    "fare_tasi": "Fare: Kavşak Taşı (hareket başı)", "bilanco": "Plan bilançosu",
    "yol_araci": "Yol Çiz aracını aç",
}


# ---------------------------------------------------------------------------
# Ortam: ekran dışı, atılabilir profil, ağ kapalı
# ---------------------------------------------------------------------------
def _ortami_hazirla() -> str:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"  # hiçbir pencere masaüstüne çıkmaz
    if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
        os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-bench-profil-")
    fontlar = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    if os.path.isdir(fontlar):
        os.environ.setdefault("QT_QPA_FONTDIR", fontlar)  # etiketler gerçek yazı tipiyle ölçülür
    if str(PLUGIN_DIR.parent) not in sys.path:
        sys.path.insert(0, str(PLUGIN_DIR.parent))
    for akis in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            akis.reconfigure(errors="backslashreplace")
    return os.environ["QGIS_CUSTOM_CONFIG_PATH"]


class _AgKapali:
    """Yerel olmayan her ağ isteği kapalı bir adrese çevrilir; tarayıcı açılışları yalnız kaydedilir."""

    def __init__(self):
        self.reddedilen = []

    def _suz(self, istek):
        from qgis.PyQt.QtCore import QUrl
        url = istek.url()
        if str(url.scheme()).lower() in ("http", "https", "ftp", "ws", "wss") and \
                str(url.host()).lower() not in ("127.0.0.1", "localhost", "::1"):
            self.reddedilen.append(str(url.toString()))
            istek.setUrl(QUrl("http://127.0.0.1:9/bench-ag-kapali"))

    def kur(self):
        import webbrowser

        from qgis.core import QgsNetworkAccessManager
        webbrowser.open = webbrowser.open_new = webbrowser.open_new_tab = lambda *a, **k: True
        with contextlib.suppress(Exception):
            from qgis.PyQt.QtGui import QDesktopServices
            QDesktopServices.openUrl = staticmethod(lambda *a, **k: True)
        QgsNetworkAccessManager.setRequestPreprocessor(self._suz)


def _kutulari_sustur():
    """Mesaj kutuları gösterilmez, onaylanmış sayılır (ölçüm bekletilmez)."""
    from qgis.PyQt.QtWidgets import QMessageBox

    def statik(_tur):
        return staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QMessageBox.exec = QMessageBox.exec_ = lambda *a, **k: 0
    for tur in ("critical", "warning", "information", "question"):
        setattr(QMessageBox, tur, statik(tur))


# ---------------------------------------------------------------------------
# Sayaçlar ve sarmalayıcılar
# ---------------------------------------------------------------------------
class Sayac:
    """İşlem başına sayılar ve süreler (iş parçacığı güvenli). ad -> [sayı, saniye]."""

    def __init__(self):
        self._kilit = threading.Lock()
        self.kayit = {}

    def sifirla(self):
        with self._kilit:
            self.kayit = {}

    def ekle(self, ad: str, n: int = 1, sure: float = 0.0):
        with self._kilit:
            k = self.kayit.setdefault(ad, [0, 0.0])
            k[0] += n
            k[1] += sure

    def anlik(self) -> dict:
        with self._kilit:
            return {a: [n, round(s * 1000.0, 2)] for a, (n, s) in self.kayit.items()}


SAYAC = Sayac()
SARILAN, SARILAMAYAN = [], []


def _ana_mi() -> bool:
    return threading.current_thread() is threading.main_thread()


_YIGIN = threading.local()


def _yigin() -> list:
    """Ana iş parçacığında o an süren sarılı çağrılar: Kontrol hesabı en içtekine yazılır."""
    y = getattr(_YIGIN, "y", None)
    if y is None:
        y = _YIGIN.y = []
    return y


def _zamanla(ad: str, islev):
    @functools.wraps(islev)
    def sarili(*a, **k):
        yigin = _yigin()
        yigin.append(ad)
        t = time.perf_counter()
        try:
            return islev(*a, **k)
        finally:
            SAYAC.ekle(ad, 1, time.perf_counter() - t)
            yigin.pop()
    sarili.__pln_bench__ = islev
    return sarili


def _modul(ad: str):
    try:
        return importlib.import_module(f"{PAKET}.{ad}")
    except Exception:  # modül yoksa (iyileştirilmiş kodda taşınmış olabilir) ölçüm atlanır
        return None


def islevi_sar(modul_adi: str, islev_adi: str) -> bool:
    """Modül düzeyindeki işlevi süre sayacıyla sarar; adıyla içe aktaran öbür modüllerdeki başvurular da."""
    mod = _modul(modul_adi)
    asil = getattr(mod, islev_adi, None) if mod is not None else None
    if asil is None or not callable(asil):
        SARILAMAYAN.append(f"{modul_adi}.{islev_adi}")
        return False
    if getattr(asil, "__pln_bench__", None) is not None:
        return True
    sarili = _zamanla(islev_adi, asil)
    for m in list(sys.modules.values()):
        if m is None or not str(getattr(m, "__name__", "")).startswith(PAKET):
            continue
        for ad, deger in list(vars(m).items()):
            if deger is asil:
                setattr(m, ad, sarili)
    SARILAN.append(f"{modul_adi}.{islev_adi}")
    return True


def yontemi_sar(modul_adi: str, sinif_adi: str, yontem: str) -> bool:
    mod = _modul(modul_adi)
    sinif = getattr(mod, sinif_adi, None) if mod is not None else None
    asil = sinif.__dict__.get(yontem) if sinif is not None else None
    if asil is None or not callable(asil):
        SARILAMAYAN.append(f"{modul_adi}.{sinif_adi}.{yontem}")
        return False
    if getattr(asil, "__pln_bench__", None) is None:
        setattr(sinif, yontem, _zamanla(f"{sinif_adi}.{yontem}", asil))
        SARILAN.append(f"{modul_adi}.{sinif_adi}.{yontem}")
    return True


PROFIL_HEDEFLERI = (
    ("maptools.mpyy_road_tool", ("adalari_uret", "adalara_fonksiyon_ver", "_ucu_kapanan_cepler")),
    ("core.mpyy_road", ("yol_ekle", "dugumlerde_bol", "yol_agini_yerel_kur", "yol_agini_yeniden_kur",
                        "adalari_olustur", "_adalari_uydur", "_adalari_bagla", "uclari_bagla", "platform_uret",
                        "bos_uclar", "zincir_uyeleri", "kavsak_olculeri", "_yerel_pencere", "kavsak_yuvarla")),
    ("maptools.yol_agi_izleyici", ("yol_agini_guncelle", "_katmanlar", "ag_durumu")),
    ("core.nip_birlesik", ("lejant_daralt",)),
    ("core.plan_bilancosu", ("plan_bilancosu",)),
    ("core.kavsak_cozumu", ("dugum_bul", "dugumler", "kollar", "uygula", "cozumleri_dugumlere_tasi",
                            "cozumleri_oku", "tam_erisim_bolgeleri")),
    ("core.mpyy_road", ("tasima_hedefleri", "hedefleri_tasi")),
    ("core.plan_araclari", ("stil_uygula",)),
    ("core.ada_no", ("numarala",)),
)
YONTEM_HEDEFLERI = (
    ("maptools.mpyy_road_tool", "MpyyYolCizimAraci",
     ("_bitir", "_yaz", "_bildir", "_yollari_tazele", "_ciz", "_eslesme", "canvasMoveEvent")),
    ("maptools.yol_agi_izleyici", "YolAgiIzleyici", ("_calistir", "_yollari_say", "_yol_mu", "_degisti")),
    ("maptools.kavsak_tasi_tool", "KavsakTasimaAraci", ("uygula", "_yakin_akslar", "canvasMoveEvent")),
    ("maptools.kavsak_cozumu_tool", "KavsakCozumuAraci", ("_dugum", "canvasMoveEvent")),
)


def _istek_bayragi(ad: str):
    from qgis.core import Qgis, QgsFeatureRequest
    for kaynak in (getattr(Qgis, "FeatureRequestFlag", None), getattr(QgsFeatureRequest, "Flag", None),
                   QgsFeatureRequest):
        if kaynak is not None and hasattr(kaynak, ad):
            return getattr(kaynak, ad)
    return None


def _okuma_turu(args) -> tuple:
    """getFeatures çağrısı: (tam katman taraması mı, bütün nitelikler mi)."""
    from qgis.core import QgsFeatureRequest, QgsRectangle
    if not args:
        return True, True
    a = args[0]
    if isinstance(a, str):
        return True, True
    if isinstance(a, QgsRectangle):
        return False, True
    if isinstance(a, QgsFeatureRequest):
        tur = str(getattr(a.filterType(), "name", a.filterType())).lower()
        fid = "fid" in tur
        alan_suzgeci = False
        with contextlib.suppress(Exception):
            alan_suzgeci = "nofilter" not in str(getattr(a.spatialFilterType(), "name", a.spatialFilterType())).lower()
        if not alan_suzgeci:
            with contextlib.suppress(Exception):
                alan_suzgeci = not a.filterRect().isNull() and not a.filterRect().isEmpty()
        alt_kume = _istek_bayragi("SubsetOfAttributes")
        tum = True
        with contextlib.suppress(Exception):
            tum = not bool(a.flags() & alt_kume)
        return (not fid and not alan_suzgeci), tum
    return False, True  # fid listesi


def katman_yontemlerini_sar(sinif_ozelligi: str):
    """QgsVectorLayer: kayıt, düzenleme ve okuma çağrıları (Python'dan yapılanlar) sayılır."""
    from qgis.core import QgsVectorLayer

    def planin(katman):
        with contextlib.suppress(Exception):
            return katman.customProperty(sinif_ozelligi) or None
        return None

    for ad in ("commitChanges", "rollBack", "startEditing", "changeGeometry", "changeAttributeValue",
               "changeAttributeValues", "addFeature", "addFeatures", "deleteFeature", "deleteFeatures",
               "triggerRepaint", "moveVertex"):
        asil = getattr(QgsVectorLayer, ad, None)
        if asil is None or getattr(asil, "__pln_bench__", None) is not None:
            continue

        def sarili(self, *a, _asil=asil, _ad=ad, **k):
            sinif = planin(self)
            etiket = f"katman.{_ad}" + (f"[{sinif}]" if sinif else "")
            yigin = _yigin() if _ana_mi() else None
            if yigin is not None:
                yigin.append(etiket)
            t = time.perf_counter()
            try:
                return _asil(self, *a, **k)
            finally:
                SAYAC.ekle(etiket, 1, time.perf_counter() - t)
                if yigin is not None:
                    yigin.pop()
        sarili.__pln_bench__ = asil
        setattr(QgsVectorLayer, ad, sarili)
    asil = QgsVectorLayer.getFeatures
    if getattr(asil, "__pln_bench__", None) is None:
        def getFeatures(self, *a, **k):  # noqa: N802 - QGIS adı
            with contextlib.suppress(Exception):
                sinif = planin(self)
                if sinif:
                    tam, tum = _okuma_turu(a)
                    SAYAC.ekle(f"okuma[{sinif}]")
                    if tam:
                        SAYAC.ekle(f"okuma.tam[{sinif}]")
                    if tum:
                        SAYAC.ekle(f"okuma.tum_nitelik[{sinif}]")
                    if tam and tum:
                        SAYAC.ekle(f"okuma.tam+tum_nitelik[{sinif}]")
            return asil(self, *a, **k)
        getFeatures.__pln_bench__ = asil
        QgsVectorLayer.getFeatures = getFeatures


def kontrol_islevlerini_sar() -> list:
    """nip_checks'teki ifade işlevleri (kayıtlı QgsPyExpressionFunction'ların .function'ı) ve
    _source_geometry ana / çizim iş parçacığı ayrımıyla sayılır; _LayerIndex yeniden kurmaları da."""
    nc = _modul("core.nip_checks")
    sarilan = []
    if nc is None:
        return sarilan
    for ad in ("nip_cakisma", "nip_platform_orani", "nip_cakisma_tur", "nip_platform_orani_tur"):
        nesne = getattr(nc, ad, None)
        asil = getattr(nesne, "function", None)
        if asil is None or getattr(asil, "__pln_bench__", None) is not None:
            continue

        @functools.wraps(asil)
        def sarili(*a, _asil=asil, _ad=ad, **k):
            askida = False
            with contextlib.suppress(Exception):
                askida = bool(nc._ASKIDA[0])
            ek = "@askida" if askida else ("" if _ana_mi() else "@cizim")
            t = time.perf_counter()
            try:
                return _asil(*a, **k)
            finally:
                SAYAC.ekle(f"{_ad}{ek}", 1, time.perf_counter() - t)
        sarili.__pln_bench__ = asil
        nesne.function = sarili
        sarilan.append(ad)
    kaynak = getattr(nc, "_source_geometry", None)
    if callable(kaynak) and getattr(kaynak, "__pln_bench__", None) is None:
        @functools.wraps(kaynak)
        def _source_geometry(*a, **k):
            t = time.perf_counter()
            try:
                return kaynak(*a, **k)
            finally:
                SAYAC.ekle("_source_geometry" + ("" if _ana_mi() else "@cizim"), 1, time.perf_counter() - t)
        _source_geometry.__pln_bench__ = kaynak
        nc._source_geometry = _source_geometry
        sarilan.append("_source_geometry")
    dizin = getattr(nc, "_INDEX", None)
    asil_get = getattr(dizin, "get_typed", None)
    if asil_get is not None and getattr(asil_get, "__pln_bench__", None) is None:
        def get_typed(layer, attribute, *a, **k):
            yeniden = None
            with contextlib.suppress(Exception):
                giris = dizin._cache.get((layer.id(), attribute))
                yeniden = giris is None or giris[0] != (layer.isEditable(), attribute)
            t = time.perf_counter()
            try:
                return asil_get(layer, attribute, *a, **k)
            finally:
                dt = time.perf_counter() - t
                SAYAC.ekle("_LayerIndex.get_typed", 1, dt)
                if yeniden:
                    SAYAC.ekle("_LayerIndex.yeniden_kurma", 1, dt)
        get_typed.__pln_bench__ = asil_get
        dizin.get_typed = get_typed  # örnek özniteliği: get() de bunu çağırır
        sarilan.append("_LayerIndex.get_typed")
    return sarilan


def sayac_islevini_kaydet() -> bool:
    """Kontrol ifadesinin başına eklenen sayaç işlevi: NULL döner, ifadenin değerini değiştirmez."""
    from qgis.core import QgsExpression
    if QgsExpression.isFunctionName(SAYAC_ISLEVI):
        return True
    try:
        from qgis.core import qgsfunction
    except ImportError:
        return False

    def pln_bench_kontrol(sinif, feature, parent):
        if _ana_mi():
            SAYAC.ekle(f"Kontrol[{sinif}]")
            yigin = _yigin()
            SAYAC.ekle(f"Kontrol<-{yigin[-1] if yigin else '-'}")
        else:
            SAYAC.ekle(f"Kontrol[{sinif}]@cizim")
        return None
    try:
        f = qgsfunction(args="auto", group="PLN bench", usesgeometry=False, referenced_columns=[],
                        handlesnull=True, register=False)(pln_bench_kontrol)
        _SAYAC_ISLEVI_NESNESI.append(f)  # Python nesnesi yaşamalı: QGIS yalnız işaretçisini tutar
        return bool(QgsExpression.registerFunction(f)) or QgsExpression.isFunctionName(SAYAC_ISLEVI)
    except Exception:  # sayaç yoksa Kontrol yalnız nip_* işlevleriyle sayılır
        return False


_SAYAC_ISLEVI_NESNESI = []


def kontrol_sayacini_tak(katmanlar: dict) -> dict:
    """Katmanların "Kontrol" ifade alanını coalesce(pln_bench_kontrol('sınıf'), <ifade>) yapar."""
    from qgis.core import Qgis, QgsFields
    durum = {}
    for sinif, katman in katmanlar.items():
        i = katman.fields().indexFromName("Kontrol")
        if i < 0:
            durum[sinif] = "Kontrol alanı yok"
            continue
        koken = katman.fields().fieldOrigin(i)
        ifade_kokeni = [getattr(getattr(Qgis, "FieldOrigin", None), "Expression", None),
                        getattr(QgsFields, "OriginExpression", None)]
        if not any(koken == k for k in ifade_kokeni if k is not None):
            durum[sinif] = "Kontrol ifade alanı değil"
            continue
        ifade = katman.expressionField(i)
        if SAYAC_ISLEVI not in ifade:
            katman.updateExpressionField(i, f"coalesce({SAYAC_ISLEVI}('{sinif}'), {ifade})")
        durum[sinif] = "sayaçlı"
    return durum


# ---------------------------------------------------------------------------
# Nabız ve olay döngüsü
# ---------------------------------------------------------------------------
class Nabiz:
    """10 ms'lik QTimer: ana iş parçacığı meşgulken tikler gecikir; boşluklar donmayı ölçer."""

    def __init__(self):
        from qgis.PyQt.QtCore import Qt, QTimer
        self.tikler = []
        self.zamanlayici = QTimer()
        self.zamanlayici.setInterval(10)
        with contextlib.suppress(Exception):
            self.zamanlayici.setTimerType(Qt.TimerType.PreciseTimer)
        self.zamanlayici.timeout.connect(self._tik)
        self.zamanlayici.start()

    def _tik(self):
        self.tikler.append(time.perf_counter())
        if len(self.tikler) > 5000000:  # ~14 saat: uzun pencerelerin tikleri silinmesin
            del self.tikler[:2500000]

    def bosluklar(self, bas: float, son: float) -> list:
        """[bas, son] aralığındaki tikler arası boşluklar (s); bas'ı kapsayan boşluk dahil."""
        t = self.tikler
        i = max(0, bisect_right(t, bas) - 1)
        j = bisect_left(t, son)
        parca = t[i:j + 1]
        out = [b - a for a, b in zip(parca, parca[1:])]
        if parca and parca[-1] < son:
            out.append(son - parca[-1])
        return out


NABIZ = None


def pompala(sn: float):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    dongu = QEventLoop()
    QTimer.singleShot(max(1, int(sn * 1000)), dongu.quit)
    dongu.exec()


def bekle_kosul(kosul, en_cok: float, adim: float = 0.05) -> bool:
    son = time.perf_counter() + en_cok
    while time.perf_counter() < son:
        if kosul():
            return True
        pompala(adim)
    return kosul()


def dinlen(tuval=None, en_az: float = 2.5, sessiz: float = 1.0, esik: float = 0.05, en_cok: float = 900.0) -> float:
    """Olay döngüsü en az ``en_az`` s döner; sonra son ``sessiz`` s içinde ``esik``'ten uzun boşluk kalmayana
    ve tuval çizmeyi bitirene dek (en çok ``en_cok`` s). Dönüş: bekleme süresi (s)."""
    t0 = time.perf_counter()
    pompala(en_az)
    while time.perf_counter() - t0 < en_cok:
        simdi = time.perf_counter()
        bos = NABIZ.bosluklar(simdi - sessiz, simdi) if NABIZ is not None else []
        cizimde = False
        with contextlib.suppress(Exception):
            cizimde = tuval is not None and tuval.isDrawing()
        if not cizimde and (not bos or max(bos) < esik):
            break
        pompala(0.2)
    return time.perf_counter() - t0


# ---------------------------------------------------------------------------
# QGIS benzeri pencere: tuval, katman ağacı, eklenti paneli
# ---------------------------------------------------------------------------
class _MesajCubugu:
    def __init__(self):
        self.mesajlar = []

    def pushMessage(self, *a, **_k):  # noqa: N802
        self.mesajlar.append(" | ".join(str(x) for x in a)[:300])

    pushInfo = pushWarning = pushCritical = pushSuccess = pushMessage


class _Iface:
    def __init__(self, pencere, tuval, agac):
        self._pencere, self._tuval, self._agac, self._cubuk, self._etkin = pencere, tuval, agac, _MesajCubugu(), None

    def mainWindow(self):  # noqa: N802
        return self._pencere

    def mapCanvas(self):  # noqa: N802
        return self._tuval

    def messageBar(self):  # noqa: N802
        return self._cubuk

    def layerTreeView(self):  # noqa: N802
        return self._agac

    def activeLayer(self):  # noqa: N802
        return self._etkin

    def setActiveLayer(self, katman):  # noqa: N802
        self._etkin = katman
        return True

    def addDockWidget(self, alan, panel):  # noqa: N802
        self._pencere.addDockWidget(alan, panel)

    def removeDockWidget(self, panel):  # noqa: N802
        self._pencere.removeDockWidget(panel)

    def __getattr__(self, ad):
        return lambda *a, **k: None  # menü, araç çubuğu ve öbür iface çağrıları etkisiz


class Duzen:
    """1600x900 ana pencere: ortada tuval, solda katman ağacı (lejant), sağda eklenti paneli."""

    def __init__(self, eplan_font: str | None):
        from qgis.core import QgsLayerTreeModel, QgsProject
        from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtGui import QColor
        from qgis.PyQt.QtWidgets import QDockWidget, QMainWindow
        self.pencere = QMainWindow()
        self.pencere.resize(1600, 900)
        self.tuval = QgsMapCanvas(self.pencere)
        self.pencere.setCentralWidget(self.tuval)
        self.tuval.setCanvasColor(QColor(255, 255, 255))
        for ayar, deger in (("setParallelRenderingEnabled", True), ("setCachingEnabled", True),
                            ("setPreviewJobsEnabled", True), ("enableAntiAliasing", True)):
            with contextlib.suppress(Exception):
                getattr(self.tuval, ayar)(deger)
        with contextlib.suppress(Exception):
            from qgis.core import Qgis
            self.tuval.setMapSettingsFlags(self.tuval.mapSettings().flags() | Qgis.MapSettingsFlag.DrawLabeling)
        kok = QgsProject.instance().layerTreeRoot()
        self.model = QgsLayerTreeModel(kok)
        for bayrak in ("AllowNodeReorder", "AllowNodeRename", "AllowNodeChangeVisibility", "ShowLegendAsTree",
                       "UseEmbeddedWidgets", "UseTextFormatting"):
            with contextlib.suppress(Exception):
                self.model.setFlag(getattr(QgsLayerTreeModel.Flag, bayrak), True)
        self.agac = QgsLayerTreeView()
        self.agac.setModel(self.model)
        panel = QDockWidget("Katmanlar", self.pencere)
        panel.setWidget(self.agac)
        self.pencere.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, panel)
        self.kopru = QgsLayerTreeMapCanvasBridge(kok, self.tuval)
        self.pencere.show()
        self.iface = _Iface(self.pencere, self.tuval, self.agac)
        import qgis.utils
        qgis.utils.iface = self.iface  # lejant_daralt katman ağacını tazeler
        self.eplan_font = None
        if eplan_font:
            qgis.utils.plugin_paths.append(eplan_font)  # yalnız MPYY Studio yazı tiplerinin bulunması için
            self.eplan_font = eplan_font
        self.eklenti = self.dock = None
        self.izleyici = None
        self.izleyici_kaynagi = "yok"
        self.uyarilar = []
        self.cizimler = []  # (başladı, bitti)
        self.tuval.renderStarting.connect(lambda: self.cizimler.append([time.perf_counter(), None]))
        self.tuval.mapCanvasRefreshed.connect(self._cizim_bitti)

    def _cizim_bitti(self):
        if self.cizimler and self.cizimler[-1][1] is None:
            self.cizimler[-1][1] = time.perf_counter()
        else:
            self.cizimler.append([None, time.perf_counter()])

    def eklentiyi_ac(self, panel: bool = True):
        """Eklenti ve paneli dock'un kurduğu gibi: canlı izleyici açık. Olmazsa izleyici elle kurulur."""
        if panel:
            try:
                modul = importlib.import_module(PAKET)
                self.eklenti = modul.classFactory(self.iface)
                self.eklenti.initGui()
                self.eklenti.open_dock()
                self.dock = self.eklenti.dock
                pompala(0.3)
                self.izleyici = getattr(self.dock, "_yol_izleyici", None)
                self.izleyici_kaynagi = "dock" if self.izleyici is not None else "yok"
            except Exception as exc:  # panel kurulamadıysa izleyici ve bilanço elle
                self.uyarilar.append(f"eklenti paneli açılamadı: {type(exc).__name__}: {exc}")
                traceback.print_exc(limit=4)
        if self.izleyici is None:
            nc = _modul("core.nip_checks")
            if nc is not None and hasattr(nc, "register_functions"):
                nc.register_functions()
            iz = _modul("maptools.yol_agi_izleyici")
            self.izleyici = iz.YolAgiIzleyici()
            self.izleyici.etkin(True)
            self.izleyici_kaynagi = "elle"
        self.guncelleme = []  # canlı izleyicinin kurma bitişleri (zaman, sonuç)
        self.izleyici.guncellendi.connect(lambda s: self.guncelleme.append((time.perf_counter(), "tamam")))
        self.izleyici.hata.connect(lambda m: self.guncelleme.append((time.perf_counter(), f"hata: {m}")))

    def hesapla(self) -> str:
        """Plan Çiz > bilanço "Hesapla" bir kez: sonrasında kayıtlar bilançoyu 1 s sonra yeniden hesaplatır."""
        if self.dock is not None and hasattr(self.dock, "_on_bilanco"):
            with contextlib.suppress(Exception):
                self.dock._on_bilanco()
                return "dock" if hasattr(self.dock, "_bilanco_zamanlayici") else "dock (izleme yok)"
        from qgis.PyQt.QtCore import QTimer
        pb = _modul("core.plan_bilancosu")
        if pb is None:
            return "yok"
        if not hasattr(self, "_bilanco_zamanlayici"):
            self._bilanco_zamanlayici = QTimer()
            self._bilanco_zamanlayici.setSingleShot(True)
            self._bilanco_zamanlayici.setInterval(1000)
            self._bilanco_zamanlayici.timeout.connect(lambda: pb.plan_bilancosu())
        from qgis.core import QgsProject
        for katman in QgsProject.instance().mapLayers().values():
            with contextlib.suppress(Exception):
                if katman.customProperty(self.sinif_ozelligi):
                    katman.afterCommitChanges.connect(self._bilanco_zamanlayici.start)
        return "elle"

    def durum(self, sinif_ozelligi) -> dict:
        nb = _modul("core.nip_birlesik")
        iz = self.izleyici
        izleniyor = bool(getattr(iz, "_acik", False)) and getattr(iz, "_katman", None) is not None
        lejant = sorted(getattr(nb, "_LEJANT_ZAMANLAYICI", {}).keys()) if nb is not None else []
        from qgis.core import QgsProject
        plan = [k.id() for k in QgsProject.instance().mapLayers().values()
                if getattr(k, "customProperty", None) and k.customProperty(sinif_ozelligi)]
        return {"izleyici": self.izleyici_kaynagi, "izleyici_bagli": izleniyor,
                "lejant_izleme": sum(1 for lid in plan if lid in lejant), "plan_katmani": len(plan),
                "bilanco_izleme": bool(self.dock is not None and hasattr(self.dock, "_bilanco_zamanlayici"))
                or hasattr(self, "_bilanco_zamanlayici")}


# ---------------------------------------------------------------------------
# Plan önbelleği
# ---------------------------------------------------------------------------
def _uretec():
    return importlib.import_module(f"{PAKET}.tests._bench_plan_uret")


def plan_hazirla(ha: float, tohum: int, onbellek: Path, gunluk) -> tuple:
    """Önbellekteki planın yolu ve bilgisi; yoksa ayrı süreçte üretilir."""
    u = _uretec()
    onbellek.mkdir(parents=True, exist_ok=True)
    ad = f"plan_{ha:g}ha_t{tohum}_u{u.URETEC_SURUMU}"
    yol = onbellek / f"{ad}.gpkg"
    bilgi = onbellek / f"{ad}.gpkg.json"
    kilit = onbellek / f"{ad}.kilit"
    t0 = time.perf_counter()
    while not (yol.exists() and bilgi.exists()):
        try:
            fd = os.open(str(kilit), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if time.time() - kilit.stat().st_mtime > 4 * 3600:
                kilit.unlink(missing_ok=True)  # yarıda kalmış üretim
                continue
            if time.perf_counter() - t0 > 4 * 3600:
                raise RuntimeError(f"{kilit} kilidi çözülmedi")
            time.sleep(5)
            continue
        os.close(fd)
        try:
            gecici = onbellek / f"_uretim_{os.getpid()}_{ad}.gpkg"
            for f in onbellek.glob(f"_uretim_{os.getpid()}_{ad}.gpkg*"):
                f.unlink(missing_ok=True)
            gunluk(f"[önbellek] {ad} yok, üretiliyor (ayrı süreç) ...")
            ortam = dict(os.environ)
            ortam["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-bench-uretec-")
            ts = time.perf_counter()
            ortam["PYTHONIOENCODING"] = "utf-8"
            surec = subprocess.Popen([sys.executable, "-u", "-m", f"{PAKET}.tests._bench_plan_uret", "--ha",  # nosec B603
                                      f"{ha:g}", "--cikti", str(gecici), "--tohum", str(tohum)],
                                     cwd=str(PLUGIN_DIR.parent), env=ortam, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="backslashreplace")
            son_satirlar = []
            for satir in surec.stdout:
                satir = satir.rstrip()
                son_satirlar = (son_satirlar + [satir])[-40:]
                if satir.startswith("  [") or satir.startswith("    "):
                    gunluk(satir)
            surec.wait()
            if surec.returncode != 0 or not gecici.exists():
                raise RuntimeError(f"plan üretilemedi ({surec.returncode}): " + " | ".join(son_satirlar[-12:]))
            u.wal_kapat(str(gecici))
            meta = json.loads(Path(str(gecici) + ".json").read_text(encoding="utf-8"))
            meta["uretim_suresi_s"] = round(time.perf_counter() - ts, 1)
            for son in ("-wal", "-shm"):
                Path(str(gecici) + son).unlink(missing_ok=True)
            os.replace(gecici, yol)
            Path(str(gecici) + ".json").unlink(missing_ok=True)
            bilgi.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            gunluk(f"[önbellek] {ad} üretildi: {meta.get('uretim_suresi_s')} s")
        finally:
            kilit.unlink(missing_ok=True)
    return yol, json.loads(bilgi.read_text(encoding="utf-8"))


def _kopyala(kaynak: Path, hedef_klasor: Path) -> Path:
    hedef_klasor.mkdir(parents=True, exist_ok=True)
    hedef = hedef_klasor / kaynak.name
    for son in ("", "-wal", "-shm"):
        k = Path(str(kaynak) + son)
        if k.exists():
            shutil.copy2(k, Path(str(hedef) + son))
    return hedef


# ---------------------------------------------------------------------------
# Plan üzerinde yer bulma (belirlenimci)
# ---------------------------------------------------------------------------
def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _istek(katman, adlar):
    from qgis.core import QgsFeatureRequest
    adlar = [a for a in adlar if katman.fields().indexOf(a) >= 0]
    return QgsFeatureRequest().setSubsetOfAttributes(adlar, katman.fields())


def _anahtar(p) -> tuple:
    return (round(p.x(), 2), round(p.y(), 2))


def _tek_parca(g):
    """Tek parçalı geometri (çok parçalı türde tek parça da olur); birden çok parça varsa None."""
    from qgis.core import QgsGeometry
    if g is None or g.isEmpty():
        return None
    if not g.isMultipart():
        return g
    parcalar = g.asGeometryCollection()
    return QgsGeometry(parcalar[0]) if len(parcalar) == 1 else None


def _kesisim_noktalari(g) -> list:
    """Kesişim sonucundaki noktalar (çizgi örtüşmesi yok sayılır)."""
    from qgis.core import QgsPointXY, QgsWkbTypes
    if g is None or g.isEmpty() or g.type() != QgsWkbTypes.GeometryType.PointGeometry:
        return []
    return [QgsPointXY(v) for v in g.vertices()]


class Plan:
    """Yüklü planın katmanları ve işlem yerleri; her işlem öncekilerden uzak bir yer seçer."""

    def __init__(self, sinif_ozelligi):
        from qgis.core import QgsGeometry, QgsProject, QgsVectorLayer
        self.project = QgsProject.instance()
        self.katman = {}
        for k in self.project.mapLayers().values():
            if isinstance(k, QgsVectorLayer) and k.customProperty(sinif_ozelligi):
                self.katman[str(k.customProperty(sinif_ozelligi))] = k
        self.alan, self.cizgi = self.katman["alan"], self.katman["cizgi"]
        sinirlar = [f.geometry() for f in self.alan.getFeatures(_istek(self.alan, ["mpyy_tur"]))
                    if f["mpyy_tur"] == "PlanSiniri" and f.hasGeometry()]
        self.sinir = QgsGeometry.unaryUnion(sinirlar) if sinirlar else None
        kutu = self.sinir.boundingBox() if self.sinir is not None else self.alan.extent()
        self.merkez = kutu.center()
        # Küçük planda (duman ölçümü) sınırdan pay ve işlemler arası uzaklık orantılı küçülür.
        self.olcek = max(0.2, min(1.0, min(kutu.width(), kutu.height()) / 1000.0))
        self._ic = {}
        self.kullanilan = []

    def uygun(self, p, aralik: float = 90.0) -> bool:
        return all(p.distance(q) >= aralik * self.olcek for q in self.kullanilan)

    def ic(self, p, pay: float) -> bool:
        from qgis.core import QgsGeometry
        if self.sinir is None:
            return True
        if pay not in self._ic:
            self._ic[pay] = self.sinir.buffer(-pay * self.olcek, 4)
        return self._ic[pay].contains(QgsGeometry.fromPointXY(p))

    def adalar(self, fonksiyonlu: bool = True) -> list:
        """[(fid, geometri, tür)] işlev görmüş (ya da her) ada; merkeze yakınlık sırasıyla."""
        from qgis.core import QgsGeometry
        mozaik = set()
        with contextlib.suppress(Exception):
            from importlib import import_module
            mozaik = set(import_module(f"{PAKET}.core.mpyy_turleri").MOSAIC_TYPES)
        out = []
        for f in self.alan.getFeatures(_istek(self.alan, ["mpyy_tur", "KavsakTuru", "fonksiyon"])):
            if not f.hasGeometry():
                continue
            tur = None if _bos(f["mpyy_tur"]) else str(f["mpyy_tur"])
            kavsak = self.alan.fields().indexOf("KavsakTuru") >= 0 and not _bos(f["KavsakTuru"])
            if kavsak or tur == "DigerYolNesneleri" or (tur is not None and tur not in mozaik):
                continue
            if fonksiyonlu and tur is None:
                continue
            out.append((f.id(), QgsGeometry(f.geometry()), tur))
        return sorted(out, key=lambda t: (t[1].centroid().asPoint().distance(self.merkez), t[0]))

    def akslar(self) -> list:
        """[(fid, geometri, YolTip)] Yolorta."""
        from qgis.core import QgsGeometry
        out = []
        for f in self.cizgi.getFeatures(_istek(self.cizgi, ["mpyy_tur", "YolTip"])):
            if f.hasGeometry() and f["mpyy_tur"] == "Yolorta":
                out.append((f.id(), QgsGeometry(f.geometry()), None if _bos(f["YolTip"]) else str(f["YolTip"])))
        return out

    @staticmethod
    def _uclar(g) -> list:
        pl = g.asPolyline() if not g.isMultipart() else [p for parca in g.asMultiPolyline() for p in parca]
        return [pl[0], pl[-1]] if len(pl) >= 2 else []

    def dugumler(self) -> dict:
        """Aks uçları: anahtar -> (nokta, [(fid, baş mı)]). Aks parçaları düğümden düğümedir."""
        out = {}
        for fid, g, _tip in self.akslar():
            for bas, p in zip((True, False), self._uclar(g)):
                out.setdefault(_anahtar(p), (p, []))[1].append((fid, bas))
        return out

    def cozum_noktalari(self) -> list:
        out = []
        with contextlib.suppress(Exception):
            kc = _modul("core.kavsak_cozumu")
            katman = kc.cozum_katmani(self.project)
            if katman is not None:
                out = [f.geometry().asPoint() for f in katman.getFeatures() if f.hasGeometry()]
        return out

    def kavsak(self, kol: tuple = (4, 3), pay: float = 100.0):
        """Merkeze en yakın, çözümsüz, yerel yollu kavşak düğümü: (nokta, [(fid, baş mı)])."""
        cozum = self.cozum_noktalari()
        tipler = {fid: tip for fid, _g, tip in self.akslar()}
        adaylar = []
        for p, kollar in self.dugumler().values():
            if len(kollar) not in kol or not self.ic(p, pay) or not self.uygun(p):
                continue
            if any(p.distance(c) < 70.0 for c in cozum):
                continue
            if any(tipler.get(fid) == "1DereceYol" for fid, _b in kollar):
                continue
            adaylar.append((kol.index(len(kollar)), p.distance(self.merkez), p, kollar))
        if not adaylar:
            return None
        _s, _u, p, kollar = min(adaylar, key=lambda t: (t[0], t[1]))
        return p, kollar


# ---------------------------------------------------------------------------
# Fare ve klavye olayları
# ---------------------------------------------------------------------------
def _piksel(tuval, p):
    from qgis.PyQt.QtCore import QPoint
    q = tuval.getCoordinateTransform().transform(p)
    return QPoint(int(round(q.x())), int(round(q.y())))


def _fare(tuval, tur: str, p, dugme: str = "yok"):
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, QPointF, Qt
    olay = {"bas": QEvent.Type.MouseButtonPress, "birak": QEvent.Type.MouseButtonRelease,
            "hareket": QEvent.Type.MouseMove}[tur]
    b = {"sol": Qt.MouseButton.LeftButton, "sag": Qt.MouseButton.RightButton, "yok": Qt.MouseButton.NoButton}[dugme]
    tuslar = b if tur == "bas" or (tur == "hareket" and dugme != "yok") else Qt.MouseButton.NoButton
    konum = _piksel(tuval, p)
    try:
        return QgsMapMouseEvent(tuval, olay, konum, b, tuslar, Qt.KeyboardModifier.NoModifier)
    except TypeError:
        return QgsMapMouseEvent(tuval, olay, QPointF(konum), b, tuslar, Qt.KeyboardModifier.NoModifier)


def _tus(arac, tus):
    from qgis.PyQt.QtCore import QEvent, Qt
    from qgis.PyQt.QtGui import QKeyEvent
    arac.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, tus, Qt.KeyboardModifier.NoModifier))


def _ara_noktalar(a, b, n: int) -> list:
    from qgis.core import QgsPointXY
    return [QgsPointXY(a.x() + (b.x() - a.x()) * i / n, a.y() + (b.y() - a.y()) * i / n) for i in range(1, n + 1)]


# ---------------------------------------------------------------------------
# Ölçüm çerçevesi
# ---------------------------------------------------------------------------
class Atla(Exception):
    """İşlem bu planda yapılamadı (uygun yer yok, araç yok)."""


class Olcum:
    def __init__(self, duzen: Duzen, plan: Plan, ayar):
        self.duzen, self.plan, self.ayar = duzen, plan, ayar
        self.tuval = duzen.tuval
        self.iface = duzen.iface

    def odakla(self, p):
        """Tuvali noktaya getirir (ölçek korunur), çizim ve ertelenen işler biter (ölçülmez)."""
        if p is not None:
            self.tuval.setCenter(p)
            if abs(self.tuval.scale() - self.ayar.olcek) > 1.0:
                self.tuval.zoomScale(self.ayar.olcek)
            self.tuval.refresh()
        return dinlen(self.tuval, en_az=0.3, sessiz=self.ayar.sessiz, en_cok=self.ayar.en_cok_bekle)

    def calistir(self, ad: str, islem, tamam=None) -> dict:
        """``islem()`` eşzamanlı kısmı yapar ve ayrıntı sözlüğü döndürür. ``tamam()`` verilirse sonucun
        hazır olduğu an (izleyicinin kurma bitişi) odur. Sonra olay döngüsü sakinleşene dek beklenir."""
        pompala(0.25)
        SAYAC.sifirla()
        cizim_once = len(self.duzen.cizimler)
        t0 = time.perf_counter()
        hata = None
        ayrinti = {}
        try:
            ayrinti = islem() or {}
        except Atla:
            raise
        except Exception as exc:  # işlem hatası raporlanır, ölçüm sürer
            hata = f"{type(exc).__name__}: {exc}"
            traceback.print_exc(limit=6)
        t1 = time.perf_counter()
        senkron = SAYAC.anlik()  # işlemin kendisi (ertelenen işler: lejant, izleyici, bilanço, çizim hariç)
        t_hazir = t1
        if tamam is not None and hata is None:
            # İzleyici ~0,4 s sonra başlar; kurma uzun sürse de tek olay döngüsü dönüşünde biter.
            if not bekle_kosul(lambda: tamam() is not None, 120.0):
                ayrinti["izleyici_calismadi"] = True
            t_hazir = tamam() or time.perf_counter()
            if isinstance(ayrinti, dict) and callable(ayrinti.get("_sonra")):
                ts = time.perf_counter()
                with contextlib.suppress(Exception):
                    ayrinti.update(ayrinti.pop("_sonra")() or {})
                ayrinti["sonraki_adim_ms"] = round((time.perf_counter() - ts) * 1000, 1)
        if isinstance(ayrinti, dict):
            ayrinti.pop("_sonra", None)
        bekleme = dinlen(self.tuval, en_az=self.ayar.bekle, sessiz=self.ayar.sessiz, en_cok=self.ayar.en_cok_bekle)
        t_son = time.perf_counter()
        bos = NABIZ.bosluklar(t0, t_son)
        sayaclar = SAYAC.anlik()
        cizimler = [c for c in self.duzen.cizimler[cizim_once:] if c[1] is not None]
        sonuc = {
            "islem": ad, "sure_ms": round((t_hazir - t0) * 1000, 1), "senkron_ms": round((t1 - t0) * 1000, 1),
            "max_donma_ms": round(max(bos) * 1000, 1) if bos else 0.0,
            "mesgul_ms": round(sum(b for b in bos if b > 0.015) * 1000, 1),
            "pencere_s": round(t_son - t0, 2), "bekleme_s": round(bekleme, 2),
            "tuval": {"cizim": len(cizimler),
                      "son_cizim_bitti_ms": round((max(c[1] for c in cizimler) - t0) * 1000, 1) if cizimler else None},
            "kontrol": _kontrol_ozeti(sayaclar), "kontrol_senkron": _kontrol_ozeti(senkron), "sayaclar": sayaclar,
            "sayaclar_senkron": senkron, "ayrinti": ayrinti, "hata": hata,
        }
        return sonuc


def _kontrol_ozeti(sayaclar: dict) -> dict:
    def topla(on_ek, son_ek=""):
        return sum(n for a, (n, _ms) in sayaclar.items() if a.startswith(on_ek) and a.endswith(son_ek))
    ana = sum(n for a, (n, _ms) in sayaclar.items() if a.startswith("Kontrol[") and not a.endswith("@cizim"))
    cizim = sum(n for a, (n, _ms) in sayaclar.items() if a.startswith("Kontrol[") and a.endswith("@cizim"))
    islev_ana = sum(n for a, (n, _ms) in sayaclar.items() if a.startswith("nip_") and "@" not in a)
    islev_ms = sum(ms for a, (n, ms) in sayaclar.items() if a.startswith("nip_") and "@" not in a)
    return {"ana": ana, "cizim": cizim,
            "alan_ana": sayaclar.get("Kontrol[alan]", [0])[0], "cizgi_ana": sayaclar.get("Kontrol[cizgi]", [0])[0],
            "nip_islev_ana": islev_ana, "nip_islev_ana_ms": round(islev_ms, 1),
            "nip_islev_cizim": topla("nip_", "@cizim"), "nip_islev_askida": topla("nip_", "@askida"),
            "layerindex_yeniden": sayaclar.get("_LayerIndex.yeniden_kurma", [0])[0],
            "layerindex_ms": sayaclar.get("_LayerIndex.get_typed", [0, 0.0])[1]}


# ---------------------------------------------------------------------------
# İşlemler
# ---------------------------------------------------------------------------
def _yol_araci(o: Olcum):
    """Etkin Yol Çiz aracı; yoksa açılır. Öğrenci aracı bir kez açıp art arda çizer: açılış (aksları okuma,
    yakalama kurulumu) ayrı ölçülür ("yol_araci"), çizim işlemleri açık aracı kullanır."""
    mr = _modul("maptools.mpyy_road_tool")
    arac = o.tuval.mapTool()
    if isinstance(arac, mr.MpyyYolCizimAraci) and getattr(arac, "rb_aks", None) is not None:
        return arac
    yp = _modul("core.mpyy_road")
    arac = mr.MpyyYolCizimAraci(o.iface, yp.YolProfili())
    o.tuval.setMapTool(arac)
    pompala(0.1)
    o.yol_araci_acilisi = getattr(o, "yol_araci_acilisi", 0) + 1
    return arac


def islem_yol_araci(o: Olcum) -> dict:
    """Yol Çiz aracını açma (activate: aksların okunması, yakalama kurulumu); araç açık kalır."""
    mr = _modul("maptools.mpyy_road_tool")
    yp = _modul("core.mpyy_road")
    eski = o.tuval.mapTool()
    if eski is not None:
        o.tuval.unsetMapTool(eski)
    o.odakla(o.plan.merkez)

    def ac():
        arac = mr.MpyyYolCizimAraci(o.iface, yp.YolProfili())
        o.tuval.setMapTool(arac)
        return {"etkin": getattr(arac, "rb_aks", None) is not None}
    return o.calistir("yol_araci", ac)


def _yakalama_hazir(o: Olcum, arac, p):
    """Araç yakalama dizinini (arka planda) kurana dek imleç başlangıç noktasında bekler (ölçülmez)."""
    def hazir():
        arac.canvasMoveEvent(_fare(o.tuval, "hareket", p))
        with contextlib.suppress(Exception):
            return arac._eslesme(_fare(o.tuval, "hareket", p)).isValid()
        return True
    return bekle_kosul(hazir, 10.0, 0.1)


def _cizgi_yolu(o: Olcum, noktalar, ad):
    """Yol Çiz: sol tıklarla noktalar, aralarda imleç hareketi; sağ tık ölçülen işlemdir."""
    arac = _yol_araci(o)
    o.odakla(noktalar[0])
    hazir = _yakalama_hazir(o, arac, noktalar[0])
    for i, p in enumerate(noktalar):
        if i:
            for q in _ara_noktalar(noktalar[i - 1], p, 6):
                arac.canvasMoveEvent(_fare(o.tuval, "hareket", q))
                pompala(0.01)
        arac.canvasPressEvent(_fare(o.tuval, "bas", p, "sol"))
        pompala(0.01)
    mesajlar = o.iface.messageBar().mesajlar
    once = len(mesajlar)

    def bitir():
        arac.canvasPressEvent(_fare(o.tuval, "bas", noktalar[-1], "sag"))
        return {"yakalama_hazir": hazir, "mesaj": mesajlar[once:][-2:]}
    return o.calistir(ad, bitir)  # araç açık kalır (öğrenci sıradaki yolu çizer)


def islem_yol_bol(o: Olcum) -> dict:
    """Merkeze yakın, işlev görmüş bir adayı uzun kenarına dik ortadan bölen yol (iki ucu yol aksında)."""
    from qgis.core import QgsGeometry, QgsPointXY
    p = o.plan
    akslar = p.akslar()
    for fid, ada, _tur in p.adalar():
        ada = _tek_parca(ada)
        if ada is None:
            continue
        c = ada.centroid().asPoint()
        if ada.area() < 5000.0 * p.olcek or not ada.contains(QgsGeometry.fromPointXY(c)) or not p.ic(c, 150.0) \
                or not p.uygun(c):
            continue
        kutu = ada.orientedMinimumBoundingBox()[0].asPolygon()[0]
        kenar = max(((kutu[i], kutu[i + 1]) for i in range(4)), key=lambda k: k[0].distance(k[1]))
        ux, uy = kenar[1].x() - kenar[0].x(), kenar[1].y() - kenar[0].y()
        n = math.hypot(ux, uy)
        vx, vy = -uy / n, ux / n
        cizgi = QgsGeometry.fromPolylineXY([QgsPointXY(c.x() - vx * 300, c.y() - vy * 300),
                                            QgsPointXY(c.x() + vx * 300, c.y() + vy * 300)])
        art, eks = [], []
        for _f, g, _t in akslar:
            if not g.boundingBox().intersects(cizgi.boundingBox()):
                continue
            for q in _kesisim_noktalari(g.intersection(cizgi)):
                s = (q.x() - c.x()) * vx + (q.y() - c.y()) * vy
                (art if s > 0 else eks).append((abs(s), QgsPointXY(q)))
        if not art or not eks:
            continue
        a, b = min(eks, key=lambda t: t[0])[1], min(art, key=lambda t: t[0])[1]
        yol = QgsGeometry.fromPolylineXY([a, b])
        if yol.length() > 260.0 or ada.intersection(yol).length() < 0.6 * yol.length():
            continue
        p.kullanilan.append(c)
        s = _cizgi_yolu(o, [a, b], "yol_bol")
        s["ayrinti"].update({"ada_fid": fid, "ada_m2": round(ada.area()), "yol_m": round(yol.length(), 1)})
        s["konum"] = [round(c.x(), 1), round(c.y(), 1)]
        return s
    raise Atla("bölünecek uygun ada yok")


def islem_yol_uzat(o: Olcum) -> dict:
    """Merkeze yakın bir çıkmaz yolu son parçası doğrultusunda 20 m (sığmazsa 12 m) uzatan yol."""
    from qgis.core import QgsGeometry, QgsPointXY
    p = o.plan
    geom = {fid: g for fid, g, _t in p.akslar()}
    adalar = [g for _f, g, _t in p.adalar(fonksiyonlu=False)]
    adaylar = []
    for uc, kollar in p.dugumler().values():
        if len(kollar) != 1 or not p.ic(uc, 60.0) or not p.uygun(uc):
            continue
        adaylar.append((uc.distance(p.merkez), uc, kollar[0]))
    for _u, uc, (fid, bas) in sorted(adaylar, key=lambda t: t[0]):
        pl = geom[fid].asPolyline() if not geom[fid].isMultipart() else geom[fid].asMultiPolyline()[0]
        onceki = pl[1] if bas else pl[-2]
        dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
        n = math.hypot(dx, dy)
        if n <= 0:
            continue
        for boy in (20.0, 12.0):
            yeni = QgsPointXY(uc.x() + dx / n * boy, uc.y() + dy / n * boy)
            ileri = QgsGeometry.fromPointXY(QgsPointXY(uc.x() + dx / n * (boy + 10.0), uc.y() + dy / n * (boy + 10.0)))
            if any(a.contains(ileri) for a in adalar):
                p.kullanilan.append(uc)
                s = _cizgi_yolu(o, [QgsPointXY(uc), yeni], "yol_uzat")
                s["ayrinti"].update({"aks_fid": fid, "uzanti_m": boy})
                s["konum"] = [round(uc.x(), 1), round(uc.y(), 1)]
                return s
    raise Atla("uzatılacak çıkmaz yol yok")


def _izleyici_tamam(o: Olcum, once: int):
    def tamam():
        g = o.duzen.guncelleme[once:]
        return g[0][0] if g else None
    return tamam


def _kaydet(katman) -> dict:
    t = time.perf_counter()
    ok = katman.commitChanges()
    return {"kaydet_ms": round((time.perf_counter() - t) * 1000, 1), "kaydedildi": bool(ok)}


def islem_dugum_izle(o: Olcum) -> dict:
    """Köşe aracı (topolojik düzenleme): kavşak düğümündeki bütün aks uçları 6,4 m kayar; canlı izleyici
    ağı kurar; sonra katman kaydedilir."""
    from qgis.core import QgsPointXY
    p = o.plan
    bulunan = p.kavsak()
    if bulunan is None:
        raise Atla("uygun kavşak düğümü yok")
    n, kollar = bulunan
    p.kullanilan.append(n)
    yeni = QgsPointXY(n.x() + 6.0, n.y() + 4.0)
    geom = {fid: g for fid, g, _t in p.akslar()}
    katman = p.cizgi
    o.odakla(n)
    if not katman.isEditable():
        katman.startEditing()
    dinlen(o.tuval, en_az=0.3, sessiz=o.ayar.sessiz, en_cok=o.ayar.en_cok_bekle)
    once = len(o.duzen.guncelleme)

    def islem():
        katman.beginEditCommand("Köşe taşındı")
        for fid, bas in kollar:
            g = geom[fid]
            sayi = len(g.asPolyline()) if not g.isMultipart() else len(g.asMultiPolyline()[0])
            katman.moveVertex(yeni.x(), yeni.y(), fid, 0 if bas else sayi - 1)
        katman.endEditCommand()
        return {"kol": len(kollar), "_sonra": lambda: _kaydet(katman)}
    s = o.calistir("dugum_izle", islem, _izleyici_tamam(o, once))
    s["ayrinti"]["izleyici"] = [m for _t, m in o.duzen.guncelleme[once:]][:3]
    s["konum"] = [round(n.x(), 1), round(n.y(), 1)]
    return s


def islem_kavsak_tasi(o: Olcum) -> dict:
    """Kavşak / Aks Taşı aracı: düğüme bas, sürükle, 6,4 m ötede bırak."""
    from qgis.core import QgsPointXY
    kt = _modul("maptools.kavsak_tasi_tool")
    if kt is None or not hasattr(kt, "KavsakTasimaAraci"):
        raise Atla("Kavşak / Aks Taşı aracı yok")
    p = o.plan
    bulunan = p.kavsak()
    if bulunan is None:
        raise Atla("uygun kavşak düğümü yok")
    n, kollar = bulunan
    p.kullanilan.append(n)
    yeni = QgsPointXY(n.x() + 6.0, n.y() + 4.0)
    arac = kt.KavsakTasimaAraci(o.iface)
    o.tuval.setMapTool(arac)
    o.odakla(n)
    arac.canvasPressEvent(_fare(o.tuval, "bas", n, "sol"))
    for q in _ara_noktalar(n, yeni, 5):
        arac.canvasMoveEvent(_fare(o.tuval, "hareket", q, "sol"))
        pompala(0.01)

    def birak():
        arac.canvasReleaseEvent(_fare(o.tuval, "birak", yeni, "sol"))
        return {"kol": len(kollar)}
    try:
        s = o.calistir("kavsak_tasi", birak)
    finally:
        o.tuval.unsetMapTool(arac)
    s["konum"] = [round(n.x(), 1), round(n.y(), 1)]
    return s


def islem_enkesit(o: Olcum) -> dict:
    """Yerel bir aksın sağ kaldırımı 1 m genişler (öznitelik formu); canlı izleyici kurar; kaydedilir."""
    p = o.plan
    katman = p.cizgi
    i = katman.fields().indexOf("SagKaldirimGenisligi")
    if i < 0:
        raise Atla("SagKaldirimGenisligi alanı yok")
    cozum = p.cozum_noktalari()
    adaylar = []
    for fid, g, tip in p.akslar():
        c = g.interpolate(g.length() / 2).asPoint()
        if tip == "1DereceYol" or g.length() < 60.0 or not p.ic(c, 100.0) or not p.uygun(c):
            continue
        if any(c.distance(q) < 90.0 for q in cozum):
            continue
        adaylar.append((c.distance(p.merkez), fid, c))
    if not adaylar:
        raise Atla("uygun aks yok")
    _u, fid, c = min(adaylar)
    p.kullanilan.append(c)
    f = next(katman.getFeatures(_istek(katman, ["SagKaldirimGenisligi"]).setFilterFid(fid)))
    eski = f["SagKaldirimGenisligi"]
    yeni = (0.0 if _bos(eski) else float(eski)) + 1.0
    o.odakla(c)
    if not katman.isEditable():
        katman.startEditing()
    dinlen(o.tuval, en_az=0.3, sessiz=o.ayar.sessiz, en_cok=o.ayar.en_cok_bekle)
    once = len(o.duzen.guncelleme)

    def islem():
        katman.beginEditCommand("Öznitelik değişti")
        katman.changeAttributeValue(fid, i, yeni)
        katman.endEditCommand()
        return {"aks_fid": fid, "kaldirim": [None if _bos(eski) else float(eski), yeni],
                "_sonra": lambda: _kaydet(katman)}
    s = o.calistir("enkesit", islem, _izleyici_tamam(o, once))
    s["ayrinti"]["izleyici"] = [m for _t, m in o.duzen.guncelleme[once:]][:3]
    s["konum"] = [round(c.x(), 1), round(c.y(), 1)]
    return s


def islem_ada_kose(o: Olcum) -> dict:
    """İşlev görmüş bir adanın bir köşesi 0,8 m içeri taşınır (Köşe aracı, düzenleme tamponu); kaydedilir."""
    from qgis.core import QgsGeometry, QgsPointXY
    p = o.plan
    for fid, ada, _tur in p.adalar():
        ada = _tek_parca(ada)
        if ada is None:
            continue
        c = ada.centroid().asPoint()
        if not p.ic(c, 120.0) or not p.uygun(c):
            continue
        halka = ada.asPolygon()[0]
        if len(halka) < 5:
            continue
        k = max(range(len(halka) - 1), key=lambda j: halka[j].distance(c))  # en uç köşe (kavşak köşesi değil)
        q = halka[k]
        d = q.distance(c)
        yeni = QgsPointXY(q.x() + (c.x() - q.x()) / d * 0.8, q.y() + (c.y() - q.y()) / d * 0.8)
        aday = QgsGeometry(ada)
        aday.moveVertex(yeni.x(), yeni.y(), k)
        if not aday.isGeosValid():
            continue
        p.kullanilan.append(c)
        katman = p.alan
        o.odakla(c)
        if not katman.isEditable():
            katman.startEditing()
        dinlen(o.tuval, en_az=0.3, sessiz=o.ayar.sessiz, en_cok=o.ayar.en_cok_bekle)

        def islem():
            t = time.perf_counter()
            katman.beginEditCommand("Köşe taşındı")
            katman.moveVertex(yeni.x(), yeni.y(), fid, k)
            katman.endEditCommand()
            duzenleme = round((time.perf_counter() - t) * 1000, 1)
            return dict(_kaydet(katman), duzenleme_ms=duzenleme, ada_fid=fid)
        s = o.calistir("ada_kose", islem)
        s["konum"] = [round(c.x(), 1), round(c.y(), 1)]
        return s
    raise Atla("uygun ada yok")


def _fonksiyonlu_ada(o: Olcum, turler=("GelismeKonut", "MevcutKonut", "KentselCalisma")):
    p = o.plan
    for fid, ada, tur in p.adalar():
        c = ada.centroid().asPoint()
        if tur in turler and p.ic(c, 100.0) and p.uygun(c):
            p.kullanilan.append(c)
            return fid, c
    raise Atla("fonksiyon verilecek ada yok")


def islem_fonksiyon(o: Olcum) -> dict:
    """Seçili adaya "PARK VE YEŞİL ALAN" (Plan Çiz > Seçili adalara fonksiyon ver)."""
    mr = _modul("maptools.mpyy_road_tool")
    fid, c = _fonksiyonlu_ada(o)
    o.odakla(c)

    def islem():
        s = mr.adalara_fonksiyon_ver("PARK VE YEŞİL ALAN", o.plan.project, hedefler=[(o.plan.alan, [fid])])
        return {"ada_fid": fid, "ada": s.get("ada")}
    s = o.calistir("fonksiyon", islem)
    s["konum"] = [round(c.x(), 1), round(c.y(), 1)]
    return s


def islem_palet(o: Olcum) -> dict:
    """Hızlı palet: adaya "EĞİTİM ALANI" boyanır (önceki kullanımın kodları boşalır)."""
    pa = _modul("core.plan_araclari")
    if pa is None or not hasattr(pa, "stil_uygula") or not hasattr(pa, "fonksiyon_stili"):
        raise Atla("palet işlevleri yok")
    fid, c = _fonksiyonlu_ada(o)
    o.odakla(c)
    alan = o.plan.alan

    def islem():
        pa.stil_uygula(pa.fonksiyon_stili("EĞİTİM ALANI", alan), alan, fid)
        return {"ada_fid": fid}
    s = o.calistir("palet", islem)
    s["konum"] = [round(c.x(), 1), round(c.y(), 1)]
    return s


def islem_bilanco(o: Olcum) -> dict:
    pb = _modul("core.plan_bilancosu")

    def islem():
        b = pb.plan_bilancosu(o.plan.project)
        return {"konut_ada": len(getattr(b, "konut", []) or []), "yol_m2": round(getattr(b, "yol_m2", 0.0))}
    return o.calistir("bilanco", islem)


def _fare_olc(o: Olcum, ad: str, arac, noktalar, dugme="yok") -> dict:
    """Her hareket: canvasMoveEvent + olay döngüsü (lastik bant çizimi)."""
    sureler = []

    def islem():
        for q in noktalar:
            t = time.perf_counter()
            arac.canvasMoveEvent(_fare(o.tuval, "hareket", q, dugme))
            from qgis.PyQt.QtCore import QCoreApplication
            QCoreApplication.processEvents()
            sureler.append((time.perf_counter() - t) * 1000)
        return {}
    s = o.calistir(ad, islem)
    s["hareket_ms"] = [round(x, 2) for x in sureler]
    s["sure_ms"] = round(statistics.median(sureler), 2) if sureler else 0.0
    s["ayrinti"].update({"hareket": len(sureler), "medyan_ms": s["sure_ms"],
                         "en_cok_ms": round(max(sureler), 2) if sureler else 0.0,
                         "toplam_ms": round(sum(sureler), 1)})
    return s


def islem_fare_yol(o: Olcum) -> dict:
    """Yol Çiz: bir aksa tıklanmış (çizim sürüyor), imleç 30 adımda 90 m ötedeki adaya gider."""
    from qgis.core import QgsPointXY
    p = o.plan
    bulunan = p.kavsak(kol=(4, 3))
    if bulunan is None:
        raise Atla("başlangıç düğümü yok")
    n, _k = bulunan
    p.kullanilan.append(n)
    arac = _yol_araci(o)
    o.odakla(n)
    t = time.perf_counter()
    arac.canvasMoveEvent(_fare(o.tuval, "hareket", n))
    ilk = round((time.perf_counter() - t) * 1000, 1)
    hazir = _yakalama_hazir(o, arac, n)
    arac.canvasPressEvent(_fare(o.tuval, "bas", n, "sol"))
    hedef = QgsPointXY(n.x() + 63.6, n.y() + 63.6)
    try:
        s = _fare_olc(o, "fare_yol", arac, _ara_noktalar(n, hedef, 30))
    finally:
        with contextlib.suppress(Exception):
            from qgis.PyQt.QtCore import Qt
            _tus(arac, Qt.Key.Key_Escape)  # çizim iptal, araç açık kalır
    s["ayrinti"].update({"ilk_hareket_ms": ilk, "yakalama_hazir": hazir})
    s["konum"] = [round(n.x(), 1), round(n.y(), 1)]
    return s


def _cember(n, r: float, adim: int) -> list:
    from qgis.core import QgsPointXY
    return [QgsPointXY(n.x() + r * math.cos(2 * math.pi * i / adim), n.y() + r * math.sin(2 * math.pi * i / adim))
            for i in range(adim)]


def islem_fare_kavsak(o: Olcum) -> dict:
    """Kavşak çözümü aracı (dönel): imleç bir düğümün çevresinde 30 adım dolaşır (her harekette düğüm aranır)."""
    kt = _modul("maptools.kavsak_cozumu_tool")
    kc = _modul("core.kavsak_cozumu")
    if kt is None or kc is None:
        raise Atla("kavşak çözümü aracı yok")
    p = o.plan
    bulunan = p.kavsak()
    if bulunan is None:
        raise Atla("düğüm yok")
    n, _k = bulunan
    arac = kt.KavsakCozumuAraci(o.iface, kc.DONEL, {})
    o.tuval.setMapTool(arac)
    o.odakla(n)
    try:
        s = _fare_olc(o, "fare_kavsak", arac, _cember(n, 8.0, 30))
    finally:
        o.tuval.unsetMapTool(arac)
    s["konum"] = [round(n.x(), 1), round(n.y(), 1)]
    return s


def islem_fare_tasi(o: Olcum) -> dict:
    """Kavşak / Aks Taşı aracı: imleç bir düğümün çevresinde 30 adım dolaşır (tutamak aranır)."""
    kt = _modul("maptools.kavsak_tasi_tool")
    if kt is None or not hasattr(kt, "KavsakTasimaAraci"):
        raise Atla("Kavşak / Aks Taşı aracı yok")
    p = o.plan
    bulunan = p.kavsak()
    if bulunan is None:
        raise Atla("düğüm yok")
    n, _k = bulunan
    arac = kt.KavsakTasimaAraci(o.iface)
    o.tuval.setMapTool(arac)
    o.odakla(n)
    try:
        s = _fare_olc(o, "fare_tasi", arac, _cember(n, 6.0, 30))
    finally:
        o.tuval.unsetMapTool(arac)
    s["konum"] = [round(n.x(), 1), round(n.y(), 1)]
    return s


# ---------------------------------------------------------------------------
# Çizim (ekran dışı)
# ---------------------------------------------------------------------------
def _kavsak_turu_dogrudan(renderer):
    """Varsayım: alan stilinin kural süzgeçlerinde try(attribute(@feature, 'KavsakTuru')) yerine "KavsakTuru".
    Ürün kodu değişmez; yalnız '#!allattributes!#' olmadan çizimin ne süreceğini ölçmek içindir."""
    kopya = renderer.clone()
    degisen = 0
    with contextlib.suppress(Exception):
        for kural in kopya.rootRule().descendants():
            s = kural.filterExpression() or ""
            if "attribute(@feature, 'KavsakTuru')" in s:
                kural.setFilterExpression(s.replace("try(attribute(@feature, 'KavsakTuru'))", '"KavsakTuru"')
                                          .replace("attribute(@feature, 'KavsakTuru')", '"KavsakTuru"'))
                degisen += 1
    return kopya, degisen


def _kullanilan(katman) -> list:
    from qgis.core import QgsRenderContext
    with contextlib.suppress(Exception):
        return sorted(katman.renderer().usedAttributes(QgsRenderContext()))
    return []


def _ciz(ayarlar, katmanlar) -> dict:
    """Paralel çizim işi (etiketli), olay döngüsünde beklenir (waitForFinished GIL'i tutar, kilitlenir)."""
    from qgis.core import QgsMapRendererParallelJob
    from qgis.PyQt.QtCore import QEventLoop
    a = type(ayarlar)(ayarlar)
    a.setLayers(katmanlar)
    is_ = QgsMapRendererParallelJob(a)
    dongu = QEventLoop()
    is_.finished.connect(dongu.quit)
    SAYAC.sifirla()
    t = time.perf_counter()
    is_.start()
    if is_.isActive():
        dongu.exec()
    t1 = time.perf_counter()
    bos = NABIZ.bosluklar(t, t1)
    k = _kontrol_ozeti(SAYAC.anlik())
    return {"ms": round((t1 - t) * 1000, 1), "max_donma_ms": round(max(bos) * 1000, 1) if bos else 0.0,
            "kontrol_cizim": k["cizim"], "kontrol_ana": k["ana"]}


def islem_cizim(o: Olcum) -> dict:
    """1:5000'de düzenleme alanı ve tam görünüm, bütün katmanlar ve tek tek; varsayım çizimi; tuval yenileme."""
    from qgis.core import QgsMapSettings
    p = o.plan
    tuval = o.tuval
    o.odakla(p.merkez)
    taban = QgsMapSettings(tuval.mapSettings())
    gorunur = list(tuval.layers()) if hasattr(tuval, "layers") else list(taban.layers())
    tam = QgsMapSettings(taban)
    kapsam = p.sinir.boundingBox() if p.sinir is not None else p.alan.extent()
    kapsam.grow(40.0)
    tam.setExtent(kapsam)
    sonuc = {"bilgi": {}, "kapsam": {}}
    for sinif, k in p.katman.items():
        kul = _kullanilan(k)
        sonuc["bilgi"][sinif] = {"nesne": k.featureCount(), "kullanilan_nitelik": kul[:40],
                                 "tum_nitelik": TUM_NITELIKLER in kul,
                                 "kural": len(k.renderer().rootRule().descendants())
                                 if hasattr(k.renderer(), "rootRule") else None,
                                 "etiket": bool(k.labelsEnabled()),
                                 "hizli_cizim": bool(k.customProperty("pln3113/hizli_cizim"))}
    varsayim = None
    if TUM_NITELIKLER in _kullanilan(p.alan):
        kopya_r, degisen = _kavsak_turu_dogrudan(p.alan.renderer())
        if degisen:
            asil_k, varsayim = p.alan.clone(), p.alan.clone()
            varsayim.setRenderer(kopya_r)
            sonuc["bilgi"]["alan_varsayim"] = {"degisen_kural": degisen, "kullanilan_nitelik": _kullanilan(varsayim),
                                               "tum_nitelik": TUM_NITELIKLER in _kullanilan(varsayim)}
    for ad, ayar in (("1:5000", taban), ("tam", tam)):
        tekrar = []
        for _ in range(max(1, o.ayar.cizim_tekrar)):
            tekrar.append(_ciz(ayar, gorunur))
        kayit = {"hepsi": tekrar, "katman": {}}
        for k in gorunur:
            sinif = next((s for s, kk in p.katman.items() if kk is k), None)
            if sinif is None and k.name() not in ("Kavşak çözümleri",):
                continue
            kayit["katman"][sinif or k.name()] = _ciz(ayar, [k])
        if varsayim is not None:
            kayit["alan_asil_kopya"] = _ciz(ayar, [asil_k])
            kayit["alan_varsayim"] = _ciz(ayar, [varsayim])
        sonuc["kapsam"][ad] = kayit
    # Tuval yenileme: çizim önbelleği boşaltılır, tuvalin kendi (paralel, etiketli, önizlemeli) işi bütün
    # katmanları yeniden çizer (veri yeniden okunmaz; refreshAllLayers dataChanged ile lejantı da daraltırdı).
    tuval.setExtent(taban.extent())
    dinlen(tuval, en_az=0.3, sessiz=o.ayar.sessiz, en_cok=o.ayar.en_cok_bekle)

    def yenile():
        tuval.clearCache()
        tuval.refresh()
        return {}
    yeniden = o.calistir("cizim", yenile)
    yeniden["ayrinti"] = sonuc
    yeniden["sure_ms"] = statistics.median([c["ms"] for c in sonuc["kapsam"]["1:5000"]["hepsi"]])
    yeniden["tuval_yenileme_ms"] = yeniden["tuval"]["son_cizim_bitti_ms"]
    return yeniden


ISLEM_IS = {
    "yol_araci": islem_yol_araci, "yol_bol": islem_yol_bol, "yol_uzat": islem_yol_uzat, "dugum_izle": islem_dugum_izle,
    "kavsak_tasi": islem_kavsak_tasi, "enkesit": islem_enkesit, "ada_kose": islem_ada_kose,
    "fonksiyon": islem_fonksiyon, "palet": islem_palet, "cizim": islem_cizim, "fare_yol": islem_fare_yol,
    "fare_kavsak": islem_fare_kavsak, "fare_tasi": islem_fare_tasi, "bilanco": islem_bilanco,
}


# ---------------------------------------------------------------------------
# Plan yükleme ve bir büyüklüğün ölçümü
# ---------------------------------------------------------------------------
def plani_yukle(duzen: Duzen, gpkg: Path, ayar, sinif_ozelligi, gunluk) -> tuple:
    """Planın kopyası dock'un açtığı gibi yüklenir; Kontrol işlevleri askıdayken (yükleme hızlansın)."""
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    ws = _modul("core.nip_workspace")
    nc = _modul("core.nip_checks")
    proje = QgsProject.instance()
    t = time.perf_counter()
    askida = nc.kontrolleri_askiya_al() if (ayar.hizli_yukle and hasattr(nc, "kontrolleri_askiya_al")) \
        else contextlib.nullcontext()
    with askida:
        ws.load_nip_layers(str(gpkg), project=proje)
        plan = Plan(sinif_ozelligi)
        with contextlib.suppress(Exception):
            _modul("core.kavsak_cozumu").cozum_katmani(proje)  # ilk kurmada yüklenecek çözüm katmanı
        etiket = "yok"
        with contextlib.suppress(Exception):
            an = _modul("core.ada_no")
            if plan.alan.fields().indexOf(an.ADA_NO) >= 0:
                an.etiket_kur(plan.alan)  # öğrencinin projesinde ada numarası etiketi açık
                etiket = "ada no"
    yukleme = time.perf_counter() - t
    duzen.tuval.setDestinationCrs(plan.alan.crs())
    duzen.tuval.setExtent(plan.alan.extent())
    duzen.tuval.zoomScale(ayar.olcek)
    duzen.tuval.setCenter(plan.merkez)
    duzen.tuval.refresh()
    t2 = time.perf_counter()
    bekleme = dinlen(duzen.tuval, en_az=1.0, sessiz=ayar.sessiz, en_cok=ayar.en_cok_bekle)
    duzen.tuval.zoomScale(ayar.olcek)  # köprü ilk katmanda tam görünüme yakınlaştırmıştı
    duzen.tuval.setCenter(plan.merkez)
    bilanco = duzen.hesapla()
    dinlen(duzen.tuval, en_az=0.3, sessiz=ayar.sessiz, en_cok=ayar.en_cok_bekle)
    sayac = kontrol_sayacini_tak(plan.katman)
    dinlen(duzen.tuval, en_az=0.3, sessiz=ayar.sessiz, en_cok=ayar.en_cok_bekle)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return plan, {"yukleme_s": round(yukleme, 2), "ilk_cizim_ve_dinlenme_s": round(time.perf_counter() - t2, 2),
                  "ilk_bekleme_s": round(bekleme, 2), "bilanco_hesapla": bilanco, "kontrol_sayaci": sayac,
                  "etiket": etiket, "kontrol_askida_yuklendi": bool(ayar.hizli_yukle)}


def plani_kapat(duzen: Duzen):
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    yi = _modul("maptools.yol_agi_izleyici")
    ctx = yi.izleme_disi() if yi is not None and hasattr(yi, "izleme_disi") else contextlib.nullcontext()
    with ctx:
        for k in QgsProject.instance().mapLayers().values():
            with contextlib.suppress(Exception):
                if k.isEditable():
                    k.rollBack()
    QgsProject.instance().clear()
    pompala(0.3)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def buyuklugu_olc(duzen: Duzen, ha: float, ayar, sinif_ozelligi, gunluk, kaydet) -> dict:
    gpkg, meta = plan_hazirla(ha, ayar.tohum, ayar.onbellek, gunluk)
    calisma = Path(tempfile.mkdtemp(prefix=f"nip-bench-{ha:g}ha-"))
    kopya = _kopyala(gpkg, calisma)
    gunluk(f"[{ha:g} ha] plan: {meta.get('ha')} ha, {meta.get('aks')} aks, {meta.get('dugum')} kavşak düğümü, "
           f"{meta.get('ada')} ada ({meta.get('fonksiyonsuz_ada')} fonksiyonsuz), {meta.get('kavsak_adasi')} kavşak "
           f"adası, {meta.get('kavsak_cozumu')} kavşak çözümü, {meta.get('cikmaz_yol')} çıkmaz yol; "
           f"alan {meta.get('alan_nesne')} / çizgi {meta.get('cizgi_nesne')} nesne")
    plan, yukleme = plani_yukle(duzen, kopya, ayar, sinif_ozelligi, gunluk)
    durum = duzen.durum(sinif_ozelligi)
    gunluk(f"[{ha:g} ha] yüklendi {yukleme['yukleme_s']} s (+ ilk çizim/dinlenme {yukleme['ilk_cizim_ve_dinlenme_s']} s); "
           f"izleyici {durum['izleyici']} bağlı={durum['izleyici_bagli']}, lejant izleme "
           f"{durum['lejant_izleme']}/{durum['plan_katmani']}, bilanço izleme {durum['bilanco_izleme']}, "
           f"Kontrol sayacı {yukleme['kontrol_sayaci']}, tuval ölçeği 1:{duzen.tuval.scale():.0f}")
    kayit = {"ha": ha, "plan": meta, "yukleme": yukleme, "durum": durum, "olcumler": [], "atlanan": {}}
    kaydet(kayit)  # süren büyüklüğün ölçümleri de her işlemden sonra dosyaya yazılır
    olcum = Olcum(duzen, plan, ayar)
    tek = set()
    t_bas = time.perf_counter()
    for tur in range(ayar.tekrar):
        for ad in ayar.islemler:
            if ad in tek or ad in kayit["atlanan"]:
                continue
            if ayar.sure_siniri_dk and time.perf_counter() - t_bas > ayar.sure_siniri_dk * 60:
                kayit["atlanan"].setdefault(ad, f"süre sınırı ({ayar.sure_siniri_dk} dk) aşıldı")
                continue
            ts = time.perf_counter()
            if ayar.ayrintili:
                gunluk(f"[{ha:g} ha] {tur + 1}/{ayar.tekrar} {ad} başlıyor")
            try:
                s = ISLEM_IS[ad](o=olcum)
            except Atla as exc:
                kayit["atlanan"][ad] = str(exc)
                gunluk(f"[{ha:g} ha] {ad}: atlandı ({exc})")
                continue
            except Exception as exc:  # beklenmeyen hata: işlem atlanır, ölçüm sürer
                kayit["atlanan"][ad] = f"{type(exc).__name__}: {exc}"
                gunluk(f"[{ha:g} ha] {ad}: HATA {type(exc).__name__}: {exc}")
                traceback.print_exc(limit=6)
                continue
            s["tekrar"] = tur + 1
            s["ha"] = ha
            kayit["olcumler"].append(s)
            toplam = time.perf_counter() - ts
            if toplam > ayar.uzun_esik:
                tek.add(ad)
            k = s["kontrol"]
            gunluk(f"[{ha:g} ha] {tur + 1}/{ayar.tekrar} {ad:12s} süre {s['sure_ms']:>10.1f} ms  donma "
                   f"{s['max_donma_ms']:>9.1f} ms  meşgul {s['mesgul_ms']:>9.1f} ms  Kontrol ana {k['ana']} / çizim "
                   f"{k['cizim']}  (pencere {s['pencere_s']} s{', ' + s['hata'] if s.get('hata') else ''}"
                   f"{'; uzun: yinelenmeyecek' if ad in tek and tur + 1 < ayar.tekrar else ''})")
            kaydet()
        arac = duzen.tuval.mapTool()
        if arac is not None:
            duzen.tuval.unsetMapTool(arac)
            dinlen(duzen.tuval, en_az=0.3, sessiz=ayar.sessiz, en_cok=ayar.en_cok_bekle)
    kayit["yol_araci_acilisi"] = getattr(olcum, "yol_araci_acilisi", 0)
    kayit["durum_son"] = duzen.durum(sinif_ozelligi)
    plani_kapat(duzen)
    with contextlib.suppress(Exception):
        shutil.rmtree(calisma, ignore_errors=True)
    return kayit


# ---------------------------------------------------------------------------
# Özet tablo
# ---------------------------------------------------------------------------
def _medyan(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def ozet(kayitlar: list) -> list:
    satirlar = []
    for kayit in kayitlar:
        gruplar = {}
        for s in kayit["olcumler"]:
            gruplar.setdefault(s["islem"], []).append(s)
        for ad in ISLEMLER:
            ss = gruplar.get(ad)
            if not ss:
                if ad in kayit.get("atlanan", {}):
                    satirlar.append({"ha": kayit["ha"], "islem": ad, "n": 0, "atlandi": kayit["atlanan"][ad]})
                continue
            prof = {}
            for s in ss:
                for a, (n, ms) in s["sayaclar"].items():
                    prof.setdefault(a, []).append((n, ms))
            prof_med = {a: [_medyan([n for n, _m in v]), round(_medyan([m for _n, m in v]), 1)]
                        for a, v in prof.items() if len(v) >= max(1, len(ss) // 2)}
            satirlar.append({
                "ha": kayit["ha"], "islem": ad, "n": len(ss),
                "medyan_ms": round(_medyan([s["sure_ms"] for s in ss]), 1),
                "en_cok_ms": round(max(s["sure_ms"] for s in ss), 1),
                "donma_medyan_ms": round(_medyan([s["max_donma_ms"] for s in ss]), 1),
                "donma_en_cok_ms": round(max(s["max_donma_ms"] for s in ss), 1),
                "mesgul_medyan_ms": round(_medyan([s["mesgul_ms"] for s in ss]), 1),
                "kontrol_ana": _medyan([s["kontrol"]["ana"] for s in ss]),
                "kontrol_cizim": _medyan([s["kontrol"]["cizim"] for s in ss]),
                "layerindex_yeniden": _medyan([s["kontrol"]["layerindex_yeniden"] for s in ss]),
                "kayit": _medyan([sum(n for a, (n, _m) in s["sayaclar"].items() if a.startswith("katman.commitChanges["))
                                  for s in ss]),
                "gecici_kayit": _medyan([s["sayaclar"].get("katman.commitChanges", [0])[0] for s in ss]),
                "kontrol_ana_senkron": _medyan([s.get("kontrol_senkron", {}).get("ana") for s in ss]),
                "tam_okuma": _medyan([sum(n for a, (n, _m) in s["sayaclar"].items() if a.startswith("okuma.tam["))
                                      for s in ss]),
                "tum_nitelik_okuma": _medyan([sum(n for a, (n, _m) in s["sayaclar"].items()
                                                  if a.startswith("okuma.tum_nitelik[")) for s in ss]),
                "hata": sorted({s["hata"] for s in ss if s.get("hata")}),
                "kontrol_cagiran": dict(sorted(((a[len("Kontrol<-"):], v[0]) for a, v in prof_med.items()
                                               if a.startswith("Kontrol<-")), key=lambda t: -t[1])),
                "profil_medyan": dict(sorted(((a, v) for a, v in prof_med.items() if not a.startswith("Kontrol<-")),
                                             key=lambda t: -t[1][1])[:25]),
            })
    return satirlar


def tablo_yaz(satirlar: list, yaz=print):
    baslik = (f"{'ha':>5} {'işlem':34s} {'n':>2} {'medyan ms':>11} {'en çok ms':>11} {'donma ms med/max':>19} "
              f"{'meşgul ms':>10} {'Kontrol ana/çizim':>17} {'kayıt':>5} {'tam okuma':>9}")
    yaz(baslik)
    yaz("-" * len(baslik))
    for r in satirlar:
        if not r.get("n"):
            yaz(f"{r['ha']:>5g} {ETIKET.get(r['islem'], r['islem']):34s}  - atlandı: {r.get('atlandi')}")
            continue
        yaz(f"{r['ha']:>5g} {ETIKET.get(r['islem'], r['islem']):34s} {r['n']:>2} {r['medyan_ms']:>11.1f} "
            f"{r['en_cok_ms']:>11.1f} {r['donma_medyan_ms']:>9.0f}/{r['donma_en_cok_ms']:<9.0f} "
            f"{r['mesgul_medyan_ms']:>10.0f} {str(r['kontrol_ana']):>8}/{str(r['kontrol_cizim']):<8} "
            f"{str(r['kayit']):>5} {str(r['tam_okuma']):>9}" + (f"  HATA {r['hata'][0][:60]}" if r["hata"] else ""))


def ayrinti_yaz(satirlar: list, yaz=print, en_cok: int = 7):
    onemli = ("adalari_uret", "adalari_olustur", "lejant_daralt", "yol_agini_guncelle", "yol_agini_yerel_kur",
              "MpyyYolCizimAraci._yollari_tazele", "YolAgiIzleyici._yollari_say", "plan_bilancosu", "dugumlerde_bol",
              "yol_ekle", "katman.commitChanges[alan]", "katman.commitChanges[cizgi]", "dugum_bul", "kollar",
              "nip_platform_orani_tur", "nip_cakisma_tur", "_LayerIndex.get_typed", "katman.changeAttributeValue[alan]",
              "katman.changeAttributeValues[alan]", "katman.changeGeometry[alan]", "katman.moveVertex[alan]",
              "katman.changeAttributeValue[cizgi]", "katman.moveVertex[cizgi]")
    for r in satirlar:
        if not r.get("n"):
            continue
        p = r["profil_medyan"]
        secim = [(a, v) for a, v in p.items() if a in onemli and v[1] >= 1.0]
        secim = sorted(secim, key=lambda t: -t[1][1])[:en_cok]
        yaz(f"  {r['ha']:g} ha {r['islem']}: K.senkron {r.get('kontrol_ana_senkron')}, _LayerIndex yeniden "
            f"{r.get('layerindex_yeniden')}, tüm nitelikli okuma {r.get('tum_nitelik_okuma')}, geçici kayıt "
            f"{r.get('gecici_kayit')}" + ("; " if secim else "")
            + "; ".join(f"{a} {v[1]:.0f} ms ×{v[0]:g}" for a, v in secim))
        cagiran = r.get("kontrol_cagiran") or {}
        if cagiran:
            yaz("      Kontrol hesabını yaptıran (ana iş parçacığı): "
                + ", ".join(f"{a} {n:g}" for a, n in list(cagiran.items())[:6]))


# ---------------------------------------------------------------------------
# Ana akış
# ---------------------------------------------------------------------------
def rapor_yaz(sonuc: dict, yaz=print):
    """Özet tablo, işlem ayrıntıları ve çizim / usedAttributes satırı."""
    ortam = sonuc.get("ortam", {})
    yaz("")
    yaz("=" * 130)
    yaz(f" pln3113_nip çizim konforu - {ortam.get('qgis')} - git {ortam.get('git')} - {ortam.get('cpu')} CPU - "
        f"{sonuc.get('sure_s')} s")
    yaz("=" * 130)
    tablo_yaz(sonuc["ozet"], yaz)
    yaz("")
    yaz("Ayrıntı (medyan; kapsayıcı süre ve çağrı sayısı; K.senkron: işlemin kendi içindeki Kontrol hesapları):")
    ayrinti_yaz(sonuc["ozet"], yaz)
    for kayit in sonuc["buyuklukler"]:
        for s in kayit["olcumler"]:
            if s["islem"] == "cizim" and s.get("ayrinti", {}).get("bilgi"):
                b = s["ayrinti"]["bilgi"]
                metin = "; ".join(f"{k}: {'TUM' if v.get('tum_nitelik') else 'alt küme'} "
                                  f"({len(v.get('kullanilan_nitelik', []))})" for k, v in b.items())
                ozetler = []
                for ad, kk in s["ayrinti"]["kapsam"].items():
                    parca = f"{ad}: hepsi {_medyan([c['ms'] for c in kk['hepsi']]):.0f} ms"
                    if "alan_varsayim" in kk:
                        parca += (f", alan {kk['alan_asil_kopya']['ms']:.0f} ms -> varsayım (KavsakTuru doğrudan) "
                                  f"{kk['alan_varsayim']['ms']:.0f} ms")
                    ozetler.append(parca)
                yaz(f"  {kayit['ha']:g} ha usedAttributes: {metin}; çizim {'; '.join(ozetler)}; tuval yenileme "
                    f"{s.get('tuval_yenileme_ms')} ms")
                break


def tablolari_birlestir(yollar: list) -> dict:
    """Ayrı süreçlerde ölçülen büyüklüklerin sonuç dosyaları tek rapora."""
    birlesik = {"ortam": {}, "buyuklukler": [], "dosyalar": [str(y) for y in yollar]}
    for yol in yollar:
        d = json.loads(Path(yol).read_text(encoding="utf-8"))
        birlesik["ortam"] = birlesik["ortam"] or d.get("ortam", {})
        birlesik["buyuklukler"] += d.get("buyuklukler", [])
    birlesik["buyuklukler"].sort(key=lambda k: k["ha"])
    birlesik["ozet"] = ozet(birlesik["buyuklukler"])
    return birlesik


def _git_describe() -> str:
    """Çalışma ağacının sürümü (OSGeo4W ortamında PATH'te git olmayabilir: bilinen yerlere de bakılır)."""
    adaylar = [shutil.which("git"), r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files\Git\bin\git.exe",
               os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\cmd\git.exe")]
    for git in (a for a in adaylar if a and os.path.exists(a)):
        with contextlib.suppress(Exception):
            r = subprocess.run([git, "-C", str(PLUGIN_DIR), "describe", "--always", "--dirty", "--tags"],  # nosec B603
                               capture_output=True, text=True, timeout=20)
            b = subprocess.run([git, "-C", str(PLUGIN_DIR), "rev-parse", "--abbrev-ref", "HEAD"],  # nosec B603
                               capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                return f"{r.stdout.strip()} ({b.stdout.strip()})"
    return "?"


def _eplan_font_klasoru(istek: str | None) -> str | None:
    if istek and istek.lower() in ("yok", "none", "0"):
        return None
    if istek:
        return istek
    aday = Path(os.environ.get("APPDATA", "")) / "QGIS" / "QGIS3" / "profiles" / "default" / "python" / "plugins"
    return str(aday) if (aday / "planx_mpyy_studio" / "resources" / "fonts").is_dir() else None


def argumanlar(argv=None):
    ap = argparse.ArgumentParser(description="Büyük planda çizim konforu ölçümü (pln3113_nip)")
    ap.add_argument("--ha", default="150,300,500", help="plan büyüklükleri (ha), virgülle")
    ap.add_argument("--tekrar", type=int, default=5)
    ap.add_argument("--json", default=None, help="sonuç JSON dosyası (her işlemden sonra yazılır)")
    ap.add_argument("--hizli", action="store_true", help="duman ölçümü: ~15 ha, 1 tekrar, kısa bekleme")
    ap.add_argument("--islemler", default=",".join(ISLEMLER), help="virgülle işlem adları")
    ap.add_argument("--olcek", type=float, default=5000.0, help="tuval ölçeği (1:n)")
    ap.add_argument("--bekle", type=float, default=2.5, help="işlemden sonra en az bekleme (s)")
    ap.add_argument("--sessiz", type=float, default=1.0, help="bekleme, son bu kadar s'de 50 ms'lik donma yoksa biter")
    ap.add_argument("--en-cok-bekle", type=float, default=14400.0, help="sakinleşme beklemesinin üst sınırı (s)")
    ap.add_argument("--ayrintili", action="store_true", help="her işlemin başlangıcını da yaz")
    ap.add_argument("--tablo", nargs="+", default=None, metavar="JSON",
                    help="ölçüm yapmadan, verilen sonuç dosyalarının özet tablosunu yaz")
    ap.add_argument("--uzun-esik", type=float, default=90.0, help="bundan uzun süren işlem yinelenmez (s)")
    ap.add_argument("--sure-siniri-dk", type=float, default=0.0, help="büyüklük başına süre sınırı (dk, 0: yok)")
    ap.add_argument("--cizim-tekrar", type=int, default=3, help="çizim işinde her kapsamın tekrar sayısı")
    ap.add_argument("--tohum", type=int, default=None)
    ap.add_argument("--onbellek", default=os.environ.get("PLN_BENCH_CACHE") or VARSAYILAN_ONBELLEK)
    ap.add_argument("--eplan-font", default=None, help="MPYY Studio'lu eklenti klasörü ya da 'yok' (varsayılan: bul)")
    ap.add_argument("--tam-yukle", action="store_true", help="planı Kontrol askıya alınmadan yükle (yavaş)")
    ap.add_argument("--panelsiz", action="store_true", help="eklenti panelini açma (izleyici elle)")
    a = ap.parse_args(argv)
    if a.hizli:
        a.ha = "15" if a.ha == "150,300,500" else a.ha
        a.tekrar = 1
        a.bekle = min(a.bekle, 1.0)
        a.sessiz = min(a.sessiz, 0.5)
        a.cizim_tekrar = 1
        if a.islemler == ",".join(ISLEMLER):  # her türden bir işlem; hepsi için --islemler ile verin
            a.islemler = ",".join(HIZLI_ISLEMLER)
    a.ha_liste = [float(x) for x in str(a.ha).split(",") if x.strip()]
    a.islemler = [x.strip() for x in str(a.islemler).split(",") if x.strip() in ISLEM_IS]
    a.onbellek = Path(a.onbellek)
    a.hizli_yukle = not a.tam_yukle
    return a


def main(argv=None) -> int:
    profil = _ortami_hazirla()
    ayar = argumanlar(argv)
    if ayar.tablo:
        rapor_yaz(tablolari_birlestir(ayar.tablo))
        return 0
    import faulthandler
    faulthandler.enable()
    from qgis.core import Qgis, QgsApplication
    app = QgsApplication([], True)
    app.initQgis()
    with contextlib.suppress(Exception):
        from qgis.PyQt.QtGui import QFont
        app.setFont(QFont("Segoe UI", 9))
    ag = _AgKapali()
    ag.kur()
    _kutulari_sustur()
    global NABIZ
    NABIZ = Nabiz()
    baslangic = time.perf_counter()

    def gunluk(m):
        print(f"{time.perf_counter() - baslangic:8.1f} s  {m}", flush=True)

    paket = importlib.import_module(PAKET)
    gunluk(f"paket: {paket.__file__}")
    ayar.tohum = ayar.tohum if ayar.tohum is not None else _uretec().TOHUM
    nb = _modul("core.nip_birlesik")
    sinif_ozelligi = getattr(nb, "SINIF_PROPERTY", "pln3113/birlesik_sinif")
    for modul_adi, adlar in PROFIL_HEDEFLERI:
        for ad in adlar:
            islevi_sar(modul_adi, ad)
    for modul_adi, sinif, yontemler in YONTEM_HEDEFLERI:
        for y in yontemler:
            yontemi_sar(modul_adi, sinif, y)
    katman_yontemlerini_sar(sinif_ozelligi)
    kontrol_islevleri = kontrol_islevlerini_sar()
    sayac_ok = sayac_islevini_kaydet()
    duzen = Duzen(_eplan_font_klasoru(ayar.eplan_font))
    duzen.sinif_ozelligi = sinif_ozelligi
    duzen.eklentiyi_ac(panel=not ayar.panelsiz)
    pompala(0.5)
    ortam = {
        "qgis": Qgis.version(), "qt": __import__("qgis.PyQt.QtCore", fromlist=["QT_VERSION_STR"]).QT_VERSION_STR,
        "python": sys.version.split()[0], "platform": platform.platform(), "cpu": os.cpu_count(),
        "git": _git_describe(), "paket": str(PLUGIN_DIR), "profil": profil, "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
        "argv": sys.argv[1:], "tuval_boyutu": [duzen.tuval.width(), duzen.tuval.height()], "olcek": ayar.olcek,
        "panel": "dock" if duzen.dock is not None else "yok", "izleyici": duzen.izleyici_kaynagi,
        "eplan_font": duzen.eplan_font, "kontrol_ifade_sayaci": sayac_ok, "kontrol_islevleri": kontrol_islevleri,
        "sarilan": len(SARILAN), "sarilamayan": SARILAMAYAN, "uyarilar": duzen.uyarilar,
        "hizli_yukle": ayar.hizli_yukle, "tekrar": ayar.tekrar, "bekle_s": ayar.bekle, "uzun_esik_s": ayar.uzun_esik,
    }
    gunluk(f"QGIS {ortam['qgis']}, Qt {ortam['qt']}, {ortam['cpu']} CPU, git {ortam['git']}, panel {ortam['panel']}, "
           f"izleyici {ortam['izleyici']}, tuval {ortam['tuval_boyutu']}, e-Plan yazı tipleri "
           f"{'var' if ortam['eplan_font'] else 'yok'}, Kontrol sayacı {'ifade' if sayac_ok else 'yok'}"
           + (f"; sarılamayan: {', '.join(SARILAMAYAN)}" if SARILAMAYAN else ""))
    sonuc = {"ortam": ortam, "buyuklukler": [], "ozet": []}

    def kaydet(kayit=None):
        if kayit is not None and all(kayit is not k for k in sonuc["buyuklukler"]):
            sonuc["buyuklukler"].append(kayit)
        if not ayar.json:
            return
        sonuc["ozet"] = ozet(sonuc["buyuklukler"])
        sonuc["ag_reddedilen"] = ag.reddedilen[:20]
        yol = Path(ayar.json)
        gecici = yol.with_suffix(yol.suffix + ".tmp")
        gecici.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.replace(gecici, yol)

    hata = False
    for ha in ayar.ha_liste:
        try:
            kaydet(buyuklugu_olc(duzen, ha, ayar, sinif_ozelligi, gunluk, kaydet))
        except Exception as exc:
            hata = True
            gunluk(f"[{ha:g} ha] ölçülemedi: {type(exc).__name__}: {exc}")
            traceback.print_exc()
            continue
    sonuc["ozet"] = ozet(sonuc["buyuklukler"])
    sonuc["sure_s"] = round(time.perf_counter() - baslangic, 1)
    kaydet()
    rapor_yaz(sonuc)
    if ag.reddedilen:
        print(f"UYARI: ağ istekleri engellendi: {ag.reddedilen[:3]}")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(1 if hata else 0)  # QGIS kapanışına girilmez (TRAPS 4.6)


if __name__ == "__main__":
    sys.exit(main())

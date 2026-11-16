# -*- coding: utf-8 -*-
"""Ortak arayüz yardımcıları, gerçek QGIS'te: sütun tahmini, işlem çalıştırıcı, hata iletisi.

- Sütun tahmini gerçek QgsFields ile (tür süzgeci, Türkçe harf), QgsFieldComboBox ve QComboBox.
- İşlem çalıştırıcı küçük bir deneme algoritmasıyla: uyarılar geri gelir; İptal düğmesine
  koşu sürerken basılınca projeye katman eklenmez; aynı adla iki koşu tek katman bırakır ve
  katman ağacındaki yerini korur; hata Türkçe gösterilir, iz günlüğe yazılır; iç içe koşu
  reddedilir.
- hata_goster: kısa ileti pencerede, tam iz QgsMessageLog'da "PLN3113 NİP" sekmesinde.

Çalıştırma (monorepo kökünden, offscreen; iki sürümde):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_arayuz_qgis
    python-qgis.bat     -m pln3113_nip.tests.test_arayuz_qgis
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-arayuz-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    NULL,
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingProvider,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)

SAGLAYICI = "nipdeneme"
CIKTI_ADI = "Deneme Çıktısı"
_SONUCLAR = []

if hasattr(Qgis, "ProcessingNumberParameterType"):
    NUM_INT = Qgis.ProcessingNumberParameterType.Integer
    NUM_DOUBLE = Qgis.ProcessingNumberParameterType.Double
else:
    NUM_INT = QgsProcessingParameterNumber.Type.Integer
    NUM_DOUBLE = QgsProcessingParameterNumber.Type.Double
WKB_NOKTA = Qgis.WkbType.Point if hasattr(Qgis, "WkbType") else QgsWkbTypes.Type.Point


def _ok(ad, kosul, ayrinti=""):
    etiket = "PASS" if kosul else "FAIL"
    print(f"  [{etiket}] {ad}" + (f" - {ayrinti}" if ayrinti else ""), flush=True)
    _SONUCLAR.append(bool(kosul))
    return bool(kosul)


class DenemeAlgoritmasi(QgsProcessingAlgorithm):
    """ADIM nokta yazar; her adımda ilerleme bildirir ve iptali denetler.

    İptalde QGIS algoritmalarının çoğu gibi döngüden çıkıp yarım çıktıyla döner: çalıştırıcı
    bu yarım çıktıyı atmalıdır. HATA=1 Türkçe QgsProcessingException, HATA=2 Python hatası.
    """
    yapilan = [0]

    def createInstance(self):
        return DenemeAlgoritmasi()

    def name(self):
        return "deneme"

    def displayName(self):
        return "Deneme işlemi"

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterNumber("ADIM", "Adım", type=NUM_INT, defaultValue=3))
        self.addParameter(QgsProcessingParameterNumber("BEKLE", "Bekleme (s)", type=NUM_DOUBLE,
                                                       defaultValue=0.0))
        self.addParameter(QgsProcessingParameterNumber("HATA", "Hata", type=NUM_INT, defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", "Çıktı"))

    def processAlgorithm(self, parameters, context, feedback):
        adim = self.parameterAsInt(parameters, "ADIM", context)
        bekle = self.parameterAsDouble(parameters, "BEKLE", context)
        hata = self.parameterAsInt(parameters, "HATA", context)
        alanlar = QgsFields()
        from pln3113_nip.core.compat import FIELD_INT
        alanlar.append(QgsField("i", FIELD_INT))
        sink, hedef = self.parameterAsSink(parameters, "OUTPUT", context, alanlar, WKB_NOKTA,
                                           QgsCoordinateReferenceSystem("EPSG:5253"))
        feedback.pushInfo(f"bilgi: {adim} adım")
        feedback.pushWarning("kapasite değeri boş: 2 donatı varsayılan kapasiteyle (100) hesaplandı")
        feedback.reportError("1 talep noktası ağa bağlanamadı", False)
        feedback.setProgressText("Noktalar yazılıyor")
        if hata == 1:
            raise QgsProcessingException("Kapasite sütunu bulunamadı.")
        if hata == 2:
            return {}["olmayan_anahtar"]
        DenemeAlgoritmasi.yapilan[0] = 0
        for i in range(adim):
            if feedback.isCanceled():
                break
            f = QgsFeature(alanlar)
            f.setAttributes([i])
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(500000.0 + i, 4200000.0)))
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)
            DenemeAlgoritmasi.yapilan[0] = i + 1
            feedback.setProgress(100.0 * (i + 1) / adim)
            if bekle:
                time.sleep(bekle)
        return {"OUTPUT": hedef}


class DenemeSaglayici(QgsProcessingProvider):
    def loadAlgorithms(self):
        self.addAlgorithm(DenemeAlgoritmasi())

    def id(self):
        return SAGLAYICI

    def name(self):
        return "NİP deneme"


class KutuKaydi:
    """QMessageBox'ın durağan pencereleri kaydedilir, gösterilmez."""

    def __init__(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        self.kayit = []
        self._eski = {}
        for tur in ("critical", "warning", "information", "question"):
            self._eski[tur] = getattr(QMessageBox, tur)
            setattr(QMessageBox, tur, self._kaydedici(tur))

    def _kaydedici(self, tur):
        from qgis.PyQt.QtWidgets import QMessageBox

        def kaydet(*args, **kwargs):
            self.kayit.append((tur, args[1] if len(args) > 1 else "", args[2] if len(args) > 2 else ""))
            return QMessageBox.StandardButton.Ok
        return staticmethod(kaydet)

    def kaldir(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        for tur, islev in self._eski.items():
            setattr(QMessageBox, tur, islev)


class GunlukKaydi:
    """QgsMessageLog iletilerini kaydeder. QGIS 4 iletiyi messageReceivedWithFormat ile yayar
    (üç değişkenli messageReceived artık gelmez); 3.x'te üç değişkenli messageReceived."""

    def __init__(self):
        self.kayit = []
        gunluk = QgsApplication.messageLog()
        if hasattr(gunluk, "messageReceivedWithFormat"):
            self._sinyal = gunluk.messageReceivedWithFormat
        else:
            self._sinyal = gunluk.messageReceived[str, str, Qgis.MessageLevel]
        self._sinyal.connect(self._al)

    def _al(self, ileti, etiket, duzey, *_bicim):
        self.kayit.append((ileti, etiket, duzey))

    def kaldir(self):
        self._sinyal.disconnect(self._al)


def _pump(saniye=0.05):
    from qgis.PyQt.QtCore import QCoreApplication
    son = time.monotonic() + saniye
    while time.monotonic() < son:
        QCoreApplication.processEvents()
        time.sleep(0.005)


# ---------------------------------------------------------------------------
# A1. Sütun tahmini
# ---------------------------------------------------------------------------

def _tahmin_katmani():
    from pln3113_nip.core.compat import FIELD_DOUBLE, FIELD_INT, FIELD_LONG, FIELD_STRING
    katman = QgsVectorLayer("Point?crs=EPSG:5253", "donatilar", "memory")
    katman.dataProvider().addAttributes([
        QgsField("id", FIELD_LONG), QgsField("alan_m2", FIELD_DOUBLE), QgsField("ad", FIELD_STRING),
        QgsField("fonksiyon_kodu", FIELD_INT), QgsField("KAPASİTE", FIELD_DOUBLE),
        QgsField("NÜFUS", FIELD_INT), QgsField("Fonksiyon", FIELD_STRING)])
    katman.updateFields()
    return katman


def test_sutun_tahmini():
    print("Sütun tahmini (gerçek QgsFields)")
    from qgis.gui import QgsFieldComboBox
    from qgis.PyQt.QtWidgets import QComboBox

    from pln3113_nip.core.arayuz import sutun_kutusunu_ayarla, sutun_tahmin
    from pln3113_nip.core.compat import FIELD_DOUBLE, FIELD_STRING

    kapasite = ("kapasite", "capacity", "ogrenci", "yatak", "kontenjan", "alan")
    nufus = ("nufus", "pop", "population")
    fonksiyon = ("Ort_Detay", "plan_fonksiyon", "fonksiyon", "kullanim")
    katman = _tahmin_katmani()
    _ok("KAPASİTE (büyük harf, noktalı İ) kapasite için seçilir",
        sutun_tahmin(katman, kapasite, "sayi") == "KAPASİTE", str(sutun_tahmin(katman, kapasite, "sayi")))
    _ok("NÜFUS QgsFields'tan nüfus için seçilir", sutun_tahmin(katman.fields(), nufus, "sayi") == "NÜFUS")
    _ok("Fonksiyon metin sütunu seçilir, sayısal fonksiyon_kodu ve id seçilmez",
        sutun_tahmin(katman, fonksiyon, "metin") == "Fonksiyon")
    alansiz = QgsVectorLayer("Point?crs=EPSG:5253", "alanli", "memory")
    alansiz.dataProvider().addAttributes([QgsField("ad", FIELD_STRING), QgsField("alan_m2", FIELD_DOUBLE)])
    alansiz.updateFields()
    _ok("alan_m2 kapasite ve nüfus için seçilmez (aday listesinde 'alan' olsa da)",
        sutun_tahmin(alansiz, kapasite, "sayi") is None and sutun_tahmin(alansiz, nufus, "sayi") is None)
    _ok("tür süzgeci: 'ad' metin sütunu sayı aramasında seçilmez",
        sutun_tahmin(alansiz, ("ad",), "sayi") is None and sutun_tahmin(alansiz, ("ad",), "metin") == "ad")

    kutu = QgsFieldComboBox()
    secilen = sutun_kutusunu_ayarla(kutu, katman, kapasite, "sayi")
    _ok("QgsFieldComboBox katmana bağlanır ve KAPASİTE seçilir",
        secilen == "KAPASİTE" and kutu.currentField() == "KAPASİTE" and kutu.layer() is not None,
        kutu.currentField())
    secilen = sutun_kutusunu_ayarla(kutu, alansiz, kapasite, "sayi")
    _ok("uygun sütun yoksa kutu boş kalır (alan_m2 sessizce seçili kalmaz)",
        secilen is None and kutu.currentField() == "" and kutu.allowEmptyFieldName(),
        repr(kutu.currentField()))
    secilen = sutun_kutusunu_ayarla(kutu, katman, nufus, "sayi")
    _ok("katman değişince kutu yeni katmana bağlanır ve NÜFUS seçilir",
        secilen == "NÜFUS" and kutu.currentField() == "NÜFUS")
    from qgis.core import QgsFieldProxyModel
    sayisal = QgsFieldComboBox()
    sayisal.setFilters(QgsFieldProxyModel.Filter.Numeric)
    secilen = sutun_kutusunu_ayarla(sayisal, katman, fonksiyon)  # tür verilmedi: metin tahmini
    _ok("kutunun süzgecinin göstermediği tahmin yok sayılır, kutu boş kalır",
        secilen is None and sayisal.currentField() == "", repr(sayisal.currentField()))
    duz = QComboBox()
    duz.addItems([f.name() for f in katman.fields()])
    secilen = sutun_kutusunu_ayarla(duz, katman, fonksiyon, "metin")
    _ok("QComboBox: Fonksiyon seçilir (ilk sütun 'id' seçili kalmaz)",
        secilen == "Fonksiyon" and duz.currentText() == "Fonksiyon", duz.currentText())
    secilen = sutun_kutusunu_ayarla(duz, alansiz, fonksiyon, "metin")
    _ok("QComboBox: uygun sütun yoksa seçim boşalır", secilen is None and duz.currentIndex() == -1)

    from pln3113_nip.dock import TireNipDockWidget
    ek2 = QgsVectorLayer("Polygon?crs=EPSG:5253", "plan", "memory")
    ek2.dataProvider().addAttributes([QgsField("alan_m2", FIELD_DOUBLE), QgsField("KULLANIM", FIELD_STRING)])
    ek2.updateFields()
    ek2_kutu = QgsFieldComboBox()
    ek2_kutu.setLayer(ek2)
    TireNipDockWidget._ek2_sutun_sec(ek2, ek2_kutu)
    _ok("Ek-2 kullanım sütunu: KULLANIM seçilir, ilk sütun alan_m2 değil (örnek dönüşüm)",
        ek2_kutu.currentField() == "KULLANIM", ek2_kutu.currentField())
    TireNipDockWidget._ek2_sutun_sec(alansiz, ek2_kutu)
    _ok("Ek-2: kullanım sütunu olmayan katmanda kutu boş kalır", ek2_kutu.currentField() == "")


# ---------------------------------------------------------------------------
# A2. İşlem çalıştırıcı
# ---------------------------------------------------------------------------

def _katman_sayisi():
    return len(QgsProject.instance().mapLayers())


def test_uyarilar():
    print("İşlem çalıştırıcı: uyarılar")
    from qgis.PyQt.QtWidgets import QProgressDialog, QWidget

    from pln3113_nip.core.arayuz import ToplayanGeriBildirim, islem_calistir, uyari_metni
    ebeveyn = QWidget()
    fb = ToplayanGeriBildirim()
    once = _katman_sayisi()
    ok, sonuc, uyarilar = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme", {"ADIM": 3, "OUTPUT": "TEMPORARY_OUTPUT"},
                                         geri_bildirim=fb)
    katman = sonuc.get("OUTPUT")
    _ok("başarılı koşu (True, sonuçlar, uyarılar) döndürür; geçici çıktı katman nesnesidir",
        ok and isinstance(katman, QgsVectorLayer) and katman.featureCount() == 3,
        f"ok={ok}, {type(katman).__name__}")
    _ok("pushWarning ve reportError metinleri geliş sırasıyla döner",
        uyarilar == ["kapasite değeri boş: 2 donatı varsayılan kapasiteyle (100) hesaplandı",
                     "1 talep noktası ağa bağlanamadı"], str(uyarilar))
    _ok("sonuç metnine eklenen uyarı bölümü 'kapasite değeri boş' içerir",
        "kapasite değeri boş" in uyari_metni(uyarilar))
    _ok("pushInfo satırları geri bildirimde toplanır", "bilgi: 3 adım" in fb.bilgiler, str(fb.bilgiler[:3]))
    _ok("katmanlar verilmezse projeye katman eklenmez", _katman_sayisi() == once)
    gorunen = [p for p in ebeveyn.findChildren(QProgressDialog) if p.isVisible()]
    _ok("ilerleme penceresi koşudan sonra kapanır", not gorunen)


def test_iptal():
    print("İşlem çalıştırıcı: iptal")
    from qgis.PyQt.QtCore import QTimer
    from qgis.PyQt.QtWidgets import QProgressDialog, QPushButton, QWidget

    from pln3113_nip.core.arayuz import IPTAL_METNI, islem_calistir
    ebeveyn = QWidget()
    durum = {"pencere": False, "dugme": ""}

    def iptale_bas():
        for pencere in ebeveyn.findChildren(QProgressDialog):
            if pencere.isVisible():
                durum["pencere"] = True
                dugme = pencere.findChild(QPushButton)
                durum["dugme"] = dugme.text() if dugme is not None else ""
                if dugme is not None:
                    dugme.click()

    once = _katman_sayisi()
    QTimer.singleShot(150, iptale_bas)
    baslangic = time.monotonic()
    ok, sonuc, uyarilar = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme",
                                         {"ADIM": 200, "BEKLE": 0.01, "OUTPUT": "TEMPORARY_OUTPUT"},
                                         katmanlar={"OUTPUT": CIKTI_ADI})
    sure = time.monotonic() - baslangic
    _ok("koşu sürerken İptal düğmeli ilerleme penceresi görünür",
        durum["pencere"] and durum["dugme"] == "İptal", str(durum))
    _ok("İptal koşuyu durdurur (200 adımın hepsi yapılmaz)",
        DenemeAlgoritmasi.yapilan[0] < 200 and sure < 1.8,
        f"{DenemeAlgoritmasi.yapilan[0]} adım, {sure:.2f} s")
    _ok("iptal (False, {}, ...) döndürür ve uyarılarda iptal satırı vardır",
        not ok and sonuc == {} and IPTAL_METNI in uyarilar, str(uyarilar[-1:]))
    _ok("iptalde projeye katman eklenmez (algoritma yarım çıktıyla dönse de)",
        _katman_sayisi() == once and not QgsProject.instance().mapLayersByName(CIKTI_ADI),
        f"{once} -> {_katman_sayisi()}")
    ok2, _s, _u = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme", {"ADIM": 2, "OUTPUT": "TEMPORARY_OUTPUT"})
    _ok("iptalden sonraki koşu yeniden çalışır", ok2)


def test_degistirme():
    print("İşlem çalıştırıcı: aynı adlı çıktının yerine geçme")
    from qgis.PyQt.QtWidgets import QWidget

    from pln3113_nip.core.arayuz import islem_calistir
    ebeveyn = QWidget()
    proje = QgsProject.instance()
    stillenen = []

    def hazirla(anahtar, katman):
        stillenen.append((anahtar, katman.name()))

    params = {"ADIM": 2, "OUTPUT": "TEMPORARY_OUTPUT"}
    ok1, s1, _u = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme", params, katmanlar={"OUTPUT": CIKTI_ADI},
                                 hazirla=hazirla)
    ilk = s1.get("OUTPUT")
    _ok("katmanlar verilince çıktı adıyla projeye eklenir ve hazirla (stil) çağrılır",
        ok1 and ilk is not None and ilk.id() in proje.mapLayers() and ilk.name() == CIKTI_ADI
        and stillenen == [("OUTPUT", CIKTI_ADI)], str(stillenen))
    # Kullanıcı sonucu bir gruba taşımış olsun: yeni koşu aynı yere girmeli.
    kok = proje.layerTreeRoot()
    grup = kok.addGroup("Sonuçlar")
    diger = QgsVectorLayer("Point?crs=EPSG:5253", "başka katman", "memory")
    proje.addMapLayer(diger, False)
    grup.addLayer(diger)
    dugum = kok.findLayer(ilk.id())
    grup.insertChildNode(1, dugum.clone())
    kok.removeChildNode(dugum)
    ilk_kimlik = ilk.id()
    ok2, s2, _u = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme", params, katmanlar={"OUTPUT": CIKTI_ADI})
    ayni_adli = proje.mapLayersByName(CIKTI_ADI)
    yeni = s2.get("OUTPUT")
    _ok("iki koşu tek katman bırakır (önceki çıktı adıyla değiştirilir)",
        ok2 and len(ayni_adli) == 1 and ayni_adli[0].id() == yeni.id() and ilk_kimlik not in proje.mapLayers(),
        f"{len(ayni_adli)} katman")
    yer = [c.layerId() for c in grup.children() if hasattr(c, "layerId")]
    _ok("yeni çıktı önceki katmanın ağaçtaki yerine (grup, sıra) girer",
        yer == [diger.id(), yeni.id()], str(yer))
    ok3, s3, _u = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme", params, katmanlar={"OUTPUT": CIKTI_ADI},
                                 degistir=False)
    _ok("degistir=False ise ikinci katman eklenir", ok3 and len(proje.mapLayersByName(CIKTI_ADI)) == 2)
    for k in proje.mapLayersByName(CIKTI_ADI):
        proje.removeMapLayer(k.id())
    proje.removeMapLayer(diger.id())
    kok.removeChildNode(grup)


def test_hatalar():
    print("İşlem çalıştırıcı ve hata_goster: hatalar")
    from qgis.PyQt.QtCore import QTimer
    from qgis.PyQt.QtWidgets import QWidget

    from pln3113_nip.core.arayuz import GUNLUK_ETIKETI, hata_goster, islem_calistir
    ebeveyn = QWidget()
    kutular, gunluk = KutuKaydi(), GunlukKaydi()
    try:
        once = _katman_sayisi()
        ok, sonuc, uyarilar = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme",
                                             {"HATA": 1, "OUTPUT": "TEMPORARY_OUTPUT"},
                                             baslik="2SFCA", katmanlar={"OUTPUT": CIKTI_ADI})
        kritik = [k for k in kutular.kayit if k[0] == "critical"]
        _ok("algoritmanın Türkçe hatası olduğu gibi gösterilir, katman eklenmez",
            not ok and sonuc == {} and kritik and kritik[-1][1] == "2SFCA"
            and kritik[-1][2].startswith("Kapasite sütunu bulunamadı.") and _katman_sayisi() == once,
            str(kritik[-1:]))
        _ok("hata metni uyarılara da eklenir", "Kapasite sütunu bulunamadı." in uyarilar, str(uyarilar))
        ok, _s, uyarilar = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme",
                                          {"HATA": 2, "OUTPUT": "TEMPORARY_OUTPUT"}, baslik="Deneme")
        kisa = kutular.kayit[-1][2]
        _ok("Python hatası kısa Türkçe iletiyle gösterilir, iz pencereye girmez",
            not ok and kisa.startswith("Beklenmeyen bir hata oluştu (KeyError: 'olmayan_anahtar').")
            and "Traceback" not in kisa and "Mesaj Kayıtları" in kisa, kisa[:120])
        izler = [m for m, e, _d in gunluk.kayit if e == GUNLUK_ETIKETI and "olmayan_anahtar" in m]
        _ok("tam iz QgsMessageLog'a 'PLN3113 NİP' etiketiyle yazılır", bool(izler) and "Traceback" in izler[-1])
        ok, _s, uyarilar = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme",
                                          {"HATA": 1, "OUTPUT": "TEMPORARY_OUTPUT"}, hata_bildir=False)
        _ok("hata_bildir=False: pencere açılmaz, metin uyarılarda döner",
            not ok and "Kapasite sütunu bulunamadı." in uyarilar and len(kutular.kayit) == 2)

        # İç içe koşu: koşu sürerken (olay işlenirken) ikinci bir koşu reddedilir.
        ic = {}
        QTimer.singleShot(50, lambda: ic.setdefault("sonuc", islem_calistir(
            ebeveyn, f"{SAGLAYICI}:deneme", {"ADIM": 2, "OUTPUT": "TEMPORARY_OUTPUT"})))
        ok_dis, _s, _u = islem_calistir(ebeveyn, f"{SAGLAYICI}:deneme",
                                        {"ADIM": 40, "BEKLE": 0.01, "OUTPUT": "TEMPORARY_OUTPUT"})
        ic_sonuc = ic.get("sonuc")
        _ok("iç içe koşu reddedilir, dıştaki koşu tamamlanır",
            ok_dis and ic_sonuc is not None and ic_sonuc[0] is False and "sürüyor" in ic_sonuc[2][0],
            str(ic_sonuc))

        try:
            {}["zorla"]
        except KeyError as exc:
            metin = hata_goster(ebeveyn, "Zorlanmış hata", exc)
        izler = [m for m, e, d in gunluk.kayit if e == GUNLUK_ETIKETI and "zorla" in m]
        _ok("hata_goster: kısa metin döner ve gösterilir, günlükte tam iz vardır",
            metin == "Beklenmeyen bir hata oluştu (KeyError: 'zorla')."
            and kutular.kayit[-1][2].startswith(metin) and izler and "Traceback" in izler[-1]
            and "test_hatalar" in izler[-1], metin)
    finally:
        kutular.kaldir()
        gunluk.kaldir()


def test_sayi_qgis():
    print("Türkçe sayı: QGIS değerleri")
    from pln3113_nip.core.arayuz import sayi, yuzde
    _ok("NULL '-' yazılır", sayi(NULL, 2) == "-" and yuzde(NULL) == "-")
    katman = _tahmin_katmani()
    f = QgsFeature(katman.fields())
    f.setAttributes([1, 1234.5, "okul", 1, 300.0, 87571, "EĞİTİM"])
    katman.dataProvider().addFeature(f)
    oku = next(katman.getFeatures())
    _ok("öznitelik değerleri Türkçe biçimlenir",
        sayi(oku["alan_m2"], 1) == "1.234,5" and sayi(oku["NÜFUS"]) == "87.571", sayi(oku["alan_m2"], 1))


def run_all():
    print("=" * 60)
    print("pln3113_nip ortak arayüz yardımcıları (QGIS)")
    print("=" * 60)
    baslangic = time.monotonic()
    for islev in (test_sutun_tahmini, test_uyarilar, test_iptal, test_degistirme, test_hatalar,
                  test_sayi_qgis):
        try:
            islev()
        except Exception as exc:
            _ok(f"{islev.__name__} hatasız biter", False, f"{type(exc).__name__}: {exc}")
            traceback.print_exc()
        _pump(0.05)
    gecen = sum(_SONUCLAR)
    print("-" * 60)
    print(f"  {gecen}/{len(_SONUCLAR)} passed in {time.monotonic() - baslangic:.0f} s")
    return gecen == len(_SONUCLAR)


def main():
    app = QgsApplication.instance()
    owns = app is None
    if owns:
        app = QgsApplication([], True)
        app.initQgis()
    plugins_dir = os.path.join(QgsApplication.prefixPath(), "python", "plugins")
    if os.path.exists(plugins_dir) and plugins_dir not in sys.path:
        sys.path.append(plugins_dir)
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    reg = QgsApplication.processingRegistry()
    if reg.providerById("native") is None:
        reg.addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    saglayici = DenemeSaglayici()
    reg.addProvider(saglayici)
    try:
        ok = run_all()
    except Exception:
        traceback.print_exc()
        ok = False
    finally:
        reg.removeProvider(saglayici)
        QgsProject.instance().clear()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

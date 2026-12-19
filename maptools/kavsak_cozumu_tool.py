# -*- coding: utf-8 -*-
"""Kavşak çözümü aracı: bir düğüme tıklayıp kavşak tipini uygular ya da kaldırır.

Araç etkinken ağın kavşak düğümleri bir kez bulunur ve uzamsal dizinde tutulur; imleç hareket ettikçe
yalnız en yakın düğüm aranır. Yol katmanı değişince (aks eklenir, taşınır, silinir, enkesiti değişir,
geri alınır, kaydedilir) düğümler bir sonraki harekette yeniden bulunur.
"""
from __future__ import annotations

from contextlib import suppress

from qgis.core import QgsCoordinateTransform, QgsProject
from qgis.gui import QgsMapTool, QgsVertexMarker
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

KALDIR = "KALDIR"  # araç kipi: düğümdeki çözümü kaldır, varsayılan tam erişimli kavşağa dön

# Önbelleği geçersiz kılan katman sinyalleri (kavşak düğümleri, Kavşak / Aks Taşı'nın aks dizini ve KRS
# dönüşümleri): nesne ve nitelik değişiklikleri, geri alma, kayıt, alanlar, süzgeç ve katmanın KRS'si.
_DEGISIM_SINYALLERI = ("featureAdded", "featureDeleted", "geometryChanged", "attributeValueChanged", "dataChanged",
                       "afterRollBack", "afterCommitChanges", "updatedFields", "subsetStringChanged", "crsChanged")


class KatmanIzi:
    """Bir katmanın değişim sinyallerine bağlanıp ``unut`` işlevini çağırır; ``coz`` bütün bağları çözer.
    Proje katman ekleyip çıkarınca ya da dönüşüm bağlamı değişince de ``unut`` çağrılır. Katman silinirken
    ``unut`` ve (verilmişse) ``silindi`` çağrılır; katmanın bağları o anda çözülmez (bkz. ``_siliniyor``)."""

    def __init__(self, unut, silindi=None):
        self._unut = unut
        self._silindi = silindi
        self._katman_baglari = []
        self._proje_baglari = []
        self.katman = None

    def bagla(self, katman) -> None:
        self.coz()
        self.katman = katman
        for sinyal in [getattr(katman, ad, None) for ad in _DEGISIM_SINYALLERI]:
            if sinyal is not None:
                sinyal.connect(self._degisti)
                self._katman_baglari.append((sinyal, self._degisti))
        katman.willBeDeleted.connect(self._siliniyor)
        self._katman_baglari.append((katman.willBeDeleted, self._siliniyor))
        proje = QgsProject.instance()
        for sinyal in (proje.layersAdded, proje.layersRemoved, proje.transformContextChanged):
            sinyal.connect(self._degisti)
            self._proje_baglari.append((sinyal, self._degisti))

    def _degisti(self, *_):
        self._unut()

    def _siliniyor(self, *_):
        """Katman siliniyor: yalnız başvurular bırakılır. willBeDeleted yayılırken bağ çözmek PyQt'de yuvanın
        vekilini siler ve QGIS çöker (bkz. yol_agi_izleyici.AgGeriAlma._katman_gidiyor); katman yok olunca Qt
        onun bağlarını kendisi kaldırır. Proje bağları ``coz``'da (araç bırakılınca) çözülür."""
        self._katman_baglari = []
        self.katman = None
        self._unut()
        if self._silindi is not None:
            self._silindi()

    def coz(self) -> None:
        for sinyal, yuva in self._katman_baglari + self._proje_baglari:
            with suppress(TypeError, RuntimeError):
                sinyal.disconnect(yuva)
        self._katman_baglari = []
        self._proje_baglari = []
        self.katman = None


class KavsakCozumuAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface, tip: str, olculer: dict | None = None):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.tip = tip
        self.olculer = olculer or {}
        self.isaret = None
        self.setCursor(Qt.CursorShape.CrossCursor)
        # Araç etkinken önbellek: Yolorta katmanı, kavşak düğümleri ve dizini, KRS dönüşümleri.
        self._etkin = False
        self._yolorta_onb = None
        self._dugumler = None  # (düğümler, uzamsal dizin)
        self._donusumler = {}
        self._iz = KatmanIzi(self._unut)

    def ad(self) -> str:
        from ..core.kavsak_cozumu import TIPLER
        return "Kavşak çözümünü kaldır" if self.tip == KALDIR else TIPLER[self.tip]

    def activate(self):
        super().activate()
        self.isaret = QgsVertexMarker(self.canvas)
        self.isaret.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        self.isaret.setColor(QColor("#c2410c"))
        self.isaret.setIconSize(18)
        self.isaret.setPenWidth(3)
        self.isaret.hide()
        self._etkin = True
        self.canvas.destinationCrsChanged.connect(self._donusumleri_unut)
        with suppress(Exception):  # düğümler araç açılırken bir kez bulunur; olmazsa ilk harekette
            yolorta = self._yolorta()
            if yolorta is not None:
                self._dugum_dizini(yolorta)
        self.mesaj.emit(f"{self.ad()}: kavşak düğümüne tıklayın. Esc: kapat.")

    def deactivate(self):
        self._etkin = False
        with suppress(TypeError, RuntimeError):
            self.canvas.destinationCrsChanged.disconnect(self._donusumleri_unut)
        self._iz.coz()
        self._unut()
        if self.isaret is not None:
            self.canvas.scene().removeItem(self.isaret)
            self.isaret = None
        super().deactivate()

    def _unut(self) -> None:
        """Yol katmanı ya da proje değişti: katman, düğümler ve dönüşümler bir sonraki kullanımda yeniden bulunur."""
        self._yolorta_onb = None
        self._dugumler = None
        self._donusumler = {}

    def _donusumleri_unut(self, *_):
        self._donusumler = {}

    def _yolorta(self):
        if self._yolorta_onb is not None:
            return self._yolorta_onb
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        yolorta = None if eksik else katmanlar["Yolorta"]
        if yolorta is not None and self._etkin:
            self._yolorta_onb = yolorta
            self._iz.bagla(getattr(yolorta, "layer", yolorta))
        return yolorta

    def _donusum(self, yolorta, ters=False):
        if ters in self._donusumler:
            return self._donusumler[ters]
        harita = self.canvas.mapSettings().destinationCrs()
        a, b = (yolorta.crs(), harita) if ters else (harita, yolorta.crs())
        donusum = QgsCoordinateTransform(a, b, QgsProject.instance())
        if self._etkin:
            self._donusumler[ters] = donusum
        return donusum

    def _dugum_dizini(self, yolorta):
        """Ağın kavşak düğümleri (kavsak_cozumu.dugumler ile aynı liste ve sıra) ve noktalarının uzamsal dizini."""
        if self._dugumler is not None:
            return self._dugumler
        from qgis.core import QgsFeature, QgsGeometry, QgsSpatialIndex
        from ..core.kavsak_cozumu import _ag_akslari, dugumler
        liste = dugumler([(g, p) for _f, g, p in _ag_akslari(yolorta)])
        dizin = QgsSpatialIndex()
        for i, n in enumerate(liste):
            f = QgsFeature(i)
            f.setGeometry(QgsGeometry.fromPointXY(n))
            dizin.addFeature(f)
        sonuc = (liste, dizin)
        if self._etkin:
            self._dugumler = sonuc
        return sonuc

    def _en_yakin_dugum(self, yolorta, nokta, tolerans):
        """kavsak_cozumu.dugum_bul ile aynı seçim: tolerans içindeki en yakın düğüm; eşit uzaklıkta listedeki ilki."""
        from qgis.core import QgsRectangle
        liste, dizin = self._dugum_dizini(yolorta)
        kutu = QgsRectangle(nokta.x() - tolerans, nokta.y() - tolerans, nokta.x() + tolerans, nokta.y() + tolerans)
        adaylar = [(liste[i].sqrDist(nokta), i) for i in dizin.intersects(kutu)]
        adaylar = [a for a in adaylar if a[0] <= tolerans * tolerans]
        return liste[min(adaylar)[1]] if adaylar else None

    def _dugum(self, nokta_harita):
        yolorta = self._yolorta()
        if yolorta is None:
            return None, None
        nokta = self._donusum(yolorta).transform(nokta_harita)
        tolerans = max(15.0, self.canvas.mapUnitsPerPixel() * 12)
        return yolorta, self._en_yakin_dugum(yolorta, nokta, tolerans)

    def canvasMoveEvent(self, e):
        if self.isaret is None:
            return
        try:
            yolorta, dugum = self._dugum(e.mapPoint())
        except Exception:  # hareket sırasında sessiz
            dugum = None
        if dugum is None:
            self.isaret.hide()
            return
        self.isaret.setCenter(self._donusum(yolorta, ters=True).transform(dugum))
        self.isaret.show()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.canvas.unsetMapTool(self)

    def canvasReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        from ..core import kavsak_cozumu as kc
        from ..core.mpyy_road import IslemIptal
        from .yol_agi_izleyici import IlerlemePenceresi
        pencere = IlerlemePenceresi("Kavşak çözümü", self.iface.mainWindow())
        try:
            yolorta, dugum = self._dugum(e.mapPoint())
            if dugum is None:
                raise ValueError("Yakında bir kavşak düğümü yok (en az üç yol kolunun buluştuğu nokta).")
            if self.tip == KALDIR:
                with pencere:
                    kaldirildi = kc.cozum_kaldir(dugum)
                if kaldirildi:
                    self.iface.messageBar().pushSuccess("Kavşak çözümü", "Çözüm kaldırıldı; düğüm tam erişimli kavşak.")
                else:
                    self.iface.messageBar().pushInfo("Kavşak çözümü", "Bu düğümde atanmış çözüm yok.")
            else:
                with pencere:
                    s = kc.cozum_ata(self.tip, dugum, self.olculer)
                metin = f"{kc.TIPLER[self.tip]} uygulandı."
                if s["uyari"]:
                    self.iface.messageBar().pushWarning("Kavşak çözümü", metin + " " + " ".join(s["uyari"]))
                else:
                    self.iface.messageBar().pushSuccess("Kavşak çözümü", metin)
        except IslemIptal as exc:
            self.iface.messageBar().pushInfo("Kavşak çözümü", str(exc))
        except Exception as exc:  # öğrenciye ileti çubuğunda
            self.iface.messageBar().pushWarning("Kavşak çözümü", str(exc))
        self.canvas.refresh()


_AYAR = "pln3113_nip/damla/"
_DAMLA_ALANLARI = (
    ("bas_uzaklik", "Damla başının ana yol kenarına uzaklığı (m)", 0.5, 10.0,
     "KGM Karayolu Tasarım El Kitabı: en az 2 m, en çok 4 m."),
    ("bas_yaricap", "Damla başı yarıçapı (m)", 0.5, 3.0, "R = 1,5 m; baş genişliği 1,5-5 m olacak şekilde değişebilir."),
    ("uzunluk", "Damla uzunluğu (m)", 8.0, 60.0, "Yaklaşık 25 m."),
    ("son_yaricap", "Damla sonu yarıçapı (m)", 0.25, 2.0, "R = 0,75 m."),
    ("son_kaydirma", "Damla sonunun eksenden kaydırılması (m)", 0.0, 3.0,
     "0: damla aksa hizalı. KGM el kitabı kopyalarında damla sonu yan yol ekseninden 1 m sola (ana yola giden "
     "sürücünün soluna) kaydırılır; damla o zaman eksene göre hafif eğik durur."),
    ("gecis", "Genişlemenin normal yola dönüş boyu (m)", 1.0, 60.0,
     "Damlanın ucundan sonra yol bu boyda normal genişliğine döner."),
)


def damla_olculeri(parent=None) -> dict | None:
    """Kanalize kavşak için damla adası ölçüleri penceresi; son girilen değerler hatırlanır.
    İptal edilirse None."""
    from qgis.core import QgsSettings
    from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout
    from ..core.kavsak_cozumu import DAMLA_VARSAYILAN
    ayar = QgsSettings()
    if ayar.value(_AYAR + "surum", 0, type=int) < 2:
        # 1.12'den önce kaydırma varsayılanı 1 m'ydi ve pencere onu hatırlıyordu: damla eğik kalırdı.
        ayar.remove(_AYAR + "son_kaydirma")
        ayar.setValue(_AYAR + "surum", 2)
    pencere = QDialog(parent)
    pencere.setWindowTitle("Kanalize kavşak: damla adası ölçüleri")
    lay = QVBoxLayout(pencere)
    form = QFormLayout()
    kutular = {}
    for ad, etiket, en_az, en_cok, ipucu in _DAMLA_ALANLARI:
        kutu = QDoubleSpinBox()
        kutu.setRange(en_az, en_cok)
        kutu.setDecimals(2)
        kutu.setSingleStep(0.25)
        kutu.setSuffix(" m")
        kutu.setValue(ayar.value(_AYAR + ad, DAMLA_VARSAYILAN[ad], type=float))
        kutu.setToolTip(ipucu)
        form.addRow(etiket, kutu)
        kutular[ad] = kutu
    lay.addLayout(form)
    not_ = QLabel("Varsayılanlar KGM Karayolu Tasarım El Kitabı'nın eşdüzey kavşak damla tasarımı değerleridir. "
                  "Damlanın iki yanında birer şerit kalacak şekilde yan yolun taşıt yolu kaldırımdan genişletilir.")
    not_.setWordWrap(True)
    lay.addWidget(not_)
    dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                | QDialogButtonBox.StandardButton.RestoreDefaults)
    dugmeler.button(QDialogButtonBox.StandardButton.Ok).setText("Kaydet ve denetle")
    dugmeler.accepted.connect(pencere.accept)
    dugmeler.rejected.connect(pencere.reject)

    def varsayilan():
        for ad, kutu in kutular.items():
            kutu.setValue(DAMLA_VARSAYILAN[ad])
    dugmeler.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(varsayilan)
    lay.addWidget(dugmeler)
    if pencere.exec() != QDialog.DialogCode.Accepted:
        return None
    olculer = {ad: kutu.value() for ad, kutu in kutular.items()}
    for ad, deger in olculer.items():
        ayar.setValue(_AYAR + ad, deger)
    return olculer


_DONEL_AYAR = "pln3113_nip/donel/"
_DONEL_ALANLARI = (
    ("serit", "Dolaşım yolu şerit sayısı", 1.0, 2.0,
     "1: tek şeritli; 2: çok şeritli halka (kollar ayırıcı adanın yanında iki şeride genişler)."),
    ("dis_cap", "Dıştan dışa çap (m)", 20.0, 100.0,
     "Tek şeritli: Almanya 26-50 m, ABD 27-55 m, Fransa 30-50 m. Çok şeritli: İngiltere 36-100 m, ABD 46-91 m, "
     "Almanya 40 m'den."),
    ("dolasim", "Dolaşım yolu genişliği (m)", 4.0, 12.0,
     "Tek şeritli dönel kavşakta 5-7 m; çok şeritlide şerit başına 3,5-4,9 m."),
    ("giris_yaricap", "Giriş / çıkış yarıçapı (m)", 5.0, 40.0, "Tek şeritli dönel kavşakta 10-30 m."),
    ("ayirici_uzunluk", "Ayırıcı ada uzunluğu (m)", 5.0, 60.0, "En az 15 m."),
    ("ayirici_genislik", "Ayırıcı ada baş genişliği (m)", 1.0, 8.0, "Yaya sığınağı için en az 2 m."),
    ("ayirici_bas", "Ayırıcı adanın dolaşım yoluna uzaklığı (m)", 0.0, 5.0, "Ada başı dolaşım yolunun dış kenarından."),
)


def donel_olculeri(parent=None) -> dict | None:
    """Dönel kavşak ölçüleri penceresi; son girilen değerler hatırlanır. İptal edilirse None."""
    from qgis.core import QgsSettings
    from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout
    from ..core.kavsak_cozumu import DONEL_COK_SERITLI, DONEL_VARSAYILAN, donel_uyarilari
    ayar = QgsSettings()
    pencere = QDialog(parent)
    pencere.setWindowTitle("Dönel kavşak ölçüleri")
    lay = QVBoxLayout(pencere)
    form = QFormLayout()
    kutular = {}
    for ad, etiket, en_az, en_cok, ipucu in _DONEL_ALANLARI:
        kutu = QDoubleSpinBox()
        kutu.setRange(en_az, en_cok)
        kutu.setDecimals(0 if ad == "serit" else 1)
        kutu.setSingleStep(1.0 if ad == "serit" else 0.5)
        kutu.setSuffix("" if ad == "serit" else " m")
        kutu.setValue(ayar.value(_DONEL_AYAR + ad, DONEL_VARSAYILAN[ad], type=float))
        kutu.setToolTip(ipucu)
        form.addRow(etiket, kutu)
        kutular[ad] = kutu
    lay.addLayout(form)
    oran = QLabel()
    oran.setWordWrap(True)

    def guncelle(*_):
        ic = kutular["dis_cap"].value() / 2.0 - kutular["dolasim"].value()
        metin = f"Merkez ada çapı {2.0 * ic:.1f} m"
        if ic > 0:
            metin += f"; dış çap / merkez ada = {kutular['dis_cap'].value() / (2.0 * ic):.2f} (önerilen ~1,4-1,5)."
        else:
            metin += ": dolaşım yolu dış çapa göre çok geniş."
        uyari = donel_uyarilari({ad: k.value() for ad, k in kutular.items()})
        if uyari:
            metin += " ⚠ " + " ".join(uyari)
        oran.setText(metin)
    for kutu in kutular.values():
        kutu.valueChanged.connect(guncelle)
    guncelle()
    lay.addWidget(oran)
    not_ = QLabel("Varsayılanlar tek şeritli kentsel dönel kavşak içindir (Özinal ve Uz 2021, Politeknik Dergisi; "
                  "derlenen ülke kılavuzları). Merkez ada ve ayırıcı adalar PASİF YEŞİL ALAN olarak yazılır.")
    not_.setWordWrap(True)
    lay.addWidget(not_)
    dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                | QDialogButtonBox.StandardButton.RestoreDefaults)
    dugmeler.accepted.connect(pencere.accept)
    dugmeler.rejected.connect(pencere.reject)

    def varsayilan():
        for ad, kutu in kutular.items():
            kutu.setValue(DONEL_VARSAYILAN[ad])
    dugmeler.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(varsayilan)
    cok = dugmeler.addButton("Çok şeritli", QDialogButtonBox.ButtonRole.ResetRole)
    cok.setToolTip("İki şeritli halka: 50 m dış çap, 2 x 4,5 m dolaşım yolu (Özinal ve Uz 2021).")

    def cok_seritli():
        for ad, kutu in kutular.items():
            kutu.setValue(DONEL_COK_SERITLI.get(ad, DONEL_VARSAYILAN[ad]))
    cok.clicked.connect(cok_seritli)
    lay.addWidget(dugmeler)
    pencere.kutular = kutular
    if pencere.exec() != QDialog.DialogCode.Accepted:
        return None
    olculer = {ad: kutu.value() for ad, kutu in kutular.items()}
    for ad, deger in olculer.items():
        ayar.setValue(_DONEL_AYAR + ad, deger)
    return olculer


def kavsak_araligi_penceresi(parent=None, ac=True) -> dict | None:
    """Ana yolda kavşak aralığı eşikleri (yol tipine göre, m); 0 denetlemez. Kaydedilir; iptalde None.
    ``ac=False`` pencereyi göstermez (test): QDialog döner."""
    from qgis.core import QgsSettings
    from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout
    from ..core.kavsak_cozumu import KAVSAK_ARALIGI_AYARI, KAVSAK_ARALIGI_VARSAYILAN, kavsak_araligi_esikleri
    from ..core.mpyy_road import YOL_TIPLERI
    adlar = dict(YOL_TIPLERI)
    pencere = QDialog(parent)
    pencere.setWindowTitle("Kavşak aralığı eşikleri")
    lay = QVBoxLayout(pencere)
    form = QFormLayout()
    kutular = {}
    for tip, deger in kavsak_araligi_esikleri().items():
        kutu = QDoubleSpinBox()
        kutu.setRange(0.0, 1000.0)
        kutu.setDecimals(0)
        kutu.setSingleStep(10.0)
        kutu.setSuffix(" m")
        kutu.setSpecialValueText("denetlenmez")
        kutu.setValue(deger)
        form.addRow(adlar.get(tip, tip), kutu)
        kutular[tip] = kutu
    lay.addLayout(form)
    not_ = QLabel("Kaydet ve denetle: eşikler kaydedilir ve kavşak denetimi hemen çalışır (e-Plan ön denetimi de "
                  "aynı eşikleri kullanır). Bu yollarda ardışık kavşaklar (refüj açıklıkları) eşikten yakınsa ve "
                  "otoyolda katlı olmayan kesişme varsa uyarılır. "
                  "Katlı kesişme ve refüjlü yolda sağ giriş - sağ çıkış sayılmaz. Kentsel arter için resmî bir eşik "
                  "bulunamadı; varsayılanlar Karayolları Kenarında Yapılacak ve Açılacak Tesisler Hakkında Yönetmelik "
                  "md. 17'den benzetmedir (bölünmüş devlet yolunda 200 m, diğer il yollarında 100 m).")
    not_.setWordWrap(True)
    lay.addWidget(not_)
    dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                | QDialogButtonBox.StandardButton.RestoreDefaults)
    dugmeler.accepted.connect(pencere.accept)
    dugmeler.rejected.connect(pencere.reject)

    def varsayilan():
        for tip, kutu in kutular.items():
            kutu.setValue(KAVSAK_ARALIGI_VARSAYILAN[tip])
    dugmeler.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(varsayilan)
    lay.addWidget(dugmeler)
    pencere.kutular = kutular

    def kaydet():
        ayar = QgsSettings()
        for tip, kutu in kutular.items():
            ayar.setValue(KAVSAK_ARALIGI_AYARI + tip, kutu.value())
        return {tip: kutu.value() for tip, kutu in kutular.items()}
    pencere.kaydet = kaydet
    if not ac:
        return pencere
    if pencere.exec() != QDialog.DialogCode.Accepted:
        return None
    return kaydet()


ARALIK = "ARALIK"  # panel düğmesi: ana yolda kavşak aralığı eşikleri


def cozum_simgesi(kod: str, renk: str = "#1f2937"):
    """Kavşak çözümü düğmelerinin 48 piksellik simgeleri (tema rengiyle; ada yeşil, refüj gri)."""
    from qgis.PyQt.QtCore import QPointF, QRectF
    from qgis.PyQt.QtGui import QIcon, QPainter, QPen, QPixmap, QPolygonF
    from ..core import kavsak_cozumu as kc
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    yesil, gri, kirmizi = QColor(22, 163, 74), QColor(156, 163, 175), QColor(220, 38, 38)

    def cizgi(x1, y1, x2, y2, w, c=None, kesik=False):
        k = QPen(QColor(renk) if c is None else c)
        k.setWidthF(w)
        k.setCapStyle(Qt.PenCapStyle.FlatCap)
        if kesik:
            k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def dolgu(c):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)

    if kod == kc.SAG_GIRIS_CIKIS:  # refüj kesintisiz, yan yol yalnız sağ şeride
        cizgi(0, 32, 48, 32, 18)
        cizgi(20, 0, 20, 24, 10)
        cizgi(0, 32, 48, 32, 4, yesil)
        dolgu(QColor(renk))
        p.drawPolygon(QPolygonF([QPointF(30, 14), QPointF(42, 20), QPointF(30, 26)]))
    elif kod == kc.KANALIZE:  # T kavşak, yan kolda damla adası
        cizgi(0, 32, 48, 32, 14)
        cizgi(24, 0, 24, 26, 16)
        dolgu(yesil)
        p.drawPolygon(QPolygonF([QPointF(20, 22), QPointF(28, 22), QPointF(24, 6)]))
        p.drawEllipse(QRectF(19.5, 17.5, 9, 9))
    elif kod == kc.DONEL:  # halka, merkez ada, ayırıcı adalar
        cizgi(0, 24, 48, 24, 10)
        cizgi(24, 0, 24, 48, 10)
        dolgu(QColor(renk))
        p.drawEllipse(QRectF(7, 7, 34, 34))
        dolgu(yesil)
        p.drawEllipse(QRectF(15, 15, 18, 18))
        for x1, y1, x2, y2, x3, y3 in ((22, 1, 26, 1, 24, 6), (22, 47, 26, 47, 24, 42),
                                         (1, 22, 1, 26, 6, 24), (47, 22, 47, 26, 42, 24)):
            p.drawPolygon(QPolygonF([QPointF(x1, y1), QPointF(x2, y2), QPointF(x3, y3)]))
    elif kod == kc.KATLI:  # üstteki yol kesintisiz, alttaki altından geçer
        cizgi(24, 0, 24, 48, 12, gri)
        cizgi(0, 24, 48, 24, 14)
        cizgi(0, 15, 48, 15, 3, QColor(255, 255, 255))
        cizgi(0, 33, 48, 33, 3, QColor(255, 255, 255))
        cizgi(0, 13, 48, 13, 2)
        cizgi(0, 35, 48, 35, 2)
    elif kod == KALDIR:  # tam erişimli kavşağa dön
        cizgi(0, 30, 48, 30, 14)
        cizgi(24, 0, 24, 24, 14)
        k = QPen(kirmizi)
        k.setWidthF(4)
        k.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(k)
        p.drawLine(QPointF(32, 4), QPointF(44, 16))
        p.drawLine(QPointF(44, 4), QPointF(32, 16))
    elif kod == ARALIK:  # ana yolda iki kavşak arası ölçü
        cizgi(0, 30, 48, 30, 12)
        cizgi(10, 18, 10, 30, 8)
        cizgi(38, 18, 38, 30, 8)
        k = QPen(QColor(renk))
        k.setWidthF(2)
        p.setPen(k)
        p.drawLine(QPointF(10, 8), QPointF(38, 8))
        dolgu(QColor(renk))
        p.drawPolygon(QPolygonF([QPointF(10, 8), QPointF(16, 4), QPointF(16, 12)]))
        p.drawPolygon(QPolygonF([QPointF(38, 8), QPointF(32, 4), QPointF(32, 12)]))
    p.end()
    return QIcon(pm)

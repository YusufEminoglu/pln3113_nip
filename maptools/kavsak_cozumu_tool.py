# -*- coding: utf-8 -*-
"""Kavşak çözümü aracı: bir düğüme tıklayıp kavşak tipini uygular ya da kaldırır."""
from __future__ import annotations

from qgis.core import QgsCoordinateTransform, QgsProject
from qgis.gui import QgsMapTool, QgsVertexMarker
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

KALDIR = "KALDIR"  # araç kipi: düğümdeki çözümü kaldır, varsayılan tam erişimli kavşağa dön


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
        self.mesaj.emit(f"{self.ad()}: kavşak düğümüne tıklayın. Esc: kapat.")

    def deactivate(self):
        if self.isaret is not None:
            self.canvas.scene().removeItem(self.isaret)
            self.isaret = None
        super().deactivate()

    def _yolorta(self):
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        return None if eksik else katmanlar["Yolorta"]

    def _donusum(self, yolorta, ters=False):
        harita = self.canvas.mapSettings().destinationCrs()
        a, b = (yolorta.crs(), harita) if ters else (harita, yolorta.crs())
        return QgsCoordinateTransform(a, b, QgsProject.instance())

    def _dugum(self, nokta_harita):
        from ..core.kavsak_cozumu import dugum_bul
        yolorta = self._yolorta()
        if yolorta is None:
            return None, None
        nokta = self._donusum(yolorta).transform(nokta_harita)
        tolerans = max(15.0, self.canvas.mapUnitsPerPixel() * 12)
        return yolorta, dugum_bul(yolorta, nokta, tolerans)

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
     "Yan yol ekseninden 1 m sola (ana yola giden sürücünün soluna)."),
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
    ("dis_cap", "Dıştan dışa çap (m)", 20.0, 80.0,
     "Tek şeritli dönel kavşak: Almanya 26-50 m, ABD 27-55 m, Fransa 30-50 m."),
    ("dolasim", "Dolaşım yolu genişliği (m)", 4.0, 12.0, "Tek şeritli dönel kavşakta 5-7 m."),
    ("giris_yaricap", "Giriş / çıkış yarıçapı (m)", 5.0, 40.0, "Tek şeritli dönel kavşakta 10-30 m."),
    ("ayirici_uzunluk", "Ayırıcı ada uzunluğu (m)", 5.0, 60.0, "En az 15 m."),
    ("ayirici_genislik", "Ayırıcı ada baş genişliği (m)", 1.0, 8.0, "Yaya sığınağı için en az 2 m."),
    ("ayirici_bas", "Ayırıcı adanın dolaşım yoluna uzaklığı (m)", 0.0, 5.0, "Ada başı dolaşım yolunun dış kenarından."),
)


def donel_olculeri(parent=None) -> dict | None:
    """Dönel kavşak ölçüleri penceresi; son girilen değerler hatırlanır. İptal edilirse None."""
    from qgis.core import QgsSettings
    from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout
    from ..core.kavsak_cozumu import DONEL_VARSAYILAN
    ayar = QgsSettings()
    pencere = QDialog(parent)
    pencere.setWindowTitle("Dönel kavşak ölçüleri")
    lay = QVBoxLayout(pencere)
    form = QFormLayout()
    kutular = {}
    for ad, etiket, en_az, en_cok, ipucu in _DONEL_ALANLARI:
        kutu = QDoubleSpinBox()
        kutu.setRange(en_az, en_cok)
        kutu.setDecimals(1)
        kutu.setSingleStep(0.5)
        kutu.setSuffix(" m")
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
    lay.addWidget(dugmeler)
    if pencere.exec() != QDialog.DialogCode.Accepted:
        return None
    olculer = {ad: kutu.value() for ad, kutu in kutular.items()}
    for ad, deger in olculer.items():
        ayar.setValue(_DONEL_AYAR + ad, deger)
    return olculer

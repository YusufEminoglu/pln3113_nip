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

    def __init__(self, iface, tip: str):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.tip = tip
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
        try:
            yolorta, dugum = self._dugum(e.mapPoint())
            if dugum is None:
                raise ValueError("Yakında bir kavşak düğümü yok (en az üç yol kolunun buluştuğu nokta).")
            if self.tip == KALDIR:
                if kc.cozum_kaldir(dugum):
                    self.iface.messageBar().pushSuccess("Kavşak çözümü", "Çözüm kaldırıldı; düğüm tam erişimli kavşak.")
                else:
                    self.iface.messageBar().pushInfo("Kavşak çözümü", "Bu düğümde atanmış çözüm yok.")
            else:
                s = kc.cozum_ata(self.tip, dugum)
                metin = f"{kc.TIPLER[self.tip]} uygulandı."
                if s["uyari"]:
                    self.iface.messageBar().pushWarning("Kavşak çözümü", metin + " " + " ".join(s["uyari"]))
                else:
                    self.iface.messageBar().pushSuccess("Kavşak çözümü", metin)
        except Exception as exc:  # öğrenciye ileti çubuğunda
            self.iface.messageBar().pushWarning("Kavşak çözümü", str(exc))
        self.canvas.refresh()

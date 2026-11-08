# -*- coding: utf-8 -*-
"""Yol genişlik sembolünü elle ekleme ve kaldırma araçları, panel düğmelerinin simgeleri.

Ekle: tıklanan yere en yakın yol aksına, tıklanan noktada sembol konur (elle eklenen sembol
otomatik atamada korunur). Kaldır: tıklanan sembol kaldırılır ve otomatik atama onu bir daha
koymaz. Araç açık kaldıkça tıklamaya devam edilir; Esc ya da düğme aracı kapatır.
"""
from __future__ import annotations

from qgis.core import QgsCoordinateTransform, QgsPointXY, QgsProject
from qgis.gui import QgsMapTool
from qgis.PyQt.QtCore import QPointF, QRectF, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

YAKALAMA_PIKSEL = 14


class YolSembolAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface, ekle: bool):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.ekle = ekle
        self.yolorta = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def activate(self):
        super().activate()
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            self.iface.messageBar().pushWarning("Yol genişlik sembolü",
                                                "Projede bulunamayan katman: " + ", ".join(eksik))
            self.canvas.unsetMapTool(self)
            return
        self.yolorta = katmanlar["Yolorta"]
        self.mesaj.emit("Yol aksına tıklayın: oraya genişlik sembolü konur. Esc: kapat" if self.ekle else
                        "Kaldırılacak genişlik sembolüne tıklayın. Esc: kapat")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.canvas.unsetMapTool(self)

    def canvasReleaseEvent(self, e):
        if self.yolorta is None or e.button() != Qt.MouseButton.LeftButton:
            return
        from ..core.mpyy_road import sembol_kaldir, sembol_koy
        nokta = QgsPointXY(e.mapPoint())
        hedef_krs = self.yolorta.crs()
        tuval_krs = self.canvas.mapSettings().destinationCrs()
        if tuval_krs != hedef_krs:
            nokta = QgsCoordinateTransform(tuval_krs, hedef_krs, QgsProject.instance()).transform(nokta)
        tol = YAKALAMA_PIKSEL * self.canvas.mapUnitsPerPixel()
        if self.ekle:
            tol = max(tol, 1.0)
        else:  # sembolün içine tıklamak yeter: yarıçapı en geniş yolda bile birkaç on metre
            tol = max(tol, 25.0)
        try:
            fid = (sembol_koy if self.ekle else sembol_kaldir)(self.yolorta, nokta, tol)
        except Exception as exc:  # öğrenciye mesaj çubuğunda
            self.iface.messageBar().pushWarning("Yol genişlik sembolü", str(exc))
            return
        if fid is None:
            self.mesaj.emit("Yakında yol aksı yok." if self.ekle else "Yakında genişlik sembolü yok.")
        else:
            self.mesaj.emit("Sembol eklendi." if self.ekle else "Sembol kaldırıldı.")


def sembol_simgesi(tur: str, renk: str = "#1f2937") -> QIcon:
    """Panel düğmeleri için küçük simgeler: ata (daire ve sayı), göster, gizle, ekle, kaldır."""
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.0)
    p.setPen(kalem)
    if tur in ("ata", "ekle", "kaldir"):
        p.drawEllipse(QRectF(5, 5, 38, 38) if tur == "ata" else QRectF(3, 9, 30, 30))
    if tur == "ata":
        yazi = QFont("Arial")
        yazi.setPixelSize(17)
        yazi.setBold(True)
        p.setFont(yazi)
        p.drawText(QRectF(5, 5, 38, 38), Qt.AlignmentFlag.AlignCenter, "12")
    elif tur in ("ekle", "kaldir"):
        yazi = QFont("Arial")
        yazi.setPixelSize(13)
        yazi.setBold(True)
        p.setFont(yazi)
        p.drawText(QRectF(3, 9, 30, 30), Qt.AlignmentFlag.AlignCenter, "12")
        kalem.setWidthF(4.0)
        p.setPen(kalem)
        p.drawLine(QPointF(32, 10), QPointF(46, 10))
        if tur == "ekle":
            p.drawLine(QPointF(39, 3), QPointF(39, 17))
    elif tur in ("goster", "gizle"):
        from qgis.PyQt.QtGui import QPainterPath
        yol = QPainterPath()
        yol.moveTo(4, 24)
        yol.quadTo(24, 4, 44, 24)
        yol.quadTo(24, 44, 4, 24)
        p.drawPath(yol)
        p.drawEllipse(QRectF(17, 17, 14, 14))
        if tur == "gizle":
            kalem.setWidthF(4.0)
            p.setPen(kalem)
            p.drawLine(QPointF(8, 40), QPointF(40, 8))
    p.end()
    return QIcon(pm)

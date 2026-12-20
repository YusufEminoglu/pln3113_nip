# -*- coding: utf-8 -*-
"""Kavşak / Aks Taşı: var olan yol ağını tutup kaydırma.

Bir kavşağa tıklayıp sürükleyince oradan geçen bütün Yolorta aksları o noktada birlikte
kayar; aksın başka bir yerine tıklayıp sürükleyince o noktaya düğüm eklenir ve aks
oradan bükülür. Bırakınca yalnız değişen aksların çevresi yeniden kurulur: platform,
kavşaklar, ada kenarları ve adalar yeni şekle uyar. Esc sürüklemeyi iptal eder.

İmleç gezinirken tutulacak yer, araç açıkken bir kez kurulan aks dizininden bulunur (her harekette
katman sorgulanmaz); yol katmanı değişince dizin yeniden kurulur. Tıklama katmanın kendisinden okur.
"""
from __future__ import annotations

from contextlib import suppress

from qgis.core import QgsCoordinateTransform, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ..core.guvenli_dizin import dizine_ekle
from ..core.mpyy_road import hedefleri_tasi, profil_alanlardan, tasima_hedefleri, yari_genislik
from .kavsak_cozumu_tool import KatmanIzi

TUTMA_PIKSEL = 12


class KavsakTasimaAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.yolorta = None
        self.rb_aks = None
        self.rb_tutamak = None
        self._hedef = None  # (tutulan nokta, tür, hedefler, eski geometriler)
        self._dizin = None  # gezinme için aks dizini: (fid -> geometri, uzamsal dizin)
        self._donusumler = None  # (harita -> katman, katman -> harita)
        self._iz = KatmanIzi(self._unut, self._yol_silindi)

    # -- yaşam döngüsü -------------------------------------------------
    def activate(self):
        super().activate()
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            self.iface.messageBar().pushWarning(
                "Kavşak / Aks Taşı", "Projede bulunamayan katman: " + ", ".join(eksik))
            self.canvas.unsetMapTool(self)
            return
        self.yolorta = katmanlar["Yolorta"]
        self.rb_aks = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.LineGeometry)
        self.rb_aks.setColor(QColor(220, 38, 38))
        self.rb_aks.setWidth(2)
        self.rb_tutamak = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PointGeometry)
        self.rb_tutamak.setColor(QColor(220, 38, 38))
        self.rb_tutamak.setIconSize(12)
        self.rb_tutamak.setWidth(3)
        # Aks dizini ve dönüşümler yol katmanı (KRS'si dahil), proje, dönüşüm bağlamı ya da tuvalin KRS'si
        # değişince unutulur; yol katmanı silinirse araç boşta kalır.
        self._iz.bagla(getattr(self.yolorta, "layer", self.yolorta))
        self.canvas.destinationCrsChanged.connect(self._unut)
        self._unut()
        self.mesaj.emit("✥ Kavşağa ya da aksın bir yerine tıklayıp sürükleyin; bırakınca ağ güncellenir. "
                        "Esc: iptal")

    def deactivate(self):
        self._hedef = None
        self._iz.coz()
        with suppress(TypeError, RuntimeError):
            self.canvas.destinationCrsChanged.disconnect(self._unut)
        self._unut()
        for rb in (self.rb_aks, self.rb_tutamak):
            if rb is not None:
                self.canvas.scene().removeItem(rb)
        self.rb_aks = self.rb_tutamak = None
        super().deactivate()

    def _unut(self, *_):
        self._dizin = None
        self._donusumler = None

    def _yol_silindi(self):
        """Yol katmanı projeden kaldırıldı (silindi): tutulan aks bırakılır, araç tıklamaları yok sayar."""
        self.yolorta = None
        self._hedef = None
        self._temizle()

    # -- koordinatlar ----------------------------------------------------
    def _donusum_cifti(self):
        if self._donusumler is not None:
            return self._donusumler
        harita, katman = self.canvas.mapSettings().destinationCrs(), self.yolorta.crs()
        cift = (QgsCoordinateTransform(harita, katman, QgsProject.instance()),
                QgsCoordinateTransform(katman, harita, QgsProject.instance()))
        if self._iz.katman is not None:  # yalnız araç etkinken (sinyaller bağlıyken) saklanır
            self._donusumler = cift
        return cift

    def _katmana(self):
        return self._donusum_cifti()[0]

    def _haritaya(self):
        return self._donusum_cifti()[1]

    def _nokta_ve_tolerans(self, event):
        harita = self.toMapCoordinates(event.pos())
        donusum = self._katmana()
        nokta = donusum.transform(harita)
        yan = donusum.transform(QgsPointXY(harita.x() + TUTMA_PIKSEL * self.canvas.mapUnitsPerPixel(), harita.y()))
        return nokta, max(nokta.distance(yan), 0.01)

    def _yakin_akslar(self, nokta, tol):
        kutu = QgsGeometry.fromPointXY(nokta).buffer(tol, 4).boundingBox()
        istek = QgsFeatureRequest().setFilterRect(kutu).setSubsetOfAttributes([])
        return {f.id(): f.geometry() for f in self.yolorta.getFeatures(istek) if f.hasGeometry()}

    def _yakin_akslar_dizinden(self, nokta, tol):
        """_yakin_akslar ile aynı aks kümesi (kutuya değen akslar), araç açıkken bir kez kurulan dizinden."""
        if self._dizin is None:
            from qgis.core import QgsSpatialIndex
            geometriler = {f.id(): QgsGeometry(f.geometry()) for f in self.yolorta.getFeatures(
                QgsFeatureRequest().setNoAttributes()) if f.hasGeometry()}
            dizin = QgsSpatialIndex()
            for fid, g in geometriler.items():
                dizine_ekle(dizin, fid, g.boundingBox())
            if self._iz.katman is None:  # araç etkin değil: dizin saklanmaz
                return {fid: geometriler[fid] for fid in sorted(dizin.intersects(
                    QgsGeometry.fromPointXY(nokta).buffer(tol, 4).boundingBox()))}
            self._dizin = (geometriler, dizin)
        geometriler, dizin = self._dizin
        kutu = QgsGeometry.fromPointXY(nokta).buffer(tol, 4).boundingBox()
        return {fid: geometriler[fid] for fid in sorted(dizin.intersects(kutu))}

    # -- olaylar -------------------------------------------------------
    def canvasMoveEvent(self, event):
        if self.rb_aks is None or self.yolorta is None:
            return
        nokta, tol = self._nokta_ve_tolerans(event)
        if self._hedef is None:
            tutamak, _tur, hedefler = tasima_hedefleri(self._yakin_akslar_dizinden(nokta, tol), nokta, tol)
            self.rb_tutamak.reset(QgsWkbTypes.GeometryType.PointGeometry)
            if tutamak is not None and hedefler:
                self.rb_tutamak.addPoint(self._haritaya().transform(tutamak))
            return
        self._onizle(nokta)

    def canvasPressEvent(self, event):
        if self.rb_aks is None or self.yolorta is None or event.button() != Qt.MouseButton.LeftButton:
            return
        nokta, tol = self._nokta_ve_tolerans(event)
        akslar = self._yakin_akslar(nokta, tol)
        tutamak, tur, hedefler = tasima_hedefleri(akslar, nokta, tol)
        if not hedefler:
            return
        self._hedef = (tutamak, tur, hedefler, {fid: QgsGeometry(akslar[fid]) for fid, _g, _n in hedefler})

    def canvasReleaseEvent(self, event):
        if self._hedef is None or self.yolorta is None or event.button() != Qt.MouseButton.LeftButton:
            return
        nokta, _tol = self._nokta_ve_tolerans(event)
        hedef, self._hedef = self._hedef, None
        self._temizle()
        if nokta.distance(hedef[0]) < 0.01:
            return
        self.uygula(hedef, nokta)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._hedef is not None:
            self._hedef = None
            self._temizle()
            self.mesaj.emit("✥ Taşıma iptal edildi.")
            event.accept()

    # -- çizim ve uygulama -----------------------------------------------
    def _temizle(self):
        if self.rb_aks is not None:
            self.rb_aks.reset(QgsWkbTypes.GeometryType.LineGeometry)
        if self.rb_tutamak is not None:
            self.rb_tutamak.reset(QgsWkbTypes.GeometryType.PointGeometry)

    def _onizle(self, nokta):
        self.rb_aks.reset(QgsWkbTypes.GeometryType.LineGeometry)
        haritaya = self._haritaya()
        for g in hedefleri_tasi(self._hedef[2], nokta).values():
            g = QgsGeometry(g)
            g.transform(haritaya)
            self.rb_aks.addGeometry(g, None)

    def uygula(self, hedef, yeni: QgsPointXY) -> dict:
        """Aksları taşır ve değişen aksların çevresini yeniden kurar (tek düzenleme adımı)."""
        from .yol_agi_izleyici import izleme_disi, yol_agini_guncelle
        from ..core.mpyy_road import ENKESIT_ALANLARI
        _tutamak, tur, hedefler, eski_geometriler = hedef
        katman = getattr(self.yolorta, "layer", self.yolorta)
        # Yalnız enkesit alanları okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
        adlar = [a for a in ENKESIT_ALANLARI if katman.fields().indexOf(a) >= 0]
        istek = QgsFeatureRequest().setFilterFids(list(eski_geometriler)).setSubsetOfAttributes(adlar, katman.fields())
        eski = {}
        for f in self.yolorta.getFeatures(istek):
            try:
                yari = yari_genislik(profil_alanlardan(f))
            except ValueError:
                yari = 0.0
            eski[f.id()] = (eski_geometriler[f.id()], yari)
        yeni_geometriler = hedefleri_tasi(hedefler, yeni)
        with izleme_disi():  # canlı izleyici bu değişikliği ayrıca kurmasın; aşağıda kurulur
            acildi = not katman.isEditable()
            if acildi and not katman.startEditing():
                raise ValueError(f"{katman.name()} düzenlemeye açılamadı.")
            katman.beginEditCommand("Kavşak / aks taşı")
            for fid, g in yeni_geometriler.items():
                if QgsWkbTypes.isMultiType(katman.wkbType()):
                    g.convertToMultiType()
                if not katman.changeGeometry(fid, g):
                    katman.destroyEditCommand()
                    if acildi:
                        katman.rollBack()
                    self.iface.messageBar().pushCritical(
                        "Kavşak / Aks Taşı", f"Aks {fid} taşınamadı: {katman.name()} katmanına yazılamadı. Ağ değiştirilmedi.")
                    return {}
            katman.endEditCommand()
            if acildi and not katman.commitChanges():
                hata = "; ".join(katman.commitErrors())
                katman.rollBack()
                raise ValueError(f"{katman.name()} kaydedilemedi: {hata}")
        try:
            sonuc = yol_agini_guncelle(eski=eski)
        except Exception as exc:  # öğrenciye ileti çubuğunda gösterilir
            self.iface.messageBar().pushWarning("Kavşak / Aks Taşı", f"Yol ağı güncellenemedi: {exc}")
            return {}
        ne = "Kavşak" if tur == "kavsak" else "Aks"
        self.iface.messageBar().pushSuccess(
            "Kavşak / Aks Taşı", f"{ne} taşındı ({len(yeni_geometriler)} aks); {sonuc.get('kavsak', 0)} kavşak "
                                 f"yeniden kuruldu, {sonuc.get('guncellenen_ada', 0)} ada yeni şekline uydu.")
        return sonuc

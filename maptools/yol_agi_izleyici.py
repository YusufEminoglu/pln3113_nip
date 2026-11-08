# -*- coding: utf-8 -*-
"""Yol aksı düzenlenince yol ağını ve adaları güncel tutar.

QGIS'in Düğüm Aracı ile bir Yolorta düğümü taşınınca, eklenince ya da silinince, yolun
enkesit alanları değişince ya da bir yol silinince platform, kavşaklar, ada kenarları ve
yollara bağlı adalar akslardan yeniden kurulur. Aks planın iskeletidir; plan kurgusu
düğüm sürükleyerek değiştirilebilir.
"""
from __future__ import annotations

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsProject
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal

ENKESIT_ALANLARI = {"YolGenisligi", "SolSeritSayisi", "SagSeritSayisi", "SeritGenisligi", "RefujGenisligi",
                    "SolKaldirimGenisligi", "SagKaldirimGenisligi"}


def _katmanlar(project=None):
    """(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir) ya da None."""
    from ..core.nip_birlesik import birlesik_katman
    from ..core.nip_checks import MOSAIC_TYPES
    from ..core.nip_workspace import find_mpyy_layer
    from .mpyy_road_tool import MpyyYolCizimAraci

    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return None
    alan = birlesik_katman("alan", project)
    birlesik = alan is not None and getattr(katmanlar["Yolorta"], "layer", None) is not None
    if birlesik:
        mozaik = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
        suzgec = f"\"mpyy_tur\" IN ({mozaik}) OR coalesce(\"mpyy_tur\", '') = ''"
        sinirlar = [f.geometry() for f in alan.getFeatures(
            QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'PlanSiniri'")) if f.hasGeometry()]
        adalar = alan
    else:
        # Resmî şemada adalar fonksiyon tablolarına dağılmıştır; yalnız yol ağı kurulur.
        katman = find_mpyy_layer("PlanSiniri", project)
        sinirlar = [f.geometry() for f in katman.getFeatures() if f.hasGeometry()] if katman is not None else []
        adalar, suzgec = None, None
    sinir = QgsGeometry.unaryUnion(sinirlar) if sinirlar else None
    return katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"], katmanlar["AdaKenari"], adalar, suzgec, sinir


def yol_agini_guncelle(project=None) -> dict:
    """Projedeki MPYY yol ağını akslardan yeniden kurar (panel düğmesi ve izleyici)."""
    from ..core.mpyy_road import yol_agini_yeniden_kur
    k = _katmanlar(project)
    if k is None:
        raise ValueError("MPYY yol katmanları (Yolorta, DigerYolNesneleri, AdaKenari) projede bulunamadı.")
    yolorta, diger, ada_kenari, adalar, suzgec, sinir = k
    return yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, suzgec, sinir)


class YolAgiIzleyici(QObject):
    """Yolorta katmanını dinler; aks değişikliğinden kısa süre sonra ağı yeniden kurar."""

    guncellendi = pyqtSignal(dict)
    hata = pyqtSignal(str)

    def __init__(self, parent=None, gecikme_ms: int = 400):
        super().__init__(parent)
        self._zamanlayici = QTimer(self)
        self._zamanlayici.setSingleShot(True)
        self._zamanlayici.setInterval(gecikme_ms)
        self._zamanlayici.timeout.connect(self._calistir)
        self._katman = None
        self._yol_idleri = set()
        self._kuruluyor = False
        self._acik = False

    # -- bağlantı ---------------------------------------------------------
    def etkin(self, acik: bool) -> None:
        self._acik = acik
        proje = QgsProject.instance()
        if acik:
            proje.layersAdded.connect(self._yeniden_bagla)
            self._yeniden_bagla()
        else:
            try:
                proje.layersAdded.disconnect(self._yeniden_bagla)
            except (TypeError, RuntimeError):
                pass
            self._coz()

    def _yeniden_bagla(self, *_):
        k = _katmanlar()
        katman = getattr(k[0], "layer", k[0]) if k else None
        if katman is self._katman:
            return
        self._coz()
        if katman is None:
            return
        self._katman = katman
        katman.geometryChanged.connect(self._geometri)
        katman.attributeValueChanged.connect(self._nitelik)
        katman.featureDeleted.connect(self._silindi)
        katman.willBeDeleted.connect(self._coz)
        self._yollari_say()

    def _coz(self, *_):
        katman, self._katman = self._katman, None
        if katman is None:
            return
        for sinyal, yuva in ((katman.geometryChanged, self._geometri), (katman.attributeValueChanged, self._nitelik),
                             (katman.featureDeleted, self._silindi), (katman.willBeDeleted, self._coz)):
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass

    # -- olaylar ----------------------------------------------------------
    def _yol_mu(self, fid) -> bool:
        katman = self._katman
        if katman is None:
            return False
        i = katman.fields().indexOf("mpyy_tur")
        if i < 0:
            return True  # resmî şemada katmanın kendisi Yolorta
        return katman.getFeature(fid).attribute(i) == "Yolorta"

    def _yollari_say(self):
        katman = self._katman
        i = katman.fields().indexOf("mpyy_tur") if katman is not None else -1
        istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry)
        if i >= 0:
            istek.setFilterExpression("\"mpyy_tur\" = 'Yolorta'")
        self._yol_idleri = {f.id() for f in katman.getFeatures(istek)} if katman is not None else set()

    def _geometri(self, fid, *_):
        if not self._kuruluyor and self._yol_mu(fid):
            self._zamanlayici.start()

    def _nitelik(self, fid, alan_no, *_):
        if self._kuruluyor or self._katman is None:
            return
        if self._katman.fields().at(alan_no).name() in ENKESIT_ALANLARI and self._yol_mu(fid):
            self._zamanlayici.start()

    def _silindi(self, fid):
        if not self._kuruluyor and fid in self._yol_idleri:
            self._zamanlayici.start()

    def _calistir(self):
        if not self._acik or self._kuruluyor:
            return
        self._kuruluyor = True
        try:
            sonuc = yol_agini_guncelle()
        except Exception as exc:  # öğrenciye mesaj çubuğunda gösterilir
            self.hata.emit(str(exc))
        else:
            self.guncellendi.emit(sonuc)
        finally:
            self._kuruluyor = False
            self._yollari_say()

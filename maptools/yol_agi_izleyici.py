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

_IZLEME_DISI = [0]


class izleme_disi:
    """Bu bağlamda yapılan aks değişikliklerini canlı izleyici kurmaz (değişikliği yapan
    araç ağı kendisi kurar: Kavşak / Aks Taşı)."""

    def __enter__(self):
        _IZLEME_DISI[0] += 1
        return self

    def __exit__(self, *_):
        _IZLEME_DISI[0] -= 1
        return False


SINIRDA_KES_OZELLIGI = ("pln3113", "yollari_sinirda_kes")


def ag_durumu(project=None) -> str | None:
    """Eski sürümle çizilmiş ya da onarım isteyen yol ağı için uyarı metni; sorun yoksa None.
    Akslar var ama platform yoksa, ya da akslar kesişimlerde bölünmemişse (eski sürüm)."""
    from ..core.mpyy_road import _kesim_noktalari
    k = _katmanlar(project)
    if k is None:
        return None
    yolorta, diger = k[0], k[1]
    akslar = [f.geometry() for f in yolorta.getFeatures(QgsFeatureRequest().setNoAttributes()) if f.hasGeometry()]
    if not akslar:
        return None
    if next(diger.getFeatures(QgsFeatureRequest().setNoAttributes().setLimit(1)), None) is None:
        return "Yol aksları var ama yol platformu yok."
    from qgis.core import QgsSpatialIndex, QgsFeature
    dizin = QgsSpatialIndex()
    for i, g in enumerate(akslar):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    bolunmemis = sum(1 for i, g in enumerate(akslar)
                     if _kesim_noktalari(g, [akslar[j] for j in dizin.intersects(g.boundingBox()) if j != i]))
    if bolunmemis:
        return f"{bolunmemis} yol aksı kesişimlerde bölünmemiş (eski sürümle çizilmiş)."
    return None


ENKESIT_ALANLARI = {"YolGenisligi", "SolSeritSayisi", "SagSeritSayisi", "SeritGenisligi", "RefujGenisligi", "KoseYaricapi", "DonusCebi",
                    "SolKaldirimGenisligi", "SagKaldirimGenisligi"}


def _katmanlar(project=None):
    """(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir) ya da None."""
    from ..core.nip_birlesik import birlesik_katman
    from ..core.nip_checks import MOSAIC_TYPES
    from ..core.nip_workspace import find_mpyy_layer
    from .mpyy_road_tool import MpyyYolCizimAraci, resmi_ada_katmanlari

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
        # Resmî şemada adalar fonksiyon tablolarına ve "İmar Adaları" ara katmanına dağılmıştır.
        katman = find_mpyy_layer("PlanSiniri", project)
        sinirlar = [f.geometry() for f in katman.getFeatures() if f.hasGeometry()] if katman is not None else []
        adalar, suzgec = resmi_ada_katmanlari(project), None
    sinir = QgsGeometry.unaryUnion(sinirlar) if sinirlar else None
    return katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"], katmanlar["AdaKenari"], adalar, suzgec, sinir


def yol_agini_guncelle(project=None, eski: dict | None = None) -> dict:
    """Projedeki MPYY yol ağını akslardan yeniden kurar (panel düğmesi ve izleyici).

    ``eski`` verilirse (değişen aks fid'i -> (eski geometri, eski yarı genişlik)) yalnız
    değişen aksların çevresi yeniden kurulur; verilmezse bütün ağ.
    """
    from ..core.mpyy_road import yol_agini_yeniden_kur, yol_agini_yerel_kur
    from .mpyy_road_tool import imar_adalari_katmani
    k = _katmanlar(project)
    if k is None:
        raise ValueError("MPYY yol katmanları (Yolorta, DigerYolNesneleri, AdaKenari) projede bulunamadı.")
    yolorta, diger, ada_kenari, adalar, suzgec, sinir = k
    # Resmî şemada yolun böldüğü yeni bloklar ara katmana yazılır (fonksiyonu seçilmemiş).
    hedef = (lambda: imar_adalari_katmani(project, ada_kenari.crs())) if isinstance(adalar, list) else None
    project = project or QgsProject.instance()
    kes = project.readBoolEntry(*SINIRDA_KES_OZELLIGI, False)[0]
    if eski:
        sonuc = yol_agini_yerel_kur(yolorta, diger, ada_kenari, eski, adalar, suzgec, sinir, ada_hedefi=hedef,
                                    sinirda_kes=kes)
    else:
        sonuc = yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, suzgec, sinir, ada_hedefi=hedef,
                                      sinirda_kes=kes)
    # Her kesişim düğüm olur, aks düğümden düğüme parçalanır (platform aynı kalır).
    from ..core.mpyy_road import dugumlerde_bol
    with izleme_disi():
        sonuc["bolunen_aks"] = dugumlerde_bol(yolorta, list(eski) if eski else None)["bolunen"]
    return sonuc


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
        self._onbellek = {}  # aks fid -> (geometri, yarı genişlik): değişiklikten önceki hal
        self._degisen = {}  # son kurmadan beri değişen akslar -> eski halleri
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
            self._yollari_say()  # izleyici kapalıyken değişen akslar
            return
        self._coz()
        if katman is None:
            return
        self._katman = katman
        katman.geometryChanged.connect(self._geometri)
        katman.attributeValueChanged.connect(self._nitelik)
        katman.featureDeleted.connect(self._silindi)
        katman.featureAdded.connect(self._eklendi)
        katman.afterCommitChanges.connect(self._yollari_say)
        katman.afterRollBack.connect(self._yollari_say)
        katman.willBeDeleted.connect(self._coz)
        self._yollari_say()

    def _coz(self, *_):
        katman, self._katman = self._katman, None
        if katman is None:
            return
        for sinyal, yuva in ((katman.geometryChanged, self._geometri), (katman.attributeValueChanged, self._nitelik),
                             (katman.featureDeleted, self._silindi), (katman.featureAdded, self._eklendi),
                             (katman.afterCommitChanges, self._yollari_say), (katman.afterRollBack, self._yollari_say),
                             (katman.willBeDeleted, self._coz)):
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass

    # -- olaylar ----------------------------------------------------------
    def _yol_mu(self, fid) -> bool:
        katman = self._katman
        if katman is None:
            return False
        if fid in self._onbellek:
            return True
        i = katman.fields().indexOf("mpyy_tur")
        if i < 0:
            return True  # resmî şemada katmanın kendisi Yolorta
        # Yalnız tür okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
        istek = QgsFeatureRequest(fid).setSubsetOfAttributes([i]).setFlags(QgsFeatureRequest.Flag.NoGeometry)
        f = next(katman.getFeatures(istek), None)
        return f is not None and f.attribute(i) == "Yolorta"

    def _yollari_say(self, *_):
        """Aksların şimdiki hali: bir aks değişince eski hali buradan alınır."""
        if self._kuruluyor:
            return
        from ..core.mpyy_road import ENKESIT_ALANLARI as PROFIL_ALANLARI, profil_alanlardan, yari_genislik
        katman = self._katman
        self._onbellek = {}
        if katman is None:
            return
        alanlar = katman.fields()
        istek = QgsFeatureRequest().setSubsetOfAttributes(
            [a for a in PROFIL_ALANLARI + ("mpyy_tur",) if alanlar.indexOf(a) >= 0], alanlar)
        if alanlar.indexOf("mpyy_tur") >= 0:
            istek.setFilterExpression("\"mpyy_tur\" = 'Yolorta'")
        for f in katman.getFeatures(istek):
            if not f.hasGeometry():
                continue
            try:
                yari = yari_genislik(profil_alanlardan(f))
            except ValueError:
                yari = 0.0
            self._onbellek[f.id()] = (QgsGeometry(f.geometry()), yari)

    def _eklendi(self, fid):
        """Yeni aks önbelleğe girer. QGIS'in çizim araçlarıyla (ya da yapıştırarak) eklenen aksın
        çevresi kurulur; MPYY Yol Çiz ve yol motoru platformu kendisi yazar."""
        from ..core.mpyy_road import _TOPLU
        if self._kuruluyor or not self._yol_mu(fid):
            return
        if _TOPLU[0] == 0 and _IZLEME_DISI[0] == 0:
            self._degisen.setdefault(fid, (None, 0.0))
            self._zamanlayici.start()
        from ..core.mpyy_road import ENKESIT_ALANLARI as PROFIL_ALANLARI, profil_alanlardan, yari_genislik
        alanlar = self._katman.fields()
        istek = QgsFeatureRequest(fid).setSubsetOfAttributes(
            [a for a in PROFIL_ALANLARI if alanlar.indexOf(a) >= 0], alanlar)
        f = next(self._katman.getFeatures(istek), None)
        if f is None or not f.hasGeometry():
            return
        try:
            yari = yari_genislik(profil_alanlardan(f))
        except ValueError:
            yari = 0.0
        self._onbellek[fid] = (QgsGeometry(f.geometry()), yari)

    def _degisti(self, fid):
        # Aksın son kurmadan önceki hali; önbellekte yoksa (eski hali bilinmiyor) tam kurma.
        if _IZLEME_DISI[0]:
            return
        self._degisen.setdefault(fid, self._onbellek.get(fid))
        self._zamanlayici.start()

    def _geometri(self, fid, *_):
        if not self._kuruluyor and self._yol_mu(fid):
            self._degisti(fid)

    def _nitelik(self, fid, alan_no, *_):
        if self._kuruluyor or self._katman is None:
            return
        if self._katman.fields().at(alan_no).name() in ENKESIT_ALANLARI and self._yol_mu(fid):
            self._degisti(fid)

    def _silindi(self, fid):
        if not self._kuruluyor and fid in self._onbellek:
            self._degisti(fid)

    def _calistir(self):
        if not self._acik or self._kuruluyor:
            return
        self._kuruluyor = True
        degisen, self._degisen = self._degisen, {}
        # Eski hali bilinmeyen aks (önbellekten önce eklenmiş) varsa bütün ağ kurulur.
        eski = None if not degisen or any(v is None for v in degisen.values()) else degisen
        try:
            sonuc = yol_agini_guncelle(eski=eski)
        except Exception as exc:  # öğrenciye mesaj çubuğunda gösterilir
            self.hata.emit(str(exc))
        else:
            self.guncellendi.emit(sonuc)
        finally:
            self._kuruluyor = False
            self._yollari_say()

# -*- coding: utf-8 -*-
"""Ağ hizmet alanı (pedshed): yürüme eşiğinde erişilen yol ağından üretilen alan.

Ağ sayfasının "4. İzokron" aracı (algorithms/alg_service_areas.py) ile İrdeleme ve Plan Çiz "Donatı
erişimi" aynı yapıyı kullanır; poligon kurma kuralı bir tane, burada durur:

1. Donatının servis noktası (ön cephe, core/on_cephe.py) en yakın yol kenarına oturtulur; bağlanma
   mesafesi yürümeye eklenir.
2. Çok kaynaklı Dijkstra ağı eşikte (yer metresi) keser (planx_engine.paths); kenarların erişilen aralıkları
   ve kesik uçları kırpılarak yol parçaları çıkarılır (planx_engine.isochrone): yol, yürüme mesafesinin
   bittiği noktada biter.
3. Poligon (yöntem): ``0`` yol tamponu (varsayılan; erişilen parçalar ``tampon_m`` tamponlanıp birleştirilir),
   ``1`` içbükey zarf, ``2`` dışbükey zarf. Zarf poligon üretemezse yol tamponuna dönülür.
4. Pedshed oranı = ağ havzası alanı / kuş uçuşu daire alanı; 0,40 altı izole sayılır.

Saf işlevler (``havza_geometrisi``, ``hull_geometri``) algoritma ile ortaktır; ``YayaGrafi`` hazırlanmış
yürünebilir akslardan graf, kenar dizini ve bu hesapları kurar.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass

import numpy as np

IZOKRON_BANTLARI_M = (400.0, 800.0, 1200.0)   # 5, 10 ve 15 dakika (4,8 km/sa)
TAMPON_M = 35.0                                # Ağ sayfası yol tamponu varsayılanı
HULL_DETAYI = 0.3                              # içbükey zarf ayrıntısı varsayılanı
PEDSHED_ESIGI = 0.40                           # bunun altı izole
YURUME_HIZI_M_DK = 4800.0 / 60.0
#: Bu uzunluğun (yer metresi) altındaki kırpılmış yol parçaları kayan nokta gürültüsüdür.
MIN_PARCA_M = 1e-3
YONTEMLER = ((0, "Yol tamponu"), (1, "İçbükey zarf"), (2, "Dışbükey zarf"))


def sure_dk(esik_m: float) -> float:
    return round(float(esik_m) / YURUME_HIZI_M_DK, 1)


# ---------------------------------------------------------------------------
# Poligon kurma (algoritma ile ortak)
# ---------------------------------------------------------------------------
def hull_geometri(points_xy, method, detail, buffer_w=25.0):
    """Erişilen noktaların içbükey (``method == 1``) ya da dışbükey zarfı; poligon olmazsa tamponlanır."""
    from qgis.core import QgsGeometry, QgsWkbTypes
    if not points_xy:
        return None
    if len(points_xy) < 3:
        mp = QgsGeometry.fromMultiPointXY(points_xy)
        return mp.buffer(buffer_w, 8)
    mp = QgsGeometry.fromMultiPointXY(points_xy)
    hull = None
    if method == 1:
        with contextlib.suppress(Exception):
            h = mp.concaveHull(float(detail), False)
            if h is not None and not h.isNull() and not h.isEmpty():
                hull = h
    if hull is None or hull.isNull() or hull.isEmpty():
        with contextlib.suppress(Exception):
            hull = mp.convexHull()

    if hull is None or hull.isNull() or hull.isEmpty():
        return mp.buffer(buffer_w, 8)

    # Geometri geçerliliğini onar
    if not hull.isGeosValid():
        with contextlib.suppress(Exception):
            hull = hull.makeValid()

    # Çizgiye veya noktaya dejenere olmuşsa (örneğin tek aks üzerindeki noktalar)
    # MultiPolygon katmanına yazılabilmesi için tamponla alana çevir
    if hull.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
        if hull.isMultipart():
            with contextlib.suppress(Exception):
                parts = [p for p in hull.asGeometryCollection() if p.type() == QgsWkbTypes.GeometryType.PolygonGeometry]
                if parts:
                    hull = QgsGeometry.unaryUnion(parts)
        if hull.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
            hull = hull.buffer(buffer_w, 8)

    return None if hull is None or hull.isNull() or hull.isEmpty() else hull


def parca_geometrileri(polylines, erisilen: dict) -> list:
    """``erisilen``: {kenar: [(lo, hi)]} kesir aralıkları -> yol parçası çizgileri (QgsGeometry)."""
    from qgis.core import QgsGeometry, QgsLineString

    from .planx_engine import isochrone
    out = []
    for e, iv in erisilen.items():
        for lo, hi in iv:
            arr = isochrone.cut_polyline(polylines[e], lo, hi)
            if arr is not None:
                out.append(QgsGeometry(QgsLineString(arr[:, 0].tolist(), arr[:, 1].tolist())))
    return out


def havza_geometrisi(parcalar, tesis_noktalari, esik_birim, birim, yontem=0, tampon_birim=None,
                     hull_detayi=HULL_DETAYI):
    """Erişilen yol parçalarından hizmet alanı poligonu (yoksa None).

    ``esik_birim`` ve ``tampon_birim`` katman biriminde (yer metresi x ``birim``); ``tesis_noktalari``:
    zarf yöntemlerinde noktalara katılan donatı noktaları (QgsPointXY)."""
    from qgis.core import QgsGeometry, QgsPointXY, QgsWkbTypes
    if not parcalar:
        return None
    if tampon_birim is None:
        tampon_birim = TAMPON_M * birim
    geom = None
    if yontem == 0:
        geom = QgsGeometry.unaryUnion([g.buffer(tampon_birim, 8) for g in parcalar])
    else:
        pts = list(tesis_noktalari or [])
        adim = max(esik_birim / 32.0, birim)
        for g in parcalar:
            yogun = g.densifyByDistance(adim)
            pts.extend(QgsPointXY(v.x(), v.y()) for v in yogun.vertices())
        geom = hull_geometri(pts, yontem, hull_detayi, tampon_birim)
        # İçbükey / dışbükey zarf poligon üretemezse yol tamponuna geri dön
        if geom is None or geom.isEmpty() or geom.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
            geom = QgsGeometry.unaryUnion([g.buffer(tampon_birim, 8) for g in parcalar])
    if geom is None or geom.isEmpty():
        return None
    if not geom.isGeosValid():
        with contextlib.suppress(Exception):
            geom = geom.makeValid()
    return geom


# ---------------------------------------------------------------------------
# Yaya grafı
# ---------------------------------------------------------------------------
@dataclass
class HizmetAlani:
    esik_m: float
    geometri: object = None        # QgsGeometry (yol KRS'si) ya da None: hiçbir yol parçası erişilmedi
    alan_m2: float = 0.0
    daire_m2: float = 0.0          # kuş uçuşu mevzuat dairesi (donatı noktaları verilmişse)
    pedshed: float = 0.0           # alan / daire alanı
    yol_uzunlugu_m: float = 0.0    # erişilen yol uzunluğu

    @property
    def izole(self) -> bool:
        return self.pedshed < PEDSHED_ESIGI

    @property
    def durum(self) -> str:
        return "İzole (<0.40)" if self.izole else "Erişilebilir (>=0.40)"


class YayaGrafi:
    """Hazırlanmış yürünebilir akslardan graf (kesişmeler düğümlenir, her yol iki yönlü yürünür).

    ``olcek``: bir yer metresinin katman birimi karşılığı (planx_base.layer_units_per_metre). Graf katman
    biriminde ölçer; bu sınıfın dışarı verdiği mesafeler yer metresidir. Ağ sayfası araçlarının
    ``network_graph(use_prepared_costs=False, use_directions=False)`` grafıyla aynıdır."""

    def __init__(self, akslar, olcek: float = 1.0):
        from .planx_engine import baglanti, graphs
        cizgiler = [np.asarray(p, dtype=np.float64) for p in akslar if len(p) >= 2]
        cizgiler = [p for p in cizgiler if graphs.polyline_length(p) > 1e-6]
        if not cizgiler:
            raise ValueError("Yürünebilir yol aksı yok.")
        self.olcek = float(olcek) if olcek and olcek > 0 else 1.0
        self.parcalar, _sahip, _bolunen = baglanti.node_crossings(cizgiler)
        self.graf = graphs.build_node_graph(self.parcalar)
        self.index = baglanti.EdgeIndex(self.parcalar)

    # -- noktaları ağa bağlama -------------------------------------------
    def baglan(self, noktalar, limit_m: float | None = None):
        """Noktaları en yakın kenara oturtur: ([[(kenar, kesir, bağlanma mesafesi)]], ağ dışı dizinleri)."""
        from .planx_engine.planx_base import PlanXBaseAlgorithm
        sets = [np.asarray([p], dtype=np.float64).reshape(1, 2) for p in noktalar]
        erisim, uzak, _en = PlanXBaseAlgorithm.connect_to_network(self.index, sets, self.olcek, True, limit_m)
        return erisim, uzak

    # -- mesafeler -------------------------------------------------------
    def mesafeler(self, kaynaklar, hedefler, kesme_m: float | None = None):
        """(S, T) en küçük yürüme mesafesi (yer metresi; ulaşılamayan ve kesme ötesi inf).

        ``kaynaklar``: her biri erişim girişleri listesi; ``hedefler``: her biri tek giriş ya da None."""
        from .planx_engine import baglanti
        hedef = [h if h else (-1, 0.0, 0.0) for h in hedefler]
        kesme = None if kesme_m is None else float(kesme_m) * self.olcek
        m = baglanti.source_target_costs(self.graf, self.graf.adj_cost, kaynaklar, hedef, cutoff=kesme)
        return m / self.olcek

    def ana_ag_disi(self, erisimler) -> int:
        """Ana ağ dışındaki (kopuk parçadaki) bağlı nokta sayısı."""
        from .planx_engine import baglanti
        etiket, sayi, ana = baglanti.component_labels(self.graf)
        if sayi <= 1:
            return 0
        return sum(1 for items in erisimler
                   if items and all(etiket[int(self.graf.edge_from[e])] != ana for e, _f, _c in items))

    # -- hizmet alanı ----------------------------------------------------
    def hizmet_alani(self, erisimler, esikler_m, tesis_xy=None, yontem: int = 0, tampon_m: float = TAMPON_M,
                     hull_detayi: float = HULL_DETAYI) -> dict:
        """Donatıların birleşik (en yakın donatı) hizmet alanı her eşik için: {eşik: HizmetAlani}.

        ``erisimler``: donatı başına erişim girişleri [(kenar, kesir, bağlanma mesafesi)]; ``esikler_m``:
        yürüme eşikleri (yer metresi); ``tesis_xy``: donatı noktaları (pedshed dairesi ve zarf için).
        Algoritmanın 4. adımıyla aynı hesap (birleşik havza, ``RINGS`` kapalı)."""
        from qgis.core import QgsGeometry, QgsPointXY

        from .planx_engine import baglanti, isochrone, paths
        g = self.graf
        birim = self.olcek
        esikler = sorted(set(float(e) for e in esikler_m))
        sonuc = {e: HizmetAlani(e) for e in esikler}
        kaynak, ofset, girisler = [], [], []
        for items in erisimler:
            for e, t, snap in items:
                girisler.append((e, t, snap))
                for dugum, off in baglanti.access_entries(g, e, t, snap):
                    kaynak.append(dugum)
                    ofset.append(off)
        if not kaynak or not esikler:
            return sonuc
        dist, _lab = paths.multi_source_offset(
            g.indptr, g.adj_node, g.adj_cost, g.num_nodes,
            np.asarray(kaynak, dtype=np.int64), np.asarray(ofset, dtype=np.float64), cutoff=esikler[-1] * birim)
        noktalar = [QgsPointXY(*p) for p in (tesis_xy or [])]
        for esik in esikler:
            erisilen = isochrone.reach_intervals(
                dist, g.edge_from, g.edge_to, g.edge_cost, esik * birim, entries=girisler,
                reverse_cost=g.edge_rev_cost, directions=g.edge_direction)
            h = sonuc[esik]
            h.yol_uzunlugu_m = float(sum(
                isochrone.interval_length(iv) * float(g.edge_len[e]) for e, iv in erisilen.items())) / birim
            parcalar = parca_geometrileri(self.parcalar, erisilen)
            geom = havza_geometrisi(parcalar, noktalar, esik * birim, birim, yontem, tampon_m * birim, hull_detayi)
            if geom is not None:
                h.geometri = geom
                h.alan_m2 = float(geom.area()) / (birim * birim)
            if noktalar:
                daireler = [QgsGeometry.fromPointXY(p).buffer(esik * birim, 64) for p in noktalar]
                h.daire_m2 = float(QgsGeometry.unaryUnion(daireler).area()) / (birim * birim)
                h.pedshed = h.alan_m2 / h.daire_m2 if h.daire_m2 > 0 else 0.0
        return sonuc

    def esikli_alan(self, erisimler, esikler_m, yontem: int = 0, tampon_m: float = TAMPON_M):
        """Donatı başına farklı eşiklerle tek birleşik alan (QgsGeometry ya da None).

        Aynı eşikli donatılar birlikte kurulur (Ağ aracının birleşik havzası), eşik grupları birleştirilir."""
        from qgis.core import QgsGeometry
        gruplar = {}
        for items, esik in zip(erisimler, esikler_m):
            if items:
                gruplar.setdefault(float(esik), []).append(items)
        parcalar = []
        for esik, liste in sorted(gruplar.items()):
            geom = self.hizmet_alani(liste, [esik], yontem=yontem, tampon_m=tampon_m)[esik].geometri
            if geom is not None:
                parcalar.append(geom)
        if not parcalar:
            return None
        return parcalar[0] if len(parcalar) == 1 else QgsGeometry.unaryUnion(parcalar)


def yontem_adi(yontem: int) -> str:
    return dict(YONTEMLER).get(int(yontem), "Yol tamponu")


__all__ = ["IZOKRON_BANTLARI_M", "TAMPON_M", "HULL_DETAYI", "PEDSHED_ESIGI", "YONTEMLER", "HizmetAlani", "YayaGrafi",
           "hull_geometri", "havza_geometrisi", "parca_geometrileri", "sure_dk", "yontem_adi"]

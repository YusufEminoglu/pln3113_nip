# -*- coding: utf-8 -*-
"""Ağ hizmet alanı (pedshed): yürüme eşiğinde erişilen yol ağından üretilen alan.

Ağ sayfasının "4. İzokron" aracı (algorithms/alg_service_areas.py) ile İrdeleme ve Plan Çiz "Donatı
erişimi" aynı yapıyı kullanır; poligon kurma kuralı bir tane, burada durur:

1. Donatının servis noktası (ön cephe, core/on_cephe.py) en yakın yol kenarına oturtulur; bağlanma
   mesafesi yürümeye eklenir.
2. Çok kaynaklı Dijkstra ağı eşikte (yer metresi) keser (planx_engine.paths); kenarların erişilen aralıkları
   ve kesik uçları kırpılarak yol parçaları çıkarılır (planx_engine.isochrone): yol, yürüme mesafesinin
   bittiği noktada biter.
3. Poligon (yöntem): ``0`` yol tamponu (erişilen parçalar ``tampon_m`` tamponlanıp birleştirilir),
   ``1`` içbükey zarf, ``2`` dışbükey zarf, ``3`` ağ ızgarası (Valhalla yöntemi: kenarlar ``ORNEK_ADIMI_M``
   aralıkla örneklenir, ağ maliyeti ızgaraya yayılır, eşik konturu poligon olur). Zarf poligon üretemezse
   yol tamponuna dönülür.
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
HUCRE_M = 10.0                                 # ağ ızgarası hücre boyu (yer metresi)
ERISIM_M = 50.0                                # ağdan hücreye yürüyerek çıkma payı (Valhalla komşuluğu)
ORNEK_ADIMI_M = 10.0                           # kenar örnekleme aralığı
YONTEMLER = ((0, "Yol tamponu"), (1, "İçbükey zarf"), (2, "Dışbükey zarf"), (3, "Ağ ızgarası (Valhalla)"))
VARSAYILAN_YONTEM = 3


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


def ornekle(polylines, dist, graf, girisler, kesme_birim, adim_birim, dugum_etiket=None, giris_sahip=None):
    """Erişilen kenarları ``adim_birim`` aralıkla örnekler: (N, 3) dizi [x, y, ağ maliyeti] (katman birimi).

    ``dugum_etiket`` (düğüm başına kazanan donatı, -1 yok) ve ``giris_sahip`` (``girisler`` ile aynı sırada
    donatı) verilirse dizi (N, 4) olur: dördüncü sütun örneğin maliyetini kazandıran donatıdır.

    Maliyet = kenar başındaki ağ maliyeti + kenar boyunca gidilen mesafe (iki uçtan küçüğü; donatının kenara
    oturduğu giriş noktası da bir uçtur). Yalnız maliyeti ``kesme_birim`` içinde kalanlar alınır; kısmen erişilen
    kenar eşikte kesilir (kesim noktası da örnektir)."""
    dist = np.asarray(dist, dtype=np.float64)
    ef, et = np.asarray(graf.edge_from), np.asarray(graf.edge_to)
    ec = np.maximum(np.asarray(graf.edge_cost, dtype=np.float64), 1e-9)
    er = ec if getattr(graf, "edge_rev_cost", None) is None else np.maximum(
        np.asarray(graf.edge_rev_cost, dtype=np.float64), 1e-9)
    yon = getattr(graf, "edge_direction", None)
    giris = {}
    etiketli = dugum_etiket is not None
    dugum_etiket = None if not etiketli else np.asarray(dugum_etiket, dtype=np.int64)
    sahipler = list(giris_sahip) if giris_sahip is not None else [-1] * len(girisler or ())
    for (e, t, snap), sh in zip(girisler or (), sahipler):
        giris.setdefault(int(e), []).append((float(t), float(snap), int(sh)))
    da, db = dist[ef], dist[et]
    dokunulan = np.nonzero((da <= kesme_birim) | (db <= kesme_birim))[0].tolist()
    dokunulan = sorted(set(dokunulan) | set(giris))
    adim = max(float(adim_birim), 1e-9)
    parcalar = []
    for e in dokunulan:
        pl = np.asarray(polylines[e], dtype=np.float64)
        seg = np.hypot(*np.diff(pl, axis=0).T)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        toplam = float(cum[-1])
        if toplam <= 1e-9:
            continue
        n = max(2, int(np.ceil(toplam / adim)) + 1)
        f = np.linspace(0.0, 1.0, n)
        kes = []
        for d0, mal in ((da[e], ec[e]), (db[e], er[e])):
            if np.isfinite(d0) and d0 < kesme_birim:
                kes.append((kesme_birim - d0) / mal)
        ek = [x for x in kes + [1.0 - x for x in kes] if 0.0 < x < 1.0]
        if ek:
            f = np.unique(np.concatenate([f, ek]))
        yon_e = 0 if yon is None else int(yon[e])
        c = np.full(len(f), np.inf)
        et_ = np.full(len(f), -1, dtype=np.int64)

        def _al(aday, sahip_):
            nonlocal c, et_
            iyi = aday < c
            c = np.where(iyi, aday, c)
            if etiketli:
                et_ = np.where(iyi, sahip_, et_)

        if yon_e >= 0:
            _al(da[e] + f * ec[e], -1 if not etiketli else dugum_etiket[ef[e]])
        if yon_e <= 0:
            _al(db[e] + (1.0 - f) * er[e], -1 if not etiketli else dugum_etiket[et[e]])
        for t0, snap, sh in giris.get(e, ()):
            ileri = f >= t0
            birim_mal = np.where(ileri, ec[e], er[e])
            _al(snap + np.abs(f - t0) * birim_mal, sh)
        ok = c <= kesme_birim + 1e-6
        if not ok.any():
            continue
        s = f[ok] * toplam
        sut = [np.interp(s, cum, pl[:, 0]), np.interp(s, cum, pl[:, 1]), c[ok]]
        if etiketli:
            sut.append(et_[ok].astype(np.float64))
        parcalar.append(np.column_stack(sut))
    return np.vstack(parcalar) if parcalar else np.empty((0, 4 if etiketli else 3))


class IzgaraAlani:
    """Ağ ızgarası (Valhalla yöntemi): örneklerden maliyet ızgarası kurar, eşik konturunu poligon yapar.

    Her hücrenin değeri = ``erisim_birim`` içindeki örneklerin (örnek maliyeti + örnekten hücre merkezine kuş
    uçuşu mesafe) en küçüğü. Hücre eşiği geçiyorsa (ya da hiç örneğe erişemiyorsa) alan dışıdır. Valhalla'nın
    izokron ızgarasındaki mantıkla aynıdır: ağ boyunca maliyet, ağdan hücreye yürüyerek çıkma payı ``erisim``."""

    def __init__(self, ornekler, hucre_birim: float, erisim_birim: float, max_hucre: int = 6_000_000):
        self.hucre = float(hucre_birim)
        self.erisim = float(erisim_birim)
        self.bos = ornekler is None or len(ornekler) == 0
        if self.bos:
            return
        o = np.asarray(ornekler, dtype=np.float64)
        self.etiket = None
        pay = self.erisim + 2.0 * self.hucre
        self.minx = float(o[:, 0].min() - pay)
        self.maxy = float(o[:, 1].max() + pay)
        genislik = float(o[:, 0].max() + pay) - self.minx
        yukseklik = self.maxy - float(o[:, 1].min() - pay)
        while (genislik / self.hucre) * (yukseklik / self.hucre) > max_hucre:
            self.hucre *= 1.5
        h = self.hucre
        self.nx = int(np.ceil(genislik / h)) + 1
        self.ny = int(np.ceil(yukseklik / h)) + 1
        izgara = np.full(self.ny * self.nx, np.inf)
        etiketli = o.shape[1] >= 4
        if etiketli:
            self.etiket = np.full(self.ny * self.nx, -1, dtype=np.int64)
            sahip = o[:, 3].astype(np.int64)
        ci = np.floor((o[:, 0] - self.minx) / h).astype(np.int64)
        cj = np.floor((self.maxy - o[:, 1]) / h).astype(np.int64)
        r = int(np.ceil(self.erisim / h)) + 1
        ofsetler = [(di, dj) for dj in range(-r, r + 1) for di in range(-r, r + 1)
                    if np.hypot(di, dj) * h <= self.erisim + 1.5 * h]
        for di, dj in ofsetler:
            ii, jj = ci + di, cj + dj
            dx = self.minx + (ii + 0.5) * h - o[:, 0]
            dy = self.maxy - (jj + 0.5) * h - o[:, 1]
            uzak = np.hypot(dx, dy)
            ok = (uzak <= self.erisim) & (ii >= 0) & (ii < self.nx) & (jj >= 0) & (jj < self.ny)
            if not ok.any():
                continue
            if not etiketli:
                np.minimum.at(izgara, jj[ok] * self.nx + ii[ok], o[ok, 2] + uzak[ok])
                continue
            # Etiketli yol: yinelenen hücrede son yazılan kazanır; maliyete göre azalan sıralayıp en küçüğü sona koy
            sec = np.nonzero(ok)[0]
            hucre = jj[sec] * self.nx + ii[sec]
            deger = o[sec, 2] + uzak[sec]
            iyi = deger < izgara[hucre]
            sec, hucre, deger = sec[iyi], hucre[iyi], deger[iyi]
            sira = np.argsort(-deger, kind="stable")
            izgara[hucre[sira]] = deger[sira]
            self.etiket[hucre[sira]] = sahip[sec[sira]]
        self.deger = izgara.reshape(self.ny, self.nx)

    def bolgeler(self, esik_birim: float) -> dict:
        """En yakın donatı bölgeleri {etiket: QgsGeometry}: maliyeti eşiğe yakın hücreler, ağ maliyetiyle en yakın
        donatıya verilir (Voronoi benzeri, hücre hassasiyetinde); bölgeler çakışmaz ve eşik konturunu örter.
        Yalnız etiketli (N, 4) örneklerle kurulmuş ızgarada."""
        if self.bos or self.etiket is None:
            return {}
        from osgeo import gdal, ogr
        from qgis.core import QgsGeometry
        h = self.hucre
        et = np.where(self.deger.reshape(-1) <= float(esik_birim) + h, self.etiket, -1).reshape(self.ny, self.nx)
        for _ in range(2):          # kontur, eşik dışı komşu hücrenin ortasına kadar uzanabilir: iki hücre taşır
            dolgu = np.pad(et, 1, constant_values=-1)
            komsu = np.max([dolgu[1 + dj:1 + dj + self.ny, 1 + di:1 + di + self.nx]
                            for dj in (-1, 0, 1) for di in (-1, 0, 1)], axis=0)
            et = np.where(et < 0, komsu, et)
        ds = gdal.GetDriverByName("MEM").Create("", self.nx, self.ny, 1, gdal.GDT_Int32)
        ds.SetGeoTransform((self.minx, h, 0.0, self.maxy, 0.0, -h))
        ds.GetRasterBand(1).WriteArray(et.astype(np.int32))
        mds = gdal.GetDriverByName("MEM").Create("", self.nx, self.ny, 1, gdal.GDT_Byte)
        mds.SetGeoTransform((self.minx, h, 0.0, self.maxy, 0.0, -h))
        mds.GetRasterBand(1).WriteArray((et >= 0).astype(np.uint8))
        vds = gdal.GetDriverByName("MEM").Create("", 0, 0, 0, gdal.GDT_Unknown)
        lyr = vds.CreateLayer("bolge", None, ogr.wkbPolygon)
        lyr.CreateField(ogr.FieldDefn("etiket", ogr.OFTInteger))
        if gdal.Polygonize(ds.GetRasterBand(1), mds.GetRasterBand(1), lyr, 0, [], callback=None) != 0:
            return {}
        gruplar = {}
        for ft in lyr:
            geo = ft.GetGeometryRef()
            if geo is None:
                continue
            q = QgsGeometry.fromWkt(geo.ExportToWkt())
            if not q.isNull() and not q.isEmpty():
                gruplar.setdefault(int(ft.GetField("etiket")), []).append(q)
        return {k: (QgsGeometry.unaryUnion(v) if len(v) > 1 else v[0]) for k, v in gruplar.items()}

    def poligon(self, esik_birim: float, sadelestir: bool = True):
        """Maliyeti ``esik_birim`` altındaki hücrelerin kontur poligonu (QgsGeometry) ya da None."""
        if self.bos:
            return None
        from osgeo import gdal, ogr
        from qgis.core import QgsGeometry
        h = self.hucre
        g = np.minimum(self.deger, float(esik_birim) + h).astype(np.float32)
        ds = gdal.GetDriverByName("MEM").Create("", self.nx, self.ny, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((self.minx, h, 0.0, self.maxy, 0.0, -h))
        ds.GetRasterBand(1).WriteArray(g)
        vds = gdal.GetDriverByName("MEM").Create("", 0, 0, 0, gdal.GDT_Unknown)
        lyr = vds.CreateLayer("kontur", None, ogr.wkbPolygon)
        lyr.CreateField(ogr.FieldDefn("emin", ogr.OFTReal))
        lyr.CreateField(ogr.FieldDefn("emax", ogr.OFTReal))
        secenek = ["POLYGONIZE=YES", f"FIXED_LEVELS=-1,{float(esik_birim)!r}", "ELEV_FIELD_MIN=0", "ELEV_FIELD_MAX=1"]
        if gdal.ContourGenerateEx(ds.GetRasterBand(1), lyr, options=secenek) != 0:
            return None
        parcalar = []
        for ft in lyr:
            geo = ft.GetGeometryRef()
            if geo is not None:
                q = QgsGeometry.fromWkt(geo.ExportToWkt())
                if not q.isNull() and not q.isEmpty():
                    parcalar.append(q)
        if not parcalar:
            return None
        geom = QgsGeometry.unaryUnion(parcalar) if len(parcalar) > 1 else parcalar[0]
        return self._temizle(geom, sadelestir)

    def _temizle(self, geom, sadelestir: bool):
        """Valhalla'daki gibi hafif sadeleştirme (Douglas-Peucker, yarım hücre) ve 2 hücreden küçük kırıntıları at."""
        from qgis.core import QgsGeometry
        h = self.hucre
        if sadelestir:
            s = geom.simplify(h * 0.5)
            if s is not None and not s.isNull() and not s.isEmpty():
                geom = s
        asgari = 2.0 * h * h
        tutulan = []
        for p in geom.asGeometryCollection():
            if p.area() < asgari:
                continue
            pol = p.asPolygon()
            if not pol:
                continue
            halkalar = [pol[0]] + [r for r in pol[1:] if QgsGeometry.fromPolygonXY([r]).area() >= asgari]
            tutulan.append(QgsGeometry.fromPolygonXY(halkalar))
        if not tutulan:
            return None
        sonuc = QgsGeometry.collectGeometry(tutulan)
        if not sonuc.isGeosValid():
            sonuc = sonuc.makeValid()
        return sonuc


def havza_geometrisi(parcalar, tesis_noktalari, esik_birim, birim, yontem=0, tampon_birim=None,
                     hull_detayi=HULL_DETAYI, izgara=None, hucre_m=HUCRE_M, erisim_m=ERISIM_M):
    """Erişilen yol parçalarından hizmet alanı poligonu (yoksa None).

    ``esik_birim`` ve ``tampon_birim`` katman biriminde (yer metresi x ``birim``); ``tesis_noktalari``:
    zarf yöntemlerinde noktalara katılan donatı noktaları (QgsPointXY). ``yontem=3`` (ağ ızgarası) için
    ``izgara``: hazır ``IzgaraAlani`` ya da ``ornekle`` çıktısı (yoksa yol tamponuna dönülür)."""
    from qgis.core import QgsGeometry, QgsPointXY, QgsWkbTypes
    if yontem == 3 and izgara is not None:
        if not isinstance(izgara, IzgaraAlani):
            izgara = IzgaraAlani(izgara, hucre_m * birim, erisim_m * birim)
        geom = izgara.poligon(esik_birim)
        if geom is not None and not geom.isEmpty():
            return geom
    if not parcalar:
        return None
    if yontem == 3:
        yontem = 0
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
                     hull_detayi: float = HULL_DETAYI, hucre_m: float = HUCRE_M, erisim_m: float = ERISIM_M,
                     tesis_geom=None, cap_merkezleri=None) -> dict:
        """Donatıların birleşik (en yakın donatı) hizmet alanı her eşik için: {eşik: HizmetAlani}.

        ``erisimler``: donatı başına erişim girişleri [(kenar, kesir, bağlanma mesafesi)]; ``esikler_m``:
        yürüme eşikleri (yer metresi); ``tesis_xy``: donatı noktaları (pedshed dairesi ve zarf için).
        ``tesis_geom``: donatı poligonları (QgsGeometry): verilirse her eşiğin alanına poligonun kendisi katılır
        (Esri'de olduğu gibi tesis ilk bandın içindedir) ve pedshed dairesi kuş uçuşu poligon tamponudur
        (``tesis_xy`` daire için kullanılmaz). ``cap_merkezleri``: donatı başına etki çapı dairesinin merkezi (x, y)
        (tek noktalı klasik ön cephe); verilirse pedshed dairesi bunlardan çizilen tam dairedir. Algoritmanın 4.
        adımıyla aynı hesap (birleşik havza, ``RINGS`` kapalı)."""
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
        izgara = None
        if yontem == 3:
            ornek = ornekle(self.parcalar, dist, g, girisler, esikler[-1] * birim, ORNEK_ADIMI_M * birim)
            izgara = IzgaraAlani(ornek, hucre_m * birim, erisim_m * birim)
        for esik in esikler:
            erisilen = isochrone.reach_intervals(
                dist, g.edge_from, g.edge_to, g.edge_cost, esik * birim, entries=girisler,
                reverse_cost=g.edge_rev_cost, directions=g.edge_direction)
            h = sonuc[esik]
            h.yol_uzunlugu_m = float(sum(
                isochrone.interval_length(iv) * float(g.edge_len[e]) for e, iv in erisilen.items())) / birim
            parcalar = parca_geometrileri(self.parcalar, erisilen)
            geom = havza_geometrisi(parcalar, noktalar, esik * birim, birim, yontem, tampon_m * birim, hull_detayi,
                                    izgara=izgara)
            if tesis_geom:
                parca = [g_ for g_ in ([geom] if geom is not None else []) + list(tesis_geom) if g_ is not None]
                geom = QgsGeometry.unaryUnion(parca) if parca else None
            if geom is not None:
                h.geometri = geom
                h.alan_m2 = float(geom.area()) / (birim * birim)
            if cap_merkezleri:
                daireler = [QgsGeometry.fromPointXY(QgsPointXY(*p)).buffer(esik * birim, 64) for p in cap_merkezleri]
                h.daire_m2 = float(QgsGeometry.unaryUnion(daireler).area()) / (birim * birim)
                h.pedshed = h.alan_m2 / h.daire_m2 if h.daire_m2 > 0 else 0.0
            elif tesis_geom:
                daireler = [g_.buffer(esik * birim, 64) for g_ in tesis_geom if g_ is not None]
                h.daire_m2 = float(QgsGeometry.unaryUnion(daireler).area()) / (birim * birim)
                h.pedshed = h.alan_m2 / h.daire_m2 if h.daire_m2 > 0 else 0.0
            elif noktalar:
                daireler = [QgsGeometry.fromPointXY(p).buffer(esik * birim, 64) for p in noktalar]
                h.daire_m2 = float(QgsGeometry.unaryUnion(daireler).area()) / (birim * birim)
                h.pedshed = h.alan_m2 / h.daire_m2 if h.daire_m2 > 0 else 0.0
        return sonuc

    def bolgeler(self, erisimler, esik_m, hucre_m: float = HUCRE_M, erisim_m: float = ERISIM_M) -> dict:
        """En yakın donatı bölgeleri {donatı indisi: QgsGeometry} (ağ maliyetiyle, hücre hassasiyetinde).

        ``erisimler``: donatı başına erişim girişleri (``hizmet_alani`` ile aynı). Çok kaynaklı Dijkstra her düğümün
        kazanan donatısını verir, ağ ızgarası bunu hücrelere yayar. Bölgeler çakışmaz; birleşik hizmet alanını donatı
        başına bölmek için kullanılır (``yontem`` ne olursa olsun)."""
        from .planx_engine import baglanti, paths
        g, birim = self.graf, self.olcek
        kaynak, ofset, sahip, girisler, giris_sahip = [], [], [], [], []
        for j, items in enumerate(erisimler):
            for e, t, snap in items:
                girisler.append((e, t, snap))
                giris_sahip.append(j)
                for dugum, off in baglanti.access_entries(g, e, t, snap):
                    kaynak.append(dugum)
                    ofset.append(off)
                    sahip.append(j)
        if not kaynak:
            return {}
        dist, lab = paths.multi_source_offset(
            g.indptr, g.adj_node, g.adj_cost, g.num_nodes,
            np.asarray(kaynak, dtype=np.int64), np.asarray(ofset, dtype=np.float64), cutoff=float(esik_m) * birim)
        dugum_sahip = np.where(lab >= 0, np.asarray(sahip, dtype=np.int64)[np.maximum(lab, 0)], -1)
        ornek = ornekle(self.parcalar, dist, g, girisler, float(esik_m) * birim, ORNEK_ADIMI_M * birim,
                        dugum_etiket=dugum_sahip, giris_sahip=giris_sahip)
        return IzgaraAlani(ornek, hucre_m * birim, erisim_m * birim).bolgeler(float(esik_m) * birim)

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


__all__ = ["IZOKRON_BANTLARI_M", "TAMPON_M", "HULL_DETAYI", "HUCRE_M", "ERISIM_M", "ORNEK_ADIMI_M", "VARSAYILAN_YONTEM",
           "IzgaraAlani", "ornekle", "PEDSHED_ESIGI", "YONTEMLER", "HizmetAlani", "YayaGrafi",
           "hull_geometri", "havza_geometrisi", "parca_geometrileri", "sure_dk", "yontem_adi"]

# -*- coding: utf-8 -*-
"""Menşe-Hedef (OD) Maliyet Matrisi, Rotalama ve Engel Analizi (PlanX Motoru Entegrasyonu).

PLN3113 - Tire NİP Analiz Stüdyosu

Konut mahalleleri (orijin) ile MİA, sanayi ve hastane/otogar (destinasyon) ilişkisi.
Metrik: Detour Ratio (Ağ Mesafesi / Kuş Uçuşu). ENGEL_ESIGI (1,5) ve üstü çiftlerde engel (barrier) analizi.
"""
from __future__ import annotations

import math
import numpy as np

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsLineString,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsWkbTypes,
)

from ..core.arayuz import sayi
from ..core.planx_engine.planx_base import (
    CANCELLED_MESSAGE,
    check_cancel,
    DOUBLE,
    INT,
    PlanXBaseAlgorithm,
    STRING,
    ag_disi_uyarisi,
    layer_units_per_metre,
    progress_callback,
)
from ..core.planx_engine import Cancelled, baglanti

#: Rota istenen koşuda en çok bu kadar OD çifti (her çift bir rota katmanı nesnesi).
ROUTE_PAIR_LIMIT = 50000

#: Çiftin "durum" değeri (arzu hattı stili bu sütunla çizilir).
DURUM_DOGRUDAN = "Doğrudan erişim"
DURUM_ENGEL = "Engel"
DURUM_ULASILAMAZ = "Ulaşılamaz"
DURUM_ESIK_OTESI = "Eşik ötesi"


# Engel eşiği (sapma oranı = ağ mesafesi / kuş uçuşu): güzergâh doğrusallığı çalışmalarında 1,5'e kadar kabul
# edilebilir (Hess, Moudon ve Matlick 1997; Dill 2004). İrdeleme OD matrisinin "dolambaçlı" eşiğiyle aynıdır
# (core/irdeleme.DOLAMBAC_ESIGI); 1.26.2'ye kadar Ağ sayfasında 1,35 idi ve düzenli ızgarada köşegen çiftlerin
# yaklaşık yarısını engel sayıyordu.
ENGEL_ESIGI = 1.5

class ODCostMatrixAlgorithm(PlanXBaseAlgorithm):
    NETWORK = "NETWORK"
    ORIGINS = "ORIGINS"
    ORIGIN_ID = "ORIGIN_ID"
    DESTINATIONS = "DESTINATIONS"
    DEST_ID = "DEST_ID"
    COST_FIELD = "COST_FIELD"
    CUTOFF = "CUTOFF"
    BARRIER_RATIO = "BARRIER_RATIO"
    OUTPUT_MATRIX = "OUTPUT_MATRIX"
    OUTPUT_DESIRE = "OUTPUT_DESIRE"
    OUTPUT_ROUTES = "OUTPUT_ROUTES"
    MATRIX = OUTPUT_MATRIX
    DESIRE_LINES = OUTPUT_DESIRE
    ROUTES = OUTPUT_ROUTES

    def name(self):
        return "nip_od_rotalama"

    def displayName(self):
        return "3. Menşe-Hedef (OD) Matrisi, Rotalama ve Engel Analizi"

    def shortHelpString(self):
        return (
            "Yol ağı üzerinde başlangıç (menşe) ve hedef noktası çiftleri arasında ağ maliyet matrisi, kuş "
            "uçuşu arzu hatları ve en kısa ağ rotaları üretir.\n\n"
            "- Başlangıç noktaları: konut mahalleleri, ada ağırlık merkezleri ya da nüfus yoğunluk odakları.\n"
            "- Hedef noktaları: MİA (merkezi iş alanı), sanayi, hastane, terminal ve otogar.\n"
            "- Sapma oranı = ağ mesafesi / kuş uçuşu mesafe; varsayılan olarak 1,5 ve üstü çiftler engel sayılır "
            "(demiryolu, dere ya da topoğrafik kopuklukları gösterir; Hess ve ark. 1997, Dill 2004; İrdeleme OD "
            "matrisiyle aynı eşik).\n\n"
            "Maliyet alanı boşsa yol uzunluğu (m) kullanılır; hazır cost_fwd/cost_rev sütunları "
            "kendiliğinden kullanılmaz, geometriyle uyuşmuyorlarsa uyarılır. Tek yön sütunu (dir_code: 1 "
            "çizim yönünde, -1 ters yönde tek yön) taşıt ağı olarak uygulanır; yaya OD'si için dir_code'suz "
            "yol katmanı verin.\n\n"
            "Noktalar en yakın yol kenarına bağlanır ve bağlanma mesafesi ağ mesafesine eklenir; yola "
            "150 m'den uzak nokta ağ dışı sayılır. Ortak köşesi olmayan kesişmeler düğümlenir. Ulaşılamayan "
            "çiftler de yazılır (net_cost boş, ulasilamaz = 1, durum 'Ulaşılamaz') ve uyarılır; kesme "
            "sınırının ötesindeki çiftler 'Eşik ötesi' yazılır ve engel sayılmaz. Hedef katmanı verilmezse "
            "başlangıçlar kendi aralarında eşlenir ve yalnız o zaman bir nokta kendisiyle eşlenmez. Mesafeler "
            "yer metresidir (EPSG:3857 gibi ölçekli sistemlerde de doğru). Rota istenirse en çok "
            "50.000 çift hesaplanır. İptal edilen koşu çıktı yazmaz."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.NETWORK,
                "Yol ağı katmanı",
                [QgsProcessing.SourceType.TypeVectorLine]
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.ORIGINS,
                "Başlangıç noktaları (konut mahalleleri, ada merkezleri)",
                [QgsProcessing.SourceType.TypeVectorAnyGeometry]
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.ORIGIN_ID,
                "Başlangıç ad ya da kimlik sütunu",
                parentLayerParameterName=self.ORIGINS,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.DESTINATIONS,
                "Hedef noktaları (MİA, sanayi, hastane, otogar)",
                [QgsProcessing.SourceType.TypeVectorAnyGeometry],
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.DEST_ID,
                "Hedef ad ya da kimlik sütunu (boş: başlangıç adı)",
                parentLayerParameterName=self.DESTINATIONS,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.COST_FIELD,
                "Maliyet sütunu (boş: yol uzunluğu)",
                parentLayerParameterName=self.NETWORK,
                optional=True,
                type=QgsProcessingParameterField.DataType.Numeric
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CUTOFF,
                "Kesme sınırı: azami ağ mesafesi ya da maliyet (0 = sınırsız)",
                QgsProcessingParameterNumber.Type.Double,
                0.0,
                minValue=0.0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.BARRIER_RATIO,
                "Engel eşiği: sapma oranı (varsayılan 1,5)",
                QgsProcessingParameterNumber.Type.Double,
                ENGEL_ESIGI,
                minValue=1.0,
                maxValue=5.0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.MATRIX,
                "OD maliyet matrisi (tablo)",
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.DESIRE_LINES,
                "Arzu hatları ve engeller",
                QgsProcessing.SourceType.TypeVectorLine,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.ROUTES,
                "En kısa ağ rotaları",
                QgsProcessing.SourceType.TypeVectorLine,
                optional=True
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        origins = self.parameterAsSource(parameters, self.ORIGINS, context)
        orig_id_field = self.parameterAsString(parameters, self.ORIGIN_ID, context)
        destinations = self.parameterAsSource(parameters, self.DESTINATIONS, context)
        dest_id_field = self.parameterAsString(parameters, self.DEST_ID, context)
        cost_field = self.parameterAsString(parameters, self.COST_FIELD, context)
        cutoff = self.parameterAsDouble(parameters, self.CUTOFF, context) or None
        barrier_threshold = self.parameterAsDouble(parameters, self.BARRIER_RATIO, context)
        self.require_projected(network, "Yol ağı")

        crs = network.sourceCrs()
        tc = context.transformContext()
        # Uzunlukla yönlendirmede mesafeler yer metresidir (EPSG:3857'de de doğru): kesme sınırı katman
        # birimine çevrilir, ağ ve kuş uçuşu mesafeleri metre yazılır. Maliyet sütununda maliyet o
        # sütunun birimindedir, bağlanma mesafesi maliyete eklenmez.
        unit = layer_units_per_metre(crs, network.sourceExtent(), tc)
        length_mode = not cost_field
        feedback.setProgressText("Yol ağı kuruluyor")
        graph, polylines, line_feats = self.network_graph(
            network, cost_field, feedback=feedback, use_prepared_costs=False)
        n = graph.num_nodes
        check_cancel(feedback)

        o_xy, o_feats = self.source_points(origins, crs, tc)
        o_idx = origins.fields().lookupField(orig_id_field) if orig_id_field else -1
        o_ids = [str(feat.attributes()[o_idx]) if o_idx >= 0 else str(i) for i, feat in enumerate(o_feats)]
        same_layer = destinations is None
        if not same_layer:
            d_xy, d_feats = self.source_points(destinations, crs, tc)
            d_idx = destinations.fields().lookupField(dest_id_field) if dest_id_field else -1
            d_ids = [str(feat.attributes()[d_idx]) if d_idx >= 0 else str(j) for j, feat in enumerate(d_feats)]
        else:
            d_xy, d_feats, d_ids = o_xy, o_feats, o_ids

        feedback.setProgressText("Noktalar yol ağına bağlanıyor")
        index = baglanti.EdgeIndex(polylines)
        o_access, o_far = self.connect_interior_points(index, origins, o_xy, crs, tc, unit, length_mode)
        if same_layer:
            d_access, d_far = o_access, o_far
        else:
            d_access, d_far = self.connect_interior_points(index, destinations, d_xy, crs, tc, unit, length_mode)
        if o_far:
            feedback.pushWarning(ag_disi_uyarisi(len(o_far), "başlangıç noktası"))
        if d_far and not same_layer:
            feedback.pushWarning(ag_disi_uyarisi(len(d_far), "hedef noktası"))
        parca = self.main_network_report(graph, [("başlangıç noktası", o_access)] + (
            [] if same_layer else [("hedef noktası", d_access)]))
        if parca:
            feedback.pushWarning(parca)

        n_o, n_d = len(o_xy), len(d_xy)
        total_pairs = n_o * n_d - (n_o if same_layer else 0)
        want_matrix = bool(self.MATRIX in parameters and parameters[self.MATRIX])
        want_desire = bool(self.DESIRE_LINES in parameters and parameters[self.DESIRE_LINES])
        want_routes = bool(self.ROUTES in parameters and parameters[self.ROUTES])
        if want_routes and total_pairs > ROUTE_PAIR_LIMIT:
            feedback.pushWarning(
                f"OD çifti {sayi(total_pairs)}; rota için en çok {sayi(ROUTE_PAIR_LIMIT)}. Rotalar "
                "üretilmedi: daha az nokta seçin ya da rotaları kapatın.")
            want_routes = False
        feedback.pushInfo(f"OD Analizi: {n_o} orijin x {n_d} destinasyon...")

        # Köken başına tek en kısa yol ağacı (SciPy'de bloklar hâlinde C Dijkstra); hedef
        # maliyetleri ağaçtan okunur, rotalar öncül dizisinden kurulur (1.14 her çift için ayrı
        # Python Dijkstra'sı koşuyordu: 1.447 x 7 çift 317 s).
        src_entries = []
        for items in o_access:
            entries = []
            for e, f, c in items:
                entries.extend(baglanti.access_entries(graph, e, f, c))
            src_entries.append(entries)
        targets = [items[0] if items else (-1, 0.0, 0.0) for items in d_access]
        t_edge = np.asarray([t[0] for t in targets], dtype=np.int64)
        t_frac = np.asarray([t[1] for t in targets], dtype=np.float64)
        t_snap = np.asarray([t[2] for t in targets], dtype=np.float64)
        t_nodes, t_costs = baglanti.target_arrays(graph, t_edge, t_frac, t_snap)
        by_edge = {}
        for j in range(n_d):
            if t_edge[j] >= 0:
                by_edge.setdefault(int(t_edge[j]), []).append(j)
        cutoff_u = None if cutoff is None else (cutoff * unit if length_mode else cutoff)
        cost = np.full((n_o, n_d), np.inf)
        how = np.full((n_o, n_d), -1, dtype=np.int8)  # 0/1: varış girişi, 2: aynı kenar
        routes = {}
        edge_of = _edge_lookup(graph) if want_routes else None
        try:
            for idx, dist, pred in baglanti.source_node_costs(
                    graph, graph.adj_cost, src_entries, None, feedback.isCanceled,
                    progress_callback(feedback, 5.0, 75.0), predecessors=want_routes):
                via = np.stack([dist[:, t_nodes[:, 0]] + t_costs[:, 0],
                                dist[:, t_nodes[:, 1]] + t_costs[:, 1]], axis=2)
                choice = np.argmin(via, axis=2)
                block = np.take_along_axis(via, choice[:, :, None], axis=2)[:, :, 0]
                for row, i in enumerate(idx):
                    best = block[row]
                    pick = choice[row].astype(np.int8)
                    for e, f, c in o_access[i]:
                        for j in by_edge.get(int(e), ()):
                            direct = c + baglanti.same_edge_cost(graph, e, f, t_frac[j]) + t_snap[j]
                            if direct < best[j]:
                                best[j] = direct
                                pick[j] = 2
                    best[t_edge < 0] = np.inf
                    cost[i] = best
                    how[i] = np.where(np.isfinite(best), pick, -1)
                    if want_routes:
                        icinde = np.isfinite(best) if cutoff_u is None else best <= cutoff_u * (1.0 + 1e-12)
                        for j in np.nonzero(icinde)[0]:
                            if same_layer and i == j:
                                continue
                            routes[(i, int(j))] = self._route(
                                graph, polylines, edge_of, pred[row], n + i, o_access[i], targets[j],
                                int(how[i, j]), t_nodes[j])
        except Cancelled:
            raise QgsProcessingException(CANCELLED_MESSAGE) from None
        check_cancel(feedback)

        matrix_fields = self.make_fields(
            ("origin_id", STRING),
            ("dest_id", STRING),
            ("net_cost", DOUBLE),
            ("straight_cost", DOUBLE),
            ("detour_ratio", DOUBLE),
            ("is_barrier", INT),
            ("ulasilamaz", INT),
            ("durum", STRING),
        )
        line_fields = matrix_fields

        results = {}
        matrix_sink = desire_sink = route_sink = None
        if want_matrix:
            matrix_sink, m_dest = self.parameterAsSink(
                parameters, self.MATRIX, context, matrix_fields,
                QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            results[self.MATRIX] = m_dest
        if want_desire:
            desire_sink, dl_dest = self.parameterAsSink(
                parameters, self.DESIRE_LINES, context, line_fields,
                QgsWkbTypes.Type.LineString, crs
            )
            results[self.DESIRE_LINES] = dl_dest
        if want_routes:
            route_sink, rt_dest = self.parameterAsSink(
                parameters, self.ROUTES, context, line_fields,
                QgsWkbTypes.Type.LineString, crs
            )
            results[self.ROUTES] = rt_dest

        done = 0
        barrier_count = 0
        unreachable = 0
        beyond = 0
        net_scale = 1.0 / unit if length_mode else 1.0
        for i in range(n_o):
            s_xy, s_id = o_xy[i], o_ids[i]
            for j in range(n_d):
                # Aynı nokta kendisiyle eşlenmez - yalnız hedef katmanı verilmediyse (aynı katman).
                if same_layer and i == j:
                    continue
                t_xy, t_id = d_xy[j], d_ids[j]
                eu_c = float(math.hypot(float(t_xy[0] - s_xy[0]), float(t_xy[1] - s_xy[1]))) / unit
                net = float(cost[i, j])
                if np.isfinite(net) and cutoff_u is not None and net > cutoff_u * (1.0 + 1e-12):
                    # Ağ üzerinden ulaşılır ama kesme sınırının ötesinde: engel değil, ayrı durum.
                    is_barrier = 0
                    beyond += 1
                    attrs = [s_id, t_id, None, round(eu_c, 2), None, 0, 0, DURUM_ESIK_OTESI]
                elif np.isfinite(net):
                    net_c = net * net_scale
                    detour = float(net_c / max(eu_c, 1e-3))
                    is_barrier = 1 if detour >= barrier_threshold else 0
                    attrs = [s_id, t_id, round(net_c, 2), round(eu_c, 2), round(detour, 3), is_barrier, 0,
                             DURUM_ENGEL if is_barrier else DURUM_DOGRUDAN]
                else:
                    # Ulaşılamayan çift sessizce atılmaz: maliyet boş, ulasilamaz = 1 (engel sayılır).
                    is_barrier = 1
                    unreachable += 1
                    attrs = [s_id, t_id, None, round(eu_c, 2), None, 1, 1, DURUM_ULASILAMAZ]
                barrier_count += is_barrier

                if matrix_sink:
                    mf = QgsFeature(matrix_fields)
                    mf.setAttributes(attrs)
                    matrix_sink.addFeature(mf, QgsFeatureSink.Flag.FastInsert)
                if desire_sink:
                    df = QgsFeature(line_fields)
                    df.setGeometry(QgsGeometry.fromPolylineXY([
                        QgsPointXY(float(s_xy[0]), float(s_xy[1])),
                        QgsPointXY(float(t_xy[0]), float(t_xy[1]))
                    ]))
                    df.setAttributes(attrs)
                    desire_sink.addFeature(df, QgsFeatureSink.Flag.FastInsert)
                if route_sink:
                    line = routes.get((i, j))
                    if line is not None and len(line) >= 2:
                        rf = QgsFeature(line_fields)
                        rf.setGeometry(QgsGeometry(QgsLineString(line[:, 0].tolist(), line[:, 1].tolist())))
                        rf.setAttributes(attrs)
                        route_sink.addFeature(rf, QgsFeatureSink.Flag.FastInsert)
                done += 1
            feedback.setProgress(80.0 + 20.0 * (i + 1) / max(1, n_o))

        if unreachable:
            feedback.pushWarning(
                f"{sayi(unreachable)} OD çifti yol ağı üzerinden ulaşılamaz (kopuk ağ ya da ağ dışı nokta): "
                "net_cost boş, ulasilamaz = 1 ve engel sayıldı.")
        if beyond:
            birim = "m" if length_mode else f"'{cost_field}' birimi"
            feedback.pushWarning(
                f"{sayi(beyond)} OD çifti kesme sınırının ({sayi(cutoff, 2 if cutoff % 1 else 0)} {birim}) "
                "ötesinde: net_cost boş, durum 'Eşik ötesi'; engel sayılmadı.")
        feedback.pushInfo(
            f"OD matrisi tamamlandı: {sayi(done)} çift. Sapma oranı {sayi(barrier_threshold, 2)} ve üstü olan "
            f"ya da ulaşılamayan {sayi(barrier_count)} çift kritik engel sayıldı."
        )
        return results

    @staticmethod
    def _route(graph, polylines, edge_of, pred, root, origin_access, target, how, target_nodes):
        """Bir çiftin rota geometrisi (k, 2): başlangıcın kenar üzerindeki noktasından hedefinkine."""
        t_edge, t_frac, _t_snap = target
        t_edge = int(t_edge)
        if how == 2:  # aynı kenar üzerinde doğrudan
            for e, f, _c in origin_access:
                if int(e) == t_edge:
                    return _edge_part(polylines[t_edge], f, t_frac)
            return None
        n = graph.num_nodes
        edge_from, edge_to = graph.edge_from, graph.edge_to
        arrive = int(target_nodes[how])
        nodes = []
        cur = arrive
        while 0 <= cur < n:
            nodes.append(cur)
            cur = int(pred[cur])
            if len(nodes) > n:
                return None
        if cur != root or not nodes:
            return None
        nodes.reverse()
        depart = nodes[0]
        parts = []
        for e, f, _c in origin_access:  # başlangıç kenarında noktadan çıkış düğümüne
            e = int(e)
            if int(edge_from[e]) == depart:
                parts.append(_edge_part(polylines[e], f, 0.0))
                break
            if int(edge_to[e]) == depart:
                parts.append(_edge_part(polylines[e], f, 1.0))
                break
        for u, v in zip(nodes[:-1], nodes[1:]):
            e = edge_of.get((u, v))
            if e is None:
                return None
            coords = polylines[e]
            parts.append(coords if edge_from[e] == u else coords[::-1])
        parts.append(_edge_part(polylines[t_edge], 0.0 if int(edge_from[t_edge]) == arrive else 1.0, t_frac))
        parts = [q for q in parts if q is not None and len(q)]
        if not parts:
            return None
        # Ardışık parçalar aynı düğümde buluşur: sonrakinin ilk noktası atlanır.
        line = np.concatenate([parts[0]] + [q[1:] for q in parts[1:]])
        if len(line) < 2:
            return None
        keep = np.ones(len(line), dtype=bool)
        keep[1:] = np.hypot(*np.diff(line, axis=0).T) > 1e-9
        line = line[keep]
        return line if len(line) >= 2 else None

    def createInstance(self):
        return ODCostMatrixAlgorithm()


def _edge_part(coords, frac_from, frac_to):
    """Kenarın ``frac_from``dan ``frac_to``ya giden parçası (ters yönde de olabilir); boşsa None."""
    coords = np.asarray(coords, dtype=np.float64)
    seg = np.hypot(*np.diff(coords, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    lo, hi = sorted((min(max(float(frac_from), 0.0), 1.0), min(max(float(frac_to), 0.0), 1.0)))
    if total <= 0 or (hi - lo) * total <= 1e-9:
        return None
    s0, s1 = lo * total, hi * total
    x = np.interp([s0, s1], cum, coords[:, 0])
    y = np.interp([s0, s1], cum, coords[:, 1])
    inner = (cum > s0) & (cum < s1)
    piece = np.vstack([[x[0], y[0]], coords[inner], [x[1], y[1]]])
    return piece if frac_from <= frac_to else piece[::-1]


def _edge_lookup(graph):
    """(u, v) -> u'dan v'ye en ucuz kenar (rota kurmak için; paralel kenarlarda en ucuzu)."""
    n = graph.num_nodes
    src = np.repeat(np.arange(n, dtype=np.int64), np.diff(graph.indptr))
    dst = graph.adj_node.astype(np.int64)
    order = np.lexsort((graph.adj_cost, dst, src))
    first = np.ones(len(order), dtype=bool)
    keys = src[order] * n + dst[order]
    first[1:] = keys[1:] != keys[:-1]
    sel = order[first]
    return dict(zip(zip(src[sel].tolist(), dst[sel].tolist()), graph.adj_edge[sel].tolist()))


ODMatrixAlgorithm = ODCostMatrixAlgorithm

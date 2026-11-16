# -*- coding: utf-8 -*-
"""Primal Ağ Merkeziliği (Network Centrality - PlanX Motoru Entegrasyonu).

PLN3113 - Tire NİP Analiz Stüdyosu

Yarıçaplar R = 800 m ve 5000 m (veya global).
Metrikler: Betweenness (Aradalık), Closeness (Yakınlık), Straightness (Doğrusallık), Derece.
"""
from __future__ import annotations

import numpy as np

from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsWkbTypes,
)

from ..core.planx_engine.planx_base import (
    DOUBLE,
    INT,
    PlanXBaseAlgorithm,
    check_cancel,
    layer_units_per_metre,
    progress_callback,
)
from ..core.planx_engine import centrality, graphs, paths

#: Bu düğüm sayısının üstünde panel betweenness'ı örneklemle hesaplar (BUYUK_AG_ORNEK kaynak).
BUYUK_AG_DUGUM = 5000
BUYUK_AG_ORNEK = 1000


def sure_tahmini(katman, yaricap_m=None, ornek=0, transform_context=None, olcum=24):
    """Merkeziliğin bu bilgisayardaki süresi: (saniye, düğüm sayısı).

    Düğüm grafı kurulur; eşit aralıklı ``olcum`` kaynakta betweenness (yarıçapla budanmış) ve
    closeness Dijkstra'sı ölçülür, kaynak başına süre kaynak sayısıyla (örneklem ya da bütün
    düğümler) çarpılır. Panel büyük ağda koşudan önce bunu gösterir.
    """
    polylines, _ = PlanXBaseAlgorithm.source_polylines(katman)
    graph = graphs.build_node_graph(polylines)
    n = graph.num_nodes
    weights = graph.adj_cost
    radius = None
    if yaricap_m:
        unit = layer_units_per_metre(katman.sourceCrs(), katman.sourceExtent(), transform_context)
        weights = graph.adj_cost / unit
        radius = float(yaricap_m)
    src = sample_sources(n, olcum)
    src = np.arange(n, dtype=np.int64) if src is None else src
    import time
    t0 = time.perf_counter()
    centrality.brandes_betweenness(graph.indptr, graph.adj_node, weights, n,
                                   adj_edge=graph.adj_edge, num_edges=graph.num_edges,
                                   w_prune=weights if radius else None, radius=radius, sources=src)
    t_bc = (time.perf_counter() - t0) / len(src)
    t0 = time.perf_counter()
    paths.many_to_many(graph.indptr, graph.adj_node, weights, n, src, cutoff=radius)
    t_cl = (time.perf_counter() - t0) / len(src)
    kaynak = n if not ornek or ornek >= n else int(ornek)
    return t_bc * kaynak + t_cl * n, n


def sample_sources(n, samples):
    """Betweenness örneklemi için deterministik kaynak düğümler.

    1.1.6 rastgele örneklem alıyordu: aynı girdi her koşuda farklı
    sonuç veriyordu ve Hub güvenlik taraması rastgeleliği reddeder. Düğüm
    dizini boyunca eşit aralıklı ``samples`` düğüm alınır; ``None`` tam
    hesap demektir.
    """
    if samples <= 0 or samples >= n:
        return None
    return np.unique(np.linspace(0, n - 1, int(samples)).round().astype(np.int64))


class NetworkCentralityAlgorithm(PlanXBaseAlgorithm):
    NETWORK = "NETWORK"
    COST_FIELD = "COST_FIELD"
    RADIUS = "RADIUS"
    SAMPLES = "SAMPLES"
    NODES = "NODES"
    EDGES = "EDGES"

    def name(self):
        return "nip_network_centrality"

    def displayName(self):
        return "2. Primal Ağ Merkeziliği (Betweenness, Closeness, Straightness)"

    def shortHelpString(self):
        return (
            "Ulaşım ağı üzerinde Multiple Centrality Assessment (Porta et al. 2006) metriklerini hesaplar:\n"
            "- Degree (Derece): Kavşağa bağlanan yol sayısı.\n"
            "- Closeness (Yakınlık): Ağdaki tüm noktalara olan ortalama erişim kolaylığı (Wasserman-Faust ve Harmonik).\n"
            "- Straightness (Doğrusallık): Ağ rotalarının kuş uçuşu düz çizgilere ne kadar yakın olduğu (Şebeke dolaysızlığı).\n"
            "- Betweenness (Aradalık): En kısa yolların kavşak ve sokaklardan geçme sıklığı (Brandes 2001).\n\n"
            "Yarıçap (Radius): Analizi yerel bir yürüme (örn: 800 m) veya taşıt (örn: 5000 m) havzası ile sınırlar. 0 = Global ağ ölçeği. "
            "Yarıçap closeness'ı da betweenness'ı da sınırlar: yalnız yarıçap içindeki en kısa yollar sayılır. "
            "Yarıçap yer metresidir (EPSG:3857 gibi ölçekli sistemlerde de doğru); mesafeler metre olarak hesaplanır. "
            "Maliyet alanı seçilirse yarıçap o alanın biriminde okunur. Maliyet alanı boşsa yol uzunluğu "
            "kullanılır; hazır cost_fwd/cost_rev sütunları kendiliğinden kullanılmaz, geometriyle "
            "uyuşmuyorlarsa uyarılır.\n"
            "Maliyet alanında NULL, sıfır ya da negatif değer varsa işlem durur (uzunluk yerine konmaz). "
            "Örneklem kaynakları deterministiktir (eşit aralıklı); iptal edilen koşu çıktı yazmaz.\n"
            "Sokak aksları (Line) ve kavşak noktaları (Point) üretilir; ikisi de isteğe bağlıdır, en az biri seçilmelidir."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.NETWORK,
                "Ulaşım / Yol Ağı Katmanı (Line)",
                [QgsProcessing.SourceType.TypeVectorLine]
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.COST_FIELD,
                "Maliyet Alanı (Boş = Metrik Uzunluk)",
                parentLayerParameterName=self.NETWORK,
                optional=True,
                type=QgsProcessingParameterField.DataType.Numeric
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.RADIUS,
                "Analiz Yarıçapı Metre (Örn: 800, 5000; 0 = Global)",
                QgsProcessingParameterNumber.Type.Double,
                800.0,
                minValue=0.0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.SAMPLES,
                "Betweenness Örneklem Kaynak Sayısı (0 = Tam / Kesin Hesap)",
                QgsProcessingParameterNumber.Type.Integer,
                0,
                minValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.EDGES,
                "Sokak Aksları Merkezilik Katmanı (Lines)",
                QgsProcessing.SourceType.TypeVectorLine,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.NODES,
                "Kavşak Düğümleri Merkezilik Katmanı (Points)",
                QgsProcessing.SourceType.TypeVectorPoint,
                optional=True
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        cost_field = self.parameterAsString(parameters, self.COST_FIELD, context)
        radius = self.parameterAsDouble(parameters, self.RADIUS, context) or None
        samples = self.parameterAsInt(parameters, self.SAMPLES, context)
        self.require_projected(network, "Yol ağı")
        want_edges = bool(self.EDGES in parameters and parameters[self.EDGES])
        want_nodes = bool(self.NODES in parameters and parameters[self.NODES])
        if not want_edges and not want_nodes:
            raise QgsProcessingException(
                "En az bir çıktı seçin: aks merkezilikleri (EDGES) ya da kavşak merkezilikleri (NODES).")

        graph, polylines, line_feats = self.network_graph(
            network, cost_field, feedback=feedback, use_prepared_costs=False)
        n = graph.num_nodes
        feedback.pushInfo(f"Graf inşa edildi: {n} düğüm / {graph.num_edges} kenar.")
        # Uzunlukla yönlendirmede mesafeler yer metresine çevrilir: yarıçap metre olarak budar,
        # closeness metreyle ölçülür (EPSG:3857'de de EPSG:5253'teki sonuç).
        unit = 1.0
        if not cost_field:
            unit = layer_units_per_metre(network.sourceCrs(), network.sourceExtent(),
                                         context.transformContext())
        weights = graph.adj_cost / unit if unit != 1.0 else graph.adj_cost
        node_xy = graph.node_xy / unit if unit != 1.0 else graph.node_xy

        feedback.pushInfo("Closeness ve Straightness hesaplanıyor...")
        check_cancel(feedback)
        clo = centrality.closeness_straightness(
            graph.indptr, graph.adj_node, weights, n,
            node_xy=node_xy, radius=radius,
            cancel=feedback.isCanceled,
            progress=progress_callback(feedback, 0.0, 45.0)
        )

        # Motor iptalde döngüden çıkar; yarım diziler yazılmadan önce durdur.
        check_cancel(feedback)
        feedback.pushInfo("Betweenness (Brandes) hesaplanıyor...")
        sources = sample_sources(n, samples)
        if sources is not None:
            feedback.pushInfo(f"Betweenness {len(sources)} eşit aralıklı kaynak düğümle örneklendi "
                              f"({n} düğüm); değerler düğüm sayısına ölçeklendi.")

        # Yarıçap betweenness'ı da sınırlar: budama mesafesi yönlendirme maliyetidir (1.14'te
        # w_prune verilmiyordu, R = 150 global sonucu veriyordu).
        node_bc, edge_bc, _ = centrality.brandes_betweenness(
            graph.indptr, graph.adj_node, weights, n,
            adj_edge=graph.adj_edge, num_edges=graph.num_edges,
            w_prune=weights if radius else None, radius=radius, sources=sources,
            cancel=feedback.isCanceled,
            progress=progress_callback(feedback, 45.0, 50.0)
        )

        check_cancel(feedback)
        feedback.pushInfo("Eigenvector merkeziliği hesaplanıyor...")
        eigen = centrality.eigenvector(graph.indptr, graph.adj_node, n)

        check_cancel(feedback)
        results = {}
        crs = network.sourceCrs()

        # 1. Sokak Aksları (Lines)
        if self.EDGES in parameters and parameters[self.EDGES]:
            edge_max = float(edge_bc.max()) if edge_bc is not None and len(edge_bc) > 0 and edge_bc.max() > 0 else 1.0
            edge_fields = self.make_fields(
                ("betweenness", DOUBLE),
                ("betw_norm", DOUBLE),
                ("clo_mean", DOUBLE),
                ("str_mean", DOUBLE),
                base=network.fields()
            )
            e_sink, e_dest = self.parameterAsSink(
                parameters, self.EDGES, context, edge_fields,
                QgsWkbTypes.Type.LineString, crs
            )
            n_src = len(network.fields())
            for e_idx in range(graph.num_edges):
                u, v = int(graph.edge_from[e_idx]), int(graph.edge_to[e_idx])
                ebc = float(edge_bc[e_idx]) if edge_bc is not None else 0.0
                c_mean = float((clo["closeness"][u] + clo["closeness"][v]) / 2.0)
                s_mean = float((clo["straightness"][u] + clo["straightness"][v]) / 2.0)
                feat = QgsFeature(edge_fields)
                feat.setGeometry(QgsGeometry.fromPolylineXY(
                    [QgsPointXY(float(x), float(y)) for x, y in polylines[e_idx]]
                ))
                attrs = list(line_feats[e_idx].attributes())[:n_src] + [
                    round(ebc, 4),
                    round(ebc / edge_max, 4),
                    round(c_mean, 6),
                    round(s_mean, 4)
                ]
                feat.setAttributes(attrs)
                e_sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)
            results[self.EDGES] = e_dest

        # 2. Kavşak Düğümleri (Points)
        if self.NODES in parameters and parameters[self.NODES]:
            node_max = float(node_bc.max()) if len(node_bc) > 0 and node_bc.max() > 0 else 1.0
            node_fields = self.make_fields(
                ("node_id", INT),
                ("degree", INT),
                ("reach", INT),
                ("closeness", DOUBLE),
                ("harm_clo", DOUBLE),
                ("straightness", DOUBLE),
                ("betweenness", DOUBLE),
                ("betw_norm", DOUBLE),
                ("eigenvector", DOUBLE)
            )
            n_sink, n_dest = self.parameterAsSink(
                parameters, self.NODES, context, node_fields,
                QgsWkbTypes.Type.Point, crs
            )
            degs = graph.degrees()
            for i in range(n):
                pt = graph.node_xy[i]
                feat = QgsFeature(node_fields)
                feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(pt[0]), float(pt[1]))))
                nbc = float(node_bc[i])
                feat.setAttributes([
                    int(i),
                    int(degs[i]),
                    int(clo["reach"][i]),
                    round(float(clo["closeness"][i]), 6),
                    round(float(clo["harmonic"][i]), 6),
                    round(float(clo["straightness"][i]), 4),
                    round(nbc, 4),
                    round(nbc / node_max, 4),
                    round(float(eigen[i]), 4)
                ])
                n_sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)
            results[self.NODES] = n_dest

        return results

    def createInstance(self):
        return NetworkCentralityAlgorithm()

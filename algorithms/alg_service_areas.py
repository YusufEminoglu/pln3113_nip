# -*- coding: utf-8 -*-
"""PLN3113 NİP - Hizmet Alanları ve Yürüme İzokronları Analizi.

5 dk (400 m), 10 dk (800 m), 15 dk (1200 m) yürüyüş izokronları (4.8 km/s).
PlanX yüksek performanslı kısmi kenar kırpma ve pedshed motoru.
"""
from __future__ import annotations

import contextlib
import numpy as np

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsLineString,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
    QgsWkbTypes,
)

from ..core.erisim import ERISIM_ADIMI
from ..core.hizmet_alani import (
    ERISIM_M,
    HUCRE_M,
    ORNEK_ADIMI_M,
    IzgaraAlani,
    havza_geometrisi,
    hull_geometri,
    ornekle,
    parca_geometrileri,
)
from ..core.on_cephe import GIRIS_ADIMI_M, ON_CEPHE_AZAMI_M, cephe_girisleri_toplu, giris_erisimi
from ..core.planx_engine import baglanti, isochrone, paths
from ..core.planx_engine.planx_base import (
    DOUBLE,
    GROUP_NETWORK,
    INT,
    STRING,
    BAGLANMA_SINIRI_M,
    PlanXBaseAlgorithm,
    ag_disi_uyarisi,
    check_cancel,
    layer_units_per_metre,
    parse_number_list,
    progress_callback,
)

ALL_LABEL = "TUM_DONATILAR"
#: Bu uzunluğun (yer metresi) altındaki kırpılmış yol parçaları kayan nokta
#: gürültüsüdür, sokak parçası değil (PlanX 4.23.0: eşikte sıfır uzunluklu
#: parça yazılmaz).
MIN_PIECE_M = 1e-3


def parse_breaks(text: str):
    """Eşikleri sıralı ve tekil sayılara çevirir; "on dakika" düz bir Türkçe hata verir."""
    vals = parse_number_list(text, "Yürüme mesafesi eşikleri", "400, 800, 1200",
                             unit_suffixes=("m",))
    return sorted(set(vals))


class ServiceAreasAlgorithm(PlanXBaseAlgorithm):
    GROUP = GROUP_NETWORK
    NETWORK = "NETWORK"
    FACILITIES = "FACILITIES"
    FACILITY_ID = "FACILITY_ID"
    BREAKS = "BREAKS"
    COMBINE = "COMBINE"
    METHOD = "METHOD"
    BUFFER = "BUFFER"
    HULL_DETAIL = "HULL_DETAIL"
    GRID_CELL = "GRID_CELL"
    GRID_REACH = "GRID_REACH"
    RINGS = "RINGS"
    CEPHE = "CEPHE"
    AREAS = "AREAS"
    CIRCLES = "CIRCLES"
    EDGES = "EDGES"
    SUMMARY = "SUMMARY"

    def name(self):
        return "nip_hizmet_izokron"

    def displayName(self):
        return self.tr("4. Hizmet Alanları ve Yürüme İzokronları (Pedshed Analizi)")

    def shortHelpString(self):
        return self.tr(
            "Kentsel hizmet alanları ve yaya izokronları.\n\n"
            "5 dk (400 m), 10 dk (800 m) ve 15 dk (1.200 m) yürüme izokronları (4,8 km/sa ortalama yaya "
            "hızı). Odak: ilkokullar, sağlık ocakları, açık ve yeşil alanlar.\n\n"
            "PlanX'in Dijkstra motoru yolları yürüme mesafesinin bittiği noktada kırpar. Her eşik için "
            "mevzuattaki dairesel etki tamponu da çizilir ve pedshed oranı (ağ havzası alanı / daire alanı) "
            "hesaplanır.\n\n"
            "Ağ ızgarası yöntemi (Valhalla'nın izokron yöntemi): erişilen yollar 10 m aralıkla örneklenir, her "
            "noktanın ağ mesafesi ağdan en fazla 50 m yürüyerek ulaşılan hücrelere yayılır ve eşik konturu "
            "alan olur; alan yolu ve blok kenarlarını izler, uzun üçgenler oluşmaz.\n\n"
            "Poligon donatıda (park, okul...) bütün cephe seçeneği açıkken (varsayılan) hizmet alanı tesisin yola bakan "
            "bütün sınırından başlar: sınır boyunca 20 m aralıklı girişler (yola 100 m içinde olanlar) çok kaynaklı "
            "başlangıçtır, tesis poligonu ilk bandın içindedir ve daire karşılaştırması poligonun tamponudur "
            "(ArcGIS Pro hizmet alanı çözümlemesi gibi; İrdeleme ile aynı kural). Kapalıyken sınır noktaları eski "
            "kuralla (köşeler ve 40 m aralık, yola 150 m) bağlanır; nokta donatıda hiçbir şey değişmez.\n\n"
            "Pedshed oranı 0,40 altındaki donatı kopuk ya da izole sayılır.\n\n"
            "Eşikler ve tampon genişliği yer metresidir ve uzunlukla yönlendirmede katmanın birimine "
            "çevrilir (EPSG:3857 gibi ölçekli sistemlerde de doğru; feet birimli KRS reddedilir); alanlar m², uzunluklar m olarak yazılır. "
            "Yürüme analizidir: tek yön sütunu (dir_code) uygulanmaz, her yol iki yönlü yürünür. "
            "Yönlendirme yol uzunluğuyladır: hazır maliyet sütunları (cost_fwd/cost_rev) kullanılmaz; "
            "geometriyle uyuşmuyorlarsa (yollar sonradan bölünmüş) uyarılır. İptal edilen koşu çıktı yazmaz."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.NETWORK, self.tr("Yol ağı (aks çizgileri)"), [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.FACILITIES, self.tr("Donatı noktaları ya da poligonları"),
            [QgsProcessing.SourceType.TypeVectorAnyGeometry]))
        self.addParameter(QgsProcessingParameterField(
            self.FACILITY_ID, self.tr("Donatı ad ya da kimlik sütunu"),
            parentLayerParameterName=self.FACILITIES, optional=True))
        self.addParameter(QgsProcessingParameterString(
            self.BREAKS,
            self.tr("Yürüme eşikleri (m, virgülle; ör. 400, 800, 1200)"),
            "400, 800, 1200"))
        self.addParameter(QgsProcessingParameterEnum(
            self.COMBINE, self.tr("Analiz kapsamı"),
            options=[self.tr("Birleşik havza (en yakın donatı)"),
                     self.tr("Her donatı için ayrı ve birleşik")],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterEnum(
            self.METHOD, self.tr("İzokron yöntemi"),
            options=[self.tr("Yol tamponu (önerilen)"),
                     self.tr("İçbükey zarf"),
                     self.tr("Dışbükey zarf"),
                     self.tr("Ağ ızgarası (Valhalla yöntemi)")],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.BUFFER, self.tr("Yol tamponu genişliği (m)"),
            QgsProcessingParameterNumber.Type.Double, 35.0, minValue=1.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.HULL_DETAIL,
            self.tr("İçbükey zarf ayrıntısı (0 = sıkı, 1 = dışbükey)"),
            QgsProcessingParameterNumber.Type.Double, 0.3,
            minValue=0.01, maxValue=1.0))
        hucre = QgsProcessingParameterNumber(
            self.GRID_CELL, self.tr("Ağ ızgarası hücre boyu (m; yalnız Ağ ızgarası yönteminde)"),
            QgsProcessingParameterNumber.Type.Double, HUCRE_M, minValue=2.0, maxValue=100.0)
        hucre.setFlags(hucre.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
        self.addParameter(hucre)
        erisim = QgsProcessingParameterNumber(
            self.GRID_REACH, self.tr("Ağdan çıkma payı (m; yalnız Ağ ızgarası yönteminde)"),
            QgsProcessingParameterNumber.Type.Double, ERISIM_M, minValue=5.0, maxValue=300.0)
        erisim.setFlags(erisim.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
        self.addParameter(erisim)
        self.addParameter(QgsProcessingParameterBoolean(
            self.RINGS, self.tr("Bantları halka (fark) olarak üret"), False))
        self.addParameter(QgsProcessingParameterBoolean(
            self.CEPHE, self.tr("Çokgen tesis: bütün cephe (yalnız poligon donatı katmanında)"), True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.AREAS, self.tr("Yürüme izokronları"),
            type=QgsProcessing.SourceType.TypeVectorPolygon))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.CIRCLES, self.tr("Mevzuat etki daireleri (kuş uçuşu)"),
            type=QgsProcessing.SourceType.TypeVectorPolygon))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.EDGES, self.tr("Erişilen yol parçaları"),
            type=QgsProcessing.SourceType.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SUMMARY, self.tr("Pedshed erişilebilirlik karnesi"),
            type=QgsProcessing.SourceType.TypeVector))

    @staticmethod
    def _hull(points_xy, method, detail, buffer_w=25.0):
        # Zarf kurma core/hizmet_alani.py'dedir (İrdeleme ve Plan Çiz ile ortak).
        return hull_geometri(points_xy, method, detail, buffer_w)

    def processAlgorithm(self, parameters, context, feedback):
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        facilities = self.parameterAsSource(parameters, self.FACILITIES, context)
        fac_id = self.parameterAsString(parameters, self.FACILITY_ID, context)
        breaks = parse_breaks(self.parameterAsString(parameters, self.BREAKS, context))
        per_facility = self.parameterAsEnum(parameters, self.COMBINE, context) == 1
        method = self.parameterAsEnum(parameters, self.METHOD, context)
        buffer_w = self.parameterAsDouble(parameters, self.BUFFER, context)
        hull_detail = self.parameterAsDouble(parameters, self.HULL_DETAIL, context)
        grid_cell = self.parameterAsDouble(parameters, self.GRID_CELL, context)
        grid_reach = self.parameterAsDouble(parameters, self.GRID_REACH, context)
        rings = self.parameterAsBoolean(parameters, self.RINGS, context)
        cephe_tum = self.parameterAsBoolean(parameters, self.CEPHE, context)

        self.require_projected(network, "Yol ağı")
        crs = network.sourceCrs()

        # Eşikler yer metresidir: hazır maliyet sütunları (cost_fwd/cost_rev, dakika olabilir)
        # kendiliğinden kullanılmaz, yol uzunluğuyla yönlendirilir (v1.15); eşikler katman
        # birimine çevrilir.
        # Yürüme izokronu: tek yön (dir_code) kuralları uygulanmaz, her yol iki yönlü yürünür.
        graph, polylines, line_feats = self.network_graph(
            network, feedback=feedback, use_prepared_costs=False, use_directions=False)
        unit = layer_units_per_metre(crs, network.sourceExtent(), context.transformContext())
        if abs(unit - 1.0) > 0.01:
            feedback.pushInfo(
                f"Eşikler yer metresidir; bu katmanda 1 m = {unit:.4g} katman birimi, "
                "eşikler çevrildi.")
        len_scale = 1.0 / unit
        area_scale = len_scale * len_scale
        buffer_u = buffer_w * unit
        f_xy, f_feats = self.source_points(facilities, crs, context.transformContext())
        n_fac = len(f_xy)
        if n_fac == 0:
            raise QgsProcessingException("Donatı katmanında geçerli nokta bulunamadı.")

        labels = []
        seen = {}
        id_idx = facilities.fields().lookupField(fac_id) if fac_id else -1
        for i, f in enumerate(f_feats):
            if id_idx >= 0:
                v = f.attributes()[id_idx]
                lab = str(v) if v is not None else str(i + 1)
            else:
                lab = str(i + 1)
            if lab in seen or lab == ALL_LABEL:
                seen[lab] = seen.get(lab, 1) + 1
                lab = f"{lab}_{seen[lab]}"
            seen.setdefault(lab, 1)
            labels.append(lab)

        # Donatı en yakın yol kenarına bağlanır (poligon donatı sınır noktalarından: köşeler ve 40 m
        # aralık); bağlanma mesafesi yürümeye eklenir. Yola 150 m'den uzak donatı ağ dışıdır.
        f_sets, _ff, _fp = self.source_access_points(
            facilities, crs, context.transformContext(), step=ERISIM_ADIMI * unit)
        index = baglanti.EdgeIndex(polylines)
        f_access, f_far, _en = self.connect_to_network(index, f_sets, unit)
        fac_geoms = None
        if cephe_tum and _fp:
            # Poligon donatı: yola bakan bütün cephe (core/on_cephe.py, İrdeleme ile aynı kural)
            xform = (QgsCoordinateTransform(facilities.sourceCrs(), crs, context.transformContext())
                     if facilities.sourceCrs() != crs else None)
            fac_geoms = []
            for _f in _ff:
                g_ = QgsGeometry(_f.geometry())
                if xform is not None:
                    g_.transform(xform)
                fac_geoms.append(g_)
            girisler = cephe_girisleri_toplu(fac_geoms, index, unit, GIRIS_ADIMI_M, ON_CEPHE_AZAMI_M)
            f_access = [giris_erisimi(g_) for g_ in girisler]
            f_far = [i for i, a_ in enumerate(f_access) if not a_]
        if len(f_far) == n_fac:
            raise QgsProcessingException(
                f"Bütün donatılar yol ağına {BAGLANMA_SINIRI_M:g} m'den uzak; izokron çizilemez. "
                "Donatı ve yol katmanlarının aynı yerde olduğunu denetleyin.")
        if f_far:
            feedback.pushWarning(ag_disi_uyarisi(len(f_far), "donatı") + " Bu donatıların izokronu yok.")
        parca = self.main_network_report(graph, [("donatı", f_access)])
        if parca:
            feedback.pushWarning(parca)

        max_break = breaks[-1] * unit
        entries = []
        node_src = []
        node_off = []
        source_owner = []
        per_sources = []
        per_entries = []
        for i in range(n_fac):
            sources_i, offsets_i = [], []
            for e, t, snap_cost in f_access[i]:
                entries.append((e, t, snap_cost))
                for node, off in baglanti.access_entries(graph, e, t, snap_cost):
                    sources_i.append(node)
                    offsets_i.append(off)
            node_src.extend(sources_i)
            node_off.extend(offsets_i)
            source_owner.extend([i] * len(sources_i))
            per_sources.append((sources_i, offsets_i))
            per_entries.append(list(f_access[i]))

        node_src_a = np.asarray(node_src, dtype=np.int64)
        node_off_a = np.asarray(node_off, dtype=np.float64)
        dist_all, label_all = paths.multi_source_offset(
            graph.indptr, graph.adj_node, graph.adj_cost, graph.num_nodes,
            node_src_a, node_off_a, cutoff=max_break)

        check_cancel(feedback)
        feedback.setProgress(20.0)
        scopes = [(ALL_LABEL, dist_all, entries, None)]
        if per_facility:
            for i in range(n_fac):
                check_cancel(feedback)
                s_i, o_i = per_sources[i]
                d_i, _ = paths.multi_source_offset(
                    graph.indptr, graph.adj_node, graph.adj_cost, graph.num_nodes,
                    np.asarray(s_i, dtype=np.int64),
                    np.asarray(o_i, dtype=np.float64),
                    cutoff=max_break)
                scopes.append((labels[i], d_i, per_entries[i], i))

        reach = {}
        for si, (lab, dist, ent, _fi) in enumerate(scopes):
            for brk in breaks:
                check_cancel(feedback)
                reach[(lab, brk)] = isochrone.reach_intervals(
                    dist, graph.edge_from, graph.edge_to, graph.edge_cost,
                    brk * unit, entries=ent, reverse_cost=graph.edge_rev_cost,
                    directions=graph.edge_direction)

        def pieces_geoms(lab, brk):
            return parca_geometrileri(polylines, reach.get((lab, brk), {}))

        def street_len(lab, brk):
            return float(sum(
                isochrone.interval_length(iv) * float(graph.edge_len[e])
                for e, iv in reach.get((lab, brk), {}).items())) * len_scale

        # 1. EDGES SINK
        edge_fields = self.make_fields(
            ("donati", STRING), ("mesafe_m", DOUBLE), ("sure_dk", DOUBLE),
            ("parca_uzunluk_m", DOUBLE))
        edge_sink, edges_dest = self.parameterAsSink(
            parameters, self.EDGES, context, edge_fields,
            QgsWkbTypes.Type.LineString, crs)

        for bi, brk in enumerate(breaks):
            prev = breaks[bi - 1] if bi else None
            cur = reach.get((ALL_LABEL, brk), {})
            for e, iv in cur.items():
                band_iv = iv if prev is None else isochrone.subtract_intervals(
                    iv, reach[(ALL_LABEL, prev)].get(e, []))
                for lo, hi in band_iv:
                    piece_len = float(graph.edge_len[e]) * (hi - lo) * len_scale
                    if piece_len < MIN_PIECE_M:
                        continue  # kayan nokta kırıntısı, sokak parçası değil
                    arr = isochrone.cut_polyline(polylines[e], lo, hi)
                    if arr is None:
                        continue
                    da = float(dist_all[graph.edge_from[e]])
                    db = float(dist_all[graph.edge_to[e]])
                    win = label_all[graph.edge_from[e] if da <= db else graph.edge_to[e]]
                    fac_lab = labels[source_owner[int(win)]] if win >= 0 and int(win) < len(source_owner) else ""
                    out = QgsFeature(edge_fields)
                    out.setGeometry(QgsGeometry(QgsLineString(arr[:, 0].tolist(), arr[:, 1].tolist())))
                    sure = round(float(brk) / (4800.0 / 60.0), 1)
                    out.setAttributes([fac_lab, float(brk), sure, round(piece_len, 3)])
                    edge_sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)

        # 2. CIRCLES SINK
        circle_fields = self.make_fields(
            ("donati", STRING), ("mesafe_m", DOUBLE), ("sure_dk", DOUBLE), ("alan_m2", DOUBLE))
        circle_sink, circles_dest = self.parameterAsSink(
            parameters, self.CIRCLES, context, circle_fields,
            QgsWkbTypes.Type.MultiPolygon, crs)
        circle_area = {}
        for brk in breaks:
            discs = []
            sure = round(float(brk) / (4800.0 / 60.0), 1)
            for i in range(n_fac):
                # çokgen donatıda daire, ön cephe bulucunun tek noktalı (klasik) ön cephesinden (İrdeleme ile aynı);
                # yola uzak donatıda ada içindeki noktadan
                if fac_geoms is not None:
                    merkez = (QgsPointXY(*girisler[i][0].nokta) if girisler[i]
                              else fac_geoms[i].pointOnSurface().asPoint())
                else:
                    merkez = QgsPointXY(*f_xy[i])
                disc = QgsGeometry.fromPointXY(merkez).buffer(brk * unit, 64)
                discs.append(disc)
                circle_area[(labels[i], brk)] = float(disc.area()) * area_scale
                if per_facility:
                    f = QgsFeature(circle_fields)
                    disc_multi = QgsGeometry(disc)
                    if not disc_multi.isMultipart():
                        disc_multi.convertToMultiType()
                    f.setGeometry(disc_multi)
                    f.setAttributes([labels[i], float(brk), sure, float(disc.area()) * area_scale])
                    circle_sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)
            merged = QgsGeometry.unaryUnion(discs)
            circle_area[(ALL_LABEL, brk)] = float(merged.area()) * area_scale
            f = QgsFeature(circle_fields)
            if not merged.isMultipart():
                merged.convertToMultiType()
            f.setGeometry(merged)
            f.setAttributes([ALL_LABEL, float(brk), sure, float(merged.area()) * area_scale])
            circle_sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        # 3. AREAS SINK
        area_fields = self.make_fields(
            ("donati", STRING), ("mesafe_m", DOUBLE), ("sure_dk", DOUBLE),
            ("alan_m2", DOUBLE), ("pedshed", DOUBLE), ("durum", STRING))
        area_sink, areas_dest = self.parameterAsSink(
            parameters, self.AREAS, context, area_fields,
            QgsWkbTypes.Type.MultiPolygon, crs)

        cum_area = {}
        ilerleme = progress_callback(feedback, 40.0, 55.0)
        for si, (lab, dist, ent, fi) in enumerate(scopes):
            ilerleme(si / max(1, len(scopes)))
            prev_geom = None
            izgara = None
            if method == 3:
                # Ağ ızgarası: kenarlar örneklenir, maliyet ızgaraya yayılır, her eşik için kontur alınır
                izgara = IzgaraAlani(ornekle(polylines, dist, graph, ent, max_break, ORNEK_ADIMI_M * unit),
                                     grid_cell * unit, grid_reach * unit)
            fac_pts = ([QgsPointXY(*f_xy[i]) for i in range(n_fac)]
                       if fi is None else [QgsPointXY(*f_xy[fi])])
            for bi, brk in enumerate(breaks):
                check_cancel(feedback)
                pieces = pieces_geoms(lab, brk)
                # Poligon kurma kuralı core/hizmet_alani.py'dedir (İrdeleme ve Plan Çiz ile ortak).
                geom = havza_geometrisi(pieces, fac_pts, brk * unit, unit, method, buffer_u, hull_detail, izgara=izgara)
                if fac_geoms is not None:
                    # tesis poligonu ilk bandın içindedir (Esri)
                    kendi = fac_geoms if fi is None else [fac_geoms[fi]]
                    geom = QgsGeometry.unaryUnion([g_ for g_ in ([geom] if geom is not None else []) + kendi
                                                   if g_ is not None and not g_.isEmpty()])
                if geom is None:
                    cum_area[(lab, brk)] = 0.0
                    prev_geom = None
                    continue

                c_a = circle_area.get((lab, brk), 1.0)
                n_a = float(geom.area()) * area_scale
                cum_area[(lab, brk)] = n_a
                ratio = n_a / c_a if c_a > 0 else 0.0
                durum = "İzole (<0.40)" if ratio < 0.40 else "Erişilebilir (>=0.40)"
                sure = round(float(brk) / (4800.0 / 60.0), 1)

                out_geom = geom
                if rings and prev_geom is not None:
                    with contextlib.suppress(Exception):
                        diff = geom.difference(prev_geom)
                        if diff is not None and not diff.isEmpty():
                            if not diff.isGeosValid():
                                diff = diff.makeValid()
                            if diff.type() == QgsWkbTypes.GeometryType.PolygonGeometry:
                                out_geom = diff

                if not out_geom.isMultipart():
                    out_geom.convertToMultiType()

                f = QgsFeature(area_fields)
                f.setGeometry(out_geom)
                f.setAttributes([lab, float(brk), sure, float(out_geom.area()) * area_scale,
                                 round(ratio, 3), durum])
                area_sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)
                prev_geom = geom

        # 4. SUMMARY SINK
        sum_fields = self.make_fields(
            ("donati", STRING), ("mesafe_m", DOUBLE), ("sure_dk", DOUBLE),
            ("daire_alani_m2", DOUBLE), ("havza_alani_m2", DOUBLE),
            ("pedshed", DOUBLE), ("durum", STRING), ("yol_uzunlugu_m", DOUBLE))
        sum_sink, summary_dest = self.parameterAsSink(
            parameters, self.SUMMARY, context, sum_fields,
            QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem())

        scope_labels = [lab for lab, _, _, _ in scopes]
        for lab in scope_labels:
            for brk in breaks:
                c_area = circle_area.get((lab, brk), 0.0)
                n_area = cum_area.get((lab, brk), 0.0)
                ratio = n_area / c_area if c_area > 0 else 0.0
                durum = "İzole (<0.40)" if ratio < 0.40 else "Erişilebilir (>=0.40)"
                sure = round(float(brk) / (4800.0 / 60.0), 1)
                f = QgsFeature(sum_fields)
                f.setAttributes([lab, float(brk), sure, round(c_area, 1), round(n_area, 1),
                                 round(ratio, 3), durum, round(street_len(lab, brk), 1)])
                sum_sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        check_cancel(feedback)
        feedback.pushInfo(self.tr("Hizmet alanları ve pedshed analizi başarıyla tamamlandı."))
        return {
            self.AREAS: areas_dest,
            self.CIRCLES: circles_dest,
            self.EDGES: edges_dest,
            self.SUMMARY: summary_dest,
        }

    def createInstance(self):
        return ServiceAreasAlgorithm()

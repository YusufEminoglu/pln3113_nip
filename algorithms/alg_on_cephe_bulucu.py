# -*- coding: utf-8 -*-
"""Ada, Parsel ve Bina İçin Ön Cephe ve Servis Alma Noktası Bulucu Algoritması.

PLN3113 - Tire NİP Analiz Stüdyosu

v1.15: her poligon nesne kimliğiyle (kendisi) gruplanır ve tek ön cephe noktası alır. 1.14 kenarları
alt algoritmalarla parçalayıp "fid"/"id" özniteliğiyle grupluyordu: bellek katmanında her kenar ayrı
grup oluyordu (3 poligon -> 12 nokta), boş ya da yinelenen kimlikte bütün poligonlar tek nokta
veriyordu; coğrafi KRS'de mesafeler derece (0,0 m) çıkıyordu.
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
    QgsProcessingParameterNumber,
    QgsWkbTypes,
)

from ..core.compat import FIELD_DOUBLE, FIELD_LONG
from ..core.planx_engine import baglanti
from ..core.planx_engine.planx_base import (
    PlanXBaseAlgorithm,
    check_cancel,
    layer_units_per_metre,
)


def _dis_halka_kenarlari(geom):
    """Poligonun (çok parçalıysa her parçanın) dış halka kenarları: (a, b) uç dizileri."""
    g = QgsGeometry(geom)
    if g.constGet() is not None and g.constGet().hasCurvedSegments():
        g = QgsGeometry(g.constGet().segmentize())
    parcalar = g.asGeometryCollection() if g.isMultipart() else [g]
    a, b = [], []
    for parca in parcalar:
        halkalar = parca.asPolygon()
        if not halkalar or len(halkalar[0]) < 2:
            continue
        xy = np.asarray([(p.x(), p.y()) for p in halkalar[0]], dtype=np.float64)
        a.append(xy[:-1])
        b.append(xy[1:])
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return np.concatenate(a), np.concatenate(b)


class OnCepheBulucuAlgorithm(PlanXBaseAlgorithm):
    INPUT_POLYGONS = 'INPUT_POLYGONS'
    INPUT_ROADS = 'INPUT_ROADS'
    MAX_DISTANCE = 'MAX_DISTANCE'
    OUTPUT_LINES = 'OUTPUT_LINES'
    OUTPUT_POINTS = 'OUTPUT_POINTS'

    GROUP = '05. Ulaşım ve Network Analizleri'
    GROUP_ID = '05_ulasim_network_analizleri'

    def name(self):
        return 'on_cephe_ve_servis_noktasi_bulucu'

    def displayName(self):
        return '1. Ada / Parsel / Bina Ön Cephe ve Servis Noktası Bulucu'

    def shortHelpString(self):
        return (
            "İmar adası, parsel veya bina poligonlarının dış sınır kenarlarından yol ağına en yakın "
            "olanını (ön cephe) bulur. Her poligon için tek bir sonuç üretilir.\n\n"
            "Çıktılar:\n"
            "1. En yakın servis yoluna bağlantı çizgisi (ön cephe kenarının orta noktasından yola, "
            "servis_mesafe_m özniteliğiyle)\n"
            "2. Servis aldığı cephe noktası (ağ analizlerinde 'Nereden / Origin' başlangıç noktası olarak "
            "kullanılır)\n\n"
            "Azami arama mesafesinden (m) uzak poligonun ön cephesi bulunmaz ve uyarılır. Mesafeler yer "
            "metresidir; coğrafi (derece) ya da feet birimli koordinat sistemi reddedilir (EPSG:3857 gibi "
            "ölçekli sistemlerde mesafe metreye çevrilir). poly_fid poligonun nesne kimliğidir."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_POLYGONS,
                'Poligon Katmanı (Ada, Parsel veya Bina)',
                [QgsProcessing.SourceType.TypeVectorPolygon]
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_ROADS,
                'Ulaşım / Yol Aksları Katmanı (Line)',
                [QgsProcessing.SourceType.TypeVectorLine]
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_DISTANCE,
                'Azami Arama Mesafesi (m)',
                QgsProcessingParameterNumber.Type.Double,
                100.0,
                minValue=1.0,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_LINES,
                'En Yakın Servis Yoluna Bağlantı Çizgileri (Line)',
                QgsProcessing.SourceType.TypeVectorLine
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_POINTS,
                'Servis Aldığı Cephe Noktaları - Origin (Point)',
                QgsProcessing.SourceType.TypeVectorPoint
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        source_poly = self.parameterAsSource(parameters, self.INPUT_POLYGONS, context)
        source_roads = self.parameterAsSource(parameters, self.INPUT_ROADS, context)
        if not source_poly or not source_roads:
            raise QgsProcessingException("Poligon ve yol katmanlarını seçin.")
        max_dist = (self.parameterAsDouble(parameters, self.MAX_DISTANCE, context)
                    if parameters.get(self.MAX_DISTANCE) not in (None, "") else 100.0)
        if max_dist <= 0:
            max_dist = 100.0
        self.require_projected(source_poly, "Poligon katmanı")
        self.require_projected(source_roads, "Yol katmanı")
        crs = source_poly.sourceCrs()
        tc = context.transformContext()
        unit = layer_units_per_metre(crs, source_poly.sourceExtent(), tc)

        feedback.setProgressText("Yollar okunuyor")
        polylines, _ = self.source_polylines(source_roads, feedback, target_crs=crs, transform_context=tc)
        index = baglanti.EdgeIndex(polylines)
        check_cancel(feedback)

        feedback.setProgressText("Poligon kenarları yollara ölçülüyor")
        feats, mids, owner = [], [], []
        for f in source_poly.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            a, b = _dis_halka_kenarlari(g)
            if len(a) == 0:
                continue
            owner.append(np.full(len(a), len(feats), dtype=np.int64))
            mids.append((a + b) / 2.0)
            feats.append(f)
        if not feats:
            raise QgsProcessingException("Poligon katmanında geçerli poligon yok.")
        mids = np.concatenate(mids)
        owner = np.concatenate(owner)
        feedback.setProgress(30.0)
        _edge, _frac, dist, proj = index.nearest(mids)
        check_cancel(feedback)
        # Her poligonun yola en yakın kenarı: (poligon, mesafe) sırasında ilk kayıt.
        order = np.lexsort((dist, owner))
        first = np.ones(len(order), dtype=bool)
        first[1:] = owner[order][1:] != owner[order][:-1]
        best = order[first]
        limit = max_dist * unit
        within = best[dist[best] <= limit]
        far = len(best) - len(within)
        feedback.setProgress(60.0)

        # Girdide önceki koşudan poly_fid / servis_mesafe_m varsa düşer, yeni değerler aynı adla yazılır.
        fields, kept = self.make_output_fields(("poly_fid", FIELD_LONG), ("servis_mesafe_m", FIELD_DOUBLE),
                                               base=source_poly.fields(), feedback=feedback)
        sink_lines, dest_lines = self.parameterAsSink(
            parameters, self.OUTPUT_LINES, context, fields, QgsWkbTypes.Type.LineString, crs)
        sink_pts, dest_pts = self.parameterAsSink(
            parameters, self.OUTPUT_POINTS, context, fields, QgsWkbTypes.Type.Point, crs)
        for k in within:
            feat = feats[int(owner[k])]
            mesafe = round(float(dist[k]) / unit, 2)
            girdi = feat.attributes()
            attrs = [girdi[i] for i in kept] + [int(feat.id()), mesafe]
            cephe = QgsPointXY(float(mids[k, 0]), float(mids[k, 1]))
            yol = QgsPointXY(float(proj[k, 0]), float(proj[k, 1]))
            if sink_lines is not None:
                lf = QgsFeature(fields)
                lf.setGeometry(QgsGeometry.fromPolylineXY([cephe, yol]))
                lf.setAttributes(attrs)
                sink_lines.addFeature(lf, QgsFeatureSink.Flag.FastInsert)
            if sink_pts is not None:
                pf = QgsFeature(fields)
                pf.setGeometry(QgsGeometry.fromPointXY(cephe))
                pf.setAttributes(attrs)
                sink_pts.addFeature(pf, QgsFeatureSink.Flag.FastInsert)
        if far:
            feedback.pushWarning(
                f"{far} poligon yola {max_dist:g} m'den uzak; ön cephesi bulunmadı (azami arama "
                "mesafesini artırabilirsiniz).")
        feedback.pushInfo(
            f"Toplam {len(within)} adet ada/parsel/bina için ön cephe ve servis noktası oluşturuldu.")
        feedback.setProgress(100.0)
        return {self.OUTPUT_LINES: dest_lines, self.OUTPUT_POINTS: dest_pts}

    def createInstance(self):
        return OnCepheBulucuAlgorithm()


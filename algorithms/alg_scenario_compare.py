# -*- coding: utf-8 -*-
"""PLN3113 NİP - A/B Senaryosu: Mevcut ve Meri Plan Karşılaştırma Analizi.

Her iki yol ağında Space Syntax ve erişim analizleri çalıştırılır;
Delta NACH, Delta NAIN, pedshed verimlilik artışı ve donatı açığı kapanma fark haritası üretilir.
Dört plan karar başlığı (Kademelenme revizyonu, Yayalaştırma, Yeni donatı seçimi, Topolojik bağlantı)
otomatik olarak sınıflandırılır.
"""
from __future__ import annotations

import numpy as np

from qgis.core import (
    QgsCoordinateReferenceSystem,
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
    QgsRectangle,
    QgsSpatialIndex,
    QgsWkbTypes,
)

from ..core.arayuz import sayi, yuzde
from ..core.erisim import ERISIM_ADIMI
from ..core.planx_engine import baglanti, graphs, isochrone, syntax
from ..core.planx_engine.planx_base import (
    CANCELLED_MESSAGE,
    DOUBLE,
    GROUP_REPORT,
    STRING,
    PlanXBaseAlgorithm,
    check_cancel,
    layer_units_per_metre,
    progress_callback,
)

# --------------------------------------------------------------------------- #
# Karar eşikleri - PlanX 4.23.0 ölçeği için yeniden türetildi (1.2.0).
#
# 1.1.6 eşikleri (dNACH 0.08, dNAIN 0.05, yeni yol NACH < 0.6 ve NAIN < 0.4)
# eski motora göre ayarlanmıştı: NAIN = (NC + 2)^1.2 / (TD + 2) ve yönsüz
# seçim. 4.23.0'da NAIN = NC^1.2 / (TD + 2) ve seçim yönlü segment uçları
# üzerinde, bu yüzden her değer kaydı.
#
# Yöntem (aynı yüzdelik): üç deterministik referans A/B çifti - (1) PlanX
# Generate Demo City düzeni, 10x10 x 100 m ızgara, A çaprazsız / B çapraz
# bulvarlı; (2) 9x6 x 120 m ızgarada çıkmaz sokakların geçişe açılması;
# (3) 8x8 x 90 m ızgarada merkezde dört aksın yayalaştırılması - eski motor
# (1.1.6, git HEAD) ve yeni motorla aracın varsayılan yarıçapı R = 800 m'de
# çözüldü; B segmentleri A'ya bu aracın kendi kuralıyla (orta nokta <= 20 m)
# eşlendi (529 eşleşen çift, 565 B segmenti). Her eski eşiğin eski dağılımdaki
# yüzdeliği bulundu ve yeni dağılımda aynı yüzdelikteki değer alındı:
#   |dNACH| 0.08 -> yüzdelik 0.777 -> 0.077
#   |dNAIN| 0.05 -> yüzdelik 0.382 -> 0.047
#   NACH_B  0.6  -> yüzdelik 0.005 -> 0.734 (tüm B segmentleri üzerinde)
# NAIN_B 0.4 eski dağılımın en küçük değerinin (1.137) altında kalıyor
# (yüzdelik 0), aynı yüzdelik tanımsız. Bunun yerine iki ölçek arasındaki
# kesin segment ilişkisi kullanıldı: NAIN_yeni = NAIN_eski * (NC/(NC+2))^1.2,
# eşiğe en yakın referans segmentin (en küçük eski NAIN, NC = 104)
# NC'sinde: 0.4 * 0.9774 = 0.391.
# Referans çiftleri ve aynı türetme tests/test_engine_values.py'de yeniden
# kurulur; eşikler orada denetlenir.
# --------------------------------------------------------------------------- #
#: Eşleşen aksta "yük artışı" / "sakinleşme" için NACH farkı eşiği.
DELTA_NACH_THRESHOLD = 0.077
#: Eşleşen aksta "yük artışı" / "sakinleşme" için NAIN farkı eşiği.
DELTA_NAIN_THRESHOLD = 0.047
#: Yeni öneri yol "işlemeyen" sayılır: NACH bunun altında ...
NEW_ROAD_NACH_THRESHOLD = 0.734
#: ... ve NAIN bunun altında.
NEW_ROAD_NAIN_THRESHOLD = 0.391
#: Eşleştirme toleransı ve donatı erişim eşiği (ikisi de yer metresi).
SNAP_TOLERANCE_M = 20.0
COVERAGE_CUTOFF_M = 800.0

DECISION_UPGRADE = "Ulaşım Kademelenmesi Revizyonu"
DECISION_CALM = "Yayalaştırma / Trafik Sakinleştirme"


def true_midpoint(coords):
    """Çizginin uzunluğunun yarısındaki nokta (1.14 orta köşeyi alıyordu: iki köşeli aksta uç)."""
    return isochrone.point_at(coords, 0.5)


#: Bölünmüş/birleşmiş sokak eşlemesi: parça ana aksa en çok bu açıyla (derece) doğrusal sayılır ve
#: parçalar ana aksın en az bu payını örtmelidir.
ALONG_ANGLE_DEG = 20.0
COVER_SHARE = 0.9


def _length(coords):
    return float(np.hypot(*np.diff(np.asarray(coords, dtype=np.float64), axis=0).T).sum())


def _along(p, q, tolerance):
    """``p`` çizgisi ``q`` boyunca mı: p'nin her noktası q'ya ``tolerance`` içinde (yönlü Hausdorff) ve
    p'nin doğrultusu q'nun o kesimdeki doğrultusuyla en çok ``ALONG_ANGLE_DEG`` derece ayrı.

    Döndürür yönlü Hausdorff uzaklığı ya da None (boyunca değil).
    """
    p = np.asarray(p, dtype=np.float64)
    q = np.asarray(q, dtype=np.float64)
    total = _length(p)
    if total <= 0 or len(q) < 2:
        return None
    adim = max(tolerance / 2.0, total / 200.0)
    pts = [isochrone.point_at(p, t) for t in np.linspace(0.0, 1.0, max(2, int(np.ceil(total / adim)) + 1))]
    pts = np.vstack([np.asarray(pts), p])
    a, d = q[:-1], np.diff(q, axis=0)
    l2 = np.maximum((d * d).sum(axis=1), 1e-300)
    t = np.clip((((pts[:, None, :] - a[None, :, :]) * d[None, :, :]).sum(axis=2)) / l2[None, :], 0.0, 1.0)
    proj = a[None, :, :] + d[None, :, :] * t[:, :, None]
    dist = np.hypot(*(proj - pts[:, None, :]).transpose(2, 0, 1))
    yonlu = float(dist.min(axis=1).max())
    if yonlu > tolerance:
        return None
    mid = isochrone.point_at(p, 0.5)
    k = int(np.argmin(np.hypot(*(a + d * np.clip(((mid - a) * d).sum(axis=1) / l2, 0.0, 1.0)[:, None] - mid).T)))
    ucu = p[-1] - p[0]
    if np.hypot(*ucu) <= 0:
        return None
    aci = abs(np.degrees(np.arctan2(ucu[1], ucu[0]) - np.arctan2(d[k][1], d[k][0]))) % 180.0
    if min(aci, 180.0 - aci) > ALONG_ANGLE_DEG:
        return None
    return yonlu


def match_segments(polys_a, polys_b, tolerance):
    """B akslarını A akslarına eşler: {B dizini: [A dizinleri]}.

    1. Bire bir: gerçek orta noktaları ``tolerance`` içinde ve Hausdorff uzaklığı ``tolerance``ı aşmayan
       (boylu boyunca örtüşen) çiftler, en iyi örtüşmeden başlayarak; her aks en çok bir kez. Aynı ağ
       (A == B) her aksı kendisiyle eşler.
    2. Bölünen sokak: eşleşmeyen B parçası bir A aksı boyunca uzanıyorsa (yönlü Hausdorff ve doğrultu)
       o aksa bağlanır; A aksının en az %90'ını örten parçalar birlikte eşlenir (sokak değişmemiş okunur,
       'Yol Kapatma' ve iki 'Yeni Bağlantı' değil).
    3. Birleşen sokak: eşleşmeyen A parçaları bir B aksı boyunca uzanıp onun %90'ını örtüyorsa o B aksı
       bu A parçalarıyla eşlenir (A değerleri uzunlukla ağırlıklanır).
    """
    if not polys_a or not polys_b:
        return {}
    mid_a = np.asarray([true_midpoint(p) for p in polys_a])
    mid_b = np.asarray([true_midpoint(p) for p in polys_b])
    index = QgsSpatialIndex()
    for i, (x, y) in enumerate(mid_a):
        f = QgsFeature(i)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(x), float(y))))
        index.addFeature(f)
    geoms_a, geoms_b = {}, {}

    def geom(cache, polys, k):
        if k not in cache:
            cache[k] = QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in polys[k]])
        return cache[k]

    pairs = []
    for j, (x, y) in enumerate(mid_b):
        rect = QgsRectangle(x - tolerance, y - tolerance, x + tolerance, y + tolerance)
        for i in index.intersects(rect):
            d_mid = float(np.hypot(*(mid_a[i] - mid_b[j])))
            if d_mid > tolerance:
                continue
            haus = geom(geoms_a, polys_a, i).hausdorffDistance(geom(geoms_b, polys_b, j))
            if haus <= tolerance:
                pairs.append((haus, d_mid, j, i))
    pairs.sort()
    used_a, out = set(), {}
    for _h, _d, j, i in pairs:
        if j in out or i in used_a:
            continue
        out[j] = [i]
        used_a.add(i)

    def box_index(polys):
        idx = QgsSpatialIndex()
        for k, coords in enumerate(polys):
            f = QgsFeature(k)
            f.setGeometry(geom(geoms_a if polys is polys_a else geoms_b, polys, k))
            idx.addFeature(f)
        return idx

    def candidates(idx, coords):
        c = np.asarray(coords, dtype=np.float64)
        rect = QgsRectangle(float(c[:, 0].min()) - tolerance, float(c[:, 1].min()) - tolerance,
                            float(c[:, 0].max()) + tolerance, float(c[:, 1].max()) + tolerance)
        return idx.intersects(rect)

    len_a = [_length(c) for c in polys_a]
    len_b = [_length(c) for c in polys_b]
    # 2. Bölünen sokak: B parçaları -> tek A aksı.
    serbest_b = [j for j in range(len(polys_b)) if j not in out]
    if serbest_b:
        idx_a = box_index(polys_a)
        grup = {}
        for j in serbest_b:
            en_iyi = None
            for i in candidates(idx_a, polys_b[j]):
                d = _along(polys_b[j], polys_a[i], tolerance)
                if d is not None and (en_iyi is None or d < en_iyi[0]):
                    en_iyi = (d, i)
            if en_iyi is not None:
                grup.setdefault(en_iyi[1], []).append(j)
        for i, parcalar in grup.items():
            onceki = [j for j, eslesen in out.items() if i in eslesen]
            ortu = sum(len_b[j] for j in parcalar + onceki)
            if ortu >= COVER_SHARE * len_a[i]:
                for j in parcalar:
                    out[j] = [i]
                used_a.add(i)
    # 3. Birleşen sokak: A parçaları -> tek B aksı.
    serbest_a = [i for i in range(len(polys_a)) if i not in used_a]
    if serbest_a:
        idx_b = box_index(polys_b)
        grup = {}
        for i in serbest_a:
            en_iyi = None
            for j in candidates(idx_b, polys_a[i]):
                d = _along(polys_a[i], polys_b[j], tolerance)
                if d is not None and (en_iyi is None or d < en_iyi[0]):
                    en_iyi = (d, j)
            if en_iyi is not None:
                grup.setdefault(en_iyi[1], []).append(i)
        for j, parcalar in grup.items():
            onceki = out.get(j, [])
            ortu = sum(len_a[i] for i in parcalar + onceki)
            if ortu >= COVER_SHARE * len_b[j]:
                out[j] = onceki + parcalar
                used_a.update(parcalar)
    return out


def classify_matched(d_nach, d_nain):
    """Eşleşen bir aksın (durum, plan kararı) sınıfı."""
    if d_nach > DELTA_NACH_THRESHOLD or d_nain > DELTA_NAIN_THRESHOLD:
        return "Mevcut Aks: Yük Artışı (Kritik Arter)", DECISION_UPGRADE
    if d_nach < -DELTA_NACH_THRESHOLD or d_nain < -DELTA_NAIN_THRESHOLD:
        return "Mevcut Aks: Sakinleşen Trafik", DECISION_CALM
    return "Mevcut Aks: Kararlı / Değişmeyen", "Mevcut Karakter Korunacak"


def classify_new_road(nach_b, nain_b):
    """Eşleşmeyen (yeni) bir B aksının plan kararı."""
    if nach_b < NEW_ROAD_NACH_THRESHOLD and nain_b < NEW_ROAD_NAIN_THRESHOLD:
        return "İşlemeyen Öneri Yol (Kademelenme Revizyonu)"
    return "Stratejik Yeni Bağlantı Aksı"


class ScenarioCompareAlgorithm(PlanXBaseAlgorithm):
    GROUP = GROUP_REPORT
    NETWORK_A = "NETWORK_A"
    NETWORK_B = "NETWORK_B"
    RADIUS = "RADIUS"
    FACILITIES = "FACILITIES"
    DEMAND = "DEMAND"
    POP_FIELD = "POP_FIELD"
    DIFF_NETWORK = "DIFF_NETWORK"
    SUMMARY_TABLE = "SUMMARY_TABLE"

    def name(self):
        return "nip_scenario_compare"

    def displayName(self):
        return self.tr("6. A/B Senaryo Karşılaştırması (Mevcut ve Meri Plan Fark Haritası)")

    def shortHelpString(self):
        return self.tr(
            "Mevcut ve meri plan senaryolarının karşılaştırması (A/B).\n\n"
            "Mevcut yol ağı (A) ile meri ya da öneri plan yol ağı (B) üzerinde Space Syntax ve erişim "
            "analizlerini birlikte çalıştırır.\n\n"
            "Fark haritası ve ölçüler:\n"
            "- NACH farkı = meri NACH − mevcut NACH (geçiş ve arter yükü değişimi)\n"
            "- NAIN farkı = meri NAIN − mevcut NAIN (varış ve erişilebilirlik potansiyeli değişimi)\n"
            "- Dört plan kararı başlığı:\n"
            "  1. Ulaşım kademelenmesi revizyonu: İşlemeyen öneri yollar ile aşırı yük altındaki arterler\n"
            "  2. Yayalaştırma ve trafik sakinleştirme: Arasta/MİA çevresindeki sakinleşen veya yayalaştırılacak akslar\n"
            "  3. Yeni donatı yeri seçimi: NAIN farkı yüksek odaklara donatı önceliği\n"
            "  4. Topolojik ve fiziksel bağlantılar: Kritik darboğazlar ve köprü/altgeçit önerileri\n\n"
            "Eşikler (PlanX 4.23.0 ölçeği; R = 800 m referans ağlarında aynı yüzdelikle türetildi): "
            f"|dNACH| > {sayi(DELTA_NACH_THRESHOLD, 3)}, |dNAIN| > {sayi(DELTA_NAIN_THRESHOLD, 3)}; yeni yol "
            f"işlemiyor: NACH < {sayi(NEW_ROAD_NACH_THRESHOLD, 3)} ve NAIN < {sayi(NEW_ROAD_NAIN_THRESHOLD, 3)}. "
            "1.1.6 sonuçlarıyla karşılaştırılamaz. Yarıçap yer metresidir. A ve B aksları bire bir eşlenir: "
            "gerçek orta noktaları (uzunluğun yarısı) 20 m içinde ve boylu boyunca örtüşen (Hausdorff "
            "uzaklığı en çok 20 m) çiftler; aynı ağ iki kez verilirse bütün akslar değişmez çıkar. B bir A sokağını "
            "yalnız bölüyorsa (parçalar sokak boyunca ve onun en az %90'ını örtüyor) parçalar o sokakla "
            "eşlenir, sokak kapatılmış ya da yeni okunmaz; birleşen parçalar da aynı biçimde eşlenir. "
            "Kapsama satırı 800 m yürüme mesafesidir, tek yön sütunu uygulanmaz. İptal edilen koşu "
            "çıktı yazmaz."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.NETWORK_A, self.tr("Senaryo A: mevcut yol ağı"), [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.NETWORK_B, self.tr("Senaryo B: meri ya da öneri plan yol ağı"),
            [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterNumber(
            self.RADIUS, self.tr("Space Syntax yarıçapı (m)"),
            QgsProcessingParameterNumber.Type.Double, 800.0, minValue=100.0))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.FACILITIES, self.tr("Donatı noktaları (erişim kıyası için)"),
            [QgsProcessing.SourceType.TypeVectorAnyGeometry], optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.DEMAND, self.tr("Talep: ada nüfus merkezleri"),
            [QgsProcessing.SourceType.TypeVectorAnyGeometry], optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.POP_FIELD, self.tr("Talep nüfus sütunu"),
            parentLayerParameterName=self.DEMAND, optional=True,
            type=QgsProcessingParameterField.DataType.Numeric))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.DIFF_NETWORK, self.tr("Ağ fark haritası (NACH ve NAIN farkı)"),
            type=QgsProcessing.SourceType.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SUMMARY_TABLE, self.tr("A/B karşılaştırma karnesi"),
            type=QgsProcessing.SourceType.TypeVector))

    def _run_syntax(self, network_source, radius, feedback, step_label, context=None, progress=None):
        feedback.pushInfo(self.tr(f"{step_label}: Space Syntax grafı kuruluyor..."))
        polylines, line_feats = self.source_polylines(network_source)
        seg_graph = graphs.build_segment_graph(polylines)
        per_metre = layer_units_per_metre(
            network_source.sourceCrs(), network_source.sourceExtent(),
            context.transformContext() if context is not None else None)
        feedback.pushInfo(self.tr(f"{step_label}: {seg_graph.n} segment analiz ediliyor (R={radius:g} m)..."))
        res = syntax.segment_angular_analysis(
            seg_graph, radius=radius * per_metre, cancel=feedback.isCanceled, progress=progress)
        if res.get("cancelled"):
            # Yarım diziler asla sonuç olarak yazılmaz.
            raise QgsProcessingException(CANCELLED_MESSAGE)
        nach = res["nach"]
        nain = res["nain"]
        return seg_graph, polylines, line_feats, nach, nain

    def processAlgorithm(self, parameters, context, feedback):
        source_a = self.parameterAsSource(parameters, self.NETWORK_A, context)
        source_b = self.parameterAsSource(parameters, self.NETWORK_B, context)
        radius = self.parameterAsDouble(parameters, self.RADIUS, context)
        facilities = self.parameterAsSource(parameters, self.FACILITIES, context)
        demand = self.parameterAsSource(parameters, self.DEMAND, context)
        pop_field = self.parameterAsString(parameters, self.POP_FIELD, context)

        self.require_projected(source_a, "Senaryo A yol ağı")
        self.require_projected(source_b, "Senaryo B yol ağı")
        crs = source_b.sourceCrs()

        # Run Syntax on Network A
        if source_a.sourceCrs() != crs:
            raise QgsProcessingException(
                "Senaryo A ve B yol ağları aynı koordinat sisteminde olmalıdır "
                f"({source_a.sourceCrs().authid()} / {crs.authid()}); akslar orta noktalarıyla eşlenir.")
        _, polys_a, feats_a, nach_a, nain_a = self._run_syntax(
            source_a, radius, feedback, "Senaryo A (Mevcut)", context,
            progress=progress_callback(feedback, 0.0, 45.0))
        check_cancel(feedback)

        # Run Syntax on Network B
        _, polys_b, feats_b, nach_b, nain_b = self._run_syntax(
            source_b, radius, feedback, "Senaryo B (Meri)", context,
            progress=progress_callback(feedback, 45.0, 45.0))
        check_cancel(feedback)
        per_metre_b = layer_units_per_metre(crs, source_b.sourceExtent(), context.transformContext())

        # A ve B aksları bire bir eşlenir: gerçek orta noktaları (uzunluğun yarısı) 20 m içinde ve iki
        # aks boylu boyunca örtüşen (Hausdorff <= 20 m) çiftler, en iyi örtüşmeden başlayarak.
        snap_tol = SNAP_TOLERANCE_M * per_metre_b  # yer metresi -> katman birimi
        match_of_b = match_segments(polys_a, polys_b, snap_tol)

        diff_fields = self.make_fields(
            ("aks_id", STRING),
            ("senaryo_durum", STRING),
            ("plan_karar_grubu", STRING),
            ("delta_nach", DOUBLE),
            ("delta_nain", DOUBLE),
            ("nach_a", DOUBLE),
            ("nach_b", DOUBLE),
            ("nain_a", DOUBLE),
            ("nain_b", DOUBLE),
            ("uzunluk_m", DOUBLE),
        )
        diff_sink, diff_dest = self.parameterAsSink(
            parameters, self.DIFF_NETWORK, context, diff_fields,
            QgsWkbTypes.Type.LineString, crs)

        matched_a = {i for eslesen in match_of_b.values() for i in eslesen}
        len_a = [_length(c) for c in polys_a]

        count_new = 0
        count_upgrade = 0
        count_calm = 0
        count_stable = 0

        for j, arr in enumerate(polys_b):
            check_cancel(feedback)
            val_nach_b = float(nach_b[j])
            val_nain_b = float(nain_b[j])
            length_b = float(np.sum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))) / per_metre_b

            if j in match_of_b:
                # Birleşen sokakta A değerleri parça uzunluklarıyla ağırlıklanır.
                eslesen = match_of_b[j]
                agirlik = np.asarray([len_a[i] for i in eslesen], dtype=np.float64)
                agirlik = agirlik / agirlik.sum() if agirlik.sum() > 0 else np.full(len(eslesen), 1.0 / len(eslesen))
                val_nach_a = float(np.dot(agirlik, [nach_a[i] for i in eslesen]))
                val_nain_a = float(np.dot(agirlik, [nain_a[i] for i in eslesen]))
                d_nach = val_nach_b - val_nach_a
                d_nain = val_nain_b - val_nain_a

                status, decision = classify_matched(d_nach, d_nain)
                if decision == DECISION_UPGRADE:
                    count_upgrade += 1
                elif decision == DECISION_CALM:
                    count_calm += 1
                else:
                    count_stable += 1
            else:
                val_nach_a = 0.0
                val_nain_a = 0.0
                d_nach = val_nach_b
                d_nain = val_nain_b
                status = "Yeni Öneri Yol (Meri Plan Aksı)"
                decision = classify_new_road(val_nach_b, val_nain_b)
                count_new += 1

            feat = QgsFeature(diff_fields)
            feat.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in arr]))
            feat.setAttributes([
                f"B_{j + 1}", status, decision,
                round(d_nach, 4), round(d_nain, 4),
                round(val_nach_a, 4), round(val_nach_b, 4),
                round(val_nain_a, 4), round(val_nain_b, 4),
                round(length_b, 1)
            ])
            diff_sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)

        # Edges in A that were cancelled or removed in B
        count_removed = 0
        for i, arr in enumerate(polys_a):
            if i not in matched_a:
                count_removed += 1
                length_a = float(np.sum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))) / per_metre_b
                feat = QgsFeature(diff_fields)
                feat.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in arr]))
                feat.setAttributes([
                    f"A_{i + 1}", "İptal Edilen / Değişen Aks", "Yayalaştırma / Yol Kapatma",
                    round(-float(nach_a[i]), 4), round(-float(nain_a[i]), 4),
                    round(float(nach_a[i]), 4), 0.0,
                    round(float(nain_a[i]), 4), 0.0,
                    round(length_a, 1)
                ])
                diff_sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)

        # Summary table
        sum_fields = self.make_fields(
            ("metrik", STRING),
            ("senaryo_a_mevcut", STRING),
            ("senaryo_b_meri", STRING),
            ("delta_fark", STRING),
            ("plan_yorumu", STRING),
        )
        sum_sink, sum_dest = self.parameterAsSink(
            parameters, self.SUMMARY_TABLE, context, sum_fields,
            QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem())

        mean_nach_a = float(np.mean(nach_a)) if len(nach_a) else 0.0
        mean_nach_b = float(np.mean(nach_b)) if len(nach_b) else 0.0
        mean_nain_a = float(np.mean(nain_a)) if len(nain_a) else 0.0
        mean_nain_b = float(np.mean(nain_b)) if len(nain_b) else 0.0

        rows = [
            ("Ortalama NACH (Geçiş Potansiyeli)", f"{mean_nach_a:.3f}", f"{mean_nach_b:.3f}",
             f"{mean_nach_b - mean_nach_a:+.3f}", "Kent bütününde transit hareket kapasitesi değişimi"),
            ("Ortalama NAIN (Varış Potansiyeli)", f"{mean_nain_a:.3f}", f"{mean_nain_b:.3f}",
             f"{mean_nain_b - mean_nain_a:+.3f}", "Yaya ve kentsel canlılık koridorlarının bütünleşmesi"),
            ("Yeni Öneri Yol Aks Sayısı", "0", str(count_new), f"+{count_new}",
             "Meri planda eklenen yeni arter ve bağlantılar"),
            ("Kademelenme Revizyonu Gerektiren Aks", "-", str(count_upgrade), str(count_upgrade),
             "Aşırı yüklenen arterlerde genişletme / profil revizyonu"),
            ("Trafik Sakinleştirme / Yayalaştırma", "-", str(count_calm), str(count_calm),
             "Tarihi çekirdek ve MİA çevresi öncelikli yaya koridorları"),
        ]

        # Optional facilities and demand check
        if facilities is not None and demand is not None:
            # Erişim eşiği metre cinsindendir: hazır maliyet sütunları (dakika
            # olabilir) değil uzunluk kullanılır.
            tc = context.transformContext()
            cutoff_u = COVERAGE_CUTOFF_M * per_metre_b
            d_xy, d_feats = self.source_points(demand, crs, tc)
            f_sets, _ff, _fp = self.source_access_points(facilities, crs, tc,
                                                         step=ERISIM_ADIMI * per_metre_b)
            if len(d_xy) > 0 and len(f_sets) > 0:
                kapsanan = []
                for source in (source_a, source_b):
                    # 800 m yürüme kapsaması: tek yön (dir_code) uygulanmaz.
                    graph, pieces, _ = self.network_graph(source, use_prepared_costs=False,
                                                          use_directions=False)
                    index = baglanti.EdgeIndex(pieces)
                    d_access, _d_far = self.connect_interior_points(index, demand, d_xy, crs, tc, per_metre_b)
                    f_access, _f_far, _e = self.connect_to_network(index, f_sets, per_metre_b)
                    targets = [items[0] if items else (-1, 0.0, 0.0) for items in d_access]
                    dist = baglanti.source_target_costs(graph, graph.adj_cost, f_access, targets,
                                                        cutoff=cutoff_u)
                    kapsanan.append(float(np.sum(np.isfinite(dist).any(axis=0))))
                cov_a, cov_b = kapsanan

                total_dem = len(d_xy)
                pct_a = (cov_a / total_dem) * 100.0
                pct_b = (cov_b / total_dem) * 100.0
                rows.append((
                    "Donatı Açığı Kapanma (800m)", yuzde(pct_a, 1), yuzde(pct_b, 1),
                    yuzde(pct_b - pct_a, 1, isaret=True),
                    "Yeni yol ağı sayesinde donatı erişilebilirliğindeki artış"
                ))

        check_cancel(feedback)
        for r in rows:
            feat = QgsFeature(sum_fields)
            feat.setAttributes(list(r))
            sum_sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)

        feedback.pushInfo(self.tr(
            f"A/B Senaryo Karşılaştırması Tamamlandı: {count_new} yeni öneri aks, "
            f"{count_upgrade} yük artışı aksı, {count_calm} sakinleşen aks tespit edildi."))

        return {
            self.DIFF_NETWORK: diff_dest,
            self.SUMMARY_TABLE: sum_dest,
        }

    def createInstance(self):
        return ScenarioCompareAlgorithm()

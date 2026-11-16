# -*- coding: utf-8 -*-
"""Space Syntax: Segment Açısal Analizi (PlanX Motoru Entegrasyonu).

PLN3113 - Tire NİP Analiz Stüdyosu

Yarıçaplar R = 400, 800, 1200 m ve n (global).
Metrikler: NAIN (varış/erişilebilirlik potansiyeli) ve NACH (geçiş potansiyeli).
"""
from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterString,
    QgsWkbTypes,
)

import math

from ..core.planx_engine.planx_base import (
    CANCELLED_MESSAGE,
    DOUBLE,
    INT,
    PlanXBaseAlgorithm,
    check_cancel,
    layer_units_per_metre,
    parse_number_list,
    progress_callback,
)
from ..core.planx_engine import graphs, syntax

#: Bu segment sayısından itibaren global yarıçap uzun sürebilir (PlanX 4.23.0).
SLOW_GLOBAL_SEGMENTS = 5000


def parse_radii_text(text):
    """Panel ve algoritma için yarıçap listesi: [400.0, 800.0, None] ("n" = global)."""
    return parse_number_list(text, "Analiz yarıçapları", "400, 800, n", allow_global=True,
                             unit_suffixes=("m",))


#: Süre tahmininin katsayıları (s): bu makinede öğrencinin 30.433 parçalık ağında köken başına ölçüldü
#: (400/800/1200 m: 0,26/0,57/1,21 ms; global: 166 ms). Metrik yarıçapta köken başına süre yarıçap
#: içindeki segment sayısıyla, global yarıçapta bütün segment sayısıyla büyür.
_SURE_SABIT = 1.4e-4
_SURE_SEGMENT = 1.67e-7
_SURE_GLOBAL = 5.5e-6
#: Yol ağı kapsamın yalnız bir kısmını doldurur: yarıçap içindeki segment sayısı ortalama yoğunlukla
#: bulunanın bu katı alınır (kent çekirdeği ortalamadan yoğun).
_YOGUNLUK_KATI = 2.5


def yaricap_ici(n, alan_m2, yaricap_m):
    """Yarıçap içindeki ortalama segment (ya da düğüm) sayısı: yoğunluk x daire alanı, en çok n."""
    yogunluk = n / max(alan_m2, 1.0)
    return float(min(n, _YOGUNLUK_KATI * yogunluk * math.pi * yaricap_m * yaricap_m))


def katman_alani_m2(katman, transform_context=None):
    """Katman kapsamının yer metresi cinsinden alanı (kapsam ve KRS ölçeğinden; geometri okunmaz)."""
    kapsam = katman.extent()
    birim = layer_units_per_metre(katman.crs(), kapsam, transform_context)
    return max(kapsam.width(), 1.0) * max(kapsam.height(), 1.0) / (birim * birim)


def sure_tahmini(katman, yaricaplar, transform_context=None):
    """Space Syntax'ın yaklaşık süresi: (saniye, segment sayısı), geometri okunmadan (1 s altında).

    Segment sayısı katmanın nesne sayısı, yoğunluk kapsam alanından; köken başına süre metrik yarıçapta
    yarıçap içindeki segment sayısıyla, global yarıçapta bütün segmentlerle orantılıdır (katsayılar
    öğrenci verisinde ölçüldü). Panel, büyük ağda (5.000 parça üstü) koşudan önce bunu gösterip onay
    ister; tahmin yaklaşıktır.
    """
    n = max(0, int(katman.featureCount()))
    alan = katman_alani_m2(katman, transform_context) if any(r is not None for r in yaricaplar) else 1.0
    toplam = 0.0
    for r in yaricaplar:
        if r is None:
            toplam += _SURE_GLOBAL * n * n
        else:
            toplam += (_SURE_SABIT + _SURE_SEGMENT * yaricap_ici(n, alan, r)) * n
    return toplam, n


class SpaceSyntaxAlgorithm(PlanXBaseAlgorithm):
    NETWORK = "NETWORK"
    RADII = "RADII"
    OUTPUT = "OUTPUT"

    def name(self):
        return "nip_space_syntax"

    def displayName(self):
        return "1. Space Syntax (Açısal Segment Analizi - NAIN & NACH)"

    def shortHelpString(self):
        return (
            "Yol ağı üzerinde modern açısal segment analizi (Hillier & Iida 2005; Turner 2001). "
            "Gömülü PlanX motoru ile harici eklenti veya depthmapX gerekmeden doğrudan çalışır.\n\n"
            "Her dönüş açısı maliyetlendirilir (düz=0, dik açı=1); polilin eğrilikleri dahil edilir.\n"
            "Her yarıçap için hesaplanan temel metrikler:\n"
            "- NAIN: Normalleştirilmiş Entegrasyon (Varış / Hedef Potansiyeli). Yüksek NAIN merkezleri ve yaya canlılığını gösterir.\n"
            "- NACH: Normalleştirilmiş Seçim (Geçiş / Akış Potansiyeli). Yüksek NACH ana omurga/koridorları gösterir.\n"
            "- CH: Ham Seçim (Choice), TD: Toplam Derinlik, MD: Ortalama Derinlik, NC: Erişilen Segment Sayısı (kendisi dahil).\n\n"
            "PlanX 4.23.0 motoru: seçim yönlü segment uçları üzerinde hesaplanır (bir rota segmente bir uçtan "
            "girer, öbür uçtan çıkar; çıkmaz sokağın seçimi 0'dır). NAIN = NC^1.2 / (TD + 2), "
            "NACH = log10(CH + 1) / log10(TD + 3) (Hillier, Yang & Turner 2012). "
            "1.1.6 ve öncesindeki NAIN/NACH değerleriyle karşılaştırılamaz.\n\n"
            "Yarıçaplar yer metresidir ve katmanın birimine çevrilir (EPSG:3857 gibi ölçekli sistemlerde de doğru; "
            "feet birimli KRS reddedilir). '400, 800' yaya ölçeği; '1200' mahalle ölçeği; 'n' tüm kent ölçeğidir. "
            "İptal edilen koşu çıktı yazmaz."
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
            QgsProcessingParameterString(
                self.RADII,
                "Analiz Yarıçapları (Metre, virgülle, 'n' = Global)",
                "400, 800, 1200, n"
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                "Space Syntax Segment Analiz Çıktısı (Lines)",
                QgsProcessing.SourceType.TypeVectorLine
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        if network is None:
            raise QgsProcessingException("Yol ağı katmanı verilmedi.")
        self.require_projected(network, "Yol ağı")
        radii = parse_radii_text(self.parameterAsString(parameters, self.RADII, context))
        # Yarıçaplar yer metresidir; segment grafı katmanın kendi biriminde ölçer.
        per_metre = 1.0
        if any(r is not None for r in radii):
            per_metre = layer_units_per_metre(
                network.sourceCrs(), network.sourceExtent(), context.transformContext())
        if abs(per_metre - 1.0) > 0.01:
            feedback.pushInfo(
                f"Katman birimi burada yer metresi değil: 1 m = {per_metre:.4g} katman birimi; "
                "yarıçaplar çevrildi.")

        polylines, line_feats = self.source_polylines(network)
        seg_graph = graphs.build_segment_graph(polylines)
        feedback.pushInfo(f"Segment grafı oluşturuldu: {seg_graph.n} segment.")
        if seg_graph.n > SLOW_GLOBAL_SEGMENTS and any(r is None for r in radii):
            feedback.pushWarning(
                f"{seg_graph.n} segmentte global yarıçap uzun sürebilir (20 000 segmentte "
                "yaklaşık 30 dakika). Yalnızca metrik yarıçapları kullanmayı ya da ağı "
                "çalışma alanı artı bir yarıçapla kırpmayı düşünün.")

        specs = [("connectivity", INT)]
        for r in radii:
            lab = syntax.radius_label(r)
            specs += [
                (f"NC_{lab}", DOUBLE), (f"TD_{lab}", DOUBLE),
                (f"MD_{lab}", DOUBLE), (f"NAIN_{lab}", DOUBLE),
                (f"CH_{lab}", DOUBLE), (f"NACH_{lab}", DOUBLE)
            ]
        # Kendi çıktısında yeniden koşuda eski NAIN_/NACH_... sütunları düşer, yeni değerler aynı adla.
        fields, kept = self.make_output_fields(*specs, base=network.fields(), feedback=feedback)

        results = []
        for ri, r in enumerate(radii):
            check_cancel(feedback)
            feedback.pushInfo(f"Yarıçap R = {syntax.radius_label(r)} hesaplanıyor...")
            base_pct = 100.0 * ri / len(radii)
            span_pct = 100.0 / len(radii)
            res = syntax.segment_angular_analysis(
                seg_graph, radius=None if r is None else r * per_metre,
                cancel=feedback.isCanceled,
                progress=progress_callback(feedback, base_pct, span_pct)
            )
            if res.get("cancelled"):
                # Motor yarıda durdu: diziler yalnızca işlenen başlangıçları
                # kapsar ve asla sonuç olarak yazılmamalıdır.
                raise QgsProcessingException(CANCELLED_MESSAGE)
            results.append(res)
        check_cancel(feedback)

        sink, dest = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields,
            QgsWkbTypes.Type.LineString, network.sourceCrs()
        )
        for s in range(seg_graph.n):
            f = QgsFeature(fields)
            f.setGeometry(QgsGeometry.fromPolylineXY(
                [QgsPointXY(float(x), float(y)) for x, y in polylines[s]]
            ))
            girdi = line_feats[s].attributes()
            attrs = [girdi[k] for k in kept]
            attrs.append(int(seg_graph.connectivity[s]))
            for res in results:
                attrs += [
                    float(res["nc"][s]), float(res["td"][s]),
                    float(res["md"][s]), float(res["nain"][s]),
                    float(res["choice"][s]), float(res["nach"][s])
                ]
            f.setAttributes(attrs)
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        check_cancel(feedback)
        return {self.OUTPUT: dest}

    def createInstance(self):
        return SpaceSyntaxAlgorithm()

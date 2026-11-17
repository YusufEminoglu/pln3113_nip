# -*- coding: utf-8 -*-
"""1. Yol Platformu, Bordür ve Refüj Hatları Üretme Algoritması.

PLN3113 - Tire NİP Analiz Stüdyosu

Taraflar aksın yönüne göredir: QGIS'te (ve Plan Çiz yol motorunda) pozitif ofset aksın soludur.
Doğuya giden aksta sol taraf kuzeydir. Kesit Plan Çiz'inkiyle aynıdır (mpyy_road.platform_uret): refüj
ortada, taşıt yolu aksa ortalanmış, kaldırımlar kendi yanında; 2. aşama bu çizgilerin ölçüleriyle aynı
yolu kurar.
"""
from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsWkbTypes
)

from ..core.arayuz import sayi
from ..core.compat import FIELD_DOUBLE, FIELD_LONG, FIELD_STRING

JOIN_ROUND = Qgis.JoinStyle.Round if hasattr(Qgis, "JoinStyle") else QgsGeometry.JoinStyle.JoinStyleRound
VARSAYILAN_YOL_TIPI = "Taşıt Yolu"
TASIT_EN_AZ = 0.5  # m; taşıt yolu bundan dar kalan yol atlanır (2. aşama ile aynı)


def _metre(x) -> str:
    """12.0 -> "12", 12.5 -> "12,5" (Türkçe, gereksiz sıfırsız)."""
    metin = sayi(x, 2)
    return metin.rstrip("0").rstrip(",") if "," in metin else metin


def _bos(v) -> bool:
    if v is None or (isinstance(v, str) and not v.strip()):
        return True
    return hasattr(v, "isNull") and not isinstance(v, (str, int, float)) and v.isNull()


def genislik_oku(v):
    """Genişlik değeri -> float; boşsa None. Ondalık virgül okunur ("12,5"); birim ya da başka yazı
    içeren değer ("20 m") okunamaz: ValueError."""
    if _bos(v):
        return None
    if isinstance(v, bool):
        raise ValueError(str(v))
    if isinstance(v, (int, float)):
        return float(v)
    return float(str(v).strip().replace(",", "."))


class _Okuyucu:
    """Bir genişlik sütununu okur; okunamayan değerleri örnekleriyle sayar."""

    def __init__(self, sutun, varsayilan, ad):
        self.sutun, self.varsayilan, self.ad = sutun, varsayilan, ad
        self.okunamayan = 0
        self.ornekler = []

    def oku(self, feat):
        if not self.sutun:
            return self.varsayilan
        v = feat[self.sutun]
        try:
            deger = genislik_oku(v)
        except (TypeError, ValueError):
            self.okunamayan += 1
            if len(self.ornekler) < 3 and str(v) not in self.ornekler:
                self.ornekler.append(str(v))
            return self.varsayilan
        return self.varsayilan if deger is None else deger

    def uyari(self):
        if not self.okunamayan:
            return None
        ornek = ", ".join(f"'{o}'" for o in self.ornekler)
        return (f"{self.okunamayan} aksta {self.ad} okunamadı ({ornek}); varsayılan "
                f"{_metre(self.varsayilan)} m kullanıldı.")


class YolPlatformAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    FIELD_YOL_TIPI = 'FIELD_YOL_TIPI'
    FIELD_GENISLIK = 'FIELD_GENISLIK'
    FIELD_REFUJ = 'FIELD_REFUJ'
    FIELD_SOL_KALDIRIM = 'FIELD_SOL_KALDIRIM'
    FIELD_SAG_KALDIRIM = 'FIELD_SAG_KALDIRIM'
    DEFAULT_GENISLIK = 'DEFAULT_GENISLIK'
    DEFAULT_KALDIRIM = 'DEFAULT_KALDIRIM'
    DEFAULT_REFUJ = 'DEFAULT_REFUJ'
    OUTPUT = 'OUTPUT'

    def name(self):
        return 'nip_yol_platform_uretici'

    def displayName(self):
        return '1. Yol Platformu, Kaldırım ve Refüj Çizgileri Üret'

    def group(self):
        return '03. Yol Platformu ve Geometri Üretimi'

    def groupId(self):
        return '03_yol_geometri_uretimi'

    def shortHelpString(self):
        return (
            "1/5000 NİP yol orta aksı çizgilerinden, yol genişliği, refüj ve tretuvar/kaldırım "
            "ölçülerine göre otomatik olarak paralel yol sınırlarını, refüj kenarlarını ve "
            "kaldırım bordür çizgilerini üretir.\n\n"
            "Sol ve sağ aksın çizim yönüne göredir (doğuya giden aksta sol kuzeydir). Kesit Plan Çiz "
            "ile aynıdır: refüj aksın ortasında, taşıt yolu aksa ortalanmış, kaldırımlar kendi yanında; "
            "kaldırımlar farklıysa yol aksa göre simetrik değildir. Genişlik sütunlarında ondalık virgül "
            "okunur (12,5); okunamayan değerde (ör. '20 m') varsayılan genişlik kullanılır ve uyarı "
            "verilir; genişliği 0 olan ya da kaldırım ve refüjün sığmadığı yol atlanır. Sütun seçilmezse "
            "varsayılan genişlik uygulanır."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT,
                'Yol Orta Çizgi Katmanı (Line)',
                [QgsProcessing.SourceType.TypeVectorLine]
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_YOL_TIPI,
                'Yol Tipi / Hiyerarşi Sütunu (Opsiyonel)',
                parentLayerParameterName=self.INPUT,
                type=QgsProcessingParameterField.DataType.String,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_GENISLIK,
                'Yol Toplam Genişliği Sütunu (örn: yolGenislik2 veya genislik)',
                parentLayerParameterName=self.INPUT,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.DEFAULT_GENISLIK,
                'Sütun Yoksa Varsayılan Yol Genişliği (m)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=15.0,
                minValue=3.0,
                maxValue=100.0
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_REFUJ,
                'Refüj Genişliği Sütunu (Opsiyonel - örn: refujGenislik)',
                parentLayerParameterName=self.INPUT,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_SOL_KALDIRIM,
                'Sol Kaldırım Genişliği Sütunu (Opsiyonel - örn: solKaldirimGenislik)',
                parentLayerParameterName=self.INPUT,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_SAG_KALDIRIM,
                'Sağ Kaldırım Genişliği Sütunu (Opsiyonel - örn: sagKaldirimGenislik)',
                parentLayerParameterName=self.INPUT,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.DEFAULT_KALDIRIM,
                'Sütun Yoksa Kaldırım Genişliği (m, her iki yan)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=0.0,
                minValue=0.0,
                maxValue=20.0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.DEFAULT_REFUJ,
                'Sütun Yoksa Refüj Genişliği (m)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=0.0,
                minValue=0.0,
                maxValue=20.0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                'Üretilen Yol Platform Katmanı (MultiLineString)',
                QgsProcessing.SourceType.TypeVectorLine
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if not source:
            raise QgsProcessingException("Girdi katmanı bulunamadı!")

        col_yol_tipi = self.parameterAsString(parameters, self.FIELD_YOL_TIPI, context)
        def_genislik = self.parameterAsDouble(parameters, self.DEFAULT_GENISLIK, context)
        def_kaldirim = self.parameterAsDouble(parameters, self.DEFAULT_KALDIRIM, context)
        def_refuj = self.parameterAsDouble(parameters, self.DEFAULT_REFUJ, context)
        genislik_oku_ = _Okuyucu(self.parameterAsString(parameters, self.FIELD_GENISLIK, context),
                                 def_genislik, "genişlik")
        refuj_oku = _Okuyucu(self.parameterAsString(parameters, self.FIELD_REFUJ, context), def_refuj,
                             "refüj genişliği")
        sol_oku = _Okuyucu(self.parameterAsString(parameters, self.FIELD_SOL_KALDIRIM, context), def_kaldirim,
                           "sol kaldırım genişliği")
        sag_oku = _Okuyucu(self.parameterAsString(parameters, self.FIELD_SAG_KALDIRIM, context), def_kaldirim,
                           "sağ kaldırım genişliği")

        fields = QgsFields()
        fields.append(QgsField("source_fid", FIELD_LONG))
        fields.append(QgsField("yolTipi", FIELD_STRING))
        fields.append(QgsField("type", FIELD_STRING))
        fields.append(QgsField("side", FIELD_STRING))
        fields.append(QgsField("genislik_m", FIELD_DOUBLE))

        (sink, dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            QgsWkbTypes.Type.MultiLineString,
            source.sourceCrs()
        )

        def offset_geom(geom: QgsGeometry, offset: float) -> QgsGeometry:
            # Pozitif ofset aksın sol tarafı, negatif sağ tarafıdır.
            return geom.offsetCurve(offset, 8, JOIN_ROUND, 2.0)

        def yaz(geom, fid, yol_tipi, tur, yan, genislik):
            if geom is None or geom.isEmpty():
                return
            f = QgsFeature(fields)
            f.setAttribute("source_fid", fid)
            f.setAttribute("yolTipi", yol_tipi)
            f.setAttribute("type", tur)
            f.setAttribute("side", yan)
            f.setAttribute("genislik_m", genislik)
            g = QgsGeometry(geom)
            if not g.isMultipart():
                g.convertToMultiType()
            f.setGeometry(g)
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        total = source.featureCount()
        for idx, feat in enumerate(source.getFeatures()):
            if feedback.isCanceled():
                break

            fid = feat.id()
            geom = feat.geometry()
            if not geom or geom.isEmpty():
                continue

            yol_tipi = VARSAYILAN_YOL_TIPI
            if col_yol_tipi and not _bos(feat[col_yol_tipi]):
                yol_tipi = str(feat[col_yol_tipi])

            genislik = genislik_oku_.oku(feat)
            if genislik <= 0:
                feedback.pushWarning(f"Yol {fid}: genişlik {_metre(genislik)}, atlandı.")
                continue
            refuj = max(0.0, refuj_oku.oku(feat))
            sol_kald = max(0.0, sol_oku.oku(feat))
            sag_kald = max(0.0, sag_oku.oku(feat))
            # Plan Çiz düzeni (2. aşama ve yol motoru da böyle kurar): refüj aksın ortasında, taşıt yolu
            # aksa ortalanmış, kaldırımlar kendi yanında. Kaldırımlar farklıysa sınırlar aksa göre simetrik
            # değildir (sol 1 m, sağ 4 m, 20 m'lik yolda sol sınır +8,5, sağ sınır -11,5 m).
            tasit = genislik - refuj - sol_kald - sag_kald
            if tasit <= TASIT_EN_AZ:
                feedback.pushWarning(f"Yol {fid}: kaldırım ve refüj genişliğe sığmıyor; atlandı.")
                continue
            ic = refuj / 2.0
            bordur = ic + tasit / 2.0  # akstan taşıt yolunun kenarına (bordür) uzaklık

            # 1. Merkez Hattı
            yaz(geom, fid, yol_tipi, "center", "none", genislik)

            # 2. Refüj Hatları (sol +, sağ -)
            if refuj > 0:
                for side, direction in (("left", 1), ("right", -1)):
                    yaz(offset_geom(geom, direction * ic), fid, yol_tipi, "refuj", side, refuj)

            # 3. Yol Dış Sınırları ve Kaldırımlar (sol +, sağ -)
            l_outer_geom = offset_geom(geom, bordur + sol_kald)
            if l_outer_geom and not l_outer_geom.isEmpty():
                yaz(l_outer_geom, fid, yol_tipi, "yol_siniri", "left_outer", genislik)
                if sol_kald > 0:
                    yaz(offset_geom(geom, bordur), fid, yol_tipi, "kaldirim_bordur", "left_inner", sol_kald)

            r_outer_geom = offset_geom(geom, -(bordur + sag_kald))
            if r_outer_geom and not r_outer_geom.isEmpty():
                yaz(r_outer_geom, fid, yol_tipi, "yol_siniri", "right_outer", genislik)
                if sag_kald > 0:
                    yaz(offset_geom(geom, -bordur), fid, yol_tipi, "kaldirim_bordur", "right_inner", sag_kald)

            if total > 0 and idx % 20 == 0:
                feedback.setProgress(int((idx / total) * 100))

        for okuyucu in (genislik_oku_, refuj_oku, sol_oku, sag_oku):
            uyari = okuyucu.uyari()
            if uyari:
                feedback.pushWarning(uyari)

        return {self.OUTPUT: dest_id}

    def createInstance(self):
        return YolPlatformAlgorithm()

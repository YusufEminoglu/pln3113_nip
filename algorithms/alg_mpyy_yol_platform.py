# -*- coding: utf-8 -*-
"""Var olan Yolorta akslarından MPYY yol platformu (DigerYolNesneleri + AdaKenari)."""
from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
)

from ..core.mpyy_road import TurluKatman, profil_alanlardan, seritlere_birlestir, yol_ekle

NUM_DOUBLE = (Qgis.ProcessingNumberParameterType.Double if hasattr(Qgis, "ProcessingNumberParameterType")
              else QgsProcessingParameterNumber.Type.Double)
NO_THREADING = (Qgis.ProcessingAlgorithmFlag.NoThreading if hasattr(Qgis, "ProcessingAlgorithmFlag")
                else QgsProcessingAlgorithm.Flag.FlagNoThreading)


class MpyyYolPlatformAlgorithm(QgsProcessingAlgorithm):
    YOLORTA = "YOLORTA"
    DIGER = "DIGER"
    ADA = "ADA"
    KALDIRIM = "KALDIRIM"
    REFUJ = "REFUJ"
    SADECE_EKSIK = "SADECE_EKSIK"
    KOSE = "KOSE"

    def name(self):
        return "nip_mpyy_yol_platform"

    def displayName(self):
        return "MPYY Yolorta'dan Yol Platformu Üret"

    def group(self):
        return "03. Yol Platformu ve Geometri Üretimi"

    def groupId(self):
        return "03_yol_geometri_uretimi"

    def createInstance(self):
        return MpyyYolPlatformAlgorithm()

    def flags(self):
        return super().flags() | NO_THREADING

    def shortHelpString(self):
        return (
            "MPYY 1.1.7 NİP veritabanındaki Yolorta akslarından, YolGenisligi değerine göre yol "
            "platformunu üretir ve doğrudan veritabanına yazar: DigerYolNesneleri'ne taşıt yolu, "
            "refüj ve kaldırım; AdaKenari'na platformun dış kenarları. Kesişen yollarda kavşak "
            "açılır ve köşeleri verilen yarıçapla yuvarlanır (ada kenarı R, bordür R + kaldırım); "
            "platform parçaları birbiriyle çakışmaz.\n\n"
            "Enkesit Yolorta'nın şerit sayısı, şerit, refüj ve kaldırım alanlarından okunur; bunlar boşsa "
            "taşıt yolu = YolGenisligi − 2 × kaldırım − refüj. Birleşik şemada çizgi ve alan katmanı seçilir. "
            "YolGenisligi boş ya da buna "
            "yetmeyen akslar atlanır ve uyarı verilir. Varsayılan olarak yalnız platformu "
            "olmayan akslar işlenir.\n"
            "Yeni yolu haritada çizerek üretmek için paneldeki 'MPYY Yol Çiz' aracını kullanın."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.YOLORTA, "Yolorta (yol orta aksı)", [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.DIGER, "DigerYolNesneleri (yol platformu)", [QgsProcessing.SourceType.TypeVectorPolygon]))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.ADA, "AdaKenari", [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterNumber(
            self.KALDIRIM, "Kaldırım, her iki yanda (m) — yalnız Yolorta'da kaldırım alanları boşsa",
            NUM_DOUBLE, 2.0, minValue=0.0, maxValue=20.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.REFUJ, "Orta refüj (m) — yalnız Yolorta'da refüj alanı boşsa", NUM_DOUBLE, 0.0,
            minValue=0.0, maxValue=50.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.KOSE, "Kavşak köşe yarıçapı (m; 0: yuvarlanmaz)", NUM_DOUBLE, 8.0, minValue=0.0, maxValue=50.0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.SADECE_EKSIK, "Yalnız platformu olmayan aksları işle", True))
        self.addOutput(QgsProcessingOutputNumber("URETILEN", "Platformu üretilen aks sayısı"))
        self.addOutput(QgsProcessingOutputNumber("ATLANAN", "Atlanan aks sayısı"))

    def processAlgorithm(self, parameters, context, feedback):
        yolorta = self.parameterAsVectorLayer(parameters, self.YOLORTA, context)
        diger = self.parameterAsVectorLayer(parameters, self.DIGER, context)
        ada = self.parameterAsVectorLayer(parameters, self.ADA, context)
        kaldirim = self.parameterAsDouble(parameters, self.KALDIRIM, context)
        refuj = self.parameterAsDouble(parameters, self.REFUJ, context)
        sadece_eksik = self.parameterAsBoolean(parameters, self.SADECE_EKSIK, context)
        kose = self.parameterAsDouble(parameters, self.KOSE, context)
        if None in (yolorta, diger, ada):
            raise QgsProcessingException("Üç katman da seçilmeli.")
        for name in ("YolTip",):
            if yolorta.fields().indexOf(name) < 0:
                raise QgsProcessingException(f"Yolorta katmanında {name} alanı yok.")

        # Birleşik şema: üç tür alan ve çizgi katmanlarındadır, mpyy_tur ile ayrılır.
        birlesik = yolorta.fields().indexOf("mpyy_tur") >= 0
        hedef_diger = TurluKatman(diger, "DigerYolNesneleri", "alan") if birlesik else diger
        hedef_ada = TurluKatman(ada, "AdaKenari", "cizgi") if birlesik else ada
        kaynak = TurluKatman(yolorta, "Yolorta", "cizgi") if birlesik else yolorta
        akslar = [f for f in kaynak.getFeatures() if f.hasGeometry()]
        uretilen = atlanan = 0
        kurulacak = []
        for feature in akslar:
            geom = feature.geometry()
            if sadece_eksik:
                platform = [p.geometry() for p in hedef_diger.getFeatures(QgsFeatureRequest(geom.boundingBox()))
                            if p.hasGeometry() and p.geometry().intersects(geom)]
                if platform:
                    on = geom.intersection(QgsGeometry.unaryUnion(platform)).length()
                    if on >= 0.9 * geom.length():
                        continue
            try:
                kurulacak.append((feature.id(), geom, profil_alanlardan(feature, kaldirim, refuj, kose)))
            except (TypeError, ValueError) as exc:
                feedback.pushWarning(f"Yolorta #{feature.id()} atlandı: {exc}")
                atlanan += 1
        # Düğümden düğüme parçalar düz devam ettikleri yerde tek aks olarak kurulur.
        yollar = seritlere_birlestir(kurulacak)
        for i, (fid, geom, profil) in enumerate(yollar):
            if feedback.isCanceled():
                break
            feedback.setProgress(100.0 * i / max(1, len(yollar)))
            try:
                yol_ekle(geom, profil, None, hedef_diger, hedef_ada, yolorta_yaz=False)
                uretilen += 1
            except (TypeError, ValueError) as exc:
                feedback.pushWarning(f"Yolorta #{fid} atlandı: {exc}")
                atlanan += 1
        feedback.pushInfo(f"Platformu üretilen aks: {uretilen}, atlanan: {atlanan}")
        return {"URETILEN": uretilen, "ATLANAN": atlanan}

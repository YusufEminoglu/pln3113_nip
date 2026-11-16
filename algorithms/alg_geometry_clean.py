# -*- coding: utf-8 -*-
"""1. Geometri ve Duplike Temizleme Processing Algoritması.

PLN3113 - nip_eklenti_01
"""
from __future__ import annotations

from qgis.core import (
    QgsFeatureSink,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes
)

from ..core.arayuz import sayi
from ..core.cleaner import GeometryCleanerEngine


class GeometryCleanAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    OUTPUT = 'OUTPUT'

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT,
                'Girdi Poligon Katmanı (NİP veya Kadastro)',
                [QgsProcessing.SourceType.TypeVectorPolygon]
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                'Temizlenmiş ve Tekilleştirilmiş Katman',
                QgsProcessing.SourceType.TypeVectorPolygon
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        layer = self.parameterAsVectorLayer(parameters, self.INPUT, context)
        if not layer:
            raise QgsProcessingException("Girdi katmanı yüklenemedi!")

        feedback.pushInfo(f"Katman taranıyor: {layer.name()} ({sayi(layer.featureCount())} nesne)...")

        cleaned_features, stats = GeometryCleanerEngine.clean_layer(layer, feedback)
        if feedback.isCanceled():
            raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.")

        feedback.pushInfo(f"Toplam girdi: {sayi(stats['toplam_girdi'])}")
        feedback.pushInfo(f"Onarılan geçersiz geometri: {sayi(stats['gecersiz_onarilan'])}")
        feedback.pushInfo(f"Ayıklanan kopya (geometrisi ve öznitelikleri aynı): {sayi(stats['duplike_elenen'])} "
                          f"(%{sayi(stats.get('duplike_orani', 0), 1)})")
        feedback.pushInfo(f"Temiz çıktı nesne sayısı: {sayi(stats['temiz_cikan'])}")
        for uyari in stats["uyarilar"]:
            feedback.pushWarning(uyari)

        (sink, dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            layer.fields(),
            QgsWkbTypes.Type.MultiPolygon,
            layer.sourceCrs()
        )

        yazilamayan = [feat.id() for feat in cleaned_features if not sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)]
        if yazilamayan:
            raise QgsProcessingException(
                f"{len(yazilamayan)} nesne çıktıya yazılamadı (fid: {', '.join(map(str, yazilamayan[:10]))}).")

        return {self.OUTPUT: dest_id}

    def name(self):
        return 'tire_geometri_temizle'

    def displayName(self):
        return '1. Geometri ve Duplike Temizleme Aracı'

    def group(self):
        return 'PLN3113 NİP ve Kentsel Analiz Araçları'

    def groupId(self):
        return 'pln3113_nip_tools'

    def shortHelpString(self):
        return (
            "Poligon katmanındaki geçersiz geometrileri onarır ve kopya poligonları ayıklar; girdi katmanı "
            "değişmez, sonuç yeni katmana yazılır.\n\n"
            "• Onarım: geçersiz poligon makeValid ile (gerekirse sıfır tamponla) onarılır, yalnız poligon "
            "parçaları tutulur. Onarımdan sonra alanı kalmayan (sıfır alanlı halka gibi) nesne çıktıya "
            "alınmaz; fid'leri uyarıda listelenir.\n"
            "• Kopya: geometrisi aynı (köşe sırası önemsiz) ve öznitelikleri de aynı olan ikinci nesne silinir. "
            "Geometrisi aynı ama öznitelikleri farklı kopyalar korunur ve 'Çakışan kopya' olarak bildirilir; "
            "hangisinin kalacağına siz karar verin.\n\n"
            "Çıktı MultiPolygon'dur; günlükteki temiz çıktı sayısı çıktıdaki nesne sayısıdır.")

    def createInstance(self):
        return GeometryCleanAlgorithm()

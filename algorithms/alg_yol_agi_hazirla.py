# -*- coding: utf-8 -*-
"""Plan yol ağını hazırla Processing algoritması.

PLN3113 - nip_eklenti
"""
from __future__ import annotations

from qgis.core import (
    QgsFeatureSink,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes,
)

from ..core.arayuz import sayi
from ..core.yol_agi_hazirla import (
    KATMAN_ADI,
    VARSAYILAN_TOLERANS_M,
    YolAgiHatasi,
    YolAgiIptal,
    yol_agi_hazirla,
)


class YolAgiHazirlaAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    TOLERANCE = 'TOLERANCE'
    OTOYOL_HARIC = 'OTOYOL_HARIC'
    OUTPUT = 'OUTPUT'
    RAPOR = 'RAPOR'
    SEGMENT_SAYISI = 'SEGMENT_SAYISI'
    BILESEN_SAYISI = 'BILESEN_SAYISI'

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.INPUT, 'Yolorta katmanı (boşsa planın Yolorta katmanı)',
            [QgsProcessing.SourceType.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.TOLERANCE, 'Uç birleştirme toleransı (m; 0 = kapalı)',
            QgsProcessingParameterNumber.Type.Double, VARSAYILAN_TOLERANS_M, minValue=0.0, maxValue=20.0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.OTOYOL_HARIC, 'Otoyolu (erişme kontrollü karayolu) alma: yaya ağı', defaultValue=False))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, KATMAN_ADI, QgsProcessing.SourceType.TypeVectorLine))
        self.addOutput(QgsProcessingOutputString(self.RAPOR, 'Hazırlık özeti'))
        self.addOutput(QgsProcessingOutputNumber(self.SEGMENT_SAYISI, 'Sonuç parça sayısı'))
        self.addOutput(QgsProcessingOutputNumber(self.BILESEN_SAYISI, 'Bileşen sayısı'))

    def processAlgorithm(self, parameters, context, feedback):
        girdi = self.parameterAsVectorLayer(parameters, self.INPUT, context)
        tolerans = self.parameterAsDouble(parameters, self.TOLERANCE, context)
        otoyol_haric = self.parameterAsBool(parameters, self.OTOYOL_HARIC, context)
        try:
            katman, rapor = yol_agi_hazirla(
                context.project(), girdi, tolerans_m=tolerans, otoyol_haric=otoyol_haric, geri_bildirim=feedback)
        except YolAgiIptal:
            raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.") from None
        except YolAgiHatasi as hata:
            raise QgsProcessingException(str(hata)) from hata

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, katman.fields(), QgsWkbTypes.Type.LineString, katman.crs())
        yazilamayan = [f.id() for f in katman.getFeatures()
                       if not sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)]
        if yazilamayan:
            raise QgsProcessingException(f"{len(yazilamayan)} parça çıktıya yazılamadı.")

        feedback.pushInfo(f"Girdi nesne: {sayi(rapor['girdi_nesne'])}")
        feedback.pushInfo(f"Sonuç parça: {sayi(rapor['sonuc_parca'])}; bileşen: {sayi(rapor['bilesen_sayisi'])}")
        feedback.pushInfo(rapor["ozet_metni"])
        if rapor["bilesen_sayisi"] > 1:
            feedback.pushWarning(
                f"Ağ {sayi(rapor['bilesen_sayisi'])} ayrık parçadan oluşuyor; ayrık parçalar birbirine ulaşamaz. "
                "Aradaki boşlukları kapatın ya da toleransı artırın.")
        return {self.OUTPUT: dest_id, self.RAPOR: rapor["ozet_metni"],
                self.SEGMENT_SAYISI: rapor["sonuc_parca"], self.BILESEN_SAYISI: rapor["bilesen_sayisi"]}

    def name(self):
        return 'nip_yol_agi_hazirla'

    def displayName(self):
        return 'Plan yol ağını hazırla'

    def group(self):
        return '05. Ulaşım ve Ağ Analizleri'

    def groupId(self):
        return '05_ulasim_network_analizleri'

    def shortHelpString(self):
        return (
            "Plan yol akslarını (Yolorta) ağ analizlerine hazır hale getirir; girdi katmanı ve plan "
            "veritabanı değişmez, sonuç yeni katmana yazılır.\n\n"
            "• Onarım: eğri parçalı çizgiler (yay ile yol, köşesi yuvarlatılmış yol) düzleştirilir, çok parçalı "
            "çizgiler ayrılır, geçersiz ve kendine değen çizgiler onarılır, yinelenen köşeler ile boş ve sıfır "
            "uzunluklu çizgiler atılır, Z ve M değerleri kaldırılır.\n"
            "• Uç birleştirme: toleranstan yakın uçlar birleştirilir; başka bir aksın içine toleranstan yakın "
            "kalan uç o aksa oturtulur.\n"
            "• Kopya: iki ucu aynı ve geometrisi toleransı aşmayan aksların yol sınıfı yüksek olanı kalır.\n"
            "• Düğümleme: akslar kesiştikleri yerde bölünür. Otoyol bir yolu ortak köşesiz keserse katlı geçiş "
            "sayılır ve orada düğüm açılmaz. 'Otoyolu alma' açıksa otoyol hiç alınmaz (yaya ağı).\n\n"
            "Çıktı tek parçalı LineString'dir; kaynak_fid, YolTip, YolGenisligi, mpyy_tur, fonksiyon, uzunluk_m ve "
            "bilesen sütunlarını taşır. Ağ araçlarına ve PlanX 'Prepare Network' aracına girdi olarak verilebilir.")

    def createInstance(self):
        return YolAgiHazirlaAlgorithm()

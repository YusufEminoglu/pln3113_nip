# -*- coding: utf-8 -*-
"""3. Saha ve Bina Bazlı Fiili Nüfus ve İstihdam Tahmini Processing Algoritması.

PLN3113 - nip_eklenti_01
"""
from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes
)

from ..core.arayuz import sayi, yuzde
from ..core.compat import FIELD_DOUBLE, FIELD_INT, FIELD_STRING
from ..core.field_estimator import FieldEstimatorEngine
from ..core.nip_calculator import build_distance_area, metre_birimli_mi

#: Çıktı ada katmanına eklenen sütunlar (ad, tür, sonuç anahtarı). Girdide aynı adlı sütun varsa
#: (önceki çıktı üzerinde yeniden koşu) önce o düşürülür: eski değer yeni sütunun yerini tutmaz.
CIKTI_ALANLARI = (
    ("FIILI_BINA_SAYISI", FIELD_INT, "bina_sayisi"),
    ("FIILI_KONUT_SAYISI", FIELD_INT, "konut_birim_sayisi"),
    ("FIILI_TAHMINI_NUFUS", FIELD_INT, "tahmini_nufus"),
    ("FIILI_BRUT_YOGUNLUK_HA", FIELD_DOUBLE, "fiili_brut_yogunluk_ha"),
    ("FIILI_TAKS", FIELD_DOUBLE, "fiili_taks"),
    ("FIILI_KAKS", FIELD_DOUBLE, "fiili_kaks"),
    ("ORT_KAT", FIELD_DOUBLE, "ort_kat"),
    ("ACIK_ALAN_YUZDE", FIELD_DOUBLE, "acik_alan_yuzde"),
    ("SPACEMATRIX_OSR", FIELD_DOUBLE, "spacematrix_osr"),
    ("BINA_YOGUNLUK_HA", FIELD_DOUBLE, "bina_yogunluk_ha"),
    ("ORT_KOMPAKLIK_IPQ", FIELD_DOUBLE, "ort_kompaklik_ipq"),
    ("YAPI_NIZAMI", FIELD_STRING, "yapi_nizami"),
    ("MAX_BITISIK_DIZI", FIELD_INT, "max_bitisik_dizi"),
    ("DOKU_TIPI", FIELD_STRING, "doku_tipi"),
    ("FIILI_ISTIHDAM", FIELD_INT, "istihdam"),
    ("FIILI_ARAC_YOLCULUK", FIELD_INT, "gunluk_arac"),
    ("FIILI_YAYA_YOLCULUK", FIELD_INT, "gunluk_yaya"),
)

#: Sayısal özet çıktıları (çıktı adı, açıklama, istatistik anahtarı); panel raporu bunları okur.
OZET_CIKTILARI = (
    ("ADA_SAYISI", "Ada sayısı", "toplam_ada_sayisi"),
    ("BINA_SAYISI", "Eşleşen bina sayısı", "toplam_eslesen_bina"),
    ("KONUT_SAYISI", "Tahmini konut sayısı", "toplam_konut_birimi"),
    ("NUFUS", "Tahmini fiili nüfus", "toplam_fiili_nufus"),
    ("ISTIHDAM", "Tahmini fiili istihdam", "toplam_fiili_istihdam"),
    ("TABAN_M2", "Toplam bina taban alanı (m²)", "toplam_taban_m2"),
    ("INSAAT_M2", "Toplam brüt inşaat alanı (m²)", "toplam_insaat_m2"),
    ("TAKS", "Ortalama TAKS", "ortalama_taks"),
    ("KAKS", "Ortalama KAKS", "ortalama_kaks"),
    ("ORT_KAT", "Ağırlıklı ortalama kat", "ortalama_kat"),
    ("ACIK_ALAN_YUZDE", "Ortalama açık alan (%)", "ortalama_acik_alan_yuzde"),
)

AYNI_KATMAN = "Ada ve bina katmanı aynı katman; bina katmanını ayrıca seçin."


def metre_krs_iletisi(crs) -> str:
    """Ada katmanı metre birimli değilse gösterilen ileti (algoritma ve panel aynı metni kullanır)."""
    return (f"Ada katmanı metre birimli projeksiyonlu bir KRS'de olmalı ({crs.authid() or 'tanımsız'} "
            "coğrafi veya feet birimli). Lütfen katmanı örn. EPSG:5253 (TUREF / TM27) KRS'sine dönüştürün.")


class SahaBinaAnalysisAlgorithm(QgsProcessingAlgorithm):
    ADA_LAYER = 'ADA_LAYER'
    BINA_LAYER = 'BINA_LAYER'
    FONKSIYON_ALANI = 'FONKSIYON_ALANI'
    KAT_ALANI = 'KAT_ALANI'
    HANEHALKI = 'HANEHALKI'
    DAIRE_M2 = 'DAIRE_M2'
    NET_ORAN = 'NET_ORAN'
    OUTPUT_ADA = 'OUTPUT_ADA'
    OUTPUT_OZET = 'OUTPUT_OZET'

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.ADA_LAYER,
                'Kadastro / Saha Adaları Katmanı',
                [QgsProcessing.SourceType.TypeVectorPolygon]
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FONKSIYON_ALANI,
                'Kullanım (fonksiyon) sütunu (boşsa ada katmanında aranır)',
                parentLayerParameterName=self.ADA_LAYER,
                type=QgsProcessingParameterField.DataType.String,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.BINA_LAYER,
                'Bina Katmanı (örn. tire_bina.gpkg)',
                [QgsProcessing.SourceType.TypeVectorPolygon]
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.KAT_ALANI,
                'Kat sayısı sütunu (boşsa bina katmanında aranır; yoksa her bina 1 kat)',
                parentLayerParameterName=self.BINA_LAYER,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.HANEHALKI,
                'TÜİK Ortalama Hanehalkı Büyüklüğü (il/ilçe değerinizi girin; Tire örneği 2.85)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=2.85,
                minValue=1.0,
                maxValue=10.0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.DAIRE_M2,
                'Ortalama Bağımsız Konut Alanı (m²)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=110.0,
                minValue=40.0,
                maxValue=500.0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.NET_ORAN,
                'İnşaat Alanı Net/Brüt Kullanım Oranı',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=0.85,
                minValue=0.5,
                maxValue=1.0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_ADA,
                'Ada Bazlı Fiili Nüfus ve İstihdam Katmanı (Vektör)',
                QgsProcessing.SourceType.TypeVectorPolygon
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_OZET,
                'Mevcut Kent Fiili Nüfus Özet Tablosu',
                QgsProcessing.SourceType.TypeVector
            )
        )
        for ad, aciklama, _anahtar in OZET_CIKTILARI:
            self.addOutput(QgsProcessingOutputNumber(ad, aciklama))

    def processAlgorithm(self, parameters, context, feedback):
        ada_layer = self.parameterAsVectorLayer(parameters, self.ADA_LAYER, context)
        bina_layer = self.parameterAsVectorLayer(parameters, self.BINA_LAYER, context)
        hh = self.parameterAsDouble(parameters, self.HANEHALKI, context)
        daire_m2 = self.parameterAsDouble(parameters, self.DAIRE_M2, context)
        net_oran = self.parameterAsDouble(parameters, self.NET_ORAN, context)
        fonk_alani = self.parameterAsString(parameters, self.FONKSIYON_ALANI, context) or None
        kat_alani = self.parameterAsString(parameters, self.KAT_ALANI, context) or None

        if not ada_layer or not bina_layer:
            raise QgsProcessingException("Ada veya bina katmanı yüklenemedi!")
        if ada_layer.id() == bina_layer.id() or ada_layer.source() == bina_layer.source():
            raise QgsProcessingException(AYNI_KATMAN)

        # Bitişiklik eşiği (0,35) ve morfoloji metrikleri metre birimli KRS gerektirir;
        # coğrafi ve feet KRS'ler reddedilir.
        ada_crs = ada_layer.sourceCrs()
        if not metre_birimli_mi(ada_crs):
            raise QgsProcessingException(metre_krs_iletisi(ada_crs))

        proje_elipsoidi = context.project().ellipsoid() if context.project() else None
        da, _, _ = build_distance_area(ada_crs, context.transformContext(), proje_elipsoidi)

        feedback.pushInfo(f"Saha ve bina eşleştiriliyor: {sayi(ada_layer.featureCount())} ada, "
                          f"{sayi(bina_layer.featureCount())} bina.")
        if bina_layer.sourceCrs() != ada_crs:
            feedback.pushInfo(
                f"Bina katmanı {bina_layer.sourceCrs().authid()} -> {ada_crs.authid()} KRS'sine dönüştürülüyor.")

        try:
            result_items, stats = FieldEstimatorEngine.estimate_ada_population(
                ada_layer, bina_layer, hh, daire_m2, net_oran, feedback,
                distance_area=da, transform_context=context.transformContext(),
                fonksiyon_alani=fonk_alani, kat_alani=kat_alani
            )
        except ValueError as exc:
            raise QgsProcessingException(str(exc)) from exc
        if feedback.isCanceled() or stats.get("iptal_edildi"):
            raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.")
        feedback.pushInfo(f"Kullanım sütunu: {stats['fonksiyon_sutunu']}; kat sütunu: "
                          f"{stats['kat_sutunu'] or 'yok (1 kat)'}.")
        for u in stats.get("uyarilar", []):
            feedback.pushWarning(u)

        feedback.pushInfo(f"Eşleşen bina: {sayi(stats['toplam_eslesen_bina'])}")
        feedback.pushInfo(f"Tahmini konut: {sayi(stats['toplam_konut_birimi'])}")
        feedback.pushInfo(f"Tahmini fiili nüfus: {sayi(stats['toplam_fiili_nufus'])} kişi")
        feedback.pushInfo(f"Tahmini fiili istihdam: {sayi(stats['toplam_fiili_istihdam'])} çalışan")

        # 1. Çıktı Ada Katmanı: girdinin önceki koşudan kalan çıktı sütunları düşürülür.
        cikti_adlari = {ad.casefold() for ad, _tur, _a in CIKTI_ALANLARI}
        girdi_alanlari = ada_layer.fields()
        korunan = [i for i in range(girdi_alanlari.count())
                   if girdi_alanlari.at(i).name().casefold() not in cikti_adlari]
        if len(korunan) < girdi_alanlari.count():
            feedback.pushInfo(f"Girdideki {girdi_alanlari.count() - len(korunan)} eski çıktı sütunu "
                              "yeniden hesaplandı.")
        out_fields = QgsFields()
        for i in korunan:
            out_fields.append(girdi_alanlari.at(i))
        for ad, tur, _anahtar in CIKTI_ALANLARI:
            out_fields.append(QgsField(ad, tur))

        (sink_ada, dest_ada_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT_ADA,
            context,
            out_fields,
            QgsWkbTypes.Type.MultiPolygon,
            ada_layer.sourceCrs()
        )

        for item in result_items:
            feat = item["feat"]
            nf = QgsFeature(out_fields)
            nf.setGeometry(item["geom"])
            attrs = feat.attributes()
            nf.setAttributes([attrs[i] for i in korunan] + [item[anahtar] for _ad, _tur, anahtar in CIKTI_ALANLARI])
            sink_ada.addFeature(nf, QgsFeatureSink.Flag.FastInsert)

        # 2. Özet Tablo
        ozet_fields = QgsFields()
        ozet_fields.append(QgsField('parametre', FIELD_STRING))
        ozet_fields.append(QgsField('deger', FIELD_STRING))

        (sink_ozet, dest_ozet_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT_OZET,
            context,
            ozet_fields,
            QgsWkbTypes.Type.NoGeometry,
            ada_layer.sourceCrs()
        )

        ozet_satirlari = [
            ("Toplam Kadastro Ada Sayısı", sayi(stats['toplam_ada_sayisi'])),
            ("Eşleşen Toplam Bina Sayısı", sayi(stats['toplam_eslesen_bina'])),
            ("Tahmini Konut Sayısı (Bağımsız Birim)", sayi(stats['toplam_konut_birimi'])),
            ("Tahmini Fiili Yaşayan Nüfus", f"{sayi(stats['toplam_fiili_nufus'])} Kişi"),
            ("Ortalama Fiili TAKS (Taban Doluluğu)", sayi(stats['ortalama_taks'], 3)),
            ("Ortalama Fiili KAKS / Emsal (İnşaat Yoğunluğu)", sayi(stats['ortalama_kaks'], 3)),
            ("Ağırlıklı Ortalama Kat Yüksekliği", f"{sayi(stats['ortalama_kat'], 1)} Kat"),
            ("Ortalama Açık Alan Oranı (%)", yuzde(stats['ortalama_acik_alan_yuzde'], 1)),
            ("Toplam Bina Taban Alanı", f"{sayi(stats['toplam_taban_m2'])} m²"),
            ("Toplam İnşaat Alanı (Brüt Yapılaşma)", f"{sayi(stats['toplam_insaat_m2'])} m²"),
            ("Tahmini Fiili İstihdam Kapasitesi", f"{sayi(stats['toplam_fiili_istihdam'])} Çalışan"),
            ("Hanehalkı Büyüklüğü Parametresi", sayi(stats['ortalama_hanehalki'], 2)),
            ("Ortalama Konut Alanı Parametresi", f"{sayi(stats['ortalama_daire_m2'])} m²")
        ]

        for p, d in ozet_satirlari:
            of = QgsFeature(ozet_fields)
            of.setAttributes([p, d])
            sink_ozet.addFeature(of, QgsFeatureSink.Flag.FastInsert)

        sonuc = {
            self.OUTPUT_ADA: dest_ada_id,
            self.OUTPUT_OZET: dest_ozet_id
        }
        for ad, _aciklama, anahtar in OZET_CIKTILARI:
            sonuc[ad] = stats[anahtar]
        return sonuc

    def name(self):
        return 'tire_saha_bina_nufus'

    def displayName(self):
        return '3. Saha ve Bina Bazlı Fiili Nüfus/İstihdam Tahmini'

    def group(self):
        return 'PLN3113 NİP ve Kentsel Analiz Araçları'

    def groupId(self):
        return 'pln3113_nip_tools'

    def shortHelpString(self):
        return (
            "Mevcut durum adalarıyla bina katmanını eşleştirir (bina merkezi hangi adadaysa) ve ada başına "
            "fiili nüfus, konut, istihdam ve yapılaşma ölçülerini hesaplar.\n\n"
            "• Alanlar geometriden ölçülür; ada katmanı metre birimli projeksiyonlu KRS'de olmalıdır.\n"
            "• TAKS = taban alanı / ada alanı; KAKS = brüt inşaat alanı (taban × kat) / ada alanı; "
            "ortalama kat = brüt inşaat / taban.\n"
            "• Net/brüt oranı konut sayısına, istihdama ve yolculuklara uygulanır. İstihdam ada başına "
            "toplanan alandan hesaplanır.\n"
            "• Nüfus yalnız konut ve karma (ticaret + konut) adalarında hesaplanır; konut dışı kentsel "
            "çalışma, ticaret, sanayi, donatı ve açık alanlarda nüfus 0'dır. Fonksiyonu tanınmayan adalar "
            "uyarıyla 0 sayılır.\n"
            "• Kullanım ve kat sütunu boş bırakılırsa ad benzerliğiyle aranır ('KULLANIM', 'Kat' de bulunur).\n\n"
            "Önceki çıktı üzerinde yeniden çalıştırılırsa eski FIILI_* sütunları yeniden hesaplanır.")

    def createInstance(self):
        return SahaBinaAnalysisAlgorithm()

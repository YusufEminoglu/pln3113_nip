# -*- coding: utf-8 -*-
"""Meri planı birleşik MPYY veritabanına aktarma (Processing).

Arayüzdeki "Meri planı aktar…" sihirbazının toplu ve model içinde kullanılabilen biçimi: eşleme tablosu
JSON dosyasıyla verilir (sihirbazdan kaydedilir); verilmeyen metinler otomatik eşlenir.
"""
from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputFile,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterField,
    QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterMultipleLayers,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
    QgsProcessingParameterVectorLayer,
)

from ..core.meri_aktar import KADEMELER, STANDART_GENISLIKLER

NUM_DOUBLE = (Qgis.ProcessingNumberParameterType.Double if hasattr(Qgis, "ProcessingNumberParameterType")
              else QgsProcessingParameterNumber.Type.Double)
NO_THREADING = (Qgis.ProcessingAlgorithmFlag.NoThreading if hasattr(Qgis, "ProcessingAlgorithmFlag")
                else QgsProcessingAlgorithm.Flag.FlagNoThreading)


class MeriAktarAlgorithm(QgsProcessingAlgorithm):
    ADA = "ADA"
    FONKSIYON = "FONKSIYON"
    YEDEK = "YEDEK"
    ADA_NO = "ADA_NO"
    YOL = "YOL"
    SINIR = "SINIR"
    STATU = "STATU"
    STATU_FONKSIYON = "STATU_FONKSIYON"
    ESLEME = "ESLEME"
    GENISLIKLER = "GENISLIKLER"
    ESIK = "ESIK"
    KADEME_MEVCUT = "KADEME_MEVCUT"
    KADEME_GELISME = "KADEME_GELISME"
    EN_KUCUK_PARCA = "EN_KUCUK_PARCA"
    CIKTI = "CIKTI"
    YUKLE = "YUKLE"
    RAPOR = "RAPOR"

    def name(self):
        return "meri_plan_aktar"

    def displayName(self):
        return "Meri planı birleşik veritabanına aktar"

    def group(self):
        return "02. NİP Çizim Veritabanı ve Şablonu"

    def groupId(self):
        return "02_nip_cizim_sablonu"

    def flags(self):
        # Katmanlar düzenlenir, sonuç projeye yüklenebilir: ana iş parçacığında çalışır.
        return super().flags() | NO_THREADING

    def shortHelpString(self):
        return (
            "Var olan (meri) planı yeni bir birleşik MPYY GeoPackage'ına aktarır: imar adaları (fonksiyonu serbest "
            "metin), niteliksiz yol aksları, plan onama sınırı ve isteğe bağlı statü katmanları.\n\n"
            "• Fonksiyon metinleri Ek-1e fonksiyonlarına eşlenir (eşleme JSON dosyası verilirse önce o; "
            "verilmeyenler otomatik). Eşleşmeyen metin fonksiyonsuz ada olur ve raporda listelenir.\n"
            "• Kopya adalar ayıklanır, çakışmada küçük ada üstte kalır, kıymıklar atılır.\n"
            "• Yol uçları komşu aksa bağlanır; genişlik adalar arası boşluktan ölçülür ve standart genişliğe "
            "yuvarlanır; eşik ve üstü 1. derece yol.\n"
            "• Platform, kavşaklar, ada kenarı ve bloklar eklentinin yol motoruyla kurulur; bloklar meri "
            "fonksiyonunu alır, gerekirse meri sınırlarından bölünür. Statüler statü olarak yazılır.\n\n"
            "Kaynak KRS korunur (metrik olmalı). Sonra Plan Çiz > Planı denetle önerilir.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.ADA, "Meri imar adaları", [QgsProcessing.SourceType.TypeVectorPolygon]))
        self.addParameter(QgsProcessingParameterField(
            self.FONKSIYON, "Fonksiyon alanı", parentLayerParameterName=self.ADA))
        self.addParameter(QgsProcessingParameterField(
            self.YEDEK, "Yedek fonksiyon alanı (yoğunluk ya da başka yazım)", parentLayerParameterName=self.ADA,
            optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.ADA_NO, "Ada numarası alanı", parentLayerParameterName=self.ADA, optional=True))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.YOL, "Yol aksları", [QgsProcessing.SourceType.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.SINIR, "Plan onama sınırı", [QgsProcessing.SourceType.TypeVectorPolygon], optional=True))
        self.addParameter(QgsProcessingParameterMultipleLayers(
            self.STATU, "Ek statü katmanları", QgsProcessing.SourceType.TypeVectorPolygon, optional=True))
        self.addParameter(QgsProcessingParameterString(
            self.STATU_FONKSIYON, "Ek statü katmanlarının statü fonksiyonları (sırayla, ';' ile)", optional=True))
        self.addParameter(QgsProcessingParameterFile(
            self.ESLEME, "Eşleme tablosu (JSON)", extension="json", optional=True))
        self.addParameter(QgsProcessingParameterString(
            self.GENISLIKLER, "Standart yol genişlikleri (m)",
            defaultValue=", ".join(str(w) for w in STANDART_GENISLIKLER)))
        self.addParameter(QgsProcessingParameterNumber(
            self.ESIK, "1. derece yol eşiği (m)", NUM_DOUBLE, 20.0, minValue=7.0))
        self.addParameter(QgsProcessingParameterEnum(
            self.KADEME_MEVCUT, "Mevcut konut varsayılan yoğunluk kademesi", list(KADEMELER), defaultValue=1))
        self.addParameter(QgsProcessingParameterEnum(
            self.KADEME_GELISME, "Gelişme konut varsayılan yoğunluk kademesi", list(KADEMELER), defaultValue=1))
        self.addParameter(QgsProcessingParameterNumber(
            self.EN_KUCUK_PARCA, "En küçük ada parçası (m²)", NUM_DOUBLE, 200.0,
            minValue=0.0))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.CIKTI, "Yeni birleşik GeoPackage", fileFilter="GeoPackage (*.gpkg)"))
        self.addParameter(QgsProcessingParameterBoolean(self.YUKLE, "Sonucu projeye yükle", defaultValue=True))
        self.addOutput(QgsProcessingOutputFile(self.CIKTI, "Birleşik GeoPackage"))
        self.addOutput(QgsProcessingOutputString(self.RAPOR, "Aktarım raporu"))

    def processAlgorithm(self, parameters, context, feedback):
        import os

        from ..core import meri_aktar as ma
        from ..core.mpyy_road import IslemIptal

        ada = self.parameterAsVectorLayer(parameters, self.ADA, context)
        fonk = self.parameterAsString(parameters, self.FONKSIYON, context)
        cikti = self.parameterAsFileOutput(parameters, self.CIKTI, context)
        if ada is None or not fonk or not cikti:
            raise QgsProcessingException("Ada katmanı, fonksiyon alanı ve çıktı dosyası gerekli.")
        if os.path.exists(cikti):
            raise QgsProcessingException(f"Çıktı dosyası zaten var: {cikti}")
        statu = self.parameterAsLayerList(parameters, self.STATU, context) or []
        statu_f = [s.strip() for s in (self.parameterAsString(parameters, self.STATU_FONKSIYON, context) or "").split(";")
                   if s.strip()]
        if len(statu_f) != len(statu):
            raise QgsProcessingException(f"{len(statu)} ek statü katmanı için {len(statu_f)} statü fonksiyonu verildi.")
        try:
            genislikler = tuple(float(x) for x in
                                (self.parameterAsString(parameters, self.GENISLIKLER, context) or "").replace(";", ",")
                                .split(",") if x.strip())
        except ValueError as exc:
            raise QgsProcessingException(f"Standart genişlikler sayı listesi olmalı: {exc}") from exc
        esleme_yolu = self.parameterAsFile(parameters, self.ESLEME, context)
        esleme = ma.esleme_yukle(esleme_yolu) if esleme_yolu else None
        ayar = ma.MeriAyarlari(
            ada, fonk,
            yedek_alan=self.parameterAsString(parameters, self.YEDEK, context) or None,
            ada_no_alani=self.parameterAsString(parameters, self.ADA_NO, context) or None,
            yol_katmani=self.parameterAsVectorLayer(parameters, self.YOL, context),
            sinir_katmani=self.parameterAsVectorLayer(parameters, self.SINIR, context),
            statu_katmanlari=list(zip(statu, statu_f)), esleme=esleme, hedef_gpkg=cikti,
            standart_genislikler=genislikler or ma.STANDART_GENISLIKLER,
            birinci_derece_esigi=self.parameterAsDouble(parameters, self.ESIK, context),
            kademe_mevcut=KADEMELER[self.parameterAsEnum(parameters, self.KADEME_MEVCUT, context)],
            kademe_gelisme=KADEMELER[self.parameterAsEnum(parameters, self.KADEME_GELISME, context)],
            en_kucuk_parca=self.parameterAsDouble(parameters, self.EN_KUCUK_PARCA, context))

        def ilerle(oran, metin=""):
            feedback.setProgress(oran * 100)
            if metin:
                feedback.setProgressText(metin)
            return not feedback.isCanceled()
        try:
            rapor = ma.meri_aktar(ayar, ilerle)
        except IslemIptal as exc:
            raise QgsProcessingException("İptal edildi; yarım veritabanı silindi.") from exc
        except (ValueError, FileExistsError, RuntimeError) as exc:
            raise QgsProcessingException(str(exc)) from exc
        metin = ma.rapor_metni(rapor)
        feedback.pushInfo(metin)
        if self.parameterAsBool(parameters, self.YUKLE, context):
            from ..core.nip_workspace import load_nip_layers
            load_nip_layers(cikti, project=context.project())
        return {self.CIKTI: cikti, self.RAPOR: metin}

    def createInstance(self):
        return MeriAktarAlgorithm()

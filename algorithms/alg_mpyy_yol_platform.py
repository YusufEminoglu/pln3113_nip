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

from ..core.mpyy_road import (
    IslemIptal,
    TurluKatman,
    YolYazmaHatasi,
    bos_uclar,
    koruma_uyarisi,
    profil_alanlardan,
)
from ..core.yol_toplu import yol_agini_kur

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
            "olmayan akslar işlenir.\n\n"
            "Platform Plan Çiz'in yol ağı kurucusuyla üretilir ve bütün yollar tek düzenleme olarak yazılır: "
            "katmanlar düzenleme kipinde değilse sonda bir kez kaydedilir, düzenleme kipindeyse tek geri alma "
            "adımı olur. İptal edilirse katmanlar değişmez.\n"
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
            self.KOSE, "Kavşak köşe yarıçapı (m; 0: yuvarlanmaz)", NUM_DOUBLE, 3.0, minValue=0.0, maxValue=50.0))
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
        atlanan = 0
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
            if geom.isMultipart():
                parcalar = geom.asGeometryCollection()
                if len(parcalar) != 1:
                    feedback.pushWarning(f"Yolorta #{feature.id()} atlandı: Orta aks tek parça çizgi olmalı.")
                    atlanan += 1
                    continue
                geom = QgsGeometry(parcalar[0])
            try:
                kurulacak.append((feature.id(), geom, profil_alanlardan(feature, kaldirim, refuj, kose)))
            except (TypeError, ValueError) as exc:
                feedback.pushWarning(f"Yolorta #{feature.id()} atlandı: {exc}")
                atlanan += 1
        if not kurulacak:
            feedback.pushInfo(f"Platformu üretilecek aks yok; atlanan: {atlanan}")
            return {"URETILEN": 0, "ATLANAN": atlanan}
        # Plan Çiz'in ağ kurucusu: düğümden düğüme parçalar düz devam ettikleri yerde tek aks olarak
        # kurulur, kavşaklar sonda bir kez birleştirilir; bütün yazım tek düzenleme adımıdır. Çıkmaz
        # uçlar bütün ağdan (yalnız platformsuz akslardan değil) bulunur.
        cikmazlar = bos_uclar([f.geometry() for f in akslar])
        try:
            sayac = yol_agini_kur(kurulacak, hedef_diger, hedef_ada, feedback, "Yolorta'dan yol platformu",
                                  cikmazlar=cikmazlar)
        except IslemIptal as exc:
            raise QgsProcessingException("İşlem iptal edildi; katmanlar değiştirilmedi.") from exc
        except YolYazmaHatasi as exc:
            raise QgsProcessingException(str(exc)) from exc
        for hata in sayac["hata"]:
            feedback.pushWarning(f"{hata} (atlandı)")
        uyari = koruma_uyarisi(sayac)
        if uyari:
            feedback.pushWarning(uyari)
        uretilen = sayac["yol"]
        atlanan += len(sayac["hata"])
        feedback.pushInfo(f"Platformu üretilen aks: {uretilen}, atlanan: {atlanan}")
        return {"URETILEN": uretilen, "ATLANAN": atlanan}

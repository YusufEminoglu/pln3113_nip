# -*- coding: utf-8 -*-
"""2. Kavşak Kırpma: 1. aşamanın platform çizgilerinde kavşakları çözer.

PLN3113 - Tire NİP Analiz Stüdyosu

1. aşama her yol için aks, iki dış sınır, kaldırım bordürleri ve refüj kenarlarını
birbirinden bağımsız ofset çizgileri olarak üretir; kavşakta bu çizgiler birbirinin
üstünden geçer. Bu algoritma her aksı, 1. aşamanın yazdığı ölçülerle (genislik_m,
kaldırım ve refüj genişlikleri) MPYY Yol Çiz aracının kavşak motoruna verir: platform
birleşir, kavşak içindeki çizgiler silinir, ada köşeleri R, bordür köşeleri
R + kaldırım yarıçapıyla yuvarlanır. Çıktıdaki dış sınırlar (side = 'outer') kapalı
ada halkaları oluşturur; 3. aşama (poligonlaştırma) bunları doğrudan kullanır.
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
    QgsProcessingParameterNumber,
    QgsVectorLayer,
    QgsWkbTypes,
)

from ..core.compat import FIELD_DOUBLE, FIELD_LONG, FIELD_STRING
from ..core.yol_toplu import yol_agini_kur

_KALDIRIM_SINIRI = 0.0  # 1. aşamada kaldırım sütunu yoksa bordür çizgisi yoktur
NO_THREADING = (Qgis.ProcessingAlgorithmFlag.NoThreading if hasattr(Qgis, "ProcessingAlgorithmFlag")
                else QgsProcessingAlgorithm.Flag.FlagNoThreading)


def _deger(feature, ad, varsayilan=None):
    idx = feature.fields().indexOf(ad)
    if idx < 0:
        return varsayilan
    v = feature.attribute(idx)
    if v is None or (hasattr(v, "isNull") and v.isNull()):
        return varsayilan
    return v


def _cizgiler(geom):
    """Geometrinin tek parçalı çizgileri (boş ve noktasal parçalar atlanır)."""
    if geom is None or geom.isEmpty():
        return []
    return [QgsGeometry(p) for p in geom.asGeometryCollection()
            if QgsWkbTypes.geometryType(p.wkbType()) == QgsWkbTypes.GeometryType.LineGeometry and p.length() > 0.01]


def _zincirle(geom, tol=0.3):
    """Uçları tol içinde çakışan parçaları sürekli çizgilere zincirler.

    mergeLines büyük koordinatlarda (TM, 10^6 m) milimetre altı uç farklarını
    birleştiremez; bordür onlarca kısa parçaya bölünürdü.
    """
    from qgis.core import QgsPointXY
    kalan = [[QgsPointXY(v) for v in p.vertices()] for p in _cizgiler(geom)]
    zincirler = []
    while kalan:
        zincir = kalan.pop(0)
        uzadi = True
        while uzadi:
            uzadi = False
            for i, diger in enumerate(kalan):
                if diger[0].distance(zincir[-1]) <= tol:
                    zincir = zincir + diger[1:]
                elif diger[-1].distance(zincir[-1]) <= tol:
                    zincir = zincir + diger[::-1][1:]
                elif diger[-1].distance(zincir[0]) <= tol:
                    zincir = diger[:-1] + zincir
                elif diger[0].distance(zincir[0]) <= tol:
                    zincir = diger[::-1][:-1] + zincir
                else:
                    continue
                kalan.pop(i)
                uzadi = True
                break
        zincirler.append(QgsGeometry.fromPolylineXY(zincir))
    return zincirler


class YolKavsakTrimAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    OUTPUT = 'OUTPUT'
    RADIUS = 'RADIUS'

    def name(self):
        return 'nip_yol_kavsak_trim'

    def displayName(self):
        return '2. Kavşak Kırpma ve Köşe Yuvarlama'

    def group(self):
        return '03. Yol Platformu ve Geometri Üretimi'

    def groupId(self):
        return '03_yol_geometri_uretimi'

    def flags(self):
        # Plan Çiz yol kurucusu modül düzeyinde durum tutar: ana iş parçacığında çalışır.
        return super().flags() | NO_THREADING

    def shortHelpString(self):
        return (
            "1. aşamanın (Yol Platformu, Kaldırım ve Refüj Çizgileri) çıktısını alır. Her yol aksı, "
            "1. aşamanın yazdığı genişlik, kaldırım ve refüj ölçüleriyle yeniden kurulur; kavşaklarda "
            "platform birleşir, kavşak içinde kalan dış sınır, bordür ve refüj çizgileri silinir, "
            "ada köşeleri verilen yarıçapla, bordür köşeleri yarıçap + kaldırım genişliğiyle yuvarlanır.\n\n"
            "Çıktı: aks (center), kapalı dış sınırlar (yol_siniri / outer), bordürler (kaldirim_bordur) "
            "ve refüj kenarları (refuj). Dış sınırlar 3. aşamada doğrudan poligonlaştırılabilir.\n\n"
            "Girdide 'type' sütunu yoksa bütün çizgiler aks sayılır ve 12 m genişlik kullanılır."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT,
                'Girdi Yol Platform Katmanı (1. aşama çıktısı)',
                [QgsProcessing.SourceType.TypeVectorLine]
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.RADIUS,
                'Köşe (ada) yarıçapı (m); 0 ise köşe yuvarlanmaz',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=8.0,
                minValue=0.0,
                maxValue=50.0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                'Kavşağı çözülmüş yol çizgileri',
                QgsProcessing.SourceType.TypeVectorLine
            )
        )

    def _yollar(self, source, feedback):
        """source_fid -> {aks, genislik, refuj, sol, sag, yolTipi}."""
        adlar = source.fields().names()
        tipli = "type" in adlar
        yollar = {}
        for f in source.getFeatures():
            tur = str(_deger(f, "type", "center") or "center").strip().lower() if tipli else "center"
            anahtar = _deger(f, "source_fid", f.id()) if tipli else f.id()
            yol = yollar.setdefault(anahtar, {"aks": None, "genislik": 12.0, "refuj": 0.0, "sol": _KALDIRIM_SINIRI,
                                              "sag": _KALDIRIM_SINIRI, "yolTipi": None})
            genislik = _deger(f, "genislik_m")
            yan = str(_deger(f, "side", "") or "").lower()
            if tur == "center":
                yol["aks"] = f.geometry()
                yol["yolTipi"] = _deger(f, "yolTipi")
                if genislik is not None:
                    yol["genislik"] = float(genislik)
            elif tur == "refuj" and genislik is not None:
                yol["refuj"] = float(genislik)
            elif tur == "kaldirim_bordur" and genislik is not None:
                yol["sol" if yan.startswith("left") else "sag"] = float(genislik)
        eksik = [k for k, y in yollar.items() if y["aks"] is None]
        if eksik:
            feedback.pushWarning(f"{len(eksik)} yolun aksı (type = 'center') bulunamadı; atlandı.")
        return {k: y for k, y in yollar.items() if y["aks"] is not None}

    def processAlgorithm(self, parameters, context, feedback):
        from ..core import mpyy_road as mr
        from ..core.mpyy_road import NESNE_TIP_ALANI, REFUJ, TASIT_YOLU, YolProfili

        source = self.parameterAsSource(parameters, self.INPUT, context)
        if not source:
            raise QgsProcessingException("Girdi katmanı bulunamadı!")
        crs = source.sourceCrs()
        if crs.isGeographic():
            raise QgsProcessingException("Katman coğrafi KRS'de; yol ölçüleri metre olduğu için izdüşümlü KRS gerekir.")
        radius = self.parameterAsDouble(parameters, self.RADIUS, context)

        fields = QgsFields()
        for ad, tip in (("source_fid", FIELD_LONG), ("yolTipi", FIELD_STRING), ("type", FIELD_STRING),
                        ("side", FIELD_STRING), ("genislik_m", FIELD_DOUBLE), ("type_link", FIELD_STRING),
                        ("length_m", FIELD_DOUBLE)):
            fields.append(QgsField(ad, tip))
        (sink, dest_id) = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                               QgsWkbTypes.Type.MultiLineString, crs)

        yollar = self._yollar(source, feedback)
        feedback.pushInfo(f"{len(yollar)} yol aksı bulundu.")
        akslar = []
        for anahtar, yol in yollar.items():
            refuj, sol, sag = max(0.0, yol["refuj"]), max(0.0, yol["sol"]), max(0.0, yol["sag"])
            tasit = yol["genislik"] - refuj - sol - sag
            if tasit <= 0.5:
                feedback.pushWarning(f"Yol {anahtar}: kaldırım ve refüj genişliğe sığmıyor; atlandı.")
                continue
            profil = YolProfili(serit_sayisi=1, serit_genisligi=tasit / 2.0, refuj=refuj,
                                sol_kaldirim=sol, sag_kaldirim=sag, kose_yaricapi=radius)
            akslar += [(anahtar, parca, profil) for parca in _cizgiler(yol["aks"])]

        # Ara katmanlar: platform ve ada kenarı Plan Çiz'in yol motoruyla (aynı kurucu) kurulur.
        authid = crs.authid() or "EPSG:5253"
        diger = QgsVectorLayer(f"MultiPolygon?crs={authid}&field={NESNE_TIP_ALANI}:string", "platform", "memory")
        ada = QgsVectorLayer(f"LineString?crs={authid}&field=AdaKenariCizgiTip:string&field=CizgiKalinligi:double",
                             "ada_kenari", "memory")
        diger.setCrs(crs)
        ada.setCrs(crs)
        try:
            # Platform poligonları atılır, yalnız çizgileri yazılır: kavşak parçalarının birleştirilmesi gerekmez.
            sayac = yol_agini_kur(akslar, diger, ada, feedback, "Kavşak kırpma", geri_alma_zinciri=False,
                                  birlestir=False)
        except mr.IslemIptal as exc:
            raise QgsProcessingException("İşlem iptal edildi; çıktı yazılmadı.") from exc
        except mr.YolYazmaHatasi as exc:
            raise QgsProcessingException(str(exc)) from exc
        for hata in sayac["hata"]:
            feedback.pushWarning(hata.replace("Yolorta ", "Yol ", 1))
        feedback.pushInfo(f"{sayac['yol']} yol kuruldu, {sayac['kavsak']} kavşak çözüldü.")
        uyari = mr.koruma_uyarisi(sayac)
        if uyari:
            feedback.pushWarning(uyari)

        def yaz(geom, tur, yan, type_link, yol=None, anahtar=None, genislik=None):
            for parca in _cizgiler(geom):
                parca.convertToMultiType()
                f = QgsFeature(fields)
                f.setGeometry(parca)
                f.setAttributes([anahtar, (yol or {}).get("yolTipi"), tur, yan, genislik, type_link,
                                 round(parca.length(), 2)])
                sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        for anahtar, yol in yollar.items():
            yaz(yol["aks"], "center", "none", "center", yol, anahtar, yol["genislik"])
        for f in ada.getFeatures():
            yaz(f.geometry(), "yol_siniri", "outer", "ada_kenari")

        parcalar = [f for f in diger.getFeatures() if f.hasGeometry()]
        platform = QgsGeometry.unaryUnion([f.geometry() for f in parcalar]) if parcalar else None
        if platform is not None and not platform.isEmpty():
            # Yalnız dış halkalar: birleşimde kalan sıfır alanlı iç halkalar bordürün üstüne
            # düşer ve onu parça parça silerdi.
            halkalar = [QgsGeometry(p.constGet().exteriorRing().clone()) for p in platform.asGeometryCollection()
                        if QgsWkbTypes.geometryType(p.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry]
            dis = QgsGeometry.unaryUnion(halkalar).buffer(0.02, 2)
            yol_ici = [f.geometry() for f in parcalar if f.attribute(NESNE_TIP_ALANI) in (TASIT_YOLU, REFUJ)]
            if yol_ici:
                # Bordür: taşıt yolu (+ refüj) sınırının platform dışına denk gelmeyen kısmı
                ty = QgsGeometry.unaryUnion(yol_ici)
                bordur = QgsGeometry(ty.constGet().boundary()).difference(dis)
                for zincir in _zincirle(bordur):
                    yaz(zincir, "kaldirim_bordur", "inner", "bordur")
            for f in parcalar:
                if f.attribute(NESNE_TIP_ALANI) == REFUJ:
                    kenar = QgsGeometry(f.geometry().constGet().boundary())
                    yaz(kenar, "refuj", "none", "refuj")
        return {self.OUTPUT: dest_id}

    def createInstance(self):
        return YolKavsakTrimAlgorithm()

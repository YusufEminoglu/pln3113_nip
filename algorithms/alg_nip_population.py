# -*- coding: utf-8 -*-
"""2. NİP Nüfus, Donatı, Kamu-Özel, DOP ve Ulaşım Analizi Processing Algoritması.

PLN3113 - NİP Analiz Stüdyosu (Türkiye geneli; Tire yalnız örnek ön ayardır)
"""
from __future__ import annotations

from qgis.core import (
    NULL,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes
)

from ..core.compat import FIELD_DOUBLE, FIELD_INT, FIELD_STRING
from ..core.nip_calculator import (
    ASGARI_TANINAN_PAY,
    ONERILEN_SINIR_KIPI,
    SINIR_KIPI_ACIKLAMALARI,
    SINIR_KIPLERI,
    FonksiyonSutunuHatasi,
    NipCalculatorEngine,
    HesapIptalEdildi,
    build_distance_area,
    ic_yol_orani,
    measure_road_polygons,
    plan_yolortasi,
    yol_kirilim_satirlari,
    prepare_boundary_and_roads,
    yol_alani_aciklamasi,
)
from ..core.tire_constants import NUFUS_KIYAS_ONAYARLARI


def _kayitli_ilce_nufusu(project=None) -> int:
    """Projede kayıtlı ilçe projeksiyon nüfusu (K4; panelin kutusu) ya da 0."""
    from ..core.ek2_kiyas import ilce_projeksiyon_nufusu
    return int(ilce_projeksiyon_nufusu(project) or 0)


KIYAS_SECENEKLERI = [
    ("yok", "Kıyas verisi yok"),
    ("tire", "Örnek: Tire (İzmir) tarihsel nüfusu"),
]


class NipPopulationAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    ANALYSIS_MODE = 'ANALYSIS_MODE'
    FONKSIYON_FIELD = 'FONKSIYON_FIELD'
    SECONDARY_FONKSIYON_FIELD = 'SECONDARY_FONKSIYON_FIELD'
    SINIR_LAYER = 'SINIR_LAYER'
    SINIR_MODU = 'SINIR_MODU'
    YOL_LAYER = 'YOL_LAYER'
    YOL_POLIGON_LAYER = 'YOL_POLIGON_LAYER'
    PROJ_NUFUS = 'PROJ_NUFUS'
    KIRSAL_NUFUS = 'KIRSAL_NUFUS'
    ILCE_NUFUS = 'ILCE_NUFUS'
    KIYAS_REFERANSI = 'KIYAS_REFERANSI'
    TAHMINI_YOL_PAYI = 'TAHMINI_YOL_PAYI'
    OUTPUT_LAYER = 'OUTPUT_LAYER'
    OUTPUT_EK2 = 'OUTPUT_EK2'
    OUTPUT_DOP = 'OUTPUT_DOP'
    OUTPUT_KENT_KARAKTER = 'OUTPUT_KENT_KARAKTER'
    OUTPUT_FONKSIYON_DAGILIM = 'OUTPUT_FONKSIYON_DAGILIM'
    OUTPUT_KIYAS = 'OUTPUT_KIYAS'

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT,
                'Nazım İmar Planı veya Fiziki Mevcut Durum Katmanı',
                [QgsProcessing.SourceType.TypeVectorPolygon]
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.ANALYSIS_MODE,
                'Analiz türü',
                options=['Nazım imar planı (öneri ya da revizyon)', 'Fiziki mevcut durum (TUCBS arazi kullanımı)'],
                defaultValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FONKSIYON_FIELD,
                'Fonksiyon sütunu (ör. Ort__Detay, Ort_Detay ya da tucbs_sinifi)',
                parentLayerParameterName=self.INPUT,
                type=QgsProcessingParameterField.DataType.String
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.SECONDARY_FONKSIYON_FIELD,
                'İkincil sütun (fonksiyonu boş nesnelerde okunur; ör. arazi_kullanim_tanimi)',
                parentLayerParameterName=self.INPUT,
                type=QgsProcessingParameterField.DataType.String,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.SINIR_LAYER,
                'Plan onama sınırı (verilirse yol alanı sınırdan ölçülür, DOP yasal sınırla karşılaştırılır)',
                [QgsProcessing.SourceType.TypeVectorPolygon],
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.SINIR_MODU,
                'Sınır kesişimi (sınırın tamamen dışındaki adalar her kipte elenir)',
                # Sıra sinir_modu_map ile aynı; adlar ve açıklamalar core.nip_calculator'dan (panel de aynı)
                options=[f"{SINIR_KIPLERI[k]}{' (önerilen)' if k == ONERILEN_SINIR_KIPI else ''}: "
                         f"{SINIR_KIPI_ACIKLAMALARI[k][0].lower()}{SINIR_KIPI_ACIKLAMALARI[k][1:].rstrip('.')}"
                         for k in ("clip", "intersect", "within", "centroid")],
                defaultValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.YOL_LAYER,
                'Yol aksları (ortalama yol genişliği ve iç yol payı için)',
                [QgsProcessing.SourceType.TypeVectorLine],
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.YOL_POLIGON_LAYER,
                'Yol platformu poligonları (yol alanı tahmin yerine bunlardan ölçülür)',
                [QgsProcessing.SourceType.TypeVectorPolygon],
                optional=True
            )
        )
        # Hedef nüfus zorunludur, varsayılanı yoktur (öğrencinin projeksiyonu; uydurma 65.000 kalktı).
        self.addParameter(
            QgsProcessingParameterNumber(
                self.PROJ_NUFUS,
                'Hedef nüfus (kişi)',
                QgsProcessingParameterNumber.Type.Integer,
                minValue=1
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.KIRSAL_NUFUS,
                'Kırsal nüfus (kişi; ilçe toplamına eklenir, 0 = yok; Tire örneği 26.000)',
                QgsProcessingParameterNumber.Type.Integer,
                defaultValue=0,
                minValue=0
            )
        )
        # Varsayılanı projede kayıtlı ilçe projeksiyon nüfusu (NİP & DOP ve Ek-2 Kıyas sayfalarındaki kutu, K4)
        self.addParameter(
            QgsProcessingParameterNumber(
                self.ILCE_NUFUS,
                'İlçe projeksiyon nüfusu (Ek-2 nüfus grubunu seçer; 0 = projede kayıtlı değer, o da yoksa '
                'hedef + kırsal)',
                QgsProcessingParameterNumber.Type.Integer,
                defaultValue=_kayitli_ilce_nufusu(),
                minValue=0,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.KIYAS_REFERANSI,
                'Nüfus kıyaslaması',
                options=[label for _, label in KIYAS_SECENEKLERI],
                defaultValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TAHMINI_YOL_PAYI,
                'Sınır yokken tahmini yol payı (harice ayrılanlar dışındaki adalara oran; sonuç TAHMİNİ '
                'etiketlenir)',
                QgsProcessingParameterNumber.Type.Double,
                defaultValue=0.18,
                minValue=0.0,
                maxValue=1.0
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_LAYER,
                'NİP nüfus, donatı ve ulaşım analizi',
                QgsProcessing.SourceType.TypeVectorPolygon
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_DOP,
                'DOP ve kamu-özel dengesi',
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_KENT_KARAKTER,
                'Kent karakteri (kişi başı m²)',
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_FONKSIYON_DAGILIM,
                'Fonksiyon ve alan dağılımı',
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_EK2,
                'Ek-2 donatı yeterliliği',
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_KIYAS,
                'Nüfus kıyaslaması tablosu',
                QgsProcessing.SourceType.TypeVector,
                optional=True
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        layer = self.parameterAsVectorLayer(parameters, self.INPUT, context)
        mode_idx = self.parameterAsEnum(parameters, self.ANALYSIS_MODE, context)
        fonk_col = self.parameterAsString(parameters, self.FONKSIYON_FIELD, context)
        sec_col = self.parameterAsString(parameters, self.SECONDARY_FONKSIYON_FIELD, context)
        proj_nufus = self.parameterAsInt(parameters, self.PROJ_NUFUS, context)
        sinir_layer = self.parameterAsVectorLayer(parameters, self.SINIR_LAYER, context)
        sinir_modu_idx = self.parameterAsEnum(parameters, self.SINIR_MODU, context)
        sinir_modu_map = {0: "clip", 1: "intersect", 2: "within", 3: "centroid"}
        sinir_modu = sinir_modu_map.get(sinir_modu_idx, "clip")
        yol_layer = self.parameterAsVectorLayer(parameters, self.YOL_LAYER, context)
        yol_poligon_layer = self.parameterAsVectorLayer(parameters, self.YOL_POLIGON_LAYER, context)

        if not layer:
            raise QgsProcessingException("Girdi katmanı okunamadı.")
        if sinir_layer is not None and sinir_layer.id() == layer.id():
            raise QgsProcessingException("Plan onama sınırı olarak analiz katmanı seçili. Sınır için plan "
                                         "onama sınırı poligonunu seçin ya da boş bırakın.")

        analysis_mode = "TUCBS" if mode_idx == 1 else "NIP"
        secondary_fonk_col = sec_col.strip() if sec_col and sec_col.strip() else None

        kirsal_nufus = self.parameterAsInt(parameters, self.KIRSAL_NUFUS, context) if self.KIRSAL_NUFUS in parameters else 0
        ilce_nufus = (self.parameterAsInt(parameters, self.ILCE_NUFUS, context)
                      if parameters.get(self.ILCE_NUFUS) not in (None, "") else 0)
        if ilce_nufus <= 0:
            # Panelle aynı kaynak (K4): projede kayıtlı ilçe projeksiyon nüfusu, o da yoksa hedef + kırsal
            ilce_nufus = _kayitli_ilce_nufusu(context.project())
        if proj_nufus <= 0:
            raise QgsProcessingException("Hedef yılı projeksiyon nüfusunu girin (0'dan büyük).")
        kiyas_idx = self.parameterAsEnum(parameters, self.KIYAS_REFERANSI, context) if self.KIYAS_REFERANSI in parameters else 0
        kiyas_key = KIYAS_SECENEKLERI[kiyas_idx][0] if 0 <= kiyas_idx < len(KIYAS_SECENEKLERI) else "yok"
        yol_payi = (self.parameterAsDouble(parameters, self.TAHMINI_YOL_PAYI, context)
                    if self.TAHMINI_YOL_PAYI in parameters else 0.18)

        # Alanlar her zaman elipsoit üzerinde (proje elipsoidi 'NONE' ise KRS elipsoidi / EPSG:7030)
        crs = layer.sourceCrs()
        proje_elipsoidi = context.project().ellipsoid() if context.project() else None
        da, elipsoit, sabit = build_distance_area(crs, context.transformContext(), proje_elipsoidi)
        if sabit or (crs.isGeographic() and (proje_elipsoidi or "NONE").upper() in ("", "NONE")):
            feedback.pushWarning(
                f"Proje elipsoidi tanımsız; alanlar {elipsoit} elipsoidi üzerinde m² olarak ölçülüyor.")

        # Sınır ve yol katmanları ada KRS'sine dönüştürülür (farklı KRS = tüm adaların elenmesi hatası)
        sinir_geom, yol_uzunlugu_m, hazirlik_uyarilari = prepare_boundary_and_roads(
            crs, context.transformContext(), da, sinir_layer=sinir_layer, yol_layer=yol_layer)
        for u in hazirlik_uyarilari:
            feedback.pushInfo(u)
        yol_alani_m2 = 0.0
        yol_kirilim = {}
        if yol_poligon_layer is not None and yol_poligon_layer.id() != layer.id():
            yol_alani_m2, adet, yol_uyarilari = measure_road_polygons(
                yol_poligon_layer, crs, context.transformContext(), da, sinir_geom, kirilim=yol_kirilim)
            for u in yol_uyarilari:
                feedback.pushInfo(u)
            feedback.pushInfo(f"Yol platformu: {adet} poligon, {yol_alani_m2:,.0f} m².")

        # Brüt yapı alanı: çizilmiş yolların iç yol (ikinci derece) payı aksların tip ve genişliğinden.
        # Yol aksı verilmezse ve girdi planın ada katmanıysa planın Yolorta'sı (plan bilançosuyla aynı nüfus).
        oran, tipsiz = ic_yol_orani(yol_layer or plan_yolortasi(layer, context.project()))
        if tipsiz:
            feedback.pushInfo(f"{tipsiz} yol aksının tipi boş; ikinci derece (iç yol) sayıldı.")
        from ..core.nip_workspace import MPYY_TYPE_PROPERTY
        katman_turu = layer.customProperty(MPYY_TYPE_PROPERTY)

        feedback.pushInfo(f"Analiz Başlatılıyor ({analysis_mode}): Sütun={fonk_col}, İkincil={secondary_fonk_col}...")

        feats = []
        for f in layer.getFeatures():
            if feedback.isCanceled():
                raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.")
            feats.append(f)
        try:
            parsed_items, summary = NipCalculatorEngine.calculate(
                feats, layer.fields(), fonk_col, proj_nufus, da,
                sinir_geom=sinir_geom,
                sinir_modu=sinir_modu,
                yol_uzunlugu_m=yol_uzunlugu_m,
                secondary_fonk_col=secondary_fonk_col,
                analysis_mode=analysis_mode,
                kirsal_nufus=kirsal_nufus,
                kiyas_referanslari=NUFUS_KIYAS_ONAYARLARI.get(kiyas_key, {}),
                tahmini_yol_payi=yol_payi,
                yol_alani_m2=yol_alani_m2,
                yol_kirilim_m2=yol_kirilim,
                feedback=feedback,
                ek2_nufus=ilce_nufus or None,
                ic_yol_orani=oran,
                katman_turu=katman_turu,
                asgari_taninan_pay=ASGARI_TANINAN_PAY,
            )
        except HesapIptalEdildi:
            raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.")
        except FonksiyonSutunuHatasi as exc:
            raise QgsProcessingException(str(exc)) from None
        if feedback.isCanceled():
            raise QgsProcessingException("İşlem kullanıcı tarafından iptal edildi; çıktı yazılmadı.")

        for u in summary.get("uyarilar", []):
            feedback.pushWarning(u)

        dop = summary["dop_ozet"]
        s_stats = summary.get("sinir_filtre_ozet")
        if s_stats and s_stats.get("aktif"):
            feedback.pushInfo(
                f"Plan Sınırı Filtresi ({s_stats['mod']}): Girdi={s_stats['toplam_girdi_ada']}, "
                f"İçte={s_stats['tamamen_icinde']}, Kesişen={s_stats['kesisen_islenen']}, "
                f"Sınır Dışı Elenen={s_stats['sinir_disi_elenen']}"
            )
        feedback.pushInfo(f"Hesaplanan Toplam Alt Nüfus: {summary['toplam_alt_nufus']:,} Kişi")
        feedback.pushInfo(f"Hesaplanan Toplam Üst Nüfus: {summary['toplam_ust_nufus']:,} Kişi")
        from ..core.arayuz import sayi
        feedback.pushInfo(f"Ek-2 nüfus grubu: {summary['ek2_nufus_grubu']} (ilçe projeksiyon nüfusu "
                          f"{sayi(summary['ek2_grup_nufusu'])})")
        feedback.pushInfo(f"Düzenleme Sahası (DOP Esas Alan): {dop['dop_esas_alan_m2']:,.2f} m²")
        dop_etiket = "Tahmini DOP Oranı" if dop.get("tahmini") else "Hesaplanan DOP Oranı"
        feedback.pushInfo(f"{dop_etiket}: %{dop['dop_orani']} ({dop['dop_uygunluk']})")

        # 1. Çıktı Katmanı Oluştur
        out_fields = QgsFields(layer.fields())
        out_fields.append(QgsField('AlanHa', FIELD_DOUBLE))
        out_fields.append(QgsField('ALT_SNR', FIELD_DOUBLE))
        out_fields.append(QgsField('UST_SNR', FIELD_DOUBLE))
        out_fields.append(QgsField('ALT_NUFUS', FIELD_DOUBLE))
        out_fields.append(QgsField('UST_NUFUS', FIELD_DOUBLE))
        out_fields.append(QgsField('k_m2_ALT_NUFUS', FIELD_DOUBLE))
        out_fields.append(QgsField('k_m2_UST_NUFUS', FIELD_DOUBLE))
        out_fields.append(QgsField('T_ISTIHDAM', FIELD_INT))
        out_fields.append(QgsField('GUNLUK_ARAC', FIELD_DOUBLE))
        out_fields.append(QgsField('GUNLUK_YAYA', FIELD_DOUBLE))
        out_fields.append(QgsField('DOP_DURUMU', FIELD_STRING))
        out_fields.append(QgsField('DOP_TURU', FIELD_STRING))
        out_fields.append(QgsField('DONATI_KATEGORI', FIELD_STRING))
        out_fields.append(QgsField('BRUT_HA', FIELD_DOUBLE))

        (sink_layer, dest_layer_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT_LAYER,
            context,
            out_fields,
            QgsWkbTypes.Type.MultiPolygon,
            layer.sourceCrs()
        )

        for it in parsed_items:
            feat = it["feat"]
            new_f = QgsFeature(out_fields)
            new_f.setGeometry(it["geom"])
            attrs = feat.attributes()
            attrs.extend([
                round(it["alan_ha"], 4),
                it["alt_snr"] if it["alt_snr"] is not None else 0.0,
                it["ust_snr"] if it["ust_snr"] is not None else 0.0,
                it["alt_nufus"],
                it["ust_nufus"],
                it["km2_alt_nufus"] if it["km2_alt_nufus"] is not None else NULL,
                it["km2_ust_nufus"] if it["km2_ust_nufus"] is not None else NULL,
                it["istihdam"],
                it["gunluk_arac"],
                it["gunluk_yaya"],
                it["dop_durumu"],
                it["dop_turu"],
                it["donati_kategori"] or "",
                round(it["brut_m2"] / 10000.0, 4) if it.get("brut_m2") else NULL
            ])
            new_f.setAttributes(attrs)
            sink_layer.addFeature(new_f, QgsFeatureSink.Flag.FastInsert)

        # 2. DOP ve Kamu-Özel Hesap Özeti Tablosu
        dop_fields = QgsFields()
        dop_fields.append(QgsField('parametre', FIELD_STRING))
        dop_fields.append(QgsField('deger_m2', FIELD_DOUBLE))
        dop_fields.append(QgsField('deger_ha', FIELD_DOUBLE))
        dop_fields.append(QgsField('oran_yuzde', FIELD_DOUBLE))
        dop_fields.append(QgsField('aciklama', FIELD_STRING))

        dest_dop_id = None
        if self.OUTPUT_DOP in parameters and parameters[self.OUTPUT_DOP] is not None:
            (sink_dop, dest_dop_id) = self.parameterAsSink(
                parameters, self.OUTPUT_DOP, context, dop_fields, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            if sink_dop:
                p_m2 = dop["toplam_plan_alani_m2"]
                e_m2 = dop["dop_esas_alan_m2"]
                tahmini = bool(dop.get("tahmini"))
                if tahmini:
                    pay = (dop.get("tahmini_yol_payi") or 0.0) * 100.0
                    sinir_aciklama = (f"Tahmini: plan onama sınırı yok (adalar + harice ayrılanlar dışındaki "
                                      f"adaların %{pay:.0f}'i varsayılan yol payı)")
                    yol_satir = ("Net Yol ve Ulaşım Ağı Alanı (Tahmini)",
                                 f"Tahmini: harice ayrılanlar dışındaki adaların %{pay:.0f}'i (sınır gerekli)")
                    dop_satir = "TAHMİNİ DOP ORANI (%)"
                else:
                    sinir_aciklama = "Plan Onama Sınırına Göre Kesin"
                    yol_satir = ("Net Yol ve Ulaşım Ağı Alanı", yol_alani_aciklamasi(dop))
                    dop_satir = "HESAPLANAN DOP ORANI (%)"

                rows_dop = [
                    ("Plan Onama Sınırı / Toplam Alan" + (" (Tahmini)" if tahmini else ""), p_m2, dop["toplam_plan_alani_ha"], 100.0, sinir_aciklama),
                    ("İmar Adaları (Kullanım Poligonları)", dop["adalar_toplam_m2"], dop["adalar_toplam_ha"], round(dop["adalar_toplam_m2"]/max(1, p_m2)*100.0, 2), "Plan Fonksiyon Blokları"),
                    (yol_satir[0], dop["hesaplanan_yol_m2"], dop["hesaplanan_yol_ha"], dop["yol_orani_yuzde"], yol_satir[1]),
                    ("DOP Dışı Alanlar (Harice Ayrılan)", dop["dop_disi_alan_m2"], round(dop["dop_disi_alan_m2"]/10000.0, 2), round(dop["dop_disi_alan_m2"]/max(1, p_m2)*100.0, 2), "Orman, Tarım, Su, Sit vb."),
                    ("Düzenleme Sahası (DOP Esas Alan)", e_m2, round(e_m2/10000.0, 2), round(e_m2/max(1, p_m2)*100.0, 2), "Düzenlemeye Giren Net Saha"),
                    ("Toplam Özel Mülkiyet (Tahsis)", dop["toplam_ozel_tahsis_m2"], round(dop["toplam_ozel_tahsis_m2"]/10000.0, 2), round(dop["toplam_ozel_tahsis_m2"]/max(1, e_m2)*100.0, 2), "Konut, Ticaret, Sanayi vb."),
                    ("Kamu Poligon Donatıları", dop["kamu_poligonlar_m2"], round(dop["kamu_poligonlar_m2"]/10000.0, 2), round(dop["kamu_poligonlar_m2"]/max(1, e_m2)*100.0, 2), "Eğitim, Sağlık, Yeşil vb."),
                    ("Toplam Kamu Alanı (Kesinti + Yol)", dop["toplam_kamu_kesinti_m2"], round(dop["toplam_kamu_kesinti_m2"]/10000.0, 2), dop["dop_orani"], "Donatılar + Hesaplanan Yol"),
                    ("Kamu / Özel Mülkiyet Oranı", 0.0, 0.0, dop["kamu_ozel_orani"], "Kamu Kesintisi / Özel Tahsis Oranı"),
                    (dop_satir, 0.0, 0.0, dop["dop_orani"], dop["dop_uygunluk"])
                ]
                f_m2 = dop.get("fonksiyonsuz_alan_m2") or 0.0
                if f_m2 > 0:  # DOP Dışı satırının altında: esas alandan düşülen ikinci kalem
                    rows_dop.insert(4, ("Fonksiyonsuz Adalar (Hesap Dışı)", f_m2, round(f_m2/10000.0, 2),
                                        round(f_m2/max(1, p_m2)*100.0, 2), "Fonksiyon verilmedi; DOP esas alanından düşüldü"))
                # Çizilmiş platformun parçaları (taşıt yolu, refüj, kaldırım) yol satırının altında
                rows_dop[3:3] = yol_kirilim_satirlari(dop, dop.get("nufus_ust") or 0)
                elenen = summary.get("elenen_ada", {})
                elenen_toplam = sum(elenen.get(k, 0) for k in ("bos_geometri", "sifir_alan", "sinir_disi", "fonksiyonu_bos"))
                if elenen_toplam or elenen.get("fonksiyonu_bos"):
                    rows_dop.append((
                        "Hesaba Katılmayan / Eksik Veri Ada Sayısı", 0.0, 0.0, float(elenen_toplam),
                        f"Boş geometri={elenen.get('bos_geometri', 0)}, sıfır alan={elenen.get('sifir_alan', 0)}, "
                        f"sınır dışı={elenen.get('sinir_disi', 0)}, fonksiyonu NULL={elenen.get('fonksiyonu_bos', 0)}"
                    ))
                if dop.get("ortalama_yol_genisligi_m"):
                    rows_dop.insert(3, ("Ortalama Fiili Yol Genişliği (m)", 0.0, 0.0, dop["ortalama_yol_genisligi_m"], f"{dop['yol_agi_uzunlugu_km']} km Yol Ağı / Yol Alanı"))
                for p, m2, ha, pct, desc in rows_dop:
                    df = QgsFeature(dop_fields)
                    df.setAttributes([p, m2, ha, pct, desc])
                    sink_dop.addFeature(df, QgsFeatureSink.Flag.FastInsert)

        # 3. Kent Karakter Tablosu
        kk_fields = QgsFields()
        kk_fields.append(QgsField('nip_fonksiyon', FIELD_STRING))
        kk_fields.append(QgsField('toplam_m2', FIELD_DOUBLE))
        kk_fields.append(QgsField('alt_nufus_m2_kisi', FIELD_DOUBLE))
        kk_fields.append(QgsField('ust_nufus_m2_kisi', FIELD_DOUBLE))
        kk_fields.append(QgsField('proj_nufus_m2_kisi', FIELD_DOUBLE))

        dest_kk_id = None
        if self.OUTPUT_KENT_KARAKTER in parameters and parameters[self.OUTPUT_KENT_KARAKTER] is not None:
            (sink_kk, dest_kk_id) = self.parameterAsSink(
                parameters, self.OUTPUT_KENT_KARAKTER, context, kk_fields, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            if sink_kk:
                for kk in summary["kent_karakter"]:
                    kf = QgsFeature(kk_fields)
                    kf.setAttributes([kk["fonksiyon"], kk["toplam_m2"], kk["alt_nufus_m2_kisi"], kk["ust_nufus_m2_kisi"], kk["proj_nufus_m2_kisi"]])
                    sink_kk.addFeature(kf, QgsFeatureSink.Flag.FastInsert)

        # 4. Detaylı Fonksiyon Dağılım Tablosu
        fd_fields = QgsFields()
        fd_fields.append(QgsField('nip_fonksiyon', FIELD_STRING))
        fd_fields.append(QgsField('dop_durumu', FIELD_STRING))
        fd_fields.append(QgsField('alan_turu', FIELD_STRING))
        fd_fields.append(QgsField('adet', FIELD_INT))
        fd_fields.append(QgsField('alan_m2', FIELD_DOUBLE))
        fd_fields.append(QgsField('alan_ha', FIELD_DOUBLE))
        fd_fields.append(QgsField('kisi_basi_m2', FIELD_DOUBLE))
        fd_fields.append(QgsField('tum_plan_yuzdesi', FIELD_DOUBLE))
        fd_fields.append(QgsField('dop_ici_yuzde', FIELD_DOUBLE))

        dest_fd_id = None
        if self.OUTPUT_FONKSIYON_DAGILIM in parameters and parameters[self.OUTPUT_FONKSIYON_DAGILIM] is not None:
            (sink_fd, dest_fd_id) = self.parameterAsSink(
                parameters, self.OUTPUT_FONKSIYON_DAGILIM, context, fd_fields, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            if sink_fd:
                for fd in summary["fonksiyon_dagilim"]:
                    ff = QgsFeature(fd_fields)
                    ff.setAttributes([
                        fd["fonksiyon"], fd["dop_durumu"], fd["dop_turu"], fd["adet"],
                        fd["alan_m2"], fd["alan_ha"], fd["kisi_basi_m2"], fd["tum_plan_yuzdesi"], fd["dop_ici_yuzde"]
                    ])
                    sink_fd.addFeature(ff, QgsFeatureSink.Flag.FastInsert)

        # 5. MPYY Ek-2 Tablosu
        ek2_fields = QgsFields()
        ek2_fields.append(QgsField('donati_turu', FIELD_STRING))
        ek2_fields.append(QgsField('toplam_m2', FIELD_DOUBLE))
        ek2_fields.append(QgsField('mpyy_standart_m2', FIELD_DOUBLE))
        ek2_fields.append(QgsField('mevcut_m2_alt_nufus', FIELD_DOUBLE))
        ek2_fields.append(QgsField('mevcut_m2_ust_nufus', FIELD_DOUBLE))
        ek2_fields.append(QgsField('mevcut_m2_projeksiyon', FIELD_DOUBLE))
        ek2_fields.append(QgsField('durum_alt_nufus', FIELD_STRING))
        ek2_fields.append(QgsField('durum_ust_nufus', FIELD_STRING))
        ek2_fields.append(QgsField('durum_projeksiyon', FIELD_STRING))

        dest_ek2_id = None
        if self.OUTPUT_EK2 in parameters and parameters[self.OUTPUT_EK2] is not None:
            (sink_ek2, dest_ek2_id) = self.parameterAsSink(
                parameters, self.OUTPUT_EK2, context, ek2_fields, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            if sink_ek2:
                for ek in summary["ek2_rapor"]:
                    ef = QgsFeature(ek2_fields)
                    ef.setAttributes([
                        ek["kategori_adi"], ek["toplam_m2"], ek["standart_m2"],
                        ek["kb_alt"], ek["kb_ust"], ek["kb_proj"],
                        ek["durum_alt"], ek["durum_ust"], ek["durum_proj"]
                    ])
                    sink_ek2.addFeature(ef, QgsFeatureSink.Flag.FastInsert)

        # 6. Kıyaslama Tablosu
        kiyas_fields = QgsFields()
        kiyas_fields.append(QgsField('kapsam', FIELD_STRING))
        kiyas_fields.append(QgsField('kentsel_merkez', FIELD_STRING))
        kiyas_fields.append(QgsField('ilce_geneli', FIELD_STRING))
        kiyas_fields.append(QgsField('kaynak', FIELD_STRING))

        dest_kiyas_id = None
        if self.OUTPUT_KIYAS in parameters and parameters[self.OUTPUT_KIYAS] is not None:
            (sink_kiyas, dest_kiyas_id) = self.parameterAsSink(
                parameters, self.OUTPUT_KIYAS, context, kiyas_fields, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem()
            )
            if sink_kiyas:
                for row in summary["kiyaslama"]:
                    kf = QgsFeature(kiyas_fields)
                    kf.setAttributes([str(row["kapsam"]), str(row["merkez"]), str(row["ilce"]), str(row["kaynak"])])
                    sink_kiyas.addFeature(kf, QgsFeatureSink.Flag.FastInsert)

        return {
            self.OUTPUT_LAYER: dest_layer_id,
            self.OUTPUT_DOP: dest_dop_id,
            self.OUTPUT_KENT_KARAKTER: dest_kk_id,
            self.OUTPUT_FONKSIYON_DAGILIM: dest_fd_id,
            self.OUTPUT_EK2: dest_ek2_id,
            self.OUTPUT_KIYAS: dest_kiyas_id
        }

    def name(self):
        return 'tire_nip_nufus_hesapla'

    def displayName(self):
        return '2. PLN3113 NİP Nüfus, Donatı, Kamu-Özel ve DOP Analizi'

    def group(self):
        return 'PLN3113 NİP ve Kentsel Analiz Araçları'

    def groupId(self):
        return 'pln3113_nip_tools'

    def createInstance(self):
        return NipPopulationAlgorithm()

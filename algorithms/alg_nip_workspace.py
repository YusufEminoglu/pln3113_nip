# -*- coding: utf-8 -*-
"""1/5000 Nazım İmar Planı (NİP) Çizim Veritabanı ve Şablonu Oluşturma Algoritması.

PLN3113 - NİP Analiz Stüdyosu
"""
from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterCrs,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFileDestination,
    QgsProcessingOutputString
)

from ..core.nip_workspace import (
    SCHEMA_BIRLESIK,
    SCHEMA_MPYY_117,
    SCHEMA_YEREL_NIP,
    create_nip_workspace,
    load_nip_layers,
    create_nip_drawing_workspace,
    load_nip_drawing_layers,
    plan_krs,
)

NO_THREADING = (Qgis.ProcessingAlgorithmFlag.NoThreading if hasattr(Qgis, "ProcessingAlgorithmFlag")
                else QgsProcessingAlgorithm.Flag.FlagNoThreading)


class NipWorkspaceAlgorithm(QgsProcessingAlgorithm):
    OUTPUT_GPKG = 'OUTPUT_GPKG'
    SCHEMA_TYPE = 'SCHEMA_TYPE'
    PLAN_SCALE = 'PLAN_SCALE'
    CRS = 'CRS'
    LOAD_LAYERS = 'LOAD_LAYERS'
    RESULT_PATH = 'RESULT_PATH'

    # Sıra kayıtlı modeller için korunur: 0 resmî, 1 yerel; birleşik sonradan eklendi (2).
    SCHEMA_OPTIONS = [
        'Mekânsal Planlar Yapım Yönetmeliği (MPYY 1.1.7 Resmî XSD Şeması - 87 Katman & e-Plan SLD)',
        'PLN3113 Stüdyo Yerel / Klasik NİP Şablonu (MpyyNipDB 1/5000 - Alanlar/Çizgiler/İlişkiler)',
        'Birleşik MPYY 1.1.7 (alan, çizgi, nokta: Plan Çiz bu şemayla çalışır)'
    ]
    SCHEMA_TYPES = (SCHEMA_MPYY_117, SCHEMA_YEREL_NIP, SCHEMA_BIRLESIK)
    SCHEMA_NAMES = ("Resmî MPYY 1.1.7 XSD", "Yerel / Klasik NİP (1/5000)", "Birleşik MPYY 1.1.7")
    SCALE_OPTIONS = ('1/5.000', '1/10.000', '1/25.000')
    SCALE_VALUES = (5000, 10000, 25000)

    def name(self):
        return 'nip_workspace_generator'

    def displayName(self):
        return '1/5000 NİP Çizim Veritabanı ve Şablonu Oluştur (GeoPackage)'

    def group(self):
        return '02. NİP Çizim Veritabanı ve Şablonu'

    def groupId(self):
        return '02_nip_cizim_sablonu'

    def flags(self):
        # Katmanlar projeye yüklenir: ana iş parçacığında çalışır.
        return super().flags() | NO_THREADING

    def shortHelpString(self):
        return (
            "1/5000 Nazım İmar Planı (NİP) çizim veritabanını (GeoPackage) üç farklı şemada üretir:\n\n"
            "1. Resmî MPYY 1.1.7 XSD Şeması:\n"
            "• Çevre, Şehircilik ve İklim Değişikliği Bakanlığı resmî nip.V.1.1.7.xsd standardı\n"
            "• 87 adet plan nesnesi tipi (58 Alan, 23 Çizgi, 6 Nokta)\n"
            "• Bakanlık e-Plan SLD stilleri ve gömülü raster taramalar\n"
            "• Ek-1e Sembol Hiyerarşisi kütüğü (mpyy_detay_katalogu)\n\n"
            "2. PLN3113 Stüdyo Yerel / Klasik NİP Şablonu (MpyyNipDB 1/5000):\n"
            "• alanlar-5000, cizgiler_5000_v2, yollar_ve_adalar_icin_cizgiler, 5000_revizyon_planonama_snr, yolgenisliksembol\n"
            "• fonksiyonlar-5000_tablo ve 1-N ilişkisel form (RelationReference) kurgusu\n"
            "• Hazır QML lejant stilleri ve öznitelik form kuralları\n\n"
            "3. Birleşik MPYY 1.1.7: bütün plan üç katmanda (nip_alan, nip_cizgi, nip_nokta); her nesneye Ek-1e "
            "plan fonksiyonu seçilir. Plan Çiz sayfası bu şemayla çalışır; e-Plan teslimi için 'Birleşik NİP'i "
            "Resmî MPYY 1.1.7'ye Aktar' kullanılır.\n\n"
            "Koordinat sistemi metre birimli olmalıdır (varsayılan EPSG:5253, TUREF / TM27); coğrafi KRS "
            "(derece) reddedilir. Özel (kullanıcı tanımlı) KRS tanımıyla yazılır."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.OUTPUT_GPKG,
                'Oluşturulacak NİP GeoPackage Veritabanı Dosyası (*.gpkg)',
                fileFilter='GeoPackage (*.gpkg)'
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.SCHEMA_TYPE,
                'NİP Veritabanı Şablon Türü',
                options=self.SCHEMA_OPTIONS,
                defaultValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.PLAN_SCALE,
                'Plan Ölçeği',
                options=list(self.SCALE_OPTIONS),
                defaultValue=0,
                optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterCrs(
                self.CRS,
                'Koordinat Referans Sistemi (KRS)',
                defaultValue='EPSG:5253'
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_LAYERS,
                'Oluşturulan Katmanları ve Stilleri QGIS Projesine Otomatik Yükle',
                defaultValue=True
            )
        )
        self.addOutput(
            QgsProcessingOutputString(
                self.RESULT_PATH,
                'Oluşturulan GeoPackage Yolu'
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        output_file = self.parameterAsFileOutput(parameters, self.OUTPUT_GPKG, context)
        schema_idx = self.parameterAsEnum(parameters, self.SCHEMA_TYPE, context)
        scale_idx = self.parameterAsEnum(parameters, self.PLAN_SCALE, context)
        crs = self.parameterAsCrs(parameters, self.CRS, context)
        load_layers = self.parameterAsBool(parameters, self.LOAD_LAYERS, context)

        if not output_file:
            raise QgsProcessingException("Çıktı GeoPackage dosyasının yolunu verin.")

        try:
            crs = plan_krs(crs if crs and crs.isValid() else None)  # boşsa EPSG:5253; coğrafi KRS reddedilir
        except ValueError as e:
            raise QgsProcessingException(str(e)) from e

        schema_idx = schema_idx if 0 <= schema_idx < len(self.SCHEMA_TYPES) else 0
        schema_type = self.SCHEMA_TYPES[schema_idx]
        schema_name = self.SCHEMA_NAMES[schema_idx]
        scale_idx = scale_idx if 0 <= scale_idx < len(self.SCALE_VALUES) else 0
        olcek = 5000 if schema_type == SCHEMA_YEREL_NIP else self.SCALE_VALUES[scale_idx]

        feedback.pushInfo(f"NİP Çizim Veritabanı üretiliyor: {output_file}")
        feedback.pushInfo(f"Şablon Türü: {schema_name} | Ölçek: 1/{olcek} | KRS: {crs.authid() or crs.description()}...")

        try:
            created_path = create_nip_workspace(output_file, crs=crs, schema_type=schema_type, olcek=olcek)
        except (ValueError, FileExistsError) as e:  # coğrafi KRS, var olan dosya: ileti olduğu gibi
            raise QgsProcessingException(str(e)) from e
        except (RuntimeError, OSError) as e:
            raise QgsProcessingException(f"Veritabanı oluşturulamadı: {e}") from e
        feedback.pushInfo("Veritabanı, lookup tabloları ve stiller yazıldı.")

        if load_layers and context.project():
            feedback.pushInfo("Katmanlar ve nitelik ilişkileri QGIS projesine yükleniyor...")
            load_nip_layers(created_path, project=context.project(), schema_type=schema_type, olcek=olcek)

        return {
            self.RESULT_PATH: created_path
        }

    def createInstance(self):
        return NipWorkspaceAlgorithm()

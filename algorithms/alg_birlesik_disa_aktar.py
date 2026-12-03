# -*- coding: utf-8 -*-
"""Birleşik (alan, çizgi, nokta) NİP'i resmî MPYY 1.1.7 tablolarına dağıtır (e-Plan teslimi)."""
from __future__ import annotations

import os

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)

from ..core.nip_birlesik import SINIFLAR, TUR, tur_kaydi
from ..core.nip_workspace import SCHEMA_BIRLESIK, caption, create_mpyy_117_workspace, detect_nip_schema


def _stilsiz(uri):
    options = QgsVectorLayer.LayerOptions(QgsProject.instance().transformContext())
    options.loadDefaultStyle = False
    return QgsVectorLayer(uri, "k", "ogr", options)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() == ""


def ayni_dosya(a: str, b: str) -> bool:
    """İki yol aynı dosya mı. Windows'ta büyük-küçük harf ve ayraç farkı (C:/x/Plan.gpkg ile
    c:\\X\\plan.gpkg) aynı dosyadır; ikisi de varsa işletim sistemine de sorulur."""
    if not a or not b:
        return False
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    if os.path.exists(a) and os.path.exists(b):
        try:
            return os.path.samefile(a, b)
        except OSError:
            return False
    return False


def dosyadan_katmanlar(proje, yol: str) -> list:
    """Projede kaynağı verilen dosya olan katmanlar."""
    if proje is None or not yol:
        return []
    return [k for k in proje.mapLayers().values() if ayni_dosya(k.source().split("|")[0], yol)]


def kaydedilmemis_metni(katmanlar) -> str:
    """Kaynak veritabanında kaydedilmemiş düzenleme uyarısı (algoritma ve panel aynı metni kullanır)."""
    adlar = ", ".join(k.name() for k in katmanlar[:6]) + (" …" if len(katmanlar) > 6 else "")
    return f"Kaydedilmemiş düzenleme var: {adlar}; aktarım diskteki kaydı kullanır."


class BirlesikDisaAktarAlgorithm(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"

    def name(self):
        return "nip_birlesik_disa_aktar"

    def displayName(self):
        return "Birleşik NİP'i Resmî MPYY 1.1.7'ye Aktar (e-Plan)"

    def group(self):
        return "02. NİP Çizim Veritabanı ve Şablonu"

    def groupId(self):
        return "02_nip_cizim_sablonu"

    def createInstance(self):
        return BirlesikDisaAktarAlgorithm()

    def shortHelpString(self):
        return (
            "Birleşik şemada (nip_alan, nip_cizgi, nip_nokta) çizilen planı Bakanlığın MPYY 1.1.7 "
            "XSD şemasındaki tablolara dağıtır: her nesne mpyy_tur alanındaki tabloya gider, "
            "yalnız o tablonun XSD alanları taşınır. Plan fonksiyonu, Kontrol ve Yolorta enkesit "
            "alanları (şerit, refüj, kaldırım) atılır. Tek parçalı XSD tiplerinde (Yolorta, "
            "AdaKenari gibi çizgiler) çok parçalı geometri parçalara ayrılır.\n\n"
            "Türü belirsiz nesneler aktarılmaz ve sayısı bildirilir; zorunlu alanı boş nesneler "
            "aktarılır ama uyarı verilir. Önce düzenlemeleri kaydedin."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFile(self.INPUT, "Birleşik NİP GeoPackage", extension="gpkg"))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.OUTPUT, "Resmî MPYY 1.1.7 GeoPackage", "GeoPackage (*.gpkg)"))
        self.addOutput(QgsProcessingOutputNumber("AKTARILAN", "Aktarılan nesne"))
        self.addOutput(QgsProcessingOutputNumber("ATLANAN", "Türü belirsiz, aktarılmayan nesne"))

    @staticmethod
    def _hedef(hedef: str) -> str:
        return hedef if hedef.lower().endswith(".gpkg") else hedef + ".gpkg"

    def prepareAlgorithm(self, parameters, context, feedback):
        # Ana iş parçacığında: projedeki katmanlar burada okunur (işlem arka planda koşabilir).
        kaynak = self.parameterAsFile(parameters, self.INPUT, context)
        hedef = self._hedef(self.parameterAsFileOutput(parameters, self.OUTPUT, context))
        proje = context.project() or QgsProject.instance()
        if ayni_dosya(hedef, kaynak):
            raise QgsProcessingException("Çıktı girdiyle aynı dosya olamaz.")
        acik = dosyadan_katmanlar(proje, hedef)
        if acik:
            raise QgsProcessingException(
                f"Çıktı dosyası projede açık ({', '.join(k.name() for k in acik[:4])}"
                f"{' …' if len(acik) > 4 else ''}); başka bir ad seçin ya da bu katmanları projeden kaldırın.")
        degisen = [k for k in dosyadan_katmanlar(proje, kaynak) if isinstance(k, QgsVectorLayer) and k.isModified()]
        if degisen and feedback is not None:
            feedback.pushWarning(kaydedilmemis_metni(degisen))
        return True

    def processAlgorithm(self, parameters, context, feedback):
        kaynak = self.parameterAsFile(parameters, self.INPUT, context)
        hedef = self._hedef(self.parameterAsFileOutput(parameters, self.OUTPUT, context))
        if detect_nip_schema(kaynak) != SCHEMA_BIRLESIK:
            raise QgsProcessingException("Girdi birleşik MPYY NİP veritabanı değil (nip_alan / nip_cizgi / nip_nokta yok).")
        if ayni_dosya(hedef, kaynak):
            raise QgsProcessingException("Çıktı girdiyle aynı dosya olamaz.")
        if os.path.exists(hedef):
            try:
                os.remove(hedef)
            except OSError as exc:
                raise QgsProcessingException(
                    f"Var olan çıktı dosyası silinemedi ({exc.strerror}); dosya başka bir programda açık olabilir."
                ) from exc

        from ..core.plan_olcegi import gpkg_olcegi
        katmanlar = {s: _stilsiz(f"{kaynak}|layername={spec['tablo']}") for s, spec in SINIFLAR.items()}
        crs = katmanlar["alan"].crs()
        create_mpyy_117_workspace(hedef, crs=crs, ek_alanlar=False, olcek=gpkg_olcegi(kaynak))

        aktarilan = atlanan = eksik = 0
        sayac = {}
        for sinif, lyr in katmanlar.items():
            if not lyr.isValid():
                continue
            gruplar = {}
            for f in lyr.getFeatures():
                tur = f[TUR]
                if _bos(tur) or tur_kaydi(str(tur)) is None:
                    atlanan += 1
                    continue
                gruplar.setdefault(str(tur), []).append(f)
            kaynak_adlar = {fld.name().lower(): fld.name() for fld in lyr.fields()}
            for tur, nesneler in gruplar.items():
                if feedback.isCanceled():
                    return {}
                tablo = _stilsiz(f"{hedef}|layername={tur}")
                if not tablo.isValid():
                    feedback.pushWarning(f"{tur} tablosu resmî şemada bulunamadı; {len(nesneler)} nesne atlandı.")
                    atlanan += len(nesneler)
                    continue
                ft = tur_kaydi(tur)
                zorunlu = [x["name"] for x in ft["fields"] if x.get("required") and x["name"] != "symbolizer"]
                cok = QgsWkbTypes.isMultiType(tablo.wkbType())
                yeni = []
                for f in nesneler:
                    if any(_bos(f[kaynak_adlar.get(z.lower(), z)]) for z in zorunlu if z.lower() in kaynak_adlar):
                        eksik += 1
                    geom = QgsGeometry(f.geometry())
                    parcalar = [geom] if cok or not geom.isMultipart() else [QgsGeometry(p) for p in geom.asGeometryCollection()]
                    for parca in parcalar:
                        if cok:
                            parca.convertToMultiType()
                        out = QgsFeature(tablo.fields())
                        out.setGeometry(parca)
                        for i, fld in enumerate(tablo.fields()):
                            ad = kaynak_adlar.get(fld.name().lower())
                            if fld.name() == "fid" or ad is None:
                                continue
                            out.setAttribute(i, f[ad])
                        yeni.append(out)
                ok, _ = tablo.dataProvider().addFeatures(yeni)
                if not ok:
                    raise QgsProcessingException(f"{tur} tablosuna yazılamadı: {tablo.dataProvider().lastError()}")
                aktarilan += len(nesneler)
                sayac[caption(tur)] = len(yeni)
        feedback.pushInfo("Aktarılan tablolar: " + ", ".join(f"{k}: {v}" for k, v in sorted(sayac.items())))
        if atlanan:
            feedback.pushWarning(f"Türü belirsiz {atlanan} nesne aktarılmadı (plan fonksiyonu seçilmemiş).")
        if eksik:
            feedback.pushWarning(f"Zorunlu alanı boş {eksik} nesne aktarıldı; e-Plan doğrulaması bunları reddedebilir.")
        return {self.OUTPUT: hedef, "AKTARILAN": aktarilan, "ATLANAN": atlanan}

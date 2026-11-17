# -*- coding: utf-8 -*-
"""Geometri Temizleme ve Çift (Duplike) Poligon Ayıklama Motoru.

PLN3113 - tire_nip

- Onarım: geçersiz poligon makeValid (gerekirse sıfır tampon) ile onarılır ve yalnız poligon
  parçaları tutulur. makeValid dikenli poligonu poligon + çizgi topluluğuna, sıfır alanlı halkayı
  çizgiye çevirir; topluluk poligon katmanına yazılamazdı ve nesne sessizce düşerdi. Poligon
  parçası kalmayan nesne onarılamaz: çıktıya alınmaz, fid'i listelenir.
- Kopya: sınır kutusu, ağırlık merkezi, alan ve çevre (10 cm) aynı olan adaylar GEOS ile
  doğrulanır: isGeosEqual ya da simetrik farkın alanı poligon alanının milyonda birini aşmıyor
  (100 m'lik karede ~0,025 mm kayma). GEOS farkı hesaplayamazsa (ör. iki farklı kendini kesen
  poligon) kopya sayılmaz. Yalnız öznitelikleri de aynı kopya silinir; öznitelikleri farklı kopya
  korunur ve "Çakışan kopya" olarak bildirilir.
"""
from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsProcessingFeedback,
    QgsVectorLayer,
    QgsWkbTypes,
)

#: Kopya doğrulamasında aynı sayılan en büyük simetrik fark, poligon alanına oran olarak: dönüştürülmüş
#: ya da yeniden yazılmış kopyalardaki kayan nokta farkı. 100 m'lik karede 0,01 m² (~0,025 mm kayma).
KOPYA_FARK_ORANI = 1e-6

_POLIGON = QgsWkbTypes.GeometryType.PolygonGeometry


def poligon_parcalari(geom: QgsGeometry) -> QgsGeometry | None:
    """Geometrinin alanı olan poligon parçaları, MultiPolygon olarak; yoksa None."""
    if geom is None or geom.isEmpty():
        return None
    if QgsWkbTypes.geometryType(geom.wkbType()) == _POLIGON and not QgsWkbTypes.isMultiType(geom.wkbType()) \
            and geom.area() > 0:
        out = QgsGeometry(geom)
        out.convertToMultiType()
        return out
    parcalar = [QgsGeometry(p) for p in geom.asGeometryCollection()
                if QgsWkbTypes.geometryType(p.wkbType()) == _POLIGON and not p.isEmpty() and p.area() > 0]
    if not parcalar:
        return None
    out = QgsGeometry.collectGeometry(parcalar)
    out.convertToMultiType()
    return out


def onar(geom: QgsGeometry) -> QgsGeometry | None:
    """Geçersiz poligonu onarır; yalnız poligon parçaları (MultiPolygon). Onarılamazsa None."""
    onarilan = poligon_parcalari(geom.makeValid())
    if onarilan is None:
        onarilan = poligon_parcalari(geom.buffer(0, 5))
    if onarilan is not None and not onarilan.isGeosValid():
        onarilan = poligon_parcalari(onarilan.makeValid())
    return onarilan


def _imza(geom: QgsGeometry) -> str:
    """Sınır kutusu + ağırlık merkezi + alan + çevre, 10 cm: kopya adaylarını bulur (doğrulamaz)."""
    bbox = geom.boundingBox()
    merkez = geom.centroid()
    c = merkez.asPoint() if merkez and not merkez.isEmpty() else None
    cx = round(c.x(), 1) if c else 0.0
    cy = round(c.y(), 1) if c else 0.0
    return (f"{round(bbox.xMinimum(), 1)}_{round(bbox.yMinimum(), 1)}_{round(bbox.xMaximum(), 1)}_"
            f"{round(bbox.yMaximum(), 1)}_{cx}_{cy}_{round(geom.area(), 1)}_{round(geom.length(), 1)}")


def ayni_geometri(a: QgsGeometry, b: QgsGeometry) -> bool:
    """İki poligon aynı mı: GEOS eşitliği (köşe sırası ve başlangıcı önemsiz) ya da simetrik farkın alanı
    poligon alanının milyonda birini aşmıyor. GEOS farkı hesaplayamazsa boş (null) geometri döner, alanı
    -1'dir: o zaman aynı sayılmaz."""
    if a.isGeosEqual(b):
        return True
    olcek = max(a.area(), b.area())
    if olcek <= 0:  # alanı olmayan (bozuk) poligonlar yalnız GEOS eşitliğiyle aynıdır
        return False
    fark = a.symDifference(b)
    if fark is None or fark.isNull():
        return False
    alan = fark.area()
    return 0.0 <= alan <= KOPYA_FARK_ORANI * olcek


def _bos(v) -> bool:
    if isinstance(v, float):
        return v != v  # NaN: iki kopyada da NaN olan öznitelik aynı sayılır
    return v is None or (hasattr(v, "isNull") and not isinstance(v, (str, int, float)) and v.isNull())


def oznitelik_anahtari(feat: QgsFeature, haric) -> tuple:
    """Kopya karşılaştırmasında öznitelikler (birincil anahtar, ör. GeoPackage fid'i, hariç)."""
    return tuple(None if _bos(v) else v for i, v in enumerate(feat.attributes()) if i not in haric)


def cakisan_kopya_metni(a, b) -> str:
    return f"Çakışan kopya: öznitelikler farklı (fid {a}↔{b})"


class _KopyaDizini:
    """Görülen poligonlar: imza -> [(fid, geometri, öznitelik anahtarı)]."""

    def __init__(self):
        self._imzalar = {}

    def denetle(self, fid, geom, anahtar):
        """(aynı öznitelikli kopyanın fid'i ya da None, öznitelikleri farklı kopyaların fid'leri)."""
        imza = _imza(geom)
        farkli = []
        for fid2, geom2, anahtar2 in self._imzalar.get(imza, ()):
            if not ayni_geometri(geom, geom2):
                continue
            if anahtar2 == anahtar:
                return fid2, farkli
            farkli.append(fid2)
        self._imzalar.setdefault(imza, []).append((fid, geom, anahtar))
        return None, farkli


def _onarilamayan_metni(fidler) -> str:
    ornek = ", ".join(str(f) for f in fidler[:10]) + (" …" if len(fidler) > 10 else "")
    return f"Onarılamayan {len(fidler)} poligon çıktıya alınmadı (fid: {ornek}); geometrisi alan içermiyor."


class GeometryCleanerEngine:
    """Poligon katmanlarında geometri geçerliliği ve gelişmiş duplike denetimi yapar."""

    @staticmethod
    def check_validity(source_layer: QgsVectorLayer, feedback: QgsProcessingFeedback = None) -> dict:
        """Katmandaki geometrilerin geçerliliğini ve kopyalarını denetler, hata konumlarını ve türlerini listeler.

        Mükerrer: geometrisi ve öznitelikleri aynı kopya (temizleme siler). Çakışan kopya: geometrisi
        aynı, öznitelikleri farklı (temizleme korur; hangisinin doğru olduğuna kullanıcı karar verir).
        """
        stats = {
            "toplam_girdi": 0,
            "gecersiz_adet": 0,
            "duplike_adet": 0,
            "cakisan_kopya_adet": 0,
            "bos_geometri": 0,
            "gecerli_adet": 0,
            "hatalar": []
        }
        kopyalar = _KopyaDizini()
        haric = set(source_layer.primaryKeyAttributes())

        total = source_layer.featureCount()
        stats["toplam_girdi"] = total

        for idx, feat in enumerate(source_layer.getFeatures()):
            if feedback and feedback.isCanceled():
                break

            fid = feat.id()
            geom = feat.geometry()

            if not geom or geom.isEmpty():
                stats["bos_geometri"] += 1
                stats["hatalar"].append({
                    "fid": fid,
                    "hata_turu": "Boş Geometri",
                    "detay": "Poligon geometrisi boş veya tanımsız",
                    "x": None,
                    "y": None,
                })
                continue

            # 1. Geometri Geçerlilik Kontrolü
            is_valid = geom.isGeosValid()
            c = geom.centroid().asPoint() if geom.centroid() and not geom.centroid().isEmpty() else None
            if not is_valid:
                stats["gecersiz_adet"] += 1
                geom_errors = geom.validateGeometry()

                if geom_errors:
                    for err in geom_errors:
                        what = err.what()
                        what_tr = what
                        if "intersect" in what.lower():
                            what_tr = f"Kendi Kendini Kesen Halka (Self-intersection): {what}"
                        elif "ring" in what.lower():
                            what_tr = f"Halkalama Hatası: {what}"
                        elif "hole" in what.lower():
                            what_tr = f"İç Ada / Delik Hatası: {what}"

                        x = err.where().x() if err.hasWhere() else None
                        y = err.where().y() if err.hasWhere() else None
                        stats["hatalar"].append({
                            "fid": fid,
                            "hata_turu": "Geçersiz Geometri",
                            "detay": what_tr,
                            "x": x,
                            "y": y,
                        })
                else:
                    stats["hatalar"].append({
                        "fid": fid,
                        "hata_turu": "Geçersiz Geometri",
                        "detay": "Geometrik topoloji kuralı ihlali (isGeosValid=False)",
                        "x": c.x() if c else None,
                        "y": c.y() if c else None,
                    })

            # 2. Kopya denetimi: aday imzayla bulunur, GEOS ile doğrulanır
            kopya, farkli = kopyalar.denetle(fid, geom, oznitelik_anahtari(feat, haric))
            if kopya is not None:
                stats["duplike_adet"] += 1
                stats["hatalar"].append({
                    "fid": fid,
                    "hata_turu": "Mükerrer (Duplike) Poligon",
                    "detay": f"fid {kopya} ile geometrisi ve öznitelikleri aynı (Alan: {geom.area():,.1f} m²)",
                    "x": c.x() if c else None,
                    "y": c.y() if c else None,
                })
            elif farkli:
                stats["cakisan_kopya_adet"] += 1
                stats["hatalar"].append({
                    "fid": fid,
                    "hata_turu": "Çakışan Kopya",
                    "detay": cakisan_kopya_metni(farkli[0], fid),
                    "x": c.x() if c else None,
                    "y": c.y() if c else None,
                })

            if is_valid and kopya is None:
                stats["gecerli_adet"] += 1

            if feedback and idx % 250 == 0:
                feedback.setProgress(int((idx / max(1, total)) * 100))

        return stats

    @staticmethod
    def clean_layer(source_layer: QgsVectorLayer, feedback: QgsProcessingFeedback = None) -> tuple[list[QgsFeature], dict]:
        """Katmanı tarar, bozuk geometrileri onarır, çift/mükerrer poligonları eler.

        Çıktı geometrileri MultiPolygon'dur. stats: toplam_girdi, gecersiz_onarilan, duplike_elenen,
        temiz_cikan (= çıktı nesne sayısı), bos_geometri, duplike_orani, onarilamayan (fid listesi),
        cakisan_kopyalar ([(fid, fid)]) ve uyarilar (metinler).
        """
        stats = {
            "toplam_girdi": 0,
            "gecersiz_onarilan": 0,
            "duplike_elenen": 0,
            "temiz_cikan": 0,
            "bos_geometri": 0,
            "duplike_orani": 0.0,
            "onarilamayan": [],
            "cakisan_kopyalar": [],
            "uyarilar": [],
        }

        kopyalar = _KopyaDizini()
        haric = set(source_layer.primaryKeyAttributes())
        cleaned_features = []

        total = source_layer.featureCount()
        stats["toplam_girdi"] = total

        for idx, feat in enumerate(source_layer.getFeatures()):
            if feedback and feedback.isCanceled():
                break
            if feedback and idx % 250 == 0:
                feedback.setProgress(int((idx / max(1, total)) * 100))

            geom = feat.geometry()
            if not geom or geom.isEmpty():
                stats["bos_geometri"] += 1
                continue

            # 1. Geometri geçerlilik kontrolü ve onarım: yalnız poligon parçaları tutulur
            if geom.isGeosValid():
                temiz = poligon_parcalari(geom)
            else:
                temiz = onar(geom)
                if temiz is not None:
                    stats["gecersiz_onarilan"] += 1
            if temiz is None:
                stats["onarilamayan"].append(feat.id())
                continue

            # 2. Kopya: geometrisi ve öznitelikleri aynı olan silinir, öznitelikleri farklı olan kalır
            kopya, farkli = kopyalar.denetle(feat.id(), temiz, oznitelik_anahtari(feat, haric))
            if kopya is not None:
                stats["duplike_elenen"] += 1
                continue
            for diger in farkli:
                stats["cakisan_kopyalar"].append((diger, feat.id()))

            clean_feat = QgsFeature(feat)
            clean_feat.setGeometry(temiz)
            cleaned_features.append(clean_feat)

        stats["temiz_cikan"] = len(cleaned_features)
        total_valid = max(1, stats["toplam_girdi"])
        stats["duplike_orani"] = round((stats["duplike_elenen"] / total_valid) * 100.0, 1)
        if stats["onarilamayan"]:
            stats["uyarilar"].append(_onarilamayan_metni(stats["onarilamayan"]))
        stats["uyarilar"] += [cakisan_kopya_metni(a, b) for a, b in stats["cakisan_kopyalar"]]

        return cleaned_features, stats

# -*- coding: utf-8 -*-
"""PlanX algoritmaları için ortak temel sınıf ve geometri/graf yardımcıları.

PLN3113 NİP Analiz Stüdyosu - PlanX Motoru Tabanı
"""
from __future__ import annotations

import math
import os
import numpy as np

from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor, QIcon
from qgis.core import (
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsDistanceArea,
    QgsPointXY,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsGraduatedSymbolRenderer,
    QgsRendererRange,
    QgsSymbol,
    QgsWkbTypes,
)

from ..compat import FIELD_DOUBLE, FIELD_INT, FIELD_LONG, FIELD_STRING
from . import baglanti, graphs

# Alan türleri compat'tan: 3.38+ QMetaType, öncesi QVariant (QgsField'ın QVariant kurucusu
# 3.38'den beri kullanımdan kalkmıştır).
DOUBLE = FIELD_DOUBLE
INT = FIELD_INT
LONG = FIELD_LONG
STRING = FIELD_STRING

GROUP_NETWORK = "05. Ulaşım ve Network Analizleri"
GROUP_STANDARDS = "04. NİP Nüfus, Donatı ve DOP Analizi"
GROUP_REPORT = "06. Plan Raporlama ve Senaryo Analizleri"

#: İptal edilen her koşunun mesajı (PlanX 4.23.0 "Cancel means cancel"):
#: iptal edilen bir koşu hata verir ve hiçbir çıktı yazmaz.
CANCELLED_MESSAGE = ("Kullanıcı tarafından iptal edildi - işlem bitmeden durdu, "
                     "bu nedenle sonuç üretilmedi.")

#: Space syntax yarıçaplarında "global" anlamına gelen ifadeler.
GLOBAL_TOKENS = ("n", "rn", "global", "inf")

#: PlanX "Ağı hazırla" aracının yazdığı hazır ağ sütunları (standart adlar; ``cost_fwd_2`` gibi
#: numaralı kopyalar da tanınır).
HAZIR_SUTUNLAR = ("cost_fwd", "cost_rev", "dir_code", "node_from", "node_to", "length_m")

#: Bu mesafeden (yer metresi) uzak nokta yol ağına bağlanmaz, ağ dışı sayılır (v1.15, B1.2).
BAGLANMA_SINIRI_M = 150.0
INF_DIST = float("inf")


def ag_disi_uyarisi(sayisi, ad, limit_m=None) -> str:
    """"4 donatı yol ağına 150 m'den uzak; ağ dışı sayıldı." biçiminde uyarı."""
    from ..arayuz import sayi
    limit = BAGLANMA_SINIRI_M if limit_m is None else limit_m
    return f"{sayi(sayisi)} {ad} yol ağına {sayi(limit)} m'den uzak; ağ dışı sayıldı."


def _kat_metni(oran: float) -> str:
    """"~18 katı" gibi yuvarlak oran: 10 ve üstü tam sayı, 1-10 bir, altı iki basamak."""
    from ..arayuz import sayi
    if oran >= 10.0:
        return sayi(oran, 0)
    return sayi(oran, 1) if oran >= 1.0 else sayi(oran, 2)


def hazir_sutunlari_denetle(lengths, costs=None, length_m=None, node_from=None, node_to=None,
                            starts=None, ends=None, tolerance=0.5):
    """Hazır ağ sütunlarının geometriyle tutarlılığı (v1.15, öğrenci vakası).

    PlanX "Ağı hazırla" sütunları yazdığı andaki geometriye aittir: ``length_m`` parçanın
    uzunluğu, ``node_from``/``node_to`` uç noktalarının düğüm numaraları, ``cost_fwd`` uzunluk ya da
    seçilen maliyet sütunu (dakika gibi; bölünen sokağın parçalarına aynı değer kopyalanır). Yollar
    sonradan bölünür ya da düzenlenirse sütunlar eskir: öğrencinin verisinde 30.433 parçanın hepsi
    aynı maliyeti (175,36) ve aynı düğüm çiftini (0, 1) taşıyordu, maliyet uzunluğun ~18 katıydı.

    Eskime geometriye bağlı iki denetimle anlaşılır (maliyet biriminden bağımsız, taze süre
    maliyeti eskimiş sayılmaz):
    - ``length_m`` geometri uzunluğundan %1'den çok farklı;
    - aynı düğüm numarası ``tolerance`` katman biriminden uzak iki uç noktasında.
    Maliyet yalnız metre gibiyse (parçaların en az %90'ında ``length_m``ye ya da geometri uzunluğuna
    eşit) denetlenir: geometri uzunluğundan farklı maliyet eskimiştir ve uyarı oranı söyler.

    Döndürür: {"eskimis": bool, "geometri": bool (length_m ya da düğüm denetimi tuttu; aynı
    hazırlığın dir_code'u da eskimiştir), "parca": tutarsız parça sayısı, "oran": metre gibi
    maliyette tutarsız parçaların maliyet/uzunluk ortancası (yoksa None), "neden": "maliyet" |
    "uzunluk" | "dugum"}.
    """
    lengths = np.asarray(lengths, dtype=np.float64)
    n = len(lengths)
    bad_geo = np.zeros(n, dtype=bool)
    neden = None
    lm = None
    if length_m is not None:
        lm = np.asarray(length_m, dtype=np.float64)
        with np.errstate(invalid="ignore"):
            fark = np.isfinite(lm) & (np.abs(lm - lengths) > np.maximum(0.01 * lengths, 0.01))
        if fark.any():
            bad_geo |= fark
            neden = "uzunluk"
    if node_from is not None and node_to is not None and starts is not None and ends is not None:
        ids = np.concatenate([np.asarray(node_from, dtype=object), np.asarray(node_to, dtype=object)])
        xy = np.concatenate([np.asarray(starts, dtype=np.float64), np.asarray(ends, dtype=np.float64)])
        gecerli = np.array([v is not None for v in ids])
        if gecerli.any():
            ids_g = np.asarray([int(v) if v is not None else -1 for v in ids])
            secili = np.nonzero(gecerli)[0]
            _u, ilk, ters = np.unique(ids_g[secili], return_index=True, return_inverse=True)
            ref = xy[secili][ilk][ters]
            uzak = np.hypot(*(xy[secili] - ref).T) > tolerance
            if uzak.any():
                parca = np.zeros(2 * n, dtype=bool)
                parca[secili[uzak]] = True
                bad_geo |= parca[:n] | parca[n:]
                neden = neden or "dugum"
    bad = bad_geo.copy()
    oran = None
    if costs is not None and n:
        c = np.asarray(costs, dtype=np.float64)
        with np.errstate(invalid="ignore"):
            tol = np.maximum(0.01 * lengths, 0.01)
            uzunluk_gibi = np.isfinite(c) & (np.abs(c - lengths) <= tol)
            if lm is not None:
                uzunluk_gibi |= np.isfinite(c) & np.isfinite(lm) & (np.abs(c - lm) <= np.maximum(0.01 * np.abs(lm), 0.01))
        if uzunluk_gibi.mean() >= 0.9:  # metre birimli maliyet: geometriden farklı olan eskimiş
            with np.errstate(invalid="ignore"):
                fark = np.isfinite(c) & (np.abs(c - lengths) > tol)
            if fark.any():
                bad |= fark
                neden = neden or "maliyet"
                gec = fark & (lengths > 0)
                oran = float(np.median(c[gec] / lengths[gec])) if gec.any() else None
    sayi_bad = int(bad.sum())
    return {"eskimis": sayi_bad > 0, "geometri": bool(bad_geo.any()), "parca": sayi_bad, "oran": oran,
            "neden": neden}


def hazir_sutun_uyarisi(rapor, secilen=None, yon_dusuruldu=False) -> str:
    """Eskimiş hazır sütunların Türkçe uyarısı (``hazir_sutunlari_denetle`` raporundan).

    "Hazır ağ sütunları geometriyle uyuşmuyor: 30.433 parçada maliyet uzunluğun ~18 katı.
    Sütunlar eskimiş; analiz uzunlukla yapıldı." ``secilen``: öğrencinin açıkça seçtiği maliyet
    sütunu (o zaman sütun kullanılır, uyarı bunu söyler). ``yon_dusuruldu``: aynı eski hazırlığın
    tek yön sütunu (dir_code) da kullanılmadı.
    """
    from ..arayuz import sayi
    n = sayi(rapor["parca"])
    oran = rapor.get("oran")
    if oran is not None and abs(oran - 1.0) > 0.01:
        ayrinti = f"{n} parçada maliyet uzunluğun ~{_kat_metni(oran)} katı"
    elif rapor.get("neden") == "uzunluk":
        ayrinti = f"{n} parçada length_m geometri uzunluğundan farklı"
    elif rapor.get("neden") == "maliyet":
        ayrinti = f"{n} parçada metre birimli maliyet geometri uzunluğundan farklı"
    else:
        ayrinti = f"{n} parçada düğüm numaraları (node_from/node_to) uç noktalarıyla uyuşmuyor"
    if secilen:
        sonuc = (f"Sütunlar eskimiş; seçilen '{secilen}' maliyet sütunu yine de kullanıldı. "
                 "Uzunlukla çalışmak için maliyet alanını boş bırakın.")
    else:
        sonuc = "Sütunlar eskimiş; analiz uzunlukla yapıldı."
    if yon_dusuruldu:
        sonuc += (" Aynı eski hazırlığın tek yön sütunu (dir_code) da kullanılmadı; yollar iki yönlü "
                  "sayıldı.")
    return f"Hazır ağ sütunları geometriyle uyuşmuyor: {ayrinti}. {sonuc}"


def check_cancel(feedback):
    """``feedback`` iptal edildiyse standart iptal hatasını fırlatır."""
    if feedback is not None and feedback.isCanceled():
        raise QgsProcessingException(CANCELLED_MESSAGE)


def progress_callback(feedback, start=0.0, span=100.0, interval=0.1):
    """Motorun ilerleme kesrini (0-1) ``feedback.setProgress``e çevirir, en çok ``interval`` s'de bir.

    QgsFeedback ilerleme sinyalini ancak değer binde bir değişince yayar. Tek kökeni saniyeler
    süren hesaplarda (30.000 parçada global yarıçap) sinyal saniyelerce gelmez; panel
    (core.arayuz.islem_calistir) o arada çizilmez ve İptal düğmesi yanıt vermez. Değer son
    bildirimle aynı binde kalırsa binde bir kaydırılarak bildirilir: sinyal yayılır, yüzde göstergesi
    değişmez.
    """
    import time
    son = {"deger": None, "zaman": 0.0}

    def bildir(kesir):
        if feedback is None:
            return
        simdi = time.monotonic()
        if son["deger"] is not None and simdi - son["zaman"] < interval:
            return
        deger = start + span * min(1.0, max(0.0, float(kesir)))
        if son["deger"] is not None and int(deger * 10) == int(son["deger"] * 10):
            deger = deger + 0.1 if deger + 0.1 <= 100.0 else deger - 0.1
        feedback.setProgress(deger)
        son["deger"], son["zaman"] = deger, simdi

    return bildir


def parse_number_list(text, label, example, allow_global=False, unit_suffixes=()):
    """``"400, 800; n"`` gibi bir metni yazıldığı sırayla sayılara çevirir.

    PlanX 4.23.0 ``_inputs.parse_number_list`` karşılığı: "on dakika" ya da
    "abc" gibi bir değer Python izi yerine parametreyi adlandıran düz bir
    Türkçe mesaj verir. ``allow_global`` ``n`` değerini ``None`` olarak kabul
    eder; ``unit_suffixes`` ("m",) ile "400m" 400 olarak okunur. Değerler
    sıfırdan büyük ve sonlu olmalıdır.
    """
    values = []
    raw = str(text if text is not None else "")
    for token in raw.replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        low = token.lower()
        if allow_global and low in GLOBAL_TOKENS:
            values.append(None)
            continue
        number_text = low
        for suffix in unit_suffixes:
            if number_text.endswith(suffix):
                number_text = number_text[: -len(suffix)].strip()
                break
        try:
            value = float(number_text)
        except ValueError:
            raise QgsProcessingException(
                f"{label}: '{token}' bir sayı değil. Virgülle ayrılmış düz sayılar "
                f"yazın, örn: {example}.") from None
        if not math.isfinite(value) or value <= 0:
            raise QgsProcessingException(
                f"{label}: '{token}' sıfırdan büyük, sonlu bir sayı olmalıdır, örn: {example}.")
        values.append(value)
    if not values:
        raise QgsProcessingException(
            f"{label}: değer girilmedi. Virgülle ayrılmış sayılar yazın, örn: {example}.")
    return values


def layer_units_per_metre(crs, extent, transform_context=None):
    """Katman CRS'inde bir yer metresinin kaç koordinat birimi ettiği.

    PlanX 4.23.0 ``_units.GroundUnits.scale`` karşılığı. Yarıçaplar ve
    uzunlukla yönlendirilen hizmet alanı eşikleri yer metresi olarak girilir;
    graf ise katmanın kendi biriminde ölçer (EPSG:3857'de enlemle büyüyen
    "metre"; feet birimli KRS'ler ``require_projected`` ile zaten reddedilir). Kapsamın ortasından geçen bir
    referans doğrunun düzlem uzunluğu elipsoid üzerindeki uzunluğuna bölünür.
    Metre CRS'lerde elipsoid yuvarlama gürültüsü (|k - 1| < 1e-6) 1'e
    yuvarlanır: o gürültü bir eşiği tam eşikte ulaşılan düğümlerin hemen
    ötesine iter ve sıfır uzunluklu parçalar üretir. Coğrafi CRS reddedilir.
    """
    if crs is None or not crs.isValid():
        raise QgsProcessingException(
            "Katmanın koordinat sistemi geçerli değil; uzunluklar yer metresine çevrilemez.")
    if crs.isGeographic():
        raise QgsProcessingException(
            f"Katman coğrafi koordinat sistemi ({crs.authid()}) kullanıyor; derece "
            "cinsinden mesafe anlamsızdır. Katmanı projeksiyonlu bir sisteme "
            "(örn: EPSG:5253 TUREF / TM27) dönüştürün.")
    if (extent is None or extent.isNull()
            or not all(math.isfinite(v) for v in (
                extent.xMinimum(), extent.yMinimum(),
                extent.xMaximum(), extent.yMaximum()))
            or extent.xMaximum() < extent.xMinimum()
            or extent.yMaximum() < extent.yMinimum()):
        raise QgsProcessingException(
            "Katmanın kapsamı yok; koordinat birimleri yer metresine çevrilemez.")
    area = QgsDistanceArea()
    area.setSourceCrs(crs, transform_context or QgsCoordinateTransformContext())
    area.setEllipsoid(crs.ellipsoidAcronym() or "WGS84")
    if not area.ellipsoid() or area.ellipsoid() == "NONE":
        raise QgsProcessingException(
            f"Katmanın koordinat sistemi ({crs.authid()}) bir elipsoid tanımlamıyor; "
            "yer uzunlukları hesaplanamaz. Bilinen datumlu bir sisteme dönüştürün.")
    centre = extent.center()
    half = max(extent.width(), 1.0) / 2.0
    reference = QgsGeometry.fromPolylineXY([
        QgsPointXY(centre.x() - half, centre.y()),
        QgsPointXY(centre.x() + half, centre.y()),
    ])
    planar = reference.length()
    ground = float(area.measureLength(reference))
    if planar <= 0.0 or ground <= 0.0 or not math.isfinite(ground):
        raise QgsProcessingException(
            f"Katman koordinat sisteminin ({crs.authid()}) yerel ölçeği ölçülemedi.")
    scale = planar / ground
    return 1.0 if abs(scale - 1.0) < 1e-6 else scale



class PlanXBaseAlgorithm(QgsProcessingAlgorithm):
    """PlanX temelli algoritmalar için ortak temel sınıf."""

    GROUP = "05. Ulaşım ve Network Analizleri"
    GROUP_ID = "05_ulasim_network_analizleri"
    ICON = "icon.png"

    def tr(self, text: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, text)

    def group(self) -> str:
        return self.GROUP

    def groupId(self) -> str:
        return self.GROUP_ID

    def icon(self) -> QIcon:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        icon_path = os.path.join(base_dir, "icons", self.ICON)
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        icon_path = os.path.join(base_dir, "icons", "icon.png")
        return QIcon(icon_path) if os.path.exists(icon_path) else super().icon()

    @staticmethod
    def require_projected(source, name: str):
        crs = source.sourceCrs()
        if crs.isValid() and crs.isGeographic():
            raise QgsProcessingException(
                f"'{name}' coğrafi koordinat sistemi ({crs.authid()}) kullanıyor. "
                "PlanX ağ ve merkezilik analizleri metrik koordinatlar gerektirir. "
                "Lütfen katmanı projeksiyonlu bir koordinat sistemine (örn: EPSG:5253 TUREF / TM27) dönüştürün."
            )
        # Birimi metre olmayan projeksiyonlu KRS (ör. ABD ayağı) de reddedilir:
        # mesafe, alan ve yarıçap çıktıları metre olarak raporlanır. NIP-FIX'in
        # nüfus aracındaki kuralla aynı yardımcı (core.nip_calculator).
        from ..nip_calculator import metre_birimli_mi
        if crs.isValid() and not metre_birimli_mi(crs):
            raise QgsProcessingException(
                f"'{name}' harita birimi metre olmayan bir koordinat sistemi ({crs.authid()}) "
                "kullanıyor (ör. feet). Ağ analizleri metre birimli projeksiyonlu bir sistem "
                "gerektirir. Lütfen katmanı metre birimli bir sisteme (örn: EPSG:5253 TUREF / TM27) "
                "dönüştürün."
            )

    @staticmethod
    def source_polylines(source, feedback=None, min_length: float = 1e-6,
                         target_crs=None, transform_context=None):
        """Çizgi katmanını tek parçalı (k, 2) koordinat dizilerine ayırır."""
        xform = None
        if target_crs is not None and source.sourceCrs() != target_crs:
            xform = QgsCoordinateTransform(source.sourceCrs(), target_crs, transform_context)
        polylines, features = [], []
        for f in source.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if xform is not None:
                g.transform(xform)
            parts = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            for part in parts:
                if len(part) < 2:
                    continue
                arr = np.asarray([(p.x(), p.y()) for p in part], dtype=np.float64)
                seg = np.diff(arr, axis=0)
                if float(np.hypot(seg[:, 0], seg[:, 1]).sum()) <= min_length:
                    continue
                polylines.append(arr)
                features.append(f)
        if not polylines:
            raise QgsProcessingException("Yol katmanında geçerli çizgi geometrisi bulunamadı.")
        return polylines, features

    @classmethod
    def network_graph(cls, source, cost_field="", feedback=None,
                      min_length: float = 1e-6, use_prepared_costs=True, node_crossings=True,
                      use_directions=True):
        """Yol katmanından Primal NodeGraph oluşturur.

        ``cost_field``: açıkça seçilen maliyet sütunu. ``use_prepared_costs=False`` (metreyle
        çalışan araçlar: 2SFCA, izokron, OD, merkezilik) hazır ``cost_fwd``/``cost_rev``
        sütunlarını kendiliğinden kullanmaz; maliyet sütunu seçilmedikçe uzunlukla yönlendirilir.
        Hazır sütunlar varsa geometriyle tutarlılıkları denetlenir (``hazir_sutunlari_denetle``);
        eskimişlerse ``feedback``e Türkçe uyarı yazılır ve aynı hazırlığın ``dir_code`` sütunu da
        kullanılmaz.

        ``use_directions=False`` (yürüme araçları: 2SFCA, izokron, A/B kapsama) tek yön sütununu
        (dir_code) kullanmaz, her yol iki yönlü yürünür; taşıt ya da genel araçlar (OD, merkezilik) kullanır.
        Eskime yalnız geometriye bağlı denetimlerden (length_m, düğüm numaraları) anlaşılırsa dir_code
        düşürülür ve uyarı bunu söyler; taze süre maliyeti (bölünen sokağın parçalarına kopyalanmış
        dakika) dir_code'u geçersiz kılmaz.

        ``node_crossings`` (v1.15): ortak köşesi olmayan kesişmeler düğümlenir
        (baglanti.node_crossings); bölünen çizginin parçaları maliyetini uzunlukla orantılı, yönünü
        ve özniteliklerini olduğu gibi alır. Döndürülen çizgiler ve nesneler grafın kenarlarıyla
        hizalıdır (bölünmeyen ağda girdinin kendisi).
        """
        polylines, features = cls.source_polylines(source, feedback, min_length)
        graph, _rapor, pieces, owner = cls._network_graph_from(
            source, polylines, features, cost_field, feedback, use_prepared_costs, node_crossings,
            use_directions)
        if owner is not None:
            features = [features[int(o)] for o in owner]
        return graph, pieces, features

    @classmethod
    def _network_graph_from(cls, source, polylines, features, cost_field, feedback,
                            use_prepared_costs, node_crossings=False, use_directions=True):
        """``network_graph`` gövdesi: (graf, hazır sütun raporu, kenar çizgileri, kaynak dizini).

        Kaynak dizini (her kenarın girdi çizgisi) yalnız düğümleme çizgi böldüyse verilir, yoksa
        None."""
        names = {field.name().lower(): field.name() for field in source.fields()}

        def standard_name(field_name):
            base = str(field_name).lower()
            matches = []
            for key, actual in names.items():
                if key == base:
                    matches.append((1, actual))
                elif key.startswith(base + "_") and key[len(base) + 1:].isdigit():
                    matches.append((int(key[len(base) + 1:]), actual))
            return max(matches, default=(0, None))[1]

        attribute_rows = []

        def column(index):
            # Öznitelikler bir kez okunur (30.000 parçada her sütun için yeniden okumak saniyeler sürer).
            if not attribute_rows:
                attribute_rows.extend(feature.attributes() for feature in features)
            return (row[index] for row in attribute_rows)

        def values(field_name, fallback=None, standardized=False, missing=0.0):
            actual = (standard_name(field_name) if standardized
                      else names.get(str(field_name).lower()))
            if not actual:
                return fallback
            index = source.fields().lookupField(actual)
            result = []
            for raw in column(index):
                try:
                    value = missing if raw is None else float(raw)
                except (TypeError, ValueError):
                    value = missing
                result.append(value)
            return result

        def raw_values(field_name):
            actual = standard_name(field_name)
            if not actual:
                return None
            index = source.fields().lookupField(actual)
            out = []
            for raw in column(index):
                try:
                    out.append(None if raw is None else int(raw))
                except (TypeError, ValueError):
                    out.append(None)
            return out

        rapor = None
        directions = values("dir_code", standardized=True) if use_directions else None
        if directions is not None:
            directions = [int(value) if value in (-1.0, 0.0, 1.0) else 0
                          for value in directions]
        hazir = {name: standard_name(name) for name in HAZIR_SUTUNLAR}
        if any(hazir.values()):
            lengths = baglanti.polyline_lengths(polylines)
            prepared = values("cost_fwd", standardized=True, missing=math.nan)
            rapor = hazir_sutunlari_denetle(
                lengths, costs=prepared,
                length_m=values("length_m", standardized=True, missing=math.nan),
                node_from=raw_values("node_from"), node_to=raw_values("node_to"),
                starts=np.asarray([p[0] for p in polylines]),
                ends=np.asarray([p[-1] for p in polylines]))
            if rapor["eskimis"]:
                # Aynı eski hazırlığın tek yön sütunu yalnız geometri denetimi tutarsa düşürülür.
                yon_dusuruldu = bool(rapor["geometri"] and directions is not None and any(directions))
                if feedback is not None:
                    feedback.pushWarning(hazir_sutun_uyarisi(rapor, secilen=cost_field or None,
                                                             yon_dusuruldu=yon_dusuruldu))
            elif (feedback is not None and not cost_field and not use_prepared_costs
                  and prepared is not None):
                prepared = np.asarray(prepared, dtype=np.float64)
                with np.errstate(invalid="ignore"):
                    fark = np.abs(prepared - lengths) > np.maximum(0.01 * lengths, 0.01)
                if np.any(fark & np.isfinite(prepared)):
                    feedback.pushInfo(
                        "Hazır maliyet sütunları (cost_fwd/cost_rev) kullanılmadı; analiz yol "
                        "uzunluğuyla (metre) yapıldı.")
        eskimis = rapor is not None and rapor["eskimis"]
        if directions is not None and rapor is not None and rapor["geometri"]:
            directions = None  # aynı eski hazırlığın tek yön sütunu da geçersiz
        if cost_field:
            costs = values(cost_field, missing=math.nan)
            reverse = costs
            cost_names = (cost_field, cost_field)
        elif use_prepared_costs and not eskimis:
            costs = values("cost_fwd", standardized=True, missing=math.nan)
            reverse = values("cost_rev", standardized=True, missing=math.nan)
            cost_names = (standard_name("cost_fwd"), standard_name("cost_rev"))
            if costs is not None and reverse is None:
                # PlanX 4.23.0: only a forward cost -> the reverse copies it
                # (it used to be the length, so minutes got metres in reverse).
                reverse = costs
                cost_names = (cost_names[0], cost_names[0])
        else:
            costs = reverse = None
        if costs is not None or reverse is not None:
            cls._refuse_unusable_costs(features, costs, reverse, directions, cost_names)
        pieces, owner = polylines, None
        if node_crossings:
            pieces, piece_owner, bolunen = baglanti.node_crossings(polylines)
            if bolunen:
                owner = piece_owner
                if feedback is not None:
                    feedback.pushInfo(
                        f"{bolunen} yol çizgisi ortak köşesi olmayan kesişmelerde bölündü (düğümlendi).")
                oran = baglanti.polyline_lengths(pieces) / np.maximum(
                    baglanti.polyline_lengths(polylines)[owner], 1e-300)
                if costs is not None:
                    costs = np.asarray(costs, dtype=np.float64)[owner] * oran
                if reverse is not None:
                    reverse = np.asarray(reverse, dtype=np.float64)[owner] * oran
                if directions is not None:
                    directions = np.asarray(directions, dtype=np.int8)[owner]
        graph = graphs.build_node_graph(
            pieces, costs=costs, reverse_costs=reverse,
            directions=directions)
        return graph, rapor, pieces, owner

    @staticmethod
    def _refuse_unusable_costs(features, costs, reverse, directions, cost_names):
        """NULL, sayısal olmayan, sıfır ya da negatif maliyetleri reddeder.

        PlanX 4.23.0 "Network costs" düzeltmesi: graf kurucusu böyle bir
        değerin yerine segment uzunluğunu (katman biriminde) koyuyordu; örneğin
        dakika sütununda eksik bir 2 dakikalık bağlantı sessizce 1000
        "dakikalık" oluyordu. Maliyet yalnızca segmentin geçilebildiği yönde
        denetlenir (tek yönlü yolun ters maliyeti gerekmez).
        """
        bad_ids, all_ids = set(), set()
        examples = []
        for i, feature in enumerate(features):
            all_ids.add(feature.id())
            direction = directions[i] if directions is not None else 0
            checks = []
            if costs is not None and direction >= 0:
                checks.append((costs[i], cost_names[0]))
            if reverse is not None and direction <= 0:
                checks.append((reverse[i], cost_names[1]))
            for value, name in checks:
                if not (math.isfinite(value) and value > 0.0):
                    bad_ids.add(feature.id())
                    if len(examples) < 3:
                        examples.append(f"obje {feature.id()} ({name})")
                    break
        if bad_ids:
            names = sorted({name for name in cost_names if name})
            raise QgsProcessingException(
                f"{len(all_ids)} yol objesinin {len(bad_ids)} tanesinde maliyet alanı "
                f"{' / '.join(repr(n) for n in names)} NULL, sayısal değil, sıfır ya da "
                f"negatif (örn: {', '.join(examples)}). Eklenti bu objeler için maliyet "
                "tahmin etmez - yerine segment uzunluğunu koymak harita birimlerini "
                "maliyete karıştırır. Değerleri doldurun (Alan Hesaplayıcı) ya da "
                "uzunlukla yönlendirmek için maliyet alanını boş bırakın.")

    @staticmethod
    def source_access_points(source, target_crs, transform_context, step=None):
        """Her nesnenin ağa bağlanacak noktaları (v1.15, B1.2).

        Nokta: kendisi; çizgi: pointOnSurface; poligon: sınır noktaları (core.erisim.sinir_noktalari:
        köşeler ve ``step`` katman birimi aralıklı noktalar, en çok 64). Poligon donatıya sınırından
        erişilir: tek bir iç nokta büyük bir parkı yoldan yüzlerce metre uzağa koyuyordu.
        Döndürür ([(k, 2) dizi], nesneler, poligon mu).
        """
        from ..erisim import ERISIM_ADIMI, sinir_noktalari
        xform = None
        if target_crs is not None and source.sourceCrs() != target_crs:
            xform = QgsCoordinateTransform(source.sourceCrs(), target_crs, transform_context)
        is_poly = QgsWkbTypes.geometryType(source.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry
        sets, feats = [], []
        for f in source.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if xform is not None:
                g.transform(xform)
            if is_poly:
                pts = sinir_noktalari(g, step or ERISIM_ADIMI)
            elif QgsWkbTypes.geometryType(g.wkbType()) == QgsWkbTypes.GeometryType.PointGeometry:
                pts = [QgsPointXY(v.x(), v.y()) for v in g.vertices()]
            else:
                pts = [g.pointOnSurface().asPoint()]
            sets.append(np.asarray([(p.x(), p.y()) for p in pts], dtype=np.float64).reshape(-1, 2))
            feats.append(f)
        return sets, feats, is_poly

    @staticmethod
    def connect_to_network(index, point_sets, unit, length_mode=True, limit_m=None):
        """Erişim noktalarını en yakın kenara oturtur (baglanti.EdgeIndex).

        Döndürür ``(erisim, uzak, en_yakin)``: ``erisim[i]`` nesnenin sınır içindeki noktaları için
        [(kenar, kesir, bağlanma maliyeti)] (uzunlukla yönlendirmede bağlanma mesafesi eklenir,
        maliyet sütunuyla 0), boşsa nesne ağ dışıdır; ``uzak`` ağ dışı nesnelerin dizinleri;
        ``en_yakin[i]`` nesnenin ağa en kısa bağlanma mesafesi (katman birimi).
        """
        limit = (BAGLANMA_SINIRI_M if limit_m is None else limit_m) * unit
        counts = [len(p) for p in point_sets]
        flat = np.concatenate(point_sets) if point_sets else np.zeros((0, 2))
        edge, frac, dist, _proj = index.nearest(flat)
        erisim, uzak, en_yakin = [], [], []
        pos = 0
        for i, k in enumerate(counts):
            items = []
            best = INF_DIST
            for j in range(pos, pos + k):
                best = min(best, float(dist[j]))
                if edge[j] >= 0 and dist[j] <= limit:
                    items.append((int(edge[j]), float(frac[j]), float(dist[j]) if length_mode else 0.0))
            pos += k
            erisim.append(items)
            en_yakin.append(best)
            if not items:
                uzak.append(i)
        return erisim, uzak, en_yakin

    @classmethod
    def connect_interior_points(cls, index, source, xy, target_crs, transform_context, unit,
                                length_mode=True):
        """Talep ya da OD noktalarını iç noktalarından (``xy``, pointOnSurface) ağa bağlar.

        İç noktası yoldan ``BAGLANMA_SINIRI_M``den uzak bir poligon, sınırı ağa o kadar yakınsa yine
        bağlıdır (büyük ada): kapı yürüyüşü iç noktadan sayılır. Döndürür (erişim, ağ dışı dizinler).
        """
        access, far, _ = cls.connect_to_network(index, [p[None, :] for p in xy], unit, length_mode)
        is_poly = QgsWkbTypes.geometryType(source.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry
        if not far or not is_poly:
            return access, far
        from ..erisim import ERISIM_ADIMI
        sets, _feats, _p = cls.source_access_points(source, target_crs, transform_context,
                                                    step=ERISIM_ADIMI * unit)
        if len(sets) != len(xy):
            return access, far
        _s, still_far, _e = cls.connect_to_network(index, [sets[i] for i in far], unit, length_mode)
        still_far = {far[k] for k in still_far}
        rescued = [i for i in far if i not in still_far]
        if rescued:
            edge, frac, dist, _q = index.nearest(np.asarray([xy[i] for i in rescued]))
            for k, i in enumerate(rescued):
                access[i] = [(int(edge[k]), float(frac[k]), float(dist[k]) if length_mode else 0.0)]
        return access, sorted(still_far)

    @staticmethod
    def main_network_report(graph, groups):
        """Yol ağı birden çok parçaysa ana ağ dışında kalan nesneler için uyarı metni (yoksa None).

        ``groups``: [(ad, erişim listesi)], ör. [("talep noktası", erisim_talep), ("donatı", ...)];
        ağ dışı (boş erişimli) nesneler sayılmaz. "Yol ağı 3 parça; 12 talep noktası ana ağ dışında."
        """
        from ..arayuz import sayi
        labels, count, main = baglanti.component_labels(graph)
        if count <= 1:
            return None
        parts = []
        for name, access in groups:
            outside = sum(1 for items in access
                          if items and all(labels[int(graph.edge_from[e])] != main for e, _f, _c in items))
            if outside:
                parts.append(f"{sayi(outside)} {name} ana ağ dışında")
        if not parts:
            return None
        return (f"Yol ağı {sayi(count)} parça; " + "; ".join(parts)
                + ". Kopuk parçalardaki noktalar yalnız kendi parçalarındaki donatılara ulaşır.")

    @staticmethod
    def source_points(source, target_crs, transform_context):
        """Vektör katmanından (nokta, çizgi veya poligon yüzey noktası) (M, 2) koordinat dizisi üretir."""
        xform = None
        if target_crs is not None and source.sourceCrs() != target_crs:
            xform = QgsCoordinateTransform(source.sourceCrs(), target_crs, transform_context)
        pts, feats = [], []
        for f in source.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if xform is not None:
                g.transform(xform)
            p = g.pointOnSurface().asPoint()
            pts.append((p.x(), p.y()))
            feats.append(f)
        if not pts:
            raise QgsProcessingException(f"'{source.sourceName()}' katmanında kullanılabilir geometri bulunamadı.")
        return np.asarray(pts, dtype=np.float64), feats

    @staticmethod
    def make_output_fields(*specs, base=None, feedback=None):
        """Girdi alanları + yeni çıktı sütunları; girdide aynı adlı (büyük-küçük harf duyarsız) eski
        çıktı sütunları düşürülür.

        Araç kendi çıktısı üzerinde yeniden koşunca yeni değerler aynı adlı sütuna yazılır
        (``make_fields`` yeni sütunu kapsandi_2 yapıyordu; panel özeti ve stil eski kapsandi'yi
        okuyordu). Döndürür (QgsFields, korunan girdi alanı dizinleri).
        """
        yeni = {str(name).casefold() for name, _vtype in specs}
        fields = QgsFields()
        kept = []
        if base is not None:
            for i in range(base.count()):
                fld = base.at(i)
                if fld.name().casefold() in yeni:
                    continue
                fields.append(QgsField(fld))
                kept.append(i)
            dusen = base.count() - len(kept)
            if dusen and feedback is not None:
                feedback.pushInfo(f"Girdideki {dusen} eski çıktı sütunu yeniden hesaplandı (aynı adla yazıldı).")
        for name, vtype in specs:
            fields.append(QgsField(name, vtype))
        return fields, kept

    @staticmethod
    def make_fields(*specs, base=None) -> QgsFields:
        """(alan_adı, tip) demetlerinden QgsFields oluşturur."""
        fields = QgsFields()
        existing = set()
        if base is not None:
            for fld in base:
                fields.append(QgsField(fld))
                existing.add(fld.name().lower())
        for name, vtype in specs:
            final = name
            i = 1
            while final.lower() in existing:
                i += 1
                final = f"{name}_{i}"
            fields.append(QgsField(final, vtype))
            existing.add(final.lower())
        return fields

    @staticmethod
    def apply_quantile_symbology(layer, field_name: str, colors=None, widths=None, names=None):
        """Sonuç katmanına eşit dilimli (her sınıfta yaklaşık eşit nesne) renklendirme uygular.

        v1.15: sınır değerleri sıralı değerlerin eşit aralıklı sıralarından alınır, aynı sınırlar
        birleşir (eşit değerler tek sınıfta kalır), aralıklar boşluksuzdur: her nesne bir sınıfa düşer.
        Bütün değerler eşitse tek sınıf çizilir. ``widths``: çizgi kalınlıkları (mm) ya da nokta
        boyları, ``names``: sınıf adları (yanına Türkçe biçimli aralık eklenir). Döndürür: sınıf sayısı
        (renklendirilemediyse 0).
        """
        from ..arayuz import sayi
        if not layer or not layer.isValid():
            return 0
        fields = [f.name() for f in layer.fields()]
        if field_name not in fields:
            return 0
        values = []
        for f in layer.getFeatures():
            v = f[field_name]
            try:
                v = float(v) if v is not None else math.nan
            except (TypeError, ValueError):
                v = math.nan
            if math.isfinite(v):
                values.append(v)
        if not values:
            return 0
        values.sort()
        if colors is None:
            colors = ("#38bdf8", "#34d399", "#fbbf24", "#f97316", "#dc2626")
        k = len(colors)
        n = len(values)
        bounds = sorted({values[int(round(i * (n - 1) / k))] for i in range(k + 1)})
        pairs = ([(bounds[0], bounds[0])] if len(bounds) == 1
                 else [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)])
        m = len(pairs)
        basamak = 0 if all(float(b).is_integer() for b in bounds) else (2 if bounds[-1] - bounds[0] >= 1 else 3)
        ranges = []
        for idx, (lo, hi) in enumerate(pairs):
            pick = int(round(idx * (k - 1) / max(1, m - 1))) if m > 1 else k - 1
            symbol = QgsSymbol.defaultSymbol(layer.geometryType())
            if symbol is None:
                return 0
            symbol.setColor(QColor(colors[pick]))
            if widths is not None:
                w = float(widths[pick])
                if layer.geometryType() == QgsWkbTypes.GeometryType.LineGeometry:
                    symbol.setWidth(w)
                elif layer.geometryType() == QgsWkbTypes.GeometryType.PointGeometry:
                    symbol.setSize(w)
            aralik = f"{sayi(lo, basamak)} - {sayi(hi, basamak)}"
            label = f"{names[pick]} ({aralik})" if names is not None else aralik
            ranges.append(QgsRendererRange(lo, hi, symbol, label))
        layer.setRenderer(QgsGraduatedSymbolRenderer(field_name, ranges))
        layer.triggerRepaint()
        return m

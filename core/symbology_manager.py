# -*- coding: utf-8 -*-
"""PLN3113 Otomatik Kartografik ve Tematik Stil Yöneticisi (Symbology Manager).

PLN3113 - Tire NİP Analiz Stüdyosu

Bu modül, NİP analiz çıktılarının (Yol platformu, kavşaklar, ön cephe bağlantıları,
erişim havzaları, OD matrisi, merkezilik, eğim ve MPYY fonksiyonları) harita tuvaline
yüklendiği anda resmî kartografik standartlarda otomatik stillendirilmesini sağlar.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSimpleFillSymbolLayer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtXml import QDomDocument

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "resources" / "yerel_nip"


def apply_mpyy_qml_style(layer: QgsVectorLayer, qml_filename: str = "alanlar-5000.qml") -> bool:
    """Katmanda resmî MPYY QML stil dosyasını yükler."""
    if not layer or not layer.isValid():
        return False
    qml_path = TEMPLATE_DIR / qml_filename
    if not qml_path.exists():
        return False
    doc = QDomDocument("qgis")
    doc.setContent(qml_path.read_text(encoding="utf-8"))
    ok, _ = layer.importNamedStyle(doc)
    if ok:
        layer.triggerRepaint()
    return ok


def style_road_platform(layer: QgsVectorLayer) -> None:
    """Yol platform katmanını tip özniteliğine göre kademeli stillendirir."""
    if not layer or not layer.isValid():
        return

    categories = [
        QgsRendererCategory(
            "yol_siniri",
            QgsLineSymbol.createSimple({
                "line_color": "#1e293b",
                "line_width": "0.45",
                "line_style": "solid"
            }),
            "Yol Dış Sınırı (Kırmızı Çizgi)"
        ),
        QgsRendererCategory(
            "kaldirim_bordur",
            QgsLineSymbol.createSimple({
                "line_color": "#64748b",
                "line_width": "0.30",
                "line_style": "dash"
            }),
            "Kaldırım Bordür Hattı"
        ),
        QgsRendererCategory(
            "refuj",
            QgsLineSymbol.createSimple({
                "line_color": "#059669",
                "line_width": "0.40",
                "line_style": "solid"
            }),
            "Orta Refüj Sınırı"
        ),
        QgsRendererCategory(
            "center",
            QgsLineSymbol.createSimple({
                "line_color": "#f59e0b",
                "line_width": "0.35",
                "line_style": "dash dot"
            }),
            "Yol Orta Aks Çizgisi"
        ),
    ]

    default_sym = QgsLineSymbol.createSimple({"line_color": "#94a3b8", "line_width": "0.25"})
    renderer = QgsCategorizedSymbolRenderer("type", categories)
    renderer.setSourceSymbol(default_sym)
    layer.setRenderer(renderer)
    layer.triggerRepaint()


def style_road_junctions(layer: QgsVectorLayer) -> None:
    """Kavşak kırpma çıktı katmanını stillendirir."""
    if not layer or not layer.isValid():
        return

    categories = [
        QgsRendererCategory(
            "center",
            QgsLineSymbol.createSimple({
                "line_color": "#f59e0b",
                "line_width": "0.35",
                "line_style": "dash dot"
            }),
            "Aks Çizgisi (Merkez)"
        ),
        QgsRendererCategory(
            "trimmed",
            QgsLineSymbol.createSimple({
                "line_color": "#334155",
                "line_width": "0.45",
                "line_style": "solid"
            }),
            "Kavşak Giriş/Çıkış Hatları"
        ),
    ]

    default_sym = QgsLineSymbol.createSimple({"line_color": "#334155", "line_width": "0.40"})
    renderer = QgsCategorizedSymbolRenderer("type_link", categories)
    renderer.setSourceSymbol(default_sym)
    layer.setRenderer(renderer)
    layer.triggerRepaint()


def style_road_polygons(layer: QgsVectorLayer) -> None:
    """Poligonlaşan yol yüzeylerini yol asfaltı/kaplama tonuyla stillendirir."""
    if not layer or not layer.isValid():
        return

    symbol = QgsFillSymbol.createSimple({
        "color": "#e2e8f0",
        "outline_color": "#64748b",
        "outline_width": "0.35"
    })
    symbol.setOpacity(0.85)
    layer.setRenderer(QgsCategorizedSymbolRenderer("", []))
    from qgis.core import QgsSingleSymbolRenderer
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    layer.triggerRepaint()


def style_front_facade(lines_layer: QgsVectorLayer = None, points_layer: QgsVectorLayer = None) -> None:
    """Ön cephe servis mesafesi hatları ve servis noktalarını stillendirir."""
    if lines_layer and lines_layer.isValid():
        line_sym = QgsLineSymbol.createSimple({
            "line_color": "#8b5cf6",
            "line_width": "0.45",
            "line_style": "dash"
        })
        from qgis.core import QgsSingleSymbolRenderer
        lines_layer.setRenderer(QgsSingleSymbolRenderer(line_sym))
        lines_layer.triggerRepaint()

    if points_layer and points_layer.isValid():
        pt_sym = QgsMarkerSymbol.createSimple({
            "name": "circle",
            "color": "#06b6d4",
            "outline_color": "#ffffff",
            "outline_width": "0.6",
            "size": "3.2"
        })
        from qgis.core import QgsSingleSymbolRenderer
        points_layer.setRenderer(QgsSingleSymbolRenderer(pt_sym))
        points_layer.triggerRepaint()


def style_service_area(roads_layer: QgsVectorLayer = None, polygons_layer: QgsVectorLayer = None, buffer_layer: QgsVectorLayer = None) -> None:
    """Erişilebilirlik servis yolları, erişim poligonu ve MPYY tamponunu stillendirir."""
    from qgis.core import QgsSingleSymbolRenderer

    if roads_layer and roads_layer.isValid():
        r_sym = QgsLineSymbol.createSimple({
            "line_color": "#10b981",
            "line_width": "0.60",
            "line_style": "solid"
        })
        roads_layer.setRenderer(QgsSingleSymbolRenderer(r_sym))
        roads_layer.triggerRepaint()

    if polygons_layer and polygons_layer.isValid():
        poly_sym = QgsFillSymbol.createSimple({
            "color": "#10b981",
            "outline_color": "#047857",
            "outline_width": "0.50"
        })
        poly_sym.setOpacity(0.35)
        polygons_layer.setRenderer(QgsSingleSymbolRenderer(poly_sym))
        polygons_layer.triggerRepaint()

    if buffer_layer and buffer_layer.isValid():
        buf_sym = QgsFillSymbol.createSimple({
            "color": "transparent",
            "outline_color": "#2563eb",
            "outline_width": "0.55",
            "outline_style": "dash"
        })
        buffer_layer.setRenderer(QgsSingleSymbolRenderer(buf_sym))
        buffer_layer.triggerRepaint()


def style_od_and_centrality(
    routes_layer: QgsVectorLayer = None,
    desire_layer: QgsVectorLayer = None,
    centrality_layer: QgsVectorLayer = None,
    slope_layer: QgsVectorLayer = None
) -> None:
    """OD rotaları, kuş uçuşu arzu hatları, ağ merkezilikleri ve yol eğimlerini stillendirir."""
    from qgis.core import QgsSingleSymbolRenderer

    if routes_layer and routes_layer.isValid():
        rt_sym = QgsLineSymbol.createSimple({
            "line_color": "#2563eb",
            "line_width": "0.65",
            "line_style": "solid"
        })
        routes_layer.setRenderer(QgsSingleSymbolRenderer(rt_sym))
        routes_layer.triggerRepaint()

    if desire_layer and desire_layer.isValid():
        des_sym = QgsLineSymbol.createSimple({
            "line_color": "#f97316",
            "line_width": "0.35",
            "line_style": "dash"
        })
        des_sym.setOpacity(0.65)
        desire_layer.setRenderer(QgsSingleSymbolRenderer(des_sym))
        desire_layer.triggerRepaint()

    if centrality_layer and centrality_layer.isValid():
        # Betweenness kademelendirmesi (v1.15): 0-1 ölçekli betw_norm, eşit sayıda nesne içeren beş
        # dilim. 1.14 ham betweenness'ı 0-1 aralıklarıyla sınıflıyordu: hiçbir kenar çizilmiyordu.
        names = [f.name() for f in centrality_layer.fields()]
        field_name = next((f for f in ("betw_norm", "betweenness", "betw_std") if f in names), None)
        if field_name:
            nokta = centrality_layer.geometryType() == QgsWkbTypes.GeometryType.PointGeometry
            from .planx_engine.planx_base import PlanXBaseAlgorithm
            PlanXBaseAlgorithm.apply_quantile_symbology(
                centrality_layer, field_name,
                colors=("#94a3b8", "#38bdf8", "#eab308", "#f97316", "#dc2626"),
                widths=(1.6, 2.0, 2.6, 3.2, 4.0) if nokta else (0.25, 0.35, 0.50, 0.70, 0.90),
                names=("Çok düşük aradalık", "Düşük aradalık", "Orta aradalık", "Yüksek aradalık",
                       "Omurga / kritik koridor"))

    if slope_layer and slope_layer.isValid():
        # Yol Eğimi Kademelendirmesi
        field_name = "slope_pct" if "slope_pct" in [f.name() for f in slope_layer.fields()] else "egim_yuzde"
        ranges = [
            QgsRendererRange(0.0, 5.0, QgsLineSymbol.createSimple({"line_color": "#16a34a", "line_width": "0.50"}), "Düz / Düşük Eğim (< %5)"),
            QgsRendererRange(5.0, 10.0, QgsLineSymbol.createSimple({"line_color": "#eab308", "line_width": "0.55"}), "Orta Eğim (%5 - %10)"),
            QgsRendererRange(10.0, 15.0, QgsLineSymbol.createSimple({"line_color": "#ea580c", "line_width": "0.65"}), "Yüksek Eğim (%10 - %15)"),
            QgsRendererRange(15.0, 100.0, QgsLineSymbol.createSimple({"line_color": "#dc2626", "line_width": "0.85"}), "Kritik / Dik Eğim (> %15)"),
        ]
        renderer = QgsGraduatedSymbolRenderer(field_name, ranges)
        slope_layer.setRenderer(renderer)
        slope_layer.triggerRepaint()


def style_validity_error_points(layer: QgsVectorLayer) -> None:
    """Geometri geçerlilik ve topoloji hata noktalarını belirgin kırmızı ikonla stillendirir."""
    if not layer or not layer.isValid():
        return
    from qgis.core import QgsSingleSymbolRenderer
    sym = QgsMarkerSymbol.createSimple({
        "name": "cross2",
        "color": "#dc2626",
        "outline_color": "#991b1b",
        "outline_width": "0.8",
        "size": "4.0"
    })
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    layer.triggerRepaint()


def style_space_syntax(layer: QgsVectorLayer, field_name: str = "NACH_800") -> None:
    """Space syntax NACH / NAIN değerini spektral renk skalasında eşit dilimlerle kademelendirir.

    Alan adı algoritmanın yazdığı biçimdir: NACH_<yarıçap> (NACH_800, NACH_n). Alan yoksa ilk NACH_
    alanı, o da yoksa ilk NAIN_ alanı kullanılır. Dilimler eşit sayıda segment içerir (v1.15): 1.14
    sabit 0-1,3 aralıkları kullanıyor ve olmayan NACH_R800 alanı yerine NAIN_400'e düşüp bütün
    segmentleri en üst sınıfa koyuyordu.
    """
    if not layer or not layer.isValid():
        return
    fields = [f.name() for f in layer.fields()]
    if field_name not in fields:
        field_name = (next((f for f in fields if f.upper().startswith("NACH_")), None)
                      or next((f for f in fields if f.upper().startswith("NAIN_")), None))
    if not field_name:
        return
    from .planx_engine.planx_base import PlanXBaseAlgorithm
    PlanXBaseAlgorithm.apply_quantile_symbology(
        layer, field_name,
        colors=("#3b82f6", "#10b981", "#f59e0b", "#f97316", "#dc2626"),
        widths=(0.30, 0.45, 0.65, 0.85, 1.10),
        names=("Düşük (arka plan ağı)", "Orta-düşük", "Orta-yüksek", "Yüksek (ön plan koridoru)",
               "En yüksek (omurga)"))


def style_detour_barrier(layer: QgsVectorLayer, esik: float | None = None) -> None:
    """Sapma oranı ``esik`` (varsayılan alg_od_matrix.ENGEL_ESIGI) ve üstü olan bariyerli arzu hatlarını vurgular.

    v1.15: OD çıktısında ``durum`` sütunu varsa onunla çizilir: doğrudan erişim, engel, ağ üzerinden
    ulaşılamaz ve kesme sınırı ötesi (engel sayılmaz, gri) ayrı renklerdir."""
    if not layer or not layer.isValid():
        return
    from ..algorithms.alg_od_matrix import ENGEL_ESIGI
    from .arayuz import sayi
    esik_metni = sayi(ENGEL_ESIGI if esik is None else float(esik), 2)
    if layer.fields().indexOf("durum") >= 0:
        from ..algorithms.alg_od_matrix import (DURUM_DOGRUDAN, DURUM_ENGEL, DURUM_ESIK_OTESI,
                                                DURUM_ULASILAMAZ)
        categories = [
            QgsRendererCategory(DURUM_ENGEL, QgsLineSymbol.createSimple(
                {"line_color": "#dc2626", "line_width": "0.75", "line_style": "dash"}), f"Engel (sapma oranı {esik_metni} ve üstü)"),
            QgsRendererCategory(DURUM_ULASILAMAZ, QgsLineSymbol.createSimple(
                {"line_color": "#7f1d1d", "line_width": "0.60", "line_style": "dot"}), "Ağ üzerinden ulaşılamaz"),
            QgsRendererCategory(DURUM_DOGRUDAN, QgsLineSymbol.createSimple(
                {"line_color": "#10b981", "line_width": "0.35", "line_style": "solid"}), "Doğrudan erişim"),
            QgsRendererCategory(DURUM_ESIK_OTESI, QgsLineSymbol.createSimple(
                {"line_color": "#94a3b8", "line_width": "0.30", "line_style": "dash"}), "Kesme sınırı ötesi"),
        ]
        layer.setRenderer(QgsCategorizedSymbolRenderer("durum", categories))
        layer.triggerRepaint()
        return
    categories = [
        QgsRendererCategory(
            "1",
            QgsLineSymbol.createSimple({"line_color": "#dc2626", "line_width": "0.75", "line_style": "dash"}),
            f"Bariyerli hat (sapma oranı {esik_metni} ve üstü)"
        ),
        QgsRendererCategory(
            "0",
            QgsLineSymbol.createSimple({"line_color": "#10b981", "line_width": "0.35", "line_style": "solid"}),
            f"Doğrudan erişim (sapma oranı {esik_metni} altı)"
        ),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("is_barrier", categories))
    layer.triggerRepaint()


def style_isochrone_bands(layer: QgsVectorLayer, custom_breaks: list = None) -> None:
    """Yürüme izokron poligonlarını girilen mesafe ve süre eşiklerine göre dinamik olarak kademelendirir ve lejant oluşturur."""
    if not layer or not layer.isValid():
        return

    # 1. Mesafe değerlerini dinamik olarak tespit et
    dists = []
    if custom_breaks:
        for b in custom_breaks:
            with contextlib.suppress(ValueError, TypeError):
                if b is not None:
                    dists.append(float(b))

    idx_dist = layer.fields().lookupField("mesafe_m")
    idx_sure = layer.fields().lookupField("sure_dk")

    if not dists and idx_dist >= 0:
        for v in layer.uniqueValues(idx_dist):
            if v is not None:
                with contextlib.suppress(ValueError, TypeError):
                    dists.append(float(v))

    dists = sorted(list(set(dists)))
    if not dists:
        dists = [400.0, 800.0, 1200.0]

    # Süre eşleştirmesi (sure_dk özniteliğinden oku veya 4.8 km/s yürüme hızından hesapla)
    time_map = {}
    if idx_dist >= 0 and idx_sure >= 0:
        for f in layer.getFeatures():
            d_val = f.attributes()[idx_dist]
            s_val = f.attributes()[idx_sure]
            if d_val is not None and s_val is not None:
                with contextlib.suppress(ValueError, TypeError):
                    fd = float(d_val)
                    if fd not in time_map:
                        time_map[fd] = float(s_val)

    # Renk rampası (Zümrüt yeşilinden kehribar, turuncu ve kırmızıya doğru)
    palette_ramp = [
        ("#10b981", "#047857"),  # Zümrüt / Emerald
        ("#06b6d4", "#0e7490"),  # Camgöbeği / Cyan
        ("#eab308", "#a16207"),  # Sarı / Yellow
        ("#f59e0b", "#b45309"),  # Amber / Kehribar
        ("#f97316", "#c2410c"),  # Turuncu / Orange
        ("#ef4444", "#b91c1c"),  # Kırmızı / Red
        ("#b91c1c", "#7f1d1d"),  # Koyu Kırmızı / Crimson
        ("#7c3aed", "#5b21b6"),  # Mor / Violet
    ]

    n = len(dists)
    categories = []

    for i, d in enumerate(dists):
        # Renk ve saydamlık seçimi
        if n == 1:
            color_hex, outline_hex = "#10b981", "#047857"
            opacity = 0.40
        elif n <= len(palette_ramp):
            c_idx = int(round(i * (len(palette_ramp) - 1) / (n - 1))) if n > 1 else 0
            color_hex, outline_hex = palette_ramp[c_idx]
            opacity = max(0.20, 0.45 - (i * (0.20 / (n - 1)))) if n > 1 else 0.40
        else:
            color_hex, outline_hex = palette_ramp[i % len(palette_ramp)]
            opacity = 0.35

        sym = QgsFillSymbol.createSimple({
            "color": color_hex,
            "outline_color": outline_hex,
            "outline_width": "0.45"
        })
        sym.setOpacity(opacity)

        # Süre ve etiket formatlama
        sure = time_map.get(d, round(d / (4800.0 / 60.0), 1))
        dist_str = f"{int(d)} m" if d.is_integer() else f"{d:.1f} m"
        sure_str = f"{int(sure)} dk" if float(sure).is_integer() else f"{sure:.1f} dk"

        if d <= 400.0:
            role = "Yürüme Çekirdeği"
        elif d <= 800.0:
            role = "Standart Yürüme"
        elif d <= 1200.0:
            role = "Kentsel Çeper"
        else:
            role = "Genişletilmiş Havza"

        legend_label = f"{sure_str} ({dist_str}) - {role}"
        categories.append(QgsRendererCategory(d, sym, legend_label))

    renderer = QgsCategorizedSymbolRenderer("mesafe_m", categories)

    # Poligon çizim sırası: Büyük poligonlar altta, küçük poligonlar üstte çizilsin
    with contextlib.suppress(Exception):
        ob = QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause("mesafe_m", False)])
        renderer.setOrderBy(ob)
        renderer.setOrderByEnabled(True)

    layer.setRenderer(renderer)
    layer.triggerRepaint()


def style_facility_adequacy_points(layer: QgsVectorLayer) -> None:
    """2SFCA donatı durumunu (Yeterli, Aşırı yüklü, Kullanılmıyor, Ağ dışı) renklendirir (poligon ya da nokta).

    Durum değerleri algoritmadan (alg_facility_adequacy.DURUM_*) alınır."""
    if not layer or not layer.isValid():
        return
    from ..algorithms.alg_facility_adequacy import (DURUM_AG_DISI, DURUM_ASIRI, DURUM_KULLANILMAYAN,
                                                    DURUM_YETERLI)
    is_polygon = (QgsWkbTypes.geometryType(layer.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry)
    # (değer, etiket, dolgu, kenar, kenar kalınlığı, nokta rengi, nokta boyu)
    tanimlar = (
        (DURUM_YETERLI, "Yeterli kapasite", "22,163,74,150", "#15803d", "0.5", "#16a34a", "3.5"),
        (DURUM_ASIRI, "Aşırı yüklü (kapasite yetersiz)", "220,38,38,160", "#b91c1c", "0.7", "#dc2626", "4.5"),
        (DURUM_KULLANILMAYAN, "Kullanılmıyor (atanan talep yok)", "100,116,139,120", "#475569", "0.4", "#64748b", "3.0"),
        (DURUM_AG_DISI, "Ağ dışı (yola 150 m'den uzak)", "203,213,225,90", "#64748b", "0.4", "#cbd5e1", "3.0"),
    )
    categories = []
    for deger, etiket, dolgu, kenar, kalinlik, renk, boy in tanimlar:
        if is_polygon:
            sembol = QgsFillSymbol.createSimple({"color": dolgu, "outline_color": kenar, "outline_width": kalinlik})
        else:
            sembol = QgsMarkerSymbol.createSimple({"color": renk, "outline_color": "#ffffff", "size": boy})
        categories.append(QgsRendererCategory(deger, sembol, etiket))
    layer.setRenderer(QgsCategorizedSymbolRenderer("durum", categories))
    layer.triggerRepaint()


def style_fca_demand_points(layer: QgsVectorLayer) -> None:
    """2SFCA talep noktalarının/adalarının hizmet alma durumunu (Kapsandı / Kapsanmadı) renklendirir."""
    if not layer or not layer.isValid():
        return
    is_polygon = (QgsWkbTypes.geometryType(layer.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry)
    if is_polygon:
        categories = [
            QgsRendererCategory(
                1,
                QgsFillSymbol.createSimple({
                    "color": "16,185,129,140",
                    "outline_color": "#059669",
                    "outline_width": "0.5"
                }),
                "Hizmet Alan Nüfus / Ada (Kapsandı)"
            ),
            QgsRendererCategory(
                0,
                QgsFillSymbol.createSimple({
                    "color": "239,68,68,140",
                    "outline_color": "#dc2626",
                    "outline_width": "0.6"
                }),
                "Hizmet Alamayan Nüfus / Ada (Kapsanamadı)"
            ),
        ]
    else:
        categories = [
            QgsRendererCategory(
                1,
                QgsMarkerSymbol.createSimple({"color": "#10b981", "outline_color": "#ffffff", "size": "2.8"}),
                "Hizmet Alan Nüfus (Kapsandı)"
            ),
            QgsRendererCategory(
                0,
                QgsMarkerSymbol.createSimple({"color": "#ef4444", "outline_color": "#ffffff", "size": "3.2"}),
                "Hizmet Alamayan Nüfus (Kapsanamadı)"
            ),
        ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("kapsandi", categories))
    layer.triggerRepaint()



def style_scenario_diff_network(layer: QgsVectorLayer) -> None:
    """A/B senaryo fark hatlarını 4 plan karar başlığına göre stillendirir."""
    if not layer or not layer.isValid():
        return
    categories = [
        QgsRendererCategory(
            "Ulaşım Kademelenmesi Revizyonu",
            QgsLineSymbol.createSimple({"line_color": "#dc2626", "line_width": "0.90"}),
            "Kademelenme Revizyonu (Yük Artışı)"
        ),
        QgsRendererCategory(
            "Yayalaştırma / Trafik Sakinleştirme",
            QgsLineSymbol.createSimple({"line_color": "#0d9488", "line_width": "0.75"}),
            "Trafik Sakinleştirme / Yayalaştırma"
        ),
        QgsRendererCategory(
            "Stratejik Yeni Bağlantı Aksı",
            QgsLineSymbol.createSimple({"line_color": "#2563eb", "line_width": "0.80"}),
            "Meri Plan Yeni Aksı (Stratejik)"
        ),
        QgsRendererCategory(
            "İşlemeyen Öneri Yol (Kademelenme Revizyonu)",
            QgsLineSymbol.createSimple({"line_color": "#f59e0b", "line_width": "0.60", "line_style": "dot"}),
            "İşlemeyen Öneri Aks"
        ),
        QgsRendererCategory(
            "Mevcut Karakter Korunacak",
            QgsLineSymbol.createSimple({"line_color": "#94a3b8", "line_width": "0.40"}),
            "Kararlı Mevcut Aks"
        ),
        QgsRendererCategory(
            "Yayalaştırma / Yol Kapatma",
            QgsLineSymbol.createSimple({"line_color": "#64748b", "line_width": "0.50", "line_style": "dash"}),
            "Kapanan / Değişen Mevcut Aks"
        ),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("plan_karar_grubu", categories))
    layer.triggerRepaint()


# NİP denetim bulguları: önemli bulgular (çakışma, geçersiz geometri) dolu ve
# koyu, plan içindeki boşluklar yalnız seyrek tarama; böylece yollar henüz
# çizilmemiş bir planda boşluklar asıl hataları örtmez.
NIP_DENETIM_STILLERI = (
    ("geçersiz geometri", "Geçersiz geometri", {"color": "199,21,133,150", "outline_color": "#7a0b52", "outline_width": "0.9"}),
    ("çakışma", "Arazi kullanımları çakışıyor", {"color": "220,38,38,170", "outline_color": "#7f1d1d", "outline_width": "0.5"}),
    ("aynı katmanda çakışma", "Aynı katmanda çakışma", {"color": "234,88,12,150", "outline_color": "#7c2d12", "outline_width": "0.5"}),
    ("plan sınırı dışında", "Plan sınırı dışında", {"color": "124,58,237,120", "outline_color": "#4c1d95", "outline_width": "0.5"}),
    ("çok küçük parça", "Çok küçük parça", {"color": "0,0,0,0", "outline_color": "#c026d3", "outline_width": "0.9"}),
    ("eksik öznitelik", "Eksik öznitelik", {"color": "0,0,0,0", "outline_color": "#2563eb", "outline_width": "0.6", "outline_style": "dash"}),
    ("yol platformu üretilmemiş", "Platformsuz yol aksı", {"color": "0,0,0,0", "outline_color": "#0f766e", "outline_width": "0.8", "outline_style": "dash"}),
)


def style_nip_denetim(layer) -> None:
    """NİP denetim bulgu katmanını kontrol türüne göre kategorili stillendirir."""
    from qgis.core import QgsLinePatternFillSymbolLayer
    categories = []
    for value, label, props in NIP_DENETIM_STILLERI:
        categories.append(QgsRendererCategory(value, QgsFillSymbol.createSimple(props), label))
    gap = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#b45309", "outline_width": "0.3"})
    hatch = QgsLinePatternFillSymbolLayer()
    hatch.setLineAngle(45)
    hatch.setDistance(2.5)
    hatch.setColor(QColor(180, 83, 9, 140))
    hatch.setLineWidth(0.25)
    gap.appendSymbolLayer(hatch)
    categories.append(QgsRendererCategory("boşluk", gap, "Plan içinde kullanımı belirsiz boşluk"))
    renderer = QgsCategorizedSymbolRenderer("kontrol", categories)
    layer.setRenderer(renderer)
    layer.triggerRepaint()

# -*- coding: utf-8 -*-
"""Ek-1e NİP yol genişlik sembolü.

Sembol yol aksının üzerinde, gerçek ölçüdedir: çapı yol genişliğinin 1,65 katıdır (12 m yolda
19,80 m). Dairenin içinde yol "röntgenlenir": taşıt yolunun siyah dolgusu beyaz görünür, yalnız
yolun çizgileri kalır (Ek-1e çizimindeki gibi hepsi ince, 0,3 mm; dışarıda cephe çizgisi 0,8 mm sürer). Genişliğin
tam kısmı dairenin sol ortasında, küsurat sağ üstte kısa bir çizginin üzerinde yazılır; tam sayıda
küsurat 00'dır (12,50 m: "12" ve "50"; 12 m: "12" ve "00").

Sembol ayrı bir nokta değil, Yolorta parçasının iki alanıdır: SembolKonumu (aks boyunca yeri,
0-1) ve SembolDurumu (boş: otomatik, 1: elle eklendi, -1: elle kaldırıldı). Böylece sembol aksa
yapışıktır, yol düzenlenince onunla gider. Çizgiler yolun kendi enkesit alanlarından üretilir
(aksın paralelleri dairede kırpılır); başka katmana başvurmaz.
"""
from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsExpressionContextUtils,
    QgsFillSymbol,
    QgsGeometryGeneratorSymbolLayer,
    QgsLineSymbol,
    QgsMapUnitScale,
    QgsProperty,
    QgsRuleBasedRenderer,
    QgsSymbolLayer,
)

from .kural_kopyasi import cpp_kopya

SEMBOL_ETIKETI = "YOL GENİŞLİK SEMBOLÜ"
GORUNUR_DEGISKENI = "nip_yol_genislik_sembolu"
CAP_ORANI = 1.65  # sembol çapı / yol genişliği
YAZI_AILESI = "Arial"
HALE_ORANI = 0.06  # yazı halesi / yazı boyu (daireyle birlikte ölçeklenir)
CIZGI_MM = 0.3  # dairenin içinde bütün çizgiler ince (Ek-1e çizimi)
# Daire çerçevesi ve küsurat çizgisi daireyle (ve yazıyla) birlikte ölçeklenir: kalınlık çapın %1,5'i
# (çizerken 1/1000'de ~0,3 mm); sabit 0,3 mm 1/5000 paftada ~4 mm'lik dairede kalın kalıyordu. Baskıda
# kaybolmasın diye en az 0,1 mm.
CERCEVE_ORANI = 0.015
CERCEVE_EN_AZ_MM = 0.1

_W = "\"YolGenisligi\""
_D = f"({_W} * {CAP_ORANI})"
_MERKEZ = "line_interpolate_point($geometry, \"SembolKonumu\" * length($geometry))"
_DAIRE = f"buffer({_MERKEZ}, {_D} / 2, 24)"
_KUSURAT = f"round(({_W} - floor({_W})) * 100)"

# Enkesitten yarı genişlikler: refüj yarısı, refüj + taşıt yolu yarısı (taşıt yolu aksa ortalı).
_REFUJ_YARI = "coalesce(\"RefujGenisligi\", 0) / 2"
_TASIT = ("(coalesce(\"SolSeritSayisi\", 0) + coalesce(\"SagSeritSayisi\", 0)) "
          "* coalesce(\"SeritGenisligi\", 0)")
_IC = f"({_REFUJ_YARI} + {_TASIT} / 2)"
_SOL_CEPHE = f"if(\"SeritGenisligi\" IS NULL, {_W} / 2, {_IC} + coalesce(\"SolKaldirimGenisligi\", 0))"
_SAG_CEPHE = f"if(\"SeritGenisligi\" IS NULL, {_W} / 2, {_IC} + coalesce(\"SagKaldirimGenisligi\", 0))"


def sembol_suzgeci(tur_suzgeci: str = "") -> str:
    kosul = (f"({tur_suzgeci}) AND " if tur_suzgeci else "")
    return (f"{kosul}\"SembolKonumu\" IS NOT NULL AND coalesce(\"SembolDurumu\", 0) <> -1 "
            f"AND {_W} > 0 AND coalesce(@{GORUNUR_DEGISKENI}, 1) = 1")


def _kirpik(cizgiler: str) -> str:
    """Aksın paralellerini daireyle kırpar."""
    return f"intersection(collect_geometries({cizgiler}), {_DAIRE})"


def _uret(geometri: str, alt_sembol, tur) -> QgsGeometryGeneratorSymbolLayer:
    katman = QgsGeometryGeneratorSymbolLayer.create({"geometryModifier": geometri})
    katman.setSymbolType(tur)
    katman.setSubSymbol(alt_sembol)
    return katman


def _cizgi(kalinlik_mm: float):
    s = QgsLineSymbol.createSimple({"line_color": "0,0,0,255", "line_width": str(kalinlik_mm),
                                    "line_width_unit": "MM", "capstyle": "flat"})
    return s


def _olcekli_cizgi():
    """Kalınlığı daire çapıyla orantılı (harita birimi), en az CERCEVE_EN_AZ_MM çizgi."""
    s = _cizgi(CIZGI_MM)
    k = s.symbolLayer(0)
    k.setWidthUnit(Qgis.RenderUnit.MetersInMapUnits)
    k.setWidth(1.0)
    k.setDataDefinedProperty(QgsSymbolLayer.Property.StrokeWidth,
                             QgsProperty.fromExpression(f"{CERCEVE_ORANI} * {_D}"))
    olcek = QgsMapUnitScale()
    olcek.minSizeMMEnabled = True
    olcek.minSizeMM = CERCEVE_EN_AZ_MM
    k.setWidthMapUnitScale(olcek)
    return s


def genislik_sembolu() -> QgsLineSymbol:
    """Yolorta parçasına çizilen sembol (geometri üreticileri).

    Üreticiler daireyi ayrı ayrı hesaplar: with_variable ve array_filter QGIS'te "bütün öznitelikler"
    isteği doğurur (çizim her aksın Kontrol sanal alanını hesaplatırdı), bu yüzden ortak değişken
    kullanılmaz."""
    cizgi, alan = Qgis.SymbolType.Line, Qgis.SymbolType.Fill
    sembol = QgsLineSymbol()
    sembol.deleteSymbolLayer(0)
    # 1. Beyaz disk: altındaki taşıt yolu dolgusunu ve aks çizgisini örter.
    disk = QgsFillSymbol.createSimple({"color": "255,255,255,255", "outline_style": "no"})
    sembol.appendSymbolLayer(_uret(_DAIRE, disk, alan))
    # 2. Röntgen: taşıt yolu ve refüj kenarları 0,3 mm (refüj yoksa tek orta çizgi çizilmez).
    ic = (f"array(offset_curve($geometry, {_IC}), offset_curve($geometry, -{_IC}), "
          f"if({_REFUJ_YARI} > 0, offset_curve($geometry, {_REFUJ_YARI}), NULL), "
          f"if({_REFUJ_YARI} > 0, offset_curve($geometry, -{_REFUJ_YARI}), NULL))")
    sembol.appendSymbolLayer(_uret(f"if(\"SeritGenisligi\" IS NULL, NULL, {_kirpik(ic)})", _cizgi(CIZGI_MM), cizgi))
    # 3. Cephe çizgileri: dairenin içinde onlar da ince; dışarıda ada kenarı 0,8 mm sürer.
    cephe = f"array(offset_curve($geometry, {_SOL_CEPHE}), offset_curve($geometry, -{_SAG_CEPHE}))"
    sembol.appendSymbolLayer(_uret(_kirpik(cephe), _cizgi(CIZGI_MM), cizgi))
    # 4. Daire (çerçeve daireyle ölçeklenir).
    sembol.appendSymbolLayer(_uret(f"boundary({_DAIRE})", _olcekli_cizgi(), cizgi))
    # 5. Küsuratın altındaki kısa çizgi (yazılar etiketle: etiket_kurallari).
    cizgi_yer = (f"make_line(translate({_MERKEZ}, 0.14 * {_D}, 0), "
                 f"translate({_MERKEZ}, 0.45 * {_D}, 0))")
    sembol.appendSymbolLayer(_uret(cizgi_yer, _olcekli_cizgi(), cizgi))
    return sembol


# Sembol (ve yazıları) 1:15.000'den daha uzak ölçeklerde çizilmez (tam 1:15.000'de çizilip çizilmemesi
# QGIS'in sınır yuvarlamasına bağlıdır): orada daire 1,1 mm'den, yazısı 0,5 mm'den küçüktür; çizimi yine
# her aks için geometri hesaplatırdı. 1:10.000 ve daha yakında (1:5000 pafta dahil) çizim aynıdır.
EN_UZAK_OLCEK = 15000


def en_uzak_olcek(olcek: int = 5000) -> int:
    """Plan ölçeğine göre yol genişlik sembolünün görüneceği en uzak ölçek (1/5000'de 15.000)."""
    from .plan_olcegi import yol_genislik_en_uzak_olcek
    return yol_genislik_en_uzak_olcek(olcek)


def sembol_kurali(tur_suzgeci: str = "", olcek: int = 5000) -> QgsRuleBasedRenderer.Rule:
    return cpp_kopya(QgsRuleBasedRenderer.Rule(genislik_sembolu(), 0, en_uzak_olcek(olcek),
                                               sembol_suzgeci(tur_suzgeci), SEMBOL_ETIKETI))


def sembol_kurali_ekle(layer, tur_suzgeci: str = "", olcek: int = 5000) -> None:
    """Katmanın stiline sembol kuralını ekler (kural tabanlı değilse çevrilir); varsa yeniler."""
    renderer = layer.renderer()
    if renderer is None:
        return
    if not isinstance(renderer, QgsRuleBasedRenderer):
        renderer = QgsRuleBasedRenderer.convertFromRenderer(renderer)
        if renderer is None:
            return
        layer.setRenderer(renderer)
    kok = renderer.rootRule()
    for kural in list(kok.children()):
        if kural.label() == SEMBOL_ETIKETI:
            kok.removeChild(kural)
    kok.appendChild(sembol_kurali(tur_suzgeci, olcek=olcek))
    en_uste_al(renderer)


def _uretec_ifadeleri(sembol) -> str:
    if sembol is None:
        return ""
    return " ".join(sembol.symbolLayer(i).geometryExpression() for i in range(sembol.symbolLayerCount())
                    if hasattr(sembol.symbolLayer(i), "geometryExpression"))


def _kalinlik_ifadeleri(sembol) -> str:
    """Üretici alt sembollerinin veri tanımlı çizgi kalınlıkları (ölçeklenen çerçeve)."""
    parcalar = []
    for i in range(sembol.symbolLayerCount() if sembol is not None else 0):
        alt = sembol.symbolLayer(i).subSymbol()
        if alt is not None and alt.symbolLayerCount():
            ozellik = alt.symbolLayer(0).dataDefinedProperties().property(QgsSymbolLayer.Property.StrokeWidth)
            if ozellik.isActive():
                parcalar.append(ozellik.expressionString())
    return " ".join(parcalar)


def eski_orani_yenile(layer, tur_suzgeci: str = "", olcek: int = 5000) -> bool:
    """Projeye kaydedilmiş stilde sembol eski çap oranıyla (ör. 1,40) ya da sabit kalınlıklı çerçeveyle
    kuruluysa sembol kuralını ve yazıları güncel CAP_ORANI ve CERCEVE_ORANI ile yeniden kurar. Stil güncelse
    dokunmaz. Yenilendi mi?"""
    renderer = layer.renderer()
    if not isinstance(renderer, QgsRuleBasedRenderer):
        return False
    guncel = f"* {CAP_ORANI})"
    kok = renderer.rootRule()
    degisti = False
    for i, kural in enumerate(list(kok.children())):
        if kural.label() != SEMBOL_ETIKETI:
            continue
        ifade = _uretec_ifadeleri(kural.symbol())
        if ifade and (guncel not in ifade or f"{CERCEVE_ORANI} * " not in _kalinlik_ifadeleri(kural.symbol())):
            kok.removeChild(kural)
            kok.insertChild(i, sembol_kurali(tur_suzgeci, olcek=olcek))
            degisti = True
    if degisti:
        en_uste_al(renderer)
        etiketleri_kur(layer, tur_suzgeci, olcek=olcek)
        layer.triggerRepaint()
    return degisti


def gorunur_mu(project) -> bool:
    v = QgsExpressionContextUtils.projectScope(project).variable(GORUNUR_DEGISKENI)
    return str(v) != "0"


def gorunur_yap(project, acik: bool) -> None:
    QgsExpressionContextUtils.setProjectVariable(project, GORUNUR_DEGISKENI, 1 if acik else 0)


def _etiket(ifade: str, yer: str, boy: str):
    """Sembolün yazısı: metre ölçüsünde, beyaz haleli, çakışsa da gösterilir."""
    from qgis.core import (QgsPalLayerSettings, QgsPropertyCollection, QgsTextBufferSettings, QgsTextFormat)
    from qgis.PyQt.QtGui import QColor, QFont
    ayar = QgsPalLayerSettings()
    ayar.fieldName = ifade
    ayar.isExpression = True
    ayar.geometryGeneratorEnabled = True
    ayar.geometryGenerator = yer
    ayar.geometryGeneratorType = Qgis.GeometryType.Point
    ayar.placement = Qgis.LabelPlacement.OverPoint
    ayar.quadOffset = Qgis.LabelQuadrantPosition.Over
    ayar.priority = 10
    if hasattr(ayar, "placementSettings"):  # 3.26+
        ayar.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
        ayar.placementSettings().setAllowDegradedPlacement(True)
    ayar.displayAll = True
    ayar.obstacleSettings().setIsObstacle(False)
    fmt = QgsTextFormat()
    fmt.setFont(QFont(YAZI_AILESI))
    fmt.setSizeUnit(Qgis.RenderUnit.MetersInMapUnits)
    fmt.setSize(10.0)
    fmt.setColor(QColor(0, 0, 0))
    hale = QgsTextBufferSettings()
    hale.setEnabled(True)
    hale.setSize(1.0)  # yazı boyuna oranlı (veri tanımlı): sabit mm hale 1/5000'de rakamları boğuyordu
    hale.setSizeUnit(Qgis.RenderUnit.MetersInMapUnits)
    hale.setColor(QColor(255, 255, 255))
    fmt.setBuffer(hale)
    ayar.setFormat(fmt)
    dd = ayar.dataDefinedProperties() if hasattr(ayar, "dataDefinedProperties") else QgsPropertyCollection()
    dd.setProperty(QgsPalLayerSettings.Property.Size, QgsProperty.fromExpression(boy))
    dd.setProperty(QgsPalLayerSettings.Property.BufferSize, QgsProperty.fromExpression(f"{HALE_ORANI} * ({boy})"))
    ayar.setDataDefinedProperties(dd)
    return ayar


def etiket_kurallari(tur_suzgeci: str = "", olcek: int = 5000):
    """Tam kısım (sol orta) ve küsurat (sağ üstte, altı çizili; tam sayıda 00) etiket kuralları."""
    from qgis.core import QgsRuleBasedLabeling
    suzgec = sembol_suzgeci(tur_suzgeci)
    sinir = en_uzak_olcek(olcek)
    # Etiket kutusu metnin yazı yüksekliğiyle ortalanır; rakam yüksekliği boyun ~0,72'si.
    tam = _etiket(f"to_string(floor({_W}))",
                  f"translate({_MERKEZ}, -0.19 * {_D}, 0)", f"0.47 * {_D}")
    kus = _etiket(f"lpad(to_string({_KUSURAT}), 2, '0')",
                  f"translate({_MERKEZ}, 0.29 * {_D}, 0.10 * {_D})", f"0.24 * {_D}")
    out = []
    for ad, ayar, ek in ((SEMBOL_ETIKETI, tam, ""), (SEMBOL_ETIKETI + " (KÜSURAT)", kus, "")):
        kural = cpp_kopya(QgsRuleBasedLabeling.Rule(ayar))
        kural.setFilterExpression(suzgec + ek)
        kural.setDescription(ad)
        kural.setMinimumScale(sinir)  # sembolün kendisiyle aynı ölçek sınırı
        out.append(kural)
    return out


def etiketleri_kur(layer, tur_suzgeci: str = "", olcek: int = 5000) -> None:
    """Katmanın etiketlemesini sembol yazılarına ayarlar (başka etiket yoksa)."""
    from qgis.core import QgsRuleBasedLabeling
    kok = cpp_kopya(QgsRuleBasedLabeling.Rule(None))
    for kural in etiket_kurallari(tur_suzgeci, olcek=olcek):
        kok.appendChild(kural)
    layer.setLabeling(QgsRuleBasedLabeling(kok))
    layer.setLabelsEnabled(True)


SIRALAMA = "\"SembolKonumu\" IS NOT NULL AND coalesce(\"SembolDurumu\", 0) <> -1"


def en_uste_al(renderer) -> None:
    """Sembollü aks katmandaki öbür çizgilerden (ada kenarları, akslar) sonra çizilir: sembol üstte."""
    from qgis.core import QgsFeatureRequest
    if renderer is None:
        return
    renderer.setOrderBy(QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause(SIRALAMA, True)]))
    renderer.setOrderByEnabled(True)

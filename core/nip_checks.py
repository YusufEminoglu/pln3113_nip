# -*- coding: utf-8 -*-
"""MPYY 1.1.7 NİP katmanları için geometri ve öznitelik kontrolleri.

Kontroller çizimi engellemez: her katmana "Kontrol" adlı sanal (ifade) alan
eklenir. Alan, nesnedeki sorunları metin olarak yazar ("geçersiz geometri |
çakışma: Egitim Tesis Alani" gibi); sorun yoksa boştur (NULL). Bu alana bağlı
uyarı (soft) kısıtı formda sarı işaret, koşullu stil öznitelik tablosunda
kırmızı satır gösterir. Öğrenci çizer, tabloyu "Kontrol" sütununa göre süzer
ve sorunları sonradan düzeltir.

Tümü katman stiline (QML) yazılır; GeoPackage'ın layer_styles tablosuna
kaydedildiğinde başka bilgisayarda da çalışır ve XSD şemasına sütun eklemez.
"""
from __future__ import annotations

import contextlib
import itertools
import math
import threading

from contextlib import suppress

from qgis.core import (
    Qgis,
    QgsConditionalStyle,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextScope,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFieldConstraints,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
    qgsfunction,
)
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QThread
from qgis.PyQt.QtGui import QColor, QFont

from .guvenli_dizin import dizine_ekle
from .compat import FIELD_STRING

CHECK_FIELD = "Kontrol"
CHECK_ALIAS = "⚠ Kontrol"

# Eşikler (katman KRS birimi: metre / m²)
MIN_PART_AREA = 50.0      # bundan küçük poligon parçası "çok küçük parça"
MIN_OVERLAP_AREA = 1.0    # bundan küçük ortak alan (sayısallaştırma gürültüsü) çakışma sayılmaz
MIN_LINE_LENGTH = 1.0     # bundan kısa çizgi "çok kısa çizgi"

# Zemin (mozaik) katmanları: arazi kullanım kararları. Bir noktada yalnız biri
# bulunabilir; birbirleriyle ve yol platformuyla (DigerYolNesneleri) çakışamaz.
# Sınırlar, koruma alanları, afet tehlike alanları, havza ve mania gibi
# katmanlar bunların üzerine bindirilen katmanlardır; çakışmaları doğaldır.
from .mpyy_turleri import MOSAIC_TYPES  # noqa: E402  (saf modülde: statü denetimi QGIS'siz)

PLAN_BOUNDARY_TYPE = "PlanSiniri"
ROAD_CENTER_TYPE = "Yolorta"
ROAD_PLATFORM_TYPE = "DigerYolNesneleri"

# Ek-1e NİP: ikinci derece yolun gösteriminde refüj yoktur (yalnız cephe çizgisi ve kaldırım).
# Alan katmanda bulunmayabilir; attribute() o durumda NULL döndürür.
IKINCI_DERECE_REFUJ = (
    "CASE WHEN try(attribute(@feature, 'YolTip') = '2DereceYol' "
    "AND to_real(attribute(@feature, 'RefujGenisligi')) > 0, false) "
    "THEN '2. derece yolda refüj olmaz (Ek-1e)' END"
)

_POLYGONS = ("MultiPolygon", "Polygon")
_LINES = ("LineString", "MultiLineString")


def _q(text: str) -> str:
    """Metni QGIS ifadesi için tek tırnaklı dizgeye çevirir."""
    return "'" + str(text).replace("'", "''") + "'"


def _overlap_term(layer_ref: str, label: str, same_layer: bool = False) -> str:
    """Hedef katmanla ortak alanı MIN_OVERLAP_AREA ve üstü olan nesne varsa etiketi döndürür.

    overlay_* işlevleri hedef nesneleri tüm öznitelikleriyle okur; hedefte de
    "Kontrol" sanal alanı olduğundan karşılıklı sonsuz değerlendirmeye girer.
    aggregate() yalnız ifadede geçen sütunları okur, bu yüzden burada o kullanılır.
    Kenar paylaşan komşuların ortak alanı 0'dır, çakışma sayılmaz. @parent'a
    başvuran süzgeç sonucu önbelleğe alınmaz, her nesne için ayrı hesaplanır.
    """
    self_filter = "$id <> @nip_id AND " if same_layer else ""
    aggregate = (
        f"coalesce(aggregate({layer_ref}, 'max', area(intersection($geometry, geometry(@parent))), "
        f"filter:={self_filter}intersects($geometry, geometry(@parent))), 0)"
    )
    if same_layer:
        aggregate = f"with_variable('nip_id', $id, {aggregate})"
    return f"CASE WHEN try({aggregate}, 0) >= {MIN_OVERLAP_AREA} THEN {_q(label)} END"


def build_check_expression(ft: dict, refs: dict, caption=lambda s: s, fast_ids: dict | None = None) -> str:
    """Bir MPYY nesne türü için "Kontrol" alanının QGIS ifadesini üretir.

    ft: mpyy_schema.json içindeki nesne türü kaydı (name, geometry, fields).
    refs: {nesne türü adı: katman başvurusu ifadesi}. Başvuru katman kimliği
        ya da adı olan tırnaklı bir dizgedir; projede bulunmayan katmana yapılan
        başvuru try() ile yutulur, kontrol yalnız o maddeyi atlar.
    fast_ids: {nesne türü adı: katman kimliği}. Verilirse çakışma ve platform
        kontrolleri eklentinin uzamsal dizinli işlevleriyle (nip_cakisma,
        nip_platform_orani) yapılır; verilmezse yalnız yerleşik QGIS işlevleri
        kullanılır (eklentisiz açılışta da çalışır, ama büyük planda yavaştır).
    """
    name = ft["name"]
    geometry = ft.get("geometry")
    terms = [
        "CASE WHEN $geometry IS NULL OR is_empty($geometry) THEN 'geometri yok' END",
    ]
    if geometry in _POLYGONS:
        # Yol platformu parçaları (refüj ucu, kavşak köşesi) ve kavşak adaları meşru olarak küçüktür.
        kucuk_ok = name != ROAD_PLATFORM_TYPE
        terms += [
            "CASE WHEN NOT is_valid($geometry) "
            "THEN 'geçersiz geometri (kendini kesen kenar ya da hatalı halka)' END",
        ]
        if kucuk_ok:
            terms.append(
                "CASE WHEN coalesce(try(attribute(@feature, 'KavsakTuru')), '') = '' AND array_min(array_foreach("
                "generate_series(1, num_geometries($geometry)), area(geometry_n($geometry, @element)))) "
                f"< {MIN_PART_AREA} THEN {_q(f'çok küçük parça (< {MIN_PART_AREA:g} m²)')} END")
    elif geometry in _LINES:
        terms += [
            "CASE WHEN NOT is_valid($geometry) THEN 'geçersiz geometri' END",
            f"CASE WHEN length($geometry) < {MIN_LINE_LENGTH} "
            f"THEN {_q(f'çok kısa çizgi (< {MIN_LINE_LENGTH:g} m)')} END",
        ]

    for field in ft.get("fields", []):
        fname = field["name"]
        if fname == "symbolizer" or not field.get("required"):
            continue
        terms.append(
            f"CASE WHEN \"{fname}\" IS NULL OR trim(to_string(\"{fname}\")) = '' "
            f"THEN {_q('eksik: ' + caption(fname))} END"
        )

    fast_overlaps = None
    if name in MOSAIC_TYPES and fast_ids and name in fast_ids:
        targets = [(fast_ids[name], "aynı katmanda çakışma")] + [
            (fast_ids[o], "çakışma: " + caption(o)) for o in MOSAIC_TYPES if o != name and o in fast_ids]
        pairs = ", ".join(f"{_q(i)}, {_q(label)}" for i, label in targets)
        fast_overlaps = f"coalesce(try(nip_cakisma({_q(fast_ids[name])}, map({pairs})), array()), array())"
    elif name in MOSAIC_TYPES:
        terms.append(_overlap_term("@layer", "aynı katmanda çakışma", same_layer=True))
        for other in MOSAIC_TYPES:
            if other != name and other in refs:
                terms.append(_overlap_term(refs[other], "çakışma: " + caption(other)))

    if (name in MOSAIC_TYPES or name == ROAD_CENTER_TYPE) and PLAN_BOUNDARY_TYPE in refs:
        outside = f"difference($geometry, aggregate({refs[PLAN_BOUNDARY_TYPE]}, 'collect', $geometry))"
        measure = (f"length({outside}) >= {MIN_LINE_LENGTH}" if geometry in _LINES
                   else f"area({outside}) >= {MIN_OVERLAP_AREA}")
        # Plan sınırı henüz çizilmediyse aggregate NULL döner ve kontrol atlanır.
        terms.append(f"CASE WHEN try({measure}, false) THEN 'plan sınırı dışına taşıyor' END")

    if name == ROAD_CENTER_TYPE:
        terms.append(IKINCI_DERECE_REFUJ)

    if name == ROAD_CENTER_TYPE and fast_ids and ROAD_PLATFORM_TYPE in fast_ids:
        terms.append(
            f"CASE WHEN try(nip_platform_orani({_q(fast_ids[ROAD_PLATFORM_TYPE])}), 1) < 0.9 "
            "THEN 'yol platformu üretilmemiş' END"
        )
    elif name == ROAD_CENTER_TYPE and ROAD_PLATFORM_TYPE in refs:
        # Aksın en az %90'ı platform üzerinde olmalı; yalnız başka bir yolun
        # platformunu kesen aks platformsuz sayılır.
        covered = (
            f"length(intersection($geometry, aggregate({refs[ROAD_PLATFORM_TYPE]}, 'collect', $geometry, "
            "filter:=intersects($geometry, geometry(@parent)))))"
        )
        terms.append(
            f"CASE WHEN coalesce(try({covered}, length($geometry)), 0) < 0.9 * length($geometry) "
            "THEN 'yol platformu üretilmemiş' END"
        )

    body = ",\n".join(terms)
    items = f"array_filter(array(\n{body}\n), @element IS NOT NULL)"
    if fast_overlaps:
        items = f"array_cat({items}, {fast_overlaps})"
    return f"nullif(array_to_string({items}, ' | '), '')"


def _is_expression_origin(origin) -> bool:
    """QGIS 3.28 (QgsFields.OriginExpression) ile 3.38+/4 (Qgis.FieldOrigin.Expression) uyumlu."""
    candidates = []
    with suppress(AttributeError):
        candidates.append(Qgis.FieldOrigin.Expression)
    with suppress(AttributeError):
        candidates.append(QgsFields.FieldOrigin.OriginExpression)
    return any(origin == c for c in candidates)


def _remove_check_field(layer: QgsVectorLayer) -> None:
    fields = layer.fields()
    for index in range(fields.count() - 1, -1, -1):
        if fields.at(index).name() == CHECK_FIELD and _is_expression_origin(fields.fieldOrigin(index)):
            layer.removeExpressionField(index)


def apply_checks(layer: QgsVectorLayer, ft: dict, refs: dict, caption=lambda s: s,
                 fast_ids: dict | None = None) -> int:
    """Katmana "Kontrol" sanal alanını, uyarı kısıtını ve tablo vurgusunu kurar.

    Var olan "Kontrol" sanal alanı (örneğin GeoPackage'tan gelen varsayılan stil)
    önce kaldırılır, böylece başvurular bu projedeki katmanlara göre yenilenir.
    Eklenen alanın dizinini döndürür.
    """
    return apply_check_expression(layer, build_check_expression(ft, refs, caption, fast_ids))


def apply_check_expression(layer: QgsVectorLayer, expression: str) -> int:
    """Kontrol ifadesini sanal alan, uyarı kısıtı ve tablo vurgusu olarak kurar."""
    _remove_check_field(layer)
    field = QgsField(CHECK_FIELD, FIELD_STRING, "string")
    index = layer.addExpressionField(expression, field)
    layer.setFieldAlias(index, CHECK_ALIAS)
    layer.setConstraintExpression(
        index,
        f'"{CHECK_FIELD}" IS NULL',
        "Nesnede düzeltilmesi gereken sorun var; ayrıntı ⚠ Kontrol alanında.",
    )
    layer.setFieldConstraint(
        index,
        QgsFieldConstraints.Constraint.ConstraintExpression,
        QgsFieldConstraints.ConstraintStrength.ConstraintStrengthSoft,
    )

    row = QgsConditionalStyle(f'"{CHECK_FIELD}" IS NOT NULL')
    row.setName("NİP kontrol: düzeltilecek")
    row.setBackgroundColor(QColor("#fde2e1"))
    cell = QgsConditionalStyle("@value IS NOT NULL")
    cell.setName("NİP kontrol: düzeltilecek")
    cell.setTextColor(QColor("#9f1d14"))
    font = QFont()
    font.setBold(True)
    cell.setFont(font)
    styles = layer.conditionalStyles()
    styles.setRowStyles([s for s in styles.rowStyles() if s.name() != row.name()] + [row])
    styles.setFieldStyles(CHECK_FIELD, [cell])

    _move_column_first(layer, CHECK_FIELD)
    return index


def _move_column_first(layer: QgsVectorLayer, name: str) -> None:
    config = layer.attributeTableConfig()
    config.update(layer.fields())
    columns = config.columns()
    for position, column in enumerate(columns):
        if column.name == name:
            columns.insert(0, columns.pop(position))
            break
    config.setColumns(columns)
    layer.setAttributeTableConfig(config)


# ---------------------------------------------------------------------------
# Uzamsal dizinli ifade işlevleri (eklenti yüklüyken)
# ---------------------------------------------------------------------------
_TUR_ALANI = "mpyy_tur"
# Bu kadar ve daha çok köşeli geometri (ör. ağ boyu taşıt yolu ya da kaldırım) GEOS'a bir kez
# çevrilip hazırlanır; her nesnede yeniden çevrilip birleştirilmesi Kontrol'ün asıl maliyetiydi.
_BUYUK = 256
# Hazırlanmış geometriyle bulunan ortak alan (m²) ya da platform oranı eşiğe bu kadar yakınsa
# karar ilk yöntemle (geometrilerin kendisiyle) yeniden verilir; sonuç birebir aynı kalır.
_ALAN_PAYI = 0.05
_ORAN_PAYI = 1e-4
# Büyük geometri ızgara hücrelerine (m) bölünüp parça parça saklanır: küçük nesneyle ortak alan,
# büyük geometrinin bütün köşeleri yerine yalnız nesnenin değdiği hücrelerdeki parçalarla bulunur.
_HUCRE = 100.0
_EN_COK_HUCRE = 16
_UST_SEVIYE = 6  # en üst hücre 100 m x 2^6 = 6,4 km: parçalar bu hücrelerden dörde bölünerek iner
# İki geometrinin çakışma kararı saklanır (anahtar: değerlendirilen geometrinin baytları, hedefin fid ve
# geometri sürümü); bir düzenlemede aynı nesne onlarca kez okunur. Bu kadar kayıttan sonra boşaltılır.
_EN_COK_CIFT = 200000
_EN_COK_ANAHTAR_BAYT = 64 * 1024 * 1024  # saklanan kaynak geometri baytlarının üst sınırı
_PLATFORM_ORANI = 0.9  # aksın bundan azı platform üzerindeyse "yol platformu üretilmemiş"

if hasattr(Qgis, "FeatureRequestFlag"):
    _GEOMETRISIZ = Qgis.FeatureRequestFlag.NoGeometry
else:  # QGIS 3.22 - 3.34
    _GEOMETRISIZ = QgsFeatureRequest.Flag.NoGeometry
if hasattr(Qgis, "GeometryType"):
    _POLIGON = Qgis.GeometryType.Polygon
else:  # QGIS 3.22 - 3.28
    from qgis.core import QgsWkbTypes
    _POLIGON = QgsWkbTypes.GeometryType.PolygonGeometry


def _geometrisiz(istek):
    """Geometrisiz okuma bayrağını ekler. setFlags bütün bayrakları değiştirir: setNoAttributes ya da
    setSubsetOfAttributes'tan sonra çağrılırsa alt küme düşer ve Kontrol dahil bütün alanlar okunur."""
    return istek.setFlags(istek.flags() | _GEOMETRISIZ)


def _kose_sayisi(geom) -> int:
    return geom.constGet().nCoordinates() if geom is not None and not geom.isNull() else 0


def _dizine_uygun(kutu) -> bool:
    """Uzamsal dizine konabilecek sınır kutusu: boş geometrinin ters kutusu dizini (QGIS'i) çökertir."""
    degerler = (kutu.xMinimum(), kutu.yMinimum(), kutu.xMaximum(), kutu.yMaximum())
    return all(math.isfinite(v) for v in degerler) and degerler[0] <= degerler[2] and degerler[1] <= degerler[3]


def _kutu_nesnesi(fid, kutu) -> QgsFeature:
    """Dizinden silmek için: sınır kutusu dizine konan kutuyla birebir aynı olan nesne."""
    f = QgsFeature(fid)
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(kutu.xMinimum(), kutu.yMinimum()),
                                              QgsPointXY(kutu.xMaximum(), kutu.yMaximum())]))
    return f


_SIRA = itertools.count(1)  # kayıt kimliği ve geometri sürümleri: bütün kayıtlarda tekil (önbellek anahtarı)


class _Kayit:
    """Bir katmanın (öznitelik alanı başına) dizin kaydı; değişen nesneler tek tek güncellenir."""

    def __init__(self, attribute):
        self.kimlik = next(_SIRA)  # aynı kimlikle yeniden yüklenen katmanın kaydı eskisiyle karışmaz
        self.attribute = attribute
        self.alan_no = -1      # attribute'un alan dizini (attributeValueChanged süzgeci)
        self.tam = True        # bütün katman yeniden okunacak (ilk kez, geri alma, yeniden yükleme, alan değişimi)
        self.bekleyen = {}     # fid -> "oku" (geometri ve değer), "deger" (yalnız değer) ya da "sil"
        self.donem = 0         # tam okuma ve kayıt sayacı: katman yineleyicisinin sırası değişmiş olabilir
        self.sifirla()

    def sifirla(self):
        self.dizin = QgsSpatialIndex()
        self.ham = {}          # fid -> okunan geometri
        self.kutu = {}         # fid -> dizine konan sınır kutusu (okunan geometrinin)
        self.gecerli = {}      # fid -> geçerli geometri; ilk gerektiğinde (geçerliyse kendisi, değilse makeValid)
        self.deger = {}        # fid -> öznitelik değeri
        self.turler = {}       # değer -> {fid} (plan sınırı önbelleği)
        self.surum = {}        # fid -> geometri sürümü (hazırlanmış motor ve hücre parçaları buna bağlı)
        self.ozsurum = {}      # fid -> herhangi bir öznitelik değişimi sayacı (süzgeçli yineleyici sırası)
        self.motor = {}        # fid -> (sürüm, geometri, hazırlanmış GEOS motoru, ızgara hücresi parçaları)
        self.bostan = set()    # geometrisiz okunan nesneler
        self.nullden = set()   # sağlayıcıda geometrisizken düzenlemede geometri verilenler (geri alma sinyalsiz)
        self.taze = None       # ilk yöntemin (bütün katmandan) kuracağı dizin; aday sırası gerektiğinde kurulur
        self.ciftler = {}      # (kaynak geometrisinin baytları, hedef fid) -> (hedefin sürümü, çakışma kararı)

    def _deger_yaz(self, fid, value):
        eski = self.deger.get(fid)
        if isinstance(eski, str) and eski in self.turler:
            self.turler[eski].discard(fid)
        self.deger[fid] = value
        if isinstance(value, str):
            self.turler.setdefault(value, set()).add(fid)

    def ekle(self, fid, geom, value):
        self.cikar(fid)
        self.ham[fid] = geom
        self.surum[fid] = next(_SIRA)
        if self.attribute:
            self._deger_yaz(fid, value)
        kutu = geom.boundingBox()
        if not geom.isEmpty() and _dizine_uygun(kutu):  # boş geometri hiçbir şeyle kesişmez
            dizine_ekle(self.dizin, fid, kutu)
            self.kutu[fid] = kutu

    def deger_degistir(self, fid, value):
        if fid in self.ham:  # geometri aynı: hazırlanmış motor ve hücre parçaları geçerli kalır
            self._deger_yaz(fid, value)

    def cikar(self, fid):
        kutu = self.kutu.pop(fid, None)
        if kutu is not None:
            self.dizin.deleteFeature(_kutu_nesnesi(fid, kutu))
        for sozluk in (self.ham, self.gecerli, self.motor, self.surum):
            sozluk.pop(fid, None)
        if fid in self.deger:
            eski = self.deger.pop(fid)
            if isinstance(eski, str) and eski in self.turler:
                self.turler[eski].discard(fid)

    def gecerli_geometri(self, fid):
        """İlk yöntemle aynı: geometri geçersizse makeValid ile onarılmış hali (fid başına bir kez)."""
        geom = self.gecerli.get(fid)
        if geom is None:
            ham = self.ham.get(fid)
            if ham is None:
                return None
            geom = ham if ham.isGeosValid() else ham.makeValid()
            self.gecerli[fid] = geom
        return geom

    def _motor_kaydi(self, fid):
        kayit = self.motor.get(fid)
        if kayit is None or kayit[0] != self.surum.get(fid):
            geom = self.gecerli_geometri(fid)
            motor = QgsGeometry.createGeometryEngine(geom.constGet())
            motor.prepareGeometry()
            kayit = self.motor[fid] = (self.surum.get(fid), geom, motor, {})
        return kayit

    def hazir_motor(self, fid):
        """Geometrinin hazırlanmış GEOS motoru; geometri değişene kadar saklanır."""
        return self._motor_kaydi(fid)[2]

    def hucreler(self, fid):
        """Büyük geometrinin ızgara hücresi parçaları (hücre -> parça), geometri değişene kadar."""
        return self._motor_kaydi(fid)[3]

    def taze_dizin(self, layer):
        """İlk yöntemin kurduğu dizin: bütün nesneler katmanın okuma sırasıyla, geçerli geometrinin
        kutusuyla. Birden çok etiketin ve eşikteki platform oranının sırası bu dizine bağlıdır."""
        if self.taze is None:
            dizin = QgsSpatialIndex()
            istek = _geometrisiz(QgsFeatureRequest().setNoAttributes())
            for feature in layer.getFeatures(istek):
                geom = self.gecerli_geometri(feature.id())
                if geom is None or geom.isEmpty():
                    continue
                kutu = geom.boundingBox()
                if _dizine_uygun(kutu):
                    dizine_ekle(dizin, feature.id(), kutu)
            self.taze = dizin
        return self.taze


class _LayerIndex:
    """Katman başına uzamsal dizin ve geometri önbelleği.

    Düzenleme tamponundaki (kaydedilmemiş) nesneler de dizine girer. Nesneler
    özniteliksiz okunur, bu yüzden hedefteki "Kontrol" alanı hesaplanmaz. Katman
    sinyalleri değişen nesneleri işaretler; bir sonraki sorguda yalnız onlar yeniden
    okunur (önceden her değişiklikte bütün katman okunup her geometri doğrulanıyordu).
    Geometri doğrulaması (isGeosValid) nesne ilk kez gerektiğinde yapılır ve saklanır.
    Geri alma, yeniden yükleme ve alan değişiminde katman baştan okunur.
    """

    def __init__(self):
        self._kayitlar = {}   # (katman kimliği, öznitelik) -> _Kayit
        self._wired = {}      # katman kimliği -> bağlanan katman nesnesinin adresi

    def _kayitlari(self, lid):
        return [k for (kid, _a), k in self._kayitlar.items() if kid == lid]

    def _isaretle(self, lid, fidler, islem):
        for k in self._kayitlari(lid):
            for fid in fidler:
                k.ozsurum[fid] = k.ozsurum.get(fid, 0) + 1
                if islem == "deger":
                    if k.attribute is None or k.bekleyen.get(fid) in ("oku", "sil"):
                        continue
                k.bekleyen[fid] = islem

    def _oznitelik(self, lid, fid, idx):
        for k in self._kayitlari(lid):
            k.ozsurum[fid] = k.ozsurum.get(fid, 0) + 1
            if k.attribute is not None and idx == k.alan_no and k.bekleyen.get(fid) not in ("oku", "sil"):
                k.bekleyen[fid] = "deger"

    def _kaydedilen_degerler(self, lid, degisen):
        for k in self._kayitlari(lid):
            for fid, degerler in degisen.items():
                k.ozsurum[fid] = k.ozsurum.get(fid, 0) + 1
                if k.attribute is not None and k.alan_no in degerler and k.bekleyen.get(fid) not in ("oku", "sil"):
                    k.bekleyen[fid] = "deger"

    def _kaydedildi(self, lid):
        for k in self._kayitlari(lid):
            k.donem += 1          # eklenen ve değişen nesneler artık sağlayıcının sırasında
            k.nullden.clear()     # geri alma yığını boşaldı
            k.taze = None

    def _degisti(self, lid):
        # Sağlayıcıda geometrisi olmayan nesnenin düzenlemede verilen geometrisi geri alınınca
        # QGIS geometryChanged yaymaz; böyle nesneler her değişiklikte yeniden okunur.
        for k in self._kayitlari(lid):
            for fid in k.nullden:
                if fid not in k.bekleyen:
                    k.bekleyen[fid] = "oku"

    def _dirty(self, layer_id):
        for k in self._kayitlari(layer_id):
            k.tam = True

    def _forget(self, layer_id):
        for key in [key for key in self._kayitlar if key[0] == layer_id]:
            self._kayitlar.pop(key, None)
        self._wired.pop(layer_id, None)
        _PLAN.unut(layer_id)

    def _wire(self, layer):
        lid = layer.id()
        adres = sip.unwrapinstance(layer)
        if self._wired.get(lid) == adres:
            return
        self._forget(lid)  # aynı kimlikle yeniden yüklenen katman: eski kayıtlar başka nesnenindi
        self._wired[lid] = adres
        layer.featureAdded.connect(lambda fid, lid=lid: self._isaretle(lid, (fid,), "oku"))
        layer.featureDeleted.connect(lambda fid, lid=lid: self._isaretle(lid, (fid,), "sil"))
        layer.geometryChanged.connect(lambda fid, _g, lid=lid: self._isaretle(lid, (fid,), "oku"))
        layer.attributeValueChanged.connect(lambda fid, idx, _v, lid=lid: self._oznitelik(lid, fid, idx))
        layer.committedFeaturesAdded.connect(
            lambda _l, nesneler, lid=lid: self._isaretle(lid, [f.id() for f in nesneler], "oku"))
        layer.committedFeaturesRemoved.connect(lambda _l, fidler, lid=lid: self._isaretle(lid, list(fidler), "sil"))
        layer.committedGeometriesChanges.connect(lambda _l, geoms, lid=lid: self._isaretle(lid, list(geoms), "oku"))
        layer.committedAttributeValuesChanges.connect(
            lambda _l, degisen, lid=lid: self._kaydedilen_degerler(lid, degisen))
        layer.afterCommitChanges.connect(lambda lid=lid: self._kaydedildi(lid))
        layer.layerModified.connect(lambda lid=lid: self._degisti(lid))
        for signal in (layer.afterRollBack, layer.editCommandDestroyed, layer.dataChanged, layer.updatedFields,
                       layer.subsetStringChanged, layer.attributeAdded, layer.attributeDeleted):
            signal.connect(lambda *_a, lid=lid: self._dirty(lid))
        layer.willBeDeleted.connect(lambda lid=lid: self._forget(lid))

    @staticmethod
    def _istek(layer, k):
        istek = QgsFeatureRequest()
        if k.attribute:
            istek.setSubsetOfAttributes([k.attribute], layer.fields())
        else:
            istek.setNoAttributes()
        return istek

    def kayit(self, layer, attribute) -> _Kayit:
        """Katmanın güncel kaydı: bekleyen değişiklikler okunmuş, gerekirse katman baştan okunmuş."""
        self._wire(layer)
        key = (layer.id(), attribute)
        k = self._kayitlar.get(key)
        if k is None:
            k = self._kayitlar[key] = _Kayit(attribute)
        if k.tam:
            self._tam_oku(layer, k)
        elif k.bekleyen:
            self._bekleyeni_oku(layer, k)
        return k

    def _tam_oku(self, layer, k):
        # featureCount() her katman için ayrı SQLite bağlantısı açar; 88 katmanlı resmî
        # şemada Windows dosya sınırına dayanır. Bu yüzden yalnız okunur, sayılmaz.
        istek = self._istek(layer, k)
        k.sifirla()
        k.alan_no = layer.fields().indexOf(k.attribute) if k.attribute else -1
        for feature in layer.getFeatures(istek):
            if not feature.hasGeometry():
                k.bostan.add(feature.id())
                continue
            k.ekle(feature.id(), feature.geometry(), feature.attribute(k.attribute) if k.attribute else None)
        k.tam = False
        k.bekleyen = {}
        k.donem += 1

    def _bekleyeni_oku(self, layer, k):
        bekleyen, k.bekleyen = k.bekleyen, {}
        k.taze = None
        try:
            oku = [fid for fid, islem in bekleyen.items() if islem == "oku"]
            for fid, islem in bekleyen.items():
                if islem == "sil":
                    k.cikar(fid)
                    k.bostan.discard(fid)
                    k.nullden.discard(fid)
            if oku:
                gorulen = set()
                for feature in layer.getFeatures(self._istek(layer, k).setFilterFids(oku)):
                    fid = feature.id()
                    gorulen.add(fid)
                    if not feature.hasGeometry():
                        k.cikar(fid)
                        k.bostan.add(fid)
                        continue
                    if fid in k.bostan:
                        k.bostan.discard(fid)
                        k.nullden.add(fid)
                    k.ekle(fid, feature.geometry(), feature.attribute(k.attribute) if k.attribute else None)
                for fid in oku:
                    if fid not in gorulen:
                        k.cikar(fid)
                        k.bostan.discard(fid)
            deger = [fid for fid, islem in bekleyen.items() if islem == "deger" and fid in k.ham]
            if deger:
                istek = _geometrisiz(QgsFeatureRequest().setFilterFids(deger).setSubsetOfAttributes(
                    [k.attribute], layer.fields()))
                for feature in layer.getFeatures(istek):
                    k.deger_degistir(feature.id(), feature.attribute(k.attribute))
        except Exception:
            k.tam = True  # işlenemeyen değişiklik kalmasın: bir sonraki sorguda katman baştan okunur
            raise

    def clear(self):
        self._kayitlar.clear()


_INDEX = _LayerIndex()

# Yol ağı gibi toplu geometri yazımlarında Kontrol hesapları askıya alınır: her
# changeGeometry nesneyi bütün alanlarıyla (Kontrol sanal alanı dahil) okuyabilir.
_ASKIDA = [0]
# Ultra hızlı taslak kipinde kullanıcı düzeyi duraklatma: öznitelik tablosu ve form
# 0 ms GEOS yüküyle açılır; Plan Denetimi / e-Plan denetimi kontrol_etkin() ile gerçek çalışır.
_DURAKLAT = [0]


def _duraklatildi() -> bool:
    return bool(_ASKIDA[0] or _DURAKLAT[0])


def kontrol_duraklatildi_mi() -> bool:
    return bool(_DURAKLAT[0])


def kontrol_duraklat(acik: bool) -> None:
    _DURAKLAT[0] = 1 if acik else 0


@contextlib.contextmanager
def kontrol_etkin():
    """Duraklatılmış Kontrol işlevlerini blok boyunca geçici olarak etkinleştirir."""
    onceki = _DURAKLAT[0]
    _DURAKLAT[0] = 0
    try:
        yield
    finally:
        _DURAKLAT[0] = onceki


@contextlib.contextmanager
def kontrolleri_askiya_al():
    _ASKIDA[0] += 1
    try:
        yield
    finally:
        _ASKIDA[0] -= 1


def _main_thread_layer(layer_id):
    layer = QgsProject.instance().mapLayer(str(layer_id))
    if not isinstance(layer, QgsVectorLayer):
        return None
    if QThread.currentThread() is not layer.thread():
        return None  # katman başka iş parçacığından okunamaz; kontrol bu maddeyi atlar
    return layer


def _source_geometry(feature):
    if feature is None or not feature.hasGeometry():
        return None
    geom = feature.geometry()
    if geom.isEmpty():
        return None
    return geom if geom.isGeosValid() else geom.makeValid()


class _Kaynak:
    """Değerlendirilen nesnenin geçerli geometrisi; hazırlanmış motoru ilk gerektiğinde kurulur.

    Büyük geometri (ağ boyu platformun kendi Kontrol'ü) dizindeki nesnenin kendisiyse, motoru ve
    hücre parçaları dizinden alınır: her değerlendirmede yeniden kurulmaz.
    """

    def __init__(self, geom, anahtar, motor=None, hucreler=None):
        self.geom = geom
        self.anahtar = anahtar  # okunan geometrinin baytları (çift kararı önbelleği)
        self.buyuk = _kose_sayisi(geom) >= _BUYUK
        self.hucreler = {} if hucreler is None else hucreler
        self._motor = motor

    def motor(self):
        if self._motor is None:
            self._motor = QgsGeometry.createGeometryEngine(self.geom.constGet())
            self._motor.prepareGeometry()
        return self._motor


_ANAHTARLAR = {}  # geometri baytları -> tek nesne: çift önbelleğinde anahtarlar kimlikle karşılaştırılır
_ANAHTAR_BAYT = [0]


def _anahtar(bayt):
    """Aynı baytlara her okumada aynı nesneyi verir (büyük geometride her aramada bayt karşılaştırılmaz)."""
    nesne = _ANAHTARLAR.get(bayt)
    if nesne is None:
        if _ANAHTAR_BAYT[0] + len(bayt) > _EN_COK_ANAHTAR_BAYT:
            _ANAHTARLAR.clear()  # bellek sınırı: eski geometrilerin kararları da bırakılır
            _ANAHTAR_BAYT[0] = 0
            for kayit in _INDEX._kayitlar.values():
                kayit.ciftler.clear()
            _PLAN.sonuclari_birak()
        nesne = _ANAHTARLAR[bayt] = bayt
        _ANAHTAR_BAYT[0] += len(bayt)
    return nesne


def _kaynak(feature, k=None):
    """_source_geometry ile aynı geometri (geçerli değilse makeValid), _Kaynak olarak; yoksa None.

    Büyük geometri dizindeki nesnenin kendisiyse (aynı baytlar) doğrulaması, motoru ve hücre
    parçaları dizinden alınır: ağ boyu platformun kendi Kontrol'ü her okumada yeniden kurulmaz.
    """
    if feature is None or not feature.hasGeometry():
        return None
    ham = feature.geometry()
    if ham.isEmpty():
        return None
    anahtar = _anahtar(ham.asWkb().data())
    fid = feature.id()
    if k is not None and fid in k.ham and _kose_sayisi(ham) >= _BUYUK and anahtar == k.ham[fid].asWkb().data():
        return _Kaynak(k.gecerli_geometri(fid), anahtar, k.hazir_motor(fid), k.hucreler(fid))
    return _Kaynak(ham if ham.isGeosValid() else ham.makeValid(), anahtar)


def _cakisir(kaynak, k, fid) -> bool:
    """Hedef nesneyle ortak alan en az MIN_OVERLAP_AREA mı (ilk yöntemle aynı karar).

    Küçük geometrilerde yöntem aynıdır. Biri büyükse (ağ boyu platform) ortak alan, büyük
    geometri GEOS'a her nesnede yeniden çevrilmeden hazırlanmış motorla bulunur; eşiğe çok
    yakın ya da hesaplanamayan sonuçta karar ilk yöntemle verilir.
    """
    other = k.gecerli_geometri(fid)
    if other is None:
        return False
    if _kose_sayisi(other) >= _BUYUK:
        motor = k.hazir_motor(fid)
        if not motor.intersects(kaynak.geom.constGet()):
            return False
        alan = _hucreli_alan(motor, k.hucreler(fid), kaynak.geom)
    elif kaynak.buyuk:
        motor = kaynak.motor()
        if not motor.intersects(other.constGet()):
            return False
        alan = _hucreli_alan(motor, kaynak.hucreler, other)
    else:
        if not kaynak.motor().intersects(other.constGet()):
            return False
        return kaynak.geom.intersection(other).area() >= MIN_OVERLAP_AREA
    if alan is not None:
        if alan <= MIN_OVERLAP_AREA - _ALAN_PAYI:
            return False
        if alan >= MIN_OVERLAP_AREA + _ALAN_PAYI:
            return True
    return kaynak.geom.intersection(other).area() >= MIN_OVERLAP_AREA


_YOK = object()
_BOS_PARCA = (QgsGeometry(), QgsRectangle(), None)


def _cakisir_sakli(kaynak, k, fid) -> bool:
    """_cakisir kararı, iki geometri değişmedikçe saklanır: karar yalnız iki geometriye bağlıdır."""
    if kaynak.anahtar is None:
        return _cakisir(kaynak, k, fid)
    anahtar = (kaynak.anahtar, fid)
    surum = k.surum.get(fid)
    kayit = k.ciftler.get(anahtar)
    if kayit is not None and kayit[0] == surum:
        return kayit[1]
    karar = _cakisir(kaynak, k, fid)
    if len(k.ciftler) >= _EN_COK_CIFT:
        k.ciftler.clear()
    k.ciftler[anahtar] = (surum, karar)
    return karar


def _hucre(motor, hucreler, seviye, i, j):
    """Büyük geometrinin (seviye, i, j) ızgara hücresine düşen parçası: (geometri, kutu, motor) ya da None.

    Hücre kenarı _HUCRE x 2^seviye metredir. Parça bir üst hücrenin parçasından kesilir (en üstte
    geometrinin kendisinden); böylece bütün hücreler geometrinin köşelerinin her hücrede yeniden
    taranması yerine dörtlü ağaçla çıkar. Kesişimler sağlamdır (OverlayNG); hesaplanamazsa None.
    """
    anahtar = (seviye, i, j)
    parca = hucreler.get(anahtar, _YOK)
    if parca is not _YOK:
        return parca
    boyut = _HUCRE * (1 << seviye)
    kutu = QgsRectangle(i * boyut, j * boyut, (i + 1) * boyut, (j + 1) * boyut)
    if seviye >= _UST_SEVIYE:
        kaynak = motor
    else:
        ust = _hucre(motor, hucreler, seviye + 1, i >> 1, j >> 1)
        if ust is None or ust[0].isEmpty() or not ust[1].intersects(kutu):
            hucreler[anahtar] = ust if ust is None or ust[0].isEmpty() else _BOS_PARCA
            return hucreler[anahtar]
        kaynak = ust[2]
    hucre = QgsGeometry.fromRect(kutu)  # constGet() geçici geometriye işaret etmesin: değişkende tutulur
    sonuc = kaynak.intersection(hucre.constGet())
    if sonuc is None:
        parca = None
    else:
        geom = QgsGeometry(sonuc)
        parca = (geom, geom.boundingBox(), QgsGeometry.createGeometryEngine(geom.constGet()) if not geom.isEmpty() else None)
    hucreler[anahtar] = parca
    return parca


def _hucreli_kesit(motor, hucreler, kucuk):
    """Büyük geometriyle (hazırlanmış motoru ve hücre parçaları) küçük geometrinin kesit parçaları.

    Yalnız küçük geometrinin değdiği ızgara hücrelerindeki parçalarla kesişilir; hücre parçaları
    büyük geometriden bir kez çıkarılıp saklanır. Hücre sayısı çoksa kesit doğrudan bulunur.
    Hesaplanamazsa None (karar ilk yöntemle verilir).
    """
    kutu = kucuk.boundingBox()
    i0, i1 = math.floor(kutu.xMinimum() / _HUCRE), math.floor(kutu.xMaximum() / _HUCRE)
    j0, j1 = math.floor(kutu.yMinimum() / _HUCRE), math.floor(kutu.yMaximum() / _HUCRE)
    if (i1 - i0 + 1) * (j1 - j0 + 1) > _EN_COK_HUCRE:
        kesit = motor.intersection(kucuk.constGet())
        return None if kesit is None else [QgsGeometry(kesit)]
    kesitler = []
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            parca = _hucre(motor, hucreler, 0, i, j)
            if parca is None:
                return None
            if parca[0].isEmpty() or not parca[1].intersects(kutu):
                continue  # parça küçük geometrinin kutusuna değmiyor: ortak nokta yok
            kesit = kucuk.intersection(parca[0])
            if kesit.isNull():
                return None
            kesitler.append(kesit)
    return kesitler


def _hucreli_alan(motor, hucreler, kucuk):
    """Büyük geometriyle küçük geometrinin ortak alanı (hücreler alanı paylaşmaz); hesaplanamazsa None."""
    kesitler = _hucreli_kesit(motor, hucreler, kucuk)
    return None if kesitler is None else sum(kesit.area() for kesit in kesitler)


def _kaplanan_oran(geom, k, parcalar, ilk_parcalar):
    """Çizginin parçalar (yol platformu) üzerinde kalan uzunluk oranı (0-1).

    İlk yöntem parçaları her çizgide birleştiriyordu (ağ boyu platformda aks başına yüzlerce
    milisaniye). Çizgiyi tek başına kaplayan parça varsa oran 1'dir; yoksa çizginin her
    parçadaki kesiti hazırlanmış motorla (büyük parçada yalnız aksın değdiği hücrelerde) bulunur.
    0,9 eşiğine çok yakın ya da hesaplanamayan sonuçta oran ilk yöntemle (ilk parçalar listesinin
    birleşimiyle) hesaplanır.
    """
    uzunluk = geom.length()
    cizgi = geom.constGet()
    kesitler = []
    for fid in parcalar:
        motor = k.hazir_motor(fid)
        if not motor.intersects(cizgi):
            continue
        if motor.contains(cizgi):
            return 1.0
        if _kose_sayisi(k.gecerli_geometri(fid)) >= _BUYUK:
            kesit = _hucreli_kesit(motor, k.hucreler(fid), geom)
        else:
            kesit = motor.intersection(cizgi)
            kesit = None if kesit is None else [QgsGeometry(kesit)]
        if kesit is None:
            kesitler = None
            break
        kesitler.extend(kesit)
    if kesitler is not None:
        oran = 0.0
        if kesitler:
            birlesim = QgsGeometry.unaryUnion(kesitler)  # hücre sınırında bölünen ya da çakışan kesitler birleşir
            oran = None if birlesim.isNull() else min(1.0, birlesim.length() / uzunluk)
        if oran is not None and abs(oran - _PLATFORM_ORANI) > _ORAN_PAYI:
            return oran
    return min(1.0, geom.intersection(QgsGeometry.unaryUnion(ilk_parcalar())).length() / uzunluk)


def _ilk_yontemle(ifade, context, **degiskenler):
    """İfadeyi önbelleksiz, QGIS'in kendi işlevleriyle değerlendirir (ana iş parçacığı dışında,
    düzenlenen katalogda). Sonuç, eklentinin önbelleğini kullanmayan ifadeninkiyle aynıdır."""
    ctx = QgsExpressionContext(context) if context is not None else QgsExpressionContext()
    if degiskenler:
        scope = QgsExpressionContextScope()
        for ad, deger in degiskenler.items():
            scope.setVariable(ad, deger)
        ctx.appendScope(scope)
    e = QgsExpression(ifade)
    e.prepare(ctx)
    sonuc = e.evaluate(ctx)
    if e.hasEvalError():
        raise ValueError(e.evalErrorString())
    return sonuc


def plan_disi_olcusu(alan_ref: str, tur: str = PLAN_BOUNDARY_TYPE) -> str:
    """Birleşik şemada yerleşik işlevlerle: nesnenin plan sınırı dışındaki alanı en az 1 m² mi
    (sınır yoksa NULL). Eklentisiz açılan stilde ve önbellek kullanılamadığında bu ifade çalışır."""
    plan = f"aggregate({alan_ref}, 'collect', $geometry, filter:=\"{_TUR_ALANI}\" = '{tur}')"
    return f"try(area(difference($geometry, {plan})) >= {MIN_OVERLAP_AREA}, false)"


def katalog_degeri_ifadesi(katalog_ref: str, anahtar: str, alan: str) -> str:
    """Yerleşik işlevlerle katalog satırının alanı (anahtar bir ifade)."""
    return f"attribute(get_feature({katalog_ref}, 'anahtar', {anahtar}), {_q(alan)})"


class _PlanSiniri:
    """Birleşik şemada plan onama sınırının birleşimi (aggregate 'collect' ile aynı geometri).

    Anahtarı sınır nesnelerinin kimlik ve sürümleridir; sınır çizilince, taşınınca, silinince ya
    da türü değişince yeniden kurulur. Diğer nesnelerin düzenlenmesi önbelleği bozmaz.
    """

    def __init__(self):
        self._onbellek = {}  # (katman kimliği, tür) -> (anahtar, sınır, hazırlanmış motor ya da None, sonuçlar)

    def al(self, layer, tur):
        k = _INDEX.kayit(layer, _TUR_ALANI)
        anahtar = (k.kimlik, k.donem,
                   frozenset((f, k.surum.get(f), k.ozsurum.get(f, 0)) for f in k.turler.get(tur, ())))
        kayit = self._onbellek.get((layer.id(), tur))
        if kayit is not None and kayit[0] == anahtar:
            return kayit[1], kayit[2], kayit[3]
        # aggregate'in okuduğu gibi: aynı süzgeç, aynı sıra (düzenlenen sınır nesneleri önce)
        istek = QgsFeatureRequest().setNoAttributes().setFilterExpression(f"\"{_TUR_ALANI}\" = {_q(tur)}")
        sinir = QgsGeometry.collectGeometry([f.geometry() for f in layer.getFeatures(istek)
                                             if not f.geometry().isNull()])
        motor = None
        if not sinir.isNull() and not sinir.isEmpty() and sinir.isGeosValid():
            motor = QgsGeometry.createGeometryEngine(sinir.constGet())
            motor.prepareGeometry()
        sonuclar = {}  # nesne geometrisinin baytları -> sonuç (bu sınırla; sınır değişince boşalır)
        self._onbellek[(layer.id(), tur)] = (anahtar, sinir, motor, sonuclar)
        return sinir, motor, sonuclar

    def sonuclari_birak(self):
        for kayit in self._onbellek.values():
            kayit[3].clear()

    def unut(self, layer_id):
        for key in [key for key in self._onbellek if key[0] == layer_id]:
            self._onbellek.pop(key, None)

    def clear(self):
        self._onbellek.clear()


class _Katalog:
    """Plan fonksiyonu kataloğunun satırları (anahtar -> alanlar); katalog değişince yeniden okunur."""

    def __init__(self):
        self._onbellek = {}  # katman kimliği -> (satırlar, ilk yöntem gereken anahtarlar; None: hep ilk yöntem)
        self._wired = {}

    def _unut(self, lid):
        self._onbellek.pop(lid, None)

    def _wire(self, layer):
        lid = layer.id()
        adres = sip.unwrapinstance(layer)
        if self._wired.get(lid) == adres:
            return
        self._onbellek.pop(lid, None)
        self._wired[lid] = adres
        for signal in (layer.featureAdded, layer.featureDeleted, layer.attributeValueChanged, layer.geometryChanged,
                       layer.committedFeaturesAdded, layer.committedFeaturesRemoved,
                       layer.committedAttributeValuesChanges, layer.afterCommitChanges, layer.afterRollBack,
                       layer.dataChanged, layer.updatedFields, layer.subsetStringChanged):
            signal.connect(lambda *_a, lid=lid: self._unut(lid))
        layer.willBeDeleted.connect(lambda lid=lid: (self._unut(lid), self._wired.pop(lid, None)))

    def al(self, layer):
        self._wire(layer)
        kayit = self._onbellek.get(layer.id())
        if kayit is None:
            satirlar, ilk = {}, set()
            adlar = layer.fields().names()
            ai = layer.fields().indexOf("anahtar")
            if ai >= 0:
                for f in layer.getFeatures(_geometrisiz(QgsFeatureRequest())):
                    anahtar = f.attribute(ai)
                    if anahtar is None or (hasattr(anahtar, "isNull") and anahtar.isNull()):
                        continue
                    if not isinstance(anahtar, str):
                        ilk = None  # sayısal anahtar: get_feature'ın karşılaştırmasına bırakılır
                        break
                    if anahtar in satirlar:
                        ilk.add(anahtar)  # aynı anahtar iki kez: get_feature hangisini döndürürse o
                        continue
                    satirlar[anahtar] = dict(zip(adlar, f.attributes()))
            kayit = self._onbellek[layer.id()] = (satirlar, ilk)
        return kayit

    def clear(self):
        self._onbellek.clear()


_PLAN = _PlanSiniri()
_KATALOG = _Katalog()


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=True, referenced_columns=[], handlesnull=True)
def nip_cakisma(self_id, targets, feature, parent):
    """<h3>nip_cakisma(kendi_katman_kimliği, map(hedef_kimlik, etiket, ...))</h3>
    Nesneyle ortak alanı en az 1 m² olan nesne bulunan hedef katmanların etiketlerini
    dizi olarak döndürür. Kendi katmanında nesnenin kendisi atlanır. PLN3113 NİP eklentisi."""
    if _duraklatildi() or not targets:
        return []
    # İş parçacığı ve katman denetimi geometri hazırlığından önce: ana iş parçacığı dışında
    # bütün hedefler atlanır, sonuç boş dizidir.
    hedefler = [(layer_id, label, _main_thread_layer(layer_id)) for layer_id, label in dict(targets).items()]
    if all(layer is None for _i, _e, layer in hedefler):
        return []
    if feature is None or not feature.hasGeometry() or feature.geometry().isEmpty():
        return []
    kendi = next((layer for layer_id, _e, layer in hedefler
                  if layer is not None and str(layer_id) == str(self_id)), None)
    kaynak = _kaynak(feature, _INDEX.kayit(kendi, None) if kendi is not None else None)
    bbox = kaynak.geom.boundingBox()
    found = []
    for layer_id, label, layer in hedefler:
        if layer is None:
            continue
        k = _INDEX.kayit(layer, None)
        own = str(layer_id) == str(self_id)
        for fid in k.dizin.intersects(bbox):
            if own and fid == feature.id():
                continue
            if _cakisir_sakli(kaynak, k, fid):
                found.append(label)
                break
    return found


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=True, referenced_columns=[], handlesnull=True)
def nip_platform_orani(platform_id, feature, parent):
    """<h3>nip_platform_orani(platform_katman_kimliği)</h3>
    Çizginin hedef poligon katmanı (yol platformu) üzerinde kalan uzunluk oranı (0-1).
    PLN3113 NİP eklentisi."""
    if _duraklatildi():
        return 1.0
    layer = _main_thread_layer(platform_id)
    if layer is None:
        return None
    geom = _source_geometry(feature)
    if geom is None or geom.length() <= 0:
        return None
    k = _INDEX.kayit(layer, None)
    bbox = geom.boundingBox()
    parcalar = [fid for fid in k.dizin.intersects(bbox) if fid in k.ham]
    if not parcalar:
        return 0.0
    return _kaplanan_oran(geom, k, parcalar,
                          lambda: [k.gecerli_geometri(f) for f in k.taze_dizin(layer).intersects(bbox)])


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=True, referenced_columns=["mpyy_tur"], handlesnull=True)
def nip_cakisma_tur(layer_id, mosaic_csv, feature, parent):
    """<h3>nip_cakisma_tur(alan_katman_kimliği, 'TürA,TürB,...')</h3>
    Birleşik şemada: nesnenin türü listedeyse, listedeki türlerden ortak alanı en az
    1 m² olan nesneler için "çakışma: Tür" etiketleri. PLN3113 NİP eklentisi."""
    if _duraklatildi():
        return []
    turler = set(str(mosaic_csv).split(","))
    kendi = feature.attribute(_TUR_ALANI) if feature is not None else None
    if kendi not in turler:
        return []
    layer = _main_thread_layer(layer_id)
    if layer is None:
        return []
    if feature is None or not feature.hasGeometry() or feature.geometry().isEmpty():
        return []
    k = _INDEX.kayit(layer, _TUR_ALANI)
    kaynak = _kaynak(feature, k)
    bbox = kaynak.geom.boundingBox()
    bulunan = {}
    for fid in k.dizin.intersects(bbox):
        if fid == feature.id() or k.deger.get(fid) not in turler:
            continue
        if _cakisir_sakli(kaynak, k, fid):
            tur = k.deger[fid]
            bulunan[fid] = "aynı türde çakışma" if tur == kendi else "çakışma: " + _tur_adi(tur)
    found = list(dict.fromkeys(bulunan.values()))
    if len(found) > 1:
        # Etiketlerin sırası ilk yöntemin, bütün katmandan kurulan dizinin aday sırasıdır.
        found = list(dict.fromkeys(bulunan[fid] for fid in k.taze_dizin(layer).intersects(bbox) if fid in bulunan))
    return found


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=True, referenced_columns=[], handlesnull=True)
def nip_platform_orani_tur(layer_id, tur, feature, parent):
    """<h3>nip_platform_orani_tur(alan_katman_kimliği, 'DigerYolNesneleri')</h3>
    Çizginin, alan katmanındaki verilen türden poligonlar üzerinde kalan uzunluk oranı."""
    if _duraklatildi():
        return 1.0
    layer = _main_thread_layer(layer_id)
    if layer is None:
        return None
    geom = _source_geometry(feature)
    if geom is None or geom.length() <= 0:
        return None
    k = _INDEX.kayit(layer, _TUR_ALANI)
    bbox = geom.boundingBox()
    parcalar = [f for f in k.dizin.intersects(bbox) if k.deger.get(f) == tur and f in k.ham]
    if not parcalar:
        return 0.0
    return _kaplanan_oran(geom, k, parcalar, lambda: [
        k.gecerli_geometri(f) for f in k.taze_dizin(layer).intersects(bbox) if k.deger.get(f) == tur])


def _gecerli_mi(geom, feature, layer) -> bool:
    """isGeosValid; büyük geometri dizindeki nesnenin kendisiyse dizinin doğrulaması kullanılır."""
    if _kose_sayisi(geom) >= _BUYUK:
        k = _INDEX.kayit(layer, _TUR_ALANI)
        fid = feature.id()
        if fid in k.ham and geom.asWkb() == k.ham[fid].asWkb():
            return k.gecerli_geometri(fid) is k.ham[fid]
    return geom.isGeosValid()


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=True, referenced_columns=[], handlesnull=True)
def nip_plan_disi_tur(layer_id, tur, feature, parent, context):
    """<h3>nip_plan_disi_tur(alan_katman_kimliği, 'PlanSiniri')</h3>
    Birleşik şemada: nesnenin, alan katmanındaki verilen türden nesnelerin (plan onama sınırı)
    dışında kalan alanı en az 1 m² mi; sınır yoksa NULL. Sınırın birleşimi bir kez kurulur.
    PLN3113 NİP eklentisi."""
    if _DURAKLAT[0]:
        return None
    layer = _main_thread_layer(layer_id)
    if layer is None:  # başka iş parçacığı ya da katman yok: yerleşik aggregate ile
        return _ilk_yontemle(plan_disi_olcusu(_q(layer_id), str(tur)), context)
    geom = feature.geometry() if feature is not None else QgsGeometry()
    if geom.isNull():
        return None
    sinir, motor, sonuclar = _PLAN.al(layer, str(tur))
    if sinir.isNull():
        return None  # sınır çizilmemiş: kontrol atlanır
    anahtar = _anahtar(geom.asWkb().data())  # sonuç yalnız iki geometriye bağlıdır
    if anahtar in sonuclar:
        return sonuclar[anahtar]
    if motor is not None and _gecerli_mi(geom, feature, layer) and motor.contains(geom.constGet()):
        sonuc = False  # tümüyle sınırın içinde: dışarıda kalan alan yok
    else:
        fark = geom.difference(sinir)
        sonuc = None if fark.isNull() or fark.type() != _POLIGON else fark.area() >= MIN_OVERLAP_AREA
    sonuclar[anahtar] = sonuc
    return sonuc


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=False, referenced_columns=[], handlesnull=True)
def nip_katalog(katalog_id, anahtar, alan, feature, parent, context):
    """<h3>nip_katalog(katalog_kimliği, anahtar, alan)</h3>
    attribute(get_feature(katalog, 'anahtar', anahtar), alan) ile aynı değer; katalog her
    okumada sorgulanmaz, bir kez okunur. PLN3113 NİP eklentisi."""
    layer = _main_thread_layer(katalog_id)
    satirlar, ilk = _KATALOG.al(layer) if layer is not None and not layer.isEditable() else ({}, None)
    if ilk is None or not isinstance(anahtar, str) or anahtar in ilk:
        return _ilk_yontemle(katalog_degeri_ifadesi(_q(katalog_id), "@nip_anahtar", str(alan)), context,
                             nip_anahtar=anahtar)
    satir = satirlar.get(anahtar)
    return None if satir is None else satir.get(str(alan))


# İş parçacığı başına türün zorunlu alan ifadeleri (QgsExpression iş parçacıkları arasında paylaşılmaz).
# Hazırlanmış ifade sütun başvurularının alan sırasını saklar; eski planda Yolorta alanları sondadır ve
# aynı oturumda (ya da aynı projede) yeni ve eski plan birlikte olabilir. Bu yüzden ifade anahtarında
# alan dizilimi de vardır ve her dizilim için ifade o bağlamla ayrı hazırlanır.
_EKSIK = threading.local()


def _alan_dizilimi(alanlar) -> int:
    """Alan kümesinin bu iş parçacığındaki dizilim numarası (aynı adlar aynı sırada: aynı numara).
    Aynı katmanın bağlamları alan kümesini paylaştığından son kümeyle eşitlik hemen döner; adlar yalnız
    başka katmana geçilince ya da alanlar değişince okunur."""
    son = getattr(_EKSIK, "son", None)
    if son is not None and son[0] == alanlar:
        return son[1]
    dizilimler = getattr(_EKSIK, "dizilimler", None)
    if dizilimler is None:
        dizilimler = _EKSIK.dizilimler = {}
    no = dizilimler.setdefault(tuple(alanlar.names()), len(dizilimler))
    _EKSIK.son = (alanlar, no)
    return no


@qgsfunction(args="auto", group="PLN3113 NİP", usesgeometry=False, handlesnull=True)
def nip_eksik_tur(sinif, feature, parent, context):
    """<h3>nip_eksik_tur('alan')</h3>
    Birleşik şemada nesnenin türünün boş bırakılmış zorunlu alanları ("eksik: Ad" etiketleri).
    Kontrol ifadesindeki türe göre maddelerin aynısıdır; yalnız nesnenin türününkiler değerlendirilir.
    PLN3113 NİP eklentisi."""
    if _DURAKLAT[0]:
        return []
    tur = feature.attribute(_TUR_ALANI) if feature is not None else None
    if not isinstance(tur, str):
        return []  # tür boşsa hiçbir türün maddesi uymaz
    ifadeler = getattr(_EKSIK, "ifadeler", None)
    if ifadeler is None:
        ifadeler = _EKSIK.ifadeler = {}
    alanlar = context.fields() if context is not None else feature.fields()
    anahtar = (str(sinif), tur, _alan_dizilimi(alanlar))
    e = ifadeler.get(anahtar, _YOK)
    if e is _YOK:
        from .nip_birlesik import _eksik_ifadesi
        metin = _eksik_ifadesi(str(sinif), tur)
        e = None
        if metin:
            e = QgsExpression(metin)
            if context is not None:
                e.prepare(context)  # sütunlar bu dizilime göre çözülür
        ifadeler[anahtar] = e
    if e is None:
        return []
    sonuc = e.evaluate(context)
    if e.hasEvalError():
        raise ValueError(e.evalErrorString())
    return sonuc


def _tur_adi(tur):
    from .nip_birlesik import tur_etiketi
    return tur_etiketi(tur)


def _caption(code):
    import re
    text = re.sub(r"(?<=[a-zçğıöşü0-9])(?=[A-ZÇĞİÖŞÜ])", " ", str(code))
    return re.sub(r"(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])", " ", text).strip()


_ISLEVLER = (nip_cakisma, nip_platform_orani, nip_cakisma_tur, nip_platform_orani_tur, nip_plan_disi_tur, nip_katalog,
             nip_eksik_tur)


def register_functions():
    """Eklenti yüklenirken çağrılır; unload sonrası yeniden yüklemede işlevleri geri kaydeder."""
    for func in _ISLEVLER:
        if not QgsExpression.isFunctionName(func.name()):
            QgsExpression.registerFunction(func)


def unregister_functions():
    for name in ("nip_cakisma", "nip_platform_orani", "nip_cakisma_tur", "nip_platform_orani_tur",
                 "nip_plan_disi_tur", "nip_katalog", "nip_eksik_tur"):
        if QgsExpression.isFunctionName(name):
            QgsExpression.unregisterFunction(name)
    _INDEX.clear()
    _ANAHTARLAR.clear()
    _ANAHTAR_BAYT[0] = 0
    _PLAN.clear()
    _KATALOG.clear()
    _DURAKLAT[0] = 0

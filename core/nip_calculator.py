# -*- coding: utf-8 -*-
"""1/5000 NİP Nüfus, Donatı, Kamu-Özel, DOP ve Ulaşım Hesaplama Motoru.

PLN3113 - NİP Analiz Stüdyosu (Türkiye geneli; Tire yalnız örnek ön ayardır)
"""
from __future__ import annotations

from qgis.core import (
    QgsCoordinateTransform,
    QgsCsException,
    QgsDistanceArea,
    QgsFeature,
    QgsFields,
    QgsGeometry,
    QgsWkbTypes
)

from .kullanim_sinifi import dop_taninmadi_mi
from .kullanim_sinifi import dop_turu as kullanim_dop_turu
from .kullanim_sinifi import ek2_kategorisi, karma_mi, konut_kademesi, taninir_mi, tur_bul
from .plan_bilancosu import (
    IC_YOL_SINIFLARI,
    KARMA_KADEME_ALANI,
    KARMA_PAY_ALANI,
    KONUT_TURLERI,
    KonutAdasi,
    ada_etiketi,
    ada_uyarilari,
    dagit,
    karma_konut_adasi,
    karma_pay_uyarisi,
    karma_uyarisi,
    yerel_donati_mi,
)
from .statu import statu_mu
from .tire_constants import (
    resolve_nip_density,
    MPYY_DONATI_STANDARTLARI,
    get_employment_for_function,
    get_trips_for_function,
    clean_key,
    norm_tr,
    OZEL_TAHSIS_ANAHTARLAR,
    DOP_DISI_ANAHTARLAR,
    DOP_YASAL_SINIR_YUZDE,
    dop_orani_hesapla,
    dop_uygunluk_metni,
    ek2_degerlendir,
    ek2_nufus_grubu_etiketi,
    ek2_standart,
    EK2_YESIL_KAMU_DOP_ASGARI_YUZDE,
)

# Projede elipsoit tanımlı değilken ("NONE") QgsDistanceArea düzlemsel ölçer;
# coğrafi veride alanlar derece² olur (TRAPS §5.8/§5.13). Sabit elipsoit kullanılır.
ELIPSOIT_YER_TUTUCULARI = ("", "NONE", "UNDEFINED")
VARSAYILAN_ELIPSOIT = "EPSG:7030"  # WGS 84 elipsoidi
VARSAYILAN_TAHMINI_YOL_PAYI = 0.18
DOP_YASAL_SINIR = DOP_YASAL_SINIR_YUZDE
FONKSIYONSUZ_DOP_TURU = "FONKSİYONSUZ (HESAP DIŞI)"

#: Plan onama sınırını kesen adaların sayılma kipleri (sinir_modu -> ad), Processing aracındaki sırayla. Panel,
#: Processing aracı, uyarılar ve raporlar adı buradan alır.
SINIR_KIPLERI = {
    "clip": "Sınırla kırp",
    "intersect": "Sınıra değenlerin tamamı",
    "within": "Yalnız tamamı içeride olanlar",
    "centroid": "Ağırlık merkezi içeride olanlar",
}
SINIR_KIPI_ACIKLAMALARI = {
    "clip": "Sınırı aşan adanın yalnız içteki parçası hesaba girer.",
    "intersect": "Sınıra değen adanın tamamı hesaba girer, kesilmez.",
    "within": "Sınırı aşan ada hesaba girmez.",
    "centroid": "Ağırlık merkezi sınır içinde olan adanın tamamı hesaba girer, öteki girmez.",
}
ONERILEN_SINIR_KIPI = "clip"


class HesapIptalEdildi(Exception):
    """Kullanıcı işlemi iptal etti; hiçbir çıktı yazılmamalıdır."""


def build_distance_area(crs, transform_context, project_ellipsoid=None):
    """Kaynak KRS için her zaman elipsoit üzerinde ölçen bir QgsDistanceArea döndürür.

    Sıra: projenin elipsoidi (tanımlıysa) -> KRS'nin kendi elipsoidi -> EPSG:7030.
    Dönüş: (QgsDistanceArea, kullanılan_elipsoit, sabit_elipsoit_kullanildi_mi)
    """
    da = QgsDistanceArea()
    da.setSourceCrs(crs, transform_context)
    adaylar = [project_ellipsoid or "", crs.ellipsoidAcronym() if crs.isValid() else ""]
    for ell in adaylar:
        ell = (ell or "").strip()
        if ell.upper() in ELIPSOIT_YER_TUTUCULARI:
            continue
        da.setEllipsoid(ell)
        if da.willUseEllipsoid():
            return da, ell, False
    da.setEllipsoid(VARSAYILAN_ELIPSOIT)
    return da, VARSAYILAN_ELIPSOIT, True


def ensure_ellipsoidal(distance_area, transform_context=None):
    """Elipsoit kullanmayan bir QgsDistanceArea'yı KRS elipsoidi / EPSG:7030 ile değiştirir.

    Dönüş: (QgsDistanceArea, uyarı_metni_veya_None)
    """
    if distance_area is None or distance_area.willUseEllipsoid():
        return distance_area, None
    crs = distance_area.sourceCrs()
    if transform_context is None:
        from qgis.core import QgsProject
        transform_context = QgsProject.instance().transformContext()
    da, ell, _ = build_distance_area(crs, transform_context)
    uyari = None
    if crs.isValid() and crs.isGeographic():
        uyari = ("Proje elipsoidi tanımsız ('NONE'): coğrafi veride alanlar derece² olacaktı; "
                 f"alanlar {ell} elipsoidi üzerinde m² olarak ölçüldü.")
    return da, uyari


def metre_birimli_mi(crs) -> bool:
    """KRS'nin harita birimi metre mi? (coğrafi ve feet KRS'ler False)."""
    if crs is None or not crs.isValid() or crs.isGeographic():
        return False
    try:
        from qgis.core import Qgis
        metre = Qgis.DistanceUnit.Meters
    except AttributeError:  # QGIS < 3.30
        from qgis.core import QgsUnitTypes
        metre = QgsUnitTypes.DistanceUnit.DistanceMeters
    return crs.mapUnits() == metre


def transform_layer_geometries(layer, target_crs, transform_context, istek=None):
    """Katman geometrilerini hedef KRS'ye dönüştürür. Dönüş: (geometriler, başarısız_sayısı).

    ``istek``: QgsFeatureRequest (ör. birleşik şemanın çizgi katmanında yalnız yol aksları)."""
    xform = None
    if layer.crs().isValid() and target_crs.isValid() and layer.crs() != target_crs:
        xform = QgsCoordinateTransform(layer.crs(), target_crs, transform_context)
    geoms, basarisiz = [], 0
    for f in (layer.getFeatures(istek) if istek is not None else layer.getFeatures()):
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        g = QgsGeometry(g)
        if xform is not None:
            try:
                g.transform(xform)
            except QgsCsException:
                basarisiz += 1
                continue
        geoms.append(g)
    return geoms, basarisiz


# Yol platformu poligonlarının fonksiyon adları (MPYY Yol Çiz: TAŞIT YOLU, KALDIRIM, REFÜJ;
# resmî şemada DigerYolNesneTip kodları). Ada değil yol alanıdır: kamu kesintisine yol olarak girer.
YOL_POLIGONU_ANAHTARLARI = {"tasityolu", "kaldirim", "refuj", "digeryolnesneleri", "yolplatformu"}


def yol_poligonu_mu(fonksiyon) -> bool:
    """Fonksiyon adı bir yol platformu parçasını mı (taşıt yolu, kaldırım, refüj) gösteriyor?"""
    return clean_key(str(fonksiyon or "")) in YOL_POLIGONU_ANAHTARLARI


# Yol platformunun parçaları (MPYY DigerYolNesneTip kodları ve Ek-1e adları)
YOL_PARCALARI = (("TasitYolu", "Taşıt yolu"), ("Refuj", "Refüj"), ("Kaldirim", "Kaldırım"))
_YOL_PARCA_ANAHTARI = {"tasityolu": "TasitYolu", "refuj": "Refuj", "kaldirim": "Kaldirim"}


def yol_parca_turu(deger) -> str | None:
    """Fonksiyon adından ya da DigerYolNesneTip kodundan parça türü: TasitYolu, Refuj, Kaldirim."""
    return _YOL_PARCA_ANAHTARI.get(clean_key(str(deger or "")))


def yol_kirilim_satirlari(dop: dict, nufus: int = 0) -> list:
    """DOP tablosunda yol alanının altına taşıt yolu, refüj ve kaldırım satırları.

    Yalnız yol alanı çizilmiş platformdan ölçüldüyse; satır: (ad, m², ha, plan alanına %, açıklama).
    """
    kirilim = dop.get("yol_kirilim") or {}
    if not kirilim:
        return []
    from .arayuz import sayi, yuzde
    plan = max(1.0, dop.get("toplam_plan_alani_m2") or 0.0)
    yol = max(1.0, sum(kirilim.values()))
    satirlar = []
    for kod, ad in YOL_PARCALARI + (("belirsiz", "Türü belirsiz platform"),):
        m2 = kirilim.get(kod, 0.0)
        if kod == "belirsiz" and m2 < 0.5:
            continue
        aciklama = f"Yol platformunun {yuzde(m2 / yol * 100.0, 1)}'i"
        if kod == "Kaldirim" and nufus:
            aciklama += f"; kişi başı {sayi(m2 / nufus, 2)} m²"
        if kod == "belirsiz":
            aciklama = "DigerYolNesneTip ya da fonksiyonu boş platform parçası"
        satirlar.append((f"   {ad}", round(m2, 2), round(m2 / 10000.0, 2), round(m2 / plan * 100.0, 2), aciklama))
    return satirlar


def measure_road_polygons(layer, target_crs, transform_context, distance_area, sinir_geom=None,
                          kirilim: dict | None = None):
    """Yol platformu poligonlarının alanı (m²); sınır verilirse sınır içinde kalan kısmı.

    Birleşik şemanın alan katmanında yalnız mpyy_tur = 'DigerYolNesneleri' sayılır; resmî
    şemanın DigerYolNesneleri tablosunda bütün nesneler. Çakışan parçalar bir kez sayılır.
    ``kirilim`` verilirse parça türüne (DigerYolNesneTip: TasitYolu, Refuj, Kaldirim; yoksa
    "belirsiz") göre alanlar ona yazılır.
    Dönüş: (alan_m2, nesne_sayisi, uyarılar)
    """
    uyarilar = []
    if layer is None:
        return 0.0, 0, uyarilar
    tur_idx = layer.fields().indexOf("mpyy_tur")
    tip_idx = layer.fields().indexOf("DigerYolNesneTip")
    if tur_idx >= 0:
        from qgis.core import QgsFeatureRequest
        istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'DigerYolNesneleri'")
        nesneler = [f for f in layer.getFeatures(istek) if f.hasGeometry()]
    else:
        nesneler = [f for f in layer.getFeatures() if f.hasGeometry()]
    kaynak = [f.geometry() for f in nesneler]
    turler = [(yol_parca_turu(f.attribute(tip_idx)) if tip_idx >= 0 else None) or "belirsiz" for f in nesneler]
    geoms = []
    if layer.crs() != target_crs:
        from qgis.core import QgsCoordinateTransform
        donusum = QgsCoordinateTransform(layer.crs(), target_crs, transform_context)
        basarisiz = 0
        donen_turler = []
        for g, tur in zip(kaynak, turler):
            g = QgsGeometry(g)
            try:
                g.transform(donusum)
                geoms.append(g)
                donen_turler.append(tur)
            except Exception:
                basarisiz += 1
        turler = donen_turler
        uyarilar.append(f"Yol poligonları {layer.crs().authid()} -> {target_crs.authid()} KRS'sine dönüştürüldü.")
        if basarisiz:
            uyarilar.append(f"{basarisiz} yol poligonu ada KRS'sine dönüştürülemedi ve atlandı.")
    else:
        geoms = [QgsGeometry(g) for g in kaynak]
    cift = [(g.makeValid(), t) for g, t in zip(geoms, turler) if g is not None and not g.isEmpty()]
    geoms = [g for g, _t in cift]
    if not geoms:
        uyarilar.append(f"{layer.name()} katmanında yol platformu poligonu bulunamadı.")
        return 0.0, 0, uyarilar

    def olc(parcalar):
        birlesik = QgsGeometry.unaryUnion(parcalar)
        if sinir_geom is not None and not sinir_geom.isEmpty():
            birlesik = birlesik.intersection(sinir_geom)
        return distance_area.measureArea(birlesik) if distance_area else birlesik.area()
    alan = olc(geoms)
    if kirilim is not None:
        for tur in sorted(set(t for _g, t in cift)):
            kirilim[tur] = kirilim.get(tur, 0.0) + olc([g for g, t in cift if t == tur])
    return alan, len(geoms), uyarilar


def yol_alani_aciklamasi(dop: dict) -> str:
    """DOP tablosunda yol alanının nereden geldiği."""
    kaynak = dop.get("yol_kaynagi")
    if kaynak == "poligon":
        return f"Çizilmiş yol platformu poligonları ({dop.get('yol_poligon_adet', 0) or 'ayrı katman'})"
    if kaynak == "sinir_boslugu" or (kaynak is None and not dop.get("tahmini")):
        return "Plan Sınırı - İmar Adaları Boşluğu"
    pay = (dop.get("tahmini_yol_payi") or 0.0) * 100.0
    return f"Tahmini: harice ayrılanlar dışındaki adaların %{pay:.0f}'i (sınır ya da yol poligonu gerekli)"


def _aks_istegi(yol_layer):
    """Birleşik şemanın çizgi katmanında (mpyy_tur alanı var) yalnız yol aksları (Yolorta) okunur: ada
    kenarı ve öbür çizgiler yol uzunluğuna ve iç yol payına girmez."""
    if yol_layer is None or yol_layer.fields().indexOf("mpyy_tur") < 0:
        return None
    from qgis.core import QgsFeatureRequest
    return QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'Yolorta'")


def plan_yolortasi(katman, project=None):
    """Ada katmanı projedeki MPYY planının ada katmanıysa (birleşik şemanın alan katmanı ya da resmî şemanın
    ada katmanları) planın yol aksı katmanı: birleşik şemada çizgi katmanı (Yolorta nesneleri _aks_istegi ile
    süzülür), resmî şemada Yolorta. Yol aksı kutusu boş bırakılınca iç yol payı buradan alınır: NİP & DOP
    nüfusu plan bilançosuyla aynı çıkar. Plan katmanı değilse ya da yol katmanı yoksa None."""
    if katman is None:
        return None
    from qgis.core import QgsProject

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .mpyy_road import _alt
    project = project or QgsProject.instance()
    try:
        plan = {_alt(k).id() for k in pa.ada_katmanlari(project)}
    except (AttributeError, RuntimeError, ValueError):
        return None
    if katman.id() not in plan:
        return None
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik or yollar.get("Yolorta") is None:
        return None
    return _alt(yollar["Yolorta"])


def ic_yol_orani(yol_layer, ic_yol_siniflari=IC_YOL_SINIFLARI):
    """Yol platformunun iç yol (ikinci derece yol) payı, aksların uzunluk x genişlik ağırlığıyla.

    Plan bilançosuyla aynı kural (Ek-1e açıklama 1: brüt yapı alanına iç yollar girer): YolTip'i boş aks
    ikinci derece (iç yol) sayılır; YolGenisligi'ı olmayan aks ağırlık almaz.
    Dönüş: (oran ya da ağırlık yoksa None, tipi boş aks sayısı).
    """
    if yol_layer is None:
        return None, 0
    alanlar = yol_layer.fields()
    i_tip, i_gen = alanlar.indexOf("YolTip"), alanlar.indexOf("YolGenisligi")
    agirlik, tipsiz = {}, 0
    istek = _aks_istegi(yol_layer)
    for f in (yol_layer.getFeatures(istek) if istek is not None else yol_layer.getFeatures()):
        if not f.hasGeometry():
            continue
        try:
            w = float(f.attribute(i_gen) or 0.0) if i_gen >= 0 else 0.0
        except (TypeError, ValueError):
            w = 0.0
        tip = f.attribute(i_tip) if i_tip >= 0 else None
        if tip is None or (hasattr(tip, "isNull") and tip.isNull()) or str(tip).strip() in ("", "NULL"):
            tip, tipsiz = "2DereceYol", tipsiz + 1
        agirlik[str(tip)] = agirlik.get(str(tip), 0.0) + f.geometry().length() * w
    toplam = sum(agirlik.values())
    if toplam <= 0:
        return None, tipsiz
    return sum(v for t, v in agirlik.items() if t in ic_yol_siniflari) / toplam, tipsiz


def prepare_boundary_and_roads(target_crs, transform_context, distance_area,
                               sinir_layer=None, yol_layer=None):
    """Plan onama sınırını ve yol akslarını ada katmanının KRS'sine taşır (dock da kullanabilir).

    Dönüş: (sinir_geom_veya_None, yol_uzunlugu_m, uyarılar)
    """
    uyarilar = []
    sinir_geom = None
    if sinir_layer is not None:
        geoms, bas = transform_layer_geometries(sinir_layer, target_crs, transform_context)
        if bas:
            uyarilar.append(f"Plan onama sınırının {bas} geometrisi ada KRS'sine dönüştürülemedi ve atlandı.")
        if geoms:
            sinir_geom = QgsGeometry.unaryUnion(geoms)
        if sinir_layer.crs() != target_crs:
            uyarilar.append(
                f"Plan onama sınırı {sinir_layer.crs().authid()} -> {target_crs.authid()} KRS'sine dönüştürüldü.")
    yol_uzunlugu_m = 0.0
    if yol_layer is not None:
        geoms, bas = transform_layer_geometries(yol_layer, target_crs, transform_context, _aks_istegi(yol_layer))
        if bas:
            uyarilar.append(f"Yol katmanının {bas} geometrisi ada KRS'sine dönüştürülemedi ve atlandı.")
        for g in geoms:
            yol_uzunlugu_m += distance_area.measureLength(g) if distance_area else g.length()
        if yol_layer.crs() != target_crs:
            uyarilar.append(
                f"Yol aksları {yol_layer.crs().authid()} -> {target_crs.authid()} KRS'sine dönüştürüldü.")
    return sinir_geom, yol_uzunlugu_m, uyarilar


class FonksiyonSutunuHatasi(ValueError):
    """Seçili fonksiyon sütununun değerleri plan fonksiyonu olarak tanınmadı (büyük olasılıkla yanlış
    sütun: kimlik, ada numarası ...). Hesap sonuç üretmeden durur."""


# Konut alanlarının kademe kodu alanları (birleşik ve resmî şema) ve kavşak adası işareti
KONUT_KOD_ALANLARI = tuple(KONUT_TURLERI.values())  # GelismeKonutAlaniYogunluk, MevcutKonutYogunluk
KAVSAK_ALANI = "KavsakTuru"  # plan_araclari.KAVSAK_ALANI: kavşak adası iç yoldur (plan bilançosu)
ASGARI_TANINAN_PAY = 0.5  # panel ve algoritma: alanın yarısından azı tanınırsa koşu reddedilir


def ada_dop_sinifi(fonk_val: str, tur_val=None, dop_rules: dict | None = None) -> tuple:
    """Bir adanın (DOP durumu, DOP türü, DOP kuralına uymadı mı): kurallar tablosu (``dop_rules``, norm_tr ya da ham
    ad anahtarlı) varsa onun seçimi, yoksa kullanim_sinifi.dop_turu. NİP & DOP motoru ve İrdeleme ada künyesi
    aynı işlevi kullanır."""
    dop_rules = dop_rules or {}
    dop_rule = (dop_rules.get(norm_tr(fonk_val)) or dop_rules.get(fonk_val)) if fonk_val else None
    if not fonk_val:
        # Fonksiyonu seçilmemiş ada ne kamu ne özeldir: DOP kesintisine ve tahsise girmez.
        return "DOP İÇİ", FONKSIYONSUZ_DOP_TURU, False
    if dop_rule is not None:
        if not dop_rule.get("include", True):
            return "DOP DIŞI", "DOP DIŞI (HARİÇ)", False
        custom_turu = dop_rule.get("dop_turu")
        if custom_turu and "HARİÇ" not in custom_turu.upper() and "HARIC" not in norm_tr(custom_turu):
            return "DOP İÇİ", custom_turu, False
        varsayilan = kullanim_dop_turu(fonk_val, tur_val)
        return "DOP İÇİ", varsayilan if varsayilan != "DOP DIŞI (HARİÇ)" else "DOP İÇİ - KAMU (KESİNTİ)", False
    dop_turu = kullanim_dop_turu(fonk_val, tur_val)
    return ("DOP DIŞI" if dop_turu == "DOP DIŞI (HARİÇ)" else "DOP İÇİ", dop_turu,
            dop_taninmadi_mi(fonk_val, tur_val))


def ada_istihdam(fonk_str: str, alan_m2: float, kategori: str = "", emp_rules: dict | None = None) -> int:
    """Adanın tahmini istihdamı: kurallar tablosu (``emp_rules``) ya da varsayılan (get_employment_for_function)."""
    emp_rules = emp_rules or {}
    emp_rule = (emp_rules.get(norm_tr(fonk_str)) or emp_rules.get(fonk_str)) if fonk_str else None
    if emp_rule is not None:
        if not emp_rule.get("include", True):
            return 0
        c_std = emp_rule.get("m2_per_worker")
        c_eff = emp_rule.get("eff", 1.0)
        if c_std and c_std > 0:
            return max(0, int((alan_m2 * c_eff) / c_std))
    return get_employment_for_function(fonk_str, alan_m2, kategori)


def ada_yolculuk(fonk_str: str, alan_m2: float, kategori: str = "", trip_rules: dict | None = None) -> tuple:
    """Adanın günlük (araç, yaya) yolculuğu: kurallar tablosu (``trip_rules``) ya da varsayılan
    (get_trips_for_function)."""
    trip_rules = trip_rules or {}
    tr_rule = (trip_rules.get(norm_tr(fonk_str)) or trip_rules.get(fonk_str)) if fonk_str else None
    if tr_rule is None:
        return get_trips_for_function(fonk_str, alan_m2, kategori)
    inc_arac = tr_rule.get("include_arac", True)
    inc_yaya = tr_rule.get("include_yaya", True)
    r_arac = tr_rule.get("rate_arac")
    r_yaya = tr_rule.get("rate_yaya")
    def_arac, def_yaya = get_trips_for_function(fonk_str, alan_m2, kategori)
    units = alan_m2 / 100.0
    arac = round(units * r_arac, 1) if (inc_arac and r_arac is not None) else (def_arac if inc_arac else 0.0)
    yaya = round(units * r_yaya, 1) if (inc_yaya and r_yaya is not None) else (def_yaya if inc_yaya else 0.0)
    return arac, yaya


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _pozitif(v) -> bool:
    """YogunlukDeger girilmiş mi (sıfırdan büyük sayı)?"""
    try:
        return not _bos(v) and float(v) > 0
    except (TypeError, ValueError):
        return False


def _poligon_parcalari(g):
    """Kesişimin poligon parçaları; sınır çizgisine değen çizgi ve nokta parçaları atılır.

    Ada sınıra bir kenarıyla da değiyorsa kesişim GeometryCollection (poligon + çizgi) döner; poligon
    parçası sınır içindeki gerçek ada parçasıdır, atılmamalıdır. Poligon yoksa None.
    """
    if g is None or g.isEmpty():
        return None
    if g.type() == QgsWkbTypes.GeometryType.PolygonGeometry:
        return g
    parcalar = [p for p in g.asGeometryCollection()
                if not p.isEmpty() and p.type() == QgsWkbTypes.GeometryType.PolygonGeometry]
    if not parcalar:
        return None
    return parcalar[0] if len(parcalar) == 1 else QgsGeometry.collectGeometry(parcalar)


class NipCalculatorEngine:
    """NİP Plan ve Fiziki Mevcut Durum adalarında nüfus, donatı, Kamu-Özel dengesi, DOP ve ulaşım hesaplamalarını yürütür."""

    OZEL_TAHSIS_ANAHTARLAR = OZEL_TAHSIS_ANAHTARLAR
    DOP_DISI_ANAHTARLAR = DOP_DISI_ANAHTARLAR

    @staticmethod
    def calculate(
        features: list[QgsFeature],
        source_fields: QgsFields,
        fonksiyon_col: str,
        projeksiyon_nufus: int | None = 65000,
        distance_area: QgsDistanceArea = None,
        sinir_geom: QgsGeometry | None = None,
        yol_uzunlugu_m: float = 0.0,
        rules_config: dict | None = None,
        secondary_fonk_col: str = "",
        analysis_mode: str = "nip",
        sinir_modu: str = "clip",
        kirsal_nufus: int = 0,
        kiyas_referanslari: dict | None = None,
        tahmini_yol_payi: float = VARSAYILAN_TAHMINI_YOL_PAYI,
        yol_alani_m2: float = 0.0,
        yol_kirilim_m2: dict | None = None,
        feedback=None,
        ek2_nufus: int | None = None,
        ic_yol_orani: float | None = None,
        katman_turu: str | None = None,
        asgari_taninan_pay: float | None = None,
    ) -> tuple[list[dict], dict]:
        """Tüm öznitelikleri, Kamu-Özel dengesini, DOP ve kent karakter tablolarını üretir.

        Nüfus plan bilançosuyla aynı hesaptır (MPYY Ek-1e açıklama 1): konut adasının Ek-1e yoğunluk
        kademesi (kod alanı, YogunlukDeger ya da fonksiyon adı; plan_bilancosu.kademe) brüt yapı alanıyla
        çarpılır. Brüt yapı alanı = konut adası + yerel donatı (Ek-2 kategorileri, kent ölçekliler hariç)
        ve iç yolun (kavşak adaları ve çizilmiş yol platformunun ikinci derece yol payı) konut alanına
        oranla dağıtılan payı (plan_bilancosu.dagit). Ticaret-konut gibi karma kullanımlara MPYY kademe
        vermez: nüfusa katılmaz.

        projeksiyon_nufus: plan hedef yılı nüfusu; None ya da 0 girilmedi demektir (hedefe göre kişi
            başı alan ve Ek-2 durumu hesaplanmaz).
        kirsal_nufus: NİP nüfusuna eklenen kırsal nüfus (varsayılan 0, Türkiye geneli).
        kiyas_referanslari: tarihsel nüfus kıyas satırları (varsayılan yok; Tire örneği
            için tire_constants.NUFUS_KIYAS_ONAYARLARI["tire"]).
        tahmini_yol_payi: plan onama sınırı yokken yol alanı tahmini (harice ayrılanlar dışındaki adaların
            toplamına oran).
        yol_alani_m2: ayrı bir katmandan ölçülmüş yol platformu alanı (measure_road_polygons).
            Ada katmanındaki TAŞIT YOLU / KALDIRIM / REFÜJ poligonları da ada sayılmaz, buna
            eklenir. Ölçülen yol alanı varsa yol alanı sınır boşluğundan ya da tahminden değil
            bu poligonlardan alınır.
        yol_kirilim_m2: ayrı katmandaki platformun parça türlerine göre alanı (measure_road_polygons
            kirilim); ada katmanındaki parçalarla birlikte DOP özetinde "yol_kirilim" olur.
        ek2_nufus: MPYY EK-2 nüfus grubunu belirleyen ilçe projeksiyon nüfusu (EK-2 Açıklama 1,
            karar K4). Verilmezse hedef + kırsal nüfus.
        ic_yol_orani: çizilmiş yol platformunun iç yol payı (ic_yol_orani(yol aksları)); None ise
            platformdan brüt yapı alanına pay verilmez.
        katman_turu: resmî şemada katmanın MPYY türü (mpyy_tur alanı yoksa).
        asgari_taninan_pay: verilirse (ör. 0,5), değeri dolu adaların alanının bu payından azı bilinen
            bir fonksiyona eşleşirse FonksiyonSutunuHatasi yükseltilir.
        feedback: iptal denetimi; iptal edilirse HesapIptalEdildi yükseltilir.
        """
        rules_config = rules_config or {}
        uyarilar = []
        distance_area, el_uyari = ensure_ellipsoidal(distance_area)
        if el_uyari:
            uyarilar.append(el_uyari)
        elenen = {"bos_geometri": 0, "sifir_alan": 0, "sinir_disi": 0, "fonksiyonu_bos": 0, "statu": 0}
        dop_rules = rules_config.get("dop", {})
        emp_rules = rules_config.get("employment", {})
        trip_rules = rules_config.get("trips", {})
        hedef = int(projeksiyon_nufus or 0)
        hedef_var = hedef > 0

        # 1. Alan ve Fonksiyon Ön Taraması
        parsed_items = []
        taninmayan_dop = []  # hiçbir DOP kuralına uymayan, varsayılan olarak kamu sayılan fonksiyonlar

        sinir_kullanildi = (sinir_geom is not None and not sinir_geom.isEmpty())
        sinir_stats = {
            "aktif": sinir_kullanildi,
            "mod": sinir_modu,
            "sinir_modu": sinir_modu,
            "toplam_girdi": len(features),
            "toplam_girdi_ada": len(features),
            "tamamen_icinde": 0,
            "kesisen_kirpilan": 0,
            "kesisen_dahil": 0,
            "kesisen_elenen": 0,
            "kesisen_islenen": 0,
            "sinir_disi_elenen": 0,
            "isleme_alinan": 0,
            "islenen_ada_sayisi": 0
        }

        yol_poligon_m2 = 0.0
        yol_poligon_adet = 0
        yol_kirilim = {k: float(v) for k, v in (yol_kirilim_m2 or {}).items()}
        idx_fonk = source_fields.indexOf(fonksiyon_col) if fonksiyon_col else -1
        idx_sec = source_fields.indexOf(secondary_fonk_col) if secondary_fonk_col else -1
        idx_grup = source_fields.indexOf("grup_no") if "grup_no" in source_fields.names() else -1
        idx_tur = source_fields.indexOf("mpyy_tur")  # birleşik şema: tür statüyü kesin söyler
        idx_deger = source_fields.indexOf("YogunlukDeger")
        idx_karma_kod = source_fields.indexOf(KARMA_KADEME_ALANI)  # karma alanın kademesi (K6b)
        idx_karma_pay = source_fields.indexOf(KARMA_PAY_ALANI)  # karma alanda konut payı, yüzde
        idx_kod = {ad: source_fields.indexOf(ad) for ad in KONUT_KOD_ALANLARI if source_fields.indexOf(ad) >= 0}
        idx_kavsak = source_fields.indexOf(KAVSAK_ALANI)
        katman_turu = None if _bos(katman_turu) else str(katman_turu)

        def _alan(g):
            return distance_area.measureArea(g) if distance_area else g.area()

        for feat in features:
            if feedback is not None and feedback.isCanceled():
                raise HesapIptalEdildi()
            geom = feat.geometry()
            if not geom or geom.isEmpty():
                elenen["bos_geometri"] += 1
                continue

            # 1.0 Plan Onama Sınırı Filtreleme ve Kırpma / Kesişim Yönetimi
            if sinir_kullanildi:
                if sinir_geom.disjoint(geom):
                    sinir_stats["sinir_disi_elenen"] += 1
                    continue

                if sinir_geom.contains(geom):
                    sinir_stats["tamamen_icinde"] += 1
                else:
                    # Sınırla kısmen kesişiyor (dışarı taşma var)
                    if sinir_modu == "clip":
                        clipped = _poligon_parcalari(geom.intersection(sinir_geom))
                        if clipped is None or _alan(clipped) <= 0.001:
                            sinir_stats["sinir_disi_elenen"] += 1
                            continue
                        geom = clipped
                        sinir_stats["kesisen_kirpilan"] += 1
                        sinir_stats["kesisen_islenen"] += 1
                    elif sinir_modu == "intersect":
                        sinir_stats["kesisen_dahil"] += 1
                        sinir_stats["kesisen_islenen"] += 1
                    elif sinir_modu == "within":
                        sinir_stats["kesisen_elenen"] += 1
                        sinir_stats["sinir_disi_elenen"] += 1
                        continue
                    elif sinir_modu == "centroid":
                        c = geom.centroid()
                        if c and not c.isEmpty() and sinir_geom.contains(c):
                            sinir_stats["kesisen_dahil"] += 1
                            sinir_stats["kesisen_islenen"] += 1
                        else:
                            sinir_stats["sinir_disi_elenen"] += 1
                            continue

            if not geom.isMultipart():
                geom.convertToMultiType()

            sinir_stats["isleme_alinan"] += 1

            # Alan hesapla (elipsoit üzerinde m²; derece² geri dönüşü yok)
            alan_m2 = _alan(geom)

            if alan_m2 <= 0.001:
                elenen["sifir_alan"] += 1
                continue

            alan_ha = alan_m2 / 10000.0

            # Fonksiyon değerini birincil sütundan al; boşsa ikincil (yedek) sütundan tamamla
            fonk_val = ""
            if idx_fonk != -1 and feat[idx_fonk] is not None:
                fonk_val = str(feat[idx_fonk]).strip()

            if not fonk_val and idx_sec != -1 and feat[idx_sec] is not None:
                fonk_val = str(feat[idx_sec]).strip()

            if not fonk_val and idx_grup != -1 and feat[idx_grup] is not None:
                grup_val = str(feat[idx_grup]).strip()
                if "OSB" in grup_val.upper():
                    fonk_val = "Organize Sanayi Bölgesi (OSB)"

            if fonk_val.upper() == "NULL":
                fonk_val = ""
            # Statü (müdahale, sit, koruma, afet, askeri yasak, etaplama ... sınırları) arazi kullanımı değildir:
            # altındaki adalar ayrıca sayılır; DOP'a, nüfusa ve donatıya girmez.
            tur_val = feat[idx_tur] if idx_tur != -1 else katman_turu
            tur_val = None if _bos(tur_val) else str(tur_val)
            if statu_mu(fonk_val, tur_val):
                elenen["statu"] += 1
                continue
            if tur_val == "DigerYolNesneleri" or yol_poligonu_mu(fonk_val):
                yol_poligon_m2 += alan_m2
                yol_poligon_adet += 1
                parca = yol_parca_turu(fonk_val) or "belirsiz"
                yol_kirilim[parca] = yol_kirilim.get(parca, 0.0) + alan_m2
                continue
            if not fonk_val:
                elenen["fonksiyonu_bos"] += 1

            # Tek sınıflama (kullanim_sinifi): konut kademesi, DOP sınıfı ve Ek-2 grubu türe göre
            tur = tur_bul(fonk_val, tur_val)
            kod_alani = KONUT_TURLERI.get(tur)
            if kod_alani in idx_kod:
                kod_val = feat[idx_kod[kod_alani]]
            elif tur is None:
                kod_val = next((feat[i] for i in idx_kod.values() if not _bos(feat[i])), None)
            else:
                # Türü bilinen konut dışı kullanım: fonksiyon değişince formun koruduğu eski kod okunmaz
                kod_val = None
            kod_val = None if _bos(kod_val) else str(kod_val)
            kademe = konut_kademesi(fonk_val, tur_val, kod_val, kod_alani_var=kod_alani in idx_kod) \
                if (fonk_val or kod_val) else None
            deger = feat[idx_deger] if idx_deger != -1 else None
            deger = None if _bos(deger) else deger
            kavsak = idx_kavsak != -1 and not _bos(feat[idx_kavsak])
            kategori = resolve_nip_density(fonk_val)[2]

            # DOP ve Kamu - Özel Sınıflandırması (Kullanıcı Kuralı veya Varsayılan)
            dop_durumu, dop_turu, taninmadi = ada_dop_sinifi(fonk_val, tur_val, dop_rules)
            if taninmadi and fonk_val not in taninmayan_dop:
                taninmayan_dop.append(fonk_val)

            item = {
                "feat": feat,
                "fid": feat.id(),
                "geom": geom,
                "fonk_raw": fonk_val,
                "mpyy_tur": tur,
                "alan_m2": alan_m2,
                "alan_ha": alan_ha,
                "alt_snr": 0.0,
                "ust_snr": 0.0,
                "kategori": kategori,
                "kademe": kademe,
                "deger": deger,
                "karma_kod": None if idx_karma_kod == -1 or _bos(feat[idx_karma_kod]) else str(feat[idx_karma_kod]),
                "karma_pay": None if idx_karma_pay == -1 or _bos(feat[idx_karma_pay]) else feat[idx_karma_pay],
                "dop_durumu": dop_durumu,
                "dop_turu": dop_turu,
                "is_konut": kademe is not None,
                "is_mixed": kademe is None and bool(fonk_val) and karma_mi(fonk_val, tur_val),
                "kavsak": kavsak,
                "yerel_donati": (kademe is None and not kavsak and bool(fonk_val)
                                 and yerel_donati_mi(fonk_val, tur_val)),
                "ada": ada_etiketi(feat),
                "taninan": taninir_mi(fonk_val, tur_val),
                "brut_m2": 0.0,
            }
            parsed_items.append(item)

        # 1.1 Yanlış sütun: değeri dolu adaların alanının yarısından azı bilinen fonksiyona eşleşiyorsa dur
        dolu_m2 = sum(it["alan_m2"] for it in parsed_items if it["fonk_raw"])
        taninan_m2 = sum(it["alan_m2"] for it in parsed_items if it["fonk_raw"] and it["taninan"])
        taninmayan = {}
        for it in parsed_items:
            if it["fonk_raw"] and not it["taninan"]:
                taninmayan[it["fonk_raw"]] = taninmayan.get(it["fonk_raw"], 0.0) + it["alan_m2"]
        taninan_pay = (taninan_m2 / dolu_m2) if dolu_m2 > 0 else None
        if asgari_taninan_pay is not None and parsed_items:
            from .arayuz import yuzde
            sutun = f"'{fonksiyon_col}'" if fonksiyon_col else "seçili"
            if taninan_pay is None:
                raise FonksiyonSutunuHatasi(
                    f"Fonksiyon sütununda ({sutun}) hiç değer yok: bütün adaların fonksiyonu boş. "
                    "Plan fonksiyonlarının yazılı olduğu sütunu seçin.")
            if taninan_pay < asgari_taninan_pay:
                ornek = sorted(taninmayan, key=lambda a: -taninmayan[a])[:8]
                liste = ", ".join(f"'{a}'" for a in ornek) + (" ..." if len(taninmayan) > len(ornek) else "")
                raise FonksiyonSutunuHatasi(
                    f"Fonksiyon sütununun ({sutun}) değerleri plan fonksiyonu olarak tanınmadı: alanın "
                    f"yalnız {yuzde(taninan_pay * 100.0, 0)}'i bilinen bir fonksiyona eşleşti (en az "
                    f"{yuzde(asgari_taninan_pay * 100.0, 0)} gerekli). Eşleşmeyen değerler: {liste}. "
                    "Plan fonksiyonlarının yazılı olduğu sütunu seçin.")

        # 2. Ölçülen yol platformu (iç yol payı brüt yapı alanına girer)
        olculen_yol_m2 = yol_poligon_m2 + max(0.0, float(yol_alani_m2 or 0.0))
        yol_olculdu = olculen_yol_m2 > 0.0

        # 3. Nüfus: brüt yapı alanı x Ek-1e kademesi (plan bilançosuyla aynı: kademe() ve dagit())
        konutlar = []
        karma_eksik = []  # YogunlukDeger'i boş karma alanlar (karar K6)
        yerel_donati_m2 = kavsak_m2 = 0.0
        for item in parsed_items:
            if item["is_konut"]:
                item["konut"] = KonutAdasi(item["fid"], item["fonk_raw"], item["kademe"].kod, item["deger"],
                                           item["alan_m2"], duzeysiz=item["kademe"].duzeysiz, ada=item["ada"])
                konutlar.append(item["konut"])
            elif item["is_mixed"]:
                # K6b: karma alanın konut payı (KonutPayi, boşsa %30) konut gibi pay alır; yoğunluk YogunlukDeger,
                # o da yoksa KarmaKademe (plan bilançosuyla aynı karma_konut_adasi); ikisi de boşsa nüfus 0
                ka = karma_konut_adasi(item["fid"], item["fonk_raw"], item["karma_kod"], item["deger"],
                                       item["karma_pay"], item["alan_m2"], ada=item["ada"])
                if ka is not None:
                    item["konut"] = ka
                    konutlar.append(ka)
                else:
                    karma_eksik.append((item["fonk_raw"], item["ada"]))
            elif item["kavsak"]:
                kavsak_m2 += item["alan_m2"]
            elif item["yerel_donati"]:
                yerel_donati_m2 += item["alan_m2"]
        ic_yol_platform_m2 = olculen_yol_m2 * float(ic_yol_orani) if (yol_olculdu and ic_yol_orani) else 0.0
        pay_m2 = yerel_donati_m2 + kavsak_m2 + ic_yol_platform_m2
        dagit(konutlar, {None: pay_m2} if pay_m2 > 0 else {})
        for item in parsed_items:
            k = item.get("konut")
            if k is None:
                item["alt_nufus"] = item["ust_nufus"] = 0.0
                continue
            item["alt_snr"], item["ust_snr"] = float(k.alt), float(k.ust)
            item["alt_nufus"] = round(k.alt_nufus, 1)
            item["ust_nufus"] = round(k.ust_nufus, 1)
            item["brut_m2"] = k.brut_m2
        toplam_alt_nufus = int(round(sum(k.alt_nufus for k in konutlar)))
        toplam_ust_nufus = int(round(sum(k.ust_nufus for k in konutlar)))
        toplam_konut_alani_ha = sum(k.konut_alani_m2 for k in konutlar) / 10000.0
        toplam_brut_m2 = sum(k.brut_m2 for k in konutlar)
        # Plan bilançosuyla aynı metinler: aynı fonksiyon ve aynı uyarı bir satırda, adalar adlarıyla
        uyarilar.extend(ada_uyarilari(konutlar))
        if karma_eksik:
            uyarilar.append(karma_uyarisi(karma_eksik))
        if karma_pay_uyarisi(konutlar):
            uyarilar.append(karma_pay_uyarisi(konutlar))
        if yol_olculdu and ic_yol_orani is None and konutlar:
            uyarilar.append(
                "Yol aksları (YolTip ve YolGenisligi) verilmediği için çizilmiş yolların iç yol payı brüt "
                "yapı alanına katılmadı; nüfus plan bilançosundakinden az çıkabilir.")

        # 4. İstihdam ve Yolculuk (kurallar tablosu ya da aynı varsayılanlar)
        toplam_plan_alani_ha = 0.0
        for item in parsed_items:
            toplam_plan_alani_ha += item["alan_ha"]
            fonk_str = item["fonk_raw"]
            item["istihdam"] = ada_istihdam(fonk_str, item["alan_m2"], item["kategori"], emp_rules)
            item["gunluk_arac"], item["gunluk_yaya"] = ada_yolculuk(fonk_str, item["alan_m2"], item["kategori"],
                                                                    trip_rules)

        adalar_toplam_m2 = toplam_plan_alani_ha * 10000.0
        adalar_toplam_ha = toplam_plan_alani_ha

        # 5. Donatı Alanları için Kişi Başı Metrekareler
        donati_stats = {cat: 0.0 for cat in MPYY_DONATI_STANDARTLARI}
        donati_ozel_m2 = {cat: 0.0 for cat in MPYY_DONATI_STANDARTLARI}
        yesil_kamu_dop_m2 = 0.0
        stats_fonksiyonlar = {}

        for item in parsed_items:
            fonk = item["fonk_raw"]
            cat = ek2_kategorisi(fonk, item["mpyy_tur"]) if fonk else None
            item["donati_kategori"] = cat

            if cat:
                donati_stats[cat] += item["alan_m2"]
                if "ÖZEL" in item["dop_turu"]:
                    donati_ozel_m2[cat] += item["alan_m2"]
                elif cat == "YESIL_ALAN" and "KAMU" in item["dop_turu"]:
                    yesil_kamu_dop_m2 += item["alan_m2"]
                item["km2_alt_nufus"] = round((item["alan_ha"] * 10000.0) / max(1, toplam_alt_nufus), 4)
                item["km2_ust_nufus"] = round((item["alan_ha"] * 10000.0) / max(1, toplam_ust_nufus), 4)
            else:
                item["km2_alt_nufus"] = None
                item["km2_ust_nufus"] = None

            # Fonksiyon Dağılım İstatistiği
            if fonk not in stats_fonksiyonlar:
                stats_fonksiyonlar[fonk] = {
                    "fonksiyon": fonk,
                    "dop_durumu": item["dop_durumu"],
                    "dop_turu": item["dop_turu"],
                    "adet": 0,
                    "alan_m2": 0.0,
                    "alan_ha": 0.0
                }
            stats_fonksiyonlar[fonk]["adet"] += 1
            stats_fonksiyonlar[fonk]["alan_m2"] += item["alan_m2"]
            stats_fonksiyonlar[fonk]["alan_ha"] += item["alan_ha"]

        # 6. PLAN ONAMA SINIRI, GERÇEK YOL ALANI, KAMU-ÖZEL DENGESİ VE DOP HESABI
        # DOP Dışı Alanlar (Harice Ayrılanlar: Orman, Tarım, Su vb.)
        toplam_dop_disi_m2 = sum(it["alan_m2"] for it in parsed_items if it["dop_durumu"] == "DOP DIŞI")
        tanimsiz_alan_m2 = None
        sinir_kullanildi = False
        sinir_asimi = False
        if sinir_geom is not None and not sinir_geom.isEmpty():
            toplam_plan_alani_m2 = distance_area.measureArea(sinir_geom) if distance_area else sinir_geom.area()
            toplam_plan_alani_ha = toplam_plan_alani_m2 / 10000.0
            # Kesişim ve merkez kiplerinde sınırı aşan adaların tamamı sayılır; çakışan adalar da toplamı
            # şişirir. Toplam sınırdan büyükse yol alanı ve DOP payları anlamsızdır: söylenir.
            sinir_asimi = adalar_toplam_m2 > toplam_plan_alani_m2 * 1.001 + 0.5
            if sinir_asimi:
                from .arayuz import sayi
                uyarilar.append(
                    f"Adaların toplamı plan onama sınırından büyük ({sayi(adalar_toplam_m2)} m² > "
                    f"{sayi(toplam_plan_alani_m2)} m²): sınırı aşan adaların tamamı sayıldı ya da adalar "
                    f"çakışıyor. Yol alanı ve DOP oranı bu durumda güvenilir değil; "
                    f"'{SINIR_KIPLERI[ONERILEN_SINIR_KIPI]}' kipini kullanın ve çakışan adaları düzeltin.")
            if yol_olculdu:
                # Çizilmiş yol platformu: yol alanı poligonlardan; sınırda kalan boşluk ayrıca raporlanır
                hesaplanan_yol_m2 = olculen_yol_m2
                tanimsiz_alan_m2 = max(0.0, toplam_plan_alani_m2 - adalar_toplam_m2 - olculen_yol_m2)
                if tanimsiz_alan_m2 > 0.02 * toplam_plan_alani_m2:
                    from .arayuz import sayi, yuzde
                    oran = tanimsiz_alan_m2 / toplam_plan_alani_m2 * 100.0
                    uyarilar.append(
                        f"Plan onama sınırı içinde ne adaya ne yol platformuna ait {sayi(tanimsiz_alan_m2)} m² "
                        f"({yuzde(oran, 1)}) boşluk var; yol çizilmemiş ya da adalar sınıra kadar uzanmıyor olabilir.")
            else:
                # Plan onama sınırı içindeki imar adaları dışındaki alan net yoldur
                hesaplanan_yol_m2 = max(0.0, toplam_plan_alani_m2 - adalar_toplam_m2)
            sinir_kullanildi = True
        elif yol_olculdu:
            # Sınır yok ama yollar çizilmiş: plan alanı = adalar + yol platformu
            toplam_plan_alani_m2 = adalar_toplam_m2 + olculen_yol_m2
            toplam_plan_alani_ha = toplam_plan_alani_m2 / 10000.0
            hesaplanan_yol_m2 = olculen_yol_m2
            uyarilar.append("Plan onama sınırı verilmedi: plan alanı, adalar ile çizilmiş yol platformu "
                            "poligonlarının toplamı olarak alındı.")
        else:
            toplam_plan_alani_m2 = adalar_toplam_m2
            toplam_plan_alani_ha = adalar_toplam_ha
            # Sınır verilmediğinde varsayılan tahmini yol payı (%18), harice ayrılanlar (orman, tarım, su ...)
            # dışındaki adalardan: düzenlemeye girmeyen alana yol açılmaz.
            hesaplanan_yol_m2 = max(0.0, (adalar_toplam_m2 - toplam_dop_disi_m2) * float(tahmini_yol_payi))
            sinir_kullanildi = False

        hesaplanan_yol_ha = round(hesaplanan_yol_m2 / 10000.0, 2)
        yol_orani = round((hesaplanan_yol_m2 / max(1.0, toplam_plan_alani_m2 if sinir_kullanildi else (adalar_toplam_m2 + hesaplanan_yol_m2))) * 100.0, 2)
        kisi_basi_yol_m2 = round(hesaplanan_yol_m2 / max(1, toplam_ust_nufus), 2)

        # Yol aksları uzunluğu ve genişlik analizi
        if yol_uzunlugu_m > 0 and hesaplanan_yol_m2 > 0:
            ortalama_yol_genisligi_m = round(hesaplanan_yol_m2 / yol_uzunlugu_m, 2)
            yol_agi_uzunlugu_km = round(yol_uzunlugu_m / 1000.0, 2)
        else:
            ortalama_yol_genisligi_m = None
            yol_agi_uzunlugu_km = round(yol_uzunlugu_m / 1000.0, 2) if yol_uzunlugu_m > 0 else None

        # Fonksiyonsuz ada ne kesinti ne tahsistir: esas alanda kalırsa paydaya girip paya girmez ve DOP'u
        # düşürür. Sınıfı bilinene kadar esas alandan düşülür ve uyarılır.
        fonksiyonsuz_m2 = sum(it["alan_m2"] for it in parsed_items if it["dop_turu"] == FONKSIYONSUZ_DOP_TURU)
        dop_esas_alan_m2 = max(0.0, (toplam_plan_alani_m2 if sinir_kullanildi else (adalar_toplam_m2 + hesaplanan_yol_m2))
                               - toplam_dop_disi_m2 - fonksiyonsuz_m2)
        if taninmayan_dop:
            liste = ", ".join(sorted(taninmayan_dop)[:8]) + (" ..." if len(taninmayan_dop) > 8 else "")
            uyarilar.append(
                f"{len(taninmayan_dop)} fonksiyon tanınmadı ve kamu kesintisi sayıldı: {liste}. "
                "Sınıflarını Hesap kuralları tablosunun DOP sınıfı sütununda denetleyin.")
        if fonksiyonsuz_m2 > 0:
            from .arayuz import sayi
            uyarilar.append(
                f"Fonksiyonu seçilmemiş {sayi(fonksiyonsuz_m2 / 10000.0, 2)} ha ada DOP esas alanından düşüldü: "
                "ne kamu kesintisi ne özel tahsis sayılabilir. Bu adalara fonksiyon verince DOP oranı değişir.")

        toplam_ozel_tahsis_m2 = sum(it["alan_m2"] for it in parsed_items if "ÖZEL" in it["dop_turu"])
        toplam_kamu_poligon_m2 = sum(it["alan_m2"] for it in parsed_items if "KAMU" in it["dop_turu"])

        toplam_kamu_kesinti_m2 = toplam_kamu_poligon_m2 + hesaplanan_yol_m2
        dop_orani = dop_orani_hesapla(toplam_kamu_poligon_m2, hesaplanan_yol_m2, dop_esas_alan_m2)
        kamu_ozel_orani = round((toplam_kamu_kesinti_m2 / max(1.0, toplam_ozel_tahsis_m2)) * 100.0, 2)
        dop_uygunluk = dop_uygunluk_metni(dop_orani, sinir_kullanildi or yol_olculdu)
        if sinir_asimi:
            dop_uygunluk = DOP_GUVENILMEZ

        dop_ozet = {
            "sinir_katmani_kullanildi": sinir_kullanildi,
            "sinir_modu": sinir_modu if sinir_kullanildi else None,
            "sinir_filtre_ozet": sinir_stats if sinir_kullanildi else None,
            "toplam_plan_alani_m2": round(toplam_plan_alani_m2 if sinir_kullanildi else (adalar_toplam_m2 + hesaplanan_yol_m2), 2),
            "toplam_plan_alani_ha": round(toplam_plan_alani_ha if sinir_kullanildi else ((adalar_toplam_m2 + hesaplanan_yol_m2)/10000.0), 2),
            "adalar_toplam_m2": round(adalar_toplam_m2, 2),
            "adalar_toplam_ha": round(adalar_toplam_ha, 2),
            "dop_disi_alan_m2": round(toplam_dop_disi_m2, 2),
            "dop_esas_alan_m2": round(dop_esas_alan_m2, 2),
            "fonksiyonsuz_alan_m2": round(fonksiyonsuz_m2, 2),
            "toplam_ozel_tahsis_m2": round(toplam_ozel_tahsis_m2, 2),
            "toplam_kamu_kesinti_m2": round(toplam_kamu_kesinti_m2, 2),
            "kamu_poligonlar_m2": round(toplam_kamu_poligon_m2, 2),
            "hesaplanan_yol_m2": round(hesaplanan_yol_m2, 2),
            "hesaplanan_yol_ha": hesaplanan_yol_ha,
            "yol_orani_yuzde": yol_orani,
            "kisi_basi_yol_m2": kisi_basi_yol_m2,
            "yol_agi_uzunlugu_km": yol_agi_uzunlugu_km,
            "ortalama_yol_genisligi_m": ortalama_yol_genisligi_m,
            "dop_orani": dop_orani,
            "kamu_ozel_orani": kamu_ozel_orani,
            "yasal_sinir": DOP_YASAL_SINIR,
            # Sınır yokken yol alanı varsayılan bir paydır: yasal hüküm verilmez.
            "tahmini": not (sinir_kullanildi or yol_olculdu),
            "tahmini_yol_payi": None if (sinir_kullanildi or yol_olculdu) else float(tahmini_yol_payi),
            # Adalar sınırdan büyük: yol ve DOP güvenilir değil, yasal hüküm verilmez.
            "sinir_asimi": sinir_asimi,
            # poligon: çizilmiş yol platformu; sinir_boslugu: sınır - adalar; tahmini: adaların payı
            "yol_kaynagi": "poligon" if yol_olculdu else ("sinir_boslugu" if sinir_kullanildi else "tahmini"),
            "yol_poligon_m2": round(olculen_yol_m2, 2),
            "yol_poligon_adet": yol_poligon_adet,
            "tanimsiz_alan_m2": None if tanimsiz_alan_m2 is None else round(tanimsiz_alan_m2, 2),
            # Çizilmiş yol platformunun parçaları (m²): TasitYolu, Refuj, Kaldirim, belirsiz
            "yol_kirilim": {k: round(v, 2) for k, v in yol_kirilim.items()} if yol_olculdu else {},
            "nufus_ust": toplam_ust_nufus,
            "dop_uygunluk": dop_uygunluk
        }
        if yol_olculdu and yol_kirilim.get("belirsiz", 0.0) >= 0.5:
            from .arayuz import sayi
            uyarilar.append(
                f"Yol platformunun {sayi(yol_kirilim['belirsiz'])} m²'sinin türü (taşıt yolu, refüj, kaldırım) "
                "belli değil: DigerYolNesneTip ya da fonksiyon alanı boş.")
        if not (sinir_kullanildi or yol_olculdu):
            uyarilar.append(
                "Plan onama sınırı verilmedi: yol alanı harice ayrılanlar dışındaki adaların "
                f"%{float(tahmini_yol_payi) * 100:.0f}'i olarak TAHMİN edildi; DOP oranı tahminidir "
                f"ve yasal sınır (%{DOP_YASAL_SINIR:.0f}) değerlendirmesi yapılmadı."
            )

        # 7. Fonksiyon Dağılım Tablosu
        fonksiyon_dagilim_list = []
        for f_name, f_data in stats_fonksiyonlar.items():
            f_m2 = f_data["alan_m2"]
            tum_pay = round((f_m2 / max(1.0, toplam_plan_alani_m2)) * 100.0, 2)
            dop_pay = round((f_m2 / max(1.0, dop_esas_alan_m2)) * 100.0, 2) if f_data["dop_durumu"] == "DOP İÇİ" else 0.0
            kb_m2 = round(f_m2 / max(1, toplam_ust_nufus), 2)
            fonksiyon_dagilim_list.append({
                "fonksiyon": f_name,
                "dop_durumu": f_data["dop_durumu"],
                "dop_turu": f_data["dop_turu"],
                "adet": f_data["adet"],
                "alan_m2": round(f_m2, 2),
                "alan_ha": round(f_data["alan_ha"], 2),
                "kisi_basi_m2": kb_m2,
                "tum_plan_yuzdesi": tum_pay,
                "dop_ici_yuzde": dop_pay
            })

        # 8. Kent Karakter Tablosu (Kentsel Donatılar ve Kullanımlar Kişi Başı Metrikleri)
        kent_karakter_list = []
        for f_name, f_data in stats_fonksiyonlar.items():
            f_m2 = f_data["alan_m2"]
            kb_alt = round(f_m2 / max(1, toplam_alt_nufus), 2)
            kb_ust = round(f_m2 / max(1, toplam_ust_nufus), 2)
            kb_proj = round(f_m2 / hedef, 2) if hedef_var else None
            kent_karakter_list.append({
                "fonksiyon": f_name,
                "toplam_m2": round(f_m2, 2),
                "alt_nufus_m2_kisi": kb_alt,
                "ust_nufus_m2_kisi": kb_ust,
                "proj_nufus_m2_kisi": kb_proj
            })

        # 9. MPYY Ek-2 Yeterlilik Tablosu
        # Standart, EK-2 Açıklama 1 uyarınca ilçe projeksiyon nüfusunun grubundan alınır (K4: girilmezse
        # hedef + kırsal; o da yoksa planın üst nüfusu, uyarıyla).
        kirsal = max(0, int(kirsal_nufus or 0))
        if ek2_nufus is not None and int(ek2_nufus) > 0:
            ek2_grup_nufusu = int(ek2_nufus)
        elif hedef_var or kirsal:
            ek2_grup_nufusu = hedef + kirsal
        else:
            ek2_grup_nufusu = toplam_ust_nufus
            uyarilar.append("İlçe projeksiyon nüfusu ve hedef nüfus girilmedi: Ek-2 nüfus grubu planın üst "
                            "nüfusundan seçildi.")
        if not hedef_var:
            uyarilar.append("Hedef nüfus girilmedi: hedef nüfusa göre kişi başı alan ve Ek-2 durumu "
                            "hesaplanmadı.")
        ek2_grup = ek2_nufus_grubu_etiketi(ek2_grup_nufusu)
        ek2_rapor = []
        hedefsiz = {"gerekli_m2": None, "fark_m2": None, "kisi_basi_m2": None, "durum": HEDEF_YOK}
        for cat_id, info in MPYY_DONATI_STANDARTLARI.items():
            toplam_m2 = donati_stats.get(cat_id, 0.0)
            std = ek2_standart(cat_id, ek2_grup_nufusu)

            e_alt = ek2_degerlendir(toplam_m2, std, toplam_alt_nufus)
            e_ust = ek2_degerlendir(toplam_m2, std, toplam_ust_nufus)
            e_proj = ek2_degerlendir(toplam_m2, std, hedef) if hedef_var else hedefsiz

            ek2_rapor.append({
                "kategori_id": cat_id,
                "kategori_adi": info["adi"],
                "toplam_m2": round(toplam_m2, 2),
                "standart_m2": std,
                "nufus_grubu": ek2_grup,
                "ozel_m2": round(donati_ozel_m2.get(cat_id, 0.0), 2),
                "kb_alt": e_alt["kisi_basi_m2"],
                "kb_ust": e_ust["kisi_basi_m2"],
                "kb_proj": e_proj["kisi_basi_m2"],
                "gerekli_alt": e_alt["gerekli_m2"],
                "gerekli_ust": e_ust["gerekli_m2"],
                "gerekli_proj": e_proj["gerekli_m2"],
                "durum_alt": e_alt["durum"],
                "durum_ust": e_ust["durum"],
                "durum_proj": e_proj["durum"],
                "fark_alt": e_alt["fark_m2"],
                "fark_ust": e_ust["fark_m2"],
                "fark_proj": e_proj["fark_m2"]
            })

        yesil_toplam = donati_stats.get("YESIL_ALAN", 0.0)
        yesil_kamu_payi = round(yesil_kamu_dop_m2 / yesil_toplam * 100.0, 2) if yesil_toplam > 0 else None
        for r in ek2_rapor:
            if r["kategori_id"] == "YESIL_ALAN":
                r["kamu_dop_payi_yuzde"] = yesil_kamu_payi
        if yesil_kamu_payi is not None and yesil_kamu_payi < EK2_YESIL_KAMU_DOP_ASGARI_YUZDE:
            uyarilar.append(
                f"Açık ve yeşil alanlarda kamuya ait, DOP'a tabi alanların payı %{yesil_kamu_payi:.1f}; "
                f"MPYY EK-2 Açıklama 9'a göre bu pay %{EK2_YESIL_KAMU_DOP_ASGARI_YUZDE:.0f}'in altına düşürülemez.")
        ozel_sayilan = sum(donati_ozel_m2.values())
        if ozel_sayilan > 0:
            ozel_metni = f"{ozel_sayilan:,.0f}".replace(",", ".")
            uyarilar.append(
                f"Adında 'ÖZEL' geçen eğitim/sağlık/sosyal/kültürel tesisler "
                f"({ozel_metni} m²) MPYY EK-2 Açıklama 8 uyarınca kişi başı "
                "standarda sayıldı; bu sayım kamu-özel oranının ilgili Bakanlıkça belirlenmiş olmasına "
                "bağlıdır. DOP hesabında bu alanlar özel tahsistir.")

        # 10. Nüfus Kıyaslama Raporu (referanslar ve kırsal nüfus parametredir)
        kiyaslama = []
        for b_info in (kiyas_referanslari or {}).values():
            kiyaslama.append({
                "kapsam": b_info["kapsam"],
                "merkez": b_info["merkez"],
                "ilce": b_info["ilce"],
                "kaynak": b_info["kaynak"]
            })

        if kirsal > 0:
            ilce_metni = f"{(toplam_alt_nufus + kirsal):,} - {(toplam_ust_nufus + kirsal):,}".replace(",", ".")
            kaynak_metni = f"PLN3113 NİP Analiz Modeli (Alt - Üst Sınır; kırsal nüfus +{kirsal:,})".replace(",", ".")
        else:
            ilce_metni = "Kırsal nüfus girilmedi"
            kaynak_metni = "PLN3113 NİP Analiz Modeli (Alt - Üst Sınır)"
        kiyaslama.append({
            "kapsam": f"Hesaplanan 1/5000 NİP Nüfusu ({toplam_alt_nufus:,} - {toplam_ust_nufus:,})".replace(",", "."),
            "merkez": f"{toplam_alt_nufus:,} - {toplam_ust_nufus:,}".replace(",", "."),
            "ilce": ilce_metni,
            "kaynak": kaynak_metni
        })

        # 11. Elenen adalar ve NULL değerler sessizce kaybolmaz
        if elenen["bos_geometri"]:
            uyarilar.append(f"{elenen['bos_geometri']} ada boş/geçersiz geometri nedeniyle hesaba katılmadı.")
        if elenen["sifir_alan"]:
            uyarilar.append(f"{elenen['sifir_alan']} adanın alanı sıfır ölçüldü ve hesaba katılmadı.")
        if sinir_kullanildi and sinir_stats["sinir_disi_elenen"]:
            elenen["sinir_disi"] = sinir_stats["sinir_disi_elenen"]
            uyarilar.append(f"{elenen['sinir_disi']} ada plan onama sınırı dışında kaldığı için elendi.")
        if elenen["statu"]:
            uyarilar.append(f"{elenen['statu']} statü nesnesi (müdahale, sit, koruma, afet, etaplama ... sınırı) arazi "
                            "kullanımı olmadığı için DOP, nüfus ve donatı hesabına katılmadı.")
        if elenen["fonksiyonu_bos"]:
            uyarilar.append(
                f"{elenen['fonksiyonu_bos']} adanın fonksiyon değeri boş (NULL); bu adalarda nüfus ve donatı 0 sayıldı.")
        if features and not parsed_items:
            uyarilar.append("Hiçbir ada hesaba girmedi: KRS, plan onama sınırı ve fonksiyon sütununu kontrol edin.")

        sinir_stats["islenen_ada_sayisi"] = len(parsed_items)
        sinir_stats["isleme_alinan"] = len(parsed_items)

        summary = {
            "toplam_plan_alani_ha": round(toplam_plan_alani_ha, 2),
            "toplam_konut_alani_ha": round(toplam_konut_alani_ha, 2),
            "toplam_brut_alani_ha": round(toplam_brut_m2 / 10000.0, 2),
            "brut_yapi": {
                "konut_m2": round(toplam_konut_alani_ha * 10000.0, 2),
                "yerel_donati_m2": round(yerel_donati_m2, 2),
                "kavsak_m2": round(kavsak_m2, 2),
                "ic_yol_m2": round(ic_yol_platform_m2, 2),
                "ic_yol_orani": ic_yol_orani,
                "brut_m2": round(toplam_brut_m2, 2),
            },
            "toplam_alt_nufus": toplam_alt_nufus,
            "toplam_ust_nufus": toplam_ust_nufus,
            "projeksiyon_nufus": hedef if hedef_var else None,
            "toplam_istihdam": sum(it["istihdam"] for it in parsed_items),
            "toplam_gunluk_arac": int(sum(it["gunluk_arac"] for it in parsed_items)),
            "toplam_gunluk_yaya": int(sum(it["gunluk_yaya"] for it in parsed_items)),
            "dop_ozet": dop_ozet,
            "sinir_filtre_ozet": sinir_stats if sinir_kullanildi else {"aktif": False},
            "fonksiyon_dagilim": fonksiyon_dagilim_list,
            "kent_karakter": kent_karakter_list,
            "ek2_rapor": ek2_rapor,
            "ek2_nufus_grubu": ek2_grup,
            "ek2_grup_nufusu": ek2_grup_nufusu,
            "kiyaslama": kiyaslama,
            "kirsal_nufus": kirsal,
            "elenen_ada": elenen,
            "taninan_pay": taninan_pay,
            "taninmayan": taninmayan,
            "uyarilar": uyarilar
        }

        return parsed_items, summary


# Adaların toplamı sınırdan büyükken DOP hükmü yerine yazılır
DOP_GUVENILMEZ = "GÜVENİLMEZ: adaların toplamı plan onama sınırından büyük"
# Hedef nüfus girilmeden hesaplanan Ek-2 satırlarının hedef durumu
HEDEF_YOK = "HEDEF NÜFUS GİRİLMEDİ"


# ---------------------------------------------------------------------------
# Tabloların dışa aktarımı
# ---------------------------------------------------------------------------
def nip_tablolari(summary: dict, dop_rows: list, uyarilar=None) -> list:
    """Dışa aktarılan tablolar: [(sayfa adı, başlıklar, satırlar)]; hücreler sayı ya da metin."""
    def ya_da_bos(v):
        return "" if v is None else v
    return [
        ("DOP ve kamu-özel", ["Parametre", "Alan (m²)", "Alan (ha)", "Oran (%)", "Açıklama / Değerlendirme"],
         [list(r) for r in dop_rows]),
        ("Kent karakteri", ["Plan fonksiyonu", "Toplam alan (m²)", "Alt nüfusa göre (m²/kişi)",
                            "Üst nüfusa göre (m²/kişi)", "Hedef nüfusa göre (m²/kişi)"],
         [[k["fonksiyon"], k["toplam_m2"], k["alt_nufus_m2_kisi"], k["ust_nufus_m2_kisi"],
           ya_da_bos(k["proj_nufus_m2_kisi"])] for k in summary.get("kent_karakter", [])]),
        ("Ek-2", ["Donatı grubu", "Mevcut alan (m²)", "Ek-2 standardı (m²/kişi)", "Nüfus grubu",
                  "Hedef nüfusa göre (m²/kişi)", "Gerekli (hedef, m²)", "Durum (hedef)",
                  "Üst nüfusa göre (m²/kişi)", "Gerekli (üst, m²)", "Durum (üst)"],
         [[e["kategori_adi"], e["toplam_m2"], e["standart_m2"], e["nufus_grubu"], ya_da_bos(e["kb_proj"]),
           ya_da_bos(e["gerekli_proj"]), e["durum_proj"], e["kb_ust"], e["gerekli_ust"], e["durum_ust"]]
          for e in summary.get("ek2_rapor", [])]),
        ("Fonksiyon dağılımı", ["Fonksiyon", "DOP durumu", "Alan türü", "Poligon adedi", "Alan (m²)", "Alan (ha)",
                                "Kişi başı (m²)", "Plan payı (%)", "DOP içi payı (%)"],
         [[f["fonksiyon"], f["dop_durumu"], f["dop_turu"], f["adet"], f["alan_m2"], f["alan_ha"],
           f["kisi_basi_m2"], f["tum_plan_yuzdesi"], f["dop_ici_yuzde"]] for f in summary.get("fonksiyon_dagilim", [])]),
        ("Uyarılar", ["Uyarı"], [[u] for u in (uyarilar if uyarilar is not None else summary.get("uyarilar", []))]),
    ]


def nip_tablolari_yaz(yol: str, summary: dict, dop_rows: list, uyarilar=None) -> list:
    """NİP & DOP tablolarını tek bir Excel dosyasına (sayfa başına bir tablo) yazar. Sayılar sayı olarak
    yazılır: Türkçe Excel "46.24" metnini sayı değil metin ya da tarih okurdu. openpyxl yoksa her tablo
    ";" ayraçlı, ondalık virgüllü bir CSV'ye yazılır. Yazılan dosyaların listesini döndürür."""
    import os
    tablolar = nip_tablolari(summary, dop_rows, uyarilar)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        from .arayuz import sayi
        kok = yol[:-5] if yol.lower().endswith(".xlsx") else os.path.splitext(yol)[0]
        yazilan = []
        for ad, basliklar, satirlar in tablolar:
            dosya = f"{kok}_{clean_key(ad)}.csv"
            with open(dosya, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(basliklar)
                for satir in satirlar:
                    w.writerow([sayi(v, 2) if isinstance(v, float) else v for v in satir])
            yazilan.append(dosya)
        return yazilan
    wb = Workbook()
    kalin = Font(bold=True)
    for i, (ad, basliklar, satirlar) in enumerate(tablolar):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = ad
        ws.append(basliklar)
        for c in ws[1]:
            c.font = kalin
        for satir in satirlar:
            ws.append(satir)
            for c in ws[ws.max_row]:
                if isinstance(c.value, float):
                    c.number_format = "#,##0.00"
                elif isinstance(c.value, int) and not isinstance(c.value, bool):
                    c.number_format = "#,##0"
        ws.column_dimensions["A"].width = 46
        for kolon in "BCDEFGHIJ":
            ws.column_dimensions[kolon].width = 18
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return [yol]

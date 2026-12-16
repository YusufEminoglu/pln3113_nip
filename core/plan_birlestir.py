# -*- coding: utf-8 -*-
"""Plan birleştirme: aynı şemada ayrı ayrı çizilmiş plan GeoPackage'larını tek planda toplamak.

Öğrenciler büyük bir planı (1/5.000, 1/10.000 ya da 1/25.000) parça parça ayrı dosyalarda çizer; bu modül
seçilen dosyaları önce tarar, düzeltilebilen sorunları düzeltir, düzeltilemeyenleri bildirir, sonra yeni bir
plan GeoPackage'ına yazar. Kaynak dosyalara dokunulmaz.

Tarama (``tara``), dosya başına:
- dosya açılıyor mu, şeması tanınıyor mu ve öteki dosyalarla aynı mı (değilse dosya dışarıda kalır);
- koordinat sistemi (farklıysa ilk dosyanınkine dönüştürülür; tanımsızsa dosya dışarıda kalır);
- plan ölçeği (farklıysa uyarı; çıktı ilk dosyanın ölçeğini alır);
- projede açık ve kaydedilmemiş düzenleme (projedeki katmandan, düzenlemeler dahil okunur);
- boş ve geçersiz geometri (boş olan alınmaz, geçersiz olan onarılır; onarılamayan alınmaz);
- tek parçalı tabloya gidecek çok parçalı nesne (parçalarına ayrılır);
- birleşik şemada fonksiyon kataloğu: türü fonksiyonuyla uyuşmayan nesne (tür katalogdan yazılır), ada
  kenarından yol ortasına dönmüş sahte aks (alınmaz), yol fonksiyonu yazılmış ada kenarı (fonksiyonu geri
  yazılır), katalogda olmayan fonksiyon ve fonksiyonu seçilmemiş adalar (uyarı);
- QGIS "Vektör katmanlarını birleştir" ile elle toplanmış dosya (``layer`` sütunu): her parça ayrı kaynak sayılır,
  dosyalar arası denetimler parçalar arasında yapılır; birleştirmeden sonra eklenen satırlar (``layer`` boş) en
  sonda ayrı bir kaynaktır;
- eski sürümde kurulmuş dosyada eksik ya da fazla sütun (eksik sütun boş kalır; kaynaktaki ek sütun, ör. AdaNo,
  birleşik planda da açılır).

Dosyalar arasında:
- birebir aynı nesne (aynı tablo, aynı geometri, aynı tür ve fonksiyon): biri alınır;
- iki dosyada aynı yere çizilmiş yol aksı: öncelikli (listede üstteki) dosyanınki alınır; kısmen örtüşen
  akslar uyarıdır;
- dikiş yerinde açık kalan aks ucu: öteki dosyanın aksına yakalama mesafesindeyse aksa taşınır, biraz daha
  uzaktaysa uyarıdır;
- iki dosyanın adası üst üste: seçenekle öncelikli dosyanın adası korunup ötekinden kesilir, seçenek
  kapalıysa hatadır;
- birden çok plan sınırı: seçenekle tek sınırda birleştirilir;
- dosyalar arasında yinelenen ada numarası ve planlama birimi numarası (uyarı / not).

Bulgular plan_denetimi bulgularıyla aynı yapıdadır (seviye, tür, katman, açıklama, geometri, KRS); seviyeler
hata, uyarı, düzeltildi ve not. Hata bırakan tarama ``zorla`` verilmeden birleştirilmez.

Birleştirme (``birlestir``): şemanın boş veritabanı güncel eklenti sürümüyle (katalog, form ve stillerle)
kurulur, taranmış kayıtlar tablo tablo sütun adına göre yazılır. MPYY dışı plan tabloları (kavşak çözümü,
planlama birimi, ada hafızası, imar adaları ara katmanı) da taşınır. Bulgular ``pln_birlestirme_raporu``
tablosuna (haritada gösterilebilir nokta katmanı) ve çıktının yanına metin rapora yazılır. Yol ağı dikişlerde
yeniden kurulmalıdır: ``birlesik_plani_yukle`` planı projeye yükler ve isterse Yol Ağını Onar'ı çalıştırır.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .plan_denetimi import HATA, NOT, UYARI, bulgu

DUZELTILDI = "duzeltildi"
SEVIYE_SIRASI = {HATA: 0, UYARI: 1, DUZELTILDI: 2, NOT: 3}
SEVIYE_ADI = {HATA: "Hata", UYARI: "Uyarı", DUZELTILDI: "Düzeltildi", NOT: "Not"}

RAPOR_TABLOSU = "pln_birlestirme_raporu"
# Taşınmayan tablolar: çıktıda güncel eklenti sürümüyle yeniden kurulur ya da birleştirmeye ait değildir.
SISTEM_TABLOLARI = frozenset({
    "nip_fonksiyon_katalogu", "nip_ust_gruplar", "nip_alt_siniflar", "layer_styles", "mpyy_metadata",
    "mpyy_sema", "mpyy_detay_katalogu", "pln_surum_bilgisi", RAPOR_TABLOSU, "qgis_projects",
})
BIRLESIK_SINIF = {"nip_alan": "alan", "nip_cizgi": "cizgi", "nip_nokta": "nokta"}
PLAN_TABLOLARI = frozenset({"nip_alan", "nip_cizgi", "Yolorta", "AdaKenari", "PlanSiniri", "DigerYolNesneleri",
                            "alanlar-5000"})
CIZIM_ALANLARI = frozenset({"cizen", "ilk_tarih", "son_tarih"})  # kopya karşılaştırmasına girmez
# Taşınmayan sütunlar: eklentinin sanal alanları (bir araçla kaydedilince gerçek sütuna dönüşür; çıktıda yine
# sanal alan olarak kurulur) ve QGIS "Vektör katmanlarını birleştir" aracının eklediği kaynak sütunları.
ATILAN_SUTUNLAR = frozenset({"kontrol", "uzunluk_m", "alan_ha", "layer", "path"})
PARCA_SUTUNU = "layer"  # QGIS "Vektör katmanlarını birleştir" her satıra kaynak katmanın adını yazar
SONRADAN = ""           # elle birleştirilmiş dosyada ``layer`` boş satırlar: birleştirmeden sonra eklenmiş

# 1/5.000 için mesafeler (m); öteki ölçeklerde ölçek oranıyla büyür.
YAKALAMA = 2.0       # dikişte açık aks ucunun öteki dosyanın aksına taşındığı en büyük uzaklık
YAKIN_UC = 10.0      # bundan yakın, yakalamadan uzak açık uç uyarıdır
AYNI_AKS = 0.5       # iki aks bu Hausdorff uzaklığının altındaysa aynı yol sayılır
ORTUSME_BOYU = 5.0   # kısmen örtüşen akslarda uyarı için en kısa ortak boy
KOPYA_IZGARA = 0.01  # birebir kopya karşılaştırmasında geometri ızgarası
ALAN_ESIGI = 1.0     # m²: bundan küçük ada çakışması sayılmaz (ölçek oranının karesiyle büyür)


@dataclass
class Ayarlar:
    """Tarama ve birleştirme seçenekleri. Mesafeler ``None`` ise plan ölçeğinden hesaplanır."""
    uclari_yakala: bool = True
    ada_cakismasini_kes: bool = False
    plan_sinirlarini_birlestir: bool = True
    yakalama: float | None = None


@dataclass
class Kayit:
    tablo: str
    kaynak: int            # dosyanın listedeki sırası (öncelik: küçük olan önce)
    fid: int
    nitelik: dict
    geometri: QgsGeometry | None
    alindi: bool = True
    parca: str | None = None  # elle birleştirilmiş dosyada ``layer`` sütunundaki parça adı


@dataclass
class Kaynak:
    yol: str
    ad: str
    sema: str | None = None
    olcek: int | None = None
    krs: QgsCoordinateReferenceSystem | None = None
    tablolar: dict = field(default_factory=dict)  # tablo -> katman (yalnız tarama sürerken; sonra bırakılır)
    alanlar: dict = field(default_factory=dict)   # tablo -> [QgsField] taşınacak sütunlar
    sayilar: dict = field(default_factory=dict)
    disarida: bool = False
    parca: str | None = None      # elle birleştirilmiş dosyanın parçası (ad), birleştirmeden sonraki satırlar için ""


@dataclass
class TaramaSonucu:
    kaynaklar: list
    bulgular: list
    kayitlar: dict          # tablo -> [Kayit]
    sema: str | None
    olcek: int
    krs: QgsCoordinateReferenceSystem | None
    sablonlar: dict         # tablo -> (QgsFields, wkbType) MPYY dışı tabloların ilk kaynaktaki şeması
    ayarlar: Ayarlar
    islem: str = "birlestirme"  # "onarim": tek dosya yeni veritabanına onarılarak aktarılır (plan_onar)

    def sayilar(self) -> dict:
        out = {s: 0 for s in SEVIYE_SIRASI}
        for b in self.bulgular:
            out[b["seviye"]] = out.get(b["seviye"], 0) + 1
        return out

    @property
    def hata_var(self) -> bool:
        return any(b["seviye"] == HATA for b in self.bulgular)

    @property
    def birlestirilebilir(self) -> bool:
        return sum(1 for k in self.kaynaklar if not k.disarida) >= 1 and self.sema is not None


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------
def _norm(yol: str) -> str:
    return os.path.normcase(os.path.abspath(yol))


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _deger(v):
    return None if _bos(v) else v


def _tablolar(gpkg: str) -> list:
    """GeoPackage'taki plan tabloları (sistem tabloları hariç), gpkg_contents sırasıyla."""
    from pathlib import Path
    con = sqlite3.connect(f"{Path(gpkg).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        satirlar = con.execute("SELECT table_name, data_type FROM gpkg_contents").fetchall()
    finally:
        con.close()
    return [t for t, tip in satirlar if tip in ("features", "attributes") and t not in SISTEM_TABLOLARI
            and not t.startswith("gpkg_") and not t.startswith("rtree_")]


# QGIS "Katmanları paketle" (Package Layers) tabloları projedeki katman adıyla yazar: nip_alan "Alanlar", nip_cizgi
# "Çizgiler" olur ve fonksiyon kataloğu çoğu kez pakete girmez. Birleşik tablolar içeriklerinden tanınır: geometri
# türü ve imza sütunları (birleşik plan tablolarında fonksiyon ve mpyy_tur; kavşak çözümlerinde Tip, Aciklama, Olculer).
YENIDEN_AD_IMZALARI = {
    "nip_alan": ("POLYGON", {"fonksiyon", "mpyy_tur"}),
    "nip_cizgi": ("LINESTRING", {"fonksiyon", "mpyy_tur"}),
    "nip_nokta": ("POINT", {"fonksiyon", "mpyy_tur"}),
    "pln_kavsak_cozumu": ("POINT", {"Tip", "Aciklama", "Olculer"}),
}


def yeniden_adlandirilmis_tablolar(gpkg: str, tablolar: list) -> dict:
    """Adı değişmiş birleşik tablolar: {beklenen ad: dosyadaki ad}. Beklenen ad dosyada varsa o tablo aranmaz;
    birden çok aday varsa en çok satırlı alınır. Kavşak tablosunun imzası birleşik nokta tablosununkini dışlar
    (fonksiyon sütunu olan nokta tablosu kavşak sayılmaz)."""
    from pathlib import Path
    con = sqlite3.connect(f"{Path(gpkg).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        geom = {t.lower(): (g or "").upper() for t, g in
                con.execute("SELECT table_name, geometry_type_name FROM gpkg_geometry_columns").fetchall()}
        adaylar = {}
        for t in tablolar:
            tip = geom.get(t.lower())
            if not tip:
                continue
            sutunlar = {r[0] for r in con.execute("SELECT name FROM pragma_table_info(?)", (t,)).fetchall()}
            for beklenen, (gtip, imza) in YENIDEN_AD_IMZALARI.items():
                if beklenen in tablolar or gtip not in tip or not imza <= sutunlar:
                    continue
                if beklenen == "pln_kavsak_cozumu" and "fonksiyon" in sutunlar:
                    continue
                adaylar.setdefault(beklenen, []).append(t)
    finally:
        con.close()
    # birden çok aday: en çok nesnesi olan (satır sayısı QGIS'ten; tablo adı SQL'e yazılmaz)
    return {b: max(a, key=lambda t: _stilsiz(f"{gpkg}|layername={t}", t).featureCount()) if len(a) > 1 else a[0]
            for b, a in adaylar.items()}


def _stilsiz(uri: str, ad: str) -> QgsVectorLayer:
    secenek = QgsVectorLayer.LayerOptions()
    secenek.loadDefaultStyle = False
    return QgsVectorLayer(uri, ad, "ogr", secenek)


def _proje_katmani(gpkg: str, tablo: str, project) -> QgsVectorLayer | None:
    """Projede bu dosyanın bu tablosu yüklüyse o katman (kaydedilmemiş düzenlemeler onda). Süzgeçli
    (Filtre...) katman alınmaz: bütün nesneleri göstermez; aynı tablo iki kez yüklüyse düzenlenen önce gelir."""
    adaylar = []
    for k in project.mapLayers().values():
        if not isinstance(k, QgsVectorLayer) or k.providerType() != "ogr" or k.subsetString():
            continue
        parca = k.source().split("|")
        ad = next((p.split("=", 1)[1] for p in parca[1:] if p.startswith("layername=")), None)
        if ad == tablo and _norm(parca[0]) == _norm(gpkg):
            adaylar.append(k)
    adaylar.sort(key=lambda k: not (k.isEditable() and k.isModified()))
    return adaylar[0] if adaylar else None


def _yazilacak_alanlar(katman) -> list:
    from .nip_checks import _is_expression_origin
    alanlar = katman.fields()
    return [alanlar.at(i).name() for i in range(alanlar.count())
            if alanlar.at(i).name().lower() not in ATILAN_SUTUNLAR | {"fid"}
            and not _is_expression_origin(alanlar.fieldOrigin(i))]


def olcek_orani(olcek: int) -> float:
    return max(1.0, float(olcek) / 5000.0)


def _nokta(g: QgsGeometry | None):
    if g is None or g.isEmpty():
        return None
    p = g.pointOnSurface() if g.type() == QgsWkbTypes.GeometryType.PolygonGeometry else g.centroid()
    return p if p is not None and not p.isEmpty() else None


def _cizgiler(g: QgsGeometry) -> list:
    if g is None or g.isEmpty():
        return []
    if g.isMultipart():
        return [list(p) for p in g.asMultiPolyline()]
    return [g.asPolyline()]


def _uclar(g: QgsGeometry) -> list:
    out = []
    for parca in _cizgiler(g):
        if len(parca) >= 2 and parca[0] != parca[-1]:
            out.extend([parca[0], parca[-1]])
    return out


class _Bulgular(list):
    """Bulgu listesi; ``ekle`` dosya adını ve tabloyu açıklamaya ve ``katman`` alanına koyar."""

    def __init__(self, krs=None):
        super().__init__()
        self.krs = krs

    def ekle(self, seviye, tur, aciklama, dosya: str = "", tablo: str = "", geometri=None, fidler=None):
        yer = " / ".join(p for p in (dosya, tablo) if p)
        b = bulgu(seviye, tur, yer, fidler or [], aciklama, geometri=geometri, krs=self.krs)
        b["dosya"], b["tablo"] = dosya, tablo
        b["katman_id"] = b["kaynak"] = None  # kaynak dosya projede değil: liste haritada yaklaşır, seçim yapmaz
        self.append(b)
        return b


# ---------------------------------------------------------------------------
# Tarama
# ---------------------------------------------------------------------------
def _kaynak_ac(i: int, yol: str, bulgular: _Bulgular, project) -> Kaynak:
    from .nip_workspace import detect_nip_schema
    from .plan_olcegi import gpkg_olcegi
    k = Kaynak(yol=yol, ad=os.path.basename(yol))
    if not os.path.isfile(yol) or not yol.lower().endswith(".gpkg"):
        bulgular.ekle(HATA, "Dosya", "Dosya bulunamadı ya da GeoPackage değil; birleştirmeye alınmadı.", k.ad)
        k.disarida = True
        return k
    try:
        tablolar = _tablolar(yol)
    except sqlite3.Error as exc:
        bulgular.ekle(HATA, "Dosya", f"GeoPackage okunamadı ({exc}); birleştirmeye alınmadı.", k.ad)
        k.disarida = True
        return k
    k.sema, k.olcek = detect_nip_schema(yol), gpkg_olcegi(yol)
    eslesme = {}
    if not set(tablolar) & PLAN_TABLOLARI:
        eslesme = yeniden_adlandirilmis_tablolar(yol, tablolar)
        if "nip_alan" in eslesme or "nip_cizgi" in eslesme:
            from .nip_workspace import SCHEMA_BIRLESIK
            k.sema = SCHEMA_BIRLESIK
            liste = ", ".join(f"'{g}' → {b}" for b, g in sorted(eslesme.items()))
            bulgular.ekle(DUZELTILDI, "Tablo adı", f"Plan tablolarının adı değişmiş (QGIS 'Katmanları paketle' "
                          f"katman adını tablo adı yapar): {liste}. Tablolar içeriklerinden tanındı ve doğru adlarla "
                          "aktarılır.", k.ad)
        else:
            eslesme = {}
    elif "nip_alan" in tablolar and k.sema != _birlesik_sema() and _birlesik_imzasi(yol, "nip_alan"):
        # Fonksiyon kataloğu pakete girmemiş birleşik dosya: detect_nip_schema onu resmî sanırdı
        k.sema = _birlesik_sema()
        bulgular.ekle(DUZELTILDI, "Şema", "Fonksiyon kataloğu dosyada yok; plan tabloları birleşik şemada "
                      "tanındı. Katalog onarılan dosyada eklentinin güncel kataloğuyla kurulur.", k.ad)
    if not set(tablolar) & PLAN_TABLOLARI and not eslesme:
        # detect_nip_schema tanımadığı her dosyayı resmî sayar: plan tablosu olmayan dosya (altlık, parsel) alınmaz.
        bulgular.ekle(HATA, "Dosya", "Dosyada plan tablosu yok (nip_alan, Yolorta, PlanSiniri ...): NİP çizim "
                      "veritabanı değil; birleştirmeye alınmadı.", k.ad)
        k.sema, k.disarida = None, True
        return k
    duzenlenen = []
    gercek_ad = {g: b for b, g in eslesme.items()}
    for t in tablolar:
        if t in gercek_ad:
            # Aynı tablo hem gerçek adıyla açılır hem beklenen adla anılır: sonraki adımlar beklenen adı tanır
            lyr = _proje_katmani(yol, t, project)
            lyr = lyr if lyr is not None and lyr.isValid() else _stilsiz(f"{yol}|layername={t}", t)
            if lyr.isValid():
                k.tablolar[gercek_ad[t]] = lyr
                if k.krs is None and lyr.isSpatial() and lyr.crs().isValid():
                    k.krs = lyr.crs()
            continue
        lyr = _proje_katmani(yol, t, project)
        if lyr is not None and lyr.isValid():
            if lyr.isEditable() and lyr.isModified():
                duzenlenen.append(t)
        else:
            lyr = _stilsiz(f"{yol}|layername={t}", t)
        if not lyr.isValid():
            bulgular.ekle(UYARI, "Tablo", "Tablo açılamadı; birleştirmeye alınmadı.", k.ad, t)
            continue
        k.tablolar[t] = lyr
        if k.krs is None and lyr.isSpatial() and lyr.crs().isValid():
            k.krs = lyr.crs()
    if duzenlenen:
        bulgular.ekle(NOT, "Kaydedilmemiş düzenleme",
                      f"Dosya projede açık ve {len(duzenlenen)} tabloda kaydedilmemiş düzenleme var "
                      f"({', '.join(duzenlenen[:4])}); projedeki katmandan, düzenlemeler dahil okundu.", k.ad)
    return k


def _birlesik_sema() -> str:
    from .nip_workspace import SCHEMA_BIRLESIK
    return SCHEMA_BIRLESIK


def _birlesik_imzasi(gpkg: str, tablo: str) -> bool:
    """Tablo birleşik plan tablosu sütunlarını (fonksiyon, mpyy_tur) taşıyor mu?"""
    from pathlib import Path
    con = sqlite3.connect(f"{Path(gpkg).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        return {"fonksiyon", "mpyy_tur"} <= {r[0] for r in con.execute("SELECT name FROM pragma_table_info(?)",
                                                                      (tablo,)).fetchall()}
    except sqlite3.Error:
        return False
    finally:
        con.close()


def _uyum(kaynaklar: list, bulgular: _Bulgular):
    """Şema, KRS ve ölçek: ilk açılabilen dosya ölçüdür. Uymayan dosya dışarıda kalır."""
    from .nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117
    adlar = {SCHEMA_BIRLESIK: "birleşik MPYY", SCHEMA_MPYY_117: "resmî MPYY 1.1.7"}
    acik = [k for k in kaynaklar if not k.disarida]
    if not acik:
        return None, 5000, None
    sema = acik[0].sema
    olcek = acik[0].olcek or 5000
    krs = next((k.krs for k in acik if k.krs is not None and k.krs.isValid()), None)
    for k in acik:
        if k.sema != sema:
            bulgular.ekle(HATA, "Şema", f"Dosyanın şeması ({adlar.get(k.sema, k.sema)}) ilk dosyanınkiyle "
                          f"({adlar.get(sema, sema)}) aynı değil; birleştirmeye alınmadı. Aynı veritabanı türünde "
                          "çalışılmış dosyalar birleştirilebilir.", k.ad)
            k.disarida = True
            continue
        if k.krs is None or not k.krs.isValid():
            if any(lyr.isSpatial() and lyr.featureCount() for lyr in k.tablolar.values()):
                bulgular.ekle(HATA, "Koordinat sistemi", "Dosyanın koordinat sistemi tanımsız; birleştirmeye "
                              "alınmadı.", k.ad)
                k.disarida = True
                continue
        elif krs is not None and k.krs != krs:
            bulgular.ekle(DUZELTILDI, "Koordinat sistemi", f"Dosya {k.krs.authid() or k.krs.description()} "
                          f"koordinat sisteminde; {krs.authid() or krs.description()} sistemine dönüştürüldü.", k.ad)
        if k.krs is not None and k.krs.isGeographic():
            bulgular.ekle(UYARI, "Koordinat sistemi", "Dosya coğrafi (derece) koordinat sisteminde; mesafe "
                          "denetimleri metre birimli planda anlamlıdır.", k.ad)
        if (k.olcek or 5000) != olcek:
            bulgular.ekle(UYARI, "Ölçek", f"Dosya 1/{k.olcek:,} ölçeğinde, ilk dosya 1/{olcek:,}; birleşik plan "
                          f"1/{olcek:,} ölçeğinde kurulur. Semboller ve yazılar bu ölçeğe göre çizilir."
                          .replace(",", "."), k.ad)
    return sema, olcek, krs


def _tek_parcali(lyr) -> bool:
    return lyr.isSpatial() and not QgsWkbTypes.isMultiType(lyr.wkbType())


def _geometri_onar(g: QgsGeometry, tip) -> QgsGeometry | None:
    """Geçersiz geometriyi onarır; tablonun geometri türünden olmayan parçaları atar."""
    onarilmis = g.makeValid()
    if onarilmis is None or onarilmis.isEmpty():
        return None
    if QgsWkbTypes.flatType(onarilmis.wkbType()) == QgsWkbTypes.Type.GeometryCollection:
        onarilmis = onarilmis.convertGeometryCollectionToSubclass(tip)
        if onarilmis is None or onarilmis.isEmpty():
            return None
    if onarilmis.type() != tip:
        onarilmis = onarilmis.convertToType(tip, True)
    if onarilmis is None or onarilmis.isEmpty() or not onarilmis.isGeosValid():
        return None
    return onarilmis


def _kayitlari_oku(sonuc_kayit: dict, k: Kaynak, i: int, hedef_krs, bulgular: _Bulgular, project, sablonlar: dict):
    for t, lyr in k.tablolar.items():
        alanlar = _yazilacak_alanlar(lyr)
        k.alanlar[t] = [lyr.fields().field(ad) for ad in alanlar]
        if t not in sablonlar:
            from qgis.core import QgsFields
            f_ = QgsFields()
            for ad in alanlar:
                f_.append(lyr.fields().field(ad))
            sablonlar[t] = (f_, lyr.wkbType() if lyr.isSpatial() else QgsWkbTypes.Type.NoGeometry, lyr.crs())
        don = None
        if lyr.isSpatial() and hedef_krs is not None and lyr.crs().isValid() and lyr.crs() != hedef_krs:
            don = QgsCoordinateTransform(lyr.crs(), hedef_krs, project)
        tip = QgsWkbTypes.geometryType(lyr.wkbType()) if lyr.isSpatial() else None
        bos = gecersiz = onarilamayan = parcalanan = 0
        liste = sonuc_kayit.setdefault(t, [])
        n = 0
        parcali = lyr.fields().indexOf(PARCA_SUTUNU) >= 0
        istek = QgsFeatureRequest().setSubsetOfAttributes(alanlar + ([PARCA_SUTUNU] if parcali else []), lyr.fields())
        for f in lyr.getFeatures(istek):
            nitelik = {ad: _deger(f[ad]) for ad in alanlar}
            parca = _parca_adi(f[PARCA_SUTUNU], t) if parcali else None
            g = None
            if lyr.isSpatial():
                if not f.hasGeometry() or f.geometry().isEmpty():
                    bos += 1
                    continue
                g = QgsGeometry(f.geometry())
                if tip == QgsWkbTypes.GeometryType.LineGeometry and g.length() < 1e-3:
                    bos += 1  # tek noktaya çökmüş çizgi: yol motoru platform kuramaz
                    continue
                if don is not None:
                    try:
                        g.transform(don)
                    except Exception:  # noqa: BLE001 - dönüştürülemeyen nesne raporlanır
                        onarilamayan += 1
                        continue
                if not g.isGeosValid():
                    gecersiz += 1
                    onarilmis = _geometri_onar(g, tip)
                    if onarilmis is None:
                        onarilamayan += 1
                        bulgular.ekle(HATA, "Geçersiz geometri", f"Nesne #{f.id()} onarılamadı; birleştirmeye "
                                      "alınmadı. Kaynak dosyada düzeltip yeniden tarayın.", k.ad, t, geometri=g,
                                      fidler=[f.id()])
                        continue
                    g = onarilmis
                if tip == QgsWkbTypes.GeometryType.PolygonGeometry and g.area() < 1e-4:
                    # Onarımdan sonra: kendini kesen (kelebek) poligonun işaretli alanı onarımdan önce 0 çıkar.
                    bos += 1
                    continue
                if _tek_parcali(lyr) and g.isMultipart() and g.constGet().partCount() > 1:
                    parcalanan += 1
                    for p in g.asGeometryCollection():
                        liste.append(Kayit(t, i, f.id(), dict(nitelik), p, parca=parca))
                        n += 1
                    continue
            liste.append(Kayit(t, i, f.id(), nitelik, g, parca=parca))
            n += 1
        k.sayilar[t] = n
        if bos:
            bulgular.ekle(DUZELTILDI, "Boş geometri", f"{bos} nesnenin geometrisi yok ya da tek noktaya çökmüş; "
                          "birleştirmeye alınmadı.", k.ad, t)
        if gecersiz - onarilamayan > 0:
            bulgular.ekle(DUZELTILDI, "Geçersiz geometri", f"{gecersiz - onarilamayan} geçersiz geometri onarıldı.",
                          k.ad, t)
        if parcalanan:
            bulgular.ekle(DUZELTILDI, "Çok parçalı nesne", f"{parcalanan} çok parçalı nesne tek parçalı tabloya "
                          "parçalarına ayrılarak alındı.", k.ad, t)


def _parca_adi(deger, tablo: str):
    """``layer`` değerinden parça adı: "EMINE_PARCA — nip_cizgi" -> "EMINE_PARCA"; boşsa SONRADAN."""
    if _bos(deger):
        return SONRADAN
    ad = str(deger).strip()
    for ayrac in (" — ", " - "):
        if ad.endswith(f"{ayrac}{tablo}"):
            ad = ad[: -len(f"{ayrac}{tablo}")].strip()
    return ad or SONRADAN


def _parcalara_ayir(kaynaklar: list, kayitlar: dict, bulgular: _Bulgular) -> list:
    """Elle birleştirilmiş dosyanın parçaları ayrı kaynak olur (dosyanın yerinde, parça adı sırasıyla;
    birleştirmeden sonra eklenen satırlar en sonda). Kayıtların kaynak sırası yeni listeye göre yazılır."""
    gruplar = {}
    for liste in kayitlar.values():
        for r in liste:
            if r.parca is not None:
                gruplar.setdefault(r.kaynak, set()).add(r.parca)
    bolunen = {i: ps for i, ps in gruplar.items() if len(ps - {SONRADAN}) >= 2
               or (len(ps - {SONRADAN}) == 1 and SONRADAN in ps)}
    if not bolunen:
        return kaynaklar
    from dataclasses import replace
    yeni, harita = [], {}
    for i, k in enumerate(kaynaklar):
        if i not in bolunen:
            harita[(i, None)] = len(yeni)
            yeni.append(k)
            continue
        adlar = sorted(bolunen[i] - {SONRADAN}) + ([SONRADAN] if SONRADAN in bolunen[i] else [])
        for ad in adlar:
            harita[(i, ad)] = len(yeni)
            etiket = ad if ad != SONRADAN else "birleştirmeden sonra eklenen"
            yeni.append(replace(k, ad=f"{k.ad} / {etiket}", parca=ad, sayilar={}))
        bulgular.ekle(NOT, "Elle birleştirilmiş dosya",
                      f"Dosya QGIS ile elle birleştirilmiş ({PARCA_SUTUNU} sütunu): {len(adlar)} parça ayrı kaynak "
                      f"sayıldı ({', '.join(a or 'sonradan eklenen' for a in adlar[:8])}). Dosyalar arası denetimler "
                      "parçalar arasında yapılır.", k.ad)
    ilk = {}
    for (i, _ad), n in harita.items():
        ilk[i] = min(n, ilk.get(i, n))
    for t, liste in kayitlar.items():
        for r in liste:
            # layer sütunu olmayan tablonun (QGIS birleştirmesine girmemiş) satırları dosyanın ilk parçasına
            r.kaynak = harita.get((r.kaynak, r.parca if r.kaynak in bolunen else None), ilk[r.kaynak])
            k = yeni[r.kaynak]
            k.sayilar[t] = k.sayilar.get(t, 0) + 1
    return yeni


def _katalog_denetimi(kayitlar: dict, kaynaklar: list, bulgular: _Bulgular):
    """Birleşik şemada tür / fonksiyon tutarlılığı (bkz. nip_birlesik ada kenarı koruması)."""
    from .mpyy_turleri import MOSAIC_TYPES
    from .nip_birlesik import FONK, TUR, fonksiyon_bul, katalog_satirlari
    katalog = {}
    for s in katalog_satirlari():
        katalog[(s["fonksiyon"], s["geometri"])] = s
    import json
    sahte, seritsiz = _sahte_akslar(kayitlar.get("nip_cizgi", []), kaynaklar)
    for tablo, sinif in BIRLESIK_SINIF.items():
        sayac = {}

        def say(kod, k, kayit):
            sayac.setdefault((kod, k), []).append(kayit)
        for r in kayitlar.get(tablo, []):
            if not r.alindi:
                continue
            fonk, tur = r.nitelik.get(FONK), r.nitelik.get(TUR)
            if tablo == "nip_cizgi" and tur == "Yolorta" and (
                    not _bos(r.nitelik.get("AdaKenariCizgiTip")) or id(r) in sahte):
                r.alindi = False
                say("sahte_aks", r.kaynak, r)
                continue
            if tablo == "nip_cizgi" and id(r) in seritsiz:
                say("seritsiz", r.kaynak, r)
            satir = katalog.get((fonk, sinif)) if fonk else None
            if tur == "AdaKenari" and satir is not None and satir["mpyy_tur"] != "AdaKenari":
                r.nitelik[FONK] = fonksiyon_bul("AdaKenari", {"AdaKenariCizgiTip": r.nitelik.get("AdaKenariCizgiTip")},
                                                "cizgi")
                say("ada_kenari_fonk", r.kaynak, r)
                continue
            if fonk and satir is None:
                say("katalog_disi", r.kaynak, r)
            elif satir is not None and satir["mpyy_tur"] != tur:
                r.nitelik[TUR] = satir["mpyy_tur"]
                for ad, kod in json.loads(satir["kosullar"] or "{}").items():
                    if _bos(r.nitelik.get(ad)) and ad in r.nitelik:
                        r.nitelik[ad] = kod
                say("tur", r.kaynak, r)
            if tablo == "nip_alan" and not fonk and (_bos(tur) or tur in MOSAIC_TYPES) and tur != "DigerYolNesneleri":
                say("fonksiyonsuz", r.kaynak, r)
        metin = {
            "sahte_aks": (DUZELTILDI, "Sahte aks", "{n} aks ada kenarından yol ortasına dönmüş (toplu fonksiyon "
                          "değişikliği); birleştirmeye alınmadı. Yol Ağını Onar ada kenarlarını akslardan yeniden kurar."),
            "ada_kenari_fonk": (DUZELTILDI, "Ada kenarı fonksiyonu", "{n} ada kenarına başka türün fonksiyonu "
                                "yazılmış; fonksiyonu ada kenarı olarak geri yazıldı."),
            "seritsiz": (UYARI, "Şeritsiz aks", "{n} yol aksının şerit sayısı boş; yol aracıyla çizilmemiş olabilir "
                         "(ada kenarı ya da başka bir çizgi yol fonksiyonu almış). Birleşik planda aksı denetleyin."),
            "katalog_disi": (UYARI, "Fonksiyon", "{n} nesnenin fonksiyonu bu eklenti sürümünün kataloğunda yok "
                             "({ornek}); olduğu gibi aktarıldı, birleşik planda fonksiyonu yeniden seçin."),
            "tur": (DUZELTILDI, "Nesne türü", "{n} nesnenin MPYY türü fonksiyonuyla uyuşmuyordu; tür ve kodları "
                    "fonksiyondan yazıldı."),
            "fonksiyonsuz": (UYARI, "Fonksiyonsuz ada", "{n} adanın fonksiyonu seçilmemiş; birleşik planda "
                             "fonksiyon verin."),
        }
        for (kod, ki), liste in sorted(sayac.items(), key=lambda x: (x[0][1], x[0][0])):
            seviye, tur_adi, sablon = metin[kod]
            ornek = ", ".join(sorted({str(r.nitelik.get(FONK)) for r in liste})[:3])
            geom = QgsGeometry.collectGeometry([r.geometri for r in liste[:200] if r.geometri is not None])
            bulgular.ekle(seviye, tur_adi, sablon.format(n=len(liste), ornek=ornek), kaynaklar[ki].ad, tablo,
                          geometri=geom, fidler=[r.fid for r in liste])


def _sahte_akslar(cizgiler: list, kaynaklar: list) -> tuple:
    """Şerit sayısı boş Yolorta: yol aracı her aksa enkesit yazar. Bir ada kenarının üstünde (boyunun en az
    %90'ı, 5 cm içinde) ya da elle birleştirilmiş dosyada birleştirmeden sonra eklenmişse ada kenarından dönmüş
    sahte akstır; ikisi de değilse yalnız uyarılır. Eski sürümde kurulmuş planda enkesit sütunları sonradan
    açıldığı için akslar şeritsiz olabilir: dosyanın akslarının çoğu şeritsizse yalnız ada kenarı kuralı
    uygulanır. Dönüş: (sahte, şeritsiz) kayıt kimlikleri."""
    adaylar = [r for r in cizgiler if r.alindi and r.geometri is not None and r.nitelik.get("mpyy_tur") == "Yolorta"
               and "SolSeritSayisi" in r.nitelik and _bos(r.nitelik.get("SolSeritSayisi"))]
    if not adaylar:
        return set(), set()
    kenarlar, seritli = {}, {}
    for r in cizgiler:
        yol = kaynaklar[r.kaynak].yol
        if r.geometri is not None and r.nitelik.get("mpyy_tur") == "AdaKenari":
            kenarlar.setdefault(yol, []).append(r)
        elif r.nitelik.get("mpyy_tur") == "Yolorta":
            say = seritli.setdefault(yol, [0, 0])
            say[0] += not _bos(r.nitelik.get("SolSeritSayisi"))
            say[1] += 1
    guncel = {yol: s_ >= 0.5 * n for yol, (s_, n) in seritli.items()}
    dizinler = {yol: (_dizin(rs), rs) for yol, rs in kenarlar.items()}
    sahte, seritsiz = set(), set()
    for r in adaylar:
        yol = kaynaklar[r.kaynak].yol
        if kaynaklar[r.kaynak].parca == SONRADAN and guncel.get(yol):
            sahte.add(id(r))
            continue
        dizin, rs = dizinler.get(yol, (None, []))
        yakin = [rs[m].geometri for m in dizin.intersects(r.geometri.boundingBox().buffered(0.1))] if dizin else []
        boy = r.geometri.length()
        if yakin and boy > 0:
            ortak = r.geometri.intersection(QgsGeometry.unaryUnion(yakin).buffer(0.05, 2))
            if ortak is not None and not ortak.isEmpty() and ortak.length() >= 0.9 * boy:
                sahte.add(id(r))
                continue
        if guncel.get(yol):
            seritsiz.add(id(r))
    return sahte, seritsiz


def _tur(r: Kayit, tablo: str) -> str:
    return tablo if tablo not in BIRLESIK_SINIF else str(r.nitelik.get("mpyy_tur") or "")


def _kopyalari_ayikla(kayitlar: dict, kaynaklar: list, bulgular: _Bulgular, oran: float):
    """Birebir aynı nesneler (aynı tablo, ızgarada aynı geometri, aynı tür ve fonksiyon): ilki alınır."""
    izgara = KOPYA_IZGARA * oran
    for tablo, liste in kayitlar.items():
        gorulen = {}
        ayni_dosya, dosyalar_arasi = {}, {}
        for r in liste:
            if not r.alindi or r.geometri is None:
                continue
            g = r.geometri.snappedToGrid(izgara, izgara)
            if g is None or g.isEmpty():
                continue
            g.normalize()
            nitelik = tuple(sorted((a, str(v)) for a, v in r.nitelik.items()
                                   if a not in CIZIM_ALANLARI and v is not None))
            anahtar = (_tur(r, tablo), nitelik, g.asWkt(3))
            ilk = gorulen.get(anahtar)
            if ilk is None:
                gorulen[anahtar] = r
                continue
            r.alindi = False
            hedef = ayni_dosya if ilk.kaynak == r.kaynak else dosyalar_arasi
            hedef.setdefault((r.kaynak, ilk.kaynak), []).append(r)
        for (ki, _ilk), rs in ayni_dosya.items():
            bulgular.ekle(DUZELTILDI, "Kopya nesne", f"Dosyada {len(rs)} nesne birebir iki kez çizilmiş; biri alındı.",
                          kaynaklar[ki].ad, tablo, geometri=QgsGeometry.collectGeometry([r.geometri for r in rs[:200]]),
                          fidler=[r.fid for r in rs])
        for (ki, ilk_ki), rs in dosyalar_arasi.items():
            bulgular.ekle(DUZELTILDI, "Ortak nesne", f"{len(rs)} nesne {kaynaklar[ilk_ki].ad} dosyasında da birebir "
                          "aynı; bir kez alındı.", kaynaklar[ki].ad, tablo,
                          geometri=QgsGeometry.collectGeometry([r.geometri for r in rs[:200]]),
                          fidler=[r.fid for r in rs])


def _akslar(kayitlar: dict, sema: str) -> list:
    from .nip_workspace import SCHEMA_BIRLESIK
    if sema == SCHEMA_BIRLESIK:
        return [r for r in kayitlar.get("nip_cizgi", []) if r.alindi and r.geometri is not None
                and r.nitelik.get("mpyy_tur") == "Yolorta"]
    return [r for r in kayitlar.get("Yolorta", []) if r.alindi and r.geometri is not None]


def _dizin(rs: list):
    dizin = QgsSpatialIndex()
    for n, r in enumerate(rs):
        f = QgsFeature(n)
        f.setGeometry(r.geometri)
        dizin.addFeature(f)
    return dizin


def _aks_denetimi(kayitlar: dict, sema: str, kaynaklar: list, bulgular: _Bulgular, oran: float, ayar: Ayarlar):
    """Aynı yere iki kez çizilmiş akslar (dosyada ve dosyalar arasında) ve dikişte açık kalan aks uçları."""
    akslar = _akslar(kayitlar, sema)
    if not akslar:
        return
    tablo = "nip_cizgi" if any(r.tablo == "nip_cizgi" for r in akslar) else "Yolorta"
    ayni, ortusen = AYNI_AKS * oran, ORTUSME_BOYU * oran
    dizin = _dizin(akslar)
    ciftler, kismi, seritler, ic_ciftler = {}, {}, {}, {}
    # Akslar düğümden düğüme parçalıdır: aynı yol iki dosyada farklı parçalanmış olabilir. Öncelikli dosyaların
    # akslarının (yakın şeridinin) tamamen örttüğü aks çifttir; kısmen örtülen aks uyarıdır.
    for n, r in enumerate(akslar):
        if not r.alindi:
            continue
        kutu = r.geometri.boundingBox().buffered(ayni)
        # Aynı dosyada iki kez çizilmiş aks (nitelikleri farklı olabilir; birebir kopya ayıklamasına girmez).
        ikiz = next((akslar[m] for m in dizin.intersects(kutu) if m < n and akslar[m].alindi
                     and akslar[m].kaynak == r.kaynak
                     and akslar[m].geometri.hausdorffDistance(r.geometri) <= ayni), None)
        if ikiz is not None:
            r.alindi = False
            ic_ciftler.setdefault(r.kaynak, []).append(r)
            continue
        onceki = [akslar[m] for m in dizin.intersects(kutu)
                  if m != n and akslar[m].alindi and akslar[m].kaynak < r.kaynak
                  and akslar[m].geometri.distance(r.geometri) <= ayni]
        if not onceki:
            continue
        serit = QgsGeometry.unaryUnion([seritler.setdefault(id(s), s.geometri.buffer(ayni, 4)) for s in onceki])
        disarida = r.geometri.difference(serit)
        kalan = 0.0 if disarida is None or disarida.isEmpty() else disarida.length()
        boy = r.geometri.length()
        ilk = min(s.kaynak for s in onceki)
        if kalan <= min(ayni * 2, boy * 0.1):
            r.alindi = False
            ciftler.setdefault((r.kaynak, ilk), []).append(r)
        elif boy - kalan >= ortusen:
            kismi.setdefault((r.kaynak, ilk), []).append(r.geometri.intersection(serit))
    for ki, rs in ic_ciftler.items():
        bulgular.ekle(DUZELTILDI, "Çift aks", f"{len(rs)} aks dosyada aynı yere iki kez çizilmiş; ilki alındı. "
                      "Kalan aksın enkesitini (şerit, kaldırım) denetleyin.", kaynaklar[ki].ad, tablo,
                      geometri=QgsGeometry.collectGeometry([r.geometri for r in rs]), fidler=[r.fid for r in rs])
    for (ki, si), rs in ciftler.items():
        bulgular.ekle(DUZELTILDI, "Çift aks", f"{len(rs)} aks {kaynaklar[si].ad} dosyasında da aynı yere çizilmiş; "
                      f"öncelikli dosyanınki ({kaynaklar[si].ad}) alındı.", kaynaklar[ki].ad, tablo,
                      geometri=QgsGeometry.collectGeometry([r.geometri for r in rs]), fidler=[r.fid for r in rs])
    for (ki, si), gs in kismi.items():
        bulgular.ekle(UYARI, "Örtüşen aks", f"{len(gs)} yerde aks {kaynaklar[si].ad} dosyasının aksıyla kısmen üst "
                      f"üste ({sum(g.length() for g in gs):.0f} m). Birleşik planda fazla aks parçasını silin.",
                      kaynaklar[ki].ad, tablo, geometri=QgsGeometry.collectGeometry(gs))

    # Dikiş: bir dosyanın açık aks ucu öteki dosyanın aksına yakın.
    akslar = [r for r in akslar if r.alindi]
    dizin = _dizin(akslar)
    yakala = (ayar.yakalama if ayar.yakalama is not None else YAKALAMA * oran)
    uzak = max(YAKIN_UC * oran, yakala * 2)
    tasinan, acik = {}, {}
    # Önce düşük öncelikli dosyanın uçları taşınır; öncelikli dosyanın ucu yalnız hâlâ açıksa (öteki dosyanın
    # aksının ortasına yakın, T bağlantı) taşınır.
    for n, r in sorted(enumerate(akslar), key=lambda x: -x[1].kaynak):
        for uc in _uclar(r.geometri):
            ucg = QgsGeometry.fromPointXY(QgsPointXY(uc))
            yakin = [akslar[m] for m in dizin.intersects(ucg.boundingBox().buffered(uzak)) if m != n]
            if any(s.geometri.distance(ucg) < 1e-3 for s in yakin):
                continue  # uç bir aksa bağlı
            if sum(1 for u in _uclar(r.geometri) if QgsPointXY(u).distance(QgsPointXY(uc)) < 1e-3) > 1:
                continue  # çok parçalı aksın kendi parçalarının buluştuğu nokta
            oteki = [(s.geometri.distance(ucg), s) for s in yakin if s.kaynak != r.kaynak]
            if not oteki:
                continue
            d, s = min(oteki, key=lambda x: x[0])
            if d > uzak:
                continue
            if d <= yakala and ayar.uclari_yakala:
                hedef = s.geometri.nearestPoint(ucg).asPoint()
                # Öteki aksın köşesi yakalama mesafesindeyse köşeye (düğüm aynı nokta olur).
                kose = s.geometri.closestVertex(QgsPointXY(uc))
                if kose[0] is not None and kose[4] >= 0 and kose[4] ** 0.5 <= yakala:
                    hedef = kose[0]
                r.geometri = _ucu_tasi(r.geometri, QgsPointXY(uc), QgsPointXY(hedef))
                tasinan.setdefault(r.kaynak, []).append(QgsGeometry.fromPointXY(QgsPointXY(hedef)))
            else:
                acik.setdefault(r.kaynak, []).append((d, ucg))
    for r in akslar:
        if r.alindi and r.geometri.length() < 1e-3:
            r.alindi = False  # iki ucu da aynı noktaya taşınan çok kısa aks: platformu kurulamaz
    for ki, gs in tasinan.items():
        bulgular.ekle(DUZELTILDI, "Dikiş", f"{len(gs)} açık aks ucu öteki dosyanın aksına {yakala:.1f} m içinde; "
                      "aksa taşındı (birleştirilen yol ağı dikişte bağlanır).", kaynaklar[ki].ad, tablo,
                      geometri=QgsGeometry.collectGeometry(gs))
    for ki, ds in acik.items():
        bulgular.ekle(UYARI, "Dikiş", f"{len(ds)} aks ucu öteki dosyanın aksına {min(d for d, _ in ds):.1f}–"
                      f"{max(d for d, _ in ds):.1f} m uzakta kalıyor; yol ağı dikişte kopuk olabilir. Birleşik planda "
                      "ucu aksa uzatın.", kaynaklar[ki].ad, tablo,
                      geometri=QgsGeometry.collectGeometry([g for _, g in ds]))


def _ucu_tasi(g: QgsGeometry, eski: QgsPointXY, yeni: QgsPointXY) -> QgsGeometry:
    g = QgsGeometry(g)
    vid = g.closestVertex(eski)
    if vid[1] >= 0:
        g.moveVertex(yeni.x(), yeni.y(), vid[1])
    return g


def _ada_kayitlari(kayitlar: dict, sema: str) -> list:
    from .mpyy_turleri import MOSAIC_TYPES
    from .nip_workspace import SCHEMA_BIRLESIK
    if sema == SCHEMA_BIRLESIK:
        return [r for r in kayitlar.get("nip_alan", []) if r.alindi and r.geometri is not None
                and (_bos(r.nitelik.get("mpyy_tur")) or r.nitelik.get("mpyy_tur") in MOSAIC_TYPES)
                and r.nitelik.get("mpyy_tur") != "DigerYolNesneleri"]
    out = []
    for t in list(MOSAIC_TYPES) + ["pln_imar_adalari"]:
        if t == "DigerYolNesneleri":
            continue
        out.extend(r for r in kayitlar.get(t, []) if r.alindi and r.geometri is not None)
    return out


def _ada_denetimi(kayitlar: dict, sema: str, kaynaklar: list, bulgular: _Bulgular, oran: float, ayar: Ayarlar):
    from .ada_no import ADA_NO
    adalar = _ada_kayitlari(kayitlar, sema)
    if len({r.kaynak for r in adalar}) < 2:
        return
    esik = ALAN_ESIGI * oran * oran
    adalar.sort(key=lambda r: r.kaynak)
    dizin = _dizin(adalar)
    kesilen, silinen, cakisan = {}, {}, {}
    for n, r in enumerate(adalar):
        for m in dizin.intersects(r.geometri.boundingBox()):
            s = adalar[m]
            if s.kaynak >= r.kaynak or not s.alindi or not r.alindi:
                continue
            ortak = r.geometri.intersection(s.geometri)
            if ortak is None or ortak.isEmpty() or ortak.area() < esik:
                continue
            if ayar.ada_cakismasini_kes:
                kalan = r.geometri.difference(s.geometri)
                kalan = kalan.convertToType(QgsWkbTypes.GeometryType.PolygonGeometry, True) if kalan else None
                if kalan is None or kalan.isEmpty() or kalan.area() < esik:
                    r.alindi = False
                    silinen.setdefault((r.kaynak, s.kaynak), []).append(ortak)
                    break
                r.geometri = kalan
                kesilen.setdefault((r.kaynak, s.kaynak), []).append(ortak)
            else:
                cakisan.setdefault((r.kaynak, s.kaynak), []).append((r.fid, ortak))
    for (ki, si), gs in kesilen.items():
        bulgular.ekle(DUZELTILDI, "Ada çakışması", f"{len(gs)} ada {kaynaklar[si].ad} dosyasının adasıyla üst üste "
                      f"({sum(g.area() for g in gs):.0f} m²); öncelikli dosyanın adası korundu, bu adadan kesildi.",
                      kaynaklar[ki].ad, geometri=QgsGeometry.collectGeometry(gs))
    for (ki, si), gs in silinen.items():
        bulgular.ekle(DUZELTILDI, "Ada çakışması", f"{len(gs)} ada {kaynaklar[si].ad} dosyasının adasının içinde "
                      "kalıyor; alınmadı (öncelikli dosyanınki korundu).", kaynaklar[ki].ad,
                      geometri=QgsGeometry.collectGeometry(gs))
    for (ki, si), ls in cakisan.items():
        bulgular.ekle(HATA, "Ada çakışması", f"{len(ls)} ada {kaynaklar[si].ad} dosyasının adasıyla üst üste "
                      f"({sum(g.area() for _, g in ls):.0f} m²). Hangi kullanımın kalacağı plan kararıdır: "
                      "kaynak dosyada düzeltin ya da \"çakışan adayı öncelikli dosyaya göre kes\" seçeneğini açın.",
                      kaynaklar[ki].ad, geometri=QgsGeometry.collectGeometry([g for _, g in ls]),
                      fidler=[f for f, _ in ls])

    # Ada numaraları: dosyalar arasında aynı AdaNo.
    nolar = {}
    for r in adalar:
        no = r.nitelik.get(ADA_NO)
        if r.alindi and not _bos(no):
            nolar.setdefault(str(no), set()).add(r.kaynak)
    ortak = sorted((no for no, ks in nolar.items() if len(ks) > 1), key=lambda x: (len(x), x))
    if ortak:
        bulgular.ekle(UYARI, "Ada numarası", f"{len(ortak)} ada numarası birden çok dosyada kullanılmış "
                      f"({', '.join(ortak[:8])}{'…' if len(ortak) > 8 else ''}). Birleşik planda adaları yeniden "
                      "numaralandırın (Plan Çiz > Ada no).", "")


def _plan_siniri(kayitlar: dict, sema: str, kaynaklar: list, bulgular: _Bulgular, oran: float, ayar: Ayarlar):
    from .nip_workspace import SCHEMA_BIRLESIK
    tablo = "nip_alan" if sema == SCHEMA_BIRLESIK else "PlanSiniri"
    rs = [r for r in kayitlar.get(tablo, []) if r.alindi and r.geometri is not None
          and (tablo == "PlanSiniri" or r.nitelik.get("mpyy_tur") == "PlanSiniri")]
    if len({r.kaynak for r in rs}) < 2:
        return
    if not ayar.plan_sinirlarini_birlestir:
        bulgular.ekle(NOT, "Plan sınırı", f"{len(rs)} plan sınırı ayrı ayrı aktarılır.", "", tablo)
        return
    birlesim = QgsGeometry.unaryUnion([r.geometri for r in rs])
    # Bitişik parçalar arasında kıl payı boşluk kalmasın: küçük kapanış.
    pay = KOPYA_IZGARA * oran * 10
    kapali = birlesim.buffer(pay, 4).buffer(-pay, 4)
    if kapali is not None and not kapali.isEmpty() and abs(kapali.area() - birlesim.area()) < birlesim.area() * 0.001:
        birlesim = kapali
    for r in rs[1:]:
        r.alindi = False
    rs[0].geometri = birlesim
    bulgular.ekle(DUZELTILDI, "Plan sınırı", f"{len(rs)} dosyanın plan sınırı tek sınırda birleştirildi.", "", tablo,
                  geometri=birlesim)
    parca = birlesim.constGet().partCount() if birlesim.isMultipart() else 1
    if parca > 1:
        bulgular.ekle(UYARI, "Plan sınırı", f"Birleşen plan sınırı {parca} ayrı parçadan oluşuyor: dosyaların "
                      "planlama alanları birbirine değmiyor ya da arada boşluk var.", "", tablo, geometri=birlesim)


def _birim_denetimi(kayitlar: dict, kaynaklar: list, bulgular: _Bulgular):
    rs = [r for r in kayitlar.get("pln_planlama_birimi", []) if r.alindi]
    alan = next((a for a in ("no", "birim_no", "BirimNo") if rs and a in rs[0].nitelik), None)
    if alan is None or len({r.kaynak for r in rs}) < 2:
        return
    nolar = {}
    for r in rs:
        if not _bos(r.nitelik.get(alan)):
            nolar.setdefault(str(r.nitelik[alan]), set()).add(r.kaynak)
    ortak = [no for no, ks in nolar.items() if len(ks) > 1]
    if ortak:
        bulgular.ekle(NOT, "Planlama birimi", f"{len(ortak)} planlama birimi numarası birden çok dosyada var; "
                      "birleşik planda birimleri yeniden numaralandırın.", "", "pln_planlama_birimi")


def tara(yollar: list, ayar: Ayarlar | None = None, project=None, onarim: bool = False) -> TaramaSonucu:
    """Seçilen plan dosyalarını tarar; düzeltilebilenleri bellekte düzeltir. Kaynak dosyalara yazılmaz.

    Listede üstteki dosya önceliklidir: ölçü şema, ölçek ve KRS ondan alınır; çakışmada onun nesnesi kalır.
    ``onarim``: tek dosya onarılır (plan_onar); "en az iki dosya" uyarısı verilmez."""
    from .nip_workspace import SCHEMA_BIRLESIK
    ayar = ayar or Ayarlar()
    project = project or QgsProject.instance()
    bulgular = _Bulgular()
    gorulen, kaynaklar = set(), []
    for i, yol in enumerate(yollar):
        if _norm(yol) in gorulen:
            bulgular.ekle(UYARI, "Dosya", "Dosya listede iki kez var; bir kez alındı.", os.path.basename(yol))
            continue
        gorulen.add(_norm(yol))
        kaynaklar.append(_kaynak_ac(len(kaynaklar), yol, bulgular, project))
    sema, olcek, krs = _uyum(kaynaklar, bulgular)
    bulgular.krs = krs
    for b in bulgular:
        b["krs"] = krs
    kayitlar, sablonlar = {}, {}
    for i, k in enumerate(kaynaklar):
        if not k.disarida:
            _kayitlari_oku(kayitlar, k, i, krs, bulgular, project, sablonlar)
            if not any(k.sayilar.values()):
                bulgular.ekle(NOT, "Dosya", "Dosyada çizilmiş nesne yok.", k.ad)
    kaynaklar = _parcalara_ayir(kaynaklar, kayitlar, bulgular)
    oran = olcek_orani(olcek)
    if sema is not None:
        if sema == SCHEMA_BIRLESIK:
            _katalog_denetimi(kayitlar, kaynaklar, bulgular)
        _kopyalari_ayikla(kayitlar, kaynaklar, bulgular, oran)
        _aks_denetimi(kayitlar, sema, kaynaklar, bulgular, oran, ayar)
        _ada_denetimi(kayitlar, sema, kaynaklar, bulgular, oran, ayar)
        _plan_siniri(kayitlar, sema, kaynaklar, bulgular, oran, ayar)
        _birim_denetimi(kayitlar, kaynaklar, bulgular)
    acik = [k for k in kaynaklar if not k.disarida]
    if len(acik) < (1 if onarim else 2):
        bulgular.ekle(UYARI if acik else HATA, "Dosya", "Birleştirmek için aynı şemada en az iki plan dosyası "
                      "(ya da QGIS ile elle birleştirilmiş, layer sütunlu tek dosya) gerekir; taranabilen dosya "
                      f"sayısı {len(acik)}.", "")
    bulgular.sort(key=lambda b: (SEVIYE_SIRASI.get(b["seviye"], 9)))
    for k in kaynaklar:
        k.tablolar = {}  # katmanlar bırakılır: kaynak GeoPackage'lar açık kalmaz (Windows dosyayı kilitler)
    return TaramaSonucu(kaynaklar, list(bulgular), kayitlar, sema, olcek, krs, sablonlar, ayar,
                        "onarim" if onarim else "birlestirme")


# ---------------------------------------------------------------------------
# Birleştirme
# ---------------------------------------------------------------------------
def _yazici_ac(yol: str, tablo: str, alanlar, wkb, krs, ctx):
    from qgis.core import QgsVectorFileWriter
    secenek = QgsVectorFileWriter.SaveVectorOptions()
    secenek.driverName = "GPKG"
    secenek.layerName = tablo
    secenek.fileEncoding = "UTF-8"
    secenek.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    yazici = QgsVectorFileWriter.create(yol, alanlar, wkb, krs or QgsCoordinateReferenceSystem(), ctx, secenek)
    if yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError:
        raise ValueError(f"{tablo} tablosu açılamadı: {'' if yazici is None else yazici.errorMessage()}")
    return yazici


def _rapor_yaz(yol: str, sonuc: TaramaSonucu, ctx) -> None:
    from qgis.core import QgsFields, QgsField
    from .compat import FIELD_STRING
    alanlar = QgsFields()
    for ad, uz in (("seviye", 12), ("tur", 40), ("dosya", 120), ("tablo", 60), ("aciklama", 0)):
        alanlar.append(QgsField(ad, FIELD_STRING, len=uz))
    yazici = _yazici_ac(yol, RAPOR_TABLOSU, alanlar, QgsWkbTypes.Type.Point, sonuc.krs, ctx)
    for b in sonuc.bulgular:
        f = QgsFeature(alanlar)
        f.setAttributes([SEVIYE_ADI.get(b["seviye"], b["seviye"]), b.get("tur", ""), b.get("dosya", ""),
                         b.get("tablo", ""), b.get("aciklama", "")])
        p = _nokta(b.get("geometri"))
        if p is not None:
            f.setGeometry(p)
        yazici.addFeature(f)
    del yazici


def rapor_metni(sonuc: TaramaSonucu, cikti: str | None = None) -> str:
    s = sonuc.sayilar()
    onarim = sonuc.islem == "onarim"
    satirlar = [f"Plan {'onarım' if onarim else 'birleştirme'} raporu - {datetime.now():%d.%m.%Y %H:%M}"]
    if cikti:
        satirlar.append(f"{'Onarılmış' if onarim else 'Birleşik'} plan: {cikti}")
    satirlar.append("Kaynak dosya:" if onarim else "Kaynak dosyalar (öncelik sırasıyla):")
    for i, k in enumerate(sonuc.kaynaklar, 1):
        durum = "alınmadı" if k.disarida else f"{sum(k.sayilar.values())} kayıt"
        satirlar.append(f"  {i}. {k.yol}" + (f" [{k.ad.rsplit(' / ', 1)[-1]}]" if k.parca is not None else "")
                        + f" ({durum})")
    satirlar.append(f"Hata {s[HATA]}, uyarı {s[UYARI]}, düzeltilen {s[DUZELTILDI]}, not {s[NOT]}.")
    satirlar.append("")
    for b in sonuc.bulgular:
        yer = " / ".join(p for p in (b.get("dosya"), b.get("tablo")) if p)
        satirlar.append(f"[{SEVIYE_ADI.get(b['seviye'], b['seviye'])}] {b.get('tur', '')}"
                        + (f" - {yer}" if yer else "") + f": {b.get('aciklama', '')}")
    return "\n".join(satirlar) + "\n"


def birlestir(sonuc: TaramaSonucu, cikti: str, zorla: bool = False, project=None) -> dict:
    """Taranmış planları ``cikti`` GeoPackage'ına yazar. Hata bırakan tarama yalnız ``zorla`` ile yazılır.
    Dönüş: {"cikti", "rapor", "tablolar": {tablo: kayıt sayısı}}."""
    from .nip_workspace import create_nip_workspace
    if not sonuc.birlestirilebilir:
        raise ValueError("Birleştirilecek plan dosyası yok: önce taramadaki hataları giderin.")
    if sonuc.hata_var and not zorla:
        raise ValueError("Taramada hata var; hatalarla birleştirmek için onay verin (zorla).")
    cikti = os.path.abspath(cikti)
    if os.path.exists(cikti):
        raise FileExistsError(f"Hedef dosya zaten var: {cikti}. Başka bir ad seçin.")
    if any(_norm(k.yol) == _norm(cikti) for k in sonuc.kaynaklar):
        raise ValueError("Birleşik plan kaynak dosyalardan birinin üzerine yazılamaz.")
    project = project or QgsProject.instance()
    krs = sonuc.krs or QgsCoordinateReferenceSystem("EPSG:5253")
    create_nip_workspace(cikti, crs=krs, schema_type=sonuc.sema, olcek=sonuc.olcek)
    try:
        return _birlestir_yaz(sonuc, cikti, krs, project.transformContext())
    except BaseException:
        # Yarım kalan çıktı silinir: yeniden denemede "dosya var" hatası çıkmasın.
        import gc
        gc.collect()
        for ek in ("", "-wal", "-shm", "-journal"):
            try:
                os.remove(cikti + ek)
            except OSError:
                pass
        raise


def _birlestir_yaz(sonuc: TaramaSonucu, cikti: str, krs, ctx) -> dict:
    var = {t.lower() for t in _tablolar(cikti)}
    yazilan, eklenen_sutun = {}, {}
    for tablo, liste in sonuc.kayitlar.items():
        alinan = [r for r in liste if r.alindi]
        if tablo.lower() not in var:
            if not alinan and tablo not in sonuc.sablonlar:
                continue
            alanlar, wkb, _krs = sonuc.sablonlar[tablo]
            yazici = _yazici_ac(cikti, tablo, alanlar, wkb, krs if wkb != QgsWkbTypes.Type.NoGeometry else None, ctx)
            del yazici  # tablo boş açılır; kayıtlar aşağıda sağlayıcıdan yazılır
            var.add(tablo.lower())
        if not alinan:
            continue
        lyr = _stilsiz(f"{cikti}|layername={tablo}", tablo)
        if not lyr.isValid():
            raise ValueError(f"{tablo} tablosu birleşik planda açılamadı.")
        # Kaynaklarda eklentinin sonradan açtığı sütunlar (ör. AdaNo, Yolorta enkesit alanları) çıktıda da açılır.
        eklenecek, adlar = [], {a.name().lower() for a in lyr.fields()}
        for k in sonuc.kaynaklar:
            if k.disarida:
                continue
            for alan in k.alanlar.get(tablo, []):
                if alan.name().lower() not in adlar:
                    adlar.add(alan.name().lower())
                    eklenecek.append(alan)
        if eklenecek:
            lyr.dataProvider().addAttributes(eklenecek)
            lyr.updateFields()
            eklenen_sutun[tablo] = [a.name() for a in eklenecek]
        alanlar = lyr.fields()
        dizinler = {alanlar.at(i).name().lower(): i for i in range(alanlar.count())}
        cok = lyr.isSpatial() and QgsWkbTypes.isMultiType(lyr.wkbType())
        nesneler = []
        for r in alinan:
            f = QgsFeature(alanlar)
            degerler = [None] * alanlar.count()
            for ad, v in r.nitelik.items():
                i = dizinler.get(ad.lower())  # GeoPackage sütun adları büyük/küçük harf duyarsız (Ilkod / IlKod)
                if i is not None and ad.lower() != "fid":
                    degerler[i] = v
            f.setAttributes(degerler)
            if r.geometri is not None and lyr.isSpatial():
                g = QgsGeometry(r.geometri)
                if cok and not g.isMultipart():
                    g.convertToMultiType()
                f.setGeometry(g)
            nesneler.append(f)
        ok, _ = lyr.dataProvider().addFeatures(nesneler)
        if not ok:
            raise ValueError(f"{tablo} tablosuna yazılamadı: {'; '.join(lyr.dataProvider().errors()[-3:])}")
        yazilan[tablo] = len(nesneler)
        del lyr
    bulgular = _Bulgular(sonuc.krs)
    turetilmis = sum(1 for t, rs in sonuc.kayitlar.items() for r in rs if r.alindi and (
        t in ("DigerYolNesneleri", "AdaKenari") or r.nitelik.get("mpyy_tur") in ("DigerYolNesneleri", "AdaKenari")))
    if turetilmis and sonuc.islem != "onarim":
        bulgular.ekle(NOT, "Yol platformu", f"Yol platformu ve ada kenarları ({turetilmis} nesne) her dosyadan olduğu "
                      "gibi alındı; dikişlerde üst üste binebilir. Yol Ağını Onar bunları akslardan yeniden kurar.", "")
    for t, adlar_ in eklenen_sutun.items():
        bulgular.ekle(NOT, "Sütun", f"Kaynak dosyalardaki {len(adlar_)} ek sütun birleşik planda da açıldı "
                      f"({', '.join(adlar_[:6])}).", "", t)
    sonuc.bulgular.extend(bulgular)
    _rapor_yaz(cikti, sonuc, ctx)
    rapor = os.path.splitext(cikti)[0] + ("_onarim_raporu.txt" if sonuc.islem == "onarim"
                                          else "_birlestirme_raporu.txt")
    with open(rapor, "w", encoding="utf-8") as fh:
        fh.write(rapor_metni(sonuc, cikti))
    return {"cikti": cikti, "rapor": rapor, "tablolar": yazilan}


def projedeki_oteki_planlar(cikti: str, project=None) -> list:
    """Projede ``cikti`` dışındaki plan dosyaları (birleşik plan katmanı ya da MPYY yol / plan tablosu)."""
    project = project or QgsProject.instance()
    out = set()
    for k in project.mapLayers().values():
        if not isinstance(k, QgsVectorLayer) or k.providerType() != "ogr":
            continue
        parca = k.source().split("|")
        ad = next((p.split("=", 1)[1] for p in parca[1:] if p.startswith("layername=")), None)
        if ad in PLAN_TABLOLARI and _norm(parca[0]) != _norm(cikti):
            out.add(parca[0])
    return sorted(out)


def birlesik_plani_yukle(cikti: str, project=None, onar: bool = True,
                         rapor_adi: str = "Birleştirme bulguları") -> dict:
    """Birleşik planı projeye yükler; ``onar`` ise yol ağını akslardan baştan kurar (Yol Ağını Onar): dikişlerde
    platform, kavşak ve ada kenarları yeniden üretilir.

    Yol motoru katmanlarını projede adlarından bulur: projede başka bir plan da açıksa yanlış planı (kaynak
    dosyayı) onarabilir. Bu durumda onarım yapılmaz, nedeni döner; öğrenci öteki planı kaldırıp Yol Ağını
    Onar'a basar. Dönüş: {"katmanlar", "yol_agi" (sonuç ya da None), "onar_atlandi" (neden ya da None)}."""
    from .nip_workspace import load_nip_layers
    project = project or QgsProject.instance()
    katmanlar = load_nip_layers(cikti, project=project)
    rapor = _stilsiz(f"{cikti}|layername={RAPOR_TABLOSU}", rapor_adi)
    if rapor.isValid() and rapor.featureCount():
        project.addMapLayer(rapor)
    sonuc, atlandi = None, None
    if onar:
        oteki = projedeki_oteki_planlar(cikti, project)
        if oteki:
            atlandi = (f"Projede başka plan da açık ({', '.join(os.path.basename(o) for o in oteki[:3])}); yol ağı "
                       "onarılmadı. Öteki planın katmanlarını projeden kaldırıp Plan Çiz > Onarım > Yol Ağını Onar'a "
                       "basın.")
        else:
            from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
            from ..maptools.yol_agi_izleyici import tek_islem, yol_agini_guncelle
            bulunan, eksik = MpyyYolCizimAraci.katmanlari_bul()
            yolorta = getattr(bulunan.get("Yolorta"), "layer", bulunan.get("Yolorta"))
            if eksik or yolorta is None or _norm(yolorta.source().split("|")[0]) != _norm(cikti):
                atlandi = "Yol katmanları birleşik planda bulunamadı; yol ağı onarılmadı."
            else:
                with tek_islem():
                    sonuc = yol_agini_guncelle(project)
    return {"katmanlar": katmanlar, "yol_agi": sonuc, "onar_atlandi": atlandi}


__all__ = ["Ayarlar", "TaramaSonucu", "tara", "birlestir", "birlesik_plani_yukle", "projedeki_oteki_planlar",
           "rapor_metni",
           "DUZELTILDI", "SEVIYE_ADI", "SEVIYE_SIRASI", "RAPOR_TABLOSU"]

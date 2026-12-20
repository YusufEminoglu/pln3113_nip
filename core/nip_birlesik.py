# -*- coding: utf-8 -*-
"""Birleşik MPYY 1.1.7 NİP çalışma ortamı: üç katman (alan, çizgi, nokta).

Resmî şema her MPYY nesne türü için ayrı tablo kurar (87 katman); öğrenci
her kullanım için ayrı katman açar, planda hiç olmayan türler de lejantta
durur. Birleşik şemada geometri başına tek katman vardır:

- nip_alan (MultiPolygon), nip_cizgi (MultiLineString), nip_nokta (Point)
- "fonksiyon": Ek-1e plan fonksiyonu (aramalı açılır liste). Seçilen
  fonksiyondan "mpyy_tur" (XSD nesne türü) ve türün kod alanları (ör.
  EgitimTesisTip = EgitimAlani) kendiliğinden dolar.
- Her türün XSD alanları katmanda bulunur; form yalnız seçilen türün alanlarını
  gösterir. Stil, her türün resmî e-Plan SLD'sinin "mpyy_tur" kuralı altında
  birleştirilmesidir; lejant yalnız çizilmiş türleri gösterir.
- e-Plan teslimi için alg_birlesik_disa_aktar nesneleri resmî 87 tabloya dağıtır.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import sys
import uuid
import zlib
from functools import lru_cache
from pathlib import Path

from osgeo import ogr
from qgis.core import (
    Qgis,
    QgsAttributeEditorContainer,
    QgsAttributeEditorField,
    QgsDefaultValue,
    QgsEditFormConfig,
    QgsEditorWidgetSetup,
    QgsExpression,
    QgsFeatureRequest,
    QgsOptionalExpression,
    QgsProject,
    QgsProviderRegistry,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QTimer

from .compat import REQ_NO_GEOMETRY, stili_veritabanina_yaz
from .hizli_cizim import OZELLIK as HIZLI_CIZIM, RENDERER_OZELLIGI as HIZLI_CIZIM_STILI
from .hizli_cizim import _renderer_yukle as _stil_yukle
from .kural_kopyasi import cpp_kopya
from .mpyy_road import _TOPLU  # yol motorunun toplu yazım sayacı: bir kez bağlanır, yuvada içe aktarılmaz
from .sld_xml import cocuk, dom, metin, tum
from .nip_checks import (
    IKINCI_DERECE_REFUJ,
    MIN_LINE_LENGTH,
    MIN_OVERLAP_AREA,
    MIN_PART_AREA,
    MOSAIC_TYPES,
    PLAN_BOUNDARY_TYPE,
    ROAD_CENTER_TYPE,
    ROAD_PLATFORM_TYPE,
    _q,
    apply_check_expression,
)
from .plan_bilancosu import YOGUNLUK_KADEMELERI
from .nip_workspace import (
    ELLE_KENAR,
    ELLE_KENAR_ETIKETI,
    HIERARCHY_PATH,
    KARMA_ALANLARI,
    KARMA_KADEME,
    KARMA_KADEME_ETIKETI,
    KONUT_PAYI,
    KONUT_PAYI_ETIKETI,
    YOLORTA_EK_ADLAR,
    YOLORTA_EK_ALANLAR,
    YOLORTA_VARSAYILAN,
    enkesit_duzenleyici,
    kayitli_sinir_yazilari,
    sinir_yazilari,
    yedek_sembol,
    yol_genisligi_ifadesi,
    NUMERIC_RULES,
    SCHEMA_PATH,
    SLD_DIR,
    _OGR_FIELD,
    _crs_srs,
    _expr_string,
    apply_sld_to_layer,
    caption,
)
from .secim_vurgusu import vurgu_uygula

KIND = "MPYY_BIRLESIK"
GROUP_NAME = "MPYY 1.1.7 NİP (Birleşik: alan, çizgi, nokta)"
KATALOG = "nip_fonksiyon_katalogu"
UST_TABLO = "nip_ust_gruplar"
ALT_TABLO = "nip_alt_siniflar"
FONK = "fonksiyon"
UST = "ust_grup"
ALT = "alt_sinif"
CIZIM_ALANLARI = (("cizen", ogr.OFTString, "Çizen"), ("ilk_tarih", ogr.OFTDateTime, "İlk çizim"),
                  ("son_tarih", ogr.OFTDateTime, "Son düzenleme"))
# Türkçe tür adları: katalogdan çıkarılamayan ya da daha açık ad isteyen türler
_TUR_ADI = {
    "Yolorta": "YOL ORTA AKSI",
    "DigerYolNesneleri": "YOL PLATFORMU (TAŞIT YOLU, REFÜJ, KALDIRIM)",
    "AdaKenari": "ADA KENARI",
    "AraziKullanimiDevamEttirilerekKorunacakAlanlar": "DOĞAL VE EKOLOJİK YAPISI KORUNACAK ALANLAR",
    "BogaziciSinirlari": "BOĞAZİÇİ SINIRLARI",
    "BoruHatti": "BORU HATTI",
    "BuyuksehirSiniri": "BÜYÜKŞEHİR SINIRI",
    "DonusumKonutAlanlari": "DÖNÜŞÜM VE TOPLU KONUT ALANI SINIRLARI",
    "EnerjiDagitimDepolama": "ENERJİ DAĞITIM VE DEPOLAMA ALANLARI",
    "EnerjiUretim": "ENERJİ ÜRETİM ALANLARI",
    "EtaplamaSiniri": "ETAPLAMA SINIRI",
    "GelismeKonut": "GELİŞME KONUT ALANI",
    "IcmeKullanmaSuyuKoruma": "İÇME VE KULLANMA SUYU KORUMA ALANLARI",
    "IlanEdilenClsmaAlan": "İLAN EDİLEN ÇALIŞMA ALANLARI (OSB, SERBEST BÖLGE, TGB)",
    "KentselCalisma": "KENTSEL ÇALIŞMA ALANLARI",
    "KentselDonusumSinirlari": "KENTSEL DÖNÜŞÜM SINIRLARI",
    "KiyiKorumaYapilari": "KIYI KORUMA YAPILARI",
    "ManiaSiniri": "MANİA SINIRI",
    "MevcutKonut": "MEVCUT KONUT ALANI",
    "MilliPark": "MİLLİ PARK VE DOĞA KORUMA ALANLARI",
    "OckHassasAlan": "ÖÇK HASSAS ALANLARI",
    "OzelEkosistem": "ÖZEL EKOSİSTEM ALANLARI",
    "OzelKanunlarlaBelirlenenAlan": "ÖZEL KANUNLARLA BELİRLENEN ALAN",
    "SitAlanlari": "SİT ALANLARI",
    "SosyalKulturelAlan": "SOSYAL VE KÜLTÜREL TESİS ALANLARI",
    "SulakAlan": "SULAK ALANLAR",
    "SulamaHatti": "SULAMA HATTI",
    "Tarim": "TARIM ALANLARI",
    "TeknikAltyapi": "TEKNİK ALTYAPI ALANLARI",
    "Terminal": "TERMİNAL VE İSTASYONLAR",
    "TmKtkgbAlan": "KÜLTÜR VE TURİZM KORUMA VE GELİŞİM BÖLGESİ / TURİZM MERKEZİ",
    "YapayAda": "YAPAY ADA",
    "YeraltiSuKaynakKoruma": "YER ALTI SU KAYNAKLARI KORUMA ALANLARI",
    "YolDuzenlemeAlanlari": "YOL DÜZENLEME ALANLARI",
}
# Şemadan üretilen katalog satırlarındaki kodların Türkçe adları
_KOD_ADI = {
    "Onerilen": "ÖNERİLEN", "Korunan": "KORUNAN", "Duzeltilen": "DÜZELTİLEN", "IfrazHatti": "İFRAZ HATTI",
    "KademeHatti": "KADEME HATTI", "KavsakDuzenlemeAlani": "KAVŞAK DÜZENLEME ALANI",
    "TasitKontrolluBolge": "TAŞIT KONTROLLÜ BÖLGE", "YayaBolgesi": "YAYA BÖLGESİ", "SinirKapisi": "SINIR KAPISI",
}
# Yeni nesnede seçili gelen değerler: (üst konu grubu, alt sınıf, plan fonksiyonu)
VARSAYILAN = {
    "alan": ("ALAN KULLANIMLARI", None, None),
    "cizgi": ("ALAN KULLANIMLARI", "KARAYOLLARI", "BİRİNCİ DERECE YOL"),
}
TUR = "mpyy_tur"
SINIF_PROPERTY = "nip/birlesik"
# MPYY lejantı sunum katmanı (core/mpyy_lejant.py): aynı tablonun süzgeçli görünümü, plan katmanı sayılmaz.
SUNUM_PROPERTY = "nip/mpyy_lejanti"

SINIFLAR = {
    "alan": {"tablo": "nip_alan", "ad": "Alanlar", "geom": ("MultiPolygon", "Polygon"),
             "ogr": ogr.wkbMultiPolygon, "uri": "MultiPolygon"},
    "cizgi": {"tablo": "nip_cizgi", "ad": "Çizgiler", "geom": ("LineString", "MultiLineString"),
              "ogr": ogr.wkbMultiLineString, "uri": "MultiLineString"},
    "nokta": {"tablo": "nip_nokta", "ad": "Noktalar", "geom": ("Point", "MultiPoint"),
              "ogr": ogr.wkbPoint, "uri": "Point"},
}

_YOL_TIPI_ADI = {
    "ERİŞME KONTROLLÜ KARAYOLU (OTOYOL)": "ErismeKontrolluKarayoluOtoyol",
    "BİRİNCİ DERECE YOL": "1DereceYol",
    "İKİNCİ DERECE YOL": "2DereceYol",
}
_PLATFORM_SATIRLARI = (("TAŞIT YOLU", "TasitYolu"), ("REFÜJ", "Refuj"), ("KALDIRIM", "Kaldirim"))
# Ek-1e'de kaydı olmayan türlerin üst konu grubu ve alt sınıfı
_SEMA_GRUBU = {
    "BuyuksehirSiniri": ("SINIRLAR", "İDARİ SINIRLAR"),
    "ManiaSiniri": ("SINIRLAR", "YAPI SINIRLAMASI GETİRİLEREK KORUNACAK ALANLAR"),
    "TmKtkgbAlan": ("SINIRLAR", "ÖZEL KANUNLARLA BELİRLENEN ALAN VE SINIRLAR"),
    "OzelKanunlarlaBelirlenenAlan": ("SINIRLAR", "ÖZEL KANUNLARLA BELİRLENEN ALAN VE SINIRLAR"),
    "YolDuzenlemeAlanlari": ("ALAN KULLANIMLARI", "KARAYOLLARI"),
}


# ---------------------------------------------------------------------------
# Şema ve katalog
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _schema() -> dict:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)["levels"]["NIP"]


def turler(sinif: str) -> list[dict]:
    geoms = SINIFLAR[sinif]["geom"]
    return [ft for ft in _schema()["feature_types"] if ft["geometry"] in geoms]


def tur_kaydi(tur: str) -> dict | None:
    return next((ft for ft in _schema()["feature_types"] if ft["name"] == tur), None)


def fiziksel_ad(sinif: str, ad: str) -> str:
    """Türün alan adının birleşik katmandaki sütun adı (büyük/küçük harf farkı giderilir)."""
    for f in birlesik_alanlar(sinif):
        if f["name"].lower() == ad.lower():
            return f["name"]
    return ad


def sinif_of(tur: str) -> str | None:
    ft = tur_kaydi(tur)
    if ft is None:
        return None
    return next((k for k, v in SINIFLAR.items() if ft["geometry"] in v["geom"]), None)


def birlesik_alanlar(sinif: str) -> list[dict]:
    """Sınıftaki bütün türlerin XSD alanlarının birleşimi (ad başına bir kez)."""
    # GeoPackage alan adları büyük/küçük harf duyarsızdır (Ilkod / IlKod tek sütun).
    seen, out = set(), []
    if sinif == "cizgi":
        # Enkesit alanları YolGenisligi'nden önce (yeni nesnede varsayılanlar sırayla hesaplanır).
        for ad, tip, _ in YOLORTA_EK_ALANLAR:
            seen.add(ad.lower())
            out.append({"name": ad, "type": tip, "required": False, "ek": True})
        seen.add(ELLE_KENAR.lower())
        out.append({"name": ELLE_KENAR, "type": "int", "required": False, "ek": True})
    if sinif == "alan":  # karma alanın yoğunluk kademesi ve konut payı (karar K6b)
        for ad, tip in KARMA_ALANLARI:
            seen.add(ad.lower())
            out.append({"name": ad, "type": tip, "required": False, "ek": True})
    for ft in turler(sinif):
        for f in ft["fields"]:
            if f["name"].lower() not in seen:
                seen.add(f["name"].lower())
                out.append(f)
    return out


@lru_cache(maxsize=None)
def sld_kosullari(tur: str) -> dict:
    """SLD kural başlığı -> {alan: kod} (PropertyIsEqualTo, And içinde de)."""
    path = SLD_DIR / f"{tur}.sld"
    if not path.exists():
        return {}
    out = {}
    for rule in tum(dom(path.read_text(encoding="utf-8")), "Rule"):
        title = metin(cocuk(rule, "Title"))
        flt = cocuk(rule, "ogc:Filter")
        if not title or flt is None:
            continue
        kos = {}
        for eq in tum(flt, "ogc:PropertyIsEqualTo"):
            ad, kod = cocuk(eq, "ogc:PropertyName"), cocuk(eq, "ogc:Literal")
            if ad is not None and kod is not None:
                kos[metin(ad)] = metin(kod)
        if kos:
            out.setdefault(title, kos)
    return out


@lru_cache(maxsize=None)
def katalog_satirlari() -> tuple:
    """Ek-1e NİP kayıtlarından geometri sınıfı başına plan fonksiyonu satırları.

    Her satır: anahtar ("FONKSİYON|alan"), fonksiyon, geometri, mpyy_tur,
    kosullar (JSON), detay_sinifi, detay_alt_sinifi, kaynak ("Ek-1e" ya da "şema").
    """
    with open(HIERARCHY_PATH, encoding="utf-8") as f:
        kayitlar = [r for r in json.load(f)["records"] if r["plan_kademesi"] == "NIP"]
    satirlar, adlar = [], set()

    def ekle(fonk, sinif, tur, kos, sinif_adi="", alt="", kaynak="Ek-1e", sld=""):
        anahtar = f"{fonk}|{sinif}"
        if anahtar in adlar:
            fonk = f"{fonk} ({caption(tur)})"
            anahtar = f"{fonk}|{sinif}"
        if anahtar in adlar:
            return
        adlar.add(anahtar)
        satirlar.append({"anahtar": anahtar, "fonksiyon": fonk, "geometri": sinif, "mpyy_tur": tur,
                         "kosullar": json.dumps(kos, ensure_ascii=False), "detay_sinifi": sinif_adi,
                         "detay_alt_sinifi": alt, "kaynak": kaynak, "sld_kurali": sld})

    for r in kayitlar:
        tip = r["plan_gml_tipi"]
        if "+" in tip:  # NİP yolları: Yolorta + AdaKenari + DigerYolNesneleri
            kod = _YOL_TIPI_ADI.get(r["sembol_adi"])
            ekle(r["sembol_adi"], "cizgi", "Yolorta", {"YolTip": kod} if kod else {},
                 r["detay_sinifi"], r["detay_alt_sinifi"])
            continue
        sinif = sinif_of(tip)
        if sinif is None:
            continue
        kos = sld_kosullari(tip).get(r["sld_kurali"], {})
        ekle(r["sembol_adi"], sinif, tip, kos, r["detay_sinifi"], r["detay_alt_sinifi"], sld=r["sld_kurali"])

    for ad, kod in _PLATFORM_SATIRLARI:
        ekle(ad, "alan", ROAD_PLATFORM_TYPE, {"DigerYolNesneTip": kod}, "ALAN KULLANIMLARI", "KARAYOLLARI", "şema")
    codelists = _schema()["codelists"]
    for kod in codelists.get("AdaKenariCizgiTip", []):
        ekle(f"ADA KENARI ({_KOD_ADI.get(kod, caption(kod).upper())})", "cizgi", "AdaKenari", {"AdaKenariCizgiTip": kod},
             "ALAN KULLANIMLARI", "KARAYOLLARI", "şema")

    temsil = {s["mpyy_tur"] for s in satirlar}
    for ft in _schema()["feature_types"]:
        sinif = sinif_of(ft["name"])
        if sinif is None or ft["name"] in temsil:
            continue
        grup, alt = _SEMA_GRUBU.get(ft["name"], ("ŞEMADAKİ DİĞER TÜRLER", caption(ft["name"]).upper()))
        enum = next((f for f in ft["fields"] if f["type"] == "enum" and f.get("required")), None)
        if enum and codelists.get(enum.get("codelist")):
            for kod in codelists[enum["codelist"]]:
                ekle(f"{_TUR_ADI.get(ft['name'], caption(ft['name']).upper())}: "
                     f"{_KOD_ADI.get(kod, caption(kod).upper())}", sinif, ft["name"],
                     {enum["name"]: kod}, grup, alt, kaynak="şema")
        else:
            ekle(_TUR_ADI.get(ft["name"], caption(ft["name"]).upper()), sinif, ft["name"], {}, grup, alt,
                 kaynak="şema")
    return tuple(satirlar)


@lru_cache(maxsize=None)
def tur_etiketi(tur: str) -> str:
    """Türün lejant ve formdaki Türkçe adı: tek fonksiyonluysa o, yoksa ortak alt sınıf."""
    if tur in _TUR_ADI:
        return _TUR_ADI[tur]
    rows = [r for r in katalog_satirlari() if r["mpyy_tur"] == tur]
    if len(rows) == 1:
        return rows[0]["fonksiyon"]
    altlar = {r["detay_alt_sinifi"] for r in rows if r["kaynak"] == "Ek-1e" and r["detay_alt_sinifi"]}
    if len(altlar) == 1:
        return altlar.pop()
    return caption(tur).upper()


def alt_kural_etiketi(tur: str, baslik: str, filtre: str) -> str:
    """SLD alt kuralının Türkçe adı: aynı kurala bağlı katalog fonksiyonu, yoksa koda uyan satır."""
    rows = [r for r in katalog_satirlari() if r["mpyy_tur"] == tur]
    for r in rows:
        if baslik and r["sld_kurali"] == baslik:
            return r["fonksiyon"]
    kod = re.findall(r"\"?([A-Za-z_][A-Za-z0-9_]*)\"?\s*=\s*'([^']+)'", filtre or "")
    if kod:
        for r in rows:
            if json.loads(r["kosullar"]) == dict(kod):
                return r["fonksiyon"]
        return caption(kod[-1][1]).upper()
    return (baslik or "").replace("_", " ")


def varsayilan_ust_grup(sinif: str) -> str:
    """Yeni nesnede seçili gelecek üst konu grubu: sınıfta en çok fonksiyonu olan grup."""
    from collections import Counter
    sayac = Counter(r["detay_sinifi"] for r in katalog_satirlari() if r["geometri"] == sinif)
    return sayac.most_common(1)[0][0] if sayac else ""


def fonksiyon_satiri(tur: str, nitelik: dict, sinif: str | None = None) -> dict | None:
    """fonksiyon_bul ile aynı seçim; katalog satırının tamamı (grup ve alt sınıf için)."""
    ad = fonksiyon_bul(tur, nitelik, sinif)
    return next((s for s in katalog_satirlari() if s["fonksiyon"] == ad), None) if ad else None


def fonksiyon_bul(tur: str, nitelik: dict, sinif: str | None = None) -> str | None:
    """Tür ve kod alanlarına uyan katalog fonksiyonu (yol aracı için)."""
    genel = ilk = None
    for s in katalog_satirlari():
        if s["mpyy_tur"] != tur or (sinif and s["geometri"] != sinif):
            continue
        kos = json.loads(s["kosullar"])
        if kos and all(str(nitelik.get(k)) == str(v) for k, v in kos.items()):
            return s["fonksiyon"]
        if not kos and genel is None:
            genel = s["fonksiyon"]
        if ilk is None:
            ilk = s["fonksiyon"]
    # Koşula uyan satır yoksa: koşulsuz satır, o da yoksa türün ilk satırı
    return genel or ilk


# ---------------------------------------------------------------------------
# GeoPackage üretimi
# ---------------------------------------------------------------------------
def create_birlesik_workspace(output_path: str, crs="EPSG:5253", olcek: int = 5000) -> str:
    """Birleşik (üç katmanlı) MPYY 1.1.7 NİP GeoPackage'ı üretir."""
    from .plan_olcegi import olcek_gecerli
    secili_olcek = olcek_gecerli(olcek)
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"Hedef dosya zaten mevcut: {output}")
    if output.suffix.lower() != ".gpkg":
        raise ValueError("Çıktı uzantısı .gpkg olmalıdır.")
    srs = _crs_srs(crs)
    staging = output.parent / (".nip-" + uuid.uuid4().hex)
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / "dataset.gpkg"
    try:
        ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(staged))
        if ds is None:
            raise RuntimeError("GeoPackage oluşturulamadı.")
        for sinif, spec in SINIFLAR.items():
            lyr = ds.CreateLayer(spec["tablo"], srs, spec["ogr"],
                                 options=["FID=fid", "GEOMETRY_NAME=geom", "SPATIAL_INDEX=YES"])
            # Sıra önemli: yeni nesnede varsayılanlar alan sırasıyla hesaplanır; tür, grup ve alt
            # sınıf fonksiyondan türetildiği için fonksiyon önce gelir.
            for ad, w in ((FONK, 254), (TUR, 64), (UST, 128), (ALT, 128)):
                d = ogr.FieldDefn(ad, ogr.OFTString)
                d.SetWidth(w)
                lyr.CreateField(d)
            for ad, tip, _ in CIZIM_ALANLARI:
                lyr.CreateField(ogr.FieldDefn(ad, tip))
            for f in birlesik_alanlar(sinif):
                if lyr.CreateField(ogr.FieldDefn(f["name"], _OGR_FIELD[f["type"]])) != 0:
                    raise RuntimeError(f"Alan oluşturulamadı: {spec['tablo']}.{f['name']}")
        kat = ds.CreateLayer(KATALOG, None, ogr.wkbNone, options=["FID=fid"])
        for ad in ("anahtar", "fonksiyon", "geometri", "mpyy_tur", "kosullar", "detay_sinifi",
                   "detay_alt_sinifi", "kaynak", "sld_kurali"):
            kat.CreateField(ogr.FieldDefn(ad, ogr.OFTString))
        for s in katalog_satirlari():
            feat = ogr.Feature(kat.GetLayerDefn())
            for k, v in s.items():
                feat.SetField(k, v)
            kat.CreateFeature(feat)
        # Açılır listeler için tekrarsız üst grup ve alt sınıf tabloları
        ust_t = ds.CreateLayer(UST_TABLO, None, ogr.wkbNone, options=["FID=fid"])
        alt_t = ds.CreateLayer(ALT_TABLO, None, ogr.wkbNone, options=["FID=fid"])
        for ad in ("geometri", UST):
            ust_t.CreateField(ogr.FieldDefn(ad, ogr.OFTString))
        for ad in ("geometri", UST, ALT):
            alt_t.CreateField(ogr.FieldDefn(ad, ogr.OFTString))
        ust_g, alt_g = [], []
        for s in katalog_satirlari():
            u = (s["geometri"], s["detay_sinifi"])
            a = (s["geometri"], s["detay_sinifi"], s["detay_alt_sinifi"])
            if u not in ust_g:
                ust_g.append(u)
            if a not in alt_g:
                alt_g.append(a)
        for tablo, satirlar, adlar in ((ust_t, ust_g, ("geometri", UST)), (alt_t, alt_g, ("geometri", UST, ALT))):
            for satir in satirlar:
                feat = ogr.Feature(tablo.GetLayerDefn())
                for ad, v in zip(adlar, satir):
                    feat.SetField(ad, v)
                tablo.CreateFeature(feat)
        ds = None

        con = sqlite3.connect(staged)
        try:
            con.execute("CREATE TABLE mpyy_metadata (dataset_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, "
                        "workspace_kind TEXT NOT NULL, plan_levels TEXT NOT NULL, "
                        "plan_olcegi INTEGER NOT NULL DEFAULT 5000)")
            con.execute("INSERT INTO mpyy_metadata VALUES (?, ?, ?, ?, ?)",
                        (str(uuid.uuid4()), 1, KIND, "NIP", secili_olcek))
            con.execute(
                "CREATE TABLE layer_styles (id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), "
                "f_table_schema TEXT(256), f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), "
                "styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, owner TEXT(30), ui TEXT(30), "
                "update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))")
            con.execute("INSERT INTO gpkg_contents(table_name, data_type, identifier) "
                        "VALUES ('layer_styles', 'attributes', 'layer_styles')")
            con.commit()
        finally:
            con.close()
        from .nip_workspace import sqlite_artiklarini_temizle
        sqlite_artiklarini_temizle(output)
        os.replace(staged, output)
    finally:
        if staging.exists():
            for item in staging.glob("*"):
                with contextlib.suppress(OSError):
                    item.unlink()
            with contextlib.suppress(OSError):
                staging.rmdir()

    refs = {s: _expr_string(SINIFLAR[s]["tablo"]) for s in SINIFLAR}
    tablolar = {k: QgsVectorLayer(f"{output}|layername={t}", t, "ogr")
                for k, t in (("katalog", KATALOG), ("ust", UST_TABLO), ("alt", ALT_TABLO))}
    for sinif, spec in SINIFLAR.items():
        lyr = QgsVectorLayer(f"{output}|layername={spec['tablo']}", spec["tablo"], "ogr")
        if not lyr.isValid():
            continue
        configure_birlesik_layer(lyr, sinif, tablolar, _expr_string(KATALOG), refs, tam_stil=True,
                                 olcek=secili_olcek)
        with contextlib.suppress(Exception):
            stili_veritabanina_yaz(lyr, "MPYY 1.1.7 Birleşik", "MPYY 1.1.7 Birleşik NİP formu ve stili")
    return str(output)


# ---------------------------------------------------------------------------
# Form, varsayılanlar, stil
# ---------------------------------------------------------------------------
def _layout_drag_drop():
    if hasattr(Qgis, "AttributeFormLayout"):
        return Qgis.AttributeFormLayout.DragAndDrop
    return QgsEditFormConfig.EditorLayout.TabLayout


def _container(name, parent, groupbox=True):
    c = QgsAttributeEditorContainer(name, parent)
    if hasattr(Qgis, "AttributeEditorContainerType"):
        c.setType(Qgis.AttributeEditorContainerType.GroupBox if groupbox else Qgis.AttributeEditorContainerType.Tab)
    else:
        c.setIsGroupBox(groupbox)
    return c


def _deger_listesi(tablo: QgsVectorLayer, anahtar: str, filtre: str) -> QgsEditorWidgetSetup:
    """Tam genişlikte açılır liste (ValueRelation); filtre current_value() ile canlı süzülür."""
    return QgsEditorWidgetSetup("ValueRelation", {
        "Layer": tablo.id(), "LayerName": tablo.name(), "LayerSource": tablo.source(),
        "LayerProviderName": "ogr", "Key": anahtar, "Value": anahtar, "FilterExpression": filtre,
        "AllowNull": True, "OrderByValue": True, "AllowMulti": False, "UseCompleter": False,
    })


def configure_birlesik_layer(layer: QgsVectorLayer, sinif: str, tablolar: dict, katalog_ref: str,
                             refs: dict, fast_ids: dict | None = None, tam_stil: bool = False,
                             olcek: int = 5000) -> None:
    """Formu, fonksiyon listelerini, varsayılan değerleri, kontrolü ve stili kurar.

    tablolar: {"katalog", "ust", "alt"} -> fonksiyon kataloğu, üst grup ve alt sınıf tabloları.
    """
    from .plan_olcegi import KATMAN_OLCEK_OZELLIGI, olcek_gecerli
    secili_olcek = olcek_gecerli(olcek)
    if sinif == "cizgi":
        from .nip_workspace import yolorta_alanlarini_tamamla
        yolorta_alanlarini_tamamla(layer)
        from .nip_workspace import elle_kenar_alani_tamamla
        elle_kenar_alani_tamamla(layer)
    elif sinif == "alan":
        from .nip_workspace import karma_alanlari_tamamla
        karma_alanlari_tamamla(layer)
    fields = layer.fields()
    codelists = _schema()["codelists"]
    alanlar = birlesik_alanlar(sinif)
    i = fields.indexFromName("fid")
    if i >= 0:
        layer.setEditorWidgetSetup(i, QgsEditorWidgetSetup("Hidden", {}))

    # Yerel 5000 şablonundaki gibi: önce üst konu grubu, sonra alt sınıf, en son o alt
    # sınıfın plan fonksiyonları. Seçilmeyen basamak süzmez (bütün liste görünür).
    geo = f"\"geometri\" = '{sinif}'"
    ust_secili = f"current_value('{UST}')"
    alt_secili = f"current_value('{ALT}')"
    ui, ai, fi = fields.indexFromName(UST), fields.indexFromName(ALT), fields.indexFromName(FONK)
    layer.setFieldAlias(ui, "Üst konu grubu")
    layer.setFieldAlias(ai, "Alt sınıf")
    layer.setFieldAlias(fi, "Plan fonksiyonu (Ek-1e)")
    layer.setEditorWidgetSetup(ui, _deger_listesi(tablolar["ust"], UST, geo))
    layer.setEditorWidgetSetup(ai, _deger_listesi(
        tablolar["alt"], ALT, f"{geo} AND ({ust_secili} IS NULL OR \"{UST}\" = {ust_secili})"))
    katalog = tablolar["katalog"]
    layer.setEditorWidgetSetup(fi, QgsEditorWidgetSetup("ValueRelation", {
        "Layer": katalog.id(), "LayerName": katalog.name(), "LayerSource": katalog.source(),
        "LayerProviderName": "ogr", "Key": "fonksiyon", "Value": "fonksiyon",
        "FilterExpression": (f"{geo} AND ({ust_secili} IS NULL OR \"detay_sinifi\" = {ust_secili}) "
                             f"AND ({alt_secili} IS NULL OR \"detay_alt_sinifi\" = {alt_secili})"),
        "AllowNull": True, "OrderByValue": True, "AllowMulti": False, "UseCompleter": False,
    }))
    satir = f"get_feature({katalog_ref}, 'anahtar', \"{FONK}\" || '|{sinif}')"
    # Fonksiyonu araçla yazılmış ya da aktarılmış nesnede grup ve sınıf fonksiyondan dolar;
    # güncellemede uygulanmaz, yoksa formda seçilen grup eski fonksiyona geri dönerdi.
    # Yeni nesnede üst konu grubu varsayılan olarak seçili gelir (alan ve çizgide ALAN
    # KULLANIMLARI); öğrenci değiştirebilir.
    v_ust, v_alt, v_fonk = VARSAYILAN.get(sinif, (varsayilan_ust_grup(sinif), None, None))
    layer.setDefaultValueDefinition(ui, QgsDefaultValue(
        f"coalesce(\"{UST}\", attribute({satir}, 'detay_sinifi'), {_q(v_ust or '')})", False))
    alt_yedek = f", {_q(v_alt)}" if v_alt else ""
    layer.setDefaultValueDefinition(ai, QgsDefaultValue(
        f"coalesce(\"{ALT}\", attribute({satir}, 'detay_alt_sinifi'){alt_yedek})", False))
    if v_fonk:
        # Çizgide yeni nesne 1. derece yol olarak gelir (Yolorta, YolTip = 1DereceYol).
        layer.setDefaultValueDefinition(fi, QgsDefaultValue(f"coalesce(\"{FONK}\", {_q(v_fonk)})", False))
    ti = fields.indexFromName(TUR)
    layer.setFieldAlias(ti, "MPYY nesne türü")
    # Güncellemede uygulanan varsayılan, değer değişmiyorsa alanın kendi boş değerini döndürür: QGIS
    # her düzenlemede (düğüm taşımada da) sonucu nesnedeki değerle karşılaştırır; türsüz NULL, alanın
    # boş değerinden farklı sayılır ve boş alan her seferinde "değişti" diye yeniden yazılırdı (geri
    # alma adımı, nitelik sinyali, yakalama dizini). Yazılan değerler aynıdır.
    layer.setDefaultValueDefinition(ti, QgsDefaultValue(
        f"with_variable('nip_tur', attribute({satir}, 'mpyy_tur'), "
        f"if(\"{FONK}\" IS NULL OR trim(\"{FONK}\") = '', "
        f"if(\"{TUR}\" IS NULL, \"{TUR}\", NULL), "
        f"coalesce(@nip_tur, \"{TUR}\")))", True))
    cfg = layer.editFormConfig()
    cfg.setReadOnly(ti, True)

    kosullu = set()
    for s in katalog_satirlari():
        if s["geometri"] == sinif:
            kosullu |= set(json.loads(s["kosullar"]))
    for f in alanlar:
        idx = fields.indexFromName(f["name"])
        if idx < 0:
            continue
        layer.setFieldAlias(idx, next((a for n, _, a in YOLORTA_EK_ALANLAR if n == f["name"]), caption(f["name"])))
        if f["type"] == "enum" and f.get("codelist") in codelists:
            entries = [{"(boş)": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"}] + \
                [{caption(c): c} for c in codelists[f["codelist"]]]
            layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("ValueMap", {"map": entries}))
        elif f["type"] == "dateTime":
            layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("DateTime", {
                "allow_null": True, "calendar_popup": True, "display_format": "dd.MM.yyyy",
                "field_format": "yyyy-MM-ddTHH:mm:ss", "field_iso_format": True}))
        if f["name"] in NUMERIC_RULES:
            mn, mx, step, prec, _ = NUMERIC_RULES[f["name"]]
            layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("Range", {
                "Min": mn, "Max": mx, "Step": step, "Precision": prec, "Style": "SpinBox", "AllowNull": True}))
        if f["name"] in kosullu:
            # Fonksiyonun belirlediği kod; fonksiyon belirlemiyorsa öğrencinin seçimi korunur (boşsa
            # alanın kendi boş değeri: coalesce türsüz NULL döndürür, yukarıdaki türdeki gibi).
            layer.setDefaultValueDefinition(idx, QgsDefaultValue(
                f"with_variable('nip_kod', map_get(json_to_map(attribute({satir}, 'kosullar')), '{f['name']}'), "
                f"if(@nip_kod IS NULL, \"{f['name']}\", @nip_kod))", True))
    if sinif == "alan":
        ki, pi = fields.indexFromName(KARMA_KADEME), fields.indexFromName(KONUT_PAYI)
        if ki >= 0:
            layer.setFieldAlias(ki, KARMA_KADEME_ETIKETI)
            layer.setEditorWidgetSetup(ki, QgsEditorWidgetSetup("ValueMap", {"map": [
                {"(boş)": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"}] + [{k: k} for k in YOGUNLUK_KADEMELERI]}))
        if pi >= 0:
            layer.setFieldAlias(pi, KONUT_PAYI_ETIKETI)
            layer.setEditorWidgetSetup(pi, QgsEditorWidgetSetup("Range", {
                "Min": 1.0, "Max": 100.0, "Step": 5.0, "Precision": 0, "Style": "SpinBox", "AllowNull": True}))
    if sinif == "cizgi":
        yi = fields.indexFromName("YolGenisligi")
        # Enkesit alanları yalnız Yolorta'da doldurulur; diğer türlerde ifade mevcut değeri korur.
        layer.setDefaultValueDefinition(yi, QgsDefaultValue(yol_genisligi_ifadesi(), True))
        cfg.setReadOnly(yi, True)  # genişlik enkesitten hesaplanır
        layer.setFieldAlias(yi, "Yol genişliği (m, enkesitten)")
        for ad, deger in YOLORTA_VARSAYILAN.items():
            # Yalnız Yolorta'da; diğer çizgi türlerinde enkesit boş kalır.
            layer.setDefaultValueDefinition(fields.indexFromName(ad), QgsDefaultValue(
                f"CASE WHEN \"{TUR}\" = 'Yolorta' THEN coalesce(\"{ad}\", {deger!r}) ELSE \"{ad}\" END", False))
        for ad, _, _ in YOLORTA_EK_ALANLAR:
            layer.setEditorWidgetSetup(fields.indexFromName(ad), enkesit_duzenleyici(ad))
        ei = fields.indexFromName(ELLE_KENAR)
        if ei >= 0:
            layer.setFieldAlias(ei, ELLE_KENAR_ETIKETI)
            layer.setEditorWidgetSetup(ei, QgsEditorWidgetSetup("ValueMap", {"map": [
                {"Yol ağından (otomatik)": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"}, {"Elle çizildi": 1}]}))
    layer.setEditFormConfig(cfg)

    # Çizim bilgisi: çizen, ilk çizim ve son düzenleme (yerel 5000 şablonundaki gibi)
    for ad, _, alias in CIZIM_ALANLARI:
        idx = fields.indexFromName(ad)
        if idx < 0:
            continue
        layer.setFieldAlias(idx, alias)
        cfg.setReadOnly(idx, True)
    if fields.indexFromName("cizen") >= 0:
        layer.setDefaultValueDefinition(fields.indexFromName("cizen"), QgsDefaultValue("@user_full_name", False))
        layer.setDefaultValueDefinition(fields.indexFromName("ilk_tarih"), QgsDefaultValue("now()", False))
        layer.setDefaultValueDefinition(fields.indexFromName("son_tarih"), QgsDefaultValue("now()", True))
        for ad in ("ilk_tarih", "son_tarih"):
            layer.setEditorWidgetSetup(fields.indexFromName(ad), QgsEditorWidgetSetup("DateTime", {
                "allow_null": True, "calendar_popup": False, "display_format": "dd.MM.yyyy HH:mm",
                "field_iso_format": False}))
    layer.setEditFormConfig(cfg)

    apply_check_expression(layer, build_birlesik_check_expression(sinif, refs, fast_ids, katalog_ref))
    _olcu_alani(layer, sinif)
    _build_form(layer, sinif)
    layer.setCustomProperty(SINIF_PROPERTY, sinif)
    layer.setCustomProperty(KATMAN_OLCEK_OZELLIGI, secili_olcek)
    if tam_stil:
        layer.setRenderer(tam_renderer(sinif, olcek=secili_olcek).clone())
    if sinif == "cizgi":  # genişlik her aksa yazılmaz, yol genişlik sembolü gösterir
        from .yol_genislik_sembolu import etiketleri_kur
        etiketleri_kur(layer, f"\"{TUR}\" = '{ROAD_CENTER_TYPE}'", olcek=secili_olcek)
    if tam_stil:
        sinir_yazilari(layer, _SINIR_YAZILARI.get(sinif, []), olcek=secili_olcek)
    if sinif == "cizgi":
        _ada_kenari_varsayilanlari(layer)


# ---------------------------------------------------------------------------
# Ada kenarı koruması: toplu fonksiyon değişikliği ada kenarını yol ortasına çevirmez
# ---------------------------------------------------------------------------
# Yolorta ve AdaKenari aynı çizgi tablosundadır; tür fonksiyondan güncellemede uygulanan varsayılanla gelir.
# Öznitelik tablosunda bütün çizgiler seçilip fonksiyon yol yapılınca ada kenarları Yolorta'ya dönüyor, canlı
# izleyici bunların çevresine yeni platform ve kenar kuruyordu. Ada kenarı yol motorunun ürünüdür: türü ve kod
# alanları başka türün fonksiyonuyla değişmez, fonksiyonu geri yazılır.
_SATIR_KALIBI = re.compile(r"get_feature\([^()]*?, 'anahtar', \"fonksiyon\" \|\| '\|cizgi'\)")
_ADA_KENARI_KOSULU = f"\"{TUR}\" = 'AdaKenari' AND coalesce(attribute("
_KORUNAN_KATMANLAR: set = set()


def _ada_kenari_varsayilanlari(layer: QgsVectorLayer) -> int:
    """Fonksiyondan güncellemede yazılan varsayılanlar (tür ve kod alanları) ada kenarında yalnız ada kenarı
    fonksiyonuyla değişir. Proje dosyasından ya da eski stilden gelen katmanda da uygulanır; iki kez sarmaz."""
    fields = layer.fields()
    sayi = 0
    for i in range(fields.count()):
        tanim = layer.defaultValueDefinition(i)
        ifade = tanim.expression()
        m = _SATIR_KALIBI.search(ifade or "")
        if not tanim.applyOnUpdate() or m is None or _ADA_KENARI_KOSULU in ifade:
            continue
        ad = fields.at(i).name()
        layer.setDefaultValueDefinition(i, QgsDefaultValue(
            f"if({_ADA_KENARI_KOSULU}{m.group(0)}, '{TUR}'), '') <> 'AdaKenari', \"{ad}\", {ifade})", True))
        sayi += 1
    return sayi


@lru_cache(maxsize=1)
def _cizgi_katalogu() -> dict:
    """Çizgi fonksiyonu -> katalog satırı (toplu değişiklikte her nesne için katalog taranmaz)."""
    return {s["fonksiyon"]: s for s in katalog_satirlari() if s["geometri"] == "cizgi"}


def ada_kenarini_koru(layer: QgsVectorLayer) -> None:
    """Projedeki birleşik çizgi katmanında ada kenarının fonksiyonu başka türe (ör. yol) değiştirilirse geri
    yazılır ve öğrenci bir kez uyarılır; tür ve kod alanları zaten değişmez (_ada_kenari_varsayilanlari).
    Yuvalar katmanı kimliğiyle projeden alır: proje dışındaki katman tutulmaz (dosyası açık kalmaz)."""
    _ada_kenari_varsayilanlari(layer)
    lid = layer.id()
    if lid in _KORUNAN_KATMANLAR or QgsProject.instance().mapLayer(lid) is not layer:
        return
    _KORUNAN_KATMANLAR.add(lid)
    bekleyen: dict = {}

    def geri_yaz():
        isler = list(bekleyen)
        bekleyen.clear()
        lyr = QgsProject.instance().mapLayer(lid)
        if _eklenti_gitti() or lyr is None or not lyr.isEditable():
            return
        yigin = lyr.undoStack()
        if yigin is not None and yigin.index() < yigin.count():
            # Geri alma (Ctrl+Z) sinyali: öğrenci toplu değişikliği geri alıyor; yeniden yazılırsa geri alma
            # hiç ilerleyemez ve ileri alma yığını silinirdi.
            return
        fi, ki = lyr.fields().indexOf(FONK), lyr.fields().indexOf("AdaKenariCizgiTip")
        sayi = 0
        lyr.beginEditCommand("Ada kenarı fonksiyonu korundu")
        for fid in isler:
            f = lyr.getFeature(fid)
            if not f.isValid() or f[TUR] != "AdaKenari":
                continue
            eski = fonksiyon_bul("AdaKenari", {"AdaKenariCizgiTip": f[ki] if ki >= 0 else None}, "cizgi")
            if eski and f[FONK] != eski:
                sayi += bool(lyr.changeAttributeValue(fid, fi, eski))
        if sayi:
            lyr.endEditCommand()
        else:
            lyr.destroyEditCommand()  # boş geri alma adımı bırakılmaz
        if sayi:
            mesaj = (f"{sayi} ada kenarının fonksiyonu korundu: ada kenarı yol ortasına ya da başka türe "
                     f"çevrilemez. Toplu değişiklikte yalnız yol ortalarını seçin (süzgeç: \"{TUR}\" = 'Yolorta').")
            with contextlib.suppress(Exception):
                from qgis.utils import iface
                if iface is not None and iface.messageBar() is not None:
                    iface.messageBar().pushWarning("Ada kenarı", mesaj)

    def nitelik(fid, alan_no, deger):
        lyr = QgsProject.instance().mapLayer(lid)
        if lyr is None:
            return
        alanlar = lyr.fields()
        if not (0 <= alan_no < alanlar.count()) or alanlar.at(alan_no).name() != FONK:
            return
        satir = _cizgi_katalogu().get(deger)
        if satir is None or satir["mpyy_tur"] == "AdaKenari":
            return
        ti = alanlar.indexOf(TUR)
        istek = QgsFeatureRequest(fid).setFlags(REQ_NO_GEOMETRY).setSubsetOfAttributes([ti])
        f = next(lyr.getFeatures(istek), None)
        if f is None or f.attribute(ti) != "AdaKenari":
            return
        if _eklenti_gitti():
            return
        if not bekleyen:
            QTimer.singleShot(0, geri_yaz)  # alan hesaplayıcı döngüsü bitince bir kez
        bekleyen[fid] = True
    _bagla(layer.attributeValueChanged, nitelik, layer)
    _bagla(layer.willBeDeleted, lambda lid=lid: _KORUNAN_KATMANLAR.discard(lid), layer)


def _olcu_alani(layer: QgsVectorLayer, sinif: str) -> None:
    """Alan katmanında "Alan (ha)", çizgi katmanında "Uzunluk (m)" sanal alanı (izdüşüm biriminde)."""
    from qgis.core import QgsField
    from .compat import FIELD_DOUBLE
    ad, ifade, alias = {"alan": ("alan_ha", "round(area($geometry) / 10000, 4)", "Alan (ha)"),
                        "cizgi": ("uzunluk_m", "round(length($geometry), 1)", "Uzunluk (m)")}.get(sinif, (None,) * 3)
    if ad is None:
        return
    fields = layer.fields()
    for i in range(fields.count() - 1, -1, -1):
        if fields.at(i).name() == ad:
            layer.removeExpressionField(i)
    idx = layer.addExpressionField(ifade, QgsField(ad, FIELD_DOUBLE, "double"))
    layer.setFieldAlias(idx, alias)


def _build_form(layer, sinif):
    cfg = layer.editFormConfig()
    cfg.setLayout(_layout_drag_drop())
    root = cfg.invisibleRootContainer()
    root.clear()
    fields = layer.fields()

    def add(container, name):
        idx = fields.indexFromName(name)
        if idx >= 0:
            container.addChildElement(QgsAttributeEditorField(name, idx, container))

    genel = _container("Plan fonksiyonu", root)
    for name in (UST, ALT, FONK, TUR, "Kontrol"):
        add(genel, name)
    root.addChildElement(genel)
    for ft in turler(sinif):
        c = _container(tur_etiketi(ft["name"]), root)
        c.setVisibilityExpression(QgsOptionalExpression(QgsExpression(f"\"{TUR}\" = '{ft['name']}'")))
        if ft["name"] == ROAD_CENTER_TYPE:
            # Önce yol tipi ve enkesit, en altta hesaplanan genişlik
            add(c, "YolTip")
            for ad in YOLORTA_EK_ADLAR:
                add(c, ad)
            add(c, "YolGenisligi")
        else:
            for f in ft["fields"]:
                if f["name"] != "symbolizer":
                    add(c, fiziksel_ad(sinif, f["name"]))
            if ft["name"] == "AdaKenari" and layer.fields().indexFromName(ELLE_KENAR) >= 0:
                add(c, ELLE_KENAR)
        root.addChildElement(c)
    bilgi = _container("Çizim bilgisi", root)
    for name in ("alan_ha", "uzunluk_m", "cizen", "ilk_tarih", "son_tarih"):
        add(bilgi, name)
    root.addChildElement(bilgi)
    layer.setEditFormConfig(cfg)

    config = layer.attributeTableConfig()
    config.update(fields)
    cols = config.columns()
    order = {"Kontrol": 0, FONK: 1, TUR: 2, "alan_ha": 3, "uzunluk_m": 3, UST: 4, ALT: 5}
    cols.sort(key=lambda c: order.get(c.name, 6))
    config.setColumns(cols)
    layer.setAttributeTableConfig(config)


_SINIR_YAZILARI: dict = {}  # sınıf -> [(süzgeç, yazı, renk)], tam_renderer() doldurur
_RENDERER_CACHE = {}


def alt_turu_bos_kurali(ust, tur: str):
    """Türün e-Plan kurallarının hiçbirine uymayan nesneler için yedek alt kural; gerekmiyorsa None.

    Bazı SLD'lerde yalnız alt türlü kurallar vardır (ör. TEKNİK ALTYAPI ALANI: AltyapiTur, içme suyu:
    IcmesuTur). Alt türü boş ada hiçbir kurala uymaz, çizilmez; QGIS çizilmeyen nesneyi seçim ve bilgi
    araçlarında da atlar, ada silinmiş gibi görünür. Yedek kural türün ilk sembolüyle çizer; adı
    katalogdaki koşulsuz fonksiyon (varsa), yoksa "TÜR (ALT TÜRÜ SEÇİLMEMİŞ)"."""
    cocuklar = ust.children()
    if ust.symbol() is not None or not cocuklar or any(not c.filterExpression() for c in cocuklar):
        return None
    sembol = next((c.symbol() for c in cocuklar if c.symbol() is not None), None)
    if sembol is None:
        return None
    hicbiri = " OR ".join(f"({c.filterExpression()})" for c in cocuklar)
    genel = next((r["fonksiyon"] for r in katalog_satirlari()
                  if r["mpyy_tur"] == tur and r["kosullar"] == "{}"), None)
    return cpp_kopya(QgsRuleBasedRenderer.Rule(sembol.clone(), 0, 0, f"NOT coalesce({hicbiri}, false)",
                                     genel or f"{tur_etiketi(tur)} (ALT TÜRÜ SEÇİLMEMİŞ)"))


def tam_renderer(sinif: str, olcek: int = 5000) -> QgsRuleBasedRenderer:
    """Sınıfın bütün türlerinin e-Plan SLD'lerini "mpyy_tur" kuralları altında birleştirir."""
    from .plan_olcegi import VARSAYILAN_OLCEK, olcek_gecerli, renderer_olcekle
    secili = olcek_gecerli(olcek, VARSAYILAN_OLCEK)
    anahtar = (sinif, secili)
    if anahtar in _RENDERER_CACHE:
        return _RENDERER_CACHE[anahtar]
    if secili != VARSAYILAN_OLCEK:
        kopya = tam_renderer(sinif, VARSAYILAN_OLCEK).clone()
        renderer_olcekle(kopya, VARSAYILAN_OLCEK, secili)
        _RENDERER_CACHE[anahtar] = kopya
        return kopya
    _SINIR_YAZILARI[sinif] = []
    root = cpp_kopya(QgsRuleBasedRenderer.Rule(None))
    for ft in turler(sinif):
        uri = SINIFLAR[sinif]["uri"] + "?crs=EPSG:5253&" + "&".join(
            f"field={f['name']}:{'double' if f['type'] in ('double',) else 'integer' if f['type'] in ('int', 'long') else 'string'}"
            for f in ft["fields"])
        mem = QgsVectorLayer(uri, ft["name"], "memory")
        ust = cpp_kopya(QgsRuleBasedRenderer.Rule(None, 0, 0, f"\"{TUR}\" = '{ft['name']}'",
                                                  tur_etiketi(ft["name"])))
        rb = None
        if apply_sld_to_layer(mem, ft["name"]) and mem.renderer() is not None:
            rb = QgsRuleBasedRenderer.convertFromRenderer(mem.renderer())
        if rb is None:  # SLD QGIS'e yüklenemedi (ör. Yolorta yalnız etiket taşır): sade sembol
            ust.setSymbol(yedek_sembol(ft["geometry"]))
            root.appendChild(ust)
            continue
        tur_suzgeci = f"\"{TUR}\" = '{ft['name']}'"
        _SINIR_YAZILARI.setdefault(sinif, []).extend(
            (f"{tur_suzgeci} AND ({k})" if k else tur_suzgeci, yazi, renk)
            for k, yazi, renk in kayitli_sinir_yazilari(mem))
        cocuklar = rb.rootRule().children()
        if len(cocuklar) == 1 and not cocuklar[0].filterExpression():
            ust.setSymbol(cocuklar[0].symbol().clone() if cocuklar[0].symbol() else None)
            for alt in cocuklar[0].children():
                ust.appendChild(alt.clone())
        else:
            for c in cocuklar:
                ust.appendChild(c.clone())
        kavsak_etiketleri = {e for _t, e in KAVSAK_ADASI_TURLERI}
        for c in ust.children():
            if c.label() in kavsak_etiketleri:
                continue  # kavşak adası satırı (SLD yüklenirken eklendi)
            # Alt kural, katalogdaki Türkçe fonksiyon adıyla (SLD başlığı ya da kod eşleşmesi).
            baslik = "" if (c.label() or "").strip().isdigit() else c.label()
            c.setLabel(alt_kural_etiketi(ft["name"], baslik, c.filterExpression()))
        if ft["name"] == PLAN_BOUNDARY_TYPE and ust.children():
            # e-Plan SLD'si sınırı yalnız Nitelik'e göre çizer; Niteliği boş sınır hiç görünmüyordu.
            bos = ust.children()[0].clone()
            bos.setFilterExpression("coalesce(\"Nitelik\", '') = ''")
            bos.setLabel("PLAN ONAMA SINIRI (NİTELİK SEÇİLMEMİŞ)")
            ust.appendChild(bos)
        # Yedek, kardeş kuralların hepsinden sonra kurulur (boş Nitelikli sınır iki kez çizilmez);
        # kavşak adası kuralları PASİF YEŞİL'i yalnız böler, yedeğin kapsamını değiştirmez.
        yedek = alt_turu_bos_kurali(ust, ft["name"])
        if yedek is not None:
            ust.appendChild(yedek)
        if sinif == "alan":
            kavsak_adasi_kurallari(ust)
        root.appendChild(ust)
    root.appendChild(_secilmemis_kurali(sinif))
    # Eklentinin kendi sembolleri de (yedek ve "fonksiyonu seçilmemiş") 1:5000 zemin metresinde.
    # Piksel birimli kalınlıklar (SLD'de birimsiz) milimetreye: çıktı her biçimde aynı ölçüyle basılır.
    from .sld_font_markers import ciktiya_hazirla, harita_birimine, sembol_boyutunu_ayarla
    for kural in root.descendants():
        harita_birimine(kural.symbol())
        ciktiya_hazirla(kural.symbol())  # piksel -> mm, PNG tarama -> vektör: pafta her biçimde keskin
    secilmemis = root.children()[-1]
    if sinif == "nokta":  # SLD'den gelmeyen kendi işaretimiz de 7 mm
        sembol_boyutunu_ayarla(secilmemis.symbol(), nokta=True)
    if sinif == "cizgi":  # Ek-1e NİP yol genişlik sembolü (aksa yapışık, gerçek ölçüde)
        from .yol_genislik_sembolu import sembol_kurali
        root.appendChild(sembol_kurali(f"\"{TUR}\" = '{ROAD_CENTER_TYPE}'"))
    renderer = QgsRuleBasedRenderer(root)
    if sinif == "cizgi":
        from .yol_genislik_sembolu import en_uste_al
        en_uste_al(renderer)
    _RENDERER_CACHE[(sinif, VARSAYILAN_OLCEK)] = renderer  # alan_sira_ifadesi önbellekten okur
    if sinif == "alan":
        _ALAN_KADEMELERI.clear()
        _ALAN_KADEMELERI.update(_alan_kademeleri(renderer))
        statuleri_uste_al(renderer)
    return renderer


# Alan katmanında çizim sırası (kademe): 0 arazi kullanımı (adalar), 1 opak dolgulu statü (afet tehlikeli alan,
# OSB, milli park ...), 2 sınır ya da seyrek taramayla çizilen statü (sit alanı, plan onama sınırı, müdahale
# sınırları ...). Statü adaların üstünde bir statüdür (core/statu.py) ve Kontrol'de çakışma sayılmaz; sırasız
# çizimde nesnelerin okunma sırasına göre adaların altında kalıp paftada görünmüyordu.
_ALAN_KADEMELERI: dict = {}
_TUR_KURALI = re.compile(r'^"mpyy_tur" = \'([^\']+)\'$')


def _alan_kademeleri(renderer) -> dict:
    """{statü türü: 1 (opak dolgulu) ya da 2 (sınır, seyrek tarama)}: tam stilin tür kurallarından."""
    from .hizli_cizim import _sembol_renkleri
    from .statu import statu_turu_mu
    kademeler = {}
    for ust in renderer.rootRule().children():
        m = _TUR_KURALI.match(ust.filterExpression())
        if not m or not statu_turu_mu(m.group(1)):
            continue
        opak = False
        for kural in [ust] + list(ust.descendants()):
            if kural.symbol() is not None:
                dolgu, _kenar = _sembol_renkleri(kural.symbol())
                opak = opak or (dolgu is not None and dolgu.alpha() > 200)
        kademeler[m.group(1)] = 1 if opak else 2
    return kademeler


def alan_kademesi(tur) -> int:
    """Alan türünün çizim kademesi (0 ada, 1 opak statü, 2 sınır statüsü); resmî şemada katman sırası için de."""
    if not _ALAN_KADEMELERI:
        tam_renderer("alan")
    return _ALAN_KADEMELERI.get(str(tur), 0) if tur else 0


def alan_sira_ifadesi() -> str:
    """Kademe ifadesi: çizim sırası (orderBy) bununla küçükten büyüğe, en büyük en üstte."""
    if not _ALAN_KADEMELERI:
        tam_renderer("alan")
    parca = []
    for kademe in (2, 1):
        turler_ = sorted(t for t, k in _ALAN_KADEMELERI.items() if k == kademe)
        if turler_:
            liste = ", ".join(QgsExpression.quotedString(t) for t in turler_)
            parca.append(f"WHEN \"{TUR}\" IN ({liste}) THEN {kademe}")
    return f"CASE {' '.join(parca)} ELSE 0 END" if parca else "0"


def statuleri_uste_al(renderer) -> bool:
    """Alan stiline kademe çizim sırasını kurar: adalar altta, statüler üstte. Sıra zaten buysa False."""
    from qgis.core import QgsFeatureRequest
    if renderer is None:
        return False
    ifade = alan_sira_ifadesi()
    mevcut = renderer.orderBy().list()
    if renderer.orderByEnabled() and len(mevcut) == 1 and mevcut[0].expression().expression() == ifade:
        return False
    renderer.setOrderBy(QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause(ifade, True)]))
    renderer.setOrderByEnabled(True)
    return True


# Kavşak adaları (kavşak bir arazi kullanımı olmadığı için PASİF YEŞİL ALAN; türü KavsakTuru niteliğinde)
# lejantta ayrı satırdır: dönel kavşak orta adası, damla adası, ayırıcı ada, kavşak adası. Sıra lejant sırasıdır.
KAVSAK_ADASI_TURLERI = (("Dönel kavşak orta adası", "DÖNEL KAVŞAK ORTA ADASI"),
                        ("Ayırıcı ada", "DÖNEL KAVŞAK AYIRICI ADASI"),
                        ("Damla adası", "KANALİZE KAVŞAK DAMLA ADASI"),
                        ("Kavşak adası", "KAVŞAK ADASI"))
# Kavşak adası türü doğrudan alan başvurusuyla okunur. attribute(@feature, ...) çizim isteğine "bütün
# öznitelikler"i ekliyordu: her çizimde görünen her nesnenin Kontrol sanal alanı hesaplanırdı. Alanı
# olmayan katmanda (kavşak adası henüz çizilmemiş eski ya da yeni plan) başvuru NULL verir, coalesce
# onu '' yapar: sonuç eskisiyle aynıdır.
_KAVSAK_TURU = "coalesce(\"KavsakTuru\", '')"
_ESKI_KAVSAK_TURU = "coalesce(try(attribute(@feature, 'KavsakTuru')), '')"  # 1.13 ve öncesinin kayıtlı stilleri


def kavsak_suzgeclerini_yenile(renderer) -> int:
    """Eski sürümün kaydettiği stilde kavşak adası süzgeçlerini doğrudan alan başvurusuna çevirir
    (aynı sonuç; çizim bütün öznitelikleri istemez). Değişen kural sayısı."""
    if not isinstance(renderer, QgsRuleBasedRenderer):
        return 0
    sayi = 0
    for kural in renderer.rootRule().descendants():
        suzgec = kural.filterExpression()
        if _ESKI_KAVSAK_TURU in suzgec:
            kural.setFilterExpression(suzgec.replace(_ESKI_KAVSAK_TURU, _KAVSAK_TURU))
            sayi += 1
    return sayi


def _etiket_anahtari(etiket) -> str:
    """Kural etiketini karşılaştırma için sadeleştirir: birleşik şemada "PASİF YEŞİL ALAN",
    resmî şemanın SLD'sinde "PASIF_YESIL_ALAN"."""
    t = str(etiket or "").strip().upper().replace("_", " ")
    return t.translate(str.maketrans("İŞĞÜÖÇ", "ISGUOC"))


def kavsak_adasi_kurallari(ust) -> int:
    """PASİF YEŞİL ALAN alt kuralını kavşak adası olmayan nesnelere daraltır; her kavşak adası türüne
    aynı sembolle ayrı bir kural (lejant satırı) ekler. Damla ve ayırıcı adası 1.11.0'dan önce aynı
    türle ("Damla adası") yazılmıştı; o adalar damla satırında görünür. Eklenen kural sayısı."""
    from .plan_araclari import PASIF_YESIL
    eklenen = 0
    etiketler = {e for _t, e in KAVSAK_ADASI_TURLERI}
    if any(c.label() in etiketler for c in ust.children()):
        return 0  # zaten bölünmüş (SLD yüklenirken)
    for i, c in enumerate(list(ust.children())):
        if _etiket_anahtari(c.label()) != _etiket_anahtari(PASIF_YESIL) or not c.filterExpression():
            continue
        temel = c.filterExpression()
        bilinen = ", ".join(f"'{t}'" for t, _e in KAVSAK_ADASI_TURLERI)
        c.setFilterExpression(f"({temel}) AND {_KAVSAK_TURU} = ''")
        kurallar = [(f"({temel}) AND {_KAVSAK_TURU} = '{t}'", etiket) for t, etiket in KAVSAK_ADASI_TURLERI]
        # Elle yazılmış başka bir tür de görünsün (kavşak adası satırına).
        kurallar[-1] = (f"({temel}) AND {_KAVSAK_TURU} <> '' AND ({_KAVSAK_TURU} = 'Kavşak adası' OR "
                        f"{_KAVSAK_TURU} NOT IN ({bilinen}))", kurallar[-1][1])
        for j, (suzgec, etiket) in enumerate(kurallar):
            k = c.clone()
            k.setFilterExpression(suzgec)
            k.setLabel(etiket)
            ust.insertChild(i + 1 + j, k)
            eklenen += 1
        break
    return eklenen


SECILMEMIS_SUZGEC = f"coalesce(\"{TUR}\", '') = ''"
SECILMEMIS_ETIKET = "FONKSİYONU SEÇİLMEMİŞ"


def _secilmemis_kurali(sinif: str):
    """Plan fonksiyonu henüz seçilmemiş nesneler (ör. ada kenarlarından üretilen adalar).

    Tür kuralları mpyy_tur'a göre süzer; türü boş nesne hiçbir kurala girmez ve
    haritada görünmezdi. Turuncu kesik kenar ve açık dolguyla gösterilir.
    """
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
    if sinif == "alan":
        sembol = QgsFillSymbol.createSimple({"color": "254,243,199,150", "outline_color": "#d97706",
                                             "outline_width": "0.6", "outline_style": "dash"})
    elif sinif == "cizgi":
        sembol = QgsLineSymbol.createSimple({"line_color": "#d97706", "line_width": "0.6", "line_style": "dash"})
    else:
        sembol = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#fef3c7", "outline_color": "#d97706",
                                               "size": "3"})
    return cpp_kopya(QgsRuleBasedRenderer.Rule(sembol, 0, 0, SECILMEMIS_SUZGEC, SECILMEMIS_ETIKET))


def hizli_cizimde(layer) -> bool:
    """Katman hızlı çizimde (taslak kipi) mi: geçici sade stil taşır, daraltılmış tam stil
    HIZLI_CIZIM_STILI özelliğinde saklanır (lejant_daralt onu günceller, sade stile dokunmaz)."""
    deger = layer.customProperty(HIZLI_CIZIM) if layer is not None else None
    if isinstance(deger, str):
        return deger.strip().lower() not in ("", "0", "false", "hayir", "hayır", "no")
    return bool(deger)


def _bos_deger(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull())


_SUZGEC_PLANI: dict = {}  # sınıf -> tam stilin tür kuralları ve alt kural süzgeçlerinin okuduğu sütunlar


def _suzgec_plani(sinif: str) -> dict:
    """Lejant daraltmanın bir kez çıkarılan planı: her tür kuralı için (tür, alt kural süzgeçleri),
    süzgeçlerin okuduğu sütunlar, geometri ya da bütün öznitelikler gerekip gerekmediği ve süzgeçlerin
    yalnız sütun değerlerine bakıp bakmadığı (aynı değerli nesneler bir kez sınanır)."""
    tam = tam_renderer(sinif)
    plan = _SUZGEC_PLANI.get(sinif)
    if plan is not None and plan["tam"] is tam:
        return plan
    kurallar, sutunlar = [], {TUR}
    geometri = hepsi = False
    degere_bagli = True
    for ust in tam.rootRule().children():
        tur = None if ust.filterExpression() == SECILMEMIS_SUZGEC else ust.filterExpression().split("'")[1]
        altlar = []
        for alt in ust.children():
            suzgec = alt.filterExpression()
            altlar.append(suzgec)
            if not suzgec:
                continue
            e = QgsExpression(suzgec)
            okunan = set(e.referencedColumns())
            hepsi = hepsi or QgsFeatureRequest.ALL_ATTRIBUTES in okunan
            sutunlar |= okunan - {QgsFeatureRequest.ALL_ATTRIBUTES}
            geometri = geometri or e.needsGeometry()
            if (e.needsGeometry() or QgsFeatureRequest.ALL_ATTRIBUTES in okunan
                    or {"feature", "id", "geometry"} & set(e.referencedVariables())
                    or {"$id", "$currentfeature", "uuid", "rand", "randf", "now"} & set(e.referencedFunctions())):
                degere_bagli = False
        kurallar.append((tur, altlar))
    plan = {"tam": tam, "kurallar": kurallar, "sutunlar": sutunlar, "geometri": geometri, "hepsi": hepsi,
            "degere_bagli": degere_bagli}
    _SUZGEC_PLANI[sinif] = plan
    return plan


# Katman kimliği -> (stil nesnesinin adresi, lejant imzası). Lejant daraltmanın kurduğu stil o andan
# beri değişmediyse (lejantta kural kapatma, sembol düzenleme, başka stil, hızlı çizim stili değiştirir
# ve kaydı siler) ve kullanılan kurallar aynıysa stile dokunulmaz.
_LEJANT_DURUM: dict = {}
_LEJANT_IZLENEN: set = set()
_TASLAK_DURUM: dict = {}  # katman kimliği -> (imza, saklanan stilin sağlaması): hızlı çizimde saklanan stil
_LEJANT_ZAMANLAYICI: dict = {}
_BAGLAR: list = []  # (sinyal, yuva, sahip): eklenti kaldırılırken baglantilari_coz() çözer
_BU_MODUL = sys.modules.get(__name__)


def _bagla(sinyal, yuva, sahip=None) -> None:
    """``sahip``: sinyalin nesnesi (katman, zamanlayıcı). Çözerken silinmişse dokunulmaz: silinmiş Qt
    nesnesinin sinyalini çözmek QGIS'i çökertebilir, bağlantı nesneyle zaten düşmüştür."""
    sinyal.connect(yuva)
    _BAGLAR.append((sinyal, yuva, sahip))


def baglantilari_coz() -> None:
    """Eklenti kaldırılırken: lejant izlemenin katman sinyallerine bağlantıları çözülür, zamanlayıcılar
    durur, durumlar silinir (katmanlar eklentiden sonra da yaşar)."""
    from qgis.PyQt import sip
    while _BAGLAR:
        sinyal, yuva, sahip = _BAGLAR.pop()
        if sahip is not None and sip.isdeleted(sahip):
            continue
        with contextlib.suppress(TypeError, RuntimeError):
            sinyal.disconnect(yuva)
    for zamanlayici in list(_LEJANT_ZAMANLAYICI.values()):
        with contextlib.suppress(RuntimeError):
            zamanlayici.stop()
    for kayit in (_LEJANT_ZAMANLAYICI, _LEJANT_DURUM, _TASLAK_DURUM):
        kayit.clear()
    _LEJANT_IZLENEN.clear()
    _KORUNAN_KATMANLAR.clear()
    _proje_temizlendi()


def _eklenti_gitti() -> bool:
    """Eklenti kaldırıldı ya da yeniden yüklendi (bu modül artık sys.modules'ta değil): bağlantılar
    çözülür, yuva bir şey yapmaz (eski modül paketi diskten yeniden yüklemez)."""
    if sys.modules.get(__name__) is _BU_MODUL:
        return False
    baglantilari_coz()
    return True


def _lejant_durumunu_izle(layer) -> None:
    lid = layer.id()
    if lid in _LEJANT_IZLENEN:
        return
    _LEJANT_IZLENEN.add(lid)
    for sinyal in (layer.rendererChanged, layer.styleChanged):
        _bagla(sinyal, lambda *_a, lid=lid: _LEJANT_DURUM.pop(lid, None), layer)
    _bagla(layer.willBeDeleted, lambda lid=lid: (_LEJANT_DURUM.pop(lid, None), _TASLAK_DURUM.pop(lid, None),
                                                 _LEJANT_IZLENEN.discard(lid)), layer)


def _stil_adresi(layer):
    from qgis.PyQt import sip
    renderer = layer.renderer()
    return sip.unwrapinstance(renderer) if renderer is not None else None


def _sayim_gosteriliyor(layer) -> bool:
    """Katmanın lejantında nesne sayıları gösteriliyor mu (öyleyse lejant her daraltmada yenilenir)."""
    with contextlib.suppress(Exception):
        dugum = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
        deger = dugum.customProperty("showFeatureCount", 0) if dugum is not None else 0
        return str(deger).strip().lower() in ("1", "true")
    return False


def _lejanti_yenile(layer) -> None:
    with contextlib.suppress(Exception):
        from qgis.utils import iface
        if iface is not None and iface.layerTreeView() is not None:
            iface.layerTreeView().refreshLayerSymbology(layer.id())


def _lejant_imzasi(layer, sinif: str) -> tuple:
    """(imza, tür sayısı). İmza: katmanda çizilmiş türlerin kuralları ve onlarda kullanılan alt kurallar
    ((tam stildeki tür kuralının sırası, (kullanılan alt kuralların sırası, ...)), ...).

    Yalnız kural süzgeçlerinin okuduğu sütunlar okunur (Kontrol ve ölçü sanal alanları, geometri
    okunmaz); süzgeçler bir kez hazırlanır, aynı değerli nesneler bir kez sınanır."""
    plan = _suzgec_plani(sinif)
    fields = layer.fields()
    ti = fields.indexFromName(TUR)
    if plan["hepsi"]:  # süzgeç bütün öznitelikleri istiyor: Kontrol sanal alanı yine okunmaz
        adlar = [f.name() for f in fields if f.name() != "Kontrol"]
    else:
        adlar = sorted(plan["sutunlar"])
    req = QgsFeatureRequest().setSubsetOfAttributes(adlar, fields)
    if not plan["geometri"]:
        # setFlags öbür bayrakları siler: öznitelik alt kümesi bayrağı korunur.
        req.setFlags(req.flags() | QgsFeatureRequest.Flag.NoGeometry)
    okunan = [i for i in (fields.indexFromName(a) for a in adlar) if i >= 0]
    var = {}  # tür -> {değer anahtarı: temsilci nesne}
    for f in layer.getFeatures(req):
        tur = f.attribute(ti)
        if _bos_deger(tur) or str(tur) == "":
            tur = None  # fonksiyonu seçilmemiş
        if plan["degere_bagli"]:
            anahtar = tuple(None if _bos_deger(v) else (type(v).__name__, str(v))
                            for v in (f.attribute(i) for i in okunan))
        else:
            anahtar = f.id()
        var.setdefault(tur, {}).setdefault(anahtar, f)
    from qgis.core import QgsExpressionContext, QgsExpressionContextUtils
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    imza = []
    for i, (tur, altlar) in enumerate(plan["kurallar"]):
        if tur not in var:
            continue
        nesneler = list(var[tur].values())
        kullanilan = []
        for j, suzgec in enumerate(altlar):
            if not suzgec:
                kullanilan.append(j)
                continue
            e = QgsExpression(suzgec)
            e.prepare(ctx)  # alanı olmayan katmanda da (KavsakTuru) ilk değerlendirme doğru sonuç verir
            for f in nesneler:
                ctx.setFeature(f)
                if e.evaluate(ctx):
                    kullanilan.append(j)
                    break
        imza.append((i, tuple(kullanilan)))
    return tuple(imza), len(var)


def _daraltilmis_renderer(tam, imza) -> QgsRuleBasedRenderer:
    root = cpp_kopya(QgsRuleBasedRenderer.Rule(None))
    for i, kullanilan in imza:
        yeni = tam.rootRule().children()[i].clone()
        for j, alt in enumerate(list(yeni.children())):
            if alt.filterExpression() and j not in kullanilan:
                yeni.removeChild(alt)
        root.appendChild(yeni)
    renderer = QgsRuleBasedRenderer(root)
    renderer.setOrderBy(tam.orderBy())  # yol genişlik sembolü en üstte
    renderer.setOrderByEnabled(tam.orderByEnabled())
    return renderer


def _renderer_xml(renderer) -> str:
    """Renderer'ın XML'i (hızlı çizimin sakladığı biçimde)."""
    from qgis.core import QgsReadWriteContext
    from qgis.PyQt.QtXml import QDomDocument
    belge = QDomDocument()
    belge.appendChild(renderer.save(belge, QgsReadWriteContext()))
    return belge.toString()


def _kural_yapisi(renderer):
    """Kural tabanlı stilin türleri ve alt kuralları: {(tür süzgeci, alt kural süzgeçleri)}."""
    if not isinstance(renderer, QgsRuleBasedRenderer):
        return None
    return {(ust.filterExpression(), frozenset(c.filterExpression() for c in ust.children()))
            for ust in renderer.rootRule().children()}


def _beklenen_yapi(tam, imza) -> set:
    kurallar = tam.rootRule().children()
    return {(kurallar[i].filterExpression(),
             frozenset(kurallar[i].children()[j].filterExpression() for j in kullanilan)) for i, kullanilan in imza}


def _taslak_stilini_sakla(layer, tam, imza) -> None:
    """Hızlı çizimdeki katmanın daraltılmış tam stili uygulanmaz, saklanır: hızlı çizim kapanınca, proje
    kaydında ve tam stil gereken işlerde (pafta, e-Plan, sürüm) bu güncel stil kullanılır. Saklanan stil
    çizilmiş türlerin kurallarını zaten taşıyorsa aynen kalır (yalnız yeni tür ya da alt kural gelince
    yeniden kurulur)."""
    lid = layer.id()
    eski = layer.customProperty(HIZLI_CIZIM_STILI) or ""
    saglama = zlib.crc32(eski.encode("utf-8"))
    if _TASLAK_DURUM.get(lid) == (imza, saglama):
        return
    _lejant_durumunu_izle(layer)  # katman silinince kayıt da silinir
    if eski and _kural_yapisi(_stil_yukle(eski)) == _beklenen_yapi(tam, imza):
        _TASLAK_DURUM[lid] = (imza, saglama)
        return
    xml = _renderer_xml(_daraltilmis_renderer(tam, imza))
    layer.setCustomProperty(HIZLI_CIZIM_STILI, xml)
    _TASLAK_DURUM[lid] = (imza, zlib.crc32(xml.encode("utf-8")))


def taslak_stilini_guncelle(layer) -> None:
    """Hızlı çizimdeki birleşik katmanın saklanan tam stili o anki nesnelere göre güncellenir (hızlı
    çizim kapanmadan, proje kaydından ve tam stil gereken işlerden önce hizli_cizim çağırır)."""
    from .plan_olcegi import katman_olcegi
    sinif = layer.customProperty(SINIF_PROPERTY) if layer is not None else None
    if not sinif or not hizli_cizimde(layer):
        return
    imza, _n = _lejant_imzasi(layer, sinif)
    _taslak_stilini_sakla(layer, tam_renderer(sinif, olcek=katman_olcegi(layer)), imza)


def _lejant_uygula(layer: QgsVectorLayer, sinif: str, imza: tuple, tur_sayisi: int) -> int:
    """Hesaplanmış ``imza`` ile katmanın stilini (ya da hızlı çizimde saklanan tam stilini) günceller."""
    from .plan_olcegi import katman_olcegi
    olcek = katman_olcegi(layer)
    tam = tam_renderer(sinif, olcek=olcek)
    if hizli_cizimde(layer):
        _taslak_stilini_sakla(layer, tam, imza)
        return tur_sayisi
    durum = _LEJANT_DURUM.get(layer.id())
    if durum is not None and durum == (_stil_adresi(layer), imza, olcek):
        if _sayim_gosteriliyor(layer):
            _lejanti_yenile(layer)  # nesne sayıları değişmiş olabilir
        return tur_sayisi
    _lejant_durumunu_izle(layer)
    layer.setRenderer(_daraltilmis_renderer(tam, imza))
    layer.triggerRepaint()
    _lejanti_yenile(layer)
    _LEJANT_DURUM[layer.id()] = (_stil_adresi(layer), imza, olcek)
    return tur_sayisi


def lejant_daralt(layer: QgsVectorLayer) -> int:
    """Stili yalnız katmanda çizilmiş türlere ve kullanılan alt kurallara indirir.

    Tire'de fay sakınım alanı yoksa lejantta görünmez; çizildiği anda eklenir. Kullanılan kurallar
    değişmediyse ve stil bu arada başka yerden değiştirilmediyse stile dokunulmaz: yeniden çizim,
    yakalama dizini ve lejant yenilenmez. Hızlı çizimdeki katmanın sade stiline dokunulmaz;
    daraltılmış tam stil onun yerine katmanın HIZLI_CIZIM_STILI özelliğinde güncellenir.
    Döndürür: kalan tür sayısı.
    """
    sinif = layer.customProperty(SINIF_PROPERTY)
    if not sinif:
        return 0
    imza, tur_sayisi = _lejant_imzasi(layer, sinif)
    return _lejant_uygula(layer, sinif, imza, tur_sayisi)


def _lejant_eksik_imza(layer) -> tuple:
    """(eksik_mi, imza, tur_sayisi). Katmanın kural tabanlı stili çizilmiş türleri karşılıyor mu;
    imzayı tek taramada hesaplar ki gerekirse daraltma katmanı ikinci kez okumasın."""
    sinif = layer.customProperty(SINIF_PROPERTY) if layer is not None else None
    renderer = layer.renderer() if sinif else None
    if not isinstance(renderer, QgsRuleBasedRenderer):
        return False, None, 0
    mevcut = {}
    for ust in renderer.rootRule().children():
        mevcut.setdefault(ust.filterExpression(), set()).update(c.filterExpression() for c in ust.children())
    tam_kurallar = tam_renderer(sinif).rootRule().children()
    imza, tur_sayisi = _lejant_imzasi(layer, sinif)
    for i, kullanilan in imza:
        ust = tam_kurallar[i]
        if ust.filterExpression() not in mevcut:
            return True, imza, tur_sayisi
        altlar = ust.children()
        if any(altlar[j].filterExpression() not in mevcut[ust.filterExpression()] for j in kullanilan):
            return True, imza, tur_sayisi
    return False, imza, tur_sayisi


def lejant_eksik_mi(layer) -> bool:
    """Katmanın kural tabanlı stili, çizilmiş bir türün ya da kullanılan bir alt kuralın kuralını
    taşımıyor mu (o nesneler çizilmez, lejantta yoktur). Birleşik katman değilse ya da stil kural tabanlı
    değilse (kullanıcının kendi stili) False."""
    return _lejant_eksik_imza(layer)[0]


def _lejant_alanlari(sinif: str) -> set:
    """Lejantı değiştirebilen alanlar: tür ve kural süzgeçlerinin okuduğu kod alanları."""
    plan = _suzgec_plani(sinif)
    return set() if plan["hepsi"] else set(plan["sutunlar"])


def lejanti_izle(layer: QgsVectorLayer) -> None:
    """Katman değiştikçe (yarım saniye gecikmeyle) lejantı daraltır.

    Yalnız lejantı değiştirebilen olaylar zamanlayıcıyı başlatır: nesne ekleme ve silme, tür ya da
    kural süzgeçlerinin okuduğu kod alanlarının değişmesi, kaydetme, geri alma, veri değişimi. Son
    düzenleme tarihi gibi alanların değişmesi ve (süzgeçler geometriye bakmadığı için) geometri
    değişimi başlatmaz. Yol motorunun toplu yazımı sürerken beklenir, bitince bir kez çalışır.
    Hızlı çizimdeki katmanda sade stile dokunulmaz, saklanan tam stil güncellenir."""
    lid = layer.id()
    if lid in _LEJANT_ZAMANLAYICI:
        return
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(500)

    def calis():
        if _eklenti_gitti():
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if lyr is None:
            return
        if _TOPLU[0]:  # toplu yazım sürüyor (araya olay döngüsü girdi): bitince bir kez
            timer.start()
            return
        from .ultra_mod import etkin_mi as _ultra_etkin
        if _ultra_etkin():  # ultra taslak kipinde lejant daraltma ertelenir; mod kapanınca bir kez çalışır
            return
        lejant_daralt(lyr)
    _bagla(timer.timeout, calis, timer)
    _LEJANT_ZAMANLAYICI[lid] = timer
    sinif = layer.customProperty(SINIF_PROPERTY)
    ilgili = _lejant_alanlari(sinif) if sinif else set()

    def nitelik(_fid, alan_no, *_a):
        alanlar = layer.fields()
        if not ilgili or (0 <= alan_no < alanlar.count() and alanlar.at(alan_no).name() in ilgili):
            timer.start()
    _bagla(layer.attributeValueChanged, nitelik, layer)
    sinyaller = [layer.featureAdded, layer.featureDeleted, layer.afterCommitChanges, layer.afterRollBack,
                 layer.dataChanged]
    if sinif and _suzgec_plani(sinif)["geometri"]:
        sinyaller.append(layer.geometryChanged)
    for sig in sinyaller:
        _bagla(sig, lambda *_a, t=timer: t.start(), layer)
    _bagla(layer.willBeDeleted, lambda lid=lid: _LEJANT_ZAMANLAYICI.pop(lid, None), layer)


# ---------------------------------------------------------------------------
# Form bağlantıları: kopyalanan / taşınan / yeniden adlandırılan GeoPackage
# ---------------------------------------------------------------------------
_KATALOG_TABLOLARI = (KATALOG, UST_TABLO, ALT_TABLO)


def _gpkg_ve_tablo(kaynak: str) -> tuple[str, str]:
    """OGR kaynağından (dosya yolu, katman adı)."""
    parca = QgsProviderRegistry.instance().decodeUri("ogr", kaynak or "")
    return str(parca.get("path") or ""), str(parca.get("layerName") or "")


def _ayni_dosya(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False


def form_baglantilarini_duzelt(layer, project: QgsProject | None = None) -> int:
    """Birleşik plan katmanının açılır listeleri (fonksiyon kataloğu, üst grup, alt sınıf) kendi
    GeoPackage'ındaki tablolara bağlanır.

    Varsayılan form stili GeoPackage'a yazılırken bu tabloların tam dosya yolu da yazılır. Dosya
    kopyalanır, taşınır ya da yeniden adlandırılırsa stil eski dosyayı gösterir: QGIS tabloları bulamaz
    ("Missing layer form dependency"), listeler boş kalır ya da başka bir dosyanın kataloğu okunur.
    Katman projeye eklenirken (QGIS bağımlılıkları çözmeden önce) yol katmanın kendi dosyasına
    çevrilir; QGIS tabloları buradan bulur, projede yoksa kendisi yükler. Düzeltilen alan sayısı.
    """
    if not isinstance(layer, QgsVectorLayer) or layer.providerType() != "ogr" or _sunum_mu(layer):
        return 0
    gpkg, tablo = _gpkg_ve_tablo(layer.source())
    if not gpkg.lower().endswith(".gpkg") or tablo not in {s["tablo"] for s in SINIFLAR.values()}:
        return 0
    project = project or QgsProject.instance()
    sayi = 0
    for i in range(layer.fields().count()):
        kur = layer.editorWidgetSetup(i)
        if kur.type() != "ValueRelation":
            continue
        cfg = dict(kur.config())
        eski_yol, eski_tablo = _gpkg_ve_tablo(cfg.get("LayerSource", ""))
        if eski_tablo not in _KATALOG_TABLOLARI or (eski_yol and _ayni_dosya(eski_yol, gpkg)):
            continue
        cfg["LayerSource"] = f"{gpkg}|layername={eski_tablo}"
        for lyr in project.mapLayers().values():  # aynı dosyadan zaten yüklü tablo varsa ona bağla
            if isinstance(lyr, QgsVectorLayer) and lyr.providerType() == "ogr":
                yol, ad = _gpkg_ve_tablo(lyr.source())
                if ad == eski_tablo and _ayni_dosya(yol, gpkg):
                    cfg["Layer"], cfg["LayerName"] = lyr.id(), lyr.name()
                    break
        layer.setEditorWidgetSetup(i, QgsEditorWidgetSetup("ValueRelation", cfg))
        sayi += 1
    return sayi


def _katman_eklendi(layer) -> None:
    with contextlib.suppress(RuntimeError):
        form_baglantilarini_duzelt(layer)
        # Proje dosyasından açılan (eski sürümde kurulmuş) çizgi katmanı da ada kenarı korumasını alır.
        cizgi_mi = (isinstance(layer, QgsVectorLayer) and layer.providerType() == "ogr" and not _sunum_mu(layer)
                    and _gpkg_ve_tablo(layer.source())[1] == SINIFLAR["cizgi"]["tablo"])
        if cizgi_mi:
            ada_kenarini_koru(layer)


def form_baglantilarini_izle(project: QgsProject | None = None) -> None:
    """Eklenti açıkken projeye eklenen her birleşik plan katmanının form bağlantıları düzeltilir
    (layerWasAdded, QGIS'in form bağımlılığı denetiminden önce gelir)."""
    project = project or QgsProject.instance()
    _bagla(project.layerWasAdded, _katman_eklendi)
    for lyr in list(project.mapLayers().values()):
        _katman_eklendi(lyr)


# ---------------------------------------------------------------------------
# Sürükle-bırak: birleşik plan dosyası eklentinin düzeniyle açılır
# ---------------------------------------------------------------------------
# GeoPackage QGIS'e sürüklenince katmanlar dosyadaki varsayılan stille gelir. O stilin tür ve kod varsayılanları
# katalogu adıyla okur (get_feature('nip_fonksiyon_katalogu', ...)); katalog tablosu projede o adla yoksa her
# değişiklik mpyy_tur'u boşaltır: fonksiyon yazılır ama ada boyanmaz, yol ve ada kenarı yol motoruna görünmez.
# Sürüklenen dosya bu yüzden kaldırılıp "Birleşik veritabanı" yüklemesiyle (grup, katman adları, katalog
# tabloları, kimlikle bağlı varsayılanlar, ada kenarı koruması) yeniden açılır.
YUKLEME_PROPERTY = "nip/birlesik_yukleme"
_YUKLENIYOR = [0]
_BEKLEYEN: dict = {}  # layerWasAdded ile gelen, düzene alınacak birleşik katman kimlikleri
_OKUMADA: dict = {}  # proje dosyası okunurken gelenler: readProject'te süzülür
_OKUNUYOR = [False]  # layerLoaded(0, n) ile başlar; readProject / cleared ile biter


def _sunum_mu(layer) -> bool:
    """MPYY lejantının sunum katmanı (salt okunur, süzgeçli görünüm): plan katmanı gibi ele alınmaz."""
    return bool(layer.customProperty(SUNUM_PROPERTY))


def _birlesik_tablo_mu(layer) -> bool:
    if not isinstance(layer, QgsVectorLayer) or layer.providerType() != "ogr" or _sunum_mu(layer):
        return False
    gpkg, tablo = _gpkg_ve_tablo(layer.source())
    return gpkg.lower().endswith(".gpkg") and tablo in {s["tablo"] for s in SINIFLAR.values()}


def katalog_bagli_mi(layer, project: QgsProject | None = None) -> bool:
    """Tür varsayılanının okuduğu katalog katmanı projede var mı (kimliğiyle ya da adıyla)."""
    project = project or QgsProject.instance()
    i = layer.fields().indexOf(TUR)
    ifade = layer.defaultValueDefinition(i).expression() if i >= 0 else ""
    m = re.search(r"get_feature\(\s*'((?:[^']|'')+)'", ifade or "")
    if m is None:
        return True
    ad = m.group(1).replace("''", "'")
    return project.mapLayer(ad) is not None or bool(project.mapLayersByName(ad))


def _eklentinin(layer, project: QgsProject) -> bool:
    """Eklentinin yüklemesinden gelen katman: işaretli ya da (işaretten önceki sürümler) birleşik grubunda."""
    if layer.customProperty(YUKLEME_PROPERTY):
        return True
    grup = project.layerTreeRoot().findGroup(GROUP_NAME)
    return grup is not None and grup.findLayer(layer.id()) is not None


_PAKET_ADI = "Katmanları paketle"
_ONAR_YOLU = ("Veritabanı > 3. 'Veritabanını onar ve içe aktar…' ile dosyayı onarın; plan temiz bir veritabanına "
              "doğru tablo adları, katalog, stil ve formlarla aktarılır.")
_IPUCU_BAKILAN: set = set()  # bu oturumda bakılan dosyalar (her dosya bir kez taranır)


def paket_ipucu(gpkg: str, tablo: str) -> str | None:
    """Tablo adları değişmiş birleşik plan dosyası (QGIS 'Katmanları paketle': nip_alan "Alanlar" ...) için onarım
    ipucu; tablo böyle bir dosyanın plan tablosu değilse None."""
    from .plan_birlestir import _tablolar, yeniden_adlandirilmis_tablolar
    if not gpkg.lower().endswith(".gpkg") or not os.path.isfile(gpkg):
        return None
    try:
        tablolar = _tablolar(gpkg)
        if any(s["tablo"] in tablolar for s in SINIFLAR.values()):
            return None
        eslesme = yeniden_adlandirilmis_tablolar(gpkg, tablolar)
    except sqlite3.Error:
        return None
    if tablo not in eslesme.values() or not ({"nip_alan", "nip_cizgi"} & set(eslesme)):
        return None
    adlar = ", ".join(f"'{g}'" for _b, g in sorted(eslesme.items()))
    return (f"{Path(gpkg).name}: plan tablolarının adı değişmiş ({adlar}; QGIS '{_PAKET_ADI}' katman adını tablo "
            f"adı yapar). Eklenti bu dosyayı doğrudan açamaz. {_ONAR_YOLU}")


def _paket_ipucu_ver(layer) -> None:
    """Sürüklenen katman adı değişmiş bir plan tablosuysa dosya başına bir kez ipucu."""
    try:
        if not isinstance(layer, QgsVectorLayer) or layer.providerType() != "ogr":
            return
        gpkg, tablo = _gpkg_ve_tablo(layer.source())
    except RuntimeError:  # katman zamanlayıcıdan önce silindi
        return
    anahtar = os.path.normcase(os.path.realpath(gpkg)) if gpkg and gpkg.lower().endswith(".gpkg") else ""
    if not anahtar or anahtar in _IPUCU_BAKILAN:
        return
    _IPUCU_BAKILAN.add(anahtar)
    ipucu = paket_ipucu(gpkg, tablo)
    if ipucu is None:
        return
    with contextlib.suppress(Exception):
        from qgis.utils import iface
        if iface is not None and iface.messageBar() is not None:
            iface.messageBar().pushWarning("PLN3113", ipucu)


def _surukle_birak_eklendi(layer) -> None:
    if _YUKLENIYOR[0] or _eklenti_gitti():
        return
    if not _birlesik_tablo_mu(layer):
        with contextlib.suppress(RuntimeError):
            if not _OKUNUYOR[0]:
                QTimer.singleShot(0, lambda lyr=layer: _paket_ipucu_ver(lyr))
        return
    with contextlib.suppress(RuntimeError):
        if layer.customProperty(YUKLEME_PROPERTY):
            return
        if _OKUNUYOR[0]:
            _OKUMADA[layer.id()] = True
            return
        _beklet(layer.id())


def _beklet(lid: str) -> None:
    if not _BEKLEYEN:
        QTimer.singleShot(0, _bekleyenleri_duzenle)  # QGIS bırakma işini bitirince bir kez
    _BEKLEYEN[lid] = True


def _katman_okunuyor(i: int, n: int) -> None:
    if n > 0 and i < n:
        _OKUNUYOR[0] = True


def _proje_okundu(*_a) -> None:
    """Proje dosyasından gelen katmanlar olduğu gibi kalır; yalnız katalog bağı kopuk olanlar (sürüklenip
    kaydedilmiş proje) düzene alınır."""
    _OKUNUYOR[0] = False
    project = QgsProject.instance()
    kimlikler = list(_OKUMADA)
    _OKUMADA.clear()
    for lid in kimlikler:
        lyr = project.mapLayer(lid)
        if lyr is not None and not _eklentinin(lyr, project) and not katalog_bagli_mi(lyr, project):
            _beklet(lid)
    with contextlib.suppress(Exception):  # resmî şemada katman sırası (noktalar, çizgiler, alanlar; statüler üstte)
        from .nip_workspace import resmi_katman_sirasini_duzelt
        resmi_katman_sirasini_duzelt(project)


def _proje_temizlendi() -> None:
    _OKUNUYOR[0] = False
    _OKUMADA.clear()
    _BEKLEYEN.clear()


def _bekleyenleri_duzenle() -> None:
    kimlikler = list(_BEKLEYEN)
    _BEKLEYEN.clear()
    if _eklenti_gitti():
        return
    project = QgsProject.instance()
    dosyalar: dict = {}
    for lid in kimlikler:
        lyr = project.mapLayer(lid)
        if lyr is not None:
            gpkg = _gpkg_ve_tablo(lyr.source())[0]
            dosyalar.setdefault(os.path.normcase(os.path.realpath(gpkg)), (gpkg, []))[1].append(lid)
    for gpkg, lidler in dosyalar.values():
        try:
            sonuc = birlesik_dosyayi_duzenle(gpkg, project, lidler)
        except Exception as exc:  # noqa: BLE001 — öğrenci katmanları elle açılmış haliyle çalışmaya devam eder
            sonuc = {"uyari": f"Plan dosyası eklentinin düzenine alınamadı: {exc}"}
        with contextlib.suppress(Exception):
            from qgis.utils import iface
            if iface is not None and iface.messageBar() is not None and sonuc:
                if sonuc.get("uyari"):
                    iface.messageBar().pushWarning("PLN3113", sonuc["uyari"])
                else:
                    iface.messageBar().pushSuccess("PLN3113", sonuc["mesaj"])


def birlesik_dosyayi_duzenle(gpkg: str, project: QgsProject | None = None, yeni: list | None = None) -> dict | None:
    """Elle (sürükle-bırak, Katman Ekle) açılmış birleşik plan dosyasını eklentinin düzenine alır: dosyanın
    elle açılmış plan ve katalog katmanları kaldırılır, dosya load_birlesik_layers ile yeniden açılır, katalog
    bağı kopukken türü boşalmış nesneler katalogdan onarılır. Dosya zaten eklentiyle açıksa yalnız elle
    eklenen kopyalar kaldırılır. Kaydedilmemiş düzenleme varsa dokunulmaz.

    Dönüş: None (birleşik plan dosyası değil) ya da {"mesaj"} / {"uyari"}; "onarilan": {sınıf: sayı}.
    """
    project = project or QgsProject.instance()
    gpkg = str(Path(gpkg).resolve())
    if not QgsVectorLayer(f"{gpkg}|layername={KATALOG}", KATALOG, "ogr").isValid():
        from .plan_birlestir import _birlesik_imzasi
        if os.path.isfile(gpkg) and _birlesik_imzasi(gpkg, SINIFLAR["alan"]["tablo"]):
            return {"uyari": f"{Path(gpkg).name}: plan tabloları var ama fonksiyon kataloğu yok (dosya QGIS "
                             f"'{_PAKET_ADI}' ile kaydedilmiş olabilir). {_ONAR_YOLU}"}
        return None
    tablolar = {s["tablo"] for s in SINIFLAR.values()} | set(_KATALOG_TABLOLARI)
    ayni = []
    for lyr in project.mapLayers().values():
        if isinstance(lyr, QgsVectorLayer) and lyr.providerType() == "ogr" and not _sunum_mu(lyr):
            yol, tablo = _gpkg_ve_tablo(lyr.source())
            if tablo in tablolar and _ayni_dosya(yol, gpkg):
                ayni.append(lyr)
    yeni = set(yeni or ())
    acik = [lyr for lyr in ayni if lyr.id() not in yeni and _eklentinin(lyr, project)]
    kaldir = [lyr for lyr in ayni if not _eklentinin(lyr, project)]
    if any(lyr.isEditable() and lyr.isModified() for lyr in kaldir):
        return {"uyari": "Planın kaydedilmemiş düzenlemeleri var; katmanlar eklentinin düzenine alınmadı. "
                         "Düzenlemeleri kaydedin, katmanları projeden kaldırıp dosyayı yeniden sürükleyin."}
    ad = Path(gpkg).name
    if acik:
        _katmanlari_kaldir(kaldir, project)
        return {"mesaj": f"{ad} zaten eklentinin düzeniyle açık; sürüklenen kopya kaldırıldı."}
    _katmanlari_kaldir(kaldir, project)
    yuklenen = load_birlesik_layers(gpkg, project)
    onarilan = katalogdan_tur_onar(yuklenen)
    mesaj = f"{ad} eklentinin düzeniyle açıldı (Birleşik veritabanı)."
    if any(onarilan.values()):
        mesaj += (f" Türü boşalmış {sum(onarilan.values())} nesne katalogdan onarıldı"
                  + ("; yol ağı için Plan Çiz > Yol Ağını Onar'a basın." if onarilan.get("cizgi") else "."))
    return {"mesaj": mesaj, "onarilan": onarilan}


def _katmanlari_kaldir(katmanlar: list, project: QgsProject) -> None:
    """Katmanları kaldırır; bırakmada QGIS'in açtığı, boş kalan grupları da siler."""
    kok = project.layerTreeRoot()
    gruplar = []
    for lyr in katmanlar:
        dugum = kok.findLayer(lyr.id())
        ust = dugum.parent() if dugum is not None else None
        if ust is not None and ust is not kok and ust not in gruplar:
            gruplar.append(ust)
    project.removeMapLayers([lyr.id() for lyr in katmanlar])
    for grup in gruplar:
        with contextlib.suppress(RuntimeError):
            if not grup.children() and grup.parent() is not None:
                grup.parent().removeChildNode(grup)


def katalogdan_tur_onar(katmanlar: dict) -> dict:
    """Fonksiyonu olup türü boş nesnelerin türü, kod alanları ve boş üst grup / alt sınıfı dosyanın kendi
    katalogundan yazılır (doğrudan veri sağlayıcıya). Dönüş: {sınıf: onarılan sayı}."""
    katalog = next((k for k in katmanlar.values() if isinstance(k, QgsVectorLayer)
                    and _gpkg_ve_tablo(k.source())[1] == KATALOG), None)
    if katalog is None:
        return {}
    satirlar = {f["anahtar"]: f for f in katalog.getFeatures()}
    sonuc = {}
    for lyr in katmanlar.values():
        sinif = lyr.customProperty(SINIF_PROPERTY) if isinstance(lyr, QgsVectorLayer) else None
        if sinif not in SINIFLAR:
            continue
        alanlar = lyr.fields()
        fi, ti = alanlar.indexOf(FONK), alanlar.indexOf(TUR)
        if fi < 0 or ti < 0:
            continue
        degisiklik = {}
        okunan = [i for i in (fi, ti, alanlar.indexOf(UST), alanlar.indexOf(ALT)) if i >= 0]
        # Bayrak önce: setFlags(NoGeometry) sonradan verilirse alt kümeyi siler, Kontrol her nesnede hesaplanır.
        istek = QgsFeatureRequest().setFlags(REQ_NO_GEOMETRY).setSubsetOfAttributes(okunan)
        for f in lyr.getFeatures(istek):
            if _bos_metin(f[fi]) or not _bos_metin(f[ti]):
                continue
            s = satirlar.get(f"{f[fi]}|{sinif}")
            if s is None or _bos_metin(s["mpyy_tur"]):
                continue
            yaz = {ti: s["mpyy_tur"]}
            for ad, kaynak in ((UST, "detay_sinifi"), (ALT, "detay_alt_sinifi")):
                i = alanlar.indexOf(ad)
                if i >= 0 and _bos_metin(f[i]) and not _bos_metin(s[kaynak]):
                    yaz[i] = s[kaynak]
            with contextlib.suppress(ValueError, TypeError):
                for ad, kod in json.loads(s["kosullar"] or "{}").items():
                    if alanlar.indexOf(ad) >= 0:
                        yaz[alanlar.indexOf(ad)] = kod
            degisiklik[f.id()] = yaz
        if degisiklik:
            lyr.dataProvider().changeAttributeValues(degisiklik)
            lyr.reload()
            lyr.triggerRepaint()
        sonuc[sinif] = len(degisiklik)
    return sonuc


def _bos_metin(v) -> bool:
    return _bos_deger(v) or str(v).strip() == ""


def surukle_birak_izle(project: QgsProject | None = None) -> None:
    """Eklenti açıkken projeye elle eklenen birleşik plan dosyası eklentinin düzenine alınır."""
    project = project or QgsProject.instance()
    _bagla(project.layerWasAdded, _surukle_birak_eklendi)
    _bagla(project.layerLoaded, _katman_okunuyor)
    _bagla(project.readProject, _proje_okundu)
    _bagla(project.cleared, _proje_temizlendi)


def form_stillerini_yenile(path: str) -> int:
    """Bir birleşik GeoPackage'ın varsayılan form ve stillerini eklentinin güncel tanımıyla yeniden
    yazar (create_birlesik_workspace'teki gibi); tablolar o dosyanın kendisine bağlanır. Kopyalanmış ya
    da başka araçla onarılmış bir plan dosyası böylece eklentinin oluşturduğu dosyayla aynı formu açar.
    Yazılan katman sayısı."""
    from .plan_olcegi import gpkg_olcegi
    gpkg = str(Path(path).resolve())
    secili_olcek = gpkg_olcegi(gpkg)
    tablolar = {k: QgsVectorLayer(f"{gpkg}|layername={t}", t, "ogr")
                for k, t in (("katalog", KATALOG), ("ust", UST_TABLO), ("alt", ALT_TABLO))}
    if not all(t.isValid() for t in tablolar.values()):
        return 0
    refs = {s: _expr_string(SINIFLAR[s]["tablo"]) for s in SINIFLAR}
    sayi = 0
    for sinif, spec in SINIFLAR.items():
        lyr = QgsVectorLayer(f"{gpkg}|layername={spec['tablo']}", spec["tablo"], "ogr")
        if not lyr.isValid():
            continue
        configure_birlesik_layer(lyr, sinif, tablolar, _expr_string(KATALOG), refs, tam_stil=True,
                                 olcek=secili_olcek)
        stili_veritabanina_yaz(lyr, "MPYY 1.1.7 Birleşik", "MPYY 1.1.7 Birleşik NİP formu ve stili")
        sayi += 1
    return sayi


def _kaynak_tablosu(katman) -> tuple:
    """(gpkg yolu, tablo adı) ya da (None, None): ogr kaynaklı GeoPackage katmanı değilse."""
    if not isinstance(katman, QgsVectorLayer) or katman.providerType() != "ogr":
        return None, None
    parca = katman.source().split("|")
    tablo = next((p.split("=", 1)[1] for p in parca[1:] if p.startswith("layername=")), None)
    if not parca[0].lower().endswith(".gpkg") or not tablo:
        return None, None
    return str(Path(parca[0]).resolve()), tablo


def proje_stillerini_yenile(project: QgsProject | None = None) -> tuple:
    """Projede yüklü plan katmanlarının stilini ve formunu eklentinin tanımıyla yerinde yeniden kurar: öğrencinin
    kurcaladığı semboloji, etiketler, form, değer listeleri, varsayılan değerler, ⚠ Kontrol ve ölçü sanal alanları
    geri gelir; veri değişmez. Birleşik katmanların yeni stili dosyanın varsayılan stili olarak da yazılır (katman
    yeniden yüklenince aynı gelir). Resmî şemadaki katmanlara resmî lejant (SLD) kurulur.

    Birleşik katman için dosyanın fonksiyon kataloğu gerekir (projede yoksa dosyadan yüklenir); katalog dosyada da
    yoksa katman atlanır ve uyarılır ("Veritabanını onar ve içe aktar" kataloğu yeniden kurar).
    Dönüş: (yenilenen katman sayısı, uyarılar)."""
    from .compat import stili_veritabanina_yaz
    from .hizli_cizim import acik_mi
    from .lejant_denetimi import resmi_lejanti_uygula
    from .nip_workspace import MPYY_TYPE_PROPERTY
    from .plan_olcegi import gpkg_olcegi
    project = project or QgsProject.instance()
    tablo_sinif = {spec["tablo"]: s for s, spec in SINIFLAR.items()}
    dosyalar, resmi, uyarilar = {}, [], []
    for katman in project.mapLayers().values():
        gpkg, tablo = _kaynak_tablosu(katman)
        if gpkg is None:
            continue
        if tablo in tablo_sinif:
            dosyalar.setdefault(gpkg, {})[tablo_sinif[tablo]] = katman
        elif katman.customProperty(MPYY_TYPE_PROPERTY):
            resmi.append(katman)
    sayi = 0
    for gpkg, katmanlar in dosyalar.items():
        mevcut = {}
        for k in project.mapLayers().values():
            g_, t_ = _kaynak_tablosu(k)
            if g_ == gpkg and t_ in (KATALOG, UST_TABLO, ALT_TABLO):
                mevcut[t_] = k
        tablolar = {}
        for anahtar, tablo, ad in (("katalog", KATALOG, "Ek-1e plan fonksiyonları"), ("ust", UST_TABLO, "Üst konu grupları"),
                                   ("alt", ALT_TABLO, "Alt sınıflar")):
            lyr = mevcut.get(tablo)
            if lyr is None:
                lyr = QgsVectorLayer(f"{gpkg}|layername={tablo}", ad, "ogr")
                if lyr.isValid():
                    project.addMapLayer(lyr, False)
                    grup = project.layerTreeRoot().findGroup(GROUP_NAME)
                    if grup is not None:
                        (grup.findGroup("Tablolar") or grup.addGroup("Tablolar")).addLayer(lyr)
            tablolar[anahtar] = lyr
        if not all(t.isValid() for t in tablolar.values()):
            uyarilar.append(f"{Path(gpkg).name}: fonksiyon kataloğu tabloları dosyada yok, stil ve form yenilenemedi. "
                            "Veritabanı > 'Veritabanını onar ve içe aktar…' ile dosyayı onarın.")
            continue
        olcek = gpkg_olcegi(gpkg)
        refs = {s: _expr_string(k.id()) for s, k in katmanlar.items()}
        fast = {s: k.id() for s, k in katmanlar.items()}
        for sinif, katman in katmanlar.items():
            configure_birlesik_layer(katman, sinif, tablolar, _expr_string(tablolar["katalog"].id()), refs, fast,
                                     tam_stil=not acik_mi(katman), olcek=olcek)
            resmi_lejanti_uygula([katman])   # hızlı çizimde sade stil korunur, tam stil saklanır; lejant daralır
            lejanti_izle(katman)
            if sinif == "cizgi":
                ada_kenarini_koru(katman)
            vurgu_uygula(katman, project)
            if not acik_mi(katman):
                stili_veritabanina_yaz(katman, "MPYY 1.1.7 Birleşik", "MPYY 1.1.7 Birleşik NİP formu ve stili")
            katman.triggerRepaint()
            sayi += 1
    sayi += resmi_lejanti_uygula(resmi)
    if not dosyalar and not resmi:
        uyarilar.append("Projede eklentinin plan katmanı yok: önce plan veritabanını yükleyin (Veritabanı sayfası).")
    return sayi, uyarilar


def birlesik_katmanlarini_izle(project: QgsProject | None = None) -> int:
    """Proje dosyasından açılan (load_birlesik_layers'tan geçmeyen) birleşik plan katmanları: lejant
    izlenir; stili çizilmiş bir türü karşılamıyorsa bir kez daraltılır (stili güncel olan katmana
    dokunulmaz). İzlenen katman sayısı."""
    from .plan_olcegi import katman_olcegi
    project = project or QgsProject.instance()
    sayi = 0
    for lyr in list(project.mapLayers().values()):
        sinif = lyr.customProperty(SINIF_PROPERTY) if isinstance(lyr, QgsVectorLayer) else None
        if not sinif:
            continue
        lejanti_izle(lyr)
        if sinif == "cizgi":  # eski sürümün kaydettiği stilde yol genişlik sembolü eski çap oranında olabilir
            from .yol_genislik_sembolu import eski_orani_yenile
            eski_orani_yenile(lyr, f"\"{TUR}\" = '{ROAD_CENTER_TYPE}'", olcek=katman_olcegi(lyr))
        if not hizli_cizimde(lyr):  # eski sürümlerin kaydettiği stilde piksel kalınlıklar ve PNG taramalar
            from .sld_font_markers import renderer_ciktiya_hazirla
            if renderer_ciktiya_hazirla(lyr.renderer()):
                lyr.triggerRepaint()
            if sinif == "alan" and statuleri_uste_al(lyr.renderer()):  # 1.31'e kadar alan stilinde sıra yoktu
                lyr.triggerRepaint()
        if not hizli_cizimde(lyr):
            durum = _LEJANT_DURUM.get(lyr.id())
            if durum is None or durum[0] != _stil_adresi(lyr):
                eksik, imza, tur_sayisi = _lejant_eksik_imza(lyr)
                if eksik and imza is not None:
                    _lejant_uygula(lyr, sinif, imza, tur_sayisi)
                elif imza is not None:
                    _lejant_durumunu_izle(lyr)
                    _LEJANT_DURUM[lyr.id()] = (_stil_adresi(lyr), imza, katman_olcegi(lyr))
        sayi += 1
    return sayi


# ---------------------------------------------------------------------------
# Yükleme
# ---------------------------------------------------------------------------
def load_birlesik_layers(path: str, project: QgsProject | None = None, olcek: int | None = None, **kwargs) -> dict:
    _YUKLENIYOR[0] += 1  # kendi eklediği katmanlar sürükle-bırak düzenine girmez
    try:
        return _load_birlesik_layers(path, project, olcek)
    finally:
        _YUKLENIYOR[0] -= 1


def _load_birlesik_layers(path: str, project: QgsProject | None, olcek: int | None) -> dict:
    from .plan_olcegi import VARSAYILAN_OLCEK, gpkg_olcegi, olcek_gecerli, proje_olcegi_yaz
    project = project or QgsProject.instance()
    gpkg = str(Path(path).resolve())
    secili_olcek = olcek_gecerli(olcek) if olcek is not None else gpkg_olcegi(gpkg)
    root = project.layerTreeRoot()
    group = root.findGroup(GROUP_NAME) or root.insertGroup(0, GROUP_NAME)
    tablolar_k = {
        "katalog": QgsVectorLayer(f"{gpkg}|layername={KATALOG}", "Ek-1e plan fonksiyonları", "ogr"),
        "ust": QgsVectorLayer(f"{gpkg}|layername={UST_TABLO}", "Üst konu grupları", "ogr"),
        "alt": QgsVectorLayer(f"{gpkg}|layername={ALT_TABLO}", "Alt sınıflar", "ogr"),
    }
    katalog = tablolar_k["katalog"]
    for t in tablolar_k.values():
        project.addMapLayer(t, False)
    loaded = {}
    for sinif in ("nokta", "cizgi", "alan"):
        spec = SINIFLAR[sinif]
        lyr = QgsVectorLayer(f"{gpkg}|layername={spec['tablo']}", spec["ad"], "ogr")
        if not lyr.isValid():
            continue
        project.addMapLayer(lyr, False)
        group.addLayer(lyr)
        loaded[sinif] = lyr
    tablolar = group.findGroup("Tablolar") or group.addGroup("Tablolar")
    for t in tablolar_k.values():
        tablolar.addLayer(t)
    tablolar.setExpanded(False)
    yakalamayi_ac(project)
    refs = {s: _expr_string(lyr.id()) for s, lyr in loaded.items()}
    fast = {s: lyr.id() for s, lyr in loaded.items()}
    for sinif, lyr in loaded.items():
        configure_birlesik_layer(lyr, sinif, tablolar_k, _expr_string(katalog.id()), refs, fast,
                                 olcek=secili_olcek)
        lejant_daralt(lyr)
        lejanti_izle(lyr)
        if sinif == "cizgi":
            ada_kenarini_koru(lyr)
        vurgu_uygula(lyr, project)  # alan katmanı: e-Plan taraması seçim rengini örter, seçili ada sarı
    if secili_olcek != VARSAYILAN_OLCEK or olcek is not None:
        proje_olcegi_yaz(secili_olcek, project, kirli_koru=True)
    loaded.update(tablolar_k)
    for lyr in loaded.values():
        lyr.setCustomProperty(YUKLEME_PROPERTY, "eklenti")
    return {lyr.name(): lyr for lyr in loaded.values()}


def yakalamayi_ac(project: QgsProject) -> bool:
    """Projede yakalama kapalıysa açar (köşe + kenar + kesişim, 12 piksel) ve topolojik
    düzenlemeyi etkinleştirir: komşu adalar boşluk ve bindirme olmadan birbirine bağlanır.
    Kullanıcının açık yakalama ayarına dokunmaz. Açtıysa True döner."""
    from qgis.core import QgsSnappingConfig, QgsTolerance
    cfg = project.snappingConfig()
    if cfg.enabled():
        return False
    cfg.setEnabled(True)
    if hasattr(Qgis, "SnappingMode"):
        cfg.setMode(Qgis.SnappingMode.AllLayers)
    else:
        cfg.setMode(QgsSnappingConfig.SnappingMode.AllLayers)
    if hasattr(Qgis, "SnappingType"):
        cfg.setTypeFlag(Qgis.SnappingType.Vertex | Qgis.SnappingType.Segment)
    else:
        cfg.setTypeFlag(QgsSnappingConfig.SnappingTypes(QgsSnappingConfig.SnappingTypes.VertexFlag | QgsSnappingConfig.SnappingTypes.SegmentFlag))
    cfg.setTolerance(12)
    cfg.setUnits(Qgis.MapToolUnit.Pixels if hasattr(Qgis, "MapToolUnit") else QgsTolerance.UnitType.Pixels)
    cfg.setIntersectionSnapping(True)
    project.setSnappingConfig(cfg)
    project.setTopologicalEditing(True)
    return True


def birlesik_katman(sinif: str, project: QgsProject | None = None):
    project = project or QgsProject.instance()
    for lyr in project.mapLayers().values():
        if isinstance(lyr, QgsVectorLayer) and lyr.customProperty(SINIF_PROPERTY) == sinif:
            return lyr
    return None


# ---------------------------------------------------------------------------
# Kontrol ifadesi
# ---------------------------------------------------------------------------
def build_birlesik_check_expression(sinif: str, refs: dict, fast_ids: dict | None = None,
                                    katalog_ref: str | None = None) -> str:
    """Birleşik katmanın "Kontrol" ifadesi.

    fast_ids verilirse (eklenti yüklü) çakışma, platform oranı, plan sınırı, katalog ve zorunlu alan
    maddeleri eklentinin önbellekli işlevleriyle (nip_cakisma_tur, nip_platform_orani_tur,
    nip_plan_disi_tur, nip_katalog, nip_eksik_tur) yazılır; sonuç yerleşik işlevli ifadeninkiyle aynıdır.
    Verilmezse (GeoPackage'a kaydedilen varsayılan stil) yalnız yerleşik QGIS işlevleri kullanılır.
    """
    from .nip_checks import katalog_degeri_ifadesi, plan_disi_olcusu
    terms = ["CASE WHEN $geometry IS NULL OR is_empty($geometry) THEN 'geometri yok' END",
             f"CASE WHEN \"{FONK}\" IS NULL OR \"{FONK}\" = '' THEN 'plan fonksiyonu seçilmedi' END",
             f"CASE WHEN \"{FONK}\" IS NOT NULL AND \"{TUR}\" IS NULL THEN 'fonksiyon katalogda yok' END"]
    if katalog_ref:
        anahtar = f"\"{FONK}\" || '|{sinif}'"
        if fast_ids:
            # Katalog bir kez okunur; get_feature her okumada (kimlik, form) katalogu sorguluyordu.
            ust, alt = (f"nip_katalog({katalog_ref}, {anahtar}, {_q(a)})" for a in ("detay_sinifi", "detay_alt_sinifi"))
        else:
            ust, alt = (katalog_degeri_ifadesi(katalog_ref, anahtar, a) for a in ("detay_sinifi", "detay_alt_sinifi"))
        terms.append(
            f"CASE WHEN \"{FONK}\" IS NOT NULL AND ((\"{UST}\" IS NOT NULL AND \"{UST}\" <> {ust}) OR "
            f"(\"{ALT}\" IS NOT NULL AND \"{ALT}\" <> {alt})) THEN 'üst grup/alt sınıf plan fonksiyonuyla uyuşmuyor' END")
    if sinif == "alan":
        terms += [
            "CASE WHEN NOT is_valid($geometry) THEN 'geçersiz geometri (kendini kesen kenar ya da hatalı halka)' END",
            # Yol platformunun parçaları (refüj ucu, kavşak köşesi) ve kavşak adaları meşru olarak küçüktür.
            f"CASE WHEN coalesce(\"{TUR}\", '') <> '{ROAD_PLATFORM_TYPE}' "
            "AND coalesce(try(attribute(@feature, 'KavsakTuru')), '') = '' "
            "AND array_min(array_foreach(generate_series(1, num_geometries($geometry)), "
            f"area(geometry_n($geometry, @element)))) < {MIN_PART_AREA} "
            f"THEN {_q(f'çok küçük parça (< {MIN_PART_AREA:g} m²)')} END",
        ]
    elif sinif == "cizgi":
        terms += ["CASE WHEN NOT is_valid($geometry) THEN 'geçersiz geometri' END",
                  f"CASE WHEN length($geometry) < {MIN_LINE_LENGTH} "
                  f"THEN {_q(f'çok kısa çizgi (< {MIN_LINE_LENGTH:g} m)')} END"]
    eksik = [terim for _tur, terim in _eksik_terimleri(sinif)]
    sonra = []  # zorunlu alan maddelerinden sonra gelenler
    mozaik = ", ".join(_q(t) for t in MOSAIC_TYPES)
    fast = None
    if sinif == "alan" and "alan" in refs:
        if fast_ids and "alan" in fast_ids:
            fast = f"coalesce(try(nip_cakisma_tur({_q(fast_ids['alan'])}, {_q(','.join(MOSAIC_TYPES))}), array()), array())"
        else:
            sonra.append(
                f"CASE WHEN \"{TUR}\" IN ({mozaik}) AND try(with_variable('nip_id', $id, coalesce(aggregate("
                f"{refs['alan']}, 'max', area(intersection($geometry, geometry(@parent))), filter:=$id <> @nip_id "
                f"AND \"{TUR}\" IN ({mozaik}) AND intersects($geometry, geometry(@parent))), 0)), 0) >= "
                f"{MIN_OVERLAP_AREA} THEN 'arazi kullanımları çakışıyor' END")
        if fast_ids and "alan" in fast_ids:
            # Plan sınırının birleşimi bir kez kurulur; aggregate her okumada alan katmanını tarıyordu.
            plan_disi = f"try(nip_plan_disi_tur({_q(fast_ids['alan'])}, {_q(PLAN_BOUNDARY_TYPE)}), false)"
        else:
            plan_disi = plan_disi_olcusu(refs["alan"], PLAN_BOUNDARY_TYPE)
        sonra.append(f"CASE WHEN \"{TUR}\" IN ({mozaik}) AND {plan_disi} THEN 'plan sınırı dışına taşıyor' END")
    if sinif == "cizgi" and "alan" in refs:
        if fast_ids and "alan" in fast_ids:
            oran = f"try(nip_platform_orani_tur({_q(fast_ids['alan'])}, {_q(ROAD_PLATFORM_TYPE)}), 1)"
        else:
            platform = (f"aggregate({refs['alan']}, 'collect', $geometry, filter:=\"{TUR}\" = '{ROAD_PLATFORM_TYPE}' "
                        "AND intersects($geometry, geometry(@parent)))")
            oran = f"coalesce(try(length(intersection($geometry, {platform})) / length($geometry), 0), 0)"
        sonra.append(f"CASE WHEN \"{TUR}\" = '{ROAD_CENTER_TYPE}' AND {oran} < 0.9 THEN 'yol platformu üretilmemiş' END")
    if sinif == "cizgi":
        sonra.append(f"CASE WHEN \"{TUR}\" = '{ROAD_CENTER_TYPE}' THEN {IKINCI_DERECE_REFUJ} END")
    if not fast_ids:
        body = ",\n".join(terms + eksik + sonra)
        return f"nullif(array_to_string(array_filter(array(\n{body}\n), @element IS NOT NULL), ' | '), '')"
    # Zorunlu alan maddeleri (her türün kendi alanları, yüzü aşkın terim) nip_eksik_tur'da: ifade her
    # okumada (kimlik, form, varsayılan değer) yeniden hazırlandığı için kısa tutulur; madde sırası aynıdır.
    diziler = [_dizi(terms), f"nip_eksik_tur({_q(sinif)})"] + ([_dizi(sonra)] if sonra else []) + ([fast] if fast else [])
    return f"nullif(array_to_string(array_cat({', '.join(diziler)}), ' | '), '')"


def _dizi(terimler) -> str:
    body = ",\n".join(terimler)
    return f"array_filter(array(\n{body}\n), @element IS NOT NULL)"


@lru_cache(maxsize=None)
def _eksik_terimleri(sinif: str) -> tuple:
    """Zorunlu alan maddeleri: (tür, Kontrol terimi), Kontrol'deki sırayla."""
    out = []
    for ft in turler(sinif):
        for f in ft["fields"]:
            if f["name"] == "symbolizer" or not f.get("required"):
                continue
            ad = fiziksel_ad(sinif, f["name"])
            out.append((ft["name"], f"CASE WHEN \"{TUR}\" = '{ft['name']}' AND (\"{ad}\" IS NULL OR "
                                    f"trim(to_string(\"{ad}\")) = '') THEN {_q('eksik: ' + caption(f['name']))} END"))
    return tuple(out)


def _eksik_ifadesi(sinif: str, tur: str) -> str | None:
    """nip_eksik_tur için yalnız verilen türün zorunlu alan maddeleri (Kontrol terimlerinin aynısı)."""
    terimler = [terim for ad, terim in _eksik_terimleri(sinif) if ad == tur]
    return _dizi(terimler) if terimler else None

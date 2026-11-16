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
import uuid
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
    QgsRuleBasedRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QTimer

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
from .nip_workspace import (
    HIERARCHY_PATH,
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
def create_birlesik_workspace(output_path: str, crs="EPSG:5253") -> str:
    """Birleşik (üç katmanlı) MPYY 1.1.7 NİP GeoPackage'ı üretir."""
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
                        "workspace_kind TEXT NOT NULL, plan_levels TEXT NOT NULL)")
            con.execute("INSERT INTO mpyy_metadata VALUES (?, ?, ?, ?)", (str(uuid.uuid4()), 1, KIND, "NIP"))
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
        configure_birlesik_layer(lyr, sinif, tablolar, _expr_string(KATALOG), refs, tam_stil=True)
        with contextlib.suppress(Exception):
            lyr.saveStyleToDatabase("MPYY 1.1.7 Birleşik", "MPYY 1.1.7 Birleşik NİP formu ve stili", True, "")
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
                             refs: dict, fast_ids: dict | None = None, tam_stil: bool = False) -> None:
    """Formu, fonksiyon listelerini, varsayılan değerleri, kontrolü ve stili kurar.

    tablolar: {"katalog", "ust", "alt"} -> fonksiyon kataloğu, üst grup ve alt sınıf tabloları.
    """
    if sinif == "cizgi":
        from .nip_workspace import yolorta_alanlarini_tamamla
        yolorta_alanlarini_tamamla(layer)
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
        f"if(@nip_tur IS NULL AND \"{TUR}\" IS NULL, \"{TUR}\", @nip_tur))", True))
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
    if tam_stil:
        layer.setRenderer(tam_renderer(sinif).clone())
    if sinif == "cizgi":  # genişlik her aksa yazılmaz, yol genişlik sembolü gösterir
        from .yol_genislik_sembolu import etiketleri_kur
        etiketleri_kur(layer, f"\"{TUR}\" = '{ROAD_CENTER_TYPE}'")
    if tam_stil:
        sinir_yazilari(layer, _SINIR_YAZILARI.get(sinif, []))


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


def tam_renderer(sinif: str) -> QgsRuleBasedRenderer:
    """Sınıfın bütün türlerinin e-Plan SLD'lerini "mpyy_tur" kuralları altında birleştirir."""
    if sinif in _RENDERER_CACHE:
        return _RENDERER_CACHE[sinif]
    _SINIR_YAZILARI[sinif] = []
    root = QgsRuleBasedRenderer.Rule(None)
    for ft in turler(sinif):
        uri = SINIFLAR[sinif]["uri"] + "?crs=EPSG:5253&" + "&".join(
            f"field={f['name']}:{'double' if f['type'] in ('double',) else 'integer' if f['type'] in ('int', 'long') else 'string'}"
            for f in ft["fields"])
        mem = QgsVectorLayer(uri, ft["name"], "memory")
        ust = QgsRuleBasedRenderer.Rule(None, 0, 0, f"\"{TUR}\" = '{ft['name']}'", tur_etiketi(ft["name"]))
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
        if sinif == "alan":
            kavsak_adasi_kurallari(ust)
        if ft["name"] == PLAN_BOUNDARY_TYPE and ust.children():
            # e-Plan SLD'si sınırı yalnız Nitelik'e göre çizer; Niteliği boş sınır hiç görünmüyordu.
            bos = ust.children()[0].clone()
            bos.setFilterExpression("coalesce(\"Nitelik\", '') = ''")
            bos.setLabel("PLAN ONAMA SINIRI (NİTELİK SEÇİLMEMİŞ)")
            ust.appendChild(bos)
        root.appendChild(ust)
    root.appendChild(_secilmemis_kurali(sinif))
    # Eklentinin kendi sembolleri de (yedek ve "fonksiyonu seçilmemiş") 1:5000 zemin metresinde.
    from .sld_font_markers import harita_birimine, sembol_boyutunu_ayarla
    for kural in root.descendants():
        harita_birimine(kural.symbol())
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
    _RENDERER_CACHE[sinif] = renderer
    return renderer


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
    return QgsRuleBasedRenderer.Rule(sembol, 0, 0, SECILMEMIS_SUZGEC, SECILMEMIS_ETIKET)


HIZLI_CIZIM = "pln3113/hizli_cizim"  # taslak (hızlı çizim) kipi: katman geçici, sade bir stil taşır


def hizli_cizimde(layer) -> bool:
    """Katman taslak (hızlı çizim) kipinde mi; o sırada lejant daraltılmaz, geçici stile dokunulmaz."""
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
# beri değişmediyse (lejantta kural kapatma, sembol düzenleme, başka stil, taslak kipi stili değiştirir
# ve kaydı siler) ve kullanılan kurallar aynıysa stile dokunulmaz.
_LEJANT_DURUM: dict = {}
_LEJANT_IZLENEN: set = set()


def _lejant_durumunu_izle(layer) -> None:
    lid = layer.id()
    if lid in _LEJANT_IZLENEN:
        return
    _LEJANT_IZLENEN.add(lid)
    for sinyal in (layer.rendererChanged, layer.styleChanged):
        sinyal.connect(lambda *_a, lid=lid: _LEJANT_DURUM.pop(lid, None))
    layer.willBeDeleted.connect(lambda lid=lid: (_LEJANT_DURUM.pop(lid, None), _LEJANT_IZLENEN.discard(lid)))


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


def lejant_daralt(layer: QgsVectorLayer) -> int:
    """Stili yalnız katmanda çizilmiş türlere ve kullanılan alt kurallara indirir.

    Tire'de fay sakınım alanı yoksa lejantta görünmez; çizildiği anda eklenir.
    Yalnız kural süzgeçlerinin okuduğu sütunlar okunur (Kontrol ve ölçü sanal alanları, geometri
    okunmaz); süzgeçler bir kez hazırlanır, aynı değerli nesneler bir kez sınanır. Kullanılan kurallar
    değişmediyse ve stil bu arada başka yerden değiştirilmediyse stile dokunulmaz: yeniden çizim,
    yakalama dizini ve lejant yenilenmez. Taslak (hızlı çizim) kipindeki katman atlanır.
    Döndürür: kalan tür sayısı.
    """
    sinif = layer.customProperty(SINIF_PROPERTY)
    if not sinif or hizli_cizimde(layer):
        return 0
    tam = tam_renderer(sinif)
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
    imza = tuple(imza)
    durum = _LEJANT_DURUM.get(layer.id())
    if durum is not None and durum == (_stil_adresi(layer), imza):
        if _sayim_gosteriliyor(layer):
            _lejanti_yenile(layer)  # nesne sayıları değişmiş olabilir
        return len(var)
    root = QgsRuleBasedRenderer.Rule(None)
    for i, kullanilan in imza:
        yeni = tam.rootRule().children()[i].clone()
        for j, alt in enumerate(list(yeni.children())):
            if alt.filterExpression() and j not in kullanilan:
                yeni.removeChild(alt)
        root.appendChild(yeni)
    yeni_renderer = QgsRuleBasedRenderer(root)
    yeni_renderer.setOrderBy(tam.orderBy())  # yol genişlik sembolü en üstte
    yeni_renderer.setOrderByEnabled(tam.orderByEnabled())
    _lejant_durumunu_izle(layer)
    layer.setRenderer(yeni_renderer)
    layer.triggerRepaint()
    _lejanti_yenile(layer)
    _LEJANT_DURUM[layer.id()] = (_stil_adresi(layer), imza)
    return len(var)


_LEJANT_ZAMANLAYICI = {}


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
    Taslak (hızlı çizim) kipindeki katmana dokunulmaz."""
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(500)
    lid = layer.id()

    def calis():
        lyr = QgsProject.instance().mapLayer(lid)
        if lyr is None or hizli_cizimde(lyr):
            return
        from .mpyy_road import _TOPLU
        if _TOPLU[0]:  # toplu yazım sürüyor (araya olay döngüsü girdi): bitince bir kez
            timer.start()
            return
        lejant_daralt(lyr)
    timer.timeout.connect(calis)
    _LEJANT_ZAMANLAYICI[lid] = timer
    sinif = layer.customProperty(SINIF_PROPERTY)
    ilgili = _lejant_alanlari(sinif) if sinif else set()

    def nitelik(_fid, alan_no, *_a):
        alanlar = layer.fields()
        if not ilgili or (0 <= alan_no < alanlar.count() and alanlar.at(alan_no).name() in ilgili):
            timer.start()
    layer.attributeValueChanged.connect(nitelik)
    sinyaller = [layer.featureAdded, layer.featureDeleted, layer.afterCommitChanges, layer.afterRollBack,
                 layer.dataChanged]
    if sinif and _suzgec_plani(sinif)["geometri"]:
        sinyaller.append(layer.geometryChanged)
    for sig in sinyaller:
        sig.connect(lambda *_a, t=timer: t.start())
    layer.willBeDeleted.connect(lambda lid=lid: _LEJANT_ZAMANLAYICI.pop(lid, None))


# ---------------------------------------------------------------------------
# Düzenleme adımında "güncellemede uygula" varsayılanları
# ---------------------------------------------------------------------------
_ADIM: dict = {}  # katman kimliği -> düzenleme adımının durumu


def _toplu_suruyor() -> bool:
    from .mpyy_road import _TOPLU
    return bool(_TOPLU[0])


def _esit(a, b) -> bool:
    if _bos_deger(a) or _bos_deger(b):
        return _bos_deger(a) and _bos_deger(b)
    return a == b


def _tanimlari_yaz(layer, tanimlar) -> None:
    """Varsayılan tanımlarını sinyalsiz yazar: updatedFields açık form ve tabloyu yeniden kurardı."""
    eski = layer.blockSignals(True)
    try:
        for i, tanim in tanimlar:
            layer.setDefaultValueDefinition(i, tanim)
    finally:
        layer.blockSignals(eski)


def _adim_varsayilanlarini_ac(layer, durum) -> None:
    kapali, durum["kapali"] = durum["kapali"], []
    if kapali:
        _tanimlari_yaz(layer, kapali)


def _adim_degisimi(layer, durum, fid) -> None:
    """Düzenleme adımında geometrisi ya da bir niteliği değişen nesnenin güncellenen varsayılanlarını
    QGIS'in yapacağı gibi yeniden hesaplar ve değişenleri yazar."""
    if not durum["komut"] or durum["yaziyor"] or _toplu_suruyor():
        return
    if not durum["kapali"]:
        acik = [(i, layer.defaultValueDefinition(i)) for i in range(layer.fields().count())]
        acik = [(i, d) for i, d in acik if d.isValid() and d.applyOnUpdate()]
        if not acik:  # başkası kapatmış (ör. yol motorunun son tarih yazımı): onun kuralı geçerli
            return
        # QGIS değişiklikten hemen sonra bu tanımlara bakar: boşsa nesneyi kendisi okumaz.
        _tanimlari_yaz(layer, [(i, QgsDefaultValue(d.expression(), False)) for i, d in acik])
        durum["kapali"] = acik
        durum["geometri"] = any(QgsExpression(d.expression()).needsGeometry() for _i, d in acik)
    try:
        degisen = _adim_degerleri(layer, durum, fid)
    except Exception:  # beklenmeyen hata: varsayılanlar açılır, QGIS kendi yolunu izler (aynı sonuç)
        _adim_varsayilanlarini_ac(layer, durum)
        raise
    durum["yaziyor"] = True
    try:
        for i, yeni, eski in degisen:
            layer.changeAttributeValue(fid, i, yeni, eski, True)
    finally:
        durum["yaziyor"] = False


def _adim_degerleri(layer, durum, fid) -> list:
    """Nesnenin güncellenen varsayılanları: [(alan, yeni, eski)] yalnız değişenler. Nesne bir kez,
    sanal alanlar (Kontrol, ölçü) olmadan okunur; varsayılanlar QGIS'teki gibi sırayla hesaplanır."""
    from .nip_checks import _is_expression_origin
    alanlar = layer.fields()
    okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
    istek = QgsFeatureRequest(fid).setSubsetOfAttributes(okunan)
    if not durum["geometri"]:
        istek.setFlags(istek.flags() | QgsFeatureRequest.Flag.NoGeometry)
    nesne = next(layer.getFeatures(istek), None)
    if nesne is None:
        return []
    from qgis.core import QgsExpressionContext, QgsExpressionContextUtils
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    degisen = []
    for i, _tanim in durum["kapali"]:
        eski = nesne.attribute(i)
        yeni = layer.defaultValue(i, nesne, ctx)  # QGIS'in kullandığı aynı ifade (tanım yalnız kapalı)
        nesne.setAttribute(i, yeni)
        if not _esit(yeni, eski):
            degisen.append((i, yeni, eski))
    return degisen


def _adim_bitti(layer, durum) -> None:
    durum["komut"] = False
    _adim_varsayilanlarini_ac(layer, durum)


def varsayilanlari_adimda_yaz(layer: QgsVectorLayer) -> None:
    """Düzenleme adımlarında "güncellemede uygula" varsayılanlarını (tür, kodlar, yol genişliği, son
    düzenleme tarihi) QGIS yerine, nesneyi Kontrol'süz okuyarak yazar.

    QGIS her geometri ya da nitelik değişiminde nesneyi bu varsayılanların her biri için bütün
    alanlarıyla yeniden okur: alan katmanında bir düğüm taşıma ya da fonksiyon verme 40 okuma, her biri
    Kontrol sanal alanını hesaplatır. Bir düzenleme adımında (geri almada tek adım: köşe aracı, form,
    öznitelik tablosu, Plan Çiz araçları) ilk değişiklikte varsayılanlar adım bitene dek kapatılır; her
    değişiklikten sonra nesne bir kez okunur, bütün varsayılanlar aynı ifadelerle hesaplanır ve
    değişenler aynı adıma yazılır (QGIS'in sonucuyla aynı). Adım dışındaki düzenlemeler ve yol motorunun
    toplu yazımı (kendi kuralı) olduğu gibi kalır; adım bitince varsayılanlar yine açılır (form canlı
    güncellemesi değişmez).
    """
    lid = layer.id()
    if lid in _ADIM:
        return
    durum = {"komut": False, "kapali": [], "yaziyor": False, "geometri": False}
    _ADIM[lid] = durum

    def basladi(*_a):
        durum["komut"] = layer.isEditable()  # düzenleme dışında açılan adım endEditCommand'da bitmez
    layer.editCommandStarted.connect(basladi)
    layer.editingStarted.connect(lambda: _adim_bitti(layer, durum))
    layer.geometryChanged.connect(lambda fid, *_a: _adim_degisimi(layer, durum, fid))
    layer.attributeValueChanged.connect(lambda fid, *_a: _adim_degisimi(layer, durum, fid))
    # Geri alma yığınının sırası adım kapanınca (endMacro) değişir: adım iptalinde (destroyEditCommand)
    # değişiklikler bundan sonra geri alınır; geri alınırken varsayılan yazılmamalı.
    for sinyal in (layer.undoStack().indexChanged, layer.editCommandEnded, layer.editCommandDestroyed,
                   layer.editingStopped, layer.afterRollBack):
        sinyal.connect(lambda *_a: _adim_bitti(layer, durum))
    layer.willBeDeleted.connect(lambda lid=lid: _ADIM.pop(lid, None))


# ---------------------------------------------------------------------------
# Yükleme
# ---------------------------------------------------------------------------
def load_birlesik_layers(path: str, project: QgsProject | None = None, **kwargs) -> dict:
    project = project or QgsProject.instance()
    gpkg = str(Path(path).resolve())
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
        configure_birlesik_layer(lyr, sinif, tablolar_k, _expr_string(katalog.id()), refs, fast)
        lejant_daralt(lyr)
        lejanti_izle(lyr)
        varsayilanlari_adimda_yaz(lyr)
    loaded.update(tablolar_k)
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
        cfg.setTypeFlag(QgsSnappingConfig.SnappingTypes(QgsSnappingConfig.VertexFlag | QgsSnappingConfig.SegmentFlag))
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

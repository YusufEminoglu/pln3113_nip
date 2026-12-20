# -*- coding: utf-8 -*-
"""1/5000 Nazım İmar Planı (NİP) MPYY 1.1.7 Çizim Veritabanı ve Şablonu Üretici Motoru.

PLN3113 NİP Stüdyosu için
Çevre, Şehircilik ve İklim Değişikliği Bakanlığı resmî Mekânsal Planlar Yapım
Yönetmeliği (MPYY) 1.1.7 XSD şemasına (nip.V.1.1.7.xsd) %100 uyumlu boş NİP çizim
veritabanını (GeoPackage), e-Plan SLD stillerini, Ek-1e detay kataloğu hiyerarşisini
ve akıllı form açılır menülerini (ValueMap) atomik olarak üretir.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import sqlite3
import tempfile
import uuid
from pathlib import Path

from osgeo import gdal, ogr, osr
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsEditorWidgetSetup,
    QgsFieldConstraints,
    QgsProject,
    QgsRelation,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtXml import QDomDocument

from .compat import FIELD_DOUBLE, FIELD_INT, FIELD_STRING
from .kural_kopyasi import cpp_kopya
from .nip_checks import apply_checks
from .plan_bilancosu import KARMA_KADEME_ALANI, KARMA_PAY_ALANI
from .secim_vurgusu import vurgu_uygula

gdal.UseExceptions()

RESOURCE_DIR = Path(__file__).resolve().parents[1] / "resources" / "mpyy_117"
SCHEMA_PATH = RESOURCE_DIR / "mpyy_schema.json"
HIERARCHY_PATH = RESOURCE_DIR / "mpyy_detail_hierarchy.json"
SLD_DIR = RESOURCE_DIR / "sld"
TARAMA_DIR = RESOURCE_DIR / "tarama"

YEREL_RESOURCE_DIR = Path(__file__).resolve().parents[1] / "resources" / "yerel_nip"
YEREL_TEMPLATE_PATH = YEREL_RESOURCE_DIR / "template.json"
YEREL_LOOKUPS_PATH = YEREL_RESOURCE_DIR / "lookups.json"

SCHEMA_MPYY_117 = "mpyy_117"
SCHEMA_YEREL_NIP = "yerel_nip"
SCHEMA_BIRLESIK = "mpyy_birlesik"

KIND = "MPYY_XSD"
SCHEMA_VERSION = 5
GROUP_NAME = "MPYY 1.1.7 Nazım İmar Planı (NİP)"
MPYY_TYPE_PROPERTY = "nip/mpyy_type"
YEREL_GROUP_NAME = "PLN3113 1/5000 NİP (Yerel Şablon)"

_OGR_GEOMETRY = {
    "MultiPolygon": ogr.wkbMultiPolygon,
    "Polygon": ogr.wkbPolygon,
    "LineString": ogr.wkbLineString,
    "MultiLineString": ogr.wkbMultiLineString,
    "Point": ogr.wkbPoint,
    "MultiPoint": ogr.wkbMultiPoint,
    None: ogr.wkbNone,
}
_OGR_FIELD = {
    "string": ogr.OFTString,
    "enum": ogr.OFTString,
    "double": ogr.OFTReal,
    "int": ogr.OFTInteger,
    "long": ogr.OFTInteger64,
    "dateTime": ogr.OFTDateTime,
}

NUMERIC_RULES = {
    "Taks": (0.0, 1.0, 0.01, 2, "TAKS bir oran: 0'dan büyük, en çok 1 olmalı (0,35 gibi)."),
    "EmsalKaks": (0.0, 100.0, 0.05, 2, "Emsal (KAKS) 0'dan büyük olmalı."),
    "Emsal": (0.0, 100.0, 0.05, 2, "Emsal 0'dan büyük olmalı."),
    "KatAdedi": (1, 300, 1, 0, "Kat adedi en az 1 olmalı."),
    "YapiYuksekligi": (0.0, 1000.0, 0.5, 2, "Yapı yüksekliği 0'dan büyük olmalı (metre)."),
    "Yukseklik": (0.0, 10000.0, 0.5, 2, "Yükseklik negatif olamaz (metre)."),
    "OnBahceMesafesi": (0.0, 1000.0, 0.5, 2, "Ön bahçe mesafesi negatif olamaz (metre)."),
    "YanBahceMesafesi": (0.0, 1000.0, 0.5, 2, "Yan bahçe mesafesi negatif olamaz (metre)."),
    "ArkaBahceMesafesi": (0.0, 1000.0, 0.5, 2, "Arka bahçe mesafesi negatif olamaz (metre)."),
    "YolGenisligi": (0.0, 1000.0, 0.5, 2, "Yol genişliği negatif olamaz (metre)."),
    "Genislik": (0.0, 1000.0, 0.5, 2, "Genişlik negatif olamaz (metre)."),
    "Yogunluk": (0.0, 5000.0, 1.0, 1, "Nüfus yoğunluğu negatif olamaz (kişi/ha)."),
}


# Yolorta için XSD dışı yol enkesiti alanları (yerel 5000 şablonundaki gibi);
# e-Plan'a dışa aktarımda atılır.
YOLORTA_EK_ALANLAR = (
    ("SolSeritSayisi", "int", "Sol şerit sayısı"),
    ("SagSeritSayisi", "int", "Sağ şerit sayısı"),
    ("SeritGenisligi", "double", "Şerit genişliği (m)"),
    ("RefujGenisligi", "double", "Refüj genişliği (m)"),
    ("SolKaldirimGenisligi", "double", "Sol kaldırım (m)"),
    ("SagKaldirimGenisligi", "double", "Sağ kaldırım (m)"),
    ("KoseYaricapi", "double", "Kavşak köşe yarıçapı (m)"),
    ("DonusCebi", "double", "Çıkmaz uçta dönüş cebi: daire yarıçapı ya da çekiç kol yarı uzunluğu (m, boşsa yok)"),
    ("DonusCebiTipi", "string", "Dönüş cebi biçimi (Daire / Cekic; boşsa daire)"),
    ("DonusCebiKolGenisligi", "double", "Çekiç kol genişliği (m, boşsa taşıt yolu; en az 6,1)"),
    # Yol genişlik sembolü (Ek-1e NİP): aks üzerindeki yeri (0 baş, 1 son) ve durumu.
    ("SembolKonumu", "double", "Genişlik sembolü yeri (0-1, boşsa yok)"),
    ("SembolDurumu", "int", "Genişlik sembolü (boş: otomatik, 1: elle eklendi, -1: elle kaldırıldı)"),
)
YOLORTA_EK_ADLAR = tuple(a for a, _, _ in YOLORTA_EK_ALANLAR)
# Yeni Yolorta'nın varsayılan enkesiti: 1 + 1 şerit x 3,50 m, refüj 0, kaldırım 2 + 2 m = 11 m.
# Refüj 0 iken refüj poligonu üretilmez.
YOLORTA_VARSAYILAN = {"SolSeritSayisi": 1, "SagSeritSayisi": 1, "SeritGenisligi": 3.5,
                      "RefujGenisligi": 0.0, "SolKaldirimGenisligi": 2.0, "SagKaldirimGenisligi": 2.0,
                      "KoseYaricapi": 3.0}


def yolorta_alanlarini_tamamla(layer) -> list:
    """Eski sürümle oluşturulmuş veritabanında eksik Yolorta enkesit alanlarını ekler
    (ör. KoseYaricapi). Yalnız enkesit alanları olan katmanda; eklenen alan adları döner."""
    from qgis.core import QgsField
    fields = layer.fields()
    if fields.indexFromName("SeritGenisligi") < 0:
        return []
    eksik = [(ad, tip) for ad, tip, _ in YOLORTA_EK_ALANLAR if fields.indexFromName(ad) < 0]
    if not eksik:
        return []
    tur = {"int": FIELD_INT, "double": FIELD_DOUBLE, "string": FIELD_STRING}
    with contextlib.suppress(Exception):  # salt okunur dosya: alan eklenemez, varsayılan kullanılır
        if layer.dataProvider().addAttributes([QgsField(ad, tur[tip]) for ad, tip in eksik]):
            layer.updateFields()
            return [ad for ad, _ in eksik]
    return []


# Elle çizilmiş (yolsuz) ada kenarı: yol olmayan yerde adayı kapatan çizgi. Yol motoru bu kenarları görmez
# (silmez, kesmez, Yol Ağını Onar'da yeniden kurmaz); ada üretimi onları kapatıcı çizgi olarak kullanır.
# Birleşik şemanın işleyiş alanıdır, e-Plan'a gitmez.
ELLE_KENAR = "ElleKenar"
ELLE_KENAR_ETIKETI = "Elle çizilmiş ada kenarı (yol ağı onarımı dokunmaz)"


def elle_kenar_alani_tamamla(layer) -> bool:
    """Birleşik çizgi katmanında ElleKenar alanı yoksa ekler (eski sürümde kurulmuş veritabanı). Katman
    düzenlemedeyse alan düzenleme tamponuna eklenir (kayıtla yazılır). Eklendiyse True."""
    from qgis.core import QgsField
    fields = layer.fields()
    if fields.indexFromName(ELLE_KENAR) >= 0 or fields.indexFromName("AdaKenariCizgiTip") < 0 \
            or fields.indexFromName("mpyy_tur") < 0:
        return False
    alan = QgsField(ELLE_KENAR, FIELD_INT)
    with contextlib.suppress(Exception):  # salt okunur dosya: alan eklenemez
        if layer.isEditable():
            return bool(layer.addAttribute(alan))
        if layer.dataProvider().addAttributes([alan]):
            layer.updateFields()
            return True
    return False


# Karma alanın (ticaret + konut ...) yoğunluk kademesi ve konut payı: nüfus hesabının işleyiş alanları (karar K6b).
# Birleşik şemada alan katmanında, resmî şemada ada tablolarında durur; e-Plan'a gitmez.
KARMA_KADEME = KARMA_KADEME_ALANI
KONUT_PAYI = KARMA_PAY_ALANI
KARMA_KADEME_ETIKETI = "Karma alanın yoğunluk kademesi (komşu konuttan atanır)"
KONUT_PAYI_ETIKETI = "Karma alanda konut payı (%, boşsa %30: MPYY md. 21/10)"
KARMA_ALANLARI = ((KARMA_KADEME, "string"), (KONUT_PAYI, "double"))


def karma_alanlari_tamamla(layer) -> list:
    """Ada katmanında KarmaKademe (metin) ve KonutPayi (ondalık) alanları yoksa ekler (eski sürümde kurulmuş
    veritabanı ya da resmî şemanın ada tabloları). Katman düzenlemedeyse alanlar düzenleme tamponuna eklenir
    (kayıtla yazılır). Eklenen alan adları döner; salt okunur dosyada boş."""
    from qgis.core import QgsField
    if layer is None:
        return []
    tur = {"string": FIELD_STRING, "double": FIELD_DOUBLE}
    eksik = [(ad, tip) for ad, tip in KARMA_ALANLARI if layer.fields().indexFromName(ad) < 0]
    if not eksik:
        return []
    eklenen = []
    with contextlib.suppress(Exception):  # salt okunur dosya: alan eklenemez
        if layer.isEditable():
            eklenen = [ad for ad, tip in eksik if layer.addAttribute(QgsField(ad, tur[tip]))]
        elif layer.dataProvider().addAttributes([QgsField(ad, tur[tip]) for ad, tip in eksik]):
            layer.updateFields()
            eklenen = [ad for ad, _ in eksik]
    return eklenen


def enkesit_duzenleyici(ad: str) -> QgsEditorWidgetSetup:
    """Yolorta enkesit alanının form düzenleyicisi: şerit sayıları kaydırıcı, şerit genişliği
    standart değerlerden açılır liste (QGIS kaydırıcısı ondalık değeri tam sayıya yuvarlar),
    refüj ve kaldırım kesin değer için sayı kutusu."""
    if ad in ("SolSeritSayisi", "SagSeritSayisi"):
        cfg = {"Min": 0, "Max": 6, "Step": 1, "Style": "Slider"}
    elif ad == "SeritGenisligi":
        return QgsEditorWidgetSetup("ValueMap", {"map": [
            {f"{v:.2f} m".replace(".", ","): v} for v in (2.75, 3.0, 3.25, 3.5, 3.75, 4.0)]})
    elif ad == "SembolKonumu":
        cfg = {"Min": 0.0, "Max": 1.0, "Step": 0.05, "Precision": 2, "Style": "SpinBox"}
    elif ad == "SembolDurumu":
        return QgsEditorWidgetSetup("ValueMap", {"map": [
            {"Otomatik": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"}, {"Elle eklendi": 1}, {"Elle kaldırıldı": -1}]})
    elif ad == "KoseYaricapi":
        cfg = {"Min": 0.0, "Max": 50.0, "Step": 0.5, "Precision": 1, "Style": "SpinBox"}
    elif ad == "DonusCebi":
        cfg = {"Min": 0.0, "Max": 30.0, "Step": 0.5, "Precision": 1, "Style": "SpinBox"}
    elif ad == "DonusCebiTipi":
        return QgsEditorWidgetSetup("ValueMap", {"map": [{"Daire": "Daire"}, {"Çekiç (T)": "Cekic"}]})
    elif ad == "DonusCebiKolGenisligi":
        cfg = {"Min": 6.1, "Max": 30.0, "Step": 0.1, "Precision": 1, "Style": "SpinBox"}
    else:
        cfg = {"Min": 0.0, "Max": 30.0, "Step": 0.25, "Precision": 2, "Style": "SpinBox"}
    cfg["AllowNull"] = True
    return QgsEditorWidgetSetup("Range", cfg)


def yol_genisligi_ifadesi(guard: str = "") -> str:
    """Enkesit alanlarından YolGenisligi; alanlar boşsa elle girilen değer korunur."""
    kosul = (f"{guard} AND " if guard else "") + (
        '"SeritGenisligi" IS NOT NULL AND ("SolSeritSayisi" IS NOT NULL OR "SagSeritSayisi" IS NOT NULL)')
    return (
        f"CASE WHEN {kosul} THEN round((coalesce(\"SolSeritSayisi\", 0) + coalesce(\"SagSeritSayisi\", 0)) "
        "* \"SeritGenisligi\" + coalesce(\"RefujGenisligi\", 0) + coalesce(\"SolKaldirimGenisligi\", 0) "
        "+ coalesce(\"SagKaldirimGenisligi\", 0), 2) ELSE \"YolGenisligi\" END"
    )


def caption(code: str) -> str:
    """Teknik camelCase/PascalCase şema isimlerini okunabilir Türkçe başlığa çevirir."""
    text = re.sub(r"(?<=[a-zçğıöşü0-9])(?=[A-ZÇĞİÖŞÜ])", " ", str(code))
    return re.sub(r"(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])", " ", text).strip()


COGRAFI_KRS_ILETISI = "Seçilen KRS coğrafi (derece); TM dilimi seçin (ör. EPSG:5253)."
_GDAL_OTORITELERI = ("EPSG", "ESRI", "IAU_2015", "IGNF")


def _gdal_wkt(crs: QgsCoordinateReferenceSystem) -> str:
    if hasattr(Qgis, "CrsWktVariant"):
        return crs.toWkt(Qgis.CrsWktVariant.PreferredGdal)
    return crs.toWkt(QgsCoordinateReferenceSystem.WktVariant.WKT_PREFERRED_GDAL)


def plan_krs(value=None) -> QgsCoordinateReferenceSystem:
    """Yeni plan veritabanının KRS'si (panel ve Processing aracı bunu kullanır).

    Boş ya da geçersiz KRS varsayılan EPSG:5253 olur; coğrafi (derece) KRS ValueError ile reddedilir:
    plan çizimi ve bütün ölçüler metredir. create_nip_workspace kütüphane işlevi olarak coğrafi KRS'yi
    yine yazar: dışarıdan gelen ya da eski planlarda denetimlerin (e-Plan ön denetimi, erişim) anlamlı
    hata verdiği o dosyalarla sınanır.
    """
    crs = value if isinstance(value, QgsCoordinateReferenceSystem) else QgsCoordinateReferenceSystem(str(value or ""))
    if not crs.isValid():
        crs = QgsCoordinateReferenceSystem("EPSG:5253")
    if crs.isGeographic():
        raise ValueError(COGRAFI_KRS_ILETISI)
    return crs


def _crs_srs(value):
    """QgsCoordinateReferenceSystem (önerilen) ya da authid metninden osr.SpatialReference üretir.

    Kod verilmemiş (boş) KRS varsayılan EPSG:5253 olur. Özel (kullanıcı tanımlı, PROJ ya da WKT ile
    kurulmuş) KRS tanımıyla yazılır: yalnız authid geçirilince boş kalıp 5253'e düşüyordu.
    """
    crs = value if isinstance(value, QgsCoordinateReferenceSystem) else QgsCoordinateReferenceSystem(str(value or ""))
    if not crs.isValid():
        crs = QgsCoordinateReferenceSystem("EPSG:5253")
    srs = osr.SpatialReference()
    authid = crs.authid()
    if authid and authid.split(":")[0].upper() in _GDAL_OTORITELERI:
        try:
            if srs.SetFromUserInput(authid) == 0:
                return srs
        except RuntimeError:  # gdal.UseExceptions: GDAL kodu tanımıyor, tanımla denenir
            srs = osr.SpatialReference()
    try:
        okundu = srs.SetFromUserInput(_gdal_wkt(crs)) == 0
    except RuntimeError:
        okundu = False
    if not okundu:
        raise ValueError(f"GDAL seçilen KRS'yi okuyamıyor ({authid or crs.description() or 'tanımsız'}).")
    return srs


def stil_kaydet(katman, ad: str, aciklama: str) -> str:
    """Stili GeoPackage'a varsayılan olarak yazar; hata metnini döndürür (başarıda boş).

    compat.stili_veritabanina_yaz ile aynı çağrı (3.42+ saveStyleToDatabaseV2, öncesi eski yöntem),
    ama sonucu okunur: yazılamayan stil sessiz kalmaz. (Ortaklaştırılabilir: compat'a taşınabilir.)
    """
    if hasattr(katman, "saveStyleToDatabaseV2"):
        sonuc = katman.saveStyleToDatabaseV2(ad, aciklama, True, "")
    else:
        sonuc = katman.saveStyleToDatabase(ad, aciklama, True, "")
    hata = sonuc[-1] if isinstance(sonuc, tuple) else sonuc
    return str(hata or "").strip()


def get_nip_schema() -> dict:
    """MPYY 1.1.7 NİP şemasını döndürür."""
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["levels"]["NIP"]


def get_nip_hierarchy() -> list[dict]:
    """Ek-1e NİP sembol hiyerarşisi kayıtlarını döndürür."""
    with open(HIERARCHY_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["records"]


def _expr_string(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _png_bytes(path: Path) -> bytes:
    """Raster tarama görselini sıkıştırılmış PNG baytlarına dönüştürür."""
    image = QImage(str(path))
    if image.isNull():
        return path.read_bytes()
    bytes_arr = QByteArray()
    buf = QBuffer(bytes_arr)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return bytes(bytes_arr)


def _embed_images(symbol):
    """SLD raster tarama görsellerini taşınabilirlik için sembolün içine gömer (base64)."""
    for index in range(symbol.symbolLayerCount()):
        layer = symbol.symbolLayer(index)
        if layer.layerType() == "RasterFill" and hasattr(layer, "imageFilePath"):
            path = layer.imageFilePath()
            if path.startswith("file:"):
                from qgis.PyQt.QtCore import QUrl
                path = QUrl(path).toLocalFile()
            if path and not path.startswith("base64:") and Path(path).is_file():
                layer.setImageFilePath("base64:" + base64.b64encode(_png_bytes(Path(path))).decode("ascii"))
        sub = layer.subSymbol()
        if sub is not None:
            _embed_images(sub)


def configure_nip_layer(layer: QgsVectorLayer, ft: dict, codelists: dict) -> None:
    """Katmanda MPYY 1.1.7 öznitelik formlarını, ValueMap açılır kutularını ve kısıtları kurar."""
    if ft["name"] == "Yolorta":
        yolorta_alanlarini_tamamla(layer)
    fields = layer.fields()
    fid_idx = fields.indexFromName("fid")
    if fid_idx >= 0:
        layer.setEditorWidgetSetup(fid_idx, QgsEditorWidgetSetup("Hidden", {}))

    for f_info in ft["fields"]:
        fname = f_info["name"]
        idx = fields.indexFromName(fname)
        if idx < 0:
            continue
        layer.setFieldAlias(idx, caption(fname))
        ftype = f_info["type"]
        is_req = f_info["required"]

        if ftype == "enum" and f_info.get("codelist") in codelists:
            codes = codelists[f_info["codelist"]]
            entries = [] if is_req else [{"(boş)": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"}]
            entries += [{caption(c): c} for c in codes]
            layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("ValueMap", {"map": entries}))
            if is_req:
                layer.setFieldConstraint(
                    idx, QgsFieldConstraints.Constraint.ConstraintNotNull,
                    QgsFieldConstraints.ConstraintStrength.ConstraintStrengthSoft
                )
        elif ftype == "dateTime":
            layer.setEditorWidgetSetup(
                idx,
                QgsEditorWidgetSetup(
                    "DateTime",
                    {"allow_null": not is_req, "calendar_popup": True,
                     "display_format": "dd.MM.yyyy HH:mm", "field_format": "yyyy-MM-ddTHH:mm:ss",
                     "field_iso_format": True}
                )
            )

    # Sayısal alan kontrolleri
    for fname, rule in NUMERIC_RULES.items():
        idx = fields.indexFromName(fname)
        if idx < 0:
            continue
        min_v, max_v, step, prec, reason = rule
        layer.setEditorWidgetSetup(
            idx,
            QgsEditorWidgetSetup(
                "Range",
                {"Min": min_v, "Max": max_v, "Step": step, "Precision": prec, "Style": "SpinBox", "AllowNull": True}
            )
        )
        layer.setConstraintExpression(idx, f'"{fname}" IS NULL OR ("{fname}" >= {min_v} AND "{fname}" <= {max_v})', reason)

    # Yolorta: XSD dışı yol enkesiti alanları ve YolGenisligi hesabı
    if ft["name"] == "Yolorta" and fields.indexFromName("SeritGenisligi") >= 0:
        from qgis.core import QgsDefaultValue
        for ad, tip, alias in YOLORTA_EK_ALANLAR:
            idx = fields.indexFromName(ad)
            if idx < 0:
                continue
            layer.setFieldAlias(idx, alias)
            layer.setEditorWidgetSetup(idx, enkesit_duzenleyici(ad))
        for ad, deger in YOLORTA_VARSAYILAN.items():
            layer.setDefaultValueDefinition(fields.indexFromName(ad), QgsDefaultValue(repr(deger), False))
        yi = fields.indexFromName("YolGenisligi")
        layer.setDefaultValueDefinition(yi, QgsDefaultValue(yol_genisligi_ifadesi(), True))
        cfg = layer.editFormConfig()
        cfg.setReadOnly(yi, True)  # genişlik enkesitten hesaplanır
        layer.setEditFormConfig(cfg)
        layer.setFieldAlias(yi, "Yol genişliği (m, enkesitten)")


def apply_sld_to_layer(layer: QgsVectorLayer, tname: str, olcek: int = 5000) -> bool:
    """Katmanda resmî e-Plan SLD stilini uygular ve taramaları gömer."""
    sld_path = SLD_DIR / f"{tname}.sld"
    if not sld_path.exists():
        return False
    text = sld_path.read_text(encoding="utf-8").replace("mpyy-tarama:", TARAMA_DIR.resolve().as_uri() + "/")
    with contextlib.suppress(Exception):
        from .eplan_fonts import sld_aile_esle
        text = sld_aile_esle(text)
    with tempfile.TemporaryDirectory() as folder:
        tmp_file = Path(folder) / f"{tname}.sld"
        tmp_file.write_text(text, encoding="utf-8")
        msg, ok = layer.loadSldStyle(str(tmp_file))
        if ok and layer.renderer():
            # QGIS SLD içe aktarıcısı ttf:// merkez sembollerini daireye çevirir; geri yazı tipine.
            from .sld_font_markers import ttf_isaretlerini_uygula
            ttf_isaretlerini_uygula(layer.renderer(), text)
            studio_katalogu(layer, tname)
            if tname == "AcikYesilAlan" and isinstance(layer.renderer(), QgsRuleBasedRenderer):
                # Kavşak adaları (PasifYesilAlan, KavsakTuru dolu) lejantta ayrı satır; birleşik şemayla aynı.
                from .nip_birlesik import kavsak_adasi_kurallari
                kavsak_adasi_kurallari(layer.renderer().rootRule())
            # Merkez sembolleri ve taramalar 1:5000 zemin metresine (katalog düzeltmesinden sonra).
            # Sembol büyüklüğü NİP'te 7 mm: MPYY Studio'nun mürekkep ölçüleriyle; yoksa yazı tipi boyutu.
            from .sld_font_markers import (_hedefler, ciktiya_hazirla, harita_birimine, olcumle_boyutla,
                                           sembol_boyutunu_ayarla)
            nokta = layer.geometryType() == Qgis.GeometryType.Point
            for hedef in _hedefler(layer.renderer()):
                harita_birimine(hedef.symbol())
                ciktiya_hazirla(hedef.symbol())  # birimsiz SLD kalınlıkları mm, PNG taramalar vektör
            if nokta or olcumle_boyutla(layer.renderer(), tname) is None:
                for hedef in _hedefler(layer.renderer()):
                    sembol_boyutunu_ayarla(hedef.symbol(), nokta=nokta)
            if tname in SINIR_ISARETI_ORANI:
                sinir_isaretini_kucult(layer.renderer(), SINIR_ISARETI_ORANI[tname])
            from .plan_olcegi import olcek_gecerli, renderer_olcekle
            hedef_olcek = olcek_gecerli(olcek, PLAN_OLCEGI)
            if hedef_olcek != PLAN_OLCEGI:
                renderer_olcekle(layer.renderer(), PLAN_OLCEGI, hedef_olcek)
            symbol = layer.renderer().symbol() if hasattr(layer.renderer(), "symbol") else None
            if symbol:
                _embed_images(symbol)
            elif isinstance(layer.renderer(), QgsRuleBasedRenderer):
                for rule in layer.renderer().rootRule().children():
                    if rule.symbol():
                        _embed_images(rule.symbol())
        return ok


PLAN_OLCEGI = 5000  # NİP; katalogdaki pafta milimetresi bu ölçekle zemin metresine çevrilir
# e-Plan SLD'si bu türlerin sınır glifini öteki NİP sınırlarının (15 m) dört katı (60 m) verir: MPYY Studio'nun
# Ek-1e kataloğu (6 mm dişli, 0,3 mm kesik çizgi) uygulanamazsa 1/5.000'de 16 mm'lik glifler komşu adaların üstüne
# taşar. Katalog uygulanmadıysa yazı tipi glifi ve aralığı öteki sınırlarla aynı boya indirilir.
SINIR_ISARETI_ORANI = {"IlanEdilenClsmaAlan": 0.25}


def sinir_isaretini_kucult(renderer, oran: float) -> int:
    """Sınır boyunca tekrarlanan yazı tipi gliflerinin (MarkerLine > FontMarker) boyunu ve aralığını ``oran`` ile
    çarpar. Katalogdan gelen resimli dişliler (RasterMarker) olduğu gibi kalır."""
    from qgis.core import QgsFontMarkerSymbolLayer, QgsMarkerLineSymbolLayer, QgsRenderContext
    if renderer is None:
        return 0
    if isinstance(renderer, QgsRuleBasedRenderer):
        semboller = [k.symbol() for k in renderer.rootRule().descendants() if k.symbol() is not None]
    else:
        semboller = list(renderer.symbols(QgsRenderContext()))
    n = 0
    for sembol in semboller:
        for i in range(sembol.symbolLayerCount()):
            sl = sembol.symbolLayer(i)
            alt = sl.subSymbol() if isinstance(sl, QgsMarkerLineSymbolLayer) else None
            if alt is not None and alt.symbolLayerCount() and all(
                    isinstance(alt.symbolLayer(j), QgsFontMarkerSymbolLayer) for j in range(alt.symbolLayerCount())):
                sl.setInterval(sl.interval() * oran)
                sl.subSymbol().setSize(sl.subSymbol().size() * oran)
                n += 1
    return n

SINIR_YAZISI_PROPERTY = "nip/sinir_yazilari"
SINIR_YAZISI_TEKRAR_MM = 40  # MPYY Studio ile aynı: "uygun aralıklarla sınır üzerine yazılır"


def studio_katalogu(layer: QgsVectorLayer, tname: str) -> None:
    """MPYY Studio'nun Ek-1e katalog düzeltmelerini uygular.

    e-Plan SLD'leri bazı sınırları (sit alanları, idari sınırlar) tek bir glifle çizer;
    glif köşelerde taşar ve ölçekle küçülmez. MPYY Studio bunları katalog ölçüleriyle
    (çizgi + nokta öbeği, 1:5000'de zemin metresi) yeniden çizer; aynısı burada da
    kullanılır. Sınırda tekrarlanan yazılar (KS, KA, TS ...) katmanın özel özelliğine
    {kural süzgeci: [yazı, renk]} olarak yazılır, sinir_yazilari() etiketlere çevirir.

    Sembolojiye referans ölçek verilmez: QGIS referans ölçeği zemin metresi birimli
    sınır desenine de uygular ve sınır yakın ölçekte kat kat kalınlaşır.
    """
    if layer.renderer() is None:
        return
    with contextlib.suppress(Exception):
        from planx_mpyy_studio.core.mpyy_detail_catalog import apply_catalog_overrides
        _, _, sinir, _ = apply_catalog_overrides(layer, "NIP", tname)
        renderer = layer.renderer()
        if sinir and isinstance(renderer, QgsRuleBasedRenderer):
            yazilar = {r.filterExpression(): list(sinir[r.label()]) for r in renderer.rootRule().children()
                       if r.label() in sinir}
            layer.setCustomProperty(SINIR_YAZISI_PROPERTY, json.dumps(yazilar, ensure_ascii=False))


def sinir_yazilari(layer: QgsVectorLayer, girdiler, olcek: int = PLAN_OLCEGI) -> None:
    """Sınır yazılarını (süzgeç, yazı, "r/g/b") poligon çevresinde tekrarlayan etiket kuralları.

    Katmanda etiket varsa korunur; kurallar onun yanına eklenir.
    """
    from qgis.core import QgsPalLayerSettings, QgsRuleBasedLabeling, QgsTextFormat, QgsVectorLayerSimpleLabeling
    from qgis.PyQt.QtGui import QColor, QFont
    from .plan_olcegi import olcek_gecerli
    girdiler = [g for g in girdiler if g[1]]
    if not girdiler:
        return
    mevcut = layer.labeling() if layer.labelsEnabled() else None
    if isinstance(mevcut, QgsRuleBasedLabeling):
        root = mevcut.rootRule().clone()
    else:
        root = cpp_kopya(QgsRuleBasedLabeling.Rule(None))
        if isinstance(mevcut, QgsVectorLayerSimpleLabeling):
            root.appendChild(cpp_kopya(QgsRuleBasedLabeling.Rule(QgsPalLayerSettings(mevcut.settings()))))
    carpan = olcek_gecerli(olcek, PLAN_OLCEGI) / 1000.0
    for suzgec, yazi, renk in girdiler:
        ayar = QgsPalLayerSettings()
        ayar.isExpression = True
        ayar.fieldName = "'" + yazi.replace("'", "''") + "'"
        if hasattr(Qgis, "LabelPlacement"):
            ayar.placement = Qgis.LabelPlacement.PerimeterCurved
        else:
            ayar.placement = QgsPalLayerSettings.Placement.PerimeterCurved
        ayar.repeatDistance = SINIR_YAZISI_TEKRAR_MM * carpan
        ayar.repeatDistanceUnit = Qgis.RenderUnit.MetersInMapUnits
        fmt = QgsTextFormat()
        fmt.setFont(QFont("DejaVu Sans"))
        fmt.setSizeUnit(Qgis.RenderUnit.MetersInMapUnits)
        fmt.setSize(3 * carpan)
        fmt.setColor(QColor(*[int(v) for v in renk.split("/")]))
        ayar.setFormat(fmt)
        kural = cpp_kopya(QgsRuleBasedLabeling.Rule(ayar))
        kural.setFilterExpression(suzgec)
        kural.setDescription(yazi)
        root.appendChild(kural)
    layer.setLabeling(QgsRuleBasedLabeling(root))
    layer.setLabelsEnabled(True)


def kayitli_sinir_yazilari(layer: QgsVectorLayer) -> list:
    """studio_katalogu()'nun katmana yazdığı sınır yazıları: [(süzgeç, yazı, renk)]."""
    with contextlib.suppress(Exception):
        return [(k, v[0], v[1]) for k, v in json.loads(layer.customProperty(SINIR_YAZISI_PROPERTY) or "{}").items()]
    return []


def yedek_sembol(geometri: str):
    """SLD'si QGIS'e yüklenemeyen türler için görünür, sade bir sembol.

    e-Plan'ın Yolorta SLD'si aksı çizmez (yalnız 1:2000 altında genişlik etiketi
    taşır); öğrenci aksı görsün diye gri kesik-noktalı çizgi kullanılır. Çizgi 0,2 mm:
    1:5000'de 4 m refüjün Ek-1e gösterimi (0,3 mm kenar çizgileri arasında 0,5 mm beyaz)
    aksın altında kaybolmasın.
    """
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
    if geometri in ("LineString", "MultiLineString"):
        return QgsLineSymbol.createSimple({"color": "#6b7280", "width": "0.2", "line_style": "dash dot"})
    if geometri in ("Point", "MultiPoint"):
        return QgsMarkerSymbol.createSimple({"name": "circle", "color": "#374151", "size": "2"})
    return QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#374151", "outline_width": "0.4"})


def sqlite_artiklarini_temizle(output) -> None:
    """Silinmiş bir GeoPackage'tan kalan -wal ve -shm dosyalarını siler.

    QGIS açık bir GeoPackage'ın yanında -wal günlüğü tutar. Dosya silinip aynı adla yeni
    veritabanı oluşturulursa SQLite eski günlüğü yeni dosyaya uygular: eski planın sayfaları
    yeni şemaya karışır, veritabanı bozulur ("trigger ... already exists"). Silinemiyorsa
    eski dosya hâlâ açıktır; açık bir uyarıyla durulur.
    """
    for ek in ("-wal", "-shm", "-journal"):
        artik = Path(str(output) + ek)
        if not artik.exists():
            continue
        try:
            artik.unlink()
        except OSError as exc:
            raise FileExistsError(
                f"{artik.name} silinemedi: aynı adlı eski GeoPackage hâlâ açık. QGIS'te bu dosyadan "
                "katman varsa projeden kaldırın ya da QGIS'i yeniden başlatıp tekrar deneyin.") from exc


def create_mpyy_117_workspace(output_path: str, crs="EPSG:5253", ek_alanlar: bool = True,
                              olcek: int = PLAN_OLCEGI) -> str:
    """Bakanlığın MPYY 1.1.7 (nip.V.1.1.7.xsd) şemasına uygun boş NİP GeoPackage üretir.

    ek_alanlar: Yolorta tablosuna XSD dışı yol enkesiti alanları (şerit sayıları,
    şerit/refüj/kaldırım genişlikleri) eklenir; YolGenisligi bunlardan hesaplanır.
    e-Plan teslim dosyası için False verilir (yalnız XSD alanları).
    """
    from .plan_olcegi import KATMAN_OLCEK_OZELLIGI, olcek_gecerli
    secili_olcek = olcek_gecerli(olcek, PLAN_OLCEGI)
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"Hedef dosya zaten mevcut: {output}")
    if output.suffix.lower() != ".gpkg":
        raise ValueError("Çıktı uzantısı .gpkg olmalıdır.")

    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        root_data = json.load(f)
    schema = root_data["levels"]["NIP"]
    source_info = root_data.get("source", {})

    srs = _crs_srs(crs)
    staging = output.parent / (".nip-" + uuid.uuid4().hex)
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / "dataset.gpkg"

    try:
        ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(staged))
        if ds is None:
            raise RuntimeError("GeoPackage oluşturulamadı.")

        for ft in schema["feature_types"]:
            geom_type = ft["geometry"]
            options = ["FID=fid"] + (["GEOMETRY_NAME=geom", "SPATIAL_INDEX=YES"] if geom_type else [])
            layer = ds.CreateLayer(ft["name"], srs if geom_type else None, _OGR_GEOMETRY[geom_type], options=options)
            if layer is None:
                raise RuntimeError(f"Katman oluşturulamadı: {ft['name']}")

            fields = [f for f in ft["fields"] if f["name"] != "symbolizer"]
            if any(f["name"] == "symbolizer" for f in ft["fields"]):
                fields.append([f for f in ft["fields"] if f["name"] == "symbolizer"][0])

            # Enkesit alanları YolGenisligi'nden önce: yeni nesnede varsayılanlar alan
            # sırasıyla hesaplanır, genişlik enkesitten sonra hesaplanmalı.
            if ek_alanlar and ft["name"] == "Yolorta":
                for ad, tip, _ in YOLORTA_EK_ALANLAR:
                    if layer.CreateField(ogr.FieldDefn(ad, _OGR_FIELD[tip])) != 0:
                        raise RuntimeError(f"Alan oluşturulamadı: Yolorta.{ad}")
            for f_info in fields:
                field_defn = ogr.FieldDefn(f_info["name"], _OGR_FIELD[f_info["type"]])
                if layer.CreateField(field_defn) != 0:
                    raise RuntimeError(f"Alan oluşturulamadı: {ft['name']}.{f_info['name']}")

        ds = None

        con = sqlite3.connect(staged)
        try:
            con.execute(
                "CREATE TABLE mpyy_metadata (dataset_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, "
                "workspace_kind TEXT NOT NULL, plan_levels TEXT NOT NULL, "
                "plan_olcegi INTEGER NOT NULL DEFAULT 5000)"
            )
            con.execute("INSERT INTO mpyy_metadata VALUES (?, ?, ?, ?, ?)",
                        (str(uuid.uuid4()), SCHEMA_VERSION, KIND, "NIP", secili_olcek))

            con.execute(
                "CREATE TABLE mpyy_sema (plan_kademesi TEXT PRIMARY KEY, xsd_dosyasi TEXT NOT NULL, "
                "xsd_sha256 TEXT NOT NULL, hedef_ad_alani TEXT NOT NULL, kaynak_url TEXT NOT NULL, arsiv_sha256 TEXT NOT NULL)"
            )
            con.execute(
                "INSERT INTO gpkg_contents(table_name, data_type, identifier) VALUES ('mpyy_sema', 'attributes', 'MPYY şema kaynağı')"
            )
            con.execute(
                "INSERT INTO mpyy_sema VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "NIP",
                    schema["xsd"]["file"],
                    schema["xsd"]["sha256"].replace(" ", ""),
                    schema["target_namespace"],
                    source_info.get("url", ""),
                    source_info.get("sha256", "").replace(" ", "")
                )
            )

            con.execute(
                "CREATE TABLE mpyy_detay_katalogu (id INTEGER PRIMARY KEY, sembol_adi TEXT NOT NULL, "
                "detay_sinifi TEXT NOT NULL, detay_alt_sinifi TEXT NOT NULL, plan_kademesi TEXT NOT NULL, "
                "geometri TEXT NOT NULL, plan_gml_tipi TEXT NOT NULL, sld_kurali TEXT NOT NULL, kaynak_sayfa INTEGER NOT NULL)"
            )
            con.execute(
                "INSERT INTO gpkg_contents(table_name, data_type, identifier) VALUES ('mpyy_detay_katalogu', 'attributes', 'Ek-1e detay kataloğu hiyerarşisi')"
            )
            hier_records = get_nip_hierarchy()
            con.executemany(
                "INSERT INTO mpyy_detay_katalogu (sembol_adi, detay_sinifi, detay_alt_sinifi, plan_kademesi, geometri, "
                "plan_gml_tipi, sld_kurali, kaynak_sayfa) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (r["sembol_adi"], r["detay_sinifi"], r["detay_alt_sinifi"], r["plan_kademesi"], r["geometri"],
                     r["plan_gml_tipi"], r["sld_kurali"], r["kaynak_sayfa"])
                    for r in hier_records
                ]
            )

            con.execute(
                "CREATE TABLE layer_styles (id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), "
                "f_table_schema TEXT(256), f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), "
                "styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, owner TEXT(30), ui TEXT(30), "
                "update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))"
            )
            con.execute(
                "INSERT INTO gpkg_contents(table_name, data_type, identifier) VALUES ('layer_styles', 'attributes', 'layer_styles')"
            )
            con.commit()
        finally:
            con.close()

        sqlite_artiklarini_temizle(output)
        os.replace(staged, output)
    finally:
        if staging.exists():
            for item in staging.glob("*"):
                with contextlib.suppress(OSError):
                    item.unlink()
            with contextlib.suppress(OSError):
                staging.rmdir()

    # Katman stillerini ve form kurallarını derleyip GeoPackage içine kaydet
    codelists = schema["codelists"]
    # Kayıtlı stilde katmanlara yükleyicinin verdiği adlarla başvurulur; dosya
    # eklentisiz açıldığında da kontroller çalışır. load_mpyy_117_layers
    # başvuruları katman kimlikleriyle yeniler (katman adı değişse de çalışır).
    name_refs = {ft["name"]: _expr_string(caption(ft["name"])) for ft in schema["feature_types"] if ft["geometry"]}
    stil_hatalari = []
    for ft in schema["feature_types"]:
        tname = ft["name"]
        lyr = QgsVectorLayer(f"{output}|layername={tname}", tname, "ogr")
        if not lyr.isValid():
            continue
        configure_nip_layer(lyr, ft, codelists)
        if not apply_sld_to_layer(lyr, tname, olcek=secili_olcek) and ft["geometry"]:
            from qgis.core import QgsSingleSymbolRenderer
            lyr.setRenderer(QgsSingleSymbolRenderer(yedek_sembol(ft["geometry"])))
        if tname == "Yolorta":  # genişlik her aksa yazılmaz, yol genişlik sembolü gösterir
            from .yol_genislik_sembolu import etiketleri_kur, sembol_kurali_ekle
            sembol_kurali_ekle(lyr, olcek=secili_olcek)
            etiketleri_kur(lyr, olcek=secili_olcek)
        sinir_yazilari(lyr, kayitli_sinir_yazilari(lyr), olcek=secili_olcek)
        if ft["geometry"]:
            lyr.setCustomProperty(KATMAN_OLCEK_OZELLIGI, secili_olcek)
            apply_checks(lyr, ft, name_refs, caption)
        hata = stil_kaydet(lyr, "MPYY 1.1.7", "MPYY 1.1.7 NİP Şablon Formu")
        if hata:
            stil_hatalari.append(f"{tname}: {hata}")
        del lyr
    if stil_hatalari:
        from qgis.core import QgsMessageLog
        from .arayuz import GUNLUK_ETIKETI
        QgsMessageLog.logMessage(
            f"{len(stil_hatalari)} katmanın stili veritabanına yazılamadı (katmanlar varsayılan stille açılır): "
            + "; ".join(stil_hatalari[:10]), GUNLUK_ETIKETI, Qgis.MessageLevel.Warning)

    return str(output)


def get_yerel_template() -> dict:
    """PLN3113 Stüdyo yerel NİP (MpyyNipDB 1/5000) şablon tanımını döndürür."""
    with open(YEREL_TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_yerel_lookups() -> dict:
    """PLN3113 Stüdyo yerel NİP lookup fonksiyon verilerini döndürür."""
    with open(YEREL_LOOKUPS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


_YEREL_GEOMETRY = {
    "MULTIPOLYGON": ogr.wkbMultiPolygon,
    "Polygon": ogr.wkbPolygon,
    "MULTILINESTRING": ogr.wkbMultiLineString,
    "LINESTRING": ogr.wkbLineString,
    "POINT": ogr.wkbPoint,
    None: ogr.wkbNone,
}


def _field_defn_yerel(name: str, type_str: str) -> ogr.FieldDefn:
    name = str(name).strip()
    upper = str(type_str).upper()
    if upper.startswith("TEXT") or upper.startswith("VARCHAR"):
        width = 254
        m = re.search(r"\((\d+)\)", upper)
        if m:
            width = int(m.group(1))
        defn = ogr.FieldDefn(name, ogr.OFTString)
        defn.SetWidth(width)
        return defn
    if upper in ("INTEGER", "INT", "MEDIUMINT"):
        return ogr.FieldDefn(name, ogr.OFTInteger)
    if upper in ("REAL", "DOUBLE", "FLOAT", "NUMERIC"):
        return ogr.FieldDefn(name, ogr.OFTReal)
    if upper in ("DATETIME", "TIMESTAMP"):
        return ogr.FieldDefn(name, ogr.OFTDateTime)
    if upper == "DATE":
        return ogr.FieldDefn(name, ogr.OFTDate)
    return ogr.FieldDefn(name, ogr.OFTString)


def create_yerel_nip_workspace(output_path: str, crs="EPSG:5253") -> str:
    """PLN3113 Stüdyo Yerel / Klasik NİP GeoPackage (MpyyNipDB 1/5000) şablonunu oluşturur."""
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"Hedef dosya zaten mevcut: {output}")
    if output.suffix.lower() != ".gpkg":
        raise ValueError("Çıktı uzantısı .gpkg olmalıdır.")

    spec = get_yerel_template()
    srs = _crs_srs(crs)
    staging = output.parent / (".nip-" + uuid.uuid4().hex)
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / "dataset.gpkg"

    try:
        source = ogr.GetDriverByName("GPKG").CreateDataSource(str(staged))
        if source is None:
            raise RuntimeError("GeoPackage oluşturulamadı.")

        for table in spec["tables"]:
            geometry = table["geometry"]
            options = ["GEOMETRY_NAME=geom", "SPATIAL_INDEX=YES", "FID=fid"] if geometry else ["FID=fid"]
            layer = source.CreateLayer(table["table"], srs if geometry else None, _YEREL_GEOMETRY.get(geometry, ogr.wkbNone), options=options)
            if layer is None:
                raise RuntimeError(f"Katman oluşturulamadı: {table['table']}")
            for field in table["fields"]:
                if layer.CreateField(_field_defn_yerel(field["name"], field["type"])) != 0:
                    raise RuntimeError(f"Alan oluşturulamadı: {table['table']}.{field['name']}")

        for table, data in get_yerel_lookups().items():
            layer = source.GetLayerByName(table)
            if layer is None:
                continue
            for row in data["rows"]:
                feature = ogr.Feature(layer.GetLayerDefn())
                for column, value in zip(data["columns"], row):
                    if value is None:
                        feature.SetFieldNull(column)
                    else:
                        feature.SetField(column, value)
                try:
                    yazildi = layer.CreateFeature(feature) == 0
                except RuntimeError as exc:  # gdal.UseExceptions
                    raise RuntimeError(f"{table} sözlük satırı yazılamadı: {exc}") from exc
                if not yazildi:
                    raise RuntimeError(f"{table} sözlük satırı yazılamadı.")
        source = None

        con = sqlite3.connect(staged)
        try:
            con.execute(
                "CREATE TABLE mpyy_metadata (dataset_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, "
                "workspace_kind TEXT NOT NULL, plan_levels TEXT NOT NULL)"
            )
            con.execute(
                "INSERT INTO mpyy_metadata VALUES (?,?,?,?)",
                (str(uuid.uuid4()), SCHEMA_VERSION, "YEREL_NIP", "NIP"),
            )
            con.execute(
                """CREATE TABLE layer_styles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), f_table_schema TEXT(256),
                    f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), styleQML TEXT,
                    styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, owner TEXT(30), ui TEXT(30),
                    update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))"""
            )
            con.execute(
                "INSERT INTO gpkg_contents(table_name, data_type, identifier) VALUES ('layer_styles','attributes','layer_styles')"
            )
            for table in spec["tables"]:
                name = table["table"]
                style_info = spec.get("styles", {}).get(name)
                if not style_info:
                    continue
                qml_file = YEREL_RESOURCE_DIR / style_info["qml"]
                qml_content = qml_file.read_text(encoding="utf-8") if qml_file.exists() else ""
                con.execute(
                    "INSERT INTO layer_styles(f_table_catalog, f_table_schema, f_table_name, f_geometry_column, "
                    "styleName, styleQML, useAsDefault, description) VALUES ('', '', ?, ?, ?, ?, 1, ?)",
                    (
                        name,
                        "geom" if table["geometry"] else "",
                        name,
                        qml_content,
                        "MpyyNipDB",
                    ),
                )
            con.commit()
        finally:
            con.close()

        sqlite_artiklarini_temizle(output)
        os.replace(staged, output)
    finally:
        if staging.exists():
            for item in staging.glob("*"):
                with contextlib.suppress(OSError):
                    item.unlink()
            with contextlib.suppress(OSError):
                staging.rmdir()

    return str(output)


def import_yerel_template_style(layer: QgsVectorLayer, template_table: str):
    """MpyyNipDB şablon katman stil ve formunu katmana uygular."""
    spec = get_yerel_template().get("styles", {}).get(template_table)
    if not spec:
        return
    qml_path = YEREL_RESOURCE_DIR / spec["qml"]
    if not qml_path.exists():
        return
    document = QDomDocument("qgis")
    document.setContent(qml_path.read_text(encoding="utf-8"))
    with contextlib.suppress(Exception):
        ok, _ = layer.importNamedStyle(document)
        if ok:
            layer.setCustomProperty("nip/form", f"MpyyNipDB: {template_table}")
            layer.setCustomProperty("nip/template", template_table)
            layer.triggerRepaint()


def bind_yerel_function_relation(project: QgsProject, referencing: QgsVectorLayer, referenced: QgsVectorLayer, field_pairs: dict, relation_id: str | None = None):
    """NİP fonksiyon açılır menüsü için QGIS proje ilişkisini (RelationReference) kurar."""
    relation_id = relation_id or get_yerel_template()["relations"][0]["id"]
    manager = project.relationManager()
    if manager.relation(relation_id).isValid():
        manager.removeRelation(relation_id)

    relation = QgsRelation()
    relation.setId(relation_id)
    relation.setName("1/5000 NİP Fonksiyon Kataloğu")
    relation.setReferencingLayer(referencing.id())
    relation.setReferencedLayer(referenced.id())
    for child, parent in field_pairs.items():
        relation.addFieldPair(child, parent)
    if relation.isValid():
        manager.addRelation(relation)

        for child in field_pairs:
            index = referencing.fields().indexFromName(child)
            if index < 0:
                continue
            setup = referencing.editorWidgetSetup(index)
            if setup.type() != "RelationReference":
                continue
            config = dict(setup.config())
            config.update(
                {
                    "Relation": relation_id,
                    "ReferencedLayerId": referenced.id(),
                    "ReferencedLayerName": referenced.name(),
                    "ReferencedLayerDataSource": referenced.source(),
                    "ReferencedLayerProviderKey": referenced.providerType(),
                }
            )
            referencing.setEditorWidgetSetup(index, QgsEditorWidgetSetup("RelationReference", config))
    return relation


def load_yerel_nip_layers(
    path: str,
    project: QgsProject | None = None,
    apply_styles: bool = True,
    setup_forms: bool = True,
    setup_relations: bool = True,
    **kwargs
) -> dict[str, QgsVectorLayer]:
    """1/5000 NİP yerel şablonundaki tüm katmanları QGIS projesine yükler ve stilleri bağlar."""
    project = project or QgsProject.instance()
    spec = get_yerel_template()
    gpkg = str(Path(path).resolve())
    root = project.layerTreeRoot()
    group = root.findGroup(YEREL_GROUP_NAME) or root.insertGroup(0, YEREL_GROUP_NAME)
    loaded = {}

    for name in spec["layer_order"]:
        layer = QgsVectorLayer(f"{gpkg}|layername={name}", name, "ogr")
        if not layer.isValid():
            continue
        if apply_styles:
            import_yerel_template_style(layer, name)
        project.addMapLayer(layer, False)
        vurgu_uygula(layer, project)  # taramalı alan stilinde seçili nesne sarı
        group.addLayer(layer)
        loaded[name] = layer

    if setup_relations:
        for relation in spec.get("relations", []):
            referencing = loaded.get(relation["referencing"])
            referenced = loaded.get(relation["referenced"])
            if referencing is not None and referenced is not None:
                bind_yerel_function_relation(project, referencing, referenced, relation["pairs"], relation["id"])

    return loaded


def create_nip_workspace(output_path: str, crs="EPSG:5253", schema_type=SCHEMA_MPYY_117,
                         olcek: int = PLAN_OLCEGI) -> str:
    """NİP çizim veritabanını oluşturur (MPYY 1.1.7, birleşik MPYY veya yerel şablon)."""
    if str(schema_type).lower() == SCHEMA_BIRLESIK:
        from .nip_birlesik import create_birlesik_workspace
        return create_birlesik_workspace(output_path, crs=crs, olcek=olcek)
    if str(schema_type).lower() in ("yerel_nip", "yerel", "mpyynipdb", "1", "klasik"):
        return create_yerel_nip_workspace(output_path, crs=crs)
    return create_mpyy_117_workspace(output_path, crs=crs, olcek=olcek)


def detect_nip_schema(path: str) -> str:
    """GeoPackage içindeki tablolardan şema türünü otomatik tespit eder."""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(path)
        tables = [r[0] for r in con.execute("SELECT table_name FROM gpkg_contents").fetchall()]
        con.close()
        if "nip_alan" in tables and "nip_fonksiyon_katalogu" in tables:
            return SCHEMA_BIRLESIK
        if "mpyy_detay_katalogu" in tables or "GelismeKonut" in tables:
            return SCHEMA_MPYY_117
        if "alanlar-5000" in tables:
            return SCHEMA_YEREL_NIP
    return SCHEMA_MPYY_117


def load_mpyy_117_layers(path: str, project: QgsProject | None = None, olcek: int | None = None, **kwargs) -> dict[str, QgsVectorLayer]:
    """MPYY 1.1.7 NİP GeoPackage katmanlarını gruplu ve stillendirilmiş olarak projeye yükler."""
    from .plan_olcegi import KATMAN_OLCEK_OZELLIGI, gpkg_olcegi, olcek_gecerli, proje_olcegi_yaz
    project = project or QgsProject.instance()
    gpkg = str(Path(path).resolve())
    secili_olcek = olcek_gecerli(olcek) if olcek is not None else gpkg_olcegi(gpkg)
    root = project.layerTreeRoot()
    title = GROUP_NAME
    base = root.findGroup(title) or root.insertGroup(0, title)

    schema = get_nip_schema()
    codelists = schema["codelists"]
    loaded = []
    typed = {}

    # Ağaçta üstteki çizimde üsttedir: noktalar, çizgiler, alanlar (alanlar noktaları ve çizgileri örtmesin).
    groups_def = [
        ("Noktalar (Özel Tesis ve Donatılar)", ("Point", "MultiPoint")),
        ("Çizgiler (Ulaşım, Hatlar ve Sınırlar)", ("LineString", "MultiLineString")),
        ("Alanlar (Poligonlar)", ("MultiPolygon", "Polygon")),
        ("Tablolar", (None,)),
    ]
    from .nip_birlesik import alan_kademesi

    def _sira(t):
        # Yolorta çizgi grubunun üstünde (genişlik sembolü üstte); alanlarda statüler adaların üstünde, sınır ya da
        # seyrek taramayla çizilen statü (sit, plan onama sınırı) en üstte (birleşik şemadaki çizim sırasıyla aynı).
        if t["geometry"] in ("MultiPolygon", "Polygon"):
            return (-alan_kademesi(t["name"]), t["name"])
        return (t["name"] != "Yolorta", t["name"])

    for group_name, geometries in groups_def:
        members = sorted([t for t in schema["feature_types"] if t["geometry"] in geometries], key=_sira)
        if not members:
            continue
        group = base.findGroup(group_name) or base.addGroup(group_name)
        group.setExpanded(False)
        for ft in members:
            tname = ft["name"]
            layer = QgsVectorLayer(f"{gpkg}|layername={tname}", caption(tname), "ogr")
            if not layer.isValid():
                continue
            configure_nip_layer(layer, ft, codelists)
            if tname == "AcikYesilAlan":
                # Eski sürümün kaydettiği stilde kavşak adası süzgeçleri bütün öznitelikleri okutuyordu.
                from .nip_birlesik import kavsak_suzgeclerini_yenile
                kavsak_suzgeclerini_yenile(layer.renderer())
            if tname == "Yolorta":  # eski sürümle kaydedilmiş stilde genişlik sembolü yoktu
                from .yol_genislik_sembolu import etiketleri_kur, sembol_kurali_ekle
                sembol_kurali_ekle(layer, olcek=secili_olcek)
                etiketleri_kur(layer, olcek=secili_olcek)
            layer.setCustomProperty(MPYY_TYPE_PROPERTY, tname)
            if ft["geometry"]:
                layer.setCustomProperty(KATMAN_OLCEK_OZELLIGI, secili_olcek)
            project.addMapLayer(layer, False)
            vurgu_uygula(layer, project)  # e-Plan taraması seçim rengini örter: seçili nesne sarı
            group.addLayer(layer)
            loaded.append(layer)
            typed[tname] = (layer, ft)

    id_refs = {tname: _expr_string(layer.id()) for tname, (layer, _) in typed.items()}
    fast_ids = {tname: layer.id() for tname, (layer, _) in typed.items()}
    for tname, (layer, ft) in typed.items():
        if ft["geometry"]:
            apply_checks(layer, ft, id_refs, caption, fast_ids)

    # Ek-1e Sembol Hiyerarşisi Kataloğu
    cat_layer = QgsVectorLayer(f"{gpkg}|layername=mpyy_detay_katalogu", "Ek-1e Detay Kataloğu", "ogr")
    if cat_layer.isValid():
        cat_group = base.findGroup("Katalog") or base.addGroup("Katalog")
        cat_group.setExpanded(False)
        project.addMapLayer(cat_layer, False)
        cat_group.addLayer(cat_layer)
        loaded.append(cat_layer)

    if secili_olcek != PLAN_OLCEGI or olcek is not None:
        proje_olcegi_yaz(secili_olcek, project, kirli_koru=True)
    return {lyr.name(): lyr for lyr in loaded}


RESMI_GRUP_SIRASI = ("Noktalar (Özel Tesis ve Donatılar)", "Çizgiler (Ulaşım, Hatlar ve Sınırlar)",
                     "Alanlar (Poligonlar)", "Tablolar")


def _sirala(grup, sira) -> bool:
    """Grubun çocuklarını ``sira`` (çocuk -> anahtar) ile dizer; düğüm kopyası taşınır (görünürlük, açıklık aynı)."""
    cocuklar = list(grup.children())
    hedef = sorted(cocuklar, key=sira)
    if hedef == cocuklar:
        return False
    for i, dugum in enumerate(hedef):
        if grup.children()[i] is not dugum:
            # Önce kopya eklenir, sonra asıl kaldırılır: ağaçta kalmayan katmanı QGIS projeden de siler.
            grup.insertChildNode(i, dugum.clone())
            grup.removeChildNode(dugum)
    return True


def resmi_katman_sirasini_duzelt(project: QgsProject | None = None) -> bool:
    """Resmî şema grubunda sıra: noktalar, çizgiler, alanlar (ağaçta üstteki çizimde üsttedir); alanlarda statüler
    adaların üstünde, sınır statüleri en üstte. 1.31'e kadar alanlar en üstteydi, noktaları ve çizgileri örterdi.
    Kayıtlı projeler açılınca bir kez düzelir. Değişti mi?"""
    from qgis.core import QgsLayerTreeGroup, QgsLayerTreeLayer
    from .nip_birlesik import alan_kademesi
    project = project or QgsProject.instance()
    base = project.layerTreeRoot().findGroup(GROUP_NAME)
    if base is None:
        return False
    sira = {ad: i for i, ad in enumerate(RESMI_GRUP_SIRASI)}
    degisti = _sirala(base, lambda d: (sira.get(d.name(), len(sira)) if isinstance(d, QgsLayerTreeGroup)
                                       else len(sira), d.name()))
    alanlar = base.findGroup("Alanlar (Poligonlar)")
    if alanlar is not None:
        def anahtar(d):
            tur = d.layer().customProperty(MPYY_TYPE_PROPERTY) if isinstance(d, QgsLayerTreeLayer) and d.layer() else None
            return (-alan_kademesi(tur), str(tur or d.name()))
        degisti = _sirala(alanlar, anahtar) or degisti
    return degisti


def load_nip_layers(path: str, project: QgsProject | None = None, schema_type: str | None = None,
                    olcek: int | None = None, **kwargs) -> dict[str, QgsVectorLayer]:
    """Seçilen veya otomatik algılanan şemaya göre katmanları projeye yükler."""
    if not schema_type:
        schema_type = detect_nip_schema(path)
    if str(schema_type).lower() == SCHEMA_BIRLESIK:
        from .nip_birlesik import load_birlesik_layers
        katmanlar = load_birlesik_layers(path, project=project, olcek=olcek)
    elif str(schema_type).lower() in ("yerel_nip", "yerel", "mpyynipdb", "1", "klasik"):
        katmanlar = load_yerel_nip_layers(path, project=project, **kwargs)
    else:
        katmanlar = load_mpyy_117_layers(path, project=project, olcek=olcek, **kwargs)
    proje_krs_ayarla(katmanlar, project)
    return katmanlar


def proje_krs_ayarla(katmanlar, project: QgsProject | None = None) -> bool:
    """Plan açılınca projenin (tuvalin) KRS'si planın metrik KRS'si olur: Plan Çiz araçlarının yakalama ve
    tıklama toleransları piksel x tuval birimidir; tuval derece cinsindeyse tolerans anlamsızlaşır.
    Dönüş: KRS değişti mi."""
    project = project or QgsProject.instance()
    katman = next((k for k in (katmanlar.values() if isinstance(katmanlar, dict) else katmanlar or [])
                   if isinstance(k, QgsVectorLayer) and k.crs().isValid()), None)
    if katman is None:
        return False
    krs = katman.crs()
    if krs.isGeographic() or project.crs() == krs:
        return False
    project.setCrs(krs)
    return True


def find_mpyy_layer(tname: str, project: QgsProject | None = None):
    """Projede MPYY nesne türüne ait katmanı bulur (önce yükleyici işareti, sonra veri kaynağı)."""
    project = project or QgsProject.instance()
    layers = [lyr for lyr in project.mapLayers().values() if isinstance(lyr, QgsVectorLayer)]
    for lyr in layers:
        if lyr.customProperty(MPYY_TYPE_PROPERTY) == tname:
            return lyr
    for lyr in layers:
        if lyr.providerType() == "ogr" and re.search(rf"\|layername={re.escape(tname)}(\||$)", lyr.source()):
            return lyr
    return None


# Geriye dönük uyumluluk takma adları
create_nip_drawing_workspace = create_nip_workspace
load_nip_drawing_layers = load_nip_layers

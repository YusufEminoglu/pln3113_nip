# -*- coding: utf-8 -*-
"""Plan sürümleri: planın o anki halini tarih-saatli ayrı bir GeoPackage'a yazmak ve şimdiki planla
karşılaştırmak.

Sürüm kaydet: planın ada ve yol katmanları katman nesnelerinden okunur (düzenlemedeki kaydedilmemiş
değişiklikler dahil; dosya kopyalanmaz) ve plan GeoPackage'ının yanına
``<plan>_surum_YYYYAAGG_SSDD.gpkg`` olarak yazılır. Aynı dakikada ikinci kayıt ``_2``, ``_3`` ... alır.

- Birleşik şema: nip_alan, nip_cizgi, nip_nokta (adalar, yol platformu, Yolorta, ada kenarı ve plan
  sınırı bu katmanlardadır).
- Resmî şema: projedeki ada (fonksiyon) tabloları, DigerYolNesneleri, Yolorta, AdaKenari, PlanSiniri
  ve fonksiyonu seçilmemiş adaların ara katmanı (``pln_imar_adalari``).

Hesaplanan (ifade) alanlar ve fid yazılmaz. Sürümün şeması ve kaynağı ``pln_surum_bilgisi``
tablosundadır. Sürüm dosyası projeye eklenmez.

Sürümle karşılaştır: sürüm meri, şimdiki plan revizyon sayılarak plan_farki ile kullanım geçişleri
bulunur (adalar fonksiyonlarıyla, yol platformu "YOL (PLATFORM)"). Ayrıca adalar IoU ile eşlenir:
eşi olmayan eski adalar kalkan, yeni adalar eklenen; eşlenen adaların kullanım ve AdaNo değişimi
listelenir.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsProject, QgsVectorLayer

BILGI_TABLOSU = "pln_surum_bilgisi"
ARA_TABLO = "pln_imar_adalari"
EK = "_surum_"
TARIH_BICIMI = "%Y%m%d_%H%M"
YOL = "YOL (PLATFORM)"
FONKSIYONSUZ = "FONKSİYONU SEÇİLMEMİŞ"
ESLESME_ESIGI = 0.5  # IoU
RESMI_YOL_TURLERI = ("DigerYolNesneleri", "Yolorta", "AdaKenari", "PlanSiniri")


# ---------------------------------------------------------------------------
# Kaynak katmanlar
# ---------------------------------------------------------------------------
def _gpkg(katman) -> str | None:
    if katman is None or katman.providerType() != "ogr":
        return None
    yol = katman.source().split("|")[0]
    return yol if yol.lower().endswith(".gpkg") else None


def _ayni(a: str | None, b: str | None) -> bool:
    return a is not None and b is not None and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _stilsiz(uri: str, ad: str) -> QgsVectorLayer:
    secenek = QgsVectorLayer.LayerOptions()
    secenek.loadDefaultStyle = False
    return QgsVectorLayer(uri, ad, "ogr", secenek)


def _proje_katmanlari(project) -> tuple:
    """(şema, plan gpkg, [(tablo adı, katman)]) projedeki katmanlardan; plan yoksa (None, None, [])."""
    from ..maptools.mpyy_road_tool import _ada_turleri, imar_adalari_katmani
    from .nip_birlesik import SINIFLAR, birlesik_katman
    from .nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117, find_mpyy_layer
    birlesik = [(spec["tablo"], birlesik_katman(s, project)) for s, spec in SINIFLAR.items()]
    birlesik = [(t, k) for t, k in birlesik if k is not None]
    if birlesik:
        return SCHEMA_BIRLESIK, next((p for p in (_gpkg(k) for _t, k in birlesik) if p), None), birlesik
    out = [(t, find_mpyy_layer(t, project)) for t in tuple(_ada_turleri()) + RESMI_YOL_TURLERI]
    out = [(t, k) for t, k in out if k is not None]
    if not out:
        return None, None, []
    ara = imar_adalari_katmani(project, olustur=False)
    if ara is not None:
        out.append((ARA_TABLO, ara))
    yolorta = find_mpyy_layer("Yolorta", project)
    gpkg = _gpkg(yolorta) or next((p for p in (_gpkg(k) for _t, k in out) if p), None)
    return SCHEMA_MPYY_117, gpkg, out


def _tablolar(gpkg: str) -> list:
    con = sqlite3.connect(gpkg)
    try:
        return [r[0] for r in con.execute("SELECT table_name FROM gpkg_contents").fetchall()]
    finally:
        con.close()


def _dosya_katmanlari(gpkg: str) -> tuple:
    """Projede yüklü olmayan bir planın kayıtlı katmanları."""
    from ..maptools.mpyy_road_tool import _ada_turleri
    from .nip_birlesik import SINIFLAR
    from .nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117, detect_nip_schema
    if detect_nip_schema(gpkg) == SCHEMA_BIRLESIK:
        out = [(spec["tablo"], _stilsiz(f"{gpkg}|layername={spec['tablo']}", spec["tablo"])) for spec in SINIFLAR.values()]
        return SCHEMA_BIRLESIK, [(t, k) for t, k in out if k.isValid()]
    var = set(_tablolar(gpkg))
    out = [(t, _stilsiz(f"{gpkg}|layername={t}", t)) for t in tuple(_ada_turleri()) + RESMI_YOL_TURLERI if t in var]
    return SCHEMA_MPYY_117, [(t, k) for t, k in out if k.isValid()]


def plan_gpkg(project=None) -> str | None:
    """Projedeki planın GeoPackage yolu (birleşik alan katmanı ya da resmî Yolorta)."""
    return _proje_katmanlari(project or QgsProject.instance())[1]


# ---------------------------------------------------------------------------
# Sürüm kaydet
# ---------------------------------------------------------------------------
def _yazilacak_alanlar(katman) -> list:
    from .nip_checks import _is_expression_origin
    alanlar = katman.fields()
    return [i for i in range(alanlar.count())
            if alanlar.at(i).name().lower() != "fid" and not _is_expression_origin(alanlar.fieldOrigin(i))]


def surum_yolu(gpkg: str, zaman: datetime | None = None) -> str:
    """Yeni sürümün dosya yolu; aynı dakikada var olan sürümle çakışmaz."""
    zaman = zaman or datetime.now()
    kok = os.path.splitext(gpkg)[0] + EK + zaman.strftime(TARIH_BICIMI)
    yol, n = kok + ".gpkg", 2
    while os.path.exists(yol):
        yol, n = f"{kok}_{n}.gpkg", n + 1
    return yol


def _bilgi_yaz(yol: str, bilgi: dict) -> None:
    from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsFeature, QgsField,
                           QgsFields, QgsVectorFileWriter, QgsWkbTypes)

    from .compat import FIELD_STRING
    alanlar = QgsFields()
    alanlar.append(QgsField("anahtar", FIELD_STRING, len=40))
    alanlar.append(QgsField("deger", FIELD_STRING))
    secenek = QgsVectorFileWriter.SaveVectorOptions()
    secenek.driverName = "GPKG"
    secenek.layerName = BILGI_TABLOSU
    secenek.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    yazici = QgsVectorFileWriter.create(yol, alanlar, QgsWkbTypes.Type.NoGeometry, QgsCoordinateReferenceSystem(),
                                        QgsCoordinateTransformContext(), secenek)
    if yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError:
        raise ValueError(f"Sürüm bilgisi yazılamadı: {yol}")
    for a, d in bilgi.items():
        f = QgsFeature(alanlar)
        f.setAttributes([a, d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)])
        yazici.addFeature(f)
    del yazici


def surum_kaydet(kaynak=None, zaman: datetime | None = None) -> str:
    """Planın şimdiki halini sürüm dosyasına yazar. ``kaynak``: proje (varsayılan etkin proje) ya da
    plan GeoPackage yolu (projede yüklüyse katmanlardan, değilse dosyadan okunur). Dönüş: sürüm yolu."""
    from qgis.core import QgsVectorFileWriter
    if isinstance(kaynak, str):
        project = QgsProject.instance()
        sema, gpkg, katmanlar = _proje_katmanlari(project)
        if not _ayni(gpkg, kaynak):
            gpkg = kaynak
            sema, katmanlar = _dosya_katmanlari(kaynak)
    else:
        project = kaynak or QgsProject.instance()
        sema, gpkg, katmanlar = _proje_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY plan katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    if gpkg is None:
        raise ValueError("Plan bir GeoPackage'da değil; sürüm kaydı plan dosyasının yanına yazılır.")
    yol = surum_yolu(gpkg, zaman)
    ctx = project.transformContext()
    sayilar = {}
    for i, (tablo, katman) in enumerate(katmanlar):
        secenek = QgsVectorFileWriter.SaveVectorOptions()
        secenek.driverName = "GPKG"
        secenek.layerName = tablo
        secenek.fileEncoding = "UTF-8"
        if katman.isSpatial():
            secenek.layerOptions = ["SPATIAL_INDEX=YES"]
        secenek.attributes = _yazilacak_alanlar(katman)
        secenek.actionOnExistingFile = (QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile if i == 0
                                        else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer)
        bos = next(iter(katman.getFeatures(QgsFeatureRequest().setLimit(1).setNoAttributes())), None) is None
        if bos:
            # Boş tablo yalnız şemasıyla açılır (boş GeoPackage tablosunun sayımı sqlite uyarısı basıyor).
            from qgis.core import QgsFields
            alanlar = QgsFields()
            for j in secenek.attributes:
                alanlar.append(katman.fields().at(j))
            yazici = QgsVectorFileWriter.create(yol, alanlar, katman.wkbType(), katman.crs(), ctx, secenek)
            hata = yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError
            mesaj = "" if yazici is None else yazici.errorMessage()
            del yazici
            if hata:
                raise ValueError(f"{katman.name()} sürüme yazılamadı: {mesaj}")
        else:
            sonuc = QgsVectorFileWriter.writeAsVectorFormatV3(katman, yol, ctx, secenek)
            if sonuc[0] != QgsVectorFileWriter.WriterError.NoError:
                raise ValueError(f"{katman.name()} sürüme yazılamadı: {sonuc[1]}")
        sayilar[tablo] = 0 if bos else _stilsiz(f"{yol}|layername={tablo}", tablo).featureCount()
    zaman = zaman or datetime.now()
    _bilgi_yaz(yol, {"sema": sema, "kaynak": gpkg, "tarih": zaman.isoformat(timespec="seconds"),
                     "tablolar": sayilar})
    return yol


# ---------------------------------------------------------------------------
# Sürümler
# ---------------------------------------------------------------------------
def surumler(gpkg: str) -> list:
    """Planın sürümleri: [(yol, tarih)] yeniden eskiye."""
    klasor = os.path.dirname(os.path.abspath(gpkg))
    kok = os.path.splitext(os.path.basename(gpkg))[0]
    desen = re.compile(rf"^{re.escape(kok)}{EK}(\d{{8}}_\d{{4}})(?:_(\d+))?\.gpkg$", re.IGNORECASE)
    out = []
    if not os.path.isdir(klasor):
        return out
    for ad in os.listdir(klasor):
        m = desen.match(ad)
        if not m:
            continue
        try:
            tarih = datetime.strptime(m.group(1), TARIH_BICIMI)
        except ValueError:
            continue
        out.append((os.path.join(klasor, ad), tarih, int(m.group(2) or 1)))
    out.sort(key=lambda t: (t[1], t[2]), reverse=True)
    return [(y, t) for y, t, _n in out]


def surum_bilgisi(surum_yolu: str) -> dict:
    """Sürümün kayıt bilgisi: {"sema", "kaynak", "tarih", "tablolar": {tablo: nesne sayısı}}."""
    katman = _stilsiz(f"{surum_yolu}|layername={BILGI_TABLOSU}", BILGI_TABLOSU)
    out = {}
    if katman.isValid():
        for f in katman.getFeatures():
            d = f["deger"]
            try:
                d = json.loads(d) if f["anahtar"] == "tablolar" else d
            except (TypeError, ValueError):
                pass
            out[f["anahtar"]] = d
    return out


def surum_katmanlari(surum_yolu: str) -> tuple:
    """(şema, [(tablo, katman)]) sürüm dosyasından; katmanlar projeye eklenmez."""
    from ..maptools.mpyy_road_tool import ARA_KATMAN_OZELLIGI
    from .nip_birlesik import SINIF_PROPERTY, SINIFLAR
    from .nip_workspace import MPYY_TYPE_PROPERTY, SCHEMA_BIRLESIK, SCHEMA_MPYY_117
    if not os.path.exists(surum_yolu):
        raise ValueError(f"Sürüm dosyası yok: {surum_yolu}")
    bilgi = surum_bilgisi(surum_yolu)
    tablolar = [t for t in _tablolar(surum_yolu) if t != BILGI_TABLOSU]
    birlesik_tablolar = {spec["tablo"]: s for s, spec in SINIFLAR.items()}
    sema = bilgi.get("sema") or (SCHEMA_BIRLESIK if "nip_alan" in tablolar else SCHEMA_MPYY_117)
    out = []
    for t in tablolar:
        k = _stilsiz(f"{surum_yolu}|layername={t}", t)
        if not k.isValid():
            continue
        if t == ARA_TABLO:
            k.setCustomProperty(ARA_KATMAN_OZELLIGI, True)
        elif sema == SCHEMA_BIRLESIK and t in birlesik_tablolar:
            k.setCustomProperty(SINIF_PROPERTY + "_surum", birlesik_tablolar[t])
        else:
            k.setCustomProperty(MPYY_TYPE_PROPERTY, t)
        out.append((t, k))
    return sema, out


# ---------------------------------------------------------------------------
# Karşılaştırma
# ---------------------------------------------------------------------------
def _parcalar(sema, katmanlar, krs, project) -> tuple:
    """(adalar [(geometri, kullanım, AdaNo)], platform [geometri]) ``krs``'de."""
    from qgis.core import QgsCoordinateTransform

    from . import plan_araclari as pa
    from .nip_workspace import SCHEMA_BIRLESIK
    adalar, platform = [], []

    def geom(katman, f):
        g = QgsGeometry(f.geometry()).makeValid()
        if katman.crs() != krs:
            g.transform(QgsCoordinateTransform(katman.crs(), krs, project))
        return g

    def ada_no(katman, f):
        i = katman.fields().indexOf("AdaNo")
        v = f.attribute(i) if i >= 0 else None
        return None if pa._bos(v) else str(v)
    for tablo, katman in katmanlar:
        alanlar = katman.fields()
        okunan = [i for i in range(alanlar.count()) if alanlar.at(i).name() != "Kontrol"]
        ti = alanlar.indexOf("mpyy_tur")
        if sema == SCHEMA_BIRLESIK:
            if tablo != "nip_alan":
                continue
            for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
                if not f.hasGeometry():
                    continue
                if ti >= 0 and f.attribute(ti) == "DigerYolNesneleri":
                    platform.append(geom(katman, f))
                elif pa._ada_mi(katman, f):
                    adalar.append((geom(katman, f), pa.ada_fonksiyonu(katman, f) or FONKSIYONSUZ, ada_no(katman, f)))
            continue
        if tablo == "DigerYolNesneleri":
            platform.extend(geom(katman, f) for f in katman.getFeatures(QgsFeatureRequest().setNoAttributes())
                            if f.hasGeometry())
        elif tablo not in RESMI_YOL_TURLERI:
            for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
                if f.hasGeometry():
                    adalar.append((geom(katman, f), pa.ada_fonksiyonu(katman, f) or FONKSIYONSUZ, ada_no(katman, f)))
    return adalar, platform


def _kullanim_katmani(adalar, platform, krs, ad):
    from qgis.core import QgsFeature
    katman = QgsVectorLayer("MultiPolygon?field=kullanim:string(254)", ad, "memory")
    katman.setCrs(krs)
    nesneler = []
    for g, kullanim in [(g, k) for g, k, _n in adalar] + [(g, YOL) for g in platform]:
        f = QgsFeature(katman.fields())
        g2 = QgsGeometry(g)
        g2.convertToMultiType()
        f.setGeometry(g2)
        f.setAttributes([kullanim])
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    return katman


def ada_eslesmesi(eski: list, yeni: list, esik: float = ESLESME_ESIGI) -> tuple:
    """Adaları IoU ile bire bir eşler (en yüksek IoU önce). ``eski``/``yeni``: [(geometri, kullanım, AdaNo)].
    Dönüş: (eşler [(eski i, yeni j, iou)], kalkan [i], eklenen [j])."""
    from qgis.core import QgsFeature, QgsSpatialIndex
    dizin = QgsSpatialIndex()
    for i, (g, _k, _n) in enumerate(eski):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    adaylar = []
    for j, (g, _k, _n) in enumerate(yeni):
        for i in dizin.intersects(g.boundingBox()):
            eg = eski[i][0]
            if not eg.intersects(g):
                continue
            ortak = eg.intersection(g).area()
            if ortak <= 0:
                continue
            birlesim = eg.area() + g.area() - ortak
            iou = ortak / birlesim if birlesim > 0 else 0.0
            if iou >= esik:
                adaylar.append((iou, i, j))
    eski_kullanilan, yeni_kullanilan, esler = set(), set(), []
    for iou, i, j in sorted(adaylar, reverse=True):
        if i in eski_kullanilan or j in yeni_kullanilan:
            continue
        eski_kullanilan.add(i)
        yeni_kullanilan.add(j)
        esler.append((i, j, iou))
    return (esler, [i for i in range(len(eski)) if i not in eski_kullanilan],
            [j for j in range(len(yeni)) if j not in yeni_kullanilan])


def surumle_karsilastir(surum_yolu: str, project=None, esik: float = ESLESME_ESIGI) -> dict:
    """Sürüm (meri) ile şimdiki planı (revizyon) karşılaştırır.

    Dönüş: {"fark": plan_farki.Fark, "krs", "surum", "tarih", "eklenen": [ada], "kalkan": [ada],
    "eslesen": [eş], "ozet": {...}}. ada: {"geom", "kullanim", "AdaNo", "alan_m2"};
    eş: {"geom" (şimdiki), "eski_kullanim", "yeni_kullanim", "eski_no", "yeni_no", "iou", "alan_m2",
    "eski_alan_m2"}. Alanlar elipsoit üzerinde (m²)."""
    from qgis.core import QgsDistanceArea

    from .plan_farki import plan_farki
    project = project or QgsProject.instance()
    sema_s, katmanlar_s = surum_katmanlari(surum_yolu)
    sema, _gpkg_yolu, katmanlar = _proje_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY plan katmanı yok.")
    krs = katmanlar[0][1].crs()
    da = QgsDistanceArea()
    da.setSourceCrs(krs, project.transformContext())
    da.setEllipsoid(project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80")
    eski_adalar, eski_platform = _parcalar(sema_s, katmanlar_s, krs, project)
    yeni_adalar, yeni_platform = _parcalar(sema, katmanlar, krs, project)
    meri = _kullanim_katmani(eski_adalar, eski_platform, krs, "Sürüm")
    revizyon = _kullanim_katmani(yeni_adalar, yeni_platform, krs, "Şimdiki plan")
    fark = plan_farki(meri, "kullanim", revizyon, "kullanim", project=project)
    esler, kalkan, eklenen = ada_eslesmesi(eski_adalar, yeni_adalar, esik)

    def ada(t):
        g, k, n = t
        return {"geom": g, "kullanim": k, "AdaNo": n, "alan_m2": da.measureArea(g)}
    eslesen = []
    for i, j, iou in esler:
        eg, ek, en = eski_adalar[i]
        yg, yk, yn = yeni_adalar[j]
        eslesen.append({"geom": yg, "eski_kullanim": ek, "yeni_kullanim": yk, "eski_no": en, "yeni_no": yn,
                        "iou": iou, "alan_m2": da.measureArea(yg), "eski_alan_m2": da.measureArea(eg)})
    sonuc = {"fark": fark, "krs": krs, "surum": surum_yolu, "tarih": surum_bilgisi(surum_yolu).get("tarih"),
             "eklenen": [ada(yeni_adalar[j]) for j in eklenen], "kalkan": [ada(eski_adalar[i]) for i in kalkan],
             "eslesen": eslesen}
    sonuc["ozet"] = {"eklenen": len(sonuc["eklenen"]), "kalkan": len(sonuc["kalkan"]), "eslesen": len(eslesen),
                     "kullanimi_degisen": sum(1 for e in eslesen if e["eski_kullanim"] != e["yeni_kullanim"]),
                     "numarasi_degisen": sum(1 for e in eslesen if e["eski_no"] != e["yeni_no"]),
                     "degisen_m2": fark.degisen_m2}
    return sonuc


def ada_katmani(sonuc: dict, ad: str = "Ada değişiklikleri (sürüm → şimdi)"):
    """Eklenen, kalkan, kullanımı ya da numarası değişen adaların bellek katmanı, duruma göre kategorili."""
    from qgis.core import (QgsCategorizedSymbolRenderer, QgsFeature, QgsFillSymbol, QgsRendererCategory)
    katman = QgsVectorLayer("MultiPolygon?field=durum:string(40)&field=kullanim:string(254)"
                            "&field=eski_kullanim:string(254)&field=AdaNo:string(40)&field=eski_AdaNo:string(40)"
                            "&field=alan_m2:double&field=iou:double", ad, "memory")
    katman.setCrs(sonuc["krs"])
    satirlar = [("eklenen", a["geom"], a["kullanim"], None, a["AdaNo"], None, a["alan_m2"], None)
                for a in sonuc["eklenen"]]
    satirlar += [("kalkan", a["geom"], None, a["kullanim"], None, a["AdaNo"], a["alan_m2"], None)
                 for a in sonuc["kalkan"]]
    for e in sonuc["eslesen"]:
        if e["eski_kullanim"] != e["yeni_kullanim"]:
            durum = "kullanımı değişti"
        elif e["eski_no"] != e["yeni_no"]:
            durum = "numarası değişti"
        else:
            continue
        satirlar.append((durum, e["geom"], e["yeni_kullanim"], e["eski_kullanim"], e["yeni_no"], e["eski_no"],
                         e["alan_m2"], round(e["iou"], 4)))
    nesneler = []
    for durum, g, k, ek, n, en, alan, iou in satirlar:
        f = QgsFeature(katman.fields())
        g2 = QgsGeometry(g)
        g2.convertToMultiType()
        f.setGeometry(g2)
        f.setAttributes([durum, k, ek, n, en, round(alan, 2), iou])
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    katman.updateExtents()
    renkler = {"eklenen": "#16a34a", "kalkan": "#dc2626", "kullanımı değişti": "#2563eb",
               "numarası değişti": "#d97706"}
    kategoriler = [QgsRendererCategory(d, QgsFillSymbol.createSimple(
        {"color": r + "88", "outline_color": "#111827", "outline_width": "0.3"}), d) for d, r in renkler.items()]
    katman.setRenderer(QgsCategorizedSymbolRenderer("durum", kategoriler))
    return katman


def excel_yaz(yol: str, sonuc: dict) -> str:
    """plan_farki.excel_yaz tabloları ve ada sayfaları (eklenen, kalkan, eşleşme)."""
    from .plan_farki import excel_yaz as fark_excel
    yol = fark_excel(yol, sonuc["fark"])
    if not yol.lower().endswith(".xlsx"):
        return yol  # openpyxl yok: yalnız kullanım farkı CSV'si
    from openpyxl import load_workbook
    from openpyxl.styles import Font
    wb = load_workbook(yol)
    kalin = Font(bold=True)
    ws = wb.create_sheet("Eklenen adalar")
    ws.append(["Kullanım", "AdaNo", "Alan (m²)"])
    for a in sorted(sonuc["eklenen"], key=lambda a: -a["alan_m2"]):
        ws.append([a["kullanim"], a["AdaNo"], round(a["alan_m2"], 1)])
    ws2 = wb.create_sheet("Kalkan adalar")
    ws2.append(["Kullanım", "AdaNo", "Alan (m²)"])
    for a in sorted(sonuc["kalkan"], key=lambda a: -a["alan_m2"]):
        ws2.append([a["kullanim"], a["AdaNo"], round(a["alan_m2"], 1)])
    ws3 = wb.create_sheet("Ada eşleşmesi")
    ws3.append(["Sürümdeki AdaNo", "Şimdiki AdaNo", "Sürümdeki kullanım", "Şimdiki kullanım", "IoU",
                "Sürümdeki alan (m²)", "Şimdiki alan (m²)"])
    for e in sorted(sonuc["eslesen"], key=lambda e: (e["eski_no"] or "", e["yeni_no"] or "")):
        ws3.append([e["eski_no"], e["yeni_no"], e["eski_kullanim"], e["yeni_kullanim"], round(e["iou"], 4),
                    round(e["eski_alan_m2"], 1), round(e["alan_m2"], 1)])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 40
    wb.save(yol)
    return yol

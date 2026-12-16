# -*- coding: utf-8 -*-
"""Ek-2 kıyas tablosunun QGIS tarafı: katmandan senaryo alanları ve Excel çıktısı."""
from __future__ import annotations

import csv

from qgis.core import QgsCoordinateTransform, QgsDistanceArea, QgsFeatureRequest, QgsGeometry, QgsProject

from .arayuz import sayi
from .ek2_kiyas import KAPASITE, Senaryo, ayrintili_tablo, nip_tablosu
from .tire_constants import EK2_NUFUS_GRUPLARI


def _bos(deger) -> bool:
    return deger is None or (hasattr(deger, "isNull") and deger.isNull()) or str(deger).strip() in ("", "NULL")


def senaryo_alanlari(layer, sutun: str, sinir_layer=None, project=None, turler: dict | None = None):
    """Katmandaki her alanın (kullanım adı, alan m²) listesi; sınır verilirse sınır içinde kalan
    kısmı. Sınır bir poligon katmanı ya da (katmanın koordinat sisteminde) bir QgsGeometry olabilir. Alan elipsoit üzerinde ölçülür. Dönüş: (alanlar, sınır alanı m² ya da None, uyarılar).
    ``turler`` verilirse kullanım adı -> MPYY türü (mpyy_tur ya da resmî şemada katmanın türü) yazılır:
    Ek-2 eşleşmesi NİP & DOP'taki gibi türle yapılır."""
    project = project or QgsProject.instance()
    uyarilar = []
    da = QgsDistanceArea()
    da.setSourceCrs(layer.crs(), project.transformContext())
    da.setEllipsoid(project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80")
    sinir = None
    sinir_alani = None
    if isinstance(sinir_layer, QgsGeometry):  # plandan alınan sınır: katman koordinat sisteminde
        if not sinir_layer.isEmpty():
            sinir = sinir_layer.makeValid()
            sinir_alani = da.measureArea(sinir)
        else:
            uyarilar.append("Sınır boş; bütün katman sayıldı.")
    elif sinir_layer is not None:
        donusum = QgsCoordinateTransform(sinir_layer.crs(), layer.crs(), project)
        parcalar = []
        for f in sinir_layer.getFeatures(QgsFeatureRequest().setNoAttributes()):
            if not f.hasGeometry():
                continue
            g = QgsGeometry(f.geometry())
            if sinir_layer.crs() != layer.crs():
                g.transform(donusum)
            parcalar.append(g.makeValid())
        if parcalar:
            sinir = QgsGeometry.unaryUnion(parcalar)
            sinir_alani = da.measureArea(sinir)
        else:
            uyarilar.append(f"{sinir_layer.name()} sınır katmanında poligon yok; bütün katman sayıldı.")
    idx = layer.fields().indexOf(sutun)
    if idx < 0:
        raise ValueError(f"{layer.name()} katmanında '{sutun}' sütunu yok.")
    from .nip_workspace import MPYY_TYPE_PROPERTY
    from .statu import statu_mu
    katman_turu = layer.customProperty(MPYY_TYPE_PROPERTY)
    katman_turu = None if _bos(katman_turu) else str(katman_turu)
    tur_idx = layer.fields().indexOf("mpyy_tur")
    istek = QgsFeatureRequest().setSubsetOfAttributes([idx] + ([tur_idx] if tur_idx >= 0 else []))
    if sinir is not None:
        istek.setFilterRect(sinir.boundingBox())
    alanlar = []
    bos = statu = 0
    for f in layer.getFeatures(istek):
        if not f.hasGeometry():
            continue
        ad = f.attribute(idx)
        if _bos(ad):
            bos += 1
            continue
        tur = f.attribute(tur_idx) if tur_idx >= 0 else katman_turu
        tur = None if _bos(tur) else str(tur)
        if statu_mu(ad, tur):  # statü arazi kullanımı değil: Ek-2'ye girmez
            statu += 1
            continue
        g = f.geometry()
        if sinir is not None:
            if not g.intersects(sinir):
                continue
            g = g.makeValid().intersection(sinir)
            if g.isEmpty():
                continue
        alan = da.measureArea(g)
        if alan > 0.5:
            alanlar.append((str(ad).strip(), alan))
            if turler is not None and tur and str(ad).strip() not in turler:
                turler[str(ad).strip()] = tur
    if bos:
        uyarilar.append(f"{layer.name()}: kullanımı boş {bos} alan sayılmadı.")
    if statu:
        uyarilar.append(f"{layer.name()}: {statu} statü nesnesi (sınır, koruma, müdahale ...) kıyasa katılmadı.")
    return alanlar, sinir_alani, uyarilar


# ---------------------------------------------------------------------------
# Excel çıktısı
# ---------------------------------------------------------------------------
RENKLER = {"fiziki": "F4EEE6", "meri": "E8EEF6", "revizyon": "E3F2EF"}
AYRINTILI_SUTUNLAR = ("Alan (m²)", "Adet", "Asgariyi sağlayan", "Sağlamayan", "m²/kişi", "Fark (m²)")
NIP_SUTUNLAR = ("Alan (m²)", "m²/kişi", "İhtiyaç (m²)", "Fark (m²)", "Asgariyi sağlayan", "Sağlamayan")


def _std_metni(degerler):
    d = [v for v in degerler if v is not None]
    if not d:
        return "—"
    tekil = sorted(set(d))
    return " / ".join(f"{v:g}".replace(".", ",") for v in (tekil if len(tekil) == 1 else degerler))


def _asgari_metni(degerler, not_=None):
    if any(v == KAPASITE for v in degerler):
        return not_ or "kapasite"
    d = [v for v in degerler if v is not None]
    if not d:
        return "—"
    tekil = sorted(set(d))
    return " / ".join(f"{v:,.0f}".replace(",", ".") for v in (tekil if len(tekil) == 1 else degerler))


def ayrintili_hucre_degerleri(h):
    if h.get("kapasite"):
        return [h["alan_m2"], h["adet"], "kapasite", "", h["kisi_basi"], h["fark_m2"]]
    return [h["alan_m2"], h["adet"], h["saglayan"], h["saglamayan"], h["kisi_basi"], h["fark_m2"]]


def nip_hucre_degerleri(h):
    return [h["alan_m2"], h["kisi_basi"], h["ihtiyac_m2"], h["fark_m2"], h["saglayan"], h["saglamayan"]]


def excel_yaz(yol: str, senaryolar: list, eslesmeler: dict | None = None) -> str:
    """Kıyas tablosunu Excel'e (iki sayfa ve künye) yazar; openpyxl yoksa CSV'ye. Yazılan yolu döndürür."""
    ayr = ayrintili_tablo(senaryolar, eslesmeler)
    nip = nip_tablosu(senaryolar, eslesmeler)
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return _csv_yaz(yol, senaryolar, ayr, nip)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ince = Side(style="thin", color="C8D2CF")
    kenar = Border(left=ince, right=ince, top=ince, bottom=ince)
    kalin = Font(bold=True)

    kunye = wb.active
    kunye.title = "Senaryolar"
    kunye.append(["Ek-2 kıyas tablosu (Mekânsal Planlar Yapım Yönetmeliği EK-2, RG 17.05.2017/30069)"])
    kunye["A1"].font = Font(bold=True, size=13)
    kunye.append([])
    kunye.append(["Senaryo", "Esas sınır", "Sınır alanı (ha)", "Nüfus", "Ek-2 nüfus grubu",
                  "Grubu seçen nüfus"])
    for c in kunye[3]:
        c.font = kalin
    for s in senaryolar:
        kunye.append([s.ad, s.sinir_adi or "—",
                      round(s.sinir_alani_m2 / 10000.0, 2) if s.sinir_alani_m2 else None,
                      s.nufus, EK2_NUFUS_GRUPLARI[s.grup][1],
                      f"{sayi(s.grup_nufusu)} (ilçe projeksiyon nüfusu)" if s.grup_nufusu
                      else f"{sayi(s.nufus)} (senaryo nüfusu)"])
    for i, w in enumerate((26, 34, 16, 12, 18, 30), 1):
        kunye.column_dimensions[get_column_letter(i)].width = w

    def sayfa(baslik, satirlar, sutunlar, std_basliklari, degerler):
        ws = wb.create_sheet(baslik)
        n = len(sutunlar)
        ws.cell(1, 1, "Kullanım").font = kalin
        ws.merge_cells(start_row=1, start_column=1, end_row=2, end_column=1)
        ws.cell(1, 2, "Ek-2 standardı").font = kalin
        ws.merge_cells(start_row=1, start_column=2, end_row=1, end_column=3)
        for j, b in enumerate(std_basliklari):
            ws.cell(2, 2 + j, b).font = kalin
        for i, s in enumerate(senaryolar):
            bas = 4 + i * n
            c = ws.cell(1, bas, f"{s.ad} · {s.nufus:,} kişi".replace(",", "."))
            c.font = kalin
            c.alignment = Alignment(horizontal="center")
            ws.merge_cells(start_row=1, start_column=bas, end_row=1, end_column=bas + n - 1)
            dolgu = PatternFill("solid", fgColor=RENKLER.get(s.kimlik, "EEEEEE"))
            for j, b in enumerate(sutunlar):
                ws.cell(2, bas + j, b).font = kalin
                ws.cell(1, bas + j).fill = dolgu
                ws.cell(2, bas + j).fill = dolgu
        satir = 3
        for r in satirlar:
            kategori = r["tur"] in ("kategori", "toplam") and "hucreler" not in r
            ws.cell(satir, 1, ("    " if r["tur"] == "alt" else "") + r["ad"])
            ws.cell(satir, 2, _std_metni(r["std"]))
            ws.cell(satir, 3, _asgari_metni(r["asgari"], r.get("not")))
            if r["tur"] != "alt":
                for k in range(1, 4 + n * len(senaryolar)):
                    ws.cell(satir, k).font = kalin
            if not kategori:
                for i, h in enumerate(r["hucreler"]):
                    for j, v in enumerate(degerler(h)):
                        c = ws.cell(satir, 4 + i * n + j, v)
                        if isinstance(v, float):
                            c.number_format = "0.00" if sutunlar[j] == "m²/kişi" else "#,##0"
                        if sutunlar[j].startswith("Fark") and isinstance(v, (int, float)) and v < 0:
                            c.font = Font(color="B42318", bold=r["tur"] != "alt")
            for k in range(1, 4 + n * len(senaryolar)):
                ws.cell(satir, k).border = kenar
            satir += 1
        ws.column_dimensions["A"].width = 46
        ws.column_dimensions["B"].width = 14
        ws.column_dimensions["C"].width = 18
        for k in range(4, 4 + n * len(senaryolar)):
            ws.column_dimensions[get_column_letter(k)].width = 13
        ws.freeze_panes = "B3"

    sayfa("Ayrıntılı (UİP kademesi)", ayr, AYRINTILI_SUTUNLAR, ("m²/kişi", "Asgari (m²)"), ayrintili_hucre_degerleri)
    sayfa("NİP kademesi", nip, NIP_SUTUNLAR, ("m²/kişi", "En küçük asgari (m²)"), nip_hucre_degerleri)
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol


def _csv_yaz(yol, senaryolar, ayr, nip):
    if yol.lower().endswith(".xlsx"):
        yol = yol[:-5]
    if not yol.lower().endswith(".csv"):
        yol += ".csv"
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        for baslik, satirlar, sutunlar, degerler in (
                ("Ayrıntılı (UİP kademesi)", ayr, AYRINTILI_SUTUNLAR, ayrintili_hucre_degerleri),
                ("NİP kademesi", nip, NIP_SUTUNLAR, nip_hucre_degerleri)):
            w.writerow([baslik])
            w.writerow(["Kullanım", "m²/kişi", "Asgari (m²)"]
                       + [f"{s.ad}: {c}" for s in senaryolar for c in sutunlar])
            for r in satirlar:
                hucreler = [] if "hucreler" not in r else [v for h in r["hucreler"] for v in degerler(h)]
                w.writerow([r["ad"], _std_metni(r["std"]), _asgari_metni(r["asgari"], r.get("not"))] + hucreler)
            w.writerow([])
    return yol


def katman_nufusu(layer, sutun: str, sinir=None, project=None) -> dict:
    """Plan dışı bir katmanın nüfusu, NİP & DOP motoruyla (konut alanlarının brüt yapı alanı x yoğunluk).

    Yoğunluk YogunlukDeger sütunundan, yoksa kademe kodundan ya da kullanım adındaki düzeyden gelir;
    iç yol payı planın yol aksından alınır (yol aksı yoksa yalnız konut, donatı ve yol payı eklenmez).
    ``sinir``: katmanın koordinat sisteminde bir QgsGeometry, bir poligon katmanı ya da None (bütün katman).
    Dönüş: {"alt", "ust", "uyarilar"}. Konutu olmayan katmanda ust 0 olur."""
    ozet, uyarilar = katman_nip_ozeti(layer, sutun, sinir, project)
    return {"alt": float(ozet["toplam_alt_nufus"]), "ust": float(ozet["toplam_ust_nufus"]), "uyarilar": uyarilar}


def katman_nip_ozeti(layer, sutun: str, sinir=None, project=None) -> tuple:
    """NİP & DOP motorunun bir katman için özeti (nüfus, DOP özeti "dop_ozet", Ek-2 raporu ...), panelin kural
    tablosu ve yol poligonu seçimi olmadan, varsayılanlarla (kırpma kipi). ``sinir`` katman_nufusu'ndaki gibi.
    Dönüş: (özet sözlüğü, uyarılar). Plan teslim raporu, NİP & DOP sayfası hiç çalıştırılmadıysa bunu kullanır."""
    _it, ozet, uyarilar = katman_nip_hesabi(layer, sutun, sinir, project)
    return ozet, uyarilar


def katman_nip_hesabi(layer, sutun: str, sinir=None, project=None) -> tuple:
    """katman_nip_ozeti'nin hesabı ada satırlarıyla: (ada satırları, özet, uyarılar). Ada satırı NİP & DOP
    motorununkidir ("geom" katmanın KRS'sinde, "ust_nufus", "alt_nufus", "brut_m2", "alan_m2" ...). İrdeleme ada
    künyesi meri plan ve fiziki mevcut durum nüfusunu buradan alır."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from .cleaner import GeometryCleanerEngine
    from .mpyy_road import _alt
    from .nip_calculator import (
        NipCalculatorEngine,
        build_distance_area,
        ic_yol_orani,
        prepare_boundary_and_roads,
    )
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    da, _e, _s = build_distance_area(layer.crs(), project.transformContext(), project.ellipsoid())
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    yolorta = _alt(yollar["Yolorta"]) if not eksik and yollar.get("Yolorta") is not None else None
    sinir_geom, yol_uzunlugu_m, uyarilar = prepare_boundary_and_roads(
        layer.crs(), project.transformContext(), da,
        sinir_layer=None if isinstance(sinir, QgsGeometry) else sinir, yol_layer=yolorta)
    if isinstance(sinir, QgsGeometry) and not sinir.isEmpty():
        sinir_geom = sinir
    oran, _tipsiz = ic_yol_orani(yolorta)
    kayitlar, _t = GeometryCleanerEngine.clean_layer(layer)
    items, ozet = NipCalculatorEngine.calculate(
        kayitlar, layer.fields(), sutun, None, da, sinir_geom=sinir_geom, sinir_modu="clip",
        yol_uzunlugu_m=yol_uzunlugu_m, rules_config={}, analysis_mode="NIP", yol_alani_m2=0.0, yol_kirilim_m2={},
        ic_yol_orani=oran, katman_turu=layer.customProperty(MPYY_TYPE_PROPERTY),
        asgari_taninan_pay=None)  # boş alan gibi tanınmayan adalar çoğunlukta olabilir (fiziki mevcut durum)
    return items, ozet, list(uyarilar) + [str(u) for u in ozet.get("uyarilar", [])]


def senaryo_olustur(kimlik, ad, layer, sutun, sinir_layer, nufus, project=None, grup_nufusu=None,
                    sinir_adi=None):
    """Panelden: katmanı okuyup Senaryo üretir. Dönüş: (Senaryo, uyarılar).

    ``sinir_layer``: poligon katmanı, katmanın koordinat sisteminde bir QgsGeometry (ör. plan onama sınırı;
    künyedeki adı ``sinir_adi``) ya da None (katmanın bütünü).

    ``grup_nufusu``: Ek-2 nüfus grubunu seçen ilçe projeksiyon nüfusu (karar K4; üç senaryo aynı grubu
    kullanır). Verilmezse grup senaryonun nüfusundan seçilir."""
    turler = {}
    alanlar, sinir_alani, uyarilar = senaryo_alanlari(layer, sutun, sinir_layer, project, turler=turler)
    if sinir_adi is None:
        sinir_adi = (f"{layer.name()} (bütün katman)" if sinir_layer is None
                     else "Plan onama sınırı" if isinstance(sinir_layer, QgsGeometry) else sinir_layer.name())
    return Senaryo(kimlik, ad, int(nufus), alanlar, sinir_adi, sinir_alani,
                   grup_nufusu=int(grup_nufusu) if grup_nufusu else None, turler=turler), uyarilar

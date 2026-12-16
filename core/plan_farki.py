# -*- coding: utf-8 -*-
"""Meri plan ile revizyon planının farkı: kullanım geçişleri ve değişen alanlar.

İki planın kullanım poligonları çakıştırılır; her ortak parçada meri kullanım -> revizyon kullanımı
geçişi alanıyla sayılır. Kullanımı değişen parçalar ayrı bir bellek katmanına yazılır (plan değişikliği
gerekçe tablosu ve haritası için). Sınır verilirse yalnız sınırın içi. Alanlar elipsoit üzerinde.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BOS = "(kullanımı yok)"


@dataclass
class Fark:
    gecis: dict = field(default_factory=dict)  # (meri, revizyon) -> m²
    meri: dict = field(default_factory=dict)  # kullanım -> m²
    revizyon: dict = field(default_factory=dict)
    degisen: list = field(default_factory=list)  # (geometri, meri, revizyon, m²)

    @property
    def degisen_m2(self):
        return sum(a for (m, r), a in self.gecis.items() if m != r)

    @property
    def toplam_m2(self):
        return sum(self.gecis.values())

    def kullanim_farki(self) -> list:
        """[(kullanım, meri m², revizyon m², fark m²)] fark büyüklüğüne göre."""
        adlar = set(self.meri) | set(self.revizyon)
        out = [(a, self.meri.get(a, 0.0), self.revizyon.get(a, 0.0), self.revizyon.get(a, 0.0) - self.meri.get(a, 0.0))
               for a in adlar]
        return sorted(out, key=lambda t: -abs(t[3]))


def _poligon(g):
    """Kesişimin yalnız poligon parçaları (köşede ya da kenarda değen nokta ve çizgiler atılır)."""
    from .mpyy_road import _polygonal
    return _polygonal(g) if g is not None and not g.isEmpty() else None


def _ad(v) -> str:
    if v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL"):
        return BOS
    return str(v).strip()


def plan_farki(meri, meri_sutun: str, revizyon, rev_sutun: str, sinir_katmani=None, project=None,
               en_az_m2: float = 1.0) -> Fark:
    """İki kullanım katmanının farkı. Katmanlar farklı KRS'de olabilir (revizyonunkine dönüştürülür).

    ``sinir_katmani``: poligon katmanı ya da revizyonun KRS'inde ``QgsGeometry`` (plan onama sınırı); None: kesilmez."""
    from qgis.core import (QgsCoordinateTransform, QgsDistanceArea, QgsFeatureRequest, QgsGeometry, QgsProject,
                           QgsSpatialIndex)
    project = project or QgsProject.instance()
    krs = revizyon.crs()
    da = QgsDistanceArea()
    da.setSourceCrs(krs, project.transformContext())
    da.setEllipsoid(project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80")

    def oku(katman, sutun):
        i = katman.fields().indexOf(sutun)
        if i < 0:
            raise ValueError(f"{katman.name()} katmanında '{sutun}' sütunu yok.")
        don = QgsCoordinateTransform(katman.crs(), krs, project) if katman.crs() != krs else None
        from .statu import statu_mu
        ti = katman.fields().indexOf("mpyy_tur")
        out = []
        for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes([i] + ([ti] if ti >= 0 else []))):
            if not f.hasGeometry():
                continue
            tur = f.attribute(ti) if ti >= 0 else None
            if statu_mu(f.attribute(i), None if _ad(tur) == BOS else tur):  # statü arazi kullanımı değil
                continue
            g = QgsGeometry(f.geometry()).makeValid()
            if don is not None:
                g.transform(don)
            out.append((g, _ad(f.attribute(i))))
        return out

    sinir = None
    if isinstance(sinir_katmani, QgsGeometry):  # plan onama sınırı geometrisi (revizyonun KRS'inde)
        sinir = QgsGeometry(sinir_katmani).makeValid() if not sinir_katmani.isEmpty() else None
    elif sinir_katmani is not None:
        don = QgsCoordinateTransform(sinir_katmani.crs(), krs, project)
        parcalar = []
        for f in sinir_katmani.getFeatures():
            if f.hasGeometry():
                g = QgsGeometry(f.geometry())
                g.transform(don)
                parcalar.append(g.makeValid())
        sinir = QgsGeometry.unaryUnion(parcalar) if parcalar else None
    m_list, r_list = oku(meri, meri_sutun), oku(revizyon, rev_sutun)
    if sinir is not None:
        m_list = [(g.intersection(sinir), a) for g, a in m_list if g.intersects(sinir)]
        r_list = [(g.intersection(sinir), a) for g, a in r_list if g.intersects(sinir)]
    fark = Fark()
    for g, a in m_list:
        fark.meri[a] = fark.meri.get(a, 0.0) + da.measureArea(g)
    for g, a in r_list:
        fark.revizyon[a] = fark.revizyon.get(a, 0.0) + da.measureArea(g)
    dizin = QgsSpatialIndex()
    from qgis.core import QgsFeature
    for i, (g, _a) in enumerate(m_list):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    for rg, ra in r_list:
        kalan = QgsGeometry(rg)
        for i in dizin.intersects(rg.boundingBox()):
            mg, ma = m_list[i]
            if not mg.intersects(rg):
                continue
            kalan = kalan.difference(mg)
            ortak = _poligon(mg.intersection(rg))
            if ortak is None:
                continue
            alan = da.measureArea(ortak)
            if alan < en_az_m2:
                continue
            fark.gecis[(ma, ra)] = fark.gecis.get((ma, ra), 0.0) + alan
            if ma != ra:
                fark.degisen.append((ortak, ma, ra, alan))
        # Meride kullanımı olmayan yere gelen revizyon kullanımı
        kalan = _poligon(kalan)
        if kalan is not None:
            alan = da.measureArea(kalan)
            if alan >= en_az_m2:
                fark.gecis[(BOS, ra)] = fark.gecis.get((BOS, ra), 0.0) + alan
                if ra != BOS:
                    fark.degisen.append((kalan, BOS, ra, alan))
    # Revizyonda kullanımı kalmayan meri alanları
    if r_list:
        r_birlesik = QgsGeometry.unaryUnion([g for g, _a in r_list])
        for mg, ma in m_list:
            kalan = _poligon(mg.difference(r_birlesik) if mg.intersects(r_birlesik) else mg)
            alan = da.measureArea(kalan) if kalan is not None else 0.0
            if alan >= en_az_m2:
                fark.gecis[(ma, BOS)] = fark.gecis.get((ma, BOS), 0.0) + alan
                if ma != BOS:
                    fark.degisen.append((kalan, ma, BOS, alan))
    return fark


def fark_katmani(fark: Fark, krs, ad: str = "Plan değişiklikleri (meri → revizyon)"):
    """Değişen parçaların bellek katmanı (meri, revizyon, alan_m2, gecis), geçişe göre kategorili."""
    from qgis.core import (QgsCategorizedSymbolRenderer, QgsFeature, QgsFillSymbol, QgsRendererCategory,
                           QgsVectorLayer)
    katman = QgsVectorLayer("MultiPolygon?field=meri:string(254)&field=revizyon:string(254)&field=alan_m2:double"
                            "&field=gecis:string(512)", ad, "memory")
    katman.setCrs(krs)
    nesneler = []
    for g, m, r, a in fark.degisen:
        f = QgsFeature(katman.fields())
        g2 = g.makeValid()
        g2.convertToMultiType()
        f.setGeometry(g2)
        f.setAttributes([m, r, round(a, 2), f"{m} → {r}"])
        nesneler.append(f)
    if not katman.dataProvider().addFeatures(nesneler):
        raise ValueError("Değişiklik katmanı yazılamadı.")
    katman.updateExtents()
    renkler = ["#dc2626", "#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#be185d", "#4d7c0f"]
    kategoriler = []
    for i, gecis in enumerate(sorted({f["gecis"] for f in katman.getFeatures()})):
        s = QgsFillSymbol.createSimple({"color": renkler[i % len(renkler)] + "88", "outline_color": "#111827",
                                        "outline_width": "0.3"})
        kategoriler.append(QgsRendererCategory(gecis, s, gecis))
    katman.setRenderer(QgsCategorizedSymbolRenderer("gecis", kategoriler))
    return katman


def excel_yaz(yol: str, fark: Fark) -> str:
    """Geçiş matrisi ve kullanım farkı tablosu (Excel; openpyxl yoksa CSV)."""
    meri_adlari = sorted({m for m, _r in fark.gecis})
    rev_adlari = sorted({r for _m, r in fark.gecis})
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        yol = (yol[:-5] if yol.lower().endswith(".xlsx") else yol) + ".csv"
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Kullanım", "Meri (ha)", "Revizyon (ha)", "Fark (ha)"])
            for a, m, r, d in fark.kullanim_farki():
                w.writerow([a, round(m / 1e4, 3), round(r / 1e4, 3), round(d / 1e4, 3)])
        return yol
    wb = Workbook()
    kalin = Font(bold=True)
    ws = wb.active
    ws.title = "Kullanım farkı"
    ws.append(["Kullanım", "Meri (ha)", "Revizyon (ha)", "Fark (ha)"])
    for a, m, r, d in fark.kullanim_farki():
        ws.append([a, round(m / 1e4, 3), round(r / 1e4, 3), round(d / 1e4, 3)])
    ws2 = wb.create_sheet("Geçiş matrisi (ha)")
    ws2.append(["Meri \\ Revizyon"] + rev_adlari)
    for m in meri_adlari:
        ws2.append([m] + [round(fark.gecis.get((m, r), 0.0) / 1e4, 3) or None for r in rev_adlari])
    ws3 = wb.create_sheet("Değişen alanlar")
    ws3.append(["Meri kullanım", "Revizyon kullanımı", "Alan (m²)"])
    for _g, m, r, a in sorted(fark.degisen, key=lambda t: -t[3]):
        ws3.append([m, r, round(a, 1)])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 52
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol

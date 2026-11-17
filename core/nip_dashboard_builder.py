# -*- coding: utf-8 -*-
"""PLN3113 1/5000 NİP & DOP İnteraktif HTML Dashboard Builder.

Mekânsal Planlar Yapım Yönetmeliği (MPYY) Ek-2 standartları ve 3194 sayılı İmar Kanunu
Md. 18 (DOP) hesabını içeren, Plotly.js + Leaflet.js tabanlı interaktif analiz raporu üretir.

Raporun kendisi kullanıcının tarayıcısında plotly, Leaflet ve OpenStreetMap
karolarını herkese açık sunuculardan yükler (EXTERNAL_HOSTS). Katman ve alan
adları HTML'e kaçışlanarak (escape) yazılır.

PLN3113 - pln3113_nip
Geliştirici: Geophilo
"""
from __future__ import annotations

import contextlib
from datetime import datetime
import html
import json
import os
import tempfile

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProject
)
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices

from .arayuz import sayi as _sayi
from .arayuz import yuzde as _yuzde
from .nip_calculator import ONERILEN_SINIR_KIPI, SINIR_KIPLERI
from .tire_constants import norm_tr

PLOTLY_URL = "https://cdn.plot.ly/plotly-2.27.0.min.js"
LEAFLET_JS_URL = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
LEAFLET_CSS_URL = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
OSM_TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"

# Hosts the saved report loads from in the user's browser (said so in the dock).
EXTERNAL_HOSTS = ("cdn.plot.ly", "unpkg.com", "tile.openstreetmap.org")


def _escape_strings(value):
    """Return ``value`` with every string HTML-escaped (dicts and lists walked).

    The report inserts names with innerHTML and as Plotly labels; a layer or
    field value such as ``<img onerror=...>`` must arrive as text.
    """
    if isinstance(value, str):
        return html.escape(value, quote=True)
    if isinstance(value, dict):
        return {k: _escape_strings(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_escape_strings(v) for v in value]
    return value


def build_nip_dashboard_html(summary: dict, parsed_items: list[dict],
                             sinir_geom: QgsGeometry = None,
                             crs: QgsCoordinateReferenceSystem = None,
                             ideal_dop: float = 45.0) -> str:
    """Tüm NİP ve DOP analiz verilerini interaktif HTML dashboard şablonuna dönüştürür."""
    if crs is None or not crs.isValid():
        crs = QgsCoordinateReferenceSystem("EPSG:5253")

    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    xform = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())

    def to_geojson(geom: QgsGeometry):
        if geom is None or geom.isEmpty():
            return None
        g = QgsGeometry(geom)
        with contextlib.suppress(Exception):
            g.transform(xform)
        try:
            return json.loads(g.asJson())
        except Exception:
            return None

    # 1. GeoJSON Özellikleri (Plan Fonksiyon Adaları)
    ada_features = []
    # Renk tek sınıflamanın sonucundan: konut kademesi, Ek-2 donatı grubu (kod adlarıyla), DOP dışı
    category_colors = {
        "KONUT": "#fbbf24",
        "TICARET": "#ef4444",
        "SANAYI": "#a855f7",
        "TURIZM": "#f97316",
        "EGITIM": "#3b82f6",
        "SAGLIK": "#ec4899",
        "YESIL_ALAN": "#22c55e",
        "IBADET": "#14b8a6",
        "SOSYAL_KULTUREL": "#6366f1",
        "TEKNIK_ALTYAPI": "#64748b",
        "DOP_DISI": "#84cc16",
        "DIGER": "#94a3b8"
    }

    def kategori(item):
        if item.get("is_konut"):
            return "KONUT"
        if item.get("donati_kategori"):
            return item["donati_kategori"]
        fonk_u = norm_tr(item.get("fonk_raw", ""))
        if item.get("is_mixed") or "TICARET" in fonk_u:
            return "TICARET"
        if "SANAYI" in fonk_u:
            return "SANAYI"
        if "TURIZM" in fonk_u:
            return "TURIZM"
        if item.get("dop_durumu") == "DOP DIŞI":
            return "DOP_DISI"
        return "DIGER"

    for item in parsed_items:
        geom = item.get("geom")
        gj = to_geojson(geom)
        if gj is None:
            continue

        cat = kategori(item)
        feat = item.get("feat")
        fid = item.get("fid", feat.id() if feat is not None else None)

        ada_features.append({
            "type": "Feature",
            "properties": {
                "fid": fid,
                "fonksiyon": item.get("fonk_raw", "-"),
                "kategori": cat,
                "alan_m2": round(item.get("alan_m2", 0.0), 1),
                "alan_ha": round(item.get("alan_ha", 0.0), 3),
                "dop_durumu": item.get("dop_durumu", "-"),
                "dop_turu": item.get("dop_turu", "-"),
                "alt_nufus": item.get("alt_nufus", 0),
                "ust_nufus": item.get("ust_nufus", 0),
                "color": category_colors.get(cat, category_colors["DIGER"])
            },
            "geometry": gj
        })

    plan_sinir_gj = to_geojson(sinir_geom)

    # 2. Metrikler ve Veri Paketi
    dop = summary.get("dop_ozet", {})
    ek2 = summary.get("ek2_rapor", [])
    fonk_list = summary.get("fonksiyon_dagilim", [])

    # Açık ve yeşil alan yeterliliği (karar K2): Ek-2 açık-yeşil standardının (10 m²/kişi, Açıklama 9)
    # planın üst nüfusuna göre karşılanma oranı; Ek-2 tablosuyla aynı alan ve ihtiyaç.
    yesil = next((r for r in ek2 if r.get("kategori_id") == "YESIL_ALAN"), None)
    yesil_alan_m2 = float((yesil or {}).get("toplam_m2") or 0.0)
    yesil_gerekli_m2 = float((yesil or {}).get("gerekli_ust") or 0.0)
    acik_yesil_yeterlilik = (round(yesil_alan_m2 / yesil_gerekli_m2 * 100.0, 1)
                             if yesil_gerekli_m2 > 0 else None)

    # En Büyük 12 Fonksiyon
    sorted_fonk = sorted(fonk_list, key=lambda x: -x.get("alan_m2", 0.0))[:12]

    # Ek-2 Karşılaştırmalı Grafikler Verisi
    ek2_kategoriler = []
    ek2_planlanan = []
    ek2_standart = []
    ek2_fark = []
    ek2_durum = []
    ek2_hedef = []
    ek2_durum_hedef = []

    for r in ek2:
        ek2_kategoriler.append(r["kategori_adi"])
        ek2_planlanan.append(round(r.get("kb_ust", 0.0), 2))
        ek2_standart.append(round(r.get("standart_m2", 0.0), 2))
        ek2_fark.append(round(r.get("fark_ust", 0.0), 1))
        ek2_durum.append(r.get("durum_ust", "YETERLİ"))
        ek2_hedef.append(None if r.get("kb_proj") is None else round(r["kb_proj"], 2))
        ek2_durum_hedef.append(r.get("durum_proj") or "-")

    # Değerlendirme metinleri: yalnız hesaplanan değerler ve dayanağı olan eşikler (DOP %45 tavanı,
    # Ek-2 standartları); dayanağı olmayan "ideal aralık" ya da tavsiye yazılmaz.
    oneri_metinleri = []
    dop_pct = dop.get("dop_orani", 0.0)
    tahmini = bool(dop.get("tahmini"))
    if dop.get("sinir_asimi"):
        oneri_metinleri.append(
            f"<b>DOP oranı güvenilir değil:</b> adaların toplamı plan onama sınırından büyük (sınırı aşan adalar "
            f"tamamıyla sayıldı ya da adalar çakışıyor). Hesaplanan oran ({_yuzde(dop_pct)}) için yasal "
            f"değerlendirme yapılmadı; analizi '{SINIR_KIPLERI[ONERILEN_SINIR_KIPI]}' kipiyle yeniden çalıştırın."
        )
    elif tahmini:
        # Plan onama sınırı yok: yol alanı tahmin edildi, yasal değerlendirme yapılmaz.
        oneri_metinleri.append(
            f"<b>Tahmini DOP — plan sınırı olmadan yasal değerlendirme yapılmaz:</b> Hesaplanan oran "
            f"({_yuzde(dop_pct)}) tahmini bir yol payına dayanır. Yasal sınır (%{ideal_dop:.0f}) karşılaştırması için "
            f"plan onama sınırı katmanını seçip analizi yeniden çalıştırın."
        )
    elif dop_pct > ideal_dop:
        fazla_m2 = (dop_pct - ideal_dop) / 100.0 * dop.get("dop_esas_alan_m2", 1.0)
        oneri_metinleri.append(
            f"<b>DOP Oranı Aşımı:</b> Plan genelindeki kamu kesintisi oranı ({_yuzde(dop_pct)}), 3194 sayılı "
            f"Kanun 18. maddesindeki %{ideal_dop:.0f} tavanını aşıyor; aşan alan yaklaşık "
            f"<b>{_sayi(fazla_m2)} m²</b>."
        )
    else:
        oneri_metinleri.append(
            f"<b>Yasal DOP Uyumu:</b> Hesaplanan DOP oranı ({_yuzde(dop_pct)}), 3194 sayılı Kanun 18. "
            f"maddesindeki %{ideal_dop:.0f} tavanının altında."
        )

    if acik_yesil_yeterlilik is None:
        oneri_metinleri.append("<b>Açık ve yeşil alan:</b> planda konut nüfusu olmadığı için ihtiyaç "
                               "hesaplanmadı.")
    elif acik_yesil_yeterlilik < 100.0:
        oneri_metinleri.append(
            f"<b>Açık ve yeşil alan yeterliliği:</b> {_sayi(yesil_alan_m2)} m² açık ve yeşil alan, üst nüfusun "
            f"Ek-2 ihtiyacının ({_sayi(yesil_gerekli_m2)} m²) {_yuzde(acik_yesil_yeterlilik, 1)}'ini karşılıyor."
        )
    else:
        oneri_metinleri.append(
            f"<b>Açık ve yeşil alan yeterliliği:</b> {_sayi(yesil_alan_m2)} m² açık ve yeşil alan, üst nüfusun "
            f"Ek-2 ihtiyacını ({_sayi(yesil_gerekli_m2)} m²) karşılıyor."
        )

    yetersiz_donatilar = [html.escape(str(r["kategori_adi"])) for r in ek2 if r.get("durum_ust") == "YETERSİZ"]
    if yetersiz_donatilar:
        oneri_metinleri.append(
            f"<b>MPYY Ek-2 standart açığı:</b> Üst sınır nüfusa ({_sayi(summary.get('toplam_ust_nufus', 0))} kişi) "
            f"göre şu donatılarda Ek-2 kişi başı standardı karşılanmıyor:<br/>"
            f"• <b>{', '.join(yetersiz_donatilar)}</b>"
        )
    else:
        oneri_metinleri.append(
            "<b>MPYY Ek-2:</b> Üst sınır nüfusa göre Ek-2 tablosundaki bütün donatı grupları kişi başı "
            "standardı karşılıyor."
        )

    data_payload = {
        "summary": _escape_strings(summary),
        "dop": _escape_strings(dop),
        "acik_yesil_yeterlilik": acik_yesil_yeterlilik,
        "yesil_alan_m2": round(yesil_alan_m2, 1),
        "yesil_gerekli_m2": round(yesil_gerekli_m2, 1),
        "ideal_dop": ideal_dop,
        "dop_tahmini": bool(dop.get("tahmini")),
        "ek2_kategoriler": _escape_strings(ek2_kategoriler),
        "ek2_planlanan": ek2_planlanan,
        "ek2_standart": ek2_standart,
        "ek2_fark": ek2_fark,
        "ek2_durum": _escape_strings(ek2_durum),
        "ek2_hedef": ek2_hedef,
        "ek2_durum_hedef": _escape_strings(ek2_durum_hedef),
        "top_fonk_isim": _escape_strings([f.get("fonksiyon", "") for f in sorted_fonk]),
        "top_fonk_alan": [f.get("alan_m2", 0.0) for f in sorted_fonk],
        "top_fonk_yuzde": [f.get("tum_plan_yuzdesi", 0.0) for f in sorted_fonk],
        "oneri_html": "<br/><br/>".join(oneri_metinleri),
        "rapor_zamani": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        "ada_geojson": {"type": "FeatureCollection", "features": _escape_strings(ada_features)},
        "plan_sinir_geojson": {"type": "Feature", "geometry": plan_sinir_gj, "properties": {}} if plan_sinir_gj else None
    }

    data_json = json.dumps(data_payload, ensure_ascii=False).replace("</", "<\\/")
    return _RENDER_DASHBOARD_HTML(data_json, ideal_dop)


def open_nip_dashboard(summary: dict, parsed_items: list[dict],
                       sinir_geom: QgsGeometry = None,
                       crs: QgsCoordinateReferenceSystem = None,
                       ideal_dop: float = 45.0,
                       output_path: str = None) -> str:
    """Dashboard HTML dosyasını oluşturur ve varsayılan sistem tarayıcısında açar."""
    html_content = build_nip_dashboard_html(summary, parsed_items, sinir_geom, crs, ideal_dop)

    if not output_path:
        tmp_dir = tempfile.gettempdir()
        output_path = os.path.join(tmp_dir, f"pln3113_nip_dashboard_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    QDesktopServices.openUrl(QUrl.fromLocalFile(output_path))
    return output_path


def _RENDER_DASHBOARD_HTML(data_json: str, ideal_dop: float) -> str:
    return _HTML_TEMPLATE.replace('__PLOTLY_URL__', PLOTLY_URL) \
        .replace('__LEAFLET_JS_URL__', LEAFLET_JS_URL) \
        .replace('__LEAFLET_CSS_URL__', LEAFLET_CSS_URL) \
        .replace('__OSM_TILE_URL__', OSM_TILE_URL) \
        .replace('__IDEAL_DOP__', str(ideal_dop)) \
        .replace('"__DATA_JSON__"', data_json)


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PLN3113 1/5000 NİP & DOP Kentsel Analiz Dashboard</title>
<link rel="stylesheet" href="__LEAFLET_CSS_URL__"/>
<script src="__PLOTLY_URL__"></script>
<script src="__LEAFLET_JS_URL__"></script>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #f8fafc; color: #1e293b; line-height: 1.5; }
.header { background: linear-gradient(135deg, #0f766e 0%, #115e59 100%); color: #fff; padding: 22px 32px; box-shadow: 0 4px 12px rgba(15,118,110,0.15); }
.header h1 { font-size: 22px; font-weight: 700; margin-bottom: 4px; letter-spacing: -0.3px; display: flex; align-items: center; gap: 10px; }
.header .subtitle { opacity: 0.9; font-size: 13px; font-weight: 400; }
.container { padding: 20px; max-width: 1700px; margin: auto; }
.tab-bar { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 2px solid #e2e8f0; flex-wrap: wrap; }
.tab { padding: 10px 18px; background: #e2e8f0; border-radius: 8px 8px 0 0; cursor: pointer; font-size: 13.5px; color: #475569; font-weight: 600; transition: all .15s; }
.tab:hover { background: #cbd5e1; color: #0f766e; }
.tab.active { background: #fff; color: #0f766e; border: 2px solid #e2e8f0; border-bottom: 2px solid #fff; margin-bottom: -2px; }
.tab-content { display: none; }
.tab-content.active { display: block; animation: fadeIn .2s ease-in; }
@keyframes fadeIn { from { opacity: 0; transform: translateY(2px); } to { opacity: 1; transform: none; } }
.row { display: grid; gap: 16px; margin-bottom: 16px; }
.row.cols-4 { grid-template-columns: repeat(4, 1fr); }
.row.cols-3 { grid-template-columns: repeat(3, 1fr); }
.row.cols-2 { grid-template-columns: 1fr 1fr; }
@media(max-width: 1024px) { .row.cols-4, .row.cols-3, .row.cols-2 { grid-template-columns: 1fr!important; } }
.card { background: #fff; border-radius: 10px; padding: 16px 20px; box-shadow: 0 1px 4px rgba(0,0,0,0.05); border: 1px solid #e2e8f0; }
.card h3 { font-size: 13px; color: #64748b; margin-bottom: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid #f1f5f9; padding-bottom: 6px; }
.kpi { display: flex; flex-direction: column; justify-content: center; }
.kpi .val { font-size: 28px; font-weight: 800; color: #0f766e; line-height: 1.1; }
.kpi .lbl { font-size: 11.5px; color: #64748b; text-transform: uppercase; font-weight: 600; margin-top: 4px; }
.kpi .sub { font-size: 12px; color: #475569; margin-top: 6px; }
.status-pill { display: inline-block; padding: 4px 12px; border-radius: 12px; font-size: 12px; font-weight: 700; }
.status-pill.success { background: #dcfce7; color: #15803d; }
.status-pill.warning { background: #fef3c7; color: #b45309; }
.status-pill.danger { background: #fee2e2; color: #b91c1c; }
.status-pill.neutral { background: #e2e8f0; color: #334155; }
#map { height: 560px; border-radius: 8px; border: 1px solid #cbd5e1; }
.tbl { width: 100%; border-collapse: collapse; font-size: 13px; }
.tbl th { background: #f8fafc; color: #475569; padding: 10px 12px; text-align: left; font-weight: 700; border-bottom: 2px solid #e2e8f0; }
.tbl td { padding: 9px 12px; border-bottom: 1px solid #f1f5f9; }
.tbl tr:hover { background: #f1f5f9; }
.tbl td.num { text-align: right; font-variant-numeric: tabular-nums; }
.oneri-box { background: #fffbeb; border-left: 5px solid #f59e0b; padding: 16px 20px; border-radius: 6px; font-size: 14px; line-height: 1.7; color: #78350f; }
.legal-box { background: #f0fdf4; border-left: 5px solid #10b981; padding: 16px 20px; border-radius: 6px; font-size: 13.5px; line-height: 1.7; margin-bottom: 14px; }
.footer { text-align: center; color: #94a3b8; padding: 20px; font-size: 12px; border-top: 1px solid #e2e8f0; margin-top: 30px; }
</style>
</head>
<body>

<div class="header">
  <h1>🏛️ PLN3113 1/5000 NİP & DOP Analiz Dashboard</h1>
  <div class="subtitle">3194 sayılı İmar Kanunu Md. 18 (DOP) · MPYY Ek-2 Kentsel Donatı Standartları · Rapor Tarihi: <span id="lbl_tarih"></span></div>
</div>

<div class="container">
  <div class="tab-bar">
    <div class="tab active" data-tab="genel">📊 1. Genel & DOP Analizi</div>
    <div class="tab" data-tab="ek2">🏫 2. MPYY Ek-2 Donatı Yeterliliği</div>
    <div class="tab" data-tab="harita">🗺️ 3. Mekânsal Plan Haritası</div>
    <div class="tab" data-tab="fonk">🏷️ 4. Fonksiyon Dağılımı</div>
    <div class="tab" data-tab="oneri">5. Değerlendirme</div>
    <div class="tab" data-tab="kilavuz">📖 6. Yasal Metodoloji & Formüller</div>
  </div>

  <!-- SEKME 1: GENEL & DOP ANALİZİ -->
  <div class="tab-content active" data-tab="genel">
    <div class="row cols-4">
      <div class="card kpi">
        <div class="val" id="kpi_plan_alan">-</div>
        <div class="lbl">Plan Onama Alanı</div>
        <div class="sub" id="kpi_ada_sayisi">-</div>
      </div>
      <div class="card kpi">
        <div class="val" id="kpi_nufus">-</div>
        <div class="lbl">Plan Nüfusu (Alt - Üst)</div>
        <div class="sub" id="kpi_yogunluk">-</div>
      </div>
      <div class="card kpi">
        <div class="val" id="kpi_etkin_alan">-</div>
        <div class="lbl">DOP Esas Alan (Etkin)</div>
        <div class="sub" id="kpi_haric_alan">-</div>
      </div>
      <div class="card kpi">
        <div class="val" id="kpi_dop_orani">-</div>
        <div class="lbl">Hesaplanan DOP Oranı</div>
        <div class="sub"><span class="status-pill" id="pill_dop_durum">-</span></div>
      </div>
    </div>

    <div class="row cols-2">
      <div class="card">
        <h3>1. 3194 Sayılı Kanun Md. 18 — DOP Oranı Göstergesi (Yasal Eşik %__IDEAL_DOP__)</h3>
        <div id="chart_dop_gauge" style="height:320px;"></div>
      </div>
      <div class="card">
        <h3>2. Global 1/5000 NİP Alan Bileşimi</h3>
        <div id="chart_alan_donut" style="height:320px;"></div>
      </div>
    </div>

    <div class="row cols-2">
      <div class="card">
        <h3>3. Açık ve Yeşil Alan Yeterliliği (Ek-2, 10 m²/kişi, üst nüfusa göre)</h3>
        <div id="chart_yesil_gauge" style="height:300px;"></div>
      </div>
      <div class="card">
        <h3>4. m² / Kişi Dağılımı (Plan Bütünü)</h3>
        <div id="chart_m2_kisi_bar" style="height:300px;"></div>
      </div>
    </div>
  </div>

  <!-- SEKME 2: MPYY EK-2 DONATI YETERLİLİĞİ -->
  <div class="tab-content" data-tab="ek2">
    <div class="row cols-2">
      <div class="card">
        <h3>5. MPYY Ek-2: Planlanan vs. Yasal Asgari Donatı Karşılaştırması (m² / Kişi)</h3>
        <div id="chart_ek2_bar" style="height:360px;"></div>
      </div>
      <div class="card">
        <h3>6. Donatı Fazlası / Açığı (m² Alan Bazında)</h3>
        <div id="chart_ek2_fark" style="height:360px;"></div>
      </div>
    </div>
    <div class="card">
      <h3>MPYY Ek-2 Kentsel Donatı Standartları Detay Tablosu</h3>
      <div style="overflow-x:auto;">
        <table class="tbl" id="tbl_ek2"></table>
      </div>
    </div>
  </div>

  <!-- SEKME 3: MEKÂNSAL PLAN HARİTASI -->
  <div class="tab-content" data-tab="harita">
    <div class="card">
      <h3>🗺️ İnteraktif 1/5000 NİP Mekânsal Plan Haritası (Ada ve Donatı Sınırları)</h3>
      <div id="map"></div>
    </div>
  </div>

  <!-- SEKME 4: FONKSİYON DAĞILIMI -->
  <div class="tab-content" data-tab="fonk">
    <div class="card">
      <h3>7. En Büyük 12 NİP Fonksiyonunun Alan Büyüklüğü (m²)</h3>
      <div id="chart_top_fonk" style="height:440px;"></div>
    </div>
    <div class="card" style="margin-top:16px;">
      <h3>Tüm NİP Fonksiyonları Detay Tablosu</h3>
      <div style="overflow-x:auto;">
        <table class="tbl" id="tbl_fonksiyonlar"></table>
      </div>
    </div>
  </div>

  <!-- SEKME 5: DEĞERLENDİRME -->
  <div class="tab-content" data-tab="oneri">
    <div class="card">
      <h3>NİP & DOP değerlendirmesi (hesaplanan değerler, DOP tavanı ve Ek-2 standartları)</h3>
      <div class="oneri-box" id="box_oneri"></div>
    </div>
  </div>

  <!-- SEKME 6: YASAL METODOLOJİ & FORMÜLLER -->
  <div class="tab-content" data-tab="kilavuz">
    <div class="card">
      <h3>3194 Sayılı İmar Kanunu Madde 18 — Düzenleme Ortaklık Payı (DOP) Formülü</h3>
      <div class="legal-box">
        <b>DOP Esas Alan (Etkin Alan)</b> = Toplam Plan Alanı − Harice ayrılan kullanımlar (orman, mera, tarım,
        su yüzeyi, askeri alan, mezarlık, kumsal-plaj, makilik ve arazi kullanımı devam ettirilerek korunacak
        alanlar). Sit, koruma ve müdahale sınırları gibi statüler kullanım değildir: hesaba girmez, altındaki
        adalar kendi kullanımlarıyla sayılır.<br/>
        <b>Toplam Kesinti (Kamu Payı)</b> = Kamu Donatı Alanları + Yol Terk Alanları<br/>
        <b>DOP Oranı (%)</b> = (Toplam Kesinti / DOP Esas Alan) × 100<br/>
        <br/>
        <b>Yasal Eşik:</b> 7181 sayılı Kanun ile 3194 sayılı İmar Kanunu 18. maddesinde yapılan değişiklik uyarınca azami DOP oranı <b>%45.0</b>'dir.
      </div>
      <h3>MPYY Ek-2 — Açık ve Yeşil Alan Standardı</h3>
      <div class="legal-box">
        İlçe planlamasında açık ve yeşil alan standardı <b>10 m²/kişi</b>dir (çocuk bahçesi, oyun alanı, park, meydan,
        semt spor alanı, botanik parkı, mesire yeri, rekreasyon; Ek-2 Açıklama 9). Gösterge, mevcut açık ve yeşil
        alanın planın üst nüfusuna göre gerekli alana oranıdır. Açıklama 9'a göre bu standart içinde kamuya ait ve
        DOP'a tabi alanların payı %75'in altına düşürülemez; bu pay analiz uyarılarında denetlenir.
      </div>
      <h3>Bu Raporda Kullanılan Ek-2 Kişi Başı Asgari Donatı Değerleri</h3>
      <div class="legal-box" id="box_ek2_standart"></div>
    </div>
  </div>

  <div class="footer">
    PLN3113 Şehir Planlama Projesi III<br/>
    Hazırlayan: Geophilo | PlanX QGIS Eklenti Ekosistemi
  </div>
</div>

<script>
const DATA = "__DATA_JSON__";
const IDEAL_DOP = DATA.ideal_dop || 45.0;

function fmt(n) { return (n || 0).toLocaleString('tr-TR', { maximumFractionDigits: 1 }); }
function fmt2(n) { return (n || 0).toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

// Header & KPI
document.getElementById('lbl_tarih').innerText = DATA.rapor_zamani;
document.getElementById('kpi_plan_alan').innerText = fmt(DATA.dop.toplam_plan_alani_ha) + ' ha';
document.getElementById('kpi_ada_sayisi').innerText = fmt(DATA.dop.toplam_plan_alani_m2) + ' m² (' + (DATA.summary.sinir_filtre_ozet.islenen_ada_sayisi || DATA.ada_geojson.features.length) + ' ada)';
document.getElementById('kpi_nufus').innerText = fmt(DATA.summary.toplam_alt_nufus) + ' - ' + fmt(DATA.summary.toplam_ust_nufus);
// Ek-1e açıklama 1: brüt yoğunluk = nüfus / brüt yapı alanı (konut + yerel donatı + iç yol payı)
const brutHa = DATA.summary.toplam_brut_alani_ha || 0;
const brutYog = brutHa > 0 ? fmt(DATA.summary.toplam_ust_nufus / brutHa) : '-';
document.getElementById('kpi_yogunluk').innerText = 'Brüt yoğunluk (üst nüfus / brüt yapı alanı): ' + brutYog + ' kişi/ha';
document.getElementById('kpi_etkin_alan').innerText = fmt(DATA.dop.dop_esas_alan_m2) + ' m²';
document.getElementById('kpi_haric_alan').innerText = 'Hariç: ' + fmt(DATA.dop.dop_disi_alan_m2) + ' m²';
document.getElementById('kpi_dop_orani').innerText = '%' + fmt2(DATA.dop.dop_orani);

const pill = document.getElementById('pill_dop_durum');
if (DATA.dop.sinir_asimi) {
  pill.className = 'status-pill neutral';
  pill.innerText = 'Güvenilmez — adaların toplamı plan onama sınırından büyük';
} else if (DATA.dop_tahmini) {
  pill.className = 'status-pill neutral';
  pill.innerText = 'Tahmini DOP — plan sınırı olmadan yasal değerlendirme yapılmaz';
} else if (DATA.dop.dop_orani <= IDEAL_DOP) {
  pill.className = 'status-pill success';
  pill.innerText = 'YASAL SINIRDA (UYGUN)';
} else {
  pill.className = 'status-pill danger';
  pill.innerText = 'YASAL SINIRI AŞIYOR (+%' + (DATA.dop.dop_orani - IDEAL_DOP).toFixed(2) + ')';
}

document.getElementById('box_oneri').innerHTML = DATA.oneri_html;
document.getElementById('box_ek2_standart').innerHTML = DATA.ek2_kategoriler.length
  ? DATA.ek2_kategoriler.map((k, i) => '• ' + k + ': ' + fmt2(DATA.ek2_standart[i]) + ' m²/kişi').join('<br/>')
  : 'Ek-2 karşılaştırması bu analizde üretilmedi.';

// Tab Değiştirme
document.querySelectorAll('.tab').forEach(t => {
  t.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(x => x.classList.remove('active'));
    t.classList.add('active');
    document.querySelector('.tab-content[data-tab="' + t.dataset.tab + '"]').classList.add('active');
    setTimeout(() => {
      window.dispatchEvent(new Event('resize'));
      if (window._map) window._map.invalidateSize();
    }, 100);
  });
});

const cfg = { displayModeBar: false, responsive: true };

// 1. DOP GAUGE (tahminde nötr: renkli bölge ve ok yok; %45 yalnızca referans çizgisi)
const dopGauge = DATA.dop_tahmini ? {
  type: 'indicator',
  mode: 'gauge+number',
  value: DATA.dop.dop_orani,
  title: { text: 'Tahmini DOP — yasal tavan (referans) %' + IDEAL_DOP, font: { size: 13 } },
  gauge: {
    axis: { range: [0, 80], tickwidth: 1, tickcolor: '#64748b' },
    bar: { color: '#64748b', thickness: 0.35 },
    steps: [],
    threshold: { line: { color: '#334155', width: 2 }, thickness: 0.85, value: IDEAL_DOP }
  },
  number: { suffix: '%', valueformat: '.2f' }
} : {
  type: 'indicator',
  mode: 'gauge+number+delta',
  value: DATA.dop.dop_orani,
  delta: { reference: IDEAL_DOP, increasing: { color: '#ef4444' }, decreasing: { color: '#10b981' } },
  gauge: {
    axis: { range: [0, 80], tickwidth: 1, tickcolor: '#64748b' },
    bar: { color: '#0f766e', thickness: 0.35 },
    steps: [
      { range: [0, IDEAL_DOP], color: '#dcfce7' },
      { range: [IDEAL_DOP, 80], color: '#fee2e2' }
    ],
    threshold: { line: { color: '#000', width: 3 }, thickness: 0.85, value: IDEAL_DOP }
  },
  number: { suffix: '%', valueformat: '.2f' }
};
Plotly.newPlot('chart_dop_gauge', [dopGauge], { margin: { t: 30, b: 10, l: 30, r: 30 } }, cfg);

// 2. ALAN DONUT
const donutLabels = ['Özel Mülkiyet (Tahsis)', 'Yol Terkleri', 'Kamu Donatıları'];
const donutValues = [DATA.dop.toplam_ozel_tahsis_m2, DATA.dop.hesaplanan_yol_m2, DATA.dop.kamu_poligonlar_m2];
const donutColors = ['#3b82f6', '#94a3b8', '#10b981'];

if (DATA.dop.dop_disi_alan_m2 > 0) {
  donutLabels.push('Hariç / Plan Dışı');
  donutValues.push(DATA.dop.dop_disi_alan_m2);
  donutColors.push('#f59e0b');
}

Plotly.newPlot('chart_alan_donut', [{
  type: 'pie',
  hole: 0.55,
  labels: donutLabels,
  values: donutValues,
  marker: { colors: donutColors },
  textinfo: 'label+percent',
  insidetextorientation: 'radial'
}], { margin: { t: 20, b: 20, l: 20, r: 20 }, legend: { orientation: 'h', y: -0.1 } }, cfg);

// 3. AÇIK VE YEŞİL ALAN YETERLİLİĞİ (Ek-2): %100 standart karşılanıyor
Plotly.newPlot('chart_yesil_gauge', [{
  type: 'indicator',
  mode: 'gauge+number',
  value: DATA.acik_yesil_yeterlilik === null ? 0 : Math.min(100, DATA.acik_yesil_yeterlilik),
  gauge: {
    axis: { range: [0, 100], tickcolor: '#64748b' },
    bar: { color: '#16a34a', thickness: 0.35 },
    steps: [
      { range: [0, 100], color: '#fef3c7' }
    ],
    threshold: { line: { color: '#000', width: 3 }, thickness: 0.85, value: 100.0 }
  },
  number: { suffix: '%', valueformat: '.0f' }
}], { margin: { t: 25, b: 10, l: 30, r: 30 } }, cfg);

// 4. m² / KİŞİ BAR
const ustNufus = Math.max(1, DATA.summary.toplam_ust_nufus);
const m2_kamu = DATA.dop.kamu_poligonlar_m2 / ustNufus;
const m2_yol = DATA.dop.hesaplanan_yol_m2 / ustNufus;
const m2_ozel = DATA.dop.toplam_ozel_tahsis_m2 / ustNufus;
const m2_etkin = DATA.dop.dop_esas_alan_m2 / ustNufus;

Plotly.newPlot('chart_m2_kisi_bar', [{
  type: 'bar',
  orientation: 'h',
  y: ['Kamu Donatısı', 'Yol Terki', 'Özel Alan', 'Etkin Alan'],
  x: [m2_kamu, m2_yol, m2_ozel, m2_etkin],
  marker: { color: ['#10b981', '#94a3b8', '#3b82f6', '#0f766e'] },
  text: [m2_kamu.toFixed(2), m2_yol.toFixed(2), m2_ozel.toFixed(2), m2_etkin.toFixed(2)].map(v => v + ' m²/kişi'),
  textposition: 'outside'
}], { margin: { t: 10, b: 30, l: 120, r: 60 }, xaxis: { title: 'm² / Kişi (Üst Sınır Nüfusa Göre)' } }, cfg);

// 5. MPYY EK-2 BAR
Plotly.newPlot('chart_ek2_bar', [
  {
    type: 'bar',
    name: 'Planlanan (m²/kişi)',
    x: DATA.ek2_kategoriler,
    y: DATA.ek2_planlanan,
    marker: { color: '#0f766e' },
    text: DATA.ek2_planlanan.map(v => v.toFixed(2)),
    textposition: 'auto'
  },
  {
    type: 'bar',
    name: 'Yasal Asgari Standart (m²/kişi)',
    x: DATA.ek2_kategoriler,
    y: DATA.ek2_standart,
    marker: { color: '#f59e0b' },
    text: DATA.ek2_standart.map(v => v.toFixed(2)),
    textposition: 'auto'
  }
], { barmode: 'group', margin: { t: 20, b: 60, l: 40, r: 20 }, legend: { orientation: 'h', y: -0.2 } }, cfg);

// 6. MPYY EK-2 FARK BAR
Plotly.newPlot('chart_ek2_fark', [{
  type: 'bar',
  x: DATA.ek2_kategoriler,
  y: DATA.ek2_fark,
  marker: { color: DATA.ek2_fark.map(v => v >= 0 ? '#10b981' : '#ef4444') },
  text: DATA.ek2_fark.map(v => (v >= 0 ? '+' : '') + fmt(v) + ' m²'),
  textposition: 'outside'
}], { margin: { t: 20, b: 60, l: 60, r: 20 }, yaxis: { title: 'Fark (Planlanan - Gerekli m²)' } }, cfg);

// Tablo: Ek-2
let ek2Html = '<thead><tr><th>Donatı Kategorisi</th><th>Planlanan Alan (m²)</th><th>Standart (m²/kişi)</th><th>Hedef Nüfusa Göre (m²/kişi)</th><th>Durum (hedef)</th><th>Üst Nüfusa Göre (m²/kişi)</th><th>Fark (üst, m²)</th><th>Durum (üst)</th></tr></thead><tbody>';
function pillSinifi(durum) { return durum === 'YETERLİ' ? 'success' : (durum === 'YETERSİZ' ? 'danger' : 'neutral'); }
for (let i = 0; i < DATA.ek2_kategoriler.length; i++) {
  ek2Html += '<tr>' +
    '<td><b>' + DATA.ek2_kategoriler[i] + '</b></td>' +
    '<td class="num">' + fmt(DATA.summary.ek2_rapor[i].toplam_m2) + '</td>' +
    '<td class="num">' + fmt2(DATA.ek2_standart[i]) + '</td>' +
    '<td class="num">' + (DATA.ek2_hedef[i] === null ? '-' : fmt2(DATA.ek2_hedef[i])) + '</td>' +
    '<td><span class="status-pill ' + pillSinifi(DATA.ek2_durum_hedef[i]) + '">' + DATA.ek2_durum_hedef[i] + '</span></td>' +
    '<td class="num"><b>' + fmt2(DATA.ek2_planlanan[i]) + '</b></td>' +
    '<td class="num" style="color:' + (DATA.ek2_fark[i] >= 0 ? '#15803d' : '#b91c1c') + ';font-weight:700;">' + (DATA.ek2_fark[i] >= 0 ? '+' : '') + fmt(DATA.ek2_fark[i]) + '</td>' +
    '<td><span class="status-pill ' + pillSinifi(DATA.ek2_durum[i]) + '">' + DATA.ek2_durum[i] + '</span></td>' +
    '</tr>';
}
ek2Html += '</tbody>';
document.getElementById('tbl_ek2').innerHTML = ek2Html;

// 7. EN BÜYÜK 12 FONKSİYON
Plotly.newPlot('chart_top_fonk', [{
  type: 'bar',
  orientation: 'h',
  y: DATA.top_fonk_isim.slice().reverse(),
  x: DATA.top_fonk_alan.slice().reverse(),
  marker: { color: '#0f766e' },
  text: DATA.top_fonk_alan.slice().reverse().map(v => fmt(v) + ' m²'),
  textposition: 'outside'
}], { margin: { t: 20, b: 40, l: 240, r: 60 }, xaxis: { title: 'Alan (m²)' } }, cfg);

// Tablo: Fonksiyonlar
let fonkHtml = '<thead><tr><th>Fonksiyon</th><th>DOP Durumu</th><th>DOP Türü</th><th>Adet</th><th>Alan (m²)</th><th>Plan Payı (%)</th><th>Kişi Başı (m²)</th></tr></thead><tbody>';
DATA.summary.fonksiyon_dagilim.forEach(f => {
  fonkHtml += '<tr>' +
    '<td><b>' + f.fonksiyon + '</b></td>' +
    '<td>' + f.dop_durumu + '</td>' +
    '<td>' + f.dop_turu + '</td>' +
    '<td class="num">' + f.adet + '</td>' +
    '<td class="num">' + fmt(f.alan_m2) + '</td>' +
    '<td class="num">%' + f.tum_plan_yuzdesi.toFixed(2) + '</td>' +
    '<td class="num">' + (f.kisi_basi_m2 || 0).toFixed(2) + '</td>' +
    '</tr>';
});
fonkHtml += '</tbody>';
document.getElementById('tbl_fonksiyonlar').innerHTML = fonkHtml;

// 8. LEAFLET HARİTASI
const map = L.map('map');
window._map = map;
L.tileLayer('__OSM_TILE_URL__', {
  attribution: '© OpenStreetMap katkıcıları',
  maxZoom: 19
}).addTo(map);

if (DATA.ada_geojson && DATA.ada_geojson.features.length > 0) {
  const adaLayer = L.geoJSON(DATA.ada_geojson, {
    style: f => ({
      color: f.properties.color || '#0f766e',
      weight: 1.5,
      fillColor: f.properties.color || '#0f766e',
      fillOpacity: 0.45
    }),
    onEachFeature: (f, layer) => {
      const p = f.properties;
      layer.bindTooltip('<b>' + p.fonksiyon + '</b><br/>' + fmt(p.alan_m2) + ' m²', { sticky: true });
      layer.bindPopup(
        '<div style="font-size:13px; min-width:180px;">' +
        '<b style="color:#0f766e; font-size:14px;">' + p.fonksiyon + '</b><hr style="margin:4px 0; border:none; border-top:1px solid #e2e8f0;"/>' +
        'Alan: <b>' + fmt(p.alan_m2) + ' m²</b> (' + p.alan_ha + ' ha)<br/>' +
        'DOP: <b>' + p.dop_durumu + '</b><br/>' +
        'Tür: ' + p.dop_turu + '<br/>' +
        'Nüfus (Alt-Üst): ' + p.alt_nufus + ' - ' + p.ust_nufus + ' kişi' +
        '</div>'
      );
    }
  }).addTo(map);

  if (DATA.plan_sinir_geojson) {
    L.geoJSON(DATA.plan_sinir_geojson, {
      style: { color: '#dc2626', weight: 3, dashArray: '6, 6', fillOpacity: 0 }
    }).addTo(map);
  }

  try { map.fitBounds(adaLayer.getBounds(), { padding: [20, 20] }); }
  catch (e) { map.setView([39.0, 35.0], 6); }
} else {
  map.setView([39.0, 35.0], 6);
}
</script>
</body>
</html>
"""

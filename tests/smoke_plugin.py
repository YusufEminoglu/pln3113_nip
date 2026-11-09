# -*- coding: utf-8 -*-
"""Lifecycle smoke test for pln3113_nip."""
from __future__ import annotations

import configparser
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtWidgets import QMainWindow, QToolBar
from qgis.core import QgsApplication
from qgis.gui import QgsMapCanvas

PACKAGE = "pln3113_nip"


def _ok(name: str, condition: bool, detail: str = "") -> bool:
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    return bool(condition)


class _MessageBar:
    def pushMessage(self, *args, **kwargs):
        return None

    pushInfo = pushWarning = pushCritical = pushSuccess = pushMessage


class _Iface(QObject):
    """The slice of QgisInterface a plugin touches during load and unload."""

    currentLayerChanged = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self._window = QMainWindow()
        self._canvas = QgsMapCanvas(self._window)
        self._window.setCentralWidget(self._canvas)
        self._message_bar = _MessageBar()
        self.menu_entries = []
        self.toolbar_icons = []
        self.docks = []

    def mainWindow(self):
        return self._window

    def mapCanvas(self):
        return self._canvas

    def messageBar(self):
        return self._message_bar

    def activeLayer(self):
        return None

    def layerTreeView(self):
        return None

    def addToolBar(self, toolbar):
        if isinstance(toolbar, str):
            bar = QToolBar(toolbar, self._window)
            self._window.addToolBar(bar)
            return bar
        self._window.addToolBar(toolbar)
        return toolbar

    def removeToolBar(self, toolbar):
        self._window.removeToolBar(toolbar)

    def addToolBarIcon(self, action):
        self.toolbar_icons.append(action)

    def removeToolBarIcon(self, action):
        if action in self.toolbar_icons:
            self.toolbar_icons.remove(action)

    def addPluginToMenu(self, menu, action):
        self.menu_entries.append((menu, action))

    def removePluginMenu(self, menu, action):
        self.menu_entries = [e for e in self.menu_entries if e[1] is not action]

    addPluginToVectorMenu = addPluginToMenu
    removePluginVectorMenu = removePluginMenu
    addPluginToRasterMenu = addPluginToMenu
    removePluginRasterMenu = removePluginMenu

    def addDockWidget(self, area, dock):
        self.docks.append(dock)
        self._window.addDockWidget(area, dock)

    def removeDockWidget(self, dock):
        if dock in self.docks:
            self.docks.remove(dock)
        self._window.removeDockWidget(dock)


def read_metadata():
    raw = (PLUGIN_DIR / "metadata.txt").read_text(encoding="utf-8-sig", errors="replace")
    if not re.search(r"^\s*\[general\]", raw, re.M):
        raw = "[general]\n" + raw
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(raw)
    return {k.lower(): v for k, v in parser["general"].items()}


def test_metadata():
    meta = read_metadata()
    required = ("name", "version", "qgisminimumversion", "description", "author", "email")
    missing = [f for f in required if not meta.get(f, "").strip()]
    semver = re.match(r"^\d+\.\d+\.\d+", meta.get("version", ""))
    return _ok(
        "metadata has the required fields and a semver version",
        not missing and bool(semver),
        f"missing={missing}" if missing else f"version={meta.get('version')}",
    )


def test_no_percent_in_metadata():
    raw = (PLUGIN_DIR / "metadata.txt").read_text(encoding="utf-8-sig", errors="replace")
    return _ok("metadata has no literal % (breaks Hub upload)", "%" not in raw)


def test_icon_exists():
    icon = read_metadata().get("icon", "").strip()
    if not icon:
        return _ok("declared icon exists", True, "no icon declared")
    return _ok("declared icon exists", (PLUGIN_DIR / icon).exists(), icon)


def test_rehber_pakette():
    """Yardım düğmeleri eklentiyle gelen rehberi açar (çevrimdışı da): dosya var, adres yerel."""
    from pln3113_nip.core.rehber import REHBER_DOSYASI, rehber_adresi
    metin = REHBER_DOSYASI.read_text(encoding="utf-8") if REHBER_DOSYASI.is_file() else ""
    url = rehber_adresi("teorik")
    return _ok("kullanım rehberi pakette, Yardım yerel kopyayı açar",
               'id="teorik"' in metin and "genişlik sembolü" in metin and url.isLocalFile()
               and url.fragment() == "teorik", url.toString()[:80])


def test_class_factory():
    module = __import__(PACKAGE)
    return _ok("package imports and exposes classFactory",
               hasattr(module, "classFactory"), PACKAGE)


def test_lifecycle(iface):
    module = __import__(PACKAGE)
    plugin = module.classFactory(iface)
    if plugin is None:
        return _ok("initGui / unload cycle", False, "classFactory returned None")

    toolbars_before = {tb.objectName() for tb in iface.mainWindow().findChildren(QToolBar)}
    plugin.initGui()
    app = QgsApplication.instance()
    app.processEvents()

    icon_valid = (
        plugin.action is not None
        and not plugin.action.icon().pixmap(16, 16).isNull()
    )

    plugin.unload()
    app.sendPostedEvents()
    app.processEvents()

    toolbars_after = {tb.objectName() for tb in iface.mainWindow().findChildren(QToolBar)}
    leaked = toolbars_after - toolbars_before
    return _ok(
        "initGui / unload leaves no toolbar, menu entry or dock behind (and icon is valid)",
        icon_valid and not leaked and not iface.menu_entries and not iface.toolbar_icons
        and not iface.docks,
        f"toolbars={sorted(leaked)} menu={len(iface.menu_entries)} "
        f"icons={len(iface.toolbar_icons)} docks={len(iface.docks)} icon_valid={icon_valid}",
    )


def test_dop_calculation_engine():
    from qgis.core import QgsFeature, QgsGeometry, QgsFields, QgsField, QgsRectangle
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine

    fields = QgsFields()
    fields.append(QgsField("fonk"))

    # 1. Konut poligonu (100x100 = 10,000 m2)
    f1 = QgsFeature(fields)
    f1.setGeometry(QgsGeometry.fromRect(QgsRectangle(0.0, 0.0, 100.0, 100.0)))
    f1.setAttribute("fonk", "Gelişme Konut Alanı (Orta)")

    # 2. Tarım poligonu (100x100 = 10,000 m2)
    f2 = QgsFeature(fields)
    f2.setGeometry(QgsGeometry.fromRect(QgsRectangle(200.0, 0.0, 300.0, 100.0)))
    f2.setAttribute("fonk", "Tarım Alanı")

    features = [f1, f2]

    # Varsayılan hesap: Konut -> DOP İçi (Özel), Tarım -> DOP Dışı (10,000 m2)
    items_def, summary_def = NipCalculatorEngine.calculate(
        features, fields, "fonk", projeksiyon_nufus=50000
    )
    dop_def = summary_def["dop_ozet"]
    ok_default = (
        dop_def["dop_disi_alan_m2"] == 10000.0
        and dop_def["toplam_ozel_tahsis_m2"] == 10000.0
    )

    # Özel DOP Kuralı ile hesap: Tarım -> DOP İçi yap, Konut -> nDOP (DOP Dışı) yap
    rules = {
        "dop": {
            "GELISME KONUT ALANI (ORTA)": {"include": False, "dop_durumu": "DOP DIŞI", "dop_turu": "DOP DIŞI (HARİÇ)"},
            "TARIM ALANI": {"include": True, "dop_durumu": "DOP İÇİ", "dop_turu": "DOP İÇİ - ÖZEL (TAHSİS)"}
        }
    }
    items_custom, summary_custom = NipCalculatorEngine.calculate(
        features, fields, "fonk", projeksiyon_nufus=50000, rules_config=rules
    )
    dop_custom = summary_custom["dop_ozet"]
    ok_custom = (
        items_custom[0]["dop_durumu"] == "DOP DIŞI"
        and items_custom[1]["dop_durumu"] == "DOP İÇİ"
        and dop_custom["dop_disi_alan_m2"] == 10000.0  # Konut harice ayrıldı
        and dop_custom["toplam_ozel_tahsis_m2"] == 10000.0  # Tarım özel tahsise girdi
    )

    return _ok("dop calculation engine applies default and user rules correctly", ok_default and ok_custom)


def test_boundary_filter_and_clipping():
    from qgis.core import QgsFeature, QgsGeometry, QgsFields, QgsField, QgsRectangle
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine

    fields = QgsFields()
    fields.append(QgsField("fonk"))

    # Sinir: (0, 0) - (100, 100) -> 10,000 m2
    sinir_geom = QgsGeometry.fromRect(QgsRectangle(0.0, 0.0, 100.0, 100.0))

    # 1. Tamamen icinde: (10, 10) - (40, 40) -> 900 m2
    f_in = QgsFeature(fields)
    f_in.setGeometry(QgsGeometry.fromRect(QgsRectangle(10.0, 10.0, 40.0, 40.0)))
    f_in.setAttribute("fonk", "Gelişme Konut Alanı (Orta)")

    # 2. Siniri kesen ada: (70, 0) - (110, 50) -> Toplam 2,000 m2, icte kalan (70..100 x 0..50) = 1,500 m2
    f_cross = QgsFeature(fields)
    f_cross.setGeometry(QgsGeometry.fromRect(QgsRectangle(70.0, 0.0, 110.0, 50.0)))
    f_cross.setAttribute("fonk", "Ticaret Alanı")

    # 3. Tamamen disarida kalan ada: (200, 200) - (250, 250) -> 2,500 m2
    f_out = QgsFeature(fields)
    f_out.setGeometry(QgsGeometry.fromRect(QgsRectangle(200.0, 200.0, 250.0, 250.0)))
    f_out.setAttribute("fonk", "Park ve Yeşil Alan")

    feats = [f_in, f_cross, f_out]

    # Test 1: CLIP modu
    items_clip, sum_clip = NipCalculatorEngine.calculate(
        feats, fields, "fonk", projeksiyon_nufus=50000,
        sinir_geom=sinir_geom, sinir_modu="clip"
    )
    s_clip = sum_clip["sinir_filtre_ozet"]
    ok_clip = (
        s_clip["aktif"] is True
        and s_clip["toplam_girdi_ada"] == 3
        and s_clip["tamamen_icinde"] == 1
        and s_clip["kesisen_islenen"] == 1
        and s_clip["sinir_disi_elenen"] == 1
        and len(items_clip) == 2
        and round(items_clip[0]["alan_m2"], 1) == 900.0
        and round(items_clip[1]["alan_m2"], 1) == 1500.0  # Kesilen parca (2000 -> 1500)
    )

    # Test 2: WITHIN modu (siniri tasan elenir)
    items_within, sum_within = NipCalculatorEngine.calculate(
        feats, fields, "fonk", projeksiyon_nufus=50000,
        sinir_geom=sinir_geom, sinir_modu="within"
    )
    s_within = sum_within["sinir_filtre_ozet"]
    ok_within = (
        s_within["tamamen_icinde"] == 1
        and s_within["kesisen_islenen"] == 0
        and s_within["sinir_disi_elenen"] == 2
        and len(items_within) == 1
        and round(items_within[0]["alan_m2"], 1) == 900.0
    )

    # Test 3: INTERSECT modu (kesisen butun olarak kalir)
    items_inter, sum_inter = NipCalculatorEngine.calculate(
        feats, fields, "fonk", projeksiyon_nufus=50000,
        sinir_geom=sinir_geom, sinir_modu="intersect"
    )
    s_inter = sum_inter["sinir_filtre_ozet"]
    ok_inter = (
        s_inter["tamamen_icinde"] == 1
        and s_inter["kesisen_islenen"] == 1
        and s_inter["sinir_disi_elenen"] == 1
        and len(items_inter) == 2
        and round(items_inter[1]["alan_m2"], 1) == 2000.0  # Butunsel korundu
    )

    # Test 4: CENTROID modu
    # f_cross (70..110 x 0..50) centroid x=90, y=25 (sinir icinde) -> dahil edilmeli
    items_cent, sum_cent = NipCalculatorEngine.calculate(
        feats, fields, "fonk", projeksiyon_nufus=50000,
        sinir_geom=sinir_geom, sinir_modu="centroid"
    )
    s_cent = sum_cent["sinir_filtre_ozet"]
    ok_cent = (
        s_cent["tamamen_icinde"] == 1
        and s_cent["kesisen_islenen"] == 1
        and s_cent["sinir_disi_elenen"] == 1
        and len(items_cent) == 2
    )

    return _ok(
        "boundary filter and clipping (clip, within, intersect, centroid, disjoint exclusion)",
        ok_clip and ok_within and ok_inter and ok_cent
    )


def test_nip_workspace_generation():
    from pln3113_nip.core.nip_workspace import (
        create_nip_workspace,
        SCHEMA_MPYY_117,
        SCHEMA_YEREL_NIP,
        detect_nip_schema,
    )
    import sqlite3

    with tempfile.TemporaryDirectory(prefix="nip_gpkg_test_") as tmpdir:
        # 1. MPYY 1.1.7 Şeması
        gpkg_mpyy = os.path.join(tmpdir, "test_nip_mpyy117.gpkg")
        create_nip_workspace(gpkg_mpyy, "EPSG:5253", schema_type=SCHEMA_MPYY_117)

        if not os.path.exists(gpkg_mpyy):
            return _ok("nip workspace GeoPackage creation", False, "file does not exist")

        conn = sqlite3.connect(gpkg_mpyy)
        cursor = conn.cursor()
        cursor.execute("SELECT table_name FROM gpkg_contents")
        tables_mpyy = {row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT plan_kademesi, xsd_dosyasi FROM mpyy_sema")
        sema_row = cursor.fetchone()
        conn.close()

        expected_mpyy = {
            "GelismeKonut",
            "MevcutKonut",
            "KentselCalisma",
            "AcikYesilAlan",
            "PlanSiniri",
            "Yolorta",
            "YolDuzenlemeAlanlari",
            "mpyy_sema",
            "mpyy_detay_katalogu",
            "layer_styles"
        }
        ok_mpyy = (
            len(expected_mpyy - tables_mpyy) == 0
            and sema_row == ("NIP", "nip.V.1.1.7.xsd")
            and len(tables_mpyy) >= 87
            and detect_nip_schema(gpkg_mpyy) == SCHEMA_MPYY_117
        )

        # 2. Yerel NİP (MpyyNipDB 1/5000) Şeması
        gpkg_yerel = os.path.join(tmpdir, "test_nip_yerel.gpkg")
        create_nip_workspace(gpkg_yerel, "EPSG:5253", schema_type=SCHEMA_YEREL_NIP)

        conn = sqlite3.connect(gpkg_yerel)
        cursor = conn.cursor()
        cursor.execute("SELECT table_name FROM gpkg_contents")
        tables_yerel = {row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT count(*) FROM layer_styles")
        style_count = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM 'fonksiyonlar-5000_tablo'")
        lookup_count = cursor.fetchone()[0]
        conn.close()

        expected_yerel = {
            "alanlar-5000",
            "cizgiler_5000_v2",
            "fonksiyonlar-5000_tablo",
            "5000_revizyon_planonama_snr",
            "layer_styles"
        }
        ok_yerel = (
            len(expected_yerel - tables_yerel) == 0
            and style_count >= 5
            and lookup_count >= 30
            and detect_nip_schema(gpkg_yerel) == SCHEMA_YEREL_NIP
        )

        ok = ok_mpyy and ok_yerel
        return _ok(
            "nip dual workspace generation (MPYY 1.1.7 87-type & Yerel NİP MpyyNipDB)",
            ok,
            f"mpyy_ok={ok_mpyy} ({len(tables_mpyy)} tables), yerel_ok={ok_yerel} ({len(tables_yerel)} tables, {style_count} styles, {lookup_count} lookups)"
        )


def test_network_engine_topological_routing():
    from pln3113_nip.core.network_engine import build_network_graph
    from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY

    layer = QgsVectorLayer("LineString?crs=EPSG:5253", "test_roads", "memory")
    pr = layer.dataProvider()

    g1 = QgsGeometry.fromPolylineXY([QgsPointXY(0.0, 0.0), QgsPointXY(100.0, 0.0)])
    g2 = QgsGeometry.fromPolylineXY([QgsPointXY(100.0, 0.0), QgsPointXY(100.0, 100.0)])

    f1 = QgsFeature()
    f1.setGeometry(g1)
    f2 = QgsFeature()
    f2.setGeometry(g2)
    pr.addFeatures([f1, f2])
    layer.updateExtents()

    graph = build_network_graph(layer, tolerance=0.5)

    node_start = graph.nearest_node(QgsPointXY(0.0, 0.0))
    node_end = graph.nearest_node(QgsPointXY(100.0, 100.0))

    dist, pred_node, pred_edge = graph.dijkstra(node_start)
    path_edges = graph.reconstruct_path_edges(node_start, node_end, pred_node, pred_edge)

    ok = (
        graph.num_nodes == 3
        and graph.num_edges == 2
        and round(dist[node_end], 1) == 200.0
        and len(path_edges) == 2
    )
    return _ok(
        "network engine Dijkstra topological pathfinding and route reconstruction",
        ok,
        f"nodes={graph.num_nodes} edges={graph.num_edges} dist={dist[node_end]}"
    )


_GLOBAL_PROVIDER = None


def test_all_19_processing_algorithms_registered():
    global _GLOBAL_PROVIDER
    from pln3113_nip.provider import NipProvider
    if _GLOBAL_PROVIDER is None:
        _GLOBAL_PROVIDER = NipProvider()
        QgsApplication.processingRegistry().addProvider(_GLOBAL_PROVIDER)
    algs = _GLOBAL_PROVIDER.algorithms()
    alg_names = {a.name() for a in algs}

    expected_algs = {
        "tire_geometri_temizle",
        "nip_workspace_generator",
        "nip_yol_platform_uretici",
        "nip_yol_kavsak_trim",
        "nip_yol_poligonlasma_esleme",
        "tire_nip_nufus_hesapla",
        "tire_saha_bina_nufus",
        "on_cephe_ve_servis_noktasi_bulucu",
        "nip_erisme_ve_mpyy_etki_capi",
        "nip_space_syntax",
        "nip_network_centrality",
        "nip_od_rotalama",
        "nip_hizmet_izokron",
        "nip_2sfca_yeterlilik",
        "nip_scenario_compare",
        # 1.2.0: Kent Öngörü özellikleri (yeniden yazıldı)
        "nufus_projeksiyonu",
        "kohort_projeksiyonu",
        "mahalle_dagitimi",
        "kirilganlik_endeksi",
    }
    missing = expected_algs - alg_names
    registry_ids = {a.id() for a in QgsApplication.processingRegistry().algorithms()}
    new_ids = {f"{_GLOBAL_PROVIDER.id()}:{n}" for n in
               ("nufus_projeksiyonu", "kohort_projeksiyonu", "mahalle_dagitimi", "kirilganlik_endeksi")}
    unregistered = new_ids - registry_ids
    return _ok(
        "processing provider registers all 19 algorithms (incl. projection, cohort, allocation, vulnerability)",
        len(missing) == 0 and not unregistered and len(algs) >= 19,
        f"registered={len(algs)} missing={missing} not_in_registry={unregistered}"
    )


def test_planx_network_suite():
    import processing
    from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY, QgsField
    from qgis.PyQt.QtCore import QVariant

    # Road network (LineString in EPSG:5253)
    road_lyr = QgsVectorLayer("LineString?crs=EPSG:5253", "test_roads", "memory")
    pr = road_lyr.dataProvider()
    g1 = QgsGeometry.fromPolylineXY([QgsPointXY(0.0, 0.0), QgsPointXY(200.0, 0.0)])
    g2 = QgsGeometry.fromPolylineXY([QgsPointXY(200.0, 0.0), QgsPointXY(200.0, 300.0)])
    f1, f2 = QgsFeature(), QgsFeature()
    f1.setGeometry(g1)
    f2.setGeometry(g2)
    pr.addFeatures([f1, f2])
    road_lyr.updateExtents()

    # Facility points
    fac_lyr = QgsVectorLayer("Point?crs=EPSG:5253", "test_fac", "memory")
    pr_fac = fac_lyr.dataProvider()
    pr_fac.addAttributes([QgsField("ad", QVariant.String), QgsField("kapasite", QVariant.Double)])
    fac_lyr.updateFields()
    ff = QgsFeature(fac_lyr.fields())
    ff.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 0.0)))
    ff.setAttributes(["Saglik Ocagi", 500.0])
    pr_fac.addFeature(ff)
    fac_lyr.updateExtents()

    # Demand points
    dem_lyr = QgsVectorLayer("Point?crs=EPSG:5253", "test_dem", "memory")
    pr_dem = dem_lyr.dataProvider()
    pr_dem.addAttributes([QgsField("origin_id", QVariant.String), QgsField("nufus", QVariant.Double)])
    dem_lyr.updateFields()
    fd = QgsFeature(dem_lyr.fields())
    fd.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(200.0, 300.0)))
    fd.setAttributes(["Mahalle 1", 250.0])
    pr_dem.addFeature(fd)
    dem_lyr.updateExtents()

    # 1. Space Syntax
    res_syntax = processing.run("pln3113:nip_space_syntax", {
        "NETWORK": road_lyr,
        "RADII": "400, n",
        "OUTPUT": "memory:syntax_out"
    })
    ok_syntax = res_syntax["OUTPUT"].isValid() and res_syntax["OUTPUT"].featureCount() == 2

    # 2. Network Centrality
    res_cent = processing.run("pln3113:nip_network_centrality", {
        "NETWORK": road_lyr,
        "RADIUS": 400.0,
        "EDGES": "memory:cent_edges",
        "NODES": "memory:cent_nodes"
    })
    ok_cent = res_cent["EDGES"].isValid() and res_cent["NODES"].isValid()

    # 3. OD Rotalama
    res_od = processing.run("pln3113:nip_od_rotalama", {
        "NETWORK": road_lyr,
        "ORIGINS": dem_lyr,
        "DESTINATIONS": fac_lyr,
        "OUTPUT_DESIRE": "memory:od_desire",
        "OUTPUT_ROUTES": "memory:od_routes",
        "OUTPUT_MATRIX": "memory:od_matrix"
    })
    ok_od = res_od["OUTPUT_ROUTES"].isValid() and res_od["OUTPUT_DESIRE"].isValid()

    # 4. Hizmet Izokron
    res_iso = processing.run("pln3113:nip_hizmet_izokron", {
        "NETWORK": road_lyr,
        "FACILITIES": fac_lyr,
        "BREAKS": "400, 800",
        "AREAS": "memory:iso_areas",
        "CIRCLES": "memory:iso_circles",
        "EDGES": "memory:iso_edges",
        "SUMMARY": "memory:iso_summary"
    })
    ok_iso_basic = res_iso["AREAS"].isValid() and res_iso["SUMMARY"].isValid()

    # 4b. Hizmet Izokron - Icbukey Govde (Concave Hull) + Ozel Esikler (200, 400, 600)
    res_iso_concave = processing.run("pln3113:nip_hizmet_izokron", {
        "NETWORK": road_lyr,
        "FACILITIES": fac_lyr,
        "BREAKS": "200, 400, 600",
        "METHOD": 1,
        "AREAS": "memory:iso_areas_concave",
        "CIRCLES": "memory:iso_circles_concave",
        "EDGES": "memory:iso_edges_concave",
        "SUMMARY": "memory:iso_summary_concave"
    })
    lyr_concave = res_iso_concave["AREAS"]
    from pln3113_nip.core.symbology_manager import style_isochrone_bands
    style_isochrone_bands(lyr_concave)
    r_concave = lyr_concave.renderer()
    cats_concave = [c.value() for c in r_concave.categories()] if hasattr(r_concave, "categories") else []
    ok_concave = (lyr_concave.isValid() and lyr_concave.featureCount() > 0 and 200.0 in cats_concave and 600.0 in cats_concave)
    ok_iso = ok_iso_basic and ok_concave

    # 5. 2SFCA Yeterlilik (hem açık alanlar hem de varsayılan değerlerle)
    res_fca = processing.run("pln3113:nip_2sfca_yeterlilik", {
        "NETWORK": road_lyr,
        "FACILITIES": fac_lyr,
        "FACILITY_ID": "ad",
        "CAPACITY_FIELD": "kapasite",
        "DEMAND": dem_lyr,
        "POP_FIELD": "nufus",
        "MAX_COST": 800.0,
        "OUT_FACILITIES": "memory:fca_fac",
        "OUT_DEMAND": "memory:fca_dem"
    })
    res_fca_def = processing.run("pln3113:nip_2sfca_yeterlilik", {
        "NETWORK": road_lyr,
        "FACILITIES": fac_lyr,
        "DEMAND": dem_lyr,
        "MAX_COST": 800.0,
        "OUT_FACILITIES": "memory:fca_fac_def",
        "OUT_DEMAND": "memory:fca_dem_def"
    })
    ok_fca = (
        res_fca["OUT_FACILITIES"].isValid()
        and res_fca["OUT_DEMAND"].isValid()
        and res_fca_def["OUT_FACILITIES"].isValid()
        and res_fca_def["OUT_DEMAND"].isValid()
    )

    # 6. Scenario Compare
    res_scen = processing.run("pln3113:nip_scenario_compare", {
        "NETWORK_A": road_lyr,
        "NETWORK_B": road_lyr,
        "RADIUS": 400.0,
        "DIFF_NETWORK": "memory:scen_diff",
        "SUMMARY_TABLE": "memory:scen_sum"
    })
    ok_scen = res_scen["DIFF_NETWORK"].isValid() and res_scen["SUMMARY_TABLE"].isValid()

    ok_all = ok_syntax and ok_cent and ok_od and ok_iso and ok_fca and ok_scen
    return _ok(
        "PlanX network analytics suite (Space Syntax, Centrality, OD, Isochrone, 2SFCA, A/B Scenario)",
        ok_all,
        f"syntax={ok_syntax} cent={ok_cent} od={ok_od} iso={ok_iso} fca={ok_fca} scen={ok_scen}"
    )


def run_all(iface):
    print("=" * 60)
    print(" pln3113_nip - lifecycle smoke")
    print("=" * 60)
    results = [
        test_metadata(),
        test_no_percent_in_metadata(),
        test_icon_exists(),
        test_rehber_pakette(),
        test_class_factory(),
        test_lifecycle(iface),
        test_dop_calculation_engine(),
        test_boundary_filter_and_clipping(),
        test_nip_workspace_generation(),
        test_network_engine_topological_routing(),
        test_all_19_processing_algorithms_registered(),
        test_planx_network_suite(),
    ]
    passed = sum(1 for r in results if r)
    print("-" * 60)
    print(f"  {passed}/{len(results)} passed")
    return passed == len(results)



def main():
    app = QgsApplication.instance()
    owns_app = app is None
    profile = None
    if owns_app:
        profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-smoke-")
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()

    plugins_dir = os.path.join(QgsApplication.prefixPath(), "python", "plugins")
    if os.path.exists(plugins_dir) and plugins_dir not in sys.path:
        sys.path.append(plugins_dir)
    try:
        from processing.core.Processing import Processing
        from qgis.analysis import QgsNativeAlgorithms
        QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
        Processing.initialize()
    except Exception:
        pass

    iface = _Iface()
    try:
        return run_all(iface)
    finally:
        iface.mainWindow().close()
        if owns_app:
            app.exitQgis()
            profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
else:
    main()

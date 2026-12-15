# -*- coding: utf-8 -*-
"""Kullanımdan kalkmış QGIS yöntemi taraması: DeprecationWarning hata sayılır.

Eklentinin bütün modülleri yüklenir, 23 Processing algoritmasının parametre tanımları kurulur ve
ucuz olanlar küçük bir veriyle koşulur; panel de kurulur. Bunların hepsi
``warnings.simplefilter("error", DeprecationWarning)`` altında olur: QGIS 3.44'te kullanımdan
kalkmış bir kurucu ya da yöntem (ör. ``QgsField(ad, QVariant.Double)``, sarılmamış katman süzgeci
birleşimi) hata verir ve sınama düşer. İki sürümde koşulur:

    python-qgis-ltr.bat -m pln3113_nip.tests.test_kullanimdan_kalkma_qgis   # QGIS 3.44
    python-qgis.bat     -m pln3113_nip.tests.test_kullanimdan_kalkma_qgis   # QGIS 4.2
"""
from __future__ import annotations

import importlib
import os
import pkgutil
import shutil
import sys
import tempfile
import time
import traceback
import warnings
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-eskiapi-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PACKAGE = PLUGIN_DIR.name
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

P = "pln3113"
CRS = "EPSG:5253"
X0, Y0 = 500000.0, 4200000.0
_SONUCLAR = []

# Koşulmayan algoritmalar ve nedeni (yalnız parametre tanımları denetlenir). Bugün hepsi koşuyor;
# pahalı bir algoritma eklenirse buraya gerekçesiyle yazılır.
YALNIZ_TANIM: dict = {}


def _ok(ad, kosul, ayrinti=""):
    etiket = "PASS" if kosul else "FAIL"
    print(f"  [{etiket}] {ad}" + (f" - {ayrinti}" if ayrinti else ""), flush=True)
    _SONUCLAR.append(bool(kosul))
    return bool(kosul)


def _katman(uri, ad, alanlar, satirlar):
    """satirlar: [(geometri ya da None, [değerler])]; alanlar 'ad:tür' (memory URI biçimi)."""
    spec = uri + ("&" if "?" in uri else "?") + "&".join(f"field={a}" for a in alanlar)
    katman = QgsVectorLayer(spec, ad, "memory")
    nesneler = []
    for geom, degerler in satirlar:
        f = QgsFeature(katman.fields())
        if geom is not None:
            f.setGeometry(geom)
        f.setAttributes(degerler)
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    katman.updateExtents()
    return katman


def _kare(x, y, boy):
    return QgsGeometry.fromRect(QgsRectangle(X0 + x, Y0 + y, X0 + x + boy, Y0 + y + boy))


def _cizgi(*noktalar):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in noktalar])


def _nokta(x, y):
    return QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))


def _izgara(adim=100.0, n=4):
    """n x n düğümlü ızgara yol ağı (her kenar ayrı parça)."""
    satirlar, k = [], 0
    for i in range(n):
        for j in range(n - 1):
            satirlar.append((_cizgi((j * adim, i * adim), ((j + 1) * adim, i * adim)), [k]))
            satirlar.append((_cizgi((i * adim, j * adim), (i * adim, (j + 1) * adim)), [k + 1]))
            k += 2
    return _katman(f"LineString?crs={CRS}", "izgara", ["id:integer"], satirlar)


def _yol_haci():
    """Yol sekmesi testindeki dört aks (iki yatay, iki düşey)."""
    return _katman(f"LineString?crs={CRS}", "yol", ["id:integer"], [
        (_cizgi((300, 450), (700, 450)), [1]), (_cizgi((300, 550), (700, 550)), [2]),
        (_cizgi((450, 300), (450, 700)), [3]), (_cizgi((550, 300), (550, 700)), [4])])


_KOSULAN = set()


def _kos(alg, params):
    import processing
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    sonuc = processing.run(f"{P}:{alg}", params, context=ctx, feedback=QgsProcessingFeedback())
    _KOSULAN.add(alg)
    return sonuc


def _dene(ad, islev):
    """islev() hata vermeden biterse PASS; DeprecationWarning dahil her hata FAIL ve iz basılır."""
    try:
        sonuc = islev()
    except Exception as exc:  # DeprecationWarning burada hata olarak yakalanır
        # Processing, algoritmadaki Python hatasını izle birlikte iletir: son satır asıl nedendir.
        satirlar = [s for s in str(exc).strip().splitlines() if s.strip()] or [""]
        _ok(ad, False, f"{type(exc).__name__}: {satirlar[-1][:300]}")
        traceback.print_exc(limit=6)
        return None
    _ok(ad, True)
    return sonuc


# ---------------------------------------------------------------------------
# Sınamalar
# ---------------------------------------------------------------------------

def test_moduller():
    """Paketteki her modül (testler hariç) uyarısız yüklenir."""
    paket = importlib.import_module(PACKAGE)
    hatalar, sayi = [], 0
    for bilgi in pkgutil.walk_packages(paket.__path__, PACKAGE + "."):
        if ".tests" in bilgi.name:
            continue
        sayi += 1
        try:
            importlib.import_module(bilgi.name)
        except Exception as exc:
            hatalar.append(f"{bilgi.name}: {type(exc).__name__}: {exc}")
    _ok(f"{sayi} eklenti modülü DeprecationWarning'siz yüklenir", not hatalar and sayi > 40,
        "; ".join(hatalar[:3]))


def test_compat():
    """compat alan türleri ve katman süzgeçleri iki sürümde uyarısız çalışır."""
    from qgis.core import QgsField
    from qgis.gui import QgsMapLayerComboBox

    from pln3113_nip.core import compat

    turler = {"FIELD_STRING": "string", "FIELD_DOUBLE": "double", "FIELD_INT": "int",
              "FIELD_LONG": "long", "FIELD_BOOL": "bool", "FIELD_DATE": "date",
              "FIELD_DATETIME": "datetime"}

    def alanlar():
        return [QgsField(f"a_{ad}", getattr(compat, ad)) for ad in turler]

    sonuc = _dene("compat FIELD_* sabitleriyle QgsField kurulur", alanlar)
    if sonuc is not None:
        katman = QgsVectorLayer(f"Point?crs={CRS}", "tur", "memory")
        katman.dataProvider().addAttributes(sonuc)
        katman.updateFields()
        sayisal = [f.name() for f in katman.fields() if f.isNumeric()]
        _ok("bellek katmanı türleri korur (double, int, long sayısal; string, tarih değil)",
            sorted(sayisal) == ["a_FIELD_DOUBLE", "a_FIELD_INT", "a_FIELD_LONG"], str(sayisal))

    kutu = QgsMapLayerComboBox()

    def suzgecler():
        for turler_ in (("poligon",), ("cizgi",), ("nokta",), ("nokta", "poligon"),
                        ("cizgi", "poligon", "nokta"), ("vektor",), ("raster",), ("geometrisiz",)):
            kutu.setFilters(compat.katman_suzgeci(*turler_))
        kutu.setFilters(compat.nokta_poligon_suzgeci())
        return True

    _dene("katman_suzgeci her birleşimde setFilters'a uyarısız girer", suzgecler)
    poligon = _katman(f"Polygon?crs={CRS}", "pol", ["id:integer"], [(_kare(0, 0, 10), [1])])
    cizgi = _katman(f"LineString?crs={CRS}", "cz", ["id:integer"], [(_cizgi((0, 0), (5, 5)), [1])])
    nokta = _katman(f"Point?crs={CRS}", "nk", ["id:integer"], [(_nokta(1, 1), [1])])
    QgsProject.instance().addMapLayers([poligon, cizgi, nokta])
    try:
        kutu.setFilters(compat.katman_suzgeci("nokta", "poligon"))
        gorunen = {kutu.layer(i).name() for i in range(kutu.count()) if kutu.layer(i) is not None}
        _ok("nokta + poligon süzgeci çizgiyi dışarıda bırakır", gorunen == {"pol", "nk"}, str(gorunen))
        kutu.setFilters(compat.katman_suzgeci("cizgi"))
        gorunen = {kutu.layer(i).name() for i in range(kutu.count()) if kutu.layer(i) is not None}
        _ok("çizgi süzgeci yalnız çizgiyi gösterir", gorunen == {"cz"}, str(gorunen))
    finally:
        QgsProject.instance().removeMapLayers([poligon.id(), cizgi.id(), nokta.id()])
    try:
        compat.katman_suzgeci("cokgen")
        bilinmeyen = False
    except ValueError as exc:
        bilinmeyen = "bilinmeyen" in str(exc)
    _ok("bilinmeyen süzgeç adı Türkçe ValueError verir", bilinmeyen)


def test_tanimlar():
    """Her algoritma kayıt defterinden kurulur, parametre ve çıktı tanımları uyarısız okunur."""
    reg = QgsApplication.processingRegistry()
    saglayici = reg.providerById(P)
    kimlikler = sorted(a.id() for a in saglayici.algorithms()) if saglayici else []
    hatalar = []
    for kimlik in kimlikler:
        try:
            alg = reg.createAlgorithmById(kimlik)
            for tanim in alg.parameterDefinitions():
                tanim.name(), tanim.description(), tanim.defaultValue(), tanim.flags(), tanim.type()
                tanim.toolTip(), tanim.help()
            for cikti in alg.outputDefinitions():
                cikti.name(), cikti.description(), cikti.type()
            alg.displayName(), alg.group(), alg.groupId(), alg.shortHelpString(), alg.flags()
            alg.icon(), alg.tags(), alg.helpUrl()
        except Exception as exc:
            hatalar.append(f"{kimlik}: {type(exc).__name__}: {exc}")
    _ok(f"{len(kimlikler)} algoritmanın parametre ve çıktı tanımları uyarısız",
        len(kimlikler) == 24 and not hatalar, "; ".join(hatalar[:3]) or f"{len(kimlikler)} algoritma")
    return kimlikler


def test_kosular(tmpdir):
    """Ucuz algoritmalar küçük veriyle uyarısız koşar."""
    izgara = _izgara()
    donati = _katman(f"Point?crs={CRS}", "donati", ["ad:string", "kapasite:double"],
                     [(_nokta(100, 100), ["okul", 300.0]), (_nokta(200, 200), ["park", 100.0])])
    talep = _katman(f"Point?crs={CRS}", "talep", ["kod:string", "nufus:double"],
                    [(_nokta(0, 0), ["A", 200.0]), (_nokta(300, 300), ["B", 100.0]),
                     (_nokta(100, 200), ["C", 50.0])])
    adalar = _katman(f"Polygon?crs={CRS}", "ada", ["fonksiyon:string", "alan_m2:double"],
                     [(_kare(10, 10, 80), ["GELİŞME KONUT ALANI (ORTA YOĞUNLUK)", 6400.0]),
                      (_kare(110, 10, 80), ["İLKOKUL ALANI", 6400.0]),
                      (_kare(10, 110, 80), ["PARK ALANI", 6400.0])])
    binalar = _katman(f"Polygon?crs={CRS}", "bina", ["kat:integer"],
                      [(_kare(20, 20, 20), [4]), (_kare(50, 50, 20), [3])])
    sinir = _katman(f"Polygon?crs={CRS}", "sinir", ["ad:string"], [(_kare(0, 0, 200), ["sınır"])])
    yol = _yol_haci()
    bolgeler = _katman(f"Polygon?crs={CRS}", "mahalle", ["mah:string", "nufus:double", "yogunluk:double"],
                       [(_kare(0, 0, 100), ["A", 1000.0, 80.0]), (_kare(100, 0, 100), ["B", 2000.0, 240.0])])
    seri = _katman("None", "seri", ["yil:integer", "nufus:double"],
                   [(None, [2000, 100.0]), (None, [2010, 200.0]), (None, [2020, 300.0])])
    hafiza = "TEMPORARY_OUTPUT"

    _dene("tire_geometri_temizle koşar", lambda: _kos("tire_geometri_temizle", {
        "INPUT": adalar, "OUTPUT": hafiza}))
    _dene("tire_nip_nufus_hesapla koşar", lambda: _kos("tire_nip_nufus_hesapla", {
        "INPUT": adalar, "ANALYSIS_MODE": 0, "FONKSIYON_FIELD": "fonksiyon", "SINIR_LAYER": sinir,
        "SINIR_MODU": 0, "PROJ_NUFUS": 65000, "KIRSAL_NUFUS": 0, "KIYAS_REFERANSI": 0,
        "TAHMINI_YOL_PAYI": 0.18, "OUTPUT_LAYER": hafiza, "OUTPUT_DOP": hafiza,
        "OUTPUT_KENT_KARAKTER": hafiza, "OUTPUT_FONKSIYON_DAGILIM": hafiza, "OUTPUT_EK2": hafiza,
        "OUTPUT_KIYAS": hafiza}))
    _dene("tire_saha_bina_nufus koşar", lambda: _kos("tire_saha_bina_nufus", {
        "ADA_LAYER": adalar, "BINA_LAYER": binalar, "OUTPUT_ADA": hafiza, "OUTPUT_OZET": hafiza}))
    gpkg = os.path.join(tmpdir, "nip_mpyy.gpkg")
    calisma = _dene("nip_workspace_generator (MPYY şeması) koşar", lambda: _kos("nip_workspace_generator", {
        "OUTPUT_GPKG": gpkg, "SCHEMA_TYPE": 0, "CRS": CRS, "LOAD_LAYERS": False}))
    if calisma is not None and os.path.exists(gpkg):
        _dene("nip_mpyy_denetim boş MPYY veritabanında koşar", lambda: _kos("nip_mpyy_denetim", {
            "INPUT": gpkg, "OUTPUT": hafiza}))
    _dene("nip_workspace_generator (klasik şablon) koşar", lambda: _kos("nip_workspace_generator", {
        "OUTPUT_GPKG": os.path.join(tmpdir, "nip_klasik.gpkg"), "SCHEMA_TYPE": 1, "CRS": CRS,
        "LOAD_LAYERS": False}))
    from pln3113_nip.core.nip_birlesik import create_birlesik_workspace
    birlesik = _dene("birleşik NİP veritabanı kurulur", lambda: create_birlesik_workspace(
        os.path.join(tmpdir, "birlesik.gpkg"), CRS))
    if birlesik:
        _dene("nip_birlesik_disa_aktar boş birleşik veritabanında koşar", lambda: _kos(
            "nip_birlesik_disa_aktar", {"INPUT": birlesik, "OUTPUT": os.path.join(tmpdir, "eplan.gpkg")}))
        cizgi = QgsVectorLayer(f"{birlesik}|layername=nip_cizgi", "cizgi", "ogr")
        alan = QgsVectorLayer(f"{birlesik}|layername=nip_alan", "alan", "ogr")
        _dene("nip_mpyy_yol_platform boş birleşik katmanlarda koşar", lambda: _kos(
            "nip_mpyy_yol_platform", {"YOLORTA": cizgi, "DIGER": alan, "ADA": cizgi}))
    _dene("meri_plan_aktar koşar", lambda: _kos("meri_plan_aktar", {
        "ADA": adalar, "FONKSIYON": "fonksiyon", "CIKTI": os.path.join(tmpdir, "meri.gpkg"),
        "YUKLE": False}))
    bir = _dene("nip_yol_platform_uretici koşar", lambda: _kos("nip_yol_platform_uretici", {
        "INPUT": yol, "DEFAULT_GENISLIK": 15.0, "DEFAULT_KALDIRIM": 2.0, "DEFAULT_REFUJ": 0.0,
        "OUTPUT": hafiza}))
    if bir is not None:
        iki = _dene("nip_yol_kavsak_trim koşar", lambda: _kos("nip_yol_kavsak_trim", {
            "INPUT": bir["OUTPUT"], "RADIUS": 8.0, "OUTPUT": hafiza}))
        if iki is not None:
            bolge = _katman(f"Polygon?crs={CRS}", "plan", ["fonksiyon:string"],
                            [(_kare(300, 300, 400), ["KONUT"])])
            _dene("nip_yol_poligonlasma_esleme koşar", lambda: _kos("nip_yol_poligonlasma_esleme", {
                "INPUT_LINES": iki["OUTPUT"], "INPUT_ZONES": bolge, "INCLUDE_MANUAL": True,
                "OUTPUT": hafiza}))
    _dene("on_cephe_ve_servis_noktasi_bulucu koşar", lambda: _kos("on_cephe_ve_servis_noktasi_bulucu", {
        "INPUT_POLYGONS": adalar, "INPUT_ROADS": izgara, "OUTPUT_LINES": hafiza,
        "OUTPUT_POINTS": hafiza}))
    _dene("nip_erisme_ve_mpyy_etki_capi koşar", lambda: _kos("nip_erisme_ve_mpyy_etki_capi", {
        "INPUT_FACILITIES": donati, "INPUT_ROADS": izgara, "DISTANCE": 250.0,
        "OUTPUT_SERVICE_ROADS": hafiza, "OUTPUT_SERVICE_POLYGONS": hafiza,
        "OUTPUT_DISSOLVED_POLYGONS": hafiza, "OUTPUT_MPYY_BUFFER": hafiza,
        "OUTPUT_MPYY_INDIVIDUAL": hafiza}))
    _dene("nip_yol_agi_hazirla koşar", lambda: _kos("nip_yol_agi_hazirla", {
        "INPUT": izgara, "TOLERANCE": 0.5, "OTOYOL_HARIC": False, "OUTPUT": hafiza}))
    _dene("nip_space_syntax koşar", lambda: _kos("nip_space_syntax", {
        "NETWORK": izgara, "RADII": "200, n", "OUTPUT": hafiza}))
    _dene("nip_network_centrality koşar", lambda: _kos("nip_network_centrality", {
        "NETWORK": izgara, "RADIUS": 0.0, "EDGES": hafiza, "NODES": hafiza}))
    _dene("nip_od_rotalama koşar", lambda: _kos("nip_od_rotalama", {
        "NETWORK": izgara, "ORIGINS": talep, "DESTINATIONS": donati, "OUTPUT_MATRIX": hafiza,
        "OUTPUT_DESIRE": hafiza, "OUTPUT_ROUTES": hafiza}))
    _dene("nip_hizmet_izokron koşar", lambda: _kos("nip_hizmet_izokron", {
        "NETWORK": izgara, "FACILITIES": donati, "BREAKS": "100, 200", "AREAS": hafiza,
        "CIRCLES": hafiza, "EDGES": hafiza, "SUMMARY": hafiza}))
    _dene("nip_2sfca_yeterlilik koşar", lambda: _kos("nip_2sfca_yeterlilik", {
        "NETWORK": izgara, "DEMAND": talep, "POP_FIELD": "nufus", "FACILITIES": donati,
        "FACILITY_ID": "ad", "CAPACITY_FIELD": "kapasite", "MAX_COST": 250.0,
        "OUT_FACILITIES": hafiza, "OUT_DEMAND": hafiza}))
    _dene("nip_scenario_compare koşar", lambda: _kos("nip_scenario_compare", {
        "NETWORK_A": izgara, "NETWORK_B": _izgara(100.0, 3), "RADIUS": 300.0,
        "DIFF_NETWORK": hafiza, "SUMMARY_TABLE": hafiza}))
    _dene("nufus_projeksiyonu koşar", lambda: _kos("nufus_projeksiyonu", {
        "TABLO": seri, "YIL_ALANI": "yil", "NUFUS_ALANI": "nufus", "HEDEF_YIL": 2030,
        "OUTPUT": hafiza, "SERI": hafiza}))
    _dene("kohort_projeksiyonu koşar", lambda: _kos("kohort_projeksiyonu", {
        "BAZ_YIL": 2025, "HEDEF_YIL": 2030, "ERKEK": ", ".join(["3000"] * 17),
        "KADIN": ", ".join(["3100"] * 17), "OUTPUT": hafiza, "GOSTERGELER": hafiza}))
    _dene("mahalle_dagitimi koşar", lambda: _kos("mahalle_dagitimi", {
        "GIRDI": bolgeler, "ANAHTAR": "mah", "NUFUS": "nufus", "HEDEF": 4000, "YONTEM": 0,
        "OUTPUT": hafiza}))
    _dene("kirilganlik_endeksi koşar", lambda: _kos("kirilganlik_endeksi", {
        "BOLGE": bolgeler, "ANAHTAR": "mah", "TEHLIKELER": [],
        "OZEL": "SN | Yoğunluk | pay | yogunluk | <=100:1; *:5", "SINIFLAMA": 2,
        "OUTPUT": hafiza, "RAPOR": os.path.join(tmpdir, "kirilganlik.html")}))


def test_panel():
    """Panel (bütün sayfaların arayüzü) uyarısız kurulur ve kapanır."""
    from pln3113_nip.tests.test_dock_qgis import Rig

    def kur():
        rig = Rig()
        try:
            return rig.dock is not None
        finally:
            rig.close()

    _dene("panel bütün sayfalarıyla DeprecationWarning'siz kurulur", kur)


def run_all(tmpdir):
    print("=" * 60)
    print("pln3113_nip kullanımdan kalkmış API taraması (DeprecationWarning = hata)")
    print("=" * 60)
    baslangic = time.monotonic()
    test_moduller()
    test_compat()
    kimlikler = test_tanimlar()
    test_kosular(tmpdir)
    hepsi = {k.split(":", 1)[1] for k in kimlikler}
    eksik = sorted(hepsi - _KOSULAN - set(YALNIZ_TANIM))
    _ok(f"her algoritma uyarısız koşar ({len(_KOSULAN & hepsi)}/{len(hepsi)}"
        + (f"; yalnız tanımı denetlenen {len(YALNIZ_TANIM)}" if YALNIZ_TANIM else "") + ")",
        not eksik, "koşmayan: " + ", ".join(eksik) if eksik else "")
    test_panel()
    gecen = sum(_SONUCLAR)
    print("-" * 60)
    print(f"  {gecen}/{len(_SONUCLAR)} passed in {time.monotonic() - baslangic:.0f} s")
    return gecen == len(_SONUCLAR)


def main():
    app = QgsApplication.instance()
    owns = app is None
    if owns:
        app = QgsApplication([], True)
        app.initQgis()
    plugins_dir = os.path.join(QgsApplication.prefixPath(), "python", "plugins")
    if os.path.exists(plugins_dir) and plugins_dir not in sys.path:
        sys.path.append(plugins_dir)
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    reg = QgsApplication.processingRegistry()
    if reg.providerById("native") is None:
        reg.addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    # QGIS kendi modüllerini yükledikten sonra: buradan sonra eklentinin yaptığı her
    # kullanımdan kalkmış çağrı DeprecationWarning yerine hata olur.
    warnings.simplefilter("error", DeprecationWarning)
    tmpdir = tempfile.mkdtemp(prefix="nip-eskiapi-")
    saglayici = None
    try:
        from pln3113_nip.provider import NipProvider
        if reg.providerById(P) is None:
            saglayici = NipProvider()
            reg.addProvider(saglayici)
        ok = run_all(tmpdir)
    except Exception:
        traceback.print_exc()
        ok = False
    finally:
        warnings.resetwarnings()
        if saglayici is not None:
            reg.removeProvider(saglayici)
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

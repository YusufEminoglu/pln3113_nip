# -*- coding: utf-8 -*-
"""QGIS testleri: seçim vurgusu (e-Plan taramalı plan alanlarında seçili nesne klasik sarıyla görünür).

- Birleşik ve resmî şemada her alan türünden (71 tür, birleşikte ayrıca fonksiyonu seçilmemiş) bir nesne:
  seçilince açıkça sarı. Dolgulu türde alanın en az yarısı sarı; yalnız sınırla çizilen türde (plan onama
  sınırı gibi) sınır boyunca sarı, içi örtülmez.
- Seçimsiz çizim seçim sembolü yokkenki çizimle piksel piksel aynı (etiketli, iki şema); pafta düzeni seçimden
  ve sembolden etkilenmez; e-Plan aktarımının ve çalışma alanının kayıtlı stillerine seçim sembolü girmez.
- Bileşik çizim (projedeki bütün plan katmanları ağaç sırasıyla, tuvalin çizdiği gibi): taramalı statü ve
  kavşak adası altındaki ada, komşu ada, statü sınırı, platform parçası, plan onama sınırı, ada kenarı, yol
  aksı ve nokta seçilince en az tek başına çizildiği kadar sarı (resmî şemada çizgi ve nokta bütün alan
  katmanlarının altındadır: örtülen seçim en üste çizilir); örtülmeyen seçimde harita QGIS'in çizdiği gibi
  kalır; gerçek tuvalde kanca (renderComplete) aynı işi yapar.
- Çizgi ve nokta katmanlarına seçim sembolü kurulmaz (sembolleri seçim rengini alır); hızlı çizimde de sarı.
- Tekrar çağrı sembolü değiştirmez; proje seçim rengi değişince yenilenir; kullanıcının seçim görünümü
  korunur; eski sürümle kaydedilmiş proje açılınca kurulur, proje kaydedilmemiş sayılmaz; QGIS 3.34'ten
  eskide (API yok) hiçbir şey yapılmaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_secim_vurgusu_qgis
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (Qgis, QgsApplication, QgsFeature, QgsFeatureRequest, QgsFillSymbol,  # noqa: E402
                       QgsGeometry, QgsLineSymbol, QgsMapRendererSequentialJob, QgsMapSettings, QgsMarkerSymbol,
                       QgsPointXY, QgsProcessingContext, QgsProcessingFeedback, QgsProject, QgsRectangle,
                       QgsSingleSymbolRenderer, QgsVectorLayer, QgsWkbTypes)
from qgis.PyQt.QtCore import QSize  # noqa: E402
from qgis.PyQt.QtGui import QColor, QImage, QPainter  # noqa: E402

_RESULTS = []
N = 128  # çizim boyutu (piksel)
KENAR = 100.0  # nesne karesinin kenarı (m)
KUTU = 160.0  # nesnenin çevresindeki kapsam (m): 1,25 m/piksel, yaklaşık 1:4700
ARALIK = 400.0
SUTUN = 12
X0, Y0 = 500000.0, 4200000.0
AYAK_PX = (KENAR * N / KUTU) ** 2  # nesnenin piksel alanı (6400)
CEVRE_PX = 4 * KENAR * N / KUTU  # nesnenin piksel çevresi (320)
SARI = QColor(255, 255, 0)


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    _RESULTS.append(bool(condition))
    return bool(condition)


# ---------------------------------------------------------------------------
# Çizim ve piksel sayımı
# ---------------------------------------------------------------------------
def _ayar(katmanlar, kutu, n=N, etiket=False) -> QgsMapSettings:
    """Kapsamın harita ayarları (beyaz zemin, sarı seçim rengi; katmanlar üstten alta)."""
    ms = QgsMapSettings()
    ms.setLayers(list(katmanlar))
    ms.setDestinationCrs(katmanlar[0].crs())
    ms.setExtent(kutu)
    ms.setOutputSize(n if isinstance(n, QSize) else QSize(n, n))
    ms.setBackgroundColor(QColor(255, 255, 255))
    ms.setSelectionColor(SARI)
    ms.setFlag(Qgis.MapSettingsFlag.DrawLabeling, etiket)
    return ms


def _baytlar(img: QImage) -> bytes:
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    return bytes(ptr)


def _isle(ms: QgsMapSettings, ustte: bool = False) -> tuple:
    """Çizer; ``ustte`` ise tuvalin kancası gibi örtülen seçimleri bitmiş çizimin üstüne çizer.
    (RGBA baytları, üste çizilen nesne sayısı)."""
    from pln3113_nip.core import secim_vurgusu as sv
    is_ = QgsMapRendererSequentialJob(ms)
    is_.start()
    is_.waitForFinished()
    img = is_.renderedImage()
    sayi = 0
    if ustte:
        boya = QPainter(img)
        sayi = sv.ortulen_secimleri_ciz(ms, boya)
        boya.end()
    return _baytlar(img), sayi


def _ciz(katmanlar, kutu, n=N, etiket=False) -> bytes:
    """Katmanları kapsamda çizer (beyaz zemin, sarı seçim rengi); RGBA baytları."""
    return _isle(_ayar(katmanlar, kutu, n, etiket))[0]


def _pikseller(b: bytes, ic: bool = False):
    """(r, g, b) pikselleri; ``ic`` ise yalnız orta bölge (nesnenin içi, kenarından uzak)."""
    n = int((len(b) // 4) ** 0.5)
    for y in range(n):
        if ic and not n * 3 // 10 <= y < n * 7 // 10:
            continue
        for x in range(n):
            if ic and not n * 3 // 10 <= x < n * 7 // 10:
                continue
            i = (y * n + x) * 4
            yield b[i], b[i + 1], b[i + 2]


def _sari(b: bytes, ic: bool = False) -> int:
    return sum(1 for r, g, bl in _pikseller(b, ic) if r > 200 and g > 200 and bl < 90)


def _kirmizi(b: bytes) -> int:
    return sum(1 for r, g, bl in _pikseller(b) if r > 200 and g < 60 and bl < 60)


def _murekkep(b: bytes) -> int:
    return sum(1 for r, g, bl in _pikseller(b) if min(r, g, bl) < 245)


def _fark(a: bytes, b: bytes) -> int:
    """Farklı piksel sayısı."""
    return sum(1 for i in range(0, min(len(a), len(b)), 4) if a[i:i + 4] != b[i:i + 4]) + abs(len(a) - len(b)) // 4


def _iz(ms: QgsMapSettings, katman, fid: int, tur: str) -> list:
    """Nesnenin aynı harita ayarlarındaki piksel izi (indeksler): ``alan`` dolgu, ``kenar`` sınır çizgisi,
    ``cizgi`` çizgi, ``nokta`` işaret."""
    geom = katman.getFeature(fid).geometry()
    maske = QgsVectorLayer(f"{QgsWkbTypes.displayString(katman.wkbType())}?crs={katman.crs().authid()}", "iz",
                           "memory")
    f = QgsFeature()
    f.setGeometry(geom)
    maske.dataProvider().addFeatures([f])
    if tur == "alan":
        sembol = QgsFillSymbol.createSimple({"color": "0,0,0,255", "outline_style": "no"})
    elif tur == "kenar":
        sembol = QgsFillSymbol.createSimple({"style": "no", "outline_color": "0,0,0,255", "outline_width": "0.6"})
    elif tur == "cizgi":
        sembol = QgsLineSymbol.createSimple({"line_color": "0,0,0,255", "line_width": "0.6"})
    else:
        sembol = QgsMarkerSymbol.createSimple({"name": "circle", "color": "0,0,0,255", "size": "3"})
    maske.setRenderer(QgsSingleSymbolRenderer(sembol))
    b, _ = _isle(_ayar([maske], ms.visibleExtent(), ms.outputSize()))
    return [i // 4 for i in range(0, len(b), 4) if b[i] < 128 and b[i + 1] < 128 and b[i + 2] < 128]


def _sarimsi_mi(r: int, g: int, b: int) -> bool:
    """Seçim sarısı tonu: kenarı yumuşatılmış ince çizgide beyaz zeminde açık, siyah platformda koyu sarı."""
    return r > 100 and g > 100 and abs(r - g) < 60 and b < min(r, g) - 50


def _pay(b: bytes, b0: bytes, iz: list) -> float:
    """İzde seçimle gelen sarı payı: seçimle değişen ve seçim sarısı olan pikseller (konut alanlarının açık sarı
    zemini de seçilince seçim sarısına döner)."""
    if not iz:
        return 0.0
    yeni = sum(1 for p in iz if b[4 * p:4 * p + 3] != b0[4 * p:4 * p + 3]
               and _sarimsi_mi(b[4 * p], b[4 * p + 1], b[4 * p + 2]))
    return yeni / len(iz)


def _gorunur_katmanlar(project) -> list:
    """Tuvalin çizdiği katmanlar, üstten alta: ağaçta görünür mekânsal katmanlar, katman sırasıyla."""
    kok = project.layerTreeRoot()
    return [k for k in kok.layerOrder() if isinstance(k, QgsVectorLayer) and k.isSpatial()
            and kok.findLayer(k.id()) is not None and kok.findLayer(k.id()).isVisible()]


# ---------------------------------------------------------------------------
# Nesneler
# ---------------------------------------------------------------------------
def _kare(i: int):
    x, y = X0 + (i % SUTUN) * ARALIK, Y0 + (i // SUTUN) * ARALIK
    g = QgsGeometry.fromRect(QgsRectangle(x, y, x + KENAR, y + KENAR))
    g.convertToMultiType()
    pay = (KUTU - KENAR) / 2
    return g, QgsRectangle(x - pay, y - pay, x + KENAR + pay, y + KENAR + pay)


def _alan_indeksi(katman, ad: str) -> int:
    return next((i for i, f in enumerate(katman.fields()) if f.name().lower() == ad.lower()), -1)


def _adaylar(tur: str) -> list:
    """Nesneyi çizdiren nitelik adayları: katalog koşulları (dolu olanlar önce), SLD kuralları, koşulsuz."""
    from pln3113_nip.core import nip_birlesik as nb
    satirlar = [json.loads(s["kosullar"]) for s in nb.katalog_satirlari() if s["mpyy_tur"] == tur]
    out, gorulen = [], set()
    for kos in sorted(satirlar, key=lambda k: not k) + list(nb.sld_kosullari(tur).values()) + [{}]:
        anahtar = json.dumps(kos, sort_keys=True)
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            out.append(kos)
    return out


def _gorunur_yap(katman, fid: int, tur: str, kutu) -> bool:
    """Nesne seçimsiz çizilmiyorsa kod alanlarını, çizildiği ilk adaya göre yazar (bir alt kurala girsin)."""
    if _murekkep(_ciz([katman], kutu, 64)) > 0:
        return True
    adaylar = _adaylar(tur)
    adlar = {a for kos in adaylar for a in kos}
    for kos in adaylar:
        degerler = {i: kos.get(a) for a, i in ((a, _alan_indeksi(katman, a)) for a in adlar) if i >= 0}
        if degerler:
            katman.dataProvider().changeAttributeValues({fid: degerler})
        if _murekkep(_ciz([katman], kutu, 64)) > 0:
            return True
    return False


def _vurgu_olc(nesneler) -> tuple:
    """[(tür, katman, fid, kutu, sınır mı)] için seçili çizimde sarı: (zayıf türler, içi örtülen sınırlar)."""
    zayif, ortulen = [], []
    for tur, katman, fid, kutu, sinir in nesneler:
        katman.selectByIds([fid])
        b = _ciz([katman], kutu)
        katman.removeSelection()
        sari = _sari(b)
        if sari < (CEVRE_PX if sinir else AYAK_PX / 2):
            zayif.append(f"{tur} ({sari} px)")
        if sinir and _sari(b, ic=True) > 0:
            ortulen.append(tur)
    return zayif, ortulen


def _secimsiz_farkli(nesneler) -> list:
    """Her nesnenin kutusunda seçimsiz çizim (etiketli, plan ölçeğinde) seçim sembolüyle ve sembolsüz aynı mı;
    farklı olan türler."""
    farkli = []
    for tur, katman, _fid, kutu, _s in nesneler:
        secim = katman.selectionProperties()
        mod = secim.selectionRenderingMode()
        a = _ciz([katman], kutu, etiket=True)
        secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
        b = _ciz([katman], kutu, etiket=True)
        secim.setSelectionRenderingMode(mod)
        if a != b or not _murekkep(a):
            farkli.append(f"{tur} ({_fark(a, b)} px)")
    return farkli


# ---------------------------------------------------------------------------
# Bileşik çizim sahnesi: üst üste binen plan nesneleri
# ---------------------------------------------------------------------------
SAHNE_X, SAHNE_Y = X0, Y0 - 1500.0
SAHNE_KUTU = QgsRectangle(SAHNE_X - 50, SAHNE_Y - 55, SAHNE_X + 250, SAHNE_Y + 245)
# (ad, sınıf, MPYY türü, şekil, iz türü, ek nitelikler). Yol platformu iki ada sırası arasında, kavşak adası
# platformun üstünde; taramalı statü konut adasının, statü sınırı iki adanın üstünde; plan onama sınırı hepsini
# çevreler; örtülmeyen ada hiçbir dolgulu alanla örtüşmez.
SAHNE = (
    ("konut adası (taramalı statü altında)", "alan", "GelismeKonut", ("kare", 0, 0, 100, 100), "alan", {}),
    ("komşu eğitim adası", "alan", "EgitimTesisAlani", ("kare", 100, 0, 200, 100), "alan", {}),
    ("taramalı statü (sit)", "alan", "SitAlanlari", ("kare", 20, 20, 80, 80), "alan", {}),
    ("statü sınırı (önlemli alan)", "alan", "OnlemliAlan", ("kare", 30, -20, 150, 120), "kenar", {}),
    ("kavşak adası", "alan", "AcikYesilAlan", ("kare", 90, 105, 110, 120), "alan", {"KavsakTuru": "Damla adası"}),
    ("platform parçası (kavşak adası altında)", "alan", "DigerYolNesneleri", ("kare", 0, 100, 200, 125), "alan", {}),
    ("plan onama sınırı", "alan", "PlanSiniri", ("kare", -30, -30, 230, 240), "kenar", {}),
    ("örtülmeyen ada", "alan", "MevcutKonut", ("kare", 0, 130, 100, 230), "alan", {}),
    ("ada kenarı", "cizgi", "AdaKenari", ("cizgi", (0, 100), (100, 100)), "cizgi", {}),
    ("yol aksı", "cizgi", "Yolorta", ("cizgi", (0, 112.5), (200, 112.5)), "cizgi", {}),
    ("nokta", "nokta", "OzelKanunlarlaBelirlenenAlan", ("nokta", 150, 50), "nokta", {}),
)
ORTULMEYEN = "örtülmeyen ada"


def _sahne_geometrisi(sekil, x=SAHNE_X, y=SAHNE_Y) -> QgsGeometry:
    if sekil[0] == "kare":
        _t, x0, y0, x1, y1 = sekil
        g = QgsGeometry.fromRect(QgsRectangle(x + x0, y + y0, x + x1, y + y1))
    elif sekil[0] == "cizgi":
        g = QgsGeometry.fromPolylineXY([QgsPointXY(x + a, y + b) for a, b in sekil[1:]])
    else:
        return QgsGeometry.fromPointXY(QgsPointXY(x + sekil[1], y + sekil[2]))
    g.convertToMultiType()
    return g


def _sahne_kur(katmanlar: dict) -> list:
    """Birleşik plana sahneyi kurar. Her nesne önce tek başına bir kutuda çizilene dek kod alanları seçilir
    (_gorunur_yap), sonra sahnedeki yerine taşınır. [(ad, katman, fid, iz türü)]"""
    hazirlik = {"kare": ("kare", 0, 0, KENAR, KENAR), "cizgi": ("cizgi", (0, 50), (KENAR, 50)),
                "nokta": ("nokta", 50, 50)}
    out = []
    for j, (ad, sinif, tur, sekil, iz, ek) in enumerate(SAHNE):
        katman = katmanlar[sinif]
        i = 7 * SUTUN + j  # tür ızgarasının dışında, tek başına bir kutu
        _g, kutu = _kare(i)
        f = QgsFeature(katman.fields())
        f.setGeometry(_sahne_geometrisi(hazirlik[sekil[0]], X0 + (i % SUTUN) * ARALIK, Y0 + (i // SUTUN) * ARALIK))
        f["mpyy_tur"] = tur
        _ok_, eklenen = katman.dataProvider().addFeatures([f])
        fid = eklenen[0].id()
        _gorunur_yap(katman, fid, tur, kutu)
        degerler = {katman.fields().indexOf(a): v for a, v in ek.items() if katman.fields().indexOf(a) >= 0}
        if degerler:
            katman.dataProvider().changeAttributeValues({fid: degerler})
        katman.dataProvider().changeGeometryValues({fid: _sahne_geometrisi(sekil)})
        out.append((ad, katman, fid, iz))
    return out


def _bilesik_olc(katmanlar, ogeler) -> dict:
    """Her öğe tek başına seçilince sahnenin izinde sarı payı: QGIS'in bileşik çizimi (düz), örtülen seçim
    üste çizilince (üstte, tuvalin kancası gibi) ve nesnenin katmanı en üstteyken, onu hiçbir katman örtmezken
    (en üstte, üste çizimle). Ayrıca üste çizilen nesne sayısı ve düz ile üstte çizimin aynı olup olmadığı.
    {ad: (düz, üstte, en üstte, sayı, aynı)}"""
    ms = _ayar(katmanlar, SAHNE_KUTU, 256)
    bos, _ = _isle(ms)
    sonuc = {}
    for ad, katman, fid, iz_turu in ogeler:
        iz = _iz(ms, katman, fid, iz_turu)
        # En üstte: alan nesnesinin katmanı bütün alanların üstünde; noktalar ve çizgiler yine onun üstünde (katman
        # sırası noktalar, çizgiler, alanlar: alanın üstünden geçen çizgi doğru kartografidir, örtme sayılmaz).
        # Statüler adaların üstündedir (alan_kademesi): alan nesnesi kendi kademesinin en üstüne alınır, daha üst
        # kademedeki statüler (birleşik şemada aynı katmanın çizim sırası) yine onun üstünde.
        from pln3113_nip.core.nip_birlesik import alan_kademesi
        from pln3113_nip.core.nip_workspace import MPYY_TYPE_PROPERTY

        def kademe(k):
            return alan_kademesi(k.customProperty(MPYY_TYPE_PROPERTY))
        digerleri = [k for k in katmanlar if k is not katman]
        if katman.geometryType() == Qgis.GeometryType.Polygon:
            alan_mi = [k.geometryType() == Qgis.GeometryType.Polygon for k in digerleri]
            sira = ([k for k, a in zip(digerleri, alan_mi) if not a]
                    + [k for k, a in zip(digerleri, alan_mi) if a and kademe(k) > kademe(katman)] + [katman]
                    + [k for k, a in zip(digerleri, alan_mi) if a and kademe(k) <= kademe(katman)])
        else:
            sira = [katman] + digerleri
        ust_ms = _ayar(sira, SAHNE_KUTU, 256)
        ust_bos, _ = _isle(ust_ms)
        katman.selectByIds([fid])
        duz, _ = _isle(ms)
        ustte, sayi = _isle(ms, ustte=True)
        en_ust, _ = _isle(ust_ms, ustte=True)
        katman.removeSelection()
        sonuc[ad] = (_pay(duz, bos, iz), _pay(ustte, bos, iz), _pay(en_ust, ust_bos, iz), sayi, duz == ustte)
    return sonuc


def _bilesik_dogrula(sonuc: dict, baslik: str) -> None:
    """Her öğe bileşik çizimde, katmanı en üstteyken çizildiği kadar (%80) sarı; dolgulu alan izinin yarısı;
    örtülmeyen seçimde üste çizim yok, harita QGIS'in çizdiği gibi."""
    print("    bilgi (" + baslik + ", düz / üstte / en üstte): " + "; ".join(
        f"{ad}: {d:.2f}/{u:.2f}/{t:.2f}" for ad, (d, u, t, _s, _a) in sonuc.items()))
    zayif = [f"{ad} (üstte {u:.2f}, en üstte {t:.2f})" for ad, (d, u, t, _s, _a) in sonuc.items()
             if t < 0.1 or u < 0.8 * t]
    _ok(f"{baslik}: her seçili nesne bileşik çizimde de görünür ({len(sonuc)} nesne; katmanı en üstteyken "
        "çizildiği kadar sarı)", not zayif, ", ".join(zayif))
    alanlar = [ad for ad, _s, _t, _sk, iz, _e in SAHNE if iz == "alan"]
    zayif_alan = [f"{ad} ({sonuc[ad][1]:.2f})" for ad in alanlar if sonuc[ad][1] < 0.5]
    _ok(f"{baslik}: dolgulu alanın yarısından çoğu sarı (taramalı statü ve kavşak adası altındaki ada dahil)",
        not zayif_alan, ", ".join(zayif_alan))
    d, u, t, sayi, ayni = sonuc[ORTULMEYEN]
    _ok(f"{baslik}: örtülmeyen seçimde üste çizim yok, harita QGIS'in çizdiği gibi", sayi == 0 and ayni,
        f"{sayi} nesne")


def _stil_temiz_mi(gpkg: str) -> bool:
    """GeoPackage'a kayıtlı stillerin hiçbirinde özel seçim sembolü yok."""
    con = sqlite3.connect(gpkg)
    try:
        qml = [r[0] or "" for r in con.execute("SELECT styleQML FROM layer_styles")]
    finally:
        con.close()
    return bool(qml) and not any("CustomSymbol" in q or "pln3113/secim_vurgusu" in q for q in qml)


# ---------------------------------------------------------------------------
# Testler
# ---------------------------------------------------------------------------
def test_birlesik(tmpdir):
    """Birleşik şema: her alan türü, seçimsiz çizim, çizgi/nokta, pafta, hızlı çizim, proje."""
    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import secim_vurgusu as sv
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers

    print("Birleşik şema")
    gpkg = os.path.join(tmpdir, "birlesik.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    project = QgsProject.instance()
    project.clear()
    load_nip_layers(gpkg, project=project)
    alan, cizgi, nokta = (nb.birlesik_katman(s, project) for s in ("alan", "cizgi", "nokta"))
    secim = alan.selectionProperties()
    _ok("yüklenince alan katmanında özel seçim sembolü",
        secim.selectionRenderingMode() == Qgis.SelectionRenderingMode.CustomSymbol
        and bool(alan.customProperty(sv.OZELLIK)), str(alan.customProperty(sv.OZELLIK)))
    sembol = secim.selectionSymbol()
    _ok("sembol: proje seçim renginde düz dolgu, ince koyu kenar",
        sembol.symbolLayer(0).layerType() == "SimpleFill" and sembol.symbolLayer(0).color() == sv.secim_rengi(project)
        and sembol.symbolLayer(0).strokeColor().lightness() < 60, sembol.symbolLayer(0).color().name())
    _ok("çizgi ve nokta katmanına dokunulmaz (sembolleri seçim rengini alır)",
        all(k.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.Default
            and k.customProperty(sv.OZELLIK) is None for k in (cizgi, nokta)))
    sinirlar = set(sv.sinir_turleri())
    _ok("yalnız sınırla çizilen türler ayrıldı (plan onama sınırı dahil, konut ve eğitim değil)",
        "PlanSiniri" in sinirlar and not {"GelismeKonut", "MevcutKonut", "EgitimTesisAlani"} & sinirlar,
        f"{len(sinirlar)} tür")

    # Her alan türünden bir nesne (ve fonksiyonu seçilmemiş), tam stille.
    turler = [ft["name"] for ft in nb.turler("alan")]
    yeni = []
    for i, tur in enumerate(turler + [None]):
        g, _ = _kare(i)
        f = QgsFeature(alan.fields())
        f.setGeometry(g)
        if tur:
            f["mpyy_tur"] = tur
        yeni.append(f)
    ok, eklenen = alan.dataProvider().addFeatures(yeni)
    alan.setRenderer(nb.tam_renderer("alan").clone())
    nesneler, gorunmez = [], []
    for i, (tur, f) in enumerate(zip(turler + [None], eklenen)):
        _, kutu = _kare(i)
        if tur and not _gorunur_yap(alan, f.id(), tur, kutu):
            gorunmez.append(tur)
        nesneler.append((tur or "FONKSİYONU SEÇİLMEMİŞ", alan, f.id(), kutu, tur in sinirlar))
    _ok(f"{len(turler)} alan türünün her biri seçimsiz çizilir", ok and not gorunmez, ", ".join(gorunmez))

    # Kök neden (bilgi): sembol yokken taramalı türlerde seçim rengi resim dolgusunun altında kalır.
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    klasik, _ = _vurgu_olc([n for n in nesneler if not n[4]])
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomSymbol)
    print(f"    bilgi: klasik seçimde {len(klasik)} dolgulu tür sararmıyordu (ör. {', '.join(klasik[:3])})")

    zayif, ortulen = _vurgu_olc(nesneler)
    _ok(f"her türün seçili nesnesi açıkça sarı ({len(nesneler)} nesne; dolgulu türde alanın yarısından çoğu, "
        "sınırda sınır boyunca)", not zayif, ", ".join(zayif[:10]))
    _ok("yalnız sınırla çizilen türün seçimi içini örtmez", not ortulen, ", ".join(ortulen[:10]))

    # Seçimsiz çizim seçim sembolü yokkenkiyle aynı: her türün kutusunda plan ölçeğinde ve bütün plan.
    farkli = _secimsiz_farkli(nesneler)
    _ok(f"seçimsiz çizim piksel piksel aynı, sembolle ve sembolsüz ({len(nesneler)} tür, etiketli)", not farkli,
        ", ".join(farkli[:10]))
    tum = QgsRectangle(X0 - 100, Y0 - 100, X0 + SUTUN * ARALIK, Y0 + 7 * ARALIK)
    katmanlar = [cizgi, nokta, alan]
    once = _ciz(katmanlar, tum, 1024, etiket=True)
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    yoksa = _ciz(katmanlar, tum, 1024, etiket=True)
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomSymbol)
    _ok("bütün plan da aynı (çizgi, nokta, alan)", once == yoksa and _murekkep(once) > 2000,
        f"{_fark(once, yoksa)} piksel farklı")

    # Pafta: düzen haritası seçimi çizmez; sembol paftayı değiştirmez.
    from qgis.core import QgsLayoutExporter
    from pln3113_nip.core import pafta as pf
    _, kutu = _kare(turler.index("GelismeKonut"))
    fid = nesneler[turler.index("GelismeKonut")][2]

    def pafta():
        duzen = pf.pafta_duzeni(project, kutu, 5000, "A3", yatay=False)
        img = QgsLayoutExporter(duzen).renderPageToImage(0, QSize(), 30)
        ptr = img.constBits()
        ptr.setsize(img.sizeInBytes())
        return bytes(ptr)
    p_sembollu = pafta()
    alan.selectByIds([fid])
    p_secili = pafta()
    alan.removeSelection()
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    p_sembolsuz = pafta()
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomSymbol)
    _ok("pafta düzeni aynı (sembolsüz, sembollü, nesne seçiliyken)", p_sembollu == p_sembolsuz == p_secili)

    # Hızlı çizim: renderer değişir, katmanın seçim sembolü sade görünümde de geçerli.
    hc.ac(project)
    sade = hc.acik_mi(alan)
    zayif_sade, _ = _vurgu_olc([n for n in nesneler if n[0] in ("GelismeKonut", "EgitimTesisAlani", "PlanSiniri")])
    hc.kapat(project, daralt=False)
    _ok("hızlı çizimde de seçili ada sarı (konut, eğitim, plan sınırı)",
        sade and not zayif_sade and alan.selectionProperties().selectionRenderingMode()
        == Qgis.SelectionRenderingMode.CustomSymbol, ", ".join(zayif_sade))

    # Tekrar çağrı: kurulu sembol değişmez.
    from qgis.PyQt import sip
    adres = sip.unwrapinstance(alan.selectionProperties().selectionSymbol())
    _ok("tekrar çağrı sembolü değiştirmez", sv.vurgu_uygula(alan, project) and sv.projeye_uygula(project) == 1
        and sip.unwrapinstance(alan.selectionProperties().selectionSymbol()) == adres)
    _ok("e-Plan aktarımına ve çalışma alanının kayıtlı stiline seçim sembolü girmez (birleşik)", _stil_temiz_mi(gpkg))
    alan.setRenderer(nb.tam_renderer("alan").clone())

    # Bileşik çizim: üç plan katmanı ağaç sırasıyla (tuvalin çizdiği gibi), üst üste binen nesnelerle.
    from pln3113_nip.core.plan_araclari import kavsak_alani_tamamla
    kavsak_alani_tamamla(alan)
    cizgi.setRenderer(nb.tam_renderer("cizgi").clone())
    nokta.setRenderer(nb.tam_renderer("nokta").clone())
    ogeler = _sahne_kur({"alan": alan, "cizgi": cizgi, "nokta": nokta})
    _bilesik_dogrula(_bilesik_olc(_gorunur_katmanlar(project), ogeler), "birleşik şema, bileşik çizim")
    return gpkg, nesneler


def test_proje(tmpdir, nesneler):
    """Proje kaydı ve açılışı, eski sürümle kaydedilmiş proje, seçim rengi, kullanıcının seçim görünümü."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import secim_vurgusu as sv

    print("Proje: kayıt, açılış, seçim rengi")
    project = QgsProject.instance()
    alan = nb.birlesik_katman("alan", project)
    lid = alan.id()
    yol = os.path.join(tmpdir, "plan.qgz")
    project.write(yol)
    project.clear()
    project.read(yol)
    alan = project.mapLayer(lid)
    _ok("kaydedilen projede seçim sembolü korunur",
        alan.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.CustomSymbol
        and bool(alan.customProperty(sv.OZELLIK)))

    # Eski sürümle kaydedilmiş proje: seçim sembolü yok; panelin kancası açılışta kurar.
    alan.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    alan.removeCustomProperty(sv.OZELLIK)
    project.write(yol)
    project.clear()
    kanca = sv.SecimVurgusu(project=project)
    project.read(yol)
    alan = project.mapLayer(lid)
    _ok("eski proje açılınca seçim sembolü kurulur, proje kaydedilmemiş sayılmaz",
        alan.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.CustomSymbol
        and bool(alan.customProperty(sv.OZELLIK)) and not project.isDirty())
    tur, _k, fid, kutu, _s = next(n for n in nesneler if n[0] == "GelismeKonut")
    alan.selectByIds([fid])
    sari = _sari(_ciz([alan], kutu))
    _ok("açılan projede seçili konut adası sarı", sari >= AYAK_PX / 2, f"{sari} px")

    # Proje seçim rengi değişince sembol yenilenir.
    project.setSelectionColor(QColor(255, 0, 0))
    kirmizi = _kirmizi(_ciz([alan], kutu))
    renk = alan.selectionProperties().selectionSymbol().symbolLayer(0).color()
    project.setSelectionColor(SARI)
    sari = _sari(_ciz([alan], kutu))
    alan.removeSelection()
    _ok("proje seçim rengi değişince sembol o renge döner (ve geri)",
        renk == QColor(255, 0, 0) and kirmizi >= AYAK_PX / 2 and sari >= AYAK_PX / 2, f"{kirmizi} / {sari} px")
    kanca.coz()
    return lid


def test_resmi(tmpdir, gpkg):
    """Resmî şema (e-Plan aktarımının çıktısı): her alan türü, seçimsiz çizim, hızlı çizim, kullanıcı ve eski QGIS."""
    from pln3113_nip.algorithms.alg_birlesik_disa_aktar import BirlesikDisaAktarAlgorithm
    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core import secim_vurgusu as sv
    from pln3113_nip.core.nip_workspace import MPYY_TYPE_PROPERTY, find_mpyy_layer, load_nip_layers

    print("Resmî şema (e-Plan aktarımı)")
    QgsProject.instance().clear()
    out = os.path.join(tmpdir, "eplan.gpkg")
    alg = BirlesikDisaAktarAlgorithm()
    alg.initAlgorithm()
    res = alg.run({"INPUT": gpkg, "OUTPUT": out}, QgsProcessingContext(), QgsProcessingFeedback())[0]
    _ok("e-Plan aktarımı: 71 tür aktarıldı, stillerinde seçim sembolü yok",
        res["AKTARILAN"] >= 71 and _stil_temiz_mi(out) and _stil_temiz_mi(gpkg), str(res))
    project = QgsProject.instance()
    load_nip_layers(out, project=project)
    mekansal = [k for k in project.mapLayers().values() if isinstance(k, QgsVectorLayer) and k.isSpatial()
                and k.customProperty(MPYY_TYPE_PROPERTY)]
    alanlar = [k for k in mekansal if k.geometryType() == Qgis.GeometryType.Polygon]
    digerleri = [k for k in mekansal if k.geometryType() != Qgis.GeometryType.Polygon]
    resimli = [k for k in alanlar if sv._resim_dolgulu(k.renderer())]
    _ok("taramalı (resim dolgulu) her alan katmanında özel seçim sembolü, ötekilerde yok",
        len(resimli) > 30 and all(bool(k.customProperty(sv.OZELLIK)) == (k in resimli) for k in alanlar),
        f"{len(resimli)}/{len(alanlar)} alan katmanı")
    _ok("resmî çizgi ve nokta katmanlarına dokunulmaz",
        all(k.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.Default for k in digerleri))

    nesneler, gorunmez = [], []
    izgara = QgsRectangle(X0 - 100, Y0 - 100, X0 + SUTUN * ARALIK, Y0 + 6 * ARALIK)  # tür başına bir nesne
    for k in alanlar:
        tur = k.customProperty(MPYY_TYPE_PROPERTY)
        for f in k.getFeatures(QgsFeatureRequest().setFilterRect(izgara)):
            g = f.geometry().boundingBox()
            pay = (KUTU - KENAR) / 2
            kutu = QgsRectangle(g.xMinimum() - pay, g.yMinimum() - pay, g.xMaximum() + pay, g.yMaximum() + pay)
            if not _gorunur_yap(k, f.id(), tur, kutu):
                gorunmez.append(tur)
            # Sembolsüz katmanın stili seçim rengini zaten alır (sınır çizgisi, işaret, yalın dolgu):
            # QGIS'in klasik vurgusu en az nesnenin çevresi kadar sarı.
            nesneler.append((tur, k, f.id(), kutu, not k.customProperty(sv.OZELLIK)))
    _ok("71 alan türünün her biri kendi katmanında seçimsiz çizilir", len(nesneler) == 71 and not gorunmez,
        f"{len(nesneler)} nesne; çizilmeyen: {', '.join(gorunmez)}")
    zayif, _ = _vurgu_olc(nesneler)
    _ok(f"her türün seçili nesnesi açıkça sarı ({len(nesneler)} katman; sembollü katmanda alanın yarısından çoğu, "
        "öbürlerinde klasik vurgu)", not zayif, ", ".join(zayif[:10]))

    farkli = _secimsiz_farkli(nesneler)
    _ok(f"seçimsiz çizim piksel piksel aynı, sembolle ve sembolsüz (resmî şema, {len(nesneler)} tür, etiketli)",
        not farkli, ", ".join(farkli[:10]))
    tum = QgsRectangle(X0 - 100, Y0 - 100, X0 + SUTUN * ARALIK, Y0 + 7 * ARALIK)
    once = _ciz(mekansal, tum, 1024, etiket=True)
    for k in resimli:
        k.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    yoksa = _ciz(mekansal, tum, 1024, etiket=True)
    for k in resimli:
        k.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomSymbol)
    _ok("bütün plan da aynı (resmî şemanın bütün katmanları)", once == yoksa and _murekkep(once) > 2000,
        f"{_fark(once, yoksa)} piksel farklı")

    # Bileşik çizim: resmî şemanın bütün katmanları ağaç sırasıyla; noktalar ve çizgiler alanların üstünde, alanlarda
    # statüler adaların üstünde (1.32).
    ogeler = []
    for ad, _sinif, tur, _sekil, iz, _ek in SAHNE:
        k = find_mpyy_layer(tur, project)
        f = next(k.getFeatures(QgsFeatureRequest().setFilterRect(SAHNE_KUTU).setNoAttributes()), None)
        if f is not None:
            _gorunur_yap(k, f.id(), tur, SAHNE_KUTU)  # resmî stilin bir kuralına girsin
            ogeler.append((ad, k, f.id(), iz))
    _ok(f"sahnenin {len(SAHNE)} nesnesi resmî şemaya aktarıldı", len(ogeler) == len(SAHNE),
        ", ".join(ad for ad, *_r in ogeler))
    sonuc = _bilesik_olc(_gorunur_katmanlar(project), ogeler)
    _bilesik_dogrula(sonuc, "resmî şema, bileşik çizim")
    # Gerçek tuval: üstündeki statünün örttüğü seçili sit alanı (çizgiler artık alanların üstünde, ada kenarı örtülmez).
    _tuval_dogrula(project, next(o for o in ogeler if o[0] == "taramalı statü (sit)"))

    konut = next(n for n in nesneler if n[0] == "GelismeKonut")
    hc.ac(project)
    sade = hc.acik_mi(konut[1])
    zayif_sade, _ = _vurgu_olc([konut, next(n for n in nesneler if n[0] == "MevcutKonut")])
    hc.kapat(project, daralt=False)
    _ok("hızlı çizimde de seçili konut alanı sarı (resmî şema)", sade and not zayif_sade, ", ".join(zayif_sade))

    # Kullanıcının seçim görünümü korunur.
    k = konut[1]
    k.removeCustomProperty(sv.OZELLIK)
    k.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomColor)
    kendi_rengi = not sv.vurgu_uygula(k, project) and (
        k.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.CustomColor)
    k.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    sv.vurgu_uygula(k, project)
    mavi = sv.secim_sembolu(QColor(0, 0, 255))
    k.selectionProperties().setSelectionSymbol(mavi)
    kendi_sembolu = not sv.vurgu_uygula(k, project) and (
        k.selectionProperties().selectionSymbol().symbolLayer(0).color() == QColor(0, 0, 255))
    _ok("kullanıcının seçim rengi ve sembolü korunur", kendi_rengi and kendi_sembolu)

    # QGIS 3.34'ten eski: API yok, hiçbir şey yapılmaz.
    k.selectionProperties().setSelectionRenderingMode(Qgis.SelectionRenderingMode.Default)
    k.removeCustomProperty(sv.OZELLIK)
    asil = sv.destekleniyor
    sv.destekleniyor = lambda: False
    try:
        eski = not sv.vurgu_uygula(k, project) and sv.projeye_uygula(project) == 0
    finally:
        sv.destekleniyor = asil
    _ok("QGIS 3.34'ten eskide hiçbir şey yapılmaz",
        eski and k.selectionProperties().selectionRenderingMode() == Qgis.SelectionRenderingMode.Default
        and k.customProperty(sv.OZELLIK) is None)
    _ok("projeye_uygula yeniden kurar",
        sv.projeye_uygula(project) == len(resimli) and bool(k.customProperty(sv.OZELLIK)))


def _tuval_dogrula(project, oge) -> None:
    """Gerçek tuval: panelin kancası renderComplete'te örtülen seçimi üste çizer."""
    from qgis.gui import QgsMapCanvas
    from pln3113_nip.core import secim_vurgusu as sv
    ad, katman, fid, iz_turu = oge
    katmanlar = _gorunur_katmanlar(project)
    tuval = QgsMapCanvas()
    tuval.resize(256, 256)
    tuval.setCanvasColor(QColor(255, 255, 255))
    tuval.show()
    tuval.setDestinationCrs(katmanlar[0].crs())
    tuval.setLayers(katmanlar)
    tuval.setExtent(SAHNE_KUTU)
    kanca = sv.SecimVurgusu(project=project, canvas=tuval)
    yakalanan = []

    def yakala(boya):
        from qgis.PyQt import sip
        ayar = tuval.mapSettings()  # boyanan, tuvalin harita görüntüsü (QImage; PyQt QPaintDevice verir)
        yakalanan.append((sip.cast(boya.device(), QImage).copy(), ayar.visibleExtent(), ayar.outputSize()))

    tuval.renderComplete.connect(yakala)  # kancadan sonra: üste çizilmiş görüntü
    katman.selectByIds([fid])
    tuval.refresh()  # refreshAllLayers katmanları yeniden yükler, seçimi siler
    bitis = time.monotonic() + 60
    while not yakalanan and time.monotonic() < bitis:
        QgsApplication.processEvents()
        tuval.waitWhileRendering()
    cizilen = kanca.son_cizilen
    kanca.coz()
    tuval.renderComplete.disconnect(yakala)
    if not yakalanan:
        katman.removeSelection()
        _ok(f"gerçek tuval: kanca örtülen seçimi üste çizer ({ad})", False, "tuval çizilmedi")
        return
    img, kapsam, boyut = yakalanan[-1]
    ms = _ayar(katmanlar, kapsam, boyut)
    tek_ms = _ayar([katman], kapsam, boyut)
    tek, _ = _isle(tek_ms, ustte=True)
    katman.removeSelection()
    bos, _ = _isle(ms)
    tek_bos, _ = _isle(tek_ms)
    iz = _iz(ms, katman, fid, iz_turu)
    pay, tek_pay = _pay(_baytlar(img), bos, iz), _pay(tek, tek_bos, iz)
    _ok(f"gerçek tuval: kanca örtülen seçimi üste çizer ({ad})",
        cizilen >= 1 and tek_pay > 0.1 and pay >= 0.8 * tek_pay,
        f"{cizilen} nesne; sarı {pay:.2f}, tek başına {tek_pay:.2f}")
    tuval.hide()
    tuval.deleteLater()


def run_all(tmpdir) -> bool:
    from pln3113_nip.core import secim_vurgusu as sv
    from pln3113_nip.core.eplan_fonts import eplan_fontlarini_yukle
    eplan_fontlarini_yukle()
    if not sv.destekleniyor():
        lyr = QgsVectorLayer("Polygon?crs=EPSG:5253", "x", "memory")
        _ok(f"QGIS {Qgis.QGIS_VERSION}: katman başına seçim sembolü yok, hiçbir şey yapılmaz",
            not sv.vurgu_uygula(lyr) and sv.projeye_uygula() == 0)
    else:
        gpkg, nesneler = test_birlesik(tmpdir)
        test_proje(tmpdir, nesneler)
        test_resmi(tmpdir, gpkg)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-secim-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")  # gerçek tuval sınaması için arayüzlü
        app.initQgis()
    from pln3113_nip.core.nip_checks import register_functions
    register_functions()
    tmpdir = tempfile.mkdtemp(prefix="nip-secim-")
    started = time.monotonic()
    try:
        ok = run_all(tmpdir)
    except Exception:
        import traceback
        traceback.print_exc()
        ok = False
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {time.monotonic() - started:.0f} s - {'PASS' if ok else 'FAIL'}")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

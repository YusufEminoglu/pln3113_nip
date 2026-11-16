# -*- coding: utf-8 -*-
"""QGIS testleri: büyük planda Yol Çiz ve Plan Çiz araçlarının çizgi ve imleç başına işi.

- Çizgiden sonra adalar yeni yolun çevresinde aranır: yerel üretim bütün planın taranmasıyla aynı adaları
  verir (blok bölme, çok blok geçme, çıkmaz, plan sınırında kapanan halka, motorun penceresinden taşan büyük
  halka, kavşak çözümü bölgesi, resmî şema); pencere planın tamamı değildir, okumalar sütunsuzdur.
- Yakalama süzgecinin tazelenmesi ve ada üretimi Kontrol sanal alanını hesaplatmaz (sütunsuz okuma).
- Çizgiden sonra canlı izleyici yolun çevresini bir kez daha kurmaz (kurduğunda da sonuç değişmezdi).
- Yol Çiz: imleç hareketinde dönüşümler önbellekte (KRS değişince unutulur), aks bandı tek güncellemeyle;
  tıklanan nokta, yakalama ve Shift açı kilidi aynı.
- Kavşak çözümü aracı: düğümler araç açılınca bir kez bulunur, seçim dugum_bul ile aynı, yol değişince yenilenir.
- Kavşak / Aks Taşı: gezinmede katman sorgusu yok, aks kümesi katman sorgusuyla aynı, düzenlemede dizin yenilenir.
- İki kavşak aracı: yol katmanının ya da tuvalin KRS'si, dönüşüm bağlamı değişince dönüşümler yenilenir; yol katmanı
  araç etkinken kaldırılınca hata yok, araç boşta kalır.
- Plan araçları: imleç hareketinde katmanlar aranmaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_c_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject,  # noqa: E402
                       QgsVectorLayer, QgsVectorLayerUtils)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
ARALIK = 150.0


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _p(x, y):
    return QgsPointXY(X0 + x, Y0 + y)


# ---------------------------------------------------------------------------
# Sentetik planlar: şablon bir kez kurulur, her koşu kopyasında çalışır
# ---------------------------------------------------------------------------
def _sablon(tmpdir, n, sinir=False, resmi=False):
    """n x n ızgara (ARALIK m), ağ ve adalar kurulmuş GeoPackage; şablon varsa yolu döner."""
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalari_uret
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    ad = f"sablon_{n}{'_s' if sinir else ''}{'_r' if resmi else ''}.gpkg"
    yol = os.path.join(tmpdir, ad)
    if os.path.exists(yol):
        return yol
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    if resmi:
        create_nip_workspace(yol)
    else:
        create_nip_workspace(yol, schema_type="mpyy_birlesik")
    load_nip_layers(yol, project=project)
    from pln3113_nip.core import nip_birlesik as nb
    cizgi = find_mpyy_layer("Yolorta", project) if resmi else nb.birlesik_katman("cizgi", project)
    alanlar = cizgi.fields()
    uzun = (n - 1) * ARALIK + 100
    cizgi.startEditing()
    for i in range(n):
        c = 50 + i * ARALIK
        for pts in ([(-50, c), (uzun, c)], [(c, -50), (c, uzun)]):
            deger = ({alanlar.indexOf("YolTip"): "2DereceYol"} if resmi
                     else {alanlar.indexOf("fonksiyon"): "İKİNCİ DERECE YOL"})
            cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), deger))
    cizgi.commitChanges()
    yol_agini_guncelle()
    if sinir:
        alan = nb.birlesik_katman("alan", project)
        a = alan.fields()
        alan.startEditing()
        alan.addFeature(QgsVectorLayerUtils.createFeature(
            alan, QgsGeometry.fromRect(_line([(-30, -30), (uzun - 20, uzun - 20)]).boundingBox()),
            {a.indexOf("fonksiyon"): "PLAN ONAMA SINIRI", a.indexOf("Pin"): 1.0, a.indexOf("PlanAdi"): "deneme"}))
        alan.commitChanges()
    adalari_uret()
    project.clear()
    QgsApplication.processEvents()
    return yol


_SAYAC = [0]


def _kopya(tmpdir, sablon):
    """Şablonun kopyasını yükler. Dönüş: araç katmanları (MpyyYolCizimAraci.katmanlari_bul)."""
    from pln3113_nip.core.nip_workspace import load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    _SAYAC[0] += 1
    hedef = os.path.join(tmpdir, f"kopya_{_SAYAC[0]}.gpkg")
    shutil.copy(sablon, hedef)
    for ek in ("-wal", "-shm"):
        if os.path.exists(sablon + ek):
            shutil.copy(sablon + ek, hedef + ek)
    load_nip_layers(hedef, project=project)
    return MpyyYolCizimAraci.katmanlari_bul()[0]


class _Bar:
    def __init__(self):
        self.log = []

    def __getattr__(self, ad):
        return lambda *a, **k: self.log.append((ad, a))


def _iface(katmanlar=()):
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtCore import QSize
    canvas = QgsMapCanvas()
    canvas.resize(QSize(1000, 1000))
    bar = _Bar()
    if katmanlar:
        canvas.setDestinationCrs(katmanlar[0].crs())
        canvas.setLayers(list(katmanlar))
        kutu = katmanlar[0].extent()
        for k in katmanlar[1:]:
            kutu.combineExtentWith(k.extent())
        canvas.setExtent(kutu)
        canvas.refresh()

    class _Iface:
        def mapCanvas(self):
            return canvas

        def messageBar(self):
            return bar

        def mainWindow(self):  # noqa: N802
            return None
    return _Iface()


def _olay(canvas, tur, x, y, dugme=None, shift=False):
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, QPoint, Qt
    p = canvas.getCoordinateTransform().transform(_p(x, y))
    turler = {"hareket": QEvent.Type.MouseMove, "bas": QEvent.Type.MouseButtonPress,
              "birak": QEvent.Type.MouseButtonRelease}
    dugme = dugme if dugme is not None else Qt.MouseButton.NoButton
    kip = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
    return QgsMapMouseEvent(canvas, turler[tur], QPoint(int(round(p.x())), int(round(p.y()))), dugme,
                            Qt.MouseButton.NoButton if tur == "hareket" else dugme, kip)


def _bekle(ms):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    d = QEventLoop()
    QTimer.singleShot(ms, d.quit)
    d.exec()


class _Okumalar:
    """Bütün sütunlarla (Kontrol sanal alanı dahil) okuma sayacı: QgsVectorLayer.getFeatures sarılır."""

    def __enter__(self):
        self.tam = 0
        self.istek = 0
        self._ham = vars(QgsVectorLayer)["getFeatures"]  # geri konacak tanımlayıcı (bağlanan yöntem)
        self._asil = QgsVectorLayer.getFeatures
        sayac = self

        def sayan(katman, *args):
            istek = args[0] if args else None
            sayac.istek += 1
            if katman.fields().indexOf("Kontrol") >= 0 and not (
                    isinstance(istek, QgsFeatureRequest) and istek.flags() & QgsFeatureRequest.Flag.SubsetOfAttributes):
                sayac.tam += 1
            return sayac._asil(katman, *args)
        QgsVectorLayer.getFeatures = sayan
        return self

    def __exit__(self, *_):
        QgsVectorLayer.getFeatures = self._ham
        return False


# ---------------------------------------------------------------------------
# C1: çizgiden sonra yerel ada üretimi = bütün planın taranması
# ---------------------------------------------------------------------------
def _alan_anlik(katmanlar):
    """Ada katmanlarının nesneleri: [(tür anahtarı, geometri)] (resmî şemada ara katman da)."""
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.maptools.mpyy_road_tool import resmi_ada_katmanlari
    alan = birlesik_katman("alan", QgsProject.instance())
    katmanlar_ = [alan] if alan is not None else resmi_ada_katmanlari()
    out = []
    for k in katmanlar_:
        adlar = [a for a in ("mpyy_tur", "DigerYolNesneTip", "fonksiyon", "KavsakTuru") if k.fields().indexOf(a) >= 0]
        for f in k.getFeatures():
            out.append(((k.name(),) + tuple(str(f[a]) for a in adlar), QgsGeometry(f.geometry())))
    return out


def _farklar(a, b):
    """Türe göre eşlenen geometriler: (sayı farkları, en büyük simetrik fark m²)."""
    from pln3113_nip.core.mpyy_road import _ortusme
    gruplar = {}
    for k, g in a:
        gruplar.setdefault(k, ([], []))[0].append(g)
    for k, g in b:
        gruplar.setdefault(k, ([], []))[1].append(g)
    sayi, en = {}, 0.0
    for k, (ga, gb) in gruplar.items():
        if len(ga) != len(gb):
            sayi[k] = (len(ga), len(gb))
        kalan = list(gb)
        for g in ga:
            if not kalan:
                break
            j = max(range(len(kalan)), key=lambda i: _ortusme(g, kalan[i]))
            en = max(en, g.symDifference(kalan.pop(j)).area())
    return sayi, en


def _cizgi_kosusu(tmpdir, sablon, pts, yerel=True, hazirlik=(), cozum=None, sil=(), profil=None,
                  hazirlik_profil=None):
    """Şablonun kopyasında Yol Çiz çizgisi (hazırlık çizgileri iki koşuda da yerel). ``profil`` ve
    ``hazirlik_profil``: YolProfili alanları. Dönüş: (anlık, bilgi)."""
    import pln3113_nip.maptools.mpyy_road_tool as mrt
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.mpyy_road import YolProfili
    k = _kopya(tmpdir, sablon)
    if not hasattr(k["Yolorta"], "layer"):
        # Resmî şemada fonksiyonsuz adaların ara katmanı bellektedir (şablonla saklanmaz): önce bütün plan üretilir.
        mrt.adalari_uret()
    if cozum is not None:
        kc.cozum_ata(cozum[0], _p(*cozum[1]), dict(kc.DONEL_VARSAYILAN) if cozum[0] == kc.DONEL else None)
    if sil:
        from pln3113_nip.core.nip_birlesik import birlesik_katman
        alan = birlesik_katman("alan", QgsProject.instance())
        idler = [f.id() for f in alan.getFeatures() if not f["mpyy_tur"]
                 and any(f.geometry().contains(QgsGeometry.fromPointXY(_p(x, y))) for x, y in sil)]
        alan.startEditing()
        alan.deleteFeatures(idler)
        alan.commitChanges()
    iface = _iface([getattr(k["Yolorta"], "layer", k["Yolorta"])])
    arac = mrt.MpyyYolCizimAraci(iface, YolProfili(**(hazirlik_profil or {})))
    arac.activate()
    for h in hazirlik:
        arac.noktalar = [_p(x, y) for x, y in h]
        arac._bitir()
    arac.profil = YolProfili(**(profil or {}))
    bilgi = {}
    asil_uret, asil_cekirdek = mrt.adalari_uret, mrt.ada_cekirdegi

    def uret(*a, **kw):
        r = asil_uret(*a, **kw)
        bilgi.update(r)
        return r
    mrt.adalari_uret = uret
    if not yerel:
        mrt.ada_cekirdegi = lambda *a, **kw: None
    try:
        arac.noktalar = [_p(x, y) for x, y in pts]
        arac._bitir()
    finally:
        mrt.adalari_uret, mrt.ada_cekirdegi = asil_uret, asil_cekirdek
    bilgi["hata"] = [x for x in iface.messageBar().log if x[0] in ("pushCritical", "pushWarning")]
    sonuc = _alan_anlik(k)
    arac.deactivate()
    return sonuc, bilgi


def test_yerel_adalar(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    print("Çizgiden sonra yerel ada üretimi = bütün planın taranması")
    a = ARALIK
    s6 = _sablon(tmpdir, 6)  # 6 x 6 yol, 25 blok (72 ha): pencere planın küçük bir parçası kalır
    ust = 5 * a + 100  # dikey yolların üst ucu
    senaryolar = [
        ("yol bloğu böler", s6, dict(pts=[(50 + 2.5 * a, 50 + 2 * a), (50 + 2.5 * a, 50 + 3 * a)])),
        ("yol üç bloğu geçer", s6, dict(pts=[(50 + 1.5 * a, 50), (50 + 1.5 * a, 50 + 3 * a)])),
        ("çıkmaz yol", s6, dict(pts=[(50 + 3.5 * a, 50 + 3 * a), (50 + 3.5 * a, 50 + 3.6 * a)])),
        ("dönüş cepli çıkmaz yol", s6, dict(profil={"donus_cebi": 9.0},
                                           pts=[(50 + 3.5 * a, 50 + 3 * a), (50 + 3.5 * a, 50 + 3.6 * a)])),
        ("cepli çıkmaza bağlanan yol (cep kalkar)", s6, dict(
            hazirlik_profil={"donus_cebi": 9.0}, hazirlik=[[(50 + 1.5 * a, 50 + a), (50 + 1.5 * a, 50 + 1.6 * a)]],
            pts=[(50 + 1.5 * a, 50 + 1.6 * a), (50 + 1.5 * a, 50 + 2 * a)])),
        # Motorun penceresinden taşan 25 ha'lık yeni blok yalnız çizgi sonrası ada üretimiyle bulunur.
        ("büyük halka kapanır (yeni ada)", s6, dict(
            hazirlik=[[(50, ust), (50, ust + 300)], [(50 + 5 * a, ust), (50 + 5 * a, ust + 300)],
                      [(50, ust + 300), (350, ust + 300)], [(50 + 5 * a, ust + 300), (450, ust + 300)]],
            pts=[(350, ust + 300), (450, ust + 300)])),
        ("kavşak çözümü (dönel) bölgesinde yol", s6, dict(
            cozum=(kc.DONEL, (50 + 2 * a, 50 + 2 * a)),
            pts=[(50 + 2 * a, 50 + 2 * a + 30), (50 + 2.6 * a, 50 + 2 * a + 30)])),
        ("bölünen bloğun adası silinmiş", s6, dict(sil=[(50 + 2.5 * a, 50 + 2.5 * a)],
                                                   pts=[(50 + 2.5 * a, 50 + 2 * a), (50 + 2.5 * a, 50 + 3 * a)])),
        ("plan sınırında halka kapanır", _sablon(tmpdir, 6, sinir=True),
         dict(pts=[(50 + a, 10.0), (50 + 2 * a, 10.0)])),
        ("resmî şema: yol bloğu böler", _sablon(tmpdir, 3, resmi=True),
         dict(pts=[(50 + 0.5 * a, 50), (50 + 0.5 * a, 50 + a)])),
    ]
    for ad, sablon, s in senaryolar:
        yerel, by = _cizgi_kosusu(tmpdir, sablon, yerel=True, **s)
        tam, bt = _cizgi_kosusu(tmpdir, sablon, yerel=False, **s)
        sayi, fark = _farklar(yerel, tam)
        pencere = by.get("pencere")
        yerel_mi = pencere is not None
        _ok(f"{ad}: yerel adalar tam taramayla aynı (eklenen {by.get('eklenen')}/{bt.get('eklenen')}), "
            "pencere planın tamamı değil",
            not sayi and fark < 1e-3 and by.get("eklenen") == bt.get("eklenen") and yerel_mi
            and bt.get("pencere") is None and not by["hata"] and not bt["hata"],
            f"sayı farkı {sayi}, simetrik fark {fark:.1e} m², pencere "
            f"{'yok' if pencere is None else f'{pencere.width():.0f}x{pencere.height():.0f} m'}"
            f" {by['hata']}{bt['hata']}")
        if ad.startswith("büyük halka"):
            _ok("büyük halka: yeni blok ikisinde de fonksiyonsuz ada olur", by.get("eklenen") == 1,
                str(by.get("eklenen")))


def _platform_ve_adalar():
    """(tür -> platform birleşimi, fonksiyonsuz ve kullanımlı adalar) birleşik şemada."""
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    alan = birlesik_katman("alan", QgsProject.instance())
    tur, adalar = {}, []
    for f in alan.getFeatures():
        if f["mpyy_tur"] == "DigerYolNesneleri":
            tur.setdefault(str(f["DigerYolNesneTip"]), []).append(f.geometry())
        else:
            adalar.append((str(f["mpyy_tur"]), QgsGeometry(f.geometry())))
    return {k: QgsGeometry.unaryUnion(v) for k, v in tur.items()}, adalar


def test_izleyici_ikinci_kurma(tmpdir):
    """Yol Çiz çizgisinden sonra canlı izleyici çevreyi bir kez daha kurmaz (katman kaydedilirken yeni aksın
    geçici fid'i silinmiş görünüyordu); o kurma sonucu değiştirmezdi."""
    import pln3113_nip.maptools.mpyy_road_tool as mrt
    import pln3113_nip.maptools.yol_agi_izleyici as yai
    from pln3113_nip.core.mpyy_road import YolProfili, yari_genislik
    print("Çizgiden sonra canlı izleyici")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    izleyici = yai.YolAgiIzleyici(gecikme_ms=50)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    arac = mrt.MpyyYolCizimAraci(_iface([k["Yolorta"].layer]), YolProfili())
    arac.activate()
    a = ARALIK
    aks = _line([(50 + 1.5 * a, 50 + a), (50 + 1.5 * a, 50 + 2 * a)])
    arac.noktalar = [QgsPointXY(p) for p in aks.asPolyline()]
    arac._bitir()
    _bekle(600)
    _ok("çizgiden sonra izleyici ağı yeniden kurmaz", not gelen, str(len(gelen)))
    izleyici.etkin(False)
    once_t, once_a = _platform_ve_adalar()
    # İzleyicinin kuracağı: yeni aksın eski hali (geçici fid) değişmiş sayılır, çevresi kurulur.
    yai.yol_agini_guncelle(eski={-1: (QgsGeometry(aks), yari_genislik(YolProfili()))})
    sonra_t, sonra_a = _platform_ve_adalar()
    fark = {t: round(once_t[t].symDifference(sonra_t[t]).area(), 3) for t in set(once_t) & set(sonra_t)}
    sayi, ada_fark = _farklar(once_a, sonra_a)
    _ok("o ikinci kurma platformu ve adaları değiştirmezdi (simetrik fark < 0,05 m²)",
        set(once_t) == set(sonra_t) and all(v < 0.05 for v in fark.values()) and not sayi and ada_fark < 0.05,
        f"platform {fark}, ada sayı farkı {sayi}, ada farkı {ada_fark:.3f}")
    arac.deactivate()


def test_yerel_sinir(tmpdir):
    """Pencerenin dışındaki eksik ada (ör. elle silinmiş) çizgi sonrası üretilmez; Adaları oluştur üretir."""
    from pln3113_nip.maptools.mpyy_road_tool import adalari_uret
    print("Pencerenin dışındaki eksik ada")
    a = ARALIK
    _yerel, by = _cizgi_kosusu(tmpdir, _sablon(tmpdir, 6), pts=[(50 + 0.5 * a, 50), (50 + 0.5 * a, 50 + a)],
                               sil=[(50 + 4.5 * a, 50 + 4.5 * a)])
    _ok("uzaktaki silinmiş ada yolun penceresinde değil: çizgi sonrası üretilmez", by.get("eklenen") == 0
        and by.get("pencere") is not None, str(by.get("eklenen")))
    _ok("Adaları oluştur (bütün plan) silinen adayı yeniden üretir", adalari_uret()["eklenen"] == 1)


def test_sutunsuz_okumalar(tmpdir):
    """Ada üretimi ve yakalama süzgeci Kontrol sanal alanını hesaplatmaz (bütün sütunlu okuma yok)."""
    import pln3113_nip.core.nip_birlesik as nb
    import pln3113_nip.maptools.mpyy_road_tool as mrt
    from pln3113_nip.core.mpyy_road import YolProfili
    print("Sütunsuz okumalar")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    iface = _iface([k["Yolorta"].layer])
    arac = mrt.MpyyYolCizimAraci(iface, YolProfili())
    arac.activate()
    with _Okumalar() as o:
        arac._yollari_tazele()
    _ok("yakalama süzgeci tazelenirken bütün sütunlu okuma yok (önce bayrak, sonra sütun süzgeci)",
        o.tam == 0 and arac._suzgec.idler, f"{o.tam} bütün sütunlu okuma, {len(arac._suzgec.idler)} aks")
    asil = nb.lejant_daralt
    nb.lejant_daralt = lambda katman: 0  # lejant daraltma bu sayımın dışında (başka iş)
    try:
        cekirdek = mrt.ada_cekirdegi(_line([(50 + 1.5 * ARALIK, 50 + ARALIK), (50 + 1.5 * ARALIK, 50 + 2 * ARALIK)]),
                                     YolProfili())
        with _Okumalar() as o:
            yerel = mrt.adalari_uret(secimle=False, yerel=cekirdek)
        yerel_tam = o.tam
        with _Okumalar() as o:
            tam = mrt.adalari_uret()
    finally:
        nb.lejant_daralt = asil
    _ok("çizgi sonrası (yerel) ve Adaları oluştur (bütün plan) ada üretimi bütün sütunlarla okumaz",
        yerel_tam == 0 and o.tam == 0 and yerel["pencere"] is not None and tam["pencere"] is None,
        f"yerel {yerel_tam}, tam {o.tam}")
    arac.deactivate()


# ---------------------------------------------------------------------------
# C2: Yol Çiz imleç hareketi
# ---------------------------------------------------------------------------
def test_yol_ciz_hareket(tmpdir):
    import pln3113_nip.maptools.mpyy_road_tool as mrt
    from qgis.core import QgsCoordinateReferenceSystem
    from qgis.PyQt.QtCore import Qt
    from pln3113_nip.core.mpyy_road import YolProfili
    print("Yol Çiz: imleç hareketinde dönüşümler önbellekte, lastik bant tek güncellemeyle")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    iface = _iface([k["Yolorta"].layer])
    canvas = iface.mapCanvas()
    arac = mrt.MpyyYolCizimAraci(iface, YolProfili(), mrt.YUVARLAK, 30.0)
    canvas.setMapTool(arac)
    arac._yakalama.setEnableSnappingForInvisibleFeature(True)
    for x, y in ((80, 60), (300, 60), (300, 300)):
        arac.canvasPressEvent(_olay(canvas, "bas", x, y, Qt.MouseButton.LeftButton))
    ilk = arac._donusum_cifti()
    for i in range(20):
        arac.canvasMoveEvent(_olay(canvas, "hareket", 310 + i, 320 + i))
    _ok("20 harekette dönüşümler bir kez kurulur (önbellekteki aynı nesneler)",
        arac._donusum_cifti() is ilk and arac._donusumler is ilk)
    beklenen = QgsGeometry.fromPolylineXY(arac._aks_noktalari(arac.noktalar + [arac._imlec]))
    _ok("aks lastik bandı yuvarlatılmış aksın kendisi; platform önizlemesi her harekette çizilir",
        arac.rb_aks.asGeometry().equals(beklenen) and arac.rb_onizleme.asGeometry().area() > 0,
        f"{arac.rb_aks.asGeometry().constGet().nCoordinates()} / {beklenen.constGet().nCoordinates()} köşe")
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
    _ok("tuvalin KRS'si değişince dönüşümler unutulur", arac._donusumler is None)
    canvas.setDestinationCrs(k["Yolorta"].crs())
    # Tıklanan nokta: yakalama ve Shift açı kilidi hareketteki imleçle aynı.
    for shift in (False, True):
        e = _olay(canvas, "bas", 50 + ARALIK + 0.6, 380, Qt.MouseButton.LeftButton, shift=shift)
        dogrudan = arac._nokta(e)
        arac.canvasMoveEvent(_olay(canvas, "hareket", 50 + ARALIK + 0.6, 380, shift=shift))
        _ok(f"{'Shift açı kilidi' if shift else 'yakalama'}: hareketin noktası tıklamanınkiyle aynı",
            arac._imlec is not None and arac._imlec.distance(dogrudan) < 1e-9, f"{arac._imlec} {dogrudan}")
    arac.canvasPressEvent(_olay(canvas, "bas", 50 + ARALIK + 0.6, 380, Qt.MouseButton.LeftButton))
    _ok("tıklanan nokta aksa yakalanır (x = aks)", abs(arac.noktalar[-1].x() - X0 - 50 - ARALIK) < 1e-6,
        f"{arac.noktalar[-1].x() - X0:.3f}")
    arac._temizle()
    canvas.unsetMapTool(arac)
    _ok("araç bırakılınca sinyallerden çözülür, dönüşümler unutulur", not arac._bagli and arac._donusumler is None)


# ---------------------------------------------------------------------------
# C3: Kavşak çözümü aracı
# ---------------------------------------------------------------------------
def test_kavsak_cozumu_araci(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.kavsak_cozumu_tool import KavsakCozumuAraci
    print("Kavşak çözümü aracı: düğüm dizini")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    yolorta = k["Yolorta"]
    iface = _iface([yolorta.layer])
    canvas = iface.mapCanvas()
    say = [0]
    asil = kc.dugumler

    def dugumler(*a, **kw):
        say[0] += 1
        return asil(*a, **kw)
    kc.dugumler = dugumler
    try:
        arac = KavsakCozumuAraci(iface, kc.SAG_GIRIS_CIKIS)
        canvas.setMapTool(arac)
        acilis = say[0]
        noktalar = [(50 + i * 37.0 % 460 - 20, 50 + (i * 53.0) % 460 - 20) for i in range(60)]
        tol = max(15.0, canvas.mapUnitsPerPixel() * 12)
        hareket, ayni, gorunur = 0, 0, 0
        for x, y in noktalar:
            e = _olay(canvas, "hareket", x, y)
            once = say[0]
            arac.canvasMoveEvent(e)
            bulunan = arac._dugum(e.mapPoint())[1]
            hareket += say[0] - once
            gorunur += arac.isaret.isVisible()
            beklenen = kc.dugum_bul(yolorta, e.mapPoint(), tol)  # her çağrıda bütün düğümler (karşılaştırma)
            ayni += (beklenen is None and bulunan is None) or (
                beklenen is not None and bulunan is not None and beklenen.distance(bulunan) < 1e-9)
        _ok("düğümler araç açılınca bir kez bulunur, 60 harekette yeniden hesaplanmaz",
            acilis == 1 and hareket == 0, f"açılış {acilis}, hareketlerde {hareket}")
        _ok("60 noktada seçilen düğüm dugum_bul ile aynı", ayni == 60 and gorunur > 0, f"{ayni}/60, görünen {gorunur}")
        say[0] = 0
        alt = yolorta.layer
        alt.startEditing()
        f = next(f for f in yolorta.getFeatures())
        alt.changeGeometry(f.id(), QgsGeometry(f.geometry()))
        arac.canvasMoveEvent(_olay(canvas, "hareket", 50, 50))
        arac.canvasMoveEvent(_olay(canvas, "hareket", 52, 51))
        alt.rollBack()
        _ok("yol katmanı değişince düğümler bir kez yeniden bulunur", say[0] == 1, str(say[0]))
        canvas.unsetMapTool(arac)
        _ok("araç bırakılınca katman sinyallerinden çözülür", arac._iz.katman is None and arac._dugumler is None)
    finally:
        kc.dugumler = asil


# ---------------------------------------------------------------------------
# C4: Kavşak / Aks Taşı gezinme
# ---------------------------------------------------------------------------
def test_kavsak_tasi_gezinme(tmpdir):
    from pln3113_nip.maptools.kavsak_tasi_tool import KavsakTasimaAraci
    print("Kavşak / Aks Taşı: gezinmede aks dizini")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    iface = _iface([k["Yolorta"].layer])
    canvas = iface.mapCanvas()
    arac = KavsakTasimaAraci(iface)
    canvas.setMapTool(arac)
    arac.canvasMoveEvent(_olay(canvas, "hareket", 0, 0))  # dizin kurulur
    with _Okumalar() as o:
        for i in range(50):
            arac.canvasMoveEvent(_olay(canvas, "hareket", 30 + i * 9.0, 45 + i * 7.0))
    _ok("50 gezinme hareketinde katman sorgusu yok", o.istek == 0, str(o.istek))
    ayni = 0
    for i in range(50):
        nokta, tol = QgsPointXY(X0 + 40 + i * 9.1, Y0 + 47 + i * 7.3), 12.0
        a, b = arac._yakin_akslar(nokta, tol), arac._yakin_akslar_dizinden(nokta, tol)
        ayni += set(a) == set(b) and all(a[f].equals(b[f]) for f in a)
    _ok("dizinden bulunan akslar katman sorgusuyla aynı (50 nokta)", ayni == 50, f"{ayni}/50")
    alt = k["Yolorta"].layer
    alt.startEditing()
    f = next(iter(k["Yolorta"].getFeatures()))
    alt.changeGeometry(f.id(), _line([(-50, 50), (200, 70), (500, 50)]))
    ok = arac._dizin is None
    nokta = QgsPointXY(X0 + 200, Y0 + 69)
    a, b = arac._yakin_akslar(nokta, 5.0), arac._yakin_akslar_dizinden(nokta, 5.0)
    alt.rollBack()
    _ok("aks değişince dizin unutulur, yeni geometriyle kurulur", ok and set(a) == set(b) and f.id() in b
        and b[f.id()].equals(a[f.id()]), f"{ok} {sorted(a)} {sorted(b)}")
    canvas.unsetMapTool(arac)
    _ok("araç bırakılınca katman sinyallerinden çözülür", arac._iz.katman is None and arac._dizin is None)


def _hedef_krs(arac, tasi):
    """Aracın harita -> katman dönüşümünün hedef KRS'si."""
    return (arac._katmana() if tasi else arac._donusum(arac._yolorta())).destinationCrs()


def _kavsak_araci_krs_ve_silme(tmpdir, tasi):
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransformContext
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import Qt
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.kavsak_cozumu_tool import KavsakCozumuAraci
    from pln3113_nip.maptools.kavsak_tasi_tool import KavsakTasimaAraci
    ad = "Kavşak / Aks Taşı" if tasi else "Kavşak çözümü"
    proje = QgsProject.instance()
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    cizgi = k["Yolorta"].layer
    iface = _iface([cizgi])
    canvas = iface.mapCanvas()
    arac = KavsakTasimaAraci(iface) if tasi else KavsakCozumuAraci(iface, kc.SAG_GIRIS_CIKIS)
    canvas.setMapTool(arac)
    arac.canvasMoveEvent(_olay(canvas, "hareket", 200, 200))  # önbellekler kurulur
    eski = cizgi.crs()
    yeni = QgsCoordinateReferenceSystem("EPSG:5253" if eski.authid() != "EPSG:5253" else "EPSG:5254")
    once = _hedef_krs(arac, tasi)
    cizgi.setCrs(yeni)
    dizin_bos = arac._dizin is None if tasi else arac._dugumler is None
    _ok(f"{ad}: yol katmanının KRS'si değişince dönüşüm yeni KRS'ye, dizin yeniden kurulur",
        once == eski and _hedef_krs(arac, tasi) == yeni and dizin_bos,
        f"{once.authid()} -> {_hedef_krs(arac, tasi).authid()}")
    cizgi.setCrs(eski)
    _hedef_krs(arac, tasi)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
    unutuldu = (arac._donusumler is None) if tasi else (arac._donusumler == {})
    kaynak = (arac._katmana() if tasi else arac._donusum(arac._yolorta())).sourceCrs().authid()
    _ok(f"{ad}: tuvalin KRS'si değişince dönüşümler unutulur, yenisi tuvalin KRS'sinden",
        unutuldu and kaynak == "EPSG:3857", kaynak)
    canvas.setDestinationCrs(eski)
    _hedef_krs(arac, tasi)
    baglam = proje.transformContext()
    degisik = QgsCoordinateTransformContext(baglam)
    degisik.addCoordinateOperation(QgsCoordinateReferenceSystem("EPSG:4326"),
                                   QgsCoordinateReferenceSystem("EPSG:3857"), "+proj=noop")
    proje.setTransformContext(degisik)
    _ok(f"{ad}: projenin dönüşüm bağlamı değişince dönüşümler unutulur",
        (arac._donusumler is None) if tasi else (arac._donusumler == {}))
    proje.setTransformContext(baglam)
    # Yol katmanı araç etkinken kaldırılır (silinir): willBeDeleted yayılırken bağ çözülmez, araç boşta kalır.
    hatalar = []
    eski_kanca = sys.excepthook
    sys.excepthook = lambda _tur, deger, _iz: hatalar.append(deger)
    try:
        proje.removeMapLayer(cizgi.id())
        QgsApplication.processEvents()
        silindi = sip.isdeleted(cizgi)
        for i in range(5):
            arac.canvasMoveEvent(_olay(canvas, "hareket", 200 + i, 200))
        if tasi:
            arac.canvasPressEvent(_olay(canvas, "bas", 200, 200, Qt.MouseButton.LeftButton))
            bos = arac.yolorta is None and arac._hedef is None
        else:
            bos = arac._dugum(_p(200, 200)) == (None, None) and not arac.isaret.isVisible()
        birakildi = arac._iz.katman is None
        canvas.unsetMapTool(arac)
    finally:
        sys.excepthook = eski_kanca
    _ok(f"{ad}: yol katmanı kaldırılınca hata yok, araç boşta, katman bırakıldı; araç bırakılınca bağlar çözülür",
        silindi and bos and birakildi and not hatalar and not arac._iz._proje_baglari,
        f"silindi {silindi}, boşta {bos}, bırakıldı {birakildi}, hatalar {hatalar}")


def test_kavsak_araclari_krs_ve_silme(tmpdir):
    """Kavşak çözümü ve Kavşak / Aks Taşı etkinken yol katmanının ya da tuvalin KRS'si, dönüşüm bağlamı değişince
    dönüşümler yenilenir; yol katmanı projeden kaldırılınca araç hata vermeden boşta kalır, bırakılınca çözülür."""
    print("Kavşak araçları: KRS değişince dönüşümler, yol katmanı kaldırılınca bağlar")
    for tasi in (True, False):
        _kavsak_araci_krs_ve_silme(tmpdir, tasi)


# ---------------------------------------------------------------------------
# C5: Plan araçları imleç hareketi
# ---------------------------------------------------------------------------
def test_plan_araclari_hareket(tmpdir):
    import pln3113_nip.maptools.mpyy_road_tool as mrt
    from qgis.PyQt.QtCore import Qt
    from pln3113_nip.maptools.plan_araclari_tool import PlanAraci
    print("Plan araçları: imleç hareketinde katmanlar aranmaz")
    k = _kopya(tmpdir, _sablon(tmpdir, 4))
    iface = _iface([k["Yolorta"].layer])
    canvas = iface.mapCanvas()
    say = [0]
    asil = mrt.MpyyYolCizimAraci.katmanlari_bul

    def bul(*a, **kw):
        say[0] += 1
        return asil(*a, **kw)
    mrt.MpyyYolCizimAraci.katmanlari_bul = staticmethod(bul)
    try:
        for kod in ("mesafe", "alan", "ada_bol"):
            arac = PlanAraci(iface, kod)
            mesajlar = []
            arac.mesaj.connect(mesajlar.append)
            canvas.setMapTool(arac)
            for x, y in ((60, 60), (200, 80), (260, 200)):
                arac.canvasReleaseEvent(_olay(canvas, "birak", x, y, Qt.MouseButton.LeftButton))
            say[0] = 0
            for i in range(40):
                arac.canvasMoveEvent(_olay(canvas, "hareket", 300 + i * 3, 260 + i * 2))
            _ok(f"{kod}: 40 harekette katmanlar en çok bir kez aranır", say[0] <= 1, str(say[0]))
            if kod == "mesafe":
                pts = [arac._plana(n) for n in arac.noktalar] + [arac._plana(QgsPointXY(_olay(
                    canvas, "hareket", 300 + 39 * 3, 260 + 39 * 2).mapPoint()))]
                toplam = sum(a.distance(b) for a, b in zip(pts, pts[1:], strict=False))
                _ok("mesafe ölç: canlı ölçü aynı", mesajlar and abs(float(mesajlar[-1].split()[1]) - toplam) < 0.01,
                    f"{mesajlar[-1:]} {toplam:.2f}")
            canvas.unsetMapTool(arac)
    finally:
        mrt.MpyyYolCizimAraci.katmanlari_bul = staticmethod(asil)


def run_all(tmpdir):
    print("=" * 60)
    print("PLN3113 NİP: Yol Çiz ve Plan Çiz araçlarında çizgi ve imleç başına iş")
    print("=" * 60)
    test_sutunsuz_okumalar(tmpdir)
    test_yerel_adalar(tmpdir)
    test_yerel_sinir(tmpdir)
    test_izleyici_ikinci_kurma(tmpdir)
    test_yol_ciz_hareket(tmpdir)
    test_kavsak_cozumu_araci(tmpdir)
    test_kavsak_tasi_gezinme(tmpdir)
    test_kavsak_araclari_krs_ve_silme(tmpdir)
    test_plan_araclari_hareket(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perfc-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    from pln3113_nip.core.nip_checks import register_functions
    register_functions()
    tmpdir = tempfile.mkdtemp(prefix="nip-perfc-")
    try:
        return run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

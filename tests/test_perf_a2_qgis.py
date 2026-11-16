# -*- coding: utf-8 -*-
"""QGIS testleri: Kontrol sanal alanının nesne başına maliyeti (birleşik şema).

- Artımlı dizin, rastgele bir düzenleme dizisinden (taşıma, ekleme, silme, tür değişimi, geri alma,
  yineleme, toplu geri alma, kaydetme, geometriyi boşaltma) sonra her adımda baştan kurulan dizinle
  aynıdır: geometri, değer, aday kümeleri ve ilk yöntemin aday sırası.
- Kontrol metni her adımda, her nesnede ilk yöntemle birebir aynıdır. İlk yöntem burada eski
  işlevlerin dizini her değerlendirmede baştan kuran kopyası ve yerleşik aggregate / get_feature'dır
  (büyük platform, %90 eşiğindeki aks, çok etiketli çakışma, boş ve geometrisiz nesne, düzenlenen,
  silinen ve çok parçalı plan sınırı dahil).
- Bir düzenleme adımında katman baştan okunmaz, yalnız değişen nesne okunur; plan sınırı dışındaki
  nesnelerin düzenlenmesi sınır önbelleğini, katalog okumaları katalog önbelleğini yenilemez.
- Ana iş parçacığı dışında Kontrol eskisi gibidir: çakışma ve platform maddeleri atlanır, plan sınırı
  ve katalog maddeleri yerleşik işlevlerle hesaplanır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_a2_qgis
"""
from __future__ import annotations

import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayerFeatureSource,
    QgsVectorLayerUtils,
    qgsfunction,
)
from qgis.PyQt.QtCore import QThread  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
FONKSIYONLAR = ["GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)", "EĞİTİM ALANI", "KENT ORMANI",
                "TEKNİK ALTYAPI ALANI", "1.DERECE ARKEOLOJİK SİT ALANI", "SAĞLIK ALANI", "TAŞIT YOLU",
                "BİLİNMEYEN FONKSİYON"]


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _text(v):
    return "" if v is None or (hasattr(v, "isNull") and v.isNull()) else str(v)


def _rect(x0, y0, x1, y1):
    g = QgsGeometry.fromRect(QgsRectangle(X0 + x0, Y0 + y0, X0 + x1, Y0 + y1))
    g.convertToMultiType()
    return g


def _serit(x0, y0, x1, y1, adim=2.0):
    """Köşesi bol dikdörtgen (ağ boyu platform gibi büyük geometri yolunu sınar)."""
    n, m = max(1, int((x1 - x0) / adim)), max(1, int((y1 - y0) / adim))
    pts = [QgsPointXY(X0 + x0 + i * (x1 - x0) / n, Y0 + y0) for i in range(n)]
    pts += [QgsPointXY(X0 + x1, Y0 + y0 + j * (y1 - y0) / m) for j in range(m)]
    pts += [QgsPointXY(X0 + x1 - i * (x1 - x0) / n, Y0 + y1) for i in range(n)]
    pts += [QgsPointXY(X0 + x0, Y0 + y1 - j * (y1 - y0) / m) for j in range(m)]
    g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
    g.convertToMultiType()
    return g


def _line(*pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


# ---------------------------------------------------------------------------
# İlk yöntem (kehanet): eski işlevlerin dizini her değerlendirmede baştan kuran kopyası
# ---------------------------------------------------------------------------
def _eski_dizin(layer, attribute):
    request = QgsFeatureRequest()
    if attribute:
        request.setSubsetOfAttributes([attribute], layer.fields())
    else:
        request.setNoAttributes()
    index, geoms, values = QgsSpatialIndex(), {}, {}
    for feature in layer.getFeatures(request):
        if not feature.hasGeometry() or feature.geometry().isEmpty():
            continue  # eski kod boş geometride QGIS'i çökertiyordu (dizine ters kutu)
        geom = feature.geometry()
        if not geom.isGeosValid():
            geom = geom.makeValid()
        geoms[feature.id()] = geom
        if attribute:
            values[feature.id()] = feature.attribute(attribute)
        index.addFeature(feature.id(), geom.boundingBox())
    return index, geoms, values


@qgsfunction(args="auto", group="PLN3113 test", usesgeometry=True, referenced_columns=["mpyy_tur"],
             handlesnull=True, register=False)
def nip_test_cakisma_tur(layer_id, mosaic_csv, feature, parent):
    from pln3113_nip.core.nip_checks import MIN_OVERLAP_AREA, _main_thread_layer, _tur_adi
    turler = set(str(mosaic_csv).split(","))
    kendi = feature.attribute("mpyy_tur") if feature is not None else None
    if kendi not in turler:
        return []
    geom = _eski_kaynak(feature)
    layer = _main_thread_layer(layer_id)
    if geom is None or layer is None:
        return []
    index, geoms, values = _eski_dizin(layer, "mpyy_tur")
    engine = QgsGeometry.createGeometryEngine(geom.constGet())
    engine.prepareGeometry()
    found = []
    for fid in index.intersects(geom.boundingBox()):
        if fid == feature.id() or values.get(fid) not in turler:
            continue
        other = geoms.get(fid)
        if other is None or not engine.intersects(other.constGet()):
            continue
        if geom.intersection(other).area() >= MIN_OVERLAP_AREA:
            tur = values[fid]
            label = "aynı türde çakışma" if tur == kendi else "çakışma: " + _tur_adi(tur)
            if label not in found:
                found.append(label)
    return found


@qgsfunction(args="auto", group="PLN3113 test", usesgeometry=True, referenced_columns=[], handlesnull=True,
             register=False)
def nip_test_platform_orani_tur(layer_id, tur, feature, parent):
    from pln3113_nip.core.nip_checks import _main_thread_layer
    geom = _eski_kaynak(feature)
    layer = _main_thread_layer(layer_id)
    if geom is None or layer is None or geom.length() <= 0:
        return None
    index, geoms, values = _eski_dizin(layer, "mpyy_tur")
    parts = [geoms[f] for f in index.intersects(geom.boundingBox()) if values.get(f) == tur and f in geoms]
    if not parts:
        return 0.0
    return min(1.0, geom.intersection(QgsGeometry.unaryUnion(parts)).length() / geom.length())


def _eski_kaynak(feature):
    if feature is None or not feature.hasGeometry():
        return None
    geom = feature.geometry()
    if geom.isEmpty():
        return None
    return geom if geom.isGeosValid() else geom.makeValid()


def _kehanet_ifadesi(hizli: str, alan_id: str, katalog_ref: str) -> str:
    """Eklentinin hızlı Kontrol ifadesinden ilk yöntemin ifadesi: önbellekli işlevler yerine eski
    işlevlerin kopyası, yerleşik aggregate ve get_feature (önceki sürümün ürettiği metin)."""
    from pln3113_nip.core.nip_birlesik import _dizi, _eksik_terimleri
    from pln3113_nip.core.nip_checks import _q, katalog_degeri_ifadesi, plan_disi_olcusu
    t = hizli.replace("nip_cakisma_tur(", "nip_test_cakisma_tur(")
    for sinif in ("alan", "cizgi", "nokta"):  # bütün türlerin zorunlu alan maddeleri ifadenin içinde
        t = t.replace(f"nip_eksik_tur('{sinif}')", _dizi([terim for _t, terim in _eksik_terimleri(sinif)]))
    t = t.replace("nip_platform_orani_tur(", "nip_test_platform_orani_tur(")
    t = t.replace(f"try(nip_plan_disi_tur({_q(alan_id)}, 'PlanSiniri'), false)", plan_disi_olcusu(_q(alan_id)))
    for sinif in ("alan", "cizgi", "nokta"):
        anahtar = f"\"fonksiyon\" || '|{sinif}'"
        for alan in ("detay_sinifi", "detay_alt_sinifi"):
            t = t.replace(f"nip_katalog({katalog_ref}, {anahtar}, '{alan}')",
                          katalog_degeri_ifadesi(katalog_ref, anahtar, alan))
    assert "nip_katalog(" not in t and "nip_plan_disi_tur(" not in t and "nip_eksik_tur(" not in t
    return t


# ---------------------------------------------------------------------------
# Sentetik plan
# ---------------------------------------------------------------------------
def _plan(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.core.plan_araclari import kavsak_alani_tamamla

    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, "a2.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    kavsak_alani_tamamla(alan)

    def ekle(katman, geom, fonk=None, **attrs):
        d = {katman.fields().indexOf("fonksiyon"): fonk} if fonk else {}
        d.update({katman.fields().indexOf(k): v for k, v in attrs.items()})
        if not katman.isEditable():
            katman.startEditing()
        katman.addFeature(QgsVectorLayerUtils.createFeature(katman, geom, d))

    ekle(alan, _rect(0, 0, 600, 400), "PLAN ONAMA SINIRI", Pin=1.0, PlanAdi="A2")
    ekle(alan, _serit(-20, 194, 620, 206), "TAŞIT YOLU")                 # büyük platform
    ekle(alan, _serit(294, -20, 306, 420), "TAŞIT YOLU")                 # kesişen büyük platform
    ekle(alan, _serit(-20, 188, 620, 194, 4.0), "KALDIRIM")
    ekle(alan, _serit(-20, 206, 620, 212, 4.0), "KALDIRIM")
    kullanim = [("GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)", {"YogunlukDeger": 90}),
                ("EĞİTİM ALANI", {"Adi": "Okul"}), ("KENT ORMANI", {}), ("SAĞLIK ALANI", {}),
                ("TEKNİK ALTYAPI ALANI", {"Adi": "TA"}), ("İBADET ALANI", {"Adi": "Cami"})]
    i = 0
    for y0, y1 in ((0, 188), (212, 400)):
        for x0, x1 in ((0, 294), (306, 600)):
            kes = [x0, x0 + (x1 - x0) * 0.4, x0 + (x1 - x0) * 0.7, x1]
            for a, b in zip(kes, kes[1:]):
                fonk, ek = kullanim[i % len(kullanim)]
                ekle(alan, _rect(a, y0, b, y1), fonk, **ek)
                i += 1
    ekle(alan, _rect(280, 170, 320, 230), "TEKNİK ALTYAPI ALANI", Adi="Köşe")   # çok etiketli çakışma
    ekle(alan, _rect(40, 40, 80, 80), "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)",
         YogunlukDeger=60)                                                      # aynı türde çakışma
    ekle(alan, _rect(100, 250, 260, 330), "1.DERECE ARKEOLOJİK SİT ALANI", Adi="Sit")
    ekle(alan, _rect(550, 300, 650, 350), "EĞİTİM ALANI", Adi="Dış")           # plan sınırı dışına taşar
    ekle(alan, QgsGeometry.fromWkt(f"MultiPolygon((({X0 + 400} {Y0 + 50}, {X0 + 440} {Y0 + 90}, {X0 + 440} "
                                   f"{Y0 + 50}, {X0 + 400} {Y0 + 90}, {X0 + 400} {Y0 + 50})))"), "KENT ORMANI")
    ekle(alan, _rect(450, 100, 455, 105), "KENT ORMANI")                       # çok küçük parça
    ekle(alan, _rect(-80, -80, -40, -40), "BİLİNMEYEN FONKSİYON")
    ekle(alan, _rect(120, 120, 160, 160), "EĞİTİM ALANI", Adi="Okul2", alt_sinif="AÇIK VE YEŞİL ALANLAR")
    ekle(alan, QgsGeometry.fromWkt("MultiPolygon EMPTY"), "KENT ORMANI")       # boş geometri
    ekle(alan, QgsGeometry(), "KENT ORMANI")                                   # geometrisiz
    ada = QgsGeometry.fromPointXY(QgsPointXY(X0 + 300, Y0 + 200)).buffer(4.0, 8)
    ada.convertToMultiType()
    ekle(alan, ada, "PASİF YEŞİL ALAN", KavsakTuru="Dönel kavşak orta adası")
    alan.commitChanges()
    for pts in (((0, 200), (600, 200)), ((300, 0), (300, 400)),            # platform üzerinde
                ((530, 200), (630, 200)),                                   # tam %90 (eşik)
                ((531, 200), (631, 200)),                                   # %89
                ((0, 450), (100, 450)),                                     # platformsuz
                ((100, 100), (500, 300))):                                  # çaprazlama
        ekle(cizgi, _line(*pts), "İKİNCİ DERECE YOL")
    cizgi.commitChanges()
    katalog = project.mapLayersByName("Ek-1e plan fonksiyonları")[0]
    return project, alan, cizgi, katalog


# ---------------------------------------------------------------------------
# Karşılaştırmalar
# ---------------------------------------------------------------------------
class _Kehanet:
    """Her nesnede üç değer: tekil okumadaki Kontrol alanı, eklentinin Kontrol ifadesi ve ilk yöntemin ifadesi.

    Aynı nesne üzerinde değerlendirilir. (QGIS tam okumada, düzenleme tamponunda geometrisi değişmiş kayıtlı
    nesnenin sanal alanlarını tampondaki değil sağlayıcıdaki geometriyle hesaplar; tekil okumada tampondakiyle.)
    """

    def __init__(self, alan, cizgi, katalog):
        from pln3113_nip.core.nip_checks import _q
        self.alan, self.cizgi = alan, cizgi
        kref = _q(katalog.id())
        self.yeni = {lyr.id(): lyr.expressionField(lyr.fields().indexOf("Kontrol")) for lyr in (alan, cizgi)}
        self.ifade = {lid: _kehanet_ifadesi(metin, alan.id(), kref) for lid, metin in self.yeni.items()}

    def degerler(self, layer):
        yeni, eski = QgsExpression(self.yeni[layer.id()]), QgsExpression(self.ifade[layer.id()])
        ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        yeni.prepare(ctx)
        eski.prepare(ctx)
        out = {}
        istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setNoAttributes()
        for fid in sorted(f.id() for f in layer.getFeatures(istek)):
            f = layer.getFeature(fid)
            ctx.setFeature(f)
            degerler = []
            for e in (yeni, eski):
                deger = _text(e.evaluate(ctx))
                degerler.append("HATA " + e.evalErrorString()[:300] if e.hasEvalError() else deger)
            alan = _text(f["Kontrol"])
            out[fid] = (degerler[0] if alan == degerler[0] else f"alan {alan!r} <> ifade {degerler[0]!r}", degerler[1])
        return out


def _dizin_ayni(alan, rng):
    """Artımlı dizin = baştan kurulan dizin (geometri, değer, aday kümesi, ilk yöntemin aday sırası)."""
    from pln3113_nip.core import nip_checks as nc
    k = nc._INDEX.kayit(alan, "mpyy_tur")
    index, geoms, values = _eski_dizin(alan, "mpyy_tur")
    benim = {fid for fid, g in k.ham.items() if not g.isEmpty()}
    if benim != set(geoms):
        return f"nesne kümesi farklı: {sorted(benim ^ set(geoms))[:6]}"
    for fid in geoms:
        if k.gecerli_geometri(fid).asWkb() != geoms[fid].asWkb() or k.deger.get(fid) != values[fid]:
            return f"nesne {fid} geometri ya da değer farklı"
    if len(k.dizin.intersects(QgsRectangle(X0 - 1e5, Y0 - 1e5, X0 + 1e5, Y0 + 1e5))) != len(k.kutu):
        return "dizinde silinmemiş eski kutu var"
    ext = alan.extent()
    for _ in range(25):
        x, y = rng.uniform(ext.xMinimum(), ext.xMaximum()), rng.uniform(ext.yMinimum(), ext.yMaximum())
        kutu = QgsRectangle(x, y, x + rng.uniform(0, 150), y + rng.uniform(0, 150))
        eski = index.intersects(kutu)
        aday = {f for f in k.dizin.intersects(kutu) if k.gecerli_geometri(f).boundingBox().intersects(kutu)}
        if aday != set(eski):
            return f"aday kümesi farklı: {sorted(aday ^ set(eski))[:6]}"
        if list(k.taze_dizin(alan).intersects(kutu)) != list(eski):
            return "ilk yöntemin aday sırası farklı"
    return ""


def test_esdegerlik(project, alan, cizgi, katalog):
    print("Rastgele düzenleme dizisi: artımlı dizin ve Kontrol ilk yöntemle aynı")
    kehanet = _Kehanet(alan, cizgi, katalog)
    rng = random.Random(3113)
    fa = alan.fields()
    korunan = {f.id() for f in alan.getFeatures() if _text(f["mpyy_tur"]) in ("PlanSiniri",)}
    platform = sorted(f.id() for f in alan.getFeatures() if _text(f["mpyy_tur"]) == "DigerYolNesneleri")
    sinir = sorted(korunan)[0]
    farklar, dizin_hata, adim_sayisi, dolu = [], [], 0, set()

    def karsilastir(etiket):
        nonlocal adim_sayisi
        adim_sayisi += 1
        hata = _dizin_ayni(alan, rng)
        if hata:
            dizin_hata.append(f"{etiket}: {hata}")
        for lyr in (alan, cizgi):
            for fid, (yeni, eski) in kehanet.degerler(lyr).items():
                if yeni != eski:
                    farklar.append((etiket, lyr.name(), fid, yeni, eski))
                for parca in eski.split(" | "):
                    if parca:
                        dolu.add(parca.split(":")[0])

    karsilastir("başlangıç")
    alan.startEditing()
    islemler = ["tasi", "tasi", "ekle", "sil", "tur", "sinir", "platform", "geri", "yinele", "komut", "bos",
                "kaydet", "iptal"]
    for adim in range(36):
        mevcut = sorted(f.id() for f in alan.getFeatures(
            QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setNoAttributes()))
        secim = [f for f in mevcut if f not in korunan and f not in platform] or mevcut
        op = rng.choice(islemler)
        if op == "tasi":
            fid = rng.choice(secim)
            g = QgsGeometry(alan.getFeature(fid).geometry())
            if not g.isNull():
                g.translate(rng.uniform(-30, 30), rng.uniform(-30, 30))
                alan.changeGeometry(fid, g)
        elif op == "ekle":
            x, y = rng.uniform(-30, 600), rng.uniform(-30, 400)
            g = _rect(x, y, x + rng.uniform(4, 70), y + rng.uniform(4, 70))
            alan.addFeature(QgsVectorLayerUtils.createFeature(
                alan, g, {fa.indexOf("fonksiyon"): rng.choice(FONKSIYONLAR)}))
        elif op == "sil":
            alan.deleteFeature(rng.choice(secim))
        elif op == "tur":
            alan.changeAttributeValue(rng.choice(secim), fa.indexOf("fonksiyon"), rng.choice(FONKSIYONLAR))
        elif op == "sinir" and sinir in mevcut:
            g = QgsGeometry(alan.getFeature(sinir).geometry())
            if not g.isNull() and not g.isEmpty():
                g.translate(rng.uniform(-40, 40), rng.uniform(-40, 40))
                alan.changeGeometry(sinir, g)
        elif op == "platform":
            fid = rng.choice([p for p in platform if p in mevcut] or secim)
            g = QgsGeometry(alan.getFeature(fid).geometry())
            if not g.isNull() and not g.isEmpty():
                g.moveVertex(g.vertexAt(3).x() + rng.uniform(-3, 3), g.vertexAt(3).y() + rng.uniform(-6, 6), 3)
                alan.changeGeometry(fid, g)
        elif op == "geri":
            alan.undoStack().undo()
        elif op == "yinele":
            alan.undoStack().redo()
        elif op == "komut":
            fid = rng.choice(secim)
            g = QgsGeometry(alan.getFeature(fid).geometry())
            alan.beginEditCommand("a2 testi")
            if not g.isNull():
                g.translate(15.0, -10.0)
                alan.changeGeometry(fid, g)
            alan.endEditCommand()
        elif op == "bos":
            alan.beginEditCommand("a2 boş")
            alan.changeGeometry(rng.choice(secim), QgsGeometry() if rng.random() < 0.5
                                else QgsGeometry.fromWkt("MultiPolygon EMPTY"))
            alan.endEditCommand()
        elif op == "kaydet":
            alan.commitChanges()
            alan.startEditing()
        elif op == "iptal":
            alan.rollBack()
            alan.startEditing()
        karsilastir(f"{adim}:{op}")
    alan.commitChanges()
    karsilastir("son kayıt")
    # Sağlayıcıda geometrisi olmayan nesneye geometri verip geri almak QGIS'te sinyal vermez.
    bos = [f.id() for f in alan.getFeatures() if not f.hasGeometry()]
    if bos:
        alan.startEditing()
        hedef = next(f for f in alan.getFeatures() if _text(f["mpyy_tur"]) == "GelismeKonut" and f.hasGeometry())
        alan.beginEditCommand("geometri ver")
        alan.changeGeometry(bos[0], QgsGeometry(hedef.geometry()))
        alan.endEditCommand()
        karsilastir("geometrisize geometri")
        alan.undoStack().undo()
        karsilastir("sinyalsiz geri alma")
        alan.rollBack()
    _ok(f"artımlı dizin her adımda baştan kurulan dizinle aynı ({adim_sayisi} karşılaştırma)", not dizin_hata,
        "; ".join(dizin_hata[:3]))
    _ok("Kontrol metni her adımda her nesnede ilk yöntemle birebir aynı", not farklar, str(farklar[:3]))
    beklenen = {"çakışma", "aynı türde çakışma", "plan sınırı dışına taşıyor", "yol platformu üretilmemiş",
                "geçersiz geometri (kendini kesen kenar ya da hatalı halka)", "geometri yok", "fonksiyon katalogda yok",
                "üst grup/alt sınıf plan fonksiyonuyla uyuşmuyor", "çok küçük parça (< 50 m²)"}
    _ok("karşılaştırma bütün Kontrol maddelerini kapsıyor", beklenen <= dolu, str(sorted(beklenen - dolu)))


def test_sinir_durumlari(project, alan, cizgi, katalog):
    print("Plan sınırı: yok, çok parçalı, iki nesne, düzenlenirken; aks eşikte")
    kehanet = _Kehanet(alan, cizgi, katalog)

    def ayni():
        return [(lyr.name(), fid, y, e) for lyr in (alan, cizgi) for fid, (y, e) in kehanet.degerler(lyr).items()
                if y != e]

    sinirlar = [f.id() for f in alan.getFeatures() if _text(f["mpyy_tur"]) == "PlanSiniri"]
    alan.startEditing()
    for fid in sinirlar:
        alan.deleteFeature(fid)
    yok = ayni()
    cok = _rect(-10, -10, 250, 410)
    cok.addPartGeometry(_rect(260, -10, 610, 300))
    fonk = alan.fields().indexOf("fonksiyon")
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, cok, {fonk: "PLAN ONAMA SINIRI"}))
    cok_parcali = ayni()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, _rect(200, 200, 700, 500), {fonk: "PLAN ONAMA SINIRI"}))
    iki = ayni()
    alan.commitChanges()
    kayitli = ayni()
    yo = {f.id(): _text(f["Kontrol"]) for f in cizgi.getFeatures() if _text(f["mpyy_tur"]) == "Yolorta"}
    _ok("sınır silinince, çok parçalı ve iki sınır nesnesiyle (düzenlemede ve kayıtta) Kontrol aynı",
        not (yok or cok_parcali or iki or kayitli), str((yok + cok_parcali + iki + kayitli)[:3]))
    esik = [v for v in yo.values() if "platform" in v]
    _ok("tam %90 platformdaki aks temiz, %89'daki ve platformsuz aks uyarılı (eşik ilk yöntemle)",
        len(esik) == 3, str(yo))


def test_okuma_sayilari(project, alan, cizgi, katalog):
    from pln3113_nip.core import nip_checks as nc
    print("Bir düzenleme adımı: katman baştan okunmaz, önbellekler yenilenmez")
    sayac = {"tam": 0, "bekleyen": []}
    asil_tam, asil_bekleyen = nc._INDEX._tam_oku, nc._INDEX._bekleyeni_oku

    def tam_oku(layer, k):
        sayac["tam"] += 1
        return asil_tam(layer, k)

    def bekleyeni_oku(layer, k):
        sayac["bekleyen"].append(len(k.bekleyen))
        return asil_bekleyen(layer, k)
    nc._INDEX._tam_oku, nc._INDEX._bekleyeni_oku = tam_oku, bekleyeni_oku
    try:
        [_text(f["Kontrol"]) for f in alan.getFeatures()]
        [_text(f["Kontrol"]) for f in cizgi.getFeatures()]
        plan = nc._PLAN._onbellek.get((alan.id(), "PlanSiniri"))
        katalog_kaydi = nc._KATALOG._onbellek.get(katalog.id())
        k = nc._INDEX.kayit(alan, "mpyy_tur")
        hucreler = [p for kayit in k.motor.values() for p in kayit[3].values()]
        _ok("büyük platformun hücre parçaları kuruldu, hiçbiri hatalı değil (ilk yönteme düşülmedi)",
            hucreler and all(p is not None for p in hucreler)
            and any(p[0] is not None and not p[0].isEmpty() for p in hucreler), str(len(hucreler)))
        sayac.update(tam=0, bekleyen=[])
        alan.startEditing()
        bloklar = [f.id() for f in alan.getFeatures() if _text(f["mpyy_tur"]) in ("GelismeKonut", "EgitimTesisAlani")
                   and f.hasGeometry() and not f.geometry().isEmpty()]
        for fid in bloklar[:8]:
            g = QgsGeometry(alan.getFeature(fid).geometry())
            g.translate(0.5, 0.0)
            alan.changeGeometry(fid, g)
            _text(alan.getFeature(fid)["Kontrol"])
        _ok("8 ada köşesi düzenlemesinde katman bir kez bile baştan okunmadı", sayac["tam"] == 0,
            str(sayac["tam"]))
        _ok("her düzenlemede yalnız değişen nesne okundu", sayac["bekleyen"] and max(sayac["bekleyen"]) <= 1,
            str(sayac["bekleyen"][:12]))
        _ok("sınır dışı nesnelerin düzenlenmesi plan sınırı önbelleğini yenilemedi",
            plan is not None and nc._PLAN._onbellek.get((alan.id(), "PlanSiniri")) is plan)
        _ok("katalog bir kez okundu, düzenlemelerde yeniden okunmadı",
            katalog_kaydi is not None and nc._KATALOG._onbellek.get(katalog.id()) is katalog_kaydi)
        sinir = next(f.id() for f in alan.getFeatures() if _text(f["mpyy_tur"]) == "PlanSiniri")
        g = QgsGeometry(alan.getFeature(sinir).geometry())
        g.translate(5.0, 0.0)
        alan.changeGeometry(sinir, g)
        _text(alan.getFeature(bloklar[0])["Kontrol"])
        _ok("sınır düzenlenince plan sınırı önbelleği yenilendi",
            nc._PLAN._onbellek.get((alan.id(), "PlanSiniri")) is not plan)
        alan.rollBack()
    finally:
        nc._INDEX._tam_oku, nc._INDEX._bekleyeni_oku = asil_tam, asil_bekleyen
    ifade = alan.expressionField(alan.fields().indexOf("Kontrol"))
    _ok("hızlı Kontrol ifadesinde nesne başına aggregate ve get_feature yok, zorunlu alan maddeleri işlevde",
        "aggregate(" not in ifade and "get_feature(" not in ifade and ifade.count("CASE WHEN") < 10
        and "aggregate(" not in cizgi.expressionField(cizgi.fields().indexOf("Kontrol")))
    # Aks Kontrol'ü platform parçalarını birleştirmez (eski yöntem her aksta ağ boyu platformu birleştiriyordu);
    # yalnız oranı tam %90 olan aks eşikte ilk yöntemle hesaplanır.
    birlesimler = []
    asil_birlesim = QgsGeometry.unaryUnion

    def birlesim(parcalar, *a, **k):
        parcalar = list(parcalar)
        if any(p.type() == nc._POLIGON for p in parcalar):
            birlesimler.append(sum(nc._kose_sayisi(p) for p in parcalar))
        return asil_birlesim(parcalar, *a, **k)
    QgsGeometry.unaryUnion = staticmethod(birlesim)
    try:
        nc._INDEX.clear()
        yo = [_text(f["Kontrol"]) for f in cizgi.getFeatures()]
    finally:
        QgsGeometry.unaryUnion = asil_birlesim
    _ok("aks Kontrol'ü platformu birleştirmiyor (6 aksta tek birleşim: eşikteki aks)", len(birlesimler) == 1,
        f"{birlesimler} {yo}")


def test_is_parcacigi(project, alan, cizgi, katalog):
    print("Ana iş parçacığı dışında (çizim) Kontrol eskisi gibi")
    kehanet = _Kehanet(alan, cizgi, katalog)
    sonuc = {}
    for lyr in (alan, cizgi):
        kaynak = QgsVectorLayerFeatureSource(lyr)
        e = QgsExpression(kehanet.ifade[lyr.id()])
        ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(lyr))

        class T(QThread):
            def run(self, kaynak=kaynak, e=e, ctx=ctx, ad=lyr.name()):
                out = {}
                for f in kaynak.getFeatures(QgsFeatureRequest()):
                    ctx.setFeature(f)
                    deger = _text(e.evaluate(ctx))
                    hata = "HATA " + e.evalErrorString()[:300] if e.hasEvalError() else ""
                    out[f.id()] = (_text(f["Kontrol"]), hata or deger)
                sonuc[ad] = out
        t = T()
        t.start()
        while not t.wait(20):
            QgsApplication.processEvents()
    farklar = [(ad, fid, y, k) for ad, d in sonuc.items() for fid, (y, k) in d.items() if y != k]
    _ok("iş parçacığında Kontrol ilk yöntemle aynı (plan sınırı ve katalog hesaplanır, çakışma atlanır)",
        not farklar and any("plan sınırı" in y for d in sonuc.values() for y, _k in d.values()), str(farklar[:3]))


def test_alan_dizilimi(tmpdir):
    """Eski planda Yolorta enkesit alanları yükleyicide sona eklenir: alan sırası yeni plandan farklıdır.
    Zorunlu alan maddeleri iki plan art arda ya da aynı projede (meri aktar gibi) açılınca da doğru."""
    from osgeo import ogr
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import YOLORTA_EK_ALANLAR, create_nip_workspace, load_nip_layers

    print("Alan dizilimi farklı iki plan (eski planda Yolorta alanları sonda)")
    project = QgsProject.instance()

    def plan(ad, eski):
        gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
        create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
        if eski:
            ds = ogr.Open(gpkg, 1)
            tablo = ds.GetLayerByName(nb.SINIFLAR["cizgi"]["tablo"])
            for alan_adi, _tip, _etiket in YOLORTA_EK_ALANLAR:
                i = tablo.GetLayerDefn().GetFieldIndex(alan_adi)
                if i >= 0:
                    tablo.DeleteField(i)
            ds = None
        katmanlar = load_nip_layers(gpkg, project=project)
        sinif = {lyr.customProperty(nb.SINIF_PROPERTY): lyr for lyr in katmanlar.values()}
        cizgi = sinif["cizgi"]
        cizgi.startEditing()
        for k in range(3):
            cizgi.addFeature(QgsVectorLayerUtils.createFeature(
                cizgi, _line((0, 50 * k), (200, 50 * k)), {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
        cizgi.commitChanges()
        return sinif["alan"], cizgi, katmanlar["Ek-1e plan fonksiyonları"]

    def farklar(alan, cizgi, katalog):
        degerler = _Kehanet(alan, cizgi, katalog).degerler(cizgi)
        return [(fid, y, e) for fid, (y, e) in degerler.items() if y != e]

    project.clear()
    yeni = plan("dizilim_yeni", False)
    once = farklar(*yeni)
    sira = [yeni[1].fields().indexOf("YolTip")]   # katman project.clear() ile silinmeden önce
    project.clear()
    eski = plan("dizilim_eski", True)
    sonra = farklar(*eski)
    sira.append(eski[1].fields().indexOf("YolTip"))
    _ok("yeni plandan sonra açılan eski planda (YolTip başka sırada) Kontrol ilk yöntemle aynı, sahte 'eksik' yok",
        not once and not sonra and sira[0] != sira[1], f"{sira} {(once + sonra)[:2]}")
    project.clear()
    yeni = plan("dizilim_yeni2", False)
    eski = plan("dizilim_eski2", True)
    birlikte = farklar(*yeni) + farklar(*eski) + farklar(*yeni)
    _ok("iki plan aynı projede: sırayla okunurken Kontrol ilk yöntemle aynı", not birlikte, str(birlikte[:2]))
    cizgi = eski[1]   # aynı katmanda alan silinir: katman aynı, YolTip'ten önceki sütun gider
    sira = [cizgi.fields().indexOf("YolTip")]
    silindi = cizgi.dataProvider().deleteAttributes([cizgi.fields().indexOf("cizen")])
    cizgi.updateFields()
    sira.append(cizgi.fields().indexOf("YolTip"))
    kayma = farklar(*eski)
    _ok("katmandan alan silinince (sütunlar kayar, katman aynı) Kontrol ilk yöntemle aynı",
        silindi and not kayma and sira[0] == sira[1] + 1, f"{sira} {kayma[:2]}")
    project.clear()


def run_all(tmpdir):
    for f in (nip_test_cakisma_tur, nip_test_platform_orani_tur):
        if not QgsExpression.isFunctionName(f.name()):
            QgsExpression.registerFunction(f)
    project, alan, cizgi, katalog = _plan(tmpdir)
    test_okuma_sayilari(project, alan, cizgi, katalog)
    test_is_parcacigi(project, alan, cizgi, katalog)
    test_sinir_durumlari(project, alan, cizgi, katalog)
    test_esdegerlik(project, alan, cizgi, katalog)
    test_alan_dizilimi(tmpdir)
    for ad in ("nip_test_cakisma_tur", "nip_test_platform_orani_tur"):
        if QgsExpression.isFunctionName(ad):
            QgsExpression.unregisterFunction(ad)
    project.clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perf-a2-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-perf-a2-")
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

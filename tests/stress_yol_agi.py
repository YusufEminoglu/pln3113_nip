"""Yol ağı dayanıklılık testi: bir planın KOPYASINDA sabit tohumlu rastgele düzenlemeler.

Kullanım (qgis_plugins klasöründen, QGIS Python'u ile):
    python-qgis-ltr.bat pln3113_nip/tests/stress_yol_agi.py KOPYA.gpkg [tohum] [işlem sayısı]

Düğüm taşıma, enkesit değiştirme, yol silme, kavşak çözümü atama/kaldırma ve tam kurma yapar;
her işlemden sonra ada-ada ve ada-platform çakışmasını, geçersiz geometriyi ve süreyi ölçer,
sonunda yerel kurmaların biriktirdiği platformu tam kurmayla karşılaştırır. Dosyayı DEĞİŞTİRİR:
yalnız kopyada çalıştırın. Kayıtlı test takımına girmez (gerçek plan gerektirir).
DUR=1 ortam değişkeniyle ilk çakışmada çakışan nesneleri yazıp durur (DUR_ESIK: ada-platform eşiği, m²).
KARSILASTIR=n ile n. işlemden sonra her işlemin ardından yerel durum tam kurmayla karşılaştırılır.
"""
import os
import random
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject  # noqa: E402

app = QgsApplication([], False)
app.initQgis()
if len(sys.argv) < 2 or not os.path.exists(sys.argv[1]):
    sys.exit("Kullanım: stress_yol_agi.py KOPYA.gpkg [tohum] [işlem sayısı]")
GPKG = sys.argv[1]
TOHUM = int(sys.argv[2]) if len(sys.argv) > 2 else 7
ADIM = int(sys.argv[3]) if len(sys.argv) > 3 else 80
rnd = random.Random(TOHUM)

from pln3113_nip.core import kavsak_cozumu as kc  # noqa: E402
from pln3113_nip.core import nip_birlesik as nb  # noqa: E402
from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik  # noqa: E402
from pln3113_nip.core.mpyy_turleri import MOSAIC_TYPES  # noqa: E402
from pln3113_nip.core.nip_workspace import load_nip_layers  # noqa: E402
from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci  # noqa: E402
from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle  # noqa: E402

project = QgsProject.instance()
load_nip_layers(GPKG, project=project)
alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
k, _ = MpyyYolCizimAraci.katmanlari_bul()
yolorta = k["Yolorta"]
yol_agini_guncelle()  # başlangıç: tam kurma, aks bölme


def denetle():
    adalar = [f.geometry() for f in alan.getFeatures()
              if (f["mpyy_tur"] in MOSAIC_TYPES and f["mpyy_tur"] != "DigerYolNesneleri") or not f["mpyy_tur"]]
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    gecersiz = sum(1 for f in alan.getFeatures() if not f.geometry().isGeosValid())
    ada_ada = 0.0
    for i in range(len(adalar)):
        for j in range(i + 1, len(adalar)):
            if adalar[i].boundingBox().intersects(adalar[j].boundingBox()) and adalar[i].intersects(adalar[j]):
                ada_ada += adalar[i].intersection(adalar[j]).area()
    ada_yol = sum(a.intersection(platform).area() for a in adalar) if not platform.isEmpty() else 0.0
    return ada_ada, ada_yol, gecersiz, len(adalar)


from qgis.core import QgsFeatureRequest  # noqa: E402
from pln3113_nip.core.mpyy_road import ENKESIT_ALANLARI  # noqa: E402


def yollar():
    adlar = [a for a in ENKESIT_ALANLARI + ("fonksiyon",) if yolorta.fields().indexOf(a) >= 0]
    return [f for f in yolorta.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(adlar, yolorta.fields()))
            if f.hasGeometry()]


def eski_of(f):
    return {f.id(): (QgsGeometry(f.geometry()), yari_genislik(profil_alanlardan(f)))}


def alt():
    return getattr(yolorta, "layer", yolorta)


def op_dugum_tasi():
    f = rnd.choice(yollar())
    pl = f.geometry().asPolyline() if not f.geometry().isMultipart() else f.geometry().asMultiPolyline()[0]
    eski = eski_of(f)
    orta = f.geometry().interpolate(f.geometry().length() * rnd.uniform(0.3, 0.7)).asPoint()
    yeni = QgsPointXY(orta.x() + rnd.uniform(-15, 15), orta.y() + rnd.uniform(-15, 15))
    print(f"   taşı fid {f.id()} {f['fonksiyon']} -> {yeni.x():.3f} {yeni.y():.3f}")
    g = QgsGeometry.fromPolylineXY([QgsPointXY(pl[0]), yeni, QgsPointXY(pl[-1])])
    a = alt()
    a.startEditing()
    a.changeGeometry(f.id(), g)
    a.commitChanges()
    return yol_agini_guncelle(eski=eski)


def op_enkesit():
    f = rnd.choice(yollar())
    eski = eski_of(f)
    a = alt()
    alan_adi = rnd.choice(["SagKaldirimGenisligi", "SolKaldirimGenisligi", "KoseYaricapi", "DonusCebi"])
    deger = {"KoseYaricapi": rnd.choice([0.0, 4.0, 12.0]), "DonusCebi": rnd.choice([0.0, 9.0])}.get(
        alan_adi, rnd.choice([1.0, 3.0, 5.0]))
    print(f"   enkesit fid {f.id()} {alan_adi} = {deger}")
    a.startEditing()
    a.changeAttributeValue(f.id(), a.fields().indexOf(alan_adi), deger)
    a.commitChanges()
    return yol_agini_guncelle(eski=eski)


def op_sil():
    if len(yollar()) < 60:
        return op_enkesit()
    f = rnd.choice(yollar())
    print(f"   sil fid {f.id()} {f['fonksiyon']} uzunluk {f.geometry().length():.0f}")
    eski = eski_of(f)
    a = alt()
    a.startEditing()
    a.deleteFeature(f.id())
    a.commitChanges()
    return yol_agini_guncelle(eski=eski)


def op_cozum():
    akslar = [(g, p) for _f, g, p in kc._ag_akslari(yolorta)]
    dugumler = kc.dugumler(akslar)
    if not dugumler:
        return {}
    n = rnd.choice(dugumler)
    tip = rnd.choice([kc.SAG_GIRIS_CIKIS, kc.KANALIZE, kc.KATLI, kc.DONEL, "KALDIR"])
    try:
        if tip == "KALDIR":
            kc.cozum_kaldir(n)
            return {"cozum": "kaldır"}
        print(f"   çözüm {tip} @ {n.x():.1f},{n.y():.1f}")
        return {"cozum": tip, **kc.cozum_ata(tip, n)}
    except ValueError as exc:  # beklenen: düğüm bu tipe uygun değil
        return {"beklenen_red": str(exc)[:60]}


def op_tam():
    return yol_agini_guncelle()


ISLEMLER = [(op_dugum_tasi, 4), (op_enkesit, 3), (op_sil, 1), (op_cozum, 3), (op_tam, 1)]
havuz = [f for f, w in ISLEMLER for _ in range(w)]
sureler, hatalar, sorunlar = {}, [], []
print("başlangıç", denetle())
for i in range(ADIM):
    op = rnd.choice(havuz)
    t = time.perf_counter()
    try:
        s = op() or {}
        motor_hata = s.get("hata") if isinstance(s, dict) else None
        if motor_hata:
            sorunlar.append((i, op.__name__, "motor uyarısı", motor_hata[:3]))
    except Exception as exc:
        hatalar.append((i, op.__name__, repr(exc)))
        traceback.print_exc()
    sure = time.perf_counter() - t
    sureler.setdefault(op.__name__, []).append(sure)
    if os.environ.get("KARSILASTIR") and i >= int(os.environ["KARSILASTIR"]):
        # Tanı: bu işlemden sonra yerel durum tam kurmayla aynı mı (tam kurma durumu sıfırlar).
        once_ = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
        tur_once = {t: QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["DigerYolNesneTip"] == t])
                    for t in ("TasitYolu", "Refuj", "Kaldirim")}
        yol_agini_guncelle()
        for t, g_ in tur_once.items():
            g2 = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["DigerYolNesneTip"] == t])
            if g_.symDifference(g2).area() > 1.0:
                print(f"   tür {t}: fark {g_.symDifference(g2).area():.1f} m² @ {g_.symDifference(g2).centroid().asWkt(1)}")
        sonra_ = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
        fark_ = once_.symDifference(sonra_)
        if fark_.area() > 1.0:
            print(f"## {i} {op.__name__}: yerel-tam farkı {fark_.area():.1f} m² @ {fark_.centroid().asWkt(1)} {s}")
    ada_ada, ada_yol, gecersiz, adet = denetle()
    if ada_ada > 1.0 or ada_yol > 1.0 or gecersiz:
        sorunlar.append((i, op.__name__, f"ada-ada {ada_ada:.1f} ada-yol {ada_yol:.1f} geçersiz {gecersiz}"))
        print(f"!! {i} {op.__name__}: ada-ada {ada_ada:.1f} ada-yol {ada_yol:.1f} geçersiz {gecersiz}")
        if ada_yol > float(os.environ.get("DUR_ESIK", "1")) and os.environ.get("DUR"):
            pl_ = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
            for f in alan.getFeatures():
                if f["mpyy_tur"] == "DigerYolNesneleri" or (f["mpyy_tur"] and f["mpyy_tur"] not in MOSAIC_TYPES):
                    continue
                kes = f.geometry().intersection(pl_)
                if kes.area() > 0.5:
                    print("   ada-yol", f.id(), f["fonksiyon"], f["KavsakTuru"], round(f.geometry().area()), round(kes.area(), 1),
                          kes.centroid().asWkt(1))
            break
        if ada_ada > 1.0 and os.environ.get("DUR"):
            a_ = [f for f in alan.getFeatures() if (f["mpyy_tur"] in MOSAIC_TYPES and f["mpyy_tur"] != "DigerYolNesneleri") or not f["mpyy_tur"]]
            for x in range(len(a_)):
                for y in range(x + 1, len(a_)):
                    if a_[x].geometry().intersects(a_[y].geometry()) and a_[x].geometry().intersection(a_[y].geometry()).area() > 1:
                        print("   çakışan", a_[x].id(), a_[x]["fonksiyon"], a_[x]["KavsakTuru"], round(a_[x].geometry().area()), "|",
                              a_[y].id(), a_[y]["fonksiyon"], a_[y]["KavsakTuru"], round(a_[y].geometry().area()),
                              round(a_[x].geometry().intersection(a_[y].geometry()).area()))
            break
    if sure > 15:
        sorunlar.append((i, op.__name__, f"yavaş {sure:.1f} s"))

# Yerel kurmaların sonucu tam kurmayla aynı mı?
oncesi = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
yol_agini_guncelle()
sonrasi = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
fark_g = oncesi.symDifference(sonrasi)
fark = fark_g.area()
for parca in (fark_g.asGeometryCollection() if fark_g.isMultipart() else [fark_g]):
    if parca.area() > 1.0:
        print(f"   fark parçası {parca.area():.1f} m² @ {parca.centroid().asWkt(1)}")
cozumler_son = kc.cozumleri_oku(kc.cozum_katmani())
print("   çözümler:", [(c.tip, round(c.nokta.x(), 1), round(c.nokta.y(), 1)) for c in cozumler_son])

print("\n===== DAYANIKLILIK =====")
print(f"tohum {TOHUM}, {ADIM} işlem; son durum {denetle()}")
for ad, ss in sureler.items():
    print(f"  {ad:16s} {len(ss):3d} kez  ort {sum(ss) / len(ss):.2f} s  en çok {max(ss):.2f} s")
print("beklenmeyen hata:", len(hatalar))
for h in hatalar:
    print("  ", h)
print("sorun:", len(sorunlar))
for s_ in sorunlar[:30]:
    print("  ", s_)
print(f"yerel kurmalar sonrası platform ile tam kurma farkı: {fark:.2f} m²")
QgsProject.instance().clear()
app.exitQgis()

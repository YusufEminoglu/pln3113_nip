# -*- coding: utf-8 -*-
"""QGIS değer testleri: meri planı birleşik veritabanına aktarma (core/meri_aktar.py).

Küçük sentetik meri plan (300 x 200 m, plan sınırı içinde 5 ada bloğu):
- akslar niteliksiz; dikey yolun ucu yatay yola 0,3 m kala duruyor (düğümlenmemiş T), ikinci dikey yol
  yatay yolu bölünmeden kesiyor; bir aks birebir kopya, bir aks boş geometri;
- adalar arası boşluklar bilinen genişlikte: yatay 12 m, sol dikey 10 m, sağ dikey 20 m (1. derece);
- adalar: birebir kopya (aynı fonksiyon), büyük adanın içinde küçük ada (içerme), kısmi çakışma,
  yoğunluğu yedek alanda olan ve olmayan konut, OSB (ada + statü), önlemli alan (statü), eşleşmeyen metin.
Kabul: eşleme, kopya tek, küçük üstte, statü statüde, genişlikler ±0,5 m (yuvarlama sonrası tam), T ucu
bağlanır, ağ kurulur (platform, ada kenarı), bloklar doğru fonksiyonu alır, bölünen bloğun parçaları doğru,
plan sınırı yazılır, rapor sayıları doğru, iptal yarım veritabanı bırakmaz (yeni gpkg ve yüklü plan).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_meri_aktar_qgis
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

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
KRS = "EPSG:5253"
MEVCUT_ORTA = "MEVCUT KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (151-300 KİŞİ/HA)"
GELISME_DUSUK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) in ("", "NULL", "None")


def _p(x, y):
    return QgsPointXY(X0 + x, Y0 + y)


def _dik(x0, y0, x1, y1):
    return QgsGeometry.fromPolygonXY([[_p(x0, y0), _p(x1, y0), _p(x1, y1), _p(x0, y1), _p(x0, y0)]])


def _cizgi(*pts):
    return QgsGeometry.fromPolylineXY([_p(x, y) for x, y in pts])


# Meri adalar: (geometri, plan_fonksiyon, nipfonksiyon, adano)
ADALAR = [
    (_dik(0, 0, 95, 94), "Yerleşik (Meskun) Konut Alanı", "MEVCUT KONUT ALANI (ORTA)", "101"),
    (_dik(105, 0, 190, 94), "Park ve Çocuk Oyun Alanı", None, "102"),
    (_dik(105, 0, 190, 94), "Park ve Çocuk Oyun Alanı", None, "102"),  # birebir kopya
    (_dik(210, 0, 300, 94), "Organize Sanayi Bölgesi", None, None),  # ada + statü
    (_dik(250, 20, 280, 60), "İlkokul Alanı", None, None),  # OSB adasının içinde: küçük üstte
    (_dik(0, 106, 160, 200), "Gelişme Konut Alanı", None, None),  # yoğunluk yok: varsayılan kademe
    (_dik(150, 106, 190, 200), "Belediye Hizmet Alanı (BHA)", None, None),  # kısmi çakışma (150-160)
    (_dik(210, 106, 300, 200), "Uzay Üssü Alanı", None, None),  # eşleşmeyen metin
    (_dik(220, 120, 290, 190), "Önlemli Alan", "ÖNLEMLI ALAN (HEYELAN)", None),  # statü
]
AKSLAR = [
    _cizgi((0, 100), (300, 100)),  # yatay, 12 m
    _cizgi((100, 0), (100, 99.7)),  # sol dikey, 10 m; ucu yatay aksa 0,3 m kala (T düğümlenmemiş)
    _cizgi((100, 0), (100, 99.7)),  # birebir kopya
    _cizgi((200, 0), (200, 200)),  # sağ dikey, 20 m; yatayı bölünmeden kesiyor
    QgsGeometry(),  # boş geometri
]


def _katmanlar():
    # Gerçek meri planlar gibi 3B çok parçalı (CAD dışa aktarımı): Z, 2B birleşik şemaya yazılırken atılmalı.
    ada = QgsVectorLayer(f"MultiPolygonZ?crs={KRS}&field=plan_fonksiyon:string&field=nipfonksiyon:string"
                         "&field=adano:string", "meri ada", "memory")
    nesneler = []
    for g, a, b, no in ADALAR:
        f = QgsFeature(ada.fields())
        g3 = QgsGeometry(g)
        if not g3.isEmpty():
            g3.get().addZValue(12.5)
            g3.convertToMultiType()
        f.setGeometry(g3)
        f.setAttributes([a, b, no])
        nesneler.append(f)
    ada.dataProvider().addFeatures(nesneler)
    yol = QgsVectorLayer(f"LineString?crs={KRS}", "meri yol", "memory")
    nesneler = []
    for g in AKSLAR:
        f = QgsFeature()
        f.setGeometry(g)
        nesneler.append(f)
    yol.dataProvider().addFeatures(nesneler)
    sinir = QgsVectorLayer(f"Polygon?crs={KRS}&field=ad:string", "meri sınır", "memory")
    f = QgsFeature(sinir.fields())
    f.setGeometry(_dik(0, 0, 300, 200))
    f.setAttributes(["Onama"])
    sinir.dataProvider().addFeatures([f])
    return ada, yol, sinir


def test_saf():
    from pln3113_nip.core import meri_aktar as ma
    print("Saf adımlar: eşleme, standart genişlik, yumuşatma, JSON")
    e = ma.esle("Yerleşik (Meskun) Konut Alanı", "MEVCUT KONUT ALANI (DÜŞÜK)")
    _ok("yedek alandaki yoğunluk kademesi kullanılır",
        e["kip"] == ma.KIP_ADA and "MEVCUT KONUT" in e["hedef"] and " DÜŞÜK " in e["hedef"]
        and not e["yogunluk_varsayilan"], str(e))
    e = ma.esle("Gelişme Konut Alanı", None, kademe_gelisme="ORTA")
    _ok("yoğunluk yoksa ayarlanan varsayılan kademe ve uyarı",
        e["hedef"].startswith("GELİŞME KONUT") and " ORTA " in e["hedef"] and e["yogunluk_varsayilan"], str(e))
    beklenen = {"Park ve Çocuk Oyun Alanı": "PARK VE YEŞİL ALAN", "Belediye Hizmet Alanı (BHA)": "BELEDİYE HİZMET ALANI",
                "Ticaret + Konut Alanı (TİCK)": "TİCARET-KONUT ALANI", "Dere ve Su Kanalı": "SU YÜZEYİ",
                "Trafo Alanı": "TEKNİK ALTYAPI ALANI", "İlkokul Alanı": "EĞİTİM ALANI",
                "Mesleki ve Teknik Öğretim Alanı": "EĞİTİM ALANI", "Refüj ve Yol Boyu Yeşil Alan": "PASİF YEŞİL ALAN",
                "Resmi Kurum Alanı": "KAMU HİZMET ALANI", "Genel Otopark": "GENEL OTOPARK ALANI",
                "Küçük Sanayi Sitesi": "KÜÇÜK SANAYİ ALANI", "Spor Tesisleri Alanı": "SPOR ALANI",
                "Konut Dışı Kentsel Çalışma Alanı (KDKÇA)": "KONUT DIŞI KENTSEL ÇALIŞMA ALANI",
                "Güneş Enerjisi Santral Alanı": "YENİLENEBİLİR ENERJİ KAYNAKLARINA DAYALI ÜRETİM TESİSİ ALANI"}
    yanlis = {k: ma.esle(k)["hedef"] for k, v in beklenen.items() if ma.esle(k)["hedef"] != v}
    _ok("eş anlamlılar ve birebir eşleşme (parantez kısaltması, noktalama, İ/I)", not yanlis, str(yanlis))
    osb, onl, fs, yok = (ma.esle(t) for t in ("Organize Sanayi Bölgesi", "Önlemli Alan (Heyelan)", "Fonksiyonsuz Alan",
                                               "Uzay Üssü Alanı"))
    _ok("OSB ada + statü, önlemli alan statü, fonksiyonsuz alan fonksiyonsuz, bilinmeyen metin eşleşmedi",
        (osb["kip"], osb["hedef"], osb["statu"]) == (ma.KIP_ADA_STATU, "SANAYİ ALANI", "ORGANİZE SANAYİ BÖLGESİ")
        and (onl["kip"], onl["statu"]) == (ma.KIP_STATU, "ÖNLEMLİ ALAN") and fs["kip"] == ma.KIP_FONKSIYONSUZ
        and not fs["eslesmedi"] and yok["kip"] == ma.KIP_FONKSIYONSUZ and yok["eslesmedi"])
    _ok("standart genişlik: en yakın, en az 7 m",
        [ma.standart_genislik(w) for w in (3, 8.4, 8.6, 11.2, 13.4, 19.9, 22.4, 80)] == [7, 7, 10, 12, 12, 20, 20, 50])
    ham = [12.3, 11.6, None, 12.9, 19.8, 20.4]
    boy = [50, 50, 30, 50, 60, 60]
    out = ma.yumusat(ham, boy, [[0, 1, 2, 3, 4, 5]])
    _ok("yumuşatma: gürültü tek değere iner, ölçülemeyen segment koşunun değerini alır, belirgin farkta değişir",
        out[0] == out[1] == out[2] == out[3] and abs(out[0] - 12.3) < 0.7 and out[4] == out[5] and out[4] > 19,
        str(out))
    tablo = {"A": {"kip": ma.KIP_ADA, "hedef": "PARK VE YEŞİL ALAN", "statu": None}}
    yol = os.path.join(tempfile.mkdtemp(prefix="nip-meri-json-"), "esleme.json")
    ma.esleme_kaydet(yol, tablo)
    _ok("eşleme tablosu JSON olarak kaydedilir ve yüklenir", ma.esleme_yukle(yol) == tablo)
    _ok("eşleme doğrulaması katalogda olmayan hedefi bulur",
        ma.esleme_dogrula({"x": {"kip": ma.KIP_ADA, "hedef": "OLMAYAN"}}) and not ma.esleme_dogrula(tablo))
    shutil.rmtree(os.path.dirname(yol), ignore_errors=True)


def test_mozaik_ve_genislik():
    from pln3113_nip.core import meri_aktar as ma
    print("Mozaik ve genişlik tahmini")
    ada, yol, _s = _katmanlar()
    ozet = ma.kaynak_ozeti(ada, "plan_fonksiyon", "nipfonksiyon")
    esleme = ma.otomatik_esleme(ozet)
    parcalar, _r = ma.kaynak_parcalari(ada, "plan_fonksiyon", esleme, "nipfonksiyon")
    mozaik, r = ma.mozaik_kur(parcalar)
    _ok("kopya tek kalır, statü mozaiğe girmez, iki çakışma oyulur",
        r["kopya"] == 1 and r["celisen_kopya"] == 0 and r["parca"] == 7 and r["oyulan"] == 2, str(r))
    egitim = [p for p in mozaik if p.hedef == "EĞİTİM ALANI"]
    sanayi = [p for p in mozaik if p.hedef == "SANAYİ ALANI"]
    bha = [p for p in mozaik if p.hedef == "BELEDİYE HİZMET ALANI"]
    _ok("küçük üstte: ilkokul bütün, OSB ondan oyulmuş; kısmi çakışmada küçük (BHA) bütün",
        len(egitim) == 1 and abs(egitim[0].geom.area() - 1200) < 0.01
        and abs(sanayi[0].geom.area() - (90 * 94 - 1200)) < 0.01 and abs(bha[0].geom.area() - 40 * 94) < 0.01)
    akslar = [g for f in yol.getFeatures() if f.hasGeometry() for g in ma._cizgiler(f.geometry())]
    temiz, t = ma.akslari_temizle(akslar)
    sol = [g for g in temiz if abs(g.boundingBox().xMinimum() - X0 - 100) < 1e-6]
    _ok("aks kopyası ayıklanır, T ucu yatay aksa bağlanır",
        t["kopya"] == 1 and t["baglanan_uc"] == 1 and len(sol) == 1
        and abs(sol[0].boundingBox().yMaximum() - Y0 - 100) < 1e-6, str(t))
    ayar = ma.MeriAyarlari(ada, "plan_fonksiyon")
    segler = [_cizgi((0, 100), (100, 100)), _cizgi((100, 100), (200, 100)), _cizgi((200, 100), (300, 100)),
              _cizgi((100, 0), (100, 100)), _cizgi((200, 0), (200, 100)), _cizgi((200, 100), (200, 200))]
    sonuc, ham = ma.genislikleri_tahmin(segler, [p.geom for p in mozaik], ayar)
    gercek = [12, 12, 12, 10, 20, 20]
    _ok("ölçülen genişlikler ±0,5 m", all(h is not None and abs(h - g) <= 0.5 for h, g in zip(ham, gercek)),
        str([round(h, 2) if h else h for h in ham]))
    _ok("yuvarlama sonrası tam ve hepsi tahmin edildi", [w for w, _t in sonuc] == gercek and all(t for _w, t in sonuc),
        str(sonuc))
    p = ma.yol_profili(20, ayar)
    _ok("20 m ve üstü 1. derece (refüjlü), altı 2. derece (refüjsüz); enkesit toplamı genişlik",
        p.yol_tipi == "1DereceYol" and p.refuj > 0 and abs(p.toplam_genislik - 20) < 1e-6
        and ma.yol_profili(12, ayar).yol_tipi == "2DereceYol" and ma.yol_profili(12, ayar).refuj == 0
        and abs(ma.yol_profili(7, ayar).toplam_genislik - 7) < 1e-6)


def _yukle(gpkg):
    from pln3113_nip.core import nip_birlesik as nb
    alan = QgsVectorLayer(f"{gpkg}|layername=nip_alan", "alan", "ogr")
    cizgi = QgsVectorLayer(f"{gpkg}|layername=nip_cizgi", "cizgi", "ogr")
    _ = nb
    return alan, cizgi


def _fonksiyon_at(alan, x, y):
    n = QgsGeometry.fromPointXY(_p(x, y))
    for f in alan.getFeatures():
        tur = f["mpyy_tur"]
        if f.geometry().contains(n) and (_bos(tur) or tur not in ("DigerYolNesneleri", "PlanSiniri", "OnlemliAlan",
                                                                 "IlanEdilenClsmaAlan")):
            return f
    return None


def test_tam_aktarim(tmpdir):
    from pln3113_nip.core import meri_aktar as ma
    print("Tam aktarım (yeni birleşik gpkg)")
    ada, yol, sinir = _katmanlar()
    statu_k = QgsVectorLayer(f"Polygon?crs={KRS}", "sit", "memory")
    f = QgsFeature()
    f.setGeometry(_dik(10, 10, 60, 60))
    statu_k.dataProvider().addFeatures([f])
    gpkg = os.path.join(tmpdir, "aktarim.gpkg")
    ayar = ma.MeriAyarlari(ada, "plan_fonksiyon", yedek_alan="nipfonksiyon", ada_no_alani="adano", yol_katmani=yol,
                           sinir_katmani=sinir, statu_katmanlari=[(statu_k, "KENTSEL SİT ALANI")], hedef_gpkg=gpkg)
    r = ma.meri_aktar(ayar)
    print("    " + ma.rapor_metni(r).replace("\n", "\n    "))
    alan, cizgi = _yukle(gpkg)
    turler = {}
    for f in alan.getFeatures():
        turler.setdefault(f["mpyy_tur"] if not _bos(f["mpyy_tur"]) else "", []).append(f)
    sinirlar = turler.get("PlanSiniri", [])
    _ok("plan sınırı PlanSiniri olarak yazıldı (60 000 m²)",
        len(sinirlar) == 1 and abs(sinirlar[0].geometry().area() - 60000) < 0.01
        and sinirlar[0]["fonksiyon"] == "PLAN ONAMA SINIRI")
    akslar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    platform = QgsGeometry.unaryUnion([f.geometry() for f in turler.get("DigerYolNesneleri", [])])
    genislik = sorted((round(f.geometry().length()), f["YolGenisligi"], f["YolTip"], f["fonksiyon"]) for f in akslar)
    _ok("akslar düğümden düğüme 6 parça, genişlik ve tip doğru",
        len(akslar) == 6
        and sorted((f["YolGenisligi"], f["YolTip"]) for f in akslar)
        == [(10.0, "2DereceYol")] + [(12.0, "2DereceYol")] * 3 + [(20.0, "1DereceYol")] * 2
        and all(f["fonksiyon"] == ("BİRİNCİ DERECE YOL" if f["YolTip"] == "1DereceYol" else "İKİNCİ DERECE YOL")
                for f in akslar), str(genislik))
    sol = next(f for f in akslar if abs(f.geometry().boundingBox().xMinimum() - X0 - 100) < 1e-6
               and f.geometry().boundingBox().height() > 50)
    _ok("T ucu bağlandı (sol dikey aks yatay aksa değiyor)", abs(sol.geometry().boundingBox().yMaximum() - Y0 - 100) < 1e-6)
    _ok("ağ kuruldu: platform her aksı örtüyor, ada kenarı var",
        all(f.geometry().buffer(1.0, 4).intersection(_dik(1, 1, 299, 199)).difference(platform).area() < 0.01
            for f in akslar)
        and len(kenar) > 0 and len(turler.get("DigerYolNesneleri", [])) > 0, f"{len(kenar)} kenar")
    beklenen = [((50, 50), MEVCUT_ORTA), ((150, 50), "PARK VE YEŞİL ALAN"), ((230, 80), "SANAYİ ALANI"),
                ((265, 40), "EĞİTİM ALANI"), ((50, 150), GELISME_DUSUK), ((175, 150), "BELEDİYE HİZMET ALANI"),
                ((250, 150), None)]
    yanlis = []
    for (x, y), fonk in beklenen:
        f = _fonksiyon_at(alan, x, y)
        bulunan = None if f is None or _bos(f["fonksiyon"]) else f["fonksiyon"]
        if f is None or bulunan != fonk:
            yanlis.append(((x, y), bulunan))
    _ok("bloklar doğru fonksiyonu aldı (eşleşmeyen metin fonksiyonsuz ada)", not yanlis, str(yanlis))
    mevcut = _fonksiyon_at(alan, 50, 50)
    _ok("MPYY türü ve kodlar yazıldı", mevcut["mpyy_tur"] == "MevcutKonut"
        and mevcut["MevcutKonutYogunluk"] == "Orta151-300HA" and mevcut["ust_grup"] == "ALAN KULLANIMLARI")
    egitim, bha, gel = (_fonksiyon_at(alan, *p) for p in ((265, 40), (175, 150), (50, 150)))
    _ok("bölünen bloğun parçaları meri sınırlarında (eğitim 1200 m², BHA ~40 x 88, gelişme ~150 x 88)",
        abs(egitim.geometry().area() - 1200) < 1.0 and egitim.geometry().boundingBox().width() < 30.5
        and abs(bha.geometry().boundingBox().xMinimum() - X0 - 150) < 0.01
        and abs(gel.geometry().boundingBox().xMaximum() - X0 - 150) < 0.01,
        f"{egitim.geometry().area():.1f} {bha.geometry().area():.1f} {gel.geometry().area():.1f}")
    adalar = [f for t, fs in turler.items() if t not in ("DigerYolNesneleri", "PlanSiniri", "OnlemliAlan",
                                                           "IlanEdilenClsmaAlan", "SitAlanlari") for f in fs]
    cakisma = sum(a.geometry().intersection(b.geometry()).area() for i, a in enumerate(adalar) for b in adalar[i + 1:])
    _ok("adalar birbiriyle ve yol platformuyla çakışmıyor",
        cakisma < 0.5 and sum(a.geometry().intersection(platform).area() for a in adalar) < 0.5, f"{cakisma:.2f}")
    onl = turler.get("OnlemliAlan", [])
    osb = turler.get("IlanEdilenClsmaAlan", [])
    sit = turler.get("SitAlanlari", [])
    _ok("statüler statü olarak: önlemli alan 4900 m², OSB 8460 m², ek katmandan kentsel sit",
        len(onl) == 1 and abs(onl[0].geometry().area() - 4900) < 0.01 and len(osb) == 1
        and abs(osb[0].geometry().area() - 8460) < 0.01 and osb[0]["fonksiyon"] == "ORGANİZE SANAYİ BÖLGESİ"
        and len(sit) == 1 and sit[0]["fonksiyon"] == "KENTSEL SİT ALANI")
    nolar = {f["AdaNo"] for f in adalar if not _bos(f["AdaNo"])}
    _ok("ada numaraları: kaynaktan gelen korunur, kalanlar numaralanır",
        {"101", "102"} <= nolar and len(nolar) == len(adalar), f"{sorted(nolar)} / {len(adalar)}")
    y, m, b = r["yol"], r["mozaik"], r["blok"]
    _ok("rapor: yol sayıları", (y["girdi"], y["bos"], y["kopya"], y["baglanan_uc"], y["segment"], y["tahmin_edilemeyen"])
        == (5, 1, 1, 1, 6, 0) and y["genislik"] == {10: 1, 12: 3, 20: 2}
        and y["tip"] == {"2DereceYol": 4, "1DereceYol": 2}, str(y))
    _ok("rapor: eşleme, eşleşmeyen, varsayılan yoğunluk, kopya ve oyulan",
        [e["anahtar"] for e in r["eslesmeyen"]] == ["Uzay Üssü Alanı"] and r["yogunluk_varsayilan"]["ada"] == 1
        and m["kopya"] == 1 and m["oyulan"] == 2 and r["statu"]["ÖNLEMLİ ALAN"]["adet"] == 1, str(m))
    _ok("rapor: bloklar (5 blok; 3 tek fonksiyon, 2 bölünen, 1 fonksiyonsuz)",
        b["blok"] == 5 and b["tek_fonksiyon"] == 3 and b["bolunen"] == 2 and b["parca"] == 4, str(b))
    fark = {e["kullanim"]: e for e in r["fark"]}
    _ok("rapor: kullanım farkı (park meride 7990 m², yeni planda köşe yuvarlamasıyla biraz az)",
        abs(fark["PARK VE YEŞİL ALAN"]["meri_ha"] - 0.799) < 0.001
        and -0.05 < fark["PARK VE YEŞİL ALAN"]["fark_ha"] <= 0.0, str(fark.get("PARK VE YEŞİL ALAN")))
    _ok("rapor: plan denetimi ve e-Plan ön denetimi çalıştı",
        isinstance(r.get("plan_denetimi"), dict) and "denetim çalışmadı" not in r["plan_denetimi"]
        and "denetim çalışmadı" not in r["eplan"]["ozet"], f"{r.get('plan_denetimi')} {r.get('eplan')}")
    return r


def test_iptal(tmpdir):
    from pln3113_nip.core import meri_aktar as ma
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    print("İptal: yarım veritabanı kalmaz")
    ada, yol, sinir = _katmanlar()
    gpkg = os.path.join(tmpdir, "iptal.gpkg")
    ayar = ma.MeriAyarlari(ada, "plan_fonksiyon", yol_katmani=yol, sinir_katmani=sinir, hedef_gpkg=gpkg)
    for esik in (0.1, 0.5, 0.85):
        try:
            ma.meri_aktar(ayar, lambda o, _m, esik=esik: o < esik)
            iptal = False
        except mr.IslemIptal:
            iptal = True
        _ok(f"yeni gpkg: %{int(esik * 100)}'de iptal edilince dosya silinir",
            iptal and not os.path.exists(gpkg) and mr._ILERLEME[0] is None)
    # Yüklü plan: iptalde katmanlar geri alınır, plan boş kalır.
    proje = QgsProject.instance()
    proje.clear()
    plan = os.path.join(tmpdir, "yuklu.gpkg")
    create_nip_workspace(plan, crs=KRS, schema_type="mpyy_birlesik")
    load_nip_layers(plan, project=proje)
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    alan, cizgi = birlesik_katman("alan", proje), birlesik_katman("cizgi", proje)
    ayar = ma.MeriAyarlari(ada, "plan_fonksiyon", yol_katmani=yol, sinir_katmani=sinir, hedef_proje=proje)
    try:
        ma.meri_aktar(ayar, lambda o, _m: o < 0.85)
        iptal = False
    except mr.IslemIptal:
        iptal = True
    _ok("yüklü plan: iptalde düzenlemeler geri alınır (plan boş, düzenleme kipinde değil)",
        iptal and alan.featureCount() == 0 and cizgi.featureCount() == 0 and not alan.isEditable()
        and not cizgi.isEditable())
    r = ma.meri_aktar(ayar)
    _ok("yüklü plana aktarım kaydedilir",
        alan.featureCount() > 0 and not alan.isEditable() and r["yol"]["segment"] == 6, str(alan.featureCount()))
    try:
        ma.meri_aktar(ayar)
        dolu = False
    except ValueError:
        dolu = True
    _ok("dolu plana onaysız ekleme reddedilir", dolu)
    proje.clear()


def test_algoritma(tmpdir):
    print("Processing algoritması")
    from qgis.core import QgsProcessingContext, QgsProcessingFeedback

    from pln3113_nip.algorithms.alg_meri_aktar import MeriAktarAlgorithm
    from pln3113_nip.core import meri_aktar as ma
    ada, yol, sinir = _katmanlar()
    proje = QgsProject.instance()
    proje.addMapLayers([ada, yol, sinir])
    esleme = os.path.join(tmpdir, "esleme.json")
    ma.esleme_kaydet(esleme, {"Uzay Üssü Alanı": {"kip": ma.KIP_ADA, "hedef": "TEKNİK ALTYAPI ALANI"}})
    alg = MeriAktarAlgorithm()
    alg.initAlgorithm()
    ctx = QgsProcessingContext()
    ctx.setProject(proje)
    gpkg = os.path.join(tmpdir, "alg.gpkg")
    sonuc = alg.run({"ADA": ada, "FONKSIYON": "plan_fonksiyon", "YEDEK": "nipfonksiyon", "YOL": yol, "SINIR": sinir,
                     "ESLEME": esleme, "CIKTI": gpkg, "YUKLE": False}, ctx, QgsProcessingFeedback())
    cikti = sonuc[0] if isinstance(sonuc, tuple) else sonuc
    alan, _c = _yukle(gpkg)
    f = _fonksiyon_at(alan, 250, 150)
    _ok("algoritma çalışır; eşleme JSON'u kullanılır (eşleşmeyen metin tablodan hedef alır)",
        os.path.exists(gpkg) and f is not None and f["fonksiyon"] == "TEKNİK ALTYAPI ALANI" and cikti.get("RAPOR"),
        str(cikti.keys() if isinstance(cikti, dict) else cikti))
    proje.clear()


def test_pencere(tmpdir):
    print("Sihirbaz penceresi (offscreen)")
    from pln3113_nip.core import meri_aktar as ma
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.maptools.meri_aktar_penceresi import MeriAktarPenceresi
    proje = QgsProject.instance()
    proje.clear()
    ada, yol, sinir = _katmanlar()
    proje.addMapLayers([ada, yol, sinir])
    p = MeriAktarPenceresi()
    p.cmb_ada.setLayer(ada)
    p.cmb_yol.setLayer(yol)
    p.cmb_sinir.setLayer(sinir)
    _ok("alanlar kendiliğinden seçilir (plan_fonksiyon, nipfonksiyon, adano)",
        (p.fld_fonk.currentField(), p.fld_yedek.currentField(), p.fld_adano.currentField())
        == ("plan_fonksiyon", "nipfonksiyon", "adano"))
    p.tabloyu_doldur(otomatik=True)
    satirlar = {p.tbl.item(n, 0).text(): n for n in range(p.tbl.rowCount())}
    osb = satirlar.get("Organize Sanayi Bölgesi")
    _ok("eşleme tablosu: 8 kaynak metin, OSB ada + statü, eşleşmeyen işaretli",
        p.tbl.rowCount() == 8 and osb is not None and p.tbl.cellWidget(osb, 3).currentData() == ma.KIP_ADA_STATU
        and "eşleşmedi" in p.tbl.item(satirlar["Uzay Üssü Alanı"], 6).text())
    n = satirlar["Uzay Üssü Alanı"]
    p.tbl.cellWidget(n, 3).setCurrentIndex(p.tbl.cellWidget(n, 3).findData(ma.KIP_ADA))
    p.tbl.cellWidget(n, 4).setCurrentText("SPOR ALANI")
    p.fw_hedef.setFilePath(os.path.join(tmpdir, "pencere.gpkg"))
    r = p.aktar(ilerleme_penceresi=False)
    alan = birlesik_katman("alan", proje)
    f = _fonksiyon_at(alan, 250, 150) if alan is not None else None
    _ok("pencereden aktarım: tablodaki elle seçim uygulanır, sonuç projeye yüklenir, rapor gösterilir",
        alan is not None and f is not None and f["fonksiyon"] == "SPOR ALANI" and "Bloklar:" in p.txt_rapor.toPlainText()
        and r["yol"]["segment"] == 6)
    _ok("son eşleme tablosu QgsSettings'te", ma.son_esleme().get("Uzay Üssü Alanı", {}).get("hedef") == "SPOR ALANI")
    p.close()
    p.deleteLater()
    proje.clear()


def run_all(tmpdir):
    test_saf()
    test_mozaik_ve_genislik()
    test_tam_aktarim(tmpdir)
    test_iptal(tmpdir)
    test_algoritma(tmpdir)
    test_pencere(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-meri-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-meri-")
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

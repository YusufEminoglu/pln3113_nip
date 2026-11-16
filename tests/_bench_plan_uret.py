# -*- coding: utf-8 -*-
"""bench_plan_olcek için sentetik öğrenci planı: birleşik MPYY GeoPackage (Plan Çiz verisi).

Sabit tohumla belirlenimcidir: aynı hektar, tohum ve üreteç sürümü her zaman aynı planı verir.
Plan, öğrencinin Plan Çiz'de çizdiğine benzer:

- plan onama sınırı (PlanSiniri, köşeleri pahlı dikdörtgen);
- iki yönde birinci derece yollar (refüjlü, 25 m): doğu-batı kıvrımlı, kuzey-güney eğik;
- aralarında ~340 m arayla ikinci derece toplayıcılar (19 m ve 13 m), hafif açılı;
- ana yolların çevirdiği her hücrede kendi açısıyla (0°, kimi hücrede 7-27°) yerel yol ızgarası
  (10 m ve 7 m), plan sınırını 25 m aşan uçlar;
- adaların bir kısmında çıkmaz yol (yarısında dönüş cebi);
- ana yol kesişimlerinde dönel kavşak, ana yol-toplayıcı kesişiminde kanalize kavşak, ana yola
  bağlanan yerel yollarda sağ giriş-sağ çıkış (uygulanabildiği kadar);
- adalarda konut (yoğunluklu), ticaret-konut, donatı ve yeşil alan fonksiyonları, ~%10'u
  fonksiyonsuz; ada numaraları.

Ağ, motorun tam kurmasıyla ("Yol Ağını Onar": yol_agini_guncelle) kurulur; adalar adalari_uret ile
kapanır. Kayıtlı test takımına girmez; bench_plan_olcek önbelleği doldururken bu modülü ayrı bir
süreçte çalıştırır:

    python-qgis-ltr.bat -m pln3113_nip.tests._bench_plan_uret --ha 150 --cikti PLAN.gpkg
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

URETEC_SURUMU = 1
TOHUM = 3113
X0, Y0 = 500000.0, 4200000.0
EN_BOY = 1.3  # planın eni / boyu
ASIM = 60.0  # ana yolların plan sınırını aşan boyu (m)
YEREL_ASIM = 25.0  # sınıra ulaşan yerel yolların aşan boyu (m)
TOPLAYICI_ARALIGI = 340.0
ANA_ARALIGI = 1000.0

# Yol sınıfları: Yolorta nitelikleri. YolGenisligi varsayılan değer ifadesiyle enkesitten hesaplanır.
_YOL = {"fonksiyon": "İKİNCİ DERECE YOL", "YolTip": "2DereceYol", "RefujGenisligi": 0.0}
SINIFLAR = {
    "ana": {"fonksiyon": "BİRİNCİ DERECE YOL", "YolTip": "1DereceYol", "SolSeritSayisi": 2, "SagSeritSayisi": 2,
            "SeritGenisligi": 3.5, "RefujGenisligi": 3.0, "SolKaldirimGenisligi": 4.0,
            "SagKaldirimGenisligi": 4.0, "KoseYaricapi": 6.0},  # 25 m
    "toplayici": dict(_YOL, SolSeritSayisi=2, SagSeritSayisi=2, SeritGenisligi=3.25, SolKaldirimGenisligi=3.0,
                      SagKaldirimGenisligi=3.0, KoseYaricapi=4.0),  # 19 m
    "toplayici_dar": dict(_YOL, SolSeritSayisi=1, SagSeritSayisi=1, SeritGenisligi=3.5, SolKaldirimGenisligi=3.0,
                          SagKaldirimGenisligi=3.0, KoseYaricapi=4.0),  # 13 m
    "yerel": dict(_YOL, SolSeritSayisi=1, SagSeritSayisi=1, SeritGenisligi=3.0, SolKaldirimGenisligi=2.0,
                  SagKaldirimGenisligi=2.0, KoseYaricapi=3.0),  # 10 m
    "yerel_dar": dict(_YOL, SolSeritSayisi=1, SagSeritSayisi=1, SeritGenisligi=2.5, SolKaldirimGenisligi=1.0,
                      SagKaldirimGenisligi=1.0, KoseYaricapi=3.0),  # 7 m
}

# Ada fonksiyonları: (pay, fonksiyon, ek nitelikler). Kalan pay (~%10) fonksiyonsuz kalır (çizim sürüyor).
FONKSIYONLAR = (
    (0.22, "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)", {"YogunlukDeger": 200}),
    (0.12, "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) YÜKSEK (251-400 KİŞİ/HA)", {"YogunlukDeger": 320}),
    (0.08, "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)", {"YogunlukDeger": 100}),
    (0.07, "MEVCUT KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (151-300 KİŞİ/HA)", {"YogunlukDeger": 250}),
    (0.08, "TİCARET-KONUT ALANI", {}),
    (0.06, "EĞİTİM ALANI", {}),
    (0.02, "SAĞLIK ALANI", {}),
    (0.02, "İBADET ALANI", {}),
    (0.03, "SOSYAL TESİS ALANI", {}),
    (0.02, "SEMT SPOR ALANI", {}),
    (0.11, "PARK VE YEŞİL ALAN", {}),
    (0.04, "PASİF YEŞİL ALAN", {}),
    (0.01, "TEKNİK ALTYAPI ALANI", {}),
)


def _adimlar(bas: float, son: float, adim: float) -> list:
    n = max(1, int(math.ceil((son - bas) / adim)))
    return [bas + (son - bas) * i / n for i in range(n + 1)]


def _nokta(x: float, y: float):
    from qgis.core import QgsPointXY
    return QgsPointXY(X0 + x, Y0 + y)


def _cizgi(noktalar):
    from qgis.core import QgsGeometry
    return QgsGeometry.fromPolylineXY([_nokta(x, y) for x, y in noktalar])


def _parcalar(g) -> list:
    """Çizgi geometrisinin tek parçalı çizgileri."""
    from qgis.core import QgsGeometry, QgsWkbTypes
    if g is None or g.isEmpty() or g.type() != QgsWkbTypes.GeometryType.LineGeometry:
        if g is not None and not g.isEmpty() and g.isMultipart():
            return [p for q in g.asGeometryCollection() for p in _parcalar(q)]
        return []
    if g.isMultipart():
        return [QgsGeometry.fromPolylineXY(pl) for pl in g.asMultiPolyline() if len(pl) >= 2]
    return [g]


def _yuzler(cizgiler, sinir) -> list:
    """Çizgilerin (ve sınır halkasının) çevirdiği, sınırın içindeki yüzler; belirlenimci sırada."""
    from qgis.core import QgsGeometry
    halka = QgsGeometry(sinir.constGet().boundary())
    dugumlu = QgsGeometry.unaryUnion(list(cizgiler) + [halka])
    yuzler = [QgsGeometry(p) for p in QgsGeometry.polygonize([dugumlu]).asGeometryCollection()]
    yuzler = [y for y in yuzler if y.area() > 1.0 and sinir.contains(y.pointOnSurface())]
    return sorted(yuzler, key=lambda y: (round(y.pointOnSurface().asPoint().y(), 1),
                                         round(y.pointOnSurface().asPoint().x(), 1)))


def _uzat(g, sinir_halkasi, boy: float):
    """Plan sınırına değen ucu çizgi doğrultusunda dışarı uzatır."""
    from qgis.core import QgsGeometry, QgsPointXY
    pl = g.asPolyline()
    if len(pl) < 2:
        return g
    for bas in (True, False):
        uc, onceki = (pl[0], pl[1]) if bas else (pl[-1], pl[-2])
        if sinir_halkasi.distance(QgsGeometry.fromPointXY(uc)) > 0.05:
            continue
        dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
        n = math.hypot(dx, dy)
        if n <= 0:
            continue
        yeni = QgsPointXY(uc.x() + dx / n * boy, uc.y() + dy / n * boy)
        if bas:
            pl = [yeni] + list(pl)
        else:
            pl = list(pl) + [yeni]
    return QgsGeometry.fromPolylineXY(pl)


def ag_tasarimi(ha: float, tohum: int = TOHUM) -> dict:
    """Planın geometrisi (QGIS'e yazmadan): sınır, akslar ve sınıfları, kavşak çözümü noktaları.

    Dönüş: {"sinir": poligon, "akslar": [(çizgi, sınıf, ek nitelik)], "ana_kesisim": [nokta],
    "ana_toplayici": [nokta], "cikmaz": int, "en": m, "boy": m}"""
    from qgis.core import QgsGeometry, QgsPointXY
    rnd = random.Random(tohum * 1009 + int(round(ha * 10)))  # nosec B311 - belirlenimci test verisi
    alan_m2 = ha * 1e4
    en = math.sqrt(alan_m2 * EN_BOY)
    boy = alan_m2 / en
    pah = [rnd.uniform(10.0, 60.0) for _ in range(4)]
    # Pahların götürdüğü alan eklenir: sınır istenen hektarı tutar.
    olcek = math.sqrt(alan_m2 / (alan_m2 - sum(p * p / 2.0 for p in pah)))
    en, boy = en * olcek, boy * olcek
    sinir = QgsGeometry.fromPolygonXY([[_nokta(*p) for p in (
        (pah[0], 0), (en - pah[1], 0), (en, pah[1]), (en, boy - pah[2]), (en - pah[2], boy), (pah[3], boy),
        (0, boy - pah[3]), (0, pah[0]), (pah[0], 0))]])
    halka = QgsGeometry(sinir.constGet().boundary())

    akslar = []
    ana_dy, ana_kg = [], []
    n_dy, n_kg = max(1, round(boy / ANA_ARALIGI)), max(1, round(en / ANA_ARALIGI))
    ana_y = [boy * (k + 0.5) / n_dy for k in range(n_dy)]
    ana_x = [en * (k + 0.5) / n_kg for k in range(n_kg)]
    for y0 in ana_y:  # doğu-batı: hafif kıvrımlı
        faz = rnd.uniform(0.0, 2 * math.pi)
        g = _cizgi([(x, y0 + 16.0 * math.sin(2 * math.pi * x / (0.9 * en) + faz))
                    for x in _adimlar(-ASIM, en + ASIM, 40.0)])
        ana_dy.append(g)
    for x0 in ana_x:  # kuzey-güney: eğik
        egim = math.tan(math.radians(rnd.choice((-1, 1)) * rnd.uniform(4.0, 9.0)))
        ana_kg.append(_cizgi([(x0 + (y - boy / 2) * egim, y) for y in (-ASIM, boy + ASIM)]))
    for g in ana_dy + ana_kg:
        akslar.append((g, "ana", {}))
    toplayicilar = []
    j = 0
    y = TOPLAYICI_ARALIGI / 2
    while y < boy - 100.0:
        if all(abs(y - a) > 140.0 for a in ana_y):
            egim = math.tan(math.radians(rnd.uniform(-2.5, 2.5)))
            toplayicilar.append((_cizgi([(x, y + (x - en / 2) * egim) for x in (-ASIM, en + ASIM)]),
                                 "toplayici" if j % 2 == 0 else "toplayici_dar"))
            j += 1
        y += TOPLAYICI_ARALIGI
    x = TOPLAYICI_ARALIGI / 2
    while x < en - 100.0:
        if all(abs(x - a) > 160.0 for a in ana_x):
            egim = math.tan(math.radians(rnd.uniform(-2.5, 2.5)))
            toplayicilar.append((_cizgi([(x + (yy - boy / 2) * egim, yy) for yy in (-ASIM, boy + ASIM)]),
                                 "toplayici" if j % 2 == 0 else "toplayici_dar"))
            j += 1
        x += TOPLAYICI_ARALIGI
    akslar += [(g, s, {}) for g, s in toplayicilar]

    ana_kesisim = []
    for a in ana_dy:
        for b in ana_kg:
            k = a.intersection(b)
            if not k.isEmpty():
                ana_kesisim.append(QgsPointXY(k.asPoint()) if not k.isMultipart() else QgsPointXY(k.asMultiPoint()[0]))
    ana_toplayici = []
    for a in ana_dy + ana_kg:
        for b, _s in toplayicilar:
            k = a.intersection(b)
            if not k.isEmpty() and not k.isMultipart() and sinir.buffer(-80.0, 4).contains(k):
                ana_toplayici.append(QgsPointXY(k.asPoint()))

    # Yerel ızgara: ana yolların çevirdiği her hücrede kendi açısıyla. Kavşak çözümü verilecek ana yol
    # kesişimlerinin çevresinde yerel yol ucu bırakılmaz (dönel kavşak komşu kavşağa taşmasın).
    ana_cizgiler = [g for g, _s, _e in akslar]
    yasak = [QgsGeometry.fromPointXY(p).buffer(60.0, 8) for p in ana_kesisim + ana_toplayici]
    yerel = []
    tasma = math.hypot(en, boy) + 2 * ASIM
    for hucre in _yuzler(ana_cizgiler, sinir):
        aci = 0.0 if rnd.random() < 0.55 else rnd.choice((-14.0, -8.0, 7.0, 12.0, 18.0, 27.0))
        derinlik, uzunluk = rnd.uniform(66.0, 96.0), rnd.uniform(112.0, 182.0)
        ic = hucre.buffer(-30.0, 4)
        tepe = [hucre.vertexAt(i) for i in range(hucre.constGet().nCoordinates())]
        merkez = hucre.centroid().asPoint()
        for yon, aralik in ((aci, derinlik), (aci + 90.0, uzunluk)):
            dx, dy = math.cos(math.radians(yon)), math.sin(math.radians(yon))
            nx, ny = -dy, dx
            izler = [p.x() * nx + p.y() * ny for p in tepe]
            s0 = merkez.x() * dx + merkez.y() * dy  # hücre merkezinin çizgi doğrultusundaki izi
            t, t_son = min(izler) + rnd.uniform(0.4, 0.6) * aralik, max(izler) - 25.0
            while t < t_son:
                # p·n = t doğrusu, hücre merkezinin hizasında ortalanmış, hücreyi aşan boyda.
                cx, cy = nx * t + dx * s0, ny * t + dy * s0
                cizgi = QgsGeometry.fromPolylineXY([QgsPointXY(cx - dx * tasma, cy - dy * tasma),
                                                    QgsPointXY(cx + dx * tasma, cy + dy * tasma)])
                for parca in _parcalar(cizgi.intersection(hucre)):
                    if parca.length() < 35.0 or ic.isEmpty() or parca.intersection(ic).length() < 20.0:
                        continue
                    if any(parca.intersects(y) for y in yasak):
                        continue
                    yerel.append((_uzat(parca, halka, YEREL_ASIM), "yerel" if rnd.random() < 0.8 else "yerel_dar", {}))
                t += aralik
    akslar += yerel

    # Çıkmaz yollar: kimi adada en uzun yol kenarının ortasından adanın içine.
    cikmaz = 0
    bloklar = _yuzler([g for g, _s, _e in akslar], sinir)
    adaylar = [b for b in bloklar if b.area() > 7000.0 and not b.isMultipart()]
    rnd.shuffle(adaylar)
    hedef = max(3, int(round(0.08 * len(bloklar))))
    for b in adaylar:
        if cikmaz >= hedef:
            break
        halka_b = b.asPolygon()[0]
        kenarlar = []
        for p, q in zip(halka_b, halka_b[1:]):
            orta = QgsPointXY((p.x() + q.x()) / 2, (p.y() + q.y()) / 2)
            if halka.distance(QgsGeometry.fromPointXY(orta)) > 1.0:
                kenarlar.append((math.hypot(q.x() - p.x(), q.y() - p.y()), p, q, orta))
        if not kenarlar:
            continue
        boy_k, p, q, orta = max(kenarlar, key=lambda k: k[0])
        if boy_k < 60.0:
            continue
        ex, ey = (q.x() - p.x()) / boy_k, (q.y() - p.y()) / boy_k
        nx, ny = -ey, ex
        if not b.contains(QgsGeometry.fromPointXY(QgsPointXY(orta.x() + nx * 2, orta.y() + ny * 2))):
            nx, ny = -nx, -ny
        boy_c = min(38.0, 0.34 * b.area() / boy_k)
        if boy_c < 18.0:
            continue
        uc = QgsPointXY(orta.x() + nx * boy_c, orta.y() + ny * boy_c)
        cep = rnd.random() < 0.5
        if not b.buffer(-(24.0 if cep else 20.0), 4).contains(QgsGeometry.fromPointXY(uc)):
            continue
        akslar.append((QgsGeometry.fromPolylineXY([orta, uc]), "yerel", {"DonusCebi": 7.0} if cep else {}))
        cikmaz += 1
    return {"sinir": sinir, "akslar": akslar, "ana_kesisim": ana_kesisim, "ana_toplayici": ana_toplayici,
            "cikmaz": cikmaz, "en": en, "boy": boy}


def _yaz(katman, nesneler) -> None:
    """[(geometri, {alan: değer})] katmana tek düzenlemede yazılır ve kaydedilir."""
    from qgis.core import QgsVectorLayerUtils
    alanlar = katman.fields()
    if not katman.startEditing():
        raise RuntimeError(f"{katman.name()} düzenlemeye açılamadı")
    for g, degerler in nesneler:
        nitelik = {alanlar.indexOf(a): v for a, v in degerler.items() if alanlar.indexOf(a) >= 0}
        if not katman.addFeature(QgsVectorLayerUtils.createFeature(katman, g, nitelik)):
            raise RuntimeError(f"{katman.name()} nesnesi eklenemedi")
    if not katman.commitChanges():
        raise RuntimeError(f"{katman.name()} kaydedilemedi: {katman.commitErrors()}")


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def sayimlar(project=None) -> dict:
    """Yüklü plandaki nesne sayıları ve plan sınırının alanı (ha)."""
    from qgis.core import QgsFeatureRequest, QgsProject
    from ..core import nip_birlesik as nb
    project = project or QgsProject.instance()
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    out = {"alan_nesne": alan.featureCount(), "cizgi_nesne": cizgi.featureCount()}
    ai = alan.fields()
    okunan = [a for a in ("mpyy_tur", "fonksiyon", "KavsakTuru") if ai.indexOf(a) >= 0]
    turler = {}
    ada = fonksiyonsuz = kavsak_adasi = 0
    sinir_m2 = 0.0
    from ..core.mpyy_turleri import MOSAIC_TYPES
    for f in alan.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan, ai)):
        tur = f["mpyy_tur"]
        tur = None if _bos(tur) else str(tur)
        turler[tur or "-"] = turler.get(tur or "-", 0) + 1
        if tur == "PlanSiniri" and f.hasGeometry():
            sinir_m2 += f.geometry().area()
        if "KavsakTuru" in okunan and not _bos(f["KavsakTuru"]):
            kavsak_adasi += 1
        elif tur is None:
            ada += 1
            fonksiyonsuz += 1
        elif tur in MOSAIC_TYPES and tur != "DigerYolNesneleri":
            ada += 1
    ci = cizgi.fields()
    yolorta = kenar = 0
    for f in cizgi.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(["mpyy_tur"], ci)):
        yolorta += f["mpyy_tur"] == "Yolorta"
        kenar += f["mpyy_tur"] == "AdaKenari"
    out.update({"ha": round(sinir_m2 / 1e4, 2), "aks": yolorta, "ada_kenari": kenar, "ada": ada,
                "fonksiyonsuz_ada": fonksiyonsuz, "kavsak_adasi": kavsak_adasi,
                "platform_parcasi": turler.get("DigerYolNesneleri", 0)})
    with contextlib.suppress(Exception):
        from ..core import kavsak_cozumu as kc
        from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if not eksik:
            akslar = [(g, p) for _f, g, p in kc._ag_akslari(katmanlar["Yolorta"])]
            out["dugum"] = len(kc.dugumler(akslar))
        cozum = kc.cozum_katmani(project)
        out["kavsak_cozumu"] = cozum.featureCount() if cozum is not None else 0
    return out


def plan_uret(gpkg: str, ha: float, tohum: int = TOHUM, gunluk=print) -> dict:
    """Planı ``gpkg`` dosyasına (yeni) üretir. Dönüş: sayımlar ve aşama süreleri."""
    from qgis.core import QgsFeatureRequest, QgsProject
    from ..core import kavsak_cozumu as kc
    from ..core import nip_birlesik as nb
    from ..core.nip_workspace import create_nip_workspace, load_nip_layers
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver, adalari_uret
    from ..maptools.yol_agi_izleyici import yol_agini_guncelle

    sureler = {}
    t0 = time.perf_counter()

    def asama(ad):
        nonlocal t0
        t = time.perf_counter()
        sureler[ad] = round(t - t0, 2)
        gunluk(f"  [üreteç] {ad}: {t - t0:.1f} s")
        t0 = t

    tasarim = ag_tasarimi(ha, tohum)
    asama("tasarım")
    project = QgsProject.instance()
    project.clear()
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    askida = contextlib.nullcontext()
    with contextlib.suppress(ImportError):
        from ..core.nip_checks import kontrolleri_askiya_al
        askida = kontrolleri_askiya_al()  # Kontrol sanal alanı saklanmaz; üretim hızlansın
    with askida:
        _yaz(alan, [(tasarim["sinir"], {"fonksiyon": "PLAN ONAMA SINIRI", "mpyy_tur": "PlanSiniri"})])
        _yaz(cizgi, [(g, dict(SINIFLAR[s], **ek)) for g, s, ek in tasarim["akslar"]])
        asama(f"aks yazımı ({len(tasarim['akslar'])} aks)")
        kur = yol_agini_guncelle(project)
        asama(f"yol ağı tam kurma ({kur.get('yol')} yol, {kur.get('kavsak')} kavşak, {len(kur.get('hata', []))} uyarı)")
        for h in kur.get("hata", [])[:8]:
            gunluk(f"    uyarı: {h}")
        s = adalari_uret(project, secimle=False)
        asama(f"adalar ({s.get('eklenen')} yeni)")
        yolorta = MpyyYolCizimAraci.katmanlari_bul()[0]["Yolorta"]
        merkez = tasarim["sinir"].centroid().asPoint()
        # Merkeze en yakın iki ana yol kesişiminde dönel kavşak (her çözüm bir yerel kurma: büyük planda pahalı).
        cozumler = [(kc.DONEL, p) for p in sorted(tasarim["ana_kesisim"], key=lambda p: p.sqrDist(merkez))[:2]]
        cozumler += [(kc.KANALIZE, p) for p in sorted(tasarim["ana_toplayici"], key=lambda p: p.sqrDist(merkez))[:2]]
        uygulanan = []
        for tip, p in cozumler:
            try:
                n = kc.dugum_bul(yolorta, p, 40.0)
                if n is None:
                    continue
                kc.cozum_ata(tip, n)
                uygulanan.append(tip)
            except ValueError as exc:
                gunluk(f"    kavşak çözümü {tip} atlandı: {str(exc)[:90]}")
        asama(f"kavşak çözümleri ({', '.join(uygulanan) or 'yok'})")
        # Sağ giriş - sağ çıkış: ana yola bağlanan birkaç yerel yolun T düğümü.
        akslar = kc._ag_akslari(yolorta)
        ag = [(g, p) for _f, g, p in akslar]
        sag = 0
        for n in sorted(kc.dugumler(ag), key=lambda n: n.sqrDist(merkez)):
            if sag >= 2:
                break
            kl = kc.kollar(n, ag)
            if len(kl) != 3 or kc.ana_yol(kl) is None:
                continue
            try:
                kc.cozum_ata(kc.SAG_GIRIS_CIKIS, n)
                sag += 1
            except ValueError as exc:
                gunluk(f"    sağ giriş-çıkış atlandı: {str(exc)[:90]}")
        asama(f"sağ giriş-sağ çıkış ({sag})")

        # Fonksiyonlar: fonksiyonsuz adalar karıştırılıp paylara bölünür.
        rnd = random.Random(tohum * 7919 + int(round(ha * 10)))  # nosec B311 - belirlenimci test verisi
        ai = alan.fields()
        okunan = [a for a in ("mpyy_tur", "KavsakTuru") if ai.indexOf(a) >= 0]
        adalar = sorted(f.id() for f in alan.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan, ai))
                        if _bos(f["mpyy_tur"]) and ("KavsakTuru" not in okunan or _bos(f["KavsakTuru"])))
        rnd.shuffle(adalar)
        # Yol motorunun toplu yazım kipinde: "güncellemede uygula" varsayılanları her nitelik değişikliğinde
        # ~25 katalog sorgusu yapar (ada başına ~1 s). Yazılan nitelikler aynıdır (fonksiyon, tür ve kodlar
        # açıkça yazılır); yalnız son düzenleme tarihi güncellenmez.
        toplu = contextlib.nullcontext()
        with contextlib.suppress(ImportError):
            from ..core.mpyy_road import toplu_duzenleme
            toplu = toplu_duzenleme([alan])
        with toplu:
            bas = 0
            for pay, fonksiyon, ek in FONKSIYONLAR:
                n = int(round(pay * len(adalar)))
                secim = adalar[bas:bas + n]
                bas += n
                if secim:
                    adalara_fonksiyon_ver(fonksiyon, project, hedefler=[(alan, secim)], ek_nitelik=ek)
            asama(f"fonksiyonlar ({bas}/{len(adalar)} ada)")
            with contextlib.suppress(ImportError):
                from ..core.ada_no import numarala
                numarala(project)
                asama("ada numaraları")
    out = sayimlar(project)
    out.update({"istenen_ha": ha, "tohum": tohum, "uretec_surumu": URETEC_SURUMU, "cikmaz_yol": tasarim["cikmaz"],
                "sureler_s": sureler, "kurma_uyarisi": len(kur.get("hata", []))})
    project.clear()
    return out


def wal_kapat(gpkg: str) -> None:
    """GeoPackage'ın WAL günlüğünü ana dosyaya işler (kopyalanabilsin)."""
    with contextlib.suppress(sqlite3.Error):
        con = sqlite3.connect(gpkg)
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="bench_plan_olcek için sentetik plan üretir")
    ap.add_argument("--ha", type=float, required=True)
    ap.add_argument("--cikti", required=True, help="yeni GeoPackage yolu")
    ap.add_argument("--tohum", type=int, default=TOHUM)
    a = ap.parse_args(argv)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
        os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-bench-uretec-")
    for akis in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            akis.reconfigure(errors="backslashreplace")
    from qgis.core import QgsApplication
    app = QgsApplication([], True)
    app.initQgis()
    cikti = str(Path(a.cikti).resolve())
    with contextlib.suppress(FileNotFoundError):
        os.remove(cikti)
    t = time.perf_counter()
    try:
        meta = plan_uret(cikti, a.ha, a.tohum, gunluk=lambda m: print(m, flush=True))
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    meta["uretim_s"] = round(time.perf_counter() - t, 1)
    wal_kapat(cikti)
    Path(cikti + ".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False), flush=True)
    sys.stdout.flush()
    os._exit(0)  # QGIS kapanışına girilmez (TRAPS 4.6); dosyalar süreç bitince bırakılır


if __name__ == "__main__":
    PLUGIN_DIR = Path(__file__).resolve().parent.parent
    if str(PLUGIN_DIR.parent) not in sys.path:
        sys.path.insert(0, str(PLUGIN_DIR.parent))
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Veri hazırlama sayfaları ve araçları (v1.15 B3), gerçek QGIS'te değerleriyle.

Kapsam (madde numaraları geliştirme seti B3 denetim bulgularıdır):
1. Saha/Yapı KAKS ve ortalama kat brüt inşaat alanından (3 katlı blok 3,0 ve 0,12).
2. Kullanım sınıfı tablosu: sınıf -> (nüfus > 0, iş > 0).
3. Geometri onarımı onarılan poligonu düşürmez; onarılamayanı listeler; günlük = çıktı.
4. İş sayısı ada başına bir kez yuvarlanır (40 m²'lik 30 dükkân 25 iş).
5. Önceki çıktı üzerinde yeniden koşu: adaların toplamı özet toplamına eşit.
6. Kopya ayıklama: yalnız öznitelikleri de aynı kopya silinir; benzemeyen poligon kopya sayılmaz.
7. Yol 1. aşama: sol pozitif ofset (doğuya giden aksta sol bordür y = +9).
8. Özel (PROJ) KRS veritabanına gidip döner; paneldeki bellek katmanları KRS nesnesiyle kurulur.
9. e-Plan aktarımı farklı yazımlı aynı yolda kendi girdisini silmez; projede açık çıktıyı reddeder.
10. Saha/Yapı doğrulaması: KULLANIM ve KAT sütunu, fonksiyon sütunu yok, EPSG:4326, uyarılar
    panelde, bayat alan_m2, aynı katman, 500 bina sınırı, tanınmayan fonksiyon.
11. Yol genişliği: "12,5" okunur, "20 m" ve "0" iki uyarı; NULL yol tipi varsayılan.
12. Coğrafi KRS reddi; kaydedilmemiş düzenleme uyarısı (algoritma ve panel).
13. Kavşak kırpma ve toplu platform Plan Çiz kurucusuyla: 312 parçalı ızgara 10 s altı, iptal
    katmanları değiştirmez, düzenleme kipinde tek geri alma adımı.
14. Veritabanı algoritması NoThreading ve üç şema.
16. Processing grup kimliği ve adı bire bir; yardım metni boş araç yok.
17. Zorlanmış hata günlüğe iz yazar; cleaner geçersiz geometriyi yöntem hatası gizlemeden bulur.
18. Ölü kod üretim kodunda kalmaz.
Ayrıca denetimin test boşlukları: yerel şemanın yüklenmesi, aktarımın aynı çıktının üzerine yazması
ve dört panel sayfası (Geometri, Veritabanı, Yollar, Saha/Yapı) panel işleyicileriyle.
İnceleme düzeltmeleri (v1.15 R): istihdam tablosunda olmayan iş alanları ve sözcük eşleşmesi, istihdamı 0
kalan konut dışı ada uyarısı, papyon poligonlar ve NaN öznitelikli kopya, "Yapı Adaları" bina sayılmaz,
"2,5" kat, 1. aşamanın Plan Çiz kesitiyle aynı kenarları.

Çalıştırma (monorepo kökünden, offscreen; iki sürümde):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_veri_degerleri_qgis
    python-qgis.bat     -m pln3113_nip.tests.test_veri_degerleri_qgis
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-veri-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    NULL,
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsMemoryProviderUtils,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)

X0, Y0 = 500000.0, 4200000.0  # EPSG:5253 merkez meridyeni: ölçek ~1, elipsoit alanı ~ düzlem alanı
SAGLAYICI = "pln3113"
_SONUCLAR = []
_TMP = tempfile.mkdtemp(prefix="nip-veri-")
WKB = Qgis.WkbType if hasattr(Qgis, "WkbType") else QgsWkbTypes.Type
NO_THREADING = (Qgis.ProcessingAlgorithmFlag.NoThreading if hasattr(Qgis, "ProcessingAlgorithmFlag")
                else None)


def _ok(ad, kosul, ayrinti=""):
    etiket = "PASS" if kosul else "FAIL"
    print(f"  [{etiket}] {ad}" + (f" - {ayrinti}" if ayrinti else ""), flush=True)
    _SONUCLAR.append(bool(kosul))
    return bool(kosul)


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------

def _pump(saniye=0.05):
    from qgis.PyQt.QtCore import QCoreApplication
    son = time.monotonic() + saniye
    while time.monotonic() < son:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def _katman(tur, alanlar=(), crs="EPSG:5253", ad="k"):
    fields = QgsFields()
    for ad_, tip in alanlar:
        fields.append(QgsField(ad_, tip))
    krs = crs if isinstance(crs, QgsCoordinateReferenceSystem) else QgsCoordinateReferenceSystem(crs)
    return QgsMemoryProviderUtils.createMemoryLayer(ad, fields, tur, krs)


def _ekle(katman, geom, *degerler):
    f = QgsFeature(katman.fields())
    f.setGeometry(geom)
    if degerler:
        f.setAttributes(list(degerler))
    ok, eklenen = katman.dataProvider().addFeatures([f])
    assert ok, katman.dataProvider().lastError()
    return eklenen[0].id()


def _kare(x, y, w, h=None):
    h = w if h is None else h
    return QgsGeometry.fromRect(QgsRectangle(X0 + x, Y0 + y, X0 + x + w, Y0 + y + h))


def _wkt(metin):
    """Yerel koordinatlı WKT'yi (0,0 = X0,Y0) taşır."""
    g = QgsGeometry.fromWkt(metin)
    g.translate(X0, Y0)
    return g


def _cizgi(*noktalar):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in noktalar])


class _GeriBildirim(QgsProcessingFeedback):
    def __init__(self, iptal_orani=None):
        super().__init__()
        self.uyarilar, self.hatalar, self.bilgiler = [], [], []
        self.iptal_orani = iptal_orani

    def pushWarning(self, msg):  # noqa: N802
        self.uyarilar.append(msg)
        super().pushWarning(msg)

    def reportError(self, msg, fatalError=False):  # noqa: N802
        self.hatalar.append(msg)
        super().reportError(msg, fatalError)

    def pushInfo(self, msg):  # noqa: N802
        self.bilgiler.append(msg)
        super().pushInfo(msg)

    def setProgress(self, deger):  # noqa: N802
        super().setProgress(deger)
        if self.iptal_orani is not None and deger >= self.iptal_orani and not self.isCanceled():
            self.cancel()


def _kos(alg_id, params, geri_bildirim=None):
    """Algoritmayı kayıttan kurup koşar: (sonuç, ok, geri bildirim, bağlam)."""
    reg = QgsApplication.processingRegistry()
    alg = reg.createAlgorithmById(f"{SAGLAYICI}:{alg_id}")
    assert alg is not None, alg_id
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    fb = geri_bildirim or _GeriBildirim()
    sonuc, ok = alg.run(params, ctx, fb)
    return sonuc, ok, fb, ctx


def _katman_al(deger, ctx):
    from qgis.core import QgsProcessingUtils
    if isinstance(deger, QgsVectorLayer):
        return deger
    return QgsProcessingUtils.mapLayerFromString(str(deger), ctx)


class KutuKaydi:
    """QMessageBox'ın durağan pencereleri kaydedilir, gösterilmez."""

    def __init__(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        self.kayit = []
        self._eski = {}
        for tur in ("critical", "warning", "information", "question"):
            self._eski[tur] = getattr(QMessageBox, tur)
            setattr(QMessageBox, tur, self._kaydedici(tur))

    def _kaydedici(self, tur):
        from qgis.PyQt.QtWidgets import QMessageBox

        def kaydet(*args, **kwargs):
            self.kayit.append((tur, args[1] if len(args) > 1 else "", args[2] if len(args) > 2 else ""))
            return QMessageBox.StandardButton.Ok
        return staticmethod(kaydet)

    def metin(self):
        return "\n".join(f"{t}|{b}|{m}" for t, b, m in self.kayit)

    def kaldir(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        for tur, islev in self._eski.items():
            setattr(QMessageBox, tur, islev)


class GunlukKaydi:
    """QgsMessageLog iletilerini kaydeder (QGIS 4: messageReceivedWithFormat)."""

    def __init__(self):
        self.kayit = []
        gunluk = QgsApplication.messageLog()
        if hasattr(gunluk, "messageReceivedWithFormat"):
            self._sinyal = gunluk.messageReceivedWithFormat
        else:
            self._sinyal = gunluk.messageReceived[str, str, Qgis.MessageLevel]
        self._sinyal.connect(self._al)

    def _al(self, ileti, etiket, duzey, *_bicim):
        self.kayit.append((ileti, etiket, duzey))

    def kaldir(self):
        self._sinyal.disconnect(self._al)


_DOCK = [None]


def _dock():
    if _DOCK[0] is None:
        from pln3113_nip.dock import TireNipDockWidget
        _DOCK[0] = TireNipDockWidget(None)
        # Plan Çiz'in canlı yol ağı izleyicisi kapatılır: toplu platform testinde Yolorta'ya eklenen
        # akslar ağı kendiliğinden kurmasın, geri alma zinciri katmanları birbirine bağlamasın.
        _DOCK[0].chk_mpyy_canli.setChecked(False)
        _pump(0.1)
    return _DOCK[0]


# ---------------------------------------------------------------------------
# Saha/Yapı (madde 1, 2, 4, 5, 10)
# ---------------------------------------------------------------------------

def _saha_katmanlari(adalar, binalar, ada_alanlari=None, bina_alanlari=None, crs="EPSG:5253"):
    """adalar: [(geom, değerler...)], binalar: [(geom, değerler...)]."""
    from pln3113_nip.core.compat import FIELD_INT, FIELD_STRING
    ada = _katman(WKB.Polygon, ada_alanlari or [("kullanim", FIELD_STRING)], crs, "adalar")
    bina = _katman(WKB.Polygon, bina_alanlari or [("kat", FIELD_INT)], crs, "binalar")
    for g, *d in adalar:
        _ekle(ada, g, *d)
    for g, *d in binalar:
        _ekle(bina, g, *d)
    return ada, bina


def _saha_kos(ada, bina, **ek):
    params = {"ADA_LAYER": ada, "BINA_LAYER": bina, "OUTPUT_ADA": "TEMPORARY_OUTPUT",
              "OUTPUT_OZET": "TEMPORARY_OUTPUT"}
    params.update(ek)
    sonuc, ok, fb, ctx = _kos("tire_saha_bina_nufus", params)
    out = _katman_al(sonuc.get("OUTPUT_ADA"), ctx) if ok else None
    return sonuc, ok, fb, ctx, out


def test_kaks_ve_kat():
    print("1. KAKS ve ortalama kat brüt inşaat alanından")
    binalar = [(_kare(10 + 30 * i, 40, 10), 3) for i in range(3)] + [(_kare(10, 80, 10), 3)]
    ada, bina = _saha_katmanlari([(_kare(0, 0, 100), "Konut Alanı")], binalar)
    sonuc, ok, fb, _ctx, out = _saha_kos(ada, bina)
    f = next(out.getFeatures()) if out else None
    _ok("1 ha'da 4 bina x 100 m² x 3 kat: ORT_KAT 3,0, KAKS 0,12 (önce 2,5 ve 0,102)",
        ok and f is not None and f["ORT_KAT"] == 3.0 and abs(f["FIILI_KAKS"] - 0.12) < 1e-9
        and abs(f["FIILI_TAKS"] - 0.04) < 1e-9,
        f"{f['ORT_KAT'] if f else '-'} / {f['FIILI_KAKS'] if f else '-'} {fb.hatalar}")
    _ok("özet: brüt inşaat 1.200 m², ortalama kat 3,0, KAKS 0,12",
        ok and abs(sonuc["INSAAT_M2"] - 1200) < 0.5 and sonuc["ORT_KAT"] == 3.0 and sonuc["KAKS"] == 0.12,
        f"{sonuc.get('INSAAT_M2')} {sonuc.get('ORT_KAT')} {sonuc.get('KAKS')}")
    _ok("net oran konut sayısına uygulanır: 4 bina x 3 kat net 255 m² / 110 -> 2 konut, 8 konut",
        ok and f["FIILI_KONUT_SAYISI"] == 8, str(f["FIILI_KONUT_SAYISI"] if f else "-"))


SINIF_TABLOSU = (
    # (kullanım, nüfus > 0, iş > 0)
    ("Konut Alanı", True, False),
    ("Karma Kullanım Alanı", True, True),
    ("TicaretKonutAlani", True, True),
    ("Konut + Ticaret", True, True),
    ("Konut Dışı Kentsel Çalışma Alanı", False, True),
    ("Köy Yerleşik Alanı", True, False),
    ("Ticaret Alanı", False, True),
    ("Sanayi Alanı", False, True),
    ("Eğitim Alanı", False, True),
    ("Park", False, False),
    ("Mezarlık Alanı", False, False),
    # İstihdam tablosunda olmayan iş alanları (serbest metin ve Ek-1e kataloğu): iş > 0
    ("Merkezi İş Alanı", False, True),
    ("Kentsel Çalışma Alanı", False, True),
    ("Ofis", False, True),
    ("İşyeri", False, True),
    ("LOJİSTİK TESİS ALANI", False, True),
    ("YÜKSEK ÖĞRETİM ALANI", False, True),
    ("TOPLU İŞYERLERİ", False, True),
    ("ENDÜSTRİ BÖLGESİ", False, True),
    ("SERBEST BÖLGE", False, True),
    ("TEKNOLOJİ GELİŞTİRME BÖLGESİ", False, True),
    ("Mahalle Merkezi", False, True),
    ("Turizm + Konut", True, True),
    ("Yükseköğretim Lojmanları", True, False),
)


def test_sinif_tablosu():
    print("2. Kullanım sınıfı tablosu: sınıf -> (nüfus > 0, iş > 0)")
    from pln3113_nip.core.field_estimator import KARMA, KONUT, NUFUSSUZ, saha_kullanim_sinifi
    adalar, binalar = [], []
    for i, (ad, _n, _i) in enumerate(SINIF_TABLOSU):
        adalar.append((_kare(200 * i, 0, 100), ad))
        binalar.append((_kare(200 * i + 40, 40, 20), 3))  # 400 m² x 3 kat
    ada, bina = _saha_katmanlari(adalar, binalar)
    _sonuc, ok, fb, _ctx, out = _saha_kos(ada, bina)
    satirlar = {f["kullanim"]: (f["FIILI_TAHMINI_NUFUS"] > 0, f["FIILI_ISTIHDAM"] > 0) for f in out.getFeatures()} \
        if ok else {}
    yanlis = [(ad, satirlar.get(ad), (n, i)) for ad, n, i in SINIF_TABLOSU if satirlar.get(ad) != (n, i)]
    _ok("her sınıf beklenen (nüfus > 0, iş > 0) değerini verir", ok and not yanlis, str(yanlis or fb.hatalar))
    _ok("sınıflama işlevi: konut dışı çalışma konut değil, köy yerleşik konut, TİCK karma",
        saha_kullanim_sinifi("Konut Dışı Kentsel Çalışma Alanı") == NUFUSSUZ
        and saha_kullanim_sinifi("KÖY YERLEŞİK ALANI") == KONUT and saha_kullanim_sinifi("TİCK") == KARMA
        and saha_kullanim_sinifi("xyz") is None and saha_kullanim_sinifi(NULL) is None)
    from pln3113_nip.core.field_estimator import is_orani
    from pln3113_nip.core.tire_constants import CANONICAL_EMPLOYMENT_RATES as ORAN
    _ok("sözcük eşleşmesi: 'Mahalle'deki 'hal' pazar değil, tek başına 'Hal' pazar; statü sınırı konut değil",
        is_orani("Mahalle Merkezi") == ORAN["TICARET"] and is_orani("Hal") == ORAN["PAZAR"]
        and is_orani("Mahalle") is None and saha_kullanim_sinifi("KIRSAL YERLEŞİK ALAN SINIRI") == NUFUSSUZ
        and saha_kullanim_sinifi("TOPLU KONUT ALANI SINIRI") == NUFUSSUZ,
        f"{is_orani('Mahalle Merkezi')} {is_orani('Hal')}")


def test_istihdam_ada_basina():
    print("4. İş sayısı ada başına bir kez yuvarlanır")
    binalar = [(_kare(2 + 9 * (i % 10), 5 + 12 * (i // 10), 5, 8), 1) for i in range(30)]  # 30 x 40 m²
    ada, bina = _saha_katmanlari([(_kare(0, 0, 100), "Ticaret Alanı")], binalar)
    _sonuc, ok, fb, _ctx, out = _saha_kos(ada, bina)
    f = next(out.getFeatures()) if out else None
    _ok("40 m²'lik 30 dükkân: 30 x 34 m² net x 0,75 / 30 = 25,5 -> 25 iş (önce 0)",
        ok and f is not None and f["FIILI_ISTIHDAM"] == 25, str(f["FIILI_ISTIHDAM"] if f else fb.hatalar))
    ada_m, bina_m = _saha_katmanlari([(_kare(0, 0, 100), "Mahalle Merkezi")], binalar)
    _sonuc, ok, fb, _ctx, out = _saha_kos(ada_m, bina_m)
    f = next(out.getFeatures()) if out else None
    _ok("'Mahalle Merkezi'nde aynı 30 dükkân 25 iş (önce 'hal' alt dizesiyle 0)",
        ok and f is not None and f["FIILI_ISTIHDAM"] == 25 and f["FIILI_TAHMINI_NUFUS"] == 0,
        str(f["FIILI_ISTIHDAM"] if f else fb.hatalar))


def test_sifir_istihdam_uyarisi():
    print("1. Konut dışı adada katsayısı olmayan kullanım: istihdam 0 uyarılır")
    from pln3113_nip.core.field_estimator import SIFIR_ISTIHDAM
    adalar = [(_kare(0, 0, 100), "Xyz Tesisi"), (_kare(200, 0, 100), "Park"), (_kare(400, 0, 100), "Ofis")]
    binalar = [(_kare(40, 40, 20), 2), (_kare(240, 40, 10), 1), (_kare(440, 40, 20), 2)]
    ada, bina = _saha_katmanlari(adalar, binalar)
    _sonuc, ok, fb, _ctx, out = _saha_kos(ada, bina)
    beklenen = SIFIR_ISTIHDAM.format(n=1, adlar="Xyz Tesisi")
    _ok("katsayısı olmayan konut dışı ada uyarılır; park (bilerek 0) ve ofis (iş var) uyarılmaz",
        ok and beklenen in fb.uyarilar and not any("Park" in u or "Ofis" in u for u in fb.uyarilar
                                                    if u.startswith(beklenen[:20])), str(fb.uyarilar))


def test_ondalik_kat():
    print("4. Kat sayısı ondalık virgülle okunur")
    from pln3113_nip.core.compat import FIELD_STRING
    ada, bina = _saha_katmanlari([(_kare(0, 0, 100), "Konut Alanı")], [(_kare(40, 40, 10), "2,5")],
                                 bina_alanlari=[("kat", FIELD_STRING)])
    _sonuc, ok, fb, _ctx, out = _saha_kos(ada, bina)
    f = next(out.getFeatures()) if out else None
    _ok("'2,5' kat: ortalama kat 2,5, KAKS 0,025 (önce 2 kata kesiliyordu)",
        ok and f is not None and f["ORT_KAT"] == 2.5 and abs(f["FIILI_KAKS"] - 0.025) < 1e-9
        and isinstance(f["FIILI_KONUT_SAYISI"], int), f"{f['ORT_KAT'] if f else fb.hatalar}")


def test_yeniden_kosu():
    print("5. Önceki çıktı üzerinde yeniden koşu")
    adalar = [(_kare(0, 0, 100), "Konut Alanı"), (_kare(200, 0, 100), "Konut Alanı")]
    binalar = [(_kare(x0 + 10 + 25 * j, 40, 10), 2) for x0 in (0, 200) for j in range(4)]
    ada, bina = _saha_katmanlari(adalar, binalar)
    _s1, ok1, _fb1, _c1, out1 = _saha_kos(ada, bina, HANEHALKI=2.85)
    ilk = sorted(f["FIILI_TAHMINI_NUFUS"] for f in out1.getFeatures()) if ok1 else []
    sonuc, ok2, fb2, ctx2, out2 = _saha_kos(out1, bina, HANEHALKI=5.0)
    adalar2 = sorted(f["FIILI_TAHMINI_NUFUS"] for f in out2.getFeatures()) if ok2 else []
    ozet = {f["parametre"]: f["deger"] for f in _katman_al(sonuc["OUTPUT_OZET"], ctx2).getFeatures()} if ok2 else {}
    _ok("ilk koşu (2,85): adalar [24, 24]", ilk == [24, 24], str(ilk))
    _ok("çıktı üzerinde 5,0 ile: adalar [40, 40], toplam = özet = 80 (önce adalar [24, 24], özet 80)",
        adalar2 == [40, 40] and sonuc.get("NUFUS") == 80 == sum(adalar2)
        and ozet.get("Tahmini Fiili Yaşayan Nüfus") == "80 Kişi", f"{adalar2} {sonuc.get('NUFUS')} {ozet}")
    adlar = [fl.name() for fl in out2.fields()] if out2 else []
    _ok("çıktı sütunları tekrarlanmaz (girdinin eski FIILI_* sütunları düşürülür)",
        adlar.count("FIILI_TAHMINI_NUFUS") == 1 and adlar.count("ORT_KAT") == 1 and "kullanim" in adlar,
        str(adlar))


def test_saha_dogrulama():
    print("10. Saha/Yapı doğrulaması")
    from pln3113_nip.algorithms.alg_saha_bina_analysis import AYNI_KATMAN, metre_krs_iletisi
    from pln3113_nip.core.compat import FIELD_DOUBLE, FIELD_INT, FIELD_STRING
    from pln3113_nip.core.field_estimator import NIZAM_SINIRI_UYARISI

    # KULLANIM ve KAT büyük harf
    ada, bina = _saha_katmanlari([(_kare(0, 0, 100), "Konut Alanı")], [(_kare(40, 40, 20), 3)],
                                 ada_alanlari=[("KULLANIM", FIELD_STRING)], bina_alanlari=[("KAT", FIELD_INT)])
    _s, ok, fb, _c, out = _saha_kos(ada, bina)
    f = next(out.getFeatures()) if out else None
    _ok("KULLANIM sütunu bulunur (önce bütün plan 0 nüfus)", ok and f["FIILI_TAHMINI_NUFUS"] > 0,
        str(f["FIILI_TAHMINI_NUFUS"] if f else fb.hatalar))
    _ok("KAT sütunu okunur: ortalama kat 3,0 (önce her bina 1 kat)", ok and f["ORT_KAT"] == 3.0,
        str(f["ORT_KAT"] if f else "-"))

    # Fonksiyon sütunu yok
    ada_n, bina_n = _saha_katmanlari([(_kare(0, 0, 100), 7)], [(_kare(40, 40, 20), 3)],
                                     ada_alanlari=[("kod", FIELD_INT)])
    _s, ok, fb, _c, _o = _saha_kos(ada_n, bina_n)
    _ok("fonksiyon sütunu yoksa durur: 'Ada katmanında fonksiyon sütunu bulunamadı (aranan: …); sütunu seçin.'",
        not ok and any(h.startswith("Ada katmanında fonksiyon sütunu bulunamadı (aranan: tucbs_sinifi")
                       and h.endswith("; sütunu seçin.") for h in fb.hatalar), str(fb.hatalar))

    # Bayat alan_m2: TAKS geometriden
    ada_b, bina_b = _saha_katmanlari([(_kare(0, 0, 50), "Konut Alanı", 25000.0)], [(_kare(10, 10, 10, 17), 1)],
                                     ada_alanlari=[("kullanim", FIELD_STRING), ("alan_m2", FIELD_DOUBLE)])
    _s, ok, fb, _c, out = _saha_kos(ada_b, bina_b)
    f = next(out.getFeatures()) if out else None
    _ok("bayat alan_m2 (25.000) yok sayılır: TAKS 170 / 2.500 = 0,068 (önce 0,007)",
        ok and abs(f["FIILI_TAKS"] - 0.068) < 1e-9, str(f["FIILI_TAKS"] if f else fb.hatalar))

    # Aynı katman
    _s, ok, fb, _c, _o = _saha_kos(ada, ada)
    _ok("ada ve bina aynı katmansa durur (önce TAKS 1,000)", not ok and AYNI_KATMAN in fb.hatalar, str(fb.hatalar))

    # EPSG:4326 (algoritma)
    ada_g, bina_g = _saha_katmanlari([(QgsGeometry.fromRect(QgsRectangle(27.0, 38.0, 27.001, 38.001)), "Konut")],
                                     [(QgsGeometry.fromRect(QgsRectangle(27.0004, 38.0004, 27.0006, 38.0006)), 3)],
                                     crs="EPSG:4326")
    _s, ok, fb, _c, _o = _saha_kos(ada_g, bina_g)
    _ok("EPSG:4326 ada katmanı metre KRS iletisiyle reddedilir",
        not ok and metre_krs_iletisi(ada_g.crs()) in fb.hatalar, str(fb.hatalar))

    # 500 bina sınırı ve tanınmayan fonksiyon
    binalar = [(_kare(2 + 7.5 * (i % 26), 2 + 7.5 * (i // 26), 6), 1) for i in range(501)]
    ada5, bina5 = _saha_katmanlari([(_kare(0, 0, 200), "Konut Alanı"), (_kare(300, 0, 50), "Xyz"),
                                    (_kare(400, 0, 50), "")], binalar)
    t0 = time.monotonic()
    _s, ok, fb, _c, _o = _saha_kos(ada5, bina5)
    _ok("501 binalı adada uyarı: 'Yapı nizamı ilk 500 binaya göre hesaplandı.'",
        ok and NIZAM_SINIRI_UYARISI in fb.uyarilar, f"{time.monotonic() - t0:.1f} s {fb.uyarilar}")
    _ok("tanınmayan iki fonksiyon: '2 adanın fonksiyonu tanınmadı; nüfus 0 sayıldı.'",
        ok and "2 adanın fonksiyonu tanınmadı; nüfus 0 sayıldı." in fb.uyarilar, str(fb.uyarilar))


def test_bina_katmani_tahmini():
    print("3. Bina katmanı tahmini: adında ada geçen katman bina sayılmaz")
    from pln3113_nip.core.field_estimator import bina_katmani_sec

    def katman(ad):
        return _katman(WKB.Polygon, [], ad=ad)
    yapi_adalari, tire_bina, yapilar = katman("Yapı Adaları"), katman("tire_bina"), katman("Yapılar")
    camel, binalar = katman("YapiAdalari"), katman("Binalar")
    _ok("'Yapı Adaları' bina sayılmaz; bina/building yapıdan önce gelir",
        bina_katmani_sec([yapi_adalari, tire_bina]) is tire_bina and bina_katmani_sec([yapi_adalari]) is None
        and bina_katmani_sec([yapi_adalari, yapilar]) is yapilar and bina_katmani_sec([yapilar, binalar]) is binalar
        and bina_katmani_sec([camel]) is None and bina_katmani_sec([katman("Kadastro Yapıları")]) is not None)
    proje = QgsProject.instance()
    proje.addMapLayers([yapi_adalari])
    d = _dock()
    _ok("panel: projede yalnız 'Yapı Adaları' varken bina katmanı tahmin edilmez",
        d._saha_bina_tahmini() is None)
    proje.addMapLayers([tire_bina])
    _ok("panel: 'tire_bina' eklenince o tahmin edilir", d._saha_bina_tahmini() is tire_bina)
    for k in list(proje.mapLayers().values()):
        proje.removeMapLayer(k.id())


def test_saha_paneli():
    print("10. Saha/Yapı paneli: sütun seçicileri, KRS, aynı katman, uyarılar, yeniden koşu")
    from pln3113_nip.algorithms.alg_saha_bina_analysis import AYNI_KATMAN, metre_krs_iletisi
    from pln3113_nip.core.compat import FIELD_INT, FIELD_STRING
    proje = QgsProject.instance()
    d = _dock()
    ada, bina = _saha_katmanlari([(_kare(0, 0, 100), "Konut Alanı"), (_kare(200, 0, 100), "Xyz")],
                                 [(_kare(40, 40, 20), 3), (_kare(240, 40, 20), 2)],
                                 ada_alanlari=[("KULLANIM", FIELD_STRING)], bina_alanlari=[("KAT", FIELD_INT)])
    ada.setName("saha_ada")
    bina.setName("tire_bina")
    proje.addMapLayers([ada, bina])
    d.cmb_ada_layer.setLayer(ada)
    d.cmb_bina_layer.setLayer(None)
    _pump(0.1)
    d._saha_sutunlarini_yenile()
    _ok("bina katmanı adından tahmin edilir, ada katmanıyla aynı olmaz",
        d.cmb_bina_layer.currentLayer() is bina, str(d.cmb_bina_layer.currentLayer()))
    _ok("kullanım ve kat seçicileri büyük harfli sütunu bulur (KULLANIM, KAT)",
        d.cmb_field_fonk.currentField() == "KULLANIM" and d.cmb_field_kat.currentField() == "KAT",
        f"{d.cmb_field_fonk.currentField()} {d.cmb_field_kat.currentField()}")

    kutular = KutuKaydi()
    try:
        d._run_field_analysis()
        cikti = proje.mapLayersByName("saha_ada_FIILI_NUFUS")
        bilgi = [k for k in kutular.kayit if k[0] == "information"]
        _ok("panel algoritmayı koşar, çıktı eklenir ve uyarı pencerede gösterilir",
            len(cikti) == 1 and bilgi and "1 adanın fonksiyonu tanınmadı; nüfus 0 sayıldı." in bilgi[-1][2],
            kutular.metin()[-300:])
        nufus = sorted(f["FIILI_TAHMINI_NUFUS"] for f in cikti[0].getFeatures()) if cikti else []
        _ok("panel sonucu: konut adası nüfuslu, tanınmayan 0", len(nufus) == 2 and nufus[0] == 0 and nufus[1] > 0,
            str(nufus))
        # Çıktı üzerinde yeniden koşu: aynı adlı çıktı yerine geçer, tek katman kalır.
        d.cmb_ada_layer.setLayer(cikti[0])
        _pump(0.05)
        d._saha_sutunlarini_yenile()
        d.spn_hh.setValue(5.0)
        d._run_field_analysis()
        cikti2 = proje.mapLayersByName("saha_ada_FIILI_NUFUS")
        toplam = sum(f["FIILI_TAHMINI_NUFUS"] for f in cikti2[0].getFeatures()) if cikti2 else -1
        _ok("çıktı üzerinde yeniden koşu tek katman bırakır ve toplam rapordakiyle aynı",
            len(cikti2) == 1 and f"{toplam} kişi" in d.txt_field_results.toPlainText(),
            f"{len(cikti2)} katman, toplam {toplam}")
        d.spn_hh.setValue(2.85)

        # Aynı katman
        kutular.kayit.clear()
        d.cmb_ada_layer.setLayer(ada)
        d.cmb_bina_layer.setLayer(ada)
        _pump(0.05)
        d._run_field_analysis()
        _ok("aynı katman seçilirse panel uyarır, koşmaz", kutular.kayit and kutular.kayit[-1][2] == AYNI_KATMAN,
            kutular.metin())

        # Fonksiyon sütunu yok
        ada_n, bina_n = _saha_katmanlari([(_kare(0, 0, 100), 7)], [(_kare(40, 40, 20), 3)],
                                         ada_alanlari=[("kod", FIELD_INT)])
        proje.addMapLayers([ada_n, bina_n])
        kutular.kayit.clear()
        d.cmb_ada_layer.setLayer(ada_n)
        d.cmb_bina_layer.setLayer(bina_n)
        _pump(0.05)
        d._saha_sutunlarini_yenile()
        d._run_field_analysis()
        _ok("fonksiyon sütunu bulunamazsa kutu boş kalır ve panel 'sütunu seçin' der",
            d.cmb_field_fonk.currentField() == "" and kutular.kayit
            and "Ada katmanında fonksiyon sütunu bulunamadı" in kutular.kayit[-1][2], kutular.metin())

        # EPSG:4326
        ada_g, bina_g = _saha_katmanlari(
            [(QgsGeometry.fromRect(QgsRectangle(27.0, 38.0, 27.001, 38.001)), "Konut")],
            [(QgsGeometry.fromRect(QgsRectangle(27.0004, 38.0004, 27.0006, 38.0006)), 3)], crs="EPSG:4326")
        proje.addMapLayers([ada_g, bina_g])
        kutular.kayit.clear()
        d.cmb_ada_layer.setLayer(ada_g)
        d.cmb_bina_layer.setLayer(bina_g)
        _pump(0.05)
        d._saha_sutunlarini_yenile()
        once = len(proje.mapLayers())
        d._run_field_analysis()
        _ok("EPSG:4326'da panel algoritmanın metre KRS iletisini verir (önce 0 nüfusla koşuyordu)",
            kutular.kayit and kutular.kayit[-1][2] == metre_krs_iletisi(ada_g.crs()) and len(proje.mapLayers()) == once,
            kutular.metin())
    finally:
        kutular.kaldir()
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


# ---------------------------------------------------------------------------
# Geometri (madde 3, 6, 17)
# ---------------------------------------------------------------------------

def _poligon_katmani(crs="EPSG:5253"):
    from pln3113_nip.core.compat import FIELD_STRING
    return _katman(WKB.Polygon, [("fonksiyon", FIELD_STRING)], crs, "plan")


def test_geometri_onarimi():
    print("3. Geometri onarımı: onarılan poligon düşmez, onarılamayan listelenir")
    from pln3113_nip.core.cleaner import GeometryCleanerEngine
    k = _poligon_katmani()
    diken = _ekle(k, _wkt("POLYGON((0 0,100 0,100 100,50 100,50 150,50 100,0 100,0 0))"), "Konut")
    sifir = _ekle(k, _wkt("POLYGON((200 0,300 0,250 0,200 0))"), "Park")
    _ekle(k, _kare(400, 0, 100), "Eğitim")
    feats, stats = GeometryCleanerEngine.clean_layer(k)
    _ok("[diken, sıfır alan, geçerli] -> 2 nesne = temiz_cikan (önce günlük 3, çıktı 1)",
        len(feats) == 2 and stats["temiz_cikan"] == 2 and stats["gecersiz_onarilan"] == 1,
        f"{len(feats)} {stats['temiz_cikan']} {stats['gecersiz_onarilan']}")
    _ok("onarılamayan sıfır alanlı halkanın fid'i listelenir ve uyarılır",
        stats["onarilamayan"] == [sifir] and any(f"fid: {sifir}" in u for u in stats["uyarilar"]),
        str(stats["onarilamayan"]))
    _ok("onarılan dikenli poligon yalnız poligon parçasıyla (MultiPolygon, 10.000 m²) kalır",
        all(QgsWkbTypes.geometryType(f.geometry().wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry
            and QgsWkbTypes.isMultiType(f.geometry().wkbType()) for f in feats)
        and any(f.id() == diken and abs(f.geometry().area() - 10000) < 1e-6 for f in feats))
    sonuc, ok, fb, ctx = _kos("tire_geometri_temizle", {"INPUT": k, "OUTPUT": "TEMPORARY_OUTPUT"})
    out = _katman_al(sonuc.get("OUTPUT"), ctx) if ok else None
    _ok("algoritma: çıktıda 2 nesne, günlükte 'Temiz çıktı nesne sayısı: 2' ve onarılamayan uyarısı",
        ok and out.featureCount() == 2 and any(b.endswith(": 2") and "Temiz" in b for b in fb.bilgiler)
        and any("Onarılamayan 1 poligon" in u for u in fb.uyarilar), f"{fb.bilgiler} {fb.uyarilar}")
    stats_d = GeometryCleanerEngine.check_validity(k)
    _ok("denetim iki geçersiz geometriyi bulur (cleaner.py:57 yöntem hatası gizlenmiyor)",
        stats_d["gecersiz_adet"] == 2 and stats_d["gecerli_adet"] == 1, str(stats_d["gecersiz_adet"]))
    import inspect

    from pln3113_nip.core import cleaner
    kaynak = inspect.getsource(cleaner)
    _ok("cleaner'da QgsGeometry.isValid çağrısı ve suppress(Exception) yok",
        not hasattr(QgsGeometry, "isValid") and ".isValid()" not in kaynak and "suppress(Exception)" not in kaynak)

    # Panel: temizlenmiş bellek katmanı 2 nesne, özel KRS korunur
    proje = QgsProject.instance()
    ozel = QgsCoordinateReferenceSystem.fromProj(OZEL_PROJ)
    k2 = _poligon_katmani(ozel)
    for f in k.getFeatures():
        _ekle(k2, f.geometry(), f["fonksiyon"])
    k2.setName("ham_plan")
    proje.addMapLayer(k2)
    d = _dock()
    d.cmb_clean_layer.setLayer(k2)
    kutular = KutuKaydi()
    try:
        d._run_geometry_clean()
        temiz = proje.mapLayersByName("ham_plan_TEMIZLENMIS")
        _ok("panel: temizlenmiş katmanda 2 nesne, metin 'Temiz çıktı nesne sayısı' 2",
            len(temiz) == 1 and temiz[0].featureCount() == 2 and "Temiz çıktı nesne sayısı: 2"
            in d.txt_clean_log.toPlainText(), d.txt_clean_log.toPlainText()[-200:])
        _ok("8. panel: temizlenmiş bellek katmanı özel KRS'yi taşır (önce authid boş -> geçersiz KRS)",
            len(temiz) == 1 and temiz[0].crs().isValid() and _ayni_krs(temiz[0].crs(), ozel),
            temiz[0].crs().toProj() if temiz else "-")
        d._run_geometry_check_validity()
        d._add_error_points_to_map()
        hata = proje.mapLayersByName("ham_plan_GEOMETRI_HATALARI")
        _ok("8. panel: hata noktaları katmanı özel KRS'de", len(hata) == 1 and _ayni_krs(hata[0].crs(), ozel),
            str([h.crs().toProj() for h in hata]))
    finally:
        kutular.kaldir()
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


def test_kopya_ayiklama():
    print("6. Kopya ayıklama: öznitelik ve GEOS doğrulaması")
    from pln3113_nip.core.cleaner import GeometryCleanerEngine, cakisan_kopya_metni
    k = _poligon_katmani()
    a = _ekle(k, _kare(0, 0, 100), "Konut")
    b = _ekle(k, _kare(0, 0, 100), "Park")  # aynı geometri, başka fonksiyon
    _ekle(k, _wkt("POLYGON((100 100,0 100,0 0,100 0,100 100))"), "Konut")  # köşe sırası farklı, aynı
    # Sınır kutusu, merkez, alan ve çevre aynı; köşe çentikleri karşıt: simetrik fark 1.600 m²
    p = _wkt("POLYGON((300 0,380 0,380 20,400 20,400 100,320 100,320 80,300 80,300 0))")
    q = _wkt("POLYGON((320 0,400 0,400 80,380 80,380 100,300 100,300 20,320 20,320 0))")
    pp = _ekle(k, p, "Konut")
    qq = _ekle(k, q, "Konut")
    fark = p.symDifference(q).area()
    feats, stats = GeometryCleanerEngine.clean_layer(k)
    kalan = sorted(f.id() for f in feats)
    _ok("yalnız öznitelikleri de aynı kopya silinir: 5 nesneden 4'ü kalır",
        kalan == sorted([a, b, pp, qq]) and stats["duplike_elenen"] == 1, str(kalan))
    _ok("'Konut'un 'Park' kopyası korunur ve bildirilir: 'Çakışan kopya: öznitelikler farklı (fid a↔b)'",
        stats["cakisan_kopyalar"] == [(a, b)] and cakisan_kopya_metni(a, b) in stats["uyarilar"]
        and cakisan_kopya_metni(a, b) == f"Çakışan kopya: öznitelikler farklı (fid {a}↔{b})", str(stats["uyarilar"]))
    _ok(f"aynı imzalı ama farklı poligon (simetrik fark {fark:.0f} m²) kopya sayılmaz",
        abs(fark - 1600) < 1e-6 and pp in kalan and qq in kalan)
    stats_d = GeometryCleanerEngine.check_validity(k)
    _ok("denetim de aynı ayrımı yapar: 1 mükerrer, 1 çakışan kopya",
        stats_d["duplike_adet"] == 1 and stats_d["cakisan_kopya_adet"] == 1,
        f"{stats_d['duplike_adet']} {stats_d['cakisan_kopya_adet']}")

    # İki farklı kendini kesen (papyon) poligon: imza aynı, GEOS farkı hesaplayamaz (null, alan -1)
    from pln3113_nip.core.cleaner import ayni_geometri
    papyon1 = _wkt("POLYGON((0 0,10 10,10 0,0 10,0 0))")
    papyon2 = _wkt("POLYGON((0 0,10 0,0 10,10 10,0 0))")
    k2 = _poligon_katmani()
    for g in (papyon1, papyon2):
        _ekle(k2, g, "x")
    stats_p = GeometryCleanerEngine.check_validity(k2)
    _ok("iki farklı papyon poligon kopya sayılmaz (önce null farkın alanı -1 kopya diyordu)",
        not ayni_geometri(papyon1, papyon2) and stats_p["duplike_adet"] == 0 and stats_p["gecersiz_adet"] == 2,
        f"{stats_p['duplike_adet']} {stats_p['gecersiz_adet']}")
    # Göreli tolerans: 100 m'lik karede 0,3 mm kayma kopya değil, 0,01 mm kayma kopya
    kare = _kare(0, 0, 100)
    _ok("göreli tolerans: 100 m karede 0,01 mm kayma aynı, 0,3 mm kayma farklı",
        ayni_geometri(kare, QgsGeometry.fromRect(QgsRectangle(X0 + 0.00001, Y0, X0 + 100.00001, Y0 + 100)))
        and not ayni_geometri(kare, QgsGeometry.fromRect(QgsRectangle(X0 + 0.0003, Y0, X0 + 100.0003, Y0 + 100))))
    # NaN öznitelikli birebir kopya kopyadır
    from pln3113_nip.core.compat import FIELD_DOUBLE
    k3 = _katman(WKB.Polygon, [("deger", FIELD_DOUBLE)], ad="nan")
    for _ in range(2):
        _ekle(k3, _kare(0, 0, 50), float("nan"))
    feats3, stats3 = GeometryCleanerEngine.clean_layer(k3)
    _ok("NaN öznitelikli birebir kopya silinir (önce NaN != NaN 'çakışan kopya' diyordu)",
        len(feats3) == 1 and stats3["duplike_elenen"] == 1 and not stats3["cakisan_kopyalar"], str(stats3))


def test_zorlanmis_hata():
    print("17. Zorlanmış hata günlüğe iz yazar")
    from pln3113_nip.core import cleaner
    from pln3113_nip.core.arayuz import GUNLUK_ETIKETI
    proje = QgsProject.instance()
    k = _poligon_katmani()
    _ekle(k, _kare(0, 0, 10), "Konut")
    proje.addMapLayer(k)
    d = _dock()
    d.cmb_clean_layer.setLayer(k)
    eski = cleaner.GeometryCleanerEngine.clean_layer

    def bozuk(*_a, **_k):
        return {}["zorlanmis_hata"]
    cleaner.GeometryCleanerEngine.clean_layer = staticmethod(bozuk)
    kutular, gunluk = KutuKaydi(), GunlukKaydi()
    try:
        d._run_geometry_clean()
    finally:
        cleaner.GeometryCleanerEngine.clean_layer = eski
        kutular.kaldir()
        gunluk.kaldir()
    kritik = [m for t, _b, m in kutular.kayit if t == "critical"]
    izler = [m for m, e, _d in gunluk.kayit if e == GUNLUK_ETIKETI and "zorlanmis_hata" in m]
    _ok("panel kısa Türkçe ileti gösterir, tam iz 'PLN3113 NİP' günlüğüne yazılır",
        kritik and kritik[-1].startswith("Beklenmeyen bir hata oluştu (KeyError: 'zorlanmis_hata').")
        and izler and "Traceback" in izler[-1], str(kritik)[:200])
    # nip_workspace: stil kaydı hatası gizlenmez
    from pln3113_nip.core.nip_workspace import stil_kaydet
    hata = stil_kaydet(_poligon_katmani(), "deneme", "deneme")
    _ok("stil kaydı hatası metin olarak döner (önce suppress(Exception) ile gizleniyordu)", bool(hata), hata)
    proje.removeMapLayer(k.id())


# ---------------------------------------------------------------------------
# Yollar (madde 7, 11, 13)
# ---------------------------------------------------------------------------

def _ortalama_y(geom):
    noktalar = [QgsPointXY(v) for v in geom.vertices()]
    return sum(p.y() for p in noktalar) / len(noktalar) - Y0


def _asama1_y(genislik, sol, sag, refuj=0.0):
    """1. aşamanın doğuya giden 100 m'lik aksta ürettiği çizgilerin y'si: {(tür, yan): y}."""
    from pln3113_nip.core.compat import FIELD_DOUBLE
    k = _katman(WKB.LineString, [("genislik", FIELD_DOUBLE), ("sol", FIELD_DOUBLE), ("sag", FIELD_DOUBLE),
                                 ("refuj", FIELD_DOUBLE)])
    _ekle(k, _cizgi((0, 0), (100, 0)), genislik, sol, sag, refuj)
    sonuc, ok, fb, ctx = _kos("nip_yol_platform_uretici", {
        "INPUT": k, "FIELD_GENISLIK": "genislik", "FIELD_SOL_KALDIRIM": "sol", "FIELD_SAG_KALDIRIM": "sag",
        "FIELD_REFUJ": "refuj", "OUTPUT": "TEMPORARY_OUTPUT"})
    out = _katman_al(sonuc.get("OUTPUT"), ctx) if ok else None
    return {(f["type"], f["side"]): round(_ortalama_y(f.geometry()), 3) for f in out.getFeatures()} if out else {}


def _plan_ciz_y(genislik, sol, sag, refuj=0.0):
    """Plan Çiz yol motorunun (platform_uret) aynı kesitteki kenarları: sol/sağ sınır, bordür, refüj."""
    from pln3113_nip.core import mpyy_road as mr
    tasit = genislik - refuj - sol - sag
    profil = mr.YolProfili(serit_sayisi=1, serit_genisligi=tasit / 2.0, refuj=refuj, sol_kaldirim=sol,
                           sag_kaldirim=sag)
    p = mr.platform_uret(_cizgi((0, 0), (100, 0)), profil)
    sol_kenar, sag_kenar = (round(_ortalama_y(g), 3) for g in p["kenarlar"])
    kutu = p[mr.TASIT_YOLU].boundingBox()
    y = {"left_outer": sol_kenar, "right_outer": sag_kenar, "left_inner": round(kutu.yMaximum() - Y0, 3),
         "right_inner": round(kutu.yMinimum() - Y0, 3)}
    if p[mr.REFUJ] is not None:
        r = p[mr.REFUJ].boundingBox()
        y.update({"refuj_left": round(r.yMaximum() - Y0, 3), "refuj_right": round(r.yMinimum() - Y0, 3)})
    return y


def test_yol_taraflari():
    print("7. Yol 1. aşama: sol ve sağ, Plan Çiz kesitiyle")
    y = _asama1_y(20.0, 1.0, 4.0)
    _ok("doğuya giden aksta sol taraf pozitif: sol bordür +7,5, sağ bordür -7,5 (önce -9 ve +6)",
        y.get(("kaldirim_bordur", "left_inner")) == 7.5 and y.get(("kaldirim_bordur", "right_inner")) == -7.5, str(y))
    _ok("taşıt yolu aksa ortalanır, kaldırımlar kendi yanında: sol sınır +8,5, sağ sınır -11,5 (önce ±10)",
        y.get(("yol_siniri", "left_outer")) == 8.5 and y.get(("yol_siniri", "right_outer")) == -11.5, str(y))
    for genislik, sol, sag, refuj in ((20.0, 1.0, 4.0, 0.0), (24.0, 3.0, 1.5, 2.0)):
        a1 = _asama1_y(genislik, sol, sag, refuj)
        pc = _plan_ciz_y(genislik, sol, sag, refuj)
        bir = {"left_outer": a1.get(("yol_siniri", "left_outer")), "right_outer": a1.get(("yol_siniri", "right_outer")),
               "left_inner": a1.get(("kaldirim_bordur", "left_inner")),
               "right_inner": a1.get(("kaldirim_bordur", "right_inner"))}
        if refuj:
            bir.update({"refuj_left": a1.get(("refuj", "left")), "refuj_right": a1.get(("refuj", "right"))})
        _ok(f"1. aşama ve Plan Çiz aynı kenarları verir ({genislik:g} m, sol {sol:g}, sağ {sag:g}, refüj {refuj:g})",
            bir == pc, f"aşama 1 {bir} / Plan Çiz {pc}")
    y = _asama1_y(6.0, 3.0, 3.0, 1.0)
    _ok("kaldırım ve refüj genişliğe sığmazsa yol atlanır (2. aşama ile aynı)", not y, str(y))


def test_yol_genisligi():
    print("11. Yol genişliği okuma")
    from pln3113_nip.core.compat import FIELD_STRING
    k = _katman(WKB.LineString, [("genislik", FIELD_STRING), ("tip", FIELD_STRING)])
    a = _ekle(k, _cizgi((0, 0), (100, 0)), "12,5", "Ana Yol")
    b = _ekle(k, _cizgi((0, 100), (100, 100)), "20 m", NULL)
    c = _ekle(k, _cizgi((0, 200), (100, 200)), "0", "Sokak")
    sonuc, ok, fb, ctx = _kos("nip_yol_platform_uretici", {
        "INPUT": k, "FIELD_GENISLIK": "genislik", "FIELD_YOL_TIPI": "tip", "DEFAULT_GENISLIK": 12.0,
        "OUTPUT": "TEMPORARY_OUTPUT"})
    out = _katman_al(sonuc.get("OUTPUT"), ctx) if ok else None
    merkez = {f["source_fid"]: f for f in out.getFeatures() if f["type"] == "center"} if out else {}
    _ok("'12,5' okunur (önce sessizce 12)", a in merkez and merkez[a]["genislik_m"] == 12.5,
        str({k_: v["genislik_m"] for k_, v in merkez.items()}))
    _ok("iki uyarı: '20 m' okunamadı (varsayılan 12 m) ve genişlik 0 atlandı",
        fb.uyarilar == [f"Yol {c}: genişlik 0, atlandı.",
                        "1 aksta genişlik okunamadı ('20 m'); varsayılan 12 m kullanıldı."]
        and b in merkez and merkez[b]["genislik_m"] == 12.0 and c not in merkez, str(fb.uyarilar))
    _ok("NULL yol tipi 'NULL' yazılmaz, varsayılan 'Taşıt Yolu'", b in merkez and merkez[b]["yolTipi"] == "Taşıt Yolu",
        str(merkez[b]["yolTipi"] if b in merkez else "-"))


def _izgara(n=13, aralik=100.0):
    """n x n yol ızgarası, her çizgi kesişimlerde bölünmüş: 2 x n x (n - 1) parça (13 -> 312)."""
    parcalar = []
    for i in range(n):
        for j in range(n - 1):
            parcalar.append(((i * aralik, j * aralik), (i * aralik, (j + 1) * aralik)))
            parcalar.append(((j * aralik, i * aralik), ((j + 1) * aralik, i * aralik)))
    return parcalar


#: 312 parçalı ızgara için kabul süresi (s). Makine başka işlerle yüklüyse Plan Çiz kurucusunun aynı
#: koşuda ölçülen süresi de kabul edilir (araç onun en çok %30 üstünde): eski yol başına kurma 6-12 kat
#: yavaştı (2. aşama 92 s, toplu araç 46 s), iki ölçüt de onu ayırır.
SURE_SINIRI = 10.0
KURUCU_PAYI = 1.3


def _sure_kabul(sure, referans):
    return sure < SURE_SINIRI or sure <= KURUCU_PAYI * referans


def _kapali_mi(geom):
    parcalar = geom.asMultiPolyline() if geom.isMultipart() else [geom.asPolyline()]
    return len(parcalar) == 1 and len(parcalar[0]) > 3 and parcalar[0][0].distance(parcalar[0][-1]) < 1e-6


def test_kavsak_kirpma_hizi():
    print("13. Kavşak kırpma (2. aşama) Plan Çiz kurucusuyla")
    from pln3113_nip.core import mpyy_road as mr
    k = _katman(WKB.LineString, [], ad="izgara")
    for a, b in _izgara():
        _ekle(k, _cizgi(a, b))
    # Referans: Plan Çiz kurucusu (_yollari_kur) aynı akslarla, tek düzenlemede, bellek katmanlarına
    akslar = [(f.id(), f.geometry(), mr.YolProfili.genislikten("2DereceYol", 12.0, 2.0, 0.0, 3.0))
              for f in k.getFeatures()]
    diger = QgsVectorLayer(f"MultiPolygon?crs=EPSG:5253&field={mr.NESNE_TIP_ALANI}:string", "p", "memory")
    ada = QgsVectorLayer("LineString?crs=EPSG:5253&field=AdaKenariCizgiTip:string&field=CizgiKalinligi:double",
                         "a", "memory")
    t0 = time.monotonic()
    with mr._Duzenleme((diger, ada), "referans"):
        mr._yollari_kur(akslar, diger, ada, {"yol": 0, "kavsak": 0, "hata": []})
    referans = time.monotonic() - t0
    bir, ok1, _fb1, ctx1 = _kos("nip_yol_platform_uretici", {
        "INPUT": k, "DEFAULT_GENISLIK": 12.0, "DEFAULT_KALDIRIM": 2.0, "OUTPUT": "TEMPORARY_OUTPUT"})
    girdi = _katman_al(bir["OUTPUT"], ctx1)
    t0 = time.monotonic()
    iki, ok2, fb2, ctx2 = _kos("nip_yol_kavsak_trim", {"INPUT": girdi, "RADIUS": 3.0, "OUTPUT": "TEMPORARY_OUTPUT"})
    sure = time.monotonic() - t0
    out = _katman_al(iki.get("OUTPUT"), ctx2) if ok2 else None
    dis = [f for f in out.getFeatures() if f["side"] == "outer"] if out else []
    _ok(f"312 parçalı ızgara {SURE_SINIRI:g} s altında ya da Plan Çiz kurucusu kadar (önce 92 s): "
        f"{sure:.1f} s, kurucu {referans:.1f} s", ok1 and ok2 and _sure_kabul(sure, referans), str(fb2.hatalar))
    kapali = sum(1 for f in dis if _kapali_mi(f.geometry()))
    _ok("144 adanın her biri tek kapalı dış sınırla çevrili (öbürleri ağın dış kenarı)",
        kapali == 144 and len(dis) > 144, f"{len(dis)} sınır, {kapali} kapalı")
    _ok("kavşak kırpma ana iş parçacığında koşar (NoThreading: kurucu modül düzeyinde durum tutar)",
        NO_THREADING is None or bool(QgsApplication.processingRegistry().algorithmById(
            f"{SAGLAYICI}:nip_yol_kavsak_trim").flags() & NO_THREADING))


def _resmi_veritabani(ad):
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    yol = os.path.join(_TMP, ad)
    create_nip_workspace(yol)
    proje = QgsProject.instance()
    load_nip_layers(yol, project=proje)
    return yol, find_mpyy_layer("Yolorta", proje), find_mpyy_layer("DigerYolNesneleri", proje), \
        find_mpyy_layer("AdaKenari", proje)


def test_toplu_platform():
    print("13. Toplu platform (Yolorta'dan) Plan Çiz kurucusuyla: hız, iptal, tek geri alma adımı")
    from pln3113_nip.core.mpyy_road import _ILERLEME, KOMUT_KANCALARI
    proje = QgsProject.instance()
    _yol, yolorta, diger, ada = _resmi_veritabani("toplu.gpkg")
    yolorta.startEditing()
    for a, b in _izgara():
        f = QgsFeature(yolorta.fields())
        f.setGeometry(_cizgi(a, b))
        f["YolTip"] = "2DereceYol"
        f["YolGenisligi"] = 12.0
        yolorta.addFeature(f)
    yolorta.commitChanges()
    params = {"YOLORTA": yolorta, "DIGER": diger, "ADA": ada, "KALDIRIM": 2.0, "REFUJ": 0.0, "KOSE": 3.0,
              "SADECE_EKSIK": True}

    # İptal: katmanlar değişmez
    once = (diger.featureCount(), ada.featureCount())
    kancalar = list(KOMUT_KANCALARI)
    sonuc, ok, fb, _ctx = _kos("nip_mpyy_yol_platform", params, _GeriBildirim(iptal_orani=30))
    _ok("iptal edilen koşu başarı demez ve katmanları değiştirmez (önce yarım iş + başarı)",
        not ok and (diger.featureCount(), ada.featureCount()) == once and not diger.isEditable()
        and not ada.isEditable() and any("iptal" in h for h in fb.hatalar),
        f"{once} -> {(diger.featureCount(), ada.featureCount())} {fb.hatalar}")
    _ok("iptalden sonra ilerleme bağı ve geri alma kancaları eski hâline döner",
        _ILERLEME[0] is None and list(KOMUT_KANCALARI) == kancalar)

    # Referans: Plan Çiz'in ağ kurması (yol_agini_yeniden_kur) aynı katmanlarda, sonra geri alınır
    from pln3113_nip.core.mpyy_road import yol_agini_yeniden_kur
    diger.startEditing()
    ada.startEditing()
    t0 = time.monotonic()
    yol_agini_yeniden_kur(yolorta, diger, ada, kaldirim=2.0, kose=3.0)
    referans = time.monotonic() - t0
    diger.rollBack()
    ada.rollBack()

    # Düzenleme kipinde: hız ve tek geri alma adımı
    diger.startEditing()
    ada.startEditing()
    adim = (diger.undoStack().count(), ada.undoStack().count())
    t0 = time.monotonic()
    sonuc, ok, fb, _ctx = _kos("nip_mpyy_yol_platform", params)
    sure = time.monotonic() - t0
    _ok(f"312 parçalı ızgara {SURE_SINIRI:g} s altında ya da Plan Çiz ağ kurması kadar (önce 46 s): {sure:.1f} s, "
        f"Plan Çiz {referans:.1f} s; 26 aks zinciri kuruldu",
        ok and _sure_kabul(sure, referans) and sonuc["URETILEN"] == 26 and sonuc["ATLANAN"] == 0,
        f"{sonuc} {fb.hatalar}")
    sonra = (diger.undoStack().count(), ada.undoStack().count())
    _ok("koşu her katmana tek geri alma adımı ekler (önce yol başına 26 adım)",
        sonra == (adim[0] + 1, adim[1] + 1), f"{adim} -> {sonra}")
    platform = [f.geometry() for f in diger.getFeatures()]
    _ok("platform üretildi ve ada kenarları kuruldu", len(platform) > 0 and ada.featureCount() > 0,
        f"{len(platform)} platform, {ada.featureCount()} kenar")
    diger.undoStack().undo()
    ada.undoStack().undo()
    _ok("tek Ctrl+Z ile her katman koşudan önceki hâline döner",
        diger.featureCount() == once[0] and ada.featureCount() == once[1],
        f"{diger.featureCount()} {ada.featureCount()}")
    diger.rollBack()
    ada.rollBack()

    # Düzenleme kipinde değilse tek kayıt
    sonuc, ok, fb, _ctx = _kos("nip_mpyy_yol_platform", params)
    _ok("düzenleme kipinde değilken sonda bir kez kaydedilir, katmanlar düzenlemede kalmaz",
        ok and not diger.isEditable() and not ada.isEditable() and diger.featureCount() > once[0], str(sonuc))
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


# ---------------------------------------------------------------------------
# Veritabanı ve dışa aktarım (madde 8, 9, 12, 14)
# ---------------------------------------------------------------------------

OZEL_PROJ = "+proj=tmerc +lat_0=0 +lon_0=27.31 +k=1 +x_0=480000 +y_0=0 +ellps=GRS80 +units=m +no_defs"


def _ayni_krs(a, b):
    """İki KRS aynı yeri aynı koordinatla gösteriyor mu (1 mm)."""
    if not a.isValid() or not b.isValid():
        return False
    tr = QgsCoordinateTransform(a, b, QgsProject.instance())
    p = tr.transform(QgsPointXY(500000.0, 4200000.0))
    return abs(p.x() - 500000.0) < 1e-3 and abs(p.y() - 4200000.0) < 1e-3 and a.mapUnits() == b.mapUnits()


def test_ozel_krs():
    print("8. Özel (PROJ) KRS veritabanına gidip döner")
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117, SCHEMA_YEREL_NIP, \
        create_nip_workspace
    ozel = QgsCoordinateReferenceSystem.fromProj(OZEL_PROJ)
    _ok("özel KRS geçerli ve kodsuz (authid boş)", ozel.isValid() and ozel.authid() == "")
    tablolar = {SCHEMA_MPYY_117: "GelismeKonut", SCHEMA_BIRLESIK: "nip_alan", SCHEMA_YEREL_NIP: "alanlar-5000"}
    sonuclar = {}
    for sema, tablo in tablolar.items():
        yol = os.path.join(_TMP, f"ozel_{sema}.gpkg")
        create_nip_workspace(yol, crs=ozel, schema_type=sema)
        k = QgsVectorLayer(f"{yol}|layername={tablo}", "k", "ogr")
        sonuclar[sema] = k.isValid() and _ayni_krs(k.crs(), ozel)
    _ok("üç şemada da katman özel KRS'yle açılır (önce EPSG:5253'e düşüyordu)", all(sonuclar.values()), str(sonuclar))
    # Panel yolu: KRS nesnesi geçer
    d = _dock()
    yol = os.path.join(_TMP, "panel_ozel.gpkg")
    d.txt_db_path.setText(yol)
    d.crs_db_selector.setCrs(ozel)
    d.cmb_db_schema.setCurrentIndex(d.cmb_db_schema.findData(SCHEMA_MPYY_117))
    d.chk_db_load_layers.setChecked(False)
    kutular = KutuKaydi()
    try:
        d._on_create_database()
    finally:
        kutular.kaldir()
    k = QgsVectorLayer(f"{yol}|layername=GelismeKonut", "k", "ogr")
    _ok("panelden oluşturulan veritabanı özel KRS'de", k.isValid() and _ayni_krs(k.crs(), ozel), kutular.metin()[:200])


def test_cografi_krs():
    print("12. Coğrafi KRS reddi")
    from pln3113_nip.core.nip_workspace import COGRAFI_KRS_ILETISI, plan_krs
    yol = os.path.join(_TMP, "cografi.gpkg")
    try:
        plan_krs(QgsCoordinateReferenceSystem("EPSG:4326"))
        mesaj = ""
    except ValueError as exc:
        mesaj = str(exc)
    _ok("plan KRS denetimi: 'Seçilen KRS coğrafi (derece); TM dilimi seçin (ör. EPSG:5253).'; boş KRS 5253",
        mesaj == COGRAFI_KRS_ILETISI == "Seçilen KRS coğrafi (derece); TM dilimi seçin (ör. EPSG:5253)."
        and plan_krs(None).authid() == "EPSG:5253", mesaj)
    _s, ok, fb, _c = _kos("nip_workspace_generator", {"OUTPUT_GPKG": yol, "CRS": "EPSG:4326", "LOAD_LAYERS": False})
    _ok("algoritma aynı iletiyle durur", not ok and COGRAFI_KRS_ILETISI in fb.hatalar and not os.path.exists(yol),
        str(fb.hatalar))
    d = _dock()
    d.txt_db_path.setText(yol)
    d.crs_db_selector.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    kutular = KutuKaydi()
    try:
        d._on_create_database()
    finally:
        kutular.kaldir()
    _ok("panel aynı iletiyle uyarır, dosya oluşturmaz",
        kutular.kayit and kutular.kayit[-1][2] == COGRAFI_KRS_ILETISI and not os.path.exists(yol), kutular.metin())
    d.crs_db_selector.setCrs(QgsCoordinateReferenceSystem("EPSG:5253"))


def test_veritabani_algoritmasi():
    print("14. Veritabanı algoritması: NoThreading ve üç şema")
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK, detect_nip_schema
    alg = QgsApplication.processingRegistry().algorithmById(f"{SAGLAYICI}:nip_workspace_generator")
    _ok("NoThreading bayrağı var (katmanları projeye ekler)",
        NO_THREADING is None or bool(alg.flags() & NO_THREADING))
    secenekler = alg.parameterDefinition("SCHEMA_TYPE").options()
    _ok("üç şema seçeneği; 0 resmî ve 1 yerel yerinde, 2 birleşik", len(secenekler) == 3
        and "MPYY 1.1.7 Resmî" in secenekler[0] and "Yerel" in secenekler[1] and "Birleşik" in secenekler[2],
        str(secenekler))
    yol = os.path.join(_TMP, "alg_birlesik.gpkg")
    _s, ok, fb, _c = _kos("nip_workspace_generator", {"OUTPUT_GPKG": yol, "SCHEMA_TYPE": 2, "LOAD_LAYERS": False})
    _ok("2. seçenek birleşik veritabanı üretir", ok and detect_nip_schema(yol) == SCHEMA_BIRLESIK, str(fb.hatalar))


def _birlesik_veritabani(ad):
    from pln3113_nip.core.nip_workspace import create_nip_workspace
    yol = os.path.join(_TMP, ad)
    create_nip_workspace(yol, schema_type="mpyy_birlesik")
    return yol


def test_eplan_aktarimi():
    print("9. e-Plan aktarımı kendi girdisini silmez")
    kaynak = _birlesik_veritabani("Plan.gpkg")
    boyut = os.path.getsize(kaynak)
    if os.name == "nt":
        farkli = kaynak.replace("/", "\\").upper()[:-len("PLAN.GPKG")] + "plan.GPKG"
        farkli = farkli[0].lower() + farkli[1:]
    else:
        farkli = os.path.join(os.path.dirname(kaynak), ".", os.path.basename(kaynak))
    _s, ok, fb, _c = _kos("nip_birlesik_disa_aktar", {"INPUT": kaynak, "OUTPUT": farkli})
    _ok("farklı yazımlı aynı yol hata verir, kaynak durur (önce büyük-küçük harf farkı kaynağı siliyordu)",
        not ok and "Çıktı girdiyle aynı dosya olamaz." in fb.hatalar and os.path.exists(kaynak)
        and os.path.getsize(kaynak) == boyut, f"{farkli} {fb.hatalar}")
    # Projede açık çıktı
    proje = QgsProject.instance()
    cikti = os.path.join(_TMP, "eplan_acik.gpkg")
    _s, ok1, _fb1, _c1 = _kos("nip_birlesik_disa_aktar", {"INPUT": kaynak, "OUTPUT": cikti})
    acik = QgsVectorLayer(f"{cikti}|layername=GelismeKonut", "acik_cikti", "ogr")
    proje.addMapLayer(acik)
    _s, ok2, fb2, _c2 = _kos("nip_birlesik_disa_aktar", {"INPUT": kaynak, "OUTPUT": cikti})
    _ok("projede açık çıktı dosyası reddedilir, dosya silinmez",
        ok1 and not ok2 and any("projede açık" in h for h in fb2.hatalar) and os.path.exists(cikti),
        str(fb2.hatalar))
    proje.removeMapLayer(acik.id())


def test_kaydedilmemis_duzenleme():
    print("12. Kaydedilmemiş düzenleme uyarısı (algoritma ve panel)")
    import processing

    from pln3113_nip.core.nip_workspace import load_nip_layers
    proje = QgsProject.instance()
    kaynak = _birlesik_veritabani("kayitsiz.gpkg")
    katmanlar = load_nip_layers(kaynak, project=proje)
    alan = next(k for k in katmanlar.values() if isinstance(k, QgsVectorLayer) and "nip_alan" in k.source())
    alan.startEditing()
    f = QgsFeature(alan.fields())
    f.setGeometry(_kare(0, 0, 50))
    alan.addFeature(f)
    beklenen = f"Kaydedilmemiş düzenleme var: {alan.name()}; aktarım diskteki kaydı kullanır."
    _s, ok, fb, _c = _kos("nip_birlesik_disa_aktar", {"INPUT": kaynak, "OUTPUT": os.path.join(_TMP, "kayitsiz_e.gpkg")})
    _ok("algoritma uyarır: 'Kaydedilmemiş düzenleme var: {katmanlar}; aktarım diskteki kaydı kullanır.'",
        ok and beklenen in fb.uyarilar, str(fb.uyarilar))
    d = _dock()
    eski = processing.execAlgorithmDialog
    acilan = []
    processing.execAlgorithmDialog = lambda *a, **k: acilan.append(a)
    kutular = KutuKaydi()
    try:
        d._on_birlesik_aktar()
    finally:
        processing.execAlgorithmDialog = eski
        kutular.kaldir()
    _ok("panel aktarım penceresinden önce aynı iletiyle uyarır", kutular.kayit and kutular.kayit[-1][2] == beklenen
        and len(acilan) == 1, kutular.metin())
    alan.rollBack()
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


# ---------------------------------------------------------------------------
# Processing düzeni ve ölü kod (madde 16, 18)
# ---------------------------------------------------------------------------

def test_processing_gruplari():
    print("16. Processing grupları ve yardım metinleri")
    saglayici = QgsApplication.processingRegistry().providerById(SAGLAYICI)
    kimlikten, adtan, yardimsiz = {}, {}, []
    for alg in saglayici.algorithms():
        kimlikten.setdefault(alg.groupId(), set()).add(alg.group())
        adtan.setdefault(alg.group(), set()).add(alg.groupId())
        if not (alg.shortHelpString() or "").strip():
            yardimsiz.append(alg.name())
    cakisan = {k: v for k, v in kimlikten.items() if len(v) > 1}
    cakisan.update({k: v for k, v in adtan.items() if len(v) > 1})
    _ok("her grup kimliğinin tek adı, her grup adının tek kimliği var", not cakisan, str(cakisan))
    _ok("yardım metni boş araç yok", not yardimsiz, str(yardimsiz))


def test_olu_kod():
    print("18. Ölü kod")
    import importlib.util
    semboller = ("network_engine", "SymbologyManager", "yolorta_etiketi", "SIFIR_NUFUS_FONKSIYONLARI")
    bulunan = []
    for yol in PLUGIN_DIR.rglob("*.py"):
        if "tests" in yol.relative_to(PLUGIN_DIR).parts:
            continue
        metin = yol.read_text(encoding="utf-8")
        bulunan += [f"{yol.name}:{s}" for s in semboller if s in metin]
    _ok("üretim kodunda başvurusuz sembol kalmaz (network_engine, SymbologyManager, yolorta_etiketi, "
        "SIFIR_NUFUS_FONKSIYONLARI)",
        not bulunan and importlib.util.find_spec("pln3113_nip.core.network_engine") is None, str(bulunan))


def test_yerel_sema():
    print("Veritabanı: yerel şema oluşturulur ve projeye yüklenir")
    from pln3113_nip.core.nip_workspace import SCHEMA_YEREL_NIP, create_nip_workspace, detect_nip_schema, \
        load_nip_layers
    proje = QgsProject.instance()
    yol = os.path.join(_TMP, "yerel.gpkg")
    create_nip_workspace(yol, schema_type=SCHEMA_YEREL_NIP)
    katmanlar = load_nip_layers(yol, project=proje)
    alanlar = [k for k in katmanlar.values() if isinstance(k, QgsVectorLayer) and "alanlar-5000" in k.source()]
    iliskiler = proje.relationManager().relations()
    _ok("yerel şema algılanır, katmanları projeye yüklenir ve fonksiyon ilişkisi kurulur",
        detect_nip_schema(yol) == SCHEMA_YEREL_NIP and len(katmanlar) >= 5 and len(alanlar) == 1
        and alanlar[0].isValid() and len(iliskiler) >= 1, f"{len(katmanlar)} katman, {len(iliskiler)} ilişki")
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


def test_aktarim_uzerine_yazma():
    print("9. e-Plan aktarımı aynı çıktıya ikinci kez yazınca dosyanın üzerine yazar")
    kaynak = _birlesik_veritabani("uzerine_kaynak.gpkg")
    alan = QgsVectorLayer(f"{kaynak}|layername=nip_alan", "alan", "ogr")
    alan.startEditing()
    f = QgsFeature(alan.fields())
    f.setGeometry(QgsGeometry.fromMultiPolygonXY([[[QgsPointXY(X0 + x, Y0 + y) for x, y in
                                                     ((0, 0), (100, 0), (100, 100), (0, 100), (0, 0))]]]))
    f["mpyy_tur"] = "GelismeKonut"
    alan.addFeature(f)
    alan.commitChanges()
    del alan
    cikti = os.path.join(_TMP, "uzerine_eplan.gpkg")
    sayilar = []
    for _ in range(2):
        _s, ok, fb, _c = _kos("nip_birlesik_disa_aktar", {"INPUT": kaynak, "OUTPUT": cikti})
        tablo = QgsVectorLayer(f"{cikti}|layername=GelismeKonut", "g", "ogr")
        sayilar.append((ok, tablo.featureCount() if tablo.isValid() else -1))
        del tablo
    _ok("iki aktarımda da GelismeKonut 1 nesne (ikinci aktarım eklemez, dosyayı yeniden yazar)",
        sayilar == [(True, 1), (True, 1)], str(sayilar))


def test_yollar_paneli():
    print("Yollar paneli: üç aşama İptal düğmeli pencereyle, uyarılar gösterilir, tek katman kalır")
    from pln3113_nip.core.compat import FIELD_STRING
    proje = QgsProject.instance()
    d = _dock()
    k = _katman(WKB.LineString, [("genislik", FIELD_STRING)], ad="yol_akslari")
    for (a, b), g in zip((((300, 450), (700, 450)), ((300, 550), (700, 550)), ((450, 300), (450, 700)),
                          ((550, 300), (550, 700))), ("15", "15", "15,0", "20 m")):
        _ekle(k, _cizgi(a, b), g)
    plan = _katman(WKB.Polygon, [("fonk", FIELD_STRING)], ad="plan_alanlari")
    _ekle(plan, _kare(250, 250, 500), "KONUT")
    proje.addMapLayers([k, plan])
    d.cmb_road_layer.setLayer(k)
    _pump(0.05)
    d._on_road_layer_changed()
    d.cmb_road_width_field.setCurrentIndex(d.cmb_road_width_field.findData("genislik"))
    d.spn_default_road_width.setValue(15.0)
    d.spn_sidewalk_width.setValue(2.0)
    d.spn_median_width.setValue(0.0)
    d.spn_kavsak_trim.setValue(8.0)
    kutular = KutuKaydi()
    try:
        d._on_run_road_platform()
        d._on_run_road_platform()
        bir = proje.mapLayersByName("Yol Platformu (yol_akslari)")
        bilgi = [m for t, _b, m in kutular.kayit if t == "information"]
        _ok("1. aşama: iki koşu tek katman bırakır, okunamayan genişlik uyarısı pencerede",
            len(bir) == 1 and bilgi and "1 aksta genişlik okunamadı ('20 m'); varsayılan 15 m kullanıldı."
            in bilgi[-1], kutular.metin()[-300:])
        d._on_run_kavsak_trim()
        iki = proje.mapLayersByName("Kavşak kırpma (Yol Platformu (yol_akslari))")
        _ok("2. aşama panelden: kavşak çizgileri katmanı eklenir", len(iki) == 1 and iki[0].featureCount() > 0,
            kutular.metin()[-200:])
        d.cmb_poly_plan_layer.setLayer(plan)
        d._on_run_road_polygonize()
        uc = proje.mapLayersByName("Poligonlaşan Yollar/Adalar (Kavşak kırpma (Yol Platformu (yol_akslari)))")
        alanlar = [f.geometry().area() for f in uc[0].getFeatures()] if uc else []
        beklenen = 85 * 85 - 4 * 64 * (1 - 3.141592653589793 / 4)
        _ok(f"3. aşama panelden: çevrili ada {beklenen:.0f} m²", len(alanlar) == 1 and abs(alanlar[0] - beklenen) < 10,
            str([round(a) for a in alanlar]))
    finally:
        kutular.kaldir()
    for katman in list(proje.mapLayers().values()):
        proje.removeMapLayer(katman.id())


def run_all():
    print("=" * 60)
    print("pln3113_nip veri hazırlama değer testleri (QGIS)")
    print("=" * 60)
    baslangic = time.monotonic()
    for islev in (test_kaks_ve_kat, test_sinif_tablosu, test_istihdam_ada_basina, test_sifir_istihdam_uyarisi,
                  test_ondalik_kat, test_yeniden_kosu, test_saha_dogrulama, test_bina_katmani_tahmini,
                  test_saha_paneli, test_geometri_onarimi, test_kopya_ayiklama,
                  test_zorlanmis_hata, test_yol_taraflari, test_yol_genisligi, test_kavsak_kirpma_hizi,
                  test_toplu_platform, test_yollar_paneli, test_ozel_krs, test_cografi_krs,
                  test_veritabani_algoritmasi, test_yerel_sema, test_eplan_aktarimi, test_aktarim_uzerine_yazma,
                  test_kaydedilmemis_duzenleme, test_processing_gruplari, test_olu_kod):
        try:
            islev()
        except Exception as exc:
            _ok(f"{islev.__name__} hatasız biter", False, f"{type(exc).__name__}: {exc}")
            traceback.print_exc()
        _pump(0.05)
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
    from pln3113_nip.provider import NipEklentiProvider
    saglayici = None
    if reg.providerById(SAGLAYICI) is None:
        saglayici = NipEklentiProvider()
        reg.addProvider(saglayici)
    try:
        ok = run_all()
    except Exception:
        traceback.print_exc()
        ok = False
    finally:
        QgsProject.instance().clear()
        if saglayici is not None:
            reg.removeProvider(saglayici)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()

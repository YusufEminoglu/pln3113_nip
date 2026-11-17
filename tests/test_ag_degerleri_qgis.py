# -*- coding: utf-8 -*-
"""Ağ ve erişim araçlarının değer testleri (v1.15, geliştirme seti B1; ağ denetiminin 1-11. maddeleri).

Her sınama bir denetim bulgusunun sayısal düzeneğini kurar ve 1.15'teki davranışı ölçer:

1. Eski hazır maliyet sütunları: sütunlar kendiliğinden kullanılmaz, eskimişse uyarılır; olduğu gibi
   verilen ağ sütunsuz ağla aynı sonucu verir.
2. Sütun tahmini: KAPASİTE, kapasite, NÜFUS seçilir; alan_m2 kapasite ya da nüfus olmaz; alan benzeri
   kapasite uyarılır; panel nüfus sütunsuz çalışmaz.
3. Ağa bağlanma: yoldan 600 m uzak donatı 400 m'de kapsanmaz; tek parçalık yolun 700. metresi
   700 ± 1 m; ortak köşesiz kesişme 1000 ± 1 m; poligon donatıya sınırından erişilir; ağ dışı ve
   kopuk ağ uyarıları.
4. Panel: iptal katman eklemez; sonuç metni algoritmanın uyarısını içerir; çıktılar gruplanır;
   büyük ağda süre söylenip onay istenir; merkezilik yarıçap kutusunu kullanır.
5. Betweenness yarıçapı: 100 m bloklu 8x8 ızgarada R = 150'de düğüm 0, kenar 2,0; aks çıktısı
   isteğe bağlı.
6. Ön cephe: her durumda 3 poligon -> 3 nokta; EPSG:4326 reddedilir; mesafe sınırı.
7. OD: aynı katman iki kez 3x3 -> 9 satır; ulaşılamayan çift yazılır (2x2 -> 4 satır); rota sınırı.
8. A/B: A == B iken bütün akslar 'Mevcut Karakter Korunacak', farklar 0.
9. Stiller: her nesne bir sınıfta, hiçbir sınıf %30'dan fazla değil.
10. 2SFCA: iptal hata verir ve yazmaz; aynı yerdeki iki donatı eşit doluluk; Türkçe durum.
11. EPSG:3857: 2SFCA, OD, merkezilik ve donatı erişimi EPSG:5253 ile ±%1 aynı.
Öğrenci verisi (kopyası, varsa): olduğu gibi = sütunsuz + uyarı; 2SFCA, izokron ve 1.447 x 7 OD süreleri.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_ag_degerleri_qgis   # QGIS 3.44
    python-qgis.bat     -m pln3113_nip.tests.test_ag_degerleri_qgis   # QGIS 4.2
Öğrenci verisi PLN3113_OGRENCI_GPKG ortam değişkeniyle ya da varsayılan yolda aranır; geçici bir
kopyası açılır (asıl dosyaya dokunulmaz), bulunamazsa bu sınamalar atlanır.
"""
from __future__ import annotations

import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-ag-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

import numpy as np  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)

_APP = QgsApplication.instance()
if _APP is None:
    _APP = QgsApplication([], True)
    _APP.initQgis()
sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()
import processing  # noqa: E402

X0, Y0 = 500000.0, 4200000.0
CRS = "EPSG:5253"
OGRENCI_VARSAYILAN = r"C:\Users\YE\PyCharmMiscProject\_wt_pln3113\ogrenci_2sfca\veri\girdi.gpkg"
OGRENCI_SAGLIK = "MEVCUT_SAĞLIK_2.JÜRİ —  SAĞLIK ALANI"


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------
class Toplayan(QgsProcessingFeedback):
    """Uyarıları ve hata iletilerini toplar; ``iptal_sonra`` sorgudan sonra iptal edilmiş görünür."""

    def __init__(self, iptal_sonra=None):
        super().__init__()
        self.uyarilar, self.bilgiler = [], []
        self.iptal_sonra = iptal_sonra
        self.sorgu = 0

    def pushWarning(self, warning):  # noqa: N802 - QGIS adı
        self.uyarilar.append(str(warning))
        super().pushWarning(warning)

    def pushInfo(self, info):  # noqa: N802 - QGIS adı
        self.bilgiler.append(str(info))
        super().pushInfo(info)

    def reportError(self, error, fatalError=False):  # noqa: N802 - QGIS adı
        self.uyarilar.append(str(error))
        super().reportError(error, fatalError)

    def isCanceled(self):  # noqa: N802 - QGIS adı
        if self.iptal_sonra is None:
            return super().isCanceled()
        self.sorgu += 1
        return self.sorgu > self.iptal_sonra

    def metin(self):
        return " | ".join(self.uyarilar)


class Sonuc(dict):
    """processing.run sonucu; katman çıktıları katman nesnesi, bağlam canlı tutulur."""


def kos(alg, params, feedback=None):
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    fb = feedback if feedback is not None else Toplayan()
    res = processing.run(alg, params, context=ctx, feedback=fb)
    out = Sonuc()
    out.context, out.feedback = ctx, fb
    for k, v in res.items():
        lyr = QgsProcessingUtils.mapLayerFromString(v, ctx) if isinstance(v, str) else None
        out[k] = lyr if lyr is not None else v
    return out


def katman(uri, satirlar, alanlar=(), crs=CRS, ad="k"):
    spec = f"{uri}?crs={crs}" + "".join(f"&field={a}" for a in alanlar)
    k = QgsVectorLayer(spec, ad, "memory")
    fs = []
    for g, d in satirlar:
        f = QgsFeature(k.fields())
        if g is not None:
            f.setGeometry(g)
        f.setAttributes(list(d))
        fs.append(f)
    k.dataProvider().addFeatures(fs)
    k.updateExtents()
    return k


def cizgi(*p):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in p])


def nokta(x, y):
    return QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))


def kare(x, y, w, h=None):
    return QgsGeometry.fromRect(QgsRectangle(X0 + x, Y0 + y, X0 + x + w, Y0 + y + (h if h else w)))


def izgara(n, adim=100.0, parca=1, alanlar=(), deger=None, crs=CRS):
    """n x n bloklu ızgara (n+1 çizgi her yönde); her blok kenarı ``parca`` parçaya bölünür."""
    satirlar = []
    for i in range(n + 1):
        for j in range(n):
            for k in range(parca):
                a, b = j * adim + k * adim / parca, j * adim + (k + 1) * adim / parca
                satirlar.append((cizgi((a, i * adim), (b, i * adim)), deger(a, b) if deger else []))
                satirlar.append((cizgi((i * adim, a), (i * adim, b)), deger(a, b) if deger else []))
    return katman("LineString", satirlar, alanlar, crs, "izgara")


def sade_kopya(lyr):
    """Aynı geometriler, hiç öznitelik yok (hazır sütunsuz yol)."""
    out = QgsVectorLayer(f"LineString?crs={lyr.crs().authid()}", "sade", "memory")
    fs = []
    for f in lyr.getFeatures():
        g = QgsFeature()
        g.setGeometry(f.geometry())
        fs.append(g)
    out.dataProvider().addFeatures(fs)
    out.updateExtents()
    return out


def fca(ag, donati, talep, esik=800.0, kap="kap", nufus="nufus", feedback=None, cikti="TEMPORARY_OUTPUT",
        donati_id=None):
    from pln3113_nip.algorithms.alg_facility_adequacy import FacilityAdequacyAlgorithm
    params = {"NETWORK": ag, "FACILITIES": donati, "CAPACITY_FIELD": kap, "DEFAULT_CAPACITY": 100.0,
              "DEMAND": talep, "POP_FIELD": nufus, "MAX_COST": esik, "FCA_DECAY": 1.0,
              "OUT_FACILITIES": cikti, "OUT_DEMAND": "TEMPORARY_OUTPUT"}
    if donati_id:
        params["FACILITY_ID"] = donati_id
    return kos(FacilityAdequacyAlgorithm(), params, feedback)


def mesafeler(res):
    return [f["ag_mesafesi_m"] for f in res["OUT_DEMAND"].getFeatures()]


def bos(v):
    """Öznitelik boş mu (QGIS 3'te NULL QVariant, QGIS 4'te None)."""
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) == "NULL"


def don(lyr, crs_hedef):
    """Katmanın kopyası başka KRS'de (EPSG:3857 sınamaları için)."""
    tr = QgsCoordinateTransform(lyr.crs(), QgsCoordinateReferenceSystem(crs_hedef), QgsProject.instance())
    tur = QgsWkbTypes.displayString(lyr.wkbType())
    out = QgsVectorLayer(f"{tur}?crs={crs_hedef}", lyr.name(), "memory")
    out.dataProvider().addAttributes(lyr.fields().toList())
    out.updateFields()
    fs = []
    for f in lyr.getFeatures():
        g = QgsGeometry(f.geometry())
        g.transform(tr)
        q = QgsFeature(out.fields())
        q.setGeometry(g)
        q.setAttributes(f.attributes())
        fs.append(q)
    out.dataProvider().addFeatures(fs)
    out.updateExtents()
    return out


def siniflar(lyr):
    """Grafik stilinde her nesnenin sınıfı (QGIS gibi: değeri içeren ilk aralık); sınıfsız -1."""
    r = lyr.renderer()
    araliklar = [(rg.lowerValue(), rg.upperValue()) for rg in r.ranges()]
    alan = r.classAttribute()
    out = []
    for f in lyr.getFeatures():
        v = f[alan]
        k = next((i for i, (lo, hi) in enumerate(araliklar) if v is not None and lo <= float(v) <= hi), -1)
        out.append(k)
    return out


# ---------------------------------------------------------------------------
# 1. Eski hazır maliyet sütunları
# ---------------------------------------------------------------------------
HAZIR_ALANLAR = ("seg_id:integer", "length_m:double", "dir_code:integer", "cost_fwd:double",
                 "cost_rev:double", "node_from:integer", "node_to:integer")


class Madde1HazirSutunlar(unittest.TestCase):
    """Öğrencinin vakası: ağ PlanX'te hazırlanmış, sonra 10 m'lik parçalara bölünmüş."""

    def setUp(self):
        # 4x4 ızgara, her kenar 10 parça (10 m); sütunlar bölünmeden önceki ilk yola ait.
        self.eski = izgara(4, parca=10, alanlar=HAZIR_ALANLAR,
                           deger=lambda a, b: [0, 175.36, 0, 175.36, 175.36, 0, 1])
        self.sade = sade_kopya(self.eski)
        self.donati = katman("Point", [(nokta(0, 0), [500.0]), (nokta(300, 400), [400.0])], ["kap:double"])
        self.talep = katman("Point", [(nokta(x, y), [100.0]) for x in (50, 150, 250, 350) for y in (0, 200, 400)],
                            ["nufus:double"])

    def test_oldugu_gibi_sutunsuzla_ayni_ve_uyarir(self):
        a = fca(self.eski, self.donati, self.talep, esik=300.0)
        b = fca(self.sade, self.donati, self.talep, esik=300.0)
        self.assertEqual(mesafeler(a), mesafeler(b))
        self.assertEqual([f["kapsandi"] for f in a["OUT_DEMAND"].getFeatures()],
                         [f["kapsandi"] for f in b["OUT_DEMAND"].getFeatures()])
        self.assertIn("Hazır ağ sütunları geometriyle uyuşmuyor: 400 parçada maliyet uzunluğun ~18 katı. "
                      "Sütunlar eskimiş; analiz uzunlukla yapıldı.", a.feedback.metin())
        self.assertNotIn("Hazır ağ", b.feedback.metin())
        self.assertGreater(sum(f["kapsandi"] for f in a["OUT_DEMAND"].getFeatures()), 0)

    def test_izokron_ve_merkezilik_de_uzunlukla(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        from pln3113_nip.algorithms.alg_service_areas import ServiceAreasAlgorithm
        iso = [kos(ServiceAreasAlgorithm(), {"NETWORK": ag, "FACILITIES": self.donati, "BREAKS": "150, 300",
                                             "AREAS": "TEMPORARY_OUTPUT", "CIRCLES": "TEMPORARY_OUTPUT",
                                             "EDGES": "TEMPORARY_OUTPUT", "SUMMARY": "TEMPORARY_OUTPUT"})
               for ag in (self.eski, self.sade)]
        uz = [sorted((f["donati"], f["mesafe_m"], f["yol_uzunlugu_m"]) for f in r["SUMMARY"].getFeatures())
              for r in iso]
        self.assertEqual(uz[0], uz[1])
        mer = [kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 200.0, "NODES": "TEMPORARY_OUTPUT"})
               for ag in (self.eski, self.sade)]
        cl = [[round(f["closeness"], 9) for f in r["NODES"].getFeatures()] for r in mer]
        self.assertEqual(cl[0], cl[1])

    def test_taze_sutunlar_uyarilmaz_secilen_sutun_kullanilir(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        from pln3113_nip.core.planx_engine.planx_base import hazir_sutunlari_denetle
        # Taze hazırlık: maliyet = uzunluk, düğüm numaraları uç noktalarıyla tutarlı.
        lengths = np.array([10.0, 10.0, 20.0])
        rapor = hazir_sutunlari_denetle(
            lengths, costs=lengths.copy(), length_m=lengths.copy(), node_from=[0, 1, 2], node_to=[1, 2, 3],
            starts=np.array([[0, 0], [10, 0], [20, 0]]), ends=np.array([[10, 0], [20, 0], [40, 0]]))
        self.assertFalse(rapor["eskimis"])
        # Süre birimli taze maliyet (uzunlukla orantılı) da eskimiş sayılmaz.
        self.assertFalse(hazir_sutunlari_denetle(lengths, costs=lengths / 1.4)["eskimis"])
        # Açıkça seçilen eskimiş sütun kullanılır, uyarı bunu söyler.
        res = kos(ODCostMatrixAlgorithm(), {"NETWORK": self.eski, "ORIGINS": self.donati, "COST_FIELD": "cost_fwd",
                                            "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        self.assertIn("seçilen 'cost_fwd' maliyet sütunu yine de kullanıldı", res.feedback.metin())


# ---------------------------------------------------------------------------
# 2. Sütun tahmini (2SFCA)
# ---------------------------------------------------------------------------
class Madde2SutunTahmini(unittest.TestCase):

    def _alanli(self, alanlar):
        return katman("Point", [(nokta(0, 0), [None] * len(alanlar))], alanlar)

    def test_kapasite_ve_nufus_tahmini(self):
        from pln3113_nip.algorithms.alg_facility_adequacy import KAPASITE_ADAYLARI, NUFUS_ADAYLARI, NUFUS_YASAK
        from pln3113_nip.core.arayuz import ALAN_BENZERI, sutun_tahmin
        k = self._alanli(["id:integer", "alan_m2:double", "ad:string", "KAPASİTE:double", "NÜFUS:integer"])
        self.assertEqual(sutun_tahmin(k, KAPASITE_ADAYLARI, tur="sayi"), "KAPASİTE")
        self.assertEqual(sutun_tahmin(k, NUFUS_ADAYLARI, tur="sayi", yasak=ALAN_BENZERI + NUFUS_YASAK), "NÜFUS")
        k = self._alanli(["alan_m2:double", "kapasite:double"])
        self.assertEqual(sutun_tahmin(k, KAPASITE_ADAYLARI, tur="sayi"), "kapasite")
        k = self._alanli(["alan_m2:double", "TOPLAM_ALAN:double"])
        self.assertIsNone(sutun_tahmin(k, KAPASITE_ADAYLARI, tur="sayi"))
        k = self._alanli(["ada_alani_m2:double", "FIILI_TAHMINI_NUFUS:integer", "FIILI_BRUT_YOGUNLUK_HA:double"])
        self.assertEqual(sutun_tahmin(k, NUFUS_ADAYLARI, tur="sayi", yasak=ALAN_BENZERI + NUFUS_YASAK),
                         "FIILI_TAHMINI_NUFUS")
        k = self._alanli(["alan_m2:double", "nufus_yogunlugu:double"])
        self.assertIsNone(sutun_tahmin(k, NUFUS_ADAYLARI, tur="sayi", yasak=ALAN_BENZERI + NUFUS_YASAK))

    def test_alan_benzeri_kapasite_uyarilir(self):
        ag = izgara(3)
        donati = katman("Point", [(nokta(100, 100), [5000.0, 300.0])], ["alan_m2:double", "kapasite:double"])
        talep = katman("Point", [(nokta(0, 0), [10.0])], ["nufus:double"])
        res = fca(ag, donati, talep, kap="alan_m2")
        self.assertIn("Kapasite sütunu 'alan_m2' alan (m²) gibi; 2SFCA kişi bekler. Ek-2 standardına bölün "
                      "ya da 'kapasite' sütununu seçin.", res.feedback.metin())
        res = fca(ag, donati, talep, kap="kapasite")
        self.assertNotIn("alan (m²) gibi", res.feedback.metin())


# ---------------------------------------------------------------------------
# 3. Ağa bağlanma ve kopukluk
# ---------------------------------------------------------------------------
class Madde3Baglanti(unittest.TestCase):

    def test_yoldan_600_m_uzak_donati_400_m_de_kapsanmaz(self):
        ag = katman("LineString", [(cizgi((0, 0), (2000, 0)), [])])
        donati = katman("Point", [(nokta(1000, 600), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(1000, 0), [10.0]), (nokta(1100, 0), [10.0])], ["nufus:double"])
        res = fca(ag, donati, talep, esik=400.0)
        self.assertEqual([f["kapsandi"] for f in res["OUT_DEMAND"].getFeatures()], [0, 0])
        self.assertIn("1 donatı yol ağına 150 m'den uzak; ağ dışı sayıldı.", res.feedback.metin())
        durum = [f["durum"] for f in res["OUT_FACILITIES"].getFeatures()]
        self.assertEqual(durum, ["Ağ dışı"])
        # 140 m uzaktaki donatı bağlanır, bağlanma mesafesi yürümeye eklenir.
        donati = katman("Point", [(nokta(1000, 140), [100.0])], ["kap:double"])
        res = fca(ag, donati, talep, esik=400.0)
        self.assertAlmostEqual(mesafeler(res)[0], 140.0, delta=1.0)
        self.assertAlmostEqual(mesafeler(res)[1], 240.0, delta=1.0)

    def test_tek_akistaki_700_m_noktasi(self):
        ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), [])])
        donati = katman("Point", [(nokta(0, 0), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(700, 0), [10.0])], ["nufus:double"])
        self.assertAlmostEqual(mesafeler(fca(ag, donati, talep))[0], 700.0, delta=1.0)

    def test_dugumsuz_kesisme_1000_m(self):
        ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), []), (cizgi((500, -500), (500, 500)), [])])
        donati = katman("Point", [(nokta(0, 0), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(500, 500), [10.0])], ["nufus:double"])
        res = fca(ag, donati, talep, esik=1200.0)
        self.assertAlmostEqual(mesafeler(res)[0], 1000.0, delta=1.0)
        self.assertTrue(any("düğümlendi" in b for b in res.feedback.bilgiler))
        # Yalnız iç köşesi ortak kesişme de düğümlenir.
        ag = katman("LineString", [(cizgi((0, 0), (500, 0), (1000, 0)), []),
                                   (cizgi((500, -500), (500, 0), (500, 500)), [])])
        self.assertAlmostEqual(mesafeler(fca(ag, donati, talep, esik=1200.0))[0], 1000.0, delta=1.0)

    def test_duzgun_agda_sonuc_degismez(self):
        """Uçlarından düğümlenmiş ızgarada düğümdeki noktaların mesafesi ağ mesafesinin kendisi."""
        ag = izgara(4)
        donati = katman("Point", [(nokta(0, 0), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(x, y), [1.0]) for x, y in ((100, 0), (200, 100), (400, 400), (300, 200))],
                       ["nufus:double"])
        self.assertEqual([round(d, 6) for d in mesafeler(fca(ag, donati, talep, esik=1000.0))],
                         [100.0, 300.0, 800.0, 500.0])

    def test_poligon_donatiya_sinirindan_erisilir(self):
        ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), [])])
        park = katman("Polygon", [(kare(100, 10, 300, 300), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(700, 0), [10.0])], ["nufus:double"])
        # İç noktası (250, 160) yola 160 m: tek iç noktayla ağ dışı kalırdı; sınırı yola 10 m.
        self.assertAlmostEqual(mesafeler(fca(ag, park, talep))[0], 310.0, delta=1.0)

    def test_kopuk_ag_ve_uzak_talep_uyarilir(self):
        ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), []), (cizgi((3000, 0), (3100, 0)), [])])
        donati = katman("Point", [(nokta(0, 0), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(100, 0), [1.0]), (nokta(3050, 0), [1.0]), (nokta(3060, 0), [1.0]),
                                 (nokta(500, 900), [1.0])], ["nufus:double"])
        res = fca(ag, donati, talep, esik=5000.0)
        metin = res.feedback.metin()
        self.assertIn("Yol ağı 2 parça; 2 talep noktası ana ağ dışında.", metin)
        self.assertIn("1 talep noktası yol ağına 150 m'den uzak; ağ dışı sayıldı.", metin)
        self.assertEqual([f["kapsandi"] for f in res["OUT_DEMAND"].getFeatures()], [1, 0, 0, 0])


# ---------------------------------------------------------------------------
# 4. Panel: işlem çalıştırıcı, iptal, uyarılar, gruplama, büyük ağ onayı
# ---------------------------------------------------------------------------
class Madde4Panel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from pln3113_nip.tests.test_dock_qgis import Rig
        cls.rig = Rig()
        cls.dock = cls.rig.dock

    @classmethod
    def tearDownClass(cls):
        cls.rig.close()
        QgsProject.instance().clear()

    def setUp(self):
        self.rig.boxes.shown.clear()

    def _grup(self):
        return QgsProject.instance().layerTreeRoot().findGroup(self.dock.AG_GRUBU)

    def test_iptal_katman_eklemez(self):
        from qgis.PyQt.QtCore import QTimer
        from qgis.PyQt.QtWidgets import QProgressDialog, QPushButton
        ag = izgara(30)
        QgsProject.instance().addMapLayer(ag)
        once = len(QgsProject.instance().mapLayers())
        durum = {"basildi": False}

        def iptale_bas():
            for p in QgsApplication.instance().topLevelWidgets() + self.dock.findChildren(QProgressDialog):
                if isinstance(p, QProgressDialog) and p.isVisible():
                    dugme = p.findChild(QPushButton)
                    if dugme is not None:
                        durum["basildi"] = True
                        dugme.click()
                        return
            QTimer.singleShot(50, iptale_bas)

        self.dock.cmb_syntax_roads.setLayer(ag)
        self.dock.txt_syntax_radii.setText("n")
        QTimer.singleShot(300, iptale_bas)
        t0 = time.monotonic()
        self.dock._on_run_space_syntax()
        self.assertTrue(durum["basildi"])
        self.assertLess(time.monotonic() - t0, 30.0)
        self.assertEqual(len(QgsProject.instance().mapLayers()), once)
        self.assertFalse([b for b in self.rig.boxes.shown if b[0] == "information"])
        QgsProject.instance().removeMapLayer(ag.id())

    def test_sonuc_metni_uyariyi_icerir_ve_gruplar(self):
        ag = izgara(3)
        donati = katman("Point", [(nokta(100, 100), ["okul", 300.0]), (nokta(300, 300), ["park", None])],
                        ["ad:string", "KAPASİTE:double"], ad="donati")
        talep = katman("Polygon", [(kare(10, 10, 80), ["A", 200.0]), (kare(210, 210, 80), ["B", 100.0])],
                       ["kod:string", "NÜFUS:double"], ad="talep")
        QgsProject.instance().addMapLayers([ag, donati, talep])
        d = self.dock
        d.cmb_fca_facilities.setLayer(donati)
        d._on_fca_fac_layer_changed(donati)
        d.cmb_fca_demand.setLayer(talep)
        d._on_fca_dem_layer_changed(talep)
        d.cmb_fca_roads.setLayer(ag)
        self.assertEqual((d.cmb_fca_cap_field.currentField(), d.cmb_fca_pop_field.currentField()),
                         ("KAPASİTE", "NÜFUS"))
        for _ in range(2):  # ikinci koşu öncekinin yerine geçer
            d._on_run_2sfca()
        bilgi = [t for k, t in self.rig.boxes.shown if k == "information"]
        self.assertEqual(len(bilgi), 2)
        self.assertIn("Uyarılar:", bilgi[-1])
        self.assertIn("1 donatıda kapasite değeri boş", bilgi[-1])
        self.assertIn("Kapsanan ada: 2 / 2", bilgi[-1])
        alt = self._grup().findGroup("2SFCA")
        self.assertIsNotNone(alt)
        self.assertEqual(len(alt.findLayers()), 3)  # donatı, talep, talep noktaları
        # Nüfus sütunu boşsa çalışmaz.
        self.rig.boxes.shown.clear()
        d.cmb_fca_pop_field.setField("")
        d._on_run_2sfca()
        self.assertTrue(any("Nüfus sütununu seçin" in t for k, t in self.rig.boxes.shown if k == "warning"))
        QgsProject.instance().removeMapLayers([ag.id(), donati.id(), talep.id()])

    def test_buyuk_agda_sure_soylenir_ve_onay_istenir(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        ag = izgara(38, parca=3)  # 2 x 39 x 38 x 3 = 8.892 parça, 7.449 düğüm
        self.assertGreater(ag.featureCount(), 5000)
        QgsProject.instance().addMapLayer(ag)
        once = len(QgsProject.instance().mapLayers())
        soru = []
        eski = QMessageBox.question

        def hayir(_p, _t, metin, *_a, **_k):
            soru.append(metin)
            return QMessageBox.StandardButton.Cancel
        QMessageBox.question = staticmethod(hayir)
        try:
            self.dock.cmb_syntax_roads.setLayer(ag)
            self.dock.txt_syntax_radii.setText("400, n")
            self.dock._on_run_space_syntax()
            self.dock.cmb_cent_roads.setLayer(ag)
            self.dock.txt_cent_radii.setText("800")
            self.dock.spn_cent_samples.setValue(0)
            self.dock._on_run_network_centrality()
        finally:
            QMessageBox.question = eski
        self.assertEqual(len(soru), 2)
        self.assertIn(f"Yol ağında {ag.featureCount():,} parça var".replace(",", "."), soru[0])
        self.assertRegex(soru[0], r"yaklaşık \d+ (saniye|dakika|saat)")
        self.assertIn("1.000 kaynak", soru[1])
        self.assertEqual(len(QgsProject.instance().mapLayers()), once)
        QgsProject.instance().removeMapLayer(ag.id())

    def test_merkezilik_yaricap_kutusunu_kullanir(self):
        ag = izgara(8)
        QgsProject.instance().addMapLayer(ag)
        d = self.dock
        d.cmb_cent_roads.setLayer(ag)
        d.txt_cent_radii.setText("150")
        d.chk_cent_edges.setChecked(False)
        d.chk_cent_nodes.setChecked(True)
        d._on_run_network_centrality()
        katmanlar = QgsProject.instance().mapLayersByName(f"Ağ merkeziliği R150 - kavşaklar ({ag.name()})")
        self.assertEqual(len(katmanlar), 1)
        self.assertEqual({round(f["betweenness"], 9) for f in katmanlar[0].getFeatures()}, {0.0})
        d.chk_cent_edges.setChecked(True)
        QgsProject.instance().removeMapLayer(ag.id())


# ---------------------------------------------------------------------------
# 5. Betweenness yarıçapı
# ---------------------------------------------------------------------------
class Madde5Betweenness(unittest.TestCase):

    def test_r150_izgara(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        ag = izgara(8)
        res = kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 150.0, "EDGES": "TEMPORARY_OUTPUT",
                                                 "NODES": "TEMPORARY_OUTPUT"})
        self.assertEqual(res["EDGES"].featureCount(), 144)
        self.assertEqual({round(f["betweenness"], 9) for f in res["EDGES"].getFeatures()}, {2.0})
        self.assertEqual({round(f["betweenness"], 9) for f in res["NODES"].getFeatures()}, {0.0})
        glob = kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 0.0, "NODES": "TEMPORARY_OUTPUT"})
        self.assertGreater(max(f["betweenness"] for f in glob["NODES"].getFeatures()), 100.0)

    def test_aks_cikti_istege_bagli(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        ag = izgara(3)
        res = kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 150.0, "EDGES": None,
                                                 "NODES": "TEMPORARY_OUTPUT"})
        self.assertIn("NODES", res)
        self.assertNotIn("EDGES", res)
        with self.assertRaises(QgsProcessingException):
            kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 150.0, "EDGES": None, "NODES": None})


# ---------------------------------------------------------------------------
# 6. Ön cephe
# ---------------------------------------------------------------------------
class Madde6OnCephe(unittest.TestCase):

    def _kos(self, poligon, yol, mesafe=100.0):
        from pln3113_nip.algorithms.alg_on_cephe_bulucu import OnCepheBulucuAlgorithm
        return kos(OnCepheBulucuAlgorithm(), {"INPUT_POLYGONS": poligon, "INPUT_ROADS": yol, "MAX_DISTANCE": mesafe,
                                              "OUTPUT_LINES": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"})

    def test_uc_poligon_uc_nokta(self):
        yol = izgara(3)
        for alanlar, degerler in (((), [[], [], []]),
                                  (("id:integer",), [[None], [None], [None]]),
                                  (("id:integer", "fid2:integer"), [[7, 1], [7, 1], [7, 1]])):
            poligon = katman("Polygon", [(kare(10 + 100 * i, 10, 80), d) for i, d in enumerate(degerler)], alanlar)
            res = self._kos(poligon, yol)
            self.assertEqual(res["OUTPUT_POINTS"].featureCount(), 3, alanlar)
            self.assertEqual(res["OUTPUT_LINES"].featureCount(), 3, alanlar)
            self.assertEqual(sorted(f["poly_fid"] for f in res["OUTPUT_POINTS"].getFeatures()), [1, 2, 3])
            self.assertEqual({round(f["servis_mesafe_m"], 2) for f in res["OUTPUT_POINTS"].getFeatures()}, {10.0})

    def test_cografi_krs_reddedilir_ve_mesafe_siniri(self):
        poligon = katman("Polygon", [(QgsGeometry.fromRect(QgsRectangle(27.0, 38.0, 27.001, 38.001)), [])],
                         crs="EPSG:4326")
        yol = katman("LineString", [(QgsGeometry.fromPolylineXY([QgsPointXY(26.99, 37.999),
                                                                 QgsPointXY(27.01, 37.999)]), [])], crs="EPSG:4326")
        with self.assertRaises(QgsProcessingException) as ctx:
            self._kos(poligon, yol)
        self.assertIn("coğrafi", str(ctx.exception))
        yol = izgara(3)
        poligon = katman("Polygon", [(kare(10, 10, 80), []), (kare(1000, 1000, 50), [])])
        res = self._kos(poligon, yol, mesafe=50.0)
        self.assertEqual(res["OUTPUT_POINTS"].featureCount(), 1)
        self.assertIn("1 poligon yola 50 m'den uzak", res.feedback.metin())


# ---------------------------------------------------------------------------
# 7. OD matrisi
# ---------------------------------------------------------------------------
class Madde7OD(unittest.TestCase):

    def setUp(self):
        self.ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), []), (cizgi((500, -500), (500, 500)), []),
                                        (cizgi((2000, 0), (2100, 0)), [])])

    def _od(self, **kw):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        params = {"NETWORK": self.ag, "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"}
        params.update(kw)
        return kos(ODCostMatrixAlgorithm(), params)

    def test_ayni_katman_iki_kez_9_satir(self):
        noktalar = katman("Point", [(nokta(0, 0), ["a"]), (nokta(700, 0), ["b"]), (nokta(500, 500), ["c"])],
                          ["ad:string"])
        res = self._od(ORIGINS=noktalar, ORIGIN_ID="ad", DESTINATIONS=noktalar, DEST_ID="ad",
                       OUTPUT_ROUTES="TEMPORARY_OUTPUT")
        satir = {(f["origin_id"], f["dest_id"]): f["net_cost"] for f in res["OUTPUT_MATRIX"].getFeatures()}
        self.assertEqual(len(satir), 9)
        self.assertAlmostEqual(satir[("a", "b")], 700.0, delta=1.0)
        self.assertAlmostEqual(satir[("a", "c")], 1000.0, delta=1.0)
        rota = {(f["origin_id"], f["dest_id"]): f.geometry().length() for f in res["OUTPUT_ROUTES"].getFeatures()}
        self.assertAlmostEqual(rota[("a", "c")], 1000.0, delta=1.0)
        tek = self._od(ORIGINS=noktalar)  # hedef katmanı yok: nokta kendisiyle eşlenmez
        self.assertEqual(tek["OUTPUT_MATRIX"].featureCount(), 6)

    def test_ulasilamayan_cift_yazilir(self):
        o = katman("Point", [(nokta(0, 0), ["a"]), (nokta(2000, 0), ["z"])], ["ad:string"])
        d = katman("Point", [(nokta(700, 0), ["b"]), (nokta(2100, 0), ["y"])], ["ad:string"])
        res = self._od(ORIGINS=o, ORIGIN_ID="ad", DESTINATIONS=d, DEST_ID="ad")
        satir = {(f["origin_id"], f["dest_id"]): (f["net_cost"], f["ulasilamaz"], f["is_barrier"])
                 for f in res["OUTPUT_MATRIX"].getFeatures()}
        self.assertEqual(len(satir), 4)
        self.assertEqual(satir[("a", "y")][1:], (1, 1))
        self.assertTrue(bos(satir[("a", "y")][0]))
        self.assertEqual(satir[("z", "y")][:2], (100.0, 0))
        self.assertIn("2 OD çifti yol ağı üzerinden ulaşılamaz", res.feedback.metin())

    def test_rota_cifti_siniri(self):
        ag = izgara(2)
        pts = katman("Point", [(nokta(i % 230 * 0.8, 0), [str(i)]) for i in range(230)], ["ad:string"])
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        res = kos(ODCostMatrixAlgorithm(), {"NETWORK": ag, "ORIGINS": pts, "DESTINATIONS": pts,
                                            "OUTPUT_MATRIX": "TEMPORARY_OUTPUT", "OUTPUT_ROUTES": "TEMPORARY_OUTPUT"})
        self.assertIn("OD çifti 52.900; rota için en çok 50.000", res.feedback.metin())
        self.assertNotIn("OUTPUT_ROUTES", res)
        self.assertEqual(res["OUTPUT_MATRIX"].featureCount(), 52900)


# ---------------------------------------------------------------------------
# 8. A/B senaryo eşleştirmesi
# ---------------------------------------------------------------------------
class Madde8AB(unittest.TestCase):

    def test_ayni_ag_degismez(self):
        from pln3113_nip.algorithms.alg_scenario_compare import ScenarioCompareAlgorithm
        ag = izgara(10)
        res = kos(ScenarioCompareAlgorithm(), {"NETWORK_A": ag, "NETWORK_B": ag, "RADIUS": 800.0,
                                               "DIFF_NETWORK": "TEMPORARY_OUTPUT", "SUMMARY_TABLE": "TEMPORARY_OUTPUT"})
        fark = list(res["DIFF_NETWORK"].getFeatures())
        self.assertEqual(len(fark), 220)
        self.assertEqual({f["plan_karar_grubu"] for f in fark}, {"Mevcut Karakter Korunacak"})
        self.assertEqual({(f["delta_nach"], f["delta_nain"]) for f in fark}, {(0.0, 0.0)})

    def test_gercek_orta_nokta(self):
        from pln3113_nip.algorithms.alg_scenario_compare import match_segments, true_midpoint
        a = [np.array([[0.0, 0.0], [100.0, 0.0]]), np.array([[100.0, 0.0], [100.0, 100.0]])]
        np.testing.assert_allclose(true_midpoint(a[0]), [50.0, 0.0])
        # B'de ikinci aks ters çizilmiş: yine bire bir eşleşir; dik kesişen aks eşleşmez.
        b = [np.array([[100.0, 100.0], [100.0, 0.0]]), np.array([[0.0, 0.0], [100.0, 0.0]]),
             np.array([[50.0, -50.0], [50.0, 50.0]])]
        self.assertEqual(match_segments(a, b, 20.0), {0: [1], 1: [0]})


# ---------------------------------------------------------------------------
# 9. Stiller
# ---------------------------------------------------------------------------
class Madde9Stiller(unittest.TestCase):

    def _denetle(self, lyr):
        sinif = siniflar(lyr)
        self.assertNotIn(-1, sinif)
        en_cok = max(np.bincount(sinif)) / len(sinif)
        self.assertLessEqual(en_cok, 0.30)
        return sinif

    def test_space_syntax_nach_800(self):
        from pln3113_nip.algorithms.alg_space_syntax import SpaceSyntaxAlgorithm
        from pln3113_nip.core.symbology_manager import style_space_syntax
        res = kos(SpaceSyntaxAlgorithm(), {"NETWORK": izgara(10), "RADII": "400, 800", "OUTPUT": "TEMPORARY_OUTPUT"})
        lyr = res["OUTPUT"]
        style_space_syntax(lyr, "NACH_800")
        self.assertEqual(lyr.renderer().classAttribute(), "NACH_800")
        self._denetle(lyr)
        style_space_syntax(lyr, "NACH_R800")  # eski ad: ilk NACH_ alanına düşer, NAIN'e değil
        self.assertEqual(lyr.renderer().classAttribute(), "NACH_400")

    def test_merkezilik_betw_norm(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        from pln3113_nip.core.symbology_manager import style_od_and_centrality
        res = kos(NetworkCentralityAlgorithm(), {"NETWORK": izgara(8), "RADIUS": 0.0, "EDGES": "TEMPORARY_OUTPUT",
                                                 "NODES": "TEMPORARY_OUTPUT"})
        for key in ("EDGES", "NODES"):
            style_od_and_centrality(centrality_layer=res[key])
            self.assertEqual(res[key].renderer().classAttribute(), "betw_norm")
            self._denetle(res[key])


# ---------------------------------------------------------------------------
# 10. 2SFCA: iptal, aynı yerdeki donatılar, Türkçe durum
# ---------------------------------------------------------------------------
class Madde10TwoSFCA(unittest.TestCase):

    def test_iptal_hata_verir_ve_yazmaz(self):
        tmp = tempfile.mkdtemp(prefix="nip-ag-iptal-")
        try:
            ag = izgara(4)
            donati = katman("Point", [(nokta(100, 100), [100.0])], ["kap:double"])
            talep = katman("Point", [(nokta(x, 0), [1.0]) for x in range(0, 400, 20)], ["nufus:double"])
            # İptal her denetim noktasında (ağ kurulduktan, mesafelerden, atamadan sonra) hata verir
            # ve hiçbir çıktı yazmaz; iptal istenmezse aynı koşu yazar.
            say = Toplayan(iptal_sonra=10 ** 6)
            fca(ag, donati, talep, feedback=say, cikti=os.path.join(tmp, "tam.gpkg"))
            self.assertTrue(os.path.exists(os.path.join(tmp, "tam.gpkg")))
            self.assertGreaterEqual(say.sorgu, 3)
            for sonra in range(say.sorgu):
                cikti = os.path.join(tmp, f"donati_{sonra}.gpkg")
                with self.assertRaises(QgsProcessingException):
                    fca(ag, donati, talep, feedback=Toplayan(iptal_sonra=sonra), cikti=cikti)
                self.assertFalse(os.path.exists(cikti), sonra)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ayni_yerdeki_iki_donati_esit_doluluk(self):
        ag = izgara(4)
        donati = katman("Point", [(nokta(100, 100), ["A", 80.0]), (nokta(100, 100), ["B", 240.0]),
                                  (nokta(400, 400), ["C", 50.0])], ["ad:string", "kap:double"])
        talep = katman("Point", [(nokta(x, y), [100.0]) for x, y in ((0, 0), (100, 0), (200, 100), (0, 200))],
                       ["nufus:double"])
        res = fca(ag, donati, talep, donati_id="ad")
        satir = {f["donati"]: f for f in res["OUT_FACILITIES"].getFeatures()}
        self.assertAlmostEqual(satir["A"]["doluluk_orani"], satir["B"]["doluluk_orani"], places=3)
        self.assertAlmostEqual(satir["A"]["atanan_nufus"] + satir["B"]["atanan_nufus"], 400.0, delta=0.2)
        self.assertAlmostEqual(satir["B"]["atanan_nufus"], 3 * satir["A"]["atanan_nufus"], delta=0.2)
        self.assertIn("2 donatı aynı yerde (A, B)", res.feedback.metin())
        self.assertTrue({f["durum"] for f in res["OUT_FACILITIES"].getFeatures()}
                        <= {"Yeterli", "Aşırı yüklü", "Kullanılmıyor", "Ağ dışı"})
        self.assertEqual((satir["A"]["durum"], satir["B"]["durum"]), ("Aşırı yüklü", "Aşırı yüklü"))
        self.assertAlmostEqual(satir["A"]["doluluk_orani"], 1.25, places=3)


# ---------------------------------------------------------------------------
# 11. EPSG:3857 ölçeklemesi
# ---------------------------------------------------------------------------
class Madde11Olcek(unittest.TestCase):

    def setUp(self):
        self.ag = izgara(6)
        self.donati = katman("Point", [(nokta(0, 0), [100.0])], ["kap:double"])
        self.talep = katman("Point", [(nokta(300, 400), [10.0]), (nokta(600, 100), [10.0])], ["nufus:double"])

    def test_2sfca_ve_od(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        a = fca(self.ag, self.donati, self.talep, esik=800.0)
        b = fca(don(self.ag, "EPSG:3857"), don(self.donati, "EPSG:3857"), don(self.talep, "EPSG:3857"), esik=800.0)
        ma, mb = mesafeler(a), mesafeler(b)
        self.assertEqual([f["kapsandi"] for f in b["OUT_DEMAND"].getFeatures()], [1, 1])  # 700 m: 3857'de de kapsanır
        for x, y in zip(ma, mb):
            self.assertAlmostEqual(x, y, delta=0.01 * x)
        oa = kos(ODCostMatrixAlgorithm(), {"NETWORK": self.ag, "ORIGINS": self.donati, "DESTINATIONS": self.talep,
                                           "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        ob = kos(ODCostMatrixAlgorithm(), {"NETWORK": don(self.ag, "EPSG:3857"),
                                           "ORIGINS": don(self.donati, "EPSG:3857"),
                                           "DESTINATIONS": don(self.talep, "EPSG:3857"),
                                           "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        for fa, fb in zip(oa["OUTPUT_MATRIX"].getFeatures(), ob["OUTPUT_MATRIX"].getFeatures()):
            self.assertAlmostEqual(fa["net_cost"], fb["net_cost"], delta=0.01 * fa["net_cost"])
            self.assertAlmostEqual(fa["straight_cost"], fb["straight_cost"], delta=0.01 * fa["straight_cost"])

    def test_merkezilik(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        # Düzgün ızgarada eşit uzunlukta rotalar EPSG:3857'nin enlemle değişen ölçeğiyle milimetre
        # farkla ayrışır (rota sayısı değişir): düğümler belirlenimli gerçel sayılarla 0-9 m
        # kaydırılır, en kısa yollar tekil olur. Yarıçap (250 m) hiçbir rota uzunluğuna yakın değil.
        kay = {}

        def dugum(i, j):
            def oran(a, b):
                return (math.sin(i * a + j * b) * 43758.5453) % 1.0
            return kay.setdefault((i, j), (9.0 * oran(12.9898, 78.233), 9.0 * oran(39.3468, 11.135)))

        satirlar = []
        for i in range(7):
            for j in range(6):
                for a, b in (((j, i), (j + 1, i)), ((i, j), (i, j + 1))):
                    (ax, ay), (bx, by) = dugum(*a), dugum(*b)
                    satirlar.append((cizgi((a[0] * 100 + ax, a[1] * 100 + ay), (b[0] * 100 + bx, b[1] * 100 + by)),
                                     []))
        ag = katman("LineString", satirlar)
        sonuc = [kos(NetworkCentralityAlgorithm(), {"NETWORK": g, "RADIUS": 250.0, "NODES": "TEMPORARY_OUTPUT"})
                 for g in (ag, don(ag, "EPSG:3857"))]
        for fa, fb in zip(*(r["NODES"].getFeatures() for r in sonuc)):
            self.assertEqual(fa["reach"], fb["reach"])
            self.assertAlmostEqual(fa["closeness"], fb["closeness"], delta=0.01 * fa["closeness"])
            self.assertAlmostEqual(fa["betweenness"], fb["betweenness"], delta=0.01 * max(1.0, fa["betweenness"]))

    def test_donati_erisimi_yaya_agi(self):
        from pln3113_nip.core.erisim import YayaAgi, _yer_metresi_olcegi
        olcum = []
        for crs in ("EPSG:5253", "EPSG:3857"):
            ag = self.ag if crs == "EPSG:5253" else don(self.ag, crs)
            akslar = [QgsGeometry(f.geometry()) for f in ag.getFeatures()]
            nokta0 = next(self.donati.getFeatures()).geometry().asPoint()
            nokta1 = next(self.talep.getFeatures()).geometry().asPoint()
            if crs != "EPSG:5253":
                tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem(CRS), QgsCoordinateReferenceSystem(crs),
                                            QgsProject.instance())
                nokta0, nokta1 = tr.transform(nokta0), tr.transform(nokta1)
            olcek = _yer_metresi_olcegi(ag.crs(), ag.extent(), QgsProject.instance())
            yaya = YayaAgi(akslar, ag.crs(), [nokta0, nokta1], olcek)
            v0, _ = yaya.dugum(0)
            v1, _ = yaya.dugum(1)
            olcum.append(yaya.dijkstra({v0: 0.0}, 5000.0)[v1])
        self.assertAlmostEqual(olcum[0], 700.0, delta=1.0)
        self.assertAlmostEqual(olcum[1], olcum[0], delta=0.01 * olcum[0])


# ---------------------------------------------------------------------------
# Bağımsız inceleme düzeltmeleri (v1.15, ikinci tur)
# ---------------------------------------------------------------------------
TEK_YON_ALANLAR = HAZIR_ALANLAR


def tek_yon_agi():
    """Gözden geçirenin düzeneği: PlanX'te hazırlanmış taze ağ, sokağın dakikası parçalarına kopyalı,
    doğu yönünde tek yönlü sokak (dir_code = 1); length_m ve düğüm numaraları geometriyle tutarlı."""
    return katman("LineString", [
        (cizgi((0, 0), (300, 0)), [0, 300.0, 1, 12.5, 12.5, 0, 1]),
        (cizgi((300, 0), (1000, 0)), [1, 700.0, 1, 12.5, 12.5, 1, 2]),
        (cizgi((300, 0), (300, 400)), [2, 400.0, 0, 5.0, 5.0, 1, 3])], TEK_YON_ALANLAR)


class Duzeltme1YenidenKosu(unittest.TestCase):
    """Araç kendi çıktısında yeniden koşunca yeni değerler aynı adlı sütunda (kapsandi_2 değil)."""

    def test_2sfca_merkezilik_space_syntax(self):
        from pln3113_nip.algorithms.alg_network_centrality import NetworkCentralityAlgorithm
        from pln3113_nip.algorithms.alg_space_syntax import SpaceSyntaxAlgorithm
        ag = izgara(6)
        donati = katman("Polygon", [(kare(210, 210, 80), ["S", 500.0])], ["ad:string", "kap:double"])
        talep = katman("Polygon", [(kare(x + 10, y + 10, 80), [100.0]) for x in range(0, 600, 100)
                                   for y in range(0, 600, 100)], ["nufus:double"])
        bir = fca(ag, donati, talep, esik=800.0)
        talep1 = bir["OUT_DEMAND"]
        self.assertEqual(sum(f["kapsandi"] for f in talep1.getFeatures()), 36)
        iki = fca(ag, donati, talep1, esik=150.0)
        adlar = iki["OUT_DEMAND"].fields().names()
        self.assertFalse([a for a in adlar if a.endswith("_2")], adlar)
        self.assertEqual(adlar.count("kapsandi"), 1)
        self.assertEqual(sum(f["kapsandi"] for f in iki["OUT_DEMAND"].getFeatures()), 4)
        self.assertTrue(any("eski çıktı sütunu yeniden hesaplandı" in b for b in iki.feedback.bilgiler))
        m1 = kos(NetworkCentralityAlgorithm(), {"NETWORK": ag, "RADIUS": 0.0, "EDGES": "TEMPORARY_OUTPUT"})
        m2 = kos(NetworkCentralityAlgorithm(), {"NETWORK": m1["EDGES"], "RADIUS": 150.0, "EDGES": "TEMPORARY_OUTPUT"})
        self.assertNotIn("betweenness_2", m2["EDGES"].fields().names())
        self.assertEqual({round(f["betweenness"], 9) for f in m2["EDGES"].getFeatures()}, {2.0})
        s1 = kos(SpaceSyntaxAlgorithm(), {"NETWORK": ag, "RADII": "800", "OUTPUT": "TEMPORARY_OUTPUT"})
        s2 = kos(SpaceSyntaxAlgorithm(), {"NETWORK": s1["OUTPUT"], "RADII": "800", "OUTPUT": "TEMPORARY_OUTPUT"})
        self.assertEqual(s2["OUTPUT"].fields().names(), s1["OUTPUT"].fields().names())

    def test_panel_ozeti_yeni_degeri_okur(self):
        from pln3113_nip.tests.test_dock_qgis import Rig
        rig = Rig()
        try:
            ag = izgara(6)
            donati = katman("Polygon", [(kare(210, 210, 80), ["S", 500.0])], ["ad:string", "KAPASİTE:double"],
                            ad="donati")
            talep = katman("Polygon", [(kare(x + 10, y + 10, 80), [100.0]) for x in range(0, 600, 100)
                                       for y in range(0, 600, 100)], ["NÜFUS:double"], ad="talep")
            QgsProject.instance().addMapLayers([ag, donati, talep])
            d = rig.dock
            d.cmb_fca_facilities.setLayer(donati)
            d._on_fca_fac_layer_changed(donati)
            d.cmb_fca_roads.setLayer(ag)
            d.cmb_fca_demand.setLayer(talep)
            d._on_fca_dem_layer_changed(talep)
            d.spn_fca_cost.setValue(800.0)
            d._on_run_2sfca()
            cikti = QgsProject.instance().mapLayersByName("2SFCA talep kapsaması (talep)")[0]
            cikti.setName("talep_800")
            d.cmb_fca_demand.setLayer(cikti)
            d._on_fca_dem_layer_changed(cikti)
            d.spn_fca_cost.setValue(150.0)
            d._on_run_2sfca()
            bilgi = [t for k, t in rig.boxes.shown if k == "information"]
            self.assertIn("Kapsanan ada: 36 / 36", bilgi[0])
            self.assertIn("Kapsanan ada: 4 / 36", bilgi[-1])
        finally:
            rig.close()
            QgsProject.instance().clear()


class Duzeltme2TekYon(unittest.TestCase):
    """Taze süre maliyeti tek yön sütununu geçersiz kılmaz; eskime yalnız geometriyle anlaşılır."""

    def test_taze_sure_maliyetli_tek_yon_korunur(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        org = katman("Point", [(nokta(900, 5), ["E"]), (nokta(100, 5), ["W"])], ["ad:string"])
        res = kos(ODCostMatrixAlgorithm(), {"NETWORK": tek_yon_agi(), "ORIGINS": org, "ORIGIN_ID": "ad",
                                            "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        satir = {(f["origin_id"], f["dest_id"]): (f["net_cost"], f["ulasilamaz"])
                 for f in res["OUTPUT_MATRIX"].getFeatures()}
        self.assertEqual(satir[("E", "W")][1], 1)  # tek yönün tersine gidilmez
        self.assertAlmostEqual(satir[("W", "E")][0], 800.0 + 10.0, delta=1.0)
        self.assertNotIn("Hazır ağ", res.feedback.metin())

    def test_eskimis_geometri_tek_yonu_dusurur_ve_soyler(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        # Aynı ağ sonradan bölünmüş: length_m ve düğüm numaraları artık uç noktalarıyla uyuşmuyor.
        eski = katman("LineString", [
            (cizgi((0, 0), (150, 0)), [0, 300.0, 1, 12.5, 12.5, 0, 1]),
            (cizgi((150, 0), (300, 0)), [0, 300.0, 1, 12.5, 12.5, 0, 1]),
            (cizgi((300, 0), (1000, 0)), [1, 700.0, 1, 12.5, 12.5, 1, 2])], TEK_YON_ALANLAR)
        org = katman("Point", [(nokta(900, 5), ["E"]), (nokta(100, 5), ["W"])], ["ad:string"])
        res = kos(ODCostMatrixAlgorithm(), {"NETWORK": eski, "ORIGINS": org, "ORIGIN_ID": "ad",
                                            "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        metin = res.feedback.metin()
        self.assertIn("Hazır ağ sütunları geometriyle uyuşmuyor", metin)
        self.assertIn("tek yön sütunu (dir_code) da kullanılmadı", metin)
        satir = {(f["origin_id"], f["dest_id"]): f["ulasilamaz"] for f in res["OUTPUT_MATRIX"].getFeatures()}
        self.assertEqual(satir[("E", "W")], 0)


class Duzeltme3EsikOtesi(unittest.TestCase):

    def test_kesme_siniri_otesi_engel_sayilmaz(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        ag = katman("LineString", [(cizgi((0, 0), (1000, 0)), []), (cizgi((2000, 0), (2100, 0)), [])])
        o = katman("Point", [(nokta(0, 0), ["a"])], ["ad:string"])
        d = katman("Point", [(nokta(300, 0), ["yakin"]), (nokta(900, 0), ["uzak"]), (nokta(2050, 0), ["kopuk"])],
                   ["ad:string"])
        res = kos(ODCostMatrixAlgorithm(), {"NETWORK": ag, "ORIGINS": o, "ORIGIN_ID": "ad", "DESTINATIONS": d,
                                            "DEST_ID": "ad", "CUTOFF": 500.0, "OUTPUT_MATRIX": "TEMPORARY_OUTPUT",
                                            "OUTPUT_DESIRE": "TEMPORARY_OUTPUT"})
        satir = {f["dest_id"]: (f["durum"], f["is_barrier"], f["ulasilamaz"]) for f in res["OUTPUT_MATRIX"].getFeatures()}
        self.assertEqual(satir["yakin"], ("Doğrudan erişim", 0, 0))
        self.assertEqual(satir["uzak"], ("Eşik ötesi", 0, 0))
        self.assertEqual(satir["kopuk"], ("Ulaşılamaz", 1, 1))
        metin = res.feedback.metin()
        self.assertIn("1 OD çifti kesme sınırının (500 m) ötesinde", metin)
        self.assertIn("1 OD çifti yol ağı üzerinden ulaşılamaz", metin)
        from pln3113_nip.core.symbology_manager import style_detour_barrier
        style_detour_barrier(res["OUTPUT_DESIRE"])
        self.assertEqual(res["OUTPUT_DESIRE"].renderer().classAttribute(), "durum")


class Duzeltme4BolunenSokak(unittest.TestCase):

    @staticmethod
    def _izgara_cizgileri(n, blok):
        out = []
        for k in range(n + 1):
            for j in range(n):
                out.append(((j * blok, k * blok), ((j + 1) * blok, k * blok)))
                out.append(((k * blok, j * blok), (k * blok, (j + 1) * blok)))
        return out

    def _kos(self, a_lines, b_lines, yaricap=800.0):
        from pln3113_nip.algorithms.alg_scenario_compare import ScenarioCompareAlgorithm
        a = katman("LineString", [(cizgi(*c), []) for c in a_lines])
        b = katman("LineString", [(cizgi(*c), []) for c in b_lines])
        res = kos(ScenarioCompareAlgorithm(), {"NETWORK_A": a, "NETWORK_B": b, "RADIUS": yaricap,
                                               "DIFF_NETWORK": "TEMPORARY_OUTPUT", "SUMMARY_TABLE": "TEMPORARY_OUTPUT"})
        say = {}
        for f in res["DIFF_NETWORK"].getFeatures():
            say[f["plan_karar_grubu"]] = say.get(f["plan_karar_grubu"], 0) + 1
        return say

    def test_bolunen_sokak_kapatilmis_ya_da_yeni_okunmaz(self):
        # Gözden geçirenin düzeneği: 3x3 (120 m) ızgarada orta sokak x = 180'de bölünüp kuzeye yeni yol.
        blok = 120.0
        a_lines = self._izgara_cizgileri(3, blok)
        b_lines = [c for c in a_lines if c != ((blok, 2 * blok), (2 * blok, 2 * blok))]
        b_lines += [((blok, 2 * blok), (1.5 * blok, 2 * blok)), ((1.5 * blok, 2 * blok), (2 * blok, 2 * blok)),
                    ((1.5 * blok, 2 * blok), (1.5 * blok, 3 * blok))]
        say = self._kos(a_lines, b_lines)
        self.assertNotIn("Yayalaştırma / Yol Kapatma", say)
        yeni = say.get("Stratejik Yeni Bağlantı Aksı", 0) + say.get("İşlemeyen Öneri Yol (Kademelenme Revizyonu)", 0)
        self.assertEqual(yeni, 1)  # yalnız kuzeye giden yeni yol

    def test_salt_bolunme_degismez_birlesme_de_eslenir(self):
        blok = 100.0
        a_lines = self._izgara_cizgileri(10, blok)
        hedef = ((500.0, 500.0), (600.0, 500.0))
        b_lines = [c for c in a_lines if c != hedef] + [((500.0, 500.0), (550.0, 500.0)), ((550.0, 500.0), (600.0, 500.0))]
        self.assertEqual(self._kos(a_lines, b_lines), {"Mevcut Karakter Korunacak": 221})
        # Ters yön: A'da bölünmüş sokak B'de tek aks.
        say = self._kos(b_lines, a_lines)
        self.assertNotIn("Yayalaştırma / Yol Kapatma", say)
        self.assertEqual(say, {"Mevcut Karakter Korunacak": 220})


class Duzeltme5YuruyusIkiYonlu(unittest.TestCase):
    """Yürüme araçları (2SFCA, izokron) tek yönü uygulamaz; taşıt/genel OD uygular."""

    def test_yurume_iki_yonlu_od_tek_yonlu(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        from pln3113_nip.algorithms.alg_service_areas import ServiceAreasAlgorithm
        ag = tek_yon_agi()
        donati = katman("Point", [(nokta(900, 5), [100.0])], ["kap:double"])
        talep = katman("Point", [(nokta(100, 5), [10.0])], ["nufus:double"])
        res = fca(ag, donati, talep, esik=1000.0)
        self.assertAlmostEqual(mesafeler(res)[0], 810.0, delta=1.0)  # tek yönün tersine yürünür
        iso = kos(ServiceAreasAlgorithm(), {"NETWORK": ag, "FACILITIES": donati, "BREAKS": "400",
                                            "AREAS": "TEMPORARY_OUTPUT", "CIRCLES": "TEMPORARY_OUTPUT",
                                            "EDGES": "TEMPORARY_OUTPUT", "SUMMARY": "TEMPORARY_OUTPUT"})
        yol = [f["yol_uzunlugu_m"] for f in iso["SUMMARY"].getFeatures() if f["donati"] == "TUM_DONATILAR"]
        self.assertGreater(yol[0], 400.0)  # batıya da yürünür (tek yönde yalnız doğuya 100 m)
        o = katman("Point", [(nokta(900, 5), ["E"])], ["ad:string"])
        d = katman("Point", [(nokta(100, 5), ["W"])], ["ad:string"])
        od = kos(ODCostMatrixAlgorithm(), {"NETWORK": ag, "ORIGINS": o, "DESTINATIONS": d,
                                           "OUTPUT_MATRIX": "TEMPORARY_OUTPUT"})
        self.assertEqual([f["ulasilamaz"] for f in od["OUTPUT_MATRIX"].getFeatures()], [1])


class Duzeltme6SureTahmini(unittest.TestCase):

    def test_tahmin_bir_saniyenin_altinda(self):
        from pln3113_nip.algorithms.alg_network_centrality import sure_tahmini as merkezilik_suresi
        from pln3113_nip.algorithms.alg_space_syntax import sure_tahmini as syntax_suresi
        ag = izgara(38, parca=3)
        t0 = time.perf_counter()
        sn, n = syntax_suresi(ag, [400.0, 800.0, 1200.0, None])
        sm, dugum = merkezilik_suresi(ag, 800.0, 1000)
        sm2, _ = merkezilik_suresi(ag, None, 1000)
        self.assertLess(time.perf_counter() - t0, 1.0)
        self.assertEqual((n, dugum), (8892, 8892))
        self.assertGreater(sn, 60.0)  # global yarıçap dakikalar sürer
        self.assertGreater(sm2, sm)
        kaynak = os.environ.get("PLN3113_OGRENCI_GPKG", OGRENCI_VARSAYILAN)
        if os.path.exists(kaynak):
            tmp = tempfile.mkdtemp(prefix="nip-tahmin-")
            try:
                kopya = os.path.join(tmp, "girdi.gpkg")
                shutil.copyfile(kaynak, kopya)
                yollar = QgsVectorLayer(f"{kopya}|layername=YOLLAR", "YOLLAR", "ogr")
                t0 = time.perf_counter()
                sn, n = syntax_suresi(yollar, [400.0, 800.0, 1200.0, None])
                sm, _ = merkezilik_suresi(yollar, 800.0, 1000)
                self.assertLess(time.perf_counter() - t0, 1.0)
                self.assertEqual(n, 30433)
                self.assertGreater(sn, 30 * 60.0)  # ölçülen ~85 dakika
                del yollar
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Öğrenci verisi (kopya)
# ---------------------------------------------------------------------------
class OgrenciVerisi(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        kaynak = os.environ.get("PLN3113_OGRENCI_GPKG", OGRENCI_VARSAYILAN)
        if not os.path.exists(kaynak):
            raise unittest.SkipTest(f"öğrenci verisi yok: {kaynak}")
        cls.tmp = tempfile.mkdtemp(prefix="nip-ogrenci-")
        cls.gpkg = os.path.join(cls.tmp, "girdi.gpkg")
        shutil.copyfile(kaynak, cls.gpkg)  # asıl dosyaya dokunulmaz
        cls.yollar = cls._katman("YOLLAR")
        cls.saglik = cls._katman(OGRENCI_SAGLIK)
        cls.talep = cls._katman("test_ak")
        cls.sade = sade_kopya(cls.yollar)

    @classmethod
    def tearDownClass(cls):
        for k in ("yollar", "saglik", "talep", "sade"):
            setattr(cls, k, None)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _katman(cls, ad):
        k = QgsVectorLayer(f"{cls.gpkg}|layername={ad}", ad, "ogr")
        assert k.isValid(), ad
        return k

    def test_oldugu_gibi_sutunsuzla_ayni_uyari_ve_sure(self):
        t0 = time.perf_counter()
        a = fca(self.yollar, self.saglik, self.talep, kap="kapasite", nufus="FIILI_TAHMINI_NUFUS")
        sure = time.perf_counter() - t0
        b = fca(self.sade, self.saglik, self.talep, kap="kapasite", nufus="FIILI_TAHMINI_NUFUS")
        ka = [f["kapsandi"] for f in a["OUT_DEMAND"].getFeatures()]
        self.assertEqual(ka, [f["kapsandi"] for f in b["OUT_DEMAND"].getFeatures()])
        self.assertEqual(mesafeler(a), mesafeler(b))
        self.assertGreater(sum(ka), 800)  # 1.14: olduğu gibi 7, sütunsuz 804 ada
        self.assertIn("Hazır ağ sütunları geometriyle uyuşmuyor: 30.433 parçada maliyet uzunluğun ~18 katı. "
                      "Sütunlar eskimiş; analiz uzunlukla yapıldı.", a.feedback.metin())
        # Aynı yerdeki iki sağlık alanı eşit doluluk (1.14: 1,336 ve 0).
        self.assertIn("2 donatı aynı yerde (Donati_2, Donati_7)", a.feedback.metin())
        doluluk = {f["donati"]: f["doluluk_orani"] for f in a["OUT_FACILITIES"].getFeatures()}
        self.assertEqual(doluluk["Donati_2"], doluluk["Donati_7"])
        self.assertGreater(doluluk["Donati_2"], 0.0)
        # Donatıya 50 m içindeki adaların hepsi kapsanır (1.14 olduğu gibi: 68 adanın 61'i kırmızı).
        geoms = [f.geometry() for f in self.saglik.getFeatures()]
        yakin = [f["kapsandi"] for f in a["OUT_DEMAND"].getFeatures()
                 if any(f.geometry().distance(g) <= 50.0 for g in geoms)]
        self.assertEqual(len(yakin), 68)
        self.assertEqual(sum(yakin), 68)
        print(f"\n    öğrenci 2SFCA: {sum(ka)}/{len(ka)} ada, {sure:.2f} s", flush=True)
        self.assertLess(sure, 10.0)  # 1.14: 0,5-1 s (yüksüz makine), bu makinede ~2-3,5 s

    def test_izokron_suresi_ve_sutunsuzla_ayni(self):
        from pln3113_nip.algorithms.alg_service_areas import ServiceAreasAlgorithm
        sonuc = []
        for ag in (self.yollar, self.sade):
            t0 = time.perf_counter()
            r = kos(ServiceAreasAlgorithm(), {"NETWORK": ag, "FACILITIES": self.saglik, "BREAKS": "400, 800",
                                              "AREAS": "TEMPORARY_OUTPUT", "CIRCLES": "TEMPORARY_OUTPUT",
                                              "EDGES": "TEMPORARY_OUTPUT", "SUMMARY": "TEMPORARY_OUTPUT"})
            sure = time.perf_counter() - t0
            ozet = sorted((f["mesafe_m"], round(f["yol_uzunlugu_m"], 1)) for f in r["SUMMARY"].getFeatures()
                          if f["donati"] == "TUM_DONATILAR")
            sonuc.append((ozet, sure))
        self.assertEqual(sonuc[0][0], sonuc[1][0])
        self.assertGreater(sonuc[0][0][1][1], 100000.0)  # 800 m'de 100 km'den çok yol (1.14 olduğu gibi: 590 m)
        print(f"\n    öğrenci izokron: {sonuc[0][1]:.2f} s / {sonuc[1][1]:.2f} s", flush=True)
        self.assertLess(max(s for _o, s in sonuc), 15.0)  # 1.14: 1,3-2,7 s (yüksüz), bu makinede ~3,5-4 s

    def test_od_1447x7_30_s_altinda(self):
        from pln3113_nip.algorithms.alg_od_matrix import ODCostMatrixAlgorithm
        t0 = time.perf_counter()
        r = kos(ODCostMatrixAlgorithm(), {"NETWORK": self.sade, "ORIGINS": self.talep, "DESTINATIONS": self.saglik,
                                          "OUTPUT_MATRIX": "TEMPORARY_OUTPUT", "OUTPUT_DESIRE": "TEMPORARY_OUTPUT",
                                          "OUTPUT_ROUTES": "TEMPORARY_OUTPUT"})
        sure = time.perf_counter() - t0
        self.assertEqual(r["OUTPUT_MATRIX"].featureCount(), 1447 * 7)
        self.assertGreater(r["OUTPUT_ROUTES"].featureCount(), 9000)
        print(f"\n    öğrenci OD 1.447 x 7 rotalı: {sure:.1f} s", flush=True)
        self.assertLess(sure, 30.0)  # 1.14: 317 s


def main():
    import contextlib
    for akis in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            akis.reconfigure(errors="backslashreplace")
    from qgis.analysis import QgsNativeAlgorithms
    reg = QgsApplication.processingRegistry()
    if reg.providerById("native") is None:
        reg.addProvider(QgsNativeAlgorithms())
    sonuc = unittest.main(module=__name__, exit=False, verbosity=2).result
    QgsProject.instance().clear()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if sonuc.wasSuccessful() else 1)


if __name__ == "__main__":
    main()

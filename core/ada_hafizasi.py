# -*- coding: utf-8 -*-
"""Ada hafızası: yol ağı yeniden kurulurken silinen adaların nitelikleri.

Yol ya da kavşak çözümü (dönel kavşak orta adası, damla adası) bir adayı tamamen örtünce yol
motoru adayı siler (``mpyy_road._adalari_uydur``, "yutulan ada"). Yol sonradan taşınınca ya da
çözüm kaldırılınca aynı yerde fonksiyonsuz yeni blok açılır; adanın fonksiyonu, plan nitelikleri
ve AdaNo'su kaybolurdu. Silinen ada burada katmanı (resmî şemada fonksiyon tablosu) ve bütün
nitelikleriyle saklanır. Yeni fonksiyonsuz blok oluşacağı zaman kesişim / birleşim oranı (IoU)
en az 0,9 olan kayıt varsa blok o kaydın katmanına o niteliklerle yazılır.

Kayıtlar plan GeoPackage'ında MPYY dışı bir tabloda (``pln_ada_hafizasi``) durur; e-Plan'a
aktarılmaz (birleşikten resmîye aktarım yalnız plan sınıflarının tablolarını okur, e-Plan ön
denetimi yalnız MPYY tablolarını açar). GeoPackage yoksa (bellek katmanları) kayıtlar oturum
boyunca bellekte tutulur. En çok 200 kayıt, en yeni sonda; aynı katmanda aynı yerdeki (IoU ≥ 0,9)
eski kayıt yenisiyle değişir.

Geri alma: kayıt düzenleme tamponuna değil doğrudan tabloya yazılır; Ctrl+Z kaydı geri almaz.
Bu zararsızdır: kayıt yalnız "bu ada burada bu niteliklerle vardı" bilgisidir ve yalnız yerinde
hiçbir ada olmayan yeni fonksiyonsuz bloğa uygulanır. Geri alma adayı geri getirirse blok o
adayla dolu olduğu için kayıt kullanılmaz; hafızadan geri getirme işlemin kendi düzenleme adımında
yapıldığı için Ctrl+Z ile birlikte geri alınır ve kayıt yeniden kullanılabilir kalır.
"""
from __future__ import annotations

import json

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsVectorLayer

TABLO = "pln_ada_hafizasi"


def gpkg_tablosu_var(gpkg: str, tablo: str) -> bool:
    """Tablo GeoPackage'ta kayıtlı mı (gpkg_contents, salt okunur). Katman açılamadı diye var olan bir tablo
    CreateOrOverwriteLayer ile yeniden yaratılırsa içindeki kayıtlar silinir; bu yüzden yaratmadan önce sorulur.
    Dosya okunamazsa True: emin olunamıyorsa üzerine yazılmaz."""
    import sqlite3
    from pathlib import Path
    if not gpkg or not Path(gpkg).exists():
        return False
    try:
        baglanti = sqlite3.connect(f"{Path(gpkg).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            satir = baglanti.execute("SELECT 1 FROM gpkg_contents WHERE lower(table_name) = lower(?)",
                                     (tablo,)).fetchone()
        finally:
            baglanti.close()
    except sqlite3.Error:
        return True
    return satir is not None
EN_COK = 200
ESIK = 0.9  # IoU: kaydın yeni bloğa uyduğu sayılan en az örtüşme
ARA_ANAHTAR = "__ara__"  # resmî şemanın fonksiyonu seçilmemiş adalar ara katmanı

_BELLEK = {}  # GeoPackage'sız plan: anahtar katman id'si -> [kayıt]
_SAYAC = [0]


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull())


def _yaziya(v):
    """Nitelik değeri JSON'a: tarih/saat etiketli metin, bilinmeyen tür metin."""
    if _bos(v):
        return None
    if isinstance(v, (bool, int, float, str)):
        return v
    from qgis.PyQt.QtCore import QDate, QDateTime, QTime
    if isinstance(v, QDateTime):
        return {"__dt__": v.toString("yyyy-MM-ddTHH:mm:ss.zzz")}
    if isinstance(v, QDate):
        return {"__d__": v.toString("yyyy-MM-dd")}
    if isinstance(v, QTime):
        return {"__t__": v.toString("HH:mm:ss.zzz")}
    return str(v)


def _yazidan(v):
    if isinstance(v, dict):
        from qgis.PyQt.QtCore import QDate, QDateTime, QTime
        if "__dt__" in v:
            return QDateTime.fromString(v["__dt__"], "yyyy-MM-ddTHH:mm:ss.zzz")
        if "__d__" in v:
            return QDate.fromString(v["__d__"], "yyyy-MM-dd")
        if "__t__" in v:
            return QTime.fromString(v["__t__"], "HH:mm:ss.zzz")
    return v


def _ifade_mi(alanlar, i) -> bool:
    from .nip_checks import _is_expression_origin
    return _is_expression_origin(alanlar.fieldOrigin(i))


def katman_anahtari(katman) -> str:
    """Kaydın katmanı: GeoPackage tablosunun adı (resmî şemada fonksiyon tablosu, birleşik şemada
    alan katmanı), resmî şemanın ara katmanı için sabit anahtar, öbür katmanlarda katman adı."""
    alt = getattr(katman, "layer", katman)
    if alt.customProperty("pln3113/imar_adalari"):
        return ARA_ANAHTAR
    if alt.providerType() == "ogr":
        for parca in alt.source().split("|")[1:]:
            if parca.startswith("layername="):
                return parca[len("layername="):]
    return alt.name()


def nitelikleri_oku(katman, fid) -> dict:
    """Nesnenin dosyada saklanan bütün nitelikleri (fid ve sanal alanlar hariç), alan adına göre."""
    alt = getattr(katman, "layer", katman)
    alanlar = alt.fields()
    okunan = [i for i in range(alanlar.count()) if not _ifade_mi(alanlar, i)]
    f = next(alt.getFeatures(QgsFeatureRequest(fid).setSubsetOfAttributes(okunan)), None)
    if f is None:
        return {}
    return {alanlar.at(i).name(): f.attribute(i) for i in okunan if alanlar.at(i).name().lower() != "fid"}


def _ortusme(a: QgsGeometry, b: QgsGeometry) -> float:
    from .mpyy_road import _ortusme as ortusme
    return ortusme(a, b)


class AdaHafizasi:
    """Bir planın ada hafızası. ``gpkg`` verilirse kayıtlar oradaki tabloda, yoksa ``anahtar``
    (ör. ada kenarı katmanının id'si) altında bellekte."""

    def __init__(self, gpkg: str | None = None, anahtar: str | None = None, crs=None):
        self.gpkg = gpkg
        self.anahtar = anahtar or "__varsayilan__"
        self.crs = crs
        self._kayitlar = None
        self._katman = None

    # -- depolama ----------------------------------------------------------
    def _tablo(self, olustur: bool = False):
        if self._katman is not None and self._katman.isValid():
            return self._katman
        if not olustur and not gpkg_tablosu_var(self.gpkg, TABLO):
            return None  # tablo henüz yok: açmayı denemek QGIS günlüğüne "Cannot find layer" yazar
        katman = QgsVectorLayer(f"{self.gpkg}|layername={TABLO}", TABLO, "ogr")
        if not katman.isValid():
            if not olustur or not self._tablo_ac():
                return None
            katman = QgsVectorLayer(f"{self.gpkg}|layername={TABLO}", TABLO, "ogr")
            if not katman.isValid():
                return None
        self._katman = katman
        return katman

    def _tablo_ac(self) -> bool:
        from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsField, QgsFields,
                               QgsVectorFileWriter, QgsWkbTypes)

        from .compat import FIELD_LONG, FIELD_STRING
        if gpkg_tablosu_var(self.gpkg, TABLO):
            return False  # tablo var ama açılamadı (kilit, bağlantı): kayıtlar silinmesin
        alanlar = QgsFields()
        alanlar.append(QgsField("katman", FIELD_STRING, len=120))
        alanlar.append(QgsField("nitelik", FIELD_STRING))
        alanlar.append(QgsField("sira", FIELD_LONG))
        secenek = QgsVectorFileWriter.SaveVectorOptions()
        secenek.driverName = "GPKG"
        secenek.layerName = TABLO
        secenek.layerOptions = ["SPATIAL_INDEX=YES"]
        secenek.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        yazici = QgsVectorFileWriter.create(self.gpkg, alanlar, QgsWkbTypes.Type.MultiPolygon,
                                            self.crs or QgsCoordinateReferenceSystem(),
                                            QgsCoordinateTransformContext(), secenek)
        if yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError:
            return False
        del yazici
        return True

    def kayitlar(self) -> list:
        """[{"fid", "katman", "geometri", "nitelik", "sira"}], eskiden yeniye."""
        if self._kayitlar is not None:
            return self._kayitlar
        if self.gpkg is None:
            self._kayitlar = _BELLEK.setdefault(self.anahtar, [])
            return self._kayitlar
        out = []
        katman = self._tablo()
        if katman is not None:
            for f in katman.getFeatures():
                if not f.hasGeometry():
                    continue
                try:
                    nitelik = {k: _yazidan(v) for k, v in json.loads(f["nitelik"] or "{}").items()}
                except (TypeError, ValueError):
                    continue
                out.append({"fid": f.id(), "katman": f["katman"], "geometri": QgsGeometry(f.geometry()),
                            "nitelik": nitelik, "sira": int(f["sira"] or 0)})
        out.sort(key=lambda k: k["sira"])
        self._kayitlar = out
        return out

    # -- işlemler ----------------------------------------------------------
    def hatirla(self, katman_anahtari: str, geometri: QgsGeometry, nitelik: dict) -> None:
        """Silinen adayı saklar. Aynı katmanda aynı yerdeki eski kayıt silinir; 200'ü aşan en eskiler atılır."""
        if geometri is None or geometri.isEmpty():
            return
        kayitlar = self.kayitlar()
        sira = max([k["sira"] for k in kayitlar] + [_SAYAC[0]]) + 1
        _SAYAC[0] = sira
        eskiler = [k for k in kayitlar if k["katman"] == katman_anahtari and _ortusme(k["geometri"], geometri) >= ESIK]
        fazla = len(kayitlar) - len(eskiler) + 1 - EN_COK
        if fazla > 0:
            eskiler += [k for k in kayitlar if k not in eskiler][:fazla]
        temiz = {k: _yaziya(v) for k, v in nitelik.items()}
        yeni = {"fid": None, "katman": katman_anahtari, "geometri": QgsGeometry(geometri),
                "nitelik": {k: _yazidan(v) for k, v in temiz.items()}, "sira": sira}
        if self.gpkg is not None:
            katman = self._tablo(olustur=True)
            if katman is None:
                return
            saglayici = katman.dataProvider()
            silinecek = [k["fid"] for k in eskiler if k["fid"] is not None]
            if silinecek:
                saglayici.deleteFeatures(silinecek)
            from qgis.core import QgsFeature
            f = QgsFeature(katman.fields())
            g = QgsGeometry(geometri)
            g.convertToMultiType()
            f.setGeometry(g)
            f["katman"] = katman_anahtari
            f["nitelik"] = json.dumps(temiz, ensure_ascii=False)
            f["sira"] = sira
            ok, eklenen = saglayici.addFeatures([f])
            if not ok:
                return
            yeni["fid"] = eklenen[0].id() if eklenen else None
        for k in eskiler:
            if k in kayitlar:
                kayitlar.remove(k)
        kayitlar.append(yeni)

    def bul(self, blok: QgsGeometry, kullanilan=()) -> dict | None:
        """Bloğa IoU ≥ 0,9 ile uyan en yeni kayıt (``kullanilan`` sıra numaraları atlanır)."""
        for k in reversed(self.kayitlar()):
            if k["sira"] in kullanilan:
                continue
            if k["geometri"].boundingBox().intersects(blok.boundingBox()) and _ortusme(k["geometri"], blok) >= ESIK:
                return k
        return None

    def katman_anahtarlari(self, pencere: QgsGeometry | None = None) -> set:
        """Kayıtların katmanları (pencere verilirse yalnız ona değen kayıtların)."""
        return {k["katman"] for k in self.kayitlar()
                if pencere is None or k["geometri"].intersects(pencere)}

    def temizle(self) -> None:
        if self.gpkg is not None:
            katman = self._tablo()
            if katman is not None:
                katman.dataProvider().truncate()
        else:
            _BELLEK.pop(self.anahtar, None)
        self._kayitlar = None


def plan_hafizasi(katman) -> AdaHafizasi:
    """Katmanın planının hafızası: katman GeoPackage'taysa oradaki tablo, değilse bellek."""
    alt = getattr(katman, "layer", katman)
    if alt is not None and alt.providerType() == "ogr":
        yol = alt.source().split("|")[0]
        if yol.lower().endswith(".gpkg"):
            return AdaHafizasi(gpkg=yol, crs=alt.crs())
    return AdaHafizasi(anahtar=alt.id() if alt is not None else None)


def nitelikleri_yaz(hedef, nitelik: dict, geometri: QgsGeometry, dolu_ada_nolari=()):
    """Hedef katman için hafızadaki niteliklerle yeni nesne. Alanlar ada göre (büyük/küçük harf ve alt
    çizgi farkı gözetilmez: ara katmanın ``ada_no``'su AdaNo'yu alır) eşlenir; fid ve sanal alanlar
    atlanır; AdaNo başka bir adada kullanılıyorsa boş kalır."""
    from qgis.core import QgsVectorLayerUtils
    alt = getattr(hedef, "layer", hedef)
    alanlar = alt.fields()

    def ad(s):
        return str(s).lower().replace("_", "")
    kaynak = {ad(k): v for k, v in nitelik.items()}
    dolu = {str(n) for n in dolu_ada_nolari}
    degerler = {}
    for i in range(alanlar.count()):
        a = alanlar.at(i).name()
        if a.lower() == "fid" or _ifade_mi(alanlar, i) or ad(a) not in kaynak:
            continue
        v = kaynak[ad(a)]
        if ad(a) == "adano" and v is not None and str(v) in dolu:
            continue
        if v is not None:
            try:  # alan tipine çevrilemeyen değer (ör. tamsayı ada_no'ya "R-5") yazılmaz
                v = alanlar.at(i).convertCompatible(v)
            except (ValueError, TypeError):
                continue
        degerler[i] = v
    return QgsVectorLayerUtils.createFeature(alt, geometri, degerler)

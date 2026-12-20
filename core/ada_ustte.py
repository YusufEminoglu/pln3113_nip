# -*- coding: utf-8 -*-
"""Yeni ada üstte: yapıştırılan ya da QGIS'in çizim araçlarıyla eklenen ada, altında kalan adaları keser.

Başka bir katmandan kopyalanıp plana yapıştırılan (ya da QGIS'in poligon ekleme aracıyla çizilen) ada
olduğu gibi kalır; örtüştüğü mevcut adalardan ortak alan çıkarılır. Böylece ada-ada çakışması doğmaz.

- Yalnız adalar kesilir (birleşik şemada ada türleri ve fonksiyonsuz nesneler; resmî şemada fonksiyon
  tabloları ve ara katman). Yol platformu, plan sınırı ve diğer alanlar kesilmez.
- Kesilen ada birden çok parçaya ayrılırsa en büyük parça adanın kendisinde kalır, diğerleri aynı
  niteliklerle ayrı ada olur; 50 m²'den küçük kırıntı ada olmaz (yol motorundaki kural).
- Yeni adanın tamamen (ya da kırıntı dışında) örttüğü ada silinmez: dokunulmaz ve uyarılır.
- Aynı anda eklenen adalar birbirini kesmez.
- Kesim kendi geri alma adımıdır: bir Ctrl+Z kesimi, ikincisi yapıştırmayı geri alır.
- Fonksiyonu boş yapıştırılan nesne (birleşik şema) henüz ada da statü de değildir: hemen kesmez. Fonksiyonu
  verilince ada ise o anda keser; statü (sit alanı, koruma kuşağı ...) ise hiçbir adaya dokunmaz. Beklerken
  başka bir yeni ada onu da kesmez.

Ayar Plan Çiz > 2. Çizim yardımcıları'ndaki düğmeyle açılıp kapanır (varsayılan açık).
"""
from __future__ import annotations

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsProject

AYAR = "pln3113_nip/yeni_ada_ustte"
KOMUT = "Yeni ada üstte: alttaki ada kesildi"
EN_AZ_ORTAK = 0.01  # m²: bundan küçük örtüşme sayısal gürültüdür


def acik_mi() -> bool:
    from qgis.core import QgsSettings
    return QgsSettings().value(AYAR, True, type=bool)


def ayarla(acik: bool) -> None:
    from qgis.core import QgsSettings
    QgsSettings().setValue(AYAR, bool(acik))


def _ada_mi(katman, f) -> bool:
    from .plan_araclari import _ada_mi as ada_mi
    return ada_mi(katman, f)


def _okunacak(katman) -> list:
    return [i for i in (katman.fields().indexOf(a) for a in ("mpyy_tur", "fonksiyon")) if i >= 0]


def siniflanmamis_mi(katman, f) -> bool:
    """Birleşik şemada fonksiyonu ve MPYY türü boş nesne: ada mı statü mü henüz belli değil.
    Resmî şemada ada tabloları yalnız ada taşır (statülerin kendi tabloları vardır): hep False."""
    alanlar = katman.fields()
    if alanlar.indexOf("mpyy_tur") < 0 or alanlar.indexOf("fonksiyon") < 0:
        return False

    def bos(v):
        return v is None or (hasattr(v, "isNull") and v.isNull()) or not str(v).strip()
    return bos(f.attribute("fonksiyon")) and bos(f.attribute("mpyy_tur"))


def ayir(katman, fidler) -> tuple[list, list]:
    """Eklenen nesneleri ikiye ayırır: (şimdi kesecek fid'ler, fonksiyonu beklenecek fid'ler).
    İkisine de girmeyenler (statü, yol platformu, silinmiş nesne) kesmez."""
    istek = QgsFeatureRequest().setFilterFids(list(fidler)).setSubsetOfAttributes(_okunacak(katman))
    hazir, bekleyen = [], []
    for f in katman.getFeatures(istek):
        if not f.hasGeometry() or f.geometry().isEmpty():
            continue
        if siniflanmamis_mi(katman, f):
            bekleyen.append(f.id())
        elif _ada_mi(katman, f):
            hazir.append(f.id())
    return hazir, bekleyen


def yeni_adalar(katman, fidler) -> list:
    """Eklenen nesnelerden ada olanların geometrileri: [(fid, geometri)]."""
    istek = QgsFeatureRequest().setFilterFids(list(fidler)).setSubsetOfAttributes(_okunacak(katman))
    out = []
    for f in katman.getFeatures(istek):
        if f.hasGeometry() and not f.geometry().isEmpty() and f.geometry().area() > EN_AZ_ORTAK and _ada_mi(katman, f) \
                and not siniflanmamis_mi(katman, f):
            out.append((f.id(), QgsGeometry(f.geometry())))
    return out


def alttaki_adalari_kes(yeniler: dict, project=None, dokunma=()) -> dict:
    """``yeniler``: {katman: [fid, ...]} (yeni eklenen adalar). Örtüştükleri mevcut adalardan ortak alanı çıkarır.
    ``dokunma``: kesilmeyecek (katman kimliği, fid) çiftleri (fonksiyonu beklenen yapıştırılmış nesneler).

    Dönüş: {"kesilen": ada sayısı, "alan_m2": çıkarılan alan, "yeni_parca": ayrı ada olan parça sayısı,
    "ortulen": [(katman adı, fid)] tamamen örtüldüğü için dokunulmayan adalar}."""
    from qgis.core import QgsCoordinateTransform

    from .mpyy_road import _alt, _kirintisiz, _parcalara_yaz, _polygonal, hassas_fark, hassas_kesisim, komut_ac
    from .plan_araclari import ada_katmanlari
    project = project or QgsProject.instance()
    sonuc = {"kesilen": 0, "alan_m2": 0.0, "yeni_parca": 0, "ortulen": []}
    haric = {(k.id(), fid) for k, fidler in yeniler.items() for fid in fidler} | set(dokunma)
    yeni_geom = []  # (KRS, geometri)
    for katman, fidler in yeniler.items():
        for _fid, g in yeni_adalar(katman, fidler):
            yeni_geom.append((katman.crs(), g))
    if not yeni_geom:
        return sonuc
    for hedef in ada_katmanlari(project):
        alt = _alt(hedef)
        geomlar = []
        for krs, g in yeni_geom:
            g = QgsGeometry(g)
            if krs != alt.crs():
                g.transform(QgsCoordinateTransform(krs, alt.crs(), project))
            geomlar.append(g)
        isler = []  # (fid, kalan geometri ya da None, ortak alan)
        gorulen = set()
        for g in geomlar:
            istek = QgsFeatureRequest().setFilterRect(g.boundingBox()).setSubsetOfAttributes(_okunacak(alt))
            for f in alt.getFeatures(istek):
                if f.id() in gorulen or (alt.id(), f.id()) in haric or not f.hasGeometry() or not _ada_mi(alt, f):
                    continue
                eski = f.geometry()
                degen = [y for y in geomlar if y.intersects(eski)]
                if not degen:
                    continue
                ust = degen[0] if len(degen) == 1 else QgsGeometry.unaryUnion(degen)
                ortak = hassas_kesisim(eski, ust).area()
                if ortak < EN_AZ_ORTAK:
                    continue
                gorulen.add(f.id())
                isler.append((f.id(), _kirintisiz(_polygonal(hassas_fark(eski, ust))), ortak))
        if not isler:
            continue
        kesilecek = [(fid, kalan, ortak) for fid, kalan, ortak in isler if kalan is not None]
        sonuc["ortulen"] += [(alt.name(), fid) for fid, kalan, _o in isler if kalan is None]
        if not kesilecek:
            continue
        # Kesilen katman düzenlemede değilse açılır ve açık bırakılır: kesim Ctrl+Z ile geri alınabilir.
        if not alt.isEditable() and not alt.startEditing():
            raise ValueError(f"{alt.name()} düzenlemeye açılamadı.")
        komut_ac(alt, KOMUT)
        try:
            for fid, kalan, ortak in kesilecek:
                sonuc["yeni_parca"] += _parcalara_yaz(alt, fid, kalan.asGeometryCollection())
                sonuc["kesilen"] += 1
                sonuc["alan_m2"] += ortak
        except Exception:
            alt.destroyEditCommand()
            raise
        alt.endEditCommand()
        alt.triggerRepaint()
    sonuc["alan_m2"] = round(sonuc["alan_m2"], 2)
    return sonuc


def bekleme_metni(sayi: int) -> str:
    """Fonksiyonu boş yapıştırılan nesneler için ileti."""
    return (f"{sayi} nesne fonksiyonsuz yapıştırıldı; alttaki adalar kesilmedi. Fonksiyon olarak bir ada "
            "kullanımı verirseniz altındaki adalar o zaman kesilir; statü (sit alanı, koruma kuşağı ...) "
            "verirseniz adalara dokunulmaz.")


def sonuc_metni(sonuc: dict) -> tuple[str, str]:
    """İleti çubuğu için (düzey, metin); düzey "bilgi" ya da "uyari". Bir şey olmadıysa metin boş."""
    parcalar = []
    if sonuc.get("kesilen"):
        m = f"{sonuc['kesilen']} adadan {sonuc['alan_m2']:,.0f} m² kesildi".replace(",", ".")
        if sonuc.get("yeni_parca"):
            m += f", {sonuc['yeni_parca']} parça ayrı ada oldu"
        parcalar.append(m + ". Ctrl+Z kesimi geri alır.")
    if sonuc.get("ortulen"):
        parcalar.append(f"{len(sonuc['ortulen'])} ada yeni adanın altında tamamen kaldı; silinmedi, dokunulmadı. "
                        "Çakışmayı elle giderin (adayı silin ya da yeni adayı küçültün).")
    return ("uyari" if sonuc.get("ortulen") else "bilgi"), " ".join(parcalar)

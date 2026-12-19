# -*- coding: utf-8 -*-
"""Yoğunluk araçları: karma adalara komşu konutun kademesini atama, adalara YogunlukDeger ve konut payı yazma.

Hepsi istek üzerine çalışır (canlı hesap yoktur) ve geri alınabilir tek düzenleme adımıdır. Okumalar yalnız kayıtlı
sütunlarla yapılır (Kontrol gibi ifade alanları hesaplanmaz).

Karma alanın yoğunluğu (karar K6b): YogunlukDeger, yoksa KarmaKademe. ``karma_kademesi_ata`` KarmaKademe'yi her
karma adaya en yakın konut adalarının en sık kademesinden verir; öğrenci sonradan elle değiştirebilir.
"""
from __future__ import annotations

from qgis.core import QgsCoordinateTransform, QgsFeature, QgsFeatureRequest, QgsGeometry, QgsProject, QgsSpatialIndex

from . import plan_araclari as pa
from .mpyy_road import _alt, geri_alma_etiketi
from .plan_bilancosu import (
    KARMA_KADEME_ALANI,
    KARMA_PAY_ALANI,
    KONUT_TURLERI,
    ada_etiketi,
    ada_listesi,
    kademe_adi,
    kademe_araligi,
    kademe_gecerli,
    kademe_slider_araligi,
)

VARSAYILAN_KOMSU_SAYISI = 5
VARSAYILAN_YARICAP_M = 500.0


def _okunan(katman) -> list:
    """Kayıtlı (ifade olmayan) sütunların sırası: Kontrol sanal alanı hesaplanmasın."""
    from .nip_checks import _is_expression_origin
    alanlar = katman.fields()
    return [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]


def _tur(katman, f):
    from .nip_workspace import MPYY_TYPE_PROPERTY
    alanlar = katman.fields()
    i = alanlar.indexOf("mpyy_tur")
    tur = f.attribute(i) if i >= 0 else katman.customProperty(MPYY_TYPE_PROPERTY)
    return None if pa._bos(tur) else str(tur)


def ada_sinifi(katman, f, onbellek=None):
    """Adanın nüfus sınıfı: "konut" (gelişme ya da mevcut konut), "karma" (ticaret-konut ...) ya da None.
    Plan bilançosu ve NİP & DOP ile aynı ölçüt (tür ve fonksiyon adı). ``f`` konut kodu ve fonksiyon
    sütunlarını taşımalıdır."""
    from .kullanim_sinifi import karma_mi
    tur = _tur(katman, f)
    if tur in KONUT_TURLERI:
        return "konut"
    fonksiyon = pa.ada_fonksiyonu(katman, f)
    if not fonksiyon:
        return None
    onbellek = onbellek if onbellek is not None else {}
    if (fonksiyon, tur) not in onbellek:
        onbellek[(fonksiyon, tur)] = karma_mi(fonksiyon, tur)
    return "karma" if onbellek[(fonksiyon, tur)] else None


def _yaz(alt, ad, degerler: dict, etiket: str) -> int:
    """{fid: değer} -> ``ad`` alanına tek geri alma adımıyla (alan yoksa eklenir). Dönüş: yazılan nesne sayısı."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .nip_workspace import karma_alanlari_tamamla
    if ad in (KARMA_KADEME_ALANI, KARMA_PAY_ALANI):
        karma_alanlari_tamamla(alt)
    i = alt.fields().indexOf(ad)
    if i < 0 or not degerler:
        return 0

    def islem():
        for fid, v in degerler.items():
            alt.changeAttributeValue(fid, i, v)
    _duzenle(alt, etiket, islem)
    alt.triggerRepaint()
    return len(degerler)


def karma_kademesi_ata(project=None, k: int = VARSAYILAN_KOMSU_SAYISI, yaricap_m: float = VARSAYILAN_YARICAP_M,
                       uzerine_yaz: bool = False) -> dict:
    """Her karma adaya (ticaret-konut ...) çevresindeki en yakın ``k`` konut adasından (en çok ``yaricap_m`` uzakta)
    en sık yoğunluk kademesini KarmaKademe olarak yazar. Eşitlikte komşuların toplam alanı büyük olan, o da
    eşitse yoğunluğu yüksek olan kademe seçilir. KarmaKademe'si dolu karma adalara ``uzerine_yaz`` olmadıkça
    dokunulmaz. Katman başına tek geri alma adımı.

    Dönüş: {"atanan", "karma", "dolu" (dokunulmayan), "komsusuz" [ada adı], "dagilim" {kod: adet}, "yazilamayan"}."""
    project = project or QgsProject.instance()
    katmanlar = pa.ada_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    hedef_krs = katmanlar[0].crs()
    konutlar = []  # (geometri, kod, alan m²) ortak KRS'de
    karmalar = []  # (alt katman, fid, geometri, ada adı, dolu mu)
    onbellek = {}
    for katman in katmanlar:
        alt = _alt(katman)
        don = QgsCoordinateTransform(katman.crs(), hedef_krs, project) if katman.crs() != hedef_krs else None
        alanlar = katman.fields()
        istek = QgsFeatureRequest().setSubsetOfAttributes(_okunan(katman))
        i_kk = alanlar.indexOf(KARMA_KADEME_ALANI)
        for f in katman.getFeatures(istek):
            if not f.hasGeometry() or not pa._ada_mi(katman, f):
                continue
            sinif = ada_sinifi(katman, f, onbellek)
            if sinif is None:
                continue
            g = QgsGeometry(f.geometry())
            if don is not None:
                g.transform(don)
            if sinif == "konut":
                i_kod = alanlar.indexOf(KONUT_TURLERI[_tur(katman, f)])
                kod = f.attribute(i_kod) if i_kod >= 0 else None
                if kademe_gecerli(kod):
                    konutlar.append((g, str(kod), g.area()))
            else:
                dolu = i_kk >= 0 and not pa._bos(f.attribute(i_kk))
                karmalar.append((alt, f.id(), g, ada_etiketi(f), dolu))
    sonuc = {"atanan": 0, "karma": len(karmalar), "dolu": 0, "komsusuz": [], "dagilim": {}, "yazilamayan": 0}
    indeks = QgsSpatialIndex()
    for n, (g, _kod, _a) in enumerate(konutlar):
        nesne = QgsFeature(n)
        nesne.setGeometry(g)
        indeks.addFeature(nesne)
    yazilacak = {}  # alt katman kimliği -> (alt katman, {fid: kod})
    for alt, fid, g, ada, dolu in karmalar:
        if dolu and not uzerine_yaz:
            sonuc["dolu"] += 1
            continue
        kutu = g.boundingBox()
        kutu.grow(yaricap_m)
        aday = []
        for n in indeks.intersects(kutu):
            uzaklik = g.distance(konutlar[n][0])
            if uzaklik <= yaricap_m:
                aday.append((uzaklik, n))
        aday.sort()
        komsular = [konutlar[n] for _u, n in aday[:max(1, int(k))]]
        if not komsular:
            sonuc["komsusuz"].append(ada)
            continue
        adet, alan = {}, {}
        for _g, kod, a in komsular:
            adet[kod] = adet.get(kod, 0) + 1
            alan[kod] = alan.get(kod, 0.0) + a
        en_iyi = max(adet, key=lambda kod: (adet[kod], alan[kod], kademe_slider_araligi(kod)[0]))
        yazilacak.setdefault(alt.id(), (alt, {}))[1][fid] = en_iyi
        sonuc["dagilim"][en_iyi] = sonuc["dagilim"].get(en_iyi, 0) + 1
    for alt, degerler in yazilacak.values():
        yazilan = _yaz(alt, KARMA_KADEME_ALANI, degerler, "Karma adalara yoğunluk ata")
        sonuc["atanan"] += yazilan
        sonuc["yazilamayan"] += len(degerler) - yazilan
    return sonuc


def ata_metni(sonuc: dict, yaricap_m: float = VARSAYILAN_YARICAP_M) -> str:
    """``karma_kademesi_ata`` sonucunun kısa özeti (mesaj çubuğu)."""
    if not sonuc["karma"]:
        return "Planda karma ada (ticaret-konut ...) yok."
    parcalar = [f"{sonuc['atanan']} karma adaya komşu konut kademesi atandı"]
    if sonuc["dolu"]:
        parcalar.append(f"{sonuc['dolu']} adanın kademesi dolu olduğu için korundu")
    if sonuc["komsusuz"]:
        parcalar.append(f"{int(yaricap_m)} m içinde konut adası olmayanlar: {ada_listesi(sonuc['komsusuz'])}")
    if sonuc["yazilamayan"]:
        parcalar.append(f"{sonuc['yazilamayan']} adaya yazılamadı (salt okunur katman)")
    return "; ".join(parcalar) + "."


def kademe_uyarisi(katman, f, sinif, deger, kod=None):
    """Adaya yazılacak ``deger`` (kişi/ha) adanın kademe aralığının dışındaysa uyarı metni, değilse None.

    Konut adasında kademe konut kodu alanından, karma adada KarmaKademe'den okunur; kod boşsa ya da
    kademe bilinmiyorsa kısıt yoktur. ``f`` kod sütunlarını taşımalıdır. ``kod``: verilirse alan yerine
    o kademe denetlenir (palet karma adaya kademeyi de yazarken seçilen kademe)."""
    from .plan_bilancosu import YOGUNLUK_KADEMELERI
    if deger is None:
        return None
    if kod is None:
        alanlar = katman.fields()
        if sinif == "karma":
            i = alanlar.indexOf(KARMA_KADEME_ALANI)
        else:
            i = alanlar.indexOf(KONUT_TURLERI.get(_tur(katman, f), ""))
        kod = f.attribute(i) if i >= 0 else None
    if pa._bos(kod) or str(kod) not in YOGUNLUK_KADEMELERI:
        return None
    alt, ust = YOGUNLUK_KADEMELERI[str(kod)]
    d = float(deger)
    if (alt is None or d >= alt) and (ust is None or d <= ust):
        return None
    aralik = kademe_araligi(kod).replace("-", "–")
    return (f"{ada_etiketi(f).capitalize()} {kademe_adi(kod).lower()} kademede ({aralik}); {d:g} bu aralığın "
            "dışında. Kademeyi değiştirmek için paletten kademeyi seçip adaya tıklayın ya da kaydırıcıyı "
            "adanın kademesine getirin.")


def yogunluk_yaz(hedefler, deger=None, konut_payi=None) -> int:
    """Adalara YogunlukDeger ve (karma adalara) KonutPayi yazar; katman başına tek geri alma adımı.
    ``hedefler``: [(katman, fid)] ya da [(katman, fid, "konut" | "karma")]; KonutPayi yalnız karma adaya yazılır.
    ``deger`` ya da ``konut_payi`` None ise o alan değişmez. Dönüş: değeri yazılan ada sayısı."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .nip_workspace import karma_alanlari_tamamla
    gruplar = {}
    for h in hedefler:
        katman, fid = h[0], h[1]
        sinif = h[2] if len(h) > 2 else None
        gruplar.setdefault(_alt(katman).id(), (_alt(katman), []))[1].append((fid, sinif))
    toplam = 0
    with geri_alma_etiketi():
        for alt, liste in gruplar.values():
            if konut_payi is not None:
                karma_alanlari_tamamla(alt)
            i_d, i_p = alt.fields().indexOf("YogunlukDeger"), alt.fields().indexOf(KARMA_PAY_ALANI)
            if (deger is None or i_d < 0) and (konut_payi is None or i_p < 0):
                continue

            def islem(alt=alt, liste=liste, i_d=i_d, i_p=i_p):
                for fid, sinif in liste:
                    if deger is not None and i_d >= 0:
                        alt.changeAttributeValue(fid, i_d, float(deger))
                    if konut_payi is not None and i_p >= 0 and sinif == "karma":
                        alt.changeAttributeValue(fid, i_p, float(konut_payi))
            _duzenle(alt, "Yoğunluk yaz", islem)
            alt.triggerRepaint()
            toplam += len(liste)
    return toplam


def oneriyi_uygula(yogunluk: dict, project=None) -> int:
    """``hedef_yogunluk_onerisi`` sonucundaki {anahtar: kişi/ha} değerlerini adaların YogunlukDeger alanına yazar
    (anahtar = (katman kimliği, fid), plan bilançosunun ada anahtarı). Dönüş: yazılan ada sayısı."""
    project = project or QgsProject.instance()
    hedefler = []
    for (katman_kimligi, fid), d in yogunluk.items():
        katman = project.mapLayer(katman_kimligi)
        if katman is not None:
            hedefler.append((katman, fid, d))
    toplam = 0
    with geri_alma_etiketi():
        gruplar = {}
        for katman, fid, d in hedefler:
            gruplar.setdefault(katman.id(), (katman, {}))[1][fid] = float(d)
        for katman, degerler in gruplar.values():
            toplam += _yaz(katman, "YogunlukDeger", degerler, "Yoğunluğu öneriyle ata")
    return toplam


# ---------------------------------------------------------------------------
# Açık uçlu kademeler: seyrek (50 kişi/ha altı) ve çok yüksek (gelişmede 401, mevcutta 601 kişi/ha üstü)
# ---------------------------------------------------------------------------
def acik_uclu_mu(kod) -> bool:
    """Ek-1e aralığının bir ucu açık kademe mi (seyrek ya da çok yüksek; gelişme ve mevcut konut)."""
    from .plan_bilancosu import YOGUNLUK_KADEMELERI
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (0.0, 0.0))
    return (alt is None) != (ust is None)


def acik_uclu_giris_araligi(kod) -> tuple:
    """Açık uçlu kademenin değer girişi aralığı (kişi/ha): seyrekte 1-50, çok yüksekte alt sınır - 5.000."""
    from .plan_bilancosu import YOGUNLUK_KADEMELERI
    alt, ust = YOGUNLUK_KADEMELERI[str(kod)]
    return (1.0, float(ust)) if alt is None else (float(alt), 5000.0)


ACIK_UCLU_GRUPLARI = {"GelismeKonut": "Gelişme konut", "MevcutKonut": "Mevcut konut", "karma": "Karma alan"}


def acik_uclu_grup_adi(anahtar) -> str:
    """("GelismeKonut", "Seyrek50HAAltinda") -> "Gelişme konut, seyrek (50 kişi/ha altı)"."""
    from .plan_bilancosu import kademe_araligi
    grup, kod = anahtar
    return f"{ACIK_UCLU_GRUPLARI.get(grup, grup)}, {kademe_adi(kod).lower()} ({kademe_araligi(kod)})"


def acik_uclu_bos_adalar(project=None) -> dict:
    """YogunlukDeger'i boş (ya da 0, eksi, sayı değil) açık uçlu kademeli konut ve karma adalar:
    {(grup, kademe kodu): [(katman, fid)]}; grup "GelismeKonut", "MevcutKonut" ya da "karma" (gelişme ve mevcut
    seyrek aynı kodu taşır, ayrı değer alır). Okuma plan denetimininkiyle aynıdır (iki şema)."""
    from .plan_bilancosu import _sayi_mi
    from .plan_denetimi import plan_verisi
    veri = plan_verisi(project or QgsProject.instance())
    turler = {(k.id(), fid): tur for k, fid, _g, tur, _no, _kv in veri.adalar}
    out = {}
    for k, fid, _g, _no, sinif, kod, deger, _pay in veri.yogunluk:
        if not kod or not acik_uclu_mu(kod):
            continue
        d, _bozuk = _sayi_mi(deger)
        if d is not None and d > 0:
            continue
        grup = "karma" if sinif == "karma" else turler.get((k.id(), fid))
        if grup not in ACIK_UCLU_GRUPLARI:
            continue
        out.setdefault((grup, str(kod)), []).append((k, fid))
    return out


def acik_uclu_yaz(adalar: dict, degerler: dict) -> int:
    """``acik_uclu_bos_adalar`` sonucundaki adalara grup başına bir YogunlukDeger yazar (``degerler``:
    {(grup, kod): kişi/ha}; 0 ya da eksik anahtar atlanır). Değer kademenin aralığında olmalı. Tek geri alma
    adımı. Dönüş: yazılan ada sayısı."""
    for anahtar, d in degerler.items():
        if not d or anahtar not in adalar:
            continue
        en_az, en_cok = acik_uclu_giris_araligi(anahtar[1])
        if not en_az <= float(d) <= en_cok:
            raise ValueError(f"{acik_uclu_grup_adi(anahtar)}: {float(d):g} kişi/ha aralık dışı.")
    toplam = 0
    with geri_alma_etiketi():
        gruplar = {}
        for anahtar, d in degerler.items():
            if not d:
                continue
            for katman, fid in adalar.get(anahtar, []):
                gruplar.setdefault(_alt(katman).id(), (_alt(katman), {}))[1][fid] = float(d)
        for katman, yazilacak in gruplar.values():
            toplam += _yaz(katman, "YogunlukDeger", yazilacak, "Açık uçlu kademelere yoğunluk gir")
    return toplam

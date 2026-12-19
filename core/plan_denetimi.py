# -*- coding: utf-8 -*-
"""Plan denetimi: yol ağı ve ada denetimleri (e-Plan ön denetiminin parçası, ayrıca tek başına çağrılır).

Denetimler (tür, seviye):
- yakalanmamış yol ucu (uyarı): bir aksın serbest ucu başka bir aksa 0,1-5 m kala duruyor ya da onu
  5 m'den az geçiyor (yol ağı düğümde bölündüğü için geçen uç kısa, sarkan bir parça olarak görünür);
- örtüşen aks (hata): iki aks üst üste ya da bir bölümü (> 1 m) ortak;
- cephesiz ada (uyarı): hiçbir yol platformuna (DigerYolNesneleri) ya da ada kenarına (AdaKenari) değmeyen
  kullanım adası. Açık yeşil, orman, tarım, su yüzeyi, mera, doğal karakter, korunacak tarım alanı, kumsal ve
  kıyı alanları cephesiz olabilir;
- ince ada (uyarı): alanı 200 m²'den küçük ya da en geniş yerindeki genişliği (iç teğet daire çapı) 6 m'den
  az, yani her yerinde 6 m'den ince ada;
- kullanım - yol kademesi: kentsel çalışma alanı (sanayi, depolama, ticaret ...) yalnız ikinci derece yola cephe
  veriyorsa not; eğitim tesisi otoyola cephe veriyorsa uyarı, birinci derece yola cephe veriyorsa not; konut
  (gelişme, mevcut) otoyola doğrudan cephe veriyorsa uyarı;
- fonksiyonsuz ada (uyarı), numarasız ada (not);
- yoğunluk değeri (uyarı, not): öznitelik tablosuna elle yazılan yoğunluk değerleri. Konut adasında YogunlukDeger
  kademesinin Ek-1e aralığı dışında, sıfır, eksi ya da sayı değil; kademesi ve değeri boş (uyarı); açık uçlu
  kademede (seyrek, çok yüksek; gelişme ve mevcut) değeri boş (uyarı, toplu); öbür kademelerde değeri boş
  (not, nüfus kademe aralığından). Karma adada KarmaKademe ile YogunlukDeger uyuşmuyor, KarmaKademe geçersiz,
  ikisi de boş; KonutPayi yüzde olarak (0, 100] dışında (uyarı) ya da 0-1 arasında, oran gibi (not). Ölçüt
  plan bilançosuyla aynıdır (plan_bilancosu.yogunluk_sorunlari). Yoğunluk şeridi bu değerleri yazarken zaten
  kademeyle sınar; bu denetim elle girilenleri bulur;
- lejant uyumu (uyarı, not): plan katmanlarının çizim stili resmî MPYY gösterimleriyle (Ek-1) aynı mı
  (core/lejant_denetimi.py). Dosyadan okunan denetimde (gpkg_modu) yapılmaz: stil projededir.

Kavşak adaları (KavsakTuru dolu) cephesiz, ince ve numarasız sayılmaz (numaralandırma da onları atlar).
Statüler (plan sınırı, koruma, müdahale sınırı ...) ada değildir, denetime girmez.

NİP topoloji denetimiyle (algorithms/alg_nip_denetim.py) çift bulgu üretilmez: ``topoloji_ile`` True iken
(e-Plan ön denetimi topoloji denetimini de çalıştırdıysa) bütün parçaları "çok küçük parça" eşiğinden
(MIN_PART_AREA) küçük ada ince ada sayılmaz, "çok kısa çizgi" eşiğinden (MIN_LINE_LENGTH) kısa aksın sarkan ucu
yakalanmamış uç sayılmaz: ikisini topoloji denetimi zaten bildirir. Akslar arazi kullanımı mozaiğinde
olmadığından topoloji denetiminin çakışma denetimine girmez; örtüşen aks yalnız burada bulunur.

Eşikler QgsSettings'ten okunur: ``pln3113_nip/denetim/<ad>`` (ad ve varsayılan: VARSAYILANLAR).

Bulgu: {"seviye", "tur", "katman", "fid", "aciklama", "fidler", "geometri", "krs", "katman_id", "kaynak"};
geometri katmanın KRS'sindedir (krs). e-Plan ön denetiminin bulgu yapısıyla aynıdır.
"""
from __future__ import annotations

from qgis.core import (
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSettings,
    QgsSpatialIndex,
    QgsWkbTypes,
)

HATA = "hata"
UYARI = "uyari"
NOT = "not"
SEVIYE_SIRASI = {HATA: 0, UYARI: 1, NOT: 2}

AYAR_KOKU = "pln3113_nip/denetim/"
VARSAYILANLAR = {
    "yakalama_min": 0.1,       # m: aksa bundan yakın uç bağlı sayılır
    "yakalama_max": 5.0,       # m: aksa bundan yakın ama bağlı olmayan uç yakalanmamış
    "tasma_max": 5.0,          # m: aksı bundan az geçen uç yakalanmamış (taşan uç)
    "ortak_aks_min": 1.0,      # m: iki aksın ortak bölümü bundan uzunsa örtüşme
    "ince_alan": 200.0,        # m²: bundan küçük ada ince
    "ince_genislik": 6.0,      # m: en geniş yeri bundan dar ada ince
    "cephe_payi": 0.5,         # m: ada platforma ya da ada kenarına bu kadar yakınsa cephesi var
    "cephe_min_uzunluk": 5.0,  # m: aks ada önünde en az bu kadar uzunlukta geçiyorsa adaya cephe verir
    "toplu_esik": 25,          # bir katmanda bundan çok fonksiyonsuz/numarasız ada tek bulguda toplanır
    "lejant_tolerans": 8,      # renk kanalı başına (0-255) lejant uyumunda sayılmayan fark
}

TUR_YAKALANMAMIS = "yakalanmamış yol ucu"
TUR_ORTUSEN = "örtüşen aks"
TUR_CEPHESIZ = "cephesiz ada"
TUR_INCE = "ince ada"
TUR_KULLANIM_YOL = "kullanım - yol kademesi"
TUR_FONKSIYONSUZ = "fonksiyonsuz ada"
TUR_NUMARASIZ = "numarasız ada"
TUR_YOGUNLUK = "yoğunluk değeri"
TUR_LEJANT = "lejant uyumu"
TURLER = (TUR_YAKALANMAMIS, TUR_ORTUSEN, TUR_CEPHESIZ, TUR_INCE, TUR_KULLANIM_YOL, TUR_FONKSIYONSUZ, TUR_NUMARASIZ,
          TUR_YOGUNLUK, TUR_LEJANT)

# Kendi yolu olmadan bir adanın içinde ya da kırsalda durabilen kullanımlar (cephesiz olabilir)
CEPHESIZ_OLABILIR = frozenset((
    "AcikYesilAlan", "Orman", "Tarim", "SuYuzeyi", "Mera", "DogalKarakter",
    "AraziKullanimiDevamEttirilerekKorunacakAlanlar", "KumsalPlaj", "KiyiKorumaYapilari", "KiyiYapilari", "YapayAda",
))

OTOYOL, BIRINCI, IKINCI = "ErismeKontrolluKarayoluOtoyol", "1DereceYol", "2DereceYol"
KONUT = ("GelismeKonut", "MevcutKonut")
VARSAYILAN_YOL_GENISLIGI = 10.0  # m: YolGenisligi boşsa

KAVSAK_ALANI = "KavsakTuru"
ADA_NO = "AdaNo"
YOL_TIP = "YolTip"
YOL_GENISLIGI = "YolGenisligi"


def esikler() -> dict:
    """Eşikler: QgsSettings ``pln3113_nip/denetim/<ad>``; okunamayan ya da negatif değer varsayılana döner."""
    ayar = QgsSettings()
    out = {}
    for ad, varsayilan in VARSAYILANLAR.items():
        try:
            v = float(ayar.value(AYAR_KOKU + ad, varsayilan))
        except (TypeError, ValueError):
            v = float(varsayilan)
        out[ad] = v if v >= 0 else float(varsayilan)
    out["toplu_esik"] = int(out["toplu_esik"])
    return out


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _deger(f, i):
    if i < 0:
        return None
    v = f.attribute(i)
    return None if _bos(v) else v


def _sayi(v, varsayilan=None):
    try:
        return float(v) if not _bos(v) else varsayilan
    except (TypeError, ValueError):
        return varsayilan


# ---------------------------------------------------------------------------
# Bulgu
# ---------------------------------------------------------------------------
class Bulgu(dict):
    """Bulgu sözlüğü. Metne çevrilince (str, repr) yalnız okunur alanları gösterir: geometri, KRS, katman
    kimliği ve veri kaynağı (dosya yolu) rapora ve günlüğe karışmaz."""
    GORUNEN = ("seviye", "tur", "katman", "fid", "aciklama", "fidler")

    def __repr__(self):
        return repr({k: self[k] for k in self.GORUNEN if k in self})

    __str__ = __repr__


def bulgu(seviye, tur, katman, fidler, aciklama, geometri=None, krs=None) -> Bulgu:
    """e-Plan ön denetimiyle aynı yapıda bulgu. ``katman``: katman nesnesi ya da ad; ``fidler``: nesne no listesi."""
    fidler = [int(f) for f in (fidler or []) if f is not None]
    alt = getattr(katman, "layer", katman)  # TurluKatman
    ad = alt.name() if hasattr(alt, "name") else (katman or "")
    if krs is None and hasattr(alt, "crs"):
        krs = alt.crs()
    return Bulgu({
        "seviye": seviye, "tur": tur, "katman": ad, "fid": fidler[0] if fidler else None, "aciklama": aciklama,
        "fidler": fidler, "geometri": QgsGeometry(geometri) if geometri is not None and not geometri.isEmpty() else None,
        "krs": krs, "katman_id": alt.id() if hasattr(alt, "id") else None,
        "kaynak": alt.source() if hasattr(alt, "source") else None,
    })


# ---------------------------------------------------------------------------
# Saf geometri denetimleri
# ---------------------------------------------------------------------------
def cizgi_parcalari(geom) -> list:
    """Çizginin parçaları (QgsPointXY listeleri)."""
    if geom is None or geom.isEmpty():
        return []
    if geom.isMultipart():
        return [list(p) for p in geom.asMultiPolyline() if len(p) >= 2]
    p = geom.asPolyline()
    return [list(p)] if len(p) >= 2 else []


def _noktalar(geom) -> list:
    """Kesişim geometrisindeki noktalar."""
    if geom is None or geom.isEmpty():
        return []
    if geom.type() != QgsWkbTypes.GeometryType.PointGeometry:
        return []
    return [QgsPointXY(p) for p in (geom.asMultiPoint() if geom.isMultipart() else [geom.asPoint()])]


def _cizgi_uzunlugu(geom) -> float:
    if geom is None or geom.isEmpty():
        return 0.0
    if geom.type() == QgsWkbTypes.GeometryType.LineGeometry:
        return geom.length()
    return sum(p.length() for p in geom.asGeometryCollection()
               if p.type() == QgsWkbTypes.GeometryType.LineGeometry)


def _dizin(ogeler) -> QgsSpatialIndex:
    """[(anahtar, geometri)] için uzamsal dizin; dizindeki kimlik listedeki sıradır."""
    from qgis.core import QgsFeature
    dizin = QgsSpatialIndex()
    for i, (_a, g) in enumerate(ogeler):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    return dizin


def yakalanmamis_uclar(akslar, esik: dict | None = None, kisa_haric: float = 0.0) -> list:
    """Akslardaki yakalanmamış uçlar.

    akslar: [(anahtar, çizgi geometrisi)]. Dönüş: [(anahtar, tip, ölçü, uç noktası)]; tip "geçiyor" (uç bir
    aksı ``ölçü`` m geçiyor) ya da "kısa" (uç bir aksa ``ölçü`` m kala duruyor). ``kisa_haric``: bundan kısa
    aksın taşan ucu bildirilmez (topoloji denetimi "çok kısa çizgi" olarak bildirir)."""
    e = dict(VARSAYILANLAR, **(esik or {}))
    tol, gap_max, over_max = e["yakalama_min"], e["yakalama_max"], e["tasma_max"]
    dizin = _dizin(akslar)
    out = []
    for i, (anahtar, g) in enumerate(akslar):
        uzunluk = g.length()
        for parca in cizgi_parcalari(g):
            pg_parca = QgsGeometry.fromPolylineXY(parca)
            toplam = pg_parca.length()
            for bas, uc in ((True, parca[0]), (False, parca[-1])):
                pg = QgsGeometry.fromPointXY(uc)
                yaricap = max(gap_max, over_max) + tol
                kutu = QgsRectangle(uc.x() - yaricap, uc.y() - yaricap, uc.x() + yaricap, uc.y() + yaricap)
                komsu = [akslar[j][1] for j in dizin.intersects(kutu) if j != i]
                if not komsu:
                    continue
                d = min(o.distance(pg) for o in komsu)
                if d <= tol:
                    continue
                # Uçtan geriye, çizgi boyunca aksın başka bir aksa değdiği ilk yer (kesişme ya da düğüm)
                tasma = None
                for o in komsu:
                    for p in _noktalar(pg_parca.intersection(o)):
                        boy = pg_parca.lineLocatePoint(QgsGeometry.fromPointXY(p))
                        boy = boy if bas else toplam - boy
                        if tol < boy <= over_max and (tasma is None or boy < tasma):
                            tasma = boy
                if tasma is not None:
                    if uzunluk >= kisa_haric:
                        out.append((anahtar, "geçiyor", tasma, uc))
                elif d <= gap_max:
                    out.append((anahtar, "kısa", d, uc))
    return out


def ortusen_akslar(akslar, esik: dict | None = None) -> list:
    """Üst üste binen ya da bir bölümü ortak akslar: [(anahtar1, anahtar2, ortak uzunluk, ortak geometri, tam)].
    ``tam``: ortak bölüm uzun aksın %99'u ya da fazlası (aks iki kez çizilmiş)."""
    e = dict(VARSAYILANLAR, **(esik or {}))
    dizin = _dizin(akslar)
    out = []
    for i, (a, g) in enumerate(akslar):
        for j in dizin.intersects(g.boundingBox()):
            if j <= i:
                continue
            b, h = akslar[j]
            if not g.boundingBox().intersects(h.boundingBox()):
                continue
            ortak = g.intersection(h)
            uzunluk = _cizgi_uzunlugu(ortak)
            if uzunluk > e["ortak_aks_min"]:
                tam = uzunluk >= 0.99 * max(g.length(), h.length())
                out.append((a, b, uzunluk, ortak, tam))
    return out


def ince_mi(geom, esik: dict | None = None) -> tuple:
    """(ince mi, alan m², genişlik m). Genişlik: en geniş yerindeki iç teğet dairenin çapı."""
    e = dict(VARSAYILANLAR, **(esik or {}))
    alan = geom.area()
    genislik = 0.0
    for parca in (geom.asGeometryCollection() if geom.isMultipart() else [geom]):
        try:
            _merkez, r = parca.poleOfInaccessibility(0.05)
        except Exception:  # noqa: BLE001 - geçersiz geometri: ortalama genişlik
            r = parca.area() / parca.length() if parca.length() > 0 else 0.0
        genislik = max(genislik, 2.0 * r)
    return (alan < e["ince_alan"] or genislik < e["ince_genislik"]), alan, genislik


def cephesi_var_mi(geom, cepheler, dizin=None, esik: dict | None = None) -> bool:
    """Ada bir yol platformuna ya da ada kenarına ``cephe_payi`` kadar yakın mı. cepheler: [(anahtar, geometri)]."""
    e = dict(VARSAYILANLAR, **(esik or {}))
    dizin = dizin if dizin is not None else _dizin(cepheler)
    kutu = geom.boundingBox().buffered(e["cephe_payi"] + 0.01)
    return any(cepheler[j][1].distance(geom) <= e["cephe_payi"] for j in dizin.intersects(kutu))


def cephe_kademeleri(geom, yollar, dizin=None, esik: dict | None = None) -> set:
    """Adaya cephe veren yol kademeleri (YolTip kodları).

    yollar: [((tip, genişlik), aks geometrisi)]. Aks, ada çevresinin yol yarı genişliği + ``cephe_payi`` kadar
    açılmışının içinde en az ``cephe_min_uzunluk`` m geçiyorsa adaya cephe verir (kavşakta karşıdan gelen yolun
    ucu cephe sayılmaz)."""
    e = dict(VARSAYILANLAR, **(esik or {}))
    dizin = dizin if dizin is not None else _dizin(yollar)
    genis = max([w for (_t, w), _g in yollar] or [VARSAYILAN_YOL_GENISLIGI])
    kutu = geom.boundingBox().buffered(genis / 2.0 + e["cephe_payi"] + 0.01)
    tamponlar = {}
    out = set()
    for j in dizin.intersects(kutu):
        (tip, w), aks = yollar[j]
        if not tip or tip in out:
            continue
        pay = round(w / 2.0 + e["cephe_payi"], 2)
        if pay not in tamponlar:
            tamponlar[pay] = geom.buffer(pay, 4)
        if _cizgi_uzunlugu(aks.intersection(tamponlar[pay])) >= e["cephe_min_uzunluk"]:
            out.add(tip)
    return out


def kullanim_yol_kurallari(tur, kademeler) -> list:
    """Kullanım (MPYY türü) ve cephe aldığı yol kademelerine göre [(seviye, açıklama)]."""
    kademeler = set(kademeler or ())
    if not tur or not kademeler:
        return []
    out = []
    if tur == "KentselCalisma" and kademeler == {IKINCI}:
        out.append((NOT, "Kentsel çalışma alanı (sanayi, depolama, ticaret) yalnız ikinci derece yola cephe veriyor; "
                         "ağır taşıt ve yük trafiği için birinci derece yola bağlantısını denetleyin."))
    if tur == "EgitimTesisAlani":
        if OTOYOL in kademeler:
            out.append((UYARI, "Eğitim tesisi alanı otoyola cephe veriyor: alanı ya da girişini otoyoldan "
                               "uzaklaştırın."))
        elif BIRINCI in kademeler:
            out.append((NOT, "Eğitim tesisi alanı birinci derece yola cephe veriyor: güvenli girişi yan yoldan "
                             "planlayın."))
    if tur in KONUT and OTOYOL in kademeler:
        out.append((UYARI, "Konut alanı otoyola doğrudan cephe veriyor: araya ağaçlandırma kuşağı ya da yan yol "
                           "(servis yolu) bırakın."))
    return out


# ---------------------------------------------------------------------------
# Plan verisi
# ---------------------------------------------------------------------------
class PlanVerisi:
    """Denetimin okuduğu nesneler. Her öğe (katman, fid, geometri, ...) taşır."""

    def __init__(self):
        self.akslar = []     # (katman, fid, geometri, yol tipi, genişlik)
        self.cepheler = []   # (katman, fid, geometri): yol platformu ve ada kenarı
        self.adalar = []     # (katman, fid, geometri, tür ya da None, ada no, kavşak adası mı)
        # Nüfus taşıyan adalar: (katman, fid, geometri, ada no, "konut" | "karma", kademe kodu, YogunlukDeger,
        # KonutPayi); kademe kodu konutta konut kodu alanından, karmada KarmaKademe'den
        self.yogunluk = []
        self.karma = {}      # (fonksiyon, tür) -> karma mı
        self.krs = None


def _turler_ada():
    from .mpyy_turleri import MOSAIC_TYPES
    from .statu import statu_turu_mu
    return {t for t in MOSAIC_TYPES if t != "DigerYolNesneleri" and not statu_turu_mu(t)}


def _istek(katman, ifade=None):
    alanlar = [i for i in range(katman.fields().count()) if katman.fields().at(i).name() != "Kontrol"]
    istek = QgsFeatureRequest().setSubsetOfAttributes(alanlar)
    if ifade:
        istek.setFilterExpression(ifade)
    return istek


def _ada_oku(veri, katman, tur_sabit=None, tur_alani=None, turler=None):
    alanlar = katman.fields()
    ti = alanlar.indexOf(tur_alani) if tur_alani else -1
    ni = next((i for i in range(alanlar.count()) if alanlar.at(i).name().lower() == ADA_NO.lower()), -1)
    ki = alanlar.indexOf(KAVSAK_ALANI)
    yi = alanlar.indexOf("YogunlukDeger")
    kki, kpi = alanlar.indexOf("KarmaKademe"), alanlar.indexOf("KonutPayi")
    for f in katman.getFeatures(_istek(katman)):
        if not f.hasGeometry():
            continue
        tur = tur_sabit if tur_alani is None else _deger(f, ti)
        if tur is not None and turler is not None and str(tur) not in turler:
            continue  # yol platformu, statü, çizgi/nokta türleri
        tur = None if tur is None else str(tur)
        no, kavsak = _deger(f, ni), _deger(f, ki) is not None
        veri.adalar.append((katman, f.id(), f.geometry(), tur, no, kavsak))
        if tur is None or kavsak:
            continue
        sinif = _nufus_sinifi(katman, f, tur, veri)
        if sinif == "konut":
            from .plan_bilancosu import KONUT_TURLERI
            i_kod = alanlar.indexOf(KONUT_TURLERI[tur])
            if i_kod >= 0:
                kod = _deger(f, i_kod)
            else:  # kod sütunu olmayan katman: kademe adından (plan bilançosu gibi)
                from . import plan_araclari as pa
                from .kullanim_sinifi import konut_kademesi
                kod = konut_kademesi(pa.ada_fonksiyonu(katman, f) or "", tur).kod
            veri.yogunluk.append((katman, f.id(), f.geometry(), no, sinif, kod, _deger(f, yi), None))
        elif sinif == "karma":
            veri.yogunluk.append((katman, f.id(), f.geometry(), no, sinif, _deger(f, kki), _deger(f, yi), _deger(f, kpi)))


def _nufus_sinifi(katman, f, tur, veri):
    """"konut", "karma" ya da None: plan bilançosuyla aynı ölçüt (tür; değilse fonksiyonun karma olup olmadığı)."""
    from .plan_bilancosu import KONUT_TURLERI
    if tur in KONUT_TURLERI:
        return "konut"
    from . import plan_araclari as pa
    fonksiyon = pa.ada_fonksiyonu(katman, f)
    if not fonksiyon:
        return None
    onbellek = veri.karma
    if (fonksiyon, tur) not in onbellek:
        from .kullanim_sinifi import karma_mi
        onbellek[(fonksiyon, tur)] = karma_mi(fonksiyon, tur)
    return "karma" if onbellek[(fonksiyon, tur)] else None


def _aks_oku(veri, katman, ifade=None):
    alanlar = katman.fields()
    ti, wi = alanlar.indexOf(YOL_TIP), alanlar.indexOf(YOL_GENISLIGI)
    for f in katman.getFeatures(_istek(katman, ifade)):
        if f.hasGeometry():
            veri.akslar.append((katman, f.id(), f.geometry(), _deger(f, ti),
                                _sayi(_deger(f, wi), VARSAYILAN_YOL_GENISLIGI) or VARSAYILAN_YOL_GENISLIGI))


def _cephe_oku(veri, katman, ifade=None):
    for f in katman.getFeatures(_istek(katman, ifade).setNoAttributes()):
        if f.hasGeometry():
            veri.cepheler.append((katman, f.id(), f.geometry()))


def plan_verisi(project=None, katmanlar=None, sema_turu=None, gpkg_modu: bool = False) -> PlanVerisi:
    """Denetlenecek nesneler. ``katmanlar``/``sema_turu`` e-Plan ön denetiminin bulduğu katmanlar
    (birleşik: {"alan", "cizgi", "nokta"}; resmî: {tür: katman}); verilmezse projeden bulunur.
    Resmî şemada fonksiyonu seçilmemiş adaların ara katmanı yalnız proje okunurken (``gpkg_modu`` False) girer."""
    from .nip_workspace import SCHEMA_BIRLESIK
    project = project or QgsProject.instance()
    if katmanlar is None:
        from .eplan_denetim import _katmanlar
        sema_turu, _yol, katmanlar = _katmanlar(project, None)
    veri = PlanVerisi()
    turler = _turler_ada()
    if sema_turu == SCHEMA_BIRLESIK:
        alan, cizgi = katmanlar.get("alan"), katmanlar.get("cizgi")
        if alan is not None:
            _ada_oku(veri, alan, tur_alani="mpyy_tur", turler=turler)
            _cephe_oku(veri, alan, "\"mpyy_tur\" = 'DigerYolNesneleri'")
        if cizgi is not None:
            _aks_oku(veri, cizgi, "\"mpyy_tur\" = 'Yolorta'")
            _cephe_oku(veri, cizgi, "\"mpyy_tur\" = 'AdaKenari'")
    else:
        for tur, katman in katmanlar.items():
            if tur in turler:
                _ada_oku(veri, katman, tur_sabit=tur)
        if katmanlar.get("Yolorta") is not None:
            _aks_oku(veri, katmanlar["Yolorta"])
        for tur in ("DigerYolNesneleri", "AdaKenari"):
            if katmanlar.get(tur) is not None:
                _cephe_oku(veri, katmanlar[tur])
        if not gpkg_modu:
            from ..maptools.mpyy_road_tool import imar_adalari_katmani
            ara = imar_adalari_katmani(project, olustur=False)
            if ara is not None:
                _ada_oku(veri, ara, tur_sabit=None)
    ilk = next(iter(katmanlar.values()), None) if katmanlar else None
    veri.krs = ilk.crs() if ilk is not None else None
    return veri


# ---------------------------------------------------------------------------
# Denetim
# ---------------------------------------------------------------------------
def _yer(p) -> str:
    return f"({p.x():.1f}, {p.y():.1f})"


def _ada_adi(no, fid) -> str:
    return f"Ada {no}" if no is not None else f"Ada (nesne no {fid})"


def _toplu(bulgular, seviye, tur, adalar, tekil_aciklama, toplu_aciklama, esik):
    """Ada bulgularını katman başına ``esik``ten çoksa tek bulguda toplar."""
    katmana = {}
    for ada in adalar:
        katmana.setdefault(id(ada[0]), []).append(ada)
    for liste in katmana.values():
        if len(liste) > esik:
            katman = liste[0][0]
            fidler = [a[1] for a in liste]
            geom = QgsGeometry.collectGeometry([a[2] for a in liste])
            bulgular.append(bulgu(seviye, tur, katman, fidler, toplu_aciklama(len(liste), fidler), geom))
        else:
            for a in liste:
                bulgular.append(bulgu(seviye, tur, a[0], [a[1]], tekil_aciklama(a), a[2]))


def plan_denetimi(project=None, katmanlar=None, sema_turu=None, haric=(), topoloji_ile: bool = False,
                  esik: dict | None = None, gpkg_modu: bool = False) -> list:
    """Yol ağı ve ada denetimleri; bulgu listesi (önce hatalar). ``haric``: atlanacak bulgu türleri.
    ``topoloji_ile``: NİP topoloji denetimi de çalıştı; onun bildirdiği küçük parça ve kısa çizgi yinelenmez."""
    from .nip_checks import MIN_LINE_LENGTH, MIN_PART_AREA
    e = esikler()
    e.update(esik or {})
    haric = set(haric or ())
    veri = plan_verisi(project, katmanlar, sema_turu, gpkg_modu)
    bulgular = []

    def acik(tur):
        return tur not in haric

    # Akslar
    akslar = [((k, fid), g) for k, fid, g, _t, _w in veri.akslar]
    if acik(TUR_YAKALANMAMIS):
        for (k, fid), tip, olcu, uc in yakalanmamis_uclar(akslar, e, MIN_LINE_LENGTH if topoloji_ile else 0.0):
            if tip == "geçiyor":
                aciklama = (f"Yol aksının {_yer(uc)} ucu bir aksı {olcu:.2f} m geçip duruyor; fazlasını kırpın "
                            "(Uzat/kırp) ya da aksı ötekine bağlayın.")
            else:
                aciklama = (f"Yol aksının {_yer(uc)} ucu bir aksa {olcu:.2f} m kala duruyor; ağ bu ucu "
                            "bağlamaz. Ucu aksa yakalayın ya da uzatın.")
            bulgular.append(bulgu(UYARI, TUR_YAKALANMAMIS, k, [fid], aciklama,
                                  QgsGeometry.fromPointXY(uc).buffer(max(olcu, 1.0), 8)))
    if acik(TUR_ORTUSEN):
        for (k, a), (_k2, b), uzunluk, ortak, tam in ortusen_akslar(akslar, e):
            if tam:
                aciklama = f"#{a} ve #{b} yol aksları üst üste ({uzunluk:.1f} m): aks iki kez çizilmiş, birini silin."
            else:
                aciklama = (f"#{a} ve #{b} yol akslarının {uzunluk:.1f} m'si ortak: yol ağında aynı yol iki kez "
                            "sayılır. Ortak bölümü birinden çıkarın.")
            bulgular.append(bulgu(HATA, TUR_ORTUSEN, k, [a, b], aciklama, ortak))

    # Adalar
    adalar = [a for a in veri.adalar if not a[5]]  # kavşak adaları hariç
    cepheler = [((k, fid), g) for k, fid, g in veri.cepheler]
    if acik(TUR_CEPHESIZ) and cepheler:
        dizin = _dizin(cepheler)
        for k, fid, g, tur, no, _kv in adalar:
            if tur in CEPHESIZ_OLABILIR:
                continue
            if not cephesi_var_mi(g, cepheler, dizin, e):
                ad = _ada_adi(no, fid)
                bulgular.append(bulgu(UYARI, TUR_CEPHESIZ, k, [fid],
                                      f"{ad} ({tur or 'fonksiyonsuz'}) hiçbir yol platformuna ya da ada kenarına "
                                      "değmiyor: yoldan erişimi yok. Bir yol bağlayın ya da adayı komşusuyla birleştirin.",
                                      g))
    if acik(TUR_INCE):
        for k, fid, g, tur, no, _kv in adalar:
            ince, alan, genislik = ince_mi(g, e)
            if not ince:
                continue
            parcalar = g.asGeometryCollection() if g.isMultipart() else [g]
            if topoloji_ile and all(p.area() < MIN_PART_AREA for p in parcalar):
                continue  # topoloji denetimi "çok küçük parça" olarak bildirir
            neden = []
            if alan < e["ince_alan"]:
                neden.append(f"alanı {alan:,.0f} m² (< {e['ince_alan']:g} m²)")
            if genislik < e["ince_genislik"]:
                neden.append(f"en geniş yeri {genislik:.1f} m (< {e['ince_genislik']:g} m)")
            bulgular.append(bulgu(UYARI, TUR_INCE, k, [fid],
                                  f"{_ada_adi(no, fid)} yapılaşmaya elverişsiz ince bir parça: {', '.join(neden)}. "
                                  "Yolu kaydırın ya da adayı komşusuyla birleştirin.", g))
    if acik(TUR_KULLANIM_YOL) and veri.akslar:
        yollar = [((t, w), g) for _k, _fid, g, t, w in veri.akslar]
        dizin = _dizin(yollar)
        for k, fid, g, tur, no, _kv in adalar:
            if tur not in ("KentselCalisma", "EgitimTesisAlani") + KONUT:
                continue
            for seviye, ileti in kullanim_yol_kurallari(tur, cephe_kademeleri(g, yollar, dizin, e)):
                bulgular.append(bulgu(seviye, TUR_KULLANIM_YOL, k, [fid], f"{_ada_adi(no, fid)}: {ileti}", g))
    esik_toplu = int(e["toplu_esik"])
    if acik(TUR_FONKSIYONSUZ):
        _toplu(bulgular, UYARI, TUR_FONKSIYONSUZ, [a for a in veri.adalar if a[3] is None],
               lambda a: f"{_ada_adi(a[4], a[1])} plan fonksiyonu seçilmemiş; e-Plan'a aktarılmaz. Adayı seçip "
                         "'Seçili adalara fonksiyon ver' ile fonksiyonunu verin.",
               lambda n, f: f"Plan fonksiyonu seçilmemiş {n} ada e-Plan'a aktarılmaz; satırı seçince hepsi seçilir.",
               esik_toplu)
    if acik(TUR_NUMARASIZ):
        _toplu(bulgular, NOT, TUR_NUMARASIZ, [a for a in adalar if a[4] is None],
               lambda a: f"Ada (nesne no {a[1]}) numarasız. 'Adaları numarala' boş adalara numara verir.",
               lambda n, f: f"{n} ada numarasız; 'Adaları numarala' boş adalara numara verir.",
               esik_toplu)
    if acik(TUR_YOGUNLUK):
        _yogunluk_bulgulari(bulgular, veri, esik_toplu)
    if acik(TUR_LEJANT) and not gpkg_modu:
        from .lejant_denetimi import lejant_denetimi
        bulgular.extend(lejant_denetimi(project))
    bulgular.sort(key=lambda b: SEVIYE_SIRASI.get(b["seviye"], 9))
    return bulgular


def _yogunluk_bulgulari(bulgular, veri, esik_toplu) -> None:
    """Yoğunluk değeri bulguları: uyarılar ada başına; aynı nottaki adalar katman başına ``esik_toplu``tan çoksa
    tek bulguda (değeri boş konut adaları çoğu planda çoktur)."""
    from .plan_bilancosu import yogunluk_sorunlari
    notlar = {}  # (seviye, metin) -> adalar: notlar ve açık uçlu kademede boş değer uyarısı toplanır
    for k, fid, g, no, sinif, kod, deger, pay in veri.yogunluk:
        for seviye, metin in yogunluk_sorunlari(sinif, kod, deger, pay):
            ad = _ada_adi(no, fid)
            if seviye == NOT or metin.startswith("YogunlukDeger boş; açık uçlu"):
                notlar.setdefault((seviye, metin), []).append((k, fid, g, None, no))
            else:
                nitelik = "karma alan" if sinif == "karma" else "konut"
                bulgular.append(bulgu(seviye, TUR_YOGUNLUK, k, [fid], f"{ad} ({nitelik}): {metin}", g))
    for (seviye, metin), adalar in notlar.items():
        _toplu(bulgular, seviye, TUR_YOGUNLUK, adalar,
               lambda a, metin=metin: f"{_ada_adi(a[4], a[1])}: {metin}",
               lambda n, f, metin=metin: f"{n} ada: {metin} Satırı seçince hepsi seçilir.",
               esik_toplu)


__all__ = ["Bulgu", "plan_denetimi", "plan_verisi", "esikler", "bulgu", "yakalanmamis_uclar", "ortusen_akslar", "ince_mi",
           "cephesi_var_mi", "cephe_kademeleri", "kullanim_yol_kurallari", "HATA", "UYARI", "NOT", "TURLER",
           "AYAR_KOKU", "VARSAYILANLAR", "CEPHESIZ_OLABILIR", "TUR_YOGUNLUK", "TUR_LEJANT"]

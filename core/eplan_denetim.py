# -*- coding: utf-8 -*-
"""e-Plan uygunluk ön denetimi: plan resmî MPYY 1.1.7 (e-Plan) biçimine aktarılmadan önce.

Öğrenciye planın teslime hazır olup olmadığını ve neyin düzeltilmesi gerektiğini söyler:

1. Kod listesi: enum/kod listesi alanındaki her değer şemadaki kodlardan biri olmalı;
   zorunlu alan boş olamaz.
2. Fonksiyonu seçilmemiş adalar: birleşik şemada "mpyy_tur" boş nesneler dışa aktarımda
   atlanır; resmî şemada "İmar Adaları (fonksiyonu seçilmemiş)" ara katmanında bekleyen adalar.
3. Çok parçalı geometri: hedef tablosu tek parçalı (LineString, Point) olan nesneler.
4. KRS: plan katmanları tek, izdüşümlü, metre birimli bir KRS'de olmalı; Türkiye'de yaygın
   TM/UTM KRS'lerinden biri değilse yalnız uyarı.
5. Topoloji: NİP Denetimi algoritmasının bulguları (geçersiz geometri, çakışma, boşluk...).
6. XSD dışı alanlar: dışa aktarımda atılan, e-Plan'a gitmeyen alanlar (bilgi amaçlı uyarı).
7. Otoyolda hemzemin kesişme: otoyolun başka bir yolla buluştuğu ve katlı kesişme çözümü
   olmayan düğümler (uyarı; projede yüklü yol ağından okunur).
8. Kavşak aralığı: birinci ve ikinci derece yolda ardışık kavşaklar (refüj açıklıkları) ayarlanan
   eşikten yakın (uyarı).
9. Plan denetimi (core/plan_denetimi.py): yakalanmamış yol ucu, örtüşen aks, cephesiz ada, ince ada,
   kullanım - yol kademesi, numarasız ada, yoğunluk değeri ve lejant uyumu (fonksiyonsuz ada burada zaten
   2. maddede bildirilir; lejant yalnız projedeki katmanlarda, dosyadan okunan denetimde denetlenmez).

Sonuç: {"hazir": bool, "bulgular": [...], "ozet": {tur: sayı}}; "hata" yoksa plan hazırdır.
Seviyeler: "hata", "uyari", "not". Her bulgu: seviye, tur, katman (ad), fid (ilk nesne ya da None),
aciklama; ayrıca fidler (nesne no listesi), geometri (katmanın KRS'sinde QgsGeometry ya da None), krs,
katman_id ve kaynak (katmana projede ulaşmak için). Denetim penceresi (maptools/denetim_penceresi.py)
satır seçilince bunlarla nesneyi seçer ve haritayı ona yaklaştırır.
"""
from __future__ import annotations

import contextlib

from qgis.core import (
    Qgis,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsUnitTypes,
    QgsVectorLayer,
)

from .nip_workspace import (
    SCHEMA_BIRLESIK,
    YOLORTA_EK_ALANLAR,
    caption,
    detect_nip_schema,
    find_mpyy_layer,
    get_nip_schema,
)

from .plan_denetimi import HATA, NOT, SEVIYE_SIRASI, UYARI, bulgu as _bulgu, plan_denetimi

# maptools/mpyy_road_tool.py: resmî şemada fonksiyonu seçilmemiş adaların bellek katmanı
ARA_KATMAN_OZELLIGI = "pln3113/imar_adalari"

# Tek parçalı XSD geometrileri: dışa aktarımda çok parçalı nesne parçalara bölünür.
_TEK_PARCA = ("LineString", "Point", "Polygon")

# Türkiye'de plan çiziminde yaygın KRS'ler (yalnız uyarı için; liste dışı KRS hata değildir):
# TUREF / TM27-TM45 (3°), ED50 / TM27-TM45 (3°), ED50 ve WGS 84 / UTM 35N-38N.
TURKIYE_KRS = frozenset(
    [f"EPSG:{k}" for k in range(5253, 5260)]
    + [f"EPSG:{k}" for k in range(2319, 2326)]
    + [f"EPSG:{k}" for k in range(23035, 23039)]
    + [f"EPSG:{k}" for k in range(32635, 32639)]
)

# Birleşik şemanın kendi işleyiş alanları: XSD dışıdır ama öğrencinin girdiği plan bilgisi değildir.
_ISLEYIS_ALANLARI = {"fid", "fonksiyon", "mpyy_tur", "ust_grup", "alt_sinif", "cizen", "ilk_tarih",
                     "son_tarih", "kontrol", "ellekenar", "karmakademe", "konutpayi"}

# Yolorta enkesit alanlarının Türkçe adları
_ENKESIT = {ad: etiket for ad, _, etiket in YOLORTA_EK_ALANLAR}

# NİP Denetimi algoritmasının bulgu türleri -> seviye. "eksik öznitelik" ve "plan fonksiyonu
# seçilmedi" burada ayrıca (kaydedilmemiş düzenlemeler de görülerek) denetlenir; atlanır.
_TOPOLOJI_SEVIYE = {
    "geçersiz geometri": HATA,
    "çakışma": HATA,
    "aynı katmanda çakışma": HATA,
    "çok küçük parça": UYARI,
    "çok kısa çizgi": UYARI,
    "plan sınırı dışında": UYARI,
    "boşluk": UYARI,
    "yol platformu üretilmemiş": UYARI,
}


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _stilsiz(uri: str, ad: str) -> QgsVectorLayer:
    options = QgsVectorLayer.LayerOptions(QgsProject.instance().transformContext())
    options.loadDefaultStyle = False
    return QgsVectorLayer(uri, ad, "ogr", options)


def _gpkg_yolu(layer: QgsVectorLayer) -> str | None:
    if layer is None or layer.providerType() != "ogr":
        return None
    yol = layer.source().split("|")[0]
    return yol if yol.lower().endswith(".gpkg") else None


def _parca_sayisi(geom) -> int:
    if geom is None or geom.isEmpty():
        return 0
    return len(geom.asGeometryCollection()) if geom.isMultipart() else 1


# ---------------------------------------------------------------------------
# Katmanları bulma
# ---------------------------------------------------------------------------
def _katmanlar(project, gpkg):
    """(şema, gpkg yolu, katmanlar) döner.

    Birleşik şemada katmanlar {"alan"|"cizgi"|"nokta": katman}, resmî şemada {tür: katman}.
    gpkg verilirse kayıtlı veri dosyadan okunur; verilmezse projedeki katmanlar (kaydedilmemiş
    düzenlemeleriyle) kullanılır."""
    from .nip_birlesik import SINIFLAR, birlesik_katman

    turler = [ft["name"] for ft in get_nip_schema()["feature_types"] if ft["geometry"]]
    if gpkg:
        if detect_nip_schema(gpkg) == SCHEMA_BIRLESIK:
            out = {s: _stilsiz(f"{gpkg}|layername={spec['tablo']}", spec["ad"]) for s, spec in SINIFLAR.items()}
            return SCHEMA_BIRLESIK, gpkg, {s: k for s, k in out.items() if k.isValid()}
        out = {t: _stilsiz(f"{gpkg}|layername={t}", t) for t in turler}
        return "mpyy_117", gpkg, {t: k for t, k in out.items() if k.isValid()}
    birlesik = {s: birlesik_katman(s, project) for s in SINIFLAR}
    birlesik = {s: k for s, k in birlesik.items() if k is not None}
    if birlesik:
        yol = next((p for p in (_gpkg_yolu(k) for k in birlesik.values()) if p), None)
        return SCHEMA_BIRLESIK, yol, birlesik
    resmi = {t: find_mpyy_layer(t, project) for t in turler}
    resmi = {t: k for t, k in resmi.items() if k is not None}
    yol = next((p for p in (_gpkg_yolu(k) for k in resmi.values()) if p), None)
    return "mpyy_117", yol, resmi


# ---------------------------------------------------------------------------
# Denetim
# ---------------------------------------------------------------------------
def eplan_on_denetim(project=None, gpkg: str | None = None) -> dict:
    """Planın e-Plan (MPYY 1.1.7) teslimine hazır olup olmadığını denetler.

    project: denetlenecek proje (varsayılan QgsProject.instance()); gpkg: verilirse
    kayıtlı GeoPackage doğrudan okunur. Dönüş: {"hazir", "bulgular", "ozet"}."""
    project = project or QgsProject.instance()
    sema = get_nip_schema()
    tipler = {ft["name"]: ft for ft in sema["feature_types"]}
    kodlar = sema["codelists"]
    bulgular = []

    def ekle(seviye, tur, katman, fid, aciklama, geometri=None, fidler=None, lyr=None, krs=None):
        b = _bulgu(seviye, tur, lyr if lyr is not None else katman,
                   fidler if fidler is not None else ([fid] if fid is not None else []), aciklama, geometri, krs)
        b["katman"], b["fid"] = katman, fid
        bulgular.append(b)

    sema_turu, yol, katmanlar = _katmanlar(project, gpkg)
    birlesik = sema_turu == SCHEMA_BIRLESIK
    if not katmanlar:
        ekle(HATA, "katman yok", "", None, "Projede ya da dosyada MPYY 1.1.7 NİP katmanı bulunamadı.")
        return _sonuc(bulgular)
    topoloji_calisti = False

    # 1-3: kod listesi, zorunlu alan, fonksiyonsuz nesne, çok parçalı geometri
    if birlesik:
        _birlesik_nesneler(katmanlar, tipler, kodlar, ekle)
    else:
        _resmi_nesneler(katmanlar, tipler, kodlar, ekle)
        ara = next((k for k in project.mapLayers().values()
                    if isinstance(k, QgsVectorLayer) and k.customProperty(ARA_KATMAN_OZELLIGI)), None)
        if ara is not None and ara.featureCount() > 0:
            nesneler = [f for f in ara.getFeatures() if f.hasGeometry()]
            ekle(UYARI, "fonksiyonsuz ada", ara.name(), None,
                 f"Fonksiyonu seçilmemiş {ara.featureCount()} ada ara katmanda bekliyor; e-Plan'a gitmez. "
                 "Adaları seçip 'Seçili adalara fonksiyon ver' ile tablolarına geçirin.",
                 QgsGeometry.collectGeometry([f.geometry() for f in nesneler]) if nesneler else None,
                 [f.id() for f in nesneler], ara)

    # 4: KRS
    krs_uygun = _krs(katmanlar, ekle)

    # 5: topoloji (kayıtlı veri)
    duzenlenen = [k.name() for k in katmanlar.values() if k.isModified()]
    if duzenlenen:
        ekle(UYARI, "kaydedilmemiş düzenleme", ", ".join(duzenlenen), None,
             "Kaydedilmemiş düzenleme var; topoloji denetimi ve dışa aktarım kayıtlı veriyi okur. Önce kaydedin.")
    if not any(k.featureCount() for k in katmanlar.values()):
        # Denetim algoritması boş planda ve coğrafi KRS'de hata fırlatır; o yola hiç girilmez.
        ekle(HATA, "boş plan", "", None, "Planda hiç nesne yok; e-Plan'a aktarılacak bir şey bulunmuyor.")
    elif not any(k.featureCount() for a, k in katmanlar.items()
                 if (a in ("alan", "cizgi") if birlesik else tipler[a]["geometry"] != "Point")):
        pass  # yalnız nokta var: denetim algoritması noktaları taramaz
    elif not krs_uygun:
        ekle(UYARI, "denetim", "", None, "KRS uygun olmadığından topoloji denetimi yapılmadı.")
    elif yol:
        topoloji_calisti = _topoloji(yol, ekle)
    else:
        ekle(UYARI, "denetim", "", None, "Katmanlar bir GeoPackage'da değil; topoloji denetimi yapılamadı.")

    # 6: plan onama sınırı
    _plan_siniri(katmanlar, birlesik, ekle)

    # 7: XSD dışı alanlar
    _ek_alanlar(katmanlar, birlesik, tipler, ekle)

    # 8: otoyolda hemzemin kesişme; 9: ana yolda kavşak aralığı
    _otoyol_hemzemin(project, ekle)
    _kavsak_araligi(project, ekle)

    # 10: plan denetimi (yol ağı ve adalar). Fonksiyonsuz adalar 2. maddede tek uyarıda bildirildi.
    try:
        bulgular.extend(plan_denetimi(project, katmanlar=katmanlar, sema_turu=sema_turu,
                                      haric={"fonksiyonsuz ada"}, topoloji_ile=topoloji_calisti,
                                      gpkg_modu=bool(gpkg)))
    except Exception as exc:  # noqa: BLE001 - denetim hatası planı bozmaz, bulgu olur
        ekle(UYARI, "denetim", "", None, f"Plan denetimi (yol ağı ve adalar) çalıştırılamadı: {exc}")
    _geometrileri_tamamla(bulgular, katmanlar, birlesik)
    return _sonuc(bulgular)


def kavsak_denetimi(project=None) -> dict:
    """Yalnız kavşak denetimleri (Plan Çiz > Kavşak çözümü > Aralık eşikleri): otoyolda hemzemin kesişme ve ana
    yolda kavşak aralığı; e-Plan ön denetiminin 8. ve 9. maddeleriyle aynı bulgular. Dönüş: {"hazir", "bulgular",
    "ozet"}."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = project or QgsProject.instance()
    bulgular = []

    def ekle(seviye, tur, katman, fid, aciklama, geometri=None, fidler=None, lyr=None, krs=None):
        b = _bulgu(seviye, tur, lyr if lyr is not None else katman,
                   fidler if fidler is not None else ([fid] if fid is not None else []), aciklama, geometri, krs)
        b["katman"], b["fid"] = katman, fid
        bulgular.append(b)
    _k, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        ekle(HATA, "katman yok", "", None, "Projede MPYY yol katmanları (Yolorta) bulunamadı; önce plan "
             "veritabanını yükleyin.")
        return _sonuc(bulgular)
    _otoyol_hemzemin(project, ekle)
    _kavsak_araligi(project, ekle)
    return _sonuc(bulgular)


def _geometrileri_tamamla(bulgular, katmanlar, birlesik) -> None:
    """Nesne numarası olup katmanı ya da geometrisi bilinmeyen bulgulara katmanını ve nesnenin geometrisini
    ekler. Katman adı denetlenen katmanlardan birinin adı ya da topoloji denetiminin yazdığı tür başlığıdır
    (birleşik şemada türün sınıfının katmanı)."""
    from .nip_birlesik import sinif_of
    adlar = {}
    for anahtar, lyr in katmanlar.items():
        adlar.setdefault(lyr.name(), lyr)
        adlar.setdefault(caption(anahtar), lyr)
        adlar.setdefault("nip_" + str(anahtar), lyr)
    if birlesik:
        for ft in get_nip_schema()["feature_types"]:
            sinif = sinif_of(ft["name"])
            if sinif in katmanlar:
                adlar.setdefault(caption(ft["name"]), katmanlar[sinif])
    for b in bulgular:
        lyr = adlar.get(b["katman"])
        if lyr is None:
            continue
        if not b.get("katman_id") or b["katman_id"] not in {k.id() for k in katmanlar.values()}:
            if b.get("geometri") is None:
                b["krs"] = lyr.crs()
            b["katman_id"], b["kaynak"] = lyr.id(), lyr.source()
        if b.get("geometri") is None and b["fidler"]:
            geomlar = [f.geometry() for f in lyr.getFeatures(QgsFeatureRequest().setFilterFids(b["fidler"])
                                                             .setNoAttributes()) if f.hasGeometry()]
            if geomlar:
                b["geometri"] = QgsGeometry.collectGeometry(geomlar) if len(geomlar) > 1 else geomlar[0]
                b["krs"] = lyr.crs()


def _kavsak_araligi(project, ekle) -> None:
    """Ana yolda ardışık kavşaklar ya da refüj açıklıkları eşikten yakınsa uyarı (eşikler panelden)."""
    from . import kavsak_cozumu as kc
    from .mpyy_road import YOL_TIPLERI, _alt
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return
    yolorta = katmanlar["Yolorta"]
    akslar = kc._ag_akslari(yolorta)
    if not akslar:
        return
    cozumler = kc.cozumleri_oku(kc.cozum_katmani(project, yolorta=_alt(yolorta)))
    adlar = dict(YOL_TIPLERI)
    krs = _alt(yolorta).crs()
    for n1, n2, uzaklik, tip, esik in kc.kavsak_araliklari(akslar, cozumler):
        geom = QgsGeometry.fromPolylineXY([QgsPointXY(n1), QgsPointXY(n2)])
        ekle(UYARI, "kavşak aralığı", "Yolorta", None,
             f"{_kucuk(adlar.get(tip, tip))} üzerinde ({n1.x():.1f}, {n1.y():.1f}) ve ({n2.x():.1f}, {n2.y():.1f}) "
             f"kavşakları {uzaklik:.0f} m arayla; eşik {esik:.0f} m. Kavşaklardan birini kaldırmayı, sağ giriş - sağ "
             "çıkışa çevirmeyi (refüj sürekli) ya da bağlantıyı toplayıcı bir yola taşımayı düşünün. Eşik Plan Çiz > "
             "Kavşak çözümü > Aralık eşikleri'nden değişir.", geom, lyr=_alt(yolorta), krs=krs)


def _otoyol_hemzemin(project, ekle) -> None:
    """Erişme kontrollü karayolunda (otoyol) bağlantılar katlı kavşakla olur: otoyolun başka bir yolla
    buluştuğu, katlı kesişme çözümü verilmemiş her düğüm uyarılır. Hemzemin bir çözüm (kanalize, dönel,
    sağ giriş - sağ çıkış) atanmış düğüm de hemzemin bağlantıdır."""
    from . import kavsak_cozumu as kc
    from .mpyy_road import YOL_TIPLERI, _alt
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return
    yolorta = katmanlar["Yolorta"]
    akslar = [(g, p) for _f, g, p in kc._ag_akslari(yolorta)]
    if not any(p.yol_tipi == kc.OTOYOL for _g, p in akslar):
        return
    cozumler = kc.cozumleri_oku(kc.cozum_katmani(project, yolorta=_alt(yolorta)))
    adlar = dict(YOL_TIPLERI)
    krs = _alt(yolorta).crs()
    for n, tip, obur in kc.otoyol_hemzemin(akslar, cozumler):
        yer = f"({n.x():.1f}, {n.y():.1f}) düğümünde"
        geom = QgsGeometry.fromPointXY(QgsPointXY(n)).buffer(10.0, 8)
        if not obur:
            ekle(UYARI, "otoyol hemzemin", "Yolorta", None,
                 f"{yer} otoyollar hemzemin buluşuyor. Otoyol kavşağı katlı olur (bağlantı kollarıyla); kavşak "
                 "çözümündeki katlı kesişme yalnız düz kesişen dört kollu düğüme verilebildiği için kolları çizin.",
                 geom, lyr=_alt(yolorta), krs=krs)
            continue
        yollar = ", ".join(_kucuk(adlar.get(t, t)) for t in obur)
        if tip is None:
            neden = "kavşak çözümü verilmemiş"
        else:
            neden = f"atanan çözüm ({kc.TIPLER.get(tip, tip)}) de hemzemin bağlantıdır"
        ekle(UYARI, "otoyol hemzemin", "Yolorta", None,
             f"{yer} otoyol {yollar} ile hemzemin buluşuyor; {neden}. Erişme kontrollü karayolunda bağlantı katlı "
             "kavşakla olur: Plan Çiz > Kavşak çözümü > Katlı kesişme verin ya da bağlantıyı bir katlı kavşağa taşıyın.",
             geom, lyr=_alt(yolorta), krs=krs)


def _kucuk(metin: str) -> str:
    """Türkçe küçük harf (İ -> i, I -> ı)."""
    return metin.replace("İ", "i").replace("I", "ı").lower()


def _plan_siniri(katmanlar, birlesik, ekle) -> None:
    """Planın onama sınırı (PlanSiniri) olmalı: e-Plan planın kapsamını ondan okur; DOP ve pafta da onu kullanır."""
    from .nip_birlesik import TUR
    if birlesik:
        sayi = 0
        for lyr in katmanlar.values():
            if lyr.fields().indexOf(TUR) >= 0:
                istek = QgsFeatureRequest().setFilterExpression(f"\"{TUR}\" = 'PlanSiniri'").setFlags(_geometrisiz())
                sayi += sum(1 for _f in lyr.getFeatures(istek))
    else:
        lyr = katmanlar.get("PlanSiniri")
        sayi = lyr.featureCount() if lyr is not None else 0
    if not sayi:
        ekle(HATA, "plan sınırı yok", "", None,
             "Planda plan onama sınırı (PlanSiniri, Ek-1e 'PLAN ONAMA SINIRI') yok. e-Plan planın kapsamını bu "
             "sınırdan okur; DOP hesabı ve pafta da onu kullanır. Sınırı çizip fonksiyonunu 'PLAN ONAMA SINIRI' yapın.")


def _sonuc(bulgular) -> dict:
    ozet = {}
    for b in bulgular:
        ozet[b["tur"]] = ozet.get(b["tur"], 0) + 1
    bulgular.sort(key=lambda b: SEVIYE_SIRASI.get(b["seviye"], 9))  # hata, uyarı, not (sıralama kararlı)
    return {"hazir": not any(b["seviye"] == HATA for b in bulgular), "bulgular": bulgular, "ozet": ozet}


def _nesne_denetimi(katman, feature, adlar, ft, kodlar, ekle):
    """Bir nesnenin XSD alanları: zorunlu alan boş mu, kod listesi değeri geçerli mi.

    adlar: küçük harfli alan adı -> katmandaki alan adı (GeoPackage adları harf duyarsız)."""
    fid = feature.id()
    for alan in ft["fields"]:
        ad = alan["name"]
        if ad == "symbolizer":
            continue
        v = feature[adlar[ad.lower()]] if ad.lower() in adlar else None
        if _bos(v):
            if alan.get("required"):
                ekle(HATA, "eksik öznitelik", katman, fid, f"{ft['name']}: zorunlu '{ad}' alanı boş.")
            continue
        liste = kodlar.get(alan.get("codelist") or "")
        if liste and str(v).strip() not in liste:
            ornek = ", ".join(liste[:6]) + (" ..." if len(liste) > 6 else "")
            ekle(HATA, "kod listesi", katman, fid,
                 f"{ft['name']}.{ad} = '{v}' kod listesinde ({alan['codelist']}) yok. Geçerli: {ornek}")


def _birlesik_nesneler(katmanlar, tipler, kodlar, ekle):
    from .nip_birlesik import TUR
    for sinif, lyr in katmanlar.items():
        adlar = {f.name().lower(): f.name() for f in lyr.fields()}
        if TUR.lower() not in adlar:
            continue
        tursuz, bilinmeyen, tursuz_geom = [], {}, []
        for f in lyr.getFeatures(QgsFeatureRequest()):
            fid = f.id()
            tur = f[adlar[TUR.lower()]]
            if _bos(tur):
                tursuz.append(fid)
                if f.hasGeometry():
                    tursuz_geom.append(f.geometry())
                continue
            ft = tipler.get(str(tur))
            if ft is None:
                bilinmeyen.setdefault(str(tur), []).append(fid)
                continue
            geom = f.geometry()
            if geom is None or geom.isEmpty():
                ekle(HATA, "geometri yok", lyr.name(), fid, f"{ft['name']}: nesnenin geometrisi yok.")
                continue
            _nesne_denetimi(lyr.name(), f, adlar, ft, kodlar, ekle)
            n = _parca_sayisi(geom)
            if ft["geometry"] in _TEK_PARCA and n > 1:
                ekle(UYARI, "çok parçalı geometri", lyr.name(), fid,
                     f"{ft['name']} tablosu tek parçalı ({ft['geometry']}); {n} parçalı nesne dışa aktarımda "
                     f"{n} ayrı nesneye bölünür. Bölünmesi istenmiyorsa parçaları birleştirin.")
        if tursuz:
            ekle(UYARI, "fonksiyonsuz ada" if sinif == "alan" else "fonksiyonsuz nesne", lyr.name(), None,
                 f"Plan fonksiyonu seçilmemiş {len(tursuz)} nesne e-Plan'a aktarılmaz "
                 f"(nesne no: {', '.join(map(str, tursuz[:10]))}{' ...' if len(tursuz) > 10 else ''}).",
                 QgsGeometry.collectGeometry(tursuz_geom) if tursuz_geom else None, tursuz, lyr)
        for tur, fids in bilinmeyen.items():
            ekle(HATA, "bilinmeyen tür", lyr.name(), fids[0],
                 f"'{tur}' MPYY 1.1.7 şemasında yok; {len(fids)} nesne e-Plan'a aktarılmaz.", fidler=fids, lyr=lyr)


def _resmi_nesneler(katmanlar, tipler, kodlar, ekle):
    for tur, lyr in katmanlar.items():
        ft = tipler[tur]
        adlar = {f.name().lower(): f.name() for f in lyr.fields()}
        tek = ft["geometry"] in _TEK_PARCA
        for f in lyr.getFeatures():
            fid = f.id()
            geom = f.geometry()
            if geom is None or geom.isEmpty():
                ekle(HATA, "geometri yok", lyr.name(), fid, f"{tur}: nesnenin geometrisi yok.")
                continue
            _nesne_denetimi(lyr.name(), f, adlar, ft, kodlar, ekle)
            n = _parca_sayisi(geom)
            if tek and n > 1:
                ekle(HATA, "çok parçalı geometri", lyr.name(), fid,
                     f"{tur} tablosu tek parçalı ({ft['geometry']}) ama nesne {n} parçalı; parçalara ayırın.")


def _metre_mi(crs) -> bool:
    birim = crs.mapUnits()
    if hasattr(Qgis, "DistanceUnit"):
        return birim == Qgis.DistanceUnit.Meters
    return birim == QgsUnitTypes.DistanceUnit.DistanceMeters


def _krs(katmanlar, ekle) -> bool:
    """KRS bulgularını ekler; alan/uzunluk ölçülebiliyorsa (tek, izdüşümlü, metrik KRS) True."""
    uygun = True
    krsler = {}
    for lyr in katmanlar.values():
        crs = lyr.crs()
        krsler.setdefault(crs.authid() or crs.description() or "tanımsız", (crs, []))[1].append(lyr.name())
    if len(krsler) > 1:
        ayrinti = "; ".join(f"{a}: {', '.join(sorted(k)[:3])}{' ...' if len(k) > 3 else ''}"
                            for a, (_, k) in sorted(krsler.items()))
        ekle(HATA, "KRS", "", None, f"Plan katmanları farklı KRS'lerde ({ayrinti}); hepsi tek KRS'de olmalı.")
    for ad, (crs, kat) in sorted(krsler.items()):
        if not crs.isValid():
            uygun = False
            ekle(HATA, "KRS", kat[0], None, "Katmanın KRS'si tanımsız.")
        elif crs.isGeographic() or not _metre_mi(crs):
            uygun = False
            ekle(HATA, "KRS", kat[0], None,
                 f"{ad} izdüşümlü ve metre birimli değil; alan ve uzunluklar için TM/UTM KRS gerekir.")
        elif ad not in TURKIYE_KRS:
            ekle(UYARI, "KRS", kat[0], None,
                 f"{ad} ({crs.description()}) Türkiye'de yaygın TM/UTM KRS'lerinden değil "
                 "(ör. EPSG:5253-5259 TUREF/TM); e-Plan'ın beklediği KRS'yi doğrulayın.")
    return uygun


def _topoloji(yol, ekle) -> bool:
    """NİP Denetimi algoritmasını doğrudan çalıştırır (Processing başlatılmadan) ve bulgularını okur.
    Bulgunun geometrisi (çakışmanın ortak alanı, geçersizliğin yeri ...) bulguya eklenir. Çalıştıysa True."""
    from ..algorithms.alg_nip_denetim import NipDenetimAlgorithm

    alg = NipDenetimAlgorithm()
    alg.initAlgorithm()
    ctx = QgsProcessingContext()
    try:
        sonuc, ok = alg.run({"INPUT": yol, "OUTPUT": "memory:"}, ctx, QgsProcessingFeedback())
    except Exception as exc:  # noqa: BLE001 - denetim hatası planı bozmaz, bulgu olur
        ekle(UYARI, "denetim", "", None, f"Topoloji denetimi çalıştırılamadı: {exc}")
        return False
    katman = ctx.getMapLayer(sonuc.get("OUTPUT", "")) if ok else None
    if not isinstance(katman, QgsVectorLayer):
        ekle(UYARI, "denetim", "", None, "Topoloji denetimi sonuç vermedi.")
        return False
    for f in katman.getFeatures():
        kontrol = f["kontrol"]
        seviye = _TOPOLOJI_SEVIYE.get(kontrol)
        if seviye is None:
            continue
        fid = None if _bos(f["nesne_fid"]) else int(f["nesne_fid"])
        aciklama = "" if _bos(f["aciklama"]) else str(f["aciklama"])
        ekle(seviye, kontrol, "" if _bos(f["katman"]) else str(f["katman"]), fid, aciklama,
             f.geometry() if f.hasGeometry() else None, krs=katman.crs())
    with contextlib.suppress(Exception):
        ctx.temporaryLayerStore().removeAllMapLayers()
    return True


def _ek_alanlar(katmanlar, birlesik, tipler, ekle):
    """Dışa aktarımda atılan, değeri olan XSD dışı alanlar: alan başına bir bilgi uyarısı."""
    from .nip_birlesik import birlesik_alanlar
    for anahtar, lyr in katmanlar.items():
        if birlesik:
            xsd = {f["name"].lower() for f in birlesik_alanlar(anahtar) if not f.get("ek")}
        else:
            xsd = {f["name"].lower() for f in tipler[anahtar]["fields"]}
        alanlar = lyr.fields()
        enkesit = []  # yol enkesiti alanları tek uyarıda toplanır: eklenti kendisi yazar, kullanıcı bir şey yapmaz
        for i, fld in enumerate(alanlar):
            ad = fld.name()
            if ad.lower() in xsd or ad.lower() in _ISLEYIS_ALANLARI:
                continue
            if alanlar.fieldOrigin(i) == _IFADE_KOKENI:
                continue  # sanal alan (ör. ölçü, Kontrol): dosyada yok
            # Önce bayrak, sonra sütun: setFlags alt kümeyi silip bütün sütunları (Kontrol) okuturdu.
            istek = QgsFeatureRequest().setFlags(_geometrisiz()).setSubsetOfAttributes([i])
            dolu = sum(1 for f in lyr.getFeatures(istek) if not _bos(f[i]))
            if not dolu:
                continue
            sonuc = ("birleşikten aktarımda atılır" if birlesik else
                     "resmî veritabanında durur; e-Plan'a yüklemeden önce kaldırılması gerekebilir")
            if ad in _ENKESIT:
                enkesit.append(ad)
                continue
            ekle(UYARI, "XSD dışı alan", lyr.name(), None,
                 f"'{caption(ad)}' ({ad}) alanı MPYY 1.1.7 XSD'sinde yok; {dolu} nesnede dolu, {sonuc}.")
        if enkesit:
            sonuc = ("birleşikten aktarımda atılır" if birlesik else
                     "resmî veritabanında durur; e-Plan'a yüklemeden önce kaldırılması gerekebilir")
            ekle(UYARI, "XSD dışı alan", lyr.name(), None,
                 f"Yol enkesiti alanları ({', '.join(enkesit)}) MPYY 1.1.7 XSD'sinde yok; {sonuc}. "
                 "e-Plan'a yolun yalnız YolGenisligi değeri gider.")


if hasattr(Qgis, "FieldOrigin"):
    _IFADE_KOKENI = Qgis.FieldOrigin.Expression
else:
    from qgis.core import QgsFields
    _IFADE_KOKENI = QgsFields.FieldOrigin.OriginExpression


def _geometrisiz():
    if hasattr(Qgis, "FeatureRequestFlag"):
        return Qgis.FeatureRequestFlag.NoGeometry
    return QgsFeatureRequest.Flag.NoGeometry


# ---------------------------------------------------------------------------
# Rapor
# ---------------------------------------------------------------------------
SEVIYE_ETIKETI = {HATA: "HATA", UYARI: "Uyarı", NOT: "Not"}

def rapor_metni(sonuc: dict, en_cok: int = 10) -> str:
    """İleti kutusu için kısa Türkçe özet: durum, türe göre sayılar ve ilk bulgular."""
    bulgular = sonuc.get("bulgular", [])
    hata = sum(1 for b in bulgular if b["seviye"] == HATA)
    notlar = sum(1 for b in bulgular if b["seviye"] == NOT)
    uyari = len(bulgular) - hata - notlar
    not_eki = f" {notlar} not." if notlar else ""
    if sonuc.get("hazir"):
        satirlar = ["Plan e-Plan aktarımına hazır." + (f" {uyari} uyarıyı gözden geçirin." if uyari else "") + not_eki]
    else:
        satirlar = [f"Plan e-Plan aktarımına hazır değil: {hata} hata, {uyari} uyarı." + not_eki]
    if not bulgular:
        return satirlar[0]
    satirlar.append("")
    satirlar.append("Türe göre:")
    seviye = {}
    for b in bulgular:
        if b["seviye"] == HATA or b["tur"] not in seviye:
            seviye[b["tur"]] = b["seviye"]
    for tur, sayi in sorted(sonuc.get("ozet", {}).items(), key=lambda x: (seviye.get(x[0]) != HATA, x[0])):
        satirlar.append(f"  {tur}: {sayi}" + (" (hata)" if seviye.get(tur) == HATA else ""))
    satirlar.append("")
    satirlar.append(f"İlk {min(en_cok, len(bulgular))} bulgu:")
    for b in bulgular[:en_cok]:
        yer = b["katman"] + (f" #{b['fid']}" if b["fid"] is not None else "")
        etiket = SEVIYE_ETIKETI.get(b["seviye"], "Uyarı")
        satirlar.append(f"  [{etiket}] {b['tur']}" + (f" - {yer}" if yer else "") + f": {b['aciklama']}")
    if len(bulgular) > en_cok:
        satirlar.append(f"  ... ve {len(bulgular) - en_cok} bulgu daha.")
    return "\n".join(satirlar)

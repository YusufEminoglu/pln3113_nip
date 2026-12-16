# -*- coding: utf-8 -*-
"""Lejant (gösterim) uyumu denetimi: plan katmanlarının çizim stili resmî MPYY gösterimleriyle (Ek-1) aynı mı.

Resmî gösterim, eklentinin "Resmî lejant stillerini bağla" ile kurduğu stilin kendisidir: birleşik şemada
``nip_birlesik.tam_renderer`` (e-Plan SLD'lerinin "mpyy_tur" kurallarında birleşimi), resmî şemada türün e-Plan
SLD'si (``nip_workspace.apply_sld_to_layer``; Yolorta'ya yol genişlik sembolü). İkisi de katmanın plan ölçeğinde.

Katmandaki her öznitelik değeri birleşimi (stil kurallarının okuduğu sütunlar ve fonksiyon) için bir temsilci
nesne iki stilde de çizdirilir (sembol hesaplanır, çizim yapılmaz) ve semboller karşılaştırılır:

- lejantta yok (uyarı): katmanın stili nesneyi hiç çizmiyor ya da lejantta adı yok; resmî stil çiziyor;
- resmî sembolden farklı (uyarı): sembol türü, katman sayısı, sembol katmanının türü (düz dolgu, tarama, yazı
  tipi işareti ...), deseni (tarama resmi, SVG, yazı tipi karakteri, çizgi ve dolgu biçimi), dolgu ya da kenar
  rengi resmî sembolden farklı. Renkte küçük farklar (kanal başına ``tolerans``, 0-255) sayılmaz; boyutlar
  (ölçek) karşılaştırılmaz;
- bilinmeyen fonksiyon (uyarı): birleşik şemada fonksiyon adı resmî katalogda yok;
- resmî gösterimi yok (not): katmanın stili çiziyor ama resmî stil çizmiyor (kod listesi dışı değer). İkisi de
  çizmiyorsa uyumlu sayılır;
- resmî lejant kullanılmıyor (uyarı): katmandaki kullanımların yarısı ya da çoğu uyumsuz ve stil türü (kural
  tabanlı, kategorili, tek sembol) resmî stilden farklı ya da en az üç kullanım uyumsuz; o zaman tek tek
  bulgu yerine katman başına tek bulgu verilir.

Fonksiyonu seçilmemiş nesneler (tür boş) atlanır: plan denetimi onları ayrıca bildirir. Hızlı çizimdeki katmanda
geçici sade stil değil saklanan tam stil denetlenir. Düzeltme ``resmi_lejanti_uygula``: katmana resmî stili kurar
(birleşikte lejant çizilen türlere daraltılır; hızlı çizimde saklanan tam stil yenilenir).

Saf kısım (sembol özetlerinin karşılaştırılması: renk_farki, sembol_farklari, nesne_karsilastir,
stil_resmi_degil) QGIS'siz sınanır.
"""
from __future__ import annotations

import hashlib

TOLERANS = 8  # renk kanalı başına (0-255) sayılmayan fark
TUR = "lejant uyumu"
EN_COK_AD = 6

UYUMLU, LEJANTSIZ, FARKLI, RESMI_YOK = "uyumlu", "lejantsiz", "farkli", "resmi_yok"


# ---------------------------------------------------------------------------
# Saf karşılaştırma
# ---------------------------------------------------------------------------
def renk_metni(rgba) -> str:
    if rgba is None:
        return "yok"
    r, g, b, a = rgba
    return f"#{r:02x}{g:02x}{b:02x}" + (f" (%{round(a / 2.55)} opak)" if a < 255 else "")


def renk_farki(a, b) -> int:
    """İki (r, g, b, a) rengin kanal başına en büyük farkı; biri yoksa 255, ikisi de yoksa 0. Tamamen saydam iki
    renk (a = 0) aynıdır."""
    if a is None and b is None:
        return 0
    if a is None or b is None:
        return 255
    if a[3] == 0 and b[3] == 0:
        return 0
    return max(abs(int(x) - int(y)) for x, y in zip(a, b))


_SINIF_ADI = {
    "SimpleFill": "düz dolgu", "RasterFill": "resim taraması", "SVGFill": "SVG taraması", "LinePatternFill":
    "çizgi taraması", "PointPatternFill": "nokta taraması", "SimpleLine": "çizgi", "MarkerLine": "işaretli çizgi",
    "SimpleMarker": "işaret", "FontMarker": "yazı tipi işareti", "SvgMarker": "SVG işareti", "CentroidFill":
    "merkez işareti", "GeometryGenerator": "geometri üreteci", "HashLine": "taramalı çizgi",
}


def _sinif(ad) -> str:
    return _SINIF_ADI.get(ad, ad or "?")


def sembol_farklari(gercek, resmi, tolerans: int = TOLERANS, _yol: str = "") -> list:
    """İki sembol özetinin farkları (Türkçe kısa metinler); aynıysa boş liste.

    Özet: {"tur": "alan" | "cizgi" | "nokta", "opaklik": 0-1, "katmanlar": [{"sinif", "renk", "kenar", "desen",
    "alt"}]}; renkler (r, g, b, a) ya da None, "alt" alt sembolün özeti ya da None."""
    if gercek is None or resmi is None:
        return [] if gercek is resmi else [f"{_yol}sembol yok"]
    out = []
    if gercek.get("tur") != resmi.get("tur"):
        return [f"{_yol}sembol türü {gercek.get('tur')} (resmî {resmi.get('tur')})"]
    if abs(float(gercek.get("opaklik", 1.0)) - float(resmi.get("opaklik", 1.0))) * 255 > tolerans:
        out.append(f"{_yol}opaklık %{round(100 * gercek.get('opaklik', 1.0))} (resmî %{round(100 * resmi.get('opaklik', 1.0))})")
    gk, rk = gercek.get("katmanlar", []), resmi.get("katmanlar", [])
    if len(gk) != len(rk):
        out.append(f"{_yol}{len(gk)} sembol katmanı (resmî {len(rk)}: "
                   f"{', '.join(_sinif(k.get('sinif')) for k in rk) or '-'})")
        return out
    for i, (g, r) in enumerate(zip(gk, rk), 1):
        yer = f"{_yol}{i}. katman: " if len(rk) > 1 else _yol
        if g.get("sinif") != r.get("sinif"):
            out.append(f"{yer}{_sinif(g.get('sinif'))} (resmî {_sinif(r.get('sinif'))})")
            continue
        if renk_farki(g.get("renk"), r.get("renk")) > tolerans:
            out.append(f"{yer}renk {renk_metni(g.get('renk'))} (resmî {renk_metni(r.get('renk'))})")
        if renk_farki(g.get("kenar"), r.get("kenar")) > tolerans:
            out.append(f"{yer}kenar rengi {renk_metni(g.get('kenar'))} (resmî {renk_metni(r.get('kenar'))})")
        if g.get("desen") != r.get("desen"):
            out.append(f"{yer}desen ({_sinif(g.get('sinif'))}) resmî desenden farklı")
        if g.get("alt") is not None or r.get("alt") is not None:
            out.extend(sembol_farklari(g.get("alt"), r.get("alt"), tolerans, f"{yer}alt sembol, "))
    return out


def nesne_karsilastir(gercek: list, resmi: list, lejantta: bool = True, tolerans: int = TOLERANS) -> tuple:
    """Bir nesnenin katman stilindeki ve resmî stildeki sembol özetleri -> (durum, farklar).

    durum: RESMI_YOK (katman stili çiziyor, resmî stil çizmiyor), LEJANTSIZ (katman stili çizmiyor ya da lejantta adı yok), FARKLI
    (semboller farklı; farklar listesi dolu) ya da UYUMLU."""
    if not resmi:
        return (RESMI_YOK if gercek else UYUMLU), []
    if not gercek or not lejantta:
        return LEJANTSIZ, []
    if len(gercek) != len(resmi):
        return FARKLI, [f"{len(gercek)} sembolle çiziliyor (resmî {len(resmi)})"]
    farklar = []
    for g, r in zip(gercek, resmi):
        farklar.extend(sembol_farklari(g, r, tolerans))
    return (FARKLI, farklar) if farklar else (UYUMLU, [])


def stil_resmi_degil(durumlar: list, tur_farkli: bool) -> bool:
    """Katman resmî lejantı hiç kullanmıyor mu: kullanımların (durum listesi; RESMI_YOK sayılmaz) yarısı ya da
    çoğu uyumsuz ve ya stil türü resmîden farklı ya da en az üç kullanım uyumsuz."""
    sayilan = [d for d in durumlar if d != RESMI_YOK]
    uyumsuz = sum(1 for d in sayilan if d in (LEJANTSIZ, FARKLI))
    return bool(sayilan) and uyumsuz * 2 >= len(sayilan) and (tur_farkli or uyumsuz >= 3)


def _adlar(adlar) -> str:
    adlar = sorted({a for a in adlar if a})
    metin = ", ".join(adlar[:EN_COK_AD])
    return metin + (f" ve {len(adlar) - EN_COK_AD} kullanım daha" if len(adlar) > EN_COK_AD else "")


# ---------------------------------------------------------------------------
# QGIS: sembol özeti ve resmî stil
# ---------------------------------------------------------------------------
_DESEN_ANAHTARLARI = ("imageFile", "svgFile", "name", "chr", "font", "font_family", "style", "outline_style",
                      "line_style", "use_custom_dash", "customdash", "joinstyle", "angle", "coloring_mode",
                      "geometryModifier", "SymbolType", "placement", "placements")


def _rgba(renk):
    if renk is None or not renk.isValid():
        return None
    return (renk.red(), renk.green(), renk.blue(), renk.alpha())


def _desen(sl) -> str:
    """Sembol katmanının biçimini belirleyen özellikler (renk ve boyut dışı: aralık ve boyutlar plan ölçeğiyle
    değişir); uzun değerler (gömülü resim) özetlenir."""
    try:
        ozellik = sl.properties()
    except Exception:  # noqa: BLE001 - özelliği okunamayan katman: desen boş sayılır
        return ""
    parcalar = []
    for anahtar in _DESEN_ANAHTARLARI:
        if anahtar == "customdash" and str(ozellik.get("use_custom_dash", "0")) in ("0", "false", ""):
            continue  # özel kesik çizgi kapalı: değeri (0 ya da NULL) önemsiz
        if anahtar in ozellik:
            v = str(ozellik[anahtar])
            if len(v) > 64:
                v = hashlib.blake2b(v.encode("utf-8"), digest_size=8).hexdigest()
            parcalar.append(f"{anahtar}={v}")
    return ";".join(parcalar)


def sembol_ozeti(sembol) -> dict | None:
    """QgsSymbol -> saf özet (sembol_farklari'nın girdisi). Kapalı sembol katmanları sayılmaz."""
    if sembol is None:
        return None
    from qgis.core import Qgis
    tur = {Qgis.SymbolType.Fill: "alan", Qgis.SymbolType.Line: "cizgi", Qgis.SymbolType.Marker: "nokta"}.get(
        sembol.type(), "diger")
    katmanlar = []
    for i in range(sembol.symbolLayerCount()):
        sl = sembol.symbolLayer(i)
        if sl is None or not sl.enabled():
            continue
        kenar = sl.strokeColor() if hasattr(sl, "strokeColor") else None
        if kenar is not None and kenar.isValid() and sl.layerType() in ("SimpleFill", "SimpleMarker"):
            # Kenarı çizilmeyen dolgu ve işaretin kenar rengi önemsizdir.
            stil = str(sl.properties().get("outline_style", "solid"))
            if stil == "no":
                kenar = None
        elif sl.layerType() not in ("SimpleFill", "SimpleMarker", "FontMarker"):
            kenar = None
        katmanlar.append({"sinif": sl.layerType(), "renk": _rgba(sl.color()), "kenar": _rgba(kenar),
                          "desen": _desen(sl), "alt": sembol_ozeti(sl.subSymbol())})
    return {"tur": tur, "opaklik": round(float(sembol.opacity()), 3), "katmanlar": katmanlar}


def _plan_olcegi(katman) -> int:
    from .plan_olcegi import katman_olcegi
    try:
        return int(katman_olcegi(katman))
    except Exception:  # noqa: BLE001 - ölçek okunamazsa NİP ölçeği
        return 5000


def resmi_renderer(katman):
    """Katmanın resmî stili (yeni renderer) ya da None (plan katmanı değil ya da SLD'si yok)."""
    from qgis.core import Qgis, QgsSingleSymbolRenderer, QgsVectorLayer

    from .nip_birlesik import SINIF_PROPERTY, tam_renderer
    from .nip_workspace import MPYY_TYPE_PROPERTY, apply_sld_to_layer, yedek_sembol
    olcek = _plan_olcegi(katman)
    sinif = katman.customProperty(SINIF_PROPERTY)
    if sinif:
        return tam_renderer(str(sinif), olcek=olcek).clone()
    tur = katman.customProperty(MPYY_TYPE_PROPERTY)
    if not tur:
        return None
    anahtar = (str(tur), olcek, katman.geometryType())
    if anahtar not in _RESMI_ONBELLEK:
        geom = {Qgis.GeometryType.Point: "MultiPoint", Qgis.GeometryType.Line: "MultiLineString"}.get(
            katman.geometryType(), "MultiPolygon")
        mem = QgsVectorLayer(f"{geom}?crs={katman.crs().authid() or 'EPSG:5253'}", str(tur), "memory")
        mem.dataProvider().addAttributes(katman.fields().toList())
        mem.updateFields()
        # Veritabanı kurulurken olduğu gibi: SLD yüklenemezse yedek sembol; Yolorta'ya yol genişlik sembolü.
        if not apply_sld_to_layer(mem, str(tur), olcek=olcek) or mem.renderer() is None:
            ad = {Qgis.GeometryType.Point: "Point", Qgis.GeometryType.Line: "LineString"}.get(
                katman.geometryType(), "Polygon")
            mem.setRenderer(QgsSingleSymbolRenderer(yedek_sembol(ad)))
        if str(tur) == "Yolorta":
            from .yol_genislik_sembolu import sembol_kurali_ekle
            sembol_kurali_ekle(mem, olcek=olcek)
        _RESMI_ONBELLEK[anahtar] = mem.renderer().clone()
    return _RESMI_ONBELLEK[anahtar].clone()


_RESMI_ONBELLEK: dict = {}


def katman_renderer(katman):
    """Katmanın denetlenecek stili: hızlı çizimde saklanan tam stil, değilse katmanın stili."""
    from .hizli_cizim import RENDERER_OZELLIGI, _renderer_yukle, acik_mi
    if acik_mi(katman):
        saklanan = _renderer_yukle(katman.customProperty(RENDERER_OZELLIGI) or "")
        if saklanan is not None:
            return saklanan
    r = katman.renderer()
    return r.clone() if r is not None else None


class _Cizici:
    """Bir renderer'ı nesne nesne sembolletir (çizmeden)."""

    def __init__(self, renderer, katman, olcek):
        from qgis.core import QgsExpressionContextUtils, QgsRenderContext
        self.r = renderer
        self.ctx = QgsRenderContext()
        self.ctx.setRendererScale(float(olcek))
        self.ctx.expressionContext().appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(katman))
        self.basladi = False
        if renderer is not None:
            renderer.startRender(self.ctx, katman.fields())
            self.basladi = True
            self.etiketler = {o.ruleKey(): (o.label() or "").strip() for o in renderer.legendSymbolItems()}

    def alanlar(self) -> set:
        return set(self.r.usedAttributes(self.ctx)) if self.r is not None else set()

    def sembolle(self, f) -> tuple:
        """(sembol özetleri, lejantta satırı var mı, lejant adı)."""
        if self.r is None:
            return [], False, ""
        self.ctx.expressionContext().setFeature(f)
        semboller = [sembol_ozeti(s) for s in self.r.originalSymbolsForFeature(f, self.ctx)]
        anahtarlar = self.r.legendKeysForFeature(f, self.ctx)
        adlar = [self.etiketler.get(k, "") for k in anahtarlar]
        ad = next((a for a in reversed(adlar) if a), "")
        return semboller, bool(anahtarlar), ad

    def bitir(self):
        if self.basladi:
            self.r.stopRender(self.ctx)
            self.basladi = False


def _katalog_adlari(sinif: str) -> set:
    from .nip_birlesik import katalog_satirlari
    return {s["fonksiyon"] for s in katalog_satirlari() if s["geometri"] == sinif}


def katman_denetimi(katman, tolerans: int = TOLERANS) -> list:
    """Bir plan katmanının lejant uyumu bulguları (plan_denetimi.bulgu yapısında)."""
    from qgis.core import QgsFeatureRequest

    from .nip_birlesik import SINIF_PROPERTY, TUR as TUR_ALANI
    from .plan_denetimi import NOT, UYARI, bulgu
    if katman.featureCount() == 0:
        return []
    resmi = resmi_renderer(katman)
    if resmi is None:
        return []
    if katman.customProperty(SINIF_PROPERTY):
        # Birleşik katmanın lejantı çizilen türlere göre yarım saniye gecikmeyle daraltılır (lejanti_izle); yeni
        # çizilen türün kuralı henüz eklenmediyse eklentinin kendi daraltması önce yapılır (bulgu olmaz).
        from .nip_birlesik import lejant_daralt, lejant_eksik_mi
        if lejant_eksik_mi(katman):
            lejant_daralt(katman)
    gercek = katman_renderer(katman)
    olcek = _plan_olcegi(katman)
    sinif = katman.customProperty(SINIF_PROPERTY)
    alanlar = katman.fields()
    ti = alanlar.indexOf(TUR_ALANI) if sinif else -1
    fi = alanlar.indexOf("fonksiyon")
    c_g, c_r = _Cizici(gercek, katman, olcek), _Cizici(resmi, katman, olcek)
    try:
        okunan = (c_g.alanlar() | c_r.alanlar()) - {"Kontrol"}
        if fi >= 0:
            okunan.add("fonksiyon")
        istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry)
        istek.setSubsetOfAttributes([a for a in okunan if alanlar.indexOf(a) >= 0], alanlar)
        sirali = [alanlar.indexOf(a) for a in sorted(okunan) if alanlar.indexOf(a) >= 0]
        gruplar = {}  # değer anahtarı -> [temsilci nesne, fid listesi]
        for f in katman.getFeatures(istek):
            if ti >= 0 and _bos(f.attribute(ti)):
                continue  # fonksiyonu seçilmemiş: plan denetimi ayrıca bildirir
            anahtar = tuple(str(f.attribute(i)) for i in sirali)
            kayit = gruplar.setdefault(anahtar, [f, []])
            kayit[1].append(f.id())
        sonuclar = {}  # (durum, kullanım adı) -> [fidler, farklar]
        bilinmeyen = {}
        durumlar = []  # değer birleşimi başına durum
        katalog = _katalog_adlari(str(sinif)) if sinif and fi >= 0 else None
        for f, fidler in gruplar.values():
            g_sem, g_satir, g_ad = c_g.sembolle(f)
            r_sem, _r_satir, r_ad = c_r.sembolle(f)
            # Lejant satırı adsızsa (resmî satır adlıyken) lejantta yok sayılır.
            lejantta = g_satir and (bool(g_ad) or not r_ad)
            fonk = str(f.attribute(fi)) if fi >= 0 and not _bos(f.attribute(fi)) else ""
            ad = fonk or r_ad or katman.name()
            if katalog is not None and fonk and fonk not in katalog:
                bilinmeyen.setdefault(fonk, []).extend(fidler)
            durum, farklar = nesne_karsilastir(g_sem, r_sem, lejantta, tolerans)
            durumlar.append(durum)
            if durum == UYUMLU:
                continue
            kayit = sonuclar.setdefault((durum, ad), [[], []])
            kayit[0].extend(fidler)
            for fark in farklar:
                if fark not in kayit[1]:
                    kayit[1].append(fark)
    finally:
        c_g.bitir()
        c_r.bitir()
    out = []
    for fonk, fidler in sorted(bilinmeyen.items()):
        out.append(bulgu(UYARI, TUR, katman, fidler, f"Bilinmeyen fonksiyon '{fonk}': resmî MPYY kataloğunda yok, "
                         "resmî gösterimi tanımsız. Adayı seçip 'Seçili adalara fonksiyon ver' ile katalogdan "
                         "fonksiyon verin."))
    tur_farkli = gercek is None or gercek.type() != resmi.type()
    if stil_resmi_degil(durumlar, tur_farkli):
        uyumsuz = {a: v for (d, a), v in sonuclar.items() if d in (LEJANTSIZ, FARKLI)}
        fidler = [fid for v in uyumsuz.values() for fid in v[0]]
        ornek = [f"{a}: {v[1][0]}" for a, v in sorted(uyumsuz.items()) if v[1]][:2]
        out.append(bulgu(UYARI, TUR, katman, fidler,
                         f"{katman.name()} katmanı resmî MPYY lejantını kullanmıyor: {len(uyumsuz)} kullanımın "
                         f"gösterimi resmî gösterimden farklı ya da lejantta yok ({_adlar(uyumsuz)})."
                         + (f" Örnek: {'; '.join(ornek)}." if ornek else "")
                         + " Denetim penceresindeki 'Resmî lejantı uygula' resmî stili kurar."))
        sonuclar = {k: v for k, v in sonuclar.items() if k[0] == RESMI_YOK}
    for (durum, ad), (fidler, farklar) in sorted(sonuclar.items(), key=lambda t: (t[0][0], t[0][1])):
        if durum == LEJANTSIZ:
            out.append(bulgu(UYARI, TUR, katman, fidler, f"'{ad}' kullanımı katmanın lejantında yok: stil bu "
                             f"nesneleri çizmiyor ya da lejant satırı adsız ({len(fidler)} nesne). Resmî lejantı "
                             "uygulayın."))
        elif durum == FARKLI:
            out.append(bulgu(UYARI, TUR, katman, fidler, f"'{ad}' gösterimi resmî MPYY gösteriminden farklı: "
                             f"{'; '.join(farklar[:4])}" + (" ..." if len(farklar) > 4 else "") + "."))
        else:
            out.append(bulgu(NOT, TUR, katman, fidler, f"'{ad}' için resmî gösterim yok: resmî stil bu "
                             "değerleri çizmiyor (kod listesi dışı değer olabilir)."))
    return out


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def lejant_denetimi(project=None, katmanlar=None, tolerans: int | None = None) -> list:
    """Plan katmanlarının (birleşik alan, çizgi, nokta; resmî şemada MPYY türü işaretli katmanlar) lejant uyumu
    bulguları. ``tolerans``: renk kanalı başına sayılmayan fark (verilmezse plan denetimi eşiği)."""
    from qgis.core import QgsProject

    from .hizli_cizim import plan_katmanlari
    project = project or QgsProject.instance()
    if tolerans is None:
        from .plan_denetimi import esikler
        tolerans = int(esikler().get("lejant_tolerans", TOLERANS))
    out = []
    for katman in (katmanlar if katmanlar is not None else plan_katmanlari(project)):
        out.extend(katman_denetimi(katman, tolerans))
    return out


def resmi_lejanti_uygula(katmanlar) -> int:
    """Katmanlara resmî stili kurar; kurulan katman sayısı. Birleşik katmanda lejant çizilen türlere daraltılır;
    hızlı çizimdeki katmanda sade stile dokunulmaz, saklanan tam stil resmî stil olur."""
    from .hizli_cizim import RENDERER_OZELLIGI, _xml, acik_mi
    from .nip_birlesik import SINIF_PROPERTY, lejant_daralt
    sayi = 0
    for katman in katmanlar:
        if katman is None:
            continue
        r = resmi_renderer(katman)
        if r is None:
            continue
        if acik_mi(katman):
            katman.setCustomProperty(RENDERER_OZELLIGI, _xml(r))
        else:
            katman.setRenderer(r)
            katman.triggerRepaint()
        if katman.customProperty(SINIF_PROPERTY):
            lejant_daralt(katman)
        sayi += 1
    return sayi


__all__ = ["lejant_denetimi", "katman_denetimi", "resmi_lejanti_uygula", "resmi_renderer", "sembol_ozeti",
           "renk_farki", "sembol_farklari", "nesne_karsilastir", "stil_resmi_degil", "TUR", "TOLERANS"]

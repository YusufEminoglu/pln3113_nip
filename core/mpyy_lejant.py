# -*- coding: utf-8 -*-
"""MPYY 1.1.7 uyumlu lejant: birleşik planın sunum görünümü (isteğe bağlı araç).

Birleşik şemada plan üç katmandır (alan, çizgi, nokta); stil e-Plan SLD'lerinin MPYY nesne türü kuralları
altında birleşimidir, lejant türlere göre düz bir listedir. Bu araç lejantı fonksiyon formundaki seçim
zinciriyle kurar: üst konu grubu > alt sınıf > plan fonksiyonu (Ek-1e kataloğu).

- Katman ağacının en üstüne "MPYY 1.1.7 Lejantı" grubu açılır; her üst konu grubu bir grup, her alt sınıf
  o grubun altında bir katmandır (alt sınıfta birden çok geometri varsa alt sınıf grubu ve geometri başına
  katman). Katmanın lejantı yalnız o alt sınıfın planda çizilmiş fonksiyonlarıdır.
- Sunum katmanları aynı GeoPackage tablosunun süzgeçli ("fonksiyon" IN ...) ve salt okunur görünümleridir:
  veri kopyalanmaz, üç birleşik katman ve veritabanı değişmez. İşaretlidir (SUNUM_PROPERTY); eklentinin
  plan araçları, sürükle-bırak düzeni ve form onarımı onları plan katmanı saymaz.
- Sunum açıkken üç plan katmanı gizlenir; katman sırası nokta, çizgi, alan olur (çizgi ve noktalar alanların
  üstünde; alanlarda SINIRLAR grubu, ör. plan onama sınırı, öbür alanların üstünde). "MPYY lejantını kaldır" grubu
  siler, görünürlüğü ve katman sırasını eski haline getirir.
- Pafta üretimi sunum grubu görünürken lejantı aynı ağaçla kurar (core/pafta.py).

Sunum o anki planın görüntüsüdür: yeni fonksiyon çizilirse araç yeniden çalıştırılır (grup yenilenir).
"""
from __future__ import annotations

import json

from qgis.core import (
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRenderer,
    QgsFeatureRequest,
    QgsLayerTreeGroup,
    QgsLayerTreeLayer,
    QgsProject,
    QgsReadWriteContext,
    QgsRenderContext,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtXml import QDomDocument

from .nip_birlesik import ALT, FONK, SINIFLAR, SUNUM_PROPERTY, UST, birlesik_katman, katalog_satirlari

GRUP_ADI = "MPYY 1.1.7 Lejantı"
GIZLENEN_OZELLIGI = "nip/mpyy_lejanti_gizlenen"  # sunumun gizlediği plan katmanlarının kimlikleri
SIRA_OZELLIGI = "nip/mpyy_lejanti_sira"  # sunumdan önceki özel katman sırası
UST_OZELLIGI = "nip/mpyy_lejanti_ust"  # sunum katmanının üst konu grubu
SINIR_UST = "SINIRLAR"
DIGER_UST = "DİĞER"
DIGER_ALT = "KATALOGDA OLMAYAN FONKSİYONLAR"
#: Çizim sırası: noktalar ve çizgiler alanların üstünde.
SINIF_SIRASI = ("nokta", "cizgi", "alan")


# ---------------------------------------------------------------------------
# Lejant ağacı
# ---------------------------------------------------------------------------
def _katalog_sirasi() -> tuple[dict, dict, dict]:
    """(üst grup sırası, (üst, alt) sırası, fonksiyon|sınıf -> (üst, alt)) Ek-1e kataloğunun sırasıyla."""
    ust_sira, alt_sira, eslesme = {}, {}, {}
    for s in katalog_satirlari():
        ust, alt = s["detay_sinifi"] or DIGER_UST, s["detay_alt_sinifi"] or DIGER_ALT
        ust_sira.setdefault(ust, len(ust_sira))
        alt_sira.setdefault((ust, alt), len(alt_sira))
        eslesme.setdefault(s["anahtar"], (ust, alt))
    return ust_sira, alt_sira, eslesme


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def lejant_agaci(katmanlar: dict) -> tuple[list, int]:
    """Planda çizilmiş fonksiyonların üst grup > alt sınıf > sınıf ağacı ve fonksiyonu seçilmemiş nesne sayısı.

    katmanlar: {sınıf: birleşik katman}. Fonksiyonun grubu ve alt sınıfı katalogdan okunur; katalogda yoksa
    nesnenin kendi üst grup ve alt sınıf değerleri, o da yoksa DİĞER. Dönüş:
    ([(üst, [(alt, {sınıf: [fonksiyon, ...]})])], seçilmemiş sayısı), katalog sırasıyla.
    """
    ust_sira, alt_sira, eslesme = _katalog_sirasi()
    agac: dict = {}
    secilmemis = 0
    for sinif, lyr in katmanlar.items():
        fields = lyr.fields()
        adlar = [a for a in (FONK, UST, ALT) if fields.indexFromName(a) >= 0]
        if FONK not in adlar:
            continue
        req = QgsFeatureRequest().setSubsetOfAttributes(adlar, fields)
        req.setFlags(req.flags() | QgsFeatureRequest.Flag.NoGeometry)
        gorulen = set()
        for f in lyr.getFeatures(req):
            fonk = f.attribute(FONK)
            if _bos(fonk):
                secilmemis += 1
                continue
            fonk = str(fonk)
            if fonk in gorulen:
                continue
            gorulen.add(fonk)
            yer = eslesme.get(f"{fonk}|{sinif}")
            if yer is None:
                ust = f.attribute(UST) if UST in adlar else None
                alt = f.attribute(ALT) if ALT in adlar else None
                yer = (DIGER_UST if _bos(ust) else str(ust), DIGER_ALT if _bos(alt) else str(alt))
            agac.setdefault(yer[0], {}).setdefault(yer[1], {}).setdefault(sinif, []).append(fonk)
    son = len(ust_sira) + len(alt_sira)
    sonuc = []
    for ust in sorted(agac, key=lambda u: (ust_sira.get(u, son), u)):
        altlar = agac[ust]
        sirali = sorted(altlar, key=lambda a: (alt_sira.get((ust, a), son), a))
        sonuc.append((ust, [(alt, {s: altlar[alt][s] for s in SINIF_SIRASI if s in altlar[alt]}) for alt in sirali]))
    return sonuc, secilmemis


# ---------------------------------------------------------------------------
# Sunum katmanının stili
# ---------------------------------------------------------------------------
def _ve(suzgecler: list) -> str:
    return " AND ".join(f"({s})" for s in suzgecler) if suzgecler else ""


def _xml_kurallari_duzle(dugum, ata: list, kullanilan: set, hedef, semboller: set) -> None:
    """<rule> ağacını tek düzeyli olarak hedef <rules> altına düzler (ata süzgeçleri birleşir)."""
    c = dugum.firstChildElement("rule")
    while not c.isNull():
        if c.attribute("checkstate", "1") != "0":
            filtre = c.attribute("filter", "")
            if filtre.upper() == "ELSE":
                filtre = ""
            suz = ata + [filtre] if filtre else ata
            if c.hasAttribute("symbol") and c.attribute("key") in kullanilan:
                tek = c.cloneNode(False).toElement()  # sembol, ölçek aralığı ve etiket aynı; alt kurallar yok
                ve_metin = _ve(suz)
                if ve_metin:
                    tek.setAttribute("filter", ve_metin)
                else:
                    tek.removeAttribute("filter")
                hedef.appendChild(tek)
                semboller.add(tek.attribute("symbol"))
            _xml_kurallari_duzle(c, suz, kullanilan, hedef, semboller)
        c = c.nextSiblingElement("rule")


def duz_renderer(tam: QgsRuleBasedRenderer, katman: QgsVectorLayer) -> QgsRuleBasedRenderer:
    """Tam stilin yalnız katmandaki nesnelerin kullandığı sembollü kuralları, tek düzeyde (ata süzgeçleri
    kurala katılır). Lejant tür başlığı olmadan doğrudan fonksiyonları gösterir; çizim aynıdır.

    Düzleştirme XML (save -> DOM -> QgsFeatureRenderer.load) üzerinden yapılır: Python'dan kurulan
    QgsRuleBasedRenderer.Rule nesneleri SIP alt sınıfı (sipQgsRuleBasedRenderer_Rule) üretir; C++
    ~Rule() sanal olmadığından renderer silinince SIP haberdar olmaz ve Python çöp toplayıcısı daha
    sonra serbest bırakılmış adresteki sipPySelf (+0x78) alanına 0 yazarak yığını bozar."""
    r = tam.clone()  # kural anahtarları korunur
    ctx = QgsRenderContext()
    ctx.setExpressionContext(QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(katman)))
    kullanilan = set()
    r.startRender(ctx, katman.fields())
    try:
        for f in katman.getFeatures():
            ctx.expressionContext().setFeature(f)
            kullanilan.update(r.legendKeysForFeature(f, ctx))
    finally:
        r.stopRender(ctx)
    doc = QDomDocument()
    rw = QgsReadWriteContext()
    elem = r.save(doc, rw)
    doc.appendChild(elem)
    eski_kurallar = elem.firstChildElement("rules")
    yeni_kurallar = doc.createElement("rules")
    if eski_kurallar.hasAttribute("key"):
        yeni_kurallar.setAttribute("key", eski_kurallar.attribute("key"))
    semboller: set = set()
    _xml_kurallari_duzle(eski_kurallar, [], kullanilan, yeni_kurallar, semboller)
    elem.replaceChild(yeni_kurallar, eski_kurallar)
    sembol_grubu = elem.firstChildElement("symbols")
    if not sembol_grubu.isNull():
        s = sembol_grubu.firstChildElement("symbol")
        while not s.isNull():
            sonraki = s.nextSiblingElement("symbol")
            if s.attribute("name") not in semboller:
                sembol_grubu.removeChild(s)
            s = sonraki
    return QgsFeatureRenderer.load(elem, rw)


def _fonksiyon_suzgeci(fonksiyonlar: list) -> str:
    return f"\"{FONK}\" IN ({', '.join(QgsExpression.quotedString(f) for f in fonksiyonlar)})"


def _sunum_katmani(asil: QgsVectorLayer, sinif: str, ad: str, fonksiyonlar: list) -> QgsVectorLayer:
    from .nip_birlesik import tam_renderer
    from .nip_checks import _is_expression_origin
    from .plan_olcegi import katman_olcegi
    secenek = QgsVectorLayer.LayerOptions()
    secenek.loadDefaultStyle = False  # GeoPackage'taki varsayılan stil (form, plan özellikleri) gelmez
    lyr = QgsVectorLayer(asil.source(), ad, asil.providerType(), secenek)
    lyr.setCustomProperty(SUNUM_PROPERTY, sinif)  # eklenmeden önce: layerWasAdded yuvaları atlar
    lyr.setSubsetString(_fonksiyon_suzgeci(fonksiyonlar))
    lyr.setCrs(asil.crs())
    fields = asil.fields()
    for i in range(fields.count()):  # etiket ve süzgeçlerin okuduğu sanal alanlar
        if _is_expression_origin(fields.fieldOrigin(i)) and lyr.fields().indexFromName(fields.at(i).name()) < 0:
            lyr.addExpressionField(asil.expressionField(i), fields.at(i))
    lyr.setRenderer(duz_renderer(tam_renderer(sinif, katman_olcegi(asil)), lyr))
    if asil.labeling() is not None:
        lyr.setLabeling(asil.labeling().clone())
        lyr.setLabelsEnabled(asil.labelsEnabled())
    lyr.setReadOnly(True)
    return lyr


# ---------------------------------------------------------------------------
# Oluşturma ve kaldırma
# ---------------------------------------------------------------------------
def sunum_grubu(project: QgsProject | None = None) -> QgsLayerTreeGroup | None:
    project = project or QgsProject.instance()
    for dugum in project.layerTreeRoot().children():
        if isinstance(dugum, QgsLayerTreeGroup) and dugum.customProperty(SUNUM_PROPERTY) == "grup":
            return dugum
    return None


def sunum_katmani_mi(layer) -> bool:
    return isinstance(layer, QgsVectorLayer) and bool(layer.customProperty(SUNUM_PROPERTY))


def mpyy_lejanti_kaldir(project: QgsProject | None = None) -> bool:
    """Sunum grubunu ve katmanlarını kaldırır; plan katmanlarının görünürlüğü ve katman sırası eski haline
    döner. Grup yoksa False."""
    project = project or QgsProject.instance()
    kok = project.layerTreeRoot()
    grup = sunum_grubu(project)
    if grup is None:
        return False
    gizlenen = json.loads(grup.customProperty(GIZLENEN_OZELLIGI, "[]") or "[]")
    sira = json.loads(grup.customProperty(SIRA_OZELLIGI, "null") or "null")
    kimlikler = [d.layerId() for d in grup.findLayers()]
    kok.removeChildNode(grup)
    project.removeMapLayers([k for k in kimlikler if project.mapLayer(k) is not None])
    for lid in gizlenen:
        dugum = kok.findLayer(lid)
        if dugum is not None:
            dugum.setItemVisibilityChecked(True)
    if isinstance(sira, dict):
        if sira.get("ozel"):
            katmanlar = [project.mapLayer(k) for k in sira.get("sira", [])]
            kok.setCustomLayerOrder([k for k in katmanlar if k is not None])
            kok.setHasCustomLayerOrder(True)
        else:
            kok.setHasCustomLayerOrder(False)
    return True


def mpyy_lejanti_olustur(project: QgsProject | None = None) -> dict:
    """Birleşik planın MPYY 1.1.7 lejantını (üst konu grubu > alt sınıf > fonksiyon) sunum grubu olarak kurar;
    grup varsa yenilenir. Dönüş: {"ust", "alt", "katman", "fonksiyon", "secilmemis"} sayıları."""
    project = project or QgsProject.instance()
    katmanlar = {s: birlesik_katman(s, project) for s in SINIF_SIRASI}
    katmanlar = {s: k for s, k in katmanlar.items() if k is not None and k.isValid()}
    if not katmanlar:
        raise ValueError("Birleşik plan katmanı (Alanlar, Çizgiler, Noktalar) bulunamadı. Önce Veritabanı "
                         "sayfasından birleşik plan veritabanını açın.")
    if any(k.isEditable() and k.isModified() for k in katmanlar.values()):
        raise ValueError("Planın kaydedilmemiş düzenlemeleri var. MPYY lejantı kaydedilmiş planı gösterir; "
                         "önce düzenlemeleri kaydedin.")
    agac, secilmemis = lejant_agaci(katmanlar)
    if not agac:
        raise ValueError("Planda plan fonksiyonu atanmış nesne yok; lejant kurulacak bir şey bulunamadı.")
    mpyy_lejanti_kaldir(project)

    kok = project.layerTreeRoot()
    onceki_sira = {"ozel": kok.hasCustomLayerOrder(), "sira": [k.id() for k in kok.customLayerOrder()]}
    grup = kok.insertGroup(0, GRUP_ADI)
    grup.setCustomProperty(SUNUM_PROPERTY, "grup")
    grup.setCustomProperty(SIRA_OZELLIGI, json.dumps(onceki_sira))
    eklenen = {s: [] for s in SINIF_SIRASI}
    sayac = {"ust": 0, "alt": 0, "katman": 0, "fonksiyon": 0, "secilmemis": secilmemis}
    for ust, altlar in agac:
        g_ust = grup.addGroup(ust)
        g_ust.setCustomProperty(SUNUM_PROPERTY, "ust")
        sayac["ust"] += 1
        for alt, siniflar in altlar:
            sayac["alt"] += 1
            if len(siniflar) == 1:
                hedef, adlar = g_ust, {s: alt for s in siniflar}
            else:  # alt sınıfta birden çok geometri (ör. KARAYOLLARI: platform alanı ve yol aksı)
                hedef = g_ust.addGroup(alt)
                hedef.setCustomProperty(SUNUM_PROPERTY, "alt")
                adlar = {s: SINIFLAR[s]["ad"] for s in siniflar}
            for sinif, fonksiyonlar in siniflar.items():
                lyr = _sunum_katmani(katmanlar[sinif], sinif, adlar[sinif], fonksiyonlar)
                lyr.setCustomProperty(UST_OZELLIGI, ust)
                project.addMapLayer(lyr, False)
                dugum = hedef.addLayer(lyr)
                dugum.setExpanded(True)
                eklenen[sinif].append(lyr)
                sayac["katman"] += 1
                sayac["fonksiyon"] += len(fonksiyonlar)

    gizlenen = []
    for lyr in katmanlar.values():
        dugum = kok.findLayer(lyr.id())
        if dugum is not None and dugum.itemVisibilityChecked():
            dugum.setItemVisibilityChecked(False)
            gizlenen.append(lyr.id())
    grup.setCustomProperty(GIZLENEN_OZELLIGI, json.dumps(gizlenen))

    # Grupların sırası katalog sırasıdır; çizimde noktalar ve çizgiler alanların üstünde kalmalı. Alanlarda statüler
    # adaların üstünde, sınır ya da seyrek taramayla çizilen statü (plan onama sınırı, sit alanı ...) en üstte
    # (birleşik alan stilinin çizim sırası, nip_birlesik.alan_kademesi); kademe içinde katalog sırası.
    eklenen["alan"].sort(key=lambda k: (-_katman_kademesi(k), k.customProperty(UST_OZELLIGI) != SINIR_UST))
    sunum = [lyr for s in SINIF_SIRASI for lyr in eklenen[s]]
    kimlik = {lyr.id() for lyr in sunum}
    kok.setCustomLayerOrder(sunum + [k for k in kok.layerOrder() if k.id() not in kimlik])
    kok.setHasCustomLayerOrder(True)
    return sayac


def _katman_kademesi(lyr) -> int:
    """Sunum katmanındaki türlerin en yüksek çizim kademesi (0 ada, 1 opak statü, 2 sınır statüsü)."""
    from .nip_birlesik import TUR, alan_kademesi
    alanlar = lyr.fields()
    if alanlar.indexFromName(TUR) < 0:
        return 0
    req = QgsFeatureRequest().setSubsetOfAttributes([TUR], alanlar)
    req.setFlags(req.flags() | QgsFeatureRequest.Flag.NoGeometry)
    return max((alan_kademesi(f.attribute(TUR)) for f in lyr.getFeatures(req)), default=0)


# ---------------------------------------------------------------------------
# Pafta lejantı
# ---------------------------------------------------------------------------
def lejant_agacina_ekle(hedef: QgsLayerTreeGroup, grup: QgsLayerTreeGroup) -> list:
    """Sunum grubunun görünen düğümlerini (en üst grup olmadan) yazdırma düzeni lejantının ağacına kopyalar.
    Çok geometrili alt sınıfta geometri katmanının başlığı gizlenir, alt sınıf alt başlık olur. Eklenen
    katman kimlikleri."""
    from qgis.core import QgsLegendRenderer, QgsLegendStyle
    eklenen = []

    def kopyala(kaynak, ust):
        for dugum in kaynak.children():
            if not dugum.isVisible():
                continue
            if isinstance(dugum, QgsLayerTreeGroup):
                yeni = ust.addGroup(dugum.name())
                if dugum.customProperty(SUNUM_PROPERTY) == "alt":
                    QgsLegendRenderer.setNodeLegendStyle(yeni, QgsLegendStyle.Style.Subgroup)
                kopyala(dugum, yeni)
                if not yeni.children():
                    ust.removeChildNode(yeni)
            elif isinstance(dugum, QgsLayerTreeLayer) and dugum.layer() is not None:
                yeni = ust.addLayer(dugum.layer())
                if kaynak.customProperty(SUNUM_PROPERTY) == "alt":
                    QgsLegendRenderer.setNodeLegendStyle(yeni, QgsLegendStyle.Style.Hidden)
                eklenen.append(dugum.layerId())

    kopyala(grup, hedef)
    return eklenen


__all__ = ["GRUP_ADI", "lejant_agaci", "lejant_agacina_ekle", "mpyy_lejanti_kaldir",
           "mpyy_lejanti_olustur", "sunum_grubu", "sunum_katmani_mi"]

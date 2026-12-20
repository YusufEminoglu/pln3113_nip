# -*- coding: utf-8 -*-
"""Yol aksı düzenlenince yol ağını ve adaları güncel tutar.

QGIS'in Düğüm Aracı ile bir Yolorta düğümü taşınınca, eklenince ya da silinince, yolun
enkesit alanları değişince ya da bir yol silinince platform, kavşaklar, ada kenarları ve
yollara bağlı adalar akslardan yeniden kurulur. Aks planın iskeletidir; plan kurgusu
düğüm sürükleyerek değiştirilebilir.
"""
from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProject,
    QgsSpatialIndex,
    QgsTask,
    QgsVectorLayerFeatureSource,
)
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal

from ..core.guvenli_dizin import dizine_ekle
from ..core.compat import REQ_NO_GEOMETRY, ozellik_istegi
from ..core.mpyy_road import ENKESIT_ALANLARI as _MOTOR_ENKESIT_ALANLARI

_IZLEME_DISI = [0]
_CALISAN = [0]  # süren yol_agini_guncelle çağrıları
_IZLEYICILER = []  # etkin canlı izleyiciler (zayıf başvuru): uzun işlem başlamadan bekleyen düzenlemeleri kurulur


class izleme_disi:
    """Bu bağlamda yapılan aks değişikliklerini canlı izleyici kurmaz (değişikliği yapan
    araç ağı kendisi kurar: Kavşak / Aks Taşı)."""

    def __enter__(self):
        _IZLEME_DISI[0] += 1
        return self

    def __exit__(self, *_):
        _IZLEME_DISI[0] -= 1
        return False


def _islem_suruyor() -> bool:
    """Bir yol işlemi sürüyor mu: etiketli işlem (tek_islem, yol motoru), ilerleme penceresi, toplu yazım,
    kendi kuran araç (izleme dışı) ya da süren ağ güncellemesi. İlerleme penceresi olay döngüsünü döndürür;
    izleyicinin zamanlayıcısı işlemin ortasında dolarsa ağ işlemin içinde, onun geri alma etiketiyle ikinci kez
    kuruluyordu (işlemin okuduğu ağ eskiyor, bir Ctrl+Z öğrencinin düzenlemesini de geri alıyordu)."""
    from ..core import mpyy_road
    return (mpyy_road._ETIKET[0] is not None or mpyy_road._ILERLEME[0] is not None or mpyy_road._TOPLU[0] > 0
            or _IZLEME_DISI[0] > 0 or _CALISAN[0] > 0)


def bekleyenleri_kur() -> int:
    """Etkin izleyicilerin bekleyen aks düzenlemelerini şimdi kurar: uzun bir yol işlemi (Yol ağını kur,
    kavşak çözümü) güncel ağla başlar, öğrencinin düzenlemesi kendi geri alma adımında kalır (zamanlayıcı
    dolmuş gibi). Bir işlemin içinden çağrılırsa bir şey yapmaz. Dönüş: kuran izleyici sayısı."""
    if _islem_suruyor():
        return 0
    n = 0
    for ref in list(_IZLEYICILER):
        izleyici = ref()
        if izleyici is None:
            _IZLEYICILER.remove(ref)
        elif izleyici._acik and not izleyici._kuruluyor and izleyici._degisen:
            izleyici._zamanlayici.stop()
            izleyici._calistir()
            n += 1
    return n


SINIRDA_KES_OZELLIGI = ("pln3113", "yollari_sinirda_kes")
_TASK_CAN_CANCEL = getattr(getattr(QgsTask, "Flag", QgsTask), "CanCancel")
_AKTIF_AG_GOREVLER = set()


def _yol_katmanlari(project=None):
    """(yolorta, diger) ya da None. PlanSiniri okumaz; yalnız katman başvurularını bulur."""
    from .mpyy_road_tool import MpyyYolCizimAraci
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return None
    return katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"]


def ag_durumu_geometrilerden(akslar: list, iptal_mi=None) -> str | None:
    """Saf geometri denetimi (iş parçacığı güvenli: katman ya da proje okumaz). Boş geometriler atlanır."""
    akslar = [g for g in akslar if g is not None and not g.isEmpty()]
    if not akslar:
        return None
    from ..core.mpyy_road import _kesim_noktalari
    kutular = [g.boundingBox() for g in akslar]
    dizin = QgsSpatialIndex()
    for i, kutu in enumerate(kutular):
        if iptal_mi is not None and (i & 63) == 0 and iptal_mi():
            return None
        dizine_ekle(dizin, i, kutu)
    bolunmemis = 0
    for i, g in enumerate(akslar):
        if iptal_mi is not None and (i & 31) == 0 and iptal_mi():
            return None
        if _kesim_noktalari(g, [akslar[j] for j in dizin.intersects(kutular[i]) if j != i]):
            bolunmemis += 1
    if bolunmemis:
        return f"{bolunmemis} yol aksı kesişimlerde bölünmemiş (eski sürümle çizilmiş)."
    return None


def ag_durumu_kaynagi(project=None) -> tuple:
    """Ana iş parçacığında hızlı ön denetim ve arka plan görevi için iş parçacığı güvenli kaynak.

    Dönüş: ``("sonuc", str | None, damga)`` ya da ``("gorev", (kaynak, istek), damga)``.
    """
    k = _yol_katmanlari(project)
    if k is None:
        return "sonuc", None, None
    yolorta, diger = k
    var_istek = ozellik_istegi([], geometri=False).setLimit(1)
    if next(yolorta.getFeatures(var_istek), None) is None:
        return "sonuc", None, None
    if next(diger.getFeatures(var_istek), None) is None:
        return "sonuc", "Yol aksları var ama yol platformu yok.", None
    alt_yol = getattr(yolorta, "layer", yolorta)
    alt_diger = getattr(diger, "layer", diger)
    kaynak = QgsVectorLayerFeatureSource(alt_yol)
    if hasattr(yolorta, "layer"):
        alanlar = alt_yol.fields()
        istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'Yolorta'")
        if alanlar.indexOf("mpyy_tur") >= 0:
            istek.setSubsetOfAttributes(["mpyy_tur"], alanlar)
        else:
            istek.setNoAttributes()
    else:
        istek = QgsFeatureRequest().setNoAttributes()
    damga = (alt_yol.id(), alt_yol.featureCount(), alt_diger.id(), alt_diger.featureCount())
    return "gorev", (kaynak, istek), damga


class AgDurumuGorevi(QgsTask):
    """Yolorta akslarının kesişim/bölünme taramasını arka plan iş parçacığında yürütür.

    ``QgsVectorLayer`` doğrudan okunmaz; ana iş parçacığında kurulmuş ``QgsVectorLayerFeatureSource``
    üzerinden geometriler okunur ve ``ag_durumu_geometrilerden`` ile taranır.
    """

    def __init__(self, kaynak: QgsVectorLayerFeatureSource, istek: QgsFeatureRequest, tamamlandi=None):
        super().__init__("Yol ağı durumu denetleniyor", _TASK_CAN_CANCEL)
        self._kaynak = kaynak
        self._istek = istek
        self._tamamlandi = tamamlandi
        self._sonuc = None
        _AKTIF_AG_GOREVLER.add(self)

    def run(self) -> bool:
        try:
            akslar = []
            for i, f in enumerate(self._kaynak.getFeatures(self._istek)):
                if (i & 63) == 0 and self.isCanceled():
                    return False
                if f.hasGeometry() and not f.geometry().isEmpty():  # boş geometri dizini düşürür (guvenli_dizin)
                    akslar.append(QgsGeometry(f.geometry()))
            if self.isCanceled():
                return False
            self._sonuc = ag_durumu_geometrilerden(akslar, iptal_mi=self.isCanceled)
            return not self.isCanceled()
        except Exception:
            self._sonuc = None
            return False

    def finished(self, result: bool) -> None:
        try:
            if result and not self.isCanceled() and self._tamamlandi is not None:
                self._tamamlandi(self, self._sonuc)
        finally:
            self._tamamlandi = None
            _AKTIF_AG_GOREVLER.discard(self)


def ag_durumu(project=None) -> str | None:
    """Eski sürümle çizilmiş ya da onarım isteyen yol ağı için uyarı metni; sorun yoksa None.
    Akslar var ama platform yoksa, ya da akslar kesişimlerde bölünmemişse (eski sürüm)."""
    k = _yol_katmanlari(project)
    if k is None:
        return None
    yolorta, diger = k
    var_istek = ozellik_istegi([], geometri=False).setLimit(1)
    if next(yolorta.getFeatures(var_istek), None) is None:
        return None
    if next(diger.getFeatures(var_istek), None) is None:
        return "Yol aksları var ama yol platformu yok."
    akslar = [QgsGeometry(f.geometry()) for f in yolorta.getFeatures(QgsFeatureRequest().setNoAttributes())
              if f.hasGeometry()]
    return ag_durumu_geometrilerden(akslar)


_ASIL_AG_DURUMU = ag_durumu


# Değişince kurulan enkesit alanları yol motorununkilerdir (tek kaynak): profil ve zincir eşleşmesi bunları okur.
# Buradaki ayrı liste YolTip'i içermiyordu: fonksiyon değişince güncellemede uygulanan varsayılan YolTip'i
# değiştiriyor, izleyici kurmuyordu; platform eski tipin zincirleriyle kalıyor, sonraki düzenlemenin yerel kurması
# eski ağı yanlış kuruyordu (150 ha planda zincir başı aks: 4,9 ha'lık pencere, yerel ile tam kurma farkı 49,9 m²).
ENKESIT_ALANLARI = frozenset(_MOTOR_ENKESIT_ALANLARI)


def _katmanlar(project=None):
    """(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir) ya da None."""
    from ..core.nip_birlesik import birlesik_katman
    from ..core.nip_checks import MOSAIC_TYPES
    from ..core.nip_workspace import find_mpyy_layer
    from .mpyy_road_tool import MpyyYolCizimAraci, resmi_ada_katmanlari

    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return None
    alan = birlesik_katman("alan", project)
    birlesik = alan is not None and getattr(katmanlar["Yolorta"], "layer", None) is not None
    if birlesik:
        mozaik = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
        suzgec = f"\"mpyy_tur\" IN ({mozaik}) OR coalesce(\"mpyy_tur\", '') = ''"
        istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'PlanSiniri'").setSubsetOfAttributes(
            ["mpyy_tur"], alan.fields())  # bütün sütunlar Kontrol sanal alanını hesaplatır
        sinirlar = [f.geometry() for f in alan.getFeatures(istek) if f.hasGeometry()]
        adalar = alan
    else:
        # Resmî şemada adalar fonksiyon tablolarına ve "İmar Adaları" ara katmanına dağılmıştır.
        katman = find_mpyy_layer("PlanSiniri", project)
        sinirlar = [f.geometry() for f in katman.getFeatures(QgsFeatureRequest().setNoAttributes())
                    if f.hasGeometry()] if katman is not None else []
        adalar, suzgec = resmi_ada_katmanlari(project), None
    sinir = QgsGeometry.unaryUnion(sinirlar) if sinirlar else None
    return katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"], katmanlar["AdaKenari"], adalar, suzgec, sinir


class _AksDegisimi:
    """Okumadan (YolAgiAnligi) sonra Yolorta'nın akslarından biri değişti ya da silindi mi? Kurma aksları
    değiştirmez; işlemin ortasında başka bir yazım (ör. iç içe kurma) aksları değiştirirse düğümlerde bölme
    eski okumayla değil katmandan yeniden okuyarak yapılır."""

    def __init__(self, yolorta, ag):
        self.katman = getattr(yolorta, "layer", yolorta)
        self.fidler = {f.id() for f in ag.nesneler}
        self.var = False

    def _degisti(self, fid, *_):
        if fid in self.fidler:
            self.var = True

    def __enter__(self):
        self.katman.geometryChanged.connect(self._degisti)
        self.katman.featureDeleted.connect(self._degisti)
        return self

    def __exit__(self, *_):
        for sinyal in (self.katman.geometryChanged, self.katman.featureDeleted):
            try:
                sinyal.disconnect(self._degisti)
            except (TypeError, RuntimeError):
                pass
        return False


def yol_agini_guncelle(project=None, eski: dict | None = None, ag=None) -> dict:
    """Projedeki MPYY yol ağını akslardan yeniden kurar (panel düğmesi ve izleyici).

    ``eski`` verilirse (değişen aks fid'i -> (eski geometri, eski yarı genişlik)) yalnız
    değişen aksların çevresi yeniden kurulur; verilmezse bütün ağ.

    Yolorta bir kez okunur (``ag``: çağıranın aynı işlemdeki okuması, core.mpyy_road.YolAgiAnligi):
    çözümlerin düğümleri, kurma ve düğümlerde bölme bu okumayı kullanır; kurma aksları değiştirmez.
    Sürerken canlı izleyici kurmaz (_islem_suruyor).
    """
    from ..core.mpyy_road import geri_alma_etiketi
    _CALISAN[0] += 1
    try:
        with geri_alma_etiketi():  # kurma, düğümlerde bölme ve elle kenar kesme tek Ctrl+Z
            return _yol_agini_guncelle(project, eski, ag)
    finally:
        _CALISAN[0] -= 1


def _yol_agini_guncelle(project, eski, ag) -> dict:
    from ..core.mpyy_road import YolAgiAnligi, yol_agini_yeniden_kur, yol_agini_yerel_kur
    from .mpyy_road_tool import imar_adalari_katmani
    k = _katmanlar(project)
    if k is None:
        raise ValueError("MPYY yol katmanları (Yolorta, DigerYolNesneleri, AdaKenari) projede bulunamadı.")
    yolorta, diger, ada_kenari, adalar, suzgec, sinir = k
    # Resmî şemada yolun böldüğü yeni bloklar ara katmana yazılır (fonksiyonu seçilmemiş).
    hedef = (lambda: imar_adalari_katmani(project, ada_kenari.crs())) if isinstance(adalar, list) else None
    project = project or QgsProject.instance()
    kes = project.readBoolEntry(*SINIRDA_KES_OZELLIGI, False)[0]
    from ..core.kavsak_cozumu import cozum_katmani, cozumleri_dugumlere_tasi, cozumleri_oku
    ag = ag if ag is not None else YolAgiAnligi(yolorta)
    with _AksDegisimi(yolorta, ag) as degisim:
        cozum_katmani_ = cozum_katmani(project, yolorta=getattr(yolorta, "layer", yolorta))
        tasinan, bildirim = 0, []
        if cozum_katmani_ is not None and cozum_katmani_.featureCount():
            # Düğümü taşınan kavşak çözümü yeni düğüme gider (Kavşak / Aks Taşı, düğüm aracı).
            tasinan = cozumleri_dugumlere_tasi(cozum_katmani_, ag.dizin(0.0, 0.0, 8.0), project, bildirim=bildirim)
        cozumler = cozumleri_oku(cozum_katmani_)
        if tasinan:
            eski = None  # taşınan çözümün yeni adaları yerel pencerenin dışında kalabilir: bütün ağ kurulur
        if eski:
            sonuc = yol_agini_yerel_kur(yolorta, diger, ada_kenari, eski, adalar, suzgec, sinir, ada_hedefi=hedef,
                                        sinirda_kes=kes, cozumler=cozumler, ag=ag)
        else:
            sonuc = yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, suzgec, sinir, ada_hedefi=hedef,
                                          sinirda_kes=kes, cozumler=cozumler, ag=ag)
    # Her kesişim düğüm olur, aks düğümden düğüme parçalanır (platform aynı kalır). Okumadan sonra bir aks
    # değiştiyse eski okuma kullanılmaz.
    from ..core.mpyy_road import dugumlerde_bol
    with izleme_disi():
        sonuc["bolunen_aks"] = dugumlerde_bol(yolorta, list(eski) if eski else None,
                                              ag=None if degisim.var else ag)["bolunen"]
    # Yol motoru yolsuz ada kenarını görmez: kurulan platformun içinde kalan kısmı burada kesilir. Yerel kurmada
    # yalnız değişen aksların eski ve yeni yerinin çevresine bakılır (katman ikinci kez baştan okunmaz).
    from ..core.mpyy_road import elle_kenarlari_kirp
    kutu = None
    if eski and sonuc.get("yerel"):
        yeni = ag.geometriler()
        for g in [v[0] if isinstance(v, tuple) else v for v in eski.values()] + [yeni.get(fid) for fid in eski]:
            if not isinstance(g, QgsGeometry) or g.isEmpty():
                continue
            if kutu is None:
                kutu = g.boundingBox()
            else:
                kutu.combineExtentWith(g.boundingBox())
        if kutu is not None:
            kutu.grow(60.0)  # en geniş platformun yarısı ve kavşak köşesi
    with izleme_disi():
        sonuc["kesilen_elle_kenar"] = elle_kenarlari_kirp(ada_kenari, diger, kutu, sinir)
    sonuc["tasinan_cozum"] = tasinan
    if tasinan and bildirim:
        sonuc["hata"] = bildirim + sonuc["hata"]
    return sonuc


class tek_islem:
    """Birden çok katmana yazan işlem (Yol Ağını Onar, kavşak çözümü atama ve kaldırma) bir bütündür:
    hata ya da iptal olursa bütün katmanlar işlemden önceki haline döner.

    Düzenlemede olmayan katmanlar işlem boyunca düzenlemeye açılır, sonda birlikte kaydedilir.
    Düzenlemedeki katmanlarda adımlar tek geri alma etiketiyle kalır (Ctrl+Z). Yol katmanı
    düzenlemedeyse çözüm katmanı da düzenlemede bırakılır; yol kaydedilince kaydedilir.
    ``ek``: listede olmayan başka katmanlar (ör. yeni açılan çözüm katmanı).
    """

    def __init__(self, project=None, ek=()):
        self.project = project or QgsProject.instance()
        self.ek = list(ek)

    def _katman_listesi(self):
        from ..core.kavsak_cozumu import cozum_katmani
        from ..core.mpyy_road import _alt
        k = _katmanlar(self.project)
        adaylar = list(self.ek)
        self.yol = self.cozum = None
        if k is not None:
            yolorta, diger, ada_kenari, adalar = k[:4]
            self.yol = _alt(yolorta)
            self.cozum = cozum_katmani(self.project, yolorta=self.yol)
            adaylar += [yolorta, diger, ada_kenari, self.cozum] + (list(adalar) if isinstance(adalar, list) else [adalar])
        out = []
        for a in adaylar:
            if a is None:
                continue
            a = _alt(a)
            if all(a is not b for b in out):
                out.append(a)
        return out

    def __enter__(self):
        from ..core.kavsak_cozumu import _oturuma_bagla
        from ..core.mpyy_road import geri_alma_etiketi
        bekleyenleri_kur()  # izleyicinin bekleyen düzenlemesi işlemden önce, kendi adımında kurulur
        katmanlar = self._katman_listesi()
        yol_duzenlemede = self.yol is not None and self.yol.isEditable()
        self.acilan, self.izler = [], []
        for katman in katmanlar:
            if katman.isEditable():
                self.izler.append((katman, katman.undoStack().index()))
                continue
            if not katman.startEditing():
                for a in self.acilan:
                    a.rollBack()
                raise ValueError(f"{katman.name()} düzenlemeye açılamadı.")
            if yol_duzenlemede and katman is self.cozum:
                _oturuma_bagla(katman, self.yol)
                self.izler.append((katman, katman.undoStack().index()))
            else:
                self.acilan.append(katman)
        self.etiket = geri_alma_etiketi()
        self.etiket.__enter__()
        return self

    def __exit__(self, tur, *_):
        from ..core.mpyy_road import _kaydedildi
        try:
            if tur is None:
                hatalar = []
                for katman in self.acilan:
                    if katman.isEditable():
                        _kaydedildi(katman)
                        if not katman.commitChanges():
                            hatalar.append(f"{katman.name()}: " + "; ".join(katman.commitErrors()))
                if hatalar:
                    raise ValueError("Kaydedilemedi: " + " | ".join(hatalar))
                return False
            with izleme_disi():
                for katman in self.acilan:
                    if katman.isEditable():
                        katman.rollBack()
                for katman, i in self.izler:
                    yigin = katman.undoStack()
                    while yigin.index() > i and yigin.canUndo():
                        yigin.undo()
            return False
        finally:
            self.etiket.__exit__(None, None, None)


class IlerlemePenceresi:
    """Uzun yol işleminde iptal düğmeli ilerleme penceresi. İşlem ``gecikme_ms``'den kısa sürerse
    görünmez. İptal edilince motor IslemIptal atar; değişiklikleri tek_islem / ağ yazımı geri alır.
    İç içe kullanılırsa dıştaki pencere sürer."""

    def __init__(self, baslik: str, parent=None, gecikme_ms: int = 700):
        self.baslik, self.parent, self.gecikme_ms = baslik, parent, gecikme_ms
        self.pencere = None

    def __enter__(self):
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QProgressDialog
        from ..core import mpyy_road
        if mpyy_road._ILERLEME[0] is not None:
            return self
        # İzleyicinin bekleyen düzenlemesi işlemden önce kurulur: işlem güncel ağla başlar. İşlem sürerken
        # pencerenin olay döngüsü izleyicinin zamanlayıcısını doldurabilir; izleyici o zaman kurmaz (_calistir).
        bekleyenleri_kur()
        d = QProgressDialog(self.baslik, "İptal", 0, 100, self.parent)
        d.setWindowTitle(self.baslik)
        d.setWindowModality(Qt.WindowModality.WindowModal)
        d.setMinimumDuration(self.gecikme_ms)
        d.setAutoClose(False)
        d.setAutoReset(False)
        d.setValue(0)
        self.pencere = d
        mpyy_road._ILERLEME[0] = self.bildir
        return self

    def bildir(self, oran: float, metin: str = "") -> bool:
        from qgis.PyQt.QtWidgets import QApplication
        d = self.pencere
        if d is None:
            return True
        if metin:
            d.setLabelText(metin)
        d.setValue(int(round(oran * 100)))
        QApplication.processEvents()
        return not d.wasCanceled()

    def __exit__(self, *_):
        from ..core import mpyy_road
        if self.pencere is not None:
            mpyy_road._ILERLEME[0] = None
            self.pencere.close()
            self.pencere.deleteLater()
            self.pencere = None
        return False


def _adres(komut) -> int:
    from qgis.PyQt import sip
    return sip.unwrapinstance(komut) if komut is not None else 0


class AgGeriAlma(QObject):
    """Bir Ctrl+Z ile yol işleminin bütün katmanlardaki adımlarını birlikte geri alır.

    Yol motoru her işlemin düzenleme adımlarına aynı etiketi yazar ("⟨ağ 12⟩"). Katmanlardan
    birinde etiketli bir adım geri alınınca (ya da yinelenince) öbür katmanlardaki aynı
    etiketli adımlar ve ağ kurmayı tetikleyen aks düzenlemeleri de geri alınır. Bütün
    adımlar geri alınabildiyse ağ yeniden kurulmaz (zincir izleme dışında yürür); işlem bir
    katmanı kaydettiyse (düzenlemede değildi) aks geri alınır ve izleyici ağı yeniden kurar.
    """

    zincir = pyqtSignal(int, bool)  # etiket, ağ olduğu gibi geri geldi mi (yeniden kurma gerekmez)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._yiginlar = {}  # katman id -> [katman, yığın, son indeks]
        self._baglar = {}  # etiket -> (katman id, {(adres, ad)}): ağ kurmayı tetikleyen aks adımları
        self._zincirde = False

    def ac(self) -> None:
        from ..core import mpyy_road
        if self._kanca not in mpyy_road.KOMUT_KANCALARI:
            mpyy_road.KOMUT_KANCALARI.append(self._kanca)

    def kapat(self) -> None:
        from ..core import mpyy_road
        if self._kanca in mpyy_road.KOMUT_KANCALARI:
            mpyy_road.KOMUT_KANCALARI.remove(self._kanca)
        for lid in list(self._yiginlar):
            self._birak(lid)
        self._baglar.clear()

    def _kanca(self, katman, _n) -> None:
        self.bagla(katman)

    def bagla(self, katman) -> None:
        lid = katman.id()
        if lid in self._yiginlar:
            return
        yigin = katman.undoStack()
        if yigin is None:
            return
        self._yiginlar[lid] = [katman, yigin, yigin.index()]
        yigin.indexChanged.connect(self._indeks)
        katman.willBeDeleted.connect(self._katman_gidiyor)

    def _katman_gidiyor(self):
        # Silinen katmanın sinyalleri burada çözülmez: willBeDeleted yuvasının kendi bağlantısını yayın sürerken
        # çözmek PyQt'de yuvanın vekilini siler ve QGIS çöker. Katman yok olunca Qt bağlantıları kendisi kaldırır.
        katman = self.sender()
        for lid, (k, _y, _i) in list(self._yiginlar.items()):
            if k is katman:
                self._yiginlar.pop(lid)

    def _birak(self, lid) -> None:
        katman, yigin, _ = self._yiginlar.pop(lid)
        for sinyal, yuva in ((yigin.indexChanged, self._indeks), (katman.willBeDeleted, self._katman_gidiyor)):
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass

    def tetikleyenler(self, n: int, katman, bas: int, son: int) -> None:
        """Etiket n'deki ağ kurmayı tetikleyen aks adımları: katmanın yığınında [bas, son)."""
        from ..core.mpyy_road import etiket_no
        self.bagla(katman)
        yigin = katman.undoStack()
        adimlar = set()
        for i in range(max(0, bas), min(son, yigin.count())):
            komut = yigin.command(i)
            if komut is not None and etiket_no(komut.text()) is None:
                adimlar.add((_adres(komut), komut.text()))
        if adimlar:
            self._baglar[n] = (katman.id(), adimlar)

    def _bagin_etiketi(self, lid, komut):
        anahtar = (_adres(komut), komut.text())
        return next((n for n, (k, adimlar) in self._baglar.items() if k == lid and anahtar in adimlar), None)

    def _indeks(self, yeni) -> None:
        from ..core.mpyy_road import _ETIKET, etiket_no
        yigin = self.sender()
        lid = next((k for k, v in self._yiginlar.items() if v[1] is yigin), None)
        if lid is None:
            return
        eski, self._yiginlar[lid][2] = self._yiginlar[lid][2], yeni
        if self._zincirde or _ETIKET[0] is not None:  # zincirin kendisi ya da süren bir yol işlemi
            return
        if yeni == eski - 1:
            komut = yigin.command(yeni)
            ileri = False
        elif yeni == eski + 1:
            komut = yigin.command(yeni - 1)
            ileri = True
        else:
            return
        if komut is None:
            return
        n = etiket_no(komut.text())
        if n is None:
            n = self._bagin_etiketi(lid, komut)
        if n is not None:
            self._yinele(n) if ileri else self._geri_al(n)

    def _adimlar(self, n, ileri: bool):
        """Etiket n'nin yığınlarında sıradaki adımı geri alır ya da yineler; adım kalmayınca biter."""
        from ..core.mpyy_road import etiket_no
        lid_bag, bag = self._baglar.get(n, (None, set()))

        def sirada(lid, yigin):
            komut = yigin.command(yigin.index() if ileri else yigin.index() - 1)
            if komut is None:
                return False
            return etiket_no(komut.text()) == n or (lid == lid_bag and (_adres(komut), komut.text()) in bag)
        for lid, (_k, yigin, _i) in list(self._yiginlar.items()):
            while (yigin.canRedo() if ileri else yigin.canUndo()) and sirada(lid, yigin):
                yigin.redo() if ileri else yigin.undo()
            self._yiginlar[lid][2] = yigin.index()

    def _geri_al(self, n) -> None:
        from ..core.mpyy_road import KALICI_ETIKETLER
        tam = n not in KALICI_ETIKETLER
        self._zincirde = True
        try:
            if tam:
                with izleme_disi():
                    self._adimlar(n, ileri=False)
            else:
                self._adimlar(n, ileri=False)
        finally:
            self._zincirde = False
        self.zincir.emit(n, tam)

    def _yinele(self, n) -> None:
        from ..core.mpyy_road import KALICI_ETIKETLER
        if n in KALICI_ETIKETLER:
            return  # ağ yeniden kurulmuştu; yinelenen aksı izleyici kurar
        self._zincirde = True
        try:
            with izleme_disi():
                self._adimlar(n, ileri=True)
        finally:
            self._zincirde = False
        self.zincir.emit(n, True)


# Büyük planda kurma saniyeler sürer: 0,4 s sonra başlayan her kurma öğrenciyi bekletir. Son kurma bu kadar
# uzun sürdüyse izleyici son aks düzenlemesinden sonra GECIKME_EN_COK_MS bekler; art arda yapılan düzenlemeler
# tek kurmada birleşir. Kısa süren kurmada (küçük plan) gecikme değişmez.
YAVAS_KURMA_MS = 3000
GECIKME_EN_COK_MS = 3000


class YolAgiIzleyici(QObject):
    """Yolorta katmanını dinler; aks değişikliğinden kısa süre sonra ağı yeniden kurar."""

    guncellendi = pyqtSignal(dict)
    hata = pyqtSignal(str)

    def __init__(self, parent=None, gecikme_ms: int = 400):
        super().__init__(parent)
        self._en_az_ms = gecikme_ms
        self._zamanlayici = QTimer(self)
        self._zamanlayici.setSingleShot(True)
        self._zamanlayici.setInterval(gecikme_ms)
        self._zamanlayici.timeout.connect(self._calistir)
        self._katman = None
        # aks fid -> (geometri, yarı genişlik, enkesit alanlarıyla nesne): değişiklikten önceki hal. Nesne yerel kurmaya
        # aksın eski enkesitini verir (eski ağ kesin kurulur, enkesiti küçülen aksın eski köşe dolguları pencerede kalır).
        self._onbellek = {}
        # Önbellek bağlanınca bütün katmandan kurulur, sonra yalnız değişen fid'ler okunur: düzenleme, geri alma,
        # kayıt (geçici fid -> kalıcı fid) ve vazgeçme sinyalleri fid'i işaretler. Katman yeniden yüklenince ve
        # tam kurmadan sonra yine baştan okunur.
        self._kirli = set()
        self._tam_okunacak = True
        self._onbellek_hazir = False
        # Kayıt sürüyor ve bekleyen düzenleme yok: kayıt yalnız geçici fid'leri kalıcı yapar (featureDeleted(geçici) +
        # featureAdded(kalıcı)); bunlar izleyicinin ya da yol aracının zaten kurduğu akslardır, yeniden kurulmaz.
        self._yalniz_kayit = False
        self._degisen = {}  # son kurmadan beri değişen akslar -> eski halleri
        self._kuruluyor = False
        self._acik = False
        self._ilk = None  # son kurmadan beri ilk aks değişikliğinin yığındaki yeri
        self.geri_alma = AgGeriAlma(self)
        self.geri_alma.zincir.connect(self._zincir_bitti)

    # -- bağlantı ---------------------------------------------------------
    def etkin(self, acik: bool) -> None:
        import weakref
        self._acik = acik
        proje = QgsProject.instance()
        _IZLEYICILER[:] = [r for r in _IZLEYICILER if r() is not None and r() is not self]
        if acik:
            _IZLEYICILER.append(weakref.ref(self))
            proje.layersAdded.connect(self._yeniden_bagla)
            # İzlenen Yolorta kaldırılınca (ör. iki plandan biri kapatıldı) projede kalan plana geçilir.
            proje.layersRemoved.connect(self._kaldirildi)
            self.geri_alma.ac()
            self._yeniden_bagla()
        else:
            self._zamanlayici.stop()
            self.geri_alma.kapat()
            for sinyal, yuva in ((proje.layersAdded, self._yeniden_bagla), (proje.layersRemoved, self._kaldirildi)):
                try:
                    sinyal.disconnect(yuva)
                except (TypeError, RuntimeError):
                    pass
            self._coz()

    def _kaldirildi(self, *_):
        if self._acik and self._katman is None:
            QTimer.singleShot(0, self._yeniden_bagla)

    def _yeniden_bagla(self, *args):
        k = _yol_katmanlari()
        katman = getattr(k[0], "layer", k[0]) if k else None
        if katman is self._katman:
            # layersAdded (args dolu) ile ilgisiz katman eklendiyse mevcut izlenen katman yeniden okunmaz.
            if args:
                return
            self._tam_okunacak = True
            if katman is not None and katman.isEditable():
                self._yollari_say()  # izleyici kapalıyken düzenlemede değişen akslar
            return
        self._coz()
        if katman is None:
            return
        self._katman = katman
        katman.editingStarted.connect(self._duzenleme_basladi)
        katman.geometryChanged.connect(self._geometri)
        katman.attributeValueChanged.connect(self._nitelik)
        katman.featureDeleted.connect(self._silindi)
        katman.featureAdded.connect(self._eklendi)
        katman.beforeCommitChanges.connect(self._kayit_basladi)
        katman.afterCommitChanges.connect(self._kayit_bitti)
        katman.afterRollBack.connect(self._yollari_say)
        katman.dataChanged.connect(self._yeniden_yuklendi)
        katman.committedGeometriesChanges.connect(self._kaydedilen)
        katman.committedAttributeValuesChanges.connect(self._kaydedilen)
        katman.willBeDeleted.connect(self._siliniyor)
        self._tam_okunacak = True
        self._onbellek_hazir = False
        # Yalnız inceleme kipinde (düzenlemede değilken) bütün akslar baştan okunmaz; düzenleme başlayınca okunur.
        if katman.isEditable():
            self._yollari_say()

    def _duzenleme_basladi(self, *_):
        if self._tam_okunacak and not self._kuruluyor:
            self._yollari_say()

    def _siliniyor(self, *_):
        """İzlenen katman siliniyor: bağlantılar çözülmez (bkz. AgGeriAlma._katman_gidiyor), yalnız bırakılır."""
        self._katman = None
        self._unut()

    def _unut(self) -> None:
        """İzlenen katmanın bekleyen değişiklikleri: katman bırakılınca başka plana taşınmasın."""
        self._zamanlayici.stop()
        self._degisen = {}
        self._ilk = None
        self._onbellek = {}
        self._kirli = set()
        self._tam_okunacak = True
        self._onbellek_hazir = False

    def _kayit_basladi(self, *_):
        """Kayıt başlıyor. Bekleyen düzenleme yoksa kaydın fid yenilemesi yeniden kurma başlatmaz (yol aracının
        kendi kaydı, izleyicinin kurduğu parçaların kaydı); bekleyen varsa her şey eskisi gibi işler, düzenleme
        kaybolmaz. Kayıt başarısız olursa (afterCommitChanges gelmez) bayrak olay döngüsünün ilk turunda iner."""
        self._yalniz_kayit = not self._degisen
        QTimer.singleShot(0, self._kayit_bayragini_indir)

    def _kayit_bayragini_indir(self):
        self._yalniz_kayit = False

    def _kayit_bitti(self, *_):
        self._yalniz_kayit = False
        self._yollari_say()

    def _kaydedilen(self, _lid, degisenler):
        """Kayıtta yazılan değişiklikler: veri sağlayıcıdan okununca düzenleme tamponundakinden farklı gelebilir
        (ör. tek parçalı çizgi çok parçalı tabloya çok parçalı yazılır); bu aksların önbelleği yeniden okunur."""
        self._kirli.update(fid for fid in degisenler if fid in self._onbellek)

    def _yeniden_yuklendi(self, *_):
        """Katmanın verisi baştan değişti (yeniden yükleme): önbellek önceden kurulmuşsa ya da katman
        düzenlemedeyse baştan okunur; yalnız inceleme kipinde beklemede kalır."""
        self._tam_okunacak = True
        if self._onbellek_hazir or (self._katman is not None and self._katman.isEditable()):
            self._yollari_say()

    def _coz(self, *_):
        katman, self._katman = self._katman, None
        if katman is None:
            return
        self._unut()
        for sinyal, yuva in ((katman.editingStarted, self._duzenleme_basladi),
                             (katman.geometryChanged, self._geometri), (katman.attributeValueChanged, self._nitelik),
                             (katman.featureDeleted, self._silindi), (katman.featureAdded, self._eklendi),
                             (katman.beforeCommitChanges, self._kayit_basladi),
                             (katman.afterCommitChanges, self._kayit_bitti), (katman.afterRollBack, self._yollari_say),
                             (katman.dataChanged, self._yeniden_yuklendi),
                             (katman.committedGeometriesChanges, self._kaydedilen),
                             (katman.committedAttributeValuesChanges, self._kaydedilen),
                             (katman.willBeDeleted, self._siliniyor)):
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass

    # -- olaylar ----------------------------------------------------------
    def _yol_mu(self, fid) -> bool:
        katman = self._katman
        if katman is None:
            return False
        if fid in self._onbellek:
            return True
        i = katman.fields().indexOf("mpyy_tur")
        if i < 0:
            return True  # resmî şemada katmanın kendisi Yolorta
        # Yalnız tür okunur: bütün sütunlar Kontrol sanal alanını hesaplatır. Bayraklar alt kümeden önce verilir
        # (setFlags bayrakların hepsini değiştirir; sonra verilince alt küme düşüyordu).
        istek = QgsFeatureRequest(fid).setFlags(REQ_NO_GEOMETRY).setSubsetOfAttributes([i])
        f = next(katman.getFeatures(istek), None)
        return f is not None and f.attribute(i) == "Yolorta"

    def _yollari_say(self, *_):
        """Aksların şimdiki hali: bir aks değişince eski hali buradan alınır. Önbellek gerektiğinde bütün
        katmandan kurulur; arada yalnız son eşitlemeden beri değişen (işaretli) fid'ler okunur."""
        if self._kuruluyor:
            return
        katman = self._katman
        if katman is None:
            self._onbellek, self._kirli, self._tam_okunacak, self._onbellek_hazir = {}, set(), True, False
            return
        if self._tam_okunacak:
            self._tam_okunacak, self._kirli = False, set()
            self._onbellek = dict(self._yollar(QgsFeatureRequest()))
            self._onbellek_hazir = True
            return
        if not self._kirli:
            return
        kirli, self._kirli = self._kirli, set()
        for fid in kirli:
            self._onbellek.pop(fid, None)
        self._onbellek.update(self._yollar(QgsFeatureRequest().setFilterFids(list(kirli))))

    def _yollar(self, istek):
        """İstekteki Yolorta aksları: (fid, (geometri, yarı genişlik, nesne)). Yalnız tür ve enkesit sütunları okunur."""
        from ..core.mpyy_road import ENKESIT_ALANLARI as PROFIL_ALANLARI, profil_alanlardan, yari_genislik
        alanlar = self._katman.fields()
        istek.setSubsetOfAttributes([a for a in PROFIL_ALANLARI + ("mpyy_tur",) if alanlar.indexOf(a) >= 0], alanlar)
        ti = alanlar.indexOf("mpyy_tur")
        if ti >= 0 and istek.filterType() != QgsFeatureRequest.FilterType.FilterFids:
            istek.setFilterExpression("\"mpyy_tur\" = 'Yolorta'")
        for f in self._katman.getFeatures(istek):
            if not f.hasGeometry() or (ti >= 0 and f.attribute(ti) != "Yolorta"):
                continue
            try:
                yari = yari_genislik(profil_alanlardan(f))
            except ValueError:
                yari = 0.0
            yield f.id(), (QgsGeometry(f.geometry()), yari, QgsFeature(f))

    def _eklendi(self, fid):
        """Yeni aks önbelleğe girer. QGIS'in çizim araçlarıyla (ya da yapıştırarak) eklenen aksın
        çevresi kurulur; MPYY Yol Çiz ve yol motoru platformu kendisi yazar."""
        from ..core.mpyy_road import _TOPLU
        self._kirli.add(fid)  # türü eşitlemede okunur (kurma sırasında eklenen ada kenarları da buraya düşer)
        if self._kuruluyor or not self._yol_mu(fid):
            return
        if _TOPLU[0] == 0 and _IZLEME_DISI[0] == 0 and not self._yalniz_kayit:
            if self._ilk is None:
                self._ilk = self._katman.undoStack().index()
            self._degisen.setdefault(fid, (None, 0.0))
            self._zamanlayici.start()
        from ..core.mpyy_road import ENKESIT_ALANLARI as PROFIL_ALANLARI, profil_alanlardan, yari_genislik
        alanlar = self._katman.fields()
        istek = QgsFeatureRequest(fid).setSubsetOfAttributes(
            [a for a in PROFIL_ALANLARI if alanlar.indexOf(a) >= 0], alanlar)
        f = next(self._katman.getFeatures(istek), None)
        if f is None or not f.hasGeometry():
            return
        try:
            yari = yari_genislik(profil_alanlardan(f))
        except ValueError:
            yari = 0.0
        self._onbellek[fid] = (QgsGeometry(f.geometry()), yari, QgsFeature(f))

    def _degisti(self, fid):
        # Aksın son kurmadan önceki hali; önbellekte yoksa (eski hali bilinmiyor) tam kurma.
        if _IZLEME_DISI[0]:
            return
        if self._ilk is None and self._katman is not None:
            self._ilk = self._katman.undoStack().index()
        self._degisen.setdefault(fid, self._onbellek.get(fid))
        self._zamanlayici.start()

    def _zincir_bitti(self, _n, tam: bool) -> None:
        """Geri alma zinciri bitti. Ağ olduğu gibi geri geldiyse ilk Ctrl+Z'nin (zincirden önce,
        izleme içinde) bıraktığı değişiklik kaydı silinir: yeniden kurmaya gerek yok."""
        if tam:
            self._zamanlayici.stop()
            self._degisen = {}
            self._ilk = None
            self._yollari_say()

    def _geometri(self, fid, *_):
        if fid in self._onbellek:
            self._kirli.add(fid)
        if not self._kuruluyor and not self._yalniz_kayit and self._yol_mu(fid):
            self._degisti(fid)

    def _nitelik(self, fid, alan_no, *_):
        if self._katman is None:
            return
        ad = self._katman.fields().at(alan_no).name()
        if fid in self._onbellek or ad == "mpyy_tur":
            self._kirli.add(fid)  # enkesit ya da tür değişmiş olabilir
        if self._kuruluyor or self._yalniz_kayit:
            return
        # Tür değişimi (ör. fonksiyon değişince güncellemede uygulanan varsayılan) aksı ağdan çıkarır ya da ağa
        # katar: önbellekteki (yol olan) aksın eski hali bilinir, yeni yol olanınki bilinmez (tam kurma).
        if (ad in ENKESIT_ALANLARI or ad == "mpyy_tur") and self._yol_mu(fid):
            self._degisti(fid)

    def _silindi(self, fid):
        if fid in self._onbellek:
            self._kirli.add(fid)
        if not self._kuruluyor and not self._yalniz_kayit and fid in self._onbellek:
            self._degisti(fid)

    def _calistir(self):
        if not self._acik or self._kuruluyor:
            return
        if _islem_suruyor():
            # Bir yol işlemi sürüyor (ilerleme penceresi olay döngüsünü döndürdü): kurma işlem bitince yapılır,
            # bekleyen düzenleme kalır. İşlemin içinde kurmak onun okuduğu ağı eskitir, geri alma etiketini paylaşırdı.
            self._zamanlayici.start()
            return
        import time
        from ..core.mpyy_road import geri_alma_etiketi
        self._kuruluyor = True
        degisen, self._degisen = self._degisen, {}
        # Eski hali bilinmeyen aks (önbellekten önce eklenmiş) varsa bütün ağ kurulur.
        eski = None if not degisen or any(v is None for v in degisen.values()) else degisen
        katman, ilk, self._ilk = self._katman, self._ilk, None
        son = katman.undoStack().index() if katman is not None else 0
        basla = time.perf_counter()
        yerel = False
        try:
            with geri_alma_etiketi() as n:
                if katman is not None:  # ağ kurmayı tetikleyen aks adımları bu işlemle birlikte geri alınır
                    self.geri_alma.tetikleyenler(n, katman, son - 1 if ilk is None else ilk, son)
                sonuc = yol_agini_guncelle(eski=eski)
            yerel = bool(sonuc.get("yerel"))
        except Exception as exc:  # öğrenciye mesaj çubuğunda gösterilir
            self.hata.emit(str(exc))
        else:
            self.guncellendi.emit(sonuc)
        finally:
            self._kuruluyor = False
            sure_ms = (time.perf_counter() - basla) * 1000.0
            self._zamanlayici.setInterval(self._en_az_ms if sure_ms < YAVAS_KURMA_MS
                                          else max(self._en_az_ms, min(GECIKME_EN_COK_MS, int(1.5 * sure_ms))))
            if not yerel:
                self._tam_okunacak = True  # tam kurma (ya da hata) zaten bütün ağı okudu: önbellek de baştan
            self._yollari_say()

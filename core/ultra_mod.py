# -*- coding: utf-8 -*-
"""Ultra hızlı taslak kipi: büyük plan ve dev harici katmanlar için geçici hızlandırma koordinatörü.

Mevcut Hızlı çizim (sade stil) katmanının üstüne şunları ekler:
1. Plan katmanlarında kenarsız düz dolgu ve 1:10.000'den uzak ölçekte yol platformu/ada kenarı gizleme.
2. Plan katmanları ile büyük harici vektör katmanlarında (> 5.000 nesne) C++ geometri sadeleştirme
   (QgsVectorSimplifyMethod, eşik 2 px) ve harici büyük katmanlarda geçici etiket gizleme
   (harici katmanların sembolojisine dokunulmaz).
3. Seçim vurgusu tuval sonrası GEOS taramasını (SecimVurgusu) ve Kontrol sanal alanı işlevlerini
   (nip_checks) geçici duraklatma; öznitelik tablosu ve form 0 ms GEOS yüküyle açılır.
4. Taslak yol çizimi: yeni çizilen yollar yalnız Yolorta aksı olarak eklenir (platform/ada kurulumu
   'Ağı kur' adımına ertelenir), canlı yol izleyicisi, otomatik bilanço ve lejant daraltma bekletilir.
   Yol sil aracı ve QGIS'in Delete komutuyla silinen akslar da bekleyen değişiklik sayılır.

Güvenlik:
- Proje kaydında (writeMapLayer) her katmanın orijinal simplifyMethod, labelsEnabled ve ölçek
  görünürlüğü XML'e yazılır; .qgz dosyası taslak ayarlarıyla kirlenmez.
- Pafta, e-Plan aktarımı, sürüm kaydı, düzen tasarımcısı ve Plan Denetimi tam_kip() bağlamında
  tam stil ve tam Kontrol ile çalışır.
- Proje değişimi (readProject / cleared) ve panel kapanışında (coz) tüm katmanlar ve bayraklar
  birebir eski durumuna döner.
"""
from __future__ import annotations

import contextlib
import weakref

from qgis.core import QgsFeatureRequest, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal

from .compat import (
    REQ_NO_GEOMETRY,
    geometri_sadelestirme_ayarla,
    sadelestirme_durumu_al,
    sadelestirme_durumu_yukle,
    silindi_mi,
)
from .hizli_cizim import ULTRA_DETAY_OLCEGI, _kirli_kalsin, plan_katmanlari
from .nip_checks import kontrol_duraklat, kontrol_etkin

HARICI_BUYUK_ESIK = 5000
ULTRA_SADELESTIRME_ESIGI = 2.0
_RESMI_DETAY_TURLERI = frozenset({"DigerYolNesneleri", "AdaKenari"})

_ETKIN_YONETICILER: list[weakref.ref] = []


def _aktif_yoneticiler() -> list:
    canli = []
    out = []
    for ref in _ETKIN_YONETICILER:
        obj = ref()
        if obj is not None and not silindi_mi(obj):
            canli.append(ref)
            out.append(obj)
    _ETKIN_YONETICILER[:] = canli
    return out


def etkin_mi() -> bool:
    """Herhangi bir panelde Ultra hızlı taslak kipi şu an etkin ve askıda değil mi."""
    return any(y.etkin for y in _aktif_yoneticiler())


def taslak_aks_eklendi(adet: int = 1) -> None:
    """Taslak kipinde eklenen yol aksını etkin UltraMod yöneticilerine bildirir."""
    for y in _aktif_yoneticiler():
        if y.etkin:
            y.aks_eklendi(adet)


def _xml_sadelestirme_yaz(eleman, durum: dict | None) -> None:
    if durum is None:
        return
    eleman.setAttribute("simplifyDrawingHints", str(int(durum["hints"])))
    eleman.setAttribute("simplifyDrawingTol", f"{float(durum['threshold']):g}")
    eleman.setAttribute("simplifyLocal", "1" if durum["local"] else "0")
    eleman.setAttribute("simplifyMaxScale", f"{float(durum['max_scale']):g}")
    if "algorithm" in durum:
        eleman.setAttribute("simplifyAlgorithm", str(int(durum["algorithm"])))


class UltraMod(QObject):
    """Ultra hızlı taslak kipi yaşam döngüsü ve güvenlik kancaları."""

    durumDegisti = pyqtSignal(bool)
    bekleyenDegisti = pyqtSignal(int)

    def __init__(self, hizli_cizim, secim_vurgusu=None, iface=None, parent=None,
                 project=None, harici_esik: int = HARICI_BUYUK_ESIK):
        super().__init__(parent)
        self._hizli = hizli_cizim
        self._secim = secim_vurgusu
        self.iface = iface
        self._project = project or QgsProject.instance()
        self.harici_esik = int(harici_esik)
        self.istenen = False
        self._askida = 0
        self._bekleyen_aks = 0
        self.onceki_hizli = False
        self.onceki_canli = True
        self._yedek: dict[str, dict] = {}
        self._yol_katmani = None  # silmeleri dinlenen Yolorta (birleşik şemada alttaki çizgi katmanı)
        self._baglar = []
        self._tasarimci = 0
        _ETKIN_YONETICILER.append(weakref.ref(self))

        p = self._project
        for sinyal, yuva in (
            (p.writeMapLayer, self._katman_yaziliyor),
            (p.readProject, self._proje_degisti),
            (p.cleared, self._proje_degisti),
            (p.layersAdded, self._katmanlar_eklendi),
            (p.layersRemoved, self._katmanlar_kaldirildi),
        ):
            sinyal.connect(yuva)
            self._baglar.append((sinyal, yuva))
        for ad, yuva in (
            ("layoutDesignerOpened", self._tasarimci_acildi),
            ("layoutDesignerWillBeClosed", self._tasarimci_kapandi),
        ):
            sinyal = getattr(iface, ad, None) if iface is not None else None
            if sinyal is not None and hasattr(sinyal, "connect"):
                with contextlib.suppress(TypeError, RuntimeError, AttributeError):
                    sinyal.connect(yuva)
                    self._baglar.append((sinyal, yuva))

    @property
    def etkin(self) -> bool:
        return self.istenen and not self._askida

    @property
    def bekleyen_aks(self) -> int:
        return self._bekleyen_aks

    def aks_eklendi(self, adet: int = 1) -> None:
        self._bekleyen_aks += max(0, int(adet))
        self.bekleyenDegisti.emit(self._bekleyen_aks)

    def bekleyen_sifirla(self) -> None:
        if self._bekleyen_aks:
            self._bekleyen_aks = 0
            self.bekleyenDegisti.emit(0)

    # -- Aç / kapat ---------------------------------------------------------------------------
    def ac(self, onceki_hizli: bool = False, onceki_canli: bool = True) -> dict:
        """Ultra hızlı taslak kipini açar; uygulanan plan ve harici katman sayısını döndürür."""
        plan_k = plan_katmanlari(self._project)
        harici_k = self._buyuk_harici_katmanlar(plan_k)
        if not plan_k and not harici_k:
            return {"plan": 0, "harici": 0}
        if not self.istenen:
            self.onceki_hizli = bool(onceki_hizli)
            self.onceki_canli = bool(onceki_canli)
        self.istenen = True
        if not self._askida:
            self._uygula(plan_k, harici_k)
        return {"plan": len(plan_k), "harici": len(harici_k)}

    def kapat(self, hizliyi_geri_al: bool = True) -> int:
        """Ultra hızlı taslak kipini kapatır; bütün katmanları ve bayrakları eski haline döndürür."""
        bekleyen = self._bekleyen_aks
        if not self.istenen and not self._yedek:
            return bekleyen
        self.istenen = False
        self._geri_yukle(tam_kapanis=True, hizliyi_geri_al=hizliyi_geri_al)
        return bekleyen

    @contextlib.contextmanager
    def tam_kip(self):
        """Pafta, e-Plan aktarımı, sürüm kaydı ve denetimlerde tam görünüm + tam Kontrol."""
        if not self.istenen:
            with (self._hizli.tam_stille() if self._hizli is not None else contextlib.nullcontext()), kontrol_etkin():
                yield
            return
        self._askiya_al()
        try:
            with kontrol_etkin():
                yield
        finally:
            self._surdur()

    def _askiya_al(self) -> None:
        self._askida += 1
        if self._askida == 1 and self.istenen:
            self._geri_yukle(tam_kapanis=False, hizliyi_geri_al=False)
            if self._hizli is not None:
                self._hizli._askiya_al()

    def _surdur(self) -> None:
        self._askida = max(0, self._askida - 1)
        if not self._askida and self.istenen:
            if self._hizli is not None:
                self._hizli._surdur()
            plan_k = plan_katmanlari(self._project)
            self._uygula(plan_k, self._buyuk_harici_katmanlar(plan_k))

    # -- Katman uygulama / geri yükleme -------------------------------------------------------
    def _buyuk_harici_katmanlar(self, plan_k: list) -> list:
        plan_idler = {k.id() for k in plan_k}
        out = []
        for k in self._project.mapLayers().values():
            if silindi_mi(k) or not isinstance(k, QgsVectorLayer) or not k.isValid() or not k.isSpatial():
                continue
            if k.id() in plan_idler:
                continue
            if k.featureCount() > self.harici_esik:
                out.append(k)
        return out

    def _uygula(self, plan_k: list, harici_k: list) -> None:
        from .nip_workspace import MPYY_TYPE_PROPERTY
        with _kirli_kalsin(self._project):
            if self._hizli is not None and plan_k:
                if self._hizli.istenen:
                    self._hizli.ultra_ayarla(True)
                else:
                    self._hizli.ac(ultra=True)
            for k in plan_k:
                if silindi_mi(k):
                    continue
                lid = k.id()
                yedek = self._yedek.setdefault(lid, {
                    "sadelestirme": sadelestirme_durumu_al(k),
                    "etiket_acik": None,
                    "olcek": None,
                })
                geometri_sadelestirme_ayarla(k, True, esik=ULTRA_SADELESTIRME_ESIGI)
                tur = k.customProperty(MPYY_TYPE_PROPERTY)
                if tur in _RESMI_DETAY_TURLERI and yedek["olcek"] is None:
                    from .plan_olcegi import katman_olcegi, ultra_detay_olcegi_hesapla
                    yedek["olcek"] = (
                        bool(k.hasScaleBasedVisibility()),
                        float(k.minimumScale()),
                        float(k.maximumScale()),
                    )
                    k.setScaleBasedVisibility(True)
                    k.setMinimumScale(float(ultra_detay_olcegi_hesapla(katman_olcegi(k, self._project))))
                    k.setMaximumScale(0.0)
                k.triggerRepaint()
            for k in harici_k:
                if silindi_mi(k):
                    continue
                lid = k.id()
                if lid not in self._yedek:
                    self._yedek[lid] = {
                        "sadelestirme": sadelestirme_durumu_al(k),
                        "etiket_acik": bool(k.labelsEnabled()),
                        "olcek": None,
                    }
                geometri_sadelestirme_ayarla(k, True, esik=ULTRA_SADELESTIRME_ESIGI)
                if k.labelsEnabled():
                    k.setLabelsEnabled(False)
                k.triggerRepaint()
        if self._secim is not None:
            self._secim.askiya_al(True)
        kontrol_duraklat(True)
        self._yol_dinle()

    def _geri_yukle(self, tam_kapanis: bool, hizliyi_geri_al: bool) -> None:
        self._yol_birak()
        kontrol_duraklat(False)
        if self._secim is not None:
            self._secim.askiya_al(False)
        yedekler, self._yedek = self._yedek, {}
        with _kirli_kalsin(self._project):
            for lid, bilgi in yedekler.items():
                k = self._project.mapLayer(lid)
                if k is None or silindi_mi(k):
                    continue
                sadelestirme_durumu_yukle(k, bilgi.get("sadelestirme"))
                if bilgi.get("etiket_acik") is not None:
                    k.setLabelsEnabled(bool(bilgi["etiket_acik"]))
                if bilgi.get("olcek") is not None:
                    acik, en_kucuk, en_buyuk = bilgi["olcek"]
                    k.setScaleBasedVisibility(acik)
                    k.setMinimumScale(en_kucuk)
                    k.setMaximumScale(en_buyuk)
                k.triggerRepaint()
            if tam_kapanis and hizliyi_geri_al and self._hizli is not None:
                if self.onceki_hizli:
                    self._hizli.ultra_ayarla(False)
                else:
                    self._hizli.kapat()

    # -- Silinen yol aksları ------------------------------------------------------------------
    def _yol_dinle(self) -> None:
        """Canlı yol izleyicisi bu kipte kapalıdır: QGIS'in Delete komutuyla silinen aksın platformu ve ada
        kenarları 'Ağı kur'a kadar yerinde kalır. Silinen akslar bekleyen değişiklik sayılır; kip kapanırken
        ağı kurma sorusu gelir."""
        if self._yol_katmani is not None and not silindi_mi(self._yol_katmani):
            return
        from ..maptools.yol_agi_izleyici import _yol_katmanlari
        k = _yol_katmanlari(self._project)
        katman = getattr(k[0], "layer", k[0]) if k else None
        if katman is None or silindi_mi(katman):
            return
        katman.featureDeleted.connect(self._aks_silindi)
        self._yol_katmani = katman

    def _yol_birak(self) -> None:
        katman, self._yol_katmani = self._yol_katmani, None
        if katman is not None and not silindi_mi(katman):
            with contextlib.suppress(TypeError, RuntimeError):
                katman.featureDeleted.disconnect(self._aks_silindi)

    def _aks_silindi(self, fid) -> None:
        if fid < 0 or not self.etkin:
            return  # geçici fid: kayıt ya da kaydedilmemiş aksın geri alınması (eklenirken sayıldı)
        from ..maptools.yol_agi_izleyici import _islem_suruyor
        if _islem_suruyor():
            return  # eklentinin kendi işi (taslak yolun bölünmesi, Yol sil, Ağı kur) sayacı kendisi yönetir
        katman = self._yol_katmani
        if katman is None or silindi_mi(katman):
            return
        i = katman.fields().indexOf("mpyy_tur")
        if i >= 0:
            # Silinen nesne düzenleme tamponundan çıkmıştır; kaydedilmiş türü sağlayıcıdan okunur (birleşik
            # şemada aynı katmanda ada kenarı da vardır).
            istek = QgsFeatureRequest(fid).setFlags(REQ_NO_GEOMETRY).setSubsetOfAttributes([i])
            f = next(katman.dataProvider().getFeatures(istek), None)
            if f is None or f.attribute(i) != "Yolorta":
                return
        self.aks_eklendi(1)

    # -- Proje & tasarımcı kancaları ----------------------------------------------------------
    def _katman_yaziliyor(self, katman, eleman, _belge) -> None:
        if katman is None or silindi_mi(katman):
            return
        bilgi = self._yedek.get(katman.id())
        if bilgi is None:
            return
        _xml_sadelestirme_yaz(eleman, bilgi.get("sadelestirme"))
        if bilgi.get("etiket_acik") is not None:
            eleman.setAttribute("labelsEnabled", "1" if bilgi["etiket_acik"] else "0")
        if bilgi.get("olcek") is not None:
            acik, en_kucuk, en_buyuk = bilgi["olcek"]
            eleman.setAttribute("hasScaleBasedVisibilityFlag", "1" if acik else "0")
            eleman.setAttribute("minScale", f"{en_kucuk:g}")
            eleman.setAttribute("maxScale", f"{en_buyuk:g}")

    def _proje_degisti(self, *_) -> None:
        self._yol_birak()
        degisti = self.istenen or bool(self._yedek)
        self.istenen = False
        self._askida = 0
        self._tasarimci = 0
        self._yedek.clear()
        kontrol_duraklat(False)
        if self._secim is not None:
            self._secim.askiya_al(False)
        self.bekleyen_sifirla()
        if degisti:
            self.durumDegisti.emit(False)

    def _katmanlar_kaldirildi(self, idler) -> None:
        katman = self._yol_katmani
        if katman is not None and (silindi_mi(katman) or katman.id() in (idler or ())):
            self._yol_birak()
        for lid in idler or ():
            self._yedek.pop(lid, None)

    def _katmanlar_eklendi(self, *_) -> None:
        if self.etkin:
            QTimer.singleShot(0, self._yeni_katmanlar)

    def _yeni_katmanlar(self) -> None:
        if silindi_mi(self) or not self.etkin:
            return
        with contextlib.suppress(RuntimeError):
            plan_k = plan_katmanlari(self._project)
            self._uygula(plan_k, self._buyuk_harici_katmanlar(plan_k))

    def _tasarimci_acildi(self, *_) -> None:
        self._tasarimci += 1
        if self.istenen:
            self._askiya_al()

    def _tasarimci_kapandi(self, *_) -> None:
        if self._tasarimci > 0:
            self._tasarimci -= 1
            if self.istenen:
                self._surdur()

    def coz(self) -> None:
        """Panel kapanırken: tüm katmanlar eski haline döner, sinyaller çözülür."""
        with contextlib.suppress(Exception):
            self.kapat(hizliyi_geri_al=True)
        for sinyal, yuva in self._baglar:
            with contextlib.suppress(TypeError, RuntimeError):
                sinyal.disconnect(yuva)
        self._baglar = []
        _ETKIN_YONETICILER[:] = [r for r in _ETKIN_YONETICILER if r() is not None and r() is not self]

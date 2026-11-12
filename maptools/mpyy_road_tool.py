# -*- coding: utf-8 -*-
"""MPYY NİP yol çizme aracı: profil gir, orta aksı çiz, platform üç tabloya yazılsın.

planX CAD Drafting Toolset'teki yol aracının akışı: önce enkesit penceresi,
sonra haritada orta aks (sol tık nokta ekler, Backspace son noktayı siler,
sağ tık / Enter bitirir, Esc çizimi iptal eder). Çizim sırasında platform
önizlenir. Araç etkin kaldıkça aynı profille yeni yollar çizilebilir.

Yakalama projenin ayarından bağımsızdır ve yalnız Yolorta akslarına yapılır (köşe, kenar,
kesişim): uç bordüre ya da ada kenarına değil aksa oturur, T ve X kavşak doğru açılır.
İmleçte QGIS yakalama göstergesi görünür. Shift basılıyken parça önceki parçaya ya da
yakalanan aksa göre ayarlanan açı adımıyla (15°, 30°, 45° ya da 90°; varsayılan 45°) kilitlenir
(dik T kavşak). Çizim bitince bir aksa
0,5 m içinde kalan uç aksa birleştirilir, 2 m kısa kalan uç aksa uzatılır.
"""
from __future__ import annotations

import math
from contextlib import suppress

from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointLocator,
    QgsPointXY,
    QgsProject,
    QgsSnappingConfig,
    QgsWkbTypes,
)
from qgis.gui import QgsMapCanvasSnappingUtils, QgsMapTool, QgsRubberBand, QgsSnapIndicator
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from ..core.mpyy_road import YolProfili, platform_uret, uclari_bagla, yol_ekle
from ..core.nip_workspace import find_mpyy_layer
from .mpyy_road_panel import YolProfilPaneli

GEREKLI = ("Yolorta", "DigerYolNesneleri", "AdaKenari")
YAKALAMA_PIKSEL = 15
UC_BIRLESME_M = 0.5
UC_UZATMA_M = 2.0
# Shift açı kilidinin adımı (derece); panel bu anahtara yazar.
ACI_ADIMI_ANAHTARI = "pln3113_nip/yol/aci_adimi"
ACI_ADIMLARI = (15, 30, 45, 90)
ACI_ADIMI_VARSAYILAN = 45


def aci_adimi() -> int:
    """Açı kilidinin adımı (derece): QgsSettings'ten; geçersiz ya da yoksa 45."""
    from qgis.core import QgsSettings
    try:
        deger = int(float(QgsSettings().value(ACI_ADIMI_ANAHTARI, ACI_ADIMI_VARSAYILAN)))
    except (TypeError, ValueError):
        return ACI_ADIMI_VARSAYILAN
    return deger if deger in ACI_ADIMLARI else ACI_ADIMI_VARSAYILAN


def aci_adimi_kaydet(derece: int) -> None:
    """Açı kilidinin adımını kaydeder (15, 30, 45, 90); başka değer ValueError."""
    from qgis.core import QgsSettings
    if int(derece) not in ACI_ADIMLARI:
        raise ValueError(f"Açı adımı {', '.join(map(str, ACI_ADIMLARI))} dereceden biri olmalı.")
    QgsSettings().setValue(ACI_ADIMI_ANAHTARI, int(derece))


def _kenar_uclari(match):
    """Yakalanan kenarın iki ucu. PyQGIS'te edgePoints() uçları döndürür (C++'taki gibi
    argümana yazmaz)."""
    p1, p2 = match.edgePoints()
    return QgsPointXY(p1), QgsPointXY(p2)


class _YolortaSuzgeci(QgsPointLocator.MatchFilter):
    """Birleşik şemada çizgi katmanında yalnız Yolorta nesnelerine yakalanılır."""

    def __init__(self, idler=None):
        super().__init__()
        self.idler = idler  # None: katmanın tamamı Yolorta (resmî şema)

    def acceptMatch(self, match):
        return self.idler is None or match.featureId() in self.idler


class YolProfilDialog(QDialog):
    """Yol enkesiti penceresi (panel gizliyken ya da panel dışı kullanım için).

    İçerik panelle aynıdır: YolProfilPaneli.
    """

    def __init__(self, parent=None, profil: YolProfili | None = None):
        super().__init__(parent)
        self.setWindowTitle("MPYY Yol Profili")
        lay = QVBoxLayout(self)
        self.panel = YolProfilPaneli(profil)
        lay.addWidget(self.panel)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def profil(self) -> YolProfili:
        return self.panel.profil()


DUZ, YAY, YUVARLAK = "duz", "yay", "yuvarlak"  # çizim kipleri


class MpyyYolCizimAraci(QgsMapTool):
    """MPYY Yol Çiz. Kipler: düz (kırık çizgi), yay (başlangıç, yay üzerinde bir nokta, bitiş; üçüncü tıkta yazılır)
    ve köşeleri yuvarlatılmış kırık çizgi (her köşe ``yaricap`` metrelik teğet yay)."""
    mesaj = pyqtSignal(str)

    def __init__(self, iface, profil: YolProfili, kip: str = DUZ, yaricap: float = 30.0):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.profil = profil
        self.kip = kip
        self.yaricap = yaricap
        self.noktalar: list[QgsPointXY] = []
        self.katmanlar = {}
        self.rb_aks = None
        self.rb_onizleme = None
        self._imlec = None
        self._yakalama = None
        self._suzgec = None
        self._gosterge = None
        self._ilk_yon = None  # ilk nokta bir aksın kenarına yakalandıysa o kenarın yönü (açı kilidi)

    def profil_ayarla(self, profil: YolProfili) -> None:
        """Paneldeki değişiklik: profil çizim sürerken de değişir, önizleme hemen güncellenir."""
        self.profil = profil
        if self.rb_aks is not None:
            self._ciz(self._imlec)
            self._durum()

    # -- yaşam döngüsü -------------------------------------------------
    @staticmethod
    def katmanlari_bul():
        """Resmî şemada üç tablo; birleşik şemada çizgi ve alan katmanlarındaki türler."""
        katmanlar = {ad: find_mpyy_layer(ad) for ad in GEREKLI}
        eksik = [ad for ad, katman in katmanlar.items() if katman is None]
        if eksik:
            from ..core.mpyy_road import TurluKatman
            from ..core.nip_birlesik import birlesik_katman
            alan, cizgi = birlesik_katman("alan"), birlesik_katman("cizgi")
            if alan is not None and cizgi is not None:
                return {"Yolorta": TurluKatman(cizgi, "Yolorta", "cizgi"),
                        "DigerYolNesneleri": TurluKatman(alan, "DigerYolNesneleri", "alan"),
                        "AdaKenari": TurluKatman(cizgi, "AdaKenari", "cizgi")}, []
        return katmanlar, eksik

    def activate(self):
        super().activate()
        self.katmanlar, eksik = self.katmanlari_bul()
        if eksik:
            self.iface.messageBar().pushWarning(
                "MPYY Yol", "Projede bulunamayan katman: " + ", ".join(eksik)
                + ". MPYY 1.1.7 NİP veritabanını panelden yükleyin.")
            self.canvas.unsetMapTool(self)
            return
        self.rb_aks = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.LineGeometry)
        self.rb_aks.setColor(QColor(220, 38, 38))
        self.rb_aks.setWidth(2)
        self.rb_onizleme = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PolygonGeometry)
        self.rb_onizleme.setColor(QColor(220, 38, 38, 160))
        self.rb_onizleme.setFillColor(QColor(220, 38, 38, 50))
        self.rb_onizleme.setWidth(1)
        self._yakalamayi_kur()
        self._durum()

    def _yakalamayi_kur(self):
        """Projenin yakalama ayarından bağımsız: yalnız Yolorta, köşe + kenar + kesişim."""
        katman = getattr(self.katmanlar["Yolorta"], "layer", self.katmanlar["Yolorta"])
        cfg = QgsSnappingConfig(QgsProject.instance())
        cfg.setEnabled(True)
        cfg.setMode(Qgis.SnappingMode.AdvancedConfiguration)
        cfg.setIntersectionSnapping(True)
        cfg.setIndividualLayerSettings(katman, QgsSnappingConfig.IndividualLayerSettings(
            True, Qgis.SnappingTypes(Qgis.SnappingType.Vertex | Qgis.SnappingType.Segment),
            YAKALAMA_PIKSEL, Qgis.MapToolUnit.Pixels, 0.0, 0.0))
        self._yakalama = QgsMapCanvasSnappingUtils(self.canvas, self)
        self._yakalama.setConfig(cfg)
        self._suzgec = _YolortaSuzgeci()
        self._yollari_tazele()
        if self._gosterge is None:
            self._gosterge = QgsSnapIndicator(self.canvas)

    def _yollari_tazele(self):
        katman = self.katmanlar.get("Yolorta")
        if self._suzgec is None or katman is None or not hasattr(katman, "layer"):
            return
        istek = QgsFeatureRequest().setSubsetOfAttributes([]).setFlags(QgsFeatureRequest.Flag.NoGeometry)
        self._suzgec.idler = {f.id() for f in katman.getFeatures(istek)}

    def deactivate(self):
        self._temizle()
        if self._gosterge is not None:
            self._gosterge.setMatch(QgsPointLocator.Match())
            self._gosterge = None
        self._yakalama = None
        for rb in (self.rb_aks, self.rb_onizleme):
            if rb is not None:
                self.canvas.scene().removeItem(rb)
        self.rb_aks = self.rb_onizleme = None
        super().deactivate()

    # -- olaylar -------------------------------------------------------
    def _eslesme(self, event):
        if self._yakalama is None:
            return QgsPointLocator.Match()
        return self._yakalama.snapToMap(event.pos(), self._suzgec)

    def _nokta(self, event, match=None) -> QgsPointXY:
        """İmlecin noktası: Yolorta'ya yakalanmış; Shift basılıysa açı kilitli."""
        match = match if match is not None else self._eslesme(event)
        nokta = QgsPointXY(match.point()) if match.isValid() else self.toMapCoordinates(event.pos())
        if self.noktalar and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            nokta = self._kilitle(nokta, match)
        return nokta

    def _kilitle(self, nokta: QgsPointXY, match) -> QgsPointXY:
        """Son parçayı önceki parçaya (yoksa ilk noktanın aksına, o da yoksa yataya) göre
        ayarlanan açı adımına (``aci_adimi``, varsayılan 45°) kilitler; imleç bir aksın kenarındaysa
        kilitli doğru o aksı keser."""
        son = self.noktalar[-1]
        if len(self.noktalar) >= 2:
            a = self.noktalar[-2]
            ref = math.atan2(son.y() - a.y(), son.x() - a.x())
        else:
            ref = self._ilk_yon or 0.0
        dx, dy = nokta.x() - son.x(), nokta.y() - son.y()
        if dx == 0 and dy == 0:
            return nokta
        aci = math.atan2(dy, dx)
        adim = math.radians(aci_adimi())
        kilit = ref + round((aci - ref) / adim) * adim
        ux, uy = math.cos(kilit), math.sin(kilit)
        if match.isValid() and match.hasEdge():
            p1, p2 = _kenar_uclari(match)
            ex, ey = p2.x() - p1.x(), p2.y() - p1.y()
            payda = ux * ey - uy * ex
            if abs(payda) > 1e-9:  # kilitli doğru ile aksın kenarının kesişimi
                t = ((p1.x() - son.x()) * ey - (p1.y() - son.y()) * ex) / payda
                return QgsPointXY(son.x() + t * ux, son.y() + t * uy)
        boy = dx * ux + dy * uy
        return QgsPointXY(son.x() + boy * ux, son.y() + boy * uy)

    def canvasPressEvent(self, event):
        if self.rb_aks is None:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            match = self._eslesme(event)
            if not self.noktalar:
                self._ilk_yon = None
                if match.isValid() and match.hasEdge():
                    p1, p2 = _kenar_uclari(match)
                    self._ilk_yon = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
            self.noktalar.append(self._nokta(event, match))
            if self.kip == YAY and len(self.noktalar) == 3:
                self._bitir()  # yay üç noktayla tamamdır
                return
            self._ciz()
            self._durum()
        elif event.button() == Qt.MouseButton.RightButton:
            self._bitir()

    def canvasMoveEvent(self, event):
        if self.rb_aks is None:
            return
        match = self._eslesme(event)
        if self._gosterge is not None:
            self._gosterge.setMatch(match)
        if self.noktalar:
            self._imlec = self._nokta(event, match)
            self._ciz(self._imlec)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._temizle()
            self.mesaj.emit("🛣 Çizim iptal edildi.")
        elif key == Qt.Key.Key_Backspace and self.noktalar:
            self.noktalar.pop()
            self._ciz()
            self._durum()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._bitir()
        else:
            return
        event.accept()

    # -- çizim -----------------------------------------------------------
    def _donusum(self):
        return QgsCoordinateTransform(
            self.canvas.mapSettings().destinationCrs(), self.katmanlar["Yolorta"].crs(), QgsProject.instance())

    def _aks_noktalari(self, noktalar: list) -> list:
        """Tıklanan noktalardan aks: kipe göre yay ya da köşeleri yuvarlatılmış çizgi (harita KRS'sinde)."""
        from ..core.mpyy_road import koseleri_yuvarla, yay_noktalari
        adim = max(1.0, self.canvas.mapUnitsPerPixel() * 4)
        if self.kip == YAY and len(noktalar) == 3:
            return yay_noktalari(noktalar[0], noktalar[1], noktalar[2], adim)
        if self.kip == YUVARLAK and len(noktalar) >= 3:
            return koseleri_yuvarla(noktalar, self.yaricap, adim)
        return list(noktalar)

    def _ciz(self, imlec: QgsPointXY | None = None):
        noktalar = self._aks_noktalari(self.noktalar + ([imlec] if imlec is not None else []))
        self.rb_aks.reset(QgsWkbTypes.GeometryType.LineGeometry)
        for n in noktalar:
            self.rb_aks.addPoint(n)
        self.rb_onizleme.reset(QgsWkbTypes.GeometryType.PolygonGeometry)
        if len(noktalar) < 2:
            return
        with suppress(Exception):  # önizleme hatası çizimi engellememeli
            aks = QgsGeometry.fromPolylineXY(noktalar)
            ileri = self._donusum()
            aks.transform(ileri)
            parcalar = platform_uret(aks, self.profil)
            platform = QgsGeometry.unaryUnion(
                [g for k, g in parcalar.items() if k != "kenarlar" and g is not None])
            platform.transform(QgsCoordinateTransform(
                self.katmanlar["Yolorta"].crs(), self.canvas.mapSettings().destinationCrs(), QgsProject.instance()))
            self.rb_onizleme.setToGeometry(platform, None)

    def _durum(self):
        p = self.profil
        if self.kip == YAY:
            adim = ("başlangıcı", "yayın geçeceği bir noktayı", "bitişi")[min(len(self.noktalar), 2)]
            self.mesaj.emit(f"◠ Yay ile yol — {p.toplam_genislik:.2f} m | {adim} tıklayın | Backspace: geri al, Esc: iptal")
            return
        kip = f"köşeler R = {self.yaricap:.0f} m yuvarlanır | " if self.kip == YUVARLAK else ""
        self.mesaj.emit(
            f"🛣 Yol çiz — {p.toplam_genislik:.2f} m | {kip}{len(self.noktalar)} nokta | "
            "Sol tık: nokta, Shift: açı kilidi, Backspace: geri al, Sağ tık/Enter: bitir, Esc: iptal")

    def _temizle(self):
        self.noktalar = []
        self._imlec = None
        if self.rb_aks is not None:
            self.rb_aks.reset(QgsWkbTypes.GeometryType.LineGeometry)
        if self.rb_onizleme is not None:
            self.rb_onizleme.reset(QgsWkbTypes.GeometryType.PolygonGeometry)

    def _bitir(self):
        if len(self.noktalar) < 2:
            self.mesaj.emit("🛣 En az iki nokta gerekli.")
            return
        if self.kip == YAY and len(self.noktalar) == 2:
            self.mesaj.emit("◠ Yay için üçüncü nokta (bitiş) gerekli; iki noktayla düz yol yazılır.")
        aks = QgsGeometry.fromPolylineXY(self._aks_noktalari(self.noktalar))
        try:
            aks.transform(self._donusum())
            # Aksa 0,5 m kala biten ya da 2 m kısa kalan uç aksa bağlanır.
            kutu = aks.boundingBox()
            kutu.grow(UC_UZATMA_M + 1.0)
            komsular = [f.geometry() for f in self.katmanlar["Yolorta"].getFeatures(
                QgsFeatureRequest().setFilterRect(kutu).setSubsetOfAttributes([])) if f.hasGeometry()]
            aks, baglanti = uclari_bagla(aks, komsular, UC_BIRLESME_M, UC_UZATMA_M)
            cepler = _ucu_kapanan_cepler(self.katmanlar["Yolorta"], aks)
            from ..core.mpyy_road import geri_alma_etiketi
            with geri_alma_etiketi():  # yol, bölme ve çevresinin yeniden kurulması tek Ctrl+Z
                sayac = self._yaz(aks, cepler)
        except Exception as exc:  # öğrenciye hata çubuğunda gösterilir
            self.iface.messageBar().pushCritical("MPYY Yol", f"Yol üretilemedi: {exc}")
            self._temizle()
            return
        self._bildir(sayac, baglanti)

    def _yaz(self, aks, cepler) -> dict:
        """Yolu yazar, kesişimlerde böler; yeni yolun kavşakları (refüj açıklığı, burun, kavşak
        çözümleri) ve kapanan dönüş cepleri için çevresi yerel olarak yeniden kurulur."""
        sayac = yol_ekle(aks, self.profil, self.katmanlar["Yolorta"],
                         self.katmanlar["DigerYolNesneleri"], self.katmanlar["AdaKenari"])
        # Yeni aks ve kestiği akslar kesişimlerde bölünür (düğümden düğüme parçalar).
        from ..core.mpyy_road import dugumlerde_bol
        from .yol_agi_izleyici import izleme_disi
        kutu = aks.boundingBox()
        kutu.grow(1.0)
        yakin = [f.id() for f in self.katmanlar["Yolorta"].getFeatures(
            QgsFeatureRequest().setFilterRect(kutu).setNoAttributes())]
        with izleme_disi():
            dugumlerde_bol(self.katmanlar["Yolorta"], yakin)
        from ..core.mpyy_road import ENKESIT_ALANLARI, profil_alanlardan, yari_genislik
        from .yol_agi_izleyici import yol_agini_guncelle
        eski = dict(cepler)  # yeni yol bir çıkmaz uca bağlandıysa oradaki dönüş cebi kalkar
        temas = aks.buffer(0.05, 4)
        yo = self.katmanlar["Yolorta"]
        adlar = [a for a in ENKESIT_ALANLARI if yo.fields().indexOf(a) >= 0]
        for f in yo.getFeatures(QgsFeatureRequest().setFilterRect(kutu).setSubsetOfAttributes(adlar, yo.fields())):
            if f.hasGeometry() and f.geometry().intersects(temas) and f.id() not in eski:
                try:
                    eski[f.id()] = (QgsGeometry(f.geometry()), yari_genislik(profil_alanlardan(f)))
                except ValueError:
                    continue
        if eski:
            with izleme_disi():
                yol_agini_guncelle(eski=eski)
        return sayac

    def _bildir(self, sayac, baglanti):
        # Yolun kapattığı bloklar kendiliğinden fonksiyonu seçilmemiş ada olur.
        try:
            yeni_ada = adalari_uret(secimle=False)["eklenen"]
        except ValueError as exc:
            yeni_ada = 0
            self.iface.messageBar().pushWarning("MPYY Yol", f"Adalar oluşturulamadı: {exc}")
        self.iface.messageBar().pushSuccess(
            "MPYY Yol",
            f"Yol eklendi ({self.profil.toplam_genislik:.2f} m): taşıt yolu {sayac['TasitYolu']}, "
            f"refüj {sayac['Refuj']}, kaldırım {sayac['Kaldirim']}, ada kenarı {sayac['AdaKenari']}"
            + (f"; {sayac['kavsak']} kavşak köşesi yuvarlandı" if sayac.get("kavsak") else "")
            + (f"; {yeni_ada} yeni ada (fonksiyonu seçilmemiş, turuncu kesik çizgi)" if yeni_ada else "")
            + (f"; {', '.join(baglanti)}" if baglanti else ""))
        self._yollari_tazele()
        self._temizle()
        self._durum()


def _ucu_kapanan_cepler(yolorta, aks) -> dict:
    """Ucu yeni aksa değen, dönüş cebi olan akslar: {fid: (geometri, yarı genişlik)} (yerel kurma için)."""
    from ..core.mpyy_road import profil_alanlardan, yari_genislik
    if yolorta.fields().indexOf("DonusCebi") < 0:
        return {}
    from ..core.mpyy_road import ENKESIT_ALANLARI
    kutu = aks.boundingBox()
    kutu.grow(1.0)
    out = {}
    # Yalnız enkesit alanları okunur: bütün sütunlar Kontrol sanal alanını hesaplatır (nesne başına ~50 ms).
    adlar = [a for a in ENKESIT_ALANLARI if yolorta.fields().indexOf(a) >= 0]
    for f in yolorta.getFeatures(QgsFeatureRequest().setFilterRect(kutu).setSubsetOfAttributes(adlar, yolorta.fields())):
        if not f.hasGeometry() or not f["DonusCebi"] or str(f["DonusCebi"]) == "NULL":
            continue
        g = f.geometry()
        cizgi = g.asPolyline() if not g.isMultipart() else [n for p in g.asMultiPolyline() for n in p]
        if len(cizgi) < 2:
            continue
        if any(QgsGeometry.fromPointXY(u).distance(aks) < 0.05 for u in (cizgi[0], cizgi[-1])):
            try:
                out[f.id()] = (QgsGeometry(g), yari_genislik(profil_alanlardan(f)))
            except ValueError:
                continue
    return out


def adalari_uret(project=None, secimle: bool = True) -> dict:
    """Projedeki MPYY yol katmanlarının ada kenarlarından imar adalarını üretir.

    Birleşik şemada adalar alan katmanına fonksiyonu boş olarak eklenir. Resmî şemada
    fonksiyon tablosu bilinmediği için adalar projedeki tek "İmar Adaları" ara katmanına
    yazılır; fonksiyon tablolarında ya da ara katmanda zaten olan adalar yeniden
    üretilmez. Fonksiyon adalara_fonksiyon_ver ile verilir. Plan onama sınırı (PlanSiniri) varsa yol
    ağının kenarındaki açık adalar onunla kapanır.

    Dönüş: {"eklenen", "yol", "mevcut", "sinir": bool, "katman": QgsVectorLayer}
    """
    from qgis.core import QgsFeature, QgsFeatureRequest, QgsVectorLayerUtils

    from ..core.mpyy_road import adalari_olustur
    from ..core.nip_birlesik import birlesik_katman
    from ..core.nip_checks import MOSAIC_TYPES

    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ValueError("Projede bulunamayan katman: " + ", ".join(eksik))
    alan = birlesik_katman("alan", project)
    birlesik = alan is not None and getattr(katmanlar["AdaKenari"], "layer", None) is not None

    def birlesim(geomlar):
        geomlar = [g for g in geomlar if g is not None and not g.isEmpty()]
        return QgsGeometry.unaryUnion(geomlar) if geomlar else None

    if birlesik:
        sinir = birlesim(f.geometry() for f in alan.getFeatures(
            QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'PlanSiniri'")))
        mozaik = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
        mevcut = birlesim(f.geometry() for f in alan.getFeatures(QgsFeatureRequest().setFilterExpression(
            f"\"mpyy_tur\" IN ({mozaik}) OR \"mpyy_tur\" IS NULL")))
    else:
        katman = find_mpyy_layer("PlanSiniri", project)
        sinir = birlesim(f.geometry() for f in katman.getFeatures()) if katman is not None else None
        # Fonksiyon tablolarındaki ve ara katmandaki adalar yeniden üretilmez.
        mevcut = birlesim(f.geometry() for k in resmi_ada_katmanlari(project)
                          for f in k.getFeatures(QgsFeatureRequest().setSubsetOfAttributes([])) if f.hasGeometry())
    # Çizgi katmanında seçili ada kenarı varsa yalnız onların sınırladığı adalar üretilir.
    kenar_katmani = getattr(katmanlar["AdaKenari"], "layer", katmanlar["AdaKenari"])
    tur_alani = kenar_katmani.fields().indexOf("mpyy_tur")
    secili = [f.geometry() for f in kenar_katmani.selectedFeatures()
              if f.hasGeometry() and (tur_alani < 0 or f.attribute(tur_alani) == "AdaKenari")] if secimle else []
    sonuc = adalari_olustur(katmanlar["AdaKenari"], katmanlar["DigerYolNesneleri"], sinir, mevcut,
                            birlesim(secili) if secili else None)
    adalar = sonuc["adalar"]

    secilmemis = []
    if birlesik:
        hedef = alan
        # Daha önce üretilmiş ama fonksiyonu seçilmemiş adalar: bulunur ve seçilir, görünsünler.
        if sonuc["mevcut_adalar"]:
            tur_i = alan.fields().indexOf("mpyy_tur")
            istek = QgsFeatureRequest().setFilterExpression("coalesce(\"mpyy_tur\", '') = ''")
            for f in alan.getFeatures(istek):
                g = f.geometry()
                if tur_i >= 0 and f.hasGeometry() and any(
                        g.intersects(m) and g.intersection(m).area() > 0.5 * m.area() for m in sonuc["mevcut_adalar"]):
                    secilmemis.append(f.id())
        eklenenler = []
        acildi = False
        if adalar:
            if not hedef.isEditable():
                if not hedef.startEditing():
                    raise ValueError(f"{hedef.name()} düzenlemeye açılamadı.")
                acildi = True
            yakala = hedef.featureAdded.connect(eklenenler.append)
            hedef.beginEditCommand("Ada kenarlarından adalar")
            for geom in adalar:
                hedef.addFeature(QgsVectorLayerUtils.createFeature(hedef, geom))
            hedef.endEditCommand()
            hedef.featureAdded.disconnect(yakala)
            if acildi:
                # Katmanı bu işlem açtıysa kaydedilir: adalar fid alır. Kullanıcı zaten
                # düzenliyorsa bekleyen değişiklikleri onun yerine kaydedilmez.
                eski = set(f.id() for f in hedef.getFeatures(QgsFeatureRequest().setNoAttributes()
                                                              .setFlags(QgsFeatureRequest.Flag.NoGeometry)))
                if not hedef.commitChanges():
                    hata = "; ".join(hedef.commitErrors())
                    hedef.rollBack()
                    raise ValueError(f"{hedef.name()} kaydedilemedi: {hata}")
                yeni_idler = set(f.id() for f in hedef.getFeatures(QgsFeatureRequest().setNoAttributes()
                                                                   .setFlags(QgsFeatureRequest.Flag.NoGeometry)))
                eklenenler = sorted(yeni_idler - (eski - set(eklenenler)))
        # Yeni ve önceden üretilmiş fonksiyonsuz adalar seçili gelir; stil "fonksiyonu seçilmemiş"
        # kuralıyla tazelenir (katman eklentinin eski sürümüyle yüklenmiş olsa da adalar görünür).
        hedef.selectByIds(eklenenler + secilmemis)
        from ..core.nip_birlesik import lejant_daralt
        lejant_daralt(hedef)
        hedef.triggerRepaint()
    else:
        # Resmî şemada fonksiyon belli olmadığı için adalar ara katmana yazılır; öğrenci
        # "Seçili adalara fonksiyon ver" ile fonksiyonu verince ada o fonksiyonun tablosuna geçer.
        # Yol Çiz'den çağrılınca ara katman yalnız ada çıkarsa açılır.
        hedef = imar_adalari_katmani(project, katmanlar["AdaKenari"].crs(), olustur=bool(adalar) or secimle)
        if hedef is None:
            return {"eklenen": 0, "yol": sonuc["yol"], "mevcut": sonuc["mevcut"], "kaydedildi": False,
                    "sinir": sinir is not None, "katman": None, "secili_kenar": 0, "secilmemis": 0}
        no = max((f["ada_no"] or 0 for f in hedef.getFeatures()), default=0)
        once = set(hedef.allFeatureIds())
        ozellikler = []
        for no, geom in enumerate(adalar, no + 1):
            f = QgsFeature(hedef.fields())
            f.setGeometry(geom)
            f.setAttributes([no, round(geom.area(), 2)])
            ozellikler.append(f)
        if ozellikler:
            hedef.dataProvider().addFeatures(ozellikler)
            hedef.updateExtents()
        hedef.selectByIds(sorted(set(hedef.allFeatureIds()) - once))
        hedef.triggerRepaint()
    return {"eklenen": len(adalar), "yol": sonuc["yol"], "mevcut": sonuc["mevcut"],
            "kaydedildi": birlesik and bool(adalar) and not hedef.isEditable(),
            "sinir": sinir is not None, "katman": hedef, "secili_kenar": len(secili),
            "secilmemis": len(secilmemis)}


# ---------------------------------------------------------------------------
# Resmî (88 tablolu) şema: ara "İmar Adaları" katmanı ve adayı fonksiyon tablosuna taşıma
# ---------------------------------------------------------------------------
ARA_KATMAN_OZELLIGI = "pln3113/imar_adalari"
ARA_KATMAN_ADI = "İmar Adaları (fonksiyonu seçilmemiş)"


def _ada_turleri() -> tuple:
    """Adayı oluşturan (mozaik) MPYY alan türleri; yol platformu hariç."""
    from ..core.nip_checks import MOSAIC_TYPES
    return tuple(t for t in MOSAIC_TYPES if t != "DigerYolNesneleri")


def imar_adalari_katmani(project=None, crs=None, olustur: bool = True):
    """Resmî şemada fonksiyonu henüz seçilmemiş adaların ara katmanı (bellekte).

    Adalar buradan "Seçili adalara fonksiyon ver" ile fonksiyonun MPYY tablosuna geçer.
    Projede bir tane olur; yoksa ve ``olustur`` ise açılır."""
    from qgis.core import QgsVectorLayer
    project = project or QgsProject.instance()
    for lyr in project.mapLayers().values():
        if isinstance(lyr, QgsVectorLayer) and lyr.customProperty(ARA_KATMAN_OZELLIGI):
            return lyr
    if not olustur:
        return None
    if crs is None:
        yolorta = find_mpyy_layer("Yolorta", project)
        crs = yolorta.crs() if yolorta is not None else project.crs()
    katman = QgsVectorLayer("MultiPolygon?field=ada_no:integer&field=alan_m2:double", ARA_KATMAN_ADI, "memory")
    katman.setCrs(crs)
    katman.setCustomProperty(ARA_KATMAN_OZELLIGI, True)
    project.addMapLayer(katman)
    return katman


def resmi_ada_katmanlari(project=None) -> list:
    """Resmî şemada adaların bulunduğu katmanlar: projedeki fonksiyon tabloları ve ara katman."""
    project = project or QgsProject.instance()
    katmanlar = [k for k in (find_mpyy_layer(t, project) for t in _ada_turleri()) if k is not None]
    ara = imar_adalari_katmani(project, olustur=False)
    return katmanlar + ([ara] if ara is not None else [])


def ada_fonksiyonlari() -> list:
    """Adaya verilebilecek plan fonksiyonları (Ek-1e alan satırları), katalog sırasıyla."""
    from ..core.nip_birlesik import katalog_satirlari
    turler = set(_ada_turleri())
    return [s for s in katalog_satirlari() if s["geometri"] == "alan" and s["mpyy_tur"] in turler]


def _secili_adalar(project) -> list:
    """Haritada seçili adalar: [(katman, [fid])]. Birleşik şemada alan katmanındaki ada
    türleri ve fonksiyonsuz nesneler; resmî şemada fonksiyon tabloları ve ara katman."""
    from ..core.nip_birlesik import birlesik_katman
    alan = birlesik_katman("alan", project)
    if alan is not None:
        turler = set(_ada_turleri())
        i = alan.fields().indexOf("mpyy_tur")
        fidler = [f.id() for f in alan.getFeatures(QgsFeatureRequest().setFilterFids(alan.selectedFeatureIds())
                                                    .setSubsetOfAttributes([i]))
                  if f.attribute(i) in turler or not f.attribute(i)]
        return [(alan, fidler)] if fidler else []
    return [(k, list(k.selectedFeatureIds())) for k in resmi_ada_katmanlari(project) if k.selectedFeatureCount()]


def _duzenle(katman, ad, islem):
    """Katman düzenlemede değilse açar, işlemi tek geri alma adımıyla yapar ve kaydeder;
    düzenlemedeyse kaydetmez (Ctrl+Z ile geri alınabilir). Süren bir yol işleminin içindeyse
    (ör. kavşak çözümünün adaları) adım o işlemin geri alma etiketini taşır."""
    from ..core.mpyy_road import _kaydedildi, komut_ac
    acildi = not katman.isEditable()
    if acildi and not katman.startEditing():
        raise ValueError(f"{katman.name()} düzenlemeye açılamadı.")
    komut_ac(katman, ad)
    try:
        islem()
    except Exception:
        katman.destroyEditCommand()
        if acildi:
            katman.rollBack()
        raise
    katman.endEditCommand()
    if acildi:
        _kaydedildi(katman)
    if acildi and not katman.commitChanges():
        hata = "; ".join(katman.commitErrors())
        katman.rollBack()
        raise ValueError(f"{katman.name()} kaydedilemedi: {hata}")


def adalara_fonksiyon_ver(fonksiyon: str, project=None, hedefler=None, ek_nitelik: dict | None = None) -> dict:
    """Haritada seçili adalara plan fonksiyonu verir; iki şemada aynı iş.

    Birleşik şemada fonksiyon, üst grup, alt sınıf, MPYY türü ve tür kodları (ör.
    GelismeKonutAlaniYogunluk) adanın kendisine yazılır. Resmî şemada her fonksiyonun
    ayrı tablosu olduğu için ada o tabloya kodlarıyla yazılır ve eski yerinden (ara katman
    ya da önceki fonksiyonun tablosu) silinir; aynı tablodaysa yalnız kodlar değişir.

    ``hedefler``: [(katman, [fid])]; verilmezse haritada seçili adalar. ``ek_nitelik``: fonksiyon
    kodlarına ek olarak yazılacak nitelikler (ad -> değer; stil boyacısı, kavşak adası).

    Dönüş: {"ada", "tablo", "yeni": [(katman, nesne)] resmî şemada yeni tabloya yazılanlar}
    """
    import json

    from qgis.core import QgsVectorLayerUtils

    project = project or QgsProject.instance()
    satir = next((s for s in ada_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        raise ValueError(f"Adaya verilebilecek bir plan fonksiyonu değil: {fonksiyon}")
    secim = [(k, list(f)) for k, f in hedefler if f] if hedefler is not None else _secili_adalar(project)
    if not secim:
        raise ValueError("Haritada seçili ada yok. Fonksiyon vermek istediğiniz adaları seçin.")
    tur = satir["mpyy_tur"]
    kosullar = json.loads(satir["kosullar"])
    ek = dict(ek_nitelik or {})
    toplam = sum(len(fidler) for _k, fidler in secim)

    from ..core.nip_birlesik import birlesik_katman
    alan = birlesik_katman("alan", project)
    if alan is not None:
        degerler = {**ek, "fonksiyon": fonksiyon, "ust_grup": satir["detay_sinifi"],
                    "alt_sinif": satir["detay_alt_sinifi"], "mpyy_tur": tur, **kosullar}
        degerler = {alan.fields().indexOf(k): v for k, v in degerler.items() if alan.fields().indexOf(k) >= 0}

        def yaz():
            for katman, fidler in secim:
                for fid in fidler:
                    katman.changeAttributeValues(fid, degerler)
        _duzenle(alan, f"Adalar: {fonksiyon}", yaz)
        alan.triggerRepaint()
        return {"ada": toplam, "tablo": alan.name(), "yeni": []}

    hedef = find_mpyy_layer(tur, project)
    if hedef is None:
        raise ValueError(f"{tur} tablosu projede yüklü değil.")
    alanlar = hedef.fields()
    kodlar = {alanlar.indexOf(k): v for k, v in {**ek, **kosullar}.items() if alanlar.indexOf(k) >= 0}
    cok = QgsWkbTypes.isMultiType(hedef.wkbType())
    tasinacak = []  # (kaynak katman, fid)
    yeni = []
    for kaynak, fidler in secim:
        if kaynak is hedef:  # aynı tablo: yalnız kodlar değişir
            _duzenle(hedef, f"Adalar: {fonksiyon}",
                     lambda fidler=fidler: [hedef.changeAttributeValues(fid, kodlar) for fid in fidler])
            continue
        if kaynak.crs() != hedef.crs():
            raise ValueError(f"{kaynak.name()} ile {tur} tablosunun koordinat sistemi farklı.")
        ortak = [(kaynak.fields().indexOf(f.name()), alanlar.indexOf(f.name())) for f in alanlar
                 if f.name() != "fid" and kaynak.fields().indexOf(f.name()) >= 0]
        for f in kaynak.getFeatures(QgsFeatureRequest().setFilterFids(fidler)):
            if not f.hasGeometry():
                continue
            g = QgsGeometry(f.geometry())
            parcalar = [g] if cok or not g.isMultipart() else [QgsGeometry(p) for p in g.asGeometryCollection()]
            # Önceki tablodaki ortak nitelikler (ad, not, tarih ...) korunur, kodlar yenidir.
            nitelik = {j: f.attribute(i) for i, j in ortak}
            nitelik.update(kodlar)
            for parca in parcalar:
                if cok:
                    parca.convertToMultiType()
                n = QgsVectorLayerUtils.createFeature(hedef, parca, nitelik)
                if alanlar.indexOf("fid") >= 0:
                    n.setAttribute(alanlar.indexOf("fid"), None)  # GeoPackage anahtarı kayıtta atanır
                yeni.append(n)
            tasinacak.append((kaynak, f.id()))
    if yeni:
        def ekle():
            if not all(hedef.addFeature(n) for n in yeni):
                raise ValueError(f"{hedef.name()} tablosuna yazılamadı.")
        _duzenle(hedef, f"Adalar: {fonksiyon}", ekle)
        for kaynak in {id(k): k for k, _f in tasinacak}.values():
            fidler = [fid for k, fid in tasinacak if k is kaynak]
            if kaynak.customProperty(ARA_KATMAN_OZELLIGI):
                kaynak.dataProvider().deleteFeatures(fidler)
                kaynak.removeSelection()
            else:
                _duzenle(kaynak, f"Adalar: {fonksiyon}", lambda k=kaynak, ids=fidler: k.deleteFeatures(ids))
            kaynak.triggerRepaint()
    hedef.triggerRepaint()
    return {"ada": toplam, "tablo": hedef.name(), "yeni": [(hedef, n) for n in yeni]}


def cizim_simgesi(kod: str, renk: str = "#1f2937"):
    """Plan Çiz simgeleri (48 piksel, tema rengiyle): duz, yay, yuvarlak, tasi, fonksiyon, numarala."""
    from qgis.PyQt.QtCore import QPointF, QRectF
    from qgis.PyQt.QtGui import QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    koyu, kirmizi, yesil = QColor(renk), QColor(220, 38, 38), QColor(22, 163, 74)

    def kalem(c, w, kesik=False):
        k = QPen(c)
        k.setWidthF(w)
        k.setCapStyle(Qt.PenCapStyle.FlatCap)
        k.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if kesik:
            k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.setBrush(Qt.BrushStyle.NoBrush)

    def nokta(x, y):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kirmizi)
        p.drawEllipse(QRectF(x - 3.5, y - 3.5, 7, 7))

    if kod == DUZ:  # kırık çizgi yol
        kalem(koyu, 9)
        p.drawPolyline(QPolygonF([QPointF(4, 40), QPointF(20, 18), QPointF(44, 14)]))
        kalem(QColor(255, 255, 255), 1.5, True)
        p.drawPolyline(QPolygonF([QPointF(4, 40), QPointF(20, 18), QPointF(44, 14)]))
        for x, y in ((4, 40), (20, 18), (44, 14)):
            nokta(x, y)
    elif kod == YAY:  # üç noktalı yay
        yol = QPainterPath(QPointF(5, 40))
        yol.quadTo(QPointF(24, -2), QPointF(43, 40))
        kalem(koyu, 9)
        p.drawPath(yol)
        kalem(QColor(255, 255, 255), 1.5, True)
        p.drawPath(yol)
        for x, y in ((5, 40), (24, 19), (43, 40)):
            nokta(x, y)
    elif kod == YUVARLAK:  # köşesi teğet yayla yuvarlanmış yol, ince kırık çizgi kılavuz
        kalem(QColor(156, 163, 175), 1.5, True)
        p.drawPolyline(QPolygonF([QPointF(4, 42), QPointF(4, 8), QPointF(42, 8)]))
        yol = QPainterPath(QPointF(8, 44))
        yol.lineTo(QPointF(8, 28))
        yol.quadTo(QPointF(8, 12), QPointF(24, 12))
        yol.lineTo(QPointF(44, 12))
        kalem(koyu, 9)
        p.drawPath(yol)
        kalem(QColor(255, 255, 255), 1.5, True)
        p.drawPath(yol)
        kalem(kirmizi, 2)
        p.drawLine(QPointF(24, 30), QPointF(13, 19))
        f = QFont()
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(kirmizi)
        p.drawText(QRectF(24, 24, 22, 20), Qt.AlignmentFlag.AlignCenter, "R")
    elif kod == "tasi":  # kavşağı tutup kaydır: artı yol ve dört yönlü ok
        kalem(koyu, 8)
        p.drawLine(QPointF(4, 30), QPointF(30, 30))
        p.drawLine(QPointF(18, 44), QPointF(18, 16))
        kalem(kirmizi, 2.5)
        for (x1, y1, x2, y2) in ((34, 4, 34, 24), (24, 14, 44, 14)):
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kirmizi)
        for tri in (((34, 1), (30, 6), (38, 6)), ((34, 27), (30, 22), (38, 22)),
                    ((21, 14), (26, 10), (26, 18)), ((47, 14), (42, 10), (42, 18))):
            p.drawPolygon(QPolygonF([QPointF(*q) for q in tri]))
        p.setBrush(QColor(255, 255, 255))
        kalem(kirmizi, 2)
        p.drawEllipse(QRectF(14, 26, 8, 8))
    elif kod == "fonksiyon":  # seçili adaya renk ver
        kalem(QColor(217, 119, 6), 2.5, True)
        p.setBrush(QColor(254, 243, 199))
        p.drawRect(QRectF(5, 12, 26, 26))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(250, 204, 21))
        p.drawRect(QRectF(17, 4, 26, 26))
        kalem(koyu, 2)
        p.drawRect(QRectF(17, 4, 26, 26))
        kalem(yesil, 3.5)
        p.drawPolyline(QPolygonF([QPointF(22, 18), QPointF(28, 24), QPointF(39, 11)]))
    elif kod == "numarala":  # ada numaraları
        kalem(koyu, 2)
        f = QFont()
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        for i, (x, y) in enumerate(((3, 3), (25, 3), (3, 25), (25, 25))):
            p.setPen(QPen(koyu, 2))
            p.drawRect(QRectF(x, y, 20, 20))
            p.drawText(QRectF(x, y, 20, 20), Qt.AlignmentFlag.AlignCenter, str(i + 1))
    p.end()
    return QIcon(pm)

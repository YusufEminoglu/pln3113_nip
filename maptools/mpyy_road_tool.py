# -*- coding: utf-8 -*-
"""MPYY NİP yol çizme aracı: profil gir, orta aksı çiz, platform üç tabloya yazılsın.

planX CAD Drafting Toolset'teki yol aracının akışı: önce enkesit penceresi,
sonra haritada orta aks (sol tık nokta ekler, Backspace son noktayı siler,
sağ tık / Enter bitirir, Esc çizimi iptal eder). Çizim sırasında platform
önizlenir. Araç etkin kaldıkça aynı profille yeni yollar çizilebilir.
"""
from __future__ import annotations

from contextlib import suppress

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsWkbTypes,
)
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from ..core.mpyy_road import YolProfili, platform_uret, yol_ekle
from ..core.nip_workspace import find_mpyy_layer
from .mpyy_road_panel import YolProfilPaneli

GEREKLI = ("Yolorta", "DigerYolNesneleri", "AdaKenari")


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


class MpyyYolCizimAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface, profil: YolProfili):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.profil = profil
        self.noktalar: list[QgsPointXY] = []
        self.katmanlar = {}
        self.rb_aks = None
        self.rb_onizleme = None
        self._imlec = None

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
        self._durum()

    def deactivate(self):
        self._temizle()
        for rb in (self.rb_aks, self.rb_onizleme):
            if rb is not None:
                self.canvas.scene().removeItem(rb)
        self.rb_aks = self.rb_onizleme = None
        super().deactivate()

    # -- olaylar -------------------------------------------------------
    def _nokta(self, event) -> QgsPointXY:
        match = self.canvas.snappingUtils().snapToMap(event.pos())
        return QgsPointXY(match.point()) if match.isValid() else self.toMapCoordinates(event.pos())

    def canvasPressEvent(self, event):
        if self.rb_aks is None:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.noktalar.append(self._nokta(event))
            self._ciz()
            self._durum()
        elif event.button() == Qt.MouseButton.RightButton:
            self._bitir()

    def canvasMoveEvent(self, event):
        if self.noktalar and self.rb_aks is not None:
            self._imlec = self._nokta(event)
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

    def _ciz(self, imlec: QgsPointXY | None = None):
        noktalar = self.noktalar + ([imlec] if imlec is not None else [])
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
        self.mesaj.emit(
            f"🛣 Yol çiz — {p.toplam_genislik:.2f} m | {len(self.noktalar)} nokta | "
            "Sol tık: nokta, Backspace: geri al, Sağ tık/Enter: bitir, Esc: iptal")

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
        aks = QgsGeometry.fromPolylineXY(self.noktalar)
        try:
            aks.transform(self._donusum())
            sayac = yol_ekle(aks, self.profil, self.katmanlar["Yolorta"],
                             self.katmanlar["DigerYolNesneleri"], self.katmanlar["AdaKenari"])
        except Exception as exc:  # öğrenciye hata çubuğunda gösterilir
            self.iface.messageBar().pushCritical("MPYY Yol", f"Yol üretilemedi: {exc}")
            self._temizle()
            return
        self.iface.messageBar().pushSuccess(
            "MPYY Yol",
            f"Yol eklendi ({self.profil.toplam_genislik:.2f} m): taşıt yolu {sayac['TasitYolu']}, "
            f"refüj {sayac['Refuj']}, kaldırım {sayac['Kaldirim']}, ada kenarı {sayac['AdaKenari']}"
            + (f"; {sayac['kavsak']} kavşak köşesi yuvarlandı" if sayac.get("kavsak") else ""))
        self._temizle()
        self._durum()


def adalari_uret(project=None) -> dict:
    """Projedeki MPYY yol katmanlarının ada kenarlarından imar adalarını üretir.

    Birleşik şemada adalar alan katmanına fonksiyonu boş olarak eklenir. Resmî şemada
    fonksiyon tablosu bilinmediği için adalar projedeki tek "İmar Adaları" ara katmanına
    yazılır; fonksiyon tablolarında ya da ara katmanda zaten olan adalar yeniden
    üretilmez. Ara katmandan adalar adalari_tabloya_tasi ile fonksiyon tablosuna geçer. Plan onama sınırı (PlanSiniri) varsa yol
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
              if f.hasGeometry() and (tur_alani < 0 or f.attribute(tur_alani) == "AdaKenari")]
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
        # fonksiyonu seçip "Seçili adaları tabloya taşı" ile ilgili MPYY tablosuna geçirir.
        hedef = imar_adalari_katmani(project, katmanlar["AdaKenari"].crs())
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

    Adalar buradan "Seçili adaları tabloya taşı" ile fonksiyonun MPYY tablosuna geçer.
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


def adalari_tabloya_tasi(fonksiyon: str, project=None, fidler=None) -> dict:
    """Ara katmandaki adaları plan fonksiyonunun MPYY tablosuna taşır (resmî şema).

    Ada, fonksiyonun türünün tablosuna fonksiyonun tür kodlarıyla (ör. KonutAlanTip)
    yazılır, ara katmandan silinir. ``fidler`` verilmezse ara katmanda seçili adalar.
    Tablo düzenlemede değilse açılıp kaydedilir; düzenlemedeyse adım geri alınabilir kalır.

    Dönüş: {"tasinan", "tablo", "katman"}
    """
    import json

    from qgis.core import QgsVectorLayerUtils, QgsWkbTypes

    project = project or QgsProject.instance()
    satir = next((s for s in ada_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        raise ValueError(f"Adaya verilebilecek bir plan fonksiyonu değil: {fonksiyon}")
    ara = imar_adalari_katmani(project, olustur=False)
    if ara is None:
        raise ValueError("Projede ara 'İmar Adaları' katmanı yok; önce Ada Kenarlarından Adaları Oluştur.")
    fidler = list(fidler) if fidler is not None else list(ara.selectedFeatureIds())
    if not fidler:
        raise ValueError("Ara 'İmar Adaları' katmanında seçili ada yok.")
    tur = satir["mpyy_tur"]
    hedef = find_mpyy_layer(tur, project)
    if hedef is None:
        raise ValueError(f"{tur} tablosu projede yüklü değil.")
    if hedef.crs() != ara.crs():
        raise ValueError(f"{tur} tablosu ile ara katmanın koordinat sistemi farklı.")
    alanlar = hedef.fields()
    kodlar = {alanlar.indexOf(k): v for k, v in json.loads(satir["kosullar"]).items() if alanlar.indexOf(k) >= 0}
    cok = QgsWkbTypes.isMultiType(hedef.wkbType())
    nesneler = []
    for f in ara.getFeatures(QgsFeatureRequest().setFilterFids(fidler)):
        if not f.hasGeometry():
            continue
        g = QgsGeometry(f.geometry())
        parcalar = [g] if cok or not g.isMultipart() else [QgsGeometry(p) for p in g.asGeometryCollection()]
        for parca in parcalar:
            if cok:
                parca.convertToMultiType()
            yeni = QgsVectorLayerUtils.createFeature(hedef, parca, kodlar)
            i = alanlar.indexOf("fid")
            if i >= 0:
                yeni.setAttribute(i, None)  # GeoPackage anahtarı kayıtta atanır
            nesneler.append(yeni)
    if not nesneler:
        raise ValueError("Seçili adaların geometrisi yok.")
    acildi = not hedef.isEditable()
    if acildi and not hedef.startEditing():
        raise ValueError(f"{hedef.name()} düzenlemeye açılamadı.")
    hedef.beginEditCommand(f"Adalar: {fonksiyon}")
    if not all(hedef.addFeature(n) for n in nesneler):
        hedef.destroyEditCommand()
        if acildi:
            hedef.rollBack()
        raise ValueError(f"{hedef.name()} tablosuna yazılamadı.")
    hedef.endEditCommand()
    if acildi and not hedef.commitChanges():
        hata = "; ".join(hedef.commitErrors())
        hedef.rollBack()
        raise ValueError(f"{hedef.name()} kaydedilemedi: {hata}")
    ara.dataProvider().deleteFeatures(fidler)
    ara.removeSelection()
    ara.triggerRepaint()
    hedef.triggerRepaint()
    return {"tasinan": len(fidler), "tablo": tur, "katman": hedef}

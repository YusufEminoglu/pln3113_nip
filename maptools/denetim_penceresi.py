# -*- coding: utf-8 -*-
"""Denetim penceresi: e-Plan ön denetiminin (ve plan denetiminin) bulguları tıklanabilir bir listede.

Tablo: seviye (renkli simge ve ad), tür, katman, açıklama. Satır seçilince bulgunun nesneleri katmanında
seçilir, harita nesneye yaklaşır ve nesne yanıp söner (tuval KRS'si katmanınkinden farklıysa dönüştürülür).
Seviye süzgeci, "Yeniden denetle" (geri çağrı) ve "Panoya kopyala" (görünen satırlar) vardır. Lejant uyumu
bulgusu varsa "Resmî lejantı uygula" görünür: bulgulardaki katmanlara resmî MPYY stilini kurar ve yeniden denetler.

``iface`` QGIS arayüzü ya da yalnız ``mapCanvas()`` veren bir nesne olabilir; doğrudan QgsMapCanvas da
verilebilir (test).
"""
from __future__ import annotations

from qgis.core import (
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core.plan_denetimi import HATA, NOT, SEVIYE_SIRASI, UYARI

SEVIYE_ADI = {HATA: "Hata", UYARI: "Uyarı", NOT: "Not"}
SEVIYE_TONU = {HATA: "bad", UYARI: "warn", NOT: "info"}  # ui_theme tonları
SUZGECLER = (("Hepsi", None), ("Hatalar", HATA), ("Uyarılar", UYARI), ("Notlar", NOT))
SATIR_ROLU = Qt.ItemDataRole.UserRole
EN_AZ_KAPSAM = 40.0  # m: nokta ya da çok küçük nesnede yaklaşılan en küçük kapsam


def _renkler() -> dict:
    from ..ui_theme import hex_colors
    return hex_colors()


def seviye_simgesi(renk: str, boyut: int = 12) -> QIcon:
    pm = QPixmap(boyut, boyut)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(renk))
    p.drawEllipse(1, 1, boyut - 2, boyut - 2)
    p.end()
    return QIcon(pm)


def _tuval(iface):
    if iface is None:
        return None
    if hasattr(iface, "mapCanvas"):
        return iface.mapCanvas()
    return iface if hasattr(iface, "setExtent") else None


def bulgu_katmani(b: dict, project=None):
    """Bulgunun projedeki katmanı: kimliğiyle, yoksa veri kaynağıyla (dosyadan okunan denetim), yoksa adıyla."""
    project = project or QgsProject.instance()
    if b.get("katman_id"):
        lyr = project.mapLayer(b["katman_id"])
        if isinstance(lyr, QgsVectorLayer):
            return lyr
    katmanlar = [k for k in project.mapLayers().values() if isinstance(k, QgsVectorLayer)]
    kaynak = b.get("kaynak")
    if kaynak:
        def anahtar(s):
            parca = s.split("|")
            return (parca[0].replace("\\", "/").lower(), next((p.lower() for p in parca[1:] if p.startswith("layername=")), ""))
        hedef = anahtar(kaynak)
        lyr = next((k for k in katmanlar if anahtar(k.source()) == hedef), None)
        if lyr is not None:
            return lyr
    if b.get("katman"):
        return next((k for k in katmanlar if k.name() == b["katman"]), None)
    return None


def bulguyu_goster(b: dict, tuval, project=None, onceki=None):
    """Bulgunun nesnelerini katmanında seçer, tuvali yaklaştırır. Dönüş: seçim yapılan katman ya da None.
    ``onceki``: önceki satırda seçim yapılan katman (seçimi temizlenir)."""
    project = project or QgsProject.instance()
    lyr = bulgu_katmani(b, project)
    if onceki is not None and onceki is not lyr:
        try:
            onceki.removeSelection()
        except RuntimeError:  # katman silinmiş
            pass
    fidler = list(b.get("fidler") or ([b["fid"]] if b.get("fid") is not None else []))
    if lyr is not None and fidler:
        lyr.selectByIds(fidler)
    elif lyr is not None:
        lyr.removeSelection()
    geom, krs = b.get("geometri"), b.get("krs")
    if (geom is None or geom.isEmpty()) and lyr is not None and fidler:
        from qgis.core import QgsFeatureRequest
        geomlar = [f.geometry() for f in lyr.getFeatures(QgsFeatureRequest().setFilterFids(fidler).setNoAttributes())
                   if f.hasGeometry()]
        geom = QgsGeometry.collectGeometry(geomlar) if geomlar else None
        krs = lyr.crs()
    if tuval is None or geom is None or geom.isEmpty():
        return lyr if fidler else None
    if krs is None or not krs.isValid():
        krs = lyr.crs() if lyr is not None else tuval.mapSettings().destinationCrs()
    kutu = QgsRectangle(geom.boundingBox())
    pay = max(kutu.width(), kutu.height(), EN_AZ_KAPSAM) * 0.5
    if krs.isGeographic():
        pay = max(kutu.width(), kutu.height(), 0.0005) * 0.5
    kutu = kutu.buffered(pay)
    hedef = tuval.mapSettings().destinationCrs()
    g = QgsGeometry(geom)
    if hedef.isValid() and hedef != krs:
        don = QgsCoordinateTransform(krs, hedef, project)
        kutu = don.transformBoundingBox(kutu)
        g.transform(don)
    tuval.setExtent(kutu)
    tuval.refresh()
    yanip = getattr(tuval, "flashGeometries", None)
    if yanip is not None:
        import contextlib
        with contextlib.suppress(Exception):  # görsel ek; başarısızlığı önemsiz
            yanip([g], hedef)
    return lyr if fidler else None


class DenetimPenceresi(QDialog):
    """Bulgu listesi (kalıcı olmayan pencere). ``yeniden``: argümansız, yeni sonuç sözlüğü döndüren geri çağrı;
    verilmezse e-Plan ön denetimi (projedeki katmanlar) yeniden çalıştırılır."""

    def __init__(self, sonuc: dict, iface, parent=None, yeniden=None, baslik: str = "Plan denetimi"):
        super().__init__(parent)
        from ..ui_theme import chip_css, studio_stylesheet, text_css
        self.iface = iface
        self.tuval = _tuval(iface)
        self.yeniden = yeniden
        self.sonuc = {}
        self._secili_katman = None
        self.setObjectName("nipRoot")
        self.setStyleSheet(studio_stylesheet())
        self.setWindowTitle(baslik)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        self.durum = QLabel("")
        self.durum.setWordWrap(True)
        self.durum.setStyleSheet(text_css(bold=True))
        lay.addWidget(self.durum)

        ust = QHBoxLayout()
        self.cipler = {}
        for sev in (HATA, UYARI, NOT):
            cip = QLabel("")
            cip.setStyleSheet(chip_css(SEVIYE_TONU[sev]))
            cip.setToolTip(f"Son denetimde bulunan {SEVIYE_ADI[sev].lower()} sayısı")
            self.cipler[sev] = cip
            ust.addWidget(cip)
        ust.addStretch(1)
        ust.addWidget(QLabel("Göster:"))
        self.suzgec = QComboBox()
        for ad, _sev in SUZGECLER:
            self.suzgec.addItem(ad)
        self.suzgec.setToolTip("Bütün bulguları ya da yalnız bir seviyeyi göster.")
        self.suzgec.currentIndexChanged.connect(self._doldur)
        ust.addWidget(self.suzgec)
        lay.addLayout(ust)

        ipucu = QLabel("Bir satırı seçin: nesne katmanında seçilir ve harita ona yaklaşır.")
        ipucu.setWordWrap(True)
        ipucu.setStyleSheet(text_css("subtle", "8.5pt"))
        lay.addWidget(ipucu)

        self.tablo = QTableWidget(0, 4)
        self.tablo.setHorizontalHeaderLabels(["Seviye", "Tür", "Katman", "Açıklama"])
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setWordWrap(True)
        self.tablo.verticalHeader().setVisible(False)
        bas = self.tablo.horizontalHeader()
        for i in range(3):
            bas.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        bas.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tablo.itemSelectionChanged.connect(self._secildi)
        lay.addWidget(self.tablo, 1)

        alt = QHBoxLayout()
        self.yeniden_dugmesi = QPushButton("Yeniden denetle")
        self.yeniden_dugmesi.setToolTip("Planı yeniden denetler; düzeltmelerden sonra listeyi yeniler.")
        self.yeniden_dugmesi.clicked.connect(self.yeniden_denetle)
        self.kopyala_dugmesi = QPushButton("Panoya kopyala")
        self.kopyala_dugmesi.setToolTip("Görünen bulguları metin olarak panoya kopyalar.")
        self.kopyala_dugmesi.clicked.connect(self.panoya_kopyala)
        self.lejant_dugmesi = QPushButton("Resmî lejantı uygula")
        self.lejant_dugmesi.setToolTip("Lejant uyumu bulgusu olan katmanlara resmî MPYY gösterimlerini (renk, tarama, "
                                       "sembol) kurar ve planı yeniden denetler. Katmanın kendi stili silinir.")
        self.lejant_dugmesi.clicked.connect(self.resmi_lejanti_uygula)
        kapat = QPushButton("Kapat")
        kapat.clicked.connect(self.close)
        alt.addWidget(self.yeniden_dugmesi)
        alt.addWidget(self.kopyala_dugmesi)
        alt.addWidget(self.lejant_dugmesi)
        alt.addStretch(1)
        alt.addWidget(kapat)
        lay.addLayout(alt)
        self.resize(860, 520)
        self.sonucu_ayarla(sonuc)

    # -- içerik --------------------------------------------------------------
    def sonucu_ayarla(self, sonuc: dict) -> None:
        from ..ui_theme import text_css
        self.sonuc = dict(sonuc or {})
        bulgular = self.sonuc.get("bulgular", [])
        self.bulgular = sorted(bulgular, key=lambda b: SEVIYE_SIRASI.get(b.get("seviye"), 9))
        sayilar = {sev: sum(1 for b in self.bulgular if b.get("seviye") == sev) for sev in (HATA, UYARI, NOT)}
        for sev, cip in self.cipler.items():
            cip.setText(f"{sayilar[sev]} {SEVIYE_ADI[sev].lower()}")
        if "hazir" in self.sonuc:
            if self.sonuc["hazir"]:
                metin, ton = "Plan e-Plan aktarımına hazır.", "ok"
            else:
                metin, ton = f"Plan e-Plan aktarımına hazır değil: {sayilar[HATA]} hata.", "bad"
        else:
            metin, ton = ("Bulgu yok." if not self.bulgular else f"{len(self.bulgular)} bulgu."), "text"
        self.durum.setText(metin)
        self.durum.setStyleSheet(text_css(ton, bold=True))
        self.lejant_dugmesi.setVisible(bool(self.lejant_katmanlari()))
        self._doldur()

    def gorunen(self) -> list:
        sev = SUZGECLER[self.suzgec.currentIndex()][1]
        return [b for b in self.bulgular if sev is None or b.get("seviye") == sev]

    def _doldur(self, *_):
        renk = _renkler()
        self.tablo.blockSignals(True)
        self.tablo.clearContents()
        liste = self.gorunen()
        self.tablo.setRowCount(len(liste))
        for r, b in enumerate(liste):
            sev = b.get("seviye")
            seviye = QTableWidgetItem(seviye_simgesi(renk.get(SEVIYE_TONU.get(sev, "info"), "#555555")),
                                      SEVIYE_ADI.get(sev, str(sev)))
            seviye.setForeground(QBrush(QColor(renk.get(SEVIYE_TONU.get(sev, "info"), "#555555"))))
            seviye.setData(SATIR_ROLU, self.bulgular.index(b))
            yer = b.get("katman") or ""
            if b.get("fid") is not None:
                yer += f" #{b['fid']}" + (f" (+{len(b['fidler']) - 1})" if len(b.get("fidler") or []) > 1 else "")
            hucreler = [seviye, QTableWidgetItem(b.get("tur", "")), QTableWidgetItem(yer),
                        QTableWidgetItem(b.get("aciklama", ""))]
            hucreler[3].setToolTip(b.get("aciklama", ""))
            for c, h in enumerate(hucreler):
                self.tablo.setItem(r, c, h)
        self.tablo.blockSignals(False)
        self.tablo.resizeRowsToContents()

    # -- eylemler ------------------------------------------------------------
    def satir_bulgusu(self, satir: int) -> dict | None:
        h = self.tablo.item(satir, 0)
        if h is None:
            return None
        i = h.data(SATIR_ROLU)
        return self.bulgular[int(i)] if i is not None and 0 <= int(i) < len(self.bulgular) else None

    def satiri_sec(self, satir: int) -> None:
        """Satırı seçer (seçim nesneyi seçip haritayı yaklaştırır)."""
        self.tablo.selectRow(satir)

    def _secildi(self):
        satirlar = {i.row() for i in self.tablo.selectedItems()}
        if not satirlar:
            return
        b = self.satir_bulgusu(min(satirlar))
        if b is None:
            return
        self._secili_katman = bulguyu_goster(b, self.tuval, onceki=self._secili_katman)

    def metin(self) -> str:
        satirlar = []
        for b in self.gorunen():
            yer = (b.get("katman") or "") + (f" #{b['fid']}" if b.get("fid") is not None else "")
            satirlar.append(f"[{SEVIYE_ADI.get(b.get('seviye'), b.get('seviye'))}] {b.get('tur', '')}"
                            + (f" - {yer}" if yer else "") + f": {b.get('aciklama', '')}")
        return self.durum.text() + ("\n\n" + "\n".join(satirlar) if satirlar else "")

    def panoya_kopyala(self) -> str:
        metin = self.metin()
        QApplication.clipboard().setText(metin)
        return metin

    def lejant_katmanlari(self) -> list:
        """Lejant uyumu bulgusu olan (projede bulunan) katmanlar."""
        from ..core.lejant_denetimi import TUR
        out = {}
        for b in self.bulgular:
            if b.get("tur") == TUR:
                lyr = bulgu_katmani(b)
                if lyr is not None:
                    out[lyr.id()] = lyr
        return list(out.values())

    def resmi_lejanti_uygula(self) -> int:
        """Lejant bulgusu olan katmanlara resmî stili kurar, sonra yeniden denetler. Dönüş: kurulan katman sayısı."""
        from ..core.lejant_denetimi import resmi_lejanti_uygula
        try:
            sayi = resmi_lejanti_uygula(self.lejant_katmanlari())
        except Exception as exc:  # noqa: BLE001 - stil hatası pencerede gösterilir
            self.durum.setText(f"Resmî lejant uygulanamadı: {exc}")
            return 0
        self.yeniden_denetle()
        return sayi

    def yeniden_denetle(self) -> dict:
        try:
            if self.yeniden is not None:
                sonuc = self.yeniden()
            else:
                from ..core.eplan_denetim import eplan_on_denetim
                sonuc = eplan_on_denetim()
        except Exception as exc:  # noqa: BLE001 - denetim hatası pencerede gösterilir, yuvadan taşmaz
            self.durum.setText(f"Denetlenemedi: {exc}")
            return self.sonuc
        self.sonucu_ayarla(sonuc)
        return self.sonuc


__all__ = ["DenetimPenceresi", "bulguyu_goster", "bulgu_katmani", "seviye_simgesi", "SEVIYE_ADI"]

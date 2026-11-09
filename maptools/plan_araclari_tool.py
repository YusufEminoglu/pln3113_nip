# -*- coding: utf-8 -*-
"""Plan Çiz yardımcı araçları (harita araçları) ve simgeleri.

İki sıra, altışar araç: yol ve kavşak (dönel kavşak, kavşak adası, paralel yol, yolu uzat, enkesit
aktar, yol sil) ile ada ve ölçme (ada böl, ada birleştir, yeşil şerit, mesafe, alan, ada bilgisi).
Ayrıca stil boyacısı. İşlerin kendisi core/plan_araclari.py'dedir; burada tıklama, çizim ve
önizleme vardır. Sol tık: nokta ya da seçim; sağ tık ya da Enter: çizimi bitir (boyacıda yeni
kaynak); Backspace: son noktayı geri al; Esc: aracı kapat.
"""
from __future__ import annotations

from qgis.core import QgsCoordinateTransform, QgsGeometry, QgsPointXY, QgsProject, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPointF, QRectF, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

TUTMA_PIKSEL = 12

# kod: (ad, ipucu, kip, ölçü etiketi ya da None, varsayılan ölçü)
ARACLAR = {
    "donel": ("Dönel kavşak", "Kavşağa tıklayın: o düğümde verilen yarıçapta orta ada çizilir. Ada PASİF YEŞİL ALAN "
              "olur, kavşak bilgisi KavsakTuru niteliğinde durur; yol platformundan oyulur.", "tikla", "Yarıçap", 8.0),
    "kavsak_adasi": ("Kavşak adası", "Yol platformunun içinde ada çizin (yönlendirme adası, üçgen ada): sol tık nokta, "
                     "sağ tık bitir. PASİF YEŞİL ALAN olur, kavşak bilgisi KavsakTuru'nda.", "poligon", None, 0.0),
    "paralel": ("Paralel yol", "Bir yol aksına, sonra yeni yolun gideceği yana tıklayın: verilen mesafede, aynı "
                "enkesitte paralel yol çizilir ve kesiştiği yollarla bağlanır.", "tikla", "Mesafe", 100.0),
    "uzat": ("Yolu uzat", "Bir yolun ucuna yakın tıklayın: yol, doğrultusunda ilk kestiği yola kadar uzar.",
             "tikla", None, 0.0),
    "enkesit": ("Enkesit aktar", "Kaynak yola, sonra enkesitini alacak yollara tıklayın (yol tipi, şerit, refüj, "
                "kaldırım, köşe yarıçapı). Sağ tık: yeni kaynak.", "tikla", None, 0.0),
    "yol_sil": ("Yol sil", "Silinecek yol parçasına tıklayın; platform, kavşaklar ve adalar güncellenir.",
                "tikla", None, 0.0),
    "ada_bol": ("Ada böl", "Adayı baştan sona kesen çizgiyi çizin (sağ tık bitir): parçalar aynı niteliklerle "
                "ayrı ada olur.", "cizgi", None, 0.0),
    "ada_birlestir": ("Ada birleştir", "Birleşecek komşu adalara tıklayın, sağ tıkla birleştirin. İlk tıklanan "
                      "adanın nitelikleri kalır.", "tikla", None, 0.0),
    "yesil_serit": ("Yeşil şerit", "Adaya tıklayın: kenarı boyunca verilen genişlikte PASİF YEŞİL ALAN şeridi "
                    "ayrılır, ada içe küçülür.", "tikla", "Şerit", 5.0),
    "mesafe": ("Mesafe ölç", "Noktalara tıklayın; uzunluk durum çubuğunda. Sağ tık: bitir.", "cizgi", None, 0.0),
    "alan": ("Alan ölç", "Köşelere tıklayın; alan ve çevre durum çubuğunda. Sağ tık: bitir.", "poligon", None, 0.0),
    "bilgi": ("Ada bilgisi", "Adaya tıklayın: fonksiyon, alan, çevre ve plan nitelikleri.", "tikla", None, 0.0),
    "statu": ("Statü", "Statünün sınırını çizin (sol tık nokta, sağ tık bitir). Haritada ada seçiliyse düğme "
              "statüyü doğrudan seçili adalardan kurar. Statü arazi kullanımı değildir: DOP'a, Ek-2'ye girmez.",
              "poligon", None, 0.0),
    "boyaci": ("Stil boyacısı", "Önce kullanımını almak istediğiniz adaya, sonra boyanacak adalara tıklayın; "
               "istediğiniz kadar. Fonksiyon, tür kodları ve plan nitelikleri (emsal, yükseklik, yoğunluk) aktarılır, "
               "adanın adı aktarılmaz. Sağ tık: yeni kaynak.", "tikla", None, 0.0),
}
# Hızlı fonksiyon paleti: gruplar ve (kısa ad, Ek-1e fonksiyonu). Simge e-Plan sembolünden çizilir.
_GK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) "
_MK = "MEVCUT KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) "
PALET_GRUPLARI = (
    ("Gelişme konut", (
        ("Seyrek (< 50 kişi/ha)", _GK + "SEYREK (50 KİŞİ/HA ALTINDA)"),
        ("Düşük (51-120)", _GK + "DÜŞÜK (51-120 KİŞİ/HA)"),
        ("Orta (121-250)", _GK + "ORTA (121-250 KİŞİ/HA)"),
        ("Yüksek (251-400)", _GK + "YÜKSEK (251-400 KİŞİ/HA)"),
        ("Çok yüksek (> 401)", _GK + "ÇOK YÜKSEK (401 KİŞİ/HA ÜSTÜNDE)"),
    )),
    ("Yerleşik (mevcut) konut", (
        ("Seyrek (< 50 kişi/ha)", _MK + "SEYREK (50 KİŞİ/HA ALTINDA )"),
        ("Düşük (51-150)", _MK + "DÜŞÜK (51-150 KİŞİ/HA)"),
        ("Orta (151-300)", _MK + "ORTA (151-300 KİŞİ/HA)"),
        ("Yüksek (301-600)", _MK + "YÜKSEK (301-600 KİŞİ/HA)"),
        ("Çok yüksek (> 601)", _MK + "ÇOK YÜKSEK (601 KİŞİ/HA ÜSTÜNDE)"),
    )),
    ("Ek-2 donatı (NİP)", (
        ("Eğitim", "EĞİTİM ALANI"),
        ("Sağlık", "SAĞLIK ALANI"),
        ("Sosyal tesis", "SOSYAL TESİS ALANI"),
        ("Kültürel tesis", "KÜLTÜREL TESİS ALANI"),
        ("İbadet", "İBADET ALANI"),
        ("Park ve yeşil alan", "PARK VE YEŞİL ALAN"),
        ("Semt spor (Ek-2 yeşil)", "SEMT SPOR ALANI"),
        ("Teknik altyapı", "TEKNİK ALTYAPI ALANI"),
    )),
    ("Çalışma", (
        ("Ticaret", "TİCARET ALANI"),
        ("Ticaret-konut", "TİCARET-KONUT ALANI"),
        ("Belediye hizmet", "BELEDİYE HİZMET ALANI"),
    )),
)
PALET = tuple(o for _g, ogeler in PALET_GRUPLARI for o in ogeler)


def palet_sembolu(fonksiyon: str):
    """Fonksiyonun birleşik stildeki e-Plan sembolünün kopyası (aynı adlı kural); yoksa None."""
    from ..core.nip_birlesik import tam_renderer
    from ..core.plan_araclari import fonksiyon_satiri
    renderer = tam_renderer("alan")  # kural ağacı renderer'a aittir: referans tutulur
    kok = renderer.rootRule()
    for kural in kok.descendants():
        if kural.label() == fonksiyon and kural.symbol() is not None:
            return kural.symbol().clone()
    # Adı kurallarda geçmeyen fonksiyon (ör. TEKNİK ALTYAPI ALANI): türünün ilk sembolü.
    satir = fonksiyon_satiri(fonksiyon)
    if satir is not None:
        for ust in kok.children():
            if f"'{satir['mpyy_tur']}'" in ust.filterExpression():
                for kural in [ust] + list(ust.descendants()):
                    if kural.symbol() is not None:
                        return kural.symbol().clone()
    return None


def palet_simgesi(fonksiyon: str, boyut: int = 32) -> QIcon:
    """Düğme simgesi: fonksiyonun e-Plan sembolünün önizlemesi (taramalı dolgular da), çerçeveli."""
    from qgis.core import QgsRenderContext, QgsSymbolLayerUtils
    from qgis.PyQt.QtCore import QSize
    pm = QPixmap(boyut, boyut)
    pm.fill(Qt.GlobalColor.transparent)
    sembol = palet_sembolu(fonksiyon)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if sembol is not None:
        onizleme = QgsSymbolLayerUtils.symbolPreviewPixmap(sembol, QSize(boyut - 6, boyut - 6), 0,
                                                          QgsRenderContext())
        p.drawPixmap(3, 3, onizleme)
    else:
        p.setBrush(QColor("#9ca3af"))
    p.setPen(QPen(QColor("#374151"), 1.5))
    if sembol is not None:
        p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(3, 3, boyut - 6, boyut - 6), 4, 4)
    p.end()
    return QIcon(pm)


def simge_ortalama_rengi(simge: QIcon, boyut: int = 32) -> str:
    """Simgenin iç bölgesinin ortalama rengi (sınama ve ayırt etme için)."""
    img = simge.pixmap(boyut, boyut).toImage()
    r = g = b = n = 0
    for x in range(8, boyut - 8):
        for y in range(8, boyut - 8):
            c = img.pixelColor(x, y)
            if c.alpha() > 0:
                r, g, b, n = r + c.red(), g + c.green(), b + c.blue(), n + 1
    return QColor(r // max(n, 1), g // max(n, 1), b // max(n, 1)).name()


SIRA_1 = ("donel", "kavsak_adasi", "paralel", "uzat", "enkesit", "yol_sil")
SIRA_2 = ("ada_bol", "ada_birlestir", "yesil_serit", "mesafe", "alan", "bilgi")


class PlanAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface, kod: str, olcu=lambda: 0.0, palet: str | None = None, statu: str | None = None):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.kod = kod
        self.ad, self.ipucu, self.kip, _e, _v = ARACLAR[kod]
        self.olcu = olcu
        self.noktalar = []
        self.secim = []  # (katman, nesne) ya da yol nesnesi
        self.kaynak = None
        self.palet = palet  # hızlı palet: kaynak adası yerine bu fonksiyon boyanır
        self.statu = statu  # çizilecek statü (Ek-1e adı)
        if statu:
            self.ad = statu
        if palet:
            self.ad = f"Palet: {palet}"
            self.ipucu = "Boyanacak adalara tıklayın. Esc: kapat."
        self.rb = None
        self.rb_secim = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    # -- yaşam döngüsü ---------------------------------------------------
    def activate(self):
        super().activate()
        tur = QgsWkbTypes.GeometryType.PolygonGeometry if self.kip == "poligon" else QgsWkbTypes.GeometryType.LineGeometry
        self.rb = QgsRubberBand(self.canvas, tur)
        self.rb.setColor(QColor(37, 99, 235))
        self.rb.setFillColor(QColor(37, 99, 235, 40))
        self.rb.setWidth(2)
        self.rb_secim = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PolygonGeometry)
        self.rb_secim.setColor(QColor(217, 119, 6))
        self.rb_secim.setFillColor(QColor(217, 119, 6, 50))
        self.rb_secim.setWidth(2)
        self.mesaj.emit(f"{self.ad}: {self.ipucu}")

    def deactivate(self):
        for rb in (self.rb, self.rb_secim):
            if rb is not None:
                self.canvas.scene().removeItem(rb)
        self.rb = self.rb_secim = None
        self.noktalar, self.secim, self.kaynak = [], [], None
        super().deactivate()

    # -- yardımcılar -----------------------------------------------------
    def _yollar(self):
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            raise ValueError("Projede bulunamayan katman: " + ", ".join(eksik))
        return katmanlar

    def _plan_krs(self):
        try:
            return self._yollar()["Yolorta"].crs()
        except ValueError:
            return self.canvas.mapSettings().destinationCrs()

    def _plana(self, p: QgsPointXY) -> QgsPointXY:
        tuval, plan = self.canvas.mapSettings().destinationCrs(), self._plan_krs()
        if tuval == plan:
            return QgsPointXY(p)
        return QgsCoordinateTransform(tuval, plan, QgsProject.instance()).transform(p)

    def _tuvale(self, g: QgsGeometry) -> QgsGeometry:
        tuval, plan = self.canvas.mapSettings().destinationCrs(), self._plan_krs()
        g = QgsGeometry(g)
        if tuval != plan:
            g.transform(QgsCoordinateTransform(plan, tuval, QgsProject.instance()))
        return g

    def _tol(self) -> float:
        return TUTMA_PIKSEL * self.canvas.mapUnitsPerPixel()

    def _uyar(self, metin):
        self.iface.messageBar().pushWarning(self.ad, metin)

    def _bildir(self, metin):
        self.iface.messageBar().pushSuccess(self.ad, metin)

    def _vurgula(self, geomlar):
        if self.rb_secim is None:
            return
        self.rb_secim.reset(QgsWkbTypes.GeometryType.PolygonGeometry)
        for g in geomlar:
            self.rb_secim.addGeometry(self._tuvale(g.buffer(0.5, 4) if g.type() != QgsWkbTypes.GeometryType.PolygonGeometry
                                                   else g), None)

    def _ag_guncelle(self, eski: dict):
        """Aks değişikliğinden sonra yalnız değişen çevre kurulur (canlı izleyiciden bağımsız)."""
        from .yol_agi_izleyici import yol_agini_guncelle
        return yol_agini_guncelle(eski=eski)

    @staticmethod
    def _eski(f):
        from ..core.mpyy_road import profil_alanlardan, yari_genislik
        try:
            yari = yari_genislik(profil_alanlardan(f))
        except ValueError:
            yari = 0.0
        return {f.id(): (QgsGeometry(f.geometry()), yari)}

    # -- olaylar -----------------------------------------------------------
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.canvas.unsetMapTool(self)
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._bitir()
        elif e.key() == Qt.Key.Key_Backspace and self.noktalar:
            self.noktalar.pop()
            self._ciz()

    def canvasMoveEvent(self, e):
        if self.kip in ("cizgi", "poligon") and self.noktalar:
            self._ciz(QgsPointXY(e.mapPoint()))

    def canvasReleaseEvent(self, e):
        p = QgsPointXY(e.mapPoint())
        if e.button() == Qt.MouseButton.RightButton:
            self._bitir()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.kip in ("cizgi", "poligon"):
            self.noktalar.append(p)
            self._ciz()
            return
        try:
            self._tikla(self._plana(p))
        except ValueError as exc:
            self._uyar(str(exc))

    def _ciz(self, imlec=None):
        if self.rb is None:
            return
        tur = QgsWkbTypes.GeometryType.PolygonGeometry if self.kip == "poligon" else QgsWkbTypes.GeometryType.LineGeometry
        self.rb.reset(tur)
        for n in self.noktalar + ([imlec] if imlec is not None else []):
            self.rb.addPoint(n, False)
        self.rb.show()
        self.rb.updatePosition()
        self.rb.update()
        pts = [self._plana(n) for n in self.noktalar + ([imlec] if imlec is not None else [])]
        if self.kod == "mesafe" and len(pts) >= 2:
            self.mesaj.emit(f"Mesafe: {QgsGeometry.fromPolylineXY(pts).length():,.2f} m".replace(",", " "))
        elif self.kod == "alan" and len(pts) >= 3:
            g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
            self.mesaj.emit(f"Alan: {g.area():,.1f} m² ({g.area() / 10000:.4f} ha), çevre {g.length():,.1f} m"
                            .replace(",", " "))

    def _bitir(self):
        from ..core import plan_araclari as pa
        if self.kip in ("cizgi", "poligon"):
            pts = [self._plana(n) for n in self.noktalar]
            self.noktalar = []
            self._ciz()
            try:
                self._cizim_bitti(pts)
            except ValueError as exc:
                self._uyar(str(exc))
            return
        if self.kod == "ada_birlestir" and self.secim:
            katman = self.secim[0][0]
            try:
                pa.ada_birlestir(katman, [f.id() for _k, f in self.secim])
                self._bildir(f"{len(self.secim)} ada birleştirildi.")
            except ValueError as exc:
                self._uyar(str(exc))
            self.secim = []
            self._vurgula([])
        elif self.kod in ("boyaci", "enkesit", "paralel"):
            self.kaynak, self.secim = None, []
            self._vurgula([])
            self.mesaj.emit(f"{self.ad}: yeni kaynak seçin.")

    # -- araçlar -----------------------------------------------------------
    def _cizim_bitti(self, pts):
        from ..core import plan_araclari as pa
        if self.kod == "statu":
            if len(pts) < 3:
                raise ValueError("Statü sınırı için en az üç nokta.")
            s = pa.statu_ekle(self.statu, QgsGeometry.fromPolygonXY([pts + [pts[0]]]))
            self._bildir(f"{self.statu} çizildi ({s['alan_m2'] / 10000:.2f} ha). Statü arazi kullanımı değildir.")
            return
        if self.kod == "kavsak_adasi":
            if len(pts) < 3:
                raise ValueError("Kavşak adası için en az üç nokta.")
            s = pa.kavsak_adasi_ekle(QgsGeometry.fromPolygonXY([pts + [pts[0]]]), pa.KAVSAK_ADASI)
            self._bildir(f"Kavşak adası eklendi ({s['alan_m2']} m², PASİF YEŞİL ALAN); platformdan {s['oyulan_m2']} m² oyuldu.")
        elif self.kod == "ada_bol":
            if len(pts) < 2:
                raise ValueError("Kesme çizgisi için en az iki nokta.")
            cizgi = QgsGeometry.fromPolylineXY(pts)
            katman, f = pa.ada_bul(QgsPointXY(cizgi.interpolate(cizgi.length() / 2).asPoint()), crs=self._plan_krs())
            if f is None:
                raise ValueError("Çizginin ortası bir adanın içinde olmalı.")
            n = pa.ada_bol(katman, f.id(), cizgi)
            self._bildir(f"Ada {n} parçaya bölündü; parçalar aynı niteliklerle ayrı satır.")
        elif self.kod == "mesafe" and len(pts) >= 2:
            self._bildir(f"Mesafe {QgsGeometry.fromPolylineXY(pts).length():,.2f} m".replace(",", " "))
        elif self.kod == "alan" and len(pts) >= 3:
            g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
            self._bildir(f"Alan {g.area():,.1f} m² ({g.area() / 10000:.4f} ha), çevre {g.length():,.1f} m".replace(",", " "))

    def _tikla(self, p: QgsPointXY):
        from ..core import plan_araclari as pa
        if self.kod == "donel":
            yollar = self._yollar()
            daire, _m = pa.donel_kavsak_adasi(yollar["Yolorta"], p, self.olcu(), max(30.0, self._tol()))
            s = pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
            self._bildir(f"Dönel kavşak orta adası eklendi (R = {self.olcu():g} m, PASİF YEŞİL ALAN).")
            return s
        if self.kod in ("uzat", "yol_sil", "enkesit", "paralel"):
            return self._yol_tikla(p)
        if self.kod == "boyaci":
            return self._boya(p)
        katman, f = pa.ada_bul(p, crs=self._plan_krs())
        if f is None:
            raise ValueError("Tıklanan yerde ada yok.")
        if self.kod == "bilgi":
            self.iface.messageBar().pushInfo("Ada bilgisi", pa.ada_bilgisi(katman, f))
            self._vurgula([f.geometry()])
        elif self.kod == "yesil_serit":
            s = pa.yesil_serit(katman, f.id(), self.olcu())
            self._bildir(f"{self.olcu():g} m yeşil şerit: {s['serit_m2']} m² PASİF YEŞİL ALAN, ada {s['ada_m2']} m².")
        elif self.kod == "ada_birlestir":
            if self.secim and katman is not self.secim[0][0]:
                raise ValueError("Birleşecek adalar aynı katmanda olmalı (resmî şemada önce aynı fonksiyonu verin).")
            if all(g.id() != f.id() for _k, g in self.secim):
                self.secim.append((katman, f))
            self._vurgula([g.geometry() for _k, g in self.secim])
            self.mesaj.emit(f"Ada birleştir: {len(self.secim)} ada seçili; sağ tık ya da Enter ile birleştirin.")

    def _yol_tikla(self, p):
        from ..core import plan_araclari as pa
        from ..core.mpyy_road import _alt, profil_alanlardan
        from .yol_agi_izleyici import izleme_disi
        yolorta = self._yollar()["Yolorta"]
        f, _d = pa.en_yakin_aks(yolorta, p, max(self._tol(), 2.0))
        if self.kod == "paralel" and self.kaynak is not None:
            yeni = pa.paralel_aks(self.kaynak.geometry(), p, self.olcu())
            pa.yol_ekle_parcala(yeni, profil_alanlardan(self.kaynak))
            self._bildir(f"Paralel yol çizildi ({self.olcu():g} m).")
            self.kaynak = None
            self._vurgula([])
            return
        if f is None:
            raise ValueError("Yakında yol aksı yok.")
        if self.kod == "paralel":
            self.kaynak = f
            self._vurgula([f.geometry()])
            self.mesaj.emit("Paralel yol: yeni yolun gideceği yana tıklayın.")
        elif self.kod == "enkesit":
            if self.kaynak is None:
                self.kaynak = pa.enkesit_al(_alt(yolorta), _alt(yolorta).getFeature(f.id()))
                self._vurgula([f.geometry()])
                self.mesaj.emit("Enkesit aktar: enkesitini alacak yollara tıklayın; sağ tık yeni kaynak.")
                return
            eski = self._eski(_alt(yolorta).getFeature(f.id()))
            with izleme_disi():
                pa.enkesit_uygula(yolorta, f.id(), self.kaynak)
            self._ag_guncelle(eski)
            self._bildir("Enkesit aktarıldı.")
        elif self.kod == "yol_sil":
            eski = self._eski(_alt(yolorta).getFeature(f.id()))
            with izleme_disi():
                pa.yol_sil(yolorta, f.id())
            self._ag_guncelle(eski)
            self._bildir("Yol silindi; ağ güncellendi.")
        elif self.kod == "uzat":
            akslar = [g.geometry() for g in yolorta.getFeatures() if g.id() != f.id() and g.hasGeometry()]
            yeni, uzama = pa.aks_uzat(f.geometry(), akslar, p)
            eski = self._eski(_alt(yolorta).getFeature(f.id()))
            from ..maptools.mpyy_road_tool import _duzenle
            from ..core.mpyy_road import _single_like
            with izleme_disi():
                _duzenle(_alt(yolorta), "Yolu uzat", lambda: _alt(yolorta).changeGeometry(f.id(), _single_like(
                    _alt(yolorta), yeni)))
            self._ag_guncelle(eski)
            self._bildir(f"Yol {uzama:.2f} m uzatıldı.")

    def _boya(self, p):
        from ..core import plan_araclari as pa
        katman, f = pa.ada_bul(p, crs=self._plan_krs())
        if f is None:
            raise ValueError("Tıklanan yerde ada yok.")
        if self.palet:
            pa.stil_uygula(pa.fonksiyon_stili(self.palet, katman), katman, f.id())
            self._bildir(f"Ada: {self.palet}.")
            return
        if self.kaynak is None:
            self.kaynak = pa.stil_al(katman, f)
            self._vurgula([f.geometry()])
            self.mesaj.emit(f"Stil boyacısı: {self.kaynak['fonksiyon']} — boyanacak adalara tıklayın; sağ tık yeni kaynak.")
            return
        pa.stil_uygula(self.kaynak, katman, f.id())
        self._bildir(f"Ada boyandı: {self.kaynak['fonksiyon']}.")


# ---------------------------------------------------------------------------
# Simgeler
# ---------------------------------------------------------------------------
def arac_simgesi(kod: str, renk: str = "#1f2937") -> QIcon:
    """48 piksellik sade simgeler (tema rengiyle)."""
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.0)
    kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
    kalem.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(kalem)
    yesil = QColor(22, 163, 74)

    def yol(x1, y1, x2, y2, w=10):
        k = QPen(QColor(renk))
        k.setWidthF(w)
        k.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(k)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.setPen(kalem)

    if kod == "donel":
        yol(0, 24, 48, 24)
        yol(24, 0, 24, 48)
        p.setBrush(QColor(renk))
        p.drawEllipse(QRectF(9, 9, 30, 30))
        p.setBrush(yesil)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(16, 16, 16, 16))
    elif kod == "kavsak_adasi":
        yol(0, 24, 48, 24, 16)
        p.setBrush(yesil)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(14, 20), QPointF(34, 20), QPointF(24, 30)]))
    elif kod == "paralel":
        yol(4, 14, 44, 14, 6)
        k = QPen(QColor(renk))
        k.setWidthF(6)
        k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.drawLine(QPointF(4, 36), QPointF(44, 36))
    elif kod == "uzat":
        yol(4, 24, 28, 24, 6)
        yol(42, 4, 42, 44, 6)
        k = QPen(QColor(renk))
        k.setWidthF(3)
        k.setStyle(Qt.PenStyle.DotLine)
        p.setPen(k)
        p.drawLine(QPointF(30, 24), QPointF(40, 24))
    elif kod == "enkesit":
        for y, w in ((14, 8), (34, 8)):
            yol(4, y, 30, y, w)
        p.drawLine(QPointF(36, 12), QPointF(44, 20))
        p.drawLine(QPointF(44, 20), QPointF(36, 28))
        p.drawLine(QPointF(36, 36), QPointF(44, 36))
    elif kod == "yol_sil":
        yol(4, 24, 44, 24, 10)
        k = QPen(QColor(220, 38, 38))
        k.setWidthF(4)
        p.setPen(k)
        p.drawLine(QPointF(14, 10), QPointF(34, 38))
        p.drawLine(QPointF(34, 10), QPointF(14, 38))
    elif kod in ("ada_bol", "ada_birlestir", "yesil_serit", "bilgi", "boyaci"):
        p.drawRoundedRect(QRectF(6, 8, 36, 32), 4, 4)
        if kod == "ada_bol":
            k = QPen(QColor(220, 38, 38))
            k.setWidthF(3)
            k.setStyle(Qt.PenStyle.DashLine)
            p.setPen(k)
            p.drawLine(QPointF(30, 4), QPointF(18, 44))
        elif kod == "ada_birlestir":
            p.drawLine(QPointF(24, 8), QPointF(24, 40))
            k = QPen(QColor(22, 163, 74))
            k.setWidthF(3.5)
            p.setPen(k)
            p.drawLine(QPointF(17, 24), QPointF(31, 24))
            p.drawLine(QPointF(24, 17), QPointF(24, 31))
        elif kod == "yesil_serit":
            k = QPen(yesil)
            k.setWidthF(6)
            p.setPen(k)
            p.drawRoundedRect(QRectF(10, 12, 28, 24), 2, 2)
        elif kod == "bilgi":  # "i" şekille: yazı tipine bağlı değil
            p.setBrush(QColor(renk))
            p.drawEllipse(QRectF(21.5, 13, 5, 5))
            k = QPen(QColor(renk))
            k.setWidthF(4.5)
            p.setPen(k)
            p.drawLine(QPointF(24, 22), QPointF(24, 34))
        else:  # boyacı: fırça
            p.setBrush(QColor(234, 179, 8))
            p.drawRect(QRectF(14, 2, 20, 12))
            p.setBrush(QColor(renk))
            p.drawRect(QRectF(21, 14, 6, 20))
            yol_ = QPainterPath()
            yol_.addRoundedRect(QRectF(18, 34, 12, 10), 2, 2)
            p.drawPath(yol_)
    elif kod == "mesafe":
        p.drawLine(QPointF(4, 30), QPointF(44, 30))
        for x in (4, 14, 24, 34, 44):
            p.drawLine(QPointF(x, 30), QPointF(x, 22 if x in (4, 24, 44) else 26))
    elif kod == "alan":
        p.setBrush(QColor(37, 99, 235, 60))
        p.drawPolygon(QPolygonF([QPointF(6, 38), QPointF(14, 8), QPointF(40, 14), QPointF(42, 40)]))
    p.end()
    return QIcon(pm)


def statu_simgesi(harf: str | None, renk: str = "#1f2937") -> QIcon:
    """Statü düğmesi: kesik çizgili sınır ve plan notlarındaki kısa ad (Y, K, S); harf yoksa bayrak (Statü ata)."""
    from qgis.PyQt.QtGui import QFont
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.0)
    kalem.setStyle(Qt.PenStyle.DashLine)
    p.setPen(kalem)
    p.drawRoundedRect(QRectF(4, 4, 40, 40), 6, 6)
    if harf:
        yazi = QFont("Arial")
        yazi.setPixelSize(24)
        yazi.setBold(True)
        p.setFont(yazi)
        p.setPen(QPen(QColor(renk)))
        p.drawText(QRectF(4, 4, 40, 40), Qt.AlignmentFlag.AlignCenter, harf)
    else:  # bayrak: başka statü ata
        p.setPen(QPen(QColor(renk), 3.0))
        p.drawLine(QPointF(17, 12), QPointF(17, 36))
        p.setBrush(QColor(renk))
        p.drawPolygon(QPolygonF([QPointF(17, 12), QPointF(33, 17), QPointF(17, 23)]))
    p.end()
    return QIcon(pm)

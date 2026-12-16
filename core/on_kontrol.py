# -*- coding: utf-8 -*-
"""Veri ön kontrolü: İrdeleme başlamadan plan verisinin hesabı bozabilecek sorunları tek özette toplar.

Denetlenenler (İrdeleme bağlamında bir kez hesaplanır, bütün sonuçlara uyarı olarak eklenir, Excel'de ayrı satır):
- ada ve yol katmanlarında geçersiz geometri (sayı ve ada no): hesapta bellekte onarılır (makeValid), plan
  dosyasına yazılmaz;
- boş geometri (geometrisi olmayan ya da boş nesne): hesaba girmez;
- plan katmanları (ada, yol, plan sınırı, planlama birimi) arasında KRS uyuşmazlığı ve metrik olmayan KRS;
- alt türü (kademesi) belirtilmemiş eğitim ve ibadet adaları: erişim hangi mesafeyle denetlendiyse o yazılır;
- tanınmayan fonksiyon adları (hiçbir DOP kuralına ve kataloğa uymayan ad; DOP'ta kamu sayılır).

Saf kısım (QGIS'siz): ``OnKontrol`` veri sınıfı, ``satirlar``, ``uyarilar``, ``krs_sorunlari`` ve
``belirsiz_uyarilari``. ``topla`` QGIS katmanlarını tarar (yalnız İrdeleme bağlamından çağrılır).
"""
from __future__ import annotations

from dataclasses import dataclass, field

ONEK = "Veri ön kontrolü: "
BASLIK = "Veri ön kontrolü"
EN_COK_AD = 8   # bir satırda en çok kaç ada no / ad yazılır (gerisi "+N")


def _liste(adlar, n: int = EN_COK_AD) -> str:
    adlar = [str(a) for a in adlar]
    if len(adlar) <= n:
        return ", ".join(adlar)
    return ", ".join(adlar[:n]) + f" (+{len(adlar) - n})"


def _m(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


@dataclass
class OnKontrol:
    gecersiz: dict = field(default_factory=dict)    # katman adı -> [ada no / #fid]
    bos: dict = field(default_factory=dict)         # katman adı -> nesne sayısı
    krs: list = field(default_factory=list)         # krs_sorunlari çıktısı (metinler)
    belirsiz_egitim: list = field(default_factory=list)   # ada etiketleri
    belirsiz_ibadet: list = field(default_factory=list)
    egitim_m: float = 500.0                         # alt türü belirsiz eğitimin denetlendiği mesafe
    ibadet_m: float = 400.0
    taninmayan: list = field(default_factory=list)  # tanınmayan fonksiyon adları (tekil, sıralı)

    @property
    def temiz(self) -> bool:
        return not (self.gecersiz or self.bos or self.krs or self.belirsiz_egitim or self.belirsiz_ibadet
                    or self.taninmayan)

    def uyarilar(self) -> list:
        """Her sonuca eklenecek uyarılar (``ONEK`` ile başlar; aynı metinler tekilleşir)."""
        out = []
        for ad, adalar in self.gecersiz.items():
            out.append(f"{ad}: {len(adalar)} geçersiz geometri ({_liste(adalar)}); hesapta bellekte onarıldı "
                       "(makeValid), plan dosyası değişmedi.")
        for ad, n in self.bos.items():
            out.append(f"{ad}: {n} nesnenin geometrisi yok ya da boş; hesaba girmedi.")
        out += list(self.krs)
        out += belirsiz_uyarilari(self.belirsiz_egitim, self.belirsiz_ibadet, self.egitim_m, self.ibadet_m)
        if self.taninmayan:
            out.append(f"{len(self.taninmayan)} fonksiyon adı tanınmadı ({_liste(self.taninmayan)}): Ek-2 ve erişim "
                       "hesabına girmez, DOP'ta kamu sayılır. Katalog adını (Plan Çiz) kullanın.")
        return [ONEK + u if not u.startswith(ONEK) else u for u in out]

    def satirlar(self) -> list:
        """[(gösterge, değer)]: İrdeleme sayfası ve Excel'deki "Veri ön kontrolü" satırları."""
        gec = sum(len(v) for v in self.gecersiz.values())
        return [
            ("Geçersiz geometri (bellekte onarıldı)", "yok" if not gec else
             "; ".join(f"{a}: {len(v)} ({_liste(v)})" for a, v in self.gecersiz.items())),
            ("Boş geometri", "yok" if not self.bos else "; ".join(f"{a}: {n}" for a, n in self.bos.items())),
            ("KRS (uyuşmazlık, metrik olmayan)", "uygun" if not self.krs else " | ".join(self.krs)),
            ("Alt türü belirsiz eğitim adası", "yok" if not self.belirsiz_egitim else
             f"{len(self.belirsiz_egitim)} ({_liste(self.belirsiz_egitim)}): {_m(self.egitim_m)} m ile denetlendi"),
            ("Alt türü belirsiz ibadet adası", "yok" if not self.belirsiz_ibadet else
             f"{len(self.belirsiz_ibadet)} ({_liste(self.belirsiz_ibadet)}): {_m(self.ibadet_m)} m ile denetlendi"),
            ("Tanınmayan fonksiyon adı", "yok" if not self.taninmayan else
             f"{len(self.taninmayan)} ({_liste(self.taninmayan)})"),
        ]

    def kisa_ozet(self) -> str:
        """İrdeleme sayfasındaki tek satır."""
        if self.temiz:
            return "Veri ön kontrolü: sorun yok."
        parca = []
        gec = sum(len(v) for v in self.gecersiz.values())
        if gec:
            parca.append(f"{gec} geçersiz geometri (onarıldı)")
        if self.bos:
            parca.append(f"{sum(self.bos.values())} boş geometri")
        if self.krs:
            parca.append(f"{len(self.krs)} KRS sorunu")
        if self.belirsiz_egitim:
            parca.append(f"{len(self.belirsiz_egitim)} kademesiz eğitim")
        if self.belirsiz_ibadet:
            parca.append(f"{len(self.belirsiz_ibadet)} kademesiz ibadet")
        if self.taninmayan:
            parca.append(f"{len(self.taninmayan)} tanınmayan ad")
        return "Veri ön kontrolü: " + ", ".join(parca) + "."


def belirsiz_uyarilari(egitim: list, ibadet: list, egitim_m: float = 500.0, ibadet_m: float = 400.0) -> list:
    """Alt türü belirsiz eğitim ve ibadet adaları için erişim uyarıları (hangi mesafenin kullanıldığıyla).
    İrdeleme ön kontrolü ve Plan Çiz donatı erişimi aynı metni üretir (uyarılar tekilleşir)."""
    out = []
    if egitim:
        out.append(f"{ONEK}{len(egitim)} eğitim adasının alt türü (anaokulu, ilkokul, ortaokul, lise) belirtilmemiş "
                   f"({_liste(egitim)}): erişim ilkokul kademesiyle {_m(egitim_m)} m (MPYY md. 12) denetlendi; "
                   "fonksiyon adında kademeyi belirtin.")
    if ibadet:
        out.append(f"{ONEK}{len(ibadet)} ibadet adasının alt türü (küçük, orta, büyük) belirtilmemiş ({_liste(ibadet)}): "
                   f"erişim semt (orta) camisi ölçeğiyle {_m(ibadet_m)} m (MPYY md. 12) denetlendi.")
    return out


def krs_sorunlari(katmanlar: list) -> list:
    """``katmanlar``: [(ad, KRS kimliği, metrik mi)]. Metrik olmayan her katman ve birden çok KRS varsa
    uyuşmazlık için Türkçe metinler."""
    out = []
    for ad, kimlik, metrik in katmanlar:
        if not metrik:
            out.append(f"{ad} KRS'si ({kimlik or 'tanımsız'}) metre birimli değil: alan ve mesafe ölçülemez.")
    kimlikler = {}
    for ad, kimlik, _m_ in katmanlar:
        kimlikler.setdefault(kimlik or "tanımsız", []).append(ad)
    if len(kimlikler) > 1:
        out.append("Plan katmanlarının KRS'leri farklı (" + "; ".join(f"{k}: {', '.join(v)}" for k, v in kimlikler.items())
                   + "): hesap yol katmanının KRS'sine dönüştürür; çizimde kayma olabilir.")
    return out


# ---------------------------------------------------------------------------
# QGIS taraması (İrdeleme bağlamı)
# ---------------------------------------------------------------------------
def gecerli_geometri(g):
    """Geçersiz poligonu bellekte onarır (makeValid; poligon olmayan parçalar atılır); geçerliyse aynısı döner.
    Plan dosyasına yazılmaz: yalnız hesaba giren kopya düzelir."""
    if g is None or g.isEmpty() or g.isGeosValid():
        return g
    from qgis.core import QgsWkbTypes
    tur = QgsWkbTypes.geometryType(g.wkbType())
    onarilan = g.makeValid()
    if onarilan is None or onarilan.isEmpty():
        return g
    if QgsWkbTypes.geometryType(onarilan.wkbType()) != tur:   # karma koleksiyon: yalnız aynı boyuttaki parçalar
        from qgis.core import QgsGeometry
        parcalar = [p for p in onarilan.asGeometryCollection() if QgsWkbTypes.geometryType(p.wkbType()) == tur]
        if not parcalar:
            return g
        onarilan = QgsGeometry.unaryUnion(parcalar)
    return onarilan


def _etiket(f, i_no) -> str:
    from .plan_araclari import _bos
    if i_no >= 0 and not _bos(f.attribute(i_no)):
        return str(f.attribute(i_no)).strip()
    return f"#{f.id()}"


def topla(c) -> OnKontrol:
    """İrdeleme bağlamından (``irdeleme._Baglam``) ön kontrol: katmanlar, yol, donatı adaları ve adlar."""
    from qgis.core import QgsFeatureRequest

    from . import plan_araclari as pa
    from .ek2_kiyas import BELIRSIZ
    from .erisim import _istek, _metrik_mi
    from .kullanim_sinifi import afet_alani_turu, afet_lojistik_mi, dop_taninmadi_mi
    from .mpyy_road import _alt
    c.hazirla()
    ok = OnKontrol()
    krs = []
    taninmayan = set()
    for katman in c.katmanlar:
        alt = _alt(katman)
        krs.append((f"Ada katmanı ({alt.name()})", alt.crs().authid(), _metrik_mi(alt.crs())))
        alanlar = katman.fields()
        i_no = alanlar.indexOf("AdaNo")
        gecersiz, bos = [], 0
        istek = QgsFeatureRequest().setSubsetOfAttributes(
            [i for i in (alanlar.indexOf("AdaNo"), alanlar.indexOf("fonksiyon"), alanlar.indexOf("mpyy_tur"),
                         alanlar.indexOf(pa.KAVSAK_ALANI)) if i >= 0] or [])
        if alanlar.indexOf("fonksiyon") < 0:
            istek = _istek(katman)        # resmî şema: fonksiyon tür kodlarından okunur (Kontrol alanı hariç)
        for f in katman.getFeatures(istek):
            c.kontrol()
            if not pa._ada_mi(katman, f):
                continue
            if not f.hasGeometry() or f.geometry().isEmpty():
                bos += 1
                continue
            if not f.geometry().isGeosValid():
                gecersiz.append(_etiket(f, i_no))
            fonksiyon = pa.ada_fonksiyonu(katman, f)
            if not fonksiyon:
                continue
            i_tur = alanlar.indexOf("mpyy_tur")
            tur = f.attribute(i_tur) if i_tur >= 0 else None
            tur = None if pa._bos(tur) else str(tur)
            if dop_taninmadi_mi(fonksiyon, tur) and afet_alani_turu(fonksiyon, tur) is None \
                    and not afet_lojistik_mi(fonksiyon, tur):
                taninmayan.add(fonksiyon)
        if gecersiz:
            ok.gecersiz[f"Ada katmanı ({alt.name()})"] = gecersiz
        if bos:
            ok.bos[f"Ada katmanı ({alt.name()})"] = bos
    yol = _alt(c.yolorta)
    krs.append((f"Yol katmanı ({yol.name()})", yol.crs().authid(), _metrik_mi(yol.crs())))
    gecersiz, bos = [], 0
    for f in c.yolorta.getFeatures(QgsFeatureRequest().setNoAttributes()):
        if not f.hasGeometry() or f.geometry().isEmpty():
            bos += 1
        elif not f.geometry().isGeosValid():
            gecersiz.append(f"#{f.id()}")
    if gecersiz:
        ok.gecersiz[f"Yol katmanı ({yol.name()})"] = gecersiz
    if bos:
        ok.bos[f"Yol katmanı ({yol.name()})"] = bos
    from .nip_workspace import find_mpyy_layer
    sinir = find_mpyy_layer("PlanSiniri", c.project)
    if sinir is not None and all(sinir is not k for k in c.katmanlar):
        krs.append((f"Plan sınırı ({sinir.name()})", sinir.crs().authid(), _metrik_mi(sinir.crs())))
    from .planlama_birimi import OZELLIK as BIRIM_OZELLIGI
    birim = next((k for k in c.project.mapLayers().values() if k.customProperty(BIRIM_OZELLIGI)), None)
    if birim is not None and hasattr(birim, "crs"):
        krs.append((f"Planlama birimi ({birim.name()})", birim.crs().authid(), _metrik_mi(birim.crs())))
    ok.krs = krs_sorunlari(krs)
    ok.belirsiz_egitim = [t.etiket for t in c.tesisler if t.ek2 == "EGITIM" and t.alt == BELIRSIZ]
    ok.belirsiz_ibadet = [t.etiket for t in c.tesisler if t.ek2 == "IBADET" and t.alt == BELIRSIZ]
    ok.egitim_m, ok.ibadet_m = c.esik("egitim"), c.esik("ibadet")
    ok.taninmayan = sorted(taninmayan)
    return ok


__all__ = ["OnKontrol", "gecerli_geometri", "belirsiz_uyarilari", "krs_sorunlari", "topla", "ONEK", "BASLIK"]

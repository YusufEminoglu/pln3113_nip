# -*- coding: utf-8 -*-
"""Veritabanını onar ve içe aktar: öğrencinin plan GeoPackage'ını güncel eklentinin temiz veritabanına taşımak.

Eski sürümde kurulmuş, elle birleştirilmiş, sürüklenip bozulmuş ya da düzenleme sırasında zarar görmüş plan
dosyası yerinde yamanmaz. Seçilen şemanın (birleşik ya da resmî MPYY 1.1.7) boş veritabanı "Veritabanını
oluştur" ile aynı biçimde kurulur (katalog, formlar, stiller, ölçek kaydı) ve dosyanın verisi onarılarak bu
veritabanına yazılır. Kaynak dosyaya dokunulmaz.

Tarama ``plan_birlestir.tara`` ile tek dosya kipinde yapılır, bütün onarımlar oradadır: boş ve geçersiz
geometri, tek parçalı tabloya gidecek çok parçalı nesne, birebir kopya, aynı yere iki kez çizilmiş aks, ada
kenarından yol ortasına dönmüş sahte aks, türü fonksiyonuyla uyuşmayan nesne, QGIS "Vektör katmanlarını
birleştir" kalıntısı sütunlar (``layer``, ``path``) ve eski sürümde eksik kalan sütunlar. Buna ek olarak:

- türü boşalmış nesnenin fonksiyonu güncel katalogda yoksa tür dosyanın kendi katalogundan yazılır; boş üst
  grup ve alt sınıf katalogdan doldurulur;
- hedef şema dosyanınkinden farklıysa veri dönüştürülür: birleşik -> resmî (her nesne ``mpyy_tur`` tablosuna,
  yalnız o tablonun XSD alanlarıyla; türü belirsiz nesne alınmaz) ya da resmî -> birleşik (her tablo alan,
  çizgi ya da nokta katmanına, tür ve fonksiyonu yazılarak).

``onarilmis_plani_yukle`` eski dosyanın katmanlarını projeden kaldırır ve onarılmış planı boş veritabanı
açıldığında gelen grup, hiyerarşi ve katman adlarıyla yükler; isterse yol ağını akslardan yeniden kurar.
"""
from __future__ import annotations

import json
import os

from qgis.core import QgsProject, QgsVectorLayer

from .plan_birlestir import (
    DUZELTILDI,
    BIRLESIK_SINIF,
    Ayarlar,
    Kayit,
    TaramaSonucu,
    _Bulgular,
    _bos,
    _norm,
    birlesik_plani_yukle,
    birlestir,
    tara,
)
from .plan_denetimi import HATA, NOT, UYARI

RAPOR_KATMANI = "Onarım bulguları"

# Birleştirme penceresinin sözcükleri onarımda öğrenciyi yanıltır.
_SOZCUKLER = (
    ("birleştirmeye alınmadı", "yeni veritabanına alınmadı"),
    ("Birleşik planda", "Onarılmış planda"),
    ("birleşik planda", "onarılmış planda"),
    ("Birleştirmek için", "Onarmak için"),
)


def sema_adi(sema: str | None) -> str:
    from .nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117
    return {SCHEMA_BIRLESIK: "birleşik MPYY", SCHEMA_MPYY_117: "resmî MPYY 1.1.7"}.get(sema, str(sema))


def onarim_cikti_yolu(yol: str) -> str:
    """Kaynağın yanında boş bir ad: Plan.gpkg -> Plan_onarilmis.gpkg (varsa _onarilmis_2 ...)."""
    kok = os.path.splitext(yol)[0] + "_onarilmis"
    aday, n = kok + ".gpkg", 2
    while os.path.exists(aday):
        aday, n = f"{kok}_{n}.gpkg", n + 1
    return aday.replace("\\", "/")


# ---------------------------------------------------------------------------
# Tarama
# ---------------------------------------------------------------------------
def tara_onar(yol: str, hedef_sema: str | None = None, ayar: Ayarlar | None = None, project=None) -> TaramaSonucu:
    """Dosyayı tarar ve bellekte onarır; ``hedef_sema`` verilir ve dosyanınkinden farklıysa veri o şemaya
    dönüştürülür. Kaynak dosyaya yazılmaz."""
    from .nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117
    sonuc = tara([yol], ayar, project=project, onarim=True)
    bulgular = _Bulgular(sonuc.krs)
    kaynak = sonuc.kaynaklar[0] if sonuc.kaynaklar else None
    if sonuc.sema == SCHEMA_BIRLESIK and kaynak is not None and not kaynak.disarida:
        _katalogdan_tamamla(sonuc, kaynak.yol, bulgular)
    if hedef_sema and sonuc.sema and hedef_sema != sonuc.sema:
        if hedef_sema == SCHEMA_MPYY_117 and sonuc.sema == SCHEMA_BIRLESIK:
            _resmiye(sonuc, bulgular)
        elif hedef_sema == SCHEMA_BIRLESIK and sonuc.sema == SCHEMA_MPYY_117:
            _birlesige(sonuc, bulgular)
        else:
            bulgular.ekle(HATA, "Şema", f"{sema_adi(sonuc.sema)} veritabanı {sema_adi(hedef_sema)} şemasına "
                          "dönüştürülemez.", kaynak.ad if kaynak else "")
            sonuc.sema = None
        if sonuc.sema is not None:
            bulgular.ekle(DUZELTILDI, "Şema", f"Dosya {sema_adi(sonuc.sema)} veritabanı; {sema_adi(hedef_sema)} "
                          "şemasına dönüştürülerek aktarılır.", kaynak.ad if kaynak else "")
            sonuc.sema = hedef_sema
    for b in bulgular:
        b["krs"] = sonuc.krs
    sonuc.bulgular.extend(bulgular)
    for b in sonuc.bulgular:
        metin = b.get("aciklama", "")
        for eski, yeni in _SOZCUKLER:
            metin = metin.replace(eski, yeni)
        b["aciklama"] = metin
    from .plan_birlestir import SEVIYE_SIRASI
    sonuc.bulgular.sort(key=lambda b: SEVIYE_SIRASI.get(b["seviye"], 9))
    return sonuc


def _kaynak_katalogu(yol: str) -> dict:
    """Dosyanın kendi fonksiyon kataloğu: "fonksiyon|sınıf" -> satır (eski sürümün adlarıyla)."""
    import sqlite3
    from pathlib import Path
    from .nip_birlesik import KATALOG
    try:
        con = sqlite3.connect(f"{Path(yol).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return {}
    try:
        con.row_factory = sqlite3.Row
        return {r["anahtar"]: dict(r) for r in con.execute(f'SELECT * FROM "{KATALOG}"')}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def _katalogdan_tamamla(sonuc: TaramaSonucu, yol: str, bulgular: _Bulgular) -> None:
    """Türü boş, fonksiyonu güncel katalogda olmayan nesnenin türü dosyanın kataloğundan; boş üst grup ve alt
    sınıf güncel katalogdan."""
    from .nip_birlesik import ALT, FONK, TUR, UST, katalog_satirlari
    guncel = {(s["fonksiyon"], s["geometri"]): s for s in katalog_satirlari()}
    eski = None
    tur_sayisi, grup_sayisi = {}, 0
    for tablo, sinif in BIRLESIK_SINIF.items():
        for r in sonuc.kayitlar.get(tablo, []):
            if not r.alindi:
                continue
            fonk = r.nitelik.get(FONK)
            if _bos(fonk):
                continue
            satir = guncel.get((fonk, sinif))
            if satir is None and _bos(r.nitelik.get(TUR)):
                if eski is None:
                    eski = _kaynak_katalogu(yol)
                satir = eski.get(f"{fonk}|{sinif}")
                if satir is None or _bos(satir.get("mpyy_tur")):
                    continue
                r.nitelik[TUR] = satir["mpyy_tur"]
                for ad, kod in json.loads(satir.get("kosullar") or "{}").items():
                    if ad in r.nitelik and _bos(r.nitelik.get(ad)):
                        r.nitelik[ad] = kod
                tur_sayisi[tablo] = tur_sayisi.get(tablo, 0) + 1
            if satir is None:
                continue
            for ad, kaynak_ad in ((UST, "detay_sinifi"), (ALT, "detay_alt_sinifi")):
                if ad in r.nitelik and _bos(r.nitelik.get(ad)) and not _bos(satir.get(kaynak_ad)):
                    r.nitelik[ad] = satir[kaynak_ad]
                    grup_sayisi += 1
    ad = sonuc.kaynaklar[0].ad
    for tablo, n in tur_sayisi.items():
        bulgular.ekle(DUZELTILDI, "Nesne türü", f"Türü boşalmış {n} nesnenin türü dosyanın kendi fonksiyon "
                      "kataloğundan yazıldı (fonksiyon adı bu sürümün kataloğunda yok; onarılmış planda fonksiyonu "
                      "yeniden seçin).", ad, tablo)
    if grup_sayisi:
        bulgular.ekle(DUZELTILDI, "Üst grup", f"{grup_sayisi} boş üst grup / alt sınıf değeri fonksiyondan "
                      "dolduruldu.", ad)


# ---------------------------------------------------------------------------
# Şema dönüşümü
# ---------------------------------------------------------------------------
def _parcalar(g):
    if g is None or not g.isMultipart():
        return [g]
    from qgis.core import QgsGeometry
    return [QgsGeometry(p) for p in g.asGeometryCollection()]


def _resmiye(sonuc: TaramaSonucu, bulgular: _Bulgular) -> None:
    """Birleşik -> resmî: her nesne ``mpyy_tur`` tablosuna, yalnız o tablonun XSD alanlarıyla."""
    from .nip_birlesik import TUR, tur_kaydi
    from .nip_workspace import YOLORTA_EK_ALANLAR
    yeni, belirsiz, parcalanan = {}, {}, 0
    for tablo, liste in sonuc.kayitlar.items():
        if tablo not in BIRLESIK_SINIF:
            yeni[tablo] = liste
            continue
        for r in liste:
            if not r.alindi:
                continue
            tur = r.nitelik.get(TUR)
            ft = tur_kaydi(str(tur)) if not _bos(tur) else None
            if ft is None:
                belirsiz.setdefault(tablo, []).append(r)
                continue
            adlar = {f["name"].lower(): f["name"] for f in ft["fields"]}
            if ft["name"] == "Yolorta":  # eklentinin kurduğu resmî veritabanında enkesit sütunları da var
                adlar.update({ad.lower(): ad for ad, _tip, _ in YOLORTA_EK_ALANLAR})
            nitelik = {adlar[a.lower()]: v for a, v in r.nitelik.items() if a.lower() in adlar}
            parcalar = [r.geometri] if ft["geometry"].startswith("Multi") else _parcalar(r.geometri)
            parcalanan += len(parcalar) > 1
            for g in parcalar:
                yeni.setdefault(ft["name"], []).append(Kayit(ft["name"], r.kaynak, r.fid, dict(nitelik), g))
    sonuc.kayitlar = yeni
    ad = sonuc.kaynaklar[0].ad
    for tablo, rs in belirsiz.items():
        from qgis.core import QgsGeometry
        bulgular.ekle(UYARI, "Türü belirsiz", f"{len(rs)} nesnenin plan fonksiyonu seçilmemiş ya da türü resmî "
                      "şemada yok; resmî veritabanına alınmadı.", ad, tablo,
                      geometri=QgsGeometry.collectGeometry([r.geometri for r in rs[:200] if r.geometri is not None]),
                      fidler=[r.fid for r in rs])
    if parcalanan:
        bulgular.ekle(DUZELTILDI, "Çok parçalı nesne", f"{parcalanan} çok parçalı nesne tek parçalı resmî tabloya "
                      "parçalarına ayrılarak alındı.", ad)
    bulgular.ekle(NOT, "Şema", "Plan fonksiyonu, üst grup ve alt sınıf resmî şemada yoktur; aktarılmadı. "
                  "Yol enkesiti Yolorta tablosunda korunur.", ad)


def _birlesige(sonuc: TaramaSonucu, bulgular: _Bulgular) -> None:
    """Resmî -> birleşik: her MPYY tablosu alan, çizgi ya da nokta katmanına; tür ve fonksiyon yazılır."""
    from .nip_birlesik import ALT, FONK, SINIFLAR, TUR, UST, birlesik_alanlar, fonksiyon_satiri, sinif_of, tur_kaydi
    yeni, fonksiyonsuz, alinmayan, seritsiz = {}, 0, {}, 0
    adlar = {s: {f["name"].lower(): f["name"] for f in birlesik_alanlar(s)} for s in SINIFLAR}
    for tablo, liste in sonuc.kayitlar.items():
        ft = tur_kaydi(tablo)
        if ft is None:
            yeni[tablo] = liste  # plan araçlarının tabloları (planlama birimi, kavşak ...) olduğu gibi
            continue
        sinif = sinif_of(tablo)
        if sinif is None:
            alinmayan[tablo] = sum(1 for r in liste if r.alindi)
            continue
        hedef = SINIFLAR[sinif]["tablo"]
        for r in liste:
            if not r.alindi:
                continue
            nitelik = {adlar[sinif][a.lower()]: v for a, v in r.nitelik.items() if a.lower() in adlar[sinif]}
            nitelik[TUR] = ft["name"]
            satir = fonksiyon_satiri(ft["name"], nitelik, sinif)
            if satir is not None:
                nitelik.update({FONK: satir["fonksiyon"], UST: satir["detay_sinifi"], ALT: satir["detay_alt_sinifi"]})
            else:
                fonksiyonsuz += 1
            if ft["name"] == "Yolorta" and _bos(nitelik.get("SolSeritSayisi")):
                seritsiz += 1
            yeni.setdefault(hedef, []).append(Kayit(hedef, r.kaynak, r.fid, nitelik, r.geometri))
    sonuc.kayitlar = yeni
    ad = sonuc.kaynaklar[0].ad
    for tablo, n in alinmayan.items():
        if n:
            bulgular.ekle(UYARI, "Şema", f"{n} nesnenin geometri türü birleşik katmanlarda yok; alınmadı.", ad, tablo)
    if fonksiyonsuz:
        bulgular.ekle(UYARI, "Fonksiyon", f"{fonksiyonsuz} nesneye katalogda fonksiyon bulunamadı; türüyle "
                      "aktarıldı, onarılmış planda fonksiyonu seçin.", ad)
    if seritsiz:
        bulgular.ekle(NOT, "Yol ağı", f"{seritsiz} yol aksının enkesiti (şerit, refüj, kaldırım) boş; resmî "
                      "şemanın XSD tablosunda bu alanlar yoktur. Aksların enkesitini denetleyip Yol Ağını Onar'a "
                      "basın.", ad, "nip_cizgi")


# ---------------------------------------------------------------------------
# Yazma ve yükleme
# ---------------------------------------------------------------------------
def onar(sonuc: TaramaSonucu, cikti: str, zorla: bool = False, project=None) -> dict:
    """Taranmış dosyayı ``cikti`` GeoPackage'ına, hedef şemanın temiz veritabanına yazar (plan_birlestir.birlestir)."""
    if not sonuc.birlestirilebilir:
        raise ValueError("Onarılacak plan dosyası yok: önce taramadaki hataları giderin.")
    if sonuc.hata_var and not zorla:
        raise ValueError("Taramada hata var; hatalarla aktarmak için onay verin (zorla).")
    return birlestir(sonuc, cikti, zorla=zorla, project=project)


def dosyanin_katmanlari(yol: str, project=None) -> list:
    project = project or QgsProject.instance()
    return [k for k in project.mapLayers().values()
            if k.providerType() == "ogr" and _norm(k.source().split("|")[0]) == _norm(yol)]


def onarilmis_plani_yukle(kaynak: str, cikti: str, project=None, eskiyi_kaldir: bool = True,
                          onar_yol: bool = True) -> dict:
    """Onarılmış planı projeye yükler. ``eskiyi_kaldir``: kaynak dosyanın katmanları önce projeden kaldırılır
    (tarama kaydedilmemiş düzenlemeleri de okuduğu için onarılmış planda vardır). Dönüş birlesik_plani_yukle
    sonucu, ek olarak "kaldirilan" (katman sayısı)."""
    project = project or QgsProject.instance()
    kaldirilan = 0
    if eskiyi_kaldir:
        from .nip_birlesik import _katmanlari_kaldir
        eski = dosyanin_katmanlari(kaynak, project)
        for k in eski:
            if isinstance(k, QgsVectorLayer) and k.isEditable():
                k.rollBack()
        if eski:
            _katmanlari_kaldir(eski, project)
        kaldirilan = len(eski)
    sonuc = birlesik_plani_yukle(cikti, project=project, onar=onar_yol, rapor_adi=RAPOR_KATMANI)
    sonuc["kaldirilan"] = kaldirilan
    return sonuc


__all__ = ["tara_onar", "onar", "onarilmis_plani_yukle", "onarim_cikti_yolu", "dosyanin_katmanlari", "sema_adi",
           "RAPOR_KATMANI"]

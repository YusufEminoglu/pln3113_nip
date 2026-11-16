# -*- coding: utf-8 -*-
"""Mevcut Durum Kentsel Morfoloji, Saha ve Bina Bazlı Fiili Nüfus/İstihdam Motoru.

PLN3113 - nip_eklenti_01

Ölçüler:
- Alanlar geometriden ölçülür (ada KRS'sinde, verilirse elipsoit üzerinde); öznitelikteki
  alan değerleri eskimiş olabileceği için kullanılmaz.
- TAKS = taban alanı / ada alanı; KAKS = brüt inşaat alanı (taban x kat) / ada alanı;
  ortalama kat = brüt inşaat alanı / taban alanı.
- Net/brüt oranı kullanım hesaplarına uygulanır: konut sayısı, istihdam ve yolculuk net inşaat
  alanından. İstihdam ada başına toplanan alandan bir kez hesaplanır.
- Kullanım sınıfı ``saha_kullanim_sinifi`` ile: konut, karma (ticaret + konut) ya da nüfussuz.
"""
from __future__ import annotations

from qgis.core import (
    QgsCoordinateTransform,
    QgsCsException,
    QgsGeometry,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsProcessingFeedback
)

from .arayuz import katla, sutun_tahmin
from .tire_constants import get_employment_for_function, get_trips_for_function, get_tucbs_info

# ---------------------------------------------------------------------------
# Sütunlar ve iletiler
# ---------------------------------------------------------------------------

#: Ada katmanında kullanım (fonksiyon) sütunu adayları, öncelik sırasıyla. Eşleşme Türkçe harf ve
#: büyük-küçük harf duyarsızdır (arayuz.sutun_tahmin): "KULLANIM", "Fonksiyon" de bulunur.
FONKSIYON_ADAYLARI = ("tucbs_sinifi", "Ort__Detay", "Ort_Detay", "nipfonksiyon", "plan_fonksiyon", "fonksiyon",
                      "fonk", "kullanim", "arazi_kullanim", "arazi_kullanim_tanimi", "tanim")
#: İkinci (açıklama) metni: kullanım sütunundan başkaysa sınıflamada yedek olarak okunur.
TANIM_ADAYLARI = ("arazi_kullanim_tanimi", "tanim", "aciklama", "detay")
#: Bina katmanında kat sayısı ve bağımsız bölüm sayısı sütunu adayları.
KAT_ADAYLARI = ("ZEMINUSTUKATSAYISI", "KAT_ADEDI", "kat_adedi", "kat_sayisi", "katsayisi", "kat_adet", "kat",
                "floors", "levels", "building_levels")
BAGIMSIZ_ADAYLARI = ("BAGIMSIZBOLUMSAYI", "bagimsiz_bolum", "bagimsiz_bolum_sayisi", "bagimsiz", "konut_sayisi",
                     "units")

FONKSIYON_SUTUNU_YOK = "Ada katmanında fonksiyon sütunu bulunamadı (aranan: {aranan}); sütunu seçin."
TANINMAYAN_FONKSIYON = "{n} adanın fonksiyonu tanınmadı; nüfus 0 sayıldı."
NIZAM_BINA_SINIRI = 500
NIZAM_SINIRI_UYARISI = f"Yapı nizamı ilk {NIZAM_BINA_SINIRI} binaya göre hesaplandı."

# ---------------------------------------------------------------------------
# Kullanım sınıfı (Saha/Yapı). Not: B2'nin mpyy_tur'a göre ortak sınıflamasıyla birleştirilebilir.
# ---------------------------------------------------------------------------
KONUT = "konut"        # yaşayan nüfus var, istihdam yok
KARMA = "karma"        # zemin kat ticaret (istihdam), üst katlar konut (nüfus)
NUFUSSUZ = "nufussuz"  # çalışma, donatı, açık alan, tarım ...: nüfus 0, istihdam kullanıma göre

_KONUT_DISI = ("konutdisi", "konutharici")
_KONUT = ("konut", "koyyerlesik", "kirsalyerlesik", "kirsalgelisme", "mesken")
# Tire sözlüğünün (tire_constants.get_tucbs_info) tanımadığı yaygın konut dışı kullanımlar.
_NUFUSSUZ = ("kentselcalisma", "calisma", "merkeziis", "isyeri", "ofis", "buro", "lojistik", "pazar", "terminal",
             "otogar", "universite", "yuksekogretim", "kres", "anaokul", "hastane", "otopark", "meydan", "kavsak",
             "yol", "dere", "akarsu", "golet", "plaj", "kumsal", "koruma", "teknikaltyapi", "aritma", "atiksu",
             "hal", "mezbaha", "itfaiye", "karakol", "emniyet", "adliye", "cezaevi", "fuar", "stadyum")


def _saha_anahtari(metin) -> str:
    if metin is None or (hasattr(metin, "isNull") and not isinstance(metin, str) and metin.isNull()):
        return ""
    return "".join(c for c in katla(metin) if c.isalnum())


def saha_kullanim_sinifi(metin):
    """Bir kullanım metninin Saha/Yapı sınıfı: KONUT, KARMA, NUFUSSUZ ya da tanınmazsa None.

    Sıra: "Konut Dışı Kentsel Çalışma" konut değildir (önce); "Karma" ya da ticaret ile konut
    birlikte ("TicaretKonutAlani", "Konut + Ticaret", "TİCK") karmadır; "konut" geçen ya da köy /
    kırsal yerleşik alan konuttur; bilinen öteki kullanımlar nüfussuzdur.
    """
    k = _saha_anahtari(metin)
    if not k:
        return None
    if any(a in k for a in _KONUT_DISI):
        return NUFUSSUZ
    if "karma" in k or ("ticaret" in k and "konut" in k) or k.startswith("tick"):
        return KARMA
    if any(a in k for a in _KONUT):
        return KONUT
    if any(a in k for a in _NUFUSSUZ) or get_tucbs_info(str(metin)) is not None:
        return NUFUSSUZ
    return None


def ada_sinifi(fonksiyon, tanim=""):
    """Adanın sınıfı: kullanım sütunu önce, açıklama yedek. Kullanım konut, açıklama karma diyorsa
    karma (zemin katı ticaret olan konut adası)."""
    birinci = saha_kullanim_sinifi(fonksiyon)
    ikinci = saha_kullanim_sinifi(tanim) if tanim else None
    if birinci is None:
        return ikinci
    if birinci == KONUT and ikinci == KARMA:
        return KARMA
    return birinci


def _metin(v) -> str:
    if v is None or (hasattr(v, "isNull") and not isinstance(v, str) and v.isNull()):
        return ""
    return str(v).strip()


def _sayi(v):
    """Öznitelik değeri -> float; boş ya da sayı değilse None ("3", 3, "3,0" okunur)."""
    if v is None or (hasattr(v, "isNull") and not isinstance(v, (int, float, str)) and v.isNull()):
        return None
    if isinstance(v, str):
        v = v.strip().replace(",", ".")
        if not v:
            return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def sutun_bul(katman, verilen, adaylar, tur=None, haric=()):
    """Verilen sütun adı (varsa) ya da adaylardan tahmin (arayuz.sutun_tahmin); bulunamazsa None.

    Verilen ad katmanda yoksa ValueError. ``haric``: tahminde atlanacak sütun adları.
    """
    alanlar = katman.fields()
    if verilen:
        if alanlar.indexOf(verilen) < 0:
            raise ValueError(f"{katman.name()} katmanında '{verilen}' sütunu yok.")
        return verilen
    uygun = [f for f in alanlar if f.name() not in haric]
    return sutun_tahmin(uygun, adaylar, tur)


def _ayni_adli(katman, adaylar, haric=()):
    """Adaylardan biriyle aynı adlı sütun (Türkçe harf ve büyük-küçük harf duyarsız); yoksa None.
    Seçicisi olmayan yardımcı sütunlar için: ad parçası eşleşmesi yapılmaz."""
    anahtarlar = [_saha_anahtari(a) for a in adaylar]
    adlar = {_saha_anahtari(f.name()): f.name() for f in katman.fields() if f.name() not in haric}
    return next((adlar[a] for a in anahtarlar if a in adlar), None)


class FieldEstimatorEngine:
    """Saha adaları ile bina katmanını mekânsal bütünleştirerek fiili nüfus ve morfoloji metriklerini hesaplar."""

    @staticmethod
    def estimate_ada_population(
        ada_layer: QgsVectorLayer,
        bina_layer: QgsVectorLayer,
        hanehalki_buyuklugu: float = 2.85,
        ortalama_daire_m2: float = 110.0,
        net_oran: float = 0.85,
        feedback: QgsProcessingFeedback = None,
        distance_area=None,
        transform_context=None,
        fonksiyon_alani: str | None = None,
        kat_alani: str | None = None,
    ) -> tuple[list[dict], dict]:
        """Binaları adalarla mekânsal eşleştirir ve ada bazında fiili değerleri toplar.

        distance_area: ada KRS'sinde elipsoidal ölçüm (verilmezse düzlemsel alan).
        transform_context: bina katmanı farklı KRS'deyse ada KRS'sine dönüştürmek için.
        fonksiyon_alani / kat_alani: kullanım ve kat sayısı sütunu; verilmezse adaylardan tahmin
        edilir (Türkçe harf ve büyük-küçük harf duyarsız). Kullanım sütunu bulunamazsa ValueError.
        """
        def _alan(g):
            return distance_area.measureArea(g) if distance_area else g.area()

        def _cevre(g):
            return distance_area.measurePerimeter(g) if distance_area else g.length()

        fonk_adi = sutun_bul(ada_layer, fonksiyon_alani, FONKSIYON_ADAYLARI, "metin")
        if fonk_adi is None:
            raise ValueError(FONKSIYON_SUTUNU_YOK.format(aranan=", ".join(FONKSIYON_ADAYLARI)))
        tanim_adi = _ayni_adli(ada_layer, TANIM_ADAYLARI, haric=(fonk_adi,))
        kat_adi = sutun_bul(bina_layer, kat_alani, KAT_ADAYLARI)
        bagimsiz_adi = _ayni_adli(bina_layer, BAGIMSIZ_ADAYLARI, haric=(kat_adi,) if kat_adi else ())

        eksik = {"kat_bos": 0, "bina_donusum_hatasi": 0, "ada_eslesmeyen_bina": 0, "taninmayan_fonksiyon": 0,
                 "nizam_sinirli_ada": 0}
        bina_xform = None
        if bina_layer.crs().isValid() and ada_layer.crs().isValid() and bina_layer.crs() != ada_layer.crs():
            if transform_context is None:
                from qgis.core import QgsProject
                transform_context = QgsProject.instance().transformContext()
            bina_xform = QgsCoordinateTransform(bina_layer.crs(), ada_layer.crs(), transform_context)

        # 1. Adaların spatial index'ini kur
        ada_index = QgsSpatialIndex()
        ada_dict = {}

        idx_fonk = ada_layer.fields().indexOf(fonk_adi)
        idx_tanim = ada_layer.fields().indexOf(tanim_adi) if tanim_adi else -1
        idx_adano = ada_layer.fields().indexOf("adano")
        idx_kimlik = ada_layer.fields().indexOf("ada_kimlik")

        for f in ada_layer.getFeatures():
            geom = f.geometry()
            if not geom or geom.isEmpty():
                continue
            ada_index.addFeature(f)

            fonk = _metin(f[idx_fonk])
            tanim = _metin(f[idx_tanim]) if idx_tanim != -1 else ""
            kimlik = _metin(f[idx_kimlik]) if idx_kimlik != -1 else ""
            adano = _metin(f[idx_adano]) if idx_adano != -1 else ""
            alan_m2 = _alan(geom)

            sinif = ada_sinifi(fonk, tanim)
            if sinif is None:
                eksik["taninmayan_fonksiyon"] += 1
            is_karma = sinif == KARMA
            is_pure_konut = sinif == KONUT

            ada_dict[f.id()] = {
                "feat": f,
                "geom": geom,
                "adano": adano,
                "kimlik": kimlik or str(f.id()),
                "tucbs": fonk.lower(),
                "fonksiyon": fonk,
                "tanim": tanim,
                "sinif": sinif,
                # İstihdam ve yolculuk metni: açıklama varsa o, kategori kullanım sütunu.
                "is_metni": tanim or fonk,
                "is_kategori": fonk if tanim else "",
                "alan_m2": alan_m2,
                "alan_ha": alan_m2 / 10000.0,
                "is_karma": is_karma,
                "is_pure_konut": is_pure_konut,
                "is_zero_pop": not (is_karma or is_pure_konut),
                "bina_sayisi": 0,
                "toplam_bina_taban_m2": 0.0,
                "toplam_insaat_m2": 0.0,
                "toplam_ipq": 0.0,
                "bina_geoms": [],
                "nizam_sinirli": False,
                "konut_birim_sayisi": 0,
                "tahmini_nufus": 0,
                "istihdam": 0,
                "istihdam_alani_m2": 0.0,
                "gunluk_arac": 0.0,
                "gunluk_yaya": 0.0
            }

        # 2. Binaları ada index'i ile sorgula
        bina_fields = bina_layer.fields()
        idx_kat = bina_fields.indexOf(kat_adi) if kat_adi else -1
        idx_bagimsiz = bina_fields.indexOf(bagimsiz_adi) if bagimsiz_adi else -1

        bina_count = bina_layer.featureCount()

        for b_idx, b_feat in enumerate(bina_layer.getFeatures()):
            if feedback and feedback.isCanceled():
                break
            if feedback and b_idx % 500 == 0:
                feedback.setProgress(int((b_idx / max(1, bina_count)) * 90))

            b_geom = b_feat.geometry()
            if not b_geom or b_geom.isEmpty():
                continue
            if bina_xform is not None:
                b_geom = QgsGeometry(b_geom)
                try:
                    b_geom.transform(bina_xform)
                except QgsCsException:
                    eksik["bina_donusum_hatasi"] += 1
                    continue

            # Bina centroid'i üzerinden hızlı nokta sorgusu
            c_pt = b_geom.centroid().asPoint() if b_geom.centroid() else None
            if not c_pt:
                continue

            matched_ada_ids = ada_index.intersects(b_geom.boundingBox())
            matched_ada_id = None
            for aid in matched_ada_ids:
                if ada_dict[aid]["geom"].contains(b_geom.centroid()):
                    matched_ada_id = aid
                    break

            if matched_ada_id is None:
                eksik["ada_eslesmeyen_bina"] += 1
                continue

            ada_info = ada_dict[matched_ada_id]
            ada_info["bina_sayisi"] += 1

            # Bina parametreleri: taban alanı geometriden
            taban_m2 = _alan(b_geom)
            ada_info["toplam_bina_taban_m2"] += taban_m2

            # Kat sayısı NULL/geçersizse 1 kat kabul edilir ama sayılır ve uyarılır
            kat = 1
            kat_degeri = _sayi(b_feat[idx_kat]) if idx_kat != -1 else None
            if kat_degeri is not None and kat_degeri > 0:
                kat = max(1, int(kat_degeri))
            elif idx_kat != -1:
                eksik["kat_bos"] += 1

            bagimsiz = 0
            if idx_bagimsiz != -1:
                deger = _sayi(b_feat[idx_bagimsiz])
                bagimsiz = int(deger) if deger is not None and deger > 0 else 0

            # 1. Küçük yapı filtresi: 35 m2 altındaki bağımsız bölümsüz yapılar sundurma/müştemilattır
            if taban_m2 < 35.0 and bagimsiz == 0:
                continue

            brut_m2 = taban_m2 * kat  # KAKS ve ortalama kat brüt inşaat alanından
            net_m2 = brut_m2 * net_oran  # kullanım (konut, istihdam, yolculuk) net alandan
            ada_info["toplam_insaat_m2"] += brut_m2

            # Bina Kompaklığı (IPQ - Isoperimetric Quotient)
            perim = _cevre(b_geom)
            if perim > 0:
                ipq = (4.0 * 3.141592653589793 * taban_m2) / (perim * perim)
                ada_info["toplam_ipq"] += max(0.0, min(1.0, ipq))
            else:
                ada_info["toplam_ipq"] += 0.75

            # Bitişiklik analizi için geometri referansı sakla (en çok NIZAM_BINA_SINIRI bina/ada)
            if len(ada_info["bina_geoms"]) < NIZAM_BINA_SINIRI:
                ada_info["bina_geoms"].append(b_geom)
            else:
                ada_info["nizam_sinirli"] = True

            # 2. Saf Çalışma / Sanayi / Ticaret / Donatı: istihdam alanı adada toplanır
            if ada_info["is_zero_pop"]:
                ada_info["istihdam_alani_m2"] += net_m2
                arac, yaya = get_trips_for_function(ada_info["is_metni"], net_m2, ada_info["is_kategori"])
                ada_info["gunluk_arac"] += arac
                ada_info["gunluk_yaya"] += yaya
                continue

            # 3. Karma Kullanım (Ticaret + Konut): Zemin dükkan (istihdam), üst katlar konut
            if ada_info["is_karma"]:
                ada_info["istihdam_alani_m2"] += taban_m2 * net_oran

                ust_kat = max(0, kat - 1)
                if ust_kat > 0:
                    max_units = max(1, int((taban_m2 * ust_kat * net_oran) / 50.0))
                    if bagimsiz > 1:
                        konut = min(bagimsiz - 1, max_units)
                    elif ust_kat == 1:
                        konut = 1
                    elif ust_kat == 2:
                        konut = 2
                    else:
                        konut = max(1, int(round((taban_m2 * ust_kat * net_oran) / ortalama_daire_m2)))

                    ada_info["konut_birim_sayisi"] += konut
                    ada_info["tahmini_nufus"] += int(round(konut * hanehalki_buyuklugu))

                arac, yaya = get_trips_for_function("TİCARET - KONUT ALANI", net_m2)
                ada_info["gunluk_arac"] += arac
                ada_info["gunluk_yaya"] += yaya
                continue

            # 4. Saf Konut Alanları
            if ada_info["is_pure_konut"]:
                max_units = max(1, int(net_m2 / 50.0))
                tanim_low = ada_info["tanim"].lower()
                if bagimsiz > 0:
                    konut = min(bagimsiz, max_units)
                elif "seyrek" in tanim_low or "dusuk" in tanim_low:
                    konut = 1 # Müstakil tek aile evi
                elif kat <= 2:
                    konut = kat # 1 katlı 1 hane, 2 katlı 2 hane
                else:
                    konut = max(1, int(round(net_m2 / ortalama_daire_m2)))

                ada_info["konut_birim_sayisi"] += konut
                ada_info["tahmini_nufus"] += int(round(konut * hanehalki_buyuklugu))

                arac, yaya = get_trips_for_function(ada_info["is_metni"], net_m2, "KONUT")
                ada_info["gunluk_arac"] += arac
                ada_info["gunluk_yaya"] += yaya

        # 3. Ada bazlı brüt yoğunluk, TAKS, KAKS, Spacematrix morfoloji ve özetler
        toplam_fiili_nufus = 0
        toplam_fiili_bina = 0
        toplam_fiili_istihdam = 0
        toplam_fiili_konut = 0
        toplam_taban_tum = 0.0
        toplam_insaat_tum = 0.0
        toplam_alan_tum = 0.0

        result_list = []
        for aid, item in ada_dict.items():
            # İstihdam ada başına toplanan alandan bir kez (40 m²'lik dükkân tek başına 0 iş verirdi).
            if item["is_karma"]:
                item["istihdam"] = get_employment_for_function("KARMA TİCARET", item["istihdam_alani_m2"], "KARMA")
            elif item["is_zero_pop"]:
                item["istihdam"] = get_employment_for_function(item["is_metni"], item["istihdam_alani_m2"],
                                                               item["is_kategori"])
            if item["nizam_sinirli"]:
                eksik["nizam_sinirli_ada"] += 1

            alan_m2 = max(1.0, item["alan_m2"])
            alan_ha = max(0.0001, item["alan_ha"])
            taban_m2 = item["toplam_bina_taban_m2"]
            insaat_m2 = item["toplam_insaat_m2"]
            b_count = item["bina_sayisi"]

            # 1. TAKS (GSI - Ground Space Index)
            fiili_taks = round(min(1.0, taban_m2 / alan_m2), 3)
            item["fiili_taks"] = fiili_taks

            # 2. KAKS (FSI - Floor Space Index / Emsal): brüt inşaat alanı
            fiili_kaks = round(insaat_m2 / alan_m2, 3)
            item["fiili_kaks"] = fiili_kaks

            # 3. Ortalama Kat Yüksekliği (L - Layers): brüt inşaat / taban
            ort_kat = round(insaat_m2 / max(1.0, taban_m2), 1) if taban_m2 > 0 else 0.0
            item["ort_kat"] = ort_kat

            # 4. Açık Alan Oranı (%)
            acik_alan_yuzde = round(max(0.0, (alan_m2 - taban_m2) / alan_m2 * 100.0), 1)
            item["acik_alan_yuzde"] = acik_alan_yuzde

            # 5. Spacematrix OSR (Open Space Ratio: (1 - GSI) / FSI)
            spacematrix_osr = round((1.0 - fiili_taks) / max(0.05, fiili_kaks), 2) if fiili_kaks > 0 else 0.0
            item["spacematrix_osr"] = spacematrix_osr

            # 6. Bina Yoğunluğu (Bina / Hektar)
            item["bina_yogunluk_ha"] = round(b_count / alan_ha, 1)

            # 7. Ortalama Bina Kompaklığı (IPQ)
            item["ort_kompaklik_ipq"] = round(item["toplam_ipq"] / max(1, b_count), 2) if b_count > 0 else 0.0

            # 8. Yapı Nizamı (A4) ve Zarf Büyüklüğü (Bitişik Dizi)
            b_geoms = item.get("bina_geoms", [])
            if b_count == 0:
                yapi_nizami = "Boş Ada"
                max_bitisik_dizi = 0
            elif b_count == 1:
                yapi_nizami = "Ayrık"
                max_bitisik_dizi = 1
            else:
                n = len(b_geoms)
                parent = list(range(n))
                def find(i):
                    path = []
                    while parent[i] != i:
                        path.append(i)
                        i = parent[i]
                    for node in path:
                        parent[node] = i
                    return i
                def union(i, j):
                    root_i = find(i)
                    root_j = find(j)
                    if root_i != root_j:
                        parent[root_i] = root_j

                for i in range(n):
                    gi = b_geoms[i]
                    for j in range(i + 1, n):
                        gj = b_geoms[j]
                        if gi.intersects(gj) or gi.distance(gj) <= 0.35:
                            union(i, j)

                comp_sizes = {}
                for i in range(n):
                    r = find(i)
                    comp_sizes[r] = comp_sizes.get(r, 0) + 1

                max_bitisik_dizi = max(comp_sizes.values()) if comp_sizes else 1
                if max_bitisik_dizi == 1:
                    yapi_nizami = "Ayrık"
                elif min(comp_sizes.values()) > 1:
                    yapi_nizami = "Bitişik / Blok"
                else:
                    yapi_nizami = "Karma (Ayrık + Bitişik)"

            item["yapi_nizami"] = yapi_nizami
            item["max_bitisik_dizi"] = max_bitisik_dizi

            # 9. Kentsel Doku / Spacematrix Tipolojisi
            if b_count == 0:
                doku_tipi = "Boş / Yapılaşmamış Ada"
            elif fiili_kaks < 0.60 and fiili_taks < 0.30:
                doku_tipi = "Seyrek / Az Katlı Bahçeli"
            elif fiili_kaks < 1.40 and fiili_taks < 0.45:
                doku_tipi = "Orta Yoğunluklu Doku"
            elif fiili_taks >= 0.45 or fiili_kaks >= 2.0:
                doku_tipi = "Yüksek Yoğunluklu / Kompakt Blok"
            elif ort_kat >= 5.0 and fiili_taks < 0.30:
                doku_tipi = "Nokta / Kule Bloklar"
            else:
                doku_tipi = "Geleneksel / Karma Kentsel Doku"

            item["doku_tipi"] = doku_tipi

            brut_yogunluk = round(item["tahmini_nufus"] / alan_ha, 1)
            item["fiili_brut_yogunluk_ha"] = brut_yogunluk
            item["gunluk_arac"] = int(round(item["gunluk_arac"]))
            item["gunluk_yaya"] = int(round(item["gunluk_yaya"]))

            toplam_fiili_nufus += item["tahmini_nufus"]
            toplam_fiili_bina += item["bina_sayisi"]
            toplam_fiili_istihdam += item["istihdam"]
            toplam_fiili_konut += item["konut_birim_sayisi"]
            toplam_taban_tum += taban_m2
            toplam_insaat_tum += insaat_m2
            toplam_alan_tum += alan_m2

            result_list.append(item)

        stats = {
            "toplam_ada_sayisi": len(result_list),
            "toplam_eslesen_bina": toplam_fiili_bina,
            "toplam_konut_birimi": toplam_fiili_konut,
            "toplam_fiili_nufus": toplam_fiili_nufus,
            "toplam_fiili_istihdam": toplam_fiili_istihdam,
            "toplam_taban_m2": round(toplam_taban_tum, 2),
            "toplam_insaat_m2": round(toplam_insaat_tum, 2),
            "ortalama_taks": round(toplam_taban_tum / max(1.0, toplam_alan_tum), 3),
            "ortalama_kaks": round(toplam_insaat_tum / max(1.0, toplam_alan_tum), 3),
            "ortalama_kat": round(toplam_insaat_tum / max(1.0, toplam_taban_tum), 1) if toplam_taban_tum > 0 else 0.0,
            "ortalama_acik_alan_yuzde": round(max(0.0, (toplam_alan_tum - toplam_taban_tum) / max(1.0, toplam_alan_tum) * 100.0), 1),
            "ortalama_hanehalki": hanehalki_buyuklugu,
            "ortalama_daire_m2": ortalama_daire_m2,
            "fonksiyon_sutunu": fonk_adi,
            "kat_sutunu": kat_adi,
            "eksik_veri": eksik,
            "iptal_edildi": bool(feedback and feedback.isCanceled()),
            "uyarilar": []
        }
        if eksik["taninmayan_fonksiyon"]:
            stats["uyarilar"].append(TANINMAYAN_FONKSIYON.format(n=eksik["taninmayan_fonksiyon"]))
        if idx_kat == -1:
            stats["uyarilar"].append("Bina katmanında kat sayısı sütunu bulunamadı; tüm binalar 1 katlı sayıldı.")
        if eksik["kat_bos"]:
            stats["uyarilar"].append(
                f"{eksik['kat_bos']} binada kat sayısı boş (NULL) veya geçersiz; 1 kat kabul edildi.")
        if eksik["bina_donusum_hatasi"]:
            stats["uyarilar"].append(
                f"{eksik['bina_donusum_hatasi']} bina ada KRS'sine dönüştürülemedi ve atlandı.")
        if eksik["ada_eslesmeyen_bina"]:
            stats["uyarilar"].append(
                f"{eksik['ada_eslesmeyen_bina']} bina hiçbir adanın içinde değil ve hesaba katılmadı.")
        if eksik["nizam_sinirli_ada"]:
            stats["uyarilar"].append(NIZAM_SINIRI_UYARISI)

        return result_list, stats

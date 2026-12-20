# -*- coding: utf-8 -*-
"""e-Plan tarama görüntülerini (RasterFill PNG karoları) vektör SVG karolarına çevirir: resources/tarama_svg.json.

Çevrimdışı geliştirici aracıdır; eklenti çalışırken potrace gerekmez. Tarama karoları 96 dpi ekran görüntüsüdür
(1/5000'de piksel başına ~0,26 mm); 300 dpi paftada bitmap büyütülür, çizgiler bulanık ya da basamaklı çıkar.
Burada her karo renklerine ayrılır, her renk potrace ile vektör yola çevrilir (basamaklı çaprazlar düz çizgiye
oturur, köşeler keskin kalır) ve karo 3x3 döşenip ortası kırpılır: ek yeri kalmaz. Eklenti stili kurarken
RasterFill'i aynı karonun gömülü SVG dolgusuyla değiştirir (sld_font_markers.taramalari_vektore).

Anahtar: (genişlik, yükseklik, çözülmüş RGBA piksellerin crc32'si; tam saydam pikselin rengi sıfır), eklentideki
sld_font_markers.karo_anahtari ile aynı; dosyada [g, y, crc, svg] satırları. Çalıştırma (monorepo kökünden):
    python-qgis-ltr.bat pln3113_nip/tests/_tarama_vektor_uret.py      # QGIS Python'unda potracer kurulu olmalı
ya da tam stilden çıkarılmış PNG klasörüyle:
    py -3 pln3113_nip/tests/_tarama_vektor_uret.py --png-klasoru KLASOR
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import re
import base64
import collections
import zlib
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
import potrace
from scipy import ndimage
from PIL import Image

CIKTI = Path(__file__).resolve().parent.parent / "resources" / "tarama_svg.json"
# Vektörü PNG'den kötü çıkan karolar (4x büyütülmüş aslıyla karşılaştırma, gözle denetim): PNG kalır.
# 15x15 kırmızı sık çapraz ızgara: 1 px çaprazlar sık kesiştiği için potrace lekeler üretir.
DISLA = {(15, 15, 3624719270)}
EN_AZ_PAY = 0.01  # karonun %1'inden az pikselli renk ana renge katılır (kenar gölgesi, benek tonu)


def _renk_siniflari(im: Image.Image):
    """(sınıf haritası, renkler): saydam -1, sonra pikseli çoktan aza ana renkler."""
    a = np.array(im.convert("RGBA"))
    h, w = a.shape[:2]
    saydam = a[..., 3] < 128
    piks = [tuple(int(v) for v in p) for p in a[..., :3][~saydam]]
    sayim = collections.Counter(piks)
    toplam = max(len(piks), 1)
    ana = [c for c, n in sayim.most_common() if n >= max(2, EN_AZ_PAY * toplam)]
    if not ana and sayim:
        ana = [sayim.most_common(1)[0][0]]
    # siyaha yakın (karanlık) tonlar varsa ve ana renkte karanlık yoksa siyahı ana renk yap: benekler kaybolmasın
    karanlik = [c for c in sayim if sum(c) < 150]
    if karanlik and not any(sum(c) < 150 for c in ana):
        ana.append(max(karanlik, key=lambda c: sayim[c]))
    ana_np = np.array(ana, dtype=float)
    sinif = np.full((h, w), -1, dtype=int)
    rgb = a[..., :3].astype(float)
    for y in range(h):
        for x in range(w):
            if saydam[y, x]:
                continue
            d = ((ana_np - rgb[y, x]) ** 2).sum(1)
            sinif[y, x] = int(d.argmin())
    return sinif, ana


PAY = 6  # karo kenarına sarmalı pay (px): ek yerinde eğriler kesintisiz


def _yol(maske: np.ndarray, w: int, h: int) -> str:
    """Maskeyi sarmalı payla izler; yalnız karoya değen eğriler, karo koordinatlarında SVG yol verisi."""
    px, py = min(PAY, w), min(PAY, h)
    dos = np.pad(maske, ((py, py), (px, px)), mode="wrap")
    bm = potrace.Bitmap(~dos)  # potracer eşikten küçük (koyu) değeri ön plan sayar: maske tersine verilir
    yollar = bm.trace(turdsize=0, turnpolicy=potrace.POTRACE_TURNPOLICY_MINORITY, alphamax=0.0,
                      opticurve=False, opttolerance=0.2)
    parca = []

    def p(nokta):
        return f"{nokta.x - px:.2f} {nokta.y - py:.2f}".replace(".00", "")

    def karoda(egri):
        xs = [egri.start_point.x] + [s.end_point.x for s in egri.segments]
        ys = [egri.start_point.y] + [s.end_point.y for s in egri.segments]
        return max(xs) > px and min(xs) < px + w and max(ys) > py and min(ys) < py + h
    for egri in yollar:
        if not karoda(egri):
            continue
        parca.append("M" + p(egri.start_point))
        for s in egri.segments:
            if s.is_corner:
                parca.append("L" + p(s.c) + "L" + p(s.end_point))
            else:
                parca.append("C" + p(s.c1) + " " + p(s.c2) + " " + p(s.end_point))
        parca.append("Z")
    return "".join(parca)


def _dikdortgenler(maske: np.ndarray):
    """(dikdörtgenler, kalan maske). Karoyu baştan sona geçen satır ve sütunlar (ızgara, şerit) ile sınır kutusunu
    tam dolduran parçalar (nokta, tire) birebir dikdörtgendir; potrace 1 px'lik düz çizgiyi dalgalı çizer."""
    h, w = maske.shape
    rects = []
    satir = maske.all(axis=1)
    sutun = maske.all(axis=0)
    for eksen, dolu, boy in ((0, satir, h), (1, sutun, w)):
        i = 0
        while i < boy:
            if dolu[i]:
                j = i
                while j < boy and dolu[j]:
                    j += 1
                rects.append((0, i, w, j - i) if eksen == 0 else (i, 0, j - i, h))
                i = j
            else:
                i += 1
    kalan = maske & ~satir[:, None] & ~sutun[None, :]
    etiket, n = ndimage.label(kalan, structure=np.ones((3, 3), dtype=int))  # 8-komşu: 1 px çapraz tek parça
    for sl, no in zip(ndimage.find_objects(etiket), range(1, n + 1)):
        parca = etiket[sl] == no
        if parca.all():
            rects.append((sl[1].start, sl[0].start, sl[1].stop - sl[1].start, sl[0].stop - sl[0].start))
            kalan[sl][parca] = False
    return rects, kalan


def karo_svg(png: bytes) -> str:
    im = Image.open(io.BytesIO(png))
    w, h = im.size
    sinif, renkler = _renk_siniflari(im)
    govde = []
    sirala = sorted(range(len(renkler)), key=lambda i: -(sinif == i).sum())
    for n, i in enumerate(sirala):
        r, g, b = renkler[i]
        maske = sinif == i
        if not maske.any():
            continue
        renk = f"#{r:02x}{g:02x}{b:02x}"
        if n == 0 and (sinif >= 0).all():  # opak zemin tam dikdörtgen: öbür renkler üstüne, arada boşluk kalmaz
            govde.append(f'<rect width="{w}" height="{h}" fill="{renk}"/>')
            continue
        rects, kalan = _dikdortgenler(maske)
        parca = [f"M{x} {y}h{rw}v{rh}h-{rw}Z" for x, y, rw, rh in rects]
        if kalan.any():
            parca.append(_yol(kalan, w, h))
        d = "".join(parca)
        if d:
            govde.append(f'<path fill="{renk}" fill-rule="nonzero" d="{d}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'shape-rendering="crispEdges">' + "".join(govde) + "</svg>")


def anahtar(png: bytes) -> tuple:
    a = np.array(Image.open(io.BytesIO(png)).convert("RGBA"), dtype=np.uint8)
    a[a[..., 3] == 0, :3] = 0
    return a.shape[1], a.shape[0], zlib.crc32(a.tobytes())


def _tam_stilden() -> dict:
    """{anahtar: png baytları}: birleşik tam stilin (alan, çizgi, nokta) RasterFill karoları."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from qgis.core import QgsApplication
    app = QgsApplication([], True)
    app.initQgis()
    from pln3113_nip.core.nip_birlesik import tam_renderer
    from pln3113_nip.core.sld_font_markers import _hedefler
    out = {}
    for sinif in ("alan", "cizgi", "nokta"):
        for hedef in _hedefler(tam_renderer(sinif, 5000)):
            yigin = [hedef.symbol()]
            while yigin:
                sym = yigin.pop()
                for i in range(sym.symbolLayerCount()):
                    k = sym.symbolLayer(i)
                    if k.layerType() == "RasterFill" and k.imageFilePath().startswith("base64:"):
                        b64 = k.imageFilePath()[7:]
                        veri = base64.b64decode(b64)
                        out[anahtar(veri)] = veri
                    if k.subSymbol() is not None:
                        yigin.append(k.subSymbol())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--png-klasoru", default=None, help="anahtar.png dosyaları (QGIS'siz çalıştırma)")
    ap.add_argument("--cikti", default=str(CIKTI))
    a = ap.parse_args(argv)
    if a.png_klasoru:
        kaynak = {}
        for f in Path(a.png_klasoru).glob("*.png"):
            if not re.fullmatch(r"[0-9a-f]{10}", f.stem):
                continue
            veri = f.read_bytes()
            kaynak[anahtar(veri)] = veri
    else:
        kaynak = _tam_stilden()
    anahtarlar = sorted(k for k in kaynak if k not in DISLA)
    with cf.ProcessPoolExecutor() as ex:
        svgler = list(ex.map(karo_svg, [kaynak[k] for k in anahtarlar]))
    sonuc = [[g, y, c, svg] for (g, y, c), svg in zip(anahtarlar, svgler)]
    # Satır başına bir karo; anahtarlar sayıdır (metin özeti gizli anahtar taramasına takılırdı).
    satirlar = ",\n".join(json.dumps(x, ensure_ascii=False) for x in sonuc)
    Path(a.cikti).write_text("[\n" + satirlar + "\n]\n", encoding="utf-8")
    print(f"{len(sonuc)} karo -> {a.cikti} ({Path(a.cikti).stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

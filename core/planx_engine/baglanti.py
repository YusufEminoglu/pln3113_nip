# -*- coding: utf-8 -*-
"""Ağa bağlanma: kesişmelerin düğümlenmesi, noktaların en yakın kenara oturtulması ve kenar
üzerindeki noktalar arasında ağ mesafesi (PLN3113 NİP 1.15, geliştirme seti B1.2).

1.14'e kadar 2SFCA ve OD her noktayı en yakın DÜĞÜME (çizgi ucuna) bağlıyordu: yoldan 600 m uzak
bir donatı yolun ucuna sıfır maliyetle bağlanıp 400 m'de kapsanıyordu, tek parçalık uzun bir yolun
700. metresindeki nokta 800 m okunuyordu. Graf yalnız çizgi uçlarını düğüm sayıyordu: ortak köşesi
olmayan (ya da yalnız iç köşesi ortak) kesişen sokaklar birbirine bağlanmıyordu.

- :func:`node_crossings`: çizgiler kesiştikleri yerde bölünür (iç kesişme ve T kavşağı); zaten
  uçlarından düğümlenmiş bir ağ olduğu gibi kalır (aynı parçalar, aynı graf).
- :class:`EdgeIndex`: noktaların en yakın kenar noktası (kenar, kesir, bağlanma mesafesi), saf
  NumPy ızgara dizini.
- :func:`access_entries`: kenar üzerindeki bir noktadan kenarın iki ucuna (yön kurallarıyla)
  giriş maliyetleri; bağlanma mesafesi eklenir.
- :func:`source_target_costs`: kaynak erişim noktası kümelerinden hedef noktalara en küçük ağ
  maliyeti (aynı kenar üzerindeki doğrudan yol dahil); SciPy varsa sanal kaynak düğümleriyle C
  hızında, yoksa saf Python yığın Dijkstra'sı.
- :func:`component_labels`: zayıf bileşenler ve ana ağ (toplam uzunluğu en büyük bileşen).
"""
from __future__ import annotations

import heapq

import numpy as np

from . import HAS_SCIPY, Cancelled

INF = float("inf")
#: SciPy seyrek rutinleri açık sıfırları atabilir: sıfır giriş maliyeti bunun yerine yazılır.
_TINY = 5e-324


# --------------------------------------------------------------------------- #
# Doğru parçaları ve ızgara dizini
# --------------------------------------------------------------------------- #
def _segments(polylines):
    """Çoklu çizgileri doğru parçalarına ayırır (tek NumPy geçişi).

    Döndürür: a, b (S, 2) uçlar; owner (S,) çizgi dizini; start_arc (S,) parçanın çizgideki
    başlangıç yay uzunluğu; lengths (P,) çizgi uzunlukları.
    """
    counts = np.fromiter((len(c) for c in polylines), dtype=np.int64, count=len(polylines))
    lengths = np.zeros(len(polylines))
    usable = counts >= 2
    if not usable.any():
        empty = np.zeros((0, 2))
        return empty, empty, np.zeros(0, dtype=np.int64), np.zeros(0), lengths
    coords = np.concatenate([np.asarray(polylines[i], dtype=np.float64).reshape(-1, 2)
                             for i in np.nonzero(usable)[0]])
    used = counts[usable]
    owner_of_poly = np.nonzero(usable)[0]
    first_vertex = np.cumsum(used) - used
    not_last = np.ones(len(coords), dtype=bool)
    not_last[first_vertex + used - 1] = False
    start_idx = np.nonzero(not_last)[0]
    a = coords[start_idx]
    b = coords[start_idx + 1]
    nseg = used - 1
    owner = np.repeat(owner_of_poly, nseg)
    seg_len = np.hypot(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])
    total = np.concatenate([[0.0], np.cumsum(seg_len)])
    first_seg = np.cumsum(nseg) - nseg
    start_arc = total[:-1] - np.repeat(total[first_seg], nseg)
    lengths[owner_of_poly] = total[first_seg + nseg] - total[first_seg]
    return a, b, owner, start_arc, lengths


def polyline_lengths(polylines):
    """Çizgilerin uzunlukları (P,), tek NumPy geçişi."""
    return _segments(polylines)[4]


class _Grid:
    """Doğru parçaları için düzenli ızgara: her parça geçtiği hücrelere yazılır.

    Uzun parça hücre boyunda alt parçalara bölünür (her alt parça en çok 2x2 hücreye değer),
    böylece köşegen uzun bir yol yüzlerce boş hücreyi doldurmaz.
    """

    def __init__(self, a, b, cell=None):
        self.a, self.b = a, b
        n = len(a)
        lens = np.hypot(*(b - a).T) if n else np.zeros(0)
        if cell is None:
            pos = lens[lens > 0]
            med = float(np.median(pos)) if len(pos) else 1.0
            pts = np.concatenate([a, b]) if n else np.zeros((1, 2))
            ext = float(max(np.ptp(pts[:, 0]), np.ptp(pts[:, 1]), 1.0))
            cell = max(2.0 * med, ext / 4096.0, 1e-6)
        self.cell = float(cell)
        if n == 0:
            self.keys = np.zeros(0, dtype=np.int64)
            self.segs = np.zeros(0, dtype=np.int64)
            self.origin = np.zeros(2)
            return
        self.origin = np.minimum(a.min(axis=0), b.min(axis=0)) - self.cell
        k = np.maximum(1, np.ceil(lens / self.cell)).astype(np.int64)
        seg_id = np.repeat(np.arange(n, dtype=np.int64), k)
        first = np.repeat(np.cumsum(k) - k, k)
        kk = np.repeat(k, k).astype(np.float64)
        f0 = (np.arange(len(seg_id)) - first) / kk
        f1 = f0 + 1.0 / kk
        d = (b - a)[seg_id]
        p0 = a[seg_id] + d * f0[:, None]
        p1 = a[seg_id] + d * f1[:, None]
        lo = self._cells(np.minimum(p0, p1))
        hi = self._cells(np.maximum(p0, p1))
        keys, segs = [], []
        for dx in (0, 1):
            for dy in (0, 1):
                ok = (lo[:, 0] + dx <= hi[:, 0]) & (lo[:, 1] + dy <= hi[:, 1])
                keys.append(self._key(lo[ok, 0] + dx, lo[ok, 1] + dy))
                segs.append(seg_id[ok])
        keys = np.concatenate(keys)
        segs = np.concatenate(segs)
        pair = np.unique(np.stack([keys, segs], axis=1), axis=0)
        self.keys = pair[:, 0]
        self.segs = pair[:, 1]

    def _cells(self, pts):
        return np.floor((np.asarray(pts, dtype=np.float64) - self.origin) / self.cell).astype(np.int64)

    @staticmethod
    def _key(cx, cy):
        return np.asarray(cx, dtype=np.int64) * np.int64(1 << 31) + np.asarray(cy, dtype=np.int64)

    def pairs(self):
        """Aynı hücreyi paylaşan parça çiftleri (i < j), tekil."""
        if len(self.keys) < 2:
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
        keys, segs = self.keys, self.segs
        out_i, out_j = [], []
        d = 1
        while d < len(keys):
            same = keys[d:] == keys[:-d]
            if not same.any():
                break
            out_i.append(segs[:-d][same])
            out_j.append(segs[d:][same])
            d += 1
        if not out_i:
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
        i = np.concatenate(out_i)
        j = np.concatenate(out_j)
        lo, hi = np.minimum(i, j), np.maximum(i, j)
        keep = lo != hi
        both = np.unique(lo[keep] * np.int64(len(self.a) + 1) + hi[keep])
        return both // (len(self.a) + 1), both % (len(self.a) + 1)

    def candidates(self, point, ring):
        """``point`` hücresinin ``ring`` halka komşuluğundaki parçalar (tekil)."""
        c = self._cells(np.asarray(point, dtype=np.float64)[None, :])[0]
        xs = np.arange(c[0] - ring, c[0] + ring + 1)
        ys = np.arange(c[1] - ring, c[1] + ring + 1)
        want = self._key(np.repeat(xs, len(ys)), np.tile(ys, len(xs)))
        lo = np.searchsorted(self.keys, want, side="left")
        hi = np.searchsorted(self.keys, want, side="right")
        parts = [self.segs[s:e] for s, e in zip(lo, hi) if e > s]
        return np.unique(np.concatenate(parts)) if parts else np.zeros(0, dtype=np.int64)


# --------------------------------------------------------------------------- #
# Kesişmeleri düğümleme
# --------------------------------------------------------------------------- #
def node_crossings(polylines, tolerance=0.01):
    """Çizgileri birbirini kestikleri yerde böler (ortak köşe gerekmez).

    İç kesişmede (X) iki çizgi de, bir çizginin ucu ötekinin içine değiyorsa (T kavşağı) yalnız
    içine değilen bölünür. Kesişme bir çizginin ucuna ``tolerance`` kadar yakınsa bölme noktası o
    ucun kendisidir, böylece iki parça aynı düğümde buluşur. Doğrusal üst üste binmeler (paralel
    parçalar) bölünmez. Kesişmesiz ya da zaten uçlarından düğümlenmiş bir ağ değişmez: aynı
    dizi nesneleri döner.

    Döndürür ``(pieces, owner, splits)``: parçalar, her parçanın kaynak çizgi dizini ve bölünen
    çizgi sayısı.
    """
    polylines = [np.asarray(p, dtype=np.float64) for p in polylines]
    n = len(polylines)
    identity = (polylines, np.arange(n, dtype=np.int64), 0)
    if n < 2:
        return identity
    a, b, owner, start, lengths = _segments(polylines)
    if len(a) < 2:
        return identity
    grid = _Grid(a, b)
    si, sj = grid.pairs()
    if len(si) == 0:
        return identity
    other = owner[si] != owner[sj]
    si, sj = si[other], sj[other]
    if len(si) == 0:
        return identity
    p, r = a[si], b[si] - a[si]
    q, s = a[sj], b[sj] - a[sj]
    rl = np.hypot(r[:, 0], r[:, 1])
    sl = np.hypot(s[:, 0], s[:, 1])
    denom = r[:, 0] * s[:, 1] - r[:, 1] * s[:, 0]
    qp = q - p
    ok = np.abs(denom) > 1e-12 * np.maximum(rl * sl, 1e-300)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(ok, (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / denom, np.nan)
        u = np.where(ok, (qp[:, 0] * r[:, 1] - qp[:, 1] * r[:, 0]) / denom, np.nan)
        tt = tolerance / np.maximum(rl, 1e-300)
        tu = tolerance / np.maximum(sl, 1e-300)
    hit = ok & (t >= -tt) & (t <= 1 + tt) & (u >= -tu) & (u <= 1 + tu)
    if not hit.any():
        return identity
    si, sj, t, u = si[hit], sj[hit], np.clip(t[hit], 0.0, 1.0), np.clip(u[hit], 0.0, 1.0)
    x = a[si] + (b[si] - a[si]) * t[:, None]
    # Kesişme bir köşeye (parça ucuna) yakınsa o köşenin kendi koordinatı kullanılır: aynı
    # noktanın iki ayrı hesabı aynı düğüme düşer.
    for ends in ((a[si], b[si]), (a[sj], b[sj])):
        for end in ends:
            near = np.hypot(*(x - end).T) <= tolerance
            x[near] = end[near]
    events = {}
    for seg, frac in ((si, t), (sj, u)):
        own = owner[seg]
        arc = start[seg] + frac * np.hypot(*(b[seg] - a[seg]).T)
        for k in range(len(seg)):
            o = int(own[k])
            length = float(lengths[o])
            s_arc = float(arc[k])
            if s_arc <= tolerance or s_arc >= length - tolerance:
                continue  # çizginin ucu: zaten düğüm
            events.setdefault(o, []).append((s_arc, float(x[k, 0]), float(x[k, 1])))
    if not events:
        return identity
    pieces, piece_owner = [], []
    for o, coords in enumerate(polylines):
        ev = events.get(o)
        if not ev:
            pieces.append(coords)
            piece_owner.append(o)
            continue
        ev.sort()
        merged = []
        for item in ev:
            if not merged or item[0] - merged[-1][0] > tolerance:
                merged.append(item)
        for cut in _cut_at(coords, merged, tolerance):
            pieces.append(cut)
            piece_owner.append(o)
    return pieces, np.asarray(piece_owner, dtype=np.int64), len(events)


def _cut_at(coords, events, tolerance):
    """``coords``u sıralı (yay, x, y) olaylarında böler; bölme noktası olayın kendi koordinatıdır."""
    seg = np.diff(coords, axis=0)
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])
    out = []
    cur = [coords[0]]
    vi = 1
    for arc, x, y in events:
        while vi < len(coords) and cum[vi] < arc - tolerance:
            cur.append(coords[vi])
            vi += 1
        if vi < len(coords) - 1 and abs(cum[vi] - arc) <= tolerance:
            vi += 1  # köşe kesişme noktasının kendisi: X onun yerine geçer
        point = np.array([x, y])
        cur.append(point)
        piece = np.asarray(cur, dtype=np.float64)
        if len(piece) >= 2 and np.hypot(*np.diff(piece, axis=0).T).sum() > tolerance:
            out.append(piece)
        cur = [point]
    cur.extend(coords[vi:])
    piece = np.asarray(cur, dtype=np.float64)
    if len(piece) >= 2 and np.hypot(*np.diff(piece, axis=0).T).sum() > tolerance:
        out.append(piece)
    return out


# --------------------------------------------------------------------------- #
# Noktaları kenara oturtma
# --------------------------------------------------------------------------- #
class EdgeIndex:
    """Grafın kenarları (parçalar) üzerinde en yakın nokta araması."""

    #: Noktaların çoğu yoldan birkaç on metre uzaktadır (ada iç noktası): ızgara hücresi en az bu
    #: kadar (katman birimi) alınır, böylece çoğu nokta ilk 3x3 komşulukta kesin bulunur.
    MIN_CELL = 50.0

    def __init__(self, polylines):
        self.polylines = polylines
        self.a, self.b, self.owner, self.start, self.edge_len = _segments(polylines)
        lens = np.hypot(*(self.b - self.a).T) if len(self.a) else np.zeros(0)
        pos = lens[lens > 0]
        med = float(np.median(pos)) if len(pos) else 1.0
        pts = np.concatenate([self.a, self.b]) if len(self.a) else np.zeros((1, 2))
        ext = float(max(np.ptp(pts[:, 0]), np.ptp(pts[:, 1]), 1.0))
        self.grid = _Grid(self.a, self.b, cell=max(2.0 * med, ext / 4096.0, min(self.MIN_CELL, ext)))

    def _pass(self, pts, ring):
        """Noktalar için (2 ring + 1)^2 hücre komşuluğunda en yakın parça (NumPy, nokta bloklarıyla).

        Döndürür (parça, kesir, mesafe, izdüşüm); adayı olmayan noktada parça -1.
        """
        m = len(pts)
        best_seg = np.full(m, -1, dtype=np.int64)
        best_t = np.zeros(m)
        best_d = np.full(m, INF)
        best_q = np.zeros((m, 2))
        span = np.arange(-ring, ring + 1, dtype=np.int64)
        off = np.stack([np.repeat(span, len(span)), np.tile(span, len(span))], axis=1)
        block = max(1, 200000 // len(off))
        for start in range(0, m, block):
            sel = np.arange(start, min(m, start + block))
            res = self._pass_block(pts[sel], off)
            for arr, val in zip((best_seg, best_t, best_d, best_q), res):
                arr[sel] = val
        return best_seg, best_t, best_d, best_q

    def _pass_block(self, pts, off):
        m = len(pts)
        best_seg = np.full(m, -1, dtype=np.int64)
        best_t = np.zeros(m)
        best_d = np.full(m, INF)
        best_q = np.zeros((m, 2))
        grid = self.grid
        c = grid._cells(pts)
        keys = grid._key(c[:, 0, None] + off[None, :, 0], c[:, 1, None] + off[None, :, 1]).ravel()
        lo = np.searchsorted(grid.keys, keys, side="left")
        hi = np.searchsorted(grid.keys, keys, side="right")
        cnt = hi - lo
        total = int(cnt.sum())
        if total == 0:
            return best_seg, best_t, best_d, best_q
        pid = np.repeat(np.repeat(np.arange(m, dtype=np.int64), len(off)), cnt)
        within = np.arange(total, dtype=np.int64) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        seg = grid.segs[np.repeat(lo, cnt) + within]
        p = pts[pid]
        a = self.a[seg]
        d = self.b[seg] - a
        l2 = (d * d).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(l2 > 0, ((p - a) * d).sum(axis=1) / l2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        q = a + d * t[:, None]
        dist = np.hypot(q[:, 0] - p[:, 0], q[:, 1] - p[:, 1])
        order = np.lexsort((seg, dist, pid))
        first = np.ones(len(order), dtype=bool)
        first[1:] = pid[order][1:] != pid[order][:-1]
        win = order[first]
        best_seg[pid[win]] = seg[win]
        best_t[pid[win]] = t[win]
        best_d[pid[win]] = dist[win]
        best_q[pid[win]] = q[win]
        return best_seg, best_t, best_d, best_q

    def _nearest_among(self, pt, cand):
        a, b = self.a[cand], self.b[cand]
        d = b - a
        l2 = (d * d).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(l2 > 0, ((pt - a) * d).sum(axis=1) / l2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        proj = a + d * t[:, None]
        dist = np.hypot(*(proj - pt).T)
        k = int(np.argmin(dist))
        return int(cand[k]), float(t[k]), float(dist[k]), proj[k]

    def nearest(self, points):
        """Her nokta için (kenar, kenar boyunca kesir 0-1, bağlanma mesafesi, izdüşüm noktası)."""
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        m = len(pts)
        edge = np.full(m, -1, dtype=np.int64)
        frac = np.zeros(m)
        dist = np.full(m, INF)
        proj = np.zeros((m, 2))
        if len(self.a) == 0:
            return edge, frac, dist, proj
        all_segs = np.arange(len(self.a), dtype=np.int64)
        cell = self.grid.cell
        finite = np.all(np.isfinite(pts), axis=1)
        seg_of = np.full(m, -1, dtype=np.int64)
        t_of = np.zeros(m)
        # Halka içinde bulunan en yakın parça halka yarıçapından yakınsa kesindir: daha yakın bir
        # parçanın en yakın noktası da halkanın hücrelerinden birindedir. Önce bütün noktalar 3x3
        # komşulukta birlikte aranır; yalnız uzak kalanlar halka halka genişletilir.
        idx = np.nonzero(finite)[0]
        for ring in (1, 4, 16):
            if len(idx) == 0:
                break
            s0, t0, d0, q0 = self._pass(pts[idx], ring)
            exact = (s0 >= 0) & (d0 <= ring * cell)
            seg_of[idx[exact]] = s0[exact]
            t_of[idx[exact]] = t0[exact]
            dist[idx[exact]] = d0[exact]
            proj[idx[exact]] = q0[exact]
            idx = idx[~exact]
        for i in idx:  # çok uzak noktalar: bütün parçalar
            seg_of[i], t_of[i], dist[i], proj[i] = self._nearest_among(pts[i], all_segs)
        ok = seg_of >= 0
        if ok.any():
            seg = seg_of[ok]
            e = self.owner[seg]
            seg_len = np.hypot(*(self.b[seg] - self.a[seg]).T)
            arc = self.start[seg] + t_of[ok] * seg_len
            total = self.edge_len[e]
            edge[ok] = e
            with np.errstate(divide="ignore", invalid="ignore"):
                frac[ok] = np.where(total > 0, np.clip(arc / total, 0.0, 1.0), 0.0)
        return edge, frac, dist, proj


# --------------------------------------------------------------------------- #
# Giriş maliyetleri ve mesafeler
# --------------------------------------------------------------------------- #
def access_entries(graph, edge, frac, snap_cost, arrive=False):
    """Kenar üzerindeki bir noktanın kenar uçlarına maliyetleri: [(düğüm, maliyet), ...].

    ``arrive=False`` noktadan çıkış (uca gidiş), True uçtan noktaya varış. Yön kuralları
    (``edge_direction``: 1 yalnız ileri, -1 yalnız geri) uygulanır; ``snap_cost`` bağlanma
    maliyetidir (uzunlukla yönlendirmede bağlanma mesafesi).
    """
    e = int(edge)
    if e < 0:
        return []
    f = float(frac)
    direction = int(graph.edge_direction[e])
    fwd, rev = float(graph.edge_cost[e]), float(graph.edge_rev_cost[e])
    u, v = int(graph.edge_from[e]), int(graph.edge_to[e])
    out = []
    if arrive:
        if direction >= 0:
            out.append((u, snap_cost + f * fwd))
        if direction <= 0:
            out.append((v, snap_cost + (1.0 - f) * rev))
    else:
        if direction <= 0:
            out.append((u, snap_cost + f * rev))
        if direction >= 0:
            out.append((v, snap_cost + (1.0 - f) * fwd))
    return out


def same_edge_cost(graph, edge, frac_from, frac_to):
    """Aynı kenar üzerinde ``frac_from``dan ``frac_to``ya doğrudan maliyet (yön izin vermezse inf)."""
    e = int(edge)
    direction = int(graph.edge_direction[e])
    if frac_to >= frac_from:
        return (frac_to - frac_from) * float(graph.edge_cost[e]) if direction >= 0 else INF
    return (frac_from - frac_to) * float(graph.edge_rev_cost[e]) if direction <= 0 else INF


def _augmented(graph, weights, src_entries):
    """Grafa her kaynak için bir sanal düğüm ekler (giriş noktalarına giriş maliyetli kenarlar)."""
    from scipy.sparse import csr_matrix
    n = graph.num_nodes
    rows = [np.repeat(np.arange(n, dtype=np.int64), np.diff(graph.indptr))]
    cols = [graph.adj_node.astype(np.int64)]
    vals = [np.asarray(weights, dtype=np.float64)]
    for k, entries in enumerate(src_entries):
        if not entries:
            continue
        nodes = np.asarray([e[0] for e in entries], dtype=np.int64)
        costs = np.maximum(np.asarray([e[1] for e in entries], dtype=np.float64), _TINY)
        rows.append(np.full(len(nodes), n + k, dtype=np.int64))
        cols.append(nodes)
        vals.append(costs)
    size = n + len(src_entries)
    r = np.concatenate(rows)
    c = np.concatenate(cols)
    w = np.concatenate(vals)
    # Aynı (satır, sütun) için en küçük maliyet kalsın (csr_matrix yinelenenleri toplar).
    order = np.lexsort((w, c, r))
    r, c, w = r[order], c[order], w[order]
    first = np.ones(len(r), dtype=bool)
    first[1:] = (r[1:] != r[:-1]) | (c[1:] != c[:-1])
    return csr_matrix((w[first], (r[first], c[first])), shape=(size, size))


def source_node_costs(graph, weights, src_entries, cutoff=None, cancel=None, progress=None, block=128,
                      predecessors=False):
    """Her kaynaktan (giriş noktası kümesi) bütün düğümlere en küçük maliyet, bloklar hâlinde.

    Üreteç: ``(kaynak dizinleri, maliyet (b, N), öncül (b, N+S) ya da None)`` blokları verir;
    SciPy varsa C Dijkstra (sanal kaynak düğümleriyle), yoksa saf Python yığın. ``cancel``
    her blokta sorulur ve :class:`Cancelled` fırlatır.
    """
    n = graph.num_nodes
    s_count = len(src_entries)
    limit = INF if cutoff is None else float(cutoff)
    if HAS_SCIPY and s_count:
        from scipy.sparse import csgraph
        matrix = _augmented(graph, weights, src_entries)
        for start in range(0, s_count, block):
            if cancel is not None and cancel():
                raise Cancelled()
            if progress is not None:
                progress(start / float(s_count))
            idx = np.arange(start, min(s_count, start + block), dtype=np.int64)
            res = csgraph.dijkstra(matrix, directed=True, indices=n + idx, limit=limit,
                                   return_predecessors=predecessors)
            if predecessors:
                dist, pred = res
                yield idx, dist[:, :n], pred
            else:
                yield idx, res[:, :n], None
        return
    indptr, adj = graph.indptr, graph.adj_node
    w = np.asarray(weights, dtype=np.float64)
    for start in range(0, s_count, block):
        idx = np.arange(start, min(s_count, start + block), dtype=np.int64)
        dist = np.full((len(idx), n), INF)
        pred = np.full((len(idx), n + s_count), -9999, dtype=np.int64) if predecessors else None
        for row, k in enumerate(idx):
            if cancel is not None and cancel():
                raise Cancelled()
            if progress is not None:
                progress(k / float(max(1, s_count)))
            d = dist[row]
            heap = []
            for node, cost in src_entries[k]:
                if cost < d[node] and cost <= limit:
                    d[node] = cost
                    if pred is not None:
                        pred[row, node] = n + k
                    heap.append((cost, node))
            heapq.heapify(heap)
            while heap:
                du, u = heapq.heappop(heap)
                if du > d[u]:
                    continue
                for j in range(indptr[u], indptr[u + 1]):
                    v = adj[j]
                    nd = du + w[j]
                    if nd > limit:
                        continue
                    if nd < d[v]:
                        d[v] = nd
                        if pred is not None:
                            pred[row, v] = u
                        heapq.heappush(heap, (nd, v))
        yield idx, dist, pred


def target_arrays(graph, edges, fracs, snap_costs):
    """Hedef noktaların varış girişleri dizi olarak: düğüm (T, 2) ve maliyet (T, 2), yoksa inf."""
    t_count = len(edges)
    nodes = np.zeros((t_count, 2), dtype=np.int64)
    costs = np.full((t_count, 2), INF)
    for i in range(t_count):
        for k, (node, cost) in enumerate(access_entries(graph, edges[i], fracs[i], snap_costs[i], arrive=True)):
            nodes[i, k] = node
            costs[i, k] = cost
    return nodes, costs


def source_target_costs(graph, weights, sources, targets, cutoff=None, cancel=None, progress=None):
    """Kaynaklardan hedeflere en küçük ağ maliyeti: (S, T) dizi, ulaşılamayan ve sınır ötesi inf.

    ``sources``: her kaynak için [(kenar, kesir, bağlanma maliyeti), ...] erişim noktaları
    (poligon donatının sınır noktaları gibi); ``targets``: hedef başına (kenar, kesir, bağlanma
    maliyeti). Kenar -1 olan nokta ağ dışıdır. Aynı kenar üzerindeki kaynak ve hedef arasındaki
    doğrudan yol da hesaba katılır.
    """
    s_count, t_count = len(sources), len(targets)
    out = np.full((s_count, t_count), INF)
    if s_count == 0 or t_count == 0:
        return out
    src_entries = []
    for access in sources:
        entries = []
        for e, f, c in access:
            entries.extend(access_entries(graph, e, f, c))
        src_entries.append(entries)
    t_edge = np.asarray([t[0] for t in targets], dtype=np.int64)
    t_frac = np.asarray([t[1] for t in targets], dtype=np.float64)
    t_snap = np.asarray([t[2] for t in targets], dtype=np.float64)
    t_nodes, t_costs = target_arrays(graph, t_edge, t_frac, t_snap)
    for idx, dist, _pred in source_node_costs(graph, weights, src_entries, cutoff, cancel, progress):
        block = np.minimum(dist[:, t_nodes[:, 0]] + t_costs[:, 0], dist[:, t_nodes[:, 1]] + t_costs[:, 1])
        out[idx] = block
    by_edge = {}
    for i in range(t_count):
        if t_edge[i] >= 0:
            by_edge.setdefault(int(t_edge[i]), []).append(i)
    for k, access in enumerate(sources):
        for e, f, c in access:
            for i in by_edge.get(int(e), ()):
                direct = c + same_edge_cost(graph, e, f, t_frac[i]) + t_snap[i]
                if direct < out[k, i]:
                    out[k, i] = direct
    out[:, t_edge < 0] = INF
    if cutoff is not None:
        out[out > float(cutoff) * (1.0 + 1e-12)] = INF
    return out


def component_labels(graph):
    """(bileşen etiketi her düğüm için, bileşen sayısı, ana bileşen): ana = toplam uzunluğu en büyük."""
    n = graph.num_nodes
    if n == 0:
        return np.zeros(0, dtype=np.int64), 0, -1
    labels = None
    if HAS_SCIPY:
        from scipy.sparse import csgraph, csr_matrix
        m = csr_matrix((np.ones(len(graph.adj_node)), graph.adj_node, graph.indptr), shape=(n, n))
        count, labels = csgraph.connected_components(m, directed=False)
    if labels is None:
        from .graphs import weak_components
        labels, count = weak_components(graph)
    labels = np.asarray(labels, dtype=np.int64)
    weight = np.bincount(labels[graph.edge_from], weights=graph.edge_len, minlength=int(count))
    return labels, int(count), int(np.argmax(weight)) if len(weight) else -1


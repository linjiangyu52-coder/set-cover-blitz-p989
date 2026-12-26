#!/usr/bin/env python3
"""Exact minimum set cover, least CPU.

Angle: price every element once with a fractional dual packing
(each subset's total price <= 1), so the price of the still-uncovered
elements is a valid lower bound at every node, read off byte tables.
Several priced greedy passes try to close the gap outright; what
remains goes to a branch-and-bound that branches on the rarest
uncovered element, applies forced-set reduction, prunes with the
dual-price and packing bounds, and memoises the cheapest visit to
each uncovered mask.
"""
import os
import sys
sys.setrecursionlimit(10000)
POP = int.bit_count


def solve_one(U, masks_in):
    full = (1 << U) - 1
    masks = list({m for m in masks_in if m})
    union = 0
    for m in masks:
        union |= m
    if union != full:
        return -1
    # drop dominated subsets (subset of another), largest first
    masks.sort(key=lambda m: -POP(m))
    kept = []
    for m in masks:
        for k in kept:
            if m & ~k == 0:
                break
        else:
            kept.append(m)
    masks = kept
    M = len(masks)
    sizes = [POP(m) for m in masks]
    max_size = sizes[0]

    cover = [[] for _ in range(U)]
    for i, m in enumerate(masks):
        mm = m
        while mm:
            b = mm & -mm
            cover[b.bit_length() - 1].append(i)
            mm ^= b
    cover = [tuple(c) for c in cover]
    rarity = [len(c) for c in cover]
    rare_order = sorted(range(U), key=lambda e: rarity[e])

    conflict = [0] * U
    for e in range(U):
        c = 0
        for i in cover[e]:
            c |= masks[i]
        conflict[e] = c

    # fractional dual prices, two pricing orders; bound is the max
    def make_prices(order):
        price = [0.0] * U
        load = [0.0] * M
        for e in order:
            slack = 1.0
            for i in cover[e]:
                s = 1.0 - load[i]
                if s < slack:
                    slack = s
            if slack > 0.0:
                price[e] = slack
                for i in cover[e]:
                    load[i] += slack
        return price

    shuffled = sorted(range(U), key=lambda e: (rarity[e] * 2654435761 + e * 40503) & 0xFFFF)
    price_sets = [make_prices(rare_order), make_prices(shuffled)]
    # byte tables of price sums for O(U/8) bound reads
    tables = []
    for price in price_sets:
        tabs = []
        for shift in range(0, U, 8):
            tab = [0.0] * 256
            for v in range(1, 256):
                b = v & -v
                e = shift + b.bit_length() - 1
                tab[v] = tab[v ^ b] + (price[e] if e < U else 0.0)
            tabs.append((shift, tab))
        tables.append(tabs)

    def price_sum(uncovered):
        best_total = 0.0
        for tabs in tables:
            total = 0.0
            for shift, tab in tabs:
                total += tab[(uncovered >> shift) & 255]
            if total > best_total:
                best_total = total
        return best_total

    def packing_bound(uncovered):
        cand = uncovered
        cnt = 0
        for e in rare_order:
            if (cand >> e) & 1:
                cnt += 1
                cand &= ~conflict[e]
                if not cand:
                    break
        return cnt

    lb = packing_bound(full)
    ps = price_sum(full)
    if ps > lb:
        lb = int(ps + 0.999999)
    cnt_lb = -(-U // max_size)
    if cnt_lb > lb:
        lb = cnt_lb

    # priced greedy passes: plain gain, price-weighted, blended
    def greedy(mode):
        uncovered = full
        used = 0
        while uncovered:
            best_i, best_key = -1, -1.0
            for i, m in enumerate(masks):
                gain_mask = m & uncovered
                if not gain_mask:
                    continue
                if mode == 0:
                    key = POP(gain_mask) + sizes[i] * 0.001
                elif mode == 1:
                    key = price_sum(gain_mask)
                else:
                    key = POP(gain_mask) + price_sum(gain_mask)
                if key > best_key:
                    best_key, best_i = key, i
            uncovered &= ~masks[best_i]
            used += 1
        return used

    ub = greedy(0)
    if ub > lb:
        for mode in (1, 2):
            g = greedy(mode)
            if g < ub:
                ub = g
                if ub == lb:
                    break
    if ub <= lb:
        return ub

    best = [ub]
    seen = {}  # uncovered mask -> cheapest used count reaching it

    def dfs(uncovered, used):
        # forced-set reduction + rarest element scan
        while True:
            if not uncovered:
                if used < best[0]:
                    best[0] = used
                return
            if used + 1 >= best[0] and POP(uncovered) > max_size:
                return
            forced = -1
            rarest_opts = None
            rarest_len = 999
            mm = uncovered
            while mm:
                b = mm & -mm
                e = b.bit_length() - 1
                opts = [i for i in cover[e] if masks[i] & uncovered]
                n_opts = len(opts)
                if n_opts == 1:
                    forced = opts[0]
                    break
                if n_opts < rarest_len:
                    rarest_len = n_opts
                    rarest_opts = opts
                mm ^= b
            if forced >= 0:
                uncovered &= ~masks[forced]
                used += 1
                if used >= best[0]:
                    return
                continue
            break
        if not uncovered:
            if used < best[0]:
                best[0] = used
            return
        prev = seen.get(uncovered)
        if prev is not None and prev <= used:
            return
        seen[uncovered] = used
        room = best[0] - used  # must cover in < room sets to improve
        if POP(uncovered) > (room - 1) * max_size:
            return
        if price_sum(uncovered) > room - 1 + 1e-9:
            return
        if packing_bound(uncovered) >= room:
            return
        # candidates by decreasing gain; drop gain-dominated ones
        gains = sorted(((POP(masks[i] & uncovered), i) for i in rarest_opts),
                       reverse=True)
        tried = []
        for _, i in gains:
            gain_mask = masks[i] & uncovered
            if any(gain_mask & ~t == 0 for t in tried):
                continue
            tried.append(gain_mask)
            dfs(uncovered & ~masks[i], used + 1)
            if best[0] == lb:
                return

    dfs(full, 0)
    return best[0]


def run_batch(raw):
    data = list(map(int, raw.split()))
    if not data:
        return ""
    t = data[0]
    pos = 1
    out = []
    for _ in range(t):
        if pos + 1 >= len(data):
            break
        U, M = data[pos], data[pos + 1]
        pos += 2
        masks = []
        for _ in range(M):
            k = data[pos]
            pos += 1
            mask = 0
            for j in range(k):
                mask |= 1 << data[pos + j]
            pos += k
            masks.append(mask)
        out.append(str(solve_one(U, masks)))
    return "\n".join(out) + ("\n" if out else "")


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = []
    if os.path.isdir(in_dir):
        names = sorted(n for n in os.listdir(in_dir) if n.endswith(".in"))
    if names:
        os.makedirs(out_dir, exist_ok=True)
        for name in names:
            with open(os.path.join(in_dir, name), "rb") as f:
                result = run_batch(f.read())
            with open(os.path.join(out_dir, name[:-3] + ".out"), "w") as f:
                f.write(result)
    else:
        sys.stdout.write(run_batch(sys.stdin.buffer.read()))


if __name__ == "__main__":
    main()

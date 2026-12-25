"""Unique, data-driven sections for model pages. Every number comes from the caller; nothing is invented."""
import math


def closest_rivals(mid, tracked, models, stats, jth, n=2):
    """Two tracked models nearest in stated hashrate and power, preferring a similar class."""
    me = models[mid]
    scored = []
    for other in tracked:
        if other == mid or other not in models:
            continue
        om = models[other]
        dh = abs(math.log(max(me["hashrate_ths"], 0.05)) - math.log(max(om["hashrate_ths"], 0.05)))
        dw = abs(math.log(max(me["watts"], 1)) - math.log(max(om["watts"], 1)))
        score = dh + 0.45 * dw
        if (me.get("category") or "") != (om.get("category") or ""):
            score += 0.35
        scored.append((score, other))
    scored.sort()
    return [m for _, m in scored[:n]]


def _price(stats, mid, usd):
    best = stats[mid].get("best")
    if best and usd(best) is not None:
        return usd(best)
    low = stats[mid].get("low_any")
    if low and usd(low) is not None:
        return usd(low)
    return None


def history_highlights(rows):
    """rows: iterable of (day, price_usd, in_stock) from SQLite, oldest first."""
    pts = [(d, p, bool(s)) for d, p, s in rows if p is not None]
    if not pts:
        return None
    instock = [p for _, p, s in pts if s]
    pool = instock or [p for _, p, _ in pts]
    return dict(first=pts[0][0], last=pts[-1][0], lo=min(pool), hi=max(pool), latest=pts[-1][1],
                n=len(pts), in_stock_days=sum(1 for *_, s in pts if s), used_instock=bool(instock))


def _cmp_link(mid, rid, built_pairs, compare_url):
    for a, b in built_pairs:
        if {a, b} == {mid, rid}:
            return f' <a href="{compare_url(a, b)}">Side-by-side page</a>.'
    return ""


def unique_html(mid, *, models, stats, short, tracked, noise, jth, usd, money, esc,
                compare_url, built_pairs, history, axeos_note, solar_href, heat_href, who=""):
    m = models[mid]
    name = short[mid]
    rivals = closest_rivals(mid, tracked, models, stats, jth)
    price = _price(stats, mid, usd)
    parts = [f'<section aria-labelledby="h-fit"><h2 id="h-fit">{esc(name)}: fit, rivals, and price log</h2>']
    if who:
        parts.append(f"<p>{esc(name)} buyers are usually looking for this: {esc(who)}</p>")
    price_bit = f" The price a shopper can use right now is {money(price)}." if price else " No current shopper price is available."
    parts.append(
        f"<p>On the sellers' figures, {esc(name)} is about {m['hashrate_ths']:g} TH/s at {m['watts']:g} W, "
        f"or {jth(mid):.1f} J/TH.{price_bit} Year-round 24/7 draw is about {m['watts'] * 24 * 365 / 1000:,.0f} kWh. "
        f"Those are listing specs, not a measurement from our bench.</p>"
    )

    skip = []
    for rid in rivals:
        rp = _price(stats, rid, usd)
        rname = short[rid]
        if price and rp and rp + 1 < price and models[rid]["hashrate_ths"] >= m["hashrate_ths"] * 0.9:
            skip.append(f"{rname} is cheaper today ({money(rp)} against {money(price)}) with similar stated hashrate")
        elif jth(rid) + 0.4 < jth(mid) and models[rid]["hashrate_ths"] >= m["hashrate_ths"] * 0.8:
            skip.append(f"{rname} needs fewer joules per TH/s ({jth(rid):.1f} against {jth(mid):.1f})")
    if m["watts"] >= 500:
        skip.append(f"{name} draws {m['watts']:g} W, so it is a poor fit if you only want a quiet desk miner")
    elif m["watts"] <= 30 and m["hashrate_ths"] < 2:
        skip.append(f"{name} is a {m['watts']:g} W desk miner, so skip it if you need room heat or larger pool payouts")
    if skip:
        parts.append(f"<p>Skip {esc(name)} when " + "; or when ".join(skip[:3]) + ".</p>")

    if rivals:
        parts.append(f"<h3>{esc(name)} against {esc(short[rivals[0]])}"
                     + (f" and {esc(short[rivals[1]])}" if len(rivals) > 1 else "") + "</h3>")
        parts.append(
            f"<p>The nearest tracked machines by stated hashrate and watts are "
            + " and ".join(f'<a href="/models/{r}/">{esc(short[r])}</a>' for r in rivals)
            + f". That is a data neighbour list for {esc(name)}, not a lab ranking.</p><ul>"
        )
        for rid in rivals:
            rm = models[rid]
            rp = _price(stats, rid, usd)
            bits = [f"{rm['hashrate_ths']:g} TH/s", f"{rm['watts']:g} W", f"{jth(rid):.1f} J/TH"]
            if price and rp:
                delta = rp - price
                if abs(delta) < 1:
                    bits.append(f"about the same price as {name}")
                elif delta > 0:
                    bits.append(f"{money(delta)} more than {name}")
                else:
                    bits.append(f"{money(-delta)} less than {name}")
            if mid in noise and rid in noise:
                bits.append(f"noise {noise[rid][1]}")
            elif rid in noise:
                bits.append(f"published noise {noise[rid][1]}, while {name} has no published figure")
            parts.append(
                f"<li><a href=\"/models/{rid}/\">{esc(short[rid])}</a> sits at " + ", ".join(bits) + "."
                + _cmp_link(mid, rid, built_pairs, compare_url) + "</li>"
            )
        parts.append("</ul>")

    hist = history_highlights(history or [])
    if hist:
        kind = "in-stock " if hist["used_instock"] else ""
        move = ("holds the low already logged" if abs(hist["latest"] - hist["lo"]) < 0.02
                else f"is {money(hist['latest'])} against a logged low of {money(hist['lo'])}")
        parts.append(
            f"<h3>{esc(name)} in the SQLite price log</h3>"
            f"<p>From {esc(hist['first'])} through {esc(hist['last'])}, the log has {hist['n']} daily rows for {esc(name)}. "
            f"The lowest {kind}dollar figure is {money(hist['lo'])} and the highest is {money(hist['hi'])}. "
            f"The latest row {move}. Stock was marked in on {hist['in_stock_days']} of those {hist['n']} days. "
            f"Converted euro or Canadian prices can move when the exchange rate moves, even if the shop price did not.</p>"
        )

    parts.append(f"<h3>Running {esc(name)}</h3><ul>")
    if axeos_note:
        parts.append(f"<li>{axeos_note}</li>")
    if mid in noise:
        parts.append(f"<li>{esc(name)} noise, as stated by {esc(noise[mid][2])}: {esc(noise[mid][1])}.</li>")
    else:
        parts.append(f"<li>No tracked shop publishes a decibel figure for {esc(name)}, so this page does not invent one.</li>")
    if m["watts"] <= 150:
        parts.append(
            f'<li>{esc(name)} draws about {m["watts"]:g} W, small enough that '
            f'<a href="{solar_href}">solar can power a Bitcoin miner</a> of this size on one panel in the guide\'s example.</li>'
        )
    if m.get("category") == "home" or m["watts"] >= 300:
        parts.append(
            f'<li>{esc(name)} heat follows its {m["watts"]:g} W draw. Size the room with the '
            f'<a href="{heat_href}">heat calculator</a>.</li>'
        )
    parts.append("</ul>")

    extra = {
        "bitaxe-gamma": [("/models/bitaxe-gt-801/", "Bitaxe GT 801"), ("/models/nerdqaxe-pp/", "NerdQaxe++"),
                         ("/models/nerdaxe-gaia/", "Nerdaxe Gaia"), ("/compare/bitaxe-gamma-vs-bitaxe-gt-801/", "Gamma vs GT 801"),
                         ("/models/nmqaxe-nexus/", "NMQAxe++ Nexus")],
        "nerdaxe-gaia": [("/compare/nerdqaxe-pp-vs-nerdaxe-gaia/", "NerdQaxe++ vs Nerdaxe Gaia"), ("/models/nerdqaxe-pp/", "NerdQaxe++")],
        "nerdqaxe-pp": [("/models/nerdaxe-gaia/", "Nerdaxe Gaia"), ("/compare/nerdqaxe-pp-vs-nerdaxe-gaia/", "NerdQaxe++ vs Gaia"),
                        ("/models/bitaxe-gt-801/", "Bitaxe GT 801")],
    }.get(mid)
    if extra:
        parts.append("<p>" + esc(name) + " readers often open " + " · ".join(f'<a href="{h}">{esc(t)}</a>' for h, t in extra) + ".</p>")
    parts.append("</section>")
    return "".join(parts)

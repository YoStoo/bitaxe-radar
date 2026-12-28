"""Public /shops/ directory and per-shop info pages.

Slugs are stable, hyphenated names. Facts come only from SELLER_FACTS and
SELLER_COPY already stored in build_site.py. Nothing here invents a warranty,
return window, or shipping price.
"""

# seller id in latest.json -> URL slug under /shops/
SHOP_SLUGS = {
    "bitcoinmerch": "bitcoin-merch",
    "solosatoshi": "solo-satoshi",
    "bitaxede": "bitaxe-de",
    "powermining": "power-mining",
    "altair": "altair",
    "heatbit": "heatbit",
    "braiins": "braiins",
    "dtv": "dtv",
    "futurebit": "futurebit",
    "nmminer": "nmminer",
    "dcentral": "d-central",
    "projecthash": "project-hash",
}

SLUG_TO_SID = {slug: sid for sid, slug in SHOP_SLUGS.items()}


def slug_for(sid):
    return SHOP_SLUGS.get(sid)


def sid_for(slug):
    return SLUG_TO_SID.get(slug)


def shop_path(sid):
    slug = slug_for(sid)
    return f"/shops/{slug}/" if slug else None


def shop_info_link(sid):
    """Muted Shop info link for a price-table row. Empty if the shop has no slug."""
    path = shop_path(sid)
    if not path:
        return ""
    return f'<a class="shop-info" href="{path}">Shop info</a>'

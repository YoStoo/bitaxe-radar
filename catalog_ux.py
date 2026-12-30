"""Buyer-facing catalog helpers: shipping notes, outlet class, noise class, variant families.

Shipping dollar amounts are never invented. Notes use only facts already stored in
SELLER_FACTS / seller copy (ships-from, EU-only delivery, Canada import caveat).
"""

# US 120 V 15 A household outlet: the site's documented threshold is 1,500 W.
# Heatbit Maxi is stated at 1,500 W and stays in the 120 V bucket. Avalon Q at
# 1,674 W is the tracked miner that needs a 240 V circuit.
OUTLET_120V_MAX_W = 1500

# Noise buckets from the maker/seller stated dB already in NOISE.
# Whisper: fanless (0 dB) or 30 dB and under. Quiet: 31–45 dB. Loud: above 45 dB.
NOISE_WHISPER_MAX = 30
NOISE_QUIET_MAX = 45

# Distinct hashrate / hardware families. A family is shown only when 2+ members
# are live on the site. Single-model pages get a hashrate badge, not a switcher.
VARIANT_FAMILIES = [
    ("Bitaxe Gamma", ["bitaxe-gamma", "bitaxe-gamma-duo", "bitaxe-gt-801", "bitaxe-gamma-hex"]),
    ("Bitaxe Supra", ["bitaxe-supra", "supra-hex-701", "bitaxe-702"]),
    ("Nerdaxe", ["nerdaxe-gamma", "nerdaxe-gaia", "nerdaxe-gaia-copper-pro"]),
    ("NerdQaxe", ["nerdqaxe-pp", "nerdqx", "nerdoctaxe"]),
    ("Avalon", ["avalon-nano-3s", "avalon-mini-3", "avalon-q"]),
    ("Heatbit", ["heatbit-bitair", "heatbit-canvas", "heatbit-trio", "heatbit-maxi", "heatbit-bitwater"]),
    ("Hammer", ["hammer-bc01", "hammer-thor-x1", "hammer-bc04", "hammer-thor-p2", "hammer-bc08"]),
    ("GekkoScience", ["gekko-terminus-a2x", "gekko-kbox-22", "gekko-kbeast-50"]),
]

# Extra shipping caveats already written in seller copy. No dollar amounts.
SHIP_CAVEAT = {
    "dcentral": "US import costs may apply",
    "bitaxede": "EU delivery only",
    "powermining": "ships to the US and Canada",
}


def outlet_watts(model):
    """Peak draw used for the outlet check: mining watts, or heater-mode watts when higher."""
    watts = float(model.get("watts") or 0)
    heat = model.get("heat_watts")
    if heat is not None:
        watts = max(watts, float(heat))
    return watts


def outlet_kind(model):
    """'120' if the miner fits a normal US 120 V 15 A outlet, else '240'."""
    return "120" if outlet_watts(model) <= OUTLET_120V_MAX_W else "240"


def outlet_label(model):
    kind = outlet_kind(model)
    if kind == "120":
        return "120V wall outlet"
    return "240V circuit"


def noise_class(db):
    """Map a stated max dB (or None) to whisper / quiet / loud / ''."""
    if db is None or db == "":
        return ""
    db = float(db)
    if db <= NOISE_WHISPER_MAX:
        return "whisper"
    if db <= NOISE_QUIET_MAX:
        return "quiet"
    return "loud"


def noise_label(cls):
    return {"whisper": "Whisper", "quiet": "Quiet", "loud": "Loud"}.get(cls, "Noise not published")


def ships_from(sid, seller_facts):
    facts = seller_facts.get(sid) or {}
    return facts.get("ships") or None


def shipping_note(sid):
    """Always a verified, non-invented shipping note. Never a dollar amount."""
    extra = SHIP_CAVEAT.get(sid)
    base = "+ shipping (varies by region)"
    return f"{base}; {extra}" if extra else base


def family_for(mid):
    for name, members in VARIANT_FAMILIES:
        if mid in members:
            return name, members
    return None, []


def psu_note(mid, psu_specs, model=None, short=False):
    """Verified PSU line, or the honest unknown fallback."""
    spec = (psu_specs or {}).get(mid)
    if spec:
        inp, conn, supply, extra = spec
        if short:
            return f"{inp}, {conn}"
        bits = [x for x in (inp, conn, supply) if x]
        text = ", ".join(bits)
        if extra:
            text += ". " + extra
        return text
    note = ((model or {}).get("note") or "")
    low = note.lower()
    if "power supply" in low or "psu" in low or "usb-c" in low:
        return note if not short else "See listing for power supply"
    return "Check shop listing for PSU"


def setup_note(mid, axeos_ids=()):
    if mid == "heatbit-bitwater":
        return "Follow the maker's water-heater install steps"
    if mid in axeos_ids or mid.startswith(("bitaxe-", "nerdaxe-", "nerdq", "nerdoctaxe", "nmqaxe", "supra-hex")):
        return "Wi-Fi web UI setup"
    return "Wi-Fi setup, then paste your Bitcoin address"


def live_siblings(mid, live_ids):
    name, members = family_for(mid)
    live = [m for m in members if m in live_ids]
    if len(live) < 2:
        return name, []
    return name, live

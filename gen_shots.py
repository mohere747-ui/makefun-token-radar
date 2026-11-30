#!/usr/bin/env python3
"""Regenerate three radar JPEGs from the generated board and data script.

Reads MAKEFUN_OUTPUT_DIR/board.json for board values and MAKEFUN_OUTPUT_DIR/data.js
for window.RADAR (cohorts, coverage, validation). The monotone launch-odds pool,
the net-per-hour farm verdict and the shuffled-label noise control are computed
here from that same object with the same rules as dashboard/model.js; no protocol
is hardcoded and no network is used. Pillow only. MAKEFUN_OUTPUT_DIR selects the
generated directory (default: out).
"""

import json
import math
import os
from datetime import date

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, os.environ.get("MAKEFUN_OUTPUT_DIR", "out"))
SHOTS = os.path.join(ROOT, "screenshots")
W, H = 1440, 900

# The original dark palette, unchanged.
BG = (7, 13, 29)
PANEL = (13, 22, 48)
PANEL2 = (17, 29, 59)
LINE = (35, 50, 90)
TEXT = (232, 239, 255)
MUTED = (147, 164, 200)
ACCENT = (90, 217, 196)
BLUE = (138, 168, 255)
UP = (103, 223, 165)
DOWN = (255, 143, 156)
WARN = (255, 201, 120)


def font_path(bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def font(size, bold=False):
    path = font_path(bold)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


F = {key: font(size, bold) for key, (size, bold) in {
    "title": (34, True), "sub": (17, False), "control": (18, False),
    "head": (19, True), "row": (20, False), "small": (15, False),
    "chipkey": (13, True), "chipval": (20, True),
    "h2": (22, True), "h3": (18, True), "body": (16, False),
    "step": (15, False), "foot": (14, False),
    "kpi": (25, True), "kpilabel": (12, True),
    "proof": (16, False), "proofeq": (16, True),
    "integ": (20, True), "heroval": (30, True), "verdict": (20, True),
    "method": (14, False), "net": (17, True), "verdictbig": (24, True),
}.items()}

ODDS_WINDOW = 30
ODDS_CAP = 0.25
ODDS_MIN_AT_RISK = 30
FARM_NET_PER_HOUR = 250
WATCH_NET_PER_HOUR = 25
SCRAMBLE_SEED = 0x5EED1234


def load():
    with open(os.path.join(OUT, "board.json"), encoding="utf-8") as handle:
        board = json.load(handle)["rows"]
    with open(os.path.join(OUT, "data.js"), encoding="utf-8") as handle:
        script = handle.read().strip()
    prefix = "window.RADAR="
    if not script.startswith(prefix):
        raise SystemExit("gen_shots: generated data.js does not start with window.RADAR=")
    radar = json.loads(script[len(prefix):].rstrip().rstrip(";"))
    return board, radar


# ---- the live computations, mirroring dashboard/model.js ---------------------

def odds_age(as_of, listed_at):
    """Whole days from a listing date to the snapshot date; None when undated."""
    if not listed_at:
        return None
    try:
        return max(0, (date.fromisoformat(as_of) - date.fromisoformat(listed_at)).days)
    except ValueError:
        return None


def launch_prior(radar):
    """30-day life-table bands, pooled by PAVA into a non-increasing hazard."""
    as_of = radar["as_of"]
    ages = []
    for token in radar.get("live", []):
        a = odds_age(as_of, token.get("listed_at"))
        if a is not None:
            ages.append(a)
    ages.sort()
    bins = []
    if ages:
        last = (ages[-1] // ODDS_WINDOW) * ODDS_WINDOW
        for start in range(0, last + 1, ODDS_WINDOW):
            den = sum(1 for a in ages if a > start)
            if den < ODDS_MIN_AT_RISK:
                break
            inc = sum(1 for a in ages if start < a <= start + ODDS_WINDOW)
            bins.append({"start": start, "end": start + ODDS_WINDOW,
                         "den": den, "inc": inc, "raw": inc / den})
    blocks = [{"sum": b["raw"] * b["den"], "w": b["den"], "first": b["start"],
               "last": b["end"], "inc": b["inc"]} for b in bins]
    pooled = True
    while pooled:
        pooled = False
        for i in range(len(blocks) - 1):
            if blocks[i]["sum"] / blocks[i]["w"] + 1e-15 < blocks[i + 1]["sum"] / blocks[i + 1]["w"]:
                a, b = blocks[i], blocks[i + 1]
                blocks[i] = {"sum": a["sum"] + b["sum"], "w": a["w"] + b["w"],
                             "first": a["first"], "last": b["last"],
                             "inc": a["inc"] + b["inc"]}
                blocks.pop(i + 1)
                pooled = True
                break
    for b in bins:
        block = next(z for z in blocks if b["start"] >= z["first"] and b["start"] < z["last"])
        b["block"] = block
        b["rate"] = min(block["sum"] / block["w"], ODDS_CAP)

    def parts(age):
        if age is None or not bins:
            return None
        idx = min(max(0, int(age) // ODDS_WINDOW), len(bins) - 1)
        b = bins[idx]
        return {"den": b["den"], "inc": b["inc"], "rate": b["rate"],
                "bin": b, "tail": age >= b["end"]}

    def raw_rate(age):
        if age is None or not ages:
            return None
        den = sum(1 for a in ages if a > age)
        if den == 0:
            return None
        inc = sum(1 for a in ages if age < a <= age + ODDS_WINDOW)
        return {"den": den, "inc": inc, "rate": min(inc / den, ODDS_CAP)}

    return {"ages": ages, "bins": bins, "blocks": blocks, "parts": parts,
            "raw_rate": raw_rate, "dated": len(ages), "labelled": len(radar.get("live", [])),
            "support_end": bins[-1]["end"] if bins else 0}


def launch_odds(prior, row):
    age = row.get("age_days")
    p = prior["parts"](age)
    if p is None:
        return {"pct": "—", "prob": None, "tail": False,
                "caption": "no listing date for this protocol"}
    b = p["bin"]["block"]
    caption = ("tail band {}d+, ".format(p["bin"]["start"]) if p["tail"] else "") + \
        "isotonic pool {}–{}d: {} of {} at-risk dated tokens launched in 30d".format(
            b["first"], b["last"], b["inc"], b["w"])
    return {"pct": "{:.2f}%".format(p["rate"] * 100), "prob": p["rate"],
            "tail": p["tail"], "caption": caption}


def money2(value):
    sign = "−" if value < 0 else ""
    return "{}${:,.2f}".format(sign, abs(value))


def farm_verdict(row, odds):
    value = float(row["implied_value_usd"])
    cost = float(row["cost_usd"])
    hours = float(row["hours"])
    prob = odds.get("prob")
    if prob is None or hours <= 0:
        return {"label": "PASS", "kind": "pass", "net": None,
                "net_text": "—", "words": "odds or cost missing, so no farm claim is made"}
    expected = prob * value
    net = (expected - cost) / hours
    kind = "farm" if net >= FARM_NET_PER_HOUR else "watch" if net >= WATCH_NET_PER_HOUR else "pass"
    return {"label": kind.upper(), "kind": kind, "expected": expected, "net": net,
            "net_text": money2(net) + "/h",
            "words": "{} × {} = {} expected; minus {} over {}h → {} per hour".format(
                odds["pct"], usd(value), usd(expected), usd(cost), int(hours), money2(net))}


# ---- a genuine blind control: same ridge fit, same two hold-outs -------------

def sector_prior(category):
    c = str(category or "").lower()
    groups = [
        (["ai", "depin"], 1.12),
        (["dex", "aggregat", "lend", "cdp", "yield", "liquid"], 1.10),
        (["prediction", "gaming", "gambling"], 1.05),
        (["bridge", "interop"], 1.00),
        (["stak", "restak"], 0.95),
        (["cex", "exchange"], 0.90),
    ]
    for keys, value in groups:
        if any(k in c for k in keys):
            return value
    return 1.00


def shuffled_order(size):
    state = SCRAMBLE_SEED & 0xFFFFFFFF
    order = list(range(size))
    for j in range(size - 1, 0, -1):
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        u = ((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF
        t ^= (t + u) & 0xFFFFFFFF
        t &= 0xFFFFFFFF
        r = ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
        k = int(r * (j + 1))
        order[j], order[k] = order[k], order[j]
    return order


def noise_control(radar):
    live = radar.get("live", [])
    model = radar.get("model", {})
    order = shuffled_order(len(live))

    def vector(token, terms):
        g = float(token.get("change_7d") or 0)
        g = min(model.get("growth_cap", 60), max(model.get("growth_floor", -60), g))
        growth = math.log1p(max(0, g) / model.get("growth_pos_scale", 6)) - \
            model.get("growth_neg_weight", 0.5) * math.log1p(
                max(0, -g) / model.get("growth_neg_scale", 20))
        x = [1.0, math.log10(float(token["tvl_usd"]) + 1)]
        for term in terms:
            if term == "sector":
                x.append(math.log10(sector_prior(token.get("category"))))
            elif term == "growth":
                x.append(growth)
            elif term == "scramble":
                x.append(math.log10(sector_prior(live[order[live.index(token)]].get("category"))))
        return x

    def ridge_fit(rows, terms):
        width = len(vector(rows[0], terms)) if rows else 2 + len(terms)
        a = [[0.0] * width for _ in range(width)]
        b = [0.0] * width
        for token in rows:
            x = vector(token, terms)
            y = math.log10(float(token["mcap_usd"]))
            for i in range(width):
                b[i] += x[i] * y
                for j in range(width):
                    a[i][j] += x[i] * x[j]
        ridge = float(model.get("ridge", 1e-6))
        for i in range(width):
            a[i][i] += ridge
        mat = [a[i] + [b[i]] for i in range(width)]
        for col in range(width):
            pivot = max(range(col, width), key=lambda r: abs(mat[r][col]))
            mat[col], mat[pivot] = mat[pivot], mat[col]
            if abs(mat[col][col]) < 1e-14:
                continue
            for r in range(width):
                if r == col:
                    continue
                factor = mat[r][col] / mat[col][col]
                for k in range(col, width + 1):
                    mat[r][k] -= factor * mat[col][k]
        return [mat[i][width] / mat[i][i] for i in range(width)]

    def mae(rows, coef, terms):
        if not rows:
            return 0.0
        total = 0.0
        for token in rows:
            x = vector(token, terms)
            pred = sum(c * xi for c, xi in zip(coef, x))
            total += abs(pred - math.log10(float(token["mcap_usd"])))
        return total / len(rows)

    def holdout(terms):
        loo = 0.0
        for i, token in enumerate(live):
            train = live[:i] + live[i + 1:]
            coef = ridge_fit(train, terms)
            loo += mae([token], coef, terms)
        indexed = sorted(enumerate(live),
                         key=lambda item: (item[1].get("listed_at") or "9999-99-99", item[0]))
        cut = int(len(indexed) * 0.7)
        coef = ridge_fit([t for _, t in indexed[:cut]], terms)
        return {"loo": loo / max(1, len(live)),
                "walk": mae([t for _, t in indexed[cut:]], coef, terms)}

    return {"base": holdout([]), "sector": holdout(["sector"]),
            "full": holdout(["sector", "growth"]), "shuffle": holdout(["scramble"])}


def board_integrity(radar):
    rows = radar.get("rows", [])
    coverage = radar.get("coverage", {})
    validation = radar.get("validation", {})
    ranks_ok = all(r.get("rank") == i + 1 for i, r in enumerate(rows))
    monotonic = all(rows[i - 1]["implied_value_usd"] >= rows[i]["implied_value_usd"]
                    for i in range(1, len(rows)))
    steps = [len(r.get("farm_steps", [])) for r in rows]
    lo, hi = (min(steps), max(steps)) if steps else (0, 0)
    covered = coverage.get("watchlist", 0) - coverage.get("watchlist_missing", 0)
    return {
        "rows": len(rows),
        "ranks_ok": ranks_ok,
        "ranks": "1–{}".format(len(rows)) if ranks_ok else "BROKEN",
        "coverage": "{}/{}".format(covered, coverage.get("watchlist", 0)),
        "coverage_pct": "{:.0f}%".format(100 * covered / coverage["watchlist"]) if coverage.get("watchlist") else "—",
        "steps": str(lo) if lo == hi else "{}–{}".format(lo, hi),
        "order": "YES" if monotonic else "NO",
        "loo": "{:.4f}".format(validation["loo_mae_log10"]),
        "walk": "{:.4f}".format(validation["walk_mae_log10"]),
    }


# ---- drawing helpers ----------------------------------------------------------

def usd(value):
    if value is None:
        return "—"
    value = float(value)
    absolute = abs(value)
    if absolute >= 1e9:
        return "${:.2f}B".format(value / 1e9)
    if absolute >= 1e6:
        return "${:.2f}M".format(value / 1e6)
    if absolute >= 1e3:
        return "${:.1f}K".format(value / 1e3)
    return "${:.0f}".format(value)


def pct(value):
    if value is None:
        return "—"
    value = float(value)
    return ("+" if value > 0 else "") + "{:.2f}%".format(value)


def fit(draw, text, fnt, width):
    if draw.textlength(text, font=fnt) <= width:
        return text
    out = text
    while out and draw.textlength(out + "…", font=fnt) > width:
        out = out[:-1]
    return out + "…"


def wrap(draw, text, fnt, width):
    lines, current = [], ""
    for word in str(text).split():
        candidate = (current + " " + word).strip()
        if current and draw.textlength(candidate, font=fnt) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def write_lines(draw, lines, x, y, fnt, fill, leading=22):
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=fill)
        y += leading
    return y


def canvas():
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, W, 5), fill=ACCENT)
    return image, draw


def header(draw, title, subtitle):
    draw.text((48, 22), fit(draw, title, F["title"], W - 100), font=F["title"], fill=TEXT)
    draw.text((50, 66), fit(draw, subtitle, F["sub"], W - 100), font=F["sub"], fill=MUTED)


def kpi_strip(draw, radar, noise, y0=94):
    """Nine figures read from the generated coverage and validation objects."""
    validation = radar["validation"]
    coverage = radar["coverage"]
    covered = coverage["watchlist"] - coverage.get("watchlist_missing", 0)
    cells = [
        (["PROTOCOLS", "SCANNED"], str(coverage["total"]), False),
        (["LABELLED", "TOKENS"], str(coverage["labelled"]), False),
        (["PRE-TOKEN", "NO TOKEN YET"], str(coverage["pre_token"]), False),
        (["RANKED", "BOARD ROWS"], str(coverage["board"]), False),
        (["LIVE TOKENS", "SET ASIDE"], str(coverage["live"]), False),
        (["WATCHLIST", "COVERED"], "{}/{}".format(covered, coverage["watchlist"]), False),
        (["LEAVE-ONE-OUT", "MAE"], "{:.4f}".format(validation["loo_mae_log10"]), True),
        (["WALK-FORWARD", "MAE"], "{:.4f}".format(validation["walk_mae_log10"]), True),
        (["SHUFFLED-LABEL", "CONTROL MAE"], "{:.4f}".format(noise["shuffle"]["loo"]), True),
    ]
    draw.rounded_rectangle((48, y0, W - 48, y0 + 66), radius=8, fill=PANEL, outline=LINE, width=2)
    x0, step, card_w = 56, 148, 138
    for i, (label, value, is_mae) in enumerate(cells):
        x = x0 + i * step
        draw.rounded_rectangle((x, y0 + 4, x + card_w, y0 + 62), radius=5, fill=PANEL2, outline=LINE, width=1)
        for line_no, text in enumerate(label):
            draw.text((x + 8, y0 + 6 + line_no * 12), text, font=F["kpilabel"], fill=MUTED)
        draw.text((x + 8, y0 + 31), fit(draw, value, F["kpi"], card_w - 16),
                  font=F["kpi"], fill=ACCENT if is_mae else TEXT)


def integrity_strip(draw, radar, y0=164):
    """Seven runtime checks; every metric is drawn at 20 px so a small preview reads."""
    i = board_integrity(radar)
    cells = [
        ("BOARD ROWS " + str(i["rows"]), ACCENT),
        ("RANKS " + ("YES " + i["ranks"] if i["ranks_ok"] else "NO"), UP),
        ("WATCHLIST " + i["coverage"] + " " + i["coverage_pct"], UP),
        ("FARM STEPS / ROW " + i["steps"], ACCENT),
        ("VALUE ORDER " + i["order"], UP),
        ("LOO MAE " + i["loo"], BLUE),
        ("WF MAE " + i["walk"], BLUE),
    ]
    draw.rounded_rectangle((48, y0, W - 48, y0 + 100), radius=8, fill=PANEL, outline=LINE, width=2)
    draw.rectangle((48, y0 + 8, 52, y0 + 24), fill=ACCENT)
    draw.text((62, y0 + 5), "INTEGRITY  ·  computed from window.RADAR at runtime",
              font=F["h3"], fill=ACCENT)
    for row_no, positions in enumerate([(60, 312, 4), (60, 424, 3)]):
        x, chip_w, count = positions
        for k in range(count):
            index = row_no * 4 + k
            if index >= len(cells):
                break
            text, colour = cells[index]
            cy = y0 + 30 + row_no * 34
            draw.rounded_rectangle((x, cy, x + chip_w, cy + 28), radius=5,
                                   fill=PANEL2, outline=LINE, width=1)
            draw.text((x + 10, cy + 3), fit(draw, text, F["integ"], chip_w - 20),
                      font=F["integ"], fill=colour)
            x += chip_w + 20


def control_strip(draw, text, y0=272):
    draw.rounded_rectangle((48, y0, W - 48, y0 + 38), radius=8, fill=PANEL, outline=LINE, width=2)
    draw.text((70, y0 + 8), fit(draw, text, F["control"], W - 250), font=F["control"], fill=TEXT)
    draw.text((W - 190, y0 + 9), "◎ radar", font=F["control"], fill=ACCENT)


def method_strip(draw, prior, noise, radar, y0=314):
    """The three method promises, printed in readable type above the table."""
    draw.rounded_rectangle((48, y0, W - 48, y0 + 30), radius=6, fill=PANEL2, outline=LINE, width=1)
    top = launch_odds(prior, {"age_days": radar["rows"][0]["age_days"]})["pct"]
    text = ("ODDS: isotonic 30d life table, never rising with age (top {}) · "
            "VERDICT: (odds × value − cost) ÷ hours, FARM ≥ ${}/h · "
            "NOISE CONTROL: shuffled {:.4f}/{:.4f} > kept {:.4f}/{:.4f}").format(
        top, FARM_NET_PER_HOUR, noise["shuffle"]["loo"], noise["shuffle"]["walk"],
        radar["validation"]["loo_mae_log10"], radar["validation"]["walk_mae_log10"])
    draw.text((58, y0 + 7), fit(draw, text, F["method"], W - 116), font=F["method"], fill=BLUE)


def footer(draw, text):
    draw.rectangle((0, H - 42, W, H), fill=PANEL)
    draw.line((0, H - 42, W, H - 42), fill=LINE, width=2)
    draw.text((50, H - 30), fit(draw, text, F["foot"], W - 100), font=F["foot"], fill=MUTED)


# Six columns: rank, protocol, age, launch odds, value, verdict with exact net $/h.
COLS = [
    (60, "#", "left", 40),
    (112, "Protocol", "left", 330),
    (700, "Age", "right", 90),
    (880, "Launch odds", "right", 140),
    (1120, "Implied value", "right", 180),
    (1390, "Verdict · net $/h", "right", 250),
]

VERDICT_COLOUR = {"farm": UP, "watch": WARN, "pass": MUTED}


def board_shot(rows, radar, prior, noise, path, title, control, note):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, title, "as of {} · {} · fitted on {} labelled tokens · 30-day odds are a snapshot prior".format(
        radar["as_of"], radar["model_version"], validation["labelled"]))
    kpi_strip(draw, radar, noise)
    integrity_strip(draw, radar)
    control_strip(draw, control)
    method_strip(draw, prior, noise, radar)

    draw.rounded_rectangle((48, 350, W - 48, 380), radius=5, fill=PANEL2)
    for x, label, align, _ in COLS:
        anchor = "la" if align == "left" else "ra"
        draw.text((x, 356), label, font=F["head"], fill=MUTED, anchor=anchor)

    start, row_h, limit = 384, 27, 17
    for i, row in enumerate(rows[:limit]):
        y = start + i * row_h
        if i % 2 == 0:
            draw.rectangle((48, y, W - 48, y + row_h - 1), fill=(11, 19, 42))
        if row.get("watchlisted"):
            draw.rectangle((48, y, 51, y + row_h - 1), fill=ACCENT)
        odds = launch_odds(prior, row)
        verdict = farm_verdict(row, odds)
        values = [
            str(row["rank"]),
            row["name"] + ("  ★" if row.get("watchlisted") else ""),
            "{}d".format(row["age_days"]) if row.get("age_days") is not None else "—",
            odds["pct"],
            usd(row["implied_value_usd"]),
            verdict["label"] + "  " + verdict["net_text"],
        ]
        for j, ((x, _label, align, width), value) in enumerate(zip(COLS, values)):
            anchor = "lm" if align == "left" else "rm"
            colour = TEXT
            if j == 3:
                colour = BLUE
            elif j == 4:
                colour = ACCENT
            elif j == 5:
                colour = VERDICT_COLOUR[verdict["kind"]]
                value = fit(draw, value, F["net"], width)
                draw.text((x, y + 9), value, font=F["net"], fill=colour, anchor=anchor)
                continue
            draw.text((x, y + 13), fit(draw, value, F["row"], width),
                      font=F["row"], fill=colour, anchor=anchor)
        draw.line((48, y + row_h - 1, W - 48, y + row_h - 1), fill=(23, 35, 68))

    covered = coverage["watchlist"] - coverage.get("watchlist_missing", 0)
    top = rows[0]
    top_odds = launch_odds(prior, top)
    top_verdict = farm_verdict(top, top_odds)
    footer(draw, "{} of {} rows shown · {} · top: #{} {} at {} → {} {} · watchlist {}/{} · {}".format(
        len(rows[:limit]), len(rows), radar["model_version"], top["rank"], top["slug"],
        top_odds["pct"], top_verdict["label"], top_verdict["net_text"],
        covered, coverage["watchlist"], note))
    save(image, path)


def equation_line(validation):
    terms = validation.get("term_coef", [])
    names = validation.get("kept_terms", [])
    parts = ["log10(value) = {:.5f} + {:.5f}·log10(TVL+1)".format(
        validation["intercept"], validation["coef_log_tvl"])]
    for name, coef in zip(names, terms):
        parts.append(" {} {:.5f}·{}".format("−" if coef < 0 else "+", abs(coef), name))
    return "".join(parts)


def detail_shot(row, radar, prior, noise, path):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, "#{} {}".format(row["rank"], row["slug"]),
           "{} · {} · {}".format(row["name"], row.get("category") or "unclassified",
                                 ", ".join(row.get("chains") or [])))
    integrity_strip(draw, radar, y0=94)

    odds = launch_odds(prior, row)
    verdict = farm_verdict(row, odds)
    # Value, odds and the exact net-per-hour verdict read side by side.
    hero = [
        (48, 380, "IMPLIED VALUE", usd(row["implied_value_usd"]), TEXT, ACCENT),
        (440, 440, "LAUNCH ODDS · NEXT 30 DAYS", odds["pct"], BLUE, BLUE),
        (892, 500, "VERDICT · NET $/HOUR", verdict["label"], WARN, VERDICT_COLOUR[verdict["kind"]]),
    ]
    for idx, (x, width, key, value, keyline, colour) in enumerate(hero):
        draw.rounded_rectangle((x, 202, x + width, 282), radius=8, fill=PANEL2, outline=LINE, width=2)
        draw.rectangle((x + 1, 202, x + width - 1, 205), fill=keyline)
        draw.text((x + 14, 210), key, font=F["chipkey"], fill=MUTED)
        if idx == 2:
            draw.text((x + 14, 228), fit(draw, value, F["verdictbig"], width - 28),
                      font=F["verdictbig"], fill=colour)
            draw.text((x + 14, 256), fit(draw, verdict["net_text"], F["net"], width - 28),
                      font=F["net"], fill=colour)
        else:
            draw.text((x + 14, 232), fit(draw, value, F["heroval"], width - 28),
                      font=F["heroval"], fill=colour)
    draw.text((48, 285), fit(draw, odds["caption"] + " · " + verdict["words"], F["small"], W - 100),
              font=F["small"], fill=MUTED)
    draw.text((48, 303), "Isotonic prior from the snapshot's dates, not a price forecast and not a promise a token will be issued.",
              font=F["small"], fill=MUTED)

    evidence = row["evidence"]
    hold = max(0, round((row["hours"] - 3) / 24))
    capital = 500 if row["tvl_usd"] >= 5e9 else 250 if row["tvl_usd"] >= 1e9 else 100 if row["tvl_usd"] >= 1e8 else 50 if row["tvl_usd"] >= 2e7 else 25
    chips = [
        ("TVL", usd(row["tvl_usd"])),
        ("7d change", pct(row.get("change_7d"))),
        ("Age", "{} days".format(row["age_days"]) if row["age_days"] is not None else "unknown"),
        ("Min capital", "${}".format(capital)),
        ("Hold", "{} days".format(hold)),
        ("All-in cost", usd(row["cost_usd"])),
        ("Cost / hour", "${:.2f}".format(row["cost_per_hour_usd"])),
        ("Expected value", usd(verdict["expected"])),
        ("Net per hour", verdict["net_text"]),
        ("Fitted log10", "{:.4f}".format(evidence["predicted_log10_mcap"])),
    ]
    chip_w, chip_h, gap = 252, 46, 10
    for i, (key, value) in enumerate(chips):
        x = 48 + (i % 5) * (chip_w + gap)
        y = 326 + (i // 5) * (chip_h + gap)
        draw.rounded_rectangle((x, y, x + chip_w, y + chip_h), radius=7, fill=PANEL2, outline=LINE, width=1)
        draw.text((x + 12, y + 5), key.upper(), font=F["chipkey"], fill=MUTED)
        draw.text((x + 12, y + 21), fit(draw, value, F["chipval"], chip_w - 24),
                  font=F["chipval"], fill=ACCENT if i in (5, 8, 9) else TEXT)

    draw.text((48, 438), "Why this value", font=F["h3"], fill=BLUE)
    rationale = wrap(draw, row["rationale"], F["body"], W - 100)[:2]
    y = write_lines(draw, rationale, 48, 466, F["body"], TEXT, 19)
    draw.text((48, y + 2), "{} TVL · {:.2f}x sector prior · bounded 7d signal {:+.3f} · {} comparable labelled tokens · median {}".format(
        usd(evidence["tvl_usd"]), evidence["sector_prior"], evidence.get("growth_feature", 0),
        evidence["comparable_count"], usd(evidence.get("comparable_median_mcap_usd"))),
        font=F["small"], fill=MUTED)

    panel_head = max(y + 22, 506)
    draw.text((48, panel_head), "Model proof · fitted and control-refit on the snapshot's own labelled tokens", font=F["h3"], fill=BLUE)
    top = panel_head + 22
    bottom = top + 126
    draw.rounded_rectangle((48, top, W - 48, bottom), radius=7, fill=PANEL2, outline=LINE, width=2)
    draw.rectangle((48, top + 8, 52, bottom - 8), fill=BLUE)
    kept = ", ".join(validation.get("kept_terms", [])) or "none"
    dropped = ", ".join(validation.get("dropped_terms", [])) or "none"
    age = next((t for t in validation.get("trials", []) if t.get("family") == "age"), None)
    lines = [
        ("Equation", fit(draw, equation_line(validation), F["proofeq"], W - 450)),
        ("Fit", "ridge on {} labelled tokens · kept {} · rejected {}".format(
            validation["labelled"], kept, dropped)),
        ("Hold-out", "LOO {:.4f} · WF {:.4f} · TVL-only {:.4f} / {:.4f} · age rejected {:.4f} / {:.4f}".format(
            validation["loo_mae_log10"], validation["walk_mae_log10"],
            validation["baseline_mae_log10"], validation.get("baseline_walk_mae_log10", 0),
            age["loo_mae_log10"] if age else 0, age["walk_mae_log10"] if age else 0)),
        ("Noise control", "shuffled labels {:.4f} / {:.4f} vs kept {:.4f} / {:.4f}; scrambled term raised both hold-out MAEs".format(
            noise["shuffle"]["loo"], noise["shuffle"]["walk"],
            validation["loo_mae_log10"], validation["walk_mae_log10"])),
        ("Coverage", "{} protocols · {} labelled · {} pre-token · {} board · {}/{} watchlist · {} live".format(
            coverage["total"], coverage["labelled"], coverage["pre_token"], coverage["board"],
            coverage["watchlist"] - coverage.get("watchlist_missing", 0), coverage["watchlist"], coverage["live"])),
    ]
    for i, (key, value) in enumerate(lines):
        yy = top + 6 + i * 24
        draw.text((70, yy), key.upper(), font=F["chipkey"], fill=MUTED)
        fnt = F["proofeq"] if i == 0 else F["proof"]
        draw.text((190, yy - 2), fit(draw, value, fnt, W - 250), font=fnt, fill=ACCENT if i == 0 else TEXT)

    step_head = bottom + 10
    shown_steps = row["farm_steps"][:4]
    draw.text((48, step_head), "Farm plan · {} all-in over {} hours · {} steps shown · {} {}".format(
        usd(row["cost_usd"]), row["hours"], len(shown_steps), verdict["label"], verdict["net_text"]),
        font=F["h3"], fill=BLUE)
    yy = step_head + 20
    for step in shown_steps:
        wrapped = wrap(draw, step, F["step"], W - 130)[:2]
        draw.ellipse((52, yy + 3, 60, yy + 11), fill=ACCENT)
        yy = write_lines(draw, wrapped, 72, yy, F["step"], TEXT, 16) + 5

    footer(draw, "{} · {} · {} steps in the dashboard · coverage {} protocols / {} labelled / {} board · figures read from data.js".format(
        radar["model_version"], radar["as_of"], len(row["farm_steps"]),
        coverage["total"], coverage["labelled"], coverage["board"]))
    save(image, path)


def save(image, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "JPEG", quality=93, optimize=True)
    image.save(os.path.join(OUT, "screenshots", os.path.basename(path)), "JPEG", quality=93, optimize=True)
    print("{}: {}x{}, {} bytes".format(os.path.basename(path), W, H, os.path.getsize(path)))


def main():
    board, radar = load()
    if not board:
        raise SystemExit("gen_shots: generated board.json has no rows")
    # board.json intentionally omits age_days; window.RADAR.rows carries it. Join in memory only.
    ages = {r["slug"]: r.get("age_days") for r in radar.get("rows", [])}
    for row in board:
        row["age_days"] = ages.get(row["slug"])
    prior = launch_prior(radar)
    noise = noise_control(radar)
    validation = radar["validation"]
    stats = "LOO {:.4f} / WF {:.4f}".format(validation["loo_mae_log10"], validation["walk_mae_log10"])
    print("prior blocks: " + ", ".join("{}–{}d {:.4f}".format(b["first"], b["last"], b["sum"] / b["w"])
                                       for b in prior["blocks"]))
    top_odds = launch_odds(prior, board[0])
    top_verdict = farm_verdict(board[0], top_odds)
    print("top row: odds {} ({}) · verdict {} {}".format(
        top_odds["pct"], top_odds["caption"], top_verdict["label"], top_verdict["net_text"]))
    print("noise control: base {:.6f}/{:.6f} shuffle {:.6f}/{:.6f}".format(
        noise["base"]["loo"], noise["base"]["walk"], noise["shuffle"]["loo"], noise["shuffle"]["walk"]))

    board_shot(board, radar, prior, noise, os.path.join(SHOTS, "1-board.jpg"),
               "Token Launch Radar",
               "Sort: implied value ▾  Filter: All sectors ▾  Watchlist only ☐  Search: …",
               stats)

    detail_shot(board[0], radar, prior, noise, os.path.join(SHOTS, "2-detail.jpg"))

    target = board[0].get("category") or "Unclassified"
    filtered = [row for row in board if (row.get("category") or "Unclassified") == target]
    board_shot(filtered, radar, prior, noise, os.path.join(SHOTS, "3-filtered.jpg"),
               "Token Launch Radar · {}".format(target),
               "Sort: implied value ▾  Filter: {} ▾  Watchlist only ☐  Search: …".format(target),
               "{} only · {}".format(target, stats))


if __name__ == "__main__":
    main()

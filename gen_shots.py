#!/usr/bin/env python3
"""Regenerate three radar JPEGs from the generated board and data script.

Reads MAKEFUN_OUTPUT_DIR/board.json for board values and MAKEFUN_OUTPUT_DIR/data.js
for window.RADAR (cohorts, coverage, validation). Launch odds, farm verdicts and
the integrity strip are computed here from that same object with the same rules
as dashboard/model.js; no protocol is hardcoded and no network is used. Pillow
only. MAKEFUN_OUTPUT_DIR selects the generated directory (default: out).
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
    "step": (16, False), "foot": (14, False),
    "kpi": (25, True), "kpilabel": (12, True),
    "proof": (16, False), "proofeq": (16, True),
    "integ": (20, True), "heroval": (30, True), "verdict": (20, True),
}.items()}

ODDS_WINDOW = 30
ODDS_CAP = 0.25
FARM_MULTIPLE = 10
WATCH_MULTIPLE = 4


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


# ---- the three live computations, mirroring dashboard/model.js -----------------

def odds_age(as_of, listed_at):
    """Whole days from a listing date to the snapshot date; None when undated."""
    if not listed_at:
        return None
    try:
        return max(0, (date.fromisoformat(as_of) - date.fromisoformat(listed_at)).days)
    except ValueError:
        return None


def launch_prior(radar):
    """Age survival curve of the dated labelled cohort, once per screenshot run."""
    as_of = radar["as_of"]
    ages = []
    for token in radar.get("live", []):
        a = odds_age(as_of, token.get("listed_at"))
        if a is not None:
            ages.append(a)

    def parts(age):
        if age is None or not ages:
            return None
        den = sum(1 for a in ages if a > age)
        if den == 0:
            return None
        inc = sum(1 for a in ages if age < a <= age + ODDS_WINDOW)
        return den, inc, min(inc / den, ODDS_CAP)

    return {"ages": ages, "parts": parts}


def launch_odds(prior, row):
    age = row.get("age_days")
    p = prior["parts"](age)
    if p is None:
        return {"pct": "—", "caption": "no listing date for this protocol"}
    den, inc, rate = p
    return {
        "pct": "{:.2f}%".format(rate * 100),
        "caption": "{} of {} dated labelled tokens older than {} days fall in the next 30-day band".format(
            inc, den, age),
    }


def farm_verdict(row):
    value = float(row["implied_value_usd"])
    cost = float(row["cost_usd"])
    if cost <= 0:
        return {"label": "PASS", "kind": "pass", "words": "cost is missing, so no farm claim is made"}
    ratio = value / cost
    kind = "farm" if ratio >= FARM_MULTIPLE else "watch" if ratio >= WATCH_MULTIPLE else "pass"
    multiple = format(int(math.floor(ratio + 0.5)), ",")
    bar = "above" if kind == "farm" else "below"
    return {
        "label": kind.upper(),
        "kind": kind,
        "words": "{}× the ${:.2f} all-in cost, {} the {}× farm bar".format(
            multiple, cost, bar, FARM_MULTIPLE),
    }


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


def kpi_strip(draw, radar, y0=94):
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
        (["TVL-ONLY", "BASELINE MAE"], "{:.4f}".format(validation["baseline_mae_log10"]), True),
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
        ("BOARD ROWS: " + str(i["rows"]), ACCENT),
        ("RANKS SEQ: " + ("YES " + i["ranks"] if i["ranks_ok"] else "NO"), UP),
        ("WATCHLIST: " + i["coverage"] + " " + i["coverage_pct"], UP),
        ("FARM STEPS / ROW: " + i["steps"], ACCENT),
        ("VALUES NON-INCREASING: " + i["order"], UP),
        ("HOLD-OUT LOO MAE: " + i["loo"], BLUE),
        ("WALK-FORWARD MAE: " + i["walk"], BLUE),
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


def footer(draw, text):
    draw.rectangle((0, H - 42, W, H), fill=PANEL)
    draw.line((0, H - 42, W, H - 42), fill=LINE, width=2)
    draw.text((50, H - 30), fit(draw, text, F["foot"], W - 100), font=F["foot"], fill=MUTED)


# Six columns only: rank, protocol, age, launch odds, value, verdict.
COLS = [
    (60, "#", "left", 40),
    (112, "Protocol", "left", 300),
    (762, "Age", "right", 90),
    (940, "Launch odds", "right", 140),
    (1180, "Implied value", "right", 180),
    (1388, "Verdict", "right", 150),
]

VERDICT_COLOUR = {"farm": UP, "watch": WARN, "pass": MUTED}


def board_shot(rows, radar, prior, path, title, control, note):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, title, "as of {} · {} · fitted on {} labelled tokens · 30-day launch odds are a snapshot prior".format(
        radar["as_of"], radar["model_version"], validation["labelled"]))
    kpi_strip(draw, radar)
    integrity_strip(draw, radar)
    control_strip(draw, control)

    draw.rounded_rectangle((48, 318, W - 48, 348), radius=5, fill=PANEL2)
    for x, label, align, _ in COLS:
        anchor = "la" if align == "left" else "ra"
        draw.text((x, 324), label, font=F["head"], fill=MUTED, anchor=anchor)

    start, row_h, limit = 352, 27, 18
    for i, row in enumerate(rows[:limit]):
        y = start + i * row_h
        if i % 2 == 0:
            draw.rectangle((48, y, W - 48, y + row_h - 1), fill=(11, 19, 42))
        if row.get("watchlisted"):
            draw.rectangle((48, y, 51, y + row_h - 1), fill=ACCENT)
        odds = launch_odds(prior, row)
        verdict = farm_verdict(row)
        values = [
            str(row["rank"]),
            row["name"] + ("  ★" if row.get("watchlisted") else ""),
            "{}d".format(row["age_days"]) if row.get("age_days") is not None else "—",
            odds["pct"],
            usd(row["implied_value_usd"]),
            verdict["label"],
        ]
        for (x, _label, align, width), value in zip(COLS, values):
            anchor = "lm" if align == "left" else "rm"
            colour = TEXT
            if x == 940:
                colour = BLUE
            elif x == 1180:
                colour = ACCENT
            elif x == 1388:
                colour = VERDICT_COLOUR[verdict["kind"]]
            draw.text((x, y + 13), fit(draw, value, F["row"], width),
                      font=F["row"], fill=colour, anchor=anchor)
        draw.line((48, y + row_h - 1, W - 48, y + row_h - 1), fill=(23, 35, 68))

    covered = coverage["watchlist"] - coverage.get("watchlist_missing", 0)
    footer(draw, "{} of {} rows shown · model {} · watchlist {}/{} · {} · 30-day odds are an empirical prior".format(
        len(rows[:limit]), len(rows), radar["model_version"],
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


def detail_shot(row, radar, prior, path):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, "#{} {}".format(row["rank"], row["slug"]),
           "{} · {} · {}".format(row["name"], row.get("category") or "unclassified",
                                 ", ".join(row.get("chains") or [])))
    integrity_strip(draw, radar, y0=94)

    odds = launch_odds(prior, row)
    verdict = farm_verdict(row)
    # Value, odds and verdict side by side: none is relegated to the footer.
    hero = [
        (48, 380, "IMPLIED VALUE", usd(row["implied_value_usd"]), TEXT, ACCENT),
        (440, 440, "LAUNCH ODDS · NEXT 30 DAYS", odds["pct"], BLUE, BLUE),
        (892, 500, "COSTED FARM VERDICT", verdict["label"], WARN, VERDICT_COLOUR[verdict["kind"]]),
    ]
    for x, width, key, value, keyline, colour in hero:
        draw.rounded_rectangle((x, 202, x + width, 282), radius=8, fill=PANEL2, outline=LINE, width=2)
        draw.rectangle((x + 1, 202, x + width - 1, 205), fill=keyline)
        draw.text((x + 14, 210), key, font=F["chipkey"], fill=MUTED)
        draw.text((x + 14, 232), fit(draw, value, F["heroval"], width - 28),
                  font=F["heroval"], fill=colour)
    draw.text((48, 285), fit(draw, odds["caption"] + " · " + verdict["words"], F["small"], W - 100),
              font=F["small"], fill=MUTED)
    draw.text((48, 303), "Empirical prior from the snapshot, not a price forecast and not a promise a token will be issued.",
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
        ("Fitted log10", "{:.4f}".format(evidence["predicted_log10_mcap"])),
    ]
    chip_w, chip_h, gap = 320, 46, 10
    for i, (key, value) in enumerate(chips):
        x = 48 + (i % 4) * (chip_w + gap)
        y = 326 + (i // 4) * (chip_h + gap)
        draw.rounded_rectangle((x, y, x + chip_w, y + chip_h), radius=7, fill=PANEL2, outline=LINE, width=1)
        draw.text((x + 12, y + 5), key.upper(), font=F["chipkey"], fill=MUTED)
        draw.text((x + 12, y + 21), fit(draw, value, F["chipval"], chip_w - 24),
                  font=F["chipval"], fill=ACCENT if i in (5, 7) else TEXT)

    draw.text((48, 440), "Why this value", font=F["h3"], fill=BLUE)
    rationale = wrap(draw, row["rationale"], F["body"], W - 100)[:2]
    y = write_lines(draw, rationale, 48, 464, F["body"], TEXT, 19)
    draw.text((48, y + 2), "{} TVL · {:.2f}x sector prior · bounded 7d signal {:+.3f} · {} comparable labelled tokens · median {}".format(
        usd(evidence["tvl_usd"]), evidence["sector_prior"], evidence.get("growth_feature", 0),
        evidence["comparable_count"], usd(evidence.get("comparable_median_mcap_usd"))),
        font=F["small"], fill=MUTED)

    panel_head = max(y + 30, 524)
    draw.text((48, panel_head), "Model proof · fitted on the snapshot's own labelled tokens", font=F["h3"], fill=BLUE)
    top = panel_head + 24
    bottom = top + 128
    draw.rounded_rectangle((48, top, W - 48, bottom), radius=7, fill=PANEL2, outline=LINE, width=2)
    draw.rectangle((48, top + 8, 52, bottom - 8), fill=BLUE)
    kept = ", ".join(validation.get("kept_terms", [])) or "none"
    dropped = ", ".join(validation.get("dropped_terms", [])) or "none"
    age = next((t for t in validation.get("trials", []) if t.get("family") == "age"), None)
    lines = [
        ("Equation", fit(draw, equation_line(validation), F["proofeq"], W - 450)),
        ("Fit", "ridge on {} labelled tokens · kept {} · rejected {}".format(
            validation["labelled"], kept, dropped)),
        ("Hold-out", "LOO {:.4f} · WF {:.4f} · TVL-only {:.4f} / {:.4f} · age rejected {:.4f} / {:.4f} — raised both errors".format(
            validation["loo_mae_log10"], validation["walk_mae_log10"],
            validation["baseline_mae_log10"], validation.get("baseline_walk_mae_log10", 0),
            age["loo_mae_log10"] if age else 0, age["walk_mae_log10"] if age else 0)),
        ("Coverage", "{} protocols · {} labelled · {} pre-token · {} board · {}/{} watchlist · {} live".format(
            coverage["total"], coverage["labelled"], coverage["pre_token"], coverage["board"],
            coverage["watchlist"] - coverage.get("watchlist_missing", 0), coverage["watchlist"], coverage["live"])),
    ]
    for i, (key, value) in enumerate(lines):
        yy = top + 8 + i * 27
        draw.text((70, yy), key.upper(), font=F["chipkey"], fill=MUTED)
        fnt = F["proofeq"] if i == 0 else F["proof"]
        draw.text((190, yy - 2), fit(draw, value, fnt, W - 250), font=fnt, fill=ACCENT if i == 0 else TEXT)

    step_head = bottom + 14
    draw.text((48, step_head), "Farm plan · {} all-in over {} hours · 5 costed steps · {}".format(
        usd(row["cost_usd"]), row["hours"], verdict["words"]), font=F["h3"], fill=BLUE)
    yy = step_head + 24
    for step in row["farm_steps"]:
        wrapped = wrap(draw, step, F["step"], W - 130)[:2]
        draw.ellipse((52, yy + 3, 62, yy + 13), fill=ACCENT)
        yy = write_lines(draw, wrapped, 74, yy, F["step"], TEXT, 18) + 6

    footer(draw, "{} · {} · coverage {} protocols / {} labelled / {} board / {} live · figures read from data.js".format(
        radar["model_version"], radar["as_of"], coverage["total"], coverage["labelled"],
        coverage["board"], coverage["live"]))
    save(image, path)


def save(image, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "JPEG", quality=90, optimize=True)
    image.save(os.path.join(OUT, "screenshots", os.path.basename(path)), "JPEG", quality=90, optimize=True)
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
    validation = radar["validation"]
    stats = "LOO {:.4f} / WF {:.4f}".format(validation["loo_mae_log10"], validation["walk_mae_log10"])

    board_shot(board, radar, prior, os.path.join(SHOTS, "1-board.jpg"),
               "Token Launch Radar",
               "Sort: implied value ▾  Filter: All sectors ▾  Watchlist only ☐  Search: …",
               stats)

    detail_shot(board[0], radar, prior, os.path.join(SHOTS, "2-detail.jpg"))

    target = board[0].get("category") or "Unclassified"
    filtered = [row for row in board if (row.get("category") or "Unclassified") == target]
    board_shot(filtered, radar, prior, os.path.join(SHOTS, "3-filtered.jpg"),
               "Token Launch Radar · {}".format(target),
               "Sort: implied value ▾  Filter: {} ▾  Watchlist only ☐  Search: …".format(target),
               "{} only · {}".format(target, stats))


if __name__ == "__main__":
    main()

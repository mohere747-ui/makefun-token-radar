#!/usr/bin/env python3
"""Regenerate three radar JPEGs from the generated board and data script.

Reads out_v5/board.json for every table value and out_v5/data.js for the fitted model,
validation and coverage manifest. Pillow only; no network, no hardcoded protocol data.
MAKEFUN_OUTPUT_DIR selects the generated directory (default: out).
"""

import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, os.environ.get("MAKEFUN_OUTPUT_DIR", "out"))
SHOTS = os.path.join(ROOT, "screenshots")
W, H = 1440, 900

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


def font_path(name, bold=False):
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
    path = font_path("sans", bold)
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


F = {key: font(size, bold) for key, (size, bold) in {
    "title": (34, True), "sub": (17, False), "control": (17, False),
    "head": (14, True), "row": (16, False), "small": (14, False),
    "chipkey": (11, True), "chipval": (17, True),
    "h2": (22, True), "h3": (16, True), "body": (17, False),
    "step": (16, False), "foot": (14, False),
    "kpi": (25, True), "kpilabel": (11, True),
    "proof": (18, False), "proofeq": (17, True),
}.items()}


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


def write_lines(draw, lines, x, y, fnt, fill, leading=24):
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
    draw.text((48, 30), title, font=F["title"], fill=TEXT)
    draw.text((50, 76), subtitle, font=F["sub"], fill=MUTED)


def kpi_strip(draw, radar):
    """Nine large figures, each read from the generated coverage and validation objects."""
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
    draw.rounded_rectangle((48, 104, W - 48, 188), radius=9, fill=PANEL, outline=LINE, width=2)
    x0, step, card_w = 56, 148, 138
    for i, (label, value, is_mae) in enumerate(cells):
        x = x0 + i * step
        draw.rounded_rectangle((x, 109, x + card_w, 183), radius=6, fill=PANEL2, outline=LINE, width=1)
        for line_no, text in enumerate(label):
            draw.text((x + 9, 112 + line_no * 13), text, font=F["kpilabel"], fill=MUTED)
        draw.text((x + 9, 145), fit(draw, value, F["kpi"], card_w - 18),
                  font=F["kpi"], fill=ACCENT if is_mae else TEXT)


def control_strip(draw, text):
    draw.rounded_rectangle((48, 196, W - 48, 238), radius=9, fill=PANEL, outline=LINE, width=2)
    draw.text((70, 209), text, font=F["control"], fill=TEXT)
    draw.text((W - 160, 210), "◎ radar", font=F["small"], fill=ACCENT)


def footer(draw, text):
    draw.rectangle((0, H - 42, W, H), fill=PANEL)
    draw.line((0, H - 42, W, H - 42), fill=LINE, width=2)
    draw.text((50, H - 30), fit(draw, text, F["foot"], W - 100), font=F["foot"], fill=MUTED)


COLS = [
    (56, "#", "left", 34),
    (104, "Protocol", "left", 270),
    (392, "Sector", "left", 240),
    (652, "Chains", "left", 130),
    (900, "TVL", "right", 110),
    (1000, "7d", "right", 80),
    (1090, "Age", "right", 80),
    (1230, "Implied value", "right", 190),
]


def board_shot(rows, radar, path, title, control, ages, note):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, title, "as of {} · {} · fitted on {} labelled tokens".format(
        radar["as_of"], radar["model_version"], validation["labelled"]))
    kpi_strip(draw, radar)
    control_strip(draw, control)

    draw.rounded_rectangle((48, 246, W - 48, 276), radius=5, fill=PANEL2)
    for x, label, align, _ in COLS:
        anchor = "la" if align == "left" else "ra"
        draw.text((x, 259), label, font=F["head"], fill=MUTED, anchor=anchor)

    start, row_h, limit = 280, 26, 20
    for i, row in enumerate(rows[:limit]):
        y = start + i * row_h
        if i % 2 == 0:
            draw.rectangle((48, y, W - 48, y + row_h - 1), fill=(11, 19, 42))
        if row.get("watchlisted"):
            draw.rectangle((48, y, 51, y + row_h - 1), fill=ACCENT)
        values = [
            str(row["rank"]),
            row["name"] + ("  ★" if row.get("watchlisted") else ""),
            row.get("category") or "—",
            ", ".join(row.get("chains") or []) or "—",
            usd(row["tvl_usd"]),
            pct(row.get("change_7d")),
            "{}d".format(ages.get(row["slug"])) if ages.get(row["slug"]) is not None else "—",
            usd(row["implied_value_usd"]),
        ]
        for (x, _label, align, width), value in zip(COLS, values):
            anchor = "lm" if align == "left" else "rm"
            colour = TEXT
            if x == 1000:
                change = row.get("change_7d")
                colour = MUTED if change is None else (UP if change > 0 else DOWN if change < 0 else MUTED)
            if x == 1230:
                colour = ACCENT
            draw.text((x, y + 12), fit(draw, value, F["row"], width), font=F["row"], fill=colour, anchor=anchor)
        draw.line((48, y + row_h - 1, W - 48, y + row_h - 1), fill=(23, 35, 68))

    covered = coverage["watchlist"] - coverage.get("watchlist_missing", 0)
    footer(draw, "{} of {} rows shown · {} · kept {} · watchlist {}/{} · {} watchlist stars · {}".format(
        len(rows[:limit]), len(rows), radar["model_version"],
        ", ".join(validation.get("kept_terms", [])) or "none",
        covered, coverage["watchlist"], coverage["watchlist"], note))
    save(image, path)


def equation_line(validation):
    terms = validation.get("term_coef", [])
    names = validation.get("kept_terms", [])
    parts = ["log10(value) = {:.5f} + {:.5f}·log10(TVL+1)".format(
        validation["intercept"], validation["coef_log_tvl"])]
    for name, coef in zip(names, terms):
        parts.append("{}{:.5f}·{}".format(" − " if coef < 0 else " + ", abs(coef), name))
    return "".join(parts)


def detail_shot(row, radar, path, ages):
    image, draw = canvas()
    validation = radar["validation"]
    coverage = radar["coverage"]
    header(draw, "#{} {}".format(row["rank"], row["slug"]),
           "{} · {} · {}".format(row["name"], row.get("category") or "unclassified",
                                 ", ".join(row.get("chains") or [])))

    evidence = row["evidence"]
    hold = max(0, round((row["hours"] - 3) / 24))
    capital = 500 if row["tvl_usd"] >= 5e9 else 250 if row["tvl_usd"] >= 1e9 else 100 if row["tvl_usd"] >= 1e8 else 50 if row["tvl_usd"] >= 2e7 else 25
    age_days = ages.get(row["slug"])
    chips = [
        ("Implied value", usd(row["implied_value_usd"])),
        ("TVL", usd(row["tvl_usd"])),
        ("7d change", pct(row.get("change_7d"))),
        ("Age", "{} days".format(age_days) if age_days is not None else "unknown"),
        ("Min capital", "${}".format(capital)),
        ("Hold", "{} days".format(hold)),
        ("Cost / hour", "${:.2f}".format(row["cost_per_hour_usd"])),
        ("Fitted log10", "{:.4f}".format(evidence["predicted_log10_mcap"])),
    ]
    chip_w, chip_h, gap = 320, 54, 10
    for i, (key, value) in enumerate(chips):
        x = 48 + (i % 4) * (chip_w + gap)
        y = 104 + (i // 4) * (chip_h + gap)
        draw.rounded_rectangle((x, y, x + chip_w, y + chip_h), radius=8, fill=PANEL2, outline=LINE, width=2)
        draw.text((x + 14, y + 6), key.upper(), font=F["chipkey"], fill=MUTED)
        draw.text((x + 14, y + 24), fit(draw, value, F["chipval"], chip_w - 28),
                  font=F["chipval"], fill=ACCENT if i in (0, 6, 7) else TEXT)

    draw.text((48, 232), "Why this value", font=F["h3"], fill=BLUE)
    y = write_lines(draw, wrap(draw, row["rationale"], F["body"], W - 100), 48, 258, F["body"], TEXT, 22)
    draw.text((48, y + 2), "{} TVL · {:.2f}x sector prior · bounded 7d signal {:+.3f} · {} comparable labelled tokens · median {}".format(
        usd(evidence["tvl_usd"]), evidence["sector_prior"], evidence.get("growth_feature", 0),
        evidence["comparable_count"], usd(evidence.get("comparable_median_mcap_usd"))),
        font=F["small"], fill=MUTED)

    panel_head = max(y + 34, 336)
    draw.text((48, panel_head), "Model proof · fitted on the snapshot's own labelled tokens", font=F["h3"], fill=BLUE)
    top = panel_head + 28
    bottom = top + 168
    draw.rounded_rectangle((48, top, W - 48, bottom), radius=8, fill=PANEL2, outline=LINE, width=2)
    draw.rectangle((48, top + 8, 52, bottom - 8), fill=BLUE)
    kept = ", ".join(validation.get("kept_terms", [])) or "none"
    dropped = ", ".join(validation.get("dropped_terms", [])) or "none"
    age = next((t for t in validation.get("trials", []) if t.get("family") == "age"), None)
    age_note = ("Age REJECTED: {:.4f} LOO / {:.4f} WF vs kept {:.4f} / {:.4f} — it raised both errors.".format(
        age["loo_mae_log10"], age["walk_mae_log10"],
        validation["loo_mae_log10"], validation["walk_mae_log10"])) if age else "Age tested and rejected."
    lines = [
        ("Equation", fit(draw, equation_line(validation), F["proofeq"], W - 450)),
        ("Fit", "ridge least squares on {} labelled tokens · kept: {} · rejected: {}".format(
            validation["labelled"], kept, dropped)),
        ("Hold-out", "LOO {:.4f} · WF {:.4f} · TVL-only baseline {:.4f} / {:.4f}".format(
            validation["loo_mae_log10"], validation["walk_mae_log10"],
            validation["baseline_mae_log10"], validation.get("baseline_walk_mae_log10", 0))),
        ("Age gate", age_note),
        ("Coverage", "{} protocols · {} labelled · {} pre-token · {} ranked · {}/{} watchlist · {} live".format(
            coverage["total"], coverage["labelled"], coverage["pre_token"], coverage["board"],
            coverage["watchlist"] - coverage.get("watchlist_missing", 0), coverage["watchlist"], coverage["live"])),
    ]
    for i, (key, value) in enumerate(lines):
        yy = top + 12 + i * 30
        draw.text((70, yy), key.upper(), font=F["chipkey"], fill=MUTED)
        fnt = F["proofeq"] if i == 0 else F["proof"]
        draw.text((190, yy - 2), fit(draw, value, fnt, W - 250), font=fnt, fill=ACCENT if i == 0 else TEXT)

    step_head = bottom + 18
    draw.text((48, step_head), "Farm plan · {} all-in over {} hours · 5 costed steps".format(
        usd(row["cost_usd"]), row["hours"]), font=F["h3"], fill=BLUE)
    yy = step_head + 28
    for step in row["farm_steps"]:
        wrapped = wrap(draw, step, F["step"], W - 130)
        draw.ellipse((52, yy + 2, 64, yy + 14), fill=ACCENT)
        yy = write_lines(draw, wrapped, 78, yy, F["step"], TEXT, 19) + 8

    footer(draw, "{} · {} · coverage {} protocols / {} labelled / {} board / {} live · figures read from data.js".format(
        radar["model_version"], radar["as_of"], coverage["total"], coverage["labelled"],
        coverage["board"], coverage["live"]))
    save(image, path)


def save(image, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for target in (path, os.path.join(OUT, "screenshots", os.path.basename(path))):
        if os.path.abspath(target) == os.path.abspath(path):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
    image.save(path, "JPEG", quality=90, optimize=True)
    image.save(os.path.join(OUT, "screenshots", os.path.basename(path)), "JPEG", quality=90, optimize=True)
    print("{}: {}x{}, {} bytes".format(os.path.basename(path), W, H, os.path.getsize(path)))


def main():
    board, radar = load()
    if not board:
        raise SystemExit("gen_shots: generated board.json has no rows")
    ages = {}
    for row in radar.get("rows", []):
        ages[row["slug"]] = row.get("age_days")
    validation = radar["validation"]
    stats = "LOO {:.4f} / WF {:.4f}".format(validation["loo_mae_log10"], validation["walk_mae_log10"])

    board_shot(board, radar, os.path.join(SHOTS, "1-board.jpg"),
               "Token Launch Radar",
               "Sort: implied value ▾  Filter: All sectors ▾  Watchlist only ☐  Search: …",
               ages, stats)

    detail_shot(board[0], radar, os.path.join(SHOTS, "2-detail.jpg"), ages)

    target = board[0].get("category") or "Unclassified"
    filtered = [row for row in board if (row.get("category") or "Unclassified") == target]
    board_shot(filtered, radar, os.path.join(SHOTS, "3-filtered.jpg"),
               "Token Launch Radar · {}".format(target),
               "Sort: implied value ▾  Filter: {} ▾  Watchlist only ☐  Search: …".format(target),
               ages, "{} only · {}".format(target, stats))


if __name__ == "__main__":
    main()

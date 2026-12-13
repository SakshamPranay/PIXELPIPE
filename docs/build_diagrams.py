"""Workflow diagrams for docs/PROJECT-DOCUMENTATION.md.

    python docs/build_diagrams.py            # writes docs/diagrams/*.png   (needs matplotlib)
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon

OUT = Path(__file__).resolve().parent / "diagrams"
OUT.mkdir(parents=True, exist_ok=True)

C = {"s3": "#3f8624", "sqs": "#d6336c", "dlq": "#a61e4d", "ecs": "#e8590c", "ddb": "#2f6fb0", "mon": "#b5457a",
     "sec": "#495057", "ci": "#343a40", "lam": "#c2410c", "ok": "#2b8a3e", "bad": "#c92a2a", "net": "#1971c2",
     "grey": "#868e96", "gold": "#b08900"}


def canvas(w, h, xmax, ymax, title, subtitle=""):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.axis("off")
    ax.text(1.5, ymax - 2.2, title, fontsize=17, fontweight="bold", va="top")
    if subtitle:
        ax.text(1.5, ymax - 6.0, subtitle, fontsize=10.5, color="#444", va="top")
    return fig, ax


def box(ax, x, y, w, h, text, color, size=9, fill=None, tcolor="white", bold=True, dashed=False, lw=1.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2,rounding_size=1.1", linewidth=lw,
                                edgecolor=color, facecolor=fill or color, linestyle="--" if dashed else "-", zorder=3))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=tcolor,
            fontweight="bold" if bold else "normal", linespacing=1.3, zorder=4)


def diamond(ax, cx, cy, w, h, text, color, size=8.8):
    ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)], closed=True,
                         facecolor="#fff8e1", edgecolor=color, linewidth=1.8, zorder=3))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=size, color="#222", fontweight="bold", linespacing=1.25, zorder=4)


def zone(ax, x, y, w, h, label, color, fill="#f8f9fa", dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2,rounding_size=1.4", linewidth=1.7, edgecolor=color,
                                facecolor=fill, linestyle="--" if dashed else "-", zorder=1))
    ax.text(x + 1.2, y + h - 1.4, label, fontsize=9.5, color=color, fontweight="bold", va="top", zorder=2)


def arrow(ax, p, q, color="#222", dashed=False, rad=0.0, lw=1.9, style="-|>"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, linewidth=lw, color=color,
                                 linestyle="--" if dashed else "-", connectionstyle=f"arc3,rad={rad}", zorder=5))


def num(ax, x, y, n, r=1.7, color="#111"):
    ax.add_patch(plt.Circle((x, y), r, color=color, zorder=9))
    ax.text(x, y, str(n), ha="center", va="center", color="white", fontsize=9.5, fontweight="bold", zorder=10)


def note(ax, x, y, text, size=8.6, color="#333", ha="left", bg=True, weight="normal"):
    ax.text(x, y, text, fontsize=size, color=color, ha=ha, va="center", fontweight=weight, linespacing=1.3, zorder=7,
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.92) if bg else None)


def save(fig, name):
    fig.savefig(OUT / name, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", OUT / name)


# =====================================================================================================
# 1. End-to-end sequence
# =====================================================================================================
def sequence():
    fig, ax = canvas(17, 11.2, 158, 108, "Diagram 2: what happens to one photo, step by step",
                     "Time runs downward. Solid arrows are requests, dashed arrows are replies. Numbers match the steps in the text.")
    actors = [("Browser\n(web page)", 10, C["ci"]), ("API\nLambda", 33, C["lam"]), ("S3\nuploads", 56, C["s3"]),
              ("SQS\nqueue", 79, C["sqs"]), ("ECS Fargate\nworker", 102, C["ecs"]), ("S3\nthumbnails", 125, C["s3"]),
              ("DynamoDB", 148, C["ddb"])]
    X = {"Browser": 10, "API": 33, "S3up": 56, "SQS": 79, "Worker": 102, "S3th": 125, "DDB": 148}
    for name, x, col in actors:
        box(ax, x - 9, 92, 18, 8, name, col, size=9.5)
        ax.plot([x, x], [92, 4], color="#adb5bd", lw=1.3, ls=(0, (5, 4)), zorder=0)
    steps = [
        (1, "Browser", "API", "POST /api/upload-url  (+ access code)", False),
        (2, "API", "Browser", "presigned POST: one key, images only, max 10 MB, 5 min", True),
        (3, "Browser", "S3up", "POST the file straight to S3 (no server in between)", False),
        (4, "S3up", "SQS", "ObjectCreated event becomes a queue message", False),
        (5, "Worker", "SQS", "long-poll receive (waits up to 20 s, up to 10 messages)", False),
        (6, "Worker", "S3up", "GET the original image", False),
        ("self", None, None, "", False),
        (8, "Worker", "S3th", "PUT meta.json, then the 3 WebP files", False),
        (9, "Worker", "DDB", "conditional PutItem (only if this image is new)", False),
        (10, "Worker", "SQS", "DeleteMessage: only now is the job done", False),
        ("divider", None, None, "later, the web page asks for the result", False),
        (11, "Browser", "API", "GET /api/images  (page polls every 4 to 15 s)", False),
        (12, "API", "S3th", "list thumbnails, read meta.json, sign 15-minute links", False),
        (13, "API", "Browser", "originals + outputs + what was removed + timings", True),
    ]
    y = 85.0
    for s in steps:
        n, a, b, text, dashed = s
        if n == "divider":
            ax.plot([3, 155], [y + 1.5, y + 1.5], color="#adb5bd", lw=1.2, ls=":", zorder=1)
            note(ax, 79, y + 1.5, text, size=8.6, color="#555", ha="center", weight="bold")
            y -= 5.4
            continue
        if n == "self":
            wx = X["Worker"]
            box(ax, wx + 2.5, y - 3.2, 46, 6.4, "validate  >  read and drop EXIF/GPS  >  rotate\nresize 150 / 400 / 800 px  >  save as WebP (no metadata)",
                C["ecs"], size=8.2, fill="#fff4e6", tcolor="#7c2d00")
            num(ax, wx + 0.9, y, 7)
            y -= 8.8
            continue
        xa, xb = X[a], X[b]
        arrow(ax, (xa + (1 if xb > xa else -1), y), (xb + (-1 if xb > xa else 1), y), "#444" if not dashed else "#868e96", dashed=dashed)
        note(ax, (xa + xb) / 2, y + 2.9, text, size=8.3, ha="center")
        num(ax, (xa + xb) / 2 + (-1 if False else 0), y, n, r=1.45)
        y -= 6.2
    save(fig, "02-sequence.png")


# =====================================================================================================
# 2. Worker flowchart
# =====================================================================================================
def worker_flow():
    fig, ax = canvas(15.5, 15.2, 168, 142, "Diagram 3: the worker's decision flow",
                     "The program that runs inside every ECS container (worker/app/main.py, processor.py, store.py).")
    mx, rx, lx = 76, 139, 18
    w, h = 50, 6.2
    nodes = {}

    def step(key, y, text, color=C["ecs"]):
        box(ax, mx - w / 2, y - h / 2, w, h, text, color, size=8.4)
        nodes[key] = y

    def decision(key, y, text):
        diamond(ax, mx, y, 52, 10, text, C["gold"], size=8.2)
        nodes[key] = y

    def side(y, text, color, w2=48):
        box(ax, rx - w2 / 2, y - 4.2, w2, 8.4, text, color, size=8, fill="#f1f3f5", tcolor="#222")

    step("poll", 128, "1  Poll SQS (long poll, up to 10 messages)")
    decision("got", 118, "Message\nreceived?")
    step("parse", 107, "2  Parse the S3 event record")
    decision("valid", 97, "Image event from the\nuploads bucket?")
    decision("dup", 85.5, "Already DONE in\nDynamoDB?")
    step("dl", 74, "3  Download the original from S3")
    decision("dec", 63.5, "Decodable image?\n(size and pixel limits)")
    step("exif", 52, "4  Read EXIF (GPS, camera, time)\nthen rotate and drop all metadata")
    step("resize", 43, "5  Resize to 150 / 400 / 800 px\n(never upscale), encode as WebP")
    step("up", 34, "6  Upload meta.json, then the\n3 WebP files (thumbnails bucket)")
    decision("put", 23.5, "DynamoDB conditional\nwrite succeeded?")
    step("del", 13, "7  Delete the SQS message", C["ok"])
    step("emit", 5, "8  Emit metrics + heartbeat, loop", C["ok"])

    ys = nodes
    for a, b in [("poll", "got"), ("got", "parse"), ("parse", "valid"), ("valid", "dup"), ("dup", "dl"), ("dl", "dec"),
                 ("dec", "exif"), ("exif", "resize"), ("resize", "up"), ("up", "put"), ("put", "del"), ("del", "emit")]:
        ha = 5 if a in ("poll", "parse", "dl", "exif", "resize", "up", "del") else 5
        arrow(ax, (mx, ys[a] - (3.1 if a in ("poll", "parse", "dl", "exif", "resize", "up", "del") else ha)),
              (mx, ys[b] + (3.1 if b in ("poll", "parse", "dl", "exif", "resize", "up", "del", "emit") else 5)))
    # "yes" labels
    for k in ("valid", "dec", "put"):
        note(ax, mx + 1.2, ys[k] - 6.6, "yes", size=8, color=C["ok"], ha="left", weight="bold")
    note(ax, mx + 1.2, ys["got"] - 6.2, "yes", size=8, color=C["ok"], ha="left", weight="bold")
    note(ax, mx + 1.2, ys["dup"] - 6.6, "no", size=8, color=C["bad"], ha="left", weight="bold")
    # branches
    side(ys["valid"], "Delete the message and skip:\nS3 test event, other bucket,\nnot an ObjectCreated event", C["grey"])
    arrow(ax, (mx + 26, ys["valid"]), (rx - 26.5, ys["valid"]))
    note(ax, mx + 31, ys["valid"] + 2.3, "no", size=8, color=C["bad"], weight="bold")
    side(ys["dup"], "Skip the work, delete the message\n(duplicate delivery is harmless)", C["grey"])
    arrow(ax, (mx + 26, ys["dup"]), (rx - 26.5, ys["dup"]))
    note(ax, mx + 31, ys["dup"] + 2.3, "yes", size=8, color=C["ok"], weight="bold")
    side(ys["dec"], "Log the error, count ProcessingErrors.\nDo NOT delete the message:\nit reappears after 180 s, retried,\nand after 3 failures goes to the DLQ", C["bad"], w2=54)
    arrow(ax, (mx + 26, ys["dec"]), (rx - 28.5, ys["dec"]))
    note(ax, mx + 31, ys["dec"] + 2.3, "no", size=8, color=C["bad"], weight="bold")
    side(ys["put"], "Another worker already recorded it:\ntreat as success and carry on", C["grey"])
    arrow(ax, (mx + 26, ys["put"]), (rx - 26.5, ys["put"]))
    note(ax, mx + 31, ys["put"] + 2.3, "already exists", size=8, color=C["gold"], weight="bold")
    arrow(ax, (rx, ys["put"] - 4.4), (mx + w / 2 + 0.5, ys["del"] + 0.5), rad=-0.15, lw=1.6, color="#777")
    # no-message loop
    lx1, lx2 = mx - 29.5, mx - 33
    ax.plot([mx - 26, lx1, lx1], [ys["got"], ys["got"], ys["poll"] - 1.0], color="#777", lw=1.6, zorder=5)
    arrow(ax, (lx1, ys["poll"] - 1.0), (mx - w / 2 - 0.3, ys["poll"] - 1.0), color="#777", lw=1.6)
    note(ax, lx1 - 1, (ys["got"] + ys["poll"]) / 2 + 1, "no: poll again", size=8, color=C["bad"], ha="right", weight="bold")
    # loop back from the last step
    ax.plot([mx - w / 2, lx2, lx2], [ys["emit"], ys["emit"], ys["poll"] + 1.0], color="#777", lw=1.6, zorder=5)
    arrow(ax, (lx2, ys["poll"] + 1.0), (mx - w / 2 - 0.3, ys["poll"] + 1.0), color="#777", lw=1.6)
    # side notes (left)
    box(ax, 2, 86, 30, 22, "SIGTERM\n(deploy, Spot, scale-in)\n\nfinish the current image,\nhand unstarted\nmessages back\n(visibility 0), exit", C["net"], size=8, fill="#e7f5ff", tcolor="#0b3d66")
    box(ax, 2, 58, 30, 18, "Health check\n\nheartbeat file touched\nevery loop; older than\n180 s means ECS\nreplaces the task", C["net"], size=8, fill="#e7f5ff", tcolor="#0b3d66")
    box(ax, 2, 28, 30, 22, "Idempotent by design\n\nkey = bucket/key#etag,\nwritten only if absent,\nso retries and\nduplicates cannot\ncreate duplicate work", C["net"], size=8, fill="#e7f5ff", tcolor="#0b3d66")
    save(fig, "03-worker-flow.png")


if __name__ == "__main__":
    sequence()
    worker_flow()
    import importlib.util  # the remaining diagrams live in a second module so each stays readable
    extra = Path(__file__).with_name("build_diagrams_ops.py")
    if extra.exists():
        spec = importlib.util.spec_from_file_location("build_diagrams_ops", extra)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main()

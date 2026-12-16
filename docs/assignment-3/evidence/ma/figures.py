"""Editable source for the black-on-white English figures. Run with Python 3.9+."""
from html import escape
from pathlib import Path


class Figure:
    def __init__(self, title, caption, height):
        self.content = [
            (f'<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="{height}" '
            f'viewBox="0 0 1440 {height}" role="img" aria-labelledby="title desc">'),
            f'<title id="title">{escape(title)}</title><desc id="desc">{escape(caption)}</desc>',
            ('<defs><marker id="end" viewBox="0 0 12 10" refX="11" refY="5" markerWidth="9" '
            'markerHeight="9" orient="auto"><path d="M0 0 L12 5 L0 10Z" fill="#000"/></marker></defs>'),
            '<rect width="100%" height="100%" fill="#fff"/>',
            '<g font-family="Times New Roman, SimSun, serif" fill="#000">',
        ]
        self.text(44, 55, title, 38, bold=True, start=True)
        self.text(45, 94, caption, 22, start=True)
        self.line([(44, 117), (1396, 117)], weight=2.5)

    def text(self, x, y, value, size=21, *, bold=False, start=False, bg=False):
        alignment = "start" if start else "middle"
        halo = ' stroke="#fff" stroke-width="9" paint-order="stroke"' if bg else ""
        self.content.append(f'<text x="{x}" y="{y}" font-size="{size}" '
                            f'font-weight="{700 if bold else 400}" text-anchor="{alignment}"'
                            f'{halo}>{escape(value)}</text>')

    def line(self, points, *, dash=False, arrow=False, weight=2):
        data = " ".join(f"{x},{y}" for x, y in points)
        end = ' marker-end="url(#end)"' if arrow else ""
        style = ' stroke-dasharray="9 7"' if dash else ""
        self.content.append(f'<polyline points="{data}" stroke="#000" stroke-width="{weight}" '
                            f'fill="none"{style}{end}/>')

    def arrow(self, a, b, label=None, *, dash=False):
        self.line([a, b], arrow=True, dash=dash)
        if label:
            self.text((a[0]+b[0])/2, a[1]-10, label, 23, bg=True)

    def rect(self, x, y, w, h, *, dash=False):
        dashed = ' stroke-dasharray="10 7"' if dash else ""
        self.content.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" stroke="#000" '
                            f'stroke-width="2" fill="#fff"{dashed}/>')

    def box(self, x, y, w, h, title, *details, dash=False):
        self.rect(x, y, w, h, dash=dash)
        top = y + h/2 - 14*len(details) + 7
        self.text(x + w/2, top, title, 24, bold=True)
        for i, detail in enumerate(details):
            self.text(x+w/2, top+30+i*27, detail, 22)

    def section(self, y, label):
        self.text(44, y, label, 24, bold=True, start=True)

    def save(self, stem):
        out = Path(__file__).resolve().parent / (stem+".svg")
        out.write_bytes("\n".join(self.content + ["</g></svg>", ""]).encode("utf-8"))


def logical():
    f = Figure("01    From a diagnostic script to a task controller",
               "Only the task controller grants permission. Detection, execution and later quality review have separate outputs.", 910)
    f.section(158, "Part II    Recorded simulation path")
    for i, (title, detail) in enumerate([
            ("Camera observation", "Expected sleeve hold"),
            ("Fixed RND-OE method", "Phase-specific alert"),
            ("Scripted preflight", "Refresh before recovery"),
            ("Bounded demonstration", "Macro and geometry check")]):
        x = 44+351*i
        f.box(x, 181, 298, 95, title, detail)
        if i:
            f.arrow((x-53, 229), (x-3, 229))
    f.line([(44, 309), (1396, 309)])
    f.section(350, "Part III    One writer, two replaceable boundaries")
    f.box(44, 382, 345, 109, "Household gateway", "Session and HTTP", "Edge cases A–D tested")
    f.box(44, 558, 345, 109, "Software driver", "A–F commands and snapshots", "Synthetic inputs only")
    f.box(541, 382, 358, 285, "Engine and Runtime", "Own task, stop and authority",
          "Check the current generation", "Reserve budget and log intent",
          "Recheck before every send", "Commit one terminal outcome")
    f.box(1051, 382, 345, 109, "Simulator adapter", "Offline diagnostics only",
          "Live control pending", dash=True)
    f.box(1051, 558, 345, 109, "Software adapter", "One queued motion", "Checked at the software sink")
    for y, label, back, dash in [(415, "intent", "view", True), (591, "intent", "view", False)]:
        f.arrow((389, y), (538, y), label)
        f.arrow((541, y+48), (392, y+48), back)
        f.arrow((899, y), (1048, y), "order", dash=dash)
        f.arrow((1051, y+48), (902, y+48), "feedback", dash=dash)
    f.box(150, 741, 510, 100, "Detection port", "Frozen RND-OE or phase distance on RGB replay")
    f.box(780, 741, 510, 100, "SQLite journal", "Requests, decisions, stops and later reviews")
    f.line([(600, 667), (600, 704), (405, 704), (405, 739)], arrow=True)
    f.line([(840, 667), (840, 704), (1035, 704), (1035, 739)], arrow=True)
    f.text(720, 884, "Solid outlines show implemented components in their stated scope. Dashed outlines show open integration work.")
    f.save("logical")


def sequence():
    f = Figure("02    Can a pause still stop an accepted recovery?",
               "Read downward. Both branches start from the same durable acceptance. The command and decision IDs remain linked.", 1090)
    actors = [("User port", 142), ("Engine", 432), ("Score worker", 718),
              ("SQLite", 1004), ("Adapter", 1290)]
    for label, x in actors:
        f.box(x-100, 142, 200, 58, label)
        f.line([(x, 200), (x, 1018)], dash=True, weight=1.1)

    def msg(src, dst, y, label):
        f.arrow((actors[src][1], y), (actors[dst][1], y), label)

    msg(2, 1, 243, "Held-phase score")
    msg(1, 4, 292, "Revoke authority, advance the generation and request HALT")
    msg(4, 1, 339, "Acknowledgement only. Takeover remains locked.")
    msg(4, 1, 386, "Current rest samples, empty queue and installed barrier")
    msg(1, 4, 433, "Request a new observation for the same recovery")
    msg(4, 1, 480, "Fresh frame and registered proposal reference")
    msg(1, 2, 527, "Score fresh features")
    msg(2, 1, 573, "New score for the same phase")
    msg(1, 3, 620, "Commit ORDER_ACCEPTED and debit one attempt")
    f.rect(42, 640, 1354, 41)
    f.text(65, 668, "A    Pause arrives before the next dispatch check", 23, bold=True, start=True)
    msg(0, 1, 720, "Pause")
    msg(1, 4, 765, "Revoke the command and issue HALT. No recovery is sent.")
    f.rect(42, 786, 1354, 41)
    f.text(65, 814, "B    No revocation arrives and every check still passes", 23, bold=True, start=True)
    msg(1, 3, 865, "Commit DISPATCH_PREPARED or stop on failure")
    msg(1, 4, 912, "Recheck authority, budgets and image age, then send one bounded order")
    msg(4, 1, 960, "Segment finished. The controller requests fresh evidence of a hold.")
    msg(1, 0, 1008, "Publish checked state")
    f.text(720, 1060, "The task journal and the adapter are separate systems. An interrupted send is never retried automatically.")
    f.save("sequence")


def deployment():
    f = Figure("03    Where each experiment runs",
               "Each row has its own process boundary and evidence. Only the first row accepts household requests.", 850)
    for y, title, boxes, labels in [
        (165, "A    Browser prototype on the local computer", [
            ("Edge", "Authenticated local session", "Household or maintainer"),
            ("Python application", "Gateway, controller and log", "Separate scoring process"),
            ("Software adapter", "One queued motion", "No robot connection")],
         ("HTTP", "orders")),
        (375, "B    Independent stop experiment on one Windows workstation", [
            ("Diagnostic controller", "Local Runtime process", "No browser or policy"),
            ("Private pipe", "Same-host clock probes", "STEP and HALT only"),
            ("Isaac Sim 4.5", "Separate device process", "One writer, 68 channels")],
         ("order", "input")),
        (585, "C    Whole-garment experiments and later review", [
            ("Frozen pilot plan", "Three seeds, two conditions", "One garment per batch"),
            ("Isaac Sim runs", "Direct contact or pads", "Keep separate trial IDs"),
            ("Offline assessment", "Mesh screen and review", "No control connection")],
         ("run", "files")),
    ]:
        f.section(y, title)
        for i, (label, line1, line2) in enumerate(boxes):
            x = 44 + i * 490
            f.box(x, y+25, 372, 116, label, line1, line2)
            if i:
                f.arrow((x-118, y+83), (x-3, y+83), labels[i-1])
    f.line([(44, 765), (1396, 765)], weight=1.5)
    f.text(720, 807, "A stop measured in B cannot certify a fold in C. Online control from A to Isaac remains disabled.", 23, bold=True)
    f.save("deployment")


def technology():
    f = Figure("04    How data moves through the prototype",
               "Only a checked proposal can become a command. Review data leaves the control path after the trial.", 858)
    f.section(158, "Online software path")
    for i, (title, desc, detail) in enumerate([
            ("Local HTTP", "Session and role", "Request ID and intent"),
            ("Python controller", "One writer and revocation", "Task ID and generation"),
            ("Device port", "Check again before send", "Command ID and expiry"),
            ("Software sink", "Record actual dispatch", "Feedback and samples")]):
        x = 44 + 352*i
        f.box(x, 193, 296, 126, title, desc, detail)
        if i:
            f.arrow((x-56, 256), (x-3, 256))
    f.line([(1248, 319), (1248, 364), (653, 364), (653, 322)], arrow=True)
    f.text(947, 357, "Ordered feedback", 20)
    f.box(44, 436, 383, 122, "SQLite transactions", "Receipts, budgets and events", "Versioned settings and audit")
    f.box(528, 436, 382, 122, "Scoring process", "Phase and feature vector", "Discard late scores")
    f.box(1013, 436, 383, 122, "Online Isaac port", "Missing task capabilities", "Locked at assembly", dash=True)
    f.line([(457, 319), (457, 384), (235, 384), (235, 434)], arrow=True)
    f.line([(547, 319), (547, 395), (719, 395), (719, 434)], arrow=True)
    f.line([(913, 319), (913, 393), (1204, 393), (1204, 434)], dash=True, arrow=True)
    f.section(625, "Offline evidence")
    f.box(44, 651, 630, 122, "Historical frames and detector comparison",
          "Frozen RGB encoder, RND-OE and phase distance", "Compare window decisions with a shared clock and input")
    f.box(766, 651, 630, 122, "Independent run checks",
          "Python and NumPy verify raw samples and mesh data", "Bind the plan, trial and review with SHA-256 digests")
    f.text(720, 824, "Solid paths ran in the stated scope. The dashed path is a proposed connection.", 21)
    f.save("technology")


if __name__ == "__main__":
    logical()
    sequence()
    deployment()
    technology()

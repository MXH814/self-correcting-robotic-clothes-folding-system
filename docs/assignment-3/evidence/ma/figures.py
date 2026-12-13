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
            self.text((a[0]+b[0])/2, a[1]-10, label, 19, bg=True)

    def rect(self, x, y, w, h, *, dash=False):
        dashed = ' stroke-dasharray="10 7"' if dash else ""
        self.content.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" stroke="#000" '
                            f'stroke-width="2" fill="#fff"{dashed}/>')

    def box(self, x, y, w, h, title, *details, dash=False):
        self.rect(x, y, w, h, dash=dash)
        top = y + h/2 - 14*len(details) + 7
        self.text(x + w/2, top, title, 24, bold=True)
        for i, detail in enumerate(details):
            self.text(x+w/2, top+30+i*27, detail, 20)

    def section(self, y, label):
        self.text(44, y, label, 24, bold=True, start=True)

    def save(self, stem):
        out = Path(__file__).resolve().parent / (stem+".svg")
        out.write_text("\n".join(self.content + ["</g></svg>", ""]), encoding="utf-8")


def logical():
    f = Figure("01    From a diagnostic script to a task controller",
               "Only the task controller grants permission. Detection, execution and later quality review have separate outputs.", 910)
    f.section(158, "Part II    •    Recorded simulation path")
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
    f.section(350, "Part III    •    One writer, two replaceable boundaries")
    f.box(44, 382, 345, 109, "Household gateway", "Hu • session and HTTP", "Pending integration", dash=True)
    f.box(44, 558, 345, 109, "Software driver", "A–F commands and snapshots", "Synthetic inputs only")
    f.box(541, 382, 358, 285, "Engine and Runtime", "Own task, stop and authority",
          "Check the current generation", "Reserve budget and log intent",
          "Recheck before every send", "Commit one terminal outcome")
    f.box(1051, 382, 345, 109, "Simulator adapter", "Zhang • SDK and measurements",
          "Pending integration", dash=True)
    f.box(1051, 558, 345, 109, "Software adapter", "Receipts, samples and faults", "Counts recorded operations")
    for y, label, back, dash in [(415, "intent", "view", True), (591, "intent", "view", False)]:
        f.arrow((389, y), (538, y), label, dash=dash)
        f.arrow((541, y+48), (392, y+48), back, dash=dash)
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
    msg(1, 4, 292, "Engine confirms an alert, revokes authority, raises generation and requests HALT")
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
    msg(1, 4, 765, "Revoke the accepted command and issue HALT. No recovery is sent.")
    f.rect(42, 786, 1354, 41)
    f.text(65, 814, "B    No revocation arrives and every check still passes", 23, bold=True, start=True)
    msg(1, 3, 865, "Commit DISPATCH_PREPARED or stop on failure")
    msg(1, 4, 912, "Recheck authority, budgets and image age, then send one bounded order")
    msg(4, 1, 960, "Segment finished. The controller requests fresh evidence of a hold.")
    msg(1, 0, 1008, "Publish checked state")
    f.text(720, 1060, "The task journal and the adapter are separate systems. An interrupted send is never retried automatically.")
    f.save("sequence")


def deployment():
    f = Figure("03    Technology and deployment boundaries",
               "The reference run uses one Windows workstation, a local database and a software device. Simulator timings remain open.", 865)
    f.rect(44, 152, 1352, 600)
    f.text(68, 190, "Local workstation    /    Python 3.9+ application", 25, start=True, bold=True)
    f.box(83, 231, 328, 106, "Fixture driver", "Controllable time or real clock", "No SDK dependency")
    f.box(553, 231, 330, 106, "Control loop", "Serialized state changes", "Stop requests have priority")
    f.box(1025, 231, 328, 106, "One scoring worker", "Features in, score out", "Late results are discarded")
    f.arrow((411, 282), (550, 282), "submit")
    f.arrow((883, 282), (1022, 282), "future")
    f.box(83, 414, 328, 114, "Browser and gateway", "127.0.0.1 only", "Awaiting serve()", dash=True)
    f.box(553, 414, 330, 114, "Embedded SQLite", "Single writer, full sync", "Private file or memory")
    f.box(1025, 414, 328, 114, "Synthetic device", "No hardware connection", "Fault injection enabled")
    f.line([(247, 414), (247, 380), (486, 380), (486, 311), (551, 311)], dash=True, arrow=True)
    f.arrow((718, 337), (718, 412))
    f.line([(883, 313), (951, 313), (951, 470), (1022, 470)], arrow=True)
    f.line([(951, 470), (951, 662), (1022, 662)], dash=True, arrow=True)
    f.box(1025, 600, 328, 119, "Isolated Isaac process", "Transport and clock mapping", "Awaiting create_adapter()", dash=True)
    f.box(83, 600, 800, 119, "Separate offline processes",
          "RGB replay with a frozen encoder and two detectors",
          "Review of completed tasks and paired trial accounting")
    f.line([(718, 528), (718, 598)], arrow=True)
    f.text(720, 797, "Solid paths were exercised locally. Dashed paths require the gateway or the simulator workstation.")
    f.text(720, 832, "The simulation connection replaces the synthetic port. Neither the browser nor the model can issue device commands.")
    f.save("deployment")


if __name__ == "__main__":
    logical()
    sequence()
    deployment()

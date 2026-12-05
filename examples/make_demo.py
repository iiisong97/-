"""Generate a SMALL SYNTHETIC demo case (paper PDF + template PPTX + figure).

This is a toy fixture for exercising the pipeline and for the minimal example in
README.md. It is NOT an official case, and its numbers are invented for the
fixture only.

    python examples/make_demo.py --out /tmp/deck-demo
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def make_figure(path: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    x = np.linspace(0, 10, 60)
    y = 1 - np.exp(-x / 3.0) + 0.02 * np.sin(x * 3)
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=200)
    ax.plot(x, y, color="#1f4e79", lw=2, label="treated")
    ax.plot(x, 1 - np.exp(-x / 6.0), color="#c00000", lw=2, ls="--", label="control")
    ax.set_xlabel("time (h)")
    ax.set_ylabel("normalised response")
    ax.set_title("Synthetic demo data (not a real result)")
    ax.axvspan(8, 10, color="#d9d9d9", alpha=0.55, lw=0)
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def make_paper(path: Path, figure: Path):
    from matplotlib.backends.backend_pdf import PdfPages
    import matplotlib.pyplot as plt
    import matplotlib.image as mpimg

    pages = []
    p1 = [
        ("title", "A Synthetic Study of Response Kinetics in Model Systems"),
        ("authors", "A. Author, B. Author — Demo Institute"),
        ("h2", "Abstract"),
        ("p", "We ask whether a simple first-order model explains the measured response of a model system. "
              "We ran 24 controlled trials at five time points and fitted a two-parameter model. "
              "The treated group reached 92% of its plateau within 4.2 h, compared with 61% in controls (p < 0.01). "
              "The model reproduces the median curve with RMSE = 0.031, but it does not explain the slow tail above 8 h."),
        ("h2", "1. Introduction"),
        ("p", "Response kinetics are usually summarised by a single time constant, yet many systems show a fast phase "
              "and a slow tail. Prior work has focused on the fast phase because it is easy to measure. "
              "The slow tail matters for dosing schedules, and it remains poorly characterised."),
        ("h2", "2. Methods"),
        ("p", "Samples were prepared at three concentrations and held at 25 °C. Response was recorded every 15 min for 12 h. "
              "We fitted y(t) = A(1 - exp(-t/tau)) by least squares, with bootstrap confidence intervals (n = 24)."),
    ]
    p2 = [
        ("h2", "3. Results"),
        ("p", "The treated group reached 92% of plateau at 4.2 h; controls reached 61% at the same time. "
              "The fitted time constant was 2.8 h (95% CI 2.5-3.1) for treated samples and 5.9 h (95% CI 5.2-6.7) for controls. "
              "Residuals are structureless below 8 h but show a consistent positive bias above 8 h."),
        ("figure", str(figure)),
        ("p", "Figure 1. Normalised response over time for treated and control samples. The dashed control curve "
              "approaches its plateau more slowly; the shaded region marks the unresolved slow tail."),
        ("h2", "4. Discussion"),
        ("p", "The fast phase is consistent with a single dominant process. The slow tail is not explained by the model "
              "and may reflect a second population of binding sites."),
        ("h2", "5. Limitations"),
        ("p", "The study uses one model system and three concentrations, so the parameters may not transfer to other systems. "
              "The 12 h window is too short to identify the slow tail, and no independent cohort was measured."),
        ("h2", "6. Conclusion"),
        ("p", "A two-parameter model captures the fast phase but not the slow tail. Reporting both phases separately "
              "is necessary before the model is used for scheduling."),
    ]

    with PdfPages(path) as pdf:
        for blocks in (p1, p2):
            fig = plt.figure(figsize=(8.27, 11.69))
            y = 0.93
            for kind, text in blocks:
                if kind == "title":
                    fig.text(0.08, y, text, fontsize=15, weight="bold", va="top", wrap=True)
                    y -= 0.06
                elif kind == "authors":
                    fig.text(0.08, y, text, fontsize=9, va="top")
                    y -= 0.05
                elif kind == "h2":
                    fig.text(0.08, y, text, fontsize=11, weight="bold", va="top")
                    y -= 0.035
                elif kind == "p":
                    fig.text(0.08, y, text, fontsize=9, va="top", wrap=True)
                    y -= 0.035 + 0.018 * (len(text) // 95)
                elif kind == "figure":
                    ax = fig.add_axes([0.12, y - 0.30, 0.76, 0.26])
                    ax.imshow(mpimg.imread(text))
                    ax.axis("off")
                    y -= 0.31
            pdf.savefig(fig)
            plt.close(fig)


def make_template(path: Path):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    prs = Presentation()
    # Keep the built-in 4:3 geometry: python-pptx does not rescale layouts when
    # the slide size changes, and a real 16:9 template would bring its own layouts.
    # A cover and a section sample slide make the template look like a real deck.
    cover = prs.slides.add_slide(prs.slide_layouts[0])
    cover.shapes.title.text = "Template cover placeholder"
    if len(cover.placeholders) > 1:
        cover.placeholders[1].text = "Subtitle placeholder"
    sec = prs.slides.add_slide(prs.slide_layouts[2])
    sec.shapes.title.text = "Section placeholder"
    prs.save(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo_case")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    (out / "materials").mkdir(parents=True, exist_ok=True)
    fig = out / "materials" / "figure1.png"
    paper = out / "materials" / "paper.pdf"
    tpl = out / "materials" / "template.pptx"
    make_figure(fig)
    make_paper(paper, fig)
    make_template(tpl)
    case = {
        "case_id": "demo-synthetic-001",
        "task": "Turn the attached paper into a 10-minute seminar deck using the supplied template.",
        "template": "materials/template.pptx",
        "paper": "materials/paper.pdf",
        "constraints": {"audience": "group seminar", "duration_min": 10, "slide_count": 8, "language": "en"},
        "output_contract": {"required_files": ["deck.pptx", "deck.pdf", "result.json"]},
    }
    (out / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case": str(out / "case.json"), "figure": str(fig), "paper": str(paper), "template": str(tpl)}, indent=2))


if __name__ == "__main__":
    main()

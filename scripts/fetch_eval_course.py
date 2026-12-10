"""Downloads the evaluation course: MIT 6.0001 (Fall 2016) lectures 1-3 with their slides
and MIT's human-made captions, from MIT OpenCourseWare (CC BY-NC-SA 4.0).

    python scripts/fetch_eval_course.py [--out data/eval]

Writes OUT/lec1.vtt ... (ground truth for scripts/evaluate.py) and
OUT/MIT 6.0001/Lecture N - <title>.mp4 + Lecture N slides.pdf (the course to index).
About 300 MB. Files already present are skipped.
"""
import argparse
import os
import re
import shutil
import urllib.request

OCW = "https://ocw.mit.edu"
COURSE = f"{OCW}/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016"
LECTURES = [
    (1, "What is Computation", "lecture-1-what-is-computation"),
    (2, "Branching and Iteration", "lecture-2-branching-and-iteration"),
    (3, "String Manipulation, Guess and Check, Approximations, Bisection",
     "lecture-3-string-manipulation-guess-and-check-approximations-bisection"),
]
HEADERS = {"User-Agent": "Mozilla/5.0 (TOBU evaluation)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print(f"  have {os.path.basename(path)}")
        return
    print(f"  get  {os.path.basename(path)}", flush=True)
    tmp = path + ".part"
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    os.replace(tmp, path)


def first(pattern, html, what):
    m = re.search(pattern, html)
    if not m:
        raise SystemExit(f"Could not find the {what} on OCW; the page layout may have changed.")
    return m.group(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data", "eval"))
    out = os.path.abspath(ap.parse_args().out)
    course = os.path.join(out, "MIT 6.0001")
    os.makedirs(course, exist_ok=True)
    for n, title, slug in LECTURES:
        print(f"Lecture {n}")
        page = get(f"{COURSE}/resources/{slug}/")
        vtt = first(r"/courses/[^\"]*\.vtt", page, f"lecture {n} captions")
        mp4 = first(r"https?://[^\"]*\.mp4", page, f"lecture {n} video")
        slides = first(rf"/courses/[^\"]*Lec{n}\.pdf", get(f"{COURSE}/resources/mit6_0001f16_lec{n}/"), f"lecture {n} slides")
        download(OCW + vtt, os.path.join(out, f"lec{n}.vtt"))
        download(OCW + slides, os.path.join(course, f"Lecture {n} slides.pdf"))
        download(mp4, os.path.join(course, f"Lecture {n} - {title}.mp4"))
    with open(os.path.join(course, ".SOURCE.txt"), "w") as f:
        f.write(f"MIT 6.0001 Introduction to Computer Science and Programming in Python, Fall 2016.\n{COURSE}/\n"
                "Licence: CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/\n")
    print(f"\nCaptions: {out}\nCourse:   {course}")


if __name__ == "__main__":
    main()

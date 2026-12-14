# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

The interface is a React app shipped inside an Electron desktop shell (Windows, macOS, Linux AppImage). It is web for design purposes.

## Users

University students revising their own courses. They use TOBU in many situations: late-night revision before exams, daytime in a library or study group (often sharing a screen), quick one-minute look-ups anywhere, and live during a lecture (recording, quick searches on a small desk).

## Product Purpose

"Ctrl+F for your lectures." A student points TOBU at a course folder of lecture recordings, slides and notes. TOBU transcribes and indexes everything on their own computer, so they can ask a question in their own words and land on the exact moment in a lecture, or the right page in the slides.

Success for a new student (inferred: the user answered "idk"): within five minutes they ask a question and land on the moment in a lecture where it was explained.

## Positioning

Search by meaning across a whole course's recordings, slides and notes, linked to each other: the slide on screen at that moment, and the lecture moments where each slide was discussed. It runs fully offline: nothing is uploaded.

## Operating Context

Students study with lecture videos, PDF slide decks and their own notes. TOBU sits beside those: results play from the matched second, slides open on the matched page, quotes copy with their source.

## Capabilities and Constraints

- Search modes: Moments (ranked passages) and Across the course (a topic followed through every lecture). Filters: kind of file, course.
- Library: course folders watched for new files, add from a link, live microphone recording, per-file indexing state.
- Settings: transcription quality, search language (English or 50+ languages), appearance.
- First run downloads the AI models once (about 1 to 2 GB), then works offline.
- Must keep working on a laptop without a graphics card. UI interactions must stay fast while indexing runs in the background.

## Brand Commitments

- Name: TOBU.
- Mascot: a red panda (client/public/logo.svg). The user asked for the visual brand to draw on the red panda.
- Feels wrong if: corporate or enterprise-looking, or generic "AI-made" with no visual brand.

## Evidence on Hand

- Real demo library: MIT OpenCourseWare 6.0001 lectures and slides (CC BY-NC-SA), used for screenshots and the sample course.
- No testimonials, usage figures or reviews exist. Do not invent any.

## Product Principles

1. Land on the moment: every result says where it is (12:31, p. 7) and opens there.
2. Private by default: everything stays on the student's computer.
3. Teach by doing: empty states and the first-run tour show the next action, not a manual.
4. Calm under pressure: exam-week use, so nothing in the way, nothing that makes them wait.

## Accessibility & Inclusion

Body text at WCAG AA contrast in light and dark themes. Respects reduced-motion. Text size option (small, medium, large). Keyboard: "/" focuses search, arrows move through results, Escape closes the preview.

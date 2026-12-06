# imsc-text-check

Offline static subset checker for UTF-8 TTML subtitles targeting IMSC 1.3 Text Profile and EBU-TT-D 1.0.1.

[![Checks](https://github.com/bde-labs/imsc-text-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/imsc-text-check/actions/workflows/checks.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.10+, zero dependencies):

```sh
# Run without installing on a TTML file
uvx --from git+https://github.com/bde-labs/imsc-text-check imsc-text-check --target imsc1.3-text captions.ttml

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/imsc-text-check
imsc-text-check --target ebu-tt-d-1.0.1 --json captions.ttml

# Or clone the repository and run on the bundled synthetic samples
git clone https://github.com/bde-labs/imsc-text-check.git && cd imsc-text-check
python3 -B -m imsc_text_check --target imsc1.3-text samples/valid-imsc13.ttml
python3 -B -m imsc_text_check --target ebu-tt-d-1.0.1 --json samples/valid-ebu-tt-d.ttml
```

Example output from `samples/valid-imsc13.ttml` (exits 0 with no findings printed). Example output from `samples/fail.ttml` (exits 1):

```text
samples/fail.ttml:2 profile-signal error: Image Profile removed in 1.3: http://www.w3.org/ns/ttml/profile/imsc1.2/image
samples/fail.ttml:2 profile-signal warning: missing IMSC 1.3 Text Profile designator (http://www.w3.org/ns/ttml/profile/imsc1.3/text)
samples/fail.ttml:p_bad time-expr error: end (00:00:05.000) must be > begin (00:00:06.000)
samples/fail.ttml:r_noext region-extent error: region 'r_noext' is missing required tts:extent
samples/fail.ttml:r_oob region-geometry error: region 'r_oob' extends outside root container 0%-100%
samples/fail.ttml:2 banned-attr error: ttp:displayAspectRatio and ittp:aspectRatio must not appear together (IMSC 8.1.5)
```

## Overview

Check UTF-8 TTML files offline with Python 3.10 or later. No third-party packages are required. Run `bash check` to execute the offline test suite and sample checks.

Files are checked in order. Pass `--target {imsc1.3-text,ebu-tt-d-1.0.1}` and optionally `--json`. Exit status `0` means no errors, `1` means at least one error, and `2` means an invalid command or fatal file error. Warnings alone do not fail. JSON output includes findings and counts of errors, warnings, and fatal files.

## Checks and behavior

The checks cover profile signalling (IMSC 1.3 sections 6.2, 8.10 and I.2; EBU-TT-D schema), timing expressions (IMSC 8.1.12, 8.1.26 and 8.1.29; EBU-TT-D 4.12), extent and origin (IMSC 8.1.6 and 8.1.7; EBU-TT-D distribution types), region geometry (IMSC 8.13.1–8.13.3), and selected prohibited attributes (IMSC 8.1.5, 8.1.8, 8.1.13 and 8.1.25; EBU-TT-D font size).

For IMSC, a region's `tts:extent`, `tts:origin` and `tts:position` are resolved through TTML style association: referenced styles (including chains), nested `style` children, then the region's own attributes. Geometry checks use the resolved values. For EBU-TT-D, `tts:origin` and `tts:extent` must both appear as attributes on every region (EBU-TT-D 3.1.3.1). When presentation is evaluated, `initial` elements in `head/styling` replace the default `showBackground`, `backgroundColor`, `opacity`, `display` and `visibility` values; a later `initial` wins, and a region's own specified style wins over them. An `initial` with a `condition` other than the literal `true` is ignored, because conditions are not evaluated.

## Non-goals

This is a static subset checker, not a full IMSC or EBU-TT-D conformance validator. It does not perform rendering, font/character-set checks, Hypothetical Render Model (HRM) complexity checks, `timeContainer="seq"` evaluation, non-UTF-8 encoding decoding, or accessibility certification.

## Contributing

Bug reports, edge-case fixtures, and feedback are welcome via [Issues](https://github.com/bde-labs/imsc-text-check/issues) and [Discussions](https://github.com/bde-labs/imsc-text-check/discussions). Run `bash check` locally before opening a pull request.

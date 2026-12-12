#!/usr/bin/env python3
"""
ffx-downgrader-terminal.py - Downgrade Adobe After Effects .ffx preset
files so they open in an older After Effects version.

Supported targets: After Effects 2026, 2025, 2024, 2023, 2022, 2021,
2020, CC 2019 and CC 2018.

Works on Linux, macOS and Windows. Needs only Python 3.8+, no packages.

Usage
-----
Interactive (asks three questions):
    python3 ffx-downgrader-terminal.py

Direct:
    python3 ffx-downgrader-terminal.py PATH [-t 2020] [-o OUTPUT_FOLDER]
    python3 ffx-downgrader-terminal.py PATH --info      (only show versions)

How it works
------------
A .ffx file is a RIFX container (big-endian RIFF):

    "RIFX" <u32 size> "FaFX"
        "head" <u32 size=16>  [u32 3] [u32 MAJOR] [u32 MINOR] [u32 flags]
        "LIST" ... the actual preset data ...

MAJOR/MINOR is the "file format version" After Effects stamps on the
file. AE refuses to open a file whose MAJOR is higher than its own, and
uses MAJOR.MINOR to decide how to read the rest. This script finds the
real `head` chunk by walking the RIFX structure (it never scans for a
lucky byte, which could hit an unrelated byte and corrupt the file),
then writes the MAJOR.MINOR pair that the target release itself writes
when saving.

Note that AE CC 2019, 2020, 2021 and 2022 all share MAJOR 93 (0x5D);
they differ only by MINOR. That is why 2020/2021 need the minor value
patched too, and why the older "byte-only" table stopped at 2022.

File-format versions per release (the pair AE writes on save). They come
from projects saved by each release (see the py-aep project's
docs/file_format.md, "File versions"); the .ffx `head` chunk uses the
same numbering, e.g. an AE 2022 preset carries 93.43 and an AE 2026
preset 97.x:

    CC 2018 (15.x)  92.14
    CC 2019 (16.x)  93.5
    2020    (17.x)  93.22
    2021    (18.x)  93.29
    2022    (22.x)  93.43
    2023    (23.x)  94.9
    2024    (24.x)  95.6
    2025    (25.x)  96.9
    2026    (26.x)  97.2

Limits: this only changes the version stamp. A preset that uses effects
or features that don't exist in the older After Effects can still fail
to apply, or come in with those parts missing. Older than CC 2018 is not
supported: CC 2017 and earlier use different values that aren't
confirmed, and very old versions (CS5.5/CS6) store text differently, so
a version patch alone makes them crash.
"""

import argparse
import shutil
import struct
import sys
from pathlib import Path

# --- Target releases --------------------------------------------------------
# year -> (label, app major version, file-format major, file-format minor)
RELEASES = {
    2026: ("After Effects 2026", 26, 97, 2),
    2025: ("After Effects 2025", 25, 96, 9),
    2024: ("After Effects 2024", 24, 95, 6),
    2023: ("After Effects 2023", 23, 94, 9),
    2022: ("After Effects 2022", 22, 93, 43),
    2021: ("After Effects 2021", 18, 93, 29),
    2020: ("After Effects 2020", 17, 93, 22),
    2019: ("After Effects CC 2019", 16, 93, 5),
    2018: ("After Effects CC 2018", 15, 92, 14),
}

# Accept the internal app version too ("17" -> 2020, "15" -> 2018, ...).
APP_VERSION_TO_YEAR = {app: year for year, (_, app, _, _) in RELEASES.items()}


def format_version_of(year):
    _, _, major, minor = RELEASES[year]
    return major, minor


def describe_format_version(major, minor):
    """Best guess at which After Effects saved a file with this stamp."""
    exact = [y for y, (_, _, ma, mi) in RELEASES.items() if (ma, mi) == (major, minor)]
    if exact:
        return RELEASES[exact[0]][0]
    if major == 93:
        # 93 is shared by CC 2019 .. 2022; the minor grows with each release.
        candidates = sorted(
            (mi, y) for y, (_, _, ma, mi) in RELEASES.items() if ma == 93
        )
        guess = candidates[0][1]
        for mi, y in candidates:
            if minor >= mi:
                guess = y
        return f"{RELEASES[guess][0]} (approx.)"
    same_major = [y for y, (_, _, ma, _) in RELEASES.items() if ma == major]
    if same_major:
        return RELEASES[same_major[0]][0]
    if major > RELEASES[max(RELEASES)][2]:
        return "a newer After Effects than 2026"
    if major < RELEASES[2018][2]:
        return "an After Effects older than CC 2018"
    return "unknown After Effects version"


# --- RIFX parsing -----------------------------------------------------------

class FfxError(Exception):
    pass


def find_head_chunk(data):
    """
    Walks the top-level chunks of a RIFX/FaFX file and returns the offset of
    the `head` chunk's data and its size.
    """
    if len(data) < 12 or data[0:4] != b"RIFX":
        raise FfxError("not a valid .ffx file (missing RIFX header)")
    if data[8:12] != b"FaFX":
        form = data[8:12].decode("latin-1", "replace")
        raise FfxError(f"not an After Effects preset (form type is '{form}', expected 'FaFX')")

    end = min(len(data), 8 + struct.unpack(">I", data[4:8])[0])
    pos = 12
    while pos + 8 <= end:
        chunk_id = data[pos:pos + 4]
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if chunk_id == b"head":
            if size < 12 or body + size > len(data):
                raise FfxError(f"'head' chunk has an unexpected size ({size} bytes)")
            return body, size
        pos = body + size + (size & 1)  # chunks are padded to an even size
    raise FfxError("no 'head' chunk found (file may be damaged)")


def read_format_version(data):
    body, _ = find_head_chunk(data)
    major, minor = struct.unpack(">II", data[body + 4:body + 12])
    return major, minor


def write_format_version(data, major, minor):
    body, _ = find_head_chunk(data)
    data[body + 4:body + 12] = struct.pack(">II", major, minor)


# --- File handling ----------------------------------------------------------

def find_ffx_files(path):
    """Returns a list of .ffx files, whether path is a file or a folder."""
    if path.is_file():
        if path.suffix.lower() != ".ffx":
            print(f"Warning: {path} doesn't look like a .ffx file, skipping.")
            return []
        return [path]
    if path.is_dir():
        return sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() == ".ffx")
    return []


def unique_path(path):
    counter = 1
    candidate = path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        counter += 1
    return candidate


def process_file(src, target_year, out_dir):
    data = bytearray(src.read_bytes())
    major, minor = read_format_version(data)
    t_major, t_minor = format_version_of(target_year)
    found = describe_format_version(major, minor)

    out_path = unique_path(out_dir / f"{src.stem}-ae{target_year}.ffx")

    if (major, minor) <= (t_major, t_minor):
        shutil.copy2(src, out_path)
        print(f"  {src.name}: saved by {found} ({major}.{minor}), already opens in "
              f"{RELEASES[target_year][0]} - copied as-is")
        return out_path

    if major < RELEASES[2018][2]:
        # Older than anything we know; never "upgrade" it.
        shutil.copy2(src, out_path)
        print(f"  {src.name}: unrecognised old version stamp {major}.{minor} - copied as-is")
        return out_path

    write_format_version(data, t_major, t_minor)
    # Sanity check: re-read what we wrote before saving.
    if read_format_version(data) != (t_major, t_minor):
        raise FfxError("verification after patching failed")
    out_path.write_bytes(bytes(data))
    print(f"  {src.name}: {found} ({major}.{minor}) -> {RELEASES[target_year][0]} "
          f"({t_major}.{t_minor})")
    return out_path


def show_info(files):
    for f in files:
        try:
            major, minor = read_format_version(f.read_bytes())
            print(f"  {f.name}: {major}.{minor} - {describe_format_version(major, minor)}")
        except (OSError, FfxError) as e:
            print(f"  {f.name}: error - {e}")


# --- Prompts ----------------------------------------------------------------

def parse_target(text):
    """Accepts '2020', 'cc 2019', 'cc2018', '17', '2020.' ... -> year or None."""
    t = text.lower().replace("cc", "").replace("ae", "").replace(" ", "").strip(".")
    try:
        n = int(t)
    except ValueError:
        return None
    if n in RELEASES:
        return n
    if n in APP_VERSION_TO_YEAR:
        return APP_VERSION_TO_YEAR[n]
    if 20 <= n <= 26 and 2000 + n in RELEASES:  # "22" -> 2022
        return 2000 + n
    return None


def clean_path_text(text):
    return text.strip().strip('"').strip("'")


def prompt_input_path():
    """Step 1: ask for the file or folder containing the .ffx file(s)."""
    while True:
        ans = clean_path_text(input("1) Path to a .ffx file OR a folder containing .ffx files: "))
        if not ans:
            print("   Please enter a path.\n")
            continue
        path = Path(ans).expanduser()
        if not path.exists():
            print(f"   '{path}' doesn't exist. Try again.\n")
            continue
        files = find_ffx_files(path)
        if not files:
            print("   No .ffx files found there. Try again.\n")
            continue
        print(f"   Found {len(files)} .ffx file(s).\n")
        return path, files


def target_menu():
    lines = []
    for year in sorted(RELEASES, reverse=True):
        label, app, _, _ = RELEASES[year]
        lines.append(f"     {year}  {label} ({app}.x)")
    return "\n".join(lines)


def prompt_target_version():
    """Step 2: ask which AE version to downgrade to."""
    print("2) Downgrade to which After Effects version?")
    print(target_menu())
    while True:
        year = parse_target(input("   Version (e.g. 2020): "))
        if year is None:
            print(f"   Unsupported version. Choose one of: "
                  f"{', '.join(str(y) for y in sorted(RELEASES, reverse=True))}\n")
            continue
        print(f"   -> {RELEASES[year][0]}\n")
        return year


def prompt_output_dir(default):
    """Step 3: ask where to save the downgraded file(s)."""
    while True:
        ans = clean_path_text(input(f"3) Where do you want to save the result? [{default}]: "))
        out = Path(ans).expanduser() if ans else default
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"   Couldn't create/use that folder: {e}\n")
            continue
        print()
        return out


def default_output_dir(src_path):
    return src_path.parent / "ffx-downgraded" if src_path.is_file() else src_path / "downgraded"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Downgrade After Effects .ffx presets (CC 2018 to 2026). "
                    "Run without arguments for interactive mode.")
    parser.add_argument("path", nargs="?", help=".ffx file or folder of .ffx files")
    parser.add_argument("-t", "--target", help="target version, e.g. 2020, 2021, 2019, 2018")
    parser.add_argument("-o", "--output", help="output folder")
    parser.add_argument("--info", action="store_true",
                        help="only show which version each preset was saved with")
    args = parser.parse_args(argv)

    print("=== FFX Downgrader ===\n")

    if args.path:
        src_path = Path(clean_path_text(args.path)).expanduser()
        files = find_ffx_files(src_path) if src_path.exists() else []
        if not files:
            print(f"No .ffx files found at '{src_path}'.")
            return 1
    else:
        src_path, files = prompt_input_path()

    if args.info:
        show_info(files)
        return 0

    if args.target:
        target_year = parse_target(args.target)
        if target_year is None:
            print(f"Unsupported target version '{args.target}'. Choose one of:\n{target_menu()}")
            return 1
    else:
        target_year = prompt_target_version()

    if args.output:
        out_dir = Path(clean_path_text(args.output)).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
    elif args.path:
        out_dir = default_output_dir(src_path)
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = prompt_output_dir(default_output_dir(src_path))

    print(f"Target: {RELEASES[target_year][0]}")
    print(f"Saving to: {out_dir}\n")

    ok = 0
    for f in files:
        try:
            process_file(f, target_year, out_dir)
            ok += 1
        except (OSError, FfxError) as e:
            print(f"  Error processing {f.name}: {e}")

    print(f"\nDone. {ok} of {len(files)} file(s) saved to {out_dir}")
    if target_year <= 2022:
        print("Tip: presets that use effects added after your target version may still "
              "not apply correctly.")
    return 0 if ok == len(files) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(1)

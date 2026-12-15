#!/usr/bin/env python3
# fat-lint: check a directory tree for names that break on FAT32 or exFAT
# media such as SD cards, USB sticks and handheld console flash cards.
import argparse
import json
import os
import sys

# Characters that FAT long file names reject outright.
INVALID_CHARS = set('<>:"/\\|?*')

# Windows device names that cannot be used as a file or directory name,
# with or without an extension, because the legacy DOS layer intercepts them.
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
RESERVED_NAMES.update("COM%d" % i for i in range(1, 10))
RESERVED_NAMES.update("LPT%d" % i for i in range(1, 10))

# FAT long file names are stored as UTF-16, so the 255 character limit is
# actually 255 UTF-16 code units, which is less than 255 Python characters
# for anything outside the basic multilingual plane.
MAX_NAME_UNITS = 255

# Windows tools still refuse paths longer than 260 characters including the
# drive letter and separators, so the relative path from the card root is
# checked against this budget by default.
DEFAULT_MAX_PATH = 259


# Build one problem record so every caller reports the same shape.
def problem(code, severity, rel_path, message):
    return {
        "code": code,
        "severity": severity,
        "path": rel_path,
        "message": message,
    }


# Check a single file or directory name against the FAT rules that apply
# regardless of where it sits in the tree.
def name_problems(name, rel_path):
    problems = []
    if not name:
        problems.append(problem(
            "empty-name", "error", rel_path,
            "name is empty",
        ))
        return problems

    # Collect every distinct illegal character so one message covers them all.
    bad = sorted({ch for ch in name if ch in INVALID_CHARS or ord(ch) < 32})
    if bad:
        shown = ", ".join(repr(ch) for ch in bad)
        problems.append(problem(
            "invalid-character", "error", rel_path,
            "name contains %s, which FAT does not allow" % shown,
        ))

    # A trailing dot or space is silently trimmed by Windows and the FAT
    # driver, so the file lands under a different name than the one on disk.
    if name != name.rstrip(" ."):
        problems.append(problem(
            "trailing-dot-or-space", "error", rel_path,
            "name ends with a dot or space, which FAT strips on write",
        ))

    # Match the part before the first dot so CON.txt is caught as well as CON.
    stem = name.split(".", 1)[0].upper()
    if stem in RESERVED_NAMES:
        problems.append(problem(
            "reserved-name", "error", rel_path,
            "%s is a reserved device name on FAT and Windows" % stem,
        ))

    # Measure the name the way FAT stores it rather than in Python characters.
    try:
        units = len(name.encode("utf-16-le")) // 2
    except UnicodeEncodeError:
        problems.append(problem(
            "invalid-unicode", "error", rel_path,
            "name is not valid UTF-16 and cannot be stored on FAT",
        ))
        units = 0
    if units > MAX_NAME_UNITS:
        problems.append(problem(
            "name-too-long", "error", rel_path,
            "name is %d UTF-16 units, over the FAT limit of %d" % (units, MAX_NAME_UNITS),
        ))

    return problems


# FAT is case-insensitive and also drops trailing dots and spaces, so two
# entries that look different on Linux can collide once they reach the card.
def collision_key(name):
    return name.rstrip(" .").casefold()


# Walk the tree once, checking every entry and every directory's set of
# names for case-insensitive collisions.
def scan_tree(root, max_path=DEFAULT_MAX_PATH):
    problems = []
    root = os.path.abspath(root)

    # The stack holds (absolute directory, path relative to the scan root).
    stack = [(root, "")]
    while stack:
        current, rel_dir = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            problems.append(problem(
                "unreadable-directory", "error", rel_dir or ".",
                "could not read directory: %s" % exc.strerror,
            ))
            continue

        seen = {}
        for entry in entries:
            rel_path = os.path.join(rel_dir, entry.name) if rel_dir else entry.name
            problems.extend(name_problems(entry.name, rel_path))

            key = collision_key(entry.name)
            if key in seen and seen[key] != entry.name:
                problems.append(problem(
                    "case-collision", "error", rel_path,
                    "collides with %r after case folding and trailing trim" % seen[key],
                ))
            else:
                seen[key] = entry.name

            if len(rel_path) > max_path:
                problems.append(problem(
                    "path-too-long", "warning", rel_path,
                    "relative path is %d characters, above the %d character budget"
                    % (len(rel_path), max_path),
                ))

            if entry.is_dir(follow_symlinks=False):
                stack.append((entry.path, rel_path))

    problems.sort(key=lambda p: (p["path"], p["code"]))
    return problems


# Render the human readable report used by the CLI when --json is absent.
def format_text(root, problems):
    lines = ["flash card check: %s" % root]
    if not problems:
        lines.append("  no problems found")
        return "\n".join(lines)
    for item in problems:
        lines.append("  %-7s %-20s %s" % (item["severity"].upper(), item["code"], item["path"]))
        lines.append("          %s" % item["message"])
    errors = sum(1 for p in problems if p["severity"] == "error")
    warnings = len(problems) - errors
    lines.append("")
    lines.append("%d error(s), %d warning(s)" % (errors, warnings))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="fat-lint",
        description="Check a directory tree for names that break on FAT32 or exFAT media.",
    )
    parser.add_argument("path", help="directory to check, treated as the card root")
    parser.add_argument("--json", action="store_true", help="print machine readable JSON")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures too")
    parser.add_argument(
        "--max-path", type=int, default=DEFAULT_MAX_PATH,
        help="relative path length budget in characters (default %d)" % DEFAULT_MAX_PATH,
    )
    args = parser.parse_args(argv)

    if not os.path.isdir(args.path):
        parser.error("%s is not a directory" % args.path)

    problems = scan_tree(args.path, max_path=args.max_path)
    errors = [p for p in problems if p["severity"] == "error"]

    if args.json:
        payload = {
            "root": os.path.abspath(args.path),
            "problems": problems,
            "summary": {
                "errors": len(errors),
                "warnings": len(problems) - len(errors),
            },
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(format_text(os.path.abspath(args.path), problems))

    if errors or (args.strict and problems):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

# fat-lint

fat-lint checks a folder before you copy it to an SD card, USB stick or handheld console flash card, and reports every file or folder name that FAT32 or exFAT will mangle or refuse.

## Why

Cards are usually written from Linux or macOS, which accept names that Windows tools and the FAT driver quietly rewrite or block. A ROM named `rom:fix.nds` copies without complaint and then fails to open on the device. A folder holding both `Game.nds` and `game.NDS` silently loses one on a case-insensitive filesystem. `notes.` becomes `notes`, so the next sync copies it again forever. fat-lint finds all of that before the card leaves the desk.

## Usage

```
python3 fatlint.py /media/user/CARD
python3 fatlint.py /media/user/CARD --json
python3 fatlint.py /media/user/CARD --strict --max-path 200
```

Text output lists one line per problem with the severity, the rule name and the relative path. `--json` prints a payload with `root`, `problems` and a `summary` count, which is easy to pipe into another script. The scan path is treated as the card root, so the path length budget is measured from there.

Exit codes: `0` when nothing is wrong, `1` when any error is found, and `1` when only warnings are found if `--strict` is set. `2` is reserved for argument errors from argparse.

## What it checks

- Illegal characters in names: `<` `>` `:` `"` `/` `\` `|` `?` `*` and control characters below 0x20.
- Names that end with a dot or a space, which the FAT driver strips on write.
- Reserved DOS device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1` to `COM9`, `LPT1` to `LPT9`, plus `CONIN$` and `CONOUT$`), with or without an extension.
- Names longer than 255 UTF-16 code units, measured the way FAT stores them rather than in Python characters.
- Duplicate names inside one folder after case folding and trailing dot or space removal, because FAT is case-insensitive.
- Relative paths longer than the character budget (`259` by default) that trip the Windows `MAX_PATH` limit; these are warnings, not errors.

## Tests

```
python3 -m unittest discover -s tests -v
```

The suite covers each name rule, case and trailing trim collisions, nested folders, the path length warning, JSON output, exit codes and `--strict`.

## Limits

fat-lint reads names only. It does not open files, check the filesystem already on the card, or estimate free space. A name that passes here can still fail for reasons outside the filesystem, such as a tool that refuses uppercase extensions.

## License

MIT, see `LICENSE`.

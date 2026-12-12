# ae-ffxdowngrader

Downgrade After Effects preset (.ffx) files easily, all in the terminal. Only needs Python 3.

## Supported versions

Downgrade to any of these:

| Target | AE version | File version written |
|---|---|---|
| After Effects 2026 | 26.x | 97.2 |
| After Effects 2025 | 25.x | 96.9 |
| After Effects 2024 | 24.x | 95.6 |
| After Effects 2023 | 23.x | 94.9 |
| After Effects 2022 | 22.x | 93.43 |
| After Effects 2021 | 18.x | 93.29 |
| After Effects 2020 | 17.x | 93.22 |
| After Effects CC 2019 | 16.x | 93.5 |
| After Effects CC 2018 | 15.x | 92.14 |

## How to use

1. Install Python 3 if you don't have it already.
2. Download `ffx-downgrader-terminal.py` from this repo.
3. Run it from the terminal: `python3 ffx-downgrader-terminal.py`
4. Answer the first question with the location of the .ffx file, or a folder of them.
5. Answer the second question with your target version (for example `2020`).
6. Answer the third question with the output folder. If you leave it empty, the script makes a new folder next to your file or folder.

You can also skip the questions:

```bash
python3 ffx-downgrader-terminal.py "path/to/presets" -t 2020 -o "path/to/output"
```

To see which version a preset was saved with:

```bash
python3 ffx-downgrader-terminal.py "path/to/presets" --info
```

Your original files are never changed.

## How it works

A .ffx file has a `head` section that stores a file version (major.minor). After Effects won't open a preset whose major version is newer than its own. The script finds that section by reading the file's structure, then writes the version that the target After Effects writes itself.

After Effects CC 2019, 2020, 2021 and 2022 all use the same major version (93) and differ only in the minor number. So the script changes both.

## Known limits

- Only the version is changed. If a preset uses an effect or feature that the older After Effects doesn't have, that part can be missing or fail to apply.
- Versions older than CC 2018 are not supported. Their version values aren't confirmed, and very old versions (CS5.5/CS6) store presets differently.

I hope this works well for you!

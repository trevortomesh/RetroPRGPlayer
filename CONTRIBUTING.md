# Contributing

Thanks for taking a look! This repo is intentionally small and hackable.

## Ways to contribute

- Add compatibility for more BASIC V2 programs
- Improve PETSCII rendering and screen behavior
- Add documentation/examples for additional recovered programs
- Bug fixes and better error messages for unsupported statements

## Development setup

This project has no third-party dependencies.

```bash
python3 --version
python3 retro_prg_player.py --help
```

## Quick manual test

```bash
python3 retro_prg_player.py --list DOTS.prg
python3 retro_prg_player.py DOTS.prg
python3 retro_prg_player.py CAVES.prg
```

## Style

- Keep changes minimal and focused.
- Prefer clear names over cleverness.
- If you refactor behavior, please keep `CAVES.prg` and `DOTS.prg` running.

## Submitting a pull request

1. Create a focused PR (one change theme).
2. Describe the program(s) you tested with.
3. If you add a new `.prg` sample, include a short note on its source and a `--list` listing output.


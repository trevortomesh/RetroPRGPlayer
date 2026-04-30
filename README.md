# Retro PRG Player

A small Python **Commodore BASIC V2** PRG interpreter/player.

This project is designed for **tokenized BASIC** programs recovered from cassette/disk images (for example the included `CAVES.prg` and `DOTS.prg`). It is **not** a cycle-accurate Commodore emulator; it interprets BASIC and emulates just enough `PEEK`/`POKE` + screen memory behavior to run many keyboard/text games in a modern terminal.

This project was **vibecoded**.

## Features

- Loads `.prg` files containing tokenized Commodore BASIC V2 programs
- Detokenizes/list programs (`--list`)
- Executes a pragmatic subset of BASIC used by many games
- Virtual text screen for simple `PEEK`/`POKE`-driven display updates
- Two screen presets: `vic20` (default) and `c64`

## Quick start

Requirements:

- Python 3 (tested with modern Python 3.x)
- A terminal (macOS Terminal, iTerm2, Linux terminal, etc.)

Run a program:

```bash
python3 retro_prg_player.py CAVES.prg
python3 retro_prg_player.py DOTS.prg
```

List/detokenize a PRG:

```bash
python3 retro_prg_player.py --list DOTS.prg
```

Choose a screen mode:

```bash
python3 retro_prg_player.py --screen vic20 DOTS.prg
python3 retro_prg_player.py --screen c64 CAVES.prg
```

Speed up execution (skips some cosmetic delays where possible):

```bash
python3 retro_prg_player.py --turbo CAVES.prg
```

CLI help:

```bash
python3 retro_prg_player.py --help
```

## Controls

When the game is waiting for `GET`:

- Letters/numbers: type normally
- Enter: Return
- Arrows: real arrow keys, or `W/A/S/D` aliases
- Ctrl-C: quit

## Implemented BASIC (high level)

Implemented features include:

- `PRINT`, `INPUT`, `GET`
- `LET` / bare assignment
- `IF/THEN` and `IF/GOTO`
- `GOTO`, `GOSUB`, `RETURN`
- `FOR/NEXT` (including `NEXT J,I`)
- `ON ... GOTO/GOSUB`
- `DATA/READ`
- `DIM` arrays (numeric and string)
- `DEF FN`
- `PEEK`/`POKE` with a virtual VIC-20/C64-ish screen
- Common builtins such as `RND`, `INT`, `LEN`, `ASC`, `CHR$`, `LEFT$`, `RIGHT$`, `MID$`, `VAL`

## Limitations

This is a practical interpreter, not a full Commodore emulator.

- No machine-language routines / arbitrary `SYS`
- No raster tricks, SID/VIC hardware effects, custom character sets
- No disk/tape I/O commands (beyond loading the PRG file on the host)

If you need full hardware accuracy, use an emulator like VICE.

## Repository contents

- `retro_prg_player.py`: the interpreter/player
- `CAVES.prg`, `DOTS.prg`: example recovered programs
- `*_listing.txt`: example detokenized listings for reference
- `README_retro_prg_player.txt`: the original plain-text README (kept for history)

## Contributing

See `CONTRIBUTING.md` for setup and contribution guidelines.

## License

MIT (see `LICENSE`).

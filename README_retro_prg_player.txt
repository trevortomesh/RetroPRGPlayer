Retro PRG Player
=================

A small Python Commodore BASIC V2 PRG interpreter/player.

This is designed for recovered cassette programs like CAVES.prg and DOTS.prg.
It is not a cycle-accurate C64/VIC-20 emulator. It interprets tokenized BASIC
and emulates just enough screen memory/PEEK/POKE behavior for simple text and
VIC-20-style games.

Run
---

    python3 retro_prg_player.py CAVES.prg
    python3 retro_prg_player.py DOTS.prg

List/detokenize a PRG:

    python3 retro_prg_player.py --list DOTS.prg

Screen mode:

    python3 retro_prg_player.py --screen vic20 DOTS.prg
    python3 retro_prg_player.py --screen c64 CAVES.prg

Controls
--------

When the game is waiting for GET:

    Letters/numbers: type normally
    Enter: Return
    Arrows: real arrow keys, or W/A/S/D aliases
    Ctrl-C: quit

Notes
-----

Implemented BASIC features include:

    PRINT, INPUT, GET
    LET/bare assignment
    IF/THEN and IF/GOTO
    GOTO, GOSUB, RETURN
    FOR/NEXT, including NEXT J,I
    ON ... GOTO/GOSUB
    DATA/READ
    DIM arrays, numeric and string
    DEF FN
    PEEK/POKE with a virtual VIC-20/C64-ish screen
    RND, INT, LEN, ASC, CHR$, LEFT$, RIGHT$, MID$, PEEK, etc.

Limitations
-----------

This is a practical interpreter, not a full Commodore emulator. Machine-language
programs, custom raster tricks, SID/VIC hardware effects, disk/tape I/O commands,
and arbitrary SYS calls are not implemented. For those, use VICE. For BASIC tape
programs, especially text games and simple PEEK/POKE games, this should be enough
to experiment and play on a modern terminal.

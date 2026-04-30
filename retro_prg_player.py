#!/usr/bin/env python3
"""
Retro PRG Player - a small Commodore BASIC V2 PRG interpreter/player.

This is not a cycle-accurate C64/VIC-20 emulator. It is a practical player for
old tokenized Commodore BASIC programs recovered from cassette tapes. It knows
how to load .prg files, detokenize BASIC V2, execute the subset used by many
text/keyboard games, and emulate enough VIC/C64 screen memory for simple games
that use PEEK/POKE for the display.

Tested against the recovered CAVES.prg and DOTS.prg from the same cassette.

Run:
    python3 retro_prg_player.py CAVES.prg
    python3 retro_prg_player.py DOTS.prg
    python3 retro_prg_player.py --list DOTS.prg

Keys while a game is waiting for GET:
    Letters/numbers: type the key normally
    Enter: Return
    Arrow movement: real arrow keys, or W/A/S/D
    Ctrl-C: quit
"""
from __future__ import annotations

import argparse
import math
import os
import random
import select
import sys
import termios
import time
import tty
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# Commodore BASIC V2 tokens.
TOK = {
    0x80: "END", 0x81: "FOR", 0x82: "NEXT", 0x83: "DATA", 0x84: "INPUT#",
    0x85: "INPUT", 0x86: "DIM", 0x87: "READ", 0x88: "LET", 0x89: "GOTO",
    0x8A: "RUN", 0x8B: "IF", 0x8C: "RESTORE", 0x8D: "GOSUB", 0x8E: "RETURN",
    0x8F: "REM", 0x90: "STOP", 0x91: "ON", 0x92: "WAIT", 0x93: "LOAD",
    0x94: "SAVE", 0x95: "VERIFY", 0x96: "DEF", 0x97: "POKE", 0x98: "PRINT#",
    0x99: "PRINT", 0x9A: "CONT", 0x9B: "LIST", 0x9C: "CLR", 0x9D: "CMD",
    0x9E: "SYS", 0x9F: "OPEN", 0xA0: "CLOSE", 0xA1: "GET", 0xA2: "NEW",
    0xA3: "TAB(", 0xA4: "TO", 0xA5: "FN", 0xA6: "SPC(", 0xA7: "THEN",
    0xA8: "NOT", 0xA9: "STEP", 0xAA: "+", 0xAB: "-", 0xAC: "*",
    0xAD: "/", 0xAE: "^", 0xAF: "AND", 0xB0: "OR", 0xB1: ">",
    0xB2: "=", 0xB3: "<", 0xB4: "SGN", 0xB5: "INT", 0xB6: "ABS",
    0xB7: "USR", 0xB8: "FRE", 0xB9: "POS", 0xBA: "SQR", 0xBB: "RND",
    0xBC: "LOG", 0xBD: "EXP", 0xBE: "COS", 0xBF: "SIN", 0xC0: "TAN",
    0xC1: "ATN", 0xC2: "PEEK", 0xC3: "LEN", 0xC4: "STR$", 0xC5: "VAL",
    0xC6: "ASC", 0xC7: "CHR$", 0xC8: "LEFT$", 0xC9: "RIGHT$", 0xCA: "MID$",
    0xCB: "GO",
}
REV_TOK = {v: k for k, v in TOK.items()}

# PETSCII/control characters that commonly appear in strings.
CONTROL_NAMES = {
    0x05: "WHITE", 0x08: "DISABLE SHIFT", 0x09: "ENABLE SHIFT", 0x0D: "RETURN",
    0x11: "DOWN", 0x12: "RVS ON", 0x13: "HOME", 0x14: "DEL", 0x1C: "RED",
    0x1D: "RIGHT", 0x1E: "GREEN", 0x1F: "BLUE", 0x81: "ORANGE", 0x85: "F1",
    0x86: "F3", 0x87: "F5", 0x88: "F7", 0x90: "BLACK", 0x91: "UP",
    0x92: "RVS OFF", 0x93: "CLR", 0x95: "BROWN", 0x96: "PINK", 0x97: "DARK GREY",
    0x98: "GREY", 0x99: "LIGHT GREEN", 0x9A: "LIGHT BLUE", 0x9B: "LIGHT GREY",
    0x9C: "PURPLE", 0x9D: "LEFT", 0x9E: "YELLOW", 0x9F: "CYAN",
}

# Crude but readable rendering for PETSCII-ish line drawing bytes used by CAVES.
PETSCII_RENDER = {
    0xA3: "_", 0xA4: "-", 0xA5: "|", 0xA7: "|", 0xBA: "┘",
    0xCD: "|", 0xCE: "|", 0xCF: "┐", 0xCC: "└", 0xD0: "┌",
    160: "@", 150: "+", 185: "*",
}

PET_CLR = chr(0x93)
PET_HOME = chr(0x13)
PET_DOWN = chr(0x11)
PET_UP = chr(0x91)
PET_RIGHT = chr(0x1D)
PET_LEFT = chr(0x9D)
PET_RETURN = chr(13)


def cbool(v: Any) -> int:
    """Commodore BASIC truth value: true is -1, false is 0."""
    return -1 if truthy(v) else 0


def truthy(v: Any) -> bool:
    if isinstance(v, str):
        return len(v) > 0
    try:
        return float(v) != 0.0
    except Exception:
        return bool(v)


def to_num(v: Any) -> float:
    if isinstance(v, str):
        try:
            return float(v.strip() or 0)
        except ValueError:
            return 0.0
    return float(v)


def to_int(v: Any) -> int:
    return int(to_num(v))


def basic_num(v: float) -> str:
    if abs(v - int(v)) < 1e-9:
        return str(int(v))
    return ("%g" % v)


def petscii_to_display(s: str) -> str:
    out = []
    for ch in s:
        c = ord(ch)
        if c in PETSCII_RENDER:
            out.append(PETSCII_RENDER[c])
        elif c in CONTROL_NAMES:
            # Most are cursor/color controls. Do not show them inline.
            continue
        elif 32 <= c <= 126:
            out.append(chr(c))
        elif c == 160:
            out.append("@")
        else:
            out.append("□")
    return "".join(out)


class Screen:
    """Simple virtual VIC/C64 text screen plus memory-backed PEEK/POKE."""

    def __init__(self, width: int = 22, height: int = 23, base: int = 7680, color_base: int = 37888):
        self.width = width
        self.height = height
        self.base = base
        self.color_base = color_base
        self.mem: Dict[int, int] = {}
        self.color: Dict[int, int] = {}
        self.cursor_x = 0
        self.cursor_y = 0
        self.clear()

    def clear(self):
        for i in range(self.width * self.height):
            self.mem[self.base + i] = 32
        self.cursor_x = 0
        self.cursor_y = 0

    def home(self):
        self.cursor_x = 0
        self.cursor_y = 0

    def newline(self):
        self.cursor_x = 0
        self.cursor_y += 1
        if self.cursor_y >= self.height:
            self.scroll()

    def scroll(self):
        for y in range(1, self.height):
            for x in range(self.width):
                self.mem[self.base + (y - 1) * self.width + x] = self.mem.get(self.base + y * self.width + x, 32)
        for x in range(self.width):
            self.mem[self.base + (self.height - 1) * self.width + x] = 32
        self.cursor_y = self.height - 1

    def move(self, dx=0, dy=0):
        self.cursor_x = max(0, min(self.width - 1, self.cursor_x + dx))
        self.cursor_y = max(0, min(self.height - 1, self.cursor_y + dy))

    def put_code(self, code: int):
        code &= 0xFF
        if code == 0x93:  # CLR
            self.clear(); return
        if code == 0x13:  # HOME
            self.home(); return
        if code == 0x11:  # DOWN
            self.move(dy=1); return
        if code == 0x91:  # UP
            self.move(dy=-1); return
        if code == 0x1D:  # RIGHT
            self.move(dx=1); return
        if code == 0x9D:  # LEFT
            self.move(dx=-1); return
        if code == 13:
            self.newline(); return
        if code in CONTROL_NAMES:
            return
        addr = self.base + self.cursor_y * self.width + self.cursor_x
        self.mem[addr] = code
        self.cursor_x += 1
        if self.cursor_x >= self.width:
            self.newline()

    def write(self, text: str):
        for ch in text:
            self.put_code(ord(ch))

    def poke(self, addr: int, value: int):
        addr = int(addr); value = int(value) & 0xFF
        if self.base <= addr < self.base + self.width * self.height:
            self.mem[addr] = value
        elif self.color_base <= addr < self.color_base + self.width * self.height:
            self.color[addr] = value
        else:
            self.mem[addr] = value

    def peek(self, addr: int) -> int:
        addr = int(addr)
        # VIC-20 registers used by DOTS to discover screen and color base.
        if addr == 36866:
            return 0
        if addr == 36869:
            return 120
        if addr == 37152:
            return 255
        if addr == 37137:
            return 255
        if self.base <= addr < self.base + self.width * self.height:
            return self.mem.get(addr, 32)
        if self.color_base <= addr < self.color_base + self.width * self.height:
            return self.color.get(addr, 1)
        return self.mem.get(addr, 0)

    def render(self, status: str = ""):
        # ANSI clear/home, then draw the virtual screen.
        sys.stdout.write("\033[H\033[J")
        for y in range(self.height):
            chars = []
            for x in range(self.width):
                code = self.mem.get(self.base + y * self.width + x, 32)
                if code in PETSCII_RENDER:
                    chars.append(PETSCII_RENDER[code])
                elif 32 <= code <= 126:
                    chars.append(chr(code))
                elif code == 160:
                    chars.append("@")
                else:
                    chars.append("□")
            sys.stdout.write("".join(chars).rstrip() + "\n")
        if status:
            sys.stdout.write(status + "\n")
        sys.stdout.flush()


@dataclass
class BasicLine:
    number: int
    raw: bytes


@dataclass
class ForFrame:
    var: str
    end: float
    step: float
    line_index: int
    pos: int


@dataclass
class FnDef:
    param: str
    expr: bytes


class BasicError(Exception):
    pass


class Jump(Exception):
    def __init__(self, line: Optional[int] = None, kind: str = "goto"):
        self.line = line
        self.kind = kind


class Reader:
    def __init__(self, data: bytes, vm: 'BasicVM', pos: int = 0, end: Optional[int] = None):
        self.data = data
        self.vm = vm
        self.pos = pos
        self.end = len(data) if end is None else end

    def clone_slice(self, start: int, end: int) -> bytes:
        return self.data[start:end]

    def eof(self) -> bool:
        return self.pos >= self.end

    def peek(self) -> Optional[int]:
        self.skip_spaces()
        if self.pos >= self.end:
            return None
        return self.data[self.pos]

    def raw_peek(self) -> Optional[int]:
        if self.pos >= self.end:
            return None
        return self.data[self.pos]

    def get(self) -> int:
        if self.pos >= self.end:
            raise BasicError("unexpected end of statement")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def skip_spaces(self):
        while self.pos < self.end and self.data[self.pos] == 32:
            self.pos += 1

    def accept(self, b: int) -> bool:
        self.skip_spaces()
        if self.pos < self.end and self.data[self.pos] == b:
            self.pos += 1
            return True
        return False

    def expect(self, b: int):
        if not self.accept(b):
            raise BasicError(f"expected {b!r} at byte {self.pos}")

    def read_identifier(self) -> str:
        self.skip_spaces()
        start = self.pos
        while self.pos < self.end:
            b = self.data[self.pos]
            if (65 <= b <= 90) or (48 <= b <= 57) or b in (36, 37):
                self.pos += 1
            else:
                break
        if self.pos == start:
            raise BasicError(f"expected identifier at byte {self.pos}")
        return self.data[start:self.pos].decode('latin-1')

    def read_number_literal(self) -> float:
        self.skip_spaces()
        start = self.pos
        saw = False
        while self.pos < self.end:
            b = self.data[self.pos]
            if 48 <= b <= 57 or b == 46:  # digit or dot
                saw = True
                self.pos += 1
            else:
                break
        # Exponent form is uncommon in these games but cheap to support.
        if self.pos < self.end and self.data[self.pos] in (69,):  # E
            p = self.pos + 1
            if p < self.end and self.data[p] in (43, 45):
                p += 1
            q = p
            while q < self.end and 48 <= self.data[q] <= 57:
                q += 1
            if q > p:
                self.pos = q
        if not saw:
            raise BasicError(f"expected number at byte {self.pos}")
        return float(self.data[start:self.pos].decode('ascii'))

    def read_string_literal(self) -> str:
        self.skip_spaces()
        self.expect(34)
        out = []
        while self.pos < self.end:
            b = self.get()
            if b == 34:
                return "".join(chr(x) for x in out)
            out.append(b)
        # Many hand-written Commodore BASIC programs omit the closing quote
        # at the end of PRINT lines. The real interpreter accepts this.
        return "".join(chr(x) for x in out)

    def find_statement_end(self) -> int:
        p = self.pos
        in_str = False
        while p < self.end:
            b = self.data[p]
            if b == 34:
                in_str = not in_str
            elif not in_str and b == 58:
                break
            p += 1
        return p

    def find_token_or_end(self, token: int) -> int:
        p = self.pos
        in_str = False
        while p < self.end:
            b = self.data[p]
            if b == 34:
                in_str = not in_str
            elif not in_str and b == token:
                return p
            p += 1
        return self.end


class ExpressionParser:
    def __init__(self, r: Reader):
        self.r = r
        self.vm = r.vm

    def parse(self) -> Any:
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.r.accept(0xB0):
            right = self.parse_and()
            left = int(to_num(left)) | int(to_num(right))
        return left

    def parse_and(self):
        left = self.parse_compare()
        while self.r.accept(0xAF):
            right = self.parse_compare()
            left = int(to_num(left)) & int(to_num(right))
        return left

    def parse_compare(self):
        left = self.parse_add()
        while True:
            self.r.skip_spaces()
            ops = []
            while self.r.pos < self.r.end and self.r.data[self.r.pos] in (0xB1, 0xB2, 0xB3):
                ops.append(self.r.get())
                self.r.skip_spaces()
            if not ops:
                return left
            right = self.parse_add()
            op = "".join(TOK[o] for o in ops)
            if op in ("=",):
                left = cbool(left == right)
            elif op in ("<>", "><"):
                left = cbool(left != right)
            elif op == "<":
                left = cbool(left < right)
            elif op == ">":
                left = cbool(left > right)
            elif op in ("<=", "=<"):
                left = cbool(left <= right)
            elif op in (">=", "=>"):
                left = cbool(left >= right)
            else:
                raise BasicError(f"unsupported comparison {op}")

    def parse_add(self):
        left = self.parse_mul()
        while True:
            if self.r.accept(0xAA):
                right = self.parse_mul()
                if isinstance(left, str) or isinstance(right, str):
                    left = str(left) + str(right)
                else:
                    left = to_num(left) + to_num(right)
            elif self.r.accept(0xAB):
                right = self.parse_mul()
                left = to_num(left) - to_num(right)
            else:
                return left

    def parse_mul(self):
        left = self.parse_pow()
        while True:
            if self.r.accept(0xAC):
                left = to_num(left) * to_num(self.parse_pow())
            elif self.r.accept(0xAD):
                denom = to_num(self.parse_pow())
                left = to_num(left) / denom if denom != 0 else 0.0
            else:
                return left

    def parse_pow(self):
        left = self.parse_unary()
        if self.r.accept(0xAE):
            left = to_num(left) ** to_num(self.parse_pow())
        return left

    def parse_unary(self):
        if self.r.accept(0xAB):
            return -to_num(self.parse_unary())
        if self.r.accept(0xAA):
            return +to_num(self.parse_unary())
        if self.r.accept(0xA8):  # NOT
            return ~int(to_num(self.parse_unary()))
        return self.parse_primary()

    def parse_primary(self):
        self.r.skip_spaces()
        b = self.r.raw_peek()
        if b is None:
            return 0
        if b == 34:
            return self.r.read_string_literal()
        if b == 40:
            self.r.get()
            v = self.parse()
            self.r.expect(41)
            return v
        if (48 <= b <= 57) or b == 46:
            return self.r.read_number_literal()
        if b == 0xA5:  # FN
            self.r.get()
            name = self.r.read_identifier()
            self.r.expect(40)
            arg = self.parse()
            self.r.expect(41)
            return self.vm.call_fn(name, arg)
        if b in (0xB4, 0xB5, 0xB6, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA):
            return self.parse_builtin(self.r.get())
        if 65 <= b <= 90:
            name = self.r.read_identifier()
            if name == "TI$":
                return self.vm.get_timer_string()
            if self.r.accept(40):
                args = []
                if not self.r.accept(41):
                    while True:
                        args.append(self.parse())
                        if self.r.accept(41):
                            break
                        self.r.expect(44)
                return self.vm.get_array(name, args)
            return self.vm.get_var(name)
        raise BasicError(f"cannot parse expression at byte {self.r.pos}: {b}")

    def parse_builtin(self, tok: int):
        name = TOK[tok]
        # Functions all use parenthesized args in these recovered programs.
        if name in ("CHR$", "LEFT$", "RIGHT$", "MID$", "INT", "RND", "PEEK", "LEN", "ASC", "ABS", "SGN", "SQR", "SIN", "COS", "TAN", "ATN", "LOG", "EXP", "VAL"):
            self.r.expect(40)
            args = []
            if not self.r.accept(41):
                while True:
                    args.append(self.parse())
                    if self.r.accept(41):
                        break
                    self.r.expect(44)
            return self.vm.builtin(name, args)
        raise BasicError(f"unsupported function {name}")


class BasicVM:
    def __init__(self, lines: List[BasicLine], load_addr: int = 0x0801, *, width: int = 22, height: int = 23, turbo: bool = False):
        self.lines = lines
        self.line_to_index = {ln.number: i for i, ln in enumerate(lines)}
        self.load_addr = load_addr
        self.screen = Screen(width=width, height=height)
        self.vars: Dict[str, Any] = {}
        self.arrays: Dict[str, Dict[Tuple[int, ...], Any]] = {}
        self.array_dims: Dict[str, Tuple[int, ...]] = {}
        self.fndefs: Dict[str, FnDef] = {}
        self.for_stack: List[ForFrame] = []
        self.gosub_stack: List[Tuple[int, int]] = []
        self.data_items: List[Any] = []
        self.data_ptr = 0
        self.pc_line = 0
        self.pc_pos = 0
        self.running = True
        self.turbo = turbo
        self.timer_base = time.monotonic()
        self.build_data()

    @classmethod
    def from_prg(cls, path: str, **kwargs) -> 'BasicVM':
        data = open(path, 'rb').read()
        if len(data) < 4:
            raise BasicError("file too short")
        load = data[0] | (data[1] << 8)
        p = 2
        lines: List[BasicLine] = []
        while p + 4 <= len(data):
            next_ptr = data[p] | (data[p + 1] << 8); p += 2
            if next_ptr == 0:
                break
            num = data[p] | (data[p + 1] << 8); p += 2
            start = p
            while p < len(data) and data[p] != 0:
                p += 1
            raw = data[start:p]
            if p < len(data):
                p += 1
            lines.append(BasicLine(num, raw))
        return cls(lines, load, **kwargs)

    def detokenize_line(self, line: BasicLine) -> str:
        out = [str(line.number), " "]
        in_str = False
        for b in line.raw:
            if b == 34:
                in_str = not in_str
                out.append('"')
            elif not in_str and b in TOK:
                out.append(TOK[b])
            elif in_str and b in CONTROL_NAMES:
                out.append("{" + CONTROL_NAMES[b] + "}")
            elif b < 32 or b >= 127:
                if b in CONTROL_NAMES:
                    out.append("{" + CONTROL_NAMES[b] + "}")
                else:
                    out.append("{" + f"{b:02X}" + "}")
            else:
                out.append(chr(b))
        return "".join(out)

    def list_program(self) -> str:
        return "\n".join(self.detokenize_line(ln) for ln in self.lines)

    def build_data(self):
        for ln in self.lines:
            r = Reader(ln.raw, self)
            while not r.eof():
                r.skip_spaces()
                if r.raw_peek() == 0x83:  # DATA
                    r.get()
                    end = r.find_statement_end()
                    self.data_items.extend(self.parse_data_items(ln.raw[r.pos:end]))
                    r.pos = end
                # skip to next colon
                end = r.find_statement_end()
                r.pos = end + 1 if end < r.end and ln.raw[end] == 58 else r.end

    def parse_data_items(self, data: bytes) -> List[Any]:
        items = []
        p = 0
        while p < len(data):
            while p < len(data) and data[p] == 32:
                p += 1
            if p >= len(data):
                break
            if data[p] == 34:
                p += 1; start = p
                while p < len(data) and data[p] != 34:
                    p += 1
                items.append(data[start:p].decode('latin-1'))
                if p < len(data): p += 1
            else:
                start = p
                while p < len(data) and data[p] != 44:
                    p += 1
                s = data[start:p].decode('latin-1').strip()
                try:
                    items.append(float(s))
                except ValueError:
                    items.append(s)
            if p < len(data) and data[p] == 44:
                p += 1
        return items

    def run(self):
        self.screen.render("Retro PRG Player - Ctrl-C quits")
        try:
            while self.running and 0 <= self.pc_line < len(self.lines):
                self.execute_from(self.pc_line, self.pc_pos)
        except KeyboardInterrupt:
            print("\n[quit]")
        except BasicError as e:
            self.screen.render()
            ln = self.lines[self.pc_line].number if 0 <= self.pc_line < len(self.lines) else "?"
            raise SystemExit(f"BASIC ERROR at line {ln}: {e}")

    def execute_from(self, line_index: int, pos: int = 0):
        self.pc_line = line_index
        self.pc_pos = pos
        line = self.lines[self.pc_line]
        r = Reader(line.raw, self, pos=pos)
        try:
            while not r.eof():
                r.skip_spaces()
                if r.eof():
                    break
                self.execute_statement(r)
                r.skip_spaces()
                if r.raw_peek() == 58:
                    r.get()
                    continue
                break
            self.pc_line += 1
            self.pc_pos = 0
        except Jump as j:
            if j.kind == "nextpos":
                return
            if j.kind == "stop":
                self.running = False
                return
            if j.kind == "return":
                self.pc_line, self.pc_pos = self.gosub_stack.pop()
                return
            if j.line is None or j.line not in self.line_to_index:
                raise BasicError(f"undefined line {j.line}")
            self.pc_line = self.line_to_index[j.line]
            self.pc_pos = 0

    def execute_statement(self, r: Reader):
        r.skip_spaces()
        b = r.raw_peek()
        if b is None:
            return
        if b == 0x8F:  # REM
            r.pos = r.end; return
        if b == 0x99:  # PRINT
            r.get(); self.stmt_print(r); return
        if b == 0x85:  # INPUT
            r.get(); self.stmt_input(r); return
        if b == 0xA1:  # GET
            r.get(); self.stmt_get(r); return
        if b == 0x89:  # GOTO
            r.get(); raise Jump(int(self.eval_expr_until(r, r.find_statement_end())))
        if b == 0x8D:  # GOSUB
            r.get(); target = int(self.eval_expr_until(r, r.find_statement_end()))
            resume = self.resume_after_current_statement(r)
            self.gosub_stack.append(resume)
            raise Jump(target)
        if b == 0x8E:  # RETURN
            r.get(); raise Jump(kind="return")
        if b in (0x80, 0x90):  # END/STOP
            r.get(); raise Jump(kind="stop")
        if b == 0x81:  # FOR
            r.get(); self.stmt_for(r); return
        if b == 0x82:  # NEXT
            r.get(); self.stmt_next(r); return
        if b == 0x83:  # DATA
            r.pos = r.find_statement_end(); return
        if b == 0x86:  # DIM
            r.get(); self.stmt_dim(r); return
        if b == 0x87:  # READ
            r.get(); self.stmt_read(r); return
        if b == 0x8B:  # IF
            r.get(); self.stmt_if(r); return
        if b == 0x91:  # ON
            r.get(); self.stmt_on(r); return
        if b == 0x96:  # DEF
            r.get(); self.stmt_def(r); return
        if b == 0x97:  # POKE
            r.get(); self.stmt_poke(r); return
        if b == 0x9C:  # CLR
            r.get(); self.vars.clear(); self.arrays.clear(); self.for_stack.clear(); return
        if b == 0x8A:  # RUN
            r.get(); self.pc_line = 0; self.pc_pos = 0; raise Jump(kind="nextpos")
        if b == 0x88:  # LET
            r.get(); self.stmt_assignment(r); return
        # Bare assignment, e.g. X=1 or A$(I)="X".
        if 65 <= b <= 90:
            self.stmt_assignment(r); return
        # Unknown/unimplemented hardware-ish statements: skip safely.
        if b in (0x92, 0x9D, 0x9E, 0x9F, 0xA0):
            r.pos = r.find_statement_end(); return
        raise BasicError(f"unsupported statement token/byte {b} ({TOK.get(b, chr(b) if b < 128 else hex(b))})")

    def resume_after_current_statement(self, r: Reader) -> Tuple[int, int]:
        end = r.find_statement_end()
        if end < r.end and r.data[end] == 58:
            return self.pc_line, end + 1
        return self.pc_line + 1, 0

    def eval_expr_until(self, r: Reader, end: int) -> Any:
        rr = Reader(r.data, self, pos=r.pos, end=end)
        v = ExpressionParser(rr).parse()
        r.pos = rr.pos
        return v

    def stmt_print(self, r: Reader):
        end = r.find_statement_end()
        printed_any = False
        newline = True
        while r.pos < end:
            r.skip_spaces()
            if r.pos >= end:
                break
            b = r.raw_peek()
            if b == 59:  # ;
                r.get(); newline = False; continue
            if b == 44:  # comma tab
                r.get(); self.screen.write("    "); printed_any = True; newline = False; continue
            val = self.eval_expr_until_soft(r, end)
            if isinstance(val, str):
                self.screen.write(val)
            else:
                self.screen.write(basic_num(to_num(val)))
            printed_any = True
            newline = True
        r.pos = end
        if newline:
            self.screen.newline()

    def eval_expr_until_soft(self, r: Reader, end: int) -> Any:
        # Evaluate one expression in a PRINT list. It naturally stops before ; , :
        # or before the start of an adjacent expression such as "A"X.
        rr = Reader(r.data, self, pos=r.pos, end=end)
        v = ExpressionParser(rr).parse()
        r.pos = rr.pos
        return v

    def stmt_input(self, r: Reader):
        end = r.find_statement_end()
        prompt = "? "
        r.skip_spaces()
        if r.raw_peek() == 34:
            prompt = petscii_to_display(r.read_string_literal())
            if r.accept(59) or r.accept(44):
                pass
        self.screen.render()
        raw = input(prompt + " ")
        parts = [p.strip() for p in raw.split(',')]
        idx = 0
        while r.pos < end:
            r.skip_spaces()
            if r.raw_peek() in (44, 59):
                r.get(); continue
            target = self.parse_lvalue(r)
            val_s = parts[idx] if idx < len(parts) else ""
            idx += 1
            if target[0].endswith('$'):
                val: Any = val_s.upper()
            else:
                try: val = float(val_s)
                except ValueError: val = 0.0
            self.assign_lvalue(target, val)
        r.pos = end

    def stmt_get(self, r: Reader):
        end = r.find_statement_end()
        target = self.parse_lvalue(r)
        self.screen.render("Keys: arrows or WASD for directions, Enter=return, Ctrl-C=quit")
        ch = self.read_key()
        self.assign_lvalue(target, ch)
        r.pos = end

    def read_key(self) -> str:
        # Return one PETSCII-like char. Blocks, because modern terminals do not
        # need the C64-style polling loop.
        if not sys.stdin.isatty():
            s = sys.stdin.read(1)
            return s.upper() if s else ""
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
            if ch == '\x03':
                raise KeyboardInterrupt
            if ch == '\r' or ch == '\n':
                return PET_RETURN
            if ch == '\x1b':
                # Arrow key escape sequence.
                seq = ''
                if select.select([sys.stdin], [], [], 0.05)[0]:
                    seq += sys.stdin.read(1)
                if select.select([sys.stdin], [], [], 0.05)[0]:
                    seq += sys.stdin.read(1)
                if seq == '[A': return PET_UP
                if seq == '[B': return PET_DOWN
                if seq == '[C': return PET_RIGHT
                if seq == '[D': return PET_LEFT
                return ''
            up = ch.upper()
            # DOTS asks for cursor keys; allow WASD as friendly aliases once the
            # game is in GET mode. Plain W/A/S/D still work for letter games too,
            # but if a game compares to arrows it will get arrows.
            if up == 'W': return PET_UP
            if up == 'S': return PET_DOWN
            if up == 'D': return PET_RIGHT
            if up == 'A': return PET_LEFT
            return up
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)

    def stmt_for(self, r: Reader):
        var = r.read_identifier()
        r.expect(0xB2)
        val = to_num(ExpressionParser(r).parse())
        self.set_var(var, val)
        if not r.accept(0xA4):
            raise BasicError("FOR without TO")
        end = to_num(ExpressionParser(r).parse())
        step = 1.0
        if r.accept(0xA9):
            step = to_num(ExpressionParser(r).parse())
        resume = self.resume_after_current_statement(r)
        self.for_stack.append(ForFrame(var, end, step, resume[0], resume[1]))

    def stmt_next(self, r: Reader):
        end = r.find_statement_end()
        names = []
        while r.pos < end:
            r.skip_spaces()
            if r.pos >= end: break
            if r.raw_peek() == 44:
                r.get(); continue
            names.append(r.read_identifier())
        if not names:
            names = [self.for_stack[-1].var] if self.for_stack else []
        for name in names:
            idx = None
            for i in range(len(self.for_stack) - 1, -1, -1):
                if self.for_stack[i].var == name:
                    idx = i; break
            if idx is None:
                raise BasicError(f"NEXT without FOR for {name}")
            fr = self.for_stack[idx]
            newv = to_num(self.get_var(fr.var)) + fr.step
            self.set_var(fr.var, newv)
            if (fr.step >= 0 and newv <= fr.end + 1e-9) or (fr.step < 0 and newv >= fr.end - 1e-9):
                self.pc_line, self.pc_pos = fr.line_index, fr.pos
                raise Jump(kind="nextpos")
            else:
                self.for_stack.pop(idx)
        r.pos = end

    def stmt_dim(self, r: Reader):
        end = r.find_statement_end()
        while r.pos < end:
            name = r.read_identifier()
            dims = []
            r.expect(40)
            while True:
                dims.append(int(to_num(ExpressionParser(r).parse())))
                if r.accept(41): break
                r.expect(44)
            self.array_dims[name] = tuple(dims)
            self.arrays[name] = {}
            r.skip_spaces()
            if r.raw_peek() == 44: r.get()
            else: break
        r.pos = end

    def stmt_read(self, r: Reader):
        end = r.find_statement_end()
        while r.pos < end:
            target = self.parse_lvalue(r)
            if self.data_ptr >= len(self.data_items):
                raise BasicError("out of DATA")
            self.assign_lvalue(target, self.data_items[self.data_ptr])
            self.data_ptr += 1
            r.skip_spaces()
            if r.raw_peek() == 44: r.get()
            else: break
        r.pos = end

    def stmt_if(self, r: Reader):
        then_pos = r.find_token_or_end(0xA7)
        goto_pos = r.find_token_or_end(0x89)
        # Commodore BASIC allows both IF expr THEN ... and IF expr GOTO line.
        split_pos = min(then_pos, goto_pos)
        cond = self.eval_expr_until(r, split_pos)
        if split_pos >= r.end:
            r.pos = r.end; return
        keyword = r.data[split_pos]
        r.pos = split_pos + 1
        if not truthy(cond):
            r.pos = r.end
            return
        r.skip_spaces()
        # THEN followed by a line number is shorthand GOTO.
        # IF expr GOTO line is also supported here.
        if keyword == 0x89 or (r.raw_peek() is not None and (48 <= r.raw_peek() <= 57)):
            target = int(self.eval_expr_until(r, r.find_statement_end()))
            raise Jump(target)
        # Execute the first statement after THEN immediately. If there are more
        # colon-separated statements, the main line loop will continue them.
        self.execute_statement(r)
        return

    def stmt_on(self, r: Reader):
        selector = int(to_num(ExpressionParser(r).parse()))
        r.skip_spaces()
        kind = None
        if r.accept(0x89): kind = 'goto'
        elif r.accept(0x8D): kind = 'gosub'
        else: raise BasicError("ON without GOTO/GOSUB")
        targets = []
        end = r.find_statement_end()
        while r.pos < end:
            r.skip_spaces()
            if r.raw_peek() == 44:
                r.get(); continue
            targets.append(int(to_num(ExpressionParser(r).parse())))
        r.pos = end
        if 1 <= selector <= len(targets):
            if kind == 'gosub':
                self.gosub_stack.append(self.resume_after_current_statement(r))
            raise Jump(targets[selector - 1])

    def stmt_def(self, r: Reader):
        if not r.accept(0xA5):
            raise BasicError("DEF without FN")
        name = r.read_identifier()
        r.expect(40)
        param = r.read_identifier()
        r.expect(41)
        r.expect(0xB2)
        end = r.find_statement_end()
        expr = r.data[r.pos:end]
        self.fndefs[name] = FnDef(param, expr)
        r.pos = end

    def stmt_poke(self, r: Reader):
        addr = int(to_num(ExpressionParser(r).parse()))
        r.expect(44)
        value = int(to_num(ExpressionParser(r).parse()))
        self.screen.poke(addr, value)
        r.pos = r.find_statement_end()
        if not self.turbo and self.pc_line % 4 == 0:
            pass

    def stmt_assignment(self, r: Reader):
        target = self.parse_lvalue(r)
        r.expect(0xB2)
        value = ExpressionParser(r).parse()
        self.assign_lvalue(target, value)

    def parse_lvalue(self, r: Reader):
        name = r.read_identifier()
        indexes = None
        if r.accept(40):
            indexes = []
            if not r.accept(41):
                while True:
                    indexes.append(ExpressionParser(r).parse())
                    if r.accept(41): break
                    r.expect(44)
        return (name, indexes)

    def assign_lvalue(self, target, value):
        name, indexes = target
        if name == "TI$":
            self.timer_base = time.monotonic()
            return
        if indexes is None:
            self.set_var(name, value)
        else:
            key = tuple(int(to_num(x)) for x in indexes)
            self.arrays.setdefault(name, {})[key] = self.coerce_type(name, value)

    def get_var(self, name: str) -> Any:
        if name == "TI$":
            return self.get_timer_string()
        return self.vars.get(name, "" if name.endswith('$') else 0.0)

    def set_var(self, name: str, value: Any):
        self.vars[name] = self.coerce_type(name, value)

    def coerce_type(self, name: str, value: Any) -> Any:
        if name.endswith('$'):
            return str(value)
        return to_num(value)

    def get_array(self, name: str, args: List[Any]) -> Any:
        key = tuple(int(to_num(x)) for x in args)
        return self.arrays.setdefault(name, {}).get(key, "" if name.endswith('$') else 0.0)

    def call_fn(self, name: str, arg: Any) -> Any:
        if name not in self.fndefs:
            raise BasicError(f"undefined FN{name}")
        fn = self.fndefs[name]
        old_present = fn.param in self.vars
        old_value = self.vars.get(fn.param)
        self.set_var(fn.param, arg)
        try:
            rr = Reader(fn.expr, self)
            return ExpressionParser(rr).parse()
        finally:
            if old_present:
                self.vars[fn.param] = old_value
            else:
                self.vars.pop(fn.param, None)

    def get_timer_string(self) -> str:
        elapsed = int(time.monotonic() - self.timer_base)
        h = (elapsed // 3600) % 100
        m = (elapsed // 60) % 60
        s = elapsed % 60
        return f"{h:02d}{m:02d}{s:02d}"

    def builtin(self, name: str, args: List[Any]) -> Any:
        if name == "INT": return math.floor(to_num(args[0]))
        if name == "ABS": return abs(to_num(args[0]))
        if name == "SGN": return -1 if to_num(args[0]) < 0 else (1 if to_num(args[0]) > 0 else 0)
        if name == "SQR": return math.sqrt(max(0, to_num(args[0])))
        if name == "SIN": return math.sin(to_num(args[0]))
        if name == "COS": return math.cos(to_num(args[0]))
        if name == "TAN": return math.tan(to_num(args[0]))
        if name == "ATN": return math.atan(to_num(args[0]))
        if name == "LOG": return math.log(max(1e-12, to_num(args[0])))
        if name == "EXP": return math.exp(to_num(args[0]))
        if name == "RND": return random.random()
        if name == "PEEK": return self.screen.peek(int(to_num(args[0])))
        if name == "LEN": return len(str(args[0]))
        if name == "ASC":
            s = str(args[0]); return ord(s[0]) if s else 0
        if name == "CHR$": return chr(int(to_num(args[0])) & 0xFF)
        if name == "LEFT$": return str(args[0])[:int(to_num(args[1]))]
        if name == "RIGHT$":
            s = str(args[0]); n = int(to_num(args[1])); return s[-n:] if n else ""
        if name == "MID$":
            s = str(args[0]); start = max(1, int(to_num(args[1]))) - 1
            if len(args) >= 3:
                return s[start:start + int(to_num(args[2]))]
            return s[start:]
        if name == "VAL":
            try: return float(str(args[0]).strip())
            except ValueError: return 0.0
        raise BasicError(f"unsupported builtin {name}")


def main():
    ap = argparse.ArgumentParser(description="Play/detokenize Commodore BASIC V2 .prg files")
    ap.add_argument('prg', help='tokenized Commodore BASIC .prg file')
    ap.add_argument('--list', action='store_true', help='detokenize/list the PRG instead of running it')
    ap.add_argument('--screen', default='vic20', choices=['vic20', 'c64'], help='virtual screen size')
    ap.add_argument('--turbo', action='store_true', help='skip cosmetic delays/rendering where possible')
    args = ap.parse_args()
    if args.screen == 'c64':
        vm = BasicVM.from_prg(args.prg, width=40, height=25, turbo=args.turbo)
    else:
        vm = BasicVM.from_prg(args.prg, width=22, height=23, turbo=args.turbo)
    if args.list:
        print(vm.list_program())
    else:
        vm.run()


if __name__ == '__main__':
    main()

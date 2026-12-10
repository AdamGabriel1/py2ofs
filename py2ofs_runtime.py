"""py2ofs: helpers OFS embutidos como strings, como mixin de Translator."""

from py2ofs_base import (
    PRIM_HELPER,
    tname,
)


class RuntimeMixin:
    def helpers_code(self):
        h = self.u.helpers
        out = []
        for item in sorted(x for x in h if x.startswith("dget|")):
            _, k, v = item.split("|")
            out += [f"vein py2_dget_{k}_{v}(m: {tname(('dict', k, ('list', v)))}, k: {k}) -> {tname(('list', v))} {{",
                    f"    forge vazio: {tname(('list', v))} = [];", "    return m.get_or(k, vazio);", "}", ""]
        if "repeat" in h:
            out += ["vein py2_repeat(s: obsidian, n: stone) -> obsidian {",
                    '    forge out: obsidian = "";', "    forge i: stone = 0;",
                    "    while (i < n) { out = out + s; i = i + 1; }", "    return out;", "}", ""]
        if "pad_stone" in h:
            out += ["vein py2_pad_stone(x: stone, w: stone) -> obsidian {",
                    "    forge out: obsidian = ofs_stone_to_obsidian(x);",
                    "    while (ofs_str_len(out) < w) { out = \" \" + out; }", "    return out;", "}", ""]
        if "capitalize" in h:
            out += ["vein py2_capitalize(s: obsidian) -> obsidian {",
                    "    if (utf8.len(s) == 0) { return s; }",
                    "    return utf8.upper(utf8.sub(s, 0, 1)) + utf8.lower(utf8.sub(s, 1, utf8.len(s) - 1));",
                    "}", ""]
        if "pow_i" in h:  # expoente negativo sairia float no Python: erro explícito, nunca 1 silencioso
            out += ["vein py2_pow_i(b: stone, e: stone) -> stone {",
                    '    if (e < 0) { quake "potencia com expoente negativo nao cabe em inteiro"; }',
                    "    forge r: stone = 1;", "    forge i: stone = 0;",
                    "    while (i < e) { r = r * b; i = i + 1; }", "    return r;", "}", ""]
        if "pow_f" in h:  # base 0 com expoente negativo é divisão por zero no Python: erro, não inf/0 silencioso
            out += ["vein py2_pow_f(b: crystal, e: stone) -> crystal {",
                    '    if ((e < 0) && (b == 0.0)) { quake "0 elevado a expoente negativo e divisao por zero"; }',
                    "    forge r: crystal = 1.0;", "    forge i: stone = 0;",
                    "    forge n: stone = e;", "    if (e < 0) { n = 0 - e; }",
                    "    while (i < n) { r = r * b; i = i + 1; }",
                    "    if (e < 0) { r = 1.0 / r; }", "    return r;", "}", ""]
        if "floordiv_stone" in h:  # Python: piso; OFS divide truncando
            out += ["vein py2_floordiv_stone(a: stone, b: stone) -> stone {",
                    "    forge q: stone = a / b;",
                    "    if ((a % b != 0) && ((a < 0) != (b < 0))) { q = q - 1; }",
                    "    return q;", "}", ""]
        if "mod_stone" in h:  # Python: resto com o sinal do divisor; OFS usa o sinal do dividendo
            out += ["vein py2_mod_stone(a: stone, b: stone) -> stone {",
                    "    forge r: stone = a % b;",
                    "    if ((r != 0) && ((r < 0) != (b < 0))) { r = r + b; }",
                    "    return r;", "}", ""]
        for t in ("stone", "crystal"):
            if f"abs_{t}" in h:
                out += [f"vein py2_abs_{t}(x: {t}) -> {t} {{", "    if (x < 0) { return -x; }", "    return x;", "}", ""]
            if f"min_{t}" in h:
                out += [f"vein py2_min_{t}(a: {t}, b: {t}) -> {t} {{", "    if (a < b) { return a; }", "    return b;", "}", ""]
            if f"max_{t}" in h:
                out += [f"vein py2_max_{t}(a: {t}, b: {t}) -> {t} {{", "    if (a > b) { return a; }", "    return b;", "}", ""]
            for fn, cmp in (("min", "<"), ("max", ">")):  # min/max de lista de int ou float
                if f"{fn}seq_{t}" in h:
                    out += [f"vein py2_{fn}seq_{t}(xs: Array<{t}>) -> {t} {{",
                            f'    if (ofs_array_len(xs) == 0) {{ quake "{fn}() de sequencia vazia"; }}',
                            f"    forge m: {t} = xs[0];", "    forge i: stone = 1;",
                            f"    while (i < ofs_array_len(xs)) {{ if (xs[i] {cmp} m) {{ m = xs[i]; }} i = i + 1; }}",
                            "    return m;", "}", ""]
        for t in sorted(PRIM_HELPER):
            if f"at_{t}" in h:
                out += [f"vein py2_at_{t}(xs: Array<{t}>, i: stone) -> {t} {{",
                        "    if (i < 0) { return xs[ofs_array_len(xs) + i]; }",
                        "    return xs[i];", "}", ""]
        if "bool_str" in h:
            out += ["vein py2_bool_str(b: bool) -> obsidian {", '    if (b) { return "True"; }', '    return "False";', "}", ""]
        if "range_list" in h:
            out += ["vein py2_range_list(a: stone, b: stone, s: stone) -> Array<stone> {",
                    "    forge out: Array<stone> = [];", "    forge i: stone = a;",
                    '    if (s == 0) { quake "range() arg 3 must not be zero"; }',
                    "    if (s > 0) { while (i < b) { ofs_array_push(out, i); i = i + s; } }",
                    "    else { while (i > b) { ofs_array_push(out, i); i = i + s; } }",
                    "    return out;", "}", ""]
        if "slice_obsidian_str" in h:
            out += ["vein py2_slice_str(s: obsidian, a: stone, b: stone) -> obsidian {",
                    "    forge n: stone = ofs_str_len(s);",
                    "    if (a < 0) { a = a + n; }", "    if (b < 0) { b = b + n; }",
                    "    if (a < 0) { a = 0; }", "    if (b > n) { b = n; }",
                    "    if (b <= a) { return \"\"; }",
                    "    return ofs_str_substr(s, a, b - a);", "}", ""]
        for t in sorted(PRIM_HELPER):
            if f"slice_{t}" in h:
                out += [f"vein py2_slice_{t}(xs: Array<{t}>, a: stone, b: stone) -> Array<{t}> {{",
                        "    forge n: stone = ofs_array_len(xs);",
                        "    if (a < 0) { a = a + n; }", "    if (b < 0) { b = b + n; }",
                        "    if (a < 0) { a = 0; }", "    if (b > n) { b = n; }",
                        f"    forge out: Array<{t}> = [];", "    forge i: stone = a;",
                        "    while (i < b) { ofs_array_push(out, xs[i]); i = i + 1; }",
                        "    return out;", "}", ""]
            if f"index_{t}" in h:
                out += [f"vein py2_index_{t}(xs: Array<{t}>, v: {t}) -> stone {{",
                        "    forge i: stone = 0;",
                        "    while (i < ofs_array_len(xs)) {",
                        "        if (xs[i] == v) { return i; }",
                        "        i = i + 1;", "    }",
                        '    quake "valor nao esta na lista";', "    return -1;", "}", ""]
            if f"remove_{t}" in h:
                out += [f"vein py2_remove_{t}(xs: Array<{t}>, v: {t}) {{",
                        "    forge i: stone = 0;",
                        "    while (i < ofs_array_len(xs)) {",
                        "        if (xs[i] == v) {",
                        "            forge j: stone = i;",
                        "            while (j < ofs_array_len(xs) - 1) { xs[j] = xs[j + 1]; j = j + 1; }",
                        "            ofs_array_pop(xs);",
                        "            return;",
                        "        }",
                        "        i = i + 1;", "    }",
                        '    quake "valor nao esta na lista";', "}", ""]
        for t in sorted(PRIM_HELPER):
            if f"in_{t}" in h:
                out += [f"vein py2_in_{t}(xs: Array<{t}>, v: {t}) -> bool {{",
                        "    cycle (x in xs) {", "        if (x == v) { return true; }", "    }",
                        "    return false;", "}", ""]
        return out

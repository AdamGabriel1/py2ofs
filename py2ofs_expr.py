"""py2ofs: conversão e emissão de expressões, como mixin de Translator."""

import ast
import json
from py2ofs_base import (
    ARITH,
    BUILTINS,
    CMP,
    OFS_RESERVED,
    PI,
    PRIM_HELPER,
    PRIM_KV,
    ZERO,
    _drop_first,
    tname,
    unify,
)

NUM_CMP = {"stone", "crystal", "bool"}  # tipos comparáveis entre si (bool é int em Python)
_NOMES_PRIM = {"stone": "inteiro", "crystal": "decimal", "obsidian": "texto", "bool": "booleano",
               "void": "nenhum", "null": "nulo"}


def _zero_neg(e):
    """Potência com base literal 0 e expoente literal negativo (Python: ZeroDivisionError)."""
    try:
        return ast.literal_eval(e.left) == 0 and ast.literal_eval(e.right) < 0
    except (ValueError, TypeError):
        return False


def fmt_tipo(t):
    """Nome legível de um tipo interno para mensagens ao usuário."""
    if t is None:
        return "desconhecido"
    if isinstance(t, str):
        return _NOMES_PRIM.get(t, t)
    if t[0] == "cls":
        return t[1]
    if t[0] == "list":
        return f"lista de {fmt_tipo(t[1]) if t[1] is not None else 'tipo desconhecido'}"
    if t[0] == "dict":
        return f"dicionário de {fmt_tipo(t[1])} para {fmt_tipo(t[2])}"
    return str(t)


class ExprMixin:
    # ---- conversão e emissão de expressões -----------------------------
    def ident(self, name):
        return name + "_" if name in OFS_RESERVED else name

    def quote(self, s):
        return json.dumps(s, ensure_ascii=False)

    def cast(self, code, src, dst):
        """Converte um valor para o tipo destino. Valor de classe concreta que vai para
        um habit passa por variável tipada como o habit (OFS exige isso para a vtable)."""
        if dst == "crystal" and src == "stone":
            return f"({code} as crystal)"
        if isinstance(dst, tuple) and dst[0] == "cls" and dst[1] in self.classes \
                and self.classes[dst[1]].is_habit and isinstance(src, tuple) and src[0] == "cls" \
                and src[1] != dst[1]:
            tmp = self.temp()
            self.pre.append(f"forge {tmp}: {dst[1]} = {code};")
            return tmp
        return code

    def tn(self, t, node):
        n = tname(t)
        if n is None:
            self.u.err(node, f"tipo não identificado ({fmt_tipo(t)}); falta valor ou anotação de origem")
            return "?"
        return n

    def temp(self):
        self.tmp_n += 1
        return f"tmp_{self.tmp_n}"

    def expr(self, e, ctx, want=None):
        code, t = self.expr_t(e, ctx)
        return self.cast(code, t, want) if want is not None else code

    def expr_t_hint(self, e, ctx, tgt):
        """Literal vazio ({} ou []) herda o tipo do alvo da atribuição, também dentro de a if c else b."""
        tt = self.typ(tgt, ctx)
        if isinstance(e, ast.IfExp) and isinstance(tt, tuple) and tt[0] in ("dict", "list"):
            tmp = self.temp()
            cond = self.expr(e.test, ctx)
            a, at = self.expr_t_hint(e.body, ctx, tgt)
            b, bt = self.expr_t_hint(e.orelse, ctx, tgt)
            a = self.cast(a, at, tt) if at is not None else a
            b = self.cast(b, bt, tt) if bt is not None else b
            self.pre.append(f"forge {tmp}: {self.tn(tt, e)};")
            self.pre.append(f"if ({cond}) {{ {tmp} = {a}; }} else {{ {tmp} = {b}; }}")
            return tmp, tt
        if isinstance(e, (ast.Dict, ast.List)) and not (getattr(e, "keys", None) or getattr(e, "elts", None)):
            tt = self.typ(tgt, ctx)
            if isinstance(tt, tuple) and tt[0] in ("dict", "list"):
                self.hint_t = tt
                try:
                    return self.expr_t(e, ctx)
                finally:
                    self.hint_t = None
        return self.expr_t(e, ctx)

    def once(self, node, ctx):
        """Código de uma subexpressão usada mais de uma vez: avaliada uma vez, em temporário."""
        if isinstance(node, (ast.Name, ast.Constant)):
            return self.expr(node, ctx)
        code, t = self.expr_t(node, ctx)
        tmp = self.temp()
        self.pre.append(f"forge {tmp}: {self.tn(t, node)} = {code};")
        self.subst_expr()[id(node)] = (node, tmp, t)
        return tmp

    def subst_expr(self):
        return self.__dict__.setdefault("_subst", {})

    def truth(self, code, t, node):
        """Condição OFS de verdade (Python) de um valor de tipo t."""
        if t == "bool":
            return code
        if t == "stone":
            return f"({code} != 0)"
        if t == "crystal":
            return f"({code} != 0.0)"
        if t == "obsidian":
            return f'({code} != "")'
        if isinstance(t, tuple) and t[0] == "list":
            return f"(ofs_array_len({code}) != 0)"
        if isinstance(t, tuple) and t[0] == "dict":
            self.u.uses_map = True
            return f"({code}.len() != 0)"
        self.u.err(node, f"valor de tipo {tname(t) or t} não tem verdade definida (use comparação explícita)")
        return "false"

    def num(self, code, t):
        """bool vira int (True + 1 é 2 em Python)."""
        if t == "bool":
            return f"({code} as stone)", "stone"
        return code, t

    def expr_t(self, e, ctx):
        u = self.u
        if id(e) in self.subst_expr():
            _, code, t = self.subst_expr()[id(e)]
            return code, t
        t = self.typ(e, ctx)
        if self.hint_t is not None and isinstance(e, (ast.Dict, ast.List)):
            t = self.hint_t
        if isinstance(e, ast.Constant):
            v = e.value
            if v is None:
                return "null", "null"
            if isinstance(v, bool):
                return ("true" if v else "false"), "bool"
            if isinstance(v, str):
                return self.quote(v), "obsidian"
            if isinstance(v, float):
                return repr(v), "crystal"
            if isinstance(v, int):
                return repr(v), "stone"
            u.err(e, "constante não suportada")
            return "?", None
        if isinstance(e, ast.Name):
            if e.id == "self":
                return "self", t
            if e.id == "pi" and self.imports_pi() and e.id not in ctx["env"]:
                return PI, "crystal"
            if ctx["fn"] is not None and e.id not in ctx["env"] and e.id in u.globals_assigned:
                u.err(e, f"variável global '{e.id}' usada dentro de função não é suportada")
            if e.id in self.funcs or e.id in self.classes:
                u.err(e, f"função/classe '{e.id}' usada como valor não é suportada")
            return self.ident(e.id), t
        if isinstance(e, ast.Attribute):
            if isinstance(e.value, ast.Name) and e.value.id == "math" and e.attr == "pi":
                return PI, "crystal"
            oc, ot = self.expr_t(e.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "cls" and self.classes.get(ot[1]) and self.classes[ot[1]].is_habit:
                u.err(e, f"campo '{e.attr}' acessado por habit não é suportado")
            return f"{oc}.{self.ident(e.attr)}", t
        if isinstance(e, ast.Subscript):
            ot = self.typ(e.value, ctx)
            if isinstance(e.slice, ast.Slice):
                sl = e.slice
                if sl.step is not None:
                    u.err(e, "fatiamento com passo não é suportado")
                    return "?", t
                if ot == "obsidian":
                    oc = self.once(e.value, ctx)
                    a = self.expr(sl.lower, ctx) if sl.lower is not None else "0"
                    b = self.expr(sl.upper, ctx) if sl.upper is not None else f"ofs_str_len({oc})"
                    u.helpers.add("slice_obsidian_str")
                    return f"py2_slice_str({oc}, {a}, {b})", "obsidian"
                if not isinstance(ot, tuple) or ot[0] != "list" \
                        or not isinstance(ot[1], str) or ot[1] not in PRIM_HELPER:
                    u.err(e, "fatiamento só para lista de primitivos e str")
                    return "?", t
                oc = self.once(e.value, ctx)
                a = self.expr(sl.lower, ctx) if sl.lower is not None else "0"
                b = self.expr(sl.upper, ctx) if sl.upper is not None else f"ofs_array_len({oc})"
                u.helpers.add(f"slice_{ot[1]}")
                return f"py2_slice_{ot[1]}({oc}, {a}, {b})", t
            idx = e.slice
            if isinstance(idx, ast.UnaryOp) and isinstance(idx.op, ast.USub) and isinstance(idx.operand, ast.Constant) \
                    and isinstance(ot, tuple) and ot[0] == "list":
                oc = self.once(e.value, ctx)
                return f"{oc}[ofs_array_len({oc}) - {idx.operand.value}]", t
            oc = self.expr(e.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "dict":
                zero = ZERO.get(ot[2]) if isinstance(ot[2], str) else None
                if zero is None and isinstance(ot[2], tuple) and ot[2][0] == "list" \
                        and ot[1] in PRIM_KV and ot[2][1] in PRIM_KV:
                    u.helpers.add(f"dget|{ot[1]}|{ot[2][1]}")
                    return f"py2_dget_{ot[1]}_{ot[2][1]}({oc}, {self.expr(e.slice, ctx)})", t
                if zero is None:
                    u.err(e, "leitura de dicionário com valor não primitivo não é suportada; use .get()")
                    return "?", t
                u.uses_map = True
                return f"{oc}.get_or({self.expr(e.slice, ctx)}, {zero})", t
            if isinstance(ot, tuple) and ot[0] == "list" and isinstance(ot[1], str) and ot[1] in PRIM_HELPER \
                    and not isinstance(idx, ast.Constant):
                u.helpers.add(f"at_{ot[1]}")
                return f"py2_at_{ot[1]}({oc}, {self.expr(idx, ctx)})", t
            return f"{oc}[{self.expr(e.slice, ctx)}]", t
        if isinstance(e, ast.List):
            if not e.elts:
                return "[]", t
            elem = t[1] if isinstance(t, tuple) and t[0] == "list" else None
            return "[" + ", ".join(self.expr(x, ctx, want=elem) for x in e.elts) + "]", t
        if isinstance(e, ast.Dict):
            if any(k is None for k in e.keys):
                u.err(e, "dicionário com ** não é suportado")
                return "?", t
            u.uses_map = True
            if not isinstance(t, tuple) or t[0] != "dict" or tname(t) is None:
                u.err(e, "dicionário com tipos não identificados")
                return "?", t
            kn, vn = tname(t[1]), tname(t[2])
            tmp = self.temp()
            self.pre.append(f"forge {tmp}: Map<{kn}, {vn}> = map.new<{kn}, {vn}>();")
            for k, v in zip(e.keys, e.values):
                self.pre.append(f"{tmp}.set({self.expr(k, ctx)}, {self.expr(v, ctx)});")
            return tmp, t
        if isinstance(e, ast.BinOp):
            return self.binop(e, ctx, t)
        if isinstance(e, ast.UnaryOp):
            if isinstance(e.op, ast.Not):
                return f"!({self.expr(e.operand, ctx)})", "bool"
            if isinstance(e.op, ast.USub):
                oc, ot = self.num(*self.expr_t(e.operand, ctx))
                return f"-({oc})", ot if ot is not None else t
            if isinstance(e.op, ast.UAdd):
                return self.expr_t(e.operand, ctx)
            u.err(e, "operador unário não suportado")
            return "?", t
        if isinstance(e, ast.BoolOp):
            return self.boolop(e, ctx)
        if isinstance(e, ast.Compare):
            return self.compare(e, ctx), "bool"
        if isinstance(e, ast.IfExp):
            tt = t if t is not None else "stone"
            tmp = self.temp()
            cond = self.expr(e.test, ctx)
            # pré-comandos de cada ramo ficam dentro do próprio ramo (avaliação só se escolhido)
            a, pre_a = self.capture(lambda: self.expr(e.body, ctx, want=tt))
            b, pre_b = self.capture(lambda: self.expr(e.orelse, ctx, want=tt))
            self.pre.append(f"forge {tmp}: {self.tn(tt, e)};")
            self.pre.append(f"if ({cond}) {{ {' '.join(pre_a + [f'{tmp} = {a};'])} }} "
                            f"else {{ {' '.join(pre_b + [f'{tmp} = {b};'])} }}")
            return tmp, tt
        if isinstance(e, ast.JoinedStr):
            parts = []
            for v in e.values:
                if isinstance(v, ast.Constant):
                    parts.append(self.quote(v.value))
                elif isinstance(v, ast.FormattedValue):
                    width = None
                    if v.format_spec is not None and len(v.format_spec.values) == 1 \
                            and isinstance(v.format_spec.values[0], ast.Constant) \
                            and str(v.format_spec.values[0].value).isdigit():
                        width = v.format_spec.values[0].value
                    if (v.format_spec is not None and width is None) or v.conversion != -1:
                        u.err(v, "formatação (:fmt, !r) em f-string não é suportada")
                    code, vt = self.expr_t(v.value, ctx)
                    if width is not None:
                        if vt != "stone":
                            u.err(v, "largura em f-string só para inteiro")
                        u.helpers.add("pad_stone")
                        code = f"py2_pad_stone({code}, {width})"
                        parts.append(code)
                        continue
                    if vt == "bool":
                        u.helpers.add("bool_str")
                        code = f"py2_bool_str({code})"
                    elif vt == "stone":
                        code = f"ofs_stone_to_obsidian({code})"
                    elif vt == "crystal":
                        code = f"ofs_crystal_to_obsidian({code})"
                    elif vt is None:
                        u.warn(v, "valor de tipo desconhecido em f-string: se não for texto, a saída do OFS falha")
                    elif vt != "obsidian":
                        u.err(v, f"valor de tipo {tname(vt) or vt} em f-string não é suportado")
                    parts.append(code)
            if not parts:
                return '""', "obsidian"
            if not isinstance(e.values[0], ast.Constant):
                parts.insert(0, '""')
            return "(" + " + ".join(parts) + ")", "obsidian"
        if isinstance(e, ast.Call):
            return self.call(e, ctx, t)
        u.err(e, f"expressão não suportada: {type(e).__name__}")
        return "?", t

    def boolop(self, e, ctx):
        """and/or com curto-circuito. Operandos bool usam && e ||; outros tipos viram cadeia de
        if, para que cada operando (e seus pré-comandos) só seja avaliado quando preciso."""
        u = self.u
        is_and = isinstance(e.op, ast.And)
        known = [t for t in (self.typ(v, ctx) for v in e.values) if t is not None]
        if not known or all(t == "bool" for t in known):
            rt = "bool"
        elif "bool" in known:
            rt = "bool"  # bool com outro tipo: o resultado é a verdade, não o operando
            u.warn(e, "and/or misturando bool com número ou texto: o resultado é tratado como bool")
        else:
            rt, conflict = known[0], False
            for t in known[1:]:
                rt, c = unify(rt, t)
                conflict = conflict or c
            if conflict:
                u.err(e, "and/or com operandos de tipos diferentes não é suportado")
                return "?", None
        parts = []
        for i, v in enumerate(e.values):
            if i == 0:
                code, vt = self.expr_t(v, ctx)
                parts.append(([], code, vt))
            else:
                (code, vt), pre = self.capture(lambda v=v: self.expr_t(v, ctx))
                parts.append((pre, code, vt))
        if rt == "bool" and all(vt in ("bool", None) for _, _, vt in parts) \
                and not any(pre for pre, _, _ in parts):
            op = " && " if is_and else " || "
            return "(" + op.join(code for _, code, _ in parts) + ")", "bool"
        tmp = self.temp()
        self.pre.append(f"forge {tmp}: {self.tn(rt, e)};")

        def chain(i):
            pre, code, vt = parts[i]
            val = code if rt != "bool" or vt == "bool" else self.truth(code, vt, e)
            out = pre + [f"{tmp} = {val};"]
            if i + 1 == len(parts):
                return out
            cond = self.truth(tmp, rt, e)
            cond = cond if is_and else f"!{cond}"
            return out + [f"if ({cond}) {{"] + ["    " + x for x in chain(i + 1)] + ["}"]

        self.pre.extend(chain(0))
        return tmp, rt

    def binop(self, e, ctx, t):
        u = self.u
        lc, lt = self.expr_t(e.left, ctx)
        rc, rt = self.expr_t(e.right, ctx)
        op = e.op
        if "obsidian" in (lt, rt) and not (isinstance(op, ast.Mult) and {lt, rt} <= {"obsidian", "stone"}) \
                and not (isinstance(op, ast.Add) and lt == rt == "obsidian"):
            if isinstance(op, ast.Mod) and lt == "obsidian":
                u.err(e, "formatação com % (printf) não é suportada; use f-string")
                return "?", t
            # Python lança TypeError para texto com número (exceto str * int)
            u.err(e, "operação entre texto e número não é suportada (o Python lança TypeError)")
            return "?", t
        if isinstance(op, ast.Add) and "obsidian" in (lt, rt):
            return f"({lc} + {rc})", "obsidian"
        if isinstance(op, ast.Mult) and "obsidian" in (lt, rt):
            if lt == "stone" and rt == "obsidian":
                lc, rc, lt, rt = rc, lc, rt, lt
            if lt == "obsidian" and rt == "stone":
                u.helpers.add("repeat")
                return f"py2_repeat({lc}, {rc})", "obsidian"
            u.err(e, "repetição de string só com str * inteiro")
            return "?", "obsidian"
        lc, lt = self.num(lc, lt)
        rc, rt = self.num(rc, rt)
        if isinstance(op, ast.Div):
            return f"(({lc} as crystal) / ({rc} as crystal))", "crystal"
        if isinstance(op, ast.FloorDiv):
            if "crystal" in (lt, rt):
                u.err(e, "// com float não é suportado")
                return "?", t
            u.helpers.add("floordiv_stone")
            return f"py2_floordiv_stone({lc}, {rc})", "stone"
        if isinstance(op, ast.Pow):
            if _zero_neg(e):
                u.err(e, "0 elevado a expoente negativo é divisão por zero")
                return "?", t
            if lt in ("stone", "crystal") and rt == "stone":
                # base 0 e expoente negativo de variável: py2_pow_f faz 1.0 / 0.0 em tempo de execução
                if lt == "crystal" or t == "crystal":  # int ** negativo é float
                    u.helpers.add("pow_f")
                    return f"py2_pow_f({self.cast(lc, lt, 'crystal')}, {rc})", "crystal"
                u.helpers.add("pow_i")
                return f"py2_pow_i({lc}, {rc})", "stone"
            u.err(e, "potência só com inteiro elevado a inteiro, ou float elevado a inteiro")
            return "?", t
        if type(op) in ARITH:
            if isinstance(op, ast.Mod) and "crystal" in (lt, rt):
                u.err(e, "% com float não é suportado")
                return "?", t
            res = "crystal" if "crystal" in (lt, rt) else (lt or rt)
            if isinstance(op, ast.Mod) and res == "stone":
                u.helpers.add("mod_stone")
                return f"py2_mod_stone({lc}, {rc})", "stone"
            return f"({self.cast(lc, lt, res)} {ARITH[type(op)]} {self.cast(rc, rt, res)})", res
        u.err(e, f"operador não suportado: {type(op).__name__}")
        return "?", t

    def compare(self, e, ctx):
        parts = []
        left = e.left
        chained = len(e.ops) > 1
        for i, (op, right) in enumerate(zip(e.ops, e.comparators)):
            if chained:
                # operandos do meio de 0 < f() < 5 são usados em duas comparações: avaliar uma vez
                if i == 0 and not isinstance(left, (ast.Name, ast.Constant)):
                    self.once(left, ctx)
                if i < len(e.ops) - 1 and not isinstance(right, (ast.Name, ast.Constant)):
                    self.once(right, ctx)
            parts.append(self.cmp1(left, op, right, ctx, e))
            left = right
        return parts[0] if len(parts) == 1 else "(" + " && ".join(parts) + ")"

    def cmp1(self, left, op, right, ctx, node):
        u = self.u
        if isinstance(op, (ast.In, ast.NotIn)):
            rt = self.typ(right, ctx)
            lc, rc = self.expr(left, ctx), self.expr(right, ctx)
            if rt == "obsidian":
                code = f"ofs_str_contains({rc}, {lc})"
            elif isinstance(rt, tuple) and rt[0] == "dict":
                u.uses_map = True
                code = f"{rc}.has({lc})"
            elif isinstance(rt, tuple) and rt[0] == "list" and rt[1] in ("stone", "obsidian", "bool", "crystal"):
                lt = self.typ(left, ctx)
                if lt is not None and lt != rt[1] and {lt, rt[1]} != {"stone", "crystal"}:
                    # Python: valores de tipos diferentes nunca são iguais
                    code = "false"
                else:
                    u.helpers.add(f"in_{rt[1]}")
                    code = f"py2_in_{rt[1]}({rc}, {lc})"
            else:
                u.err(node, "operador 'in' só para str, lista de primitivos e dict")
                code = "false"
            return f"!({code})" if isinstance(op, ast.NotIn) else code
        if isinstance(op, (ast.Is, ast.IsNot)):
            return f"({self.expr(left, ctx)} {'==' if isinstance(op, ast.Is) else '!='} {self.expr(right, ctx)})"
        if type(op) not in CMP:
            u.err(node, f"comparação não suportada: {type(op).__name__}")
            return "false"
        lt, rt = self.typ(left, ctx), self.typ(right, ctx)
        lc, rc = self.expr(left, ctx), self.expr(right, ctx)
        if lt in NUM_CMP and rt in NUM_CMP and lt != rt:
            # Python: bool é int (1 == True)
            lc, lt = self.num(lc, lt)
            rc, rt = self.num(rc, rt)
        elif isinstance(op, (ast.Eq, ast.NotEq)) and lt is not None and rt is not None and lt != rt \
                and {lt, rt} != {"stone", "crystal"}:
            # Python: == entre tipos diferentes é sempre falso (sem erro)
            return "false" if isinstance(op, ast.Eq) else "true"
        if {lt, rt} == {"stone", "crystal"}:
            lc, rc = self.cast(lc, lt, "crystal"), self.cast(rc, rt, "crystal")
        return f"{lc} {CMP[type(op)]} {rc}"

    def call(self, e, ctx, t):
        u = self.u
        f = e.func
        if isinstance(f, ast.Name):
            n = f.id
            if n in self.classes:
                ci = self.classes[n]
                if ci.is_habit:
                    u.err(e, f"classe abstrata '{n}' não pode ser instanciada")
                    return "?", ("cls", n)
                fi, _ = self.find_method(n, "__init__")
                return f"{n}.new({self.call_args(e, fi, ctx)})", ("cls", n)
            if n in self.funcs:
                fi = self.funcs[n]
                return f"{self.ident(n)}({self.call_args(e, fi, ctx)})", fi.ret
            if e.keywords:
                u.err(e, f"argumentos nomeados não são suportados em '{n}'")
                return "?", t
            return self.builtin(e, ctx, n, t)
        if isinstance(f, ast.Attribute):
            if self.is_super(f.value):
                return self.super_call(e, ctx)
            if isinstance(f.value, ast.Name) and f.value.id in self.classes and ctx["fn"] is not None \
                    and ctx["fn"].owner is not None and e.args and isinstance(e.args[0], ast.Name) and e.args[0].id == "self":
                return self.explicit_base_call(e, ctx)
            ot = self.typ(f.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                fi, _ = self.find_method(ot[1], f.attr)
                if fi is None:
                    u.err(e, f"método '{f.attr}' não existe em {ot[1]}")
                    return "?", None
                is_self = isinstance(f.value, ast.Name) and f.value.id == "self"
                if not is_self and not self.classes[ot[1]].is_habit and self.overridden_by_subclass(ot[1], f.attr):
                    u.err(e, f"'{f.attr}' é sobrescrito em subclasse de {ot[1]}: use uma classe abstrata (ABC) para despacho dinâmico")
                oc = self.expr(f.value, ctx)
                return f"{oc}.{self.ident(f.attr)}({self.call_args(e, fi, ctx)})", fi.ret
            return self.method_builtin(e, ctx, ot, t)
        u.err(e, "chamada não suportada")
        return "?", t

    def is_super(self, node):
        return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "super" and not node.args

    def explicit_base_call(self, e, ctx):
        """Base.metodo(self, args): chamada explícita à versão da classe Base."""
        u = self.u
        f = e.func
        fi, anc = self.find_method(f.value.id, f.attr)
        if fi is None:
            if f.attr == "__init__":
                return "null", "null"
            u.err(e, f"{f.value.id}.{f.attr}() não encontrado")
            return "?", None
        mname = "_init" if f.attr == "__init__" else self.ident(f.attr)
        args = self.call_args(_drop_first(e), fi, ctx)
        return f"self.{mname}__{anc.name}({args})", fi.ret

    def super_call(self, e, ctx):
        u = self.u
        f = e.func
        owner = ctx["owner"]
        if owner is None or owner.base is None:
            if f.attr == "__init__":
                return "null", "null"
            u.err(e, "super() sem classe base")
            return "?", None
        fi, anc = self.find_method(owner.base, f.attr)
        if fi is None:
            if f.attr == "__init__":
                return "null", "null"
            u.err(e, f"super().{f.attr}() não encontrado")
            return "?", None
        if fi.abstract and self.trivial_body(fi.node):
            return "null", "null"  # corpo abstrato vazio: nada a executar
        mname = "_init" if f.attr == "__init__" else self.ident(f.attr)
        return f"self.{mname}__{anc.name}({self.call_args(e, fi, ctx)})", fi.ret

    def builtin(self, e, ctx, n, t):
        u = self.u
        a = e.args
        if n == "print":
            return self.print_expr(e, ctx), "null"
        if n == "input":
            u.uses_io = True
            u.warn(e, "input() vira etch(); o módulo io é anexado")
            return f"etch({self.expr(a[0], ctx) if a else chr(34) * 2})", "obsidian"
        if n == "int" and len(a) == 1:
            if isinstance(a[0], ast.Call) and isinstance(a[0].func, ast.Name) and a[0].func.id == "input":
                u.uses_io = True
                u.warn(e, "int(input()) vira etch_stone(): repete até digitar um inteiro")
                msg = self.expr(a[0].args[0], ctx) if a[0].args else '""'
                return f"etch_stone({msg})", "stone"
            at = self.typ(a[0], ctx)
            x = self.expr(a[0], ctx)
            if at == "obsidian":
                return f"ofs_obsidian_to_stone({x})", "stone"
            if at == "crystal":
                return f"({x} as stone)", "stone"
            if at in ("stone", "bool"):
                return self.num(x, at)[0], "stone"
            u.err(e, "int() de tipo desconhecido")
            return "?", "stone"
        if n == "float" and len(a) == 1:
            at = self.typ(a[0], ctx)
            x = self.expr(a[0], ctx)
            if at == "obsidian":
                return f"ofs_obsidian_to_crystal({x})", "crystal"
            return f"({x} as crystal)", "crystal"
        if n == "str" and len(a) == 1:
            at = self.typ(a[0], ctx)
            x = self.expr(a[0], ctx)
            if at == "obsidian":
                return x, "obsidian"
            if at == "stone":
                return f"ofs_stone_to_obsidian({x})", "obsidian"
            if at == "crystal":
                return f"ofs_crystal_to_obsidian({x})", "obsidian"
            u.err(e, "str() só para str, int e float")
            return "?", "obsidian"
        if n == "len" and len(a) == 1:
            at = self.typ(a[0], ctx)
            x = self.expr(a[0], ctx)
            if at == "obsidian":
                return f"ofs_str_len({x})", "stone"
            if isinstance(at, tuple) and at[0] == "dict":
                u.uses_map = True
                return f"{x}.len()", "stone"
            return f"ofs_array_len({x})", "stone"
        if n == "bool" and len(a) == 1:
            x, at = self.expr_t(a[0], ctx)
            return self.truth(x, at, e), "bool"
        if n == "abs" and len(a) == 1:
            at = self.typ(a[0], ctx)
            if at not in ("stone", "crystal"):
                u.err(e, "abs() só para int e float")
                return "?", at
            u.helpers.add(f"abs_{at}")
            return f"py2_abs_{at}({self.expr(a[0], ctx)})", at
        if n in ("min", "max") and len(a) == 2:
            (ac, at), (bc, bt) = self.expr_t(a[0], ctx), self.expr_t(a[1], ctx)
            res = "crystal" if "crystal" in (at, bt) else at
            if res not in ("stone", "crystal"):
                u.err(e, f"{n}() só para int e float")
                return "?", res
            u.helpers.add(f"{n}_{res}")
            return f"py2_{n}_{res}({self.cast(ac, at, res)}, {self.cast(bc, bt, res)})", res
        if n in ("min", "max") and len(a) == 1:
            at = self.typ(a[0], ctx)
            if isinstance(at, tuple) and at[0] == "list" and at[1] in ("stone", "crystal"):
                u.helpers.add(f"{n}seq_{at[1]}")
                return f"py2_{n}seq_{at[1]}({self.once(a[0], ctx)})", at[1]
            u.err(e, f"{n}() com um argumento só para lista de int ou float")
            return "?", t
        if n == "list" and len(a) == 1:
            arg = a[0]
            if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == "range":
                if not 1 <= len(arg.args) <= 3:
                    u.err(arg, "range() espera de 1 a 3 argumentos")
                    return "?", ("list", "stone")
                rng = [self.expr(x, ctx) for x in arg.args]
                start, stop, step = ("0", rng[0], "1") if len(rng) == 1 else \
                    (rng[0], rng[1], rng[2] if len(rng) == 3 else "1")
                u.helpers.add("range_list")
                return f"py2_range_list({start}, {stop}, {step})", ("list", "stone")
            at = self.typ(arg, ctx)
            if isinstance(at, tuple) and at[0] == "list" and isinstance(at[1], str) and at[1] in PRIM_HELPER:
                u.helpers.add(f"slice_{at[1]}")
                v = self.once(arg, ctx)
                return f"py2_slice_{at[1]}({v}, 0, ofs_array_len({v}))", at
        if n in BUILTINS:
            u.err(e, f"'{n}' não é suportado nesta posição")
            return "?", t
        u.err(e, f"função '{n}' não definida no projeto")
        return "?", t

    def method_builtin(self, e, ctx, ot, t):
        u = self.u
        f = e.func
        oc = self.expr(f.value, ctx)
        if isinstance(ot, tuple) and ot[0] == "list":
            if f.attr == "append" and len(e.args) == 1:
                return f"ofs_array_push({oc}, {self.expr(e.args[0], ctx, want=ot[1])})", "null"
            if f.attr == "pop" and not e.args:
                return f"ofs_array_pop({oc})", ot[1]
            if f.attr in ("remove", "index") and len(e.args) == 1 and isinstance(ot[1], str) and ot[1] in PRIM_HELPER:
                at = self.typ(e.args[0], ctx)
                if f.attr == "remove" and at is not None and at != ot[1] and {at, ot[1]} != {"stone", "crystal"}:
                    return 'quake "valor nao esta na lista"', "null"  # tipo diferente: nunca está na lista
                u.helpers.add(f"{f.attr}_{ot[1]}")
                v = self.expr(e.args[0], ctx, want=ot[1])
                if f.attr == "remove":
                    return f"py2_remove_{ot[1]}({oc}, {v})", "null"
                return f"py2_index_{ot[1]}({oc}, {v})", "stone"
        if ot == "obsidian" and f.attr == "capitalize" and not e.args:
            u.helpers.add("capitalize")
            u.uses_utf8 = True
            return f"py2_capitalize({oc})", "obsidian"
        if isinstance(ot, tuple) and ot[0] == "dict":
            if f.attr == "get" and len(e.args) == 2:
                u.uses_map = True
                return f"{oc}.get_or({self.expr(e.args[0], ctx)}, {self.expr(e.args[1], ctx)})", ot[2]
        u.err(e, f"método '{f.attr}' não suportado para este tipo")
        return "?", t

    def call_args(self, e, fi, ctx):
        u = self.u
        if fi is None:
            if e.args or e.keywords:
                u.err(e, "construtor sem __init__ não aceita argumentos")
            return ""
        slots = [None] * len(fi.params)
        if len(e.args) > len(fi.params):
            u.err(e, "mais argumentos do que parâmetros")
        for i, a in enumerate(e.args[:len(fi.params)]):
            slots[i] = a
        for kw in e.keywords:
            idx = [i for i, p in enumerate(fi.params) if p[0] == kw.arg]
            if not idx:
                u.err(e, f"parâmetro '{kw.arg}' não existe")
            else:
                slots[idx[0]] = kw.value
        out = []
        last = max((i for i, v in enumerate(slots) if v is not None), default=-1)
        for i, ((pname, ptype), v) in enumerate(zip(fi.params, slots)):
            if v is None:
                if pname not in fi.defaults:
                    u.err(e, f"argumento '{pname}' faltando")
                    continue
                if i > last:
                    continue  # omitido no fim: o OFS aplica o default da assinatura
                # omitido com argumento depois dele: o default entra na posição certa
                if not isinstance(fi.defaults[pname], ast.Constant):
                    u.err(e, f"argumento '{pname}' omitido com default não literal: passe-o explicitamente")
                    continue
                v = fi.defaults[pname]
            code, at = self.expr_t(v, ctx)
            out.append(self.cast(code, at, ptype) if ptype else code)
        return ", ".join(out)

    def called_function(self, e, ctx):
        """FuncInfo da função/método chamado em e, se for chamada de função do projeto."""
        if not isinstance(e, ast.Call):
            return None
        f = e.func
        if isinstance(f, ast.Name) and f.id in self.funcs:
            return self.funcs[f.id]
        if isinstance(f, ast.Attribute) and not self.is_super(f.value):
            ot = self.typ(f.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                fi, _ = self.find_method(ot[1], f.attr)
                return fi
        return None

    def print_val(self, a, ctx):
        """Código de um valor para echo; bool sai como True/False, como no Python."""
        code, t = self.expr_t(a, ctx)
        if t in ("null", "void"):
            return '"None"'
        if t == "bool":
            self.u.helpers.add("bool_str")
            return f"py2_bool_str({code})"
        return code

    def check_pend_end(self, node):
        """A última impressão da função não pode deixar texto pendente (sem quebra)."""
        prints = sorted((n for n in ast.walk(node) if isinstance(n, ast.Call)
                         and isinstance(n.func, ast.Name) and n.func.id == "print"),
                        key=lambda n: (n.lineno, n.col_offset))
        if prints and any(k.arg == "end" for k in prints[-1].keywords) \
                and not (isinstance(prints[-1].keywords[0].value, ast.Constant) and prints[-1].keywords[0].value.value == "\n"):
            self.u.err(prints[-1], "print com end= sem quebra de linha no fim da função não é suportado")

    def print_str(self, e, ctx):
        """Código do texto de um print (sem quebra de linha)."""
        if not e.args:
            return '""'
        codes = [self.print_val(a, ctx) for a in e.args]
        if len(codes) == 1:
            return codes[0]
        self.u.warn(e, "print com vários argumentos: separados por espaço")
        pieces = [codes[0]]
        for c in codes[1:]:
            pieces += ['" "', c]
        return " + ".join(pieces)

    def print_expr(self, e, ctx):
        u = self.u
        kws = {k.arg: k.value for k in e.keywords}
        if kws and set(kws) == {"end"} and isinstance(kws["end"], ast.Constant) and kws["end"].value == "\n":
            kws = {}
        if kws:
            if set(kws) == {"end"} and self.cur_pend and isinstance(kws["end"], ast.Constant):
                return f"py2_pend = py2_pend + {self.print_str(e, ctx)} + {self.expr(kws['end'], ctx)};"
            u.err(e, "print com sep= ou end= (fora do caso suportado) não é suportado")
            return "echo();"
        if self.cur_pend:
            return f'echo(py2_pend + {self.print_str(e, ctx)}); py2_pend = "";'
        for a in e.args:
            at = self.typ(a, ctx)
            if isinstance(at, tuple) and at[0] in ("list", "dict"):
                u.err(a, "print de lista ou dicionário não é suportado; imprima os elementos")
        if not e.args:
            return "echo();"
        if len(e.args) == 1:
            arg = e.args[0]
            fi = self.called_function(arg, ctx)
            if fi is not None and not self.returns_value(fi.node):
                # função sem return: Python imprime None
                return f"{self.expr(arg, ctx)}; echo(\"None\");"
            return f"echo({self.print_val(arg, ctx)});"
        u.warn(e, "print com vários argumentos: separados por espaço")
        codes = [self.print_val(a, ctx) for a in e.args]
        pieces = ['""', codes[0]]
        for c in codes[1:]:
            pieces += ['" "', c]
        return "echo(" + " + ".join(pieces) + ");"

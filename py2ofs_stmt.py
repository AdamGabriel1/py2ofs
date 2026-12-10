"""py2ofs: comandos, como mixin de Translator."""

import ast
from py2ofs_base import (
    ARITH,
)


class StmtMixin:
    # ---- comandos -----------------------------------------------------
    def stmts(self, body, ctx):
        out = []
        for s in body:
            out.extend(self.stmt(s, ctx))
        return out

    def block(self, body, ctx):
        return ["    " + x for x in self.stmts(body, ctx)]

    def capture(self, fn):
        """Executa fn() isolando os comandos pré-emitidos. Retorna (resultado, pré)."""
        saved, self.pre = self.pre, []
        try:
            res = fn()
            pre = self.pre
        finally:
            self.pre = saved
        return res, pre

    def stmt(self, s, ctx):
        lines, pre = self.capture(lambda: self.stmt_inner(s, ctx))
        return pre + lines

    def store(self, tgt, value_code, vt, ctx, node):
        u = self.u
        if isinstance(tgt, ast.Subscript):
            ot = self.typ(tgt.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "dict":
                u.uses_map = True
                return [f"{self.expr(tgt.value, ctx)}.set({self.expr(tgt.slice, ctx)}, {value_code});"]
            tt = self.typ(tgt, ctx)
            return [f"{self.expr(tgt.value, ctx)}[{self.expr(tgt.slice, ctx)}] = {self.cast(value_code, vt, tt)};"]
        if isinstance(tgt, ast.Name):
            tt = ctx["env"].get(tgt.id)
            return [f"{self.ident(tgt.id)} = {self.cast(value_code, vt, tt)};"]
        if isinstance(tgt, ast.Attribute):
            tt = self.typ(tgt, ctx)
            return [f"{self.expr(tgt.value, ctx)}.{self.ident(tgt.attr)} = {self.cast(value_code, vt, tt)};"]
        u.err(node, f"alvo de atribuição não suportado: {type(tgt).__name__}")
        return []

    def stmt_inner(self, s, ctx):
        u = self.u
        if isinstance(s, ast.Expr):
            v = s.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                return []
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "print":
                return [self.print_expr(v, ctx)]
            if isinstance(v, (ast.Name, ast.Attribute, ast.Constant, ast.Subscript)):
                return []  # expressão sem efeito (o Python só avalia)
            if isinstance(v, ast.IfExp):
                # x.f() if c else None: cada ramo é um comando, sem temporário
                branch = ast.If(test=v.test, body=[ast.copy_location(ast.Expr(value=v.body), v)],
                                orelse=[ast.copy_location(ast.Expr(value=v.orelse), v)])
                return self.if_stmt(ast.copy_location(branch, v), ctx)
            code, _ = self.expr_t(v, ctx)
            return [] if code in ("?", "null") else [code + ";"]
        if isinstance(s, ast.Assign):
            if len(s.targets) != 1:
                u.err(s, "atribuição encadeada (a = b = c) não é suportada")
                return []
            tgt = s.targets[0]
            if isinstance(tgt, (ast.Tuple, ast.List)):
                return self.tuple_assign(tgt, s.value, ctx, s)
            code, vt = self.expr_t_hint(s.value, ctx, tgt)
            return self.store(tgt, code, vt, ctx, s)
        if isinstance(s, ast.AnnAssign):
            if s.value is None:
                return []
            code, vt = self.expr_t_hint(s.value, ctx, s.target)
            return self.store(s.target, code, vt, ctx, s)
        if isinstance(s, ast.AugAssign):
            if type(s.op) not in ARITH and not isinstance(s.op, (ast.Div, ast.FloorDiv, ast.Pow)):
                u.err(s, "operador de atribuição aumentada não suportado")
                return []
            if isinstance(s.target, ast.Subscript):
                self.once(s.target.value, ctx)
                self.once(s.target.slice, ctx)
            elif isinstance(s.target, ast.Attribute):
                self.once(s.target.value, ctx)
            full = ast.BinOp(left=s.target, op=s.op, right=s.value)
            ast.copy_location(full, s)
            code, vt = self.expr_t(full, ctx)
            return self.store(s.target, code, vt, ctx, s)
        if isinstance(s, ast.Return):
            if s.value is None:
                return ["return;"]
            fi = ctx["fn"]
            want = fi.ret if fi is not None and fi.ret not in ("void", "null") else None
            return [f"return {self.expr(s.value, ctx, want=want)};"]
        if isinstance(s, ast.If):
            return self.if_stmt(s, ctx)
        if isinstance(s, ast.While):
            cond, pre = self.capture(lambda: self.expr(s.test, ctx))
            if pre:
                u.err(s, "condição de while com ternário ou dicionário literal não é suportada")
            if s.orelse:
                u.err(s, "while com else não é suportado")
            return [f"while ({cond}) {{"] + self.block(s.body, ctx) + ["}"]
        if isinstance(s, ast.For):
            return self.for_stmt(s, ctx)
        if isinstance(s, ast.Break):
            return ["break;"]
        if isinstance(s, ast.Continue):
            return ["continue;"]
        if isinstance(s, ast.Pass):
            return []
        if isinstance(s, ast.Raise):
            if s.exc is None:
                u.err(s, "raise sem argumento não é suportado")
                return []
            exc = s.exc
            if isinstance(exc, ast.Call) and exc.args:
                msg = exc.args[0]
            else:
                msg = ast.Constant(value=ast.unparse(exc.func if isinstance(exc, ast.Call) else exc))
            u.warn(s, "exceção vira quake com texto: a classe se perde")
            return [f"quake {self.expr(msg, ctx)};"]
        if isinstance(s, ast.Try):
            return self.try_stmt(s, ctx)
        if isinstance(s, ast.Assert):
            cond = self.expr(s.test, ctx)
            msg = self.expr(s.msg, ctx) if s.msg else '"assert falhou"'
            return [f"if (!({cond})) {{", f"    quake {msg};", "}"]
        if isinstance(s, (ast.Import, ast.ImportFrom)):
            return []
        if isinstance(s, ast.Match):
            return self.match_stmt(s, ctx)
        if isinstance(s, ast.Global):
            u.err(s, "global não é suportado")
            return []
        if isinstance(s, ast.Delete):
            out = []
            for tgt in s.targets:
                if isinstance(tgt, ast.Subscript) and isinstance(self.typ(tgt.value, ctx), tuple) \
                        and self.typ(tgt.value, ctx)[0] == "dict":
                    u.uses_map = True
                    out.append(f"{self.expr(tgt.value, ctx)}.remove({self.expr(tgt.slice, ctx)});")
                else:
                    u.err(s, "del só para item de dicionário")
            return out
        if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
            u.err(s, "definição aninhada não é suportada")
            return []
        u.err(s, f"comando não suportado: {type(s).__name__}")
        return []

    def if_stmt(self, s, ctx):
        cond = self.expr(s.test, ctx)
        return self.if_chain(cond, s, ctx)

    def if_chain(self, cond, s, ctx):
        out = [f"if ({cond}) {{"] + self.block(s.body, ctx)
        orelse = s.orelse
        while orelse:
            if len(orelse) == 1 and isinstance(orelse[0], ast.If):
                nxt = orelse[0]
                cond2, pre2 = self.capture(lambda: self.expr(nxt.test, ctx))
                if pre2:
                    # o elif precisa de comandos antes da condição: vira else aninhado,
                    # e esses comandos só rodam se os ramos anteriores não forem tomados
                    rest = pre2 + self.if_chain(cond2, nxt, ctx)
                    out += ["} else {"] + ["    " + x for x in rest] + ["}"]
                    return out
                out += [f"}} else if ({cond2}) {{"] + self.block(nxt.body, ctx)
                orelse = nxt.orelse
            else:
                out += ["} else {"] + self.block(orelse, ctx)
                break
        out.append("}")
        return out

    def tuple_assign(self, tgt, value, ctx, s):
        u = self.u
        if not isinstance(value, ast.Tuple) or len(value.elts) != len(tgt.elts):
            u.err(s, "desempacotamento só com tupla literal de mesmo tamanho")
            return []
        out, temps = [], []
        for v in value.elts:
            code, vt = self.expr_t(v, ctx)
            tmp = self.temp()
            temps.append((tmp, code, vt))
            out.append(f"forge {tmp}: {self.tn(vt, s)} = {code};")
        for x, (tmp, _, vt) in zip(tgt.elts, temps):
            out += self.store(x, tmp, vt, ctx, s)
        return out

    def for_stmt(self, s, ctx):
        u = self.u
        if s.orelse:
            u.err(s, "for com else não é suportado")
        if not isinstance(s.target, ast.Name):
            u.err(s, "alvo do for deve ser um nome")
            return []
        if any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id == s.target.id
               for b in s.body for n in ast.walk(b)):
            u.err(s, f"alvo do for '{s.target.id}' é reatribuído no corpo; o OFS não replica essa semântica")
            return []
        var = self.ident(s.target.id)
        it = s.iter
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range":
            a = it.args
            step = None
            if len(a) == 1:
                start, stop = "0", self.expr(a[0], ctx)
            elif len(a) in (2, 3):
                start, stop = self.expr(a[0], ctx), self.expr(a[1], ctx)
                if len(a) == 3:
                    st = a[2]
                    if isinstance(st, ast.Constant) and isinstance(st.value, int) and st.value > 0:
                        step = str(st.value)
                    else:
                        u.err(s, "range só com passo inteiro positivo constante")
                        return []
            else:
                u.err(s, "range com argumentos inválidos")
                return []
            if not isinstance(a[0] if len(a) == 1 else a[1], ast.Constant):
                # o limite é avaliado uma vez, como no Python, antes do laço
                tmp = self.temp()
                self.pre.append(f"forge {tmp}: stone = {stop};")
                stop = tmp
            inc = f"{var}++" if step is None else f"{var} = {var} + {step}"
            return [f"cycle (forge {var} = {start}; {var} < {stop}; {inc}) {{"] + self.block(s.body, ctx) + ["}"]
        code, pre = self.capture(lambda: self.expr(it, ctx))
        if pre:
            u.err(s, "iterável com ternário ou dicionário literal não é suportado")
        return [f"cycle ({var} in {code}) {{"] + self.block(s.body, ctx) + ["}"]

    def try_stmt(self, s, ctx):
        u = self.u
        if s.orelse or s.finalbody or len(s.handlers) != 1:
            u.err(s, "try só com um único except (sem else/finally)")
            return []
        h = s.handlers[0]
        if h.type is not None and not (isinstance(h.type, ast.Name) and h.type.id in ("Exception", "BaseException", "ValueError", "ZeroDivisionError")):
            u.err(h, "except com tipo específico não existe em OFS (só texto)")
            return []
        u.warn(s, "try/except vira seismic/catch: só o texto do erro é preservado")
        name = self.ident(h.name) if h.name else "erro_py"
        return ["seismic {"] + self.block(s.body, ctx) + [f"}} catch ({name}: obsidian) {{"] + self.block(h.body, ctx) + ["}"]

    def match_stmt(self, s, ctx):
        u = self.u
        subj, st = self.expr_t(s.subject, ctx)
        tmp = self.temp()
        out = [f"forge {tmp}: {self.tn(st, s)} = {subj};", f"assay ({tmp}) {{"]
        default = None
        for case in s.cases:
            if case.guard is not None:
                u.err(s, "guarda 'if' em case não é suportada")
                continue
            p = case.pattern
            alts = p.patterns if isinstance(p, ast.MatchOr) else [p]
            if any(isinstance(x, ast.MatchAs) and x.pattern is None and x.name is None for x in alts):
                default = case.body
                continue
            values = []
            for alt in alts:
                if isinstance(alt, ast.MatchValue):
                    values.append(self.expr(alt.value, ctx))
                else:
                    u.err(s, "padrão de match não suportado (só valores literais e _)")
            # cada alternativa vira um braço (o assay não tem '|')
            for v in values:
                out.append(f"    {v} => {{")
                out += ["        " + x for x in self.stmts(case.body, ctx)]
                out.append("    }")
        if default is not None:
            out.append("    _ => {")
            out += ["        " + x for x in self.stmts(default, ctx)]
            out.append("    }")
        out.append("}")
        return out

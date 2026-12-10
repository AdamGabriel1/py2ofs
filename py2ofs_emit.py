"""py2ofs: emissão de classes, funções e main, como mixin de Translator."""

import ast
from py2ofs_base import (
    has_end_print,
)


class EmitMixin:
    # ---- classes -------------------------------------------------------
    def method_entries(self, ci):
        """(saída, dono, FuncInfo): métodos achatados de ci e ancestrais.
        Contrato de nomes: a versão de Base é `ident(nome)__Base` (super_call em py2ofs_expr.py)."""
        entries = []
        for c in self.mro(ci.name):
            for mname, fi in c.methods.items():
                if fi.abstract and c.is_habit:
                    if c is not ci and not self.trivial_body(fi.node):
                        entries.append((mname, c, fi, f"{self.ident(mname)}__{c.name}"))
                    continue
                plain = "_init" if mname == "__init__" else mname
                first = not any(e[0] == plain and e[3] == plain for e in entries)
                if first:
                    entries.append((plain, c, fi, plain))
                if c is not ci:
                    entries.append((plain, c, fi, f"{self.ident(plain)}__{c.name}"))
        return entries

    def trivial_body(self, node):
        return all(isinstance(x, ast.Pass) or (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant))
                   for x in node.body)

    def emit_class(self, ci):
        u = self.u
        if ci.is_habit:
            out = [f"habit {ci.name} {{"]
            for name, fi in ci.methods.items():
                if name != "__init__":
                    out.append("    " + self.sig(fi, name) + ";")
            return out + ["}", ""]
        fields = self.all_fields(ci.name)
        out = [f"monolith {ci.name} {{"]
        out += [f"    {self.ident(n)}: {self.tn(t, ci.node)}" for n, t in fields.items()]
        out += ["}", ""]
        habit = self.habit_of(ci.name)
        habit_names = {n for n in habit.methods if n != "__init__"} if habit else set()
        init_fi, init_owner = self.find_method(ci.name, "__init__")
        new_params = self.params_decl(init_fi) if init_fi else ""
        body = [f"forge obj: {ci.name};"]
        for n, t in fields.items():
            if isinstance(t, tuple) and t[0] == "list":
                body.append(f"obj.{self.ident(n)} = [];")
            elif isinstance(t, tuple) and t[0] == "dict":
                u.uses_map = True
                body.append(f"obj.{self.ident(n)} = map.new<{self.tn(t[1], ci.node)}, {self.tn(t[2], ci.node)}>();")
        if init_fi:
            args = ", ".join(p[0] for p in init_fi.params)
            body.append(f"obj._init({args});")
        body.append("return obj;")
        out.append(f"impl {ci.name} {{")
        out.append(f"    vein new({new_params}) -> {ci.name} {{")
        out += ["        " + x for x in body]
        out += ["    }", ""]
        habit_part = []
        for _, owner, fi, outname in self.method_entries(ci):
            code = self.emit_method(outname, fi, ci, owner)
            if habit and outname in habit_names:
                habit_part += code
            else:
                out += code
        out.append("}")
        out.append("")
        if habit and habit_part:
            out += [f"impl {habit.name} for {ci.name} {{"] + habit_part + ["}", ""]
        elif habit_names:
            u.err(ci.node, f"classe {ci.name} não implementa o habit {habit.name}")
        return out

    def params_decl(self, fi):
        out = []
        for name, t in fi.params:
            d = ""
            if name in fi.defaults:
                d = " = " + self.expr(fi.defaults[name], {"cls": None, "env": {}, "fn": None, "owner": None})
            out.append(f"{self.ident(name)}: {self.tn(t, fi.node)}{d}")
        return ", ".join(out)

    def sig(self, fi, outname):
        params = ["self"] + ([self.params_decl(fi)] if fi.params else [])
        ret = ""
        if fi.ret not in (None, "void", "null"):
            ret = f" -> {self.tn(fi.ret, fi.node)}"
        return f"vein {self.ident(outname)}({', '.join(params)}){ret}"

    def emit_method(self, outname, fi, ci, owner):
        ctx = {"cls": ci, "env": fi.env, "fn": fi, "owner": owner}
        sig = self.sig(fi, outname)
        body = self.declare_locals(fi, ctx) + self.body_lines(fi, ctx)
        return [f"    {sig} {{"] + ["        " + x for x in body] + ["    }", ""]

    def body_lines(self, fi, ctx):
        out = []
        self.cur_pend = has_end_print(fi.node)
        if self.cur_pend:
            self.check_pend_end(fi.node)
            out.append('forge py2_pend: obsidian = "";')
        for st in fi.node.body:
            if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str):
                continue
            out += self.stmt(st, ctx)
        self.cur_pend = False
        return out

    def returns_value(self, node):
        return any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(node))

    def declare_locals(self, fi, ctx):
        u = self.u
        pnames = {p[0] for p in fi.params} | {"self"}
        loop_vars = {n.target.id for n in ast.walk(fi.node) if isinstance(n, ast.For) and isinstance(n.target, ast.Name)}
        names = {}
        for n in ast.walk(fi.node):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in pnames and n.id not in loop_vars:
                names.setdefault(n.id, n)
        lines = []
        for name, nd in names.items():
            t = fi.env.get(name)
            if t is None:
                u.err(nd, f"tipo de '{name}' não identificado; anote ou inicialize com valor de tipo claro")
                continue
            if t in ("null", "void"):
                u.err(nd, f"variável '{name}' só recebe None: sem tipo em OFS")
                continue
            lines.append(f"forge {self.ident(name)}: {self.tn(t, nd)};")
        return lines

    def emit_function(self, fi):
        ctx = {"cls": None, "env": fi.env, "fn": fi, "owner": None}
        sig = self.sig_fn(fi)
        body = self.declare_locals(fi, ctx) + self.body_lines(fi, ctx)
        return [f"{sig} {{"] + ["    " + x for x in body] + ["}", ""]

    def sig_fn(self, fi):
        ret = ""
        if fi.ret not in (None, "void", "null"):
            ret = f" -> {self.tn(fi.ret, fi.node)}"
        decl = self.params_decl(fi)
        return f"vein {self.ident(fi.name)}({decl}){ret}"

    def main_code(self):
        u = self.u
        ctx = {"cls": None, "env": self.gtypes, "fn": None, "owner": None}
        decls = []
        for name, node in u.globals_assigned.items():
            t = self.gtypes.get(name)
            if t is None:
                u.err(node, f"tipo de '{name}' não identificado")
                continue
            decls.append(f"forge {self.ident(name)}: {self.tn(t, node)};")
        body = []
        self.cur_pend = has_end_print(u.main_tree)
        if self.cur_pend:
            self.check_pend_end(u.main_tree)
            decls.append('forge py2_pend: obsidian = "";')
        for node in u.main_tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.Import, ast.ImportFrom)):
                continue
            body += self.stmt(node, ctx)
        self.cur_pend = False
        if not decls and not body:
            return []
        return ["core main() {"] + ["    " + x for x in decls + body] + ["}", ""]

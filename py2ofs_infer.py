"""py2ofs: inferência de tipos, como mixin de Translator."""

import ast
from py2ofs_base import (
    ClassInfo,
    Err,
    FuncInfo,
    ann_type,
    lit_type,
    parse_type_text,
    unify,
)
from py2ofs_expr import fmt_tipo


class InferMixin:
    def common_ancestor(self, a, b):
        """Ancestral comum; entre candidatos, prefere habit (despacho dinâmico)."""
        if a not in self.classes or b not in self.classes:
            return None
        names_a = [c.name for c in self.mro(a)]
        common = [c.name for c in self.mro(b) if c.name in names_a]
        if not common:
            return None
        for n in common:
            if self.classes[n].is_habit:
                return n
        return common[0]

    def overridden_by_subclass(self, cname, mname):
        """True se alguma subclasse de cname define mname (despacho dinâmico necessário)."""
        for c in self.classes.values():
            if c.name != cname and cname in [x.name for x in self.mro(c.name)] and mname in c.methods:
                return True
        return False

    # ---- coleta -----------------------------------------------------
    def collect(self):
        u = self.u
        for mod, tree in u.modules:
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    if node.name in self.classes:
                        u.warn(node, f"classe '{node.name}' redefinida: vale a última (como no Python)")
                    self.classes[node.name] = ClassInfo(node, mod)
                elif isinstance(node, ast.FunctionDef):
                    if node.name in self.funcs:
                        u.warn(node, f"função '{node.name}' redefinida: vale a última (como no Python)")
                    self.funcs[node.name] = FuncInfo(node, None, mod)
        for ci in self.classes.values():
            real = []
            for b in ci.node.bases:
                if isinstance(b, ast.Name) and b.id == "ABC":
                    ci.abc = True
                elif isinstance(b, ast.Name) and b.id in self.classes:
                    real.append(b.id)
                else:
                    u.err(ci.node, f"base '{ast.unparse(b)}' não suportada (só classes do projeto e ABC)")
            if ci.node.keywords:
                u.err(ci.node, "metaclass= não é suportado")
            if len(real) > 1:
                u.err(ci.node, "herança múltipla não existe em OFS")
            elif real:
                ci.base = real[0]
        for ci in self.classes.values():
            chain, c = [ci.name], ci
            while c.base and c.base not in chain:
                chain.append(c.base)
                c = self.classes[c.base]
            if c.base == ci.name:  # ci está no ciclo: corta o vínculo para não travar mro
                u.err(ci.node, f"herança cíclica: {' -> '.join(chain + [ci.name])}")
                ci.base = None
            for item in ci.node.body:
                if isinstance(item, ast.FunctionDef):
                    if item.name in ci.methods:
                        u.err(item, f"método '{item.name}' repetido: OFS não tem sobrecarga")
                    ci.methods[item.name] = FuncInfo(item, ci.name, ci.module)
                elif isinstance(item, (ast.Pass, ast.Expr)):
                    continue
                elif isinstance(item, (ast.Assign, ast.AnnAssign)):
                    u.err(item, "atributo de classe não existe em OFS (use self.x em __init__)")
                else:
                    u.err(item, f"item de classe não suportado: {type(item).__name__}")
        for ci in self.classes.values():
            ci.is_habit = ci.abc and any(m.abstract for m in ci.methods.values())
        for ci in self.classes.values():
            if ci.base and ci.is_habit and self.classes[ci.base].is_habit:
                u.err(ci.node, "habit herdando de habit não é suportado")
            if ci.is_habit and ci.own_fields:
                pass
        for node in u.main_tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                continue
            for n in ast.walk(node):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    u.globals_assigned.setdefault(n.targets[0].id, n)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                    u.globals_assigned.setdefault(n.target.id, n)
        self.seed_types()
        self.setup_signatures()

    def seed_types(self):
        """Tipos do arquivo opcional: campos (Classe.campo) e variáveis locais (func.var ou Classe.metodo.var)."""
        for key, text in self.tipos.items():
            parts = key.split(".")
            try:
                t = parse_type_text(text)
            except Err as e:
                self.u.errors.append(str(e))
                continue
            self.tipos_parsed[key] = t
        for fi in list(self.funcs.values()) + [m for c in self.classes.values() for m in c.methods.values()]:
            prefix = f"{fi.owner}.{fi.name}" if fi.owner else fi.name
            fi.seeded = {k[len(prefix) + 1:]: self.tipos_parsed[k] for k in self.tipos_parsed
                         if k.startswith(prefix + ".") and k.count(".") == prefix.count(".") + 1}

    def setup_signatures(self):
        u = self.u
        all_fi = list(self.funcs.values())
        for ci in self.classes.values():
            all_fi += list(ci.methods.values())
        for fi in all_fi:
            node = fi.node
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
                u.err(node, f"'{fi.name}': *args, **kwargs e parâmetros só-posicionais não são suportados")
            pnodes = a.args
            if fi.owner is not None:
                if not pnodes or pnodes[0].arg != "self":
                    u.err(node, f"método '{fi.name}' precisa de self como primeiro parâmetro")
                pnodes = pnodes[1:]
            defaults = [None] * (len(pnodes) - len(a.defaults)) + list(a.defaults)
            for pn, d in zip(pnodes, defaults):
                try:
                    t = ann_type(pn.annotation) if pn.annotation else None
                except Err as e:
                    u.err(pn, str(e))
                    t = None
                if d is not None:
                    fi.defaults[pn.arg] = d
                    if not isinstance(d, ast.Constant):
                        u.err(d, "valor padrão de parâmetro deve ser literal")
                    elif t is None:
                        t = lit_type(d.value)
                fi.params.append([pn.arg, t])
            if node.returns is not None:
                try:
                    fi.ret = ann_type(node.returns)
                except Err as e:
                    u.err(node, str(e))
            for d in node.decorator_list:
                if ast.unparse(d) != "abstractmethod":
                    u.err(node, f"decorator @{ast.unparse(d)} não é suportado")
            if fi.owner is not None and fi.name.startswith("__") and fi.name.endswith("__") and fi.name != "__init__":
                u.err(node, f"método mágico {fi.name} não é suportado em OFS")

    # ---- hierarquia ---------------------------------------------------
    def mro(self, cname):
        out, c = [], self.classes[cname]
        while c is not None and c not in out:  # guarda contra ciclo (erro já dado na coleta)
            out.append(c)
            c = self.classes[c.base] if c.base else None
        return out

    def find_method(self, cname, name):
        for c in self.mro(cname):
            if name in c.methods:
                return c.methods[name], c
        return None, None

    def find_field(self, cname, name):
        for c in self.mro(cname):
            if name in c.own_fields:
                return c.own_fields[name]
        return None

    def all_fields(self, cname):
        out = {}
        for c in reversed(self.mro(cname)):
            out.update(c.own_fields)
        return out

    def habit_of(self, cname):
        for c in self.mro(cname):
            if c.is_habit:
                return c
        return None

    # ---- tipos de expressão -------------------------------------------
    def typ(self, e, ctx):
        env = ctx["env"]
        if isinstance(e, ast.Constant):
            return lit_type(e.value)
        if isinstance(e, ast.Name):
            if e.id == "self" and ctx["cls"] is not None:
                return ("cls", ctx["cls"].name)
            if e.id == "pi" and self.imports_pi():
                return "crystal"
            return env.get(e.id)
        if isinstance(e, ast.Attribute):
            if isinstance(e.value, ast.Name) and e.value.id == "math":
                return "crystal"
            ot = self.typ(e.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                return self.find_field(ot[1], e.attr)
            return None
        if isinstance(e, ast.Subscript):
            ot = self.typ(e.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "list":
                return ot if isinstance(e.slice, ast.Slice) else ot[1]
            if isinstance(ot, tuple) and ot[0] == "dict":
                return ot[2]
            if ot == "obsidian":
                return "obsidian"
            return None
        if isinstance(e, ast.Call):
            return self.call_type(e, ctx)
        if isinstance(e, ast.BinOp):
            lt, rt = self.typ(e.left, ctx), self.typ(e.right, ctx)
            lt, rt = ("stone" if t == "bool" else t for t in (lt, rt))  # True + 1 é int
            if isinstance(e.op, ast.Add) and "obsidian" in (lt, rt):
                return "obsidian"
            if isinstance(e.op, ast.Mod) and lt == "obsidian":
                return "obsidian"
            if isinstance(e.op, ast.Mult) and {lt, rt} == {"obsidian", "stone"}:
                return "obsidian"
            if isinstance(e.op, ast.Div):
                return "crystal"
            if isinstance(e.op, ast.Pow):
                if "crystal" in (lt, rt) or isinstance(e.right, ast.UnaryOp) and isinstance(e.right.op, ast.USub):
                    return "crystal"  # int elevado a expoente negativo é float
                return "stone" if lt == rt == "stone" else None
            if "crystal" in (lt, rt) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult, ast.Mod)):
                return "crystal"
            if lt is None or rt is None:
                return None
            if "crystal" in (lt, rt):
                return "crystal"
            return lt
        if isinstance(e, ast.Compare):
            return "bool"
        if isinstance(e, ast.BoolOp):
            # espelha boolop() em py2ofs_expr.py: and/or devolve um operando, não sempre bool
            tipos = [self.typ(v, ctx) for v in e.values]
            known = [t for t in tipos if t is not None]
            if not known:
                return None
            if "bool" in known and any(t != "bool" for t in known):
                return "bool"  # bool misturado com número/texto: resultado vira verdade
            if None in tipos:
                return None  # operando ainda desconhecido: deixa a inferência convergir
            rt = known[0]
            for t in known[1:]:
                rt, conflict = unify(rt, t)
                if conflict:
                    return rt  # o erro é emitido em py2ofs_expr.boolop, uma vez só; tipo None geraria "não identificado" em cascata
            return rt
        if isinstance(e, ast.UnaryOp):
            return "bool" if isinstance(e.op, ast.Not) else self.typ(e.operand, ctx)
        if isinstance(e, ast.IfExp):
            bt, ot = self.typ(e.body, ctx), self.typ(e.orelse, ctx)
            t, conflict = unify(bt, ot)
            if conflict:
                self.erro_unico(e, f"expressão condicional com tipos incompatíveis: {fmt_tipo(bt)} e {fmt_tipo(ot)}")
            return t
        if isinstance(e, ast.JoinedStr):
            return "obsidian"
        if isinstance(e, ast.List):
            t = None
            for x in e.elts:
                xt = self.typ(x, ctx)
                t, conflict = unify(t, xt)
                if conflict:
                    self.erro_unico(e, f"lista com elementos de tipos incompatíveis: {fmt_tipo(t)} e {fmt_tipo(xt)}")
            return ("list", t)
        if isinstance(e, ast.Dict):
            k = v = None
            for kk, vv in zip(e.keys, e.values):
                if kk is not None:
                    kt = self.typ(kk, ctx)
                    k, conflict = unify(k, kt)
                    if conflict:
                        self.erro_unico(e, f"chave de dicionário com tipos incompatíveis: {fmt_tipo(k)} e {fmt_tipo(kt)}")
                vt = self.typ(vv, ctx)
                v, conflict = unify(v, vt)
                if conflict:
                    self.erro_unico(e, f"valor de dicionário com tipos incompatíveis: {fmt_tipo(v)} e {fmt_tipo(vt)}")
            return ("dict", k, v)
        return None

    def imports_pi(self):
        return any(isinstance(n, ast.ImportFrom) and n.module == "math" and any(a.name == "pi" for a in n.names)
                   for n in self.u.main_tree.body)

    def call_type(self, e, ctx):
        f = e.func
        if isinstance(f, ast.Name):
            n = f.id
            if n in self.classes:
                return ("cls", n)
            if n in self.funcs:
                return self.funcs[n].ret
            simple = {"input": "obsidian", "str": "obsidian", "int": "stone", "len": "stone",
                      "float": "crystal", "bool": "bool"}
            if n in simple:
                return simple[n]
            if n == "list" and len(e.args) == 1:
                a0 = e.args[0]
                if isinstance(a0, ast.Call) and isinstance(a0.func, ast.Name) and a0.func.id == "range":
                    return ("list", "stone")
                at = self.typ(a0, ctx)
                return at if isinstance(at, tuple) and at[0] == "list" else None
            if n in ("min", "max", "abs") and e.args:
                if len(e.args) == 1:
                    at = self.typ(e.args[0], ctx)
                    if isinstance(at, tuple) and at[0] == "list":
                        return at[1]
                t = None
                for a in e.args:
                    t = unify(t, self.typ(a, ctx))[0]
                return t
            return None
        if isinstance(f, ast.Attribute):
            if self.is_super(f.value):
                cls = ctx["owner"]
                if cls is not None and cls.base:
                    fi, _ = self.find_method(cls.base, f.attr)
                    return fi.ret if fi else None
                return None
            ot = self.typ(f.value, ctx)
            if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                fi, _ = self.find_method(ot[1], f.attr)
                return fi.ret if fi else None
            if isinstance(ot, tuple) and ot[0] == "list" and f.attr == "pop":
                return ot[1]
            if isinstance(ot, tuple) and ot[0] == "dict" and f.attr == "get":
                return ot[2]
            if ot == "obsidian" and f.attr in ("upper", "lower", "strip", "replace"):
                return "obsidian"
        return None

    # ---- inferência ---------------------------------------------------
    def infer(self):
        fns = [(fi, None) for fi in self.funcs.values()]
        for ci in self.classes.values():
            fns += [(fi, ci) for fi in ci.methods.values()]
        for fi, _ in fns:
            if not hasattr(fi, "env"):
                fi.env = {}
            for pn, pt in fi.params:
                if pt is not None:
                    fi.env.setdefault(pn, pt)
        for _ in range(15):
            before = self.snapshot(fns)
            for fi, ci in fns:
                for pn, pt in fi.params:
                    if pt is not None:
                        fi.env[pn] = unify(fi.env.get(pn), pt)[0]
                self.infer_body(fi.node.body, {"cls": ci, "env": fi.env, "fn": fi, "owner": ci}, fi)
            self.infer_body(self.u.main_tree.body, {"cls": None, "env": self.gtypes, "fn": None, "owner": None}, None)
            for ci in self.classes.values():
                self.infer_habit(ci)
            if self.snapshot(fns) == before:
                break
        else:
            self.u.err(self.u.main_tree, "inferência de tipos não convergiu em 15 passos; anote os tipos ou simplifique o código")

    def erro_unico(self, node, msg):
        """u.err sem repetir: a inferência revisita o mesmo nó em cada passo."""
        full = f"linha {getattr(node, 'lineno', '?')}: {msg}"
        if full not in self.u.errors:
            self.u.err(node, msg)

    def snapshot(self, fns):
        snap = [repr(sorted(fi.env.items())) + repr(fi.params) + repr(fi.ret) for fi, _ in fns]
        snap.append(repr(sorted(self.gtypes.items())))
        snap.append(repr([sorted(ci.own_fields.items()) for ci in self.classes.values()]))
        return snap

    def set_name(self, ctx, name, t, node):
        if t is None:
            return
        nt, conflict = unify(ctx["env"].get(name), t)
        if conflict:
            self.u.err(node, f"'{name}' recebe tipos incompatíveis: {fmt_tipo(ctx['env'].get(name))} e {fmt_tipo(t)}")
        ctx["env"][name] = nt

    def set_field(self, ci, name, t, node):
        if t is None:
            return
        owner = next((c for c in self.mro(ci.name) if name in c.own_fields), ci)
        cur = owner.own_fields.get(name)
        nt, conflict = unify(cur, t)
        if conflict:
            self.u.err(node, f"campo '{name}' recebe tipos incompatíveis: {fmt_tipo(cur)} e {fmt_tipo(t)}")
        if nt is not None:
            owner.own_fields[name] = nt

    def assign_target(self, tgt, t, ctx, node):
        if isinstance(tgt, ast.Name):
            self.set_name(ctx, tgt.id, t, node)
        elif isinstance(tgt, ast.Attribute):
            if isinstance(tgt.value, ast.Name) and tgt.value.id == "self" and ctx["cls"] is not None:
                self.set_field(ctx["cls"], tgt.attr, t, node)
            else:
                ot = self.typ(tgt.value, ctx)
                if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                    self.set_field(self.classes[ot[1]], tgt.attr, t, node)
        elif isinstance(tgt, ast.Subscript):
            ot = self.typ(tgt.value, ctx)
            kt = self.typ(tgt.slice, ctx)
            if isinstance(ot, tuple) and ot[0] == "dict":
                self.assign_target(tgt.value, ("dict", kt, t), ctx, node)
            elif isinstance(ot, tuple) and ot[0] == "list" and t is not None:
                self.assign_target(tgt.value, ("list", t), ctx, node)
            elif ot is None and kt is not None and t is not None:
                self.assign_target(tgt.value, ("dict", kt, t), ctx, node)
        elif isinstance(tgt, (ast.Tuple, ast.List)):
            for x in tgt.elts:
                self.assign_target(x, None, ctx, node)

    def infer_body(self, body, ctx, fi):
        for root in body:
            if isinstance(root, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            for node in ast.walk(root):
                if isinstance(node, ast.Assign):
                    if len(node.targets) == 1 and isinstance(node.targets[0], (ast.Tuple, ast.List)) \
                            and isinstance(node.value, ast.Tuple):
                        for tg, v in zip(node.targets[0].elts, node.value.elts):
                            self.assign_target(tg, self.typ(v, ctx), ctx, node)
                    else:
                        t = self.typ(node.value, ctx)
                        for tg in node.targets:
                            self.assign_target(tg, t, ctx, node)
                    if isinstance(node.value, ast.List) and not node.value.elts:
                        pass
                elif isinstance(node, ast.AnnAssign):
                    if node.value is not None and self.typ(node.value, ctx) is not None:
                        self.assign_target(node.target, self.typ(node.value, ctx), ctx, node)
                    if isinstance(node.target, ast.Name):
                        self.set_name(ctx, node.target.id, ann_type(node.annotation), node)
                elif isinstance(node, ast.AugAssign):
                    t = self.typ(node.value, ctx)
                    tt = self.typ(node.target, ctx)
                    if tt is None:
                        self.assign_target(node.target, t, ctx, node)
                    elif t is not None:
                        nt, conflict = unify(tt, t)
                        if conflict or nt != tt:
                            self.erro_unico(node, f"'{ast.unparse(node.target)}' é {fmt_tipo(tt)}, mas '{ast.unparse(node)}' tem tipos incompatíveis: valor é {fmt_tipo(t)}")
                elif isinstance(node, ast.For):
                    it = self.typ(node.iter, ctx)
                    elem = None
                    if isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range":
                        elem = "stone"
                    elif isinstance(it, tuple) and it[0] == "list":
                        elem = it[1]
                    elif it == "obsidian":
                        elem = "obsidian"
                    if isinstance(node.target, ast.Name):
                        self.set_name(ctx, node.target.id, elem, node)
                elif isinstance(node, ast.Call):
                    self.infer_call(node, ctx)
                elif isinstance(node, ast.Return) and node.value is not None and fi is not None:
                    rt = self.typ(node.value, ctx)
                    fi.ret, conflict = unify(fi.ret, rt)
                    if conflict:
                        self.erro_unico(node, f"retorno de '{fi.name}' recebe tipos incompatíveis: {fmt_tipo(fi.ret)} e {fmt_tipo(rt)}")

    def infer_call(self, node, ctx):
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "append" and len(node.args) == 1:
            ot = self.typ(f.value, ctx)
            et = self.typ(node.args[0], ctx)
            if et is not None and (ot is None or isinstance(ot, tuple) and ot[0] == "list"):
                self.assign_target(f.value, ("list", et), ctx, node)
        target = None
        if isinstance(f, ast.Name):
            if f.id in self.classes:
                target, _ = self.find_method(f.id, "__init__")
            elif f.id in self.funcs:
                target = self.funcs[f.id]
        elif isinstance(f, ast.Attribute):
            if self.is_super(f.value):
                if ctx["owner"] is not None and ctx["owner"].base:
                    target, _ = self.find_method(ctx["owner"].base, f.attr)
            else:
                ot = self.typ(f.value, ctx)
                if isinstance(ot, tuple) and ot[0] == "cls" and ot[1] in self.classes:
                    target, _ = self.find_method(ot[1], f.attr)
        if target is None:
            return
        for i, a in enumerate(node.args):
            if i < len(target.params):
                at = self.typ(a, ctx)
                if at is not None:
                    self.unifica_param(node, target, target.params[i], at)
        for kw in node.keywords:
            for p in target.params:
                if p[0] == kw.arg:
                    kt = self.typ(kw.value, ctx)
                    if kt is not None:
                        self.unifica_param(node, target, p, kt)

    def unifica_param(self, node, target, p, t):
        nt, conflict = unify(p[1], t)
        if conflict:
            self.erro_unico(node, f"argumento '{p[0]}' de '{target.name}' recebe tipos incompatíveis: {fmt_tipo(p[1])} e {fmt_tipo(t)}")
        else:
            p[1] = nt

    def infer_habit(self, ci):
        """Parâmetros do método concreto e do habit abstrato se igualam."""
        habit = self.habit_of(ci.name) if ci.base else None
        if habit is None or habit is ci:
            return
        for name, afi in habit.methods.items():
            if not afi.abstract or name not in ci.methods:
                continue
            cfi = ci.methods[name]
            for i in range(min(len(cfi.params), len(afi.params))):
                nt, conflict = unify(cfi.params[i][1], afi.params[i][1])
                if conflict:
                    self.erro_unico(cfi.node, f"método '{ci.name}.{name}' não casa com o habit '{habit.name}': parâmetro '{cfi.params[i][0]}' é {fmt_tipo(cfi.params[i][1])} e {fmt_tipo(afi.params[i][1])}")
                else:
                    cfi.params[i][1] = afi.params[i][1] = nt
            nt, conflict = unify(cfi.ret, afi.ret)
            if conflict:
                self.erro_unico(cfi.node, f"método '{ci.name}.{name}' não casa com o habit '{habit.name}': retorno é {fmt_tipo(cfi.ret)} e {fmt_tipo(afi.ret)}")
            else:
                cfi.ret = afi.ret = nt

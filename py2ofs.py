"""py2ofs: traduz Python orientado a objetos para OFS.

Uso:
    python3 py2ofs.py entrada.py [-o saida.ofs]

- Tipos são inferidos no programa inteiro (parâmetros, campos, variáveis e
  retornos). Anotações são opcionais; quando existem, valem.
- Classes viram monolith + impl. Classes com @abstractmethod viram habit; as
  concretas que herdam delas implementam o habit (impl Habit for Classe).
- Herança simples é achatada: a subclasse recebe campos e métodos do ancestral.
  super().m() vira chamada ao método copiado m__Ancestral.
- Imports de módulos locais entram na mesma unidade de tradução.
- Erros impedem a geração. Avisos viram comentários // py2ofs no topo.
"""
import argparse
import ast
import json
import os
import sys

from py2ofs_base import (  # noqa: F401  re-exporta a API da base
    ARITH,
    BUILTINS,
    CMP,
    ClassInfo,
    Err,
    FuncInfo,
    LCA,
    OFS_RESERVED,
    PI,
    PRIM_HELPER,
    PRIM_KV,
    PY_PRIM,
    Unit,
    ZERO,
    _drop_first,
    _split_top,
    ann_type,
    has_end_print,
    has_unknown,
    lit_type,
    load_unit,
    parse_type_text,
    tname,
    unify,
)
from py2ofs_infer import InferMixin
from py2ofs_expr import ExprMixin
from py2ofs_stmt import StmtMixin
from py2ofs_emit import EmitMixin
from py2ofs_runtime import RuntimeMixin


class Translator(InferMixin, ExprMixin, StmtMixin, EmitMixin, RuntimeMixin):
    def __init__(self, unit, tipos=None):
        self.u = unit
        self.hint_t = None  # tipo esperado de literal vazio na atribuição
        self.cur_pend = False  # True dentro de função com print(..., end=...)
        self.classes = {}
        self.funcs = {}
        self.gtypes = {}  # tipos das variáveis do módulo principal
        self.pre = []  # comandos a emitir antes do comando atual
        self.tmp_n = 0
        # chaves começando com "_" são metadados (aviso, fontes), não tipos
        self.tipos = {k: v for k, v in (tipos or {}).items() if not k.startswith("_")}
        self.tipos_parsed = {}
        LCA["fn"] = self.common_ancestor

    def apply_fallbacks(self):
        """Tipos do arquivo --tipos entram onde a inferência não achou tipo, ou achou tipo parcial."""
        for key, t in self.tipos_parsed.items():
            for nome in _nomes_de_classe(t):
                if nome not in self.classes:
                    self.u.errors.append(f"--tipos '{key}': '{nome}' não é tipo primitivo, list[...], "
                                         "dict[...] nem classe declarada no projeto")
            parts = key.split(".")
            if len(parts) == 2 and parts[0] in self.classes:
                cur = self.find_field(parts[0], parts[1])
                if cur is None or has_unknown(cur):
                    owner = next((c for c in self.mro(parts[0]) if parts[1] in c.own_fields), self.classes[parts[0]])
                    owner.own_fields[parts[1]] = t
        fns = list(self.funcs.values()) + [m for c in self.classes.values() for m in c.methods.values()]
        for fi in fns:
            for pair in fi.params:
                if pair[1] is None:
                    prefix = f"{fi.owner}.{fi.name}" if fi.owner else fi.name
                    pair[1] = self.tipos_parsed.get(f"{prefix}.{pair[0]}")
            for name, t in getattr(fi, "seeded", {}).items():
                fi.env.setdefault(name, t)
            for pname, pt in fi.params:
                if pt is not None:
                    fi.env.setdefault(pname, pt)

    def translate(self):
        self.collect()
        self.infer()
        self.apply_fallbacks()
        self.infer()
        out = []
        for ci in self.classes.values():
            out += self.emit_class(ci)
        for fi in self.funcs.values():
            out += self.emit_function(fi)
        main = self.main_code()
        helpers = self.helpers_code()
        return out + helpers + main

# ---------------------------------------------------------------- API
def translate_file(path, siblings=False, tipos=None):
    try:
        unit = load_unit(path, siblings)
    except OSError as e:
        return None, [], [f"{path}: não foi possível ler ({e.strerror})"]
    except SyntaxError as e:
        return None, [], [f"{e.filename}: linha {e.lineno}: erro de sintaxe Python ({e.msg}); o arquivo não é Python 3 válido"]
    tr = Translator(unit, tipos)
    try:
        lines = tr.translate()
    except Err as e:
        unit.errors.append(str(e))
        lines = []
    warnings = [f"linha {ln}: {msg}" for ln, msg in sorted(unit.warnings, key=lambda x: x[0])]
    if unit.errors:
        return None, warnings, unit.errors
    header = ["// Gerado por py2ofs a partir de Python. Revise os avisos."]
    header += [f"// py2ofs: {w}" for w in warnings]
    if unit.uses_io:
        header.append("attach {io}")
    if unit.uses_map:
        header.append("attach {map}")
    if unit.uses_utf8:
        header.append("attach {utf8}")
    return "\n".join(header + lines) + "\n", warnings, []


def missing_types(path, tipos=None, siblings=False):
    """Chaves (para o arquivo --tipos) de parâmetros e campos que ainda não têm tipo."""
    unit = load_unit(path, siblings)
    tr = Translator(unit, tipos)
    tr.collect()
    tr.infer()
    tr.apply_fallbacks()
    tr.infer()
    out = {}
    for ci in tr.classes.values():
        for mname, fi in ci.methods.items():
            for pn, pt in fi.params:
                if pt is None:
                    out[f"{ci.name}.{mname}.{pn}"] = ""
        for fname in _fields_of_init(ci.node):
            if ci.own_fields.get(fname) is None and tr.find_field(ci.name, fname) is None:
                out[f"{ci.name}.{fname}"] = ""
    for fi in tr.funcs.values():
        for pn, pt in fi.params:
            if pt is None:
                out[f"{fi.name}.{pn}"] = ""
    return out


def _nomes_de_classe(t):
    if isinstance(t, tuple):
        if t[0] == "cls":
            return [t[1]]
        return [n for x in t[1:] for n in _nomes_de_classe(x)]
    return []


def _fields_of_init(cls):
    init = next((m for m in cls.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
    if init is None:
        return []
    names = []
    for n in ast.walk(init):
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            for t in targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                    names.append(t.attr)
    return list(dict.fromkeys(names))


def translate_source(source):
    """Traduz texto de um único módulo (sem imports locais)."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(source)
        name = f.name
    try:
        code, warnings, errors = translate_file(name)
    finally:
        os.unlink(name)
    return code, warnings, [e.replace(name, "<fonte>") for e in errors]


def load_tipos(path):
    """Lê o JSON de --tipos: objeto com valores em texto (chaves "_..." são metadados)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("esperado um objeto JSON {chave: tipo}")
    for k, v in data.items():
        if not k.startswith("_") and not isinstance(v, str):
            raise ValueError(f"o valor de '{k}' deve ser texto, não {json.dumps(v, ensure_ascii=False)}")
    return data


def _com_chave_de_tipo(errors, tipos):
    """Põe a chave do --tipos na mensagem de tipo inválido (seed_types reporta na mesma ordem das chaves)."""
    pend = []
    for k, v in tipos.items():
        if not k.startswith("_"):
            try:
                parse_type_text(v)
            except Err:
                pend.append((k, v))
    out = []
    for e in errors:
        if e.startswith("tipo inválido no arquivo de tipos: ") and pend:
            k, v = pend.pop(0)
            e = f"--tipos: '{k}': tipo inválido '{v}'"
        out.append(e)
    return out


class _ArgParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"erro de uso: {message}", file=sys.stderr)
        raise SystemExit(2)


def main(argv):
    ap = _ArgParser(prog="py2ofs.py", description="Traduz Python para OFS.")
    ap.add_argument("entrada", help="arquivo .py de entrada")
    ap.add_argument("-o", "--saida", dest="saida", help="arquivo .ofs de saída (padrão: stdout)")
    ap.add_argument("--tipos", help="arquivo JSON com tipos")
    ap.add_argument("--listar-tipos", action="store_true", help="lista tipos ausentes e sai")
    ap.add_argument("--pasta", action="store_true", help="inclui módulos irmãos")
    args = ap.parse_args(argv[1:])
    out_path = args.saida
    if out_path and os.path.realpath(out_path) == os.path.realpath(args.entrada):
        ap.error(f"a saída não pode ser a própria entrada ({args.entrada})")
    tipos = None
    if args.tipos:
        try:
            tipos = load_tipos(args.tipos)
        except (OSError, ValueError) as e:
            motivo = e.strerror if isinstance(e, OSError) else str(e)
            print(f"erro: --tipos {args.tipos}: {motivo}", file=sys.stderr)
            return 1
    if args.listar_tipos:
        try:
            print(json.dumps(missing_types(args.entrada, tipos, args.pasta), ensure_ascii=False, indent=2))
        except OSError as e:
            print(f"erro: {args.entrada}: não foi possível ler ({e.strerror})", file=sys.stderr)
            return 1
        except SyntaxError as e:
            print(f"erro: {e.filename}: linha {e.lineno}: erro de sintaxe Python ({e.msg})", file=sys.stderr)
            return 1
        return 0
    code, warnings, errors = translate_file(args.entrada, siblings=args.pasta, tipos=tipos)
    if tipos:
        errors = _com_chave_de_tipo(errors, tipos)
    for w in warnings:
        print(f"aviso: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"erro: {e}", file=sys.stderr)
        print("arquivo não gerado", file=sys.stderr)
        return 1
    if out_path:
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(code)
        except OSError as e:
            print(f"erro: não foi possível gravar {out_path}: {e.strerror}", file=sys.stderr)
            return 1
    else:
        sys.stdout.write(code)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Base de py2ofs: constantes, tipos, carga de unidades e modelos (ClassInfo, FuncInfo, Unit)."""

import ast
import os
import re
import sys


PY_PRIM = {"int": "stone", "float": "crystal", "str": "obsidian", "bool": "bool"}
OFS_RESERVED = {
    "vein", "forge", "fog", "cycle", "geode", "impl", "monolith", "habit", "attach",
    "stone", "crystal", "obsidian", "bool", "void", "core", "echo", "etch", "quake",
    "seismic", "catch", "assay", "match", "break", "continue", "return", "while",
    "if", "else", "true", "false", "null", "self", "namespace", "strata", "bast",
    "const", "case", "default", "shatter", "erode", "throw", "tremor", "rune", "glyph",
    "molten", "dull", "ingot", "flux", "claim", "stratum", "rift", "seal", "anchor",
    "mine", "plume", "conduit", "for", "in", "use", "extern", "basalt", "as", "new",
}
ZERO = {"stone": "0", "crystal": "0.0", "obsidian": '""', "bool": "false"}
CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}
ARITH = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Mod: "%"}
BUILTINS = {"print", "input", "int", "float", "str", "bool", "len", "range", "list", "dict",
            "isinstance", "super", "min", "max", "abs", "sum", "round", "sorted", "enumerate", "zip"}
PI = "3.141592653589793"
PRIM_HELPER = {"stone", "crystal", "obsidian", "bool"}


class Err(Exception):
    pass


def _drop_first(call):
    """Cópia de uma chamada sem o primeiro argumento (self)."""
    return ast.Call(func=call.func, args=call.args[1:], keywords=call.keywords)


# ---------------------------------------------------------------- tipos
# Tipos internos: "stone" "crystal" "obsidian" "bool" "null" "void",
# ("list", T), ("dict", K, V), ("cls", Nome). None = ainda desconhecido.

LCA = {"fn": None}  # preenchido pelo Translator: ancestral comum de duas classes


def unify(a, b):
    """(tipo que cobre a e b, houve conflito)."""
    if a is None:
        return b, False
    if b is None or a == b:
        return a, False
    if a == "null":
        return b, False
    if b == "null":
        return a, False
    if {a, b} == {"stone", "crystal"}:
        return "crystal", False
    if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] == "cls" and LCA["fn"]:
        common = LCA["fn"](a[1], b[1])
        if common is not None:
            return ("cls", common), False
    if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0]:
        if a[0] == "list":
            t, c = unify(a[1], b[1])
            return ("list", t), c
        if a[0] == "dict":
            k, c1 = unify(a[1], b[1])
            v, c2 = unify(a[2], b[2])
            return ("dict", k, v), c1 or c2
    return a, True


def has_end_print(node):
    """True se algum print do nó usa end= (saída sem quebra de linha)."""
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
               and any(k.arg == "end" for k in n.keywords) for n in ast.walk(node))


PRIM_KV = ("stone", "crystal", "obsidian", "bool")


def has_unknown(t):
    """True se o tipo tem alguma parte desconhecida (None) em algum nível."""
    if t is None:
        return True
    if isinstance(t, tuple):
        return any(has_unknown(x) for x in t[1:] if not isinstance(x, str))
    return False


def tname(t):
    """Nome OFS de um tipo interno, ou None se desconhecido."""
    if t is None:
        return None
    if isinstance(t, str):
        return t
    if t[0] == "list":
        inner = tname(t[1])
        return f"Array<{inner}>" if inner else None
    if t[0] == "dict":
        k, v = tname(t[1]), tname(t[2])
        return f"Map<{k}, {v}>" if k and v else None
    if t[0] == "cls":
        return t[1]
    return None


def ann_type(node):
    if node is None:
        return None
    if isinstance(node, ast.Constant) and node.value is None:
        return "void"
    if isinstance(node, ast.Name):
        return PY_PRIM.get(node.id, ("cls", node.id))
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id in ("list", "List"):
            return ("list", ann_type(node.slice))
        if node.value.id in ("dict", "Dict") and isinstance(node.slice, ast.Tuple):
            return ("dict", ann_type(node.slice.elts[0]), ann_type(node.slice.elts[1]))
    raise Err(f"anotação não suportada: {ast.unparse(node)}")


def parse_type_text(text):
    """Tipo a partir de texto: int, float, str, bool, None, list[T], dict[K,V], Classe."""
    text = text.strip()
    simple = {"int": "stone", "float": "crystal", "str": "obsidian", "bool": "bool", "None": "void"}
    if text in simple:
        return simple[text]
    if text.startswith("list[") and text.endswith("]"):
        return ("list", parse_type_text(text[5:-1]))
    if text.startswith("dict[") and text.endswith("]"):
        k, v = _split_top(text[5:-1])
        return ("dict", parse_type_text(k), parse_type_text(v))
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", text):
        return ("cls", text)
    raise Err(f"tipo inválido no arquivo de tipos: {text}")


def _split_top(text):
    depth = 0
    for i, ch in enumerate(text):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "," and depth == 0:
            return text[:i], text[i + 1:]
    raise Err(f"dict precisa de dois tipos: {text}")


def lit_type(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "stone"
    if isinstance(v, float):
        return "crystal"
    if isinstance(v, str):
        return "obsidian"
    if v is None:
        return "null"
    return None


# ---------------------------------------------------------------- modelo
class ClassInfo:
    def __init__(self, node, module):
        self.node = node
        self.name = node.name
        self.module = module
        self.base = None
        self.abc = False
        self.own_fields = {}  # nome -> tipo
        self.methods = {}  # nome -> FuncInfo próprios
        self.is_habit = False


class FuncInfo:
    def __init__(self, node, owner, module):
        self.node = node
        self.name = node.name
        self.owner = owner
        self.module = module
        self.params = []  # [[nome, tipo]]
        self.defaults = {}  # nome -> nó
        self.ret = None
        self.abstract = any(ast.unparse(d) == "abstractmethod" for d in node.decorator_list)
        self.env = {}  # locais -> tipo


class Unit:
    def __init__(self):
        self.modules = []  # [(nome, árvore)]
        self.main_tree = None
        self.globals_assigned = {}  # nome -> nó de atribuição no módulo principal
        self.errors = []
        self.warnings = []
        self.uses_io = False
        self.uses_map = False
        self.uses_utf8 = False
        self.helpers = set()

    def err(self, node, msg):
        self.errors.append(f"linha {getattr(node, 'lineno', '?')}: {msg}")

    def warn(self, node, msg):
        self.warnings.append((getattr(node, "lineno", 0), msg))


def _find(dirs, name):
    """Caminho de name.py ou name/__init__.py nas pastas dadas, ou None."""
    rel = os.path.join(*name.split("."))
    for d in dirs:
        for cand in (os.path.join(d, rel + ".py"), os.path.join(d, rel, "__init__.py")):
            if os.path.isfile(cand):
                return cand
    return None


def _std(node):
    if isinstance(node, ast.ImportFrom):
        return node.level == 0 and node.module.split(".")[0] in sys.stdlib_module_names
    return all(a.name.split(".")[0] in sys.stdlib_module_names for a in node.names)


def load_unit(path, siblings=False):
    unit = Unit()
    base_dir = os.path.dirname(os.path.abspath(path))
    seen = set()

    def resolve(node, name, level, ap, subs):
        """Carrega name (e name.sub para cada sub) relativo à pasta de ap; avisa se nada achado."""
        dirs = [os.path.dirname(ap), base_dir] if not level else [os.path.dirname(ap)]
        for _ in range(level - 1):
            dirs = [os.path.dirname(dirs[0])]
        dep = _find(dirs, name)
        found = dep is not None
        if dep:
            load(dep, False)
        for s in subs:
            sub = _find(dirs, f"{name}.{s}")
            if sub:
                load(sub, False)
                found = True
        if not found and not (level == 0 and name.split(".")[0] in sys.stdlib_module_names):
            unit.warn(node, f"import '{'.' * level}{name}' não encontrado: a definição não entra na unidade")

    def load(p, is_main):
        ap = os.path.abspath(p)
        if ap in seen:
            return
        seen.add(ap)
        with open(ap, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=ap)
        unit.modules.append((os.path.splitext(os.path.basename(ap))[0], tree))
        if is_main:
            unit.main_tree = tree
        top = set(tree.body)
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    resolve(node, alias.name, 0, ap, [])
            elif isinstance(node, ast.ImportFrom):
                if node.module is None:
                    unit.warn(node, f"import relativo '{'.' * node.level}' não é seguido: use 'from .modulo import x'")
                else:
                    resolve(node, node.module, node.level, ap, [a.name for a in node.names])
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in top and not _std(node):
                nomes = ", ".join(a.name for a in node.names) if isinstance(node, ast.Import) \
                    else "." * node.level + (node.module or "")
                unit.warn(node, f"import '{nomes}' dentro de bloco não é carregado: a definição não entra na unidade")

    load(path, True)
    if siblings:
        for name in sorted(os.listdir(base_dir)):
            full = os.path.join(base_dir, name)
            if name.endswith(".py") and os.path.isfile(full):
                load(full, False)
    owner = {}  # nome de classe/função de topo -> módulo que definiu
    for mod, tree in unit.modules:
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                prev = owner.setdefault(node.name, mod)
                if prev != mod:
                    kind = "classe" if isinstance(node, ast.ClassDef) else "função"
                    unit.err(node, f"{kind} '{node.name}' em '{mod}' colide com a de '{prev}': "
                                   "OFS não tem namespace por módulo; renomeie uma delas")
    return unit

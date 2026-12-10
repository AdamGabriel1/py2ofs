"""Testes do py2ofs. Rodar: python3 -m unittest discover -s tests -v

Testes marcados com requer_ofs precisam do compilador OFS (PATH ou OFS_BIN=/caminho/para/ofs);
sem ele são pulados com a mensagem SEM_COMPILADOR.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from py2ofs import translate_source  # noqa: E402

OFS_BIN = os.environ.get("OFS_BIN") or shutil.which("ofs") or ""
SEM_COMPILADOR = "compilador ofs não encontrado; instale-o no PATH ou aponte com OFS_BIN=/caminho/para/ofs"
requer_ofs = unittest.skipUnless(OFS_BIN and os.path.exists(OFS_BIN), SEM_COMPILADOR)


def tr(src):
    return translate_source(src)


def body(src):
    code, _, errors = tr(src)
    assert not errors, errors
    return code


def _roda_ofs(src):
    """Traduz src, roda com `ofs run` e devolve a saída (asserta que traduziu e rodou)."""
    code, _, errors = translate_source(src)
    assert not errors, errors
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "m.ofs")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        out = subprocess.run([OFS_BIN, "run", path], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


def _write_tree(root, files):
    for rel, src in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)


def _unify_cls(src_a_b, a, b):
    """unify de duas classes do projeto. LCA é global, preenchido pelo Translator:
    o Translator é construído e usado aqui, logo antes do unify."""
    import py2ofs
    with tempfile.TemporaryDirectory() as d:
        _write_tree(d, {"m.py": src_a_b})
        tr_ = py2ofs.Translator(py2ofs.load_unit(os.path.join(d, "m.py")))
        tr_.collect()
        return py2ofs.unify(("cls", a), ("cls", b))


class Classes(unittest.TestCase):
    def test_classe_vira_monolith_impl_e_new(self):
        code = body("class A:\n    def __init__(self, x: int):\n        self.x = x\n")
        self.assertIn("monolith A {\n    x: stone\n}", code)
        self.assertIn("vein new(x: stone) -> A {", code)
        self.assertIn("obj._init(x);", code)
        self.assertIn("vein _init(self, x: stone) {", code)
        self.assertIn("self.x = x;", code)

    def test_tipo_inferido_sem_anotacao(self):
        code = body(
            "class A:\n    def __init__(self, n):\n        self.n = n\n"
            "a = A('x')\n"
        )
        self.assertIn("n: obsidian", code)
        self.assertIn("vein new(n: obsidian) -> A", code)

    def test_arquivo_de_tipos_resolve_parametro_sem_chamada(self):
        from py2ofs import translate_file
        src = "class A:\n    def __init__(self, n):\n        self.n = n\n"
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(src)
        try:
            code, _, errors = translate_file(f.name, tipos={"A.__init__.n": "list[dict[str, float]]"})
        finally:
            os.unlink(f.name)
        self.assertEqual(errors, [])
        self.assertIn("n: Array<Map<obsidian, crystal>>", code)

    def test_campo_de_literal(self):
        code = body("class A:\n    def __init__(self):\n        self.total = 0\n        self.nome = 'a'\n")
        self.assertIn("total: stone", code)
        self.assertIn("nome: obsidian", code)

    def test_parametro_sem_chamada_e_erro(self):
        _, _, errors = tr("class A:\n    def __init__(self, x):\n        self.x = x\n")
        self.assertIn("linha 2: tipo não identificado (desconhecido); falta valor ou anotação de origem", errors)

    def test_heranca_vira_copia_com_super(self):
        # comportamento: super().m() chama a versão do ancestral (1 + 1 = 2)
        self.assertEqual(_roda_ofs(
            "class A:\n    def m(self) -> int:\n        return 1\n"
            "class B(A):\n    def m(self) -> int:\n        return super().m() + 1\n"
            "print(B().m())\n"), "2\n")

    def test_heranca_multipla_e_erro(self):
        _, _, errors = tr("class A:\n    pass\nclass B:\n    pass\nclass C(A, B):\n    pass\n")
        self.assertEqual(errors, ["linha 5: herança múltipla não existe em OFS"])

    def test_metaclass_sem_base_e_erro_com_nome(self):
        _, _, errors = tr("class A(metaclass=M):\n    pass\n")
        self.assertEqual(errors, ["linha 1: metaclass= não é suportado"])

    def test_metaclass_com_base_e_erro_com_nome(self):
        _, _, errors = tr("class B:\n    pass\nclass A(B, metaclass=M):\n    pass\n")
        self.assertEqual(errors, ["linha 3: metaclass= não é suportado"])

    def test_and_or_de_tipos_diferentes_erra_uma_vez(self):
        _, _, errors = tr('x = 1 or "a"\n')
        self.assertEqual(sum("and/or com operandos de tipos diferentes" in e for e in errors), 1)
        self.assertEqual(len(errors), 1, errors)  # sem "tipo de 'x' não identificado" em cascata

    def test_zero_elevado_a_negativo_literal_e_erro(self):
        _, _, errors = tr("x = 0 ** -1\n")
        self.assertEqual(errors, ["linha 1: 0 elevado a expoente negativo é divisão por zero"])

    def test_zero_elevado_a_positivo_nao_erra(self):
        self.assertEqual(tr("x = 0 ** 2\n")[2], [])

    def test_metodo_repetido_e_erro(self):
        _, _, errors = tr("class A:\n    def m(self) -> int:\n        return 1\n    def m(self) -> int:\n        return 2\n")
        self.assertEqual(errors, ["linha 4: método 'm' repetido: OFS não tem sobrecarga"])

    def test_metodo_magico_e_erro(self):
        _, _, errors = tr("class A:\n    def __str__(self) -> str:\n        return 'x'\n")
        self.assertEqual(errors, ["linha 2: método mágico __str__ não é suportado em OFS"])

    def test_sobrescrita_com_despacho_dinamico_e_erro(self):
        _, _, errors = tr(
            "class A:\n    def m(self) -> int:\n        return 1\n"
            "class B(A):\n    def m(self) -> int:\n        return 2\n"
            "a: A = A()\nprint(a.m())\n"
        )
        self.assertEqual(errors, [
            "linha 8: 'm' é sobrescrito em subclasse de A: use uma classe abstrata (ABC) para despacho dinâmico"])


class Abstratas(unittest.TestCase):
    def test_abc_com_abstractmethod_vira_habit(self):
        code = body(
            "from abc import ABC, abstractmethod\n"
            "class F(ABC):\n    @abstractmethod\n    def area(self) -> int:\n        pass\n"
            "class Q(F):\n    def __init__(self, l: int):\n        self.l = l\n"
            "    def area(self) -> int:\n        return self.l * self.l\n"
            "print(Q(2).area())\n"
        )
        self.assertIn("habit F {\n    vein area(self) -> stone;\n}", code)
        self.assertIn("impl F for Q {", code)

    def test_instanciar_abstrata_e_erro(self):
        _, _, errors = tr(
            "from abc import ABC, abstractmethod\n"
            "class F(ABC):\n    @abstractmethod\n    def area(self) -> int:\n        pass\n"
            "f = F()\n"
        )
        self.assertEqual(errors, ["linha 6: classe abstrata 'F' não pode ser instanciada"])

    def test_classe_que_nao_implementa_habit_e_erro(self):
        _, _, errors = tr(
            "from abc import ABC, abstractmethod\n"
            "class F(ABC):\n    @abstractmethod\n    def area(self) -> int:\n        pass\n"
            "class Q(F):\n    pass\n"
            "print(Q().x)\n"
        )
        self.assertEqual(errors, ["linha 6: classe Q não implementa o habit F"])


class Regressao(unittest.TestCase):
    """Um teste por bug de emissão: nomes de método e abstratas."""

    def ofs_check(self, code):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.ofs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            out = subprocess.run([OFS_BIN, "check", path], capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    @requer_ofs
    def test_super_com_nome_reservado_roda_e_nao_usa_o_nome_reservado(self):
        src = ("class Base:\n    def match(self) -> int:\n        return 1\n"
               "class Filho(Base):\n    def match(self) -> int:\n        return super().match() + 1\n"
               "print(Filho().match())\n")
        code = body(src)
        self.assertNotIn("vein match(", code)  # 'match' é palavra reservada do OFS
        self.assertEqual(_roda_ofs(src), "2\n")

    def test_metodo_new_nao_colide_com_construtor(self):
        code = body(
            "class A:\n    def __init__(self, x: int):\n        self.x = x\n"
            "    def new(self) -> int:\n        return self.x\n"
            "a = A(3)\nprint(a.new())\n"
        )
        self.assertEqual(code.count("vein new("), 1)
        self.assertNotIn("vein new(self", code)
        self.assertIn("A.new(3)", code)

    @requer_ofs
    def test_metodo_new_roda_e_devolve_o_campo(self):
        self.assertEqual(_roda_ofs(
            "class A:\n    def __init__(self, x: int):\n        self.x = x\n"
            "    def new(self) -> int:\n        return self.x\n"
            "a = A(3)\nprint(a.new())\n"), "3\n")

    @requer_ofs
    def test_abstractmethod_sem_abc_e_emitido(self):
        code = body(
            "from abc import abstractmethod\n"
            "class A:\n    @abstractmethod\n    def area(self) -> int:\n        return 1\n"
            "    def f(self) -> int:\n        return 2\n"
            "print(A().f())\n"
        )
        self.assertIn("vein area(self) -> stone {", code)
        self.ofs_check(code)


class Comandos(unittest.TestCase):
    def test_if_elif_else(self):
        code = body("def f(x: int) -> int:\n    if x > 1:\n        return 1\n    elif x == 0:\n        return 2\n    else:\n        return 3\n")
        self.assertIn("} else if (x == 0) {", code)
        self.assertIn("} else {", code)

    def test_range_e_laco_em_lista(self):
        code = body("def f(xs: list[int]) -> int:\n    t = 0\n    for i in range(2, 10, 2):\n        t += i\n"
                    "    for x in xs:\n        t += x\n    return t\n")
        self.assertIn("cycle (forge i = 2; i < 10; i = i + 2) {", code)
        self.assertIn("cycle (x in xs) {", code)

    def test_range_passo_negativo_e_erro(self):
        _, _, errors = tr("def f():\n    for i in range(10, 0, -1):\n        pass\n")
        self.assertEqual(errors, ["linha 2: range só com passo inteiro positivo constante"])

    def test_locais_declarados_no_inicio(self):
        code = body("def f() -> int:\n    a = 1\n    if a > 0:\n        b: int = 2\n    return a + b\n")
        self.assertIn("forge a: stone;", code)
        self.assertIn("forge b: stone;", code)

    def test_print_um_argumento_e_varios(self):
        code = body("print('oi')\nprint('a', 'b')\n")
        self.assertIn('echo("oi");', code)
        self.assertIn('echo("" + "a" + " " + "b");', code)

    def test_input_vira_etch_com_attach_io(self):
        code = body("n: str = input('x')\nidade: int = int(input('y'))\n")
        self.assertIn("attach {io}", code.splitlines())
        self.assertIn('etch("x")', code)
        self.assertIn('etch_stone("y")', code)

    def test_fstring(self):
        code = body("n: int = 3\nprint(f'n={n}')\n")
        self.assertIn("ofs_stone_to_obsidian(n)", code)

    def test_ternario_vira_if_antes_do_comando(self):
        code = body("def f(x: int) -> int:\n    y = 1 if x > 0 else 2\n    return y\n")
        self.assertRegex(code, r"if \(x > 0\) \{ (tmp_\d+) = 1; \} else \{ \1 = 2; \}")

    def test_match_vira_assay_com_um_braco_por_alternativa(self):
        code = body("def f(x: int) -> str:\n    match x:\n        case 1 | 2:\n            return 'a'\n"
                    "        case _:\n            return 'b'\n")
        self.assertRegex(code, r"assay \(tmp_\d+\) \{")
        self.assertIn("1 => {", code)
        self.assertIn("2 => {", code)
        self.assertIn("_ => {", code)

    def test_dicionario(self):
        code = body("d = {'a': 1}\nd['b'] = 2\nprint(d['a'], 'a' in d)\n")
        self.assertIn('d.set("b", 2);', code)
        self.assertIn("attach {map}", code.splitlines())

    @requer_ofs
    def test_in_em_lista_de_int(self):
        self.assertEqual(_roda_ofs("xs = [1, 2]\nprint(3 in xs)\nprint(2 in xs)\n"), "False\nTrue\n")

    def test_print_de_lista_e_erro(self):
        _, _, errors = tr("xs = [1]\nprint(xs)\n")
        self.assertEqual(errors, ["linha 2: print de lista ou dicionário não é suportado; imprima os elementos"])

    @requer_ofs
    def test_remove_e_fatia_de_lista(self):
        # xs = [1, 3] depois do remove; a fatia xs[1:] tem um elemento
        self.assertEqual(_roda_ofs("xs = [1, 2, 3]\nxs.remove(2)\nprint(xs[0], xs[1])\nprint(len(xs[1:]))\n"),
                         "1 3\n1\n")

    @requer_ofs
    def test_palavra_reservada_vira_sufixo(self):
        self.assertEqual(_roda_ofs("def f(vein: int) -> int:\n    return vein + 1\nprint(f(2))\n"), "3\n")

    def test_try_except_vira_seismic(self):
        code = body("def f() -> int:\n    try:\n        return 1\n    except Exception as e:\n        return 0\n")
        self.assertIn("seismic {", code)
        self.assertIn("catch (e: obsidian)", code)

    def test_construcao_nao_suportada_e_erro(self):
        _, _, errors = tr("x = [i for i in range(3)]\n")
        self.assertIn("linha 1: expressão não suportada: ListComp", errors)

    @requer_ofs
    def test_print_com_end_usa_buffer_da_funcao(self):
        self.assertEqual(_roda_ofs("def f(n: int):\n    for i in range(n):\n        print(i, end=' ')\n    print()\nf(3)\n"),
                         "0 1 2 \n")

    def test_print_com_end_sem_quebra_no_fim_e_erro(self):
        _, _, errors = tr("def f():\n    print('x', end='')\n")
        self.assertIn("linha 2: print com end= sem quebra de linha no fim da função não é suportado", errors)

    def test_capitalize_usa_utf8(self):
        code, _, errors = tr("def f(s: str):\n    print(s.capitalize())\n")
        self.assertEqual(errors, [])
        self.assertIn("attach {utf8}", code.splitlines())

    @requer_ofs
    def test_capitalize_roda_com_utf8(self):
        self.assertEqual(_roda_ofs("print('hELLO wORLD'.capitalize())\n"), "Hello world\n")

    @requer_ofs
    def test_dict_com_valor_lista_le_com_helper(self):
        self.assertEqual(_roda_ofs("d: dict[int, list[str]] = {}\nd[1] = ['a']\nprint(len(d[1]))\n"), "1\n")

    @requer_ofs
    def test_datas_build_bate_com_saida_salva(self):
        self.build_igual("datas")

    @requer_ofs
    def test_datas2_repeticao_largura_e_ternario_build_bate_com_saida_salva(self):
        self.build_igual("datas2")

    def build_igual(self, name):
        src = os.path.join(ROOT, "exemplos", name + ".py")
        with open(src, encoding="utf-8") as f:
            code, _, errors = translate_source(f.read())
        self.assertEqual(errors, [])
        tmp = tempfile.mkdtemp(prefix="py2ofs-")
        try:
            ofs = os.path.join(tmp, name + ".ofs")
            binp = os.path.join(tmp, name + ".bin")
            with open(ofs, "w", encoding="utf-8") as f:
                f.write(code)
            build = subprocess.run([OFS_BIN, "build", ofs, "-o", binp], capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([binp], capture_output=True, text=True, timeout=60)
            with open(os.path.join(ROOT, "exemplos", name + ".saida"), encoding="utf-8") as f:
                self.assertEqual(out.stdout.replace("\r", ""), f.read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_aviso_de_redefinicao_de_classe(self):
        _, warnings, errors = tr("class A:\n    pass\nclass A:\n    pass\n")
        self.assertEqual(errors, [])
        self.assertEqual(warnings, ["linha 3: classe 'A' redefinida: vale a última (como no Python)"])


class EndToEnd(unittest.TestCase):
    """Compila e roda os exemplos com o compilador OFS; compara com o .saida salvo."""

    def run_example(self, name, cmd):
        src = os.path.join(ROOT, "exemplos", name + ".py")
        with open(src, encoding="utf-8") as f:
            code, _, errors = translate_source(f.read())
        self.assertEqual(errors, [])
        tmp = tempfile.mkdtemp(prefix="py2ofs-")
        try:
            path = os.path.join(tmp, name + ".ofs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            out = subprocess.run([OFS_BIN, cmd, path], capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return out.stdout.replace("\r", "")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def saida_salva(self, name):
        with open(os.path.join(ROOT, "exemplos", name + ".saida"), encoding="utf-8") as f:
            return f.read()

    @requer_ofs
    def test_animais_roda(self):
        self.assertEqual(self.run_example("animais", "run"), self.saida_salva("animais"))

    @requer_ofs
    def test_listas_saida_bate_com_arquivo_saida(self):
        self.assertEqual(self.run_example("listas", "run"), self.saida_salva("listas"))

    @requer_ofs
    def test_listas2_saida_bate_com_arquivo_saida(self):
        self.assertEqual(self.run_example("listas2", "run"), self.saida_salva("listas2"))

    @requer_ofs
    def test_abstratas_saida_bate_com_arquivo_saida(self):
        self.assertEqual(self.run_example("abstratas", "run"), self.saida_salva("abstratas"))


class Unify(unittest.TestCase):
    def test_none_cede_ao_outro_lado(self):
        from py2ofs import unify
        self.assertEqual(unify(None, "stone"), ("stone", False))
        self.assertEqual(unify(("list", "stone"), None), (("list", "stone"), False))

    def test_null_cede_ao_tipo_concreto(self):
        from py2ofs import unify
        self.assertEqual(unify("null", "obsidian"), ("obsidian", False))
        self.assertEqual(unify("obsidian", "null"), ("obsidian", False))

    def test_int_e_float_viram_float_sem_conflito(self):
        from py2ofs import unify
        self.assertEqual(unify("stone", "crystal"), ("crystal", False))
        self.assertEqual(unify("crystal", "stone"), ("crystal", False))

    def test_primitivos_incompativeis_sao_conflito(self):
        from py2ofs import unify
        self.assertEqual(unify("stone", "obsidian"), ("stone", True))

    def test_mistura_lista_com_primitivo_e_conflito(self):
        from py2ofs import unify
        self.assertEqual(unify(("list", "stone"), "stone"), (("list", "stone"), True))

    def test_lista_unifica_elemento(self):
        from py2ofs import unify
        self.assertEqual(unify(("list", "stone"), ("list", "crystal")), (("list", "crystal"), False))
        self.assertEqual(unify(("list", "stone"), ("list", "obsidian")), (("list", "stone"), True))

    def test_dict_unifica_valor_e_marca_conflito_de_chave(self):
        from py2ofs import unify
        self.assertEqual(unify(("dict", "obsidian", "stone"), ("dict", "obsidian", "crystal")),
                         (("dict", "obsidian", "crystal"), False))
        self.assertEqual(unify(("dict", "stone", "stone"), ("dict", "obsidian", "stone")),
                         (("dict", "stone", "stone"), True))

    # LCA é global: cada teste abaixo constrói o próprio Translator e usa unify em seguida.
    def test_classes_sem_ancestral_comum_sao_conflito(self):
        self.assertEqual(_unify_cls("class X:\n    pass\nclass Y:\n    pass\n", "X", "Y"),
                         (("cls", "X"), True))

    def test_classes_irmas_unificam_no_ancestral(self):
        self.assertEqual(_unify_cls("class A:\n    pass\nclass B(A):\n    pass\nclass C(A):\n    pass\n", "B", "C"),
                         (("cls", "A"), False))

    def test_ancestral_comum_prefere_habit(self):
        src = ("from abc import ABC, abstractmethod\n"
               "class H(ABC):\n    @abstractmethod\n    def m(self):\n        pass\n"
               "class M(H):\n    def m(self):\n        pass\n"
               "class B(M):\n    pass\nclass C(M):\n    pass\n")
        self.assertEqual(_unify_cls(src, "B", "C"), (("cls", "H"), False))


class CarregarUnidade(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def names(self, unit):
        return [name for name, _ in unit.modules]

    def test_import_local_entra_na_unidade(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "from Classes import Animal\n",
            "Classes.py": "class Animal:\n    pass\n",
            "naoimporta.py": "class Solto:\n    pass\n",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main", "Classes"])
        self.assertIs(unit.main_tree, unit.modules[0][1])

    def test_import_transitivo_e_ciclo_carregam_uma_vez(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "from a import A\n",
            "a.py": "from b import B\nclass A:\n    pass\n",
            "b.py": "from a import A\nclass B:\n    pass\n",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(sorted(self.names(unit)), ["a", "b", "main"])

    def test_import_inexistente_e_ignorado(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "from nao_existe import X\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main"])

    def test_import_com_ponto_resolve_subpasta(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "from sub.mod import M\n",
            "sub/mod.py": "class M:\n    pass\n",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main", "mod"])
        self.assertEqual(unit.warnings, [])

    def test_import_local_inexistente_emite_aviso(self):
        from py2ofs import load_unit, translate_file
        _write_tree(self.dir, {"main.py": "from sub.nada import X\nfrom nao_existe import Y\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main"])
        msgs = [m for _, m in unit.warnings]
        self.assertTrue(any("sub.nada" in m for m in msgs), msgs)
        self.assertTrue(any("nao_existe" in m for m in msgs), msgs)
        _, warnings, errors = translate_file(os.path.join(self.dir, "main.py"))
        self.assertEqual(errors, [])
        self.assertTrue(any("sub.nada" in w for w in warnings), warnings)

    def test_import_de_modulo_conhecido_nao_avisa(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "from abc import ABC\nfrom math import pi\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(unit.warnings, [])

    def test_import_stdlib_nao_avisa(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "import typing\nfrom dataclasses import dataclass\nfrom os.path import join\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(unit.warnings, [])

    def test_import_local_com_nome_de_stdlib_e_carregado(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "from json import J\n", "json.py": "class J:\n    pass\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main", "json"])
        self.assertEqual(unit.warnings, [])

    def test_import_local_resolve_pela_pasta_da_entrada(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "from sub.mod import M\n",
            "sub/mod.py": "from Classes import A\nclass M:\n    pass\n",
            "Classes.py": "class A:\n    pass\n",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(sorted(self.names(unit)), ["Classes", "main", "mod"])
        self.assertEqual(unit.warnings, [])

    def test_import_simples_local_carrega_definicao(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "import Classes\n", "Classes.py": "class Animal:\n    pass\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main", "Classes"])
        self.assertEqual(unit.warnings, [])

    def test_import_simples_com_ponto_resolve_subpasta(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "import sub.mod\n",
            "sub/mod.py": "class M:\n    pass\n",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main", "mod"])
        self.assertEqual(unit.warnings, [])

    def test_import_simples_local_inexistente_emite_aviso(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "import nao_existe\nimport sub.nada\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main"])
        msgs = [m for _, m in unit.warnings]
        self.assertTrue(any("nao_existe" in m for m in msgs), msgs)
        self.assertTrue(any("sub.nada" in m for m in msgs), msgs)

    def test_import_simples_stdlib_nao_avisa(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "import typing\nimport os.path\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(unit.warnings, [])

    def test_import_relativo_nao_e_seguido(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "from . import X\n", "X.py": "class X:\n    pass\n"})
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertEqual(self.names(unit), ["main"])

    def test_siblings_carrega_todos_os_py_sem_duplicar(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {
            "main.py": "from A import X\n",
            "A.py": "class X:\n    pass\n",
            "B.py": "class Y:\n    pass\n",
            "notas.txt": "ignorado",
            "pasta.py/readme.txt": "dir com nome .py",
        })
        unit = load_unit(os.path.join(self.dir, "main.py"), siblings=True)
        self.assertEqual(self.names(unit), ["main", "A", "B"])

    def test_erro_de_sintaxe_em_modulo_importado_levanta(self):
        from py2ofs import load_unit
        _write_tree(self.dir, {"main.py": "from bad import X\n", "bad.py": "def (:\n"})
        with self.assertRaises(SyntaxError):
            load_unit(os.path.join(self.dir, "main.py"))


class SintaxePython(unittest.TestCase):
    """Entrada que não é Python 3 válido: erro claro, sem código gerado, sem traceback."""

    MSG = r"linha 1: erro de sintaxe Python \(.+\); o arquivo não é Python 3 válido"

    def test_translate_file_com_sintaxe_invalida(self):
        from py2ofs import translate_file
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ruim.py")
            _write_tree(d, {"ruim.py": "def (:\n"})
            code, warnings, errors = translate_file(path)
        self.assertIsNone(code)
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 1, errors)
        self.assertRegex(errors[0], self.MSG)
        self.assertIn("ruim.py", errors[0])

    def test_translate_source_com_sintaxe_invalida(self):
        code, warnings, errors = tr("def (:\n")
        self.assertIsNone(code)
        self.assertEqual(len(errors), 1, errors)
        self.assertRegex(errors[0], self.MSG)


class PastaIrmaos(unittest.TestCase):
    """Comportamento descrito no README (seção Uso): --pasta inclui todos os .py irmãos."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {
            "main.py": "from Classes import Animal\na = Animal()\nprint(a.nome())\n",
            "Classes.py": "class Animal:\n    def nome(self) -> str:\n        return 'x'\n",
            "Extra.py": "class Extra:\n    def __init__(self):\n        self.v = 1\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_padrao_so_traduz_imports(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "main.py"))
        self.assertEqual(errors, [])
        self.assertIn("monolith Animal {", code)
        self.assertNotIn("Extra", code)

    def test_pasta_inclui_irmaos_nao_importados(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "main.py"), siblings=True)
        self.assertEqual(errors, [])
        self.assertIn("monolith Animal {", code)
        self.assertIn("monolith Extra {", code)

    def test_pasta_com_definicao_repetida_e_erro_de_colisao(self):
        # Animal é definida em Classes.py e Dup.py: OFS não tem namespace, então é erro (não "última vence")
        from py2ofs import translate_file
        _write_tree(self.dir, {"Dup.py": "class Animal:\n    def nome(self) -> int:\n        return 1\n"})
        code, _, errors = translate_file(os.path.join(self.dir, "main.py"), siblings=True)
        self.assertIsNone(code)
        self.assertTrue(any(re.fullmatch(
            r"linha 1: classe 'Animal' em '(Dup|Classes)' colide com a de '(Dup|Classes)': "
            r"OFS não tem namespace por módulo; renomeie uma delas", e) for e in errors), errors)


class TipoTexto(unittest.TestCase):
    def test_tipo_invalido_levanta_erro_com_texto(self):
        from py2ofs import Err, parse_type_text
        with self.assertRaisesRegex(Err, r"tipo inválido no arquivo de tipos: int \| str"):
            parse_type_text("int | str")

    def test_dict_sem_dois_tipos_levanta_erro(self):
        from py2ofs import Err, parse_type_text
        with self.assertRaisesRegex(Err, "dict precisa de dois tipos"):
            parse_type_text("dict[str]")


def _infere(src):
    """Tipos globais e erros da inferência, sem emitir código."""
    import py2ofs
    from py2ofs_base import load_unit
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(src)
    try:
        tr_ = py2ofs.Translator(load_unit(f.name), None)
    finally:
        os.unlink(f.name)
    tr_.collect()
    tr_.infer()
    return tr_.gtypes, tr_.u.errors


class RegressoesInferencia(unittest.TestCase):
    def assertErroIncompativel(self, src):
        _, _, errors = tr(src)
        self.assertTrue(errors and all("incompatíveis" in e for e in errors), errors)

    def test_or_de_texto_tem_tipo_de_texto_nao_bool(self):
        code, _, errors = tr("def f(s: str):\n    t = s or \"x\"\n    return t\n")
        self.assertFalse(errors, errors)
        self.assertNotIn("forge t: bool", code)
        self.assertIn("forge t: obsidian", code)

    def test_ifexp_tipos_diferentes_erra(self):
        self.assertErroIncompativel("c = True\nx = 1 if c else 'a'\n")

    def test_lista_tipos_diferentes_erra(self):
        self.assertErroIncompativel("xs = [1, 'a']\n")

    def test_dict_tipos_diferentes_erra(self):
        self.assertErroIncompativel("d = {'a': 1, 'b': 'x'}\n")

    def test_return_conflita_com_anotacao(self):
        self.assertErroIncompativel(
            "def f(x: bool) -> bool:\n    if x:\n        return 1\n    return 'a'\n")

    def test_argumento_conflita_entre_chamadas(self):
        self.assertErroIncompativel("def f(x):\n    return x\nf(1)\nf('a')\n")

    def test_augassign_muda_tipo_do_alvo_erra(self):
        self.assertErroIncompativel("x = 1\nx += 0.5\n")

    def test_heranca_ciclica_da_erro_sem_travar(self):
        code = ("import sys; sys.path.insert(0, %r)\nfrom py2ofs import translate_source\n"
                "print(translate_source('class A(B):\\n    pass\\nclass B(A):\\n    pass\\n')[2])") % ROOT
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
        self.assertIn("herança cíclica", r.stdout)

    def test_fatiamento_de_lista_tem_tipo_da_lista(self):
        gt, errors = _infere("xs = [1, 2]\nys = xs[1:]\n")
        self.assertEqual(errors, [])
        self.assertEqual(gt["ys"], ("list", "stone"))

    def test_mod_com_texto_a_esquerda_e_texto(self):
        gt, _ = _infere("x = 1.5\ns = '%.2f' % x\n")
        self.assertEqual(gt["s"], "obsidian")

    def test_max_de_lista_devolve_elemento(self):
        gt, _ = _infere("xs = [1, 2]\nm = max(xs)\n")
        self.assertEqual(gt["m"], "stone")

    def test_append_em_objeto_de_classe_nao_vira_lista(self):
        gt, errors = _infere(
            "class A:\n    def __init__(self):\n        self.v = 1\na = A()\na.append(1)\n")
        self.assertEqual(errors, [])
        self.assertEqual(gt["a"], ("cls", "A"))

    def test_int_vezes_texto_e_texto(self):
        gt, _ = _infere("s = 2 * 'ab'\n")
        self.assertEqual(gt["s"], "obsidian")

    def test_bool_mais_int_e_int(self):
        gt, _ = _infere("t = True + 1\n")
        self.assertEqual(gt["t"], "stone")

    def test_potencia_com_expoente_negativo_e_float(self):
        gt, _ = _infere("p = 2 ** -1\n")
        self.assertEqual(gt["p"], "crystal")

    def test_habit_com_parametro_conflitante_erra(self):
        _, errors = _infere(
            "from abc import ABC, abstractmethod\n"
            "class Forma(ABC):\n    @abstractmethod\n    def area(self, k: int) -> int:\n        pass\n"
            "class Q(Forma):\n    def area(self, k: str) -> int:\n        return 1\n")
        self.assertTrue(any("Q.area" in e and "não casa" in e for e in errors), errors)

    def test_inferencia_nao_convergida_erra(self):
        from unittest import mock
        from py2ofs import Translator
        counter = iter(range(10**6))
        with mock.patch.object(Translator, "snapshot", side_effect=lambda fns: [next(counter)]):
            _, errors = _infere("x = 1\n")
        self.assertTrue(any("não convergiu" in e for e in errors), errors)


class CLI(unittest.TestCase):
    """Linha de comando: saídas, erros limpos e códigos de saída (0 ok, 1 erro de tradução/arquivo, 2 uso)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {
            "main.py": "class A:\n    def __init__(self, n):\n        self.n = n\n",
            "ok.py": "def f(x: int) -> int:\n    return x\nprint(f(1))\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def run_tool(self, script, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, script), *args],
                              capture_output=True, text=True, cwd=self.dir, timeout=60)

    def cli(self, *args):
        return self.run_tool("py2ofs.py", *args)

    def read(self, name):
        with open(os.path.join(self.dir, name), encoding="utf-8") as f:
            return f.read()

    def test_traducao_valida_sai_com_0_e_grava_saida(self):
        from py2ofs import translate_source as ts
        expected, _, _ = ts(self.read("ok.py"))
        out = self.cli("ok.py", "-o", "saida.ofs")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "")
        self.assertEqual(self.read("saida.ofs"), expected)

    def test_traducao_valida_sem_o_escreve_na_saida_padrao(self):
        from py2ofs import translate_source as ts
        expected, _, _ = ts(self.read("ok.py"))
        out = self.cli("ok.py")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, expected)

    def test_erro_de_traducao_sai_com_1_e_nao_grava(self):
        out = self.cli("main.py", "-o", "saida.ofs")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertRegex(out.stderr, r"erro: .*tipo não identificado")
        self.assertEqual(out.stderr.strip().splitlines()[-1], "arquivo não gerado")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "saida.ofs")))

    def test_saida_igual_entrada_recusa_e_nao_sobrescreve(self):
        before = self.read("main.py")
        out = self.cli("main.py", "-o", "main.py")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("a saída não pode ser a própria entrada (main.py)", out.stderr)
        self.assertEqual(self.read("main.py"), before)

    def test_saida_sem_valor_e_erro_de_uso(self):
        out = self.cli("ok.py", "-o")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("erro de uso:", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_sem_argumentos_e_erro_de_uso(self):
        out = self.cli()
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("erro de uso:", out.stderr)

    def test_tipos_invalido_erro_limpo(self):
        _write_tree(self.dir, {
            "malformado.json": "{nao json",
            "lista.json": "[1]",
            "nulo.json": '{"A.__init__.n": null}',
        })
        motivos = {
            "malformado.json": r"erro: --tipos malformado\.json: .+",
            "lista.json": r"erro: --tipos lista\.json: esperado um objeto JSON \{chave: tipo\}",
            "nulo.json": r"erro: --tipos nulo\.json: o valor de 'A\.__init__\.n' deve ser texto, não null",
            "inexistente.json": r"erro: --tipos inexistente\.json: .+",
        }
        for nome, motivo in motivos.items():
            with self.subTest(arquivo=nome):
                out = self.cli("main.py", "--tipos", nome)
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertRegex(out.stderr, motivo)
                self.assertNotIn("Traceback", out.stderr)

    def test_tipos_valido_resolve_traducao(self):
        _write_tree(self.dir, {"t.json": '{"A.__init__.n": "int"}'})
        out = self.cli("main.py", "--tipos", "t.json")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("n: stone", out.stdout)

    def test_listar_tipos_respeita_tipos_e_pasta(self):
        _write_tree(self.dir, {
            "Extra.py": "class Extra:\n    def __init__(self, v):\n        self.v = v\n",
            "t.json": '{"A.__init__.n": "int"}',
        })
        base = json.loads(self.cli("main.py", "--listar-tipos").stdout)
        self.assertIn("A.__init__.n", base)
        self.assertNotIn("Extra.__init__.v", base)
        com = json.loads(self.cli("main.py", "--listar-tipos", "--tipos", "t.json", "--pasta").stdout)
        self.assertNotIn("A.__init__.n", com)
        self.assertIn("Extra.__init__.v", com)

    def test_entrada_inexistente_erro_limpo(self):
        for args in (("nao.py",), ("nao.py", "--listar-tipos")):
            with self.subTest(args=args):
                out = self.cli(*args)
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertRegex(out.stderr, r"^erro: nao\.py: não foi possível ler \(.+\)")
                self.assertNotIn("Traceback", out.stderr)

    def test_uso_invalido_sai_com_2_e_erro_de_traducao_com_1(self):
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.cli("main.py", "--tipos").returncode, 2)
        _write_tree(self.dir, {"bad.py": "class A:\n    def __init__(self, x):\n        self.x = x\n"})
        self.assertEqual(self.cli("bad.py").returncode, 1)

    def test_preencher_o_sem_valor_e_erro_de_uso(self):
        out = self.run_tool("tools/preencher_tipos.py", "main.py", "-o")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_preencher_entrada_inexistente_erro_limpo(self):
        out = self.run_tool("tools/preencher_tipos.py", "nao.py")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_preencher_nao_sobrescreve_tipos_existente(self):
        _write_tree(self.dir, {"tipos.json": '{"revisado": true}\n'})
        out = self.run_tool("tools/preencher_tipos.py", "main.py", "-o", "tipos.json")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("apague", out.stderr)
        self.assertEqual(self.read("tipos.json"), '{"revisado": true}\n')

    def test_preencher_grava_arquivo_novo(self):
        out = self.run_tool("tools/preencher_tipos.py", "main.py", "-o", "novo.json")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("A.__init__.n", json.loads(self.read("novo.json")))


class TiposDesconhecidos(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {"main.py": "class A:\n    def __init__(self, n):\n        self.n = n\nclass B:\n    pass\n"})

    def tearDown(self):
        self._tmp.cleanup()

    def test_nome_que_nao_e_tipo_e_erro_com_chave(self):
        from py2ofs import translate_file
        _, _, errors = translate_file(os.path.join(self.dir, "main.py"), tipos={"A.__init__.n": "tuple"})
        self.assertEqual(errors, [
            "--tipos 'A.__init__.n': 'tuple' não é tipo primitivo, list[...], dict[...] nem classe declarada no projeto"])

    def test_classe_do_projeto_e_aceita(self):
        from py2ofs import translate_file
        _, _, errors = translate_file(os.path.join(self.dir, "main.py"), tipos={"A.__init__.n": "B"})
        self.assertEqual(errors, [])


class FallbackCampos(unittest.TestCase):
    """--tipos preenche campos de objeto (chave "Classe.campo") só onde a inferência não achou tipo."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        # xs começa como lista vazia: sem --tipos o elemento fica sem tipo
        _write_tree(self.dir, {
            "vazio.py": "class A:\n    def __init__(self):\n        self.xs = []\na = A()\nprint(len(a.xs))\n",
            "nome.py": "class A:\n    def __init__(self):\n        self.nome = 'x'\na = A()\nprint(a.nome)\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_sem_fallback_campo_de_lista_vazia_e_erro(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "vazio.py"))
        self.assertIsNone(code)
        self.assertIn("linha 1: tipo não identificado (lista de tipo desconhecido); falta valor ou anotação de origem", errors)

    def test_fallback_preenche_campo_de_lista_vazia(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "vazio.py"), tipos={"A.xs": "list[int]"})
        self.assertEqual(errors, [])
        self.assertIn("xs: Array<stone>", code)

    @requer_ofs
    def test_fallback_preenchido_roda_com_lista_vazia(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "vazio.py"), tipos={"A.xs": "list[int]"})
        self.assertEqual(errors, [])
        path = os.path.join(self.dir, "m.ofs")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        out = subprocess.run([OFS_BIN, "run", path], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout, "0\n")

    def test_fallback_nao_sobrescreve_campo_ja_tipado(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "nome.py"), tipos={"A.nome": "int"})
        self.assertEqual(errors, [])
        self.assertIn("nome: obsidian", code)
        self.assertNotIn("nome: stone", code)

    def test_fallback_incompativel_com_campo_inferido_e_erro(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "vazio.py"), tipos={"A.xs": "int"})
        self.assertIsNone(code)
        self.assertTrue(any(re.search(r"campo 'xs' recebe tipos incompatíveis", e) for e in errors), errors)


class ImportsDeBloco(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {
            "main.py": "def f():\n    from Classes import A\n    import os\n",
            "Classes.py": "class A:\n    pass\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_import_local_em_funcao_avisa(self):
        from py2ofs import load_unit
        unit = load_unit(os.path.join(self.dir, "main.py"))
        msgs = [m for _, m in unit.warnings]
        self.assertEqual(len(msgs), 1, msgs)
        self.assertIn("Classes", msgs[0])
        self.assertIn("dentro de bloco", msgs[0])


class ImportsDePacote(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {
            "main.py": "from pkg import mod\nfrom pkg.a import A\n",
            "pkg/__init__.py": "",
            "pkg/mod.py": "class M:\n    pass\n",
            "pkg/a.py": "from .b import B\nclass A:\n    pass\n",
            "pkg/b.py": "class B:\n    pass\n",
            "pkg/c.py": "from . import x\nfrom .nada import Y\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_from_pacote_importa_submodulo(self):
        from py2ofs import load_unit
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertIn("mod", [n for n, _ in unit.modules])
        self.assertEqual(unit.warnings, [])

    def test_import_relativo_carrega_do_pacote(self):
        from py2ofs import load_unit
        unit = load_unit(os.path.join(self.dir, "main.py"))
        self.assertIn("b", [n for n, _ in unit.modules])
        self.assertEqual(unit.warnings, [])

    def test_import_relativo_nao_seguido_avisa(self):
        from py2ofs import load_unit
        unit = load_unit(os.path.join(self.dir, "pkg", "c.py"))
        msgs = [m for _, m in unit.warnings]
        self.assertTrue(any("'.nada'" in m for m in msgs), msgs)
        self.assertTrue(any("'.'" in m for m in msgs), msgs)


class ColisaoDeNomes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        _write_tree(self.dir, {
            "main.py": "from Classes import Animal\nclass Animal:\n    pass\n",
            "Classes.py": "class Animal:\n    pass\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_definicao_repetida_entre_modulos_e_erro(self):
        from py2ofs import translate_file
        code, _, errors = translate_file(os.path.join(self.dir, "main.py"))
        self.assertIsNone(code)
        self.assertTrue(any("Animal" in e and "Classes" in e for e in errors), errors)


@requer_ofs
class SemanticaExpressoes(unittest.TestCase):
    """Saída do OFS igual à do Python para as correções de expressões."""

    def assertIgualAoPython(self, src, esperado):
        self.assertEqual(_roda_ofs(src), esperado)

    def test_ternario_so_avaliado_se_esquerda_verdadeira(self):
        self.assertIgualAoPython(
            "xs = [1]\ni = 5\nif i < len(xs) and (1 if xs[i] == 3 else 0):\n    print('sim')\nelse:\n    print('nao')\n",
            "nao\n")

    def test_or_devolve_operando_texto(self):
        self.assertIgualAoPython("x = ''\nprint(x or 'anon')\n", "anon\n")

    def test_range_com_passo(self):
        self.assertIgualAoPython("print(f'{len(list(range(0, 10, 2)))}')\n", "5\n")

    def test_chamada_em_comparacao_encadeada_roda_uma_vez(self):
        self.assertIgualAoPython("def f() -> int:\n    return 3\nprint(0 < f() < 5)\n", "True\n")

    def test_floordiv_e_mod_com_negativos(self):
        self.assertIgualAoPython("a = -7\nprint(f'{a // 2} {a % 3}')\n", "-4 2\n")

    def test_potencia_com_expoente_negativo(self):
        self.assertIgualAoPython("print(f'{2 ** -1 == 0.5}')\n", "True\n")

    def test_bool_igual_inteiro_e_aritmetica(self):
        self.assertIgualAoPython("print(f'{1 == True} {True + 1}')\n", "True 2\n")

    def test_str_vezes_int_com_int_na_frente(self):
        self.assertIgualAoPython("print(2 * 'ab')\n", "abab\n")

    def test_max_de_lista(self):
        self.assertIgualAoPython("xs = [1, 5]\nprint(f'{max(xs)}')\n", "5\n")

    def test_fstring_com_inteiro_e_float(self):
        self.assertIgualAoPython("n = 3\nf = 1.5\nprint(f'n={n} f={f}')\n", "n=3 f=1.5\n")

    def test_argumento_nomeado_com_default(self):
        self.assertIgualAoPython(
            "def f(a: int, b: int = 2, c: int = 3) -> int:\n    return a * 100 + b * 10 + c\n"
            "print(f'{f(1, c=5)}')\n", "125\n")

    def test_bool_de_texto_e_lista(self):
        self.assertIgualAoPython("print(f'{bool(\"abc\")} {bool([])}')\n", "True False\n")


class CorrecoesExpressoes(unittest.TestCase):
    """Regressões das correções de expressões (texto do código gerado)."""

    def test_ternario_guardado_pelo_and(self):
        code = body("xs = [1]\ni = 0\nif i < len(xs) and (1 if xs[i] == 3 else 0):\n    print(1)\n")
        acesso = re.search(r"\w+\(xs, i\)", code)  # helper de acesso seguro; nome gerado
        self.assertIsNotNone(acesso, code)
        self.assertLess(code.index("if (tmp_"), acesso.start())

    def test_or_com_texto_nao_emite_ou_logico(self):
        code = body("x = ''\nprint(x or 'anon')\n")
        self.assertNotIn("||", code)
        self.assertIn('"anon"', code)

    def test_list_de_chamada_avalia_uma_vez(self):
        code = body("def f() -> list[int]:\n    return [1]\nprint(len(list(f())))\n")
        self.assertEqual(code.split("main()")[1].count("f()"), 1)

    def test_fatia_de_chamada_avalia_uma_vez(self):
        code = body("def f() -> list[int]:\n    return [1, 2]\nprint(len(f()[1:]))\n")
        self.assertEqual(code.split("main()")[1].count("f()"), 1)

    def test_comparacao_encadeada_avalia_uma_vez(self):
        code = body("def f() -> int:\n    return 3\nprint(0 < f() < 5)\n")
        self.assertEqual(code.split("main()")[1].count("f()"), 1)

    def test_range_passo_nao_emite_range_cru(self):
        code = body("print(len(list(range(0, 10, 2))))\n")
        self.assertNotIn("range(0, 10, 2)", code)
        self.assertRegex(code, r"\w+\(0, 10, 2\)")

    def test_range_sem_argumentos_e_erro_claro(self):
        _, _, errors = tr("print(len(list(range())))\n")
        self.assertTrue(any("range() espera de 1 a 3 argumentos" in e for e in errors), errors)

    def test_argumento_nomeado_preenche_default_na_posicao(self):
        code = body("def f(a: int, b: int = 2, c: int = 3) -> int:\n    return a\nprint(f(1, c=5))\n")
        self.assertIn("f(1, 2, 5)", code)

    def test_argumento_default_nao_literal_e_erro(self):
        _, _, errors = tr("K = 2\ndef f(a: int, b: int = K, c: int = 3) -> int:\n    return a\nprint(f(1, c=5))\n")
        self.assertTrue(any("literal" in e for e in errors), errors)

    def test_fstring_converte_numero(self):
        code = body("n = 3\nf = 1.5\nprint(f'n={n} f={f}')\n")
        self.assertIn("ofs_stone_to_obsidian(n)", code)
        self.assertIn("ofs_crystal_to_obsidian(f)", code)

    def test_bool_de_texto_compara_com_texto_vazio(self):
        code = body("print(bool('abc'))\n")
        self.assertIn('("abc" != "")', code)
        self.assertNotIn('"abc" != 0', code)

    def test_floordiv_e_mod_nao_emitem_operador_cru(self):
        # Python: -7 // 2 == -4 e -7 % 3 == 2; o OFS trunca, então sai helper (E2E em SemanticaExpressoes)
        code = body("a = -7\nprint(a // 2)\nprint(a % 3)\n")
        self.assertNotIn("a // 2", code)
        self.assertNotIn("a % 3", code)
        self.assertRegex(code, r"\w+\(a, 2\)")
        self.assertRegex(code, r"\w+\(a, 3\)")

    def test_potencia_negativa_nao_usa_potencia_inteira(self):
        code = body("print(2 ** -1 == 0.5)\n")
        self.assertNotRegex(code, r"\w+_pow_i\(2, -\(1\)\)")

    def test_potencia_float_base_zero_expoente_negativo_tem_checagem(self):
        code = body("b = 0.0\ne = -1\nprint(b ** e)\n")
        self.assertIn('quake "0 elevado a expoente negativo e divisao por zero"', code)
        self.assertRegex(code, r"vein py2_pow_f\(.*\{\n    if \(\(e < 0\) && \(b == 0\.0\)\)")

    @requer_ofs
    def test_potencia_float_base_zero_expoente_negativo_falha_em_runtime(self):
        code = body("b = 0.0\ne = -1\nprint(b ** e)\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.ofs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            out = subprocess.run([OFS_BIN, "run", path], capture_output=True, text=True, timeout=120)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("0 elevado a expoente negativo e divisao por zero", out.stdout + out.stderr)

    @requer_ofs
    def test_potencia_float_base_dois_expoente_negativo_continua_valida(self):
        code = body("b = 2.0\ne = -1\nprint(b ** e)\n")
        self.assertIn("py2_pow_f(b, e)", code)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.ofs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            chk = subprocess.run([OFS_BIN, "check", path], capture_output=True, text=True, timeout=120)
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
        self.assertEqual(_roda_ofs("b = 2.0\ne = -1\nprint(b ** e)\n"), "0.5\n")

    def test_bool_igual_inteiro_converte_bool(self):
        code = body("print(1 == True)\n")
        self.assertIn("(true as stone)", code)

    def test_bool_mais_inteiro_converte_bool(self):
        code = body("print(True + 1)\n")
        self.assertIn("(true as stone) + 1", code)

    def test_str_vezes_int_com_int_na_frente(self):
        code = body("print(2 * 'ab')\n")
        self.assertRegex(code, r'\w+\("ab", 2\)')

    def test_formatacao_percent_com_float_erro_claro(self):
        _, _, errors = tr("x = 1.5\nprint('%.2f' % x)\n")
        self.assertTrue(any("formatação com %" in e for e in errors), errors)

    def test_max_de_lista_com_um_argumento(self):
        code = body("xs = [1, 5]\nprint(max(xs))\n")
        self.assertRegex(code, r"\w+\(xs\)")


class CorrecoesComandos(unittest.TestCase):
    """Regressões de comandos: for/range, elif com pré-comando, AugAssign, expressão de comando."""

    def test_range_limite_avaliado_uma_vez(self):
        code = body("def f() -> int:\n    xs = [1, 2]\n    for i in range(0, len(xs)):\n        xs.append(1)\n    return len(xs)\n")
        self.assertNotIn("i < ofs_array_len(xs)", code)
        m = re.search(r"forge (tmp_\d+): stone = ofs_array_len\(xs\);", code)
        self.assertIsNotNone(m, code)
        self.assertIn(f"cycle (forge i = 0; i < {m.group(1)}; i++) {{", code)

    def test_reatribuicao_do_alvo_do_for_e_erro_claro(self):
        _, _, errors = tr("def f() -> int:\n    t = 0\n    for i in range(3):\n        i = 10\n        t = t + i\n    return t\n")
        self.assertEqual(errors, ["linha 3: alvo do for 'i' é reatribuído no corpo; o OFS não replica essa semântica"])

    def test_pre_do_elif_fica_dentro_do_ramo_else(self):
        code = body("def f(x: int, d: int) -> int:\n    if x == 1:\n        return 1\n"
                    "    elif (10 // d if d != 0 else 0) > 1:\n        return 2\n    return 3\n")
        self.assertLess(code.index("if (x == 1) {"), code.index("if (d != 0)"))

    def test_augassign_indice_avaliado_uma_vez(self):
        code = body("xs = [0, 0]\ndef idx() -> int:\n    return 0\nxs[idx()] += 1\n")
        self.assertEqual(code.split("core main")[1].count("idx()"), 1)

    def test_expressao_de_comando_ternaria_nao_vira_temporario_solto(self):
        code = body("xs = [1]\nc = True\nxs.append(1) if c else None\nprint(len(xs))\n")
        self.assertNotRegex(code, r"tmp_\d+;")
        self.assertIn("ofs_array_push(xs, 1);", code)


@requer_ofs
class SemanticaComandos(unittest.TestCase):
    """Saída do OFS igual à do Python para as correções de comandos."""

    def test_range_limite_nao_muda_com_o_corpo(self):
        self.assertEqual(_roda_ofs("xs = [1, 2]\nfor i in range(0, len(xs)):\n    if len(xs) < 10:\n        xs.append(1)\nprint(len(xs))\n"), "4\n")

    def test_elif_com_pre_so_roda_no_ramo_certo(self):
        self.assertEqual(_roda_ofs(
            "def side() -> int:\n    print('lado')\n    return 5\n"
            "def f(x: int) -> int:\n    if x == 1:\n        return 1\n"
            "    elif (side() if x > 0 else 0) > 1:\n        return 2\n    return 3\n"
            "print(f(1))\n"), "1\n")

    def test_augassign_indice_chamado_uma_vez(self):
        self.assertEqual(_roda_ofs(
            "xs = [0, 0]\ndef idx() -> int:\n    print('i')\n    return 0\n"
            "xs[idx()] += 1\nprint(xs[0])\n"), "i\n1\n")

    def test_expressao_de_comando_ternaria_executa_o_ramo(self):
        self.assertEqual(_roda_ofs("xs = [1]\nc = True\nxs.append(1) if c else None\nprint(len(xs))\n"), "2\n")


def _cli_py2ofs(cwd, *args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "py2ofs.py"), *args],
                          cwd=cwd, capture_output=True, text=True, timeout=60)


class MensagensRegressao(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_erro_de_sintaxe_nao_mostra_arquivo_temporario(self):
        from py2ofs import translate_source
        _, _, errors = translate_source("def (:\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("<fonte>: linha 1: erro de sintaxe Python"), errors)
        self.assertNotIn("/tmp", errors[0])
        self.assertNotIn(".py", errors[0])

    def test_tipo_desconhecido_em_lista_e_legivel(self):
        from py2ofs import translate_file
        _write_tree(self.dir, {"vazio.py": "class A:\n    def __init__(self):\n        self.xs = []\n"})
        _, _, errors = translate_file(os.path.join(self.dir, "vazio.py"))
        self.assertIn("linha 1: tipo não identificado (lista de tipo desconhecido); falta valor ou anotação de origem", errors)
        self.assertFalse(any("('list'" in e for e in errors), errors)

    def test_tipo_sem_valor_e_legivel(self):
        from py2ofs import translate_source
        _, _, errors = translate_source("class A:\n    def __init__(self, x):\n        self.x = x\n")
        self.assertIn("linha 2: tipo não identificado (desconhecido); falta valor ou anotação de origem", errors)

    def test_saida_em_diretorio_inexistente_e_erro_limpo(self):
        _write_tree(self.dir, {"ok.py": "print(1)\n"})
        out = _cli_py2ofs(self.dir, "ok.py", "-o", os.path.join("nao_existe", "saida.ofs"))
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertRegex(out.stderr, r"^erro: não foi possível gravar nao_existe[/\\]saida\.ofs: .+", out.stderr)

    def test_tipos_malformado_mostra_a_chave(self):
        _write_tree(self.dir, {
            "main.py": "class A:\n    def __init__(self, n):\n        self.n = n\n",
            "t.json": json.dumps({"A.n": "int[]"}),
        })
        out = _cli_py2ofs(self.dir, "main.py", "--tipos", "t.json")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("erro: --tipos: 'A.n': tipo inválido 'int[]'", out.stderr)
        self.assertNotIn("tipo inválido no arquivo de tipos", out.stderr)
        self.assertNotIn("Traceback", out.stderr)


if __name__ == "__main__":
    unittest.main()


class MensagensDeTipo(unittest.TestCase):
    def test_conflito_mostra_nomes_legiveis(self):
        _, _, errors = tr("x = 1\nx = 'a'\n")
        msg = " ".join(errors)
        self.assertIn("inteiro", msg)
        self.assertIn("texto", msg)
        self.assertNotIn("('stone'", msg)
        self.assertNotIn("(('", msg)

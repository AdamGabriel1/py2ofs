"""Preenche o arquivo de tipos (--tipos) com palpites, a partir do uso no código e do nome.

Uso:
    python3 tools/preencher_tipos.py entrada.py [-o tipos.json]

Ordem de decisão para cada chave sem tipo:
1. uso no corpo da função (literal numérico, str, bool, f-string);
2. tabela de nomes comuns no projeto;
3. "str" como último recurso.

Cada palpite vem com a fonte no JSON de saída (chave "_fontes"), para revisão.
"""

import argparse
import ast
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import py2ofs  # noqa: E402

NOMES = {
    "float": {"peso", "altura", "raio_topo", "raio_base", "valor", "preco", "taxa", "taxa_delivery",
              "latitude", "longitude", "percentualImposto", "quilometragem", "novo_preco",
              "valor_add", "incremento", "perimetro", "area", "base", "altura", "capacidade", "a", "b"},
    "int": {"ano", "mes", "dia", "hora", "min", "seg", "numero", "idade", "estoque", "primetro"},
    "bool": {"aposentado", "disponibilidade", "voa", "delivery", "funcionamento", "eparcelado"},
}


def uso_no_corpo(fnode, nome):
    """Tipo sugerido pelo uso do nome dentro da função, ou None."""
    for n in ast.walk(fnode):
        if isinstance(n, ast.BinOp):
            lados = [n.left, n.right]
            if any(isinstance(x, ast.Name) and x.id == nome for x in lados):
                outro = n.right if isinstance(n.left, ast.Name) and n.left.id == nome else n.left
                if isinstance(outro, ast.Constant):
                    if isinstance(outro.value, float):
                        return "float"
                    if isinstance(outro.value, int) and not isinstance(outro.value, bool):
                        return "int"
                    if isinstance(outro.value, str):
                        return "str"
        if isinstance(n, ast.Compare):
            lados = [n.left] + n.comparators
            if any(isinstance(x, ast.Name) and x.id == nome for x in lados):
                for x in lados:
                    if isinstance(x, ast.Constant) and isinstance(x.value, str):
                        return "str"
                    if isinstance(x, ast.Constant) and isinstance(x.value, float):
                        return "float"
                    if isinstance(x, ast.Constant) and isinstance(x.value, int) and not isinstance(x.value, bool):
                        return "int"
        if isinstance(n, ast.FormattedValue) and isinstance(n.value, ast.Name) and n.value.id == nome:
            continue
    return None


def palpite(fnode, nome):
    tipo = uso_no_corpo(fnode, nome) if fnode is not None else None
    if tipo:
        return tipo, "uso no corpo"
    for t, nomes in NOMES.items():
        if nome in nomes:
            return t, "nome"
    return "str", "padrão"


def gerar(entrada):
    unit = py2ofs.load_unit(entrada)
    tr = py2ofs.Translator(unit)
    tr.collect()
    tr.infer()
    chaves = py2ofs.missing_types(entrada)
    tipos, fontes = {}, {}
    for chave in chaves:
        partes = chave.split(".")
        fnode = None
        nome = partes[-1]
        if len(partes) >= 2 and partes[0] in tr.classes and len(partes) == 3:
            fnode = tr.classes[partes[0]].methods.get(partes[1])
            fnode = fnode.node if fnode else None
        elif len(partes) == 2 and partes[0] in tr.funcs:
            fnode = tr.funcs[partes[0]].node
        elif len(partes) == 2 and partes[0] in tr.classes:
            fnode = None
        elif len(partes) == 2:
            fnode = None
        if len(partes) == 2 and partes[0] in tr.classes:
            # campo: tabela de nomes; sem uso de corpo
            tipo, fonte = palpite(None, nome)
        elif len(partes) == 3 and partes[0] in tr.classes:
            tipo, fonte = palpite(fnode, nome)
        else:
            tipo, fonte = palpite(fnode, nome)
        tipos[chave] = tipo
        fontes[chave] = fonte
    return tipos, fontes


def main(argv):
    ap = argparse.ArgumentParser(prog="preencher_tipos.py", description="Palpites para o arquivo --tipos.")
    ap.add_argument("entrada", help="arquivo .py de entrada")
    ap.add_argument("-o", "--saida", help="arquivo JSON de saída (padrão: stdout); não sobrescreve arquivo existente")
    args = ap.parse_args(argv[1:])
    try:
        tipos, fontes = gerar(args.entrada)
    except OSError as e:
        print(f"erro: {args.entrada}: não foi possível ler ({e.strerror})", file=sys.stderr)
        return 1
    except SyntaxError as e:
        print(f"erro: {e.filename}: linha {e.lineno}: erro de sintaxe Python ({e.msg})", file=sys.stderr)
        return 1
    saida = {"_aviso": "palpites: revisar antes de usar", "_fontes": fontes}
    saida.update(tipos)
    texto = json.dumps(saida, ensure_ascii=False, indent=2)
    if args.saida:
        try:
            with open(args.saida, "x", encoding="utf-8") as f:
                f.write(texto + "\n")
        except FileExistsError:
            print(f"erro: {args.saida} já existe; apague-o (se já é um tipos.json revisado) ou escolha outro caminho com -o",
                  file=sys.stderr)
            return 1
    else:
        print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

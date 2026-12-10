# Palpites de tipos (`tipos/`)

Diretório de palpites para `--tipos`: um JSON por script de entrada do POO-IFAMCMA. Cada arquivo cobre os parâmetros e campos que o tradutor não consegue inferir daquele script.

Os palpites são gerados por `tools/preencher_tipos.py` e precisam de revisão manual antes de uso. Cada chave tem a origem em `_fontes` (`uso no corpo`, `nome` ou `padrão`). `padrão` é `str` sem outra pista e é o palpite mais fraco. `_aviso` e `_fontes` são metadados e o tradutor os ignora.

Formato:

- Chaves: `funcao.param`, `Classe.metodo.param`, `Classe.campo` (campo de `self`). Variáveis locais também são aceitas (`funcao.var`, `Classe.metodo.var`), mas o gerador não as produz.
- Valores: nomes de tipo como texto: `int`, `float`, `str`, `bool`, `None`, `list[T]`, `dict[K,V]` ou nome de classe do projeto.

Para traduzir com um deles, revise o arquivo e rode:

```sh
python3 py2ofs.py <entrada.py> --tipos tipos/<arquivo>.json -o saida.ofs
```

Precedência e erros do `--tipos` estão no `README.md` da raiz.

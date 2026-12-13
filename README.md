# py2ofs

Tradutor de Python orientado a objetos para [OFS](https://github.com/Samwns/Obsidian-Fault-Script) (Obsidian Fault Script).

Pesquisa de sintaxe e mapeamento: `docs/pesquisa-sintaxe-ofs.md` (referência histórica).

## Uso

```sh
python3 py2ofs.py entrada.py -o saida.ofs
```

- Avisos vão para stderr e viram comentários `// py2ofs: linha N: ...` no topo do `.ofs`.
- Códigos de saída:
  - `0`: sucesso (arquivo gerado, ou saída em stdout; também `--listar-tipos`).
  - `1`: erro de tradução ou de leitura (erro de sintaxe Python, entrada ou `--tipos` ilegível, `--tipos` inválido). Nenhum arquivo é gerado.
  - `2`: uso inválido da linha de comando (argumento faltando, opção desconhecida, `-o` igual à entrada).
- `--pasta`: inclui também todos os `.py` do diretório da entrada (tradução em conjunto). Nomes de classe ou função de topo iguais em módulos diferentes são erro, porque OFS não tem namespace por módulo. Dentro do mesmo módulo, a última definição vale, com aviso.

Regras de import (valem com ou sem `--pasta`):

1. Import no topo do módulo carrega o arquivo. Import dentro de função ou bloco gera aviso e não é carregado; o uso da função então dá erro.
2. Import de pacote (`from pkg.mod import x`, `pkg/__init__.py`) é procurado na pasta do arquivo que importa e na pasta da entrada.
3. Import relativo (`from .mod import x`) é resolvido a partir da pasta do arquivo que importa; cada ponto extra sobe um diretório.

## Tipos

Os tipos são inferidos no programa inteiro, a partir de literais, chamadas, retornos e atribuições. Anotações são opcionais; quando existem, valem.

| Python | OFS |
|---|---|
| `int`, `float`, `str`, `bool` | `stone`, `crystal`, `obsidian`, `bool` |
| `list[T]` | `Array<T>` |
| `dict[K, V]` | `Map<K, V>` (com `attach {map}`) |
| classe do projeto | `monolith` (campos) + `impl` |
| classe com `ABC` e `@abstractmethod` | `habit` (interface) |

Anotações Python (`x: int`) são opcionais e, quando existem, são usadas. Um parâmetro só é resolvido se houver uma chamada no programa traduzido que informe seu tipo, ou se o tipo estiver no arquivo de tipos. Sem isso, o tradutor recusa o arquivo com `tipo não identificado`.

### Arquivo de tipos (`--tipos`)

Tipos que o código não informa podem ser dados num JSON, sem tocar no código Python:

```sh
python3 py2ofs.py entrada.py --listar-tipos > tipos.json   # modelo com as chaves em branco
python3 py2ofs.py entrada.py --tipos tipos.json -o saida.ofs
```

`--listar-tipos` lista só parâmetros e campos sem tipo. Variáveis locais precisam ser acrescentadas à mão.

Chaves:

- `Classe.campo` (campo de `self`);
- `Classe.metodo.parametro` e `Classe.metodo.variavel`;
- `funcao.parametro` e `funcao.variavel`.

Valores (texto): `int`, `float`, `str`, `bool`, `None`, `list[T]`, `dict[K,V]` ou nome de classe do projeto. Chaves que começam com `_` são metadados e são ignoradas.

Erros (saem com código 1):

- `erro: --tipos <arquivo>: ...` para arquivo inexistente, JSON malformado, raiz que não é objeto, ou valor que não é texto (número, `null`, lista).
- `erro: --tipos '<chave>': 'Nome' não é tipo primitivo, list[...], dict[...] nem classe declarada no projeto`, para nome de tipo desconhecido.
- `erro: tipo inválido no arquivo de tipos: <texto>` para texto mal formado (ex.: `int[]`). Esta mensagem não traz a chave.

Precedência: a inferência tem prioridade. O valor do arquivo só entra onde a inferência não achou tipo, e em campo com tipo parcial (ex.: `list` com elemento desconhecido), que é substituído inteiro. Um campo já inferido como `int` ignora `"str"` no arquivo.

Chaves que não correspondem a nada no código, ou que a inferência já resolveu, são ignoradas sem aviso. Variável local com tipo parcial (ex.: `v = []`) não é completada pelo arquivo e continua dando `tipo não identificado`.

## Classes e herança

- `__init__` vira `_init` (método) e `new(...)` cria o objeto, inicializa listas e dicionários e chama `_init`.
- Herança simples é achatada: a subclasse recebe os campos e os métodos do ancestral. O método do ancestral fica disponível como `m__Ancestral`, e `super().m()` chama essa cópia.
- Classe abstrata (`ABC` com `@abstractmethod`) vira `habit` com todos os métodos da classe. Cada concreta gera `impl Habit for Classe`.
- Valores de classe concreta que entram em tipo habit passam por uma variável tipada como o habit (exigência da vtable do OFS).
- Chamada sobre tipo concreto cujo método é sobrescrito numa subclasse vira erro: OFS despacha estaticamente e o resultado seria diferente do Python. Use uma classe abstrata.

## Construções traduzidas

`if`/`elif`/`else`, `while`, `for` em `range` (passo constante positivo) e em coleções, `break`, `continue`, `return`, `print`, `input` (vira `etch`/`etch_stone`), f-strings (concatenação), `try`/`except` com um handler (`seismic`/`catch`), `raise` (`quake` com texto), `assert`, `match` com literais e `_` (`assay`, um braço por alternativa), ternário (vira `if` com variável temporária), `in` para str, lista de primitivos e dict, dicionário (`set`, `get`, `[]`), fatiamento simples de str e lista de primitivos, `str * n` (vira `py2_repeat`), potência inteira (`py2_pow_i`), `abs`, `min`, `max`, `int`/`float`/`str`/`len`/`bool`, `list.append`, `list.pop`, `list.remove` e `list.index` (lista de primitivos), argumentos nomeados, valores padrão literais, desempacotamento de tupla literal.

## Recusado (erro)

- Herança múltipla, `metaclass=`, decorators (exceto `@abstractmethod`), métodos mágicos, atributos de classe.
- Sobrecarga de método (nome repetido na mesma classe).
- `*args`, `**kwargs`, parâmetros só-posicionais, valores padrão não literais.
- Fatiamento com passo (`s[::2]`), comprehensions, lambda, funções aninhadas, `global`, `with`, `yield`, `async`, `del` fora de item de dicionário.
- `print` com `sep=`, e `end=` fora do caso suportado; `%` com float; `//` com float.
- `str.join`, `str.split` e a maioria dos outros métodos de biblioteca padrão.
- Tupla fora de atribuição literal, `isinstance`, `property`, `bin`/`hex`/`oct`.

## Limites conhecidos

- Divisão `/` sempre gera `crystal`, como no Python 3. `//` com inteiros usa `py2_floordiv_stone`, que arredonda para baixo como o Python (`-7 // 2 == -4`).
- `print` com vários argumentos junta com espaço, porque `echo` não põe separador.
- Ternário na condição de `while` e no iterável de `for` é recusado (o tradutor não tem onde colocar o `if` temporário). Ternário no corpo do `while` é aceito.
- Ternário dentro de `and`/`or` é avaliado antes do comando, sem curto-circuito.
- Variável global do módulo principal não pode ser usada dentro de função.
- Exceção vira texto: a classe da exceção se perde.

## Bug do compilador OFS encontrado

Reproduzido e localizado. `ofs build` (nativo, LLVM) falha com `use of undefined value '@__ofs_err_pending'` quando o programa chama um método de um `habit` e não contém nenhum `throw`. Não depende de array: a chamada direta `t.area()` também falha. `ofs run` executa o mesmo programa corretamente, e os testes de ponta a ponta usam `ofs run`.

Reprodução mínima, escrita direto em OFS (sem tradutor), salva como `a.ofs`:

```ofs
habit Forma {
    vein area(self) -> stone;
}

monolith Quad {
    lado: stone
}

impl Quad {
    vein new(lado: stone) -> Quad {
        forge obj: Quad;
        obj.lado = lado;
        return obj;
    }
}

impl Forma for Quad {
    vein area(self) -> stone {
        return self.lado;
    }
}

core main() {
    forge t: Forma = Quad.new(4);
    echo(t.area());
}
```

- `ofs build a.ofs -o a` sai com código 1 e o erro acima.
- `ofs run a.ofs` imprime `4`.
- Causa provável (leitura do código-fonte do compilador, `ofs/ofscc/llvmgen.ofs`, não confirmada por patch): o despacho de chamadas de `habit` (`__habit_call`, linhas ~5323 e ~5330) chama `emit_throw_check()` sem checar `_throw_used`. Esse teste lê `@__ofs_err_pending`, que só é declarado quando o programa tem `throw` (linhas ~3305 e ~2616). Sem o `throw`, o global não existe e o `build` falha. Uma correção provável é proteger essas duas chamadas com `if (_throw_used)`, como já fazem outros pontos do mesmo arquivo; isso ainda precisa ser testado.
- O exemplo `exemplos/abstratas.ofs` falha no `build` pelo mesmo motivo, e o `ofs run` dele confere com `exemplos/abstratas.saida`.

Versão do compilador usada na reprodução: `ofs` 3.0.13 (`/usr/bin/ofs`).

## Testes

```sh
python3 -m unittest discover -s tests -v
```

- Testes unitários: construções, erros esperados e inferência.
- Ponta a ponta: `exemplos/animais.py` e `exemplos/abstratas.py` são traduzidos, executados com `ofs run` e comparados com a saída `.saida`. Sem o compilador OFS, esses dois testes são pulados.

## Exemplos

- `exemplos/animais.py`: classes, `while`, `range`, `if`/`elif`.
- `exemplos/abstratas.py`: ABC com `@abstractmethod`, herança com `super()`, lista de objetos com despacho dinâmico.
- `exemplos/entrada.py`: `input` e `int(input(...))`.

## Estado da tradução do POO-IFAMCMA

Medição de 2026-12-09, feita sobre o working tree atual deste repositório (ainda sem commits, sem tag de versão).

- Corpus: POO-IFAMCMA, mantido fora deste repositório. Não está versionado aqui, então estes números não são reproduzíveis a partir deste repo.
- Scripts de entrada (com código de módulo): 93.
- Traduzem com o arquivo `tipos/` preenchido: 41 de 93.
- Traduzem sem `--tipos`: 37 de 93.

Os números de rodadas anteriores (39 e 35) não valem mais e não são comparáveis a estes.

Erros que o tradutor recusa de propósito, encontrados no corpus: classe redefinida no mesmo arquivo com assinatura diferente (`3/All/All.py`, `Cliente`). O Python também falharia nessa chamada.

Erros de sintaxe Python também são erro de tradução: três arquivos do corpus não são Python válido (`IndentationError`).

Módulo de datas (`1/Classes/Datas_Gerencimento`): `Calendario/Calendario.py` e `Calendario/main.py` não traduzem por dois limites da linguagem OFS: retorno de tupla (`return ano, mes, dia`) e `with open(...)` sem tradução mapeada.

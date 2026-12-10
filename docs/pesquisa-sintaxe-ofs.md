# Pesquisa: como a OFS expressa conceitos de POO (alvo do tradutor Python → OFS)

> **Referência histórica.** Este documento foi escrito contra o compilador `ofs` v3.0.0 numa máquina local, com caminhos (`/home/atendimento3/...`, `ofs-libs/...`) que não existem neste ambiente. Não foi reexecutado na revisão de 2026-12-09. Use como registro da pesquisa, não como verificação da versão atual do OFS.

Versão testada: compilador `ofs` v3.0.0 (`/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/dist/ofs`). Fontes: `docs/LANGUAGE_REFERENCE.md`, `ofs/stdlib/`, `ofs/tests/regress/`, `ofs/examples/`, e os pacotes `ofs-libs/pacotes/{heap,semver,lru,compressao}`.

Legenda de confiança:
- **[V]** verificado por execução do compilador local (probes fora do repositório).
- **[D]** afirmado na documentação ou no código, não executado.
- **[NV]** não verificado.

---

## 0. Correção sobre os nomes citados

`stone`, `crystal`, `obsidian` e `fracture` **não são construções de classe**:

| Nome | O que é | Fonte |
|---|---|---|
| `stone` | inteiro de 64 bits (sinônimo `ingot`) | referência §2 |
| `crystal` | ponto flutuante f64 | §2 |
| `obsidian` | string (sinônimo `rune`) | §2 |
| `fracture` | bloco para operações com ponteiros | §1, §12 |
| `monolith` | **o único agregado** (registro com campos) | §5 |

Não existe `class`. A orientação a objetos é montada com `monolith` (dados) + `impl` (métodos) + `habit` (interface).

---

## 1. Classe, campos, métodos

### Campos: `monolith` [V][D]
```ofs
monolith Animal {
    nome: obsidian
    patas: stone
}
```
Campos podem estar na mesma linha, separados por espaço: `monolith Semver { ok: bool  major: stone }` (`ofs-libs/pacotes/semver/lib/semver.ofs`).

- Campo de outro `monolith` é referência. `forge c: Corpo` cria o sub-objeto zerado (referência §5).
- Campo não declarado é `[ERRO DE TIPO]` (§5).
- Escalares zeram em `forge x: Animal;`, mas **campos `Array<T>` ficam nulos**. `forge m: Map<K,V>;` seguido de `m.set(...)` dá `ofs: indice 0 fora do limite do array (tamanho 0)` [V]. Por isso o padrão é construtor.

### Métodos: `impl` [V][D]
```ofs
impl Animal {
    vein falar(self) -> obsidian {
        return self.nome + " faz som";
    }
}
```
- `self` sem tipo dentro de `impl` é inferido (`ofs/bootstrap/parser.ofs:1382`). `self: Animal` explícito também funciona (`ofs/tests/regress/impl_method_call.ofs`).
- `a.falar()` vira `Animal__falar(a)` (comentário em `impl_method_call.ofs`).

### Construtor: convenção `vein new` [V]
Não há sintaxe de construtor. O código real usa `vein new` dentro de `impl` ou de `namespace`:
```ofs
impl Animal {
    vein new(nome: obsidian) -> Animal {
        forge a: Animal;
        a.nome = nome;
        a.patas = 4;
        return a;
    }
}
core main() {
    forge a = Animal.new("Rex");   // verificado: imprime "Rex faz som"
}
```
Duas convenções existem no código: `Tipo.new(...)` dentro de `impl` (verificado acima) e `namespace tipo { vein new<T>(...) }` chamado como `tipo.new<T>(...)` (`stdlib/map.ofs` e `stdlib/conduit.ofs`; `map.new<obsidian, stone>()` verificado com `attach {map}`).

### `self` / `this`
- `self` é só um nome de parâmetro. Não existe `this`.

### Atributos de classe / estáticos
- Não há campo de classe. Globais ficam fora do `monolith`. Agrupamento por `namespace` [D].

### Herança
- **Não existe.** Não há `extends`/`inherit` na tabela de palavras reservadas (§1) e não encontrei uso em docs ou pacotes [D]. Reuso é por composição (campo `monolith` dentro de outro).

### Interface: `habit` [V][D]
```ofs
habit Forma {
    vein nome(self) -> obsidian
    vein area(self) -> crystal
}
impl Forma for Rect { ... }
```
- Despacho dinâmico (`Array<Forma>`, parâmetro `Forma`, vtable) e estático (`vein f<T: Forma>(x: T)`), em `ofs/tests/regress/w3_habit.ofs` e referência §5.
- Implementação incompleta é erro de compilação [D].

### Visibilidade
- **Não existe** `private`/`public`. Campos são todos acessíveis [D]. Convenção: prefixo `_` em campos internos (`_keys`, `_st` em `map.ofs` e `conduit.ofs`), sem enforcement [D].
- `stratum`/`claim` (referência §12, ~linha 1622) são permissões de módulo (acesso a `rift`, `abyss`), não visibilidade de membro [D]. Li só o começo da seção: **[NV]** se afeta campos.

### Polimorfismo
- Por `habit` (acima). Sem polimorfismo por herança.
- Valores de `vein` são polimórficos por assinatura exata (§4).

### Genéricos
- `monolith Caixa<T>`, `impl Caixa<T>`, `vein id<T>(x: T)`, monomorfizados (§5; `map.ofs` e `conduit.ofs` usam). Limite de 64 instâncias por genérico [D].
- `ofs-libs/pacotes/heap/lib/heap.ofs` diz "Sem genericos ainda". Está desatualizado frente à referência e ao `map.ofs`.

---

## 2. Sintaxe básica

| Item | Sintaxe OFS | Status |
|---|---|---|
| Entrada do programa | `core main() { ... }` (obrigatório) | [V] |
| Comentário | `// linha`, `/* bloco */` | [D] |
| Fim de instrução | `;` é o padrão. Sem `;` o compilador **escreve o `;` no arquivo** e avisa. `OFS_SEMI=off` desliga. | [D] |
| Variável | `fog x = 10;` (inferência) ou `fog x: stone = 10;`. `forge` é a forma longa. | [V] |
| Constante | `bast LIMITE: stone = 10;` (`const` também) | [D] |
| Tipos | `stone` (int64), `crystal` (f64), `obsidian` (str), `bool`/`molten`, `u8`/`glyph`, `f32`/`flux`, `void`/`dull` | [D] |
| Função | `vein soma(a: stone, b: stone = 2) -> stone { return a + b; }`. Sem `->` o retorno é `void`. Padrão só literal, no fim. | [V][D] |
| Lambda / closure | `geode (x: stone) -> stone { return x + k; }`, expressão, captura por **valor** | [D] |
| Função como valor | nome de `vein` tem tipo `vein(stone) -> stone` | [D] |
| if / else | `if (c) { ... } else if (d) { ... } else { ... }` | [D] |
| while | `while (c) { ... }` | [V] |
| for C-like | `cycle (forge i = 0; i < 10; i++) { ... }` | [V] |
| for em coleção | `cycle (x in arr) { ... }` | [V] |
| range | não existe. Use `cycle` C-like. | [V] |
| break / continue | `break` ou `shatter`; `continue` ou `erode` | [V] |
| match | `assay (x) { 200 => { ... } _ => { ... } }` (`match` também). `assay` **não** é `assert`. | [V] |
| Lista | `fog xs = [1, 2, 3];` vira `Array<stone>`. `xs[i]` com checagem de limite. | [V] |
| Adicionar / remover | `ofs_array_push(xs, v)`, `ofs_array_pop(xs)`. `xs.push` **não existe**. | [V] |
| Tamanho de lista | `ofs_array_len(xs)`. `len(x)` **não existe**. | [V] |
| Lista vazia | `forge xs: Array<stone> = [];` (tipo obrigatório) | [D] |
| Dicionário | `attach {map}`; `forge m = map.new<obsidian, stone>();`; `m.set(k, v)`, `m.get_or(k, fallback)`, `m.has(k)`, `m.remove(k)`, `m.len()`, `m.keys()`, `m.values()` | [V] (set, get_or, has) |
| Literal de dicionário | não existe | [D] |
| String | `"texto"`; `+` concatena; `==` compara conteúdo | [V] |
| Tamanho de string | `ofs_str_len(s)` (bytes) | [V] |
| Caractere / substring | `ofs_str_char_at(s, i)` (código como `stone`); `ofs_str_substr(s, ini, n)` | [V] |
| Contém | `ofs_str_contains(s, "x")` | [V] |
| Conversão | `"n=" + 5` dá `"n=5"`; `ofs_stone_to_obsidian(7)`; `ofs_obsidian_to_stone("42")`; `x as crystal` | [V] |
| Impressão | `echo(a, b, ...)`: sem separador, com quebra de linha no fim | [V] |
| Entrada | `attach {io}`; `forge s = etch("Nome: ");` (Enter vazio dá fallback); `etch_stone("Idade: ")` repete até ser inteiro; `etch_crystal`. Testado com `ofs build`: "Nome: ola Ana", "Idade: 42". Com `ofs run` falhou (`undefined reference to 'echo_obsidian_nn'`). | [V] |
| f-string | não existe | [D] |
| Erro | `quake "msg";` ou `throw "msg";`; `seismic { ... } catch (e: rune) { ... }` (`tremor` também). `catch` só aceita `obsidian`. Sem `catch` o programa sai com código 1. | [V] |
| Erro como valor | `expr?` com `strata` de resultado (§8) | [D] |
| Limpeza | `seal { ... }` / `anchor { ... }` roda na saída do escopo; `return`/`throw` proibidos dentro | [D] |
| Import | `attach {modulo}` ou `attach {F:arquivo.ofs}` (§10) | [D] |
| Namespace | `namespace nome { vein f() {...} }`, chamada `nome.f()` | [D] (usado em pacotes) |
| Enum | `strata Status { Idle, Running, Failed(stone) }`, casada com `assay` | [D] |
| Booleanos / nulo | `true`, `false`, `null`; `&&`, `||`, `!` | [V] |
| Potência `**` | não está na tabela de operadores | [D] |
| Divisão | `/` entre inteiros é inteira; por zero é erro fatal | [D] |

---

## 3. O que NÃO existe e alternativa idiomática

| Recurso | Em OFS | Evidência |
|---|---|---|
| Sobrecarga | **Não existe.** Nome duplicado passa no `check` sem erro, e a chamada escolhe errado: `dobro(x: stone)` e `dobro(x: obsidian)`, com `echo(dobro(5))`, imprime `0` (esperado `10`). Use nomes diferentes. | [V] |
| Genéricos | Existem: `<T>` em `monolith`, `vein` e `impl` | §5 [D] |
| Herança | Não existe. Use composição (campo do outro tipo) e `habit`. | §5 [D] |
| Interface | `habit` + `impl Habit for T` | `w3_habit.ofs` [V] |
| Exceções tipadas | Não. `throw`/`quake` carrega só texto. Pacotes usam `monolith` com flag `ok` (`HeapTopo`, `Semver`, `CsvRes`, `JwtRes`). `compressao/lib/inflate.ofs` diz "sem throw". | `heap.ofs`, `semver.ofs`, `inflate.ofs:11` [V][D] |
| Decorators | Não encontrado | [D] |
| Closures | **Existem**: `geode`, com captura por valor. Atribuir a uma captura é erro de compilação. | §4 [D] |
| `__init__`, `__str__`, operadores sobrecarregados | Não existem. Use `vein new`, função de conversão e `+`/`==` só em primitivos. | [D] |
| `@property` | Não existe. Campo acessado direto. | [D] |
| Argumento nomeado, `*args`, `**kwargs` | Não encontrado | [D] |
| Tupla / retorno múltiplo | Não encontrado. Use `monolith` (como `heap` e `semver`). | [NV] |
| Dicionário literal `{}` | Não. Use `map.new<K,V>()`. | [D] |
| f-string / `%` / `format` | Não. Use `+` e `ofs_*_to_obsidian`. | [D] |
| `print(x, end="")` | Não. `echo` sempre quebra linha. | [D] |
| `range(n)` | Não. Use `cycle` C-like. | [V] |
| `with`, `yield`, `async` | Não encontrado. Concorrência: `plume(geode () -> void { ... })` e `conduit` (`stdlib/conduit.ofs`). | [D] |
| `try/finally` | Parcial, via `seal`/`anchor`. | §8 [D] |
| `global` / `nonlocal` | Não necessário. `geode` captura por cópia; globais são lidos direto. | [D] |
| `assert` | Não existe. `assay` é `match`. | [V] |
| `is None` | Use `== null`. | [D] |
| Inteiro de precisão arbitrária | Não. `stone` é i64 e **estoura em silêncio**. | §2 [D] |
| Coleção heterogênea | Não. `Array<T>` tem um tipo só. | §2 [D] |

---

## 4. Tabela de mapeamento proposto Python → OFS

| Python | OFS proposto | Status |
|---|---|---|
| `class A:` | `monolith A { campos }` + `impl A { ... }` | [V] |
| `def __init__(self, x)` | `impl A { vein new(x: T) -> A { forge a: A; a.x = x; return a; } }` | [V] |
| `a = A(3)` | `forge a = A.new(3);` | [V] |
| `self.x` | `self.x` | [V] |
| `self.x = v` | `self.x = v;` | [V] |
| `def m(self, y):` | `impl A { vein m(self, y: T) -> R { ... } }` | [V] |
| `obj.m(y)` | `obj.m(y)` (vira `A__m(obj, y)`) | [V] |
| `class B(A)` | **Sem equivalente.** Copie campos e métodos, ou use composição com campo `a: A` e métodos que delegam. | [D] |
| `super().m()` | Sem equivalente. Chame `A__m(self)` ou o método do campo. | [D] |
| `isinstance` | Sem equivalente. Use `habit` ou `strata`. | [D] |
| `if c: ... elif d: ... else:` | `if (c) { ... } else if (d) { ... } else { ... }` | [D] |
| `while c:` | `while (c) { ... }` | [V] |
| `for i in range(a, b):` | `cycle (forge i = a; i < b; i++) { ... }` | [V] |
| `for x in lista:` | `cycle (x in lista) { ... }` | [V] |
| `lista = [1, 2]` | `fog lista = [1, 2];` | [V] |
| `lista.append(v)` | `ofs_array_push(lista, v);` | [V] |
| `len(lista)` | `ofs_array_len(lista)` | [V] |
| `lista[i]` | `lista[i]` (com checagem de limite) | [V] |
| `d = {}` / `d[k] = v` | `forge d = map.new<obsidian, stone>();` / `d.set(k, v);` | [V] |
| `d.get(k, x)` | `d.get_or(k, x)` | [V] |
| `k in d` | `d.has(k)` | [V] |
| `print(a, b)` | `echo(a, b);` (sem espaço entre os argumentos) | [V] |
| `input(msg)` | `attach {io}` e `forge s = etch(msg);` | [V] (build; `ofs run` falhou) |
| `f"x={x}"` | `"x=" + x` (converte `stone`, `crystal`, `bool`) | [V] |
| `return x` | `return x;` | [V] |
| `def f(x=2):` | `vein f(x: stone = 2) -> stone { ... }` (padrão só literal, no fim) | [D] |
| `def f(x):` (sem tipo) | Não existe. Tipar: `vein f(x: stone)`. | [V] |
| `None` / `True` / `False` | `null` / `true` / `false` | [V/D] |
| `x // y`, `x % y` | `x / y`, `x % y` (inteiros) | [D] |
| `x / y` (float) | `(x as crystal) / (y as crystal)` | [V] |
| `x ** y` | Sem operador. Função própria. | [D] |
| `try: ... except E as e:` | `seismic { ... } catch (e: rune) { ... }` (só texto) | [V] |
| `raise E("msg")` | `quake "msg";` | [V] |
| `import m` / `from m import f` | `attach {m}`; use `namespace` para `m.f` | [D] |

---

## 5. Construções Python sem equivalente seguro (avisos para o tradutor)

Cada item deve gerar aviso `[py2ofs]` com linha e sugestão.

1. **Herança (`class B(A)`) e herança múltipla**: sem equivalente. Sugerir composição.
2. **`super()`**: idem.
3. **Sobrecarga por nome** (dois `def` com o mesmo nome): OFS aceita e escolhe errado (verificado). Recusar ou renomear.
4. **Tipagem dinâmica** (`def f(x)` sem tipo, variável que muda de tipo): OFS exige tipo estático. Inferir ou recusar.
5. **Listas heterogêneas ou com `None`**: `Array<T>` é homogêneo.
6. **`int` ilimitado**: `stone` é i64 e estoura em silêncio. Avisar em potências e acumuladores.
7. **Divisão de inteiros com negativos**: OFS trunca para zero, Python arredonda para baixo. [NV: não testei negativos]
8. **Exceções com classe própria**: só texto. Avisar.
9. **`with`**: não existe. `try/finally` só parcial via `seal`.
10. **`yield`, `async`/`await`**: sem equivalente direto.
11. **Comprehensions** (lista, dicionário, conjunto): sem sintaxe. Expandir em `cycle` ou avisar.
12. **Slices** (`xs[1:3]`): sem sintaxe [NV]. Usar `ofs_array_*` ou laço.
13. **Argumentos nomeados, `*args`, `**kwargs`**: não encontrados. Avisar.
14. **Literal `{}` de dicionário e `set`**: sem literal. `set` não verificado [NV].
15. **Tuplas e desempacotamento** (`a, b = f()`): [NV]. Avisar ou usar `monolith`.
16. **Decorators (`@`)**: não existem. Avisar.
17. **`@property` e métodos mágicos** (`__str__`, `__eq__`, `__len__`, `__add__`): não existem. Avisar.
18. **Reatribuir variável capturada** (`global`/`nonlocal`): `geode` captura por cópia e a atribuição é erro de compilação. Avisar.
19. **Cópia rasa de `monolith` em `Array`**: ler `a[i]` copia escalares, e `a[i].campo = v` não grava de volta. Python grava. Avisar.
20. **Default mutável em argumento** (`def f(x=[])`): OFS aceita só literais simples. Avisar.
21. **`is`, `is not`, comparação encadeada** (`a < b < c`): `is` não existe. Encadeada [NV].
22. **`assert`**: não há. Traduzir para `if (!cond) { quake "..."; }` com aviso.
23. **`print` com `end=`/`sep=`**: `echo` sempre quebra linha. Avisar.
24. **`input()` seguido de `int(...)`**: `etch_stone` repete até ser válido, diferente de um erro. Avisar.
25. **Strings com Unicode**: `ofs_str_len` conta bytes, e o índice não é por caractere. Avisar.
26. **Divisão por zero**: erro fatal, sem `except` correspondente fora de `seismic`. Avisar.

---

## 6. Incertezas e itens não verificados

- **[NV]** visibilidade e permissões via `stratum`/`claim` (referência §12, ~linha 1622): li só o início.
- **[NV]** `mine (item in iterável)`, palavra reservada na lista de §1: não testei.
- **[NV]** `geode` e `seismic`/`catch` dentro de métodos de `impl`: a documentação diz que vale; não rodei.
- **[NV]** tuplas, slices, `set`, comparação encadeada, divisão com negativos.
- **[NV]** `ofs run` com `attach {io}` falhou com `undefined reference to 'echo_obsidian_nn'`, mas `ofs build` funcionou. Não investiguei se é bug do interpretador.
- **[NV]** a sobrecarga silenciosa: confirmei só o resultado de `run` (`0`). Não sei se o `check` deveria acusar.
- **[D]** a segunda convenção de `new` (`namespace` + `tipo.new<T>`) é a do código real; não sei qual é a recomendada.
- **Discrepância**: `heap/README` diz "sem genéricos"; a referência e `map.ofs` usam genéricos. Adotei o comportamento da referência.
- **Efeito colateral dos probes**: `ofs run` reescreve arquivos sem `;`. Todos os probes foram criados num diretório temporário de sessão e não tocaram arquivos existentes.
- Nenhum arquivo do `Obsidian-Fault-Script` nem de `ofs-libs` foi alterado.

---

## 7. Arquivos lidos

- `/home/atendimento3/Projetos/Obsidian-Fault-Script/docs/LANGUAGE_REFERENCE.md` (trechos: 1-520, 607-1100, 1098-1160, 1622-1632, 1699-1860)
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/stdlib/map.ofs` (1-80, 140-150)
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/stdlib/conduit.ofs` (1-145)
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/stdlib/io.ofs`
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/stdlib/string.ofs`
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/stdlib/runtime/input.ofs`
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/tests/regress/impl_method_call.ofs`
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/tests/regress/w3_habit.ofs` (1-60)
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/examples/monolith_advanced.ofs`
- `/home/atendimento3/Projetos/Obsidian-Fault-Script/ofs/bootstrap/parser.ofs` (linha 1382, por grep)
- `/home/atendimento3/Projetos/ofs-libs/pacotes/heap/lib/heap.ofs`
- `/home/atendimento3/Projetos/ofs-libs/pacotes/semver/lib/semver.ofs` (1-70)
- `/home/atendimento3/Projetos/ofs-libs/pacotes/lru/lib/lru.ofs` (1-60)
- `/home/atendimento3/Projetos/ofs-libs/pacotes/compressao/lib/inflate.ofs` (por grep)

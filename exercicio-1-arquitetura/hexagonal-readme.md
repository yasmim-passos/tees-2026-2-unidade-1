# Hexagonal (Ports & Adapters) — BibliotecaES

Documentação da entrega **Hexagonal**, a segunda arquitetura (extra) da Atividade 01. Pasta: `projeto-es-biblioteca-2025-hexagonal/Codigo2025/Biblioteca/`.

A arquitetura original, a justificativa da escolha e o comparativo com a Clean estão no [`README.md`](README.md). A entrega principal está em [`clean-readme.md`](clean-readme.md).

---

## 1. Escopo — uma fatia vertical

Conforme o slide *"O ESCOPO É UMA FATIA VERTICAL"*: não migramos o sistema inteiro.

**Dentro do escopo** — agregado `Autor`, de ponta a ponta:

```
AutoresController (API)          ─┐
AutorController (Web)            ─┴→ IAutorService (porta de entrada)
                                        → AutorService (hexágono, regra de negócio)
                                            → IAutorRepositorioPort (porta de saída)
                                                → AutorRepositorioEF (adaptador, EF + MySQL)
                                                → AutorRepositorioEmMemoria (adaptador, testes)
```

**Fora do escopo, e por quê:**

| Item | Situação |
|---|---|
| `Editora`, `Livro`, `ItemAcervo`, `Pessoa`, `Emprestimo`, `Devolucao`, `Doacao` | permanecem no projeto `Service` legado, acessando o contexto diretamente |
| Identity / autenticação | muda de projeto (sai do `Core`), não muda de arquitetura |
| Views `.cshtml`, `Util`, AutoMapper, `BibliotecaWebTests` | intocados |
| Banco, migrations, `appsettings.json` | intocados |
| Estilo externo (monolito) | intocado — é a pergunta do encontro 01 |

---

## 2. A porta e o adaptador

### 2.1 A porta de persistência, declarada no domínio

`Core/Ports/Saida/IAutorRepositorioPort.cs` — projeto `Core`, que após a adaptação **não referencia nenhum projeto e nenhum pacote NuGet**.

```csharp
namespace Core.Ports.Saida;

public interface IAutorRepositorioPort
{
    uint Create(Autor autor);
    void Edit(Autor autor);
    void Delete(uint id);
    Autor? Get(uint id);
    IEnumerable<Autor> GetAll();
    IEnumerable<AutorDto> GetByNome(string nome);
    DatatableResponse<Autor> GetDataPage(DatatableRequest request);
}
```

**Porta mínima, por decisão.** A porta declara **apenas os 7 métodos que `IAutorService` expõe** — não os 11 métodos públicos da classe `AutorService` original. Os outros quatro (`GetAllOrderByNome`, `GetCountAutores`, `GetByName`, `GetOrderByDescending`) não são chamados por nenhum controller, view ou teste do projeto, e não migraram. O princípio: **a porta declara o que o domínio precisa, não o que o banco sabe fazer.** A entrega Clean do grupo tomou a decisão oposta e levou os 11 — o contraste está na seção 7 do [`README.md`](README.md).

### 2.2 O adaptador com Entity Framework, fora do domínio

`Adapters/Persistencia/EntityFramework/AutorRepositorioEF.cs` — projeto `Adapters`, que concentra os pacotes `MySql.EntityFrameworkCore` e `Microsoft.EntityFrameworkCore.*` e referencia `Core`.

As queries LINQ vêm **copiadas** do `AutorService` original, sem alteração de comportamento. As validações de regra de negócio **não** vêm junto: elas ficam no hexágono.

### 2.3 O segundo adaptador da mesma porta

`ServiceTests/Fakes/AutorRepositorioEmMemoria.cs` — implementação sobre `List<Autor>`, **sem nenhum `using` de Entity Framework**. É o que torna a regra de negócio testável sem banco.

---

## 3. Distribuição das responsabilidades

| Projeto | Papel | Responsabilidade | Depende de |
|---|---|---|---|
| `Core` | **hexágono — domínio** | entidades, DTOs, `ServiceException`, porta de entrada, porta de saída | nada |
| `Application` | **hexágono — aplicação** | orquestra o caso de uso e aplica a regra de negócio (ano de nascimento) | `Core` |
| `Adapters` | **adaptador de saída** | `BibliotecaContext`, mapeamento relacional, queries LINQ, Identity | `Core`, EF, MySQL |
| `BibliotecaAPI` | **adaptador de entrada** | HTTP/REST, Swagger, AutoMapper, filtros de exceção, **composition root** | todos |
| `BibliotecaWeb` | **adaptador de entrada** | MVC, Razor, Identity, **composition root** | todos |
| `Service` | legado | agregados não migrados | `Core`, `Adapters` |
| `ServiceTests` | testes | regressão (com adaptador EF) e isolamento (com adaptador em memória) | `Application`, `Service` e, por transitividade, `Core` e `Adapters` |
| `Util` | utilitário | validadores de CPF, CEP, telefone | — |

### Regra de dependência

```
        ADAPTADORES DE ENTRADA (driving)
        BibliotecaAPI        BibliotecaWeb
              │                    │
              └────────┬───────────┘
                       ▼
        ╔══════════════════════════════════════╗
        ║  PORTA DE ENTRADA                    ║
        ║  Core.Ports.Entrada.IAutorService    ║
        ║              │                       ║
        ║              ▼                       ║
        ║  Application.AutorService            ║   HEXÁGONO
        ║  (regra: ano de nascimento > 1000)   ║   zero EF
        ║              │                       ║
        ║              ▼                       ║
        ║  PORTA DE SAÍDA                      ║
        ║  Core.Ports.Saida.                   ║
        ║       IAutorRepositorioPort          ║
        ╚══════════════════════════════════════╝
                       ▲
              ┌────────┴────────┐
              │                 │
    AutorRepositorioEF   AutorRepositorioEmMemoria
    (Adapters, EF+MySQL)  (ServiceTests, zero EF)
         ADAPTADORES DE SAÍDA (driven)
```

| Projeto | PODE referenciar | NÃO PODE referenciar |
|---|---|---|
| `Core` | nada | EF, MySQL, ASP.NET, `Application`, `Adapters` |
| `Application` | `Core` | EF, MySQL, `Adapters`, `Service`, ASP.NET |
| `Adapters` | `Core`, EF, MySQL | `Application`, `Service`, ASP.NET MVC |
| `Service` (legado) | `Core`, `Adapters` | `Application` |
| `BibliotecaAPI` / `BibliotecaWeb` | todos | — (é o composition root) |

**A seta que importa:** `Adapters → Core`, nunca `Core → Adapters`. A implementação conhece o contrato; o contrato não conhece a implementação.

---

## 4. O que mudou e o que permaneceu

### Mudou

1. O Entity Framework saiu do `Core` — `Core.csproj` fica sem nenhum `PackageReference`.
2. `BibliotecaContext` e o Identity mudaram de projeto (`Core` → `Adapters`). **Mudaram de arquivo, não de conteúdo**: o `OnModelCreating` é o mesmo.
3. Nasceu a porta de saída `IAutorRepositorioPort`, declarada no domínio.
4. `AutorService` mudou de projeto (`Service` → `Application`) e passou a depender da porta em vez do `DbContext`. O antigo `Service/AutorService.cs` foi **removido** na integração: restou uma única classe `AutorService` no projeto, em `Application/`.
5. `IAutorService` foi reclassificada como porta de entrada (`Core/Ports/Entrada/`).
6. Os dois `Program.cs` passaram a resolver `IAutorService` para `Application.AutorService` e `IAutorRepositorioPort` para `AutorRepositorioEF` — a ligação porta/adaptador acontece só no composition root.
7. A regra de negócio ganhou testes que rodam sem banco — ela não tinha nenhum.

### Permaneceu igual

- `Core/Autor.cs` e todas as demais entidades — nenhuma linha alterada.
- As assinaturas de `IAutorService`.
- O mapeamento relacional e o comportamento das queries.
- A lógica dos controllers — muda apenas a linha de `using`.
- Views `.cshtml`, `Util`, AutoMapper, migrations, `appsettings.json`, o banco.
- Os 9 testes de `BibliotecaWebTests`.
- **Os 6 testes de `AutorServiceTests`** — mudou uma linha só, a que monta o serviço (`new AutorService(new AutorRepositorioEF(context))`); nenhum `Assert` foi tocado.

---

## 5. Como verificar

```bash
cd projeto-es-biblioteca-2025-hexagonal/Codigo2025/Biblioteca
```

**O domínio não conhece o banco** — a saída tem de ser vazia:

```bash
grep -rn "EntityFrameworkCore\|MySql" Core/ Application/ --include=*.cs --include=*.csproj
```

**Sentido das dependências:**

```bash
dotnet list Core/Core.csproj reference
dotnet list Application/Application.csproj reference
```

**Compilação e testes:**

```bash
dotnet build Biblioteca.sln --nologo
dotnet test ServiceTests/ServiceTests.csproj --nologo
dotnet test BibliotecaWebTests/BibliotecaWebTests.csproj --nologo
```

### Resultado

Medido em 13/09/2026, nesta pasta, com .NET SDK 8.0.425. As saídas literais estão em [`TESTES.md`](TESTES.md).

| Verificação | Antes | Depois |
|---|---|---|
| Compilação da solução | êxito | **êxito, 0 erros** |
| `ServiceTests` | 6 aprovados, 0 falhas | **14 aprovados, 0 falhas** (6 originais + 8 novos) |
| `BibliotecaWebTests` | 9 aprovados, 0 falhas | **9 aprovados, 0 falhas** |
| Testes da regra de negócio sem EF | 0 (não existiam) | **2** |
| Testes que rodam sem EF | 0 | **8** |
| EF em `Core/` + `Application/` | 7 ocorrências em `Core/` | **nenhuma — saída vazia** |
| Pacotes NuGet em `Core.csproj` | 4 | **0** |
| Referências de projeto de `Core` | — | **nenhuma** |
| Referências de projeto de `Application` | — | **uma: `Core`** |
| `Assert` alterados em `AutorServiceTests` | — | **0** |

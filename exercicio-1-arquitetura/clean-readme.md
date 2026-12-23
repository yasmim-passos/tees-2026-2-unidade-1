# Clean Architecture — BibliotecaES

Documentação da entrega **Clean**, a arquitetura principal da Atividade 01. Pasta: `projeto-es-bibliote-2025-clean/Biblioteca/`.

A arquitetura original, a justificativa da escolha e o comparativo com a Hexagonal estão no [`README.md`](README.md). A entrega extra está em [`hexagonal-readme.md`](hexagonal-readme.md).

---

## 1. Escopo

O agregado de referência é `Autor`, feito de ponta a ponta:

```
AutoresController (API)          ─┐
AutorController (Web)            ─┴→ IAutorService (contrato do serviço, no Core)
                                        → AutorService (Service, regra de negócio)
                                            → IAutorRepository (contrato de persistência, no Core)
                                                → AutorRepository (Infrastructure, EF + MySQL)
```

O mesmo padrão foi aplicado a outros três agregados: `Editora`, `Livro` e `ItemAcervo`. Com isso, nenhum serviço do projeto recebe mais o `BibliotecaContext`.

Ficaram fora do escopo as entidades sem serviço próprio (`Pessoa`, `Emprestimo`, `Devolucao`, `Doacao`), as telas, o esquema do banco e o estilo externo, que continua sendo um monolito.

---

## 2. A interface e o adaptador

### 2.1 A interface de persistência, declarada no domínio

`Core/Repository/IAutorRepository.cs` — projeto `Core`, que após a adaptação **não referencia nenhum projeto e nenhum pacote NuGet**.

```csharp
namespace Core.Repository;

public interface IAutorRepository
{
    uint Create(Autor autor);
    void Edit(Autor autor);
    void Delete(uint id);
    Task<Autor?> Get(uint id);
    Task<IEnumerable<Autor>> GetAll();
    Task<IEnumerable<Autor>> GetAllOrderByNome();
    Task<int> GetCountAutores();
    Task<IEnumerable<Autor>> GetByName(string nomeAutor);
    Task<IEnumerable<Autor>> GetOrderByDescending();
    Task<IEnumerable<AutorDto>> GetByNome(string nome);
    Task<DatatableResponse<Autor>> GetDataPage(DatatableRequest request);
}
```

### 2.2 O adaptador com Entity Framework, fora do domínio

`Infrastructure/Repositories/AutorRepository.cs` implementa a interface e é quem recebe o `BibliotecaContext`:

```csharp
public class AutorRepository : IAutorRepository
{
    private readonly BibliotecaContext _context;

    public AutorRepository(BibliotecaContext context)
    {
        _context = context;
    }

    public uint Create(Autor autor)
    {
        _context.Add(autor);
        _context.SaveChanges();
        return autor.Id;
    }
    // ...
}
```

### 2.3 O serviço depende da interface, não do banco

`Service/AutorService.cs` guarda a regra de negócio e só conhece o contrato:

```csharp
public class AutorService : IAutorService
{
    private readonly IAutorRepository _autorRepository;

    public AutorService(IAutorRepository autorRepository)
    {
        _autorRepository = autorRepository;
    }

    public uint Create(Autor autor)
    {
        if (autor.DataNascimento.Year < 1000)
            throw new ServiceException("O ano de nascimento de autor deve ser maior do que 1000. Favor informar nova data.");
        return _autorRepository.Create(autor);
    }
    // ...
}
```

### 2.4 Onde a interface encontra a implementação

A ligação acontece só no `Program.cs` de cada aplicação. Na `BibliotecaAPI`:

```csharp
builder.Services.AddTransient<IAutorRepository, AutorRepository>();
builder.Services.AddTransient<ILivroRepository, LivroRepository>();
builder.Services.AddTransient<IEditoraRepository, EditoraRepository>();
builder.Services.AddTransient<IAutorService, AutorService>();
builder.Services.AddTransient<ILivroService, LivroService>();
builder.Services.AddTransient<IEditoraService, EditoraService>();
```

A `BibliotecaWeb` registra os quatro repositórios e os quatro serviços com `AddScoped`.

---

## 3. Distribuição das responsabilidades

| Projeto | Camada na Clean | Responsabilidade | Depende de |
|---|---|---|---|
| `Core` | **entidades** e contratos | entidades, DTOs, `ServiceException`, interfaces de serviço e de repositório | nada |
| `Service` | **casos de uso** | orquestra as operações e aplica a regra de negócio (ano de nascimento) | `Core` |
| `Infrastructure` | **adaptadores (gateway)**, com o EF e o MySQL | `BibliotecaContext`, mapeamento relacional, consultas LINQ, Identity | `Core`, EF, MySQL |
| `BibliotecaAPI` | **adaptadores (controllers)** | HTTP/REST, Swagger, AutoMapper, injeção de dependência | `Core`, `Service`, `Infrastructure` |
| `BibliotecaWeb` | **adaptadores (controllers)** | MVC, Razor, Identity, injeção de dependência | `Core`, `Service`, `Infrastructure`, `Util` |
| `ServiceTests` | testes | os 6 testes originais do agregado Autor | `Service`, `Infrastructure` |
| `Util` | utilitário | validadores de CPF, CEP, telefone | — |

### Regra de dependência

```
  BibliotecaAPI / BibliotecaWeb
      │                  │
      ▼                  ▼
   Service        Infrastructure (EF + MySQL)
      │                  │
      └────────┬─────────┘
               ▼
             Core
  (entidades + IAutorRepository)
          zero EF
```

`Service` e `Infrastructure` apontam para `Core` e não se conhecem. As aplicações referenciam `Infrastructure` porque é nelas que a injeção de dependência é montada. Os controllers continuam recebendo apenas as interfaces de serviço.

---

## 4. O que mudou e o que permaneceu

### Mudou

1. O Entity Framework saiu do `Core`: o `Core.csproj` passou de 4 pacotes para nenhum.
2. Nasceu o projeto `Infrastructure`, que recebeu os pacotes de EF e MySQL.
3. `BibliotecaContext` foi de `Core/` para `Infrastructure/Data/`, e o Identity de `Core/Identity/Data/` para `Infrastructure/Identity/`. No contexto, mudaram só o `namespace` e os `using`; o mapeamento é o mesmo.
4. Nasceram quatro interfaces em `Core/Repository/` e quatro implementações em `Infrastructure/Repositories/`.
5. Os quatro serviços passaram a receber o repositório em vez do `BibliotecaContext`. As consultas foram para os repositórios e a regra de negócio ficou no serviço.
6. O `Service.csproj` ficou sem nenhum pacote e referencia só o `Core`.
7. Os dois `Program.cs` passaram a registrar os repositórios. Na `BibliotecaWeb`, os serviços também passaram de `AddTransient` para `AddScoped`.

### Permaneceu igual

- `Core/Autor.cs` e todas as demais entidades.
- As assinaturas de `IAutorService`.
- O mapeamento relacional e o esquema do banco.
- A lógica dos controllers.
- Os 9 testes de `BibliotecaWebTests`.
- Os 6 testes de `AutorServiceTests`: mudou a linha que monta o serviço (`new AutorService(new AutorRepository(context))`) e os `using`; nenhum `Assert` foi tocado.

---

## 5. Como verificar

```bash
cd projeto-es-bibliote-2025-clean/Biblioteca
```

**O domínio e os serviços não conhecem o banco** — a saída tem de ser vazia:

```bash
grep -rn "EntityFrameworkCore\|MySql" Core/ Service/ --include=*.cs --include=*.csproj
```

**Sentido das dependências:**

```bash
dotnet list Core/Core.csproj reference
dotnet list Service/Service.csproj reference
dotnet list Infrastructure/Infrastructure.csproj reference
```

**Compilação e testes:**

```bash
dotnet build Biblioteca.sln --nologo
dotnet test ServiceTests/ServiceTests.csproj --nologo
dotnet test BibliotecaWebTests/BibliotecaWebTests.csproj --nologo
```

### Resultado

As saídas literais estão na seção 4 do [`TESTES.md`](TESTES.md).

| Verificação | Antes | Depois |
|---|---|---|
| Compilação da solução | êxito | **êxito, 0 erros** |
| `ServiceTests` | 6 aprovados, 0 falhas | **6 aprovados, 0 falhas** |
| `BibliotecaWebTests` | 9 aprovados, 0 falhas | **9 aprovados, 0 falhas** |
| EF em `Core/` + `Service/` | 7 ocorrências só em `Core/` | **nenhuma — saída vazia** |
| Pacotes NuGet em `Core.csproj` | 4 | **0** |
| Referências de projeto de `Core` | — | **nenhuma** |
| Referências de projeto de `Service` | — | **uma: `Core`** |
| `Assert` alterados em `AutorServiceTests` | — | **0** |

**Limite conhecido:** a regra do ano de nascimento não tem teste próprio nesta entrega. O isolamento é verificado pelas referências entre projetos e pela busca acima.

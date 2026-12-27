# geonode_mgb — Perfil MGB 2.0 no editor de metadados do GeoNode 5.1.x

Implementa o **Perfil de Metadados Geoespaciais do Brasil (MGB 2.0, IBGE/DSG 2021, base ISO 19115-1:2014)**
como campos do editor de metadados do GeoNode (módulo `geonode.metadata`, API `/api/v2/metadata/schema`).

**Alvo:** GeoNode **5.1.x** (recomendado **5.1.1 ou superior**).

| Versão | Relevância para este pacote |
|---|---|
| 5.1.0 | Motor de metadados baseado em JSON Schema; metadados multilíngues generalizados; campos esparsos (*sparse*) usados de forma genérica. |
| 5.1.1 | Ordem determinística de handlers (#14687); comando `validate_metadata` (#14679); ajustes de anulabilidade nos campos esparsos; correções de upload/download de XML (#14539, #14505). |

> A imagem GeoNode 5.1.1 foi reconstruída com o addon e a tradução PT-BR, e os
> serviços Django e Celery foram iniciados. O schema publicado pelo Django foi
> conferido com o perfil essencial, incluindo títulos, opções e pré-carga da data.
> A interação visual e a persistência ponta a ponta ainda precisam ser conferidas
> em um cadastro real.

## Como o GeoNode usa o schema

O GeoNode **não lê um arquivo JSON Schema avulso**. O schema de `/api/v2/metadata/schema` é montado em execução por
*handlers*; campos MGB entram pelo `MGBHandler`, que usa seu próprio registro esparso, e objetos/arrays
são gravados como JSON. Por isso há duas partes:

1. `addons/geonode_mgb/geonode_mgb/schemas/mgb20.schema.json`: o perfil (38 campos `mgb_*`, 57 definições reutilizáveis, 20 listas
   controladas com rótulos em português, regras condicionais do dicionário de dados).
2. O app Django `geonode_mgb`, que lê o JSON, resolve os `$ref` e registra os campos no `MGBHandler` ao iniciar.

## Integração neste projeto

O perfil está em `addons/geonode_mgb/`, ao lado da tradução em
`addons/geonode_pt_br/`. O Dockerfile copia o código para `/opt/geonode_mgb`
e instala o pacote com `pip`, incluindo o JSON Schema declarado no `pyproject.toml`.
Django e Celery compartilham a imagem. Os settings do projeto já registram
`geonode_mgb.apps.MGBConfig` em `INSTALLED_APPS`.

Na raiz do projeto, reconstrua a imagem e recrie os serviços:

```bash
docker compose build django
docker compose stop django celery
docker compose up -d django celery
```

Para uma instalação nova, siga o [README em português](README-PT_BR.md).

## Configuração

As opções abaixo podem ser adicionadas ao `.env`, carregado pelos dois serviços:

```dotenv
METADATA_FORM_PROFILE=mgb2_full
MGB_ENABLED=True
MGB_STRICT_REQUIRED=False
MGB_FAIL_FAST=False
```

`METADATA_FORM_PROFILE` seleciona `geonode` (somente editor nativo), `mgb2`
(formulário essencial) ou `mgb2_full` (todos os 38 campos MGB, padrão deste
branch).
Use `True` ou `False` nas demais opções. O perfil é habilitado por padrão. Para desativar o registro,
defina `MGB_ENABLED=False` e recrie os serviços com
`docker compose up -d django celery`. Alterações no `.env` exigem recriação;
`docker compose restart` não atualiza o ambiente dos contêineres.

Outras opções podem ser definidas em `src/geonode_project/local_settings.py`
(que deve carregar as configurações base do GeoNode) ou nos settings do projeto:

```python
MGB_SCHEMA_ORDERING = "none"    # "chain": encadeia os campos com geonode:after
MGB_SCHEMA_ANCHOR = "abstract"
MGB_EXCLUDE_FIELDS = []
# MGB_SCHEMA_PATH = "/caminho/alternativo/schema.json"
# MGB_CORE_FIELDS = {"credit": "attribution"}
```

Após alterar código ou settings, reconstrua a imagem e recrie Django e Celery.
Cada processo mantém seu próprio registro de campos e cache do schema.

`MGB_STRICT_REQUIRED=False` remove a exigência dos oito campos de primeiro nível,
mas preserva as restrições internas de objetos e listas. O handler interpreta um campo enviado vazio como pedido de limpeza.
`MGB_FAIL_FAST=True` interrompe a inicialização se houver falha no registro.

## Verificação (nesta ordem)

```bash
docker compose exec django python manage.py mgb_schema validate

# o MGBHandler precisa estar entre os handlers ativos
docker compose exec django python manage.py shell -c \
  "from geonode.metadata.manager import metadata_manager as m; print(list(m.handlers))"

docker compose exec -e GEONODE_API_TOKEN=SEU_TOKEN django \
  python manage.py mgb_schema check-live --base-url http://localhost:8000
```

* `check-live` falha se algum `mgb_*` habilitado não aparecer em `/api/v2/metadata/schema` e avisa se um campo **nativo** do mapeamento
  não existir na sua versão (corrija com `MGB_CORE_FIELDS`).
* Em seguida, abra **Editar > Metadados** de um dataset e confira os campos do perfil ao final do formulário.
* No 5.1.1+, rode também `python manage.py validate_metadata --help`: o comando valida os recursos contra o schema vivo
  (útil para ver o efeito de `MGB_STRICT_REQUIRED=True` antes de ligá-lo).
* Se os campos não aparecerem: verifique os logs do logger `geonode_mgb` (erro de registro é logado, não derruba o site, a menos
  que `MGB_FAIL_FAST=True`), o `INSTALLED_APPS` e se todos os processos foram reiniciados.

## Pontos de atenção no 5.1.x

* **Obrigatoriedade:** `MGB_STRICT_REQUIRED=False` permite um campo inteiramente vazio; valores parciais continuam sujeitos a `minItems` e às regras internas.
* **Campos vazios (5.1.1):** o handler MGB remove o valor antigo ao receber um vazio explícito; um campo omitido preserva o valor anterior.
* **Multilíngue:** o 5.1 tem o `MultiLangHandler`; os campos `mgb_*` **não são multilíngues** (rótulos em português fixos no schema).
* **XML (upload/download):** o GeoNode mantém sua rota ISO 19139 nativa. O addon
  oferece [uma rota de intercâmbio ISO 19115-3](MGB-XML-ISO.md) que preserva os
  campos MGB; consulte os limites semânticos descritos no contrato da rota.
* **Ordem dos campos:** em `"none"` os campos MGB ficam ao final do editor. `"chain"` usa `geonode:after` (documentado para campos
  nativos): teste antes de usar.
* O schema é **global** (datasets, documentos, mapas…); a distinção CDG/série/serviço é feita pelo `conformity --kind`.
* O wiki do GeoNode já tem uma página de upgrade 5.1.x → 5.2.0; reteste este pacote ao atualizar.

## O que é campo `mgb_*` e o que é campo nativo

Para não obrigar a digitar duas vezes, elementos que o GeoNode já possui **não foram duplicados** (`x-geonode-core-mapping`
no JSON): título, resumo, propósito, data/tipo, edição, créditos (`attribution`), palavras-chave, categoria temática (`category`),
tipo de representação espacial, extensão, extensão temporal e declaração de linhagem (`data_quality_statement`). Todo o resto
do perfil virou `mgb_*`: metametadados, status, responsáveis com papel e contato, restrições (legal/segurança), resolução,
representação espacial, referência, conteúdo, distribuição, linhagem (etapas/insumos), qualidade (ISO 19157), associações,
serviço web etc. O GeoNode aceita **uma** categoria temática e **um** tipo de representação (o MGB admite 1..n).

## Conformidade (Apêndice 1, Quadros 84–88)

```bash
python manage.py mgb_schema conformity --pk 123 --kind series --token $GEONODE_API_TOKEN
python manage.py mgb_schema conformity --instance-file instancia.json --kind general --json
```

`--kind`: `general` (Q84), `series` (Q85), `scn` (Q86), `service` (Q87), `service_coupled` (Q88). Sai com código ≠ 0 se não conforme.

## Regenerar e testar

```bash
cd addons/geonode_mgb
python tools/build_mgb_schema.py           # regrava o JSON (fonte de verdade das listas)
python tools/build_mgb_schema.py --check   # falha se o JSON estiver desatualizado
pip install pytest jsonschema django requests && pytest

# com PostgreSQL e PostGIS de teste disponíveis na instalação Docker:
cd ../..
docker compose run --rm --no-deps --entrypoint python django \
  manage.py test geonode_mgb.tests_integration --noinput
```

O teste Django usa um banco separado. Ele precisa da extensão PostGIS, instalada
por um administrador do PostgreSQL nesse banco de testes antes da execução
quando o usuário Django não pode criar extensões.

## Estado da integração

O empacotamento e o carregamento na imagem são integrados à tradução PT-BR.
O addon grava campos `mgb_*` na tabela própria `geonode_mgb_field`. Os testes
locais verificam o schema, o handler e o intercâmbio XML; doze testes de integração com PostgreSQL
verificam a migração seletiva, valores longos, a API de metadados, a releitura
e a auditoria transacional.
Resta conferir a interação visual no navegador com um cadastro real.
A implementação do intercâmbio da [issue #2](https://github.com/edsonflavio/geonode-project/issues/2)
está descrita em [MGB-XML-ISO.md](MGB-XML-ISO.md). A exportação inclui
elementos ISO 19115-3 para os principais grupos MGB e identificação de serviço
em `srv:SV_ServiceIdentification`. Um registro auxiliar v2 conserva detalhes
sem representação completa para a ida e volta entre instalações do addon.

## Persistência e migração dos dados MGB

O modelo `geonode_mgb.models.MGBField` usa `TextField` e a chave única
`(resource, name)`. Objetos e listas continuam serializados como JSON em texto,
preservando a representação anterior sem o limite de 1.024 caracteres de
`metadata_sparsefield.value`. Campos nativos do GeoNode continuam no seu
armazenamento habitual. Os perfis `geonode`, `mgb2` e `mgb2_full` alteram apenas
a apresentação: mudar de perfil não apaga os valores MGB já gravados.

A migration `geonode_mgb.0001_initial` cria a tabela, copia todos os registros
`mgb_*` existentes e os remove da tabela esparsa somente após a cópia bem
sucedida, dentro da transação da migration. Um conflito de valores interrompe
a migration. Registros esparsos sem prefixo `mgb_` não são movidos.
A migration `0002_mgbauditevent` cria a tabela de auditoria do addon.
Registros migrados não recebem um evento retroativo, pois não há usuário de
origem confiável para atribuir à importação histórica.

Antes de atualizar uma instalação com dados, faça o backup habitual do banco.
Depois de reconstruir a imagem, a entrada do contêiner Django executa as
migrations automaticamente. Verifique a aplicação com:

```bash
docker compose exec django python manage.py showmigrations geonode_mgb
docker compose exec django python manage.py mgb_schema validate
```

A reversão da migration de dados restaura os valores na tabela antiga apenas quando
todos cabem nos 1.024 caracteres antigos e não há conflitos. Se houver valores
maiores, ela interrompe a reversão para evitar perda de dados; restaure o backup
e planeje a conversão antes de voltar para uma versão anterior.
A reversão da migration `0002` remove os eventos de auditoria: exporte-os antes
de uma reversão planejada.
O [épico de persistência](https://github.com/edsonflavio/geonode-project/issues/1)
registra os critérios e a decisão de usar tabela própria.

## Regras de negócio e auditoria de campos vazios

| Entrada enviada | Modo gradual | Modo estrito |
|---|---|---|
| Campo omitido | Preserva o valor existente | Preserva o valor existente |
| `null`, texto em branco, `{}`, `[]` ou estrutura só com vazios | Remove o valor existente | Rejeita limpeza de campo obrigatório; permite limpar opcionais |
| Estrutura parcialmente preenchida | Valida todas as regras originais antes de gravar | Valida todas as regras originais antes de gravar |
| `0` ou `false` | Trata como valor informado | Trata como valor informado |

Gravações e limpezas criam eventos na tabela `geonode_mgb_audit_event` com
recurso, campo, ação (`saved`/`cleared`), horário e usuário autenticado da API.
Uma chamada direta sem usuário produz evento com usuário nulo. A escrita do
campo e do evento ocorre na mesma transação. A migration de registros legados
não atribui ações a usuários atuais.

As mesmas ações são registradas no logger `geonode_mgb.handlers` como
`mgb_field_saved resource=<pk> field=<nome>` e
`mgb_field_cleared resource=<pk> field=<nome>`. Se o rastreador nativo do GeoNode
estiver habilitado por `METADATA_TRACK_CHANGES`, ele registra também a mudança
global da instância de metadados; a auditoria MGB funciona independentemente
dessa opção. O addon não inclui o conteúdo antigo ou novo nos eventos ou logs,
para evitar exposição de metadados sensíveis. Erros de validação são devolvidos por campo e não alteram
o valor anteriormente gravado. A API do GeoNode pode aceitar outros campos da
mesma requisição quando um campo falha (resposta de sucesso parcial). A rota
esparsa avulsa do GeoNode não altera a nova tabela MGB.

### Registro da alteração (2026-12-22)

- Criado `geonode_mgb.handlers.MGBHandler` com registro próprio e persistência
  de campos MGB; os demais campos esparsos seguem com o handler nativo.
- O schema gradual aceita vazio apenas no campo inteiro. A validação de valores
  informados preserva as regras internas de cardinalidade, domínio e condição.
- Gravações e limpezas explícitas geram eventos no logger MGB; a limpeza
  exclui o registro esparso.
  O rastreador nativo do GeoNode registra a mudança feita pela API quando habilitado.
- `mgb_schema check-live` respeita `MGB_EXCLUDE_FIELDS`.
- Verificação: 83 testes locais passaram; schema gerado está atualizado.
  O app e os 38 campos foram inicializados na imagem GeoNode 5.1.1 com a
  consulta de rótulos ao banco simulada. O contexto do MGB permanece separado
  do contexto dos campos esparsos nativos. A validação posterior na instalação
  ativa confirmou o schema publicado; a gravação pelo editor ainda requer teste.

### Registro da alteração (2026-12-25)

- Criados `MGBField` e a migration `0001_initial` para armazenar valores MGB sem
  limite de 1.024 caracteres, preservando os registros esparsos nativos.
- Criados `MGBAuditEvent` e a migration `0002_mgbauditevent` para registrar
  autor, ação e horário da mudança sem guardar o conteúdo do campo.
- O handler lê e grava exclusivamente na tabela do addon; omissão, limpeza,
  validação por campo e eventos de auditoria mantêm as regras acima.
- Os testes PostgreSQL cobrem migração, proteção na reversão, campos longos,
  gravação pela API, releitura e reversão de uma gravação se a auditoria falhar.
  O teste no navegador continua pendente.

## Formulários de metadados

A variável `METADATA_FORM_PROFILE` escolhe um formulário global por instalação:

- `geonode`: somente os 25 campos nativos do GeoNode. Os dados MGB já gravados
  permanecem no banco e reaparecem ao voltar a um perfil MGB.
- `mgb2`: campos nativos mais 13 extensões MGB essenciais para a catalogação
  de dados (incluindo os oito elementos obrigatórios). Para catalogar serviços
  web, use `mgb2_full`. O editor continua usando os campos nativos para
  título, resumo, data, categoria, licença e usuários da plataforma.
- `mgb2_full`: campos nativos mais os 38 campos MGB, para catalogação avançada
  e perfil padrão deste branch.

O formulário é gerado pelo schema da API; mudar o perfil requer recriar Django
e Celery. Os campos omitidos da apresentação não são removidos do banco.
Os rótulos nativos ambíguos foram esclarecidos em português. Os placeholders
MGB usam exemplos específicos para identificador, idioma, codificação, sistema
de referência e contato; as regras de validação do perfil continuam as mesmas.
A configuração do formulário está em `geonode_mgb/form_profiles.py`.

### Ajustes do editor e das datas (2026-12-24)

O formulário usa títulos próprios nos blocos de identificador, idioma, escopo
e datas do metadado. As regras para campos vazios passaram a usar condições
no JSON Schema, eliminando as alternativas genéricas “option 1/2/3”.
O campo de idioma usa o exemplo válido `por` (ISO 639-2), e os rótulos de
contatos nativos foram traduzidos. O tipo nativo de data usa o valor
`publication`, compatível com a lista de escolhas.

Na leitura, `mgb_metadata_date_info` mostra primeiro o valor MGB já salvo.
Se ainda não houver valor MGB, usa a data e hora nativas do recurso (ou a data
atual à meia-noite local quando elas estiverem ausentes) e o tipo `publication`.
A pré-carga só passa a ser gravada no campo MGB quando o formulário é salvo.
A data de referência nativa
do recurso não é alterada por esse preenchimento.

Todos os campos de data MGB usam o mesmo controle de data e hora das datas
nativas do editor. O navegador apresenta o controle conforme a localidade pt-BR;
o valor continua trafegando em ISO 8601. A validação do perfil mantém a regra
original, que também permite datas parciais pela API. A interface de calendário
é destinada a datas completas.
O controle pode enviar segundos fracionários, como `.000Z`; o padrão do perfil
aceita essa precisão sem alterar datas gravadas anteriormente.

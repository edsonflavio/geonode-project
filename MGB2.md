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
docker compose up -d django celery
```

Para uma instalação nova, siga o [README em português](README-PT_BR.md).

## Configuração

As opções abaixo podem ser adicionadas ao `.env`, carregado pelos dois serviços:

```dotenv
METADATA_FORM_PROFILE=mgb2
MGB_ENABLED=True
MGB_STRICT_REQUIRED=False
MGB_FAIL_FAST=False
```

`METADATA_FORM_PROFILE` seleciona `geonode` (somente editor nativo), `mgb2`
(formulário essencial, padrão) ou `mgb2_full` (todos os 38 campos MGB).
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
* **XML (upload/download):** o XML ISO gerado/importado pelo GeoNode só contempla campos nativos. Os `mgb_*` **não** entram nele,
  e a serialização em ISO 19115-3 exigida pelo item (d) do Apêndice 1 do MGB está fora do escopo deste pacote.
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
```

## Estado da integração

O empacotamento e o carregamento na imagem são integrados à tradução PT-BR.
Os testes do pacote usam um stub do registro. Eles confirmaram os 38 campos e
os fluxos de limpar, preencher e reabrir; não substituem um teste ponta a ponta.
Na instalação com GeoNode 5.1.1, a imagem foi reconstruída, os serviços foram
recriados e o schema publicado foi conferido, incluindo os títulos dos blocos,
as opções traduzidas, o tipo padrão de data e a pré-carga de uma data existente.
Resta validar a interação visual e a persistência com um cadastro real no banco.
A exportação/importação dos campos MGB em XML ISO continua fora do escopo.

A persistência atual usa `metadata_sparsefield.value`, um `CharField` de até
1.024 caracteres. Objetos MGB maiores podem exceder esse limite. O
[épico de persistência e migrações](https://github.com/edsonflavio/geonode-project/issues/1)
acompanha a validação ponta a ponta, a decisão de armazenamento e a migração
dos dados existentes, caso seja necessária uma tabela própria.

## Regras de negócio e auditoria de campos vazios

| Entrada enviada | Modo gradual | Modo estrito |
|---|---|---|
| Campo omitido | Preserva o valor existente | Preserva o valor existente |
| `null`, texto em branco, `{}`, `[]` ou estrutura só com vazios | Remove o valor existente | Rejeita limpeza de campo obrigatório; permite limpar opcionais |
| Estrutura parcialmente preenchida | Valida todas as regras originais antes de gravar | Valida todas as regras originais antes de gravar |
| `0` ou `false` | Trata como valor informado | Trata como valor informado |

Gravações e limpezas são registradas no logger `geonode_mgb.handlers` como
`mgb_field_saved resource=<pk> field=<nome>` e
`mgb_field_cleared resource=<pk> field=<nome>`. A API de metadados do GeoNode
5.1.1 executa as alterações dentro de `metadata_tracker(request.user)`, que
registra o estado anterior e posterior e atribui a operação ao usuário.
O addon não inclui o conteúdo antigo ou novo no log, para evitar exposição de
metadados sensíveis. Erros de validação são devolvidos por campo e não alteram
o valor anteriormente gravado. A rota esparsa avulsa do GeoNode não aceita
chaves declaradas no schema e não contorna essas regras.

### Registro da alteração (2026-12-22)

- Criado `geonode_mgb.handlers.MGBHandler` com registro próprio e persistência
  de campos MGB; os demais campos esparsos seguem com o handler nativo.
- O schema gradual aceita vazio apenas no campo inteiro. A validação de valores
  informados preserva as regras internas de cardinalidade, domínio e condição.
- Gravações e limpezas explícitas geram eventos no logger MGB; a limpeza
  exclui o registro esparso.
  O rastreador nativo do GeoNode registra a mudança feita pela API.
- `mgb_schema check-live` respeita `MGB_EXCLUDE_FIELDS`.
- Verificação: 83 testes locais passaram; schema gerado está atualizado.
  O app e os 38 campos foram inicializados na imagem GeoNode 5.1.1 com a
  consulta de rótulos ao banco simulada. O contexto do MGB permanece separado
  do contexto dos campos esparsos nativos. A validação posterior na instalação
  ativa confirmou o schema publicado; a gravação pelo editor ainda requer teste.

## Formulários de metadados

A variável `METADATA_FORM_PROFILE` escolhe um formulário global por instalação:

- `geonode`: somente os 25 campos nativos do GeoNode. Os dados MGB já gravados
  permanecem no banco e reaparecem ao voltar a um perfil MGB.
- `mgb2`: campos nativos mais 13 extensões MGB essenciais para a catalogação
  de dados (incluindo os oito elementos obrigatórios). Para catalogar serviços
  web, use `mgb2_full`. O editor continua usando os campos nativos para
  título, resumo, data, categoria, licença e usuários da plataforma.
- `mgb2_full`: campos nativos mais os 38 campos MGB, para catalogação avançada.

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

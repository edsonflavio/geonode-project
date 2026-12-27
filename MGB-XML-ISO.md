# Intercâmbio XML ISO do addon MGB 2.0

O addon exporta `mdb:MD_Metadata` da ISO/TS 19115-3:2016, conforme o
[perfil MGB 2.0 do IBGE/DSG](https://www.ibge.gov.br/biblioteca/visualizacao/livros/liv101802.pdf).
A estrutura é testada contra o [XSD oficial](https://schemas.isotc211.org/19115/-3/mdb/1.0/mdb.xsd).
Dados e séries usam `mri:MD_DataIdentification`; serviços usam
`srv:SV_ServiceIdentification` (`srv/2.0`, versão importada pelo XSD `mdb/1.0`).

## API e regras de negócio

`GET /api/v2/mgb/resources/<pk>/iso19115-3/` exporta um recurso autorizado.
`POST` na mesma rota importa o corpo `application/xml` para o recurso existente
indicado por `<pk>`, com a mesma permissão de edição de metadados da API nativa.
A rota `/api/v2/resources/<pk>/iso_metadata_xml/` segue produzindo XML 19139
do GeoNode. Não há alteração em modelos ou migrations nativos; o projeto usa
`ROOT_URLCONF=geonode_project.urls` para adicionar a rota MGB às rotas do GeoNode.

```bash
curl -H "Authorization: Bearer $GEONODE_API_TOKEN" \
  -o mgb.xml "https://SEU-GEONODE/api/v2/mgb/resources/123/iso19115-3/"
curl -X POST -H "Authorization: Bearer $GEONODE_API_TOKEN" \
  -H "Content-Type: application/xml" --data-binary @mgb.xml \
  "https://SEU-GEONODE/api/v2/mgb/resources/456/iso19115-3/"
```

O identificador interno `uuid` do GeoNode não é copiado para o destino. Campos
ausentes preservam o valor salvo; campos explicitamente vazios seguem a regra
atual do handler (limpeza gradual ou rejeição no modo estrito). A importação
valida os campos MGB pelo JSON Schema, aplica os handlers nativos do GeoNode e
usa uma transação única: erro em qualquer campo desfaz valores e eventos.

## Representação dos campos

| Grupo | Elementos ISO emitidos e lidos |
|---|---|
| Nativos | Título, resumo, propósito, edição, data e tipo, categoria temática e crédito em `mri`/`cit`. |
| Cabeçalho MGB | Identificador, localidade, metadado pai, escopo, responsáveis, datas, padrão, perfil, links e restrições em `mdb`, `mcc`, `lan`, `cit` e `mco`. |
| Identificação MGB | Identificadores e responsáveis da citação, série, ISBN/ISSN, recursos online, situação, créditos, contatos, idioma, resolução, extensão, documentação, manutenção, gráficos, usos, restrições e associações em `cit`, `mri`, `gex` e `mmi`. |
| Técnica MGB | Representação espacial, sistemas de referência, conteúdo, distribuição, linhagem, catálogo de representação e qualidade em `msr`, `mrs`, `mrc`, `mrd`, `mrl`, `mpc` e `mdq` (ISO 19157-2). |
| Serviço MGB | Tipo, versões, acoplamento, referências a recursos, padrão e operações em `srv:SV_ServiceIdentification`. |

O registro auxiliar `MGB2-JSON-v2:` contém apenas os valores sem mapeamento
completo e os campos nativos extras. Para dados e séries fica em
`mri:supplementalInformation`; para serviços, em `cit:otherCitationDetails`,
pois `SV_ServiceIdentification` não possui a propriedade suplementar do tipo
de dados. `presentMgb` indica quais campos MGB estavam presentes e foram
emitidos diretamente. O importador também aceita os documentos `MGB2-JSON-v1:`
anteriores e XML ISO 19115-3 externo sem registro do addon, quando os elementos
usados têm mapeamento implementado.

O registro v2 ainda guarda objetos completos de campos parcialmente mapeados,
evitando perda de dados ao trocar XML entre instalações do addon. Exemplos:
polígono WKT/GML em `mgb_extent_geographic`, detalhes de georretificação e
algumas propriedades aninhadas de conteúdo, qualidade, manutenção e serviço.
Esses detalhes não ficam disponíveis de forma plena para clientes ISO externos;
um XML sem registro auxiliar só recupera os elementos ISO reconhecidos. Datas
MGB parciais (ano ou ano e mês) também ficam no registro, pois não são
`gco:Date` válidas. A data nativa continua no elemento ISO principal.
Validade estrutural pelo XSD não equivale à conformidade completa do perfil
MGB; execute também `python manage.py mgb_schema conformity`.

## Integração mínima com o catálogo CSW

O novo fluxo deste branch mantém o XML 19115-3 acima como formato completo de
intercâmbio. Para o pycsw 3.0, o addon sincroniza os valores MGB no campo
`metadata_xml` do recurso em ISO 19139, sem sobrescrever o template HTML do
MapStore:

- padrão MGB 2.0 e língua portuguesa no cabeçalho;
- status, linhagem, resolução espacial e sistema de referência nos elementos ISO
  correspondentes;
- todos os campos MGB presentes em um elemento auxiliar
  `mgb:MGB2Metadata`, versionado como `MGB2-JSON-v2`, para não perder dados
  exclusivos do perfil;
- atualização ao salvar um campo MGB ou o próprio recurso.

O perfil completo de 38 campos é o padrão de implementação deste branch. O
período de adoção gradual continua disponível com `METADATA_FORM_PROFILE=mgb2`
ou com `MGB_STRICT_REQUIRED=False`.

## Segurança, erros e auditoria

- O XML tem limite de 2 MiB. DTD, entidades externas, XML malformado, versão
  auxiliar desconhecida, campos MGB desconhecidos e valores inválidos são
  rejeitados com 422. Elementos ISO sem mapeamento não são aceitos nesta rota.
  XML 19139 deve usar o fluxo nativo, pois esta rota espera `mdb:MD_Metadata`.
- A rota não consulta XSDs remotos durante uma requisição. O XSD oficial é
  carregado localmente nos testes de exportação.
- Gravação e limpeza de campo geram eventos `saved`/`cleared` com ator, sem
  registrar os valores. Exportação e importação bem sucedidas geram
  `mgb_xml_exported`/`mgb_xml_imported` com recurso e ator. O rollback da
  transação desfaz também os eventos.

## Verificação

Os testes cobrem ida e volta de dados, séries e serviços; importação sem
registro auxiliar; escopo, contato, qualidade, distribuição e operações;
compatibilidade com v1; validação do XSD; e XML inválido. Para testar com os
XSDs oficiais sem rede durante o teste, obtenha `ISO-TC211/schemas` e os
arquivos W3C `xlink.xsd` e `xml.xsd`, e defina `MGB_ISO_SCHEMA_ROOT`,
`MGB_XLINK_XSD` e `MGB_XML_XSD`.

```bash
cd addons/geonode_mgb
pytest tests/test_xml_iso.py
cd ../..
docker compose run --rm --no-deps --entrypoint python django \
  manage.py test geonode_mgb.tests_integration --noinput --keepdb
```

# Intercâmbio XML ISO 19115-3 do addon MGB 2.0

Esta implementação usa `mdb:MD_Metadata` da ISO/TS 19115-3:2016, namespaces
`mdb/1.0`, `mri/1.0`, `cit/1.0`, `mcc/1.0` e `gco/1.0`, conforme o
[perfil MGB 2.0 do IBGE/DSG](https://www.ibge.gov.br/biblioteca/visualizacao/livros/liv101802.pdf).
O XSD de referência é o
[mdb.xsd oficial](https://schemas.isotc211.org/19115/-3/mdb/1.0/mdb.xsd).

## Contrato da primeira versão

`GET /api/v2/mgb/resources/<pk>/iso19115-3/` exporta um recurso autorizado.
`POST` na mesma rota importa um documento produzido pelo addon para o recurso
existente indicado por `<pk>`. Envie o corpo XML com `Content-Type:
application/xml`; a rota exige a permissão de edição de metadados usada pela
API nativa. A rota nativa `/api/v2/resources/<pk>/iso_metadata_xml/` continua
gerando o XML 19139 do GeoNode.

O projeto define `ROOT_URLCONF=geonode_project.urls`; esse módulo acrescenta a
rota MGB e inclui todas as rotas de `geonode.urls`. Não há alteração de modelos
nem migrations nativos.

Exemplo com sessão autenticada ou token aceito pelo GeoNode:

```bash
curl -H "Authorization: Bearer $GEONODE_API_TOKEN" \
  -o mgb.xml "https://SEU-GEONODE/api/v2/mgb/resources/123/iso19115-3/"
curl -X POST -H "Authorization: Bearer $GEONODE_API_TOKEN" \
  -H "Content-Type: application/xml" --data-binary @mgb.xml \
  "https://SEU-GEONODE/api/v2/mgb/resources/456/iso19115-3/"
```

O XML contém elementos ISO para título, resumo, propósito, edição, data e tipo
de data, categoria temática, crédito nativo, identificador do metadado, escopo,
contato e datas do metadado. O identificador MGB é lido de seu elemento ISO;
ele não é duplicado no registro auxiliar. O identificador interno `uuid` do
GeoNode nunca é copiado para outro recurso.

Os demais campos MGB, inclusive objetos e listas de responsáveis, restrições,
qualidade, linhagem, distribuição e serviço, são preservados **sem perdas** num
registro `MGB2-JSON-v1:` codificado em Base64 dentro do elemento ISO
`mri:supplementalInformation/gco:CharacterString`. Os campos nativos sem
correspondência direta nesta versão viajam no mesmo registro, separados dos
38 campos MGB. O JSON é texto de intercâmbio do addon, não um vocabulário ISO
para esses campos. Um cliente ISO externo consegue ler os elementos diretos,
mas não consegue interpretar o registro auxiliar sem este addon. Portanto a
troca semântica completa com softwares ISO/MGB de terceiros **ainda depende de
um mapeamento XML elemento a elemento**. Não atribua ao documento conformidade
semântica completa com todas as regras do MGB 2.0 apenas porque ele passa no XSD.
Os recursos com escopo `service` usam `mri:MD_DataIdentification` e conservam
`mgb_service` no registro auxiliar; a emissão de `srv:SV_ServiceIdentification`
também faz parte do mapeamento semântico pendente. Escopos distintos de
`dataset`, `series` e `service` são rejeitados neste contrato.

| Grupo | Campos | Representação nesta versão |
|---|---|---|
| Nativos diretos | `title`, `abstract`, `purpose`, `date`, `date_type`, `edition`, `category`, `attribution` | Elementos `mri`/`cit` correspondentes. |
| MGB direto | `mgb_metadata_identifier` | `mdb:metadataIdentifier/mcc:MD_Identifier`. |
| MGB direto e auxiliar | `mgb_metadata_scope`, `mgb_metadata_date_info` | `mdb:metadataScope` e `mdb:dateInfo`; registro auxiliar conserva todos os detalhes e datas parciais. |
| MGB auxiliar de metadados | `mgb_metadata_default_locale`, `mgb_parent_metadata`, `mgb_metadata_contact`, `mgb_metadata_standard`, `mgb_metadata_profile`, `mgb_metadata_linkage`, `mgb_metadata_constraints` | Registro versionado em `mri:supplementalInformation`. |
| MGB auxiliar de identificação | `mgb_status`, `mgb_credit`, `mgb_point_of_contact`, `mgb_citation_identifier`, `mgb_citation_responsible_party`, `mgb_citation_series`, `mgb_citation_isbn`, `mgb_citation_issn`, `mgb_citation_online_resource`, `mgb_resource_locale`, `mgb_spatial_resolution`, `mgb_extent_description`, `mgb_extent_geographic`, `mgb_extent_vertical`, `mgb_additional_documentation`, `mgb_resource_maintenance`, `mgb_graphic_overview`, `mgb_resource_specific_usage`, `mgb_resource_constraints`, `mgb_associated_resource` | Registro versionado em `mri:supplementalInformation`. |
| MGB auxiliar técnico | `mgb_spatial_representation`, `mgb_reference_system`, `mgb_content_info`, `mgb_portrayal_catalogue`, `mgb_distribution`, `mgb_lineage`, `mgb_data_quality`, `mgb_service` | Registro versionado em `mri:supplementalInformation`. |

## Regras de importação e auditoria

- O XML deve ter até 2 MiB; DTD, entidades externas, XML malformado, versão de
  registro desconhecida, campo MGB desconhecido e violação do JSON Schema são
  rejeitados com erro 422. O XML 19139 antigo e documentos externos sem o
  registro `MGB2-JSON-v1:` são rejeitados de forma explícita nesta rota.
  Elementos ISO não mapeados são rejeitados. A rota não carrega os XSDs remotos
  em cada requisição; a conformidade XSD do serializador é verificada nos
  testes com o pacote oficial de schemas.
- Um campo ausente no registro auxiliar preserva o valor armazenado. Campo
  enviado explicitamente vazio segue a regra existente do handler: limpeza no
  modo gradual, rejeição se obrigatório no modo estrito. Datas parciais
  permitidas no MGB ficam preservadas no registro auxiliar; não são inseridas
  como `gco:Date` inválido. A data nativa continua no elemento ISO principal.
- A validação dos campos MGB ocorre antes de escrever. Campos nativos passam
  pelos handlers do GeoNode. A importação inteira usa uma transação: erro em
  qualquer campo desfaz os valores nativos, MGB e eventos de auditoria.
- Cada campo MGB gravado ou limpo gera o evento `saved`/`cleared` já usado pelo
  editor, com o usuário da importação; conteúdo anterior/novo não é guardado
  no log. Exportação e importação bem sucedidas também geram logs
  `mgb_xml_exported` e `mgb_xml_imported` com recurso e ator, sem valores.

## Verificação

Os testes locais cobrem ida e volta de conjunto de dados, série e serviço,
campos repetíveis, responsáveis, restrições, qualidade, linhagem, datas
parciais, versões inválidas e XML 19139 rejeitado. Os testes de integração
exercitam a rota e a auditoria em PostgreSQL.

Para testar o XSD oficial sem depender de rede durante o teste, obtenha um
checkout de `https://github.com/ISO-TC211/schemas`, além de `xlink.xsd` e
`xml.xsd` da W3C, e defina `MGB_ISO_SCHEMA_ROOT`, `MGB_XLINK_XSD` e
`MGB_XML_XSD`. O teste `test_export_validates_against_official_iso_xsd_when_available`
resolve os imports do XSD localmente; usa o GML disponível no checkout ISO.

```bash
cd addons/geonode_mgb
pytest tests/test_xml_iso.py
cd ../..
docker compose run --rm --no-deps --entrypoint python django \
  manage.py test geonode_mgb.tests_integration --noinput --keepdb
```

O `mdb.xsd` confere a estrutura XML. Restrições de cardinalidade condicionais
e vocabulários do perfil MGB precisam de validação de conformidade adicional
com `python manage.py mgb_schema conformity`.

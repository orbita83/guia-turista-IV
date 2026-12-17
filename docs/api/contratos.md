# Contratos da API

Este documento separa os contratos executáveis hoje dos endpoints futuros descritos
na arquitetura de referência. Os contratos abaixo incluem as entregas atuais do
Backend; os itens ainda sem dependências ou responsável definidos permanecem futuros.

## API FastAPI executável

Base REST: `/api/v1`. As respostas de sucesso usam JSON, exceto SSE e as operações
que retornam `204 No Content`.

| Método e caminho | Contrato | Identidade |
| --- | --- | --- |
| `POST /api/v1/auth/restore-google` | saída `{ usuario, session_started_at, session_duration_ms }` | JWT visitante obrigatório; restaura conta Google vinculada enquanto a sessão visitante for válida, emite cookie JWT `guia_access_token` e remove o visitante temporário (401 sem vínculo ou vencido) |
| `GET /api/v1/auth/session` | `{ usuario, google_client_id, ufs, session_started_at, session_duration_ms, visitor_remaining_ms, telemetria_operacional }` | JWT opcional (Bearer ou cookie `guia_access_token`); `usuario.tipo` em `"local" \| "google" \| "visitante"`; métricas presentes apenas em sessão ativa |
| `GET /api/v1/operacao/telemetria` | `{ uptime_seconds, total_roteiros_persistidos, requisicoes_http_ativas }` | JWT obrigatório; 401 sem autenticação |
| `POST /api/v1/auth/google` | entrada `{ credential }`; saída `{ usuario, session_started_at, session_duration_ms }` | valida audiência, emissor Google e `email_verified`, cria/atualiza conta no PostgreSQL e grava cookie JWT `guia_access_token` (401 inválida; 409 e-mail já em conta local) |
| `POST /api/v1/auth/visitor` | saída `{ usuario, session_started_at, session_duration_ms }` | cria conta visitante no PostgreSQL com validade de 2 horas, grava cookie JWT `guia_access_token` e preserva vínculo com conta Google |
| `POST /api/v1/auth/logout` | `204` | apaga cookie `guia_access_token` e remove conta visitante ativa e dados temporários |
| `GET /api/v1/roteiros/minhas-viagens` | `{ viagens: [...] }` sem traçado nem relevo | JWT obrigatório; lista somente os roteiros da identidade ativa; `offset` (≥ 0) e `limit` (1 a 100, padrão 100) |
| `GET /api/v1/roteiros/{roteiro_id}` | `{ viagem }` completa | JWT obrigatório; viagem inexistente ou de outra conta responde `404` |
| `GET /api/v1/roteiros/minhas-viagens/json` | metadados legados e envelope `usuarios` contendo somente a identidade ativa | JWT obrigatório; exportação compatível e isolada |
| `POST /api/v1/roteiros/planejar` | origem/destino e parâmetros opcionais de duração, perfis, veículo e passageiros; saída `{ viagem, aviso }` | JWT obrigatório |
| `PATCH /api/v1/roteiros/{roteiro_id}/visitas` | entrada `{ atrativo_id, visitado }`; saída com os IDs visitados atualizados | JWT obrigatório; altera somente roteiro da identidade ativa |
| `POST /api/v1/roteiros/stream-guia` | entrada `{ destino, dias_estadia?, estilo_viagem?, clima_info?, atrativos?, gastronomia? }`; resposta HTTP 200 `text/event-stream` | JWT obrigatório, inclusive visitante |
| `DELETE /api/v1/roteiros/{roteiro_id}` | `204` | JWT obrigatório; exclusão limitada à identidade ativa |

Na lista, cada viagem vem sem `rotas`, `percurso.geometria`, `percurso.alternativas`,
`percurso.altimetria` e `percurso.perfilElevacao`, da mais recente para a mais antiga.
Parâmetro fora do contrato responde `422`. A exportação `/minhas-viagens/json` segue completa.

### Indicadores operacionais

`uptime_seconds` (número não negativo, em segundos) mede o tempo desde a
inicialização do processo FastAPI atual. Não é o uptime do host ou do conjunto de
workers. `total_roteiros_persistidos` (inteiro não negativo) é a soma dos
roteiros dos usuários efetivamente gravados no arquivo de persistência; viagens
temporárias de visitantes, mantidas apenas em memória, não entram nessa soma.
`requisicoes_http_ativas` conta as requisições HTTP em andamento neste processo,
incluindo a própria consulta de telemetria; não é contagem de conexões TCP.
`/metrics` exporta a mesma grandeza como `http_requests_in_flight`.

Ambos os indicadores são obtidos pelo endpoint autenticado de telemetria e,
quando há sessão ativa, também pelo `telemetria_operacional` da resposta
de `GET /auth/session`. O frontend aproveita o contrato na inicialização e
consulta o endpoint para atualizar os números. Falhas de acesso devem ser
indicadas como indisponibilidade, sem inventar valores. A resposta de sessão
sem autenticação contém `telemetria_operacional: null`.

O planejamento mantém os campos de viagem já produzidos pelo Flask: `id`, `criado_em`,
`origem`, `destino`, `clima`, `percurso`, `dicas_destino` e `diagnostico_ia`; também
retorna o objeto `telemetria`. Cidades
são higienizadas e limitadas a 80 caracteres; origem e destino vazios retornam `422`.

O frontend aceita, quando presentes, `clima.sensacao`, `clima.condicao`,
`clima.icone`, `percurso.geometria` (lista de pelo menos duas coordenadas
`[latitude, longitude]`), `rotas`, `atrativos` e `atrativosVisitadosIds`.
Também admite `percurso.perfilElevacao` e `rotas[].perfilElevacao` como listas de
amostras `{ distanciaKm, altitudeM }` com distâncias crescentes dentro da rota.
Viagens novas incluem `atrativos` e `atrativos_fonte: "catalogo_local"`, vindos do
catálogo limitado mantido no backend; destinos não cadastrados recebem lista vazia.
Os dados são indicativos e devem ser confirmados antes da visita. IDs são preservados
no histórico da viagem. Viagens antigas sem lista são enriquecidas na leitura quando
o destino corresponde exatamente ao catálogo, sem alterar os dados persistidos. O cliente
valida campos opcionais em runtime. O formato enriquecido `rotas` segue proposto.
Solicitações iguais da mesma identidade têm bloqueio de concorrência e cooldown de
quatro segundos, respondendo `409`. Falhas HTTP não tratadas pelos fallbacks dos
provedores respondem `502`.

### Validação de cidades e UFs

A entrada é validada pelo schema Pydantic `TripCreateRequest` antes de qualquer
integração; violações retornam `422` com a lista de erros em `detail`.

| Campo | Tipo | Obrigatório | Regra |
| --- | --- | --- | --- |
| `origem_cidade`, `destino_cidade` | string | sim | espaços externos removidos; não vazio após `strip`; 1 a 80 caracteres; acentos preservados |
| `origem_uf`, `destino_uf` | string | não (default `""`) | normalizado para maiúsculas sem espaços externos; deve pertencer às 27 siglas oficiais |

Política aplicada:

- **UF válida:** uma das 27 siglas (`AC`, `AL`, ..., `TO`). `pe`, `Pe` e `" ba "`
  são normalizadas para `PE` e `BA`.
- **UF inválida:** qualquer valor não vazio que não seja uma sigla oficial (`XX`,
  `ZZ`, `SAO`, `P`) retorna `422` apontando o campo (`origem_uf`/`destino_uf`).
- **UF ausente ou vazia:** `""` é aceita e mantida como `""` para preservar o
  consumidor legado do frontend, que não exige UF para o visitante. Não há inferência
  a partir da cidade.
- **Cidade vazia/só espaços ou acima de 80 caracteres:** `422`.
- **Cidade inexistente na UF informada:** quando a UF é informada e a
  geocodificação confirma que a cidade não pertence àquela UF (ex.: `"Gramado - BA"`
  ou cidade inexistente), `POST /api/v1/roteiros/planejar` responde `422` com
  `{"detail": "A cidade \"<cidade>\" não foi encontrada na UF <UF>."}` e não
  persiste viagem. Se o serviço de geocodificação estiver fora do ar, o
  planejamento mantém o fallback degradado.
- **Compatibilidade legada:** a leitura de viagens históricas mantém os campos
  originais, inclusive desconhecidos, sem inventar valores nem descartar dados.

Os serviços usam os schemas de altimetria, veículos, paradas e custos em
`app/backend/app/schemas/roteiros.py`. Seus resultados são incluídos nos campos
adicionais da viagem legada; esses detalhes ainda não estão totalmente tipados no
schema de resposta OpenAPI.

`viagem.clima` mantém `temperatura`, `umidade` e `vento`, e também retorna
`sensacao_termica` e `condicao`, consultadas no Open-Meteo. `condicao` traduz códigos
WMO suportados para descrições em português; campos ausentes, inválidos ou códigos
desconhecidos são retornados como `"N/D"`, preservando as demais medições válidas.

`viagem.telemetria.duracoes_etapas_ms` contém durações em milissegundos para
geocodificação de origem/destino, clima, roteamento, guia, altimetria da rota principal e total dos serviços
integrados. `viagem.telemetria.provedores` sinaliza `disponivel`, `indisponivel` ou
`nao_consultado`; Open-Elevation é consultado quando há geometria válida. A duração de uma etapa inclui o tratamento local mesmo quando o
provedor não é consultado; tempos de etapas concorrentes se sobrepõem. O cabeçalho
`X-Process-Time` mede o tempo até o início da resposta HTTP e inclui etapas fora
do total de serviços; não representa o RTT nem o tempo total percebido pelo cliente.

Exemplo dos campos de clima e telemetria:

```json
{
  "clima": {
    "temperatura": "28.5 °C",
    "sensacao_termica": "29.0 °C",
    "umidade": "35%",
    "vento": "12.0 km/h",
    "condicao": "Parcialmente nublado"
  },
  "telemetria": {
    "duracoes_etapas_ms": {
      "geocodificacao_origem_ms": 42.1,
      "geocodificacao_destino_ms": 40.3,
      "clima_ms": 125.2,
      "roteamento_ms": 180.4,
      "guia_ms": 310.5,
      "total_servicos_ms": 620.8
    },
    "provedores": {
      "open_meteo_geocoding": "disponivel",
      "open_meteo_weather": "disponivel",
      "osrm": "disponivel",
      "gemini": "disponivel",
      "open_elevation": "nao_integrado"
    }
  }
}
```

`viagem.percurso` preserva `distancia`, `tempo` e `modal` e inclui `status`, `motivo`,
`geometria` e `alternativas`. A geometria principal é a linha completa retornada pelo
OSRM. Cada ponto é `[latitude, longitude]` em graus decimais, compatível com
`CoordenadaGPS` no Frontend. O OSRM fornece GeoJSON na ordem `[longitude, latitude]`;
o Backend valida e converte cada ponto para a ordem do contrato antes de responder.
Distância e duração mantêm as strings formatadas existentes.

`alternativas` contém somente rotas adicionais efetivamente retornadas pelo OSRM. Cada
item possui `geometria`, `distancia` e `tempo`; se o roteador não fornecer uma rota
alternativa utilizável, a lista é vazia. O Backend não sintetiza nem interpola rotas.
Quando a rota principal estiver indisponível ou inválida, `status` será
`"indisponivel"`, `geometria` e `alternativas` serão vazias e `motivo` identificará a
causa; os textos de distância e duração de fallback existentes são mantidos.

Exemplo de sucesso:

```json
{
  "viagem": {
    "percurso": {
      "distancia": "1674.6 km",
      "tempo": "21h 38min de carro",
      "modal": "carro",
      "status": "disponivel",
      "motivo": null,
      "geometria": [
        [-8.05, -34.9],
        [-8.42, -35.03],
        [-9.1, -35.2]
      ],
      "alternativas": [
        {
          "distancia": "1690.2 km",
          "tempo": "22h 4min de carro",
          "geometria": [
            [-8.05, -34.9],
            [-8.5, -35.1],
            [-9.1, -35.2]
          ]
        }
      ]
    }
  },
  "aviso": null
}
```

Exemplo de indisponibilidade sem linha reta substituta:

```json
{
  "percurso": {
    "distancia": "Sem rota direta",
    "tempo": "Considere voos ou barcos",
    "modal": "alternativo",
    "status": "indisponivel",
    "motivo": "sem_rota",
    "geometria": [],
    "alternativas": []
  }
}
```

Os motivos atuais incluem `coordenadas_invalidas`, `sem_rota`, `timeout`,
`falha_http`, `falha_rede`, `resposta_malformada`, `resposta_invalida` e
`geometria_invalida`.
Para falhas de consulta e respostas inválidas, a distância é apresentada como
`Rota indisponível`; `Sem rota direta` é reservado à resposta `sem_rota` do OSRM.
`percurso.geometria` é opcional e contém pontos `[latitude, longitude]` convertidos do
GeoJSON retornado pelo OSRM. Sem geometria válida, o planejamento permanece disponível,
mas o botão GPX não exporta um traçado estimado. O download da viagem persistida
usa o endpoint autenticado de GPX abaixo; o gerador local anterior permanece como
alternativa de compatibilidade para consumidores que o chamam diretamente.

### Streaming do guia

O SSE gera um guia separado; não cria nem atualiza a viagem persistida. Usa eventos
`telemetry` com `{stage, requestId, serverTimestamp, session, elapsedStreamMs}`,
`chunk` com `{chunk, done:false}`, `replace` com `{text, done:false}` e `done` com
`{done:true, text, diagnostico_ia}`. Erros terminais usam `error` com código e mensagem
seguros. Uma contingência pode substituir os fragmentos antes da conclusão.

Sessão e payload inválidos retornam 401/422 antes do stream. Pedidos equivalentes
ativos da mesma sessão retornam 409; a chave inclui o payload validado e o usuário.
Esse bloqueio SSE vale apenas no processo e é liberado ao concluir, falhar ou cancelar.
É distinto do cooldown de quatro segundos do endpoint JSON. Após iniciar a resposta,
uma falha terminal é um evento SSE, não outro status HTTP.

Veja [apresentação e exemplos de requisição](../operacao/apresentacao-aluno-4.md).

### Sessão e isolamento

A identidade é obtida exclusivamente do cookie de sessão assinado pelo backend. O
cliente não pode escolher uma identidade enviando `X-User-Id`; esse header não é
aceito como autenticação. Cookies são enviados com credenciais e devem ser protegidos
por HTTPS em produção. O login Google valida o campo `aud` contra `GOOGLE_CLIENT_ID`.
Todas as viagens ficam no PostgreSQL (`trips` e `visited_attractions`), filtradas
pelo `id` do token. Visitantes têm as viagens apagadas junto com a conta, ao sair
ou quando a sessão de 2 h expira. Em `/minhas-viagens/json`, a chave de `usuarios` e
o `perfil.id` são o `id` do usuário, inclusive para visitante. `DELETE` de viagem
inexistente, alheia ou com ID que não é UUID responde 204 sem efeito; GPX e
`PATCH /visitas` respondem 404 nesses casos.

Ao trocar de uma sessão Google para visitante, o Backend guarda o perfil Google
validado e sua expiração no cookie de sessão assinado; o conteúdo de perfil salvo pelo
Frontend não autentica ninguém. `POST /api/v1/auth/restore-google` exige a sessão
visitante válida e o vínculo não expirado, restaura somente a identidade Google e
descarta os dados temporários do visitante sem mesclá-los. Login em outra conta,
logout e expiração removem a possibilidade de restauração. O vínculo dura no máximo
duas horas.

Cada cookie é associado a uma sessão ativa registrada no processo do Backend.
Troca de identidade, logout e restauração revogam o identificador anterior, de
modo que sua reapresentação seja recusada. O registro é mantido em memória:
reiniciar a API encerra as sessões, e uma implantação com múltiplos processos
precisa de um armazenamento compartilhado e atômico para sessões e revogações.

`PATCH /api/v1/roteiros/{roteiro_id}/visitas` recebe `{ "atrativo_id": "...",
"visitado": true }` e retorna `roteiro_id`, `atrativo_id`, `visitado` e
`atrativos_visitados_ids`. A atualização é atômica por usuário/roteiro; IDs de
roteiros pertencentes a outra identidade retornam `404`.
Quando a viagem possui uma lista estruturada persistida, IDs que não pertencem a
essa lista retornam `422`; registros legados sem lista mantêm compatibilidade.
Origens configuradas em `CORS_ORIGINS` podem realizar o preflight de `PATCH`
com credenciais e `Content-Type: application/json`.

`GET /api/v1/auth/session` retorna `visitor_remaining_ms` para visitantes ativos,
medido pelo servidor a partir do vencimento da sessão assinada. Para outras
identidades ou sessões ausentes, o campo é `null`. Consultar a sessão não renova
o prazo; o contador no navegador é informativo e a expiração é validada pelo servidor.

`POST /api/v1/roteiros/planejar` aceita opcionalmente `duracao_dias` (1 a 5),
`perfis` e os parâmetros do veículo usados pelo formulário. Os campos de veículo
são validados conforme a propulsão; parâmetros incompatíveis são rejeitados com
`422`. Quando informados, são salvos em `viagem.parametros` e retornam no histórico.
Viagens anteriores podem não conter esse objeto. Os parâmetros salvos ainda não
representam, por si só, uma garantia de custo final da viagem.

A nova viagem é registrada por `BackgroundTasks` após a resposta do planejamento.
Assim, uma consulta imediata ao histórico pode anteceder a gravação. O cliente
mantém o resultado recém-gerado até a reconciliação com o histórico; falhas de
disco não são convertidas em sucesso de persistência.

### Exportação GPX 1.1

`GET /api/v1/roteiros/{trip_id}/exportar/gpx` exige a sessão ativa e busca somente
uma viagem da identidade autenticada. `alternative=-1` (padrão) exporta a rota
principal; índices `0..n` selecionam uma alternativa salva. A resposta `200` usa
`Content-Type: application/gpx+xml` e `Content-Disposition: attachment`, com XML
GPX 1.1, waypoints de origem/destino e paradas disponíveis. Amostras de elevação
são incluídas quando a altimetria da rota selecionada está disponível. A geometria
vem do traçado OSRM salvo; pontos ausentes ou inválidos não são inventados.
Retorna `401` sem sessão, `404` para viagem alheia/inexistente e `422` para
alternativa ou geometria inválida. O nome do arquivo é sanitizado no servidor.

Quando a geometria rodoviária está disponível, o planejamento consulta a altimetria
em paralelo ao guia e retorna o resultado em `percurso.altimetria` e nas respectivas
alternativas. O status e a duração da consulta da rota principal aparecem em
`telemetria`; falhas não substituem as amostras por
valores fictícios e não impedem o salvamento da viagem.

Quando o veículo é informado, `percurso.autonomia` e a autonomia de cada
alternativa com geometria válida contêm o cálculo do serviço de paradas. A distância
para projetar pontos é calculada sobre a geometria; o veículo parte com 100% de
tanque ou bateria. As paradas projetadas não são postos confirmados. O cálculo não
usa ajuste de relevo sem fator quantitativo validado.

Com distância OSRM e parâmetros de consumo e preço válidos, `percurso.custos`
e os custos das alternativas trazem estimativas e rateio para `passageiros` (1 a 8,
padrão 1). Sem fonte de pedágio, `total_completo` é falso: o valor e as cotas são
parciais. O custo de propulsão usa a distância numérica do OSRM, os preços fornecidos
e não aplica ajuste de relevo sem fator validado.

Na geração inicial do guia, duração e perfis validados são encaminhados ao
provedor como contexto. Na retransmissão SSE, a duração e todos os perfis são
enviados como `dias_estadia` e `estilo_viagem`; o conteúdo gerado pode variar.

### Erros e cabeçalhos

- `401`: sessão ausente/expirada ou credencial Google inválida;
- `409`: planejamento duplicado ativo ou dentro do cooldown;
- `404`: roteiro não encontrado para a identidade ativa;
- `422`: payload inválido;
- `502`: falha de transporte em provedor necessária à operação.
- `X-Process-Time`: duração até os cabeçalhos em milissegundos; não mede o corpo SSE inteiro;
- `X-Request-ID`: preserva um ID válido enviado ou gera um identificador seguro.

Em chamadas cross-origin, os dois cabeçalhos de resposta são expostos por CORS.
No frontend, uma resposta `422` no formato FastAPI `detail: [{loc, msg}]` associa
mensagens aos campos conhecidos do formulário. Formatos desconhecidos mantêm uma
mensagem geral segura; essa leitura não altera o contrato do servidor.

### Operação

| Método e caminho | Resposta | Estado |
| --- | --- | --- |
| `GET /healthz` | `{ status: "ok" }` | executável |
| `GET /readyz` | `{ status: "ready" }` ou `503 { status: "unavailable" }` | verifica recursos locais do lifespan e conectividade com o PostgreSQL (`SELECT 1`); não afirma saúde de provedores externos |
| `GET /metrics` | métricas HTTP, circuit breakers e ciclo SSE | executável; registro local ao processo |
| `GET /circuits` | `{ circuit_breakers: [...] }` | diagnóstico dos circuitos |
| `GET /docs`, `GET /redoc` | OpenAPI interativo | executável |

### Documentação interativa

O `/docs` (Swagger) e o `/redoc` mostram todas as rotas, com resumo em português,
erros possíveis e exemplos nos corpos de entrada. Para usar uma rota com cadeado
pelo `/docs`:

1. Crie a conta em `POST /api/v1/usuarios/` (o exemplo já vem preenchido).
2. Clique em **Authorize** e informe o e-mail no campo `username` e a senha. O
   Swagger chama `POST /api/v1/auth/token` e passa a enviar o Bearer.
3. Chame `POST /api/v1/roteiros/planejar`, `GET /api/v1/roteiros/minhas-viagens`
   e `DELETE /api/v1/roteiros/{trip_id}`.

O OpenAPI não representa eventos SSE. A descrição de `POST /api/v1/roteiros/stream-guia`
lista os eventos, e o Swagger mostra a resposta inteira só no fim; para acompanhar
os eventos chegando, use `curl -N`. O teste `tests/api/test_openapi.py` garante que
toda rota tem resumo e tag, que rota protegida declara 401 e que os exemplos de
entrada são aceitos.

### Conta com e-mail e senha e JWT

Autenticação unificada por PostgreSQL e JWT (issues #27 e #29). Todas as rotas autenticadas — `/usuarios/*`, `/roteiros/*`, `/operacao/telemetria` e `/auth/session` — aceitam JWT por header `Authorization: Bearer` ou pelo cookie `guia_access_token`.

| Rota | Sucesso | Erros |
| --- | --- | --- |
| `POST /api/v1/usuarios/` | 201 | 409, 422 |
| `GET /api/v1/usuarios/me` | 200 | 401 |
| `GET /api/v1/usuarios/{id}` | 200 | 401, 403, 422 |
| `PUT /api/v1/usuarios/{id}` | 200 | 401, 403, 409, 422 |
| `DELETE /api/v1/usuarios/{id}` | 204 | 401, 403, 422 |
| `POST /api/v1/auth/token` | 200 | 401, 422 |
| `POST /api/v1/auth/refresh_token` | 200 | 401 |
| `POST /api/v1/auth/google` | 200 | 401, 409, 422 |
| `POST /api/v1/auth/visitor` | 200 | — |
| `POST /api/v1/auth/restore-google` | 200 | 401 |
| `POST /api/v1/auth/logout` | 204 | — |

- **Cadastro e `PUT`:** corpo `{ nome, email, senha }`, sem campo extra. `nome` tem
  de 1 a 120 caracteres, `email` até 254 e `senha` de 8 a 128. O e-mail é gravado em
  minúsculas. O `PUT` substitui os três campos e responde `403` para contas que não
  sejam do tipo `local` (`google` ou `visitante`).
- **Resposta da conta:** `{ id, nome, email, tipo }`. Nunca traz senha nem hash.
- **Login com senha:** formulário `application/x-www-form-urlencoded` com `username`
  (o e-mail) e `password`, o mesmo formato do botão Authorize do `/docs`. E-mail
  inexistente e senha errada recebem a mesma resposta 401.
- **Login Google e visitante:** `/auth/google` exige `aud`, `iss`
  (`accounts.google.com` ou `https://accounts.google.com`), `email_verified` e `sub`,
  retornando `409` se o e-mail já existir em conta `local`. `/auth/visitor` cria
  conta temporária de 2 horas (`expires_at`), limpa visitantes vencidos e guarda o
  vínculo `restores_user_id` quando vem de uma conta Google (permitindo retorno via
  `/auth/restore-google` dentro da janela ativa). Ambos emitem o cookie
  `guia_access_token`.
- **Logout:** `/auth/logout` limpa o cookie `guia_access_token` e remove do banco a
  conta `visitante` ativa, preservando contas `local` e `google` (sem lista de
  revogação em servidor para tokens `local`/`google` já emitidos).
- **Token:** `{ access_token, token_type: "bearer", expires_in }`, também gravado no
  cookie `guia_access_token` (`HttpOnly`, `SameSite=Lax`, `Path=/api/v1`; `Secure`
  conforme `SESSION_COOKIE_SECURE`). Validade de `ACCESS_TOKEN_EXPIRE_MINUTES`
  (30), limitada por `expires_at` no caso de visitante. Claims: `sub` (id),
  `auth_time` e `exp`.
- **Renovação:** exige token ainda válido e conta dentro da validade, respondendo
  401 depois de 8 horas desde `auth_time`, que a renovação preserva.
- **Leitura do token:** `Authorization: Bearer` ou cookie; com os dois, vale o
  Bearer. Todo 401 traz `WWW-Authenticate: Bearer`.
- **Autorização:** `/usuarios/{id}` de outra conta responde 403, antes de consultar
  o alvo. Remover a conta apaga as viagens dela por cascata.
- **Configuração:** `SECRET_KEY` (obrigatória, 32 caracteres ou mais), `ALGORITHM`
  (`HS256`) e `ACCESS_TOKEN_EXPIRE_MINUTES`. Sem a chave, a API não inicia.

## Rotas antigas aposentadas

As rotas Flask de SSR e formulário (`/`, `/auth/google/callback`, `/auth/demo`,
`/auth/logout`, `/viagens/criar` e `/viagens/deletar/{id}`) foram retiradas após a
SPA passar a consumir a API FastAPI. Os arquivos de template, CSS e JavaScript de
apresentação também foram removidos.

O Flask antigo expunha `/viagens/json`, `/api/viagens/json` e `/api/viagens`, com a
base agregada de todos os usuários. Essas rotas foram aposentadas; o comportamento
de visualizar JSON é migrado em
`GET /api/v1/roteiros/minhas-viagens/json`, que mantém metadados e estrutura
compatíveis, mas inclui somente o usuário autenticado.

## Contratos futuros ainda não implementados

Os itens a seguir constam na arquitetura global, mas não possuem comportamento
correspondente no frontend monolítico atual; ficam fora desta migração:

| Método e caminho | Finalidade descrita | Estado |
| --- | --- | --- |
| `POST /api/v1/roteiros/mapa-rota` | mapa e alternativas | futuro |
| método pendente `/api/v1/roteiros/custos` | calculadora de custos | futuro |
| método pendente `/api/v1/roteiros/compartilhar` | compartilhamento | futuro |
| `/api/v1/telemetria` | diagnóstico de provedores/circuit breakers | futuro |

O serviço de domínio de custos (`app/backend/app/services/custos_service.py`) existe
desde a Issue #29, mas o endpoint `/api/v1/roteiros/custos` continua futuro e não
está registrado no FastAPI. O contrato detalhado do serviço está em
[`custos.md`](./custos.md); a orquestração no planejamento pertence à Issue #23.

O schema executável completo também está publicado pelo FastAPI em `/openapi.json`.

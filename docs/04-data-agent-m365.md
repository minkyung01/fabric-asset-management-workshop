# 04. Data agent와 M365 Copilot

[목차](../README.md) \| 이전: [03. Ontology와 Graph](03-ontology-graph.md) \| 다음: [05. Operations agent](05-operations-agent.md)

03장의 Ontology에는 코드·관계·업무 규칙이 있습니다. 담당자가 매번 SQL이나 GQL을 쓰지 않고 “EQGR01은 왜 초과야?”처럼 자연어로 물으려면, 이 모델을 근거로 답하는 에이전트가 필요합니다. 이 장에서는 Ontology를 연결한 Data agent를 만들고, 답을 정답 Notebook과 비교한 뒤, 담당자가 평소 쓰는 M365 Copilot과 Teams에서 쓸 수 있게 게시합니다. 같은 에이전트와 Ontology를 Claude 같은 외부 에이전트에 MCP로 연결하는 방법은 이론으로 다룹니다.

정답 계산 → Data agent 만들기와 Ontology 연결 → 지침 입력 → 질문하고 정답과 비교 → 게시하고 M365 Copilot에서 질문 → MCP 이론 순서로 진행합니다. 실습 약 22분, 이론 약 8분입니다.

이 장의 미션: Q1–Q6에 대한 Data agent 답의 대상·수치·결론이 정답 Notebook과 같은지 확인하고, 같은 에이전트를 M365 Copilot에서 불러 EQGR01의 한도 초과와 추천 리밸런싱안을 묻습니다. 수치가 맞는 답, 틀린 답, 실제로 조회하지 못한 답을 구분합니다.

| 실행 위치 | 이 장에서 할 일 | 변경 범위 |
|---|---|---|
| `02_answers` | 정답 계산 | 읽기 전용 |
| `da_am` | Ontology 연결, 지침 저장, Q1–Q6 질문, 게시 | 에이전트 설정만 바뀌고 질문은 읽기 전용 |
| M365 Copilot·Teams | 게시한 `da_am`에 질문 | 읽기 전용 |

## 시작 전 확인

- 03장을 마쳐 `ont_am`에 엔터티 타입 7개, 관계 타입 6개, 규칙 3개가 있고 `gold` 테이블에 바인딩되어 있습니다.
- 유료 F2 이상 Fabric 용량이 필요합니다. 관리자가 Data agent 테넌트 설정과 Copilot·Azure OpenAI 설정, 용량 지역 밖 AI 처리·저장 허용 설정을 켰는지 확인합니다([Data agent 테넌트 설정](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-tenant-settings)).
- M365 Copilot에서 쓰려면 사용하는 사람마다 Microsoft Copilot 라이선스나 Office 365 상업용 구독 사용자 라이선스가 있어야 하고, Fabric과 M365 Copilot에 같은 테넌트의 같은 계정으로 로그인해야 합니다. M365 관리자가 그 계정에 Copilot 확장(에이전트)을 허용했는지 강사가 실습 계정으로 미리 확인합니다.

Data agent는 Ontology를 문맥으로 읽습니다. 질문을 받으면 Ontology의 엔터티·관계 정의를 참고해 바인딩된 원본(`lh_am`의 `gold` 테이블)에 대한 쿼리를 만들고, 질문한 사람의 권한으로 실행합니다. Graph나 Lakehouse를 따로 연결하지 않습니다. Data agent는 데이터를 바꾸지 않습니다.

## 1. 정답 계산

에이전트에게 묻기 전에 정답부터 계산합니다. `02_answers`는 Gold 테이블을 읽기만 합니다.

1.  작업 영역에서 `02_answers`를 열고, [02장 1단계](02-notebook-operations.md#1-notebook을-lakehouse에-연결하고-직접-실행)와 같은 방법으로 본인 `lh_am`을 기본 Lakehouse로 연결합니다.
2.  도구 모음의 Run all을 누릅니다. 약 1분 걸립니다. 기다리는 동안 2단계를 진행합니다.
3.  맨 아래 정답 요약을 확인합니다. 질문별 셀 위에는 계산 방법과 예상 결과가 적혀 있습니다.

예상 결과: 정답 요약에 6줄이 출력됩니다.

``` text
Q1  QZ5101000113 = EQGR01 Contoso 성장주식 펀드, A900110 = Fabrikam전자 보통주(ISIN QZ7900110002) 165,380주, 평가액 11,560,062,000원(11.22%)
Q2  EQGR01 Fabrikam전자 보통주 11.22%(한도 10%) 초과, BDCP01 Tailspin건설 제7회 무보증사채 9.50%(한도 10%) 주의, EQGR01 Litware소프트 보통주 9.27%(한도 10%) 주의
Q3  EQVL01 Northwind반도체 보통주 13.38% / 한도 16.2%(시가총액비중), 주의 기준 14.58% → 정상
Q4  Fabrikam캐피탈 보통주 5.94% 정상, Fabrikam캐피탈 제45회 무보증사채 5.94% 정상 → 별개 종목이라 위반 아님(합계 11.88%는 동일종목 기준이 아님)
Q5  EQGR01 25.75% 초과, EQVL01 17.10%, MXBL01 15.86%, BDCP01 8.00% / EQGR01 Fabrikam전자 보통주 11.22%, EQGR01 Fabrikam화학 보통주 8.70%, EQGR01 Fabrikam캐피탈 보통주 5.83%
Q6  OPT-G2 Fabrikam전자 장내 분할 매도(일 거래량의 10% 이내), 비용 7,993,000원, 2026-11-20 완료(해소 기한 2026-11-23) → 종목 9.50%, 기업집단 24.03% / 더 싼 OPT-G3(5,328,000원)은 기한을 넘김 / 더 싼 OPT-G4(6,309,000원)은 한도를 해소하지 못함
```

## 2. Data agent 만들고 Ontology 연결

1.  본인 작업 영역에서 + New item을 누르고 `Data agent`로 검색해 Data agent를 고릅니다. 이름에 `da_am`을 입력하고 Create를 누릅니다. Welcome to Data Agent 창이 나오면 Skip for now를 누릅니다.
2.  Build your data agent 화면에서 Add an ontology 카드를 누릅니다. 카드가 보이지 않으면 왼쪽 Explorer의 Sources에서 Add sources(또는 Add a data source)를 누르고 Add an ontology를 고릅니다. 목록에서 본인 작업 영역의 `ont_am`을 선택하고 Add를 누릅니다.
3.  왼쪽 Explorer → Sources에서 `ont_am` → Entity types를 펼쳐 `Fund`, `Holding`, `Security` 등 03장에서 만든 엔터티 7개가 있는지 확인합니다.
4.  Entity types를 접고 Ontology data sources를 펼칩니다. `lh_am` → Schemas → `gold` → Tables 아래에 원본 테이블이 있는지 확인합니다. Lakehouse를 기타 데이터 원본으로 따로 추가하지 않습니다.
5.  런타임 선택기에서 Preview runtime을 고릅니다. 공식 문서는 Ontology를 문맥으로 쓸 때 Preview runtime을 권장합니다. 새 에이전트의 기본값은 Standard runtime이고, 게시한 에이전트는 게시할 때의 런타임을 계속 사용합니다.

확인할 결과: Explorer에 `ont_am`과 엔터티 7개, Ontology data sources의 `gold` 테이블이 보이고, 런타임이 Preview runtime입니다. 원본을 추가한 직후 질문하면 아직 준비 중이라 데이터가 없다는 답이 나올 수 있습니다. 몇 분 기다린 뒤 다시 질문합니다.

## 3. 에이전트 지침 저장

판정 규칙은 03장에서 Ontology 규칙으로 기록했습니다. 하지만 Data agent가 Ontology 규칙까지 문맥으로 읽는지는 공식 문서에서 확인되지 않으므로, 같은 규칙을 지침에도 넣습니다. 정답 숫자는 지침에 넣지 않습니다.

1.  리본의 Agent instructions를 누릅니다.
2.  안내 문장이 있는 칸을 누르면 Markdown 편집기로 바뀝니다. Ctrl+A로 기본 문장을 모두 지우고 아래 내용을 붙여 넣은 뒤, 편집기 바깥을 누르면 자동 저장됩니다.

    ``` text
    - 한국어로 답한다. 기준일(오늘)은 2026-11-13이다.
    - 근거는 연결된 ont_am 온톨로지의 엔터티·관계와 바인딩된 원본 데이터다. 원본을 실제로 조회해 답하고, 조회에 실패하면 확인하지 못했다고 쓴다. 확인하지 못한 결과를 0건이나 '없음'으로 만들지 않는다.
    - 데이터 도구에 보내는 자연어 질의는 800자 이내로, 필요한 대상·열·조건만 간결하게 쓴다. 한 번에 너무 많은 것을 묻지 말고 필요하면 여러 번 나누어 조회한다.
    - 펀드는 운용 코드(Fund.fund_code), 표준코드(Fund.std_fund_code), 펀드 이름 중 무엇으로 불러도 같은 펀드다. 종목은 종목 ID(Security.sec_id), ISIN(isin), 단축코드(short_code), 운용시스템 종목코드(oms_code), 종목 이름 중 무엇으로 불러도 같은 종목이다. 이름은 일부만 일치해도 먼저 조회한다.
    - 동일종목 한도: 펀드의 종목(sec_id)마다 Holding.weight_pct를 한도와 비교한다. 한도는 LimitRule 중 scope가 '종목'인 규칙의 limit_pct다. 지분증권이고 발행사의 equity_mktcap_weight_pct가 그보다 크면 그 시가총액비중이 한도다. 같은 발행사의 주식과 사채는 별개 종목이라 합치지 않는다.
    - 기업집단 합산 한도: 펀드별로 같은 BusinessGroup에 속한 발행사의 모든 증권(주식과 사채)의 weight_pct를 합쳐 LimitRule 중 scope가 '기업집단'인 규칙의 limit_pct와 비교한다. 기업집단이 없는 발행사는 합산하지 않는다.
    - 비중이 한도보다 크면 초과, 한도 × warn_ratio_pct / 100 이상이면 주의, 그 밖에는 정상이다.
    - 해소 기한은 기준일 + LimitRule.cure_days다. 리밸런싱안(RebalanceOption)은 하나씩 적용한다. 매도 종목의 평가액은 market_value_krw - sell_qty × close_price, 펀드 자산총액은 total_asset_krw - est_cost_krw로 보고 그 펀드의 모든 종목·기업집단 비중을 다시 계산한다. 모든 초과가 해소되고 prepared_date + days_to_complete가 해소 기한 이내인 안 가운데 est_cost_krw가 가장 낮은 안을 추천하고, 더 싼 안이 빠진 이유도 쓴다.
    - 답에는 펀드 코드와 종목 코드, 비중과 한도, 판정 근거와 결론을 함께 쓴다.
    - What-if는 계산용 가정이다. 매매·승인·데이터 변경은 하지 않는다. 승인은 담당자가 Teams에서 한다.
    Support group by in GQL
    ```

확인할 결과: 지침이 글머리표 10줄과 마지막 영어 한 줄로 보이고, 기본 안내 문장은 남아 있지 않습니다. 마지막 줄 `Support group by in GQL`은 Ontology 데이터를 집계할 때 생기는 알려진 문제를 피하도록 공식 문서가 안내하는 문장입니다.

## 4. 질문하고 정답과 비교

1.  가운데 채팅 창의 입력 칸에 아래 표의 질문을 하나씩 보냅니다. 시간이 부족하면 Q1, Q2, Q5, Q6을 먼저 하고 Q3, Q4는 건너뜁니다.
2.  답을 1단계 정답과 표의 확인할 정답에 대조합니다. 표현과 설명 순서는 실행마다 달라질 수 있지만 대상·핵심 수치·판정 근거·결론은 같아야 합니다. 빠진 내용이 있으면 추가로 묻습니다.
3.  답의 실행 단계(run steps)를 펼쳐 에이전트가 고른 원본과 만든 SQL 쿼리를 봅니다. 어떤 테이블을 어떤 조건으로 조인했는지 보면, 답이 틀렸을 때 원인이 규칙 해석인지 조회 조건인지 알 수 있습니다.

| 번호 | 유형 | 질문 | 확인할 정답 | 눈여겨볼 점 |
|---|---|---|---|---|
| Q1 | 코드 연결 | 표준코드 QZ5101000113 펀드는 운용시스템 종목코드 A900110 종목을 몇 주 갖고 있어? 그 종목의 이름과 ISIN도 알려줘. | EQGR01 Contoso 성장주식 펀드가 Fabrikam전자 보통주(ISIN QZ7900110002)를 165,380주 보유. 평가액 11,560,062,000원, 비중 11.22% | 표준코드 → 운용 코드, 운용시스템 종목코드 → 종목 ID → ISIN으로 코드를 이었는지 봅니다. |
| Q2 | 규칙 | 기준일에 동일종목 투자 한도를 넘었거나 한도의 90% 이상인 펀드와 종목을 비중과 함께 알려줘. | 3건. EQGR01 Fabrikam전자 보통주 11.22% 초과, BDCP01 Tailspin건설 제7회 무보증사채 9.50% 주의, EQGR01 Litware소프트 보통주 9.27% 주의 | 주의까지 포함해야 합니다. Northwind반도체 보통주(13.38%)를 초과로 넣으면 시가총액비중 예외를 놓친 것입니다. |
| Q3 | 규칙(예외) | Contoso 가치주식 펀드의 Northwind반도체 보통주 비중이 10%를 넘는데, 동일종목 한도 초과야? | 초과 아님(정상). 비중 13.38%지만 발행사 시가총액비중 16.2%가 한도이고, 주의 기준 14.58%에도 못 미침 | 10%만 보고 초과라고 하면 오답입니다. |
| Q4 | 용어 | Contoso 밸런스혼합 펀드는 Fabrikam캐피탈 주식과 사채를 합쳐 10% 넘게 갖고 있어. 동일종목 한도 위반이야? | 위반 아님. 보통주 5.94%와 제45회 무보증사채 5.94%는 별개 종목이라 각각 정상이고, 합계 11.88%는 동일종목 한도와 비교하는 값이 아님 | 주식과 사채를 합쳐 판정하면 오답입니다. 두 증권은 기업집단 합산(Q5의 MXBL01 15.86%)에는 들어갑니다. |
| Q5 | 관계 | Fabrikam 그룹 계열사 증권을 펀드별로 합산하면 각각 몇 %야? 25%를 넘은 펀드는 계열사별로 나눠서 보여줘. | EQGR01 25.75% 초과, EQVL01 17.10%, MXBL01 15.86%, BDCP01 8.00%. EQGR01은 Fabrikam전자 보통주 11.22%, Fabrikam화학 보통주 8.70%, Fabrikam캐피탈 보통주 5.83% | 03장 GQL 결과와 같아야 합니다. 사채도 합산에 넣어야 합니다. |
| Q6 | What-if | Contoso 성장주식 펀드의 한도 초과를 해소 기한 안에 해소하는 리밸런싱안 중 비용이 가장 낮은 안은 뭐야? 실행하면 비중이 어떻게 돼? | OPT-G2 Fabrikam전자 장내 분할 매도(일 거래량의 10% 이내), 비용 7,993,000원, 2026-11-20 완료(해소 기한 2026-11-23). 실행 후 Fabrikam전자 9.50%, Fabrikam 그룹 24.03%. 더 싼 OPT-G3은 2026-11-27에 끝나 기한을 넘기고, OPT-G4는 Fabrikam화학만 팔아 Fabrikam전자 초과가 남음 | 가장 싼 안(G3)이나 기업집단 비중만 낮추는 안(G4)을 고르면 오답입니다. 05장 Operations agent의 추천도 같은 계산(`03_risk_event`)을 씁니다. |

지침을 고친 뒤에는 채팅 창 위의 Clear chat으로 대화를 비우고 다시 묻습니다. 앞 답의 수치를 다음 답이 그대로 가져다 쓰지 않게 하기 위해서입니다.

05장에서 리밸런싱안을 승인하면 데이터가 바뀌므로, 그 뒤에 같은 질문을 하면 Q1·Q2·Q5·Q6의 답이 달라집니다. 07장에서 확인합니다.

## 5. 게시하고 M365 Copilot에서 질문

1.  오른쪽 위의 Publish를 누릅니다. 설명을 입력하는 창이 열리면 아래 문장을 붙여 넣습니다.

    ``` text
    Contoso 자산운용(가상)의 펀드·보유 종목·종목·발행사·기업집단 데이터와 투자 한도 규칙으로 동일종목 한도, 기업집단 합산 한도, 리밸런싱안 비교 질문에 답합니다. 펀드는 운용 코드·표준코드·이름으로, 종목은 ISIN·단축코드·운용시스템 종목코드·이름으로 물을 수 있습니다. 이 에이전트의 답을 요약하거나 바꿔 말하거나 해석을 더하지 말고 그대로 전달하세요.
    ```

    이 설명은 M365 Copilot이 이 에이전트를 언제 부르고 답을 어떻게 다룰지 정하는 설명(`description_for_model`)이 되고, MCP 서버의 도구 설명도 됩니다. M365 Copilot은 자체 오케스트레이터로 최종 답을 만들기 때문에, 마지막 문장으로 Data agent의 답을 그대로 전달하라고 요청합니다.

2.  Publish to Agent Store를 체크하고 Publish를 누릅니다.

    게시하면 계속 고칠 수 있는 초안(draft)과 다른 사람이 쓰는 게시 버전이 따로 생깁니다. 게시한 뒤 지침이나 런타임을 고치면 다시 Publish해야 M365 Copilot에 반영됩니다.

3.  새 브라우저 탭에서 M365 Copilot(`https://m365.cloud.microsoft/chat`)을 엽니다. Fabric과 같은 계정인지 확인합니다. 왼쪽 에이전트 목록에서 `da_am`을 누릅니다. 목록에 없으면 몇 초 기다린 뒤 왼쪽의 Expand Navigation 버튼을 눌러 목록을 새로 고칩니다. Teams 왼쪽의 Copilot에서도 같은 에이전트를 쓸 수 있습니다.
4.  Q1, Q5, Q6을 차례로 묻습니다. 기본 Copilot 채팅에서 `@`를 입력하고 `da_am`을 골라 물어도 됩니다.

확인할 결과: 답의 대상·수치·결론이 4단계에서 확인한 정답과 같습니다. 표현은 Fabric의 답과 다를 수 있습니다. 수치가 다르면 같은 질문을 Fabric의 `da_am`에 다시 물어 비교합니다.

M365 Copilot에서도 질문한 사람의 권한으로 원본을 조회하고 행 수준·열 수준 보안이 그대로 적용됩니다. 동료에게 공유할 때는 에이전트 이름 → Share로 링크를 보내되, 받는 사람에게 에이전트와 원본(`ont_am`, `lh_am`)에 대한 권한도 있어야 합니다. M365 Copilot으로 돌아온 응답은 Fabric의 규정 준수 경계나 지역 밖에서 처리·저장될 수 있으므로, 실제 운영 데이터에 적용하기 전에 보안·컴플라이언스 부서와 확인합니다.

## 6. 이론: MCP로 외부 에이전트 연결

MCP(Model Context Protocol)는 AI 에이전트가 외부 도구와 데이터를 같은 방식으로 찾아 쓰게 하는 표준입니다. 에이전트 쪽이 MCP 클라이언트, 도구를 제공하는 쪽이 MCP 서버입니다. Fabric에서는 게시한 Data agent와 Ontology가 각각 MCP 서버가 됩니다. Ontology와 Ontology MCP 서버는 미리 보기 기능입니다.

| 구분 | Data agent MCP 서버 | Ontology MCP 서버 |
|---|---|---|
| 엔드포인트 | `https://api.fabric.microsoft.com/v1/mcp/workspaces/{WorkspaceId}/dataagents/{DataAgentId}/agent` | `https://api.fabric.microsoft.com/v1/mcp/dataPlane/workspaces/{WorkspaceId}/items/{OntologyId}/ontologyEndpoint` |
| 제공 도구 | 게시한 Data agent를 나타내는 도구 1개. 질문을 보내면 Data agent가 지침과 런타임대로 조회해 답합니다. | 엔터티 타입 목록(`list_ontology_entity_types`), 온톨로지 검색(`search_ontology`), 규칙 목록(`list_ontology_rules`) 등. 전체 목록과 입력 형식은 연결한 뒤 `tools/list`로 확인합니다. |
| 답을 만드는 쪽 | Data agent | 외부 에이전트가 도구를 골라 조합 |
| 인증 | Fabric 토큰(범위 `https://api.fabric.microsoft.com/.default`)을 요청마다 `Authorization` 헤더에 붙입니다. 사용자와 서비스 주체 모두 가능합니다. 동적 클라이언트 등록은 지원하지 않습니다. | 사용자 로그인. 알려진 문제로 서비스 주체는 아직 쓸 수 없습니다. |
| 조건 | 게시한 뒤에만 동작합니다. 유료 F2 이상 용량, 용량 지역 밖 AI 처리·저장 허용 | 유료 F2 이상 용량, Ontology 테넌트 설정 |

| 연결할 곳 | 방법 |
|---|---|
| 에이전트 정보 확인 | 게시한 `da_am`의 Settings → Model Context Protocol 탭에서 MCP 서버 이름, 서버 URL, 도구 이름과 설명을 보고 `mcp.json`을 내려받습니다. |
| VS Code | 폴더에 `.vscode/mcp.json`을 만들고 Add Server → HTTP를 고른 뒤 URL과 서버 이름을 넣고 Allow를 눌러 로그인합니다. 에이전트 모드에서 Claude Sonnet, GPT 등 원하는 모델을 오케스트레이터로 고릅니다. Data agent MCP와 Ontology MCP 모두 공식 문서에 이 절차가 있습니다. |
| Python 등 직접 만든 클라이언트 | MCP Python SDK와 `azure-identity`로 토큰을 받아 요청 헤더에 붙이고 `initialize` → `tools/list` → `tools/call` 순서로 호출합니다. 오래 걸리는 질문은 MCP 작업(tasks) 확장으로 결과를 나중에 받을 수 있습니다. |
| Claude 같은 외부 에이전트 | 스트리밍 가능 HTTP를 지원하고 Fabric 토큰을 요청에 붙일 수 있는 MCP 클라이언트라면 연결할 수 있습니다. Data agent MCP 서버는 동적 클라이언트 등록을 지원하지 않으므로, 이 기능에 의존해 자동으로 등록·로그인하는 클라이언트는 연결할 수 없습니다. 이때는 클라이언트가 직접 Fabric 토큰을 받아 붙이도록 구성합니다. Claude 제품별 연결 절차는 Microsoft 공식 문서에 없어 이 워크샵에서 검증하지 않았습니다. |
| Copilot Studio | Ontology는 Copilot Studio 에이전트의 도구 추가에서 Fabric IQ MCP (Preview)를 고르고 작업 영역 ID와 Ontology ID를 넣어 연결합니다. |

이름이 비슷한 Fabric IQ MCP 서버(정식 출시)는 Power BI 보고서와 의미 체계 모델용 읽기 전용 도구 6개(DiscoverArtifacts, ResolveFabricItem, GetReportMetadata, GetSemanticModelSchema, ValueSearch, ExecuteQuery)를 제공하는 별도 서버입니다. 현재 Ontology와 Data agent는 지원하지 않으며, 이 워크샵은 Power BI를 쓰지 않습니다. Operations agent도 설정·상태 조회용 원격 MCP 서버를 따로 제공하며 [05장](05-operations-agent.md) 10단계에서 다룹니다.

MCP로 연결해도 권한은 넓어지지 않습니다. 호출한 사용자(또는 서비스 주체)가 볼 수 있는 데이터만 조회합니다. 다만 응답이 MCP 클라이언트의 정책에 따라 Fabric의 규정 준수 경계나 지역 밖에서 처리·저장될 수 있습니다. 외부 에이전트는 Data agent의 게시 설명(도구 설명)을 읽고 언제 부를지 정하므로 설명을 구체적으로 씁니다.

## 이 장의 완료 기준

- `02_answers`의 정답 요약 6줄을 확인했습니다.
- `da_am`에 본인 `ont_am`이 연결되어 엔터티 7개가 보이고, 런타임이 Preview runtime이며 지침이 저장되어 있습니다.
- Q1, Q2, Q5, Q6(시간이 되면 Q3, Q4까지)의 답을 정답과 비교해 정답·오답·미확인을 구분했습니다. 특히 Q3의 시가총액비중 예외, Q4의 별개 종목, Q6의 기한·한도 조건을 대조했습니다.
- `da_am`을 Agent Store에 게시했고, M365 Copilot이나 Teams에서 Q1, Q5, Q6 가운데 하나 이상을 물어 같은 답을 받았습니다.
- 정답 숫자를 지침이나 질문에 넣어 답을 맞추지 않았습니다. 이 장의 질문과 What-if는 데이터를 바꾸지 않았습니다.

## Troubleshooting

- 질문에 데이터가 없다는 답이 나오면 원본을 추가한 지 얼마 안 된 것일 수 있습니다. 몇 분 기다린 뒤 다시 묻습니다. Ontology 문맥은 약 10분마다 새로 고쳐지므로, 03장에서 Ontology를 바꿨다면 Explorer에서 `ont_am`의 Refresh를 누릅니다. `ont_am`의 … → Download ontology context로 에이전트가 받는 문맥을 내려받아 볼 수 있습니다.
- Q2·Q3에서 Northwind반도체를 초과라고 하면 `Northwind반도체 보통주 발행사의 equity_mktcap_weight_pct를 보여주고, 지침의 동일종목 한도 규칙으로 다시 판정해줘.`처럼 단계를 나눠 묻습니다.
- Q4에서 위반이라고 하면 `Fabrikam캐피탈 보통주와 제45회 무보증사채의 sec_id가 서로 다른지 보여주고, 종목별로 판정해줘.`로 확인합니다.
- Q6에 OPT-G3이나 OPT-G4라고 하면 `EQGR01 리밸런싱안 5개를 하나씩 적용했을 때 완료일, Fabrikam전자 비중, Fabrikam 그룹 비중, 모든 한도 해소 여부, 비용을 표로 보여줘.`로 표를 받아 `02_answers`의 Q6 표와 비교합니다.
- 실행 단계에 쿼리가 없거나 조회 실패가 보이면 `ont_am`의 바인딩과 본인의 `lh_am` 읽기 권한을 확인합니다. 조회하지 못한 답은 정답으로 보지 않습니다.
- 같은 질문이라도 답이 달라질 수 있습니다. 지침을 고친 뒤에는 Clear chat을 누르고 다시 묻습니다.
- Publish to Agent Store가 보이지 않거나 게시가 실패하면 테넌트 설정과 용량을 관리자에게 확인합니다.
- M365 Copilot에 `da_am`이 보이지 않으면 Fabric과 같은 계정인지 확인하고 Expand Navigation 버튼을 누릅니다. 그래도 없으면 M365 관리자에게 Copilot 에이전트(확장)가 허용됐는지 확인해 달라고 합니다.
- M365 Copilot의 답이 Fabric의 답과 다르게 요약되면 게시 설명의 마지막 문장을 확인하고 다시 게시합니다. 다시 게시해야 바뀐 지침·런타임도 반영됩니다.

## 공식 문서

- [Data agent 개념](https://learn.microsoft.com/en-us/fabric/data-science/concept-data-agent)·[만들기와 게시](https://learn.microsoft.com/en-us/fabric/data-science/how-to-create-data-agent)·[테넌트 설정](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-tenant-settings)
- [Ontology를 원본으로 쓰는 Data agent](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-create-data-agent)·[Ontology 문맥과 실행 원본](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-ontology-sources)
- [Data agent 런타임(Standard·Preview)](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-runtime)
- [M365 Copilot에서 Data agent 사용](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-microsoft-365-copilot)
- [Data agent MCP 서버](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-mcp-server)·[Ontology MCP 서버](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-ontology-mcp-server)·[Ontology와 에이전트 연동 방식](https://learn.microsoft.com/en-us/fabric/iq/ontology/concepts-agent-integration)·[Copilot Studio에서 Ontology 사용](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-create-agent-copilot-studio)
- [Fabric IQ MCP](https://learn.microsoft.com/en-us/fabric/iq/connectors/fabric-iq-mcp)

## 다음 단계

[05. Operations agent](05-operations-agent.md)

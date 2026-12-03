# 03. Ontology와 Graph

[목차](../README.md) \| 이전: [02. Notebook 검증과 파이프라인 운영](02-notebook-operations.md) \| 다음: [04. Data agent와 M365 Copilot](04-data-agent-m365.md)

02장의 Gold 테이블에는 데이터만 있습니다. “EQGR01은 Fabrikam 그룹에 얼마나 노출됐나?”에 답하려면 펀드 → 보유 종목 → 종목 → 발행사 → 기업집단으로 이어지는 관계, 운용시스템 코드 `A900110`과 ISIN `QZ7900110002`가 같은 종목이라는 사실, 한도를 어떻게 판정하는지에 대한 업무 규칙을 알아야 합니다. 이 장에서는 이것을 Ontology로 정의하고 Graph에 적재해 관계를 경로로 탐색합니다.

Ontology 만들기 → Ontology agent로 초안 만들기(Plan) → 미리 보기와 적용(Act) → 업무 규칙 추가 → 바인딩과 데이터 확인 → Graph 적재 → GQL로 계열사 합산 노출 탐색 → 도메인별 지식 관리 이론 순서로 진행합니다. 실습 약 26분, 이론 약 4분입니다.

이 장의 미션: EQGR01의 Fabrikam 그룹 합산 노출 25.75%를 Graph 경로(펀드 → 보유 종목 → 종목 → 발행사 → 기업집단)로 다시 구하고, 그 경로의 엔터티·키·관계가 어느 Gold 테이블·열에 바인딩됐는지 설명합니다.

## 시작 전 확인

- 02장을 마쳐 `lh_am`의 Tables → gold에 테이블 8개가 있습니다.
- 작업 영역 Contributor 이상 권한이 필요합니다. 관리자가 테넌트 설정 Users can create Fabric items, Users can create ontology (preview) items와 Copilot·Azure OpenAI 설정을 켰는지 확인합니다. Fabric 용량이 미국·EU 데이터 경계 밖에 있으면 Data sent to Azure OpenAI can be processed outside your capacity's geographic region, compliance boundary, or national cloud instance 설정도 켜야 Ontology agent를 쓸 수 있습니다([Ontology 테넌트 설정](https://learn.microsoft.com/en-us/fabric/iq/ontology/overview-tenant-settings)).
- 이 장은 Ontology의 새 환경(new experience)을 기준으로 합니다. 지금 새로 만드는 Ontology는 새 환경으로 만들어지며, 이전 환경은 2027-01-31에 종료됩니다.

Ontology는 업무 대상을 나타내는 엔터티 타입, 엔터티 타입을 원본 테이블의 열과 이어 주는 데이터 바인딩, 엔터티 사이의 관계 타입, 업무 규칙으로 구성됩니다. 예를 들어 `Fund`는 엔터티 타입이고, `gold.fund`의 각 행(펀드 하나하나)이 인스턴스입니다. Ontology는 데이터를 복사하지 않고 Lakehouse 테이블에 바인딩합니다. Graph는 인스턴스를 노드로, 관계를 에지로 적재(Materialize)한 별도의 Graph model이라서, 데이터가 바뀌면 새로 고쳐야 최신 값이 보입니다.

이 장에서 만들 엔터티 타입과 관계는 아래와 같습니다. `gold.price`(일별 종가)와 판정 결과가 들어 있는 `ops` 스키마는 쓰지 않습니다. Ontology에는 업무 데이터와 규칙만 두고, 판정은 Notebook의 계산 결과와 비교합니다.

| 엔터티 타입 | Gold 테이블 | 키 | 내용 |
|---|---|---|---|
| `Fund` | `gold.fund` | `fund_code` | 펀드. `fund_code`는 운용시스템 펀드코드, `std_fund_code`는 표준코드입니다. |
| `Holding` | `gold.holding` | `holding_id` | 펀드가 가진 종목 한 건. `holding_id`는 `펀드코드\|종목ID`입니다. |
| `Security` | `gold.security` | `sec_id` | 종목. ISIN(`isin`), 단축코드(`short_code`), 운용시스템 종목코드(`oms_code`)를 함께 가집니다. |
| `Issuer` | `gold.issuer` | `issuer_id` | 발행사 |
| `BusinessGroup` | `gold.business_group` | `group_id` | 기업집단 |
| `LimitRule` | `gold.limit_rule` | `rule_id` | 컴플라이언스 시스템의 한도 규칙 데이터 |
| `RebalanceOption` | `gold.rebalance_option` | `option_id` | 리밸런싱 후보안 |

| 관계 타입 | 방향 | 연결 열 |
|---|---|---|
| `Fund_has_Holding` | Fund → Holding | `fund_code` = `fund_code` |
| `Holding_of_Security` | Holding → Security | `sec_id` = `sec_id` |
| `Security_issuedBy_Issuer` | Security → Issuer | `issuer_id` = `issuer_id` |
| `Issuer_in_BusinessGroup` | Issuer → BusinessGroup | `group_id` = `group_id` |
| `RebalanceOption_for_Fund` | RebalanceOption → Fund | `fund_code` = `fund_code` |
| `RebalanceOption_sells_Security` | RebalanceOption → Security | `sec_id` = `sec_id` |

## 1. Ontology 만들기

1.  본인 작업 영역에서 + New item을 누르고 오른쪽 위 검색 칸에 `Ontology`를 입력한 뒤 Ontology (preview) 카드를 누릅니다.
2.  Name에 `ont_am`을 입력하고 Location이 본인 작업 영역인지 확인한 뒤 Create를 누릅니다.
3.  준비 화면이 1분 넘게 계속되면 브라우저를 새로 고칩니다. 안내 창이 나오면 오른쪽 위 X로 닫습니다.

확인할 결과: 가운데에 Get started와 카드 3개(Start with Ontology agent, Import ontology, Learn more)가 보이고, 왼쪽 Explorer의 Entity types는 비어 있습니다.

## 2. Ontology agent로 초안 만들기

엔터티와 관계를 하나씩 직접 만들지 않습니다. 업무 목적과 이름 기준을 Ontology agent에 알려 주면 에이전트가 Lakehouse의 열과 샘플 행을 살펴보고 초안을 만듭니다. 참가자는 초안의 키·관계·바인딩이 위 표와 실제 데이터에 맞는지 검토합니다.

1.  Start with Ontology agent 카드를 누릅니다. 오른쪽에 에이전트 창이 열립니다. 입력 칸 아래 Plan | Act 스위치가 Plan인지 확인합니다(처음 열면 Plan입니다). Plan은 조사·초안·검증·미리 보기만 하고 아무것도 바꾸지 않는 모드이고, Act는 변경을 실제로 적용하는 모드입니다.
2.  Say something 칸에 아래 프롬프트를 붙여 넣고 보냅니다.

    ``` text
    lh_am Lakehouse의 gold 스키마로 Contoso 자산운용의 투자 한도 관리 온톨로지를 설계해줘.
    목적은 운용시스템·사무관리·시세·기준정보에서 서로 다른 코드로 부르는 펀드와 종목을 하나로 연결하고, 펀드 → 보유 종목 → 종목 → 발행사 → 기업집단 경로로 동일종목 비중과 기업집단 합산 비중을 근거와 함께 확인하는 거야.
    엔터티 이름은 대소문자까지 다음과 같이 쓰고(괄호는 gold 원본 테이블과 고유 키), 한 테이블은 엔터티 하나에만 바인딩해줘: Fund(gold.fund, fund_code), Holding(gold.holding, holding_id), Security(gold.security, sec_id), Issuer(gold.issuer, issuer_id), BusinessGroup(gold.business_group, group_id), LimitRule(gold.limit_rule, rule_id), RebalanceOption(gold.rebalance_option, option_id).
    관계 이름과 방향, 연결 열은 다음과 같이 해줘: Fund_has_Holding(Fund → Holding, fund_code), Holding_of_Security(Holding → Security, sec_id), Security_issuedBy_Issuer(Security → Issuer, issuer_id), Issuer_in_BusinessGroup(Issuer → BusinessGroup, group_id), RebalanceOption_for_Fund(RebalanceOption → Fund, fund_code), RebalanceOption_sells_Security(RebalanceOption → Security, sec_id). LimitRule은 키로 연결되는 열이 없으니 관계를 만들지 마.
    원본 테이블의 모든 열을 속성으로 바인딩하고 속성 이름은 원본 열 이름을 그대로 써줘. 엔터티 이름은 영어로 두고 설명과 동의어는 한국어로 써줘. Fund의 fund_code는 운용시스템 펀드코드, std_fund_code는 표준코드이고, Security의 sec_id는 종목 ID, isin은 시세 시스템의 ISIN, short_code는 단축코드, oms_code는 운용시스템 종목코드라는 점을 설명에 넣어줘.
    gold.price, ops·dbo 스키마와 Files는 쓰지 마. 지정한 키와 연결 열을 실제 원본에서 확인하고, 매핑할 수 없으면 이름만 맞춘 가짜 연결을 만들지 말고 문제를 보고하고 멈춰. 샘플만 읽었다면 전체 키 유일성을 단정하지 마.
    원본 데이터와 다른 Fabric 항목은 바꾸지 마. 먼저 Plan에서 설계 근거, 검증 결과와 미리 보기를 보여줘. 적용은 내가 검토하고 Act로 바꾼 다음에 해.
    ```

3.  에이전트가 작업 영역을 조사하고(Discover) 초안을 만들어(Draft) 검증할(Validate) 때까지 기다립니다. 보통 3–6분 걸립니다. 기다리는 동안 4단계의 규칙 문구를 미리 읽어 둡니다.

확인할 결과: 답에 엔터티 7개와 관계 6개, 각 엔터티의 키와 원본 테이블, 확인한 원본 열·샘플 행, 검증 결과(경고·오류)가 나옵니다. 위 두 표와 이름·키·연결 열이 같은지 대조합니다. 샘플 행에서 값이 맞는 것과 전체 데이터의 키 유일성이 확인된 것은 다릅니다. 에이전트가 미실행이라고 표시한 검증을 성공으로 바꿔 읽지 않습니다.

## 3. 미리 보기와 적용

1.  답 아래의 미리 보기 버튼(예: Preview ontology)을 누릅니다. 가운데 캔버스에 초안이 읽기 전용으로 열립니다. `Fund`에서 `Holding` → `Security` → `Issuer` → `BusinessGroup`으로 관계가 이어지는지 확인합니다. 미리 보기는 고칠 수 없으므로, 바꿀 것이 있으면 Plan 대화에서 요청해 새 초안을 받습니다.
2.  초안에 문제가 없으면 입력 칸 아래 스위치를 Act로 바꾸고 아래 요청을 보냅니다.

    ``` text
    검토한 초안을 그대로 적용해줘. 엔터티·키·속성·관계·바인딩 이름을 바꾸지 마.
    ```

    답 아래에 Act로 전환하고 승인하는 버튼이 보이면 그 버튼을 눌러도 됩니다.

3.  적용이 끝나고 결과 답이 나올 때까지 기다립니다. 보통 1–3분 걸립니다.

확인할 결과: 답에 적용(게시) 성공이 표시되고, 왼쪽 Explorer의 Entity types에 7개, Relationship types에 6개가 보입니다. 가운데 캔버스(Full ontology)에 엔터티와 관계가 그려집니다. 이 캔버스는 타입과 관계의 설계도이며 실제 인스턴스를 담은 Graph는 아직 없습니다. 에이전트 대화에는 되돌리기가 없습니다. 잘못 적용했으면 오른쪽 위 History에서 이전 버전으로 복원합니다.

## 4. 업무 규칙 추가

구조만으로는 “11.22%면 위반인가?”, “같은 회사의 주식과 사채를 합쳐야 하나?”에 답할 수 없습니다. 판정에 필요한 업무 규칙을 Ontology의 규칙(Rule)으로 기록하고 관련 엔터티에 연결합니다. 규칙은 자연어 설명이며 Ontology가 실행하지 않습니다. 계산은 02장의 Notebook이 하고, 규칙은 사람과 에이전트가 같은 기준을 읽도록 공유하는 업무 지식입니다. `LimitRule` 엔터티는 컴플라이언스 시스템의 한도 수치(데이터)이고, 여기서 만드는 규칙은 그 수치를 어떻게 적용하는지에 대한 설명입니다.

1.  에이전트 창을 닫고, 리본의 Home → + Add → Rule을 누릅니다.
2.  Rule details에 아래 Name과 Definition을 입력합니다.

    | Name | Definition |
    |---|---|
    | `동일종목 투자 한도` | 펀드별로 한 종목(Security)의 평가액(Holding.market_value_krw)은 펀드 자산총액(Fund.total_asset_krw)의 10% 이하여야 한다. 비중은 Holding.weight_pct다. 같은 발행사라도 지분증권(주식)과 채무증권(사채)은 별개 종목이므로 합치지 않는다. 지분증권 발행사의 시가총액비중(Issuer.equity_mktcap_weight_pct)이 10%를 넘으면 그 비중까지가 한도다. 한도의 90% 이상이면 주의, 한도를 넘으면 초과다. 초과는 감지 기준일로부터 10일 안에 해소한다. 교육용으로 단순화한 기준이다. |

3.  Linked ontology elements의 + Add를 누르고 Add elements 창의 Entity types 탭에서 `Holding`, `Security`, `Issuer`, `LimitRule`을 고른 뒤 Save를 누릅니다.
4.  Metadata의 Additional metadata에서 + Add를 누르고 Key `category`, Value `투자한도`를 입력해 Add를 누릅니다. Create를 누릅니다.
5.  같은 방법(+ Add → Rule)으로 규칙 두 개를 더 만듭니다. 시간이 부족하면 연결 요소와 메타데이터는 건너뛰고 Name과 Definition만 입력합니다.

    | Name | Definition | 연결할 엔터티 타입 |
    |---|---|---|
    | `기업집단 합산 한도` | 펀드별로 같은 기업집단(BusinessGroup)에 속한 발행사의 모든 증권(주식과 사채 모두)의 Holding.weight_pct 합계는 25% 이하여야 한다. 기업집단이 없는 발행사는 합산하지 않는다. 한도의 90% 이상이면 주의, 한도를 넘으면 초과다. 초과는 감지 기준일로부터 10일 안에 해소한다. Contoso 내부 운용 기준(가상)이다. | `Fund`, `Holding`, `Issuer`, `BusinessGroup` |
    | `리밸런싱안 선택` | 한도를 넘은 펀드의 리밸런싱안(RebalanceOption) 가운데 하나만 실행해도 그 펀드의 모든 초과 한도를 해소하고, prepared_date + days_to_complete일이 해소 기한 이내인 안만 후보로 본다. 후보 가운데 est_cost_krw가 가장 낮은 안을 추천한다. 최종 실행은 담당자가 승인한다. | `RebalanceOption`, `Fund` |

확인할 결과: Explorer의 Rules 아래에 규칙 3개가 보이고, 규칙을 누르면 Definition과 연결한 엔터티 타입이 보입니다. 규칙은 지우면 되돌릴 수 없으므로 고칠 때는 규칙을 열어 수정한 뒤 Save를 누릅니다.

## 5. 바인딩과 데이터 확인

적용이 끝났다고 바로 넘어가지 말고, 엔터티가 실제 데이터와 연결됐는지 확인합니다.

1.  Explorer의 Entity types에서 `Holding`을 눌러 Configure 화면을 엽니다. 키가 `holding_id`이고, 속성이 `gold.holding`의 열(`fund_code`, `sec_id`, `oms_sec_code`, `quantity`, `weight_pct` 등)에 바인딩되어 있는지 확인합니다. 아무것도 바꾸지 않고 닫습니다.
2.  리본의 Home → Ontology agent를 눌러 에이전트 창을 엽니다. 스위치를 Plan으로 두고 아래 질문을 보냅니다. Plan에서는 데이터를 조회만 하고 바꾸지 않습니다.

    ``` text
    적용한 온톨로지의 데이터로 아래를 조회하고, 실행한 쿼리도 보여줘.
    1. Fund와 Holding 인스턴스 수
    2. 운용시스템 종목코드 A900110과 ISIN QZ7900110002가 같은 Security인지, 그 Security의 sec_id와 sec_name
    3. 펀드 EQGR01이 가진 2번 종목 Holding의 holding_id, quantity, weight_pct
    ```

확인할 결과: 에이전트가 Lakehouse에 SQL을 실행하고 결과를 보여 줍니다. 값은 에이전트가 지어낸 것이 아니라 바인딩된 원본 테이블에서 읽은 데이터입니다.

``` text
1. Fund 4개, Holding 33개
2. 둘 다 SEC-1011 Fabrikam전자 보통주
3. EQGR01|SEC-1011, 165,380주, 11.22(%)
```

## 6. Graph에 적재

Graph는 Ontology의 인스턴스를 노드로, 인스턴스 사이의 연결을 에지로 적재합니다. 여러 단계에 걸친 관계를 경로로 따라가려면 Graph가 필요합니다.

1.  리본의 Home → Manage → Graph를 누릅니다.
2.  Review validation에서 검증이 끝날 때까지 기다린 뒤 엔터티별 Status가 Eligible인지 확인합니다. Ineligible이 있으면 눌러서 이유를 보고 아래 Troubleshooting을 참고합니다. Select entities를 누릅니다.
3.  Choose what to project에서 엔터티 타입 7개를 모두 선택하고, 엔터티를 펼쳐 관계 6개도 선택되어 있는지 확인합니다. 오른쪽 Preview에서 노드와 에지 구조를 확인하고 Continue를 누릅니다.
4.  Projection summary에서 선택 범위를 확인하고 Materialize를 누릅니다.
5.  Materialization status에 Graph materialized가 표시되고 Last refresh가 Complete가 될 때까지 기다립니다. 이 실습 데이터는 노드 73개·에지 98개로 작아서 보통 몇 분이면 끝나지만, 용량 상태에 따라 더 걸릴 수 있습니다.

확인할 결과: 작업 영역 목록에서 `ont_am` 아래에 `ont_am_graph`로 시작하는 Graph model이 보입니다. Ontology가 관리하는 항목이므로 직접 이름을 바꾸거나 지우지 않습니다. 02장 Notebook의 마지막 단계는 이 이름으로 Graph model을 찾아 새로 고침을 요청합니다.

## 7. GQL로 계열사 합산 노출 탐색

1.  작업 영역에서 `ont_am_graph`로 시작하는 Graph model을 엽니다. 리본의 Query → Query now를 누릅니다. 왼쪽 Components 창에 노드(`Fund`, `Holding`, `Security` 등)와 에지(`Fund_has_Holding` 등) 이름이 보입니다.
2.  리본의 Query builder ▾ → Code editor를 누릅니다.
3.  아래 GQL을 붙여 넣고 Run query를 누릅니다. 펀드마다 기업집단별로 보유 비중을 합칩니다.

    ``` text
    MATCH (f:Fund)-[:Fund_has_Holding]->(h:Holding)-[:Holding_of_Security]->(s:Security)
          -[:Security_issuedBy_Issuer]->(i:Issuer)-[:Issuer_in_BusinessGroup]->(g:BusinessGroup)
    LET fund = f.fund_code, grp = g.group_name
    RETURN fund, grp, sum(h.weight_pct) AS group_weight_pct
    GROUP BY fund, grp
    ORDER BY group_weight_pct DESC
    ```

    확인할 결과: 12행이 나오고, 맨 위 행이 `EQGR01`, `Fabrikam 그룹`, 약 25.75입니다. 25%를 넘는 행은 이 한 행뿐입니다. 두 번째 행은 `EQVL01`, `Northwind 그룹`, 약 21.78입니다. 02장 `ops.limit_check`의 Fabrikam 그룹 25.75%를 Graph 경로로 다시 구한 것입니다. `weight_pct`는 소수점 넷째 자리에서 반올림해 저장하므로 합계는 25.7498처럼 나오고, 화면에 따라 소수점 아래 자리가 더 길게 표시될 수도 있습니다.

4.  아래 GQL로 바꿔 Run query를 누릅니다. EQGR01의 Fabrikam 그룹 노출이 어느 종목에서 왔는지, 운용시스템 코드와 ISIN이 같은 종목 노드에 연결되어 있는지 봅니다.

    ``` text
    MATCH (f:Fund)-[:Fund_has_Holding]->(h:Holding)-[:Holding_of_Security]->(s:Security)
          -[:Security_issuedBy_Issuer]->(i:Issuer)-[:Issuer_in_BusinessGroup]->(g:BusinessGroup)
    FILTER f.fund_code = 'EQGR01' AND g.group_id = 'GRP-FAB'
    RETURN s.sec_id, s.sec_name, s.oms_code, s.isin, i.issuer_name, h.weight_pct
    ORDER BY h.weight_pct DESC
    ```

    확인할 결과: 3행이 나옵니다.

    | sec_id | sec_name | oms_code | isin | weight_pct |
    |---|---|---|---|---|
    | SEC-1011 | Fabrikam전자 보통주 | A900110 | QZ7900110002 | 11.2242 |
    | SEC-1021 | Fabrikam화학 보통주 | A900120 | QZ7900120001 | 8.6999 |
    | SEC-1031 | Fabrikam캐피탈 보통주 | A900130 | QZ7900130000 | 5.8257 |

    세 종목은 각각 10% 이하이거나(화학·캐피탈) 10%를 조금 넘지만(전자), 같은 기업집단으로 묶으면 25.75%입니다. 종목 하나만 봐서는 드러나지 않는 위험을 관계를 따라가며 찾았습니다.

Graph는 적재한 시점의 데이터를 보여 줍니다. 02장의 파이프라인이 Gold를 다시 만들면 Notebook의 마지막 단계가 이 Graph의 새로 고침을 요청하므로, 실습에서는 별도 일정을 걸지 않습니다. 직접 새로 고치려면 `ont_am`의 Manage → Graph 화면에서 Last refresh 카드의 새로 고침 아이콘을 누르거나, 작업 영역에서 Graph model의 … → Schedule → Refresh now를 누릅니다.

## 8. 이론: 도메인별 지식 관리

| 주제 | 내용 |
|---|---|
| 도메인 | 작업 영역을 운용·리스크·사무관리 같은 업무 영역(도메인)에 연결하면 그 안의 Ontology·Lakehouse 등이 도메인 속성을 갖고, OneLake 카탈로그에서 도메인으로 걸러 찾을 수 있습니다. 일부 테넌트 설정은 도메인 관리자에게 위임할 수 있습니다. 도메인 지정은 접근 권한을 바꾸지 않습니다. |
| 네임스페이스 | 한 Ontology 안에서 엔터티·관계 타입을 업무 영역별로 묶고, 같은 이름의 개념(예: 운용의 `Fund`와 사무관리의 `Fund`)을 구분합니다. Home → Manage → Namespaces에서 만들고, 엔터티 타입의 Configure → Details에서 지정합니다. 네임스페이스를 쓰면 Graph의 노드·에지 레이블 앞에 네임스페이스가 붙습니다. |
| 규칙 | 4단계처럼 업무 규칙을 자연어로 기록하고 관련 엔터티·속성에 연결합니다. 규칙은 실행되지 않습니다. 04장에서 다룰 Ontology MCP의 `list_ontology_rules` 도구로 외부 에이전트도 같은 규칙을 읽을 수 있습니다. |
| 변경 이력 | 오른쪽 위 History에서 버전 기록을 보고 이전 정의로 복원합니다. 복원은 개별 변경을 되돌리는 것이 아니라 정의 전체를 바꿉니다. |
| 정의 관리 | 새 환경의 Ontology 정의는 텍스트(TMDL) 형식이라 Git 연동과 배포 파이프라인으로 이력과 배포를 관리할 수 있습니다(06장). |

## 이 장의 완료 기준

- `ont_am`에 엔터티 타입 7개와 관계 타입 6개가 적용되어 있고, 키와 연결 열이 위 표와 같으며 `gold` 테이블에 바인딩되어 있습니다.
- 규칙 `동일종목 투자 한도`, `기업집단 합산 한도`, `리밸런싱안 선택`이 있습니다.
- `A900110`과 `QZ7900110002`가 같은 종목 `SEC-1011`이라는 것을 바인딩된 데이터로 확인했습니다.
- Graph가 적재(Graph materialized)되었고, GQL로 EQGR01의 Fabrikam 그룹 합산 비중 25.75%와 그 구성 종목 3개를 확인했습니다.

## Troubleshooting

- 초안에 지정한 이름·키·관계가 빠졌거나 다르면 Act로 바꾸지 말고 같은 Plan 대화에서 `<엔터티 이름>의 키를 <열>로 지정하고, <관계 이름>(<방향>, <연결 열>)을 실제 원본 열로 바인딩하는 변경안을 보여줘. 다른 항목은 바꾸지 마.`처럼 요청합니다.
- 적용을 요청했는데 변화가 없으면 입력 칸 아래 스위치가 Act인지 확인합니다.
- 브라우저를 새로 고치면 에이전트 대화는 사라지지만 이미 적용한 엔터티 타입과 관계는 남아 있습니다. 리본의 Home → Ontology agent로 새 대화를 시작합니다.
- 에이전트가 "Something went wrong"을 내거나 "capacity is currently paused"가 보이면 Fabric 용량이 일시 중지된 것입니다. 관리자에게 알리고, 재개 후 페이지를 새로 고칩니다.
- Ontology agent가 보이지 않거나 사용할 수 없다고 나오면 관리자에게 Copilot·Azure OpenAI 테넌트 설정(용량 지역 밖 처리 허용 포함)을 확인해 달라고 합니다.
- Graph의 Review validation에서 Ineligible이면 대개 엔터티 키가 없거나, 바인딩이 없거나, 한 엔터티가 테이블 여러 개에 바인딩된 경우입니다. 에이전트에게 Plan에서 해당 엔터티의 키·바인딩을 고치는 변경안을 요청하고 Act로 적용한 뒤 다시 Manage → Graph를 엽니다.
- GQL에서 레이블이나 속성을 찾지 못한다는 오류가 나면 Components 창의 노드·에지 이름과 속성 이름을 확인하고 쿼리의 이름을 맞춥니다. 네임스페이스를 만들었다면 레이블 앞에 네임스페이스가 붙습니다.
- GQL 결과가 비어 있으면 Materialization status가 Graph materialized이고 Last refresh가 Complete인지 확인합니다.
- 5단계에서 인스턴스가 없으면 본인 `lh_am`에 `gold` 테이블이 있는지(02장), 엔터티가 그 테이블에 바인딩됐는지 확인합니다.
- 시간 안에 에이전트로 설계를 끝내지 못했으면 강사에게 요청합니다. 강사가 검토된 Ontology를 본인 작업 영역에 복사해 줄 수 있습니다([관리자 준비 가이드](../admin/README.md)). 복사한 뒤 6단계부터 진행합니다.

## 공식 문서

- [Ontology 개요와 새 환경](https://learn.microsoft.com/en-us/fabric/iq/ontology/overview)·[테넌트 설정](https://learn.microsoft.com/en-us/fabric/iq/ontology/overview-tenant-settings)
- [Ontology agent 사용·Plan/Act 모드](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-ontology-agent)
- [Ontology 규칙](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-rules)·[네임스페이스](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-namespaces)·[버전 기록](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-version-history)
- [Ontology Graph 적재와 새로 고침](https://learn.microsoft.com/en-us/fabric/iq/ontology/how-to-use-ontology-graph)
- [GQL 코드 편집기](https://learn.microsoft.com/en-us/fabric/graph/tutorial-query-code-editor)·[GQL 언어 가이드](https://learn.microsoft.com/en-us/fabric/graph/gql-language-guide)
- [도메인](https://learn.microsoft.com/en-us/fabric/governance/domains)

## 다음 단계

[04. Data agent와 M365 Copilot](04-data-agent-m365.md)

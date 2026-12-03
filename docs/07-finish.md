# 07. 마무리

[목차](../README.md) \| 이전: [06. 코드 관리 (이론)](06-code-management.md)

PostgreSQL 원천을 파이프라인으로 적재·검증하고, Ontology와 Graph로 시스템마다 다른 코드와 계열사 관계를 연결하고, Data agent를 M365 Copilot에서 불러 질문하고, Operations agent의 제안을 Teams에서 승인해 반영했습니다. 마지막으로 승인 뒤 같은 질문의 답이 어떻게 바뀌었는지 확인하고, 실습 중에 켠 감시·일정·세션을 멈춥니다.

만든 것 확인 → 승인 뒤 같은 질문 다시 하기 → 감시·일정·세션 멈추기 → 실제 환경에 적용할 때 정할 것 순서로 진행합니다. 실습 약 6분, 정리와 Q&A 약 4분입니다.

이 장의 미션: “위험 판단에 쓴 근거, 담당자가 승인한 리밸런싱안, 데이터에 반영된 결과”를 구분해 설명합니다. 승인 뒤 Q1·Q2·Q5·Q6의 답이 정답 Notebook과 같이 바뀌었는지 확인하고, 감시와 일정이 멈췄는지 확인합니다. 건너뛰었거나 답을 확인하지 못한 단계는 실행 완료와 구분해 남깁니다.

## 시작 전 확인

- 05장 7–9단계를 마쳤습니다. `nb_apply_decision`이 Monitor에서 Succeeded이고, `LimitRiskEvent`에 `resolved`가 있고, `oa_am`을 Stop했습니다.
- 결과를 확인하려고 `nb_apply_decision`, `03_risk_event`, `pl_am_ingest`를 다시 실행하지 않습니다. 이 장에서 다시 실행하는 것은 데이터를 읽기만 하는 `02_answers`뿐입니다.

## 1. 만든 것 확인하기

| 장 | 만든 것 | 확인할 결과 |
|---|---|---|
| 01 | Connection `pg_contoso_am_pNNN`, Lakehouse `lh_am`, Pipeline `pl_am_ingest`의 복사 작업 | 공용 PostgreSQL `contoso_am`의 원천 테이블 9개를 본인 읽기 전용 계정으로 읽어 `lh_am`에 복사했습니다. 원천 DB는 바뀌지 않았습니다. |
| 02 | `pl_am_ingest`의 Notebook 작업(`01_ingest_validate`)과 일정, `gold`·`ops` 테이블 | 적재 → 검증 → Gold·한도 점검이 한 번에 실행되고, 일부러 낸 실패(기준일 2026-11-14, V04)를 실패한 작업과 `ops.validation_log`로 진단했습니다. 일정은 만들어 두고 껐습니다. |
| 03 | Ontology `ont_am`, Graph model | 운용 코드·표준코드, 운용시스템 종목코드·ISIN을 같은 엔터티로 묶었고, GQL로 EQGR01의 Fabrikam 그룹 합산 25.75%가 어느 종목에서 왔는지 찾았습니다. |
| 04 | Data agent `da_am`(Agent Store 게시), `02_answers` | 질문 6개의 답을 정답 Notebook과 대조했고, M365 Copilot에서 같은 에이전트에 질문했습니다. |
| 05 | `LimitRiskEvent`, Operations agent `oa_am`, `03_risk_event`, `nb_apply_decision` | 추천 리밸런싱안 `OPT-G2`(비용 7,993,000원)를 Teams에서 승인했고, 체결 기록 → 보유 139,970주 → 한도 재점검 → 이벤트 `resolved`까지 반영했습니다. |
| 06 | (이론) | 이 워크샵 항목마다 Git과 배포로 옮겨지는 것과 따로 챙길 것을 구분했습니다. |

판단 근거는 Gold 데이터와 한도 규칙이고, 추천은 Notebook(`03_risk_event`)이 계산했으며, 결정은 담당자가 Teams에서 했습니다. Data agent와 Operations agent의 설명은 그 계산과 대조해 확인했습니다. 승인으로 바뀐 것은 실습 Lakehouse의 체결 기록과 다시 계산한 비중이며, 실제 주문은 나가지 않았습니다.

## 2. 승인 뒤 같은 질문 다시 하기

05장에서 `OPT-G2`를 반영해 EQGR01의 Fabrikam전자 보통주가 165,380주에서 139,970주로 줄었습니다. 04장과 같은 질문을 다시 해서 정답과 에이전트의 답이 함께 바뀌는지 확인합니다.

1.  작업 영역에서 `02_answers`를 열고 도구 모음의 Run all을 누릅니다. 04장에서 기본 Lakehouse를 `lh_am`으로 연결해 두었으므로 다시 연결하지 않습니다. 약 1분 걸립니다.

    확인할 결과: 맨 아래 정답 요약이 아래와 같습니다. Q3·Q4는 04장과 같고 Q1·Q2·Q5·Q6이 바뀝니다. 셀마다 적힌 예상 결과는 승인 전 값이므로, 이 단계에서는 마지막 셀의 출력과 아래 내용을 비교합니다.

    ``` text
    Q1  QZ5101000113 = EQGR01 Contoso 성장주식 펀드, A900110 = Fabrikam전자 보통주(ISIN QZ7900110002) 139,970주, 평가액 9,783,903,000원(9.50%)
    Q2  BDCP01 Tailspin건설 제7회 무보증사채 9.50%(한도 10%) 주의, EQGR01 Fabrikam전자 보통주 9.50%(한도 10%) 주의, EQGR01 Litware소프트 보통주 9.27%(한도 10%) 주의
    Q3  EQVL01 Northwind반도체 보통주 13.38% / 한도 16.2%(시가총액비중), 주의 기준 14.58% → 정상
    Q4  Fabrikam캐피탈 보통주 5.94% 정상, Fabrikam캐피탈 제45회 무보증사채 5.94% 정상 → 별개 종목이라 위반 아님(합계 11.88%는 동일종목 기준이 아님)
    Q5  EQGR01 24.03% 주의, EQVL01 17.10%, MXBL01 15.86%, BDCP01 8.00%
    Q6  EQGR01: 한도 초과가 없어 리밸런싱이 필요 없음
    ```

2.  M365 Copilot(`https://m365.cloud.microsoft/chat`)에서 `da_am`을 열고 새 채팅에서 Q1, Q2, Q5, Q6을 다시 묻습니다. 질문 문장은 [04장 4단계](04-data-agent-m365.md#4-질문하고-정답과-비교)의 표를 그대로 씁니다. 시간이 부족하면 Q1과 Q6만 묻습니다. Fabric의 `da_am`에서 물을 때는 먼저 Clear chat을 누릅니다.

    | 번호 | 승인 전(04장) | 승인 뒤 확인할 정답 |
    |---|---|---|
    | Q1 | 165,380주, 평가액 11,560,062,000원(11.22%) | 139,970주, 평가액 9,783,903,000원(9.50%) |
    | Q2 | EQGR01 Fabrikam전자 보통주 11.22% 초과를 포함한 3건 | 초과 없이 주의 3건. BDCP01 Tailspin건설 제7회 무보증사채 9.50%, EQGR01 Fabrikam전자 보통주 9.50%, EQGR01 Litware소프트 보통주 9.27% |
    | Q5 | EQGR01 25.75% 초과 | EQGR01 24.03%(한도 25%의 90% 이상이라 주의), EQVL01 17.10%, MXBL01 15.86%, BDCP01 8.00%. 25%를 넘은 펀드는 없음 |
    | Q6 | `OPT-G2`, 비용 7,993,000원 | EQGR01에 한도 초과가 없어 리밸런싱이 필요 없음 |

    확인할 결과: 답의 대상·수치·결론이 표의 승인 뒤 정답과 같습니다. Data agent는 Ontology를 문맥으로만 쓰고 질문할 때마다 `lh_am`의 `gold` 테이블을 조회하므로, 다시 게시하지 않아도 바뀐 데이터로 답합니다.

3.  (선택) 작업 영역에서 `ont_am_graph`로 시작하는 Graph model을 열고 [03장 7단계](03-ontology-graph.md#7-gql로-계열사-합산-노출-탐색)의 첫 GQL을 다시 실행합니다.

    확인할 결과: 맨 위 행이 `EQGR01`, `Fabrikam 그룹`, 약 24.03이고 25%를 넘는 행이 없습니다. 여전히 약 25.75이면 Graph 새로 고침이 아직 끝나지 않은 것입니다(Troubleshooting 참고).

## 3. 감시·일정·세션 멈추기

1.  본인 작업 영역에서 `oa_am`을 엽니다. 05장 9단계에서 멈췄다면 도구 모음의 Start가 활성입니다. Stop이 활성이면 아직 감시 중이므로 Stop을 누릅니다.
2.  `pl_am_ingest`를 열고 Home 탭의 Schedule을 누릅니다. 02장 4단계에서 만든 일정의 토글이 꺼져 있는지 확인하고, 켜져 있으면 끕니다.
3.  열려 있는 Notebook에 활성 Spark 세션이 남아 있으면 Stop session을 누릅니다.

확인할 결과: `oa_am`의 Start가 활성이고 Stop이 비활성입니다. `pl_am_ingest`의 일정이 꺼져 있고 활성 Spark 세션이 없습니다. Operations agent Stop과 Fabric 용량 일시 중지는 다릅니다. Stop은 이 에이전트의 감시만 멈추고, 용량 일시 중지는 그 용량의 모든 작업 영역을 멈춥니다. 용량 일시 중지, 실습 작업 영역·계정 삭제, 공용 PostgreSQL 서버 삭제, Agent Store에 게시한 에이전트 정리는 관리자가 [관리자 준비 가이드](../admin/README.md)의 순서대로 합니다. 참가자는 실습 항목을 지우지 않아도 됩니다.

## 4. 이론: 실제 환경에 적용할 때 정할 것

| 주제 | 실습에서 한 것 | 실제 환경에서 정할 것 | 장 |
|---|---|---|---|
| 원천 연결 | 공용 PostgreSQL 한 곳을 파이프라인 Copy로 읽음 | 파이프라인 복사, 미러링, 바로가기 가운데 원천과 최신성 요구에 맞는 방식. Snowflake 같은 다른 원천의 지원 여부 | 01 |
| 인증 | 참가자별 읽기 전용 계정과 비밀번호(기본 인증) | 키 쌍, Microsoft Entra 인증, 서비스 주체·작업 영역 ID 가운데 원천이 지원하는 방식과 비밀 보관 위치. 계정에 주는 최소 권한 | 01 |
| 파이프라인 운영 | 본인 계정으로 실행, 일정은 만든 뒤 끔, 실패는 직접 진단 | 실행 계정, 재시도와 제한 시간, 실패 알림 받을 사람, 실행 기록 보관 | 02 |
| 지식 모델 | 한도 점검에 필요한 엔터티 7개와 규칙 | 도메인(운용·리스크·컴플라이언스 등)별 Ontology 범위와 관리자, 코드·용어 표준을 정하는 사람 | 03 |
| 에이전트 공개 | `da_am`을 Agent Store에 게시해 본인이 질문 | 공개 대상, 원본 데이터 권한과 행 수준 보안, 외부 에이전트(MCP) 연결 허용 여부, 답의 검증 방법 | 04 |
| 승인과 반영 | 에이전트를 만든 본인이 Teams에서 승인, Notebook이 실습 데이터만 다시 계산 | 승인자와 받는 사람, 액션을 실행할 계정의 권한, 승인 증빙 보관, 실제 주문 시스템과의 경계 | 05 |
| 코드 관리 | (이론) | Git 저장소 종류(클라우드형·설치형), 배포 방식, 환경별 Connection과 Lakehouse 값 관리 | 06 |

질문이 있으면 이 표의 주제별로 받습니다. 공식 문서에서 확인되지 않은 동작은 강사가 검증한 뒤 따로 답합니다.

## 이 장의 완료 기준

- 장마다 만든 항목과 확인한 결과를 1절의 표와 대조했습니다.
- 승인 뒤 `02_answers`의 정답 요약에서 Q1·Q2·Q5·Q6이 바뀐 것을 확인했고, Data agent(M365 Copilot 또는 Fabric)에 Q1과 Q6 이상을 다시 물어 같은 답을 받았습니다. 받지 못했다면 받지 못한 질문을 따로 적었습니다.
- `oa_am`이 Stop 상태이고, `pl_am_ingest`의 일정이 꺼져 있고, 활성 Spark 세션이 없습니다.

## Troubleshooting

- `02_answers`의 정답 요약이 승인 전 값(165,380주, 11.22%)이면 승인 반영이 끝나지 않은 것입니다. 05장 8단계로 `nb_apply_decision`이 Succeeded인지, `LimitRiskEvent`에 `resolved`가 있는지, `ops.trade_log`에 체결 기록 1행이 있는지 확인합니다.
- `02_answers`가 `Gold 기준일 … base_date=…와 다릅니다`처럼 기준일 오류로 멈추면 다른 기준일로 파이프라인을 실행한 것입니다. 기준일 `2026-11-13`으로 `pl_am_ingest`를 한 번 실행한 뒤 다시 Run all을 누릅니다. 승인한 체결 기록은 `ops.trade_log`에 남아 있어 다시 실행해도 승인 뒤 상태로 계산됩니다.
- `02_answers`는 맞는데 에이전트가 승인 전 수치를 말하면 앞 대화의 수치를 가져다 쓴 것일 수 있습니다. M365 Copilot에서는 새 채팅을 열고, Fabric에서는 Clear chat을 누른 뒤 다시 묻습니다. 실행 단계의 SQL 쿼리를 열어 `gold.holding`을 실제로 조회했는지 봅니다.
- Q6에 리밸런싱안을 추천하면 먼저 `EQGR01에 지금 동일종목 한도나 기업집단 한도를 넘은 종목이 있어?`라고 묻습니다. 초과가 없으면 리밸런싱이 필요 없다는 것이 정답이고, 어떤 안이든 추천했다면 오답으로 봅니다.
- 3단계 GQL 결과의 맨 위 행이 여전히 약 25.75이면 Graph가 승인 전 데이터를 보여 주는 것입니다. `nb_apply_decision`은 Graph 새로 고침을 요청만 하고 기다리지 않습니다. `ont_am`의 Manage → Graph 화면에서 Last refresh를 확인하고, 필요하면 새로 고침 아이콘을 누른 뒤 몇 분 뒤 다시 실행합니다.
- `oa_am`에서 Stop을 눌러도 상태가 바뀌지 않으면 페이지를 새로 고친 뒤 도구 모음을 다시 확인합니다. 그래도 Stop이 활성이면 강사에게 알립니다.

## 공식 문서

- [Data agent의 Ontology 문맥과 실행 원본](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-ontology-sources)
- [Operations agent 과금](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/operations-agent-billing)·[파이프라인 실행과 일정](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-runs)
- [Fabric 용량 일시 중지와 다시 시작](https://learn.microsoft.com/en-us/fabric/enterprise/pause-resume)

## 다음 단계

이 장까지 마치면 실습이 끝납니다. 필요한 장은 [목차](../README.md)에서 다시 볼 수 있습니다.

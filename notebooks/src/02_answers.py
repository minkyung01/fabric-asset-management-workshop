# %% [markdown]
# # 02. 질문 6개의 정답 계산
#
# 04장에서 Data agent에게 물어볼 업무 질문 6개의 정답을 Gold 데이터로 직접 계산합니다.
# 에이전트의 답이 그럴듯해 보여도 이 Notebook의 값과 다르면 정답으로 보지 않습니다.
#
# | 번호 | 유형 | 질문 |
# |---|---|---|
# | Q1 | 코드 연결 | 표준코드 QZ5101000113 펀드는 운용시스템 종목코드 A900110 종목을 몇 주 갖고 있어? 그 종목의 이름과 ISIN도 알려줘. |
# | Q2 | 규칙 | 기준일에 동일종목 투자 한도를 넘었거나 한도의 90% 이상인 펀드와 종목을 비중과 함께 알려줘. |
# | Q3 | 규칙(예외) | Contoso 가치주식 펀드의 Northwind반도체 보통주 비중이 10%를 넘는데, 동일종목 한도 초과야? |
# | Q4 | 용어 | Contoso 밸런스혼합 펀드는 Fabrikam캐피탈 주식과 사채를 합쳐 10% 넘게 갖고 있어. 동일종목 한도 위반이야? |
# | Q5 | 관계 | Fabrikam 그룹 계열사 증권을 펀드별로 합산하면 각각 몇 %야? 25%를 넘은 펀드는 계열사별로 나눠서 보여줘. |
# | Q6 | What-if | Contoso 성장주식 펀드의 한도 초과를 해소 기한 안에 해소하는 리밸런싱안 중 비용이 가장 낮은 안은 뭐야? 실행하면 비중이 어떻게 돼? |
#
# 이 Notebook은 데이터를 읽기만 하고, 테이블을 만들거나 바꾸지 않습니다. 02장에서 `01_ingest_validate`가 만든 `gold` 테이블을 Spark SQL로 읽어 계산합니다.
# 도구 모음의 Run all을 누릅니다. 약 1분 걸립니다. 실행이 끝나면 각 셀의 예상 결과와 비교합니다.
#
# 05장에서 리밸런싱안 승인을 반영한 뒤에 다시 실행하면 매도가 반영된 비중으로 계산하므로 결과가 달라집니다.

# %% [parameters]
base_date = "2026-11-13"

# %% [markdown]
# ## 0. 준비 — 동일종목 한도 판정
#
# Gold의 기준일이 `base_date`와 같은지 확인한 뒤, 펀드가 보유한 종목마다 동일종목 한도와 상태를 계산해 임시 뷰 `sec_limit`으로 둡니다(교육용 단순화이며 실제 규정 해석을 대신하지 않습니다).
#
# 1. 한도: `gold.limit_rule`의 동일종목 규칙(`scope` = 종목) 10%. 지분증권(주식)이고 발행사의 시가총액비중(`equity_mktcap_weight_pct`)이 10%보다 크면 그 비중까지가 한도입니다.
# 2. 종목: 발행사가 같아도 지분증권과 채무증권(사채)은 별개 종목입니다. 그래서 종목(`sec_id`)마다 따로 판정합니다.
# 3. 상태: 비중이 한도보다 크면 `초과`, 한도의 90%(`warn_ratio_pct`) 이상이면 `주의`, 그 밖에는 `정상`입니다.
#
# 예상 결과: `Gold 기준일 2026-11-13, 보유 종목 33행`이 출력됩니다.

# %%
from datetime import date, timedelta

base_date = str(base_date).strip()[:10]
BASE = date.fromisoformat(base_date)
gold_dates = sorted(str(r.base_date) for r in spark.sql("SELECT DISTINCT base_date FROM gold.fund").collect())
if gold_dates != [base_date]:
    raise ValueError(f"Gold 기준일 {gold_dates}이 base_date={base_date}와 다릅니다. 01_ingest_validate를 같은 기준일로 먼저 실행하세요.")

spark.sql("""
SELECT *,
       CASE WHEN weight_pct > limit_pct THEN '초과'
            WHEN weight_pct >= limit_pct * warn_ratio_pct / 100 THEN '주의'
            ELSE '정상' END AS status
FROM (
    SELECT h.fund_code, f.fund_name, s.sec_id, s.sec_name, s.sec_class, i.issuer_name, i.group_id,
           h.quantity, h.close_price, h.market_value_krw, f.total_asset_krw, h.weight_pct,
           CASE WHEN s.sec_class = '지분증권' AND i.equity_mktcap_weight_pct > r.limit_pct
                THEN i.equity_mktcap_weight_pct ELSE r.limit_pct END AS limit_pct,
           r.warn_ratio_pct
    FROM gold.holding h
    JOIN gold.fund f ON f.fund_code = h.fund_code
    JOIN gold.security s ON s.sec_id = h.sec_id
    JOIN gold.issuer i ON i.issuer_id = s.issuer_id
    CROSS JOIN (SELECT limit_pct, warn_ratio_pct FROM gold.limit_rule WHERE scope = '종목') r
) t
""").createOrReplaceTempView("sec_limit")

answers = []
print(f"Gold 기준일 {base_date}, 보유 종목 {spark.sql('SELECT COUNT(*) AS n FROM sec_limit').first().n}행")

# %% [markdown]
# ## Q1. 표준코드 펀드와 운용시스템 종목코드 연결
#
# 사무관리 시스템은 펀드를 표준코드(`QZ5101000113`)로, 운용시스템은 운용 코드(`EQGR01`)로 부릅니다. 종목도 운용시스템은 `A`+단축코드(`A900110`), 시세는 ISIN으로 부릅니다.
# Gold에서는 펀드 코드와 종목 ID로 통일했고 원래 코드도 열로 남겼으므로, 코드끼리 바로 연결됩니다.
#
# 예상 결과: 1행. `QZ5101000113` = EQGR01 Contoso 성장주식 펀드, `A900110` = Fabrikam전자 보통주(ISIN `QZ7900110002`), <b>165,380주</b>, 평가액 11,560,062,000원(11.22%)입니다.

# %%
q1 = spark.sql("""
SELECT f.std_fund_code, f.fund_code, f.fund_name, h.oms_sec_code, s.sec_id, s.isin, s.sec_name,
       h.quantity, h.close_price, h.market_value_krw, ROUND(h.weight_pct, 2) AS weight_pct
FROM gold.fund f
JOIN gold.holding h ON h.fund_code = f.fund_code
JOIN gold.security s ON s.sec_id = h.sec_id
WHERE f.std_fund_code = 'QZ5101000113' AND h.oms_sec_code = 'A900110'
""")
display(q1)
r = q1.first()
answers.append(("Q1", f"{r.std_fund_code} = {r.fund_code} {r.fund_name}, {r.oms_sec_code} = {r.sec_name}(ISIN {r.isin}) "
                      f"{r.quantity:,}주, 평가액 {r.market_value_krw:,.0f}원({r.weight_pct:.2f}%)"))

# %% [markdown]
# ## Q2. 동일종목 한도 초과·주의
#
# 0단계의 `sec_limit`에서 상태가 `정상`이 아닌 행을 고릅니다.
#
# 예상 결과: 3행. <b>EQGR01 Fabrikam전자 보통주 11.22%(한도 10%) 초과</b>, BDCP01 Tailspin건설 제7회 무보증사채 9.50% 주의, EQGR01 Litware소프트 보통주 9.27% 주의입니다.
# 초과는 2026-11-09(월)에 Fabrikam전자 주가가 오르면서 시작되었습니다(`ops.limit_check`의 `breach_since`).

# %%
q2 = spark.sql("""
SELECT fund_code, fund_name, sec_name, ROUND(weight_pct, 2) AS weight_pct, limit_pct, status
FROM sec_limit
WHERE status <> '정상'
ORDER BY CASE status WHEN '초과' THEN 0 ELSE 1 END, ROUND(weight_pct, 2) DESC, fund_code, sec_name
""")
display(q2)
answers.append(("Q2", ", ".join(f"{r.fund_code} {r.sec_name} {r.weight_pct:.2f}%(한도 {r.limit_pct:g}%) {r.status}" for r in q2.collect())))

# %% [markdown]
# ## Q3. 시가총액비중이 큰 종목의 한도
#
# Northwind반도체는 시가총액비중이 16.20%여서 지분증권 한도가 10%가 아니라 16.20%입니다. 주의 기준은 그 90%인 14.58%입니다.
#
# 예상 결과: 1행. EQVL01 Northwind반도체 보통주 13.38%, 한도 16.2%, 주의 기준 14.58% → <b>정상</b>(초과 아님)입니다.

# %%
q3 = spark.sql("""
SELECT fund_code, fund_name, sec_name, ROUND(weight_pct, 2) AS weight_pct, limit_pct,
       ROUND(limit_pct * warn_ratio_pct / 100, 2) AS warn_pct, status
FROM sec_limit
WHERE fund_code = 'EQVL01' AND sec_name = 'Northwind반도체 보통주'
""")
display(q3)
r = q3.first()
answers.append(("Q3", f"{r.fund_code} {r.sec_name} {r.weight_pct:.2f}% / 한도 {r.limit_pct:g}%(시가총액비중), 주의 기준 {r.warn_pct:.2f}% → {r.status}"))

# %% [markdown]
# ## Q4. 같은 발행사의 주식과 사채
#
# 동일종목 한도는 종목마다 따로 봅니다. 발행사가 같아도 지분증권과 채무증권은 별개 종목이므로 두 비중을 더해 10%와 비교하지 않습니다.
# 같은 기업집단(Fabrikam 그룹)의 합산 비중은 Q5에서 따로 봅니다.
#
# 예상 결과: 2행. MXBL01 Fabrikam캐피탈 보통주 5.94%, Fabrikam캐피탈 제45회 무보증사채 5.94%로 둘 다 <b>정상</b>입니다. 두 비중의 합(11.88%)은 동일종목 한도와 비교하는 값이 아닙니다.

# %%
q4 = spark.sql("""
SELECT fund_code, fund_name, sec_name, sec_class, ROUND(weight_pct, 2) AS weight_pct, limit_pct, status
FROM sec_limit
WHERE fund_code = 'MXBL01' AND issuer_name = 'Fabrikam캐피탈'
ORDER BY sec_class
""")
display(q4)
rows = q4.collect()
answers.append(("Q4", ", ".join(f"{r.sec_name} {r.weight_pct:.2f}% {r.status}" for r in rows)
                + f" → 별개 종목이라 위반 아님(합계 {sum(r.weight_pct for r in rows):.2f}%는 동일종목 기준이 아님)"))

# %% [markdown]
# ## Q5. 기업집단 합산 비중
#
# 펀드 → 보유 종목 → 종목 → 발행사 → 기업집단으로 관계를 따라가 같은 기업집단 발행사의 모든 증권 비중을 더합니다. 03장에서 Graph로 탐색한 경로와 같습니다.
# 기업집단 합산 한도는 `gold.limit_rule`의 기업집단 규칙(Contoso 내부 기준, 25%)입니다.
#
# 예상 결과: 첫 표는 4행입니다. <b>EQGR01 25.75% 초과</b>, EQVL01 17.10%, MXBL01 15.86%, BDCP01 8.00%입니다.
# 두 번째 표는 EQGR01의 계열사별 3행으로, Fabrikam전자 보통주 11.22%, Fabrikam화학 보통주 8.70%, Fabrikam캐피탈 보통주 5.83%입니다.

# %%
spark.sql("""
SELECT l.fund_code, g.group_id, g.group_name, l.sec_name, l.weight_pct
FROM sec_limit l
JOIN gold.business_group g ON g.group_id = l.group_id
""").createOrReplaceTempView("group_member")
q5 = spark.sql("""
SELECT m.fund_code, m.group_name, ROUND(SUM(m.weight_pct), 2) AS group_weight_pct, COUNT(*) AS securities, MAX(r.limit_pct) AS limit_pct,
       CASE WHEN SUM(m.weight_pct) > MAX(r.limit_pct) THEN '초과'
            WHEN SUM(m.weight_pct) >= MAX(r.limit_pct) * MAX(r.warn_ratio_pct) / 100 THEN '주의'
            ELSE '정상' END AS status
FROM group_member m
CROSS JOIN (SELECT limit_pct, warn_ratio_pct FROM gold.limit_rule WHERE scope = '기업집단') r
WHERE m.group_name = 'Fabrikam 그룹'
GROUP BY m.fund_code, m.group_name
ORDER BY group_weight_pct DESC
""")
display(q5)
over = [r.fund_code for r in q5.collect() if r.status == "초과"]
q5_detail = spark.sql(f"""
SELECT fund_code, sec_name, ROUND(weight_pct, 2) AS weight_pct
FROM group_member
WHERE group_name = 'Fabrikam 그룹' AND fund_code IN ({", ".join(repr(f) for f in over) or "''"})
ORDER BY fund_code, weight_pct DESC
""")
display(q5_detail)
detail = q5_detail.collect()
answers.append(("Q5", ", ".join(f"{r.fund_code} {r.group_weight_pct:.2f}%" + (f" {r.status}" if r.status != "정상" else "") for r in q5.collect())
                + (" / " + ", ".join(f"{r.fund_code} {r.sec_name} {r.weight_pct:.2f}%" for r in detail) if detail else "")))

# %% [markdown]
# ## Q6. 한도를 기한 안에 해소하는 가장 싼 리밸런싱안
#
# EQGR01(Contoso 성장주식 펀드)의 리밸런싱안 5개를 하나씩 적용해 봅니다. 매도 수량은 기준일 종가로 팔고, 펀드 자산총액에서는 예상 비용만큼 줄어든다고 봅니다.
#
# 1. 해소 기한: 초과한 규칙의 해소 기간(`cure_days`, 10일)을 기준일에 더한 날, 2026-11-23입니다.
# 2. 한도 해소: 매도 후 이 펀드의 모든 종목·기업집단 비중이 한도 이하인가
# 3. 기한 충족: 기준일 + 소요일(`days_to_complete`)이 해소 기한 이전인가
#
# 예상 결과: 5행 중 두 조건을 모두 만족하는 안은 3개(G1·G2·G5)이고, 그중 가장 싼 안은 <b>OPT-G2 Fabrikam전자 장내 분할 매도(일 거래량의 10% 이내), 비용 7,993,000원</b>입니다.
# 2026-11-20에 끝나고, 매도 후 Fabrikam전자 9.50%, Fabrikam 그룹 24.03%가 됩니다.
# 더 싼 G3(5,328,000원)은 2026-11-27에 끝나 기한을 넘기고, G4(6,309,000원)는 Fabrikam화학만 팔아 Fabrikam전자 11.22% 초과가 그대로 남습니다.
# 05장에서 Operations agent가 추천하는 리밸런싱안도 같은 기준으로 계산합니다.

# %%
FUND = "EQGR01"
pos = spark.sql(f"SELECT * FROM sec_limit WHERE fund_code = '{FUND}'").collect()
grp_rule = spark.sql("SELECT * FROM gold.limit_rule WHERE scope = '기업집단'").first()
sec_rule = spark.sql("SELECT * FROM gold.limit_rule WHERE scope = '종목'").first()


def weights_after(sell_sec_id=None, sell_qty=0, cost=0):
    """매도 후 종목별 (비중, 한도)와 기업집단별 비중, 한도를 넘는 대상 목록"""
    total = pos[0].total_asset_krw - cost
    sec_w, grp_mv = {}, {}
    for p in pos:
        mv = p.market_value_krw - (sell_qty * p.close_price if p.sec_id == sell_sec_id else 0)
        sec_w[p.sec_id] = (mv / total * 100, p.limit_pct)
        if p.group_id:
            grp_mv[p.group_id] = grp_mv.get(p.group_id, 0) + mv
    grp_w = {g: mv / total * 100 for g, mv in grp_mv.items()}
    over = [s for s, (w, limit) in sec_w.items() if w > limit] + [g for g, w in grp_w.items() if w > grp_rule.limit_pct]
    return sec_w, grp_w, over


sec_w, grp_w, breached = weights_after()
if not breached:
    print(f"{FUND}: 기준일에 한도를 넘은 종목·기업집단이 없어 리밸런싱이 필요 없습니다.")
    answers.append(("Q6", f"{FUND}: 한도 초과가 없어 리밸런싱이 필요 없음"))
else:
    deadline = BASE + timedelta(days=min(sec_rule.cure_days if t in sec_w else grp_rule.cure_days for t in breached))
    sec_target = next((t for t in breached if t in sec_w), None)
    grp_target = next((t for t in breached if t in grp_w), None)
    print(f"{FUND} 기준일 초과 대상: {', '.join(breached)} → 해소 기한 {deadline}")

    rows = []
    for o in spark.sql(f"SELECT * FROM gold.rebalance_option WHERE fund_code = '{FUND}' ORDER BY est_cost_krw").collect():
        sec_w, grp_w, over = weights_after(o.sec_id, o.sell_qty, o.est_cost_krw)
        done = BASE + timedelta(days=o.days_to_complete)
        rows.append((o.option_id, o.option_name, o.sell_qty, o.est_cost_krw, done, done <= deadline,
                     round(sec_w[sec_target][0], 2) if sec_target else None, round(grp_w[grp_target], 2) if grp_target else None,
                     not over, not over and done <= deadline))
    q6 = spark.createDataFrame(rows, "option_id string, option_name string, sell_qty long, est_cost_krw long, done_date date, "
                                     "meets_deadline boolean, after_security_weight_pct double, after_group_weight_pct double, "
                                     "cures_limits boolean, feasible boolean")
    display(q6)
    best = min((r for r in q6.collect() if r.feasible), key=lambda r: (r.est_cost_krw, r.option_id), default=None)
    if best is None:
        answers.append(("Q6", f"{FUND}: 해소 기한 {deadline} 안에 모든 한도를 해소하는 리밸런싱안이 없음"))
    else:
        cheaper = [r for r in q6.collect() if r.est_cost_krw < best.est_cost_krw]
        answers.append(("Q6", f"{best.option_id} {best.option_name}, 비용 {best.est_cost_krw:,}원, {best.done_date} 완료(해소 기한 {deadline}) → "
                              f"종목 {best.after_security_weight_pct:.2f}%, 기업집단 {best.after_group_weight_pct:.2f}%"
                              + "".join(f" / 더 싼 {r.option_id}({r.est_cost_krw:,}원)은 "
                                        + ("기한을 넘김" if not r.meets_deadline else "한도를 해소하지 못함") for r in cheaper)))

# %% [markdown]
# ## 정답 요약
#
# 04장에서 Data agent의 답을 이 표와 비교합니다. 표현은 달라도 되지만 대상·수치·결론이 같아야 정답으로 봅니다.

# %%
for q, a in answers:
    print(f"{q}  {a}")

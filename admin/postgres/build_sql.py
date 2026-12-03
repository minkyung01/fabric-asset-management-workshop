#!/usr/bin/env python3
"""Contoso 자산운용 실습용 PostgreSQL 원천 데이터(가상)를 만듭니다.

    python admin/postgres/build_sql.py             # 01_schema.sql, 02_data.sql, 03_check.sql 다시 만들기
    python admin/postgres/build_sql.py --check     # 저장소의 SQL 파일이 최신인지 확인(클라우드 접속 없음)
    python admin/postgres/build_sql.py --expected  # Notebook이 계산할 기준일 한도 점검·리밸런싱안 정답 출력

모든 회사·펀드·종목·코드·수치는 가상입니다. 표준코드의 국가 자리에는 ISO 3166 사용자 지정 코드 QZ를 써서
실제 코드와 겹치지 않게 했습니다. 한도 규칙은 교육용으로 단순화했으며 실제 규정 해석을 대신하지 않습니다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_FILE = HERE / "01_schema.sql"
DATA_FILE = HERE / "02_data.sql"
CHECK_FILE = HERE / "03_check.sql"

START_DATE = dt.date(2026, 11, 2)
BASE_DATE = dt.date(2026, 11, 13)
JUMP_DATE = dt.date(2026, 11, 9)
TRADE_DATES = [d for d in (START_DATE + dt.timedelta(days=n) for n in range(12)) if d.weekday() < 5]

GROUPS = [
    ("GRP-FAB", "Fabrikam 그룹"),
    ("GRP-NWD", "Northwind 그룹"),
    ("GRP-TSP", "Tailspin 그룹"),
]

ISSUERS = [
    # issuer_id, issuer_name, group_id, industry, 지분증권 시가총액비중(%) — 비상장이면 None
    ("ISS-101", "Fabrikam전자", "GRP-FAB", "전기전자", 4.4),
    ("ISS-102", "Fabrikam화학", "GRP-FAB", "화학", 1.2),
    ("ISS-103", "Fabrikam캐피탈", "GRP-FAB", "여신금융", 0.3),
    ("ISS-201", "Northwind반도체", "GRP-NWD", "반도체", 16.2),
    ("ISS-202", "Northwind물산", "GRP-NWD", "유통", 1.8),
    ("ISS-301", "Tailspin항공", "GRP-TSP", "항공운송", 0.6),
    ("ISS-302", "Tailspin건설", "GRP-TSP", "건설", None),
    ("ISS-401", "Woodgrove은행", None, "은행", 2.1),
    ("ISS-402", "Litware소프트", None, "소프트웨어", 1.5),
    ("ISS-403", "Proseware바이오", None, "바이오", 0.9),
    ("ISS-404", "Relecloud통신", None, "통신", 1.1),
]

SECURITIES = [
    # key, sec_id, short_code, sec_name, sec_class, issuer_id, 2026-11-02 종가(채무증권은 액면 1만 원당 가격)
    ("FAB-E", "SEC-1011", "900110", "Fabrikam전자 보통주", "지분증권", "ISS-101", 52000),
    ("FAB-C", "SEC-1021", "900120", "Fabrikam화학 보통주", "지분증권", "ISS-102", 184000),
    ("FAB-K", "SEC-1031", "900130", "Fabrikam캐피탈 보통주", "지분증권", "ISS-103", 23500),
    ("FAB-K-B", "SEC-1032", "800131", "Fabrikam캐피탈 제45회 무보증사채", "채무증권", "ISS-103", 9985.40),
    ("NWD-S", "SEC-2011", "900210", "Northwind반도체 보통주", "지분증권", "ISS-201", 81000),
    ("NWD-T", "SEC-2021", "900220", "Northwind물산 보통주", "지분증권", "ISS-202", 132000),
    ("NWD-T-B", "SEC-2022", "800221", "Northwind물산 제12회 무보증사채", "채무증권", "ISS-202", 10012.30),
    ("TSP-A", "SEC-3011", "900310", "Tailspin항공 보통주", "지분증권", "ISS-301", 27800),
    ("TSP-B", "SEC-3021", "800321", "Tailspin건설 제7회 무보증사채", "채무증권", "ISS-302", 9940.10),
    ("WGB", "SEC-4011", "900410", "Woodgrove은행 보통주", "지분증권", "ISS-401", 61200),
    ("WGB-B", "SEC-4012", "800411", "Woodgrove은행 제2603회 은행채", "채무증권", "ISS-401", 10021.80),
    ("LTW", "SEC-4021", "900420", "Litware소프트 보통주", "지분증권", "ISS-402", 215000),
    ("PRW", "SEC-4031", "900430", "Proseware바이오 보통주", "지분증권", "ISS-403", 98400),
    ("RLC", "SEC-4041", "900440", "Relecloud통신 보통주", "지분증권", "ISS-404", 34650),
    ("RLC-B", "SEC-4042", "800441", "Relecloud통신 제33회 무보증사채", "채무증권", "ISS-404", 9998.70),
]

FUNDS = [
    # oms_fund_code, 표준코드 본문(검사 숫자 제외), fund_name, fund_type, manager_team, inception_date, 11-02 자산총액(원)
    ("EQGR01", "QZ510100011", "Contoso 성장주식 펀드", "주식형", "주식운용1팀", dt.date(2019, 3, 4), 100_000_000_000),
    ("EQVL01", "QZ510100022", "Contoso 가치주식 펀드", "주식형", "주식운용2팀", dt.date(2017, 6, 12), 80_000_000_000),
    ("MXBL01", "QZ520100033", "Contoso 밸런스혼합 펀드", "혼합형", "멀티에셋운용팀", dt.date(2020, 9, 1), 60_000_000_000),
    ("BDCP01", "QZ530100044", "Contoso 우량회사채 펀드", "채권형", "채권운용팀", dt.date(2018, 1, 15), 50_000_000_000),
]

START_WEIGHTS = {  # 2026-11-02 자산총액 대비 목표 비중(%)으로 수량을 정합니다. 나머지는 현금·기타 자산입니다.
    "EQGR01": {"FAB-E": 8.6, "FAB-C": 9.0, "FAB-K": 6.0, "NWD-S": 8.0, "NWD-T": 6.0, "TSP-A": 6.0,
               "WGB": 8.0, "LTW": 9.5, "PRW": 8.5, "RLC": 7.5},
    "EQVL01": {"NWD-S": 13.5, "NWD-T": 8.5, "WGB": 9.0, "RLC": 8.5, "TSP-A": 8.0, "FAB-C": 7.0,
               "LTW": 6.5, "PRW": 6.0, "FAB-K": 5.0, "FAB-E": 4.0},
    "MXBL01": {"NWD-S": 8.0, "FAB-K": 6.0, "FAB-K-B": 6.0, "WGB": 5.0, "LTW": 4.0, "FAB-E": 3.0,
               "TSP-B": 8.5, "RLC-B": 8.0},
    "BDCP01": {"TSP-B": 9.5, "RLC-B": 8.6, "WGB-B": 8.5, "FAB-K-B": 8.0, "NWD-T-B": 7.0},
}

LIMIT_RULES = [
    # rule_id, rule_name, scope, limit_pct, warn_ratio_pct, cure_days, legal_basis, rule_text
    ("LR-SEC", "동일종목 투자 한도", "종목", 10.0, 90.0, 10,
     "자본시장법 제81조제1항제1호가목, 시행령 제80조제1항제3호(교육용 단순화)",
     "펀드별 동일종목 평가액은 펀드 자산총액의 10% 이하. 같은 발행사라도 지분증권과 채무증권은 각각 별개 종목으로 본다. "
     "지분증권 발행사의 시가총액비중이 10%를 넘으면 그 시가총액비중까지 투자할 수 있다. 가격 변동으로 생긴 수동적 초과는 "
     "법령상 3개월 유예가 있지만 Contoso 내부 기준은 감지 기준일로부터 cure_days일 안에 해소한다."),
    ("LR-GRP", "동일 기업집단 합산 한도", "기업집단", 25.0, 90.0, 10,
     "Contoso 내부 운용 기준(가상)",
     "펀드별로 같은 기업집단에 속한 모든 발행사 증권(지분증권과 채무증권 모두)의 평가액 합계는 펀드 자산총액의 25% 이하. "
     "기업집단이 없는 발행사는 합산하지 않는다. 감지 기준일로부터 cure_days일 안에 해소한다."),
]

OPTIONS = [
    # option_id, fund, 매도 종목 key, option_name, method, days_to_complete, 비용률(%), (맞출 대상, 매도 후 목표 비중%)
    ("OPT-G1", "EQGR01", "FAB-E", "Fabrikam전자 블록딜 매도", "블록딜", 1, 2.5, ("종목", 9.5)),
    ("OPT-G2", "EQGR01", "FAB-E", "Fabrikam전자 장내 분할 매도(일 거래량의 10% 이내)", "장내 분할 매도", 7, 0.45, ("종목", 9.5)),
    ("OPT-G3", "EQGR01", "FAB-E", "Fabrikam전자 장내 분할 매도(일 거래량의 5% 이내)", "장내 분할 매도", 14, 0.30, ("종목", 9.5)),
    ("OPT-G4", "EQGR01", "FAB-C", "Fabrikam화학 장내 매도(기업집단 합산 비중만 축소)", "장내 분할 매도", 4, 0.35, ("기업집단", 24.0)),
    ("OPT-G5", "EQGR01", "FAB-E", "Fabrikam전자 시간외 대량매매", "시간외 대량매매", 3, 1.2, ("종목", 9.5)),
]

ISSUER_BY_ID = {i[0]: {"issuer_id": i[0], "issuer_name": i[1], "group_id": i[2], "industry": i[3], "mktcap": i[4]}
                for i in ISSUERS}
GROUP_NAME = dict(GROUPS)


def isin(body: str) -> str:
    """ISO 6166 방식의 검사 숫자를 붙입니다(문자는 A=10 … Z=35로 바꾼 뒤 Luhn 계산)."""
    digits = "".join(str(int(c, 36)) for c in body)
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 == 0 else 1)
        total += n // 10 + n % 10
    return body + str((10 - total % 10) % 10)


def tick(price: float) -> int:
    for limit, step in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if price < limit:
            return step
    return 1000


def group_of(s: dict):
    return ISSUER_BY_ID[s["issuer_id"]]["group_id"]


def build_dataset() -> dict:
    sec = {}
    for i, (key, sec_id, short, name, klass, issuer_id, p0) in enumerate(SECURITIES):
        bond = klass == "채무증권"
        code = isin(("QZ6" if bond else "QZ7") + short + ("01" if bond else "00"))
        prices = {}
        for k, d in enumerate(TRADE_DATES):
            amp = 0.0006 if bond else 0.006
            m = 1 + amp * (math.sin(1.3 * k + 0.9 * i) - math.sin(0.9 * i))
            if key == "FAB-E" and d >= JUMP_DATE:
                m *= 1.35
            p = p0 * m
            prices[d] = round(p, 2) if bond else int(round(p / tick(p)) * tick(p))
        sec[key] = {"key": key, "sec_id": sec_id, "short_code": short, "isin": code, "sec_name": name,
                    "sec_class": klass, "issuer_id": issuer_id, "oms_code": code if bond else "A" + short,
                    "prices": prices}

    funds, holdings = {}, []
    for oms, std_body, name, ftype, team, inception, total0 in FUNDS:
        invested = 0.0
        for key, w in START_WEIGHTS[oms].items():
            s = sec[key]
            unit = 100 if s["sec_class"] == "채무증권" else 10
            qty = int(round(w / 100 * total0 / s["prices"][START_DATE] / unit) * unit)
            invested += qty * s["prices"][START_DATE]
            holdings.append({"fund": oms, "key": key, "quantity": qty})
        funds[oms] = {"oms_fund_code": oms, "std_fund_code": isin(std_body), "fund_name": name, "fund_type": ftype,
                      "manager_team": team, "inception_date": inception, "cash_other_krw": int(round(total0 - invested))}

    options = []
    snap = snapshot(sec, funds, holdings, BASE_DATE)
    for option_id, fund, key, name, method, days, rate, (target_type, target_pct) in OPTIONS:
        f = snap[fund]
        price = sec[key]["prices"][BASE_DATE]
        if target_type == "종목":
            excess = f["mv"][key] - target_pct / 100 * f["total"]
        else:
            group = group_of(sec[key])
            excess = sum(mv for k, mv in f["mv"].items() if group_of(sec[k]) == group) - target_pct / 100 * f["total"]
        qty = int(math.ceil(excess / price / 10) * 10)
        cost = int(round(qty * price * rate / 100, -3))
        options.append({"option_id": option_id, "fund": fund, "key": key, "option_name": name, "method": method,
                        "sell_qty": qty, "days_to_complete": days, "est_cost_krw": cost})
    return {"securities": sec, "funds": funds, "holdings": holdings, "options": options}


def snapshot(sec: dict, funds: dict, holdings: list, day: dt.date, trades: list | None = None) -> dict:
    """펀드별 평가액·자산총액. trades는 (fund, key, 매도 수량, 비용) 목록이며 기준일 종가로 매도한 것으로 봅니다."""
    qty = {(h["fund"], h["key"]): h["quantity"] for h in holdings}
    cash = {f: v["cash_other_krw"] for f, v in funds.items()}
    for fund, key, sold, cost in trades or []:
        qty[(fund, key)] -= sold
        cash[fund] += sold * sec[key]["prices"][day] - cost
    out = {}
    for fund in funds:
        mv = {k: q * sec[k]["prices"][day] for (f, k), q in qty.items() if f == fund}
        out[fund] = {"mv": mv, "total": cash[fund] + sum(mv.values()),
                     "qty": {k: q for (f, k), q in qty.items() if f == fund}}
    return out


def limit_checks(sec: dict, snap: dict) -> list:
    """펀드별 종목·기업집단 한도 점검(Notebook의 ops.limit_check와 같은 규칙)."""
    rules = {r[2]: r for r in LIMIT_RULES}
    rows = []
    for fund, f in snap.items():
        groups = {}
        for key, mv in f["mv"].items():
            s = sec[key]
            mktcap = ISSUER_BY_ID[s["issuer_id"]]["mktcap"]
            limit = rules["종목"][3]
            if s["sec_class"] == "지분증권" and mktcap and mktcap > limit:
                limit = mktcap
            rows.append(_row(fund, "종목", s["sec_id"], s["sec_name"], mv, f["total"], limit, rules["종목"]))
            if group_of(s):
                groups[group_of(s)] = groups.get(group_of(s), 0) + mv
        for g, mv in groups.items():
            rows.append(_row(fund, "기업집단", g, GROUP_NAME[g], mv, f["total"], rules["기업집단"][3], rules["기업집단"]))
    return rows


def _row(fund, target_type, target_id, target_name, mv, total, limit, rule):
    weight = mv / total * 100
    status = "초과" if weight > limit else ("주의" if weight >= limit * rule[4] / 100 else "정상")
    return {"fund": fund, "target_type": target_type, "target_id": target_id, "target_name": target_name,
            "weight": weight, "limit": limit, "status": status, "rule_id": rule[0], "cure_days": rule[5]}


def first_breach(data: dict, fund: str, target_id: str):
    """현재 보유 수량을 과거 종가에 적용했을 때 기준일까지 연속으로 초과한 첫 날짜(시나리오 설명용)."""
    sec, funds, holdings = data["securities"], data["funds"], data["holdings"]
    first = None
    for d in (d for d in TRADE_DATES if d <= BASE_DATE):
        row = next(r for r in limit_checks(sec, snapshot(sec, funds, holdings, d))
                   if r["fund"] == fund and r["target_id"] == target_id)
        first = (first or d) if row["status"] == "초과" else None
    return first


def evaluate_options(data: dict) -> list:
    """리밸런싱안별 매도 후 비중·한도 해소·기한 충족 여부와 비용 순위(Notebook의 ops.option_eval과 같은 규칙)."""
    sec, funds, holdings = data["securities"], data["funds"], data["holdings"]
    base = limit_checks(sec, snapshot(sec, funds, holdings, BASE_DATE))
    rows = []
    for o in data["options"]:
        breached = [r for r in base if r["fund"] == o["fund"] and r["status"] == "초과"]
        if not breached:
            continue
        deadline = BASE_DATE + dt.timedelta(days=min(r["cure_days"] for r in breached))
        after = [r for r in limit_checks(sec, snapshot(sec, funds, holdings, BASE_DATE,
                                                       [(o["fund"], o["key"], o["sell_qty"], o["est_cost_krw"])]))
                 if r["fund"] == o["fund"]]
        by_id = {r["target_id"]: r for r in after}
        sec_ids = [r["target_id"] for r in breached if r["target_type"] == "종목"]
        grp_ids = [r["target_id"] for r in breached if r["target_type"] == "기업집단"]
        done = BASE_DATE + dt.timedelta(days=o["days_to_complete"])
        rows.append({**o, "done_date": done, "deadline": deadline,
                     "after_security_weight": by_id[sec_ids[0]]["weight"] if sec_ids else None,
                     "after_group_weight": by_id[grp_ids[0]]["weight"] if grp_ids else None,
                     "cures_limits": all(r["status"] != "초과" for r in after),
                     "meets_deadline": done <= deadline,
                     "sell_amount": o["sell_qty"] * sec[o["key"]]["prices"][BASE_DATE]})
    feasible = sorted((r for r in rows if r["cures_limits"] and r["meets_deadline"]),
                      key=lambda r: (r["est_cost_krw"], r["option_id"]))
    for rank, r in enumerate(feasible, 1):
        r["cost_rank"] = rank
    return rows


# ---------------------------------------------------------------- SQL

def q(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        raise TypeError("bool is not used")
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return f"{v:.2f}"
    if isinstance(v, dt.date):
        return f"DATE '{v.isoformat()}'"
    return "'" + str(v).replace("'", "''") + "'"


HEADER = ("-- admin/postgres/build_sql.py가 만든 파일입니다. 직접 고치지 말고 build_sql.py를 고친 뒤 다시 만듭니다.\n"
          "-- Contoso 자산운용 실습용 원천 DB(가상). 모든 회사·펀드·종목·코드·수치는 가상입니다.\n"
          "SET client_encoding = 'UTF8';\n")

TABLE_DDL = [
    ("ref_business_group", "기준정보: 기업집단", """
    group_id   varchar(10) PRIMARY KEY,
    group_name varchar(50) NOT NULL"""),
    ("ref_issuer", "기준정보: 발행사. equity_mktcap_weight_pct는 지분증권 시가총액비중(%), 비상장이면 NULL", """
    issuer_id   varchar(10) PRIMARY KEY,
    issuer_name varchar(50) NOT NULL,
    group_id    varchar(10) REFERENCES am.ref_business_group (group_id),
    industry    varchar(30) NOT NULL,
    equity_mktcap_weight_pct numeric(5, 2)"""),
    ("ref_security", "기준정보: 종목. 운용시스템은 주식을 A+단축코드로, 채권을 ISIN으로 부름", """
    sec_id     varchar(10) PRIMARY KEY,
    isin       varchar(12) NOT NULL UNIQUE,
    short_code varchar(6)  NOT NULL UNIQUE,
    sec_name   varchar(60) NOT NULL,
    sec_class  varchar(10) NOT NULL CHECK (sec_class IN ('지분증권', '채무증권')),
    issuer_id  varchar(10) NOT NULL REFERENCES am.ref_issuer (issuer_id)"""),
    ("ref_fund", "기준정보: 펀드. 운용시스템 코드와 사무관리 표준코드를 함께 가짐", """
    oms_fund_code  varchar(10) PRIMARY KEY,
    std_fund_code  varchar(12) NOT NULL UNIQUE,
    fund_name      varchar(60) NOT NULL,
    fund_type      varchar(10) NOT NULL,
    manager_team   varchar(30) NOT NULL,
    inception_date date NOT NULL"""),
    ("fa_fund_cash", "사무관리: 펀드별 현금·기타 자산(표준코드 기준)", """
    std_fund_code  varchar(12) NOT NULL,
    as_of_date     date NOT NULL,
    cash_other_krw bigint NOT NULL,
    PRIMARY KEY (std_fund_code, as_of_date)"""),
    ("oms_holding", "운용시스템: 펀드별 보유 수량(주식은 주, 채권은 액면 1만 원 단위)", """
    oms_fund_code varchar(10) NOT NULL,
    sec_code      varchar(12) NOT NULL,
    quantity      bigint NOT NULL,
    as_of_date    date NOT NULL,
    PRIMARY KEY (oms_fund_code, sec_code)"""),
    ("mkt_price", "시세: ISIN별 일별 종가(채권은 액면 1만 원당 가격)", """
    isin        varchar(12) NOT NULL,
    trade_date  date NOT NULL,
    close_price numeric(12, 2) NOT NULL,
    PRIMARY KEY (isin, trade_date)"""),
    ("cmp_limit_rule", "컴플라이언스: 투자 한도 규칙(교육용 단순화)", """
    rule_id        varchar(10) PRIMARY KEY,
    rule_name      varchar(40) NOT NULL,
    scope          varchar(10) NOT NULL,
    limit_pct      numeric(5, 2) NOT NULL,
    warn_ratio_pct numeric(5, 2) NOT NULL,
    cure_days      integer NOT NULL,
    legal_basis    varchar(120) NOT NULL,
    rule_text      varchar(400) NOT NULL"""),
    ("oms_rebalance_option", "운용시스템: 트레이딩 데스크가 준비한 리밸런싱 후보안(운용시스템 코드 기준)", """
    option_id        varchar(10) PRIMARY KEY,
    oms_fund_code    varchar(10) NOT NULL,
    sec_code         varchar(12) NOT NULL,
    option_name      varchar(80) NOT NULL,
    method           varchar(20) NOT NULL,
    sell_qty         bigint NOT NULL,
    days_to_complete integer NOT NULL,
    est_cost_krw     bigint NOT NULL,
    prepared_date    date NOT NULL"""),
]
SOURCE_TABLES = [t for t, _, _ in TABLE_DDL]


def schema_sql() -> str:
    names = ", ".join(f"am.{t}" for t in reversed(SOURCE_TABLES))
    parts = [HEADER,
             "CREATE SCHEMA IF NOT EXISTS am;\n",
             "DO $$\nBEGIN\n    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'am_reader') THEN\n"
             "        CREATE ROLE am_reader NOLOGIN;\n    END IF;\nEND\n$$;\n",
             f"DROP TABLE IF EXISTS {names};\n"]
    for table, comment, body in TABLE_DDL:
        parts.append(f"CREATE TABLE am.{table} ({body}\n);\nCOMMENT ON TABLE am.{table} IS {q(comment)};\n")
    parts.append("GRANT USAGE ON SCHEMA am TO am_reader;\n"
                 "GRANT SELECT ON ALL TABLES IN SCHEMA am TO am_reader;\n"
                 "ALTER DEFAULT PRIVILEGES IN SCHEMA am GRANT SELECT ON TABLES TO am_reader;\n")
    return "\n".join(parts)


def insert(table: str, columns: list, rows: list) -> str:
    values = ",\n".join("(" + ", ".join(q(v) for v in row) + ")" for row in rows)
    return f"INSERT INTO am.{table} ({', '.join(columns)}) VALUES\n{values};\n"


def data_sql(data: dict) -> str:
    sec, funds = data["securities"], data["funds"]
    parts = [HEADER, "BEGIN;\n", f"TRUNCATE {', '.join('am.' + t for t in SOURCE_TABLES)};\n",
             insert("ref_business_group", ["group_id", "group_name"], GROUPS),
             insert("ref_issuer", ["issuer_id", "issuer_name", "group_id", "industry", "equity_mktcap_weight_pct"],
                    [(i[0], i[1], i[2], i[3], i[4]) for i in ISSUERS]),
             insert("ref_security", ["sec_id", "isin", "short_code", "sec_name", "sec_class", "issuer_id"],
                    [(s["sec_id"], s["isin"], s["short_code"], s["sec_name"], s["sec_class"], s["issuer_id"])
                     for s in sec.values()]),
             insert("ref_fund", ["oms_fund_code", "std_fund_code", "fund_name", "fund_type", "manager_team",
                                 "inception_date"],
                    [(f["oms_fund_code"], f["std_fund_code"], f["fund_name"], f["fund_type"], f["manager_team"],
                      f["inception_date"]) for f in funds.values()]),
             insert("fa_fund_cash", ["std_fund_code", "as_of_date", "cash_other_krw"],
                    [(f["std_fund_code"], BASE_DATE, f["cash_other_krw"]) for f in funds.values()]),
             insert("oms_holding", ["oms_fund_code", "sec_code", "quantity", "as_of_date"],
                    [(h["fund"], sec[h["key"]]["oms_code"], h["quantity"], BASE_DATE) for h in data["holdings"]]),
             insert("mkt_price", ["isin", "trade_date", "close_price"],
                    [(s["isin"], d, float(p)) for s in sec.values() for d, p in s["prices"].items()]),
             insert("cmp_limit_rule", ["rule_id", "rule_name", "scope", "limit_pct", "warn_ratio_pct", "cure_days",
                                       "legal_basis", "rule_text"], LIMIT_RULES),
             insert("oms_rebalance_option", ["option_id", "oms_fund_code", "sec_code", "option_name", "method",
                                             "sell_qty", "days_to_complete", "est_cost_krw", "prepared_date"],
                    [(o["option_id"], o["fund"], sec[o["key"]]["oms_code"], o["option_name"], o["method"],
                      o["sell_qty"], o["days_to_complete"], o["est_cost_krw"], BASE_DATE) for o in data["options"]]),
             "COMMIT;\n"]
    return "\n".join(parts)


def expected_text(data: dict) -> str:
    sec, funds, holdings = data["securities"], data["funds"], data["holdings"]
    snap = snapshot(sec, funds, holdings, BASE_DATE)
    checks = limit_checks(sec, snap)
    lines = [f"기준일 {BASE_DATE}"]
    for fund, f in snap.items():
        lines.append(f"{fund} {funds[fund]['fund_name']} 자산총액 {f['total']:,.0f}원, 보유 {len(f['mv'])}종목, "
                     f"현금·기타 {funds[fund]['cash_other_krw']:,}원")
    lines.append("\n[한도 점검: 정상이 아닌 대상]")
    for r in checks:
        if r["status"] != "정상":
            first = first_breach(data, r["fund"], r["target_id"]) if r["status"] == "초과" else None
            lines.append(f"{r['fund']} {r['target_type']} {r['target_name']}: {r['weight']:.2f}% / 한도 {r['limit']:.2f}% "
                         f"→ {r['status']}" + (f" (초과 시작 {first})" if first else ""))
    lines.append("\n[기업집단 합산 비중]")
    for r in sorted((r for r in checks if r["target_type"] == "기업집단"), key=lambda r: (r["target_id"], -r["weight"])):
        lines.append(f"{r['target_name']} {r['fund']}: {r['weight']:.2f}% ({r['status']})")
    lines.append("\n[함정 확인: 시가총액비중 한도, 지분증권·채무증권 별개 종목]")
    for r in checks:
        if r["target_id"] in ("SEC-2011", "SEC-1031", "SEC-1032"):
            lines.append(f"{r['fund']} {r['target_name']}: {r['weight']:.2f}% / 한도 {r['limit']:.2f}% ({r['status']})")
    lines.append("\n[리밸런싱안 평가]")
    rows = evaluate_options(data)
    for r in rows:
        lines.append(f"{r['option_id']} {r['option_name']}: {r['sell_qty']:,}주 매도 {r['sell_amount']:,.0f}원, "
                     f"비용 {r['est_cost_krw']:,}원, {r['days_to_complete']}일 → 완료 {r['done_date']} / 기한 {r['deadline']}, "
                     f"매도 후 종목 {r['after_security_weight']:.2f}% · 기업집단 {r['after_group_weight']:.2f}%, "
                     f"한도 해소 {r['cures_limits']}, 기한 충족 {r['meets_deadline']}, 비용 순위 {r.get('cost_rank')}")
    best = next(r for r in rows if r.get("cost_rank") == 1)
    after = snapshot(sec, funds, holdings, BASE_DATE, [(best["fund"], best["key"], best["sell_qty"], best["est_cost_krw"])])
    lines.append(f"\n[{best['option_id']} 반영 후 {best['fund']}]")
    for r in limit_checks(sec, after):
        if r["fund"] == best["fund"] and r["status"] != "정상":
            lines.append(f"{r['target_type']} {r['target_name']}: {r['weight']:.2f}% / 한도 {r['limit']:.2f}% → {r['status']}")
    lines.append(f"자산총액 {after[best['fund']]['total']:,.0f}원, {sec[best['key']]['sec_name']} "
                 f"{after[best['fund']]['qty'][best['key']]:,}주")
    lines.append("\n[원천 테이블 행 수]")
    lines.append(", ".join(f"{t} {n}" for t, n in source_counts(data).items()))
    return "\n".join(lines)


def source_counts(data: dict) -> dict:
    return {"ref_business_group": len(GROUPS), "ref_issuer": len(ISSUERS), "ref_security": len(SECURITIES),
            "ref_fund": len(FUNDS), "fa_fund_cash": len(FUNDS), "oms_holding": len(data["holdings"]),
            "mkt_price": len(SECURITIES) * len(TRADE_DATES), "cmp_limit_rule": len(LIMIT_RULES),
            "oms_rebalance_option": len(data["options"])}


def check_sql(data: dict) -> str:
    counts = source_counts(data)
    values = ",\n".join(f"    ({q(t)}, (SELECT count(*) FROM am.{t}), {n})" for t, n in counts.items())
    return (HEADER
            + "-- 참가자 로그인(pNNN)으로 접속해 실행합니다. 9개 테이블 모두 OK이고 can_write가 false여야 합니다.\n"
            + "SELECT table_name, actual_rows, expected_rows,\n"
            + "       CASE WHEN actual_rows = expected_rows THEN 'OK' ELSE '확인 필요' END AS result\n"
            + f"FROM (VALUES\n{values}\n) AS t(table_name, actual_rows, expected_rows);\n\n"
            + "SELECT current_user AS login, has_table_privilege('am.ref_fund', 'INSERT') AS can_write;\n")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="SQL 파일이 최신인지 확인")
    parser.add_argument("--expected", action="store_true", help="정답 수치 출력")
    args = parser.parse_args()
    data = build_dataset()
    if args.expected:
        print(expected_text(data))
        return
    outputs = {SCHEMA_FILE: schema_sql(), DATA_FILE: data_sql(data), CHECK_FILE: check_sql(data)}
    if args.check:
        stale = [p.name for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        if stale:
            sys.exit("Out of date (run python admin/postgres/build_sql.py): " + ", ".join(stale))
        return
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"built {path.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()

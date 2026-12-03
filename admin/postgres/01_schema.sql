-- admin/postgres/build_sql.py가 만든 파일입니다. 직접 고치지 말고 build_sql.py를 고친 뒤 다시 만듭니다.
-- Contoso 자산운용 실습용 원천 DB(가상). 모든 회사·펀드·종목·코드·수치는 가상입니다.
SET client_encoding = 'UTF8';

CREATE SCHEMA IF NOT EXISTS am;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'am_reader') THEN
        CREATE ROLE am_reader NOLOGIN;
    END IF;
END
$$;

DROP TABLE IF EXISTS am.oms_rebalance_option, am.cmp_limit_rule, am.mkt_price, am.oms_holding, am.fa_fund_cash, am.ref_fund, am.ref_security, am.ref_issuer, am.ref_business_group;

CREATE TABLE am.ref_business_group (
    group_id   varchar(10) PRIMARY KEY,
    group_name varchar(50) NOT NULL
);
COMMENT ON TABLE am.ref_business_group IS '기준정보: 기업집단';

CREATE TABLE am.ref_issuer (
    issuer_id   varchar(10) PRIMARY KEY,
    issuer_name varchar(50) NOT NULL,
    group_id    varchar(10) REFERENCES am.ref_business_group (group_id),
    industry    varchar(30) NOT NULL,
    equity_mktcap_weight_pct numeric(5, 2)
);
COMMENT ON TABLE am.ref_issuer IS '기준정보: 발행사. equity_mktcap_weight_pct는 지분증권 시가총액비중(%), 비상장이면 NULL';

CREATE TABLE am.ref_security (
    sec_id     varchar(10) PRIMARY KEY,
    isin       varchar(12) NOT NULL UNIQUE,
    short_code varchar(6)  NOT NULL UNIQUE,
    sec_name   varchar(60) NOT NULL,
    sec_class  varchar(10) NOT NULL CHECK (sec_class IN ('지분증권', '채무증권')),
    issuer_id  varchar(10) NOT NULL REFERENCES am.ref_issuer (issuer_id)
);
COMMENT ON TABLE am.ref_security IS '기준정보: 종목. 운용시스템은 주식을 A+단축코드로, 채권을 ISIN으로 부름';

CREATE TABLE am.ref_fund (
    oms_fund_code  varchar(10) PRIMARY KEY,
    std_fund_code  varchar(12) NOT NULL UNIQUE,
    fund_name      varchar(60) NOT NULL,
    fund_type      varchar(10) NOT NULL,
    manager_team   varchar(30) NOT NULL,
    inception_date date NOT NULL
);
COMMENT ON TABLE am.ref_fund IS '기준정보: 펀드. 운용시스템 코드와 사무관리 표준코드를 함께 가짐';

CREATE TABLE am.fa_fund_cash (
    std_fund_code  varchar(12) NOT NULL,
    as_of_date     date NOT NULL,
    cash_other_krw bigint NOT NULL,
    PRIMARY KEY (std_fund_code, as_of_date)
);
COMMENT ON TABLE am.fa_fund_cash IS '사무관리: 펀드별 현금·기타 자산(표준코드 기준)';

CREATE TABLE am.oms_holding (
    oms_fund_code varchar(10) NOT NULL,
    sec_code      varchar(12) NOT NULL,
    quantity      bigint NOT NULL,
    as_of_date    date NOT NULL,
    PRIMARY KEY (oms_fund_code, sec_code)
);
COMMENT ON TABLE am.oms_holding IS '운용시스템: 펀드별 보유 수량(주식은 주, 채권은 액면 1만 원 단위)';

CREATE TABLE am.mkt_price (
    isin        varchar(12) NOT NULL,
    trade_date  date NOT NULL,
    close_price numeric(12, 2) NOT NULL,
    PRIMARY KEY (isin, trade_date)
);
COMMENT ON TABLE am.mkt_price IS '시세: ISIN별 일별 종가(채권은 액면 1만 원당 가격)';

CREATE TABLE am.cmp_limit_rule (
    rule_id        varchar(10) PRIMARY KEY,
    rule_name      varchar(40) NOT NULL,
    scope          varchar(10) NOT NULL,
    limit_pct      numeric(5, 2) NOT NULL,
    warn_ratio_pct numeric(5, 2) NOT NULL,
    cure_days      integer NOT NULL,
    legal_basis    varchar(120) NOT NULL,
    rule_text      varchar(400) NOT NULL
);
COMMENT ON TABLE am.cmp_limit_rule IS '컴플라이언스: 투자 한도 규칙(교육용 단순화)';

CREATE TABLE am.oms_rebalance_option (
    option_id        varchar(10) PRIMARY KEY,
    oms_fund_code    varchar(10) NOT NULL,
    sec_code         varchar(12) NOT NULL,
    option_name      varchar(80) NOT NULL,
    method           varchar(20) NOT NULL,
    sell_qty         bigint NOT NULL,
    days_to_complete integer NOT NULL,
    est_cost_krw     bigint NOT NULL,
    prepared_date    date NOT NULL
);
COMMENT ON TABLE am.oms_rebalance_option IS '운용시스템: 트레이딩 데스크가 준비한 리밸런싱 후보안(운용시스템 코드 기준)';

GRANT USAGE ON SCHEMA am TO am_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA am TO am_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA am GRANT SELECT ON TABLES TO am_reader;

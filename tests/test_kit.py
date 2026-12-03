"""Offline consistency checks for the workshop kit.

Run: python -m unittest discover -s tests -v

The scenario is recomputed from admin/postgres/build_sql.py and compared with the generated SQL and
notebooks, the expected answers and tables in the docs, and the admin scripts. Nothing here connects
to Azure or Fabric.
"""
from __future__ import annotations

import ast
import base64
import contextlib
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import textwrap
import types
import unittest
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


provision = load("provision", "admin/provision.py")
build_sql = load("build_sql", "admin/postgres/build_sql.py")
create_logins = load("create_logins", "admin/postgres/create_logins.py")  # imports provision.participants
build_notebooks = load("build_notebooks", "tools/build_notebooks.py")

DATA = build_sql.build_dataset()
SEC, FUNDS, HOLDINGS = DATA["securities"], DATA["funds"], DATA["holdings"]
BASE = build_sql.BASE_DATE
ISSUER = build_sql.ISSUER_BY_ID
GROUP_NAME = build_sql.GROUP_NAME
GROUP_LIMIT = build_sql.LIMIT_RULES[1][3]
DOCS = sorted((ROOT / "docs").glob("*.md"))
NOTEBOOKS = provision.NOTEBOOKS

# Words that must never appear in the kit (the real customer it was first prepared for and the kit it
# was copied from). Only SHA-256 digests of the lowercase words are stored so the words themselves
# never appear in the repository: (characters, length, digest).
FORBIDDEN = [
    ("[가-힣]", 4, "5afbb05a4ee92ee56be2b7d62154432e1a2d9753b4db5e62b128540c97357d4f"),
    ("[a-z]", 5, "d37e277c109cdb22dc02847bd3d2d17754b23054ef11d97d0c9267835226f735"),
    ("[a-z]", 3, "8a1de20d6c37c303b2303768d62013a6495c04fe546be635b3f1ad377e97cd9f"),
]


# ---------------------------------------------------------------- helpers

def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def doc(prefix):
    return next(p for p in DOCS if p.name.startswith(prefix))


def cells(line):
    parts = re.split(r"(?<!\\)\|", line.strip())[1:-1]
    return [p.replace("\\|", "|").replace("`", "").strip() for p in parts]


def table_rows(text, header):
    """Rows of the Markdown table whose header matches (backticks and indentation are ignored)."""
    want = cells(header)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("|") and cells(line) == want:
            rows = []
            for row in lines[i + 2:]:
                if not row.strip().startswith("|"):
                    break
                rows.append(cells(row))
            return rows
    raise AssertionError(f"table not found: {header}")


def without_fences(text):
    """Replaces fenced code blocks with blank lines so prose checks skip code."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
            out.append("")
        else:
            out.append("" if fenced else line)
    return "\n".join(out)


def fenced_blocks(text):
    blocks, current = [], None
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(textwrap.dedent("\n".join(current)))
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def notebook(name):
    return json.loads((ROOT / "notebooks" / f"{name}.ipynb").read_text(encoding="utf-8"))


def code_of(name):
    return "\n\n".join("".join(c["source"]) for c in notebook(name)["cells"] if c["cell_type"] == "code")


def markdown_of(name):
    return ["".join(c["source"]) for c in notebook(name)["cells"] if c["cell_type"] == "markdown"]


def parameters(name):
    cells_ = [c for c in notebook(name)["cells"] if "parameters" in c["metadata"].get("tags", [])]
    assert len(cells_) == 1, f"{name}: expected one parameters cell"
    tree = ast.parse("".join(cells_[0]["source"]))
    return {t.id: ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
            for t in node.targets}


def repo_files():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for name in files:
            path = Path(folder) / name
            rel = path.relative_to(ROOT).as_posix()
            if rel.startswith("admin/postgres/out/") or path.suffix.lower() == ".png":
                continue
            yield rel, path


def markdown_files():
    return [(rel, path) for rel, path in repo_files() if rel.endswith(".md")]


def forbidden_hits(text):
    text = text.lower()
    hits = []
    for chars, length, digest in FORBIDDEN:
        for run in re.findall(f"{chars}{{{length},}}", text):
            for i in range(len(run) - length + 1):
                if hashlib.sha256(run[i:i + length].encode("utf-8")).hexdigest() == digest:
                    hits.append(run)
    return hits


def ddl_columns():
    return {table: [line.split()[0] for line in body.strip().splitlines()
                    if not line.strip().startswith("PRIMARY KEY")]
            for table, _, body in build_sql.TABLE_DDL}


def gold_saves():
    """{gold table: [columns]} from the save(...) calls in 01_ingest_validate."""
    saves = {}
    for node in ast.walk(ast.parse(code_of("01_ingest_validate"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "save":
            table = ast.literal_eval(node.args[0])
            if table.startswith("gold."):
                saves[table] = [c.split()[0] for c in ast.literal_eval(node.args[2]).split(",")]
    return saves


GOLD_COUNTS = {
    "business_group": len(build_sql.GROUPS), "issuer": len(build_sql.ISSUERS), "security": len(SEC),
    "fund": len(FUNDS), "holding": sum(1 for h in HOLDINGS if h["quantity"]),
    "limit_rule": len(build_sql.LIMIT_RULES), "rebalance_option": len(DATA["options"]),
    "price": len(SEC) * len(build_sql.TRADE_DATES),
}


def gold_model():
    """Key and join columns of the Gold tables the Ontology binds to."""
    return {
        "gold.fund": [{"fund_code": f} for f in FUNDS],
        "gold.holding": [{"holding_id": f"{h['fund']}|{SEC[h['key']]['sec_id']}", "fund_code": h["fund"],
                          "sec_id": SEC[h["key"]]["sec_id"]} for h in HOLDINGS if h["quantity"]],
        "gold.security": [{"sec_id": s["sec_id"], "issuer_id": s["issuer_id"]} for s in SEC.values()],
        "gold.issuer": [{"issuer_id": i, "group_id": v["group_id"]} for i, v in ISSUER.items()],
        "gold.business_group": [{"group_id": g} for g, _ in build_sql.GROUPS],
        "gold.limit_rule": [{"rule_id": r[0]} for r in build_sql.LIMIT_RULES],
        "gold.rebalance_option": [{"option_id": o["option_id"], "fund_code": o["fund"],
                                   "sec_id": SEC[o["key"]]["sec_id"]} for o in DATA["options"]],
    }


# ---------------------------------------------------------------- scenario mirror

def half_up(x, n=2):
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-n), ROUND_HALF_UP)


def limit_of(s):
    mktcap = ISSUER[s["issuer_id"]]["mktcap"]
    return mktcap if s["sec_class"] == "지분증권" and mktcap and mktcap > 10 else 10.0


def status_of(weight, limit):
    return "초과" if weight > limit else ("주의" if weight >= limit * 90 / 100 else "정상")


def group_of(key):
    return ISSUER[SEC[key]["issuer_id"]]["group_id"]


def snap(trades=(), day=BASE):
    return build_sql.snapshot(SEC, FUNDS, HOLDINGS, day, list(trades))


def checks(snapshot):
    return build_sql.limit_checks(SEC, snapshot)


def fund_checks(snapshot, fund="EQGR01"):
    return {r["target_id"]: r for r in checks(snapshot) if r["fund"] == fund}


def best_option():
    return next(r for r in build_sql.evaluate_options(DATA) if r.get("cost_rank") == 1)


def option_trade(option_id):
    o = next(o for o in DATA["options"] if o["option_id"] == option_id)
    return (o["fund"], o["key"], o["sell_qty"], o["est_cost_krw"])


def positions(trades=()):
    """Holdings as the Gold layer stores them: weight rounded to 4 places, status judged on that weight."""
    s = snap(trades)
    rows = []
    for fund, f in s.items():
        for key, qty in f["qty"].items():
            if not qty:
                continue
            w4 = round(f["mv"][key] / f["total"] * 100, 4)
            limit = limit_of(SEC[key])
            rows.append({"fund": fund, "key": key, "name": SEC[key]["sec_name"], "qty": qty, "mv": f["mv"][key],
                         "w4": w4, "w2": half_up(w4), "limit": limit, "status": status_of(w4, limit)})
    return s, rows


def answers(trades=()):
    """The six Data agent answers (02_answers) computed independently from the source data."""
    s, rows = positions(trades)
    fund = next(f for f in FUNDS.values() if f["std_fund_code"] == "QZ5101000113")
    sec = next(x for x in SEC.values() if x["oms_code"] == "A900110")
    r = next(r for r in rows if r["fund"] == fund["oms_fund_code"] and r["key"] == sec["key"])
    q1 = (f"QZ5101000113 = {fund['oms_fund_code']} {fund['fund_name']}, A900110 = {sec['sec_name']}"
          f"(ISIN {sec['isin']}) {r['qty']:,}주, 평가액 {round(r['mv'], 2):,.0f}원({r['w2']:.2f}%)")

    flagged = sorted((r for r in rows if r["status"] != "정상"),
                     key=lambda r: (r["status"] != "초과", -r["w2"], r["fund"], r["name"]))
    q2 = ", ".join(f"{r['fund']} {r['name']} {r['w2']:.2f}%(한도 {r['limit']:g}%) {r['status']}" for r in flagged)

    r = next(r for r in rows if r["fund"] == "EQVL01" and r["limit"] > 10)
    q3 = (f"EQVL01 {r['name']} {r['w2']:.2f}% / 한도 {r['limit']:g}%(시가총액비중), "
          f"주의 기준 {half_up(r['limit'] * 90 / 100):.2f}% → {r['status']}")

    pair = sorted((r for r in rows if r["fund"] == "MXBL01" and SEC[r["key"]]["issuer_id"] == "ISS-103"),
                  key=lambda r: SEC[r["key"]]["sec_class"])
    q4 = (", ".join(f"{r['name']} {r['w2']:.2f}% {r['status']}" for r in pair)
          + f" → 별개 종목이라 위반 아님(합계 {sum(r['w2'] for r in pair):.2f}%는 동일종목 기준이 아님)")

    groups = []
    for code in FUNDS:
        members = [r for r in rows if r["fund"] == code and group_of(r["key"]) == "GRP-FAB"]
        raw = sum(r["w4"] for r in members)
        groups.append((code, half_up(raw), status_of(raw, GROUP_LIMIT), members))
    groups.sort(key=lambda g: -g[1])
    q5 = ", ".join(f"{code} {gw:.2f}%" + (f" {st}" if st != "정상" else "") for code, gw, st, _ in groups)
    over = sorted((g for g in groups if g[2] == "초과"), key=lambda g: g[0])
    if over:
        q5 += " / " + ", ".join(f"{code} {m['name']} {m['w2']:.2f}%" for code, _, _, members in over
                                for m in sorted(members, key=lambda m: -m["w4"]))

    eq = [r for r in rows if r["fund"] == "EQGR01"]
    breached = [r for r in eq if r["status"] == "초과"]
    if not breached and sum(r["w4"] for r in eq if group_of(r["key"]) == "GRP-FAB") <= GROUP_LIMIT:
        q6 = "EQGR01: 한도 초과가 없어 리밸런싱이 필요 없음"
    else:
        deadline = BASE + dt.timedelta(days=10)
        f = s["EQGR01"]
        evaluated = []
        for o in sorted((o for o in DATA["options"] if o["fund"] == "EQGR01"),
                        key=lambda o: (o["est_cost_krw"], o["option_id"])):
            mv = {k: round(v, 2) for k, v in f["mv"].items()}
            mv[o["key"]] -= o["sell_qty"] * SEC[o["key"]]["prices"][BASE]
            total = round(f["total"], 2) - o["est_cost_krw"]
            w = {k: v / total * 100 for k, v in mv.items()}
            gw = {}
            for k, v in w.items():
                if group_of(k):
                    gw[group_of(k)] = gw.get(group_of(k), 0) + v
            cures = all(v <= limit_of(SEC[k]) for k, v in w.items()) and all(v <= GROUP_LIMIT for v in gw.values())
            done = BASE + dt.timedelta(days=o["days_to_complete"])
            evaluated.append((o, cures, done <= deadline, done, w, gw))
        best = next(i for i, e in enumerate(evaluated) if e[1] and e[2])
        o, _, _, done, w, gw = evaluated[best]
        key = breached[0]["key"] if breached else o["key"]
        q6 = (f"{o['option_id']} {o['option_name']}, 비용 {o['est_cost_krw']:,}원, {done} 완료(해소 기한 {deadline}) "
              f"→ 종목 {round(w[key], 2):.2f}%, 기업집단 {round(gw[group_of(key)], 2):.2f}%")
        for cheaper, cures, meets, *_ in evaluated[:best]:
            q6 += (f" / 더 싼 {cheaper['option_id']}({cheaper['est_cost_krw']:,}원)은 "
                   + ("기한을 넘김" if not meets else "한도를 해소하지 못함"))
    return [f"Q{i}  {a}" for i, a in enumerate([q1, q2, q3, q4, q5, q6], 1)]


def answer_block(text):
    return [line.strip() for line in text.splitlines() if re.match(r"^\s*Q\d  ", line)]


def lower(value):
    return str(value).lower()


# ---------------------------------------------------------------- tests

class SourceDataTests(unittest.TestCase):
    def test_sql_files_are_up_to_date(self):
        expected = {build_sql.SCHEMA_FILE: build_sql.schema_sql(), build_sql.DATA_FILE: build_sql.data_sql(DATA),
                    build_sql.CHECK_FILE: build_sql.check_sql(DATA)}
        for path, text in expected.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text,
                             f"{path.name} is stale: run python admin/postgres/build_sql.py")

    def test_reader_role_can_only_read(self):
        schema = build_sql.schema_sql()
        self.assertIn("CREATE ROLE am_reader NOLOGIN;", schema)
        grants = [line.strip() for line in schema.splitlines() if re.match(r"\s*(GRANT|ALTER DEFAULT|REVOKE)", line)]
        self.assertEqual(grants, ["GRANT USAGE ON SCHEMA am TO am_reader;",
                                  "GRANT SELECT ON ALL TABLES IN SCHEMA am TO am_reader;",
                                  "ALTER DEFAULT PRIVILEGES IN SCHEMA am GRANT SELECT ON TABLES TO am_reader;"])

    def test_codes_are_fictional_valid_and_unique(self):
        def luhn_ok(code):
            digits = "".join(str(int(c, 36)) for c in code)
            total = 0
            for i, d in enumerate(reversed(digits)):
                n = int(d) * (2 if i % 2 else 1)
                total += n // 10 + n % 10
            return total % 10 == 0

        codes = [s["isin"] for s in SEC.values()] + [f["std_fund_code"] for f in FUNDS.values()]
        for code in codes:
            self.assertRegex(code, r"^QZ[0-9A-Z]{9}[0-9]$")  # QZ: ISO 3166 user-assigned, never a real issuer
            self.assertTrue(luhn_ok(code), code)
        self.assertEqual(len(set(codes)), len(codes))
        for field in ("sec_id", "short_code", "oms_code"):
            self.assertEqual(len({s[field] for s in SEC.values()}), len(SEC), field)

    def test_insert_row_counts_match_source_counts(self):
        counts = {}
        for block in re.finditer(r"INSERT INTO am\.(\w+) \([^)]*\) VALUES\n(.*?);\n", build_sql.data_sql(DATA), re.S):
            counts[block[1]] = sum(1 for line in block[2].splitlines() if line.startswith("("))
        self.assertEqual(counts, build_sql.source_counts(DATA))
        self.assertEqual(list(build_sql.source_counts(DATA)), build_sql.SOURCE_TABLES)


class NotebookTests(unittest.TestCase):
    def test_notebooks_are_built_from_sources(self):
        sources = sorted((ROOT / "notebooks" / "src").glob("*.py"))
        self.assertEqual(sorted(p.stem for p in sources), sorted(NOTEBOOKS))
        self.assertEqual(sorted(p.stem for p in (ROOT / "notebooks").glob("*.ipynb")), sorted(NOTEBOOKS))
        for path in sources:
            target = ROOT / "notebooks" / f"{path.stem}.ipynb"
            self.assertEqual(target.read_text(encoding="utf-8"), build_notebooks.build(path),
                             f"{target.name} is stale: run python tools/build_notebooks.py")

    def test_cells_compile_and_nothing_is_bound_to_a_workspace(self):
        guid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
        for name in NOTEBOOKS:
            nb = notebook(name)
            for i, cell in enumerate(c for c in nb["cells"] if c["cell_type"] == "code"):
                compile("".join(cell["source"]), f"{name}[{i}]", "exec")
            text = json.dumps(nb, ensure_ascii=False)
            self.assertNotIn("default_lakehouse", text, name)
            self.assertIsNone(guid.search(text), name)

    def test_parameters(self):
        self.assertEqual(parameters("01_ingest_validate"),
                         {"base_date": str(BASE), "refresh_graph": True, "wait_for_graph": True})
        self.assertEqual(parameters("03_risk_event"),
                         {"base_date": str(BASE), "eventhouse_name": provision.EVENTHOUSE, "send_to_eventhouse": True})
        best = best_option()
        self.assertEqual(parameters("nb_apply_decision"),
                         {"event_id": f"LIM-{best['fund']}-{BASE:%Y%m%d}", "option_id": best["option_id"]})

    def test_apply_reruns_ingest_with_its_parameters(self):
        calls = [n for n in ast.walk(ast.parse(code_of("nb_apply_decision")))
                 if isinstance(n, ast.Call) and ast.unparse(n.func) == "notebookutils.notebook.run"]
        self.assertEqual(len(calls), 1)
        target = ast.literal_eval(calls[0].args[0])
        self.assertIn(target, NOTEBOOKS)
        keys = {ast.literal_eval(k) for k in calls[0].args[2].keys}
        self.assertLessEqual(keys, set(parameters(target)))

    def test_ingest_validates_the_source_schema(self):
        tree = ast.parse(code_of("01_ingest_validate"))
        literals = {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    for t in n.targets if isinstance(t, ast.Name) and t.id in ("REQUIRED", "KEYS")}
        self.assertEqual(literals["REQUIRED"], ddl_columns())
        self.assertEqual(set(literals["KEYS"]), set(build_sql.SOURCE_TABLES))
        for table, keys in literals["KEYS"].items():
            for key in keys:
                self.assertLessEqual(set(key), set(literals["REQUIRED"][table]), table)

    def test_gold_tables(self):
        self.assertEqual(set(gold_saves()), {f"gold.{t}" for t in GOLD_COUNTS})

    def test_eventhouse_columns_agree(self):
        text = read("docs/05-operations-agent.md")
        body = text.split(".create-merge table LimitRiskEvent (", 1)[1].split(")", 1)[0]
        columns = re.findall(r"(\w+)\s*:\s*\w+", body)
        self.assertEqual(len(columns), 14)
        self.assertEqual(columns[:3], ["event_id", "status_time", "event_status"])
        for name in ("03_risk_event", "nb_apply_decision"):
            command = code_of(name).split(".set-or-append LimitRiskEvent <|", 1)[1].split('"""', 1)[0]
            self.assertEqual(re.findall(r"(\w+)\s*=", re.sub(r"\{[^{}]*\}", "", command)), columns, name)
        listed = re.search(r"열: `([^`]+)`", read("admin/data-design.md"))[1]
        self.assertEqual(listed.split(", "), columns)

    def test_question_table_matches_chapter_04(self):
        questions = table_rows(markdown_of("02_answers")[0], "| 번호 | 유형 | 질문 |")
        self.assertEqual([r[0] for r in questions], [f"Q{i}" for i in range(1, 7)])
        chapter = table_rows(read("docs/04-data-agent-m365.md"), "| 번호 | 유형 | 질문 | 확인할 정답 | 눈여겨볼 점 |")
        self.assertEqual([r[:3] for r in chapter], questions)


class AnswerTests(unittest.TestCase):
    def test_chapter_04_answers(self):
        self.assertEqual(answer_block(read("docs/04-data-agent-m365.md")), answers())

    def test_chapter_07_answers_after_approval(self):
        self.assertEqual(answer_block(read("docs/07-finish.md")), answers([option_trade(best_option()["option_id"])]))

    def test_changed_answers_are_listed_in_chapter_07(self):
        before, after = answers(), answers([option_trade(best_option()["option_id"])])
        changed = {b.split()[0] for b, a in zip(before, after) if b != a}
        self.assertEqual(changed, {"Q1", "Q2", "Q5", "Q6"})
        rows = table_rows(read("docs/07-finish.md"), "| 번호 | 승인 전(04장) | 승인 뒤 확인할 정답 |")
        self.assertEqual({r[0] for r in rows}, changed)

    def test_expected_text_agrees(self):
        best = best_option()
        self.assertEqual((best["option_id"], best["done_date"], best["deadline"]),
                         ("OPT-G2", BASE + dt.timedelta(days=7), BASE + dt.timedelta(days=10)))
        text = build_sql.expected_text(DATA)
        self.assertIn(f"[{best['option_id']} 반영 후 {best['fund']}]", text)


class DataDesignTests(unittest.TestCase):
    text = read("admin/data-design.md")

    def test_source_tables(self):
        rows = table_rows(self.text, "| 시스템 | 테이블 | 행 | 키 | 내용 |")
        self.assertEqual({r[1]: int(r[2]) for r in rows}, build_sql.source_counts(DATA))

    def test_funds(self):
        s = snap()
        rows = table_rows(self.text, "| 운용 코드 | 표준코드 | 펀드 | 유형 | 운용팀 | 설정일 | 보유 종목 | 자산총액(원) | 현금·기타(원) |")
        self.assertEqual(rows, [[c, f["std_fund_code"], f["fund_name"], f["fund_type"], f["manager_team"],
                                 f["inception_date"].isoformat(), str(len(s[c]["mv"])), f"{round(s[c]['total']):,}",
                                 f"{f['cash_other_krw']:,}"] for c, f in FUNDS.items()])

    def test_issuers(self):
        rows = table_rows(self.text, "| 발행사 ID | 발행사 | 기업집단 | 업종 | 시가총액비중(%) |")
        self.assertEqual(rows, [[i, v["issuer_name"], f"{v['group_id']} {GROUP_NAME[v['group_id']]}" if v["group_id"] else "–",
                                 v["industry"], "없음(비상장)" if v["mktcap"] is None else str(v["mktcap"])]
                                for i, v in ISSUER.items()])

    def test_securities(self):
        def price(s):
            p = s["prices"][BASE]
            return f"{p:,.2f}" if s["sec_class"] == "채무증권" else f"{p:,}"

        rows = table_rows(self.text, f"| 종목 ID | 종목 | 종류 | 발행사 | 단축코드 | 운용시스템 코드 | ISIN | 종가(원, {BASE:%m-%d}) |")
        self.assertEqual(rows, [[s["sec_id"], s["sec_name"], s["sec_class"], s["issuer_id"], s["short_code"],
                                 s["oms_code"], s["isin"], price(s)] for s in SEC.values()])

    def test_weights(self):
        by = {(r["fund"], r["target_id"]): r for r in checks(snap())}

        def cell(r):
            if r is None:
                return "–"
            return f"{r['weight']:.2f}" + ("" if r["status"] == "정상" else f" {r['status']}")

        expected = [[s["sec_name"], f"{limit_of(s):.2f}"] + [cell(by.get((f, s["sec_id"]))) for f in FUNDS]
                    for s in SEC.values()]
        expected += [[f"{name} 합산", f"{GROUP_LIMIT:.2f}"] + [cell(by.get((f, g))) for f in FUNDS]
                     for g, name in build_sql.GROUPS]
        self.assertEqual(table_rows(self.text, "| 대상 | 한도 | " + " | ".join(FUNDS) + " |"), expected)

    def test_daily_weights(self):
        expected = []
        for d in build_sql.TRADE_DATES:
            c = fund_checks(snap(day=d))
            sec, grp = c[SEC["FAB-E"]["sec_id"]], c["GRP-FAB"]
            expected.append([f"{d}({'월화수목금'[d.weekday()]})", f"{SEC['FAB-E']['prices'][d]:,}",
                             f"{sec['weight']:.2f} {sec['status']}", f"{grp['weight']:.2f} {grp['status']}"])
        rows = table_rows(self.text, "| 거래일 | Fabrikam전자 종가(원) | Fabrikam전자 보통주(%) | Fabrikam 그룹 합산(%) |")
        self.assertEqual(rows, expected)

    def test_lakehouse_tables(self):
        rows = table_rows(self.text, "| 스키마 | 테이블(행) | 키 | 내용 |")
        gold = {m[1]: int(m[2]) for r in rows if r[0] == "gold" for m in [re.match(r"(\w+)\((\d+)\)$", r[1])]}
        self.assertEqual(gold, GOLD_COUNTS)
        ops = {r[1].split("(")[0]: r[1] for r in rows if r[0] == "ops"}
        self.assertEqual(ops["limit_check"], f"limit_check({len(checks(snap()))})")
        self.assertEqual(ops["option_eval"], f"option_eval({len(build_sql.evaluate_options(DATA))})")

    def test_ontology(self):
        saves, model = gold_saves(), gold_model()
        entities = table_rows(self.text, "| 엔터티 타입 | Gold 테이블 | 키 | 인스턴스 |")
        table_of = {}
        for etype, table, key, count in entities:
            table_of[etype] = table
            self.assertIn(key, saves[table], etype)
            self.assertEqual(int(count), GOLD_COUNTS[table.split(".")[1]], etype)
        edges = 0
        for rtype, direction, column, count in table_rows(self.text, "| 관계 타입 | 방향 | 연결 열 | 에지 |"):
            source, target = direction.split(" → ")
            self.assertEqual(rtype.split("_")[0], source)
            self.assertEqual(rtype.split("_")[-1], target)
            a, b = table_of[source], table_of[target]
            self.assertIn(column, saves[a], rtype)
            self.assertIn(column, saves[b], rtype)
            pairs = sum(1 for x in model[a] for y in model[b] if x.get(column) is not None and x[column] == y.get(column))
            self.assertEqual(int(count), pairs, rtype)
            edges += pairs
        nodes = sum(int(r[3]) for r in entities)
        sentence = f"노드 {nodes}개·에지 {edges}개"
        self.assertIn(sentence, self.text)
        self.assertIn(sentence, read("docs/03-ontology-graph.md"))

    def test_query_answers(self):
        rows = {r[0]: r[1] for r in table_rows(self.text, "| 쿼리 | 정답 |")}
        _, pos = positions()
        members = sorted((r for r in pos if r["fund"] == "EQGR01" and group_of(r["key"]) == "GRP-FAB"),
                         key=lambda r: -r["w4"])
        found = [(i, float(w)) for i, w in re.findall(r"(SEC-\d+) ([\d.]+)", rows["EQGR01의 Fabrikam 그룹 종목"])]
        self.assertEqual(found, [(SEC[r["key"]]["sec_id"], r["w4"]) for r in members])

        def group_sums(trades=()):
            _, p = positions(trades)
            sums = {}
            for r in p:
                if group_of(r["key"]):
                    sums[(r["fund"], group_of(r["key"]))] = sums.get((r["fund"], group_of(r["key"])), 0) + r["w4"]
            return sorted(sums.items(), key=lambda kv: -kv[1])

        before, after = group_sums(), group_sums([option_trade(best_option()["option_id"])])
        text = rows["펀드·기업집단별 합산"]
        self.assertTrue(text.startswith(f"{len(before)}행."), text)
        for (fund, g), w in before[:2] + after[:1]:
            self.assertIn(f"{fund} {GROUP_NAME[g]} 약 {w:.2f}", text)

    def test_limit_status(self):
        expected = []
        for r in checks(snap()):
            if r["status"] == "정상":
                continue
            state = r["status"]
            if state == "초과":
                state += (f"({build_sql.first_breach(DATA, r['fund'], r['target_id'])}부터, "
                          f"해소 기한 {BASE + dt.timedelta(days=r['cure_days'])})")
            expected.append([r["fund"], r["target_name"], f"{r['weight']:.2f}% / 한도 {r['limit']:.2f}%", state])
        self.assertEqual(sorted(table_rows(self.text, "| 펀드 | 대상 | 비중 | 상태 |")), sorted(expected))

    def test_options(self):
        header = ("| 안 | 리밸런싱안 | 매도 | 매도 금액(원) | 예상 비용(원) | 완료일 | 매도 후 비중 | "
                  "`cures_limits` | `meets_deadline` | `cost_rank` |")
        ev = sorted(build_sql.evaluate_options(DATA), key=lambda r: (r["est_cost_krw"], r["option_id"]))
        self.assertEqual(table_rows(self.text, header), [
            [r["option_id"], r["option_name"], f"{SEC[r['key']]['sec_name']} {r['sell_qty']:,}주",
             f"{round(r['sell_amount']):,}", f"{r['est_cost_krw']:,}", f"{r['done_date']:%m-%d}({r['days_to_complete']}일)",
             f"{r['after_security_weight']:.2f} / {r['after_group_weight']:.2f}", lower(r["cures_limits"]),
             lower(r["meets_deadline"]), str(r.get("cost_rank", "–"))] for r in ev])

    def test_before_and_after_approval(self):
        best = best_option()
        key, fund = best["key"], best["fund"]
        sec_id, group = SEC[key]["sec_id"], group_of(key)
        before, after = snap(), snap([option_trade(best["option_id"])])
        cb, ca = fund_checks(before, fund), fund_checks(after, fund)
        fb, fa = before[fund], after[fund]
        event_id = f"LIM-{fund}-{BASE:%Y%m%d}"

        def holding(f, c):
            return f"{f['qty'][key]:,}주, {round(f['mv'][key]):,}원, {c[sec_id]['weight']:.2f}% {c[sec_id]['status']}"

        rows = {r[0]: r[1:] for r in table_rows(self.text, "| 항목 | 승인 전 | 승인 뒤 |")}
        self.assertEqual(rows, {
            f"{fund} {SEC[key]['sec_name']}": [holding(fb, cb), holding(fa, ca)],
            f"{fund} {GROUP_NAME[group]} 합산": [f"{cb[group]['weight']:.2f}% {cb[group]['status']}",
                                                 f"{ca[group]['weight']:.2f}% {ca[group]['status']}"],
            f"{fund} 자산총액": [f"{round(fb['total']):,}원", f"{round(fa['total']):,}원(예상 비용만큼 감소)"],
            f"{fund} 현금·기타": [f"{FUNDS[fund]['cash_other_krw']:,}원",
                                f"{round(fa['total'] - sum(fa['mv'].values())):,}원"],
            f"이벤트 {event_id}": ["open", "open → approved → resolved"],
            "ops.trade_log": ["0행", f"TRD-{event_id} 1행"],
        })


class ChapterTests(unittest.TestCase):
    readme = read("README.md")

    def agenda(self):
        def minutes(cell):
            return 0 if cell == "—" else int(re.search(r"\((\d+)분\)$", cell)[1])

        return [(r[0], r[1], minutes(r[2]), minutes(r[3])) for r in table_rows(self.readme, "| 시간 | 장 | 실습 | 이론 |")]

    def test_agenda_adds_up_to_three_hours(self):
        def clock(value):
            h, m = value.split(":")
            return int(h) * 60 + int(m)

        rows = self.agenda()
        self.assertEqual(len(rows), len(DOCS))
        now = 0
        for (time, chapter, practice, theory), path in zip(rows, DOCS):
            start, end = time.split("–")
            self.assertEqual(clock(start), now, time)
            now = clock(end)
            self.assertEqual(practice + theory, clock(end) - clock(start), time)
            title = path.read_text(encoding="utf-8").splitlines()[0][2:]
            self.assertEqual(chapter, f"[{title}](docs/{path.name})")
        self.assertEqual(now, 180)
        practice, theory = sum(r[2] for r in rows), sum(r[3] for r in rows)
        self.assertIn(f"실습 약 {practice}분, 이론과 소개 약 {theory}분", self.readme)

    def test_chapter_minutes_match_agenda(self):
        rows = self.agenda()
        for (_, _, practice, theory), path in zip(rows, DOCS):
            if path.name.startswith("00"):
                continue
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:12])
            m = re.search(r"실습 약 (\d+)분, (?:이론|정리와 Q&A) 약 (\d+)분입니다", head)
            found = (int(m[1]), int(m[2])) if m else (0, int(re.search(r"실습은 없고 이론 약 (\d+)분입니다", head)[1]))
            self.assertEqual(found, (practice, theory), path.name)
            self.assertTrue(any(line.startswith("이 장의 미션:") for line in head.splitlines()), path.name)
        totals = [int(m) for m in re.findall(r"^\s*(?:[-*]|\d+\.)\s.*—\s*(\d+)분", read("docs/00-scenario.md"), re.M)]
        self.assertEqual(totals, [p + t for _, _, p, t in rows])

    def test_navigation(self):
        titles = [p.read_text(encoding="utf-8").splitlines()[0] for p in DOCS]
        for i, path in enumerate(DOCS):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith(f"# {path.name[:2]}. "), path.name)
            parts = ["[목차](../README.md)"]
            if i:
                parts.append(f"이전: [{titles[i - 1][2:]}]({DOCS[i - 1].name})")
            if i < len(DOCS) - 1:
                parts.append(f"다음: [{titles[i + 1][2:]}]({DOCS[i + 1].name})")
            self.assertEqual(lines[2], " \\| ".join(parts), path.name)

    def test_readme_lists_notebooks_and_checks(self):
        rows = table_rows(self.readme, "| Notebook | 사용하는 장 | 용도 |")
        self.assertEqual([r[0] for r in rows], NOTEBOOKS)
        for command in ("python tools/build_notebooks.py --check", "python admin/postgres/build_sql.py --check",
                        "python -m unittest discover -s tests -v"):
            self.assertIn(command, self.readme)

    def test_chapter_01_source_counts(self):
        got = {}
        for r in table_rows(read("docs/01-postgresql-pipeline.md"), "| 원천 테이블 | 행 | 원천 테이블 | 행 |"):
            for name, count in ((r[0], r[1]), (r[2], r[3])):
                if name:
                    got[name.removeprefix("am.")] = int(count.replace(",", ""))
        self.assertEqual(got, build_sql.source_counts(DATA))

    def test_chapter_02_limit_check(self):
        expected = []
        for r in checks(snap()):
            if r["status"] == "정상":
                continue
            breach = r["status"] == "초과"
            expected.append((r["fund"], r["target_name"], round(r["weight"], 2), r["limit"], r["status"],
                             str(build_sql.first_breach(DATA, r["fund"], r["target_id"])) if breach else "NULL",
                             str(BASE + dt.timedelta(days=r["cure_days"])) if breach else "NULL"))
        rows = table_rows(read("docs/02-notebook-operations.md"),
                          "| fund_code | target_name | weight_pct | limit_pct | status | breach_since | cure_deadline |")
        got = [(r[0], r[1], float(r[2]), float(r[3]), r[4], r[5], r[6]) for r in rows]
        self.assertEqual(sorted(got), sorted(expected))

    def test_chapter_03_tables(self):
        text = read("docs/03-ontology-graph.md")
        design = read("admin/data-design.md")
        entities = table_rows(text, "| 엔터티 타입 | Gold 테이블 | 키 | 내용 |")
        self.assertEqual([r[:3] for r in entities],
                         [r[:3] for r in table_rows(design, "| 엔터티 타입 | Gold 테이블 | 키 | 인스턴스 |")])
        relations = table_rows(text, "| 관계 타입 | 방향 | 연결 열 |")
        expected = table_rows(design, "| 관계 타입 | 방향 | 연결 열 | 에지 |")
        self.assertEqual([(r[0], r[1], r[2]) for r in relations], [(r[0], r[1], f"{r[2]} = {r[2]}") for r in expected])

        _, pos = positions()
        members = sorted((r for r in pos if r["fund"] == "EQGR01" and group_of(r["key"]) == "GRP-FAB"),
                         key=lambda r: -r["w4"])
        rows = table_rows(text, "| sec_id | sec_name | oms_code | isin | weight_pct |")
        self.assertEqual([r[:4] + [float(r[4])] for r in rows],
                         [[SEC[m["key"]]["sec_id"], m["name"], SEC[m["key"]]["oms_code"], SEC[m["key"]]["isin"], m["w4"]]
                          for m in members])

    def test_chapter_05_tables(self):
        text = read("docs/05-operations-agent.md")
        ev = sorted(build_sql.evaluate_options(DATA), key=lambda r: (r["est_cost_krw"], r["option_id"]))
        rows = table_rows(text, "| 리밸런싱안 | 비용(원) | 완료일 | 매도 후 종목 / 기업집단(%) | cures_limits | meets_deadline | feasible | 순위 |")
        self.assertEqual(rows, [[f"{r['option_id']} {r['option_name']}", f"{r['est_cost_krw']:,}", str(r["done_date"]),
                                 f"{r['after_security_weight']:.2f} / {r['after_group_weight']:.2f}",
                                 lower(r["cures_limits"]), lower(r["meets_deadline"]),
                                 lower(r["cures_limits"] and r["meets_deadline"]), str(r.get("cost_rank", ""))]
                                for r in ev])

        best = best_option()
        fund, key = best["fund"], best["key"]
        sec_id, group = SEC[key]["sec_id"], group_of(key)
        after_snap = snap([option_trade(best["option_id"])])
        cb, ca = fund_checks(snap(), fund), fund_checks(after_snap, fund)

        def pct(w):
            return f"{float(half_up(round(w, 4))):g}"

        events = table_rows(text, "| event_status | security_weight_pct | group_weight_pct | 뜻 |")
        self.assertEqual([r[:3] for r in events], [
            ["open", pct(cb[sec_id]["weight"]), pct(cb[group]["weight"])],
            ["approved", pct(cb[sec_id]["weight"]), pct(cb[group]["weight"])],
            ["resolved", pct(ca[sec_id]["weight"]), pct(ca[group]["weight"])]])

        name = FUNDS[fund]["fund_name"]
        for line in (f"{name} {SEC[key]['sec_name']}: {after_snap[fund]['qty'][key]:,}주, {ca[sec_id]['weight']:.2f}% "
                     f"/ 한도 {ca[sec_id]['limit']:.2f}% → {ca[sec_id]['status']}",
                     f"{name} {GROUP_NAME[group]}: {ca[group]['weight']:.2f}% / 한도 {ca[group]['limit']:.2f}% "
                     f"→ {ca[group]['status']}",
                     f"LIM-{fund}-{BASE:%Y%m%d}: LimitRiskEvent에 resolved 추가"):
            self.assertIn(line, text)

    def test_chapter_07_tables(self):
        text = read("docs/07-finish.md")
        chapters = table_rows(text, "| 장 | 만든 것 | 확인할 결과 |")
        self.assertEqual([re.search(r"\d\d", r[0])[0] for r in chapters], [f"{i:02d}" for i in range(1, 7)])
        topics = table_rows(text, "| 주제 | 실습에서 한 것 | 실제 환경에서 정할 것 | 장 |")
        self.assertEqual(len(topics), 7)
        for r in topics:
            self.assertRegex(r[3], r"0[1-6]", r[0])


class LinkTests(unittest.TestCase):
    @staticmethod
    def slugs(text):
        seen, result = {}, set()
        for line in without_fences(text).splitlines():
            m = re.match(r"^#{1,6}\s+(.*)$", line)
            if not m:
                continue
            slug = re.sub(r"[^\w\- ]", "", m[1].strip().lower()).replace(" ", "-")
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            result.add(slug if n == 0 else f"{slug}-{n}")
        return result

    def test_relative_links_resolve(self):
        link = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
        for rel, path in markdown_files():
            text = path.read_text(encoding="utf-8")
            for target in link.findall(without_fences(text)):
                if re.match(r"^[a-z]+:", target):
                    continue
                file_part, _, anchor = target.partition("#")
                dest = (path.parent / file_part).resolve() if file_part else path
                self.assertTrue(dest.exists(), f"{rel}: {target}")
                if anchor and dest.suffix == ".md":
                    self.assertIn(anchor, self.slugs(dest.read_text(encoding="utf-8")), f"{rel}: {target}")

    def test_every_chapter_is_linked_from_readme(self):
        readme = read("README.md")
        for path in DOCS:
            self.assertIn(f"(docs/{path.name})", readme)


class HygieneTests(unittest.TestCase):
    def test_no_forbidden_names(self):
        for rel, path in repo_files():
            text = re.sub(r"data:image/[^\"')\s]+", "", path.read_bytes().decode("utf-8", "replace"))
            self.assertEqual(forbidden_hits(rel + "\n" + text), [], rel)

    def test_docs_use_placeholder_participant_ids(self):
        for path in [ROOT / "README.md", *DOCS]:
            found = re.findall(r"(?<![A-Za-z0-9])p\d{3}(?![0-9])", path.read_text(encoding="utf-8"))
            self.assertEqual(found, [], f"{path.name}: use pNNN in participant-facing docs")

    def test_no_bold_markup(self):
        texts = [(rel, path.read_text(encoding="utf-8")) for rel, path in markdown_files()]
        texts += [(f"{name}.ipynb", cell) for name in NOTEBOOKS for cell in markdown_of(name)]
        for rel, text in texts:
            self.assertNotIn("**", without_fences(text), rel)

    def test_removed_scope_stays_out(self):
        # Power BI and Foundry were removed from the kit. Power BI may only be named to say it is not used.
        texts = [(rel, path.read_text(encoding="utf-8")) for rel, path in markdown_files()]
        texts += [(f"{name}.ipynb", "\n".join("".join(c["source"]) for c in notebook(name)["cells"]))
                  for name in NOTEBOOKS]
        for rel, text in texts:
            self.assertIsNone(re.search(r"(?i)foundry", text), rel)
            for line in text.splitlines():
                if re.search(r"(?i)power ?bi", line):
                    self.assertIn("쓰지 않", line, rel)
            self.assertNotIn("한 셀씩", text, rel)
        for prefix in ("02", "04", "05", "07"):
            self.assertIn("Run all", doc(prefix).read_text(encoding="utf-8"), prefix)

    def test_numbered_lists_count_up(self):
        texts = [(rel, path.read_text(encoding="utf-8")) for rel, path in markdown_files()]
        texts += [(f"{name}.ipynb", cell) for name in NOTEBOOKS for cell in markdown_of(name)]
        for rel, text in texts:
            last = {}
            for line in without_fences(text).splitlines():
                if line.lstrip().startswith("#"):
                    last = {}
                    continue
                m = re.match(r"^( *)(\d+)\.\s", line)
                if not m:
                    continue
                indent, n = len(m[1]), int(m[2])
                last = {k: v for k, v in last.items() if k <= indent}
                if n != 1 and indent in last:
                    self.assertGreater(n, last[indent], f"{rel}: {line.strip()[:50]}")
                last[indent] = n


class AssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arch = load("build_architecture", "tools/build_architecture.py")

    def test_architecture_outputs_are_up_to_date(self):
        original = self.arch.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "assets" / "icons", Path(tmp) / "assets" / "icons")
            self.arch.ROOT = Path(tmp)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.arch.build()
            finally:
                self.arch.ROOT = original
            for name in ("architecture.scene.json", "architecture.excalidraw", "architecture.svg"):
                self.assertEqual((Path(tmp) / "assets" / name).read_text(encoding="utf-8"),
                                 (ROOT / "assets" / name).read_text(encoding="utf-8"),
                                 f"{name} is stale: run python tools/build_architecture.py")

    def test_architecture_png(self):
        data = (ROOT / "assets" / "architecture.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (self.arch.WIDTH, self.arch.HEIGHT))

    def test_architecture_has_no_removed_services(self):
        for name in ("architecture.scene.json", "architecture.svg", "architecture.excalidraw"):
            text = re.sub(r"data:image/[^\"')\s]+", "", read(f"assets/{name}"))
            self.assertIsNone(re.search(r"(?i)power ?bi|foundry|snowflake|mcp|이론", text), name)

    def test_icon_attribution_covers_every_icon(self):
        named = set(re.findall(r"^\|\s*`([\w-]+\.svg)`\s*\|", read("assets/icon-attribution.md"), re.M))
        self.assertEqual(named, {p.name for p in (ROOT / "assets" / "icons").glob("*.svg")})


class RecordingFabric:
    dry_run = False

    def __init__(self, gets=None):
        self.gets, self.changes = gets or {}, []

    def get_all(self, url):
        return self.gets[url]

    def change(self, label, method, url, body=None):
        self.changes.append((label, method, url, body))
        return 201, {"id": "ws-id"}


class OntologyFabric(RecordingFabric):
    SOURCE = '{"workspaceId": "SRC-WS", "lakehouse": "src-lh", "sql": "src-sql", "server": "src-conn.example", ' \
             '"note": "copied from ws-p011"}'

    def __init__(self):
        super().__init__({"/workspaces/src-ws/items": [
            {"type": "Ontology", "displayName": "ont_am", "id": "src-ont"},
            {"type": "Lakehouse", "displayName": "lh_am", "id": "src-lh"}]})
        self.lro_calls = []

    def lro(self, method, url, body=None):
        self.lro_calls.append((method, url))
        encode = lambda text: base64.b64encode(text.encode()).decode()  # noqa: E731
        return 200, {"definition": {"format": "x", "parts": [{"path": "definition.json", "payload": encode(self.SOURCE)},
                                                             {"path": ".platform", "payload": encode("{}")}]}}

    def call(self, method, url, body=None, **_):
        sql = {"/workspaces/src-ws/lakehouses/src-lh": {"id": "src-sql", "connectionString": "src-conn"},
               "/workspaces/tgt-ws/lakehouses/tgt-lh": {"id": "tgt-sql", "connectionString": "tgt-conn"}}[url]
        return 200, {}, json.dumps({"properties": {"sqlEndpointProperties": sql}}).encode()


class ProvisionTests(unittest.TestCase):
    def args(self, **extra):
        return types.SimpleNamespace(**{"prefix": "ws-", "capacity": "cap", "update_notebooks": False,
                                        "skip_eventhouse": False, "copy_ontology_from": None, "role": "Contributor",
                                        **extra})

    def test_participants(self):
        self.assertEqual(provision.participants("p011-p013"), ["p011", "p012", "p013"])
        self.assertEqual(provision.participants("p011,p015-p016"), ["p011", "p015", "p016"])

    def test_dry_run_matches_admin_readme(self):
        block = next(b for b in fenced_blocks(read("admin/README.md")) if "[dry-run] create workspace" in b)
        argv = ["provision.py", "--capacity", "cap", "--participants", "p011", "--dry-run"]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(provision.Fabric, "get_all", return_value=[]), \
                mock.patch.object(provision, "token", side_effect=AssertionError("dry run must not call Azure")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            provision.main()
        self.assertEqual(out.getvalue().strip("\n"), block.strip("\n"))

    def test_provision_imports_notebooks_and_eventhouse(self):
        fab = RecordingFabric({"/workspaces": [], "/workspaces/ws-id/items": [],
                               "/workspaces/ws-id/kqlDatabases": [{"displayName": provision.EVENTHOUSE}]})
        with contextlib.redirect_stdout(io.StringIO()):
            provision.provision(fab, "p011", self.args(), {})
        self.assertEqual([c[0] for c in fab.changes],
                         ["create workspace"] + [f"import notebook {n}" for n in NOTEBOOKS]
                         + [f"create eventhouse {provision.EVENTHOUSE}"])
        self.assertEqual(fab.changes[0][3]["displayName"], "ws-p011")
        for (_, _, url, body), name in zip(fab.changes[1:], NOTEBOOKS):
            self.assertEqual(url, "/workspaces/ws-id/notebooks")
            part = body["definition"]["parts"][0]
            self.assertEqual(json.loads(base64.b64decode(part["payload"])), notebook(name))

    def test_copy_ontology_preconditions(self):
        fab = OntologyFabric()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            provision.copy_ontology(fab, "tgt-ws", "ws-p012", {("Ontology", "ont_am"): "x"}, "ws-p011", {})
        self.assertIn("exists; not copied", out.getvalue())
        cases = [({}, {"ws-p011": "src-ws"}, "Run --copy-ontology-from after chapter 02"),
                 ({("Lakehouse", "lh_am"): "tgt-lh"}, {}, "not found")]
        for items, workspaces, message in cases:
            with self.assertRaisesRegex(RuntimeError, message):
                provision.copy_ontology(fab, "tgt-ws", "ws-p012", items, "ws-p011", workspaces)
        fab.gets["/workspaces/src-ws/items"] = fab.gets["/workspaces/src-ws/items"][1:]
        with self.assertRaisesRegex(RuntimeError, "needs both"):
            provision.copy_ontology(fab, "tgt-ws", "ws-p012", {("Lakehouse", "lh_am"): "tgt-lh"}, "ws-p011",
                                    {"ws-p011": "src-ws"})
        self.assertEqual(fab.changes, [])

    def test_copy_ontology_rebinds_to_the_target_workspace(self):
        fab = OntologyFabric()
        with contextlib.redirect_stdout(io.StringIO()):
            provision.copy_ontology(fab, "tgt-ws", "ws-p012", {("Lakehouse", "lh_am"): "tgt-lh"}, "ws-p011",
                                    {"ws-p011": "src-ws"})
        self.assertEqual(fab.lro_calls, [("POST", "/workspaces/src-ws/items/src-ont/getDefinition")])
        [(label, method, url, body)] = fab.changes
        self.assertEqual((label, method, url), ("copy ontology ont_am from ws-p011", "POST", "/workspaces/tgt-ws/items"))
        self.assertEqual((body["displayName"], body["type"], body["definition"]["format"]), ("ont_am", "Ontology", "x"))
        [part] = body["definition"]["parts"]
        self.assertEqual(part["path"], "definition.json")
        self.assertEqual(json.loads(base64.b64decode(part["payload"])),
                         {"workspaceId": "tgt-ws", "lakehouse": "tgt-lh", "sql": "tgt-sql", "server": "tgt-conn.example",
                          "note": "copied from ws-p012"})

    def test_copy_ontology_dry_run(self):
        fab = OntologyFabric()
        fab.dry_run = True
        with contextlib.redirect_stdout(io.StringIO()) as out:
            provision.copy_ontology(fab, "tgt-ws", "ws-p012", {("Lakehouse", "lh_am"): "tgt-lh"}, "ws-p011",
                                    {"ws-p011": "src-ws"})
        self.assertEqual(out.getvalue(), "  [dry-run] copy ontology ont_am from ws-p011\n")
        self.assertEqual((fab.changes, fab.lro_calls), ([], []))


class LoginTests(unittest.TestCase):
    def test_password_and_sql(self):
        for _ in range(20):
            pw = create_logins.password()
            self.assertRegex(pw, r"^[A-Za-z0-9]{20}$")
            self.assertTrue(any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw))
        self.assertEqual(create_logins.server_host("pg-test"), "pg-test.postgres.database.azure.com")
        self.assertEqual(create_logins.server_host("pg.example.com"), "pg.example.com")
        sql = create_logins.logins_sql({"p011": "Abc123", "p012": "Def456"}, "contoso_am")
        self.assertIn("CREATE ROLE p011 LOGIN PASSWORD 'Abc123';", sql)
        self.assertIn("ALTER ROLE p012 WITH LOGIN PASSWORD 'Def456';", sql)
        self.assertEqual(re.findall(r"GRANT (\S+) TO (\w+);", sql), [("am_reader", "p011"), ("am_reader", "p012")])
        self.assertEqual(create_logins.drop_sql({"p011": "x", "p012": "y"}).splitlines()[1:],
                         ["DROP ROLE IF EXISTS p011;", "DROP ROLE IF EXISTS p012;"])

    def test_main_writes_matching_csv_and_sql(self):
        with tempfile.TemporaryDirectory() as tmp:
            def run(*extra, participants="p011-p012"):
                argv = ["create_logins.py", "--participants", participants, "--server", "pg-test", "--out", tmp, *extra]
                with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                    create_logins.main()

            run()
            with open(Path(tmp) / "participant-logins.csv", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            sql = (Path(tmp) / "logins.sql").read_text(encoding="utf-8")
            self.assertEqual([r["user"] for r in rows], ["p011", "p012"])
            for r in rows:
                self.assertEqual((r["participant"], r["server"], r["port"], r["database"]),
                                 (r["user"], "pg-test.postgres.database.azure.com", "5432", "contoso_am"))
                self.assertIn(f"CREATE ROLE {r['user']} LOGIN PASSWORD '{r['password']}';", sql)
            with self.assertRaises(SystemExit):
                run()
            run("--force")
            with self.assertRaises(SystemExit) as error:
                run("--force", participants="u011")
            self.assertIn("pNNN", str(error.exception.code))


if __name__ == "__main__":
    unittest.main()

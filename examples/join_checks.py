"""Count inner joins that preserve a row count and a sum but lose invoices.

Only invented data. Requires Python 3.10+ with sqlite3, no packages or network.
Run from the repository root with python examples/join_checks.py.
"""

from collections import Counter
from itertools import product
from math import comb, factorial
import sqlite3

INVOICES = "ABCDEF"
AMOUNTS = (1000, 1200, 1400, 1600, 1800, 2000)  # cents
EXAMPLE = "AACDFF"

# Every six-character string over the invoice IDs describes one lookup.
# COUNT(DISTINCT ...) counts IDs that survived the join.
QUERY = """
WITH RECURSIVE
  lookup_list(s) AS (
    SELECT ''
    UNION ALL
    SELECT s || i.id FROM lookup_list CROSS JOIN invoices AS i
      WHERE length(s) < (SELECT count(*) FROM invoices)
  ),
  lookup_rows(s, invoice_id) AS (
    SELECT s, substr(s, pos, 1)
    FROM lookup_list CROSS JOIN positions
    WHERE length(s) = (SELECT count(*) FROM invoices)
  ),
  results AS (
    SELECT s, count(*) AS n, sum(i.cents) AS total,
           count(DISTINCT i.id) AS covered
    FROM invoices AS i JOIN lookup_rows AS r ON i.id = r.invoice_id
    GROUP BY s
  )
SELECT n, total, covered, count(*) FROM results GROUP BY n, total, covered
"""


def sql_histogram(labels, cents):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE invoices(id TEXT PRIMARY KEY, cents INTEGER NOT NULL)")
        db.execute("CREATE TABLE positions(pos INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO invoices VALUES (?,?)", zip(labels, cents, strict=True))
        db.executemany("INSERT INTO positions VALUES (?)", [(i+1,) for i in range(len(labels))])
        return Counter({(n, amount, covered): count
                        for n, amount, covered, count in db.execute(QUERY)})
    finally:
        db.close()


def experiment(labels=INVOICES, cents=AMOUNTS):
    n = len(labels)
    if not 1 <= n <= 6 or len(set(labels)) != n or any(len(x) != 1 for x in labels):
        raise ValueError("Use one to six distinct single-character keys")
    money = dict(zip(labels, cents, strict=True))
    target = sum(cents)
    population = Counter()
    # Sorted strings represent distinct sets of key multiplicities.
    shapes = set()
    for keys in product(labels, repeat=n):
        population[(n, sum(map(money.__getitem__, keys)), len(set(keys)))] += 1
        shapes.add(tuple(sorted(keys)))
    if sql_histogram(labels, cents) != population:
        raise AssertionError("Python and SQLite disagree")
    if len(shapes) != comb(2*n-1, n) or sum(population.values()) != n**n:
        raise AssertionError("Incomplete enumeration")
    correct = population[n, target, n]
    if correct != factorial(n):
        raise AssertionError("Incorrect permutation count")
    passed = sum(count for (_, amount, _), count in population.items() if amount == target)
    unique_passed = sum(sum(money[i] for i in shape) == target for shape in shapes)
    return {
        "ordered": (n**n, passed, correct, passed-correct),
        "ignoring order": (len(shapes), unique_passed, 1, unique_passed-1),
    }


def main():
    money = dict(zip(INVOICES, AMOUNTS, strict=True))
    print("Original IDs and cents", INVOICES, sum(AMOUNTS))
    print("Joined IDs and cents  ", EXAMPLE, sum(money[i] for i in EXAMPLE))
    print("Matches per invoice  ", " ".join(f"{i}={EXAMPLE.count(i)}" for i in INVOICES))
    print("Columns | total cases | count and sum pass | correct | false passes")
    for label, values in [("six prices", AMOUNTS), ("one price", (1500,)*6)]:
        for kind, counts in experiment(cents=values).items():
            print(label, kind, *counts)


if __name__ == "__main__":
    main()

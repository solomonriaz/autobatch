"""The front page of a blog on SQLite, in three ways. Every question to the database is made to take
one more millisecond, as over a network. Writes results.json."""

import json
import random
import sqlite3
import time
from statistics import median

from autobatch import Source, each, report

WAIT = 0.001


def database():
    rng, db = random.Random(0), sqlite3.connect(":memory:")
    db.executescript(
        "CREATE TABLE posts(id INTEGER PRIMARY KEY, author INT, title TEXT);"
        "CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, city INT);"
        "CREATE TABLE cities(id INTEGER PRIMARY KEY, name TEXT);"
        "CREATE TABLE comments(id INTEGER PRIMARY KEY, post INT, author INT);"
        "CREATE INDEX by_post ON comments(post);"
    )
    db.executemany("INSERT INTO posts VALUES(?,?,?)", [(i, rng.randrange(500), f"post {i}") for i in range(2000)])  # fmt: skip
    db.executemany("INSERT INTO people VALUES(?,?,?)", [(i, f"person {i}", rng.randrange(40)) for i in range(500)])  # fmt: skip
    db.executemany("INSERT INTO cities VALUES(?,?)", [(i, f"city {i}") for i in range(40)])
    db.executemany("INSERT INTO comments VALUES(?,?,?)", [(i, rng.randrange(2000), rng.randrange(500)) for i in range(8000)])  # fmt: skip
    return db


class Counted:
    def __init__(self, db, wait):
        self.db, self.wait, self.count = db, wait, 0

    def ask(self, sql, keys):
        self.count += 1
        if self.wait:
            time.sleep(self.wait)
        return self.db.execute(sql.replace("?", ",".join("?" * len(keys))), keys).fetchall()


def sources(link):
    def rows(sql):
        return lambda keys: {row[0]: row for row in link.ask(sql, keys)}

    def comments(keys):
        found = {k: [] for k in keys}
        for post, author in link.ask("SELECT post, author FROM comments WHERE post IN (?) ORDER BY id", keys):  # fmt: skip
            found[post].append(author)
        return found

    return (
        Source("post", rows("SELECT * FROM posts WHERE id IN (?)")),
        Source("person", rows("SELECT * FROM people WHERE id IN (?)")),
        Source("city", rows("SELECT * FROM cities WHERE id IN (?)")),
        Source("comments", comments),
    )


def simple(link, size):
    """Reads like a page and thinks of one thing at a time."""
    post, person, city, comments = sources(link)

    def signature(who):
        _, name, home = person(who)
        return f"{name} from {city(home)[1]}"

    def entry(number):
        _, author, title = post(number)
        voices = comments(number)
        return title, signature(author), each(signature, voices)

    return lambda: each(entry, range(size))


def by_hand(link, size):
    """The same page by someone who had batching in mind from the first line."""

    def page():
        numbers = list(range(size))
        posts = link.ask("SELECT * FROM posts WHERE id IN (?) ORDER BY id", numbers)
        said = link.ask("SELECT post, author FROM comments WHERE post IN (?) ORDER BY id", numbers)
        people = list({p[1] for p in posts} | {c[1] for c in said})
        people = {p[0]: p for p in link.ask("SELECT * FROM people WHERE id IN (?)", people)}
        homes = list({p[2] for p in people.values()})
        cities = dict(link.ask("SELECT * FROM cities WHERE id IN (?)", homes))
        sign = {i: f"{name} from {cities[home]}" for i, (_, name, home) in people.items()}
        voices = {n: [] for n in numbers}
        for number, author in said:
            voices[number].append(sign[author])
        return [(title, sign[author], voices[n]) for n, author, title in posts]

    return page


def measure(function, link, repeat):
    times = []
    for _ in range(repeat):
        link.count = 0
        begin = time.perf_counter()
        value = function()
        times.append(time.perf_counter() - begin)
    return value, link.count, round(median(times) * 1000, 2)


if __name__ == "__main__":
    db, table = database(), []
    for size in (10, 50, 200):
        row, pages = {"posts": size}, []
        for name, wait in (("with_waiting", WAIT), ("without_waiting", 0)):
            link = Counted(db, wait)
            page = simple(link, size)
            ways = {"one by one": page, "autobatch": lambda page=page: report(page).value, "by hand": by_hand(link, size)}  # fmt: skip
            for way, function in ways.items():
                value, count, ms = measure(function, link, 3 if wait else 20)
                pages.append(value)
                row.setdefault(way, {"queries": count})[f"ms_{name}"] = ms
        assert all(p == pages[0] for p in pages)
        row["rounds"] = report(page).rounds
        table.append(row)
        print(row)
    with open("results.json", "w") as file:
        json.dump(table, file, indent=2)

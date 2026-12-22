import random
import time

import pytest

from autobatch import Blocked, Hole, Source, each, report, run


class Table:
    """A source that remembers how it was asked."""

    def __init__(self, data):
        self.data, self.calls = data, []

    def __call__(self, keys):
        self.calls.append(list(keys))
        return {k: self.data[k] for k in keys if k in self.data}


@pytest.fixture
def world():
    friends = Table({i: [(i * k) % 50 for k in (3, 5, 7)] for i in range(50)})
    names = Table({i: f"name {i}" for i in range(50)})
    return friends, names, Source("friends", friends), Source("names", names)


def test_a_list_of_names_takes_two_rounds(world):
    _, names, friends_of, name_of = world

    def page(user):
        return [name_of(f) for f in friends_of(user)]

    result = report(page, 7)
    assert result.value == ["name 21", "name 35", "name 49"]
    assert result.rounds == result.queries == 2 and names.calls == [[21, 35, 49]]
    names.calls.clear()
    assert page(7) == result.value and len(names.calls) == 3, "without run it asks one by one"


def test_code_that_does_not_need_an_answer_yet_goes_on(world):
    _, _, friends_of, name_of = world

    def page(a, b):
        first = name_of(a)
        second = friends_of(b)
        return first.upper() + "!", second[0] + 1

    result = report(page, 1, 2)
    assert result.value == ("NAME 1!", 7) and result.rounds == 1


def test_each_keeps_the_others_going(world):
    _, _, friends_of, name_of = world

    def label(user):
        return sorted(name_of(friend) for friend in friends_of(user))

    slow = report(lambda: [label(u) for u in range(10)])
    fast = report(lambda: each(label, range(10)))
    assert slow.value == fast.value == [label(u) for u in range(10)]
    assert fast.rounds == 2 and slow.rounds > 5


def test_nothing_is_asked_twice(world):
    _, names, _, name_of = world
    result = report(lambda: each(lambda i: name_of(i % 3) + name_of(4), range(30)))
    assert names.calls == [[0, 4, 1, 2]] and result.answers == 4


def test_a_check_for_none_cannot_fool_it():
    """`x is None` is False for a hole, so the function first takes the wrong branch. That run is
    thrown away."""
    parents = Source("parents", Table({1: None, 2: 1}))

    def root(x):
        parent = parents(x)
        return x if parent is None else root(parent)

    assert run(root, 2) == 1


def test_a_loop_that_never_ends_with_holes():
    parents = Source("parents", Table({1: None, 2: 1, 3: 2, 4: 3}))

    def path(x):
        found = []
        while x is not None:
            found.append(x)
            x = parents(x)
        return found

    result = report(path, 4)
    assert result.value == [4, 3, 2, 1] and result.rounds == 4


def test_errors_are_real_ones(world):
    _, _, friends_of, name_of = world
    with pytest.raises(KeyError):
        run(name_of, 99)

    def careful(i):
        try:
            return name_of(i)
        except KeyError:
            return "nobody"

    assert run(each, careful, [1, 99]) == ["name 1", "nobody"]
    with pytest.raises(ZeroDivisionError):
        run(lambda: len(friends_of(1)) / 0)
    with pytest.raises(ZeroDivisionError):
        run(lambda: each(lambda _: 1 / 0, [1]))
    assert name_of(1) == "name 1", "after an error, everything is back to normal"


def test_large_requests_are_cut(world):
    names = Table({i: i for i in range(100)})
    source = Source("names", names, most=30)
    result = report(lambda: [source(i) for i in range(100)])
    assert [len(c) for c in names.calls] == [30, 30, 30, 10]
    assert result.rounds == 1 and result.queries == 4


def test_threads():
    def slow(keys):
        time.sleep(0.1)
        return {k: k for k in keys}

    a, b, c = (Source(n, slow) for n in "abc")
    begin = time.perf_counter()
    assert run(lambda: (a(1), b(2), c(3)), threads=True) == (1, 2, 3)
    assert time.perf_counter() - begin < 0.25


def test_holes():
    hole = Hole()
    for made in (hole + 1, 1 - hole, hole.name, hole["x"], hole(3), hole == 2, -hole):
        assert type(made) is Hole
    for use in (bool, len, list, hash, int, lambda h: isinstance(h, int), lambda h: 3 in h):
        with pytest.raises(Blocked):
            use(hole)


def test_text_made_from_a_hole_is_never_a_question():
    asked = Table({1: "a", "id a": "b", ("x", "id a"): "c"})
    get = Source("things", asked)

    def program():
        name = f"id {get(1)}"
        return get(name) + get(("x", name))

    assert run(program) == "bc" and asked.calls == [[1], ["id a", ("x", "id a")]]


def test_random_programs():
    """Every step adds up earlier results and asks for one number. The answer has to be right, and
    the number of rounds has to be the longest chain of steps that need each other."""
    rng = random.Random(0)
    square = Source("square", lambda keys: {k: (k * k + 1) % 1000 for k in keys})
    for _ in range(300):
        steps = [rng.sample(range(i), rng.randint(0, min(i, 3))) for i in range(rng.randint(1, 12))]

        def program(steps=steps):
            values = []
            for i, needs in enumerate(steps):
                values.append(square(sum([values[n] for n in needs], 100_000 * (i + 1))))
            return values

        depth = []
        for needs in steps:
            depth.append(1 + max((depth[n] for n in needs), default=0))
        result = report(program)
        assert result.value == program() and result.rounds == max(depth)

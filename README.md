# autobatch

[![tests](https://github.com/solomonriaz/autobatch/actions/workflows/tests.yml/badge.svg)](https://github.com/solomonriaz/autobatch/actions/workflows/tests.yml)

Write simple code that asks the database for one thing at a time, and all requests get grouped by themselves. The front page of a blog with 200 posts needs 2,422 queries when it is written the simple way. With `autobatch` the same code needs 6. If every query takes one extra millisecond, as over a network, that is 19 ms instead of 3.7 seconds.

```python
from autobatch import Source, each, report

FRIENDS = {"ada": ["grace", "alan"], "grace": ["ada", "alan"], "alan": ["ada"]}
CITIES = {"ada": "London", "grace": "New York", "alan": "Manchester"}


def table(rows):
    def fetch(keys):
        print("  asked for", keys)
        return {key: rows[key] for key in keys}

    return fetch


friends, city = Source("friends", table(FRIENDS)), Source("city", table(CITIES))


def line(name):
    return f"{name} from {city(name)}"


def page(name):
    return line(name) + " knows " + ", ".join(each(line, friends(name)))


print(report(each, page, ["ada", "grace", "alan"]).value)
```

It prints `asked for ['ada', 'grace', 'alan']` twice, once for the cities and once for the friends. The simple way would have asked eleven times.

## Inspired by Meta

[Haxl](https://github.com/facebook/Haxl) is a library from Facebook for the language Haskell. It groups requests to the same source, asks several sources at once and never asks for the same thing twice, while the code reads as if none of that happened. [The paper behind it](https://doi.org/10.1145/2628136.2628144) (Marlow et al., 2014) uses features of Haskell for this. I wanted to have it in plain Python.

This is an independent project. It is not affiliated with Meta and contains no code of Haxl.

## How it works

`run` starts your function. When it asks for something that is not there yet, it gets a hole instead of an answer. A hole can be stored, passed on, added, formatted and put into lists, and whatever is made from it is a hole again. So the function goes on and asks for more things. Only when it wants to know something about a hole, as in `if age > 18`, does it have to stop there.

Then everything that was asked for is fetched at once, and the function starts again from the top. This time the first answers are there, and it gets further. It is done when it finishes without any hole. Only that last run counts, so the result is the same as without grouping.

`each(function, items)` is a loop in which one item can wait while the others go on.

## Results

From `results.json`, written by `python benchmark.py`: the page of a blog on SQLite, with the names and cities of all authors and commenters. Every query is made to wait one millisecond.

| Posts | One by one | autobatch | Written by hand |
| --- | --- | --- | --- |
| 10 | 132 in 201 ms | 6 in 11 ms | 4 in 6 ms |
| 50 | 618 in 938 ms | 6 in 13 ms | 4 in 7 ms |
| 200 | 2,422 in 3,679 ms | 6 in 19 ms | 4 in 8 ms |

Someone who thinks about batching from the first line gets by with 4 queries and about half the time. The point is that you do not have to think about it.

The tests also build 300 random programs. The result is always the same as without grouping, and the number of rounds is always the length of the longest chain of requests that depend on each other. Fewer is impossible.

## Where it fails

- **Your function runs several times.** It must not send mails, change anything or roll dice.
- **`x is None` is false for a hole.** Python does not let anyone change that. The function may then take the wrong way for a moment and ask for something nobody needs. The result is still right, because a run with holes never counts.
- **Loops that end when something is `None`** could go on forever with holes. A round is stopped after 10,000 holes.
- Without a slow network there is little to gain. With 200 posts and no waiting, it takes 3.0 ms instead of 4.0 ms.

## Run it

```
git clone https://github.com/solomonriaz/autobatch
cd autobatch
pip install -e ".[dev]"
pytest
python benchmark.py
```

## Limitations

- It only reads. There is no way to write to the database through it.
- Answers are kept until `run` is over, and thrown away then.
- Code that uses `async` is not supported.

## License

MIT, for the code in this repository.

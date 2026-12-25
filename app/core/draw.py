"""
Who draws whom: a random cycle of user ids in which no neighbours form an
excluded pair (two players the room owner does not want to draw each other)
and nobody gives to a player they gave to in the game before.
"""
import random
from collections.abc import Callable

# random orders tried before the search: among the allowed cycles each is equally likely
SHUFFLE_ATTEMPTS = 1000
# the search gives up after this many steps (a cycle may not exist)
SEARCH_STEPS = 200_000

# fewer players: everyone would know who their Santa is
MIN_PLAYERS = 3

Exclusions = set[frozenset[int]]
# (santa, recipient): the other way round is allowed
Repeats = set[tuple[int, int]]


def random_cycle(ids: list[int], excluded: Exclusions = frozenset(),
                 repeats: Repeats = frozenset()) -> list[int] | None:
    """
    The ids in a random order where no neighbours (the last and the first
    included) form an excluded pair and nobody is followed by the recipient
    they have in repeats; None when there is no such order.
    """
    if not excluded and not repeats:
        return random.sample(ids, len(ids))

    def may_give(santa: int, recipient: int) -> bool:
        return frozenset((santa, recipient)) not in excluded and (santa, recipient) not in repeats

    def allowed(order: list[int]) -> bool:
        return all(may_give(a, order[(i + 1) % len(order)]) for i, a in enumerate(order))

    for _ in range(SHUFFLE_ATTEMPTS):
        order = random.sample(ids, len(ids))
        if allowed(order):
            return order
    return _search_cycle(ids, may_give)


def _search_cycle(ids: list[int], may_give: Callable[[int, int], bool]) -> list[int] | None:
    """Depth-first search in a random order: finds a cycle when random orders rarely fit."""
    options = {a: [b for b in ids if b != a and may_give(a, b)] for a in ids}

    def candidates(user_id: int):
        return iter(random.sample(options[user_id], len(options[user_id])))

    start = random.choice(ids)
    path, used, stack = [start], {start}, [candidates(start)]
    for _ in range(SEARCH_STEPS):
        if not stack:
            return None
        if len(path) == len(ids) and may_give(path[-1], start):
            return path
        following = next(stack[-1], None) if len(path) < len(ids) else None
        if following is None:
            stack.pop()
            used.discard(path.pop())
        elif following not in used:
            path.append(following)
            used.add(following)
            stack.append(candidates(following))
    return None

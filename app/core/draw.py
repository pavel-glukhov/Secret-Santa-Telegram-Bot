"""
Who draws whom: a random cycle of user ids in which no neighbours form an
excluded pair (two players the room owner does not want to draw each other).
"""
import random

# random orders tried before the search: among the allowed cycles each is equally likely
SHUFFLE_ATTEMPTS = 1000
# the search gives up after this many steps (a cycle may not exist)
SEARCH_STEPS = 200_000

Exclusions = set[frozenset[int]]


def random_cycle(ids: list[int], excluded: Exclusions = frozenset()) -> list[int] | None:
    """
    The ids in a random order where no neighbours (the last and the first
    included) form an excluded pair; None when there is no such order.
    """
    if not excluded:
        return random.sample(ids, len(ids))

    def allowed(order: list[int]) -> bool:
        return all(frozenset((a, order[(i + 1) % len(order)])) not in excluded for i, a in enumerate(order))

    for _ in range(SHUFFLE_ATTEMPTS):
        order = random.sample(ids, len(ids))
        if allowed(order):
            return order
    return _search_cycle(ids, excluded)


def _search_cycle(ids: list[int], excluded: Exclusions) -> list[int] | None:
    """Depth-first search in a random order: finds a cycle when random orders rarely fit."""
    options = {a: [b for b in ids if b != a and frozenset((a, b)) not in excluded] for a in ids}

    def candidates(user_id: int):
        return iter(random.sample(options[user_id], len(options[user_id])))

    start = random.choice(ids)
    path, used, stack = [start], {start}, [candidates(start)]
    for _ in range(SEARCH_STEPS):
        if not stack:
            return None
        if len(path) == len(ids) and frozenset((path[-1], start)) not in excluded:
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

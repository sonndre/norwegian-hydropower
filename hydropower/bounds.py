"""Independent DP for the 32 MWh teaching plant. No solver or scheduling imports.

Use only after commitment. An outcome in integer øre/MWh gives exact cash in øre.
The state is energy immediately available at the beginning of an hourly step.
"""


def optimum(prices, actual):
    """Best planning objective and min/max realized cash on its optimal face."""
    # In hourly MWh this is a network flow with integral bounds and supplies.
    # Its vertices, including the extrema on a tied optimal face, are integral.
    states = {16: (0, 0, 0)}
    for price, settlement in zip(prices, actual, strict=True):
        following = {}
        for stock, (objective, low, high) in states.items():
            for mw in range(11):
                end = stock + 4 - mw
                if not 0 <= end <= 32:
                    continue
                score = objective + price * mw
                cash = settlement * mw
                prior = following.get(end)
                if prior is None or score > prior[0]:
                    following[end] = score, low + cash, high + cash
                elif score == prior[0]:
                    following[end] = score, min(low + cash, prior[1]), max(high + cash, prior[2])
        states = following
    return states[16]

import os


def classify(a, b, c):
    if a > 0 and b > 0:
        for x in c:
            if x:
                return 1
    elif b:
        return 2
    else:
        return 3
    match a:
        case 1:
            pass
        case 2:
            pass
        case _:
            pass
    return 0


def simple():
    return 1

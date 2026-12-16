import time
from functools import wraps


def timer(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        start = time.perf_counter()

        try:
            return function(*args, **kwargs)
        finally:
            duration = time.perf_counter() - start

            print(f"{function.__name__}: {duration:.2f}s")

    return wrapper
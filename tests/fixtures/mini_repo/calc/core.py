"""A tiny module the SWE-bench tool tests search and edit."""


def add(a, b):
    return a + b


def rename(text):
    return text.title()


class Calculator:
    def total(self, values):
        result = 0
        for value in values:
            result = add(result, value)
        return result

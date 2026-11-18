def calculate(expression):
    allowed = "0123456789+-*/(). "
    if len(expression) > 200:
        return None
    return eval(expression)

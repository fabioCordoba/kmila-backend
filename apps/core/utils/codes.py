import random
import string


def generate_code(name: str) -> str:
    """Builds a short code from the initials of ``name``: "loan" -> ``L-12345``."""
    initials = "".join([word[0] for word in name.split()])[:3].upper()
    numbers = "".join(random.choices(string.digits, k=5))
    return f"{initials}-{numbers}"


def generate_unique_code(model, name: str) -> str:
    """Generates a code (always with the same prefix) not used yet by ``model``."""
    code = generate_code(name)
    while model.objects.filter(code=code).exists():
        code = generate_code(name)
    return code

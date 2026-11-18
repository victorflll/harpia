import random

SEED = 42
QUOTAS = {"claro": 4, "ambiguo": 2, "dados_faltantes": 2, "conflito": 2}


def sample(categories: dict[str, str], seed: int = SEED) -> list[str]:
    rng = random.Random(seed)
    selected = []
    for category, count in QUOTAS.items():
        population = sorted(key for key, value in categories.items() if value == category)
        selected.extend(rng.sample(population, count))
    rng.shuffle(selected)
    return selected

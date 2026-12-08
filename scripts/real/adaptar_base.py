"""Adapta a coleta publicada, separando alegações, gabaritos e referências."""
import argparse
from pathlib import Path

from checagem.adapters.outbound.real.repository import REAL_DATA, adapt

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--entrada", type=Path, default=Path("base_debate_globo.json"))
    parser.add_argument("--saida", type=Path, default=REAL_DATA)
    arguments = parser.parse_args()
    total = adapt(arguments.entrada, arguments.saida)
    print(f"{total} casos adaptados em {arguments.saida}.")

from dataclasses import asdict, is_dataclass
import json
from pathlib import Path
from typing import Annotated

import httpx
import typer

from ..application import collect, decide, evaluate
from .files import CaseInput, SyntheticRepository
from .language import ChatClient
from .runtime import agents_for

app = typer.Typer(no_args_is_help=True, help="Checagem educacional de alegações políticas sintéticas.")


def serialize(value):
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(type(value).__name__)


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=serialize)


@app.command()
def caso(
    id: Annotated[str | None, typer.Argument(help="ID do caso na base.")] = None,
    arquivo: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
):
    """Analisa um caso da base ou uma publicação com dossiê em JSON."""
    if (id is None) == (arquivo is None):
        raise typer.BadParameter("Informe um ID ou --arquivo.")
    try:
        case = CaseInput.model_validate_json(arquivo.read_bytes()).domain() if arquivo else SyntheticRepository().case(id)
    except (KeyError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    with httpx.Client(timeout=45) as http:
        client = ChatClient(http)
        result = decide(case, collect(case, agents_for(client)))
    result["modelo_configurado"] = client.model
    result["modelos_retornados_pela_api"] = sorted(client.models_used)
    if json_output:
        typer.echo(dump(result))
        return
    typer.echo(f"{result['id']} | {result['alegacao']}\n{result['veredito']}\n{result['justificativa']}")
    if result["proxima_acao"]:
        typer.echo(result["proxima_acao"])
    for row in result["evidencias"]:
        typer.echo(f"  {row['document']} | {row['quote']}")
    if result["divergencia"]:
        typer.echo("Divergência | " + ", ".join(f"{k}={v}" for k, v in result["divergencia"].items()))
    for name, opinion in result["agentes"].items():
        typer.echo(f"\n{name} | {opinion.status} | {opinion.verdict}\n{opinion.rationale}")
        typer.echo(dump(opinion.details))


@app.command()
def avaliar(
    todos: Annotated[bool, typer.Option(help="Avalia os 100 casos.")] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
):
    """Avalia o sistema completo e as quatro ablações."""
    with httpx.Client(timeout=45) as http:
        client = ChatClient(http)
        if not client.configured:
            typer.echo("Configure OPENAI_API_KEY ou as variáveis CHECAGEM_API_* e CHECAGEM_MODELO.", err=True)
            raise typer.Exit(2)
        results = evaluate(SyntheticRepository(), agents_for(client), todos)
    results["modelo_configurado"] = client.model
    results["modelos_retornados_pela_api"] = sorted(client.models_used)
    results["avaliacao_completa"] = not results["resumo"]["completo"]["falhas"]
    if json_output:
        typer.echo(dump(results))
    else:
        for variant, summary in results["resumo"].items():
            typer.echo(f"{variant} | {summary['acertos']} acertos, {summary['abstencoes']} abstenções, "
                       f"{summary['divergencias']} divergências, {summary['falhas']} falhas")
        for row in results["rodadas"]["completo"]:
            typer.echo(f"{row['id']} | {row['categoria']} | {row['veredito']} | esperado {row['esperado']}")
    if not results["avaliacao_completa"]:
        raise typer.Exit(1)

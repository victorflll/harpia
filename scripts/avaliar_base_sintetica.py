"""Avalia os 100 casos pela API, com checkpoints e ablação sem novas chamadas.

uv run --locked python scripts/avaliar_base_sintetica.py --saida DIRETORIO
A retomada preserva inclusive as falhas de validação: não seleciona novas respostas.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
import shutil
import subprocess
import time
from threading import Lock

import httpx

from checagem.adapters.files import DATA, JsonRepository
from checagem.adapters.language import ChatClient
from checagem.adapters.runtime import agents_for
from checagem.application import collect, compare_ablations
from checagem.domain import Verdict

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ('completo', 'sem_regras', 'sem_bayes', 'sem_llm', 'sem_neuro')
INPUTS = ['src/checagem/data/casos.json', 'src/checagem/data/gabaritos.json',
          'src/checagem/data/amostra.json', 'src/checagem/data/protocolo.txt',
          'src/checagem/data/rede.json', 'src/checagem/data/admissibilidade.clp',
          'src/checagem/data/comparacao.clp', 'src/checagem/adapters/language.py',
          'src/checagem/adapters/symbolic.py', 'src/checagem/adapters/bayesian.py',
          'src/checagem/application.py', 'src/checagem/domain.py', 'uv.lock']
INPUTS += ['src/checagem/adapters/runtime.py', 'scripts/avaliar_base_sintetica.py',
           'src/checagem/data/rede_independente.json']
INPUTS += ['scripts/gerar_base_debate.py', 'scripts/sintetica/casos_debate.py', 'scripts/sintetica/dossies_aurora.py', 'base_debate_globo.json']


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2, default=asdict)


class RecordingClient(ChatClient):
    def __init__(self, http):
        super().__init__(http)
        self.calls = []
        self.record_lock = Lock()
        self.transient_retries = 0

    def complete(self, instructions, payload):
        assert 'category' not in payload
        assert all('signal' not in doc for doc in payload['documents'])
        assert 'tema' not in (payload.get('context') or {})
        record = {'iniciado_em': now(), 'instrucoes': instructions, 'payload': payload}
        with self.record_lock:
            self.calls.append(record)
        start = time.perf_counter()
        try:
            return super().complete(instructions, payload)
        finally:
            record['duracao_s'] = round(time.perf_counter() - start, 3)


def assess_case(case_id, model, repository_root):
    repo = JsonRepository(Path(repository_root))
    case, gold = repo.case(case_id), repo.gold(case_id)
    start = time.perf_counter()
    requests = []

    def response_hook(response):
        response.read()
        try:
            body = response.json()
        except ValueError:
            body = {}
        row = {'status_http': response.status_code, 'modelo': body.get('model'),
               'id_resposta': body.get('id'), 'uso': body.get('usage'),
               'escolhas': body.get('choices'),
               'codigo_erro': (body.get('error') or {}).get('code')}
        requests.append(row)

    # Somente erros de transporte ou limitação temporária podem ser retomados.
    # Respostas que não passam na validação são preservadas como observadas.
    class RetryHTTP(httpx.Client):
        def post(self, *args, **kwargs):
            for attempt in range(3):
                try:
                    response = super().post(*args, **kwargs)
                except httpx.RequestError as exc:
                    requests.append({'erro_transporte': type(exc).__name__})
                    if attempt == 2:
                        raise
                else:
                    try:
                        code = (response.json().get('error') or {}).get('code')
                    except (ValueError, AttributeError):
                        code = None
                    if response.status_code not in {429, 500, 502, 503, 504} or code == 'insufficient_quota' or attempt == 2:
                        return response
                time.sleep(2 ** (attempt + 1))

    with RetryHTTP(timeout=60, event_hooks={'response': [response_hook]}) as http:
        client = RecordingClient(http)
        client.model = model
        agents = agents_for(client)
        opinions = collect(case, agents)
        variants = compare_ablations(case, opinions)
        for result in variants.values():
            result['bayes_posterior'] = result['agentes']['bayes'].details.get('posterior') if 'bayes' in result['agentes'] else None
            result['status_agentes'] = {name: value.status for name, value in result['agentes'].items()}
            result.pop('agentes')
            result['esperado'] = gold.verdict
            result['acerto'] = result['veredito'] == gold.verdict
        record = {'id': case_id, 'categoria': case.category, 'caso': asdict(case),
                  'gabarito': asdict(gold), 'agentes': opinions, 'configuracoes': variants,
                  'modelo_configurado': model, 'modelos': sorted(client.models_used),
                  'chamadas': client.calls, 'respostas_http': requests,
                  'finalizado_em': now(), 'duracao_s': round(time.perf_counter() - start, 3)}
        return json.loads(encode(record))


def summarize(records):
    summaries = {}
    for variant in VARIANTS:
        rows = [row['configuracoes'][variant] for row in records]
        agents = [{name: value for name, value in row['agentes'].items()
                   if variant != f'sem_{name}'} for row in records]
        summaries[variant] = {
            'casos': len(rows), 'acertos': sum(row['acerto'] for row in rows),
            'abstencoes': sum(row['veredito'] == Verdict.INSUFFICIENT for row in rows),
            'divergencias': sum(bool(row['divergencia']) for row in rows),
            'mudancas': sum(row['veredito'] != record['configuracoes']['completo']['veredito']
                            for row, record in zip(rows, records)),
            'falhas_agentes': sum(value['status'] not in {'ok', 'não se aplica'} for group in agents for value in group.values()),
            'explicacoes_disponiveis': dict(Counter(name for group in agents for name, value in group.items()
                                                  if value['status'] == 'ok')),
        }
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 9))
    parser.add_argument('--repositorio', type=Path, default=DATA / 'sintetica_debate')
    parser.add_argument('--particao', choices=['todos', 'desenvolvimento', 'teste'], default='todos')
    args = parser.parse_args()
    repo = JsonRepository(args.repositorio)
    ids = repo.ids(True)
    if len(ids) != 100:
        raise ValueError('A rodada exige exatamente 100 casos.')
    design_file = args.repositorio / 'desenho.json'
    design = json.loads(design_file.read_text()) if design_file.exists() else {}
    if args.particao != 'todos':
        ids = [id for id in ids if design[id]['particao'] == args.particao]
    with httpx.Client() as http:
        client = ChatClient(http)
        if not client.configured:
            raise SystemExit('API não configurada.')
        model = client.model
    inputs = [name for name in INPUTS if name not in {'src/checagem/data/casos.json', 'src/checagem/data/gabaritos.json', 'src/checagem/data/amostra.json'}]
    inputs += [str((args.repositorio / name).resolve().relative_to(ROOT)) for name in ['casos.json','gabaritos.json','amostra.json']]
    if design:
        inputs += [str(design_file.resolve().relative_to(ROOT)), 'src/checagem/data/protocolo_v2.txt',
                   'src/checagem/data/rede_v2.json', 'src/checagem/data/admissibilidade_v2.clp']
    extra_names = [name for name in ['proveniencia.json', 'metadados.json'] if (args.repositorio / name).exists()]
    inputs += [str((args.repositorio / name).resolve().relative_to(ROOT)) for name in extra_names]
    hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in inputs}
    args.saida.mkdir(parents=True, exist_ok=True)
    metadata_path = args.saida / 'metadados.json'
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text())
        if metadata['input_sha256'] != hashes or metadata['modelo_configurado'] != model or metadata['ids'] != ids:
            raise SystemExit('Entradas ou modelo alterados; use um diretório novo.')
    else:
        metadata = {'iniciado_em': now(), 'ids': ids, 'semente_base': 42,
                    'coordenacao': 'independente-v3', 'paralelismo_agentes': 'ThreadPoolExecutor, quatro agentes por caso',
                    'particao': args.particao, 'desenho': design,
                    'modelo_configurado': model, 'workers': args.workers,
                    'code_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    'input_sha256': hashes,
                    'politica_retomada': 'Até três tentativas somente para transporte, HTTP 429 e 5xx; validação não é refeita.',
                    'api': 'Chat Completions', 'reasoning_effort': 'low' if model == 'gpt-5-mini' else None}
        metadata_path.write_text(encode(metadata) + '\n')
        (args.saida / 'entradas').mkdir()
        for name in ['casos.json', 'gabaritos.json', 'amostra.json'] + (['desenho.json'] if design else []) + extra_names:
            shutil.copyfile(args.repositorio / name, args.saida / 'entradas' / name)
        for name in ['rede.json', 'protocolo.txt', 'admissibilidade.clp', 'comparacao.clp', 'rede_independente.json'] + (['rede_v2.json','protocolo_v2.txt','admissibilidade_v2.clp'] if design else []):
            shutil.copyfile(DATA / name, args.saida / 'entradas' / name)
    ledger = args.saida / 'casos.jsonl'
    records = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()] if ledger.exists() else []
    if len({row['id'] for row in records}) != len(records):
        raise ValueError('Checkpoint contém IDs duplicados.')
    pending = [case_id for case_id in ids if case_id not in {row['id'] for row in records}]
    if not pending and (args.saida / 'avaliacao.json').exists():
        print(encode({'ja_concluido': True, 'casos': len(records), 'resumo': summarize(records)}), flush=True)
        return

    def save(row):
        records.append(row)
        with ledger.open('a') as file:
            file.write(json.dumps(row, ensure_ascii=False) + '\n')
            file.flush()
        summary = summarize(records)
        print(json.dumps({'concluidos': len(records), 'id': row['id'],
                          'veredito': row['configuracoes']['completo']['veredito'],
                          'acerto': row['configuracoes']['completo']['acerto'],
                          'status': {name: value['status'] for name, value in row['agentes'].items()},
                          'acertos_acumulados': summary['completo']['acertos']}, ensure_ascii=False), flush=True)
        return any(response.get('codigo_erro') in {'insufficient_quota', 'invalid_api_key', 'billing_hard_limit_reached'}
                   or response.get('status_http') in {401, 403} for response in row['respostas_http'])

    print(json.dumps({'iniciando': len(pending), 'modelo': model, 'workers': args.workers}), flush=True)
    # Primeiro caso verifica a integração antes de abrir o lote concorrente.
    if pending and not records:
        first = pending.pop(0)
        if save(assess_case(first, model, str(args.repositorio))):
            raise SystemExit('API rejeitou a credencial ou a cota; lote interrompido após o primeiro caso.')
    if pending:
        context = multiprocessing.get_context('spawn')
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=context) as executor:
            queued = iter(pending)
            futures = {executor.submit(assess_case, case_id, model, str(args.repositorio)): case_id
                       for case_id in [next(queued, None) for _ in range(args.workers)] if case_id}
            fatal = False
            while futures:
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done:
                    futures.pop(future)
                    fatal = save(future.result()) or fatal
                    next_id = None if fatal else next(queued, None)
                    if next_id:
                        futures[executor.submit(assess_case, next_id, model, str(args.repositorio))] = next_id
            if fatal:
                raise SystemExit('API indisponível por credencial/cota; checkpoints preservados.')
    by_id = {row['id']: row for row in records}
    records = [by_id[case_id] for case_id in ids if case_id in by_id]
    metadata['finalizado_em'] = now()
    metadata['entradas_inalteradas'] = all(sha256((ROOT / name).read_bytes()).hexdigest() == value for name, value in hashes.items())
    metadata['modelos_retornados'] = sorted({name for row in records for name in row['modelos']})
    metadata['casos_concluidos'] = len(records)
    metadata_path.write_text(encode(metadata) + '\n')
    result = {'metadados': metadata, 'resumo': summarize(records), 'casos': records}
    (args.saida / 'avaliacao.json').write_text(encode(result) + '\n')
    print(encode({'final': result['resumo'], 'entradas_inalteradas': metadata['entradas_inalteradas']}), flush=True)


if __name__ == '__main__':
    main()

"""Contratos da adaptação: proveniência, isolamento e reprodução antes da API."""
from collections import Counter
from hashlib import sha256
import json

import pytest
from pathlib import Path

from checagem.adapters.outbound.repositories.json_files import DATA, JsonRepository
from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.domain.sampling import sample

ROOT = Path(__file__).resolve().parents[1]
CORPUS = DATA / 'sintetica_debate'


def test_debate_corpus_provenance_partition_and_gold():
    repo = JsonRepository(CORPUS)
    provenance = json.loads((CORPUS/'proveniencia.json').read_text())
    design = json.loads((CORPUS/'desenho.json').read_text())
    metadata = json.loads((CORPUS/'metadados.json').read_text())
    originals = {r['id']: r for r in json.loads((ROOT/'base_debate_globo.json').read_text())}
    assert len(repo.cases) == len(set(c.publication for c in repo.cases.values())) == 100
    assert set(repo.cases) == set(repo.answers) == set(provenance) == set(design)
    assert len({p['original_id'] for p in provenance.values()}) == 100
    assert Counter(c.category for c in repo.cases.values()) == {'claro': 40, 'ambiguo': 20, 'dados_faltantes': 20, 'conflito': 20}
    assert Counter(v['particao'] for v in design.values()) == {'desenvolvimento': 30, 'teste': 70}
    assert metadata['source_sha256'] == sha256((ROOT/'base_debate_globo.json').read_bytes()).hexdigest()
    assert repo.ids() == sample({c.id: c.category for c in repo.cases.values()}, 42)
    assert len({r['grupo_origem'] for r in design.values()}) == 100
    for key in repo.ids(True):
        case, gold, source = repo.case(key), repo.gold(key), provenance[key]
        assert source['original_publication'] == originals[source['original_id']]['frase']
        assert not {'gabarito', 'original_label', 'original_id', 'family', 'particao', 'intervention'} & case.context.keys()
        assert all(name not in case.publication + ' '.join(d.text for d in case.documents)
                   for name in ['Lula', 'Bolsonaro', 'Brasil', 'Globo'])
        assert case.context['falante'] and case.context['interlocutor'] and case.context['parentesco']
        assert all(d.url is None for d in case.documents)  # Não atribui documentos fictícios a URLs reais.
        if gold.verdict in {'sustentada', 'contradita'}:
            assert gold.decisive
            assert set(gold.decisive) <= {d.id for d in case.documents if d.period == case.period and d.version == 'vigente'}
        elif gold.verdict == 'evidência insuficiente':
            assert gold.missing


def test_generation_reproduces_every_versioned_file():
    import subprocess
    before = {p.name: p.read_bytes() for p in CORPUS.glob('*.json')}
    subprocess.run([str(ROOT/'.venv/bin/python'), 'scripts/gerar_base_debate.py'], cwd=ROOT, check=True, capture_output=True)
    assert before == {p.name: p.read_bytes() for p in CORPUS.glob('*.json')}


def test_neural_payload_has_no_provenance_or_external_verdict():
    repo = JsonRepository(CORPUS)
    class Client:
        def complete(self, instructions, payload):
            assert not {'category', 'gabarito', 'proveniencia', 'original_label'} & payload.keys()
            assert not {'original_id', 'original_context', 'original_label'} & payload['context'].keys()
            assert all(not {'reliability', 'independence_group', 'signal'} & d.keys() for d in payload['documents'])
            return dict(claim=payload['publication'], verdict='insuficiente', rationale='Sem inferência no teste.', missing=[], citations=[], evidence=[])
    assert LanguageAgent(Client()).assess(repo.case(repo.ids()[0])).status == 'ok'


def test_previous_corpus_and_results_are_preserved():
    archive = ROOT/'arquivados/base_sintetica_anterior_2026-12-02'
    if not archive.exists():
        pytest.skip('Arquivo local da base anterior não versionado.')
    manifest = json.loads((archive/'manifesto.json').read_text())
    for name, digest in manifest['arquivos'].items():
        assert sha256((archive/name).read_bytes()).hexdigest() == digest
    for name in ['casos', 'gabaritos', 'amostra', 'desenho']:
        relative = Path('src/checagem/data/sintetica_v2')/(name+'.json')
        assert (ROOT/relative).read_bytes() == (archive/relative).read_bytes()
    assert sha256((ROOT/'resultados/agentes_independentes_100_2026-11-30/avaliacao.json').read_bytes()).hexdigest() == '7fa4684595b59de44f06dd0a8be19b37dc0662c3287bbfdf534aa7c87f1ecd15'


def test_active_catalog_keeps_historical_ids_separate():
    from checagem.adapters.outbound.repositories.json_files import SyntheticRepository
    repo = SyntheticRepository()
    assert all(key.startswith('B') for key in repo.ids(True))
    assert repo.case('S024') == JsonRepository(DATA/'sintetica_v2').case('S024')
    assert repo.case('C009') == JsonRepository(DATA).case('C009')
    assert repo.gold('S024') == JsonRepository(DATA/'sintetica_v2').gold('S024')
    reference = repo.provenance_for('B027')
    assert reference['original_id'] == 92
    assert not {'original_label', 'original_context'} & reference.keys()

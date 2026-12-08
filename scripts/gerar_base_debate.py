"""Gera 100 cenários sintéticos rastreáveis a 100 registros distintos do debate.

Não consulta API. Não modifica a base histórica nem a coleta real.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random

from checagem.adapters.outbound.repositories.json_files import DATA, JsonRepository
from checagem.domain.sampling import sample
from sintetica.casos_debate import build
from sintetica.dossies_aurora import EXTRAS, TEMAS

ROOT = Path(__file__).resolve().parents[1]
DEST = DATA / 'sintetica_debate'
SOURCE = ROOT / 'base_debate_globo.json'
ORIGIN_HINTS = [  # primeira pista encontrada no texto define a instituição de origem
    (('certidão', 'tribunal', 'processo', 'sentença', 'denúncia', 'petição', 'julgamento', 'inquérito', 'prisão'), 'Tribunal de Justiça de Aurora'),
    (('diário oficial', 'decreto', 'medida', 'lei ', 'lei.', 'regulamento', 'portaria', 'sancion'), 'Diário Oficial de Aurora'),
    (('ata', 'parlamento', 'assembleia', 'legislativ', 'votação', 'emenda', 'projeto'), 'Arquivo Legislativo de Aurora'),
    (('pesquisa', 'série', 'índice', 'taxa', '%', 'estatística', 'levantamento', 'boletim'), 'Instituto de Estatística de Aurora'),
    (('auditoria', 'contas', 'balanço', 'contrato', 'extrato', 'tesouro', 'orçament', 'inventário', 'cadastro'), 'Tribunal de Contas de Aurora'),
]


def origin_for(text):
    lower = text.casefold()
    return next((origin for hints, origin in ORIGIN_HINTS if any(h in lower for h in hints)), 'Arquivo Público de Aurora')


OUTLETS = ['Portal Cedro', 'Jornal do Poente', 'Agência Observa Aurora', 'Rádio Planalto Sul', 'Revista Mirante', 'Portal Horizonte']


def extra_documents(source, core, rng):
    """Monta os documentos adicionais da ficha. A origem de I é o veículo citado no texto."""
    anchor = next((d['origin'] for d in core if d['kind'] == 'primaria'), origin_for(core[0]['text']))
    for entry in EXTRAS[source]:
        role, text = entry[0], entry[-1]
        if role == 'I':
            outlet = next(name for name in OUTLETS if name in text)
            yield dict(text=text, kind='secundaria', origin=outlet, reliability=round(rng.uniform(.78, .86), 2),
                       independence_group=outlet, role=role)
        elif role == 'V':
            yield dict(text=text, origin=anchor, version='superada', independence_group=anchor, role=role)
        else:
            yield dict(text=text, origin=origin_for(text), period=str(entry[1]) if role == 'A' else '2030', role=role)


def generate():
    originals = {row['id']: row for row in json.loads(SOURCE.read_text())}
    rows = build()
    assert len(rows) == len({r['source'] for r in rows}) == 100
    assert Counter(r['category'] for r in rows) == {'claro': 40, 'ambiguo': 20, 'dados_faltantes': 20, 'conflito': 20}
    rng = random.Random(42)
    rng.shuffle(rows)
    cases, golds, design, provenance = [], {}, {}, {}
    for n, row in enumerate(rows, 1):
        case_id = f'B{n:03}'
        original = originals[row['source']]
        speaker = 'Helena Duarte' if original.get('falante') == 'Lula' else 'Caio Mendes'
        other = 'Caio Mendes' if speaker == 'Helena Duarte' else 'Helena Duarte'
        context = dict(protocol_version='2', universo='Cenário fictício da República de Aurora. Todos os documentos são autorais e sintéticos.',
                       falante=speaker, interlocutor=other, evento='Debate da Rede Horizonte, 20 de outubro de 2030',
                       tema=TEMAS[original.get('tema', '')], referente='Helena Duarte e Caio Mendes são os candidatos. Augusto Mendes é o pai de Caio e ex-presidente.',
                       parentesco='O pai de Caio Mendes é Augusto Mendes. Nas falas de Helena, “o pai dele” refere-se a Augusto.',
                       publicado_por='Agência fictícia Horizonte Cívico', publicado_em='2030-10-20', **row['context'])
        core = []
        for raw in row['documents']:
            document = dict(origin=origin_for(raw['text']), kind='primaria', period='2030', version='vigente', role='nucleo')
            document.update(raw)
            core.append(document)
        documents = []
        for document in core + list(extra_documents(row['source'], core, rng)):
            document = dict(dict(kind='primaria', period='2030', version='vigente'), **document)
            document.setdefault('reliability', round(rng.uniform(.9, .97), 2))
            if document['kind'] == 'secundaria':
                assert 'independence_group' in document
            else:
                document.setdefault('independence_group', document['origin'])
            documents.append(document)
        rng.shuffle(documents)
        roles = {}
        for i, document in enumerate(documents, 1):
            document['id'] = f'D{i}'
            document['signal'] = None
            roles[document['id']] = document.pop('role')
        assert len(documents) >= 3, row['source']
        for d in documents:
            if roles[d['id']] in {'I', 'X'}: assert d['period'] == '2030' and d['version'] == 'vigente'
            if roles[d['id']] == 'A': assert d['period'] != '2030'
        case = dict(id=case_id, category=row['category'], publication=row['publication'], period='2030', documents=documents, context=context)
        cases.append(case)
        decisive = [d['id'] for d in documents if roles[d['id']] == 'nucleo' and d['version'] == 'vigente' and d['period'] == '2030'] if row['verdict'] in {'sustentada', 'contradita'} else []
        golds[case_id] = dict(verdict=row['verdict'], rationale=row['rationale'], decisive=decisive, missing=row['missing'])
        design[case_id] = dict(familia=row['family'], grupo_origem=f'debate-{row["source"]:03}', particao=None)
        provenance[case_id] = dict(original_id=row['source'], original_publication=original['frase'],
                                  original_speaker=original.get('falante'), original_context=original.get('contexto'), original_theme=original.get('tema'),
                                  document_roles=roles,
                                  original_check=original.get('checagem'), original_label=original.get('veredito'),
                                  source_url=original.get('fonte_url'), original_references=original.get('fontes', []),
                                  adaptation='Pessoas, instituições, local, evento, datas e evidências foram recriados no universo de Aurora. A alegação conserva o problema indicado pela família. O gabarito é recalculado pelo dossiê adaptado, sem herdar o rótulo externo.',
                                  intervention=row['category'], family=row['family'])
    # Recorte estratificado, congelado antes da API. Origem distinta por caso.
    split_rng = random.Random(42)
    for category, count in [('claro', 12), ('ambiguo', 6), ('dados_faltantes', 6), ('conflito', 6)]:
        population = sorted(c['id'] for c in cases if c['category'] == category)
        dev = set(split_rng.sample(population, count))
        for key in population: design[key]['particao'] = 'desenvolvimento' if key in dev else 'teste'
    rng.shuffle(cases)
    manifest = sample({c['id']: c['category'] for c in cases})
    metadata = dict(nome='Base sintética adaptada do debate', seed=42, source_file='base_debate_globo.json',
                    source_sha256=sha256(SOURCE.read_bytes()).hexdigest(), source_records=len(originals),
                    adapted_cases=100, distinct_origins=100, selection='Seleção autoral de 100 registros para diversidade de operações, com intervenções documentadas. Não é amostra representativa do debate.',
                    gold_policy='Gabarito definido antes do sorteio e da primeira execução, exclusivamente pelo dossiê fictício.',
                    documents_policy='Documentos autorais sintéticos. As URLs de origem são proveniência, não evidência para as afirmações alteradas.',
                    partition_policy='30 desenvolvimento e 70 teste estratificados. Não há origem repetida. Famílias linguísticas podem ocorrer em ambos os recortes.',
                    sample=manifest)
    return dict(casos=cases, gabaritos=golds, desenho=design, proveniencia=provenance, metadados=metadata, amostra=manifest)


def main():
    data = generate()
    DEST.mkdir(exist_ok=True)
    for name, value in data.items(): (DEST/f'{name}.json').write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
    repo = JsonRepository(DEST)
    assert set(repo.cases) == set(repo.answers) == set(data['proveniencia']) == set(data['desenho'])
    for key in repo.ids(True):
        assert repo.gold(key).decisive or repo.gold(key).missing or repo.gold(key).verdict == 'fora do escopo factual'
    print(json.dumps({'casos': len(repo.cases), 'categorias': dict(Counter(c.category for c in repo.cases.values())),
                      'gabaritos': dict(Counter(g.verdict for g in repo.answers.values())), 'amostra': repo.ids()}, ensure_ascii=False))


if __name__ == '__main__': main()

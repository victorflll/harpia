import json
from dataclasses import replace
from collections import Counter
import pytest
from checagem.domain import Case, Document, Opinion, Verdict
from checagem.application import collect, compare_ablations, decide
from checagem.adapters.outbound.repositories.json_files import DATA, JsonRepository, SyntheticRepository
from checagem.adapters.outbound.agents.bayesian import BayesianAgent
from checagem.adapters.outbound.agents.rules import RulesAgent
from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.adapters.outbound.agents.neurosymbolic import NeuroSymbolicAgent


def qualitative(kind='primaria', reliability=.95, groups=('origem',)):
    docs=tuple(Document(f'D{i}',f'Fonte {i}',kind,'2024','vigente','A licença da unidade foi concedida em 2024.',
                        reliability=reliability,independence_group=group) for i,group in enumerate(groups,1))
    return Case('teste','claro','A unidade recebeu licença em 2024.','2024',docs,context={'protocol_version':'2'})


def opinions(case, coverage='completa'):
    return {'regras':RulesAgent().assess(case),
            'llm':Opinion(Verdict.SUPPORTED,'Conteúdo favorável.',{'evidence':[
                {'document':d.id,'quote':d.text,'stance':'apoia','coverage':coverage} for d in case.documents]})}


def test_weak_source_changes_decision_when_bayes_removed():
    case=qualitative('secundaria',.45)
    op=opinions(case);bayes=BayesianAgent();op['bayes']=bayes.assess(case)
    results=compare_ablations(case,op)
    assert results['completo']['veredito']==Verdict.INSUFFICIENT
    assert results['sem_bayes']['veredito']==Verdict.SUPPORTED
    assert op['bayes'].details['adequacy_probability']==pytest.approx(.25)


def test_semantic_agent_changes_decision_without_changing_other_opinions():
    case=qualitative();op=opinions(case);bayes=BayesianAgent()
    op['bayes']=bayes.assess(case)
    assert op['bayes'].details['adequacy_probability']>.8
    result=compare_ablations(case,op)
    assert result['completo']['veredito']==Verdict.SUPPORTED
    assert result['sem_llm']['veredito']==Verdict.INSUFFICIENT
    assert result['sem_llm']['agentes']['bayes'] is op['bayes']
    assert op['bayes'].details['upstream_agents']==[]
    assert not hasattr(bayes, 'assess_evidence')


def test_source_copies_are_not_independent_evidence():
    bayes=BayesianAgent()
    copies=qualitative('secundaria',.8,('mesmo','mesmo','mesmo'))
    independent=qualitative('secundaria',.8,('redacao-A','redacao-B'))
    assert bayes.assess(copies).details['adequacy_probability']<.8
    assert bayes.assess(independent).details['adequacy_probability']>.8


def test_partial_coverage_does_not_support_whole_claim():
    case=qualitative();op=opinions(case,'parcial');bayes=BayesianAgent()
    op['bayes']=bayes.assess(case)
    assert decide(case,op)['veredito']==Verdict.INSUFFICIENT
    assert compare_ablations(case,op)['sem_bayes']['veredito']==Verdict.INSUFFICIENT


def test_conflicting_numeric_proofs_cannot_be_overruled_by_a_posterior():
    case=qualitative(groups=('a','b'));op=opinions(case)
    op['neuro']=Opinion(Verdict.INSUFFICIENT,'Conflito',{'relations':[
        {'document':d.id,'quote':d.text,'verdict':v} for d,v in zip(case.documents,[Verdict.SUPPORTED,Verdict.CONTRADICTED])]})
    op['bayes']=Opinion(Verdict.SUPPORTED,'Probabilidade',{'posterior':{Verdict.SUPPORTED:.99}})
    assert decide(case,op)['veredito']==Verdict.INSUFFICIENT


def test_v2_corpus_and_family_split_are_disjoint():
    repo=JsonRepository(DATA/'sintetica_v2');design=json.loads((DATA/'sintetica_v2'/'desenho.json').read_text())
    assert len(repo.ids(True))==len(set(c.publication for c in repo.cases.values()))==100
    assert Counter(c.category for c in repo.cases.values())=={'claro':40,'ambiguo':20,'dados_faltantes':20,'conflito':20}
    assert Counter(v['particao'] for v in design.values())=={'desenvolvimento':30,'teste':70}
    dev={v['familia'] for v in design.values() if v['particao']=='desenvolvimento'}
    test={v['familia'] for v in design.values() if v['particao']=='teste'}
    assert len(dev)==6 and len(test)==14 and not dev&test
    assert set(design)==set(repo.ids(True))==set(repo.answers)
    for id in repo.ids(True):
        gold=repo.gold(id)
        if gold.verdict in {Verdict.SUPPORTED,Verdict.CONTRADICTED}:assert gold.decisive
        if gold.verdict==Verdict.INSUFFICIENT:assert gold.missing


def test_language_receives_content_but_not_reliability_or_answers():
    class Client:
        def complete(self,instructions,payload):
            assert 'category' not in payload and 'gabarito' not in payload
            assert all('reliability' not in d and 'independence_group' not in d and 'signal' not in d for d in payload['documents'])
            assert 'Protocolo educacional' in instructions and 'Porto Neblina' not in instructions
            assert 'tema' not in (payload.get('context') or {})
            doc=payload['documents'][0]
            return dict(claim=payload['publication'],verdict='sustentada',rationale='Documentado',missing=[],
                        citations=[{'document':doc['id']}],evidence=[dict(document=doc['id'],quote=doc['text'],stance='apoia',coverage='completa')])
    case=qualitative()
    case=replace(case,context={**(case.context or {}),'tema':'Tema com nome real'})
    assert LanguageAgent(Client()).assess(case).status=='ok'


def test_qualitative_extraction_is_not_a_failure():
    class Client:
        def complete(self,instructions,payload):return dict(kind='indeterminado',claim=None,facts=[])
    assert NeuroSymbolicAgent(Client()).assess(qualitative()).status=='não se aplica'


def test_self_citation_is_excluded_and_not_used_as_evidence():
    case=qualitative()
    class Client:
        def complete(self,instructions,payload):
            return dict(claim=case.publication,verdict='sustentada',rationale='Conteúdo',missing=[],
                        citations=[{'document':'D1'}],evidence=[
                            dict(document='alegacao',quote=case.publication,stance='apoia',coverage='completa'),
                            dict(document='D1',quote=case.documents[0].text,stance='apoia',coverage='completa')])
    op=LanguageAgent(Client()).assess(case)
    assert [row['document'] for row in op.details['evidence']]==['D1']
    assert len(op.details['discarded_self_evidence'])==1


def test_literal_percentage_without_space_is_grounded():
    from checagem.adapters.outbound.agents.neurosymbolic import Fact, grounded
    text='Centro Alfa executou 40% em 2024.'
    fact=Fact(document='alegacao',quote=text,entity='Centro Alfa',metric='executou',period='2024',unit='%',value=40)
    assert grounded(fact,text)


def test_neural_symbolic_secondary_proofs_can_be_qualified_without_documentary_agent():
    case=qualitative('secundaria',.8,('fonte-A','fonte-B'))
    op={'regras':RulesAgent().assess(case),'neuro':Opinion(Verdict.INSUFFICIENT,'Comparações',{
        'claim':case.publication,'relations':[{'document':d.id,'quote':d.text,'verdict':Verdict.SUPPORTED} for d in case.documents]})}
    bayes=BayesianAgent();op['bayes']=bayes.assess(case)
    assert decide(case,op)['veredito']==Verdict.SUPPORTED
    assert compare_ablations(case,op)['sem_neuro']['veredito']==Verdict.INSUFFICIENT


def test_all_agents_receive_only_the_same_case_and_execute_concurrently():
    from threading import Barrier
    barrier=Barrier(4, timeout=5)
    seen=[]
    case=qualitative()
    class Independent:
        def assess(self, received):
            seen.append(received)
            barrier.wait()
            return Opinion(Verdict.INSUFFICIENT, 'Análise independente', {'admissible': []})
    agents={name:Independent() for name in ['regras','bayes','llm','neuro']}
    result=collect(case,agents)
    assert len(seen)==4 and all(item is case for item in seen)
    assert set(result)==set(agents)
    for variant, row in compare_ablations(case,result).items():
        assert all(op is result[name] for name,op in row['agentes'].items())


def test_bayes_reads_quantities_without_neural_extraction_or_signal_annotations():
    case=Case('ind','claro','Em Porto Neblina, Centro Alfa registrou valor pago de 40 reais em 2024.','2024',
              (Document('D1','Registro','primaria','2024','vigente',
                        'Centro Alfa registrou valor pago de 35 reais em 2024.', signal='apoia', reliability=.95),),
              context={'protocol_version':'2'})
    opinion=BayesianAgent().assess(case)
    assert opinion.verdict==Verdict.CONTRADICTED
    assert opinion.details['sources'][0]['stance']=='contraria'
    assert opinion.details['upstream_agents']==[]


def test_bayes_compares_natural_quantities_by_unit_and_period():
    claim='Em 2030, o Cadastro Nacional de Aurora aponta 6200 obras paradas no país.'
    docs=(Document('D1','Arquivo','primaria','2030','vigente','Em 2030, o Cadastro Nacional de Aurora contabilizou 8100 obras paradas.'),
          Document('D2','Arquivo','primaria','2030','vigente','Em 2029, o Cadastro Nacional de Aurora contabilizou 6200 obras paradas.'),
          Document('D3','Câmbio','primaria','2030','vigente','Saldo do Cadastro Nacional de Aurora: 6200 bilhões de dólares.'))
    case=Case('nat','claro',claim,'2030',docs,context={'protocol_version':'2'})
    stances={row['document']:row['stance'] for row in BayesianAgent().assess(case).details['sources']}
    assert stances=={'D1':'contraria'}


def test_neural_fact_may_state_quantity_before_metric():
    from checagem.adapters.outbound.agents.neurosymbolic import Fact, grounded
    text='Em 2030, o Cadastro Nacional de Aurora contabilizou 8100 obras paradas.'
    fact=Fact(document='D1',quote=text,entity='Cadastro Nacional de Aurora',metric='paradas',period='2030',unit='obras',value=8100)
    assert grounded(fact,text)
    assert not grounded(fact.model_copy(update={'value':8000}),text)

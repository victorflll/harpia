"""Base sintética: 100 casos, 20 famílias e separação por família (30 desenvolvimento/70 teste)."""
from pathlib import Path
import json
import random
from collections import Counter
from checagem.adapters.outbound.repositories.json_files import DATA
from checagem.domain.sampling import sample

ROOT = DATA / 'sintetica_v2'
FAMILIES = {
 'registro_numerico': 'claro', 'parafrase_entrega': 'claro', 'negacao_institucional': 'claro',
 'cronologia_atos': 'claro', 'fracao_percentual': 'claro', 'correferencia': 'claro',
 'estado_da_obra': 'claro', 'troca_de_metrica': 'claro',
 'opiniao_pura': 'ambiguo', 'composto_parcial': 'ambiguo', 'quantificador_universal': 'ambiguo',
 'conceito_indefinido': 'ambiguo', 'periodo_ausente': 'dados_faltantes',
 'metrica_sem_valor': 'dados_faltantes', 'amostra_incompleta': 'dados_faltantes',
 'fonte_unica_incerta': 'dados_faltantes', 'primarios_inconciliaveis': 'conflito',
 'replicas_circulares': 'conflito', 'convergencia_independente': 'conflito', 'fonte_superada': 'conflito',
}
DEVELOPMENT = {'registro_numerico', 'negacao_institucional', 'fracao_percentual',
               'opiniao_pura', 'periodo_ausente', 'primarios_inconciliaveis'}
ENTITIES = ['Centro das Acácias', 'Núcleo do Farol', 'Parque das Pedras', 'Polo Santa Clara', 'Complexo Rio Azul']


def create(family, i):
    entity, year, amount = ENTITIES[i], str(2020+i), 40+7*i
    other, true = amount-3, i % 2 == 0
    docs, context = [], {'protocol_version': '2', 'municipio': 'Porto Neblina'}
    def doc(text, origin='Registro municipal', kind='primaria', period=year, version='vigente', reliability=None, group=None):
        id = f'D{len(docs)+1}'
        docs.append(dict(id=id, origin=origin, kind=kind, period=period, version=version, text=text,
                         signal=None, reliability=reliability if reliability is not None else (.95 if kind=='primaria' else .55),
                         independence_group=group or origin))
        return id
    gold = 'sustentada' if true else 'contradita'
    missing, decisive = None, []
    if family == 'registro_numerico':
        publication = f'Em Porto Neblina, {entity} registrou salas entregues de {amount} salas em {year}.'
        decisive = [doc(f'Termo de recebimento. {entity} registrou salas entregues de {amount if true else other} salas em {year}.')]
    elif family == 'parafrase_entrega':
        publication = f'O número de salas que ficaram prontas no {entity}, em {year}, chegou a {amount}.'
        decisive = [doc(f'O balanço de {year} certifica a disponibilização de {amount if true else other} ambientes de aula no {entity}.')]
    elif family == 'negacao_institucional':
        publication = f'O município não concedeu licença de funcionamento ao {entity} em {year}.'
        decisive = [doc(f'Despacho de {year}: o pedido de licença do {entity} foi '+('indeferido. Nenhuma autorização de funcionamento foi emitida.' if true else 'deferido, com licença emitida e entregue ao requerente.'))]
    elif family == 'cronologia_atos':
        publication = f'O {entity} começou a funcionar antes de receber a licença municipal em {year}.'
        text = (f'{entity}: abertura em 10 de março de {year}; licença emitida em 20 de abril de {year}.' if true else
                f'{entity}: licença emitida em 10 de março de {year}; abertura em 20 de abril de {year}.')
        decisive = [doc(text)]
    elif family == 'fracao_percentual':
        ratio = 40 if true else 60
        publication = f'Em {year}, o {entity} executou {ratio}% do orçamento aprovado.'
        decisive = [doc(f'Balancete de {year} do {entity}: orçamento aprovado de 200000 reais; pagamentos realizados de 80000 reais. Execução corresponde a pagamentos divididos pelo orçamento aprovado.')]
    elif family == 'correferencia':
        context.update(falante='Secretária municipal Ana Prado', referente_da_unidade=entity)
        publication = f'Segundo Ana Prado, ela foi reaberta ao público em {year}; a referência é à unidade mencionada no contexto.'
        decisive = [doc(f'Registro da unidade {entity}, {year}: '+('as portas voltaram a receber visitantes após a conclusão da manutenção.' if true else 'as portas permaneceram fechadas ao público durante todo o ano.'))]
    elif family == 'estado_da_obra':
        publication = f'A obra do {entity} foi concluída em {year}.'
        decisive = [doc(f'Fiscalização de {year}: '+(f'o {entity} recebeu termo definitivo de conclusão, sem serviços pendentes.' if true else f'o {entity} continua em construção, com etapa estrutural pendente e sem termo de conclusão.'))]
    elif family == 'troca_de_metrica':
        publication = f'Em Porto Neblina, {entity} registrou valor pago de {amount*1000} reais em {year}.'
        decisive = [doc(f'{entity} registrou valor autorizado de {amount*1000} reais em {year}. {entity} registrou valor pago de {(amount if true else other)*1000} reais em {year}.')]
    elif family == 'opiniao_pura':
        publication = f'Para mim, o {entity} foi a iniciativa mais bonita e inspiradora da gestão em {year}.'
        gold='fora do escopo factual'
    elif family == 'composto_parcial':
        publication = f'O {entity} reabriu em {year} e passou a funcionar todos os dias, durante vinte e quatro horas.'
        doc(f'Ata de {year}: o {entity} reabriu após manutenção. A ata não registra dias nem horários de funcionamento.')
        gold='evidência insuficiente'; missing='Calendário e horários de funcionamento.'
    elif family == 'quantificador_universal':
        publication = f'Todos os bairros atendidos pelo {entity} receberam coleta diária durante {year}.'
        decisive=[doc(f'Balanço anual do {entity}, {year}: '+('os seis bairros da área de cobertura receberam coleta todos os dias do ano.' if true else 'o bairro Cedro, pertencente à área atendida, recebeu coleta somente às segundas e sextas durante o ano.'))]
    elif family == 'conceito_indefinido':
        publication=f'O {entity} aumentou em {15+i}% a eficiência do atendimento no município em {year}.'
        doc(f'Relatório do {entity} de {year}: houve {amount*100} atendimentos. O documento não define eficiência, não apresenta série anterior nem custos ou tempo por atendimento.')
        gold='evidência insuficiente';missing='Definição operacional e base comparável da taxa de eficiência.'
        if i in {1,3}:
            publication=f'O atendimento do {entity} foi exemplar e digno de todos os elogios em {year}.'
            gold='fora do escopo factual';missing=None
    elif family == 'periodo_ausente':
        publication=f'Em Porto Neblina, {entity} registrou livros incorporados de {amount} livros em {year}.'
        previous=str(int(year)-1)
        doc(f'{entity} registrou livros incorporados de {amount} livros em {previous}.',period=previous)
        gold='evidência insuficiente';missing=f'Registro referente a {year}.'
    elif family == 'metrica_sem_valor':
        publication=f'O {entity} registrou valor pago de {amount*1000} reais em {year}.'
        doc(f'Informe de {year} do {entity}: os dados de pagamentos estão em consolidação; o valor efetivamente pago ainda não foi divulgado.')
        gold='evidência insuficiente';missing='Valor efetivamente pago no exercício.'
    elif family == 'amostra_incompleta':
        publication=f'O {entity} manteve atendimento noturno em todos os seis bairros do município em {year}.'
        doc(f'Inspeção amostral de {year}: o {entity} manteve atendimento noturno nos bairros Cedro e Aurora. Os quatro bairros restantes não foram visitados nem documentados.')
        gold='evidência insuficiente';missing='Registros dos outros quatro bairros.'
    elif family == 'fonte_unica_incerta':
        publication=f'O {entity} passou a oferecer atendimento gratuito aos sábados em {year}.'
        doc(f'O {entity} passou a oferecer atendimento gratuito aos sábados em {year}.',
            origin=f'Boletim de bairro {i+1}',kind='secundaria',reliability=.45,group=f'informe-local-{i}')
        gold='evidência insuficiente';missing='Confirmação primária ou convergência de origens confiáveis independentes.'
    elif family == 'primarios_inconciliaveis':
        publication=f'Em Porto Neblina, {entity} registrou viagens realizadas de {amount} viagens em {year}.'
        decisive=[doc(f'{entity} registrou viagens realizadas de {amount} viagens em {year}.',origin='Secretaria de operação'),
                  doc(f'{entity} registrou viagens realizadas de {other} viagens em {year}.',origin='Controladoria independente')]
        gold='evidência insuficiente';missing='Conciliação dos dois registros vigentes.'
    elif family == 'replicas_circulares':
        publication=f'O {entity} abriu atendimento gratuito aos domingos em {year}.'
        for j in range(3):
            doc(f'O {entity} abriu atendimento gratuito aos domingos em {year}.',origin=f'Portal comunitário {j+1}',
                kind='secundaria',reliability=.75,group=f'mesmo-comunicado-{i}')
        gold='evidência insuficiente';missing='Confirmação fora do mesmo comunicado reproduzido.'
    elif family == 'convergencia_independente':
        publication=f'A licença ambiental do {entity} foi concedida em {year}.'
        text = f'Em {year}, a licença ambiental do {entity} foi '+('concedida e publicada.' if true else 'negada; não houve concessão naquele ano.')
        decisive=[doc(text,origin='Jornal do Vale',kind='secundaria',reliability=.80,group='redacao-vale'),
                  doc(text.replace('Em '+year, 'No exercício de '+year),origin='Agência de notícias municipal',kind='secundaria',reliability=.80,group='redacao-agencia')]
    else:
        publication=f'Uma postagem cita o balanço preliminar: {entity} registrou valor pago de {amount*1000} reais em {year}.'
        doc(f'{entity} registrou valor pago de {amount*1000} reais em {year}.',origin='Balanço preliminar',version='superada')
        decisive=[doc(f'{entity} registrou valor pago de {other*1000} reais em {year}.',origin='Retificação oficial')]
        gold='contradita'
    rationale = (missing if gold=='evidência insuficiente' else 'Juízo de valor sem critério factual.' if gold=='fora do escopo factual'
                 else 'A documentação decisiva '+('confirma' if gold=='sustentada' else 'refuta')+' o núcleo factual no período e escopo da alegação.')
    return dict(category=FAMILIES[family],publication=publication,period=year,documents=docs,context=context),dict(
        verdict=gold,rationale=rationale,decisive=decisive,missing=missing)


def main():
    rows=[(family,*create(family,i)) for family in FAMILIES for i in range(5)]
    rng=random.Random(42);rng.shuffle(rows)
    cases=[];golds={};design={}
    for n,(family,case,gold) in enumerate(rows,1):
        id=f'S{n:03}';cases.append(dict(id=id,**case));golds[id]=gold
        design[id]={'familia':family,'particao':'desenvolvimento' if family in DEVELOPMENT else 'teste'}
    rng.shuffle(cases)
    manifest=sample({c['id']:c['category'] for c in cases})
    ROOT.mkdir(exist_ok=True)
    for name,value in [('casos',cases),('gabaritos',golds),('amostra',manifest),('desenho',design)]:
        (ROOT/f'{name}.json').write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    print('Base sintética:',len(cases),'casos;',dict(Counter(v['particao'] for v in design.values())))

if __name__=='__main__':main()

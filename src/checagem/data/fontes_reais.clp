; Admissibilidade das fontes da base real.
; Os sinais (origem, publicacao, termos, anos) são calculados em symbolic.py a partir
; do texto e das datas de cada documento. As regras decidem; o rastro mostra qual disparou.
(deftemplate documento
  (slot id) (slot tipo) (slot periodo) (slot alvo) (slot versao)
  (slot origem (default "checagem"))         ; checagem | busca
  (slot publicacao (default "desconhecida")) ; anterior | posterior | desconhecida (ao evento)
  (slot termos (type INTEGER) (default 0))   ; termos da fala presentes no texto
  (slot anos (default "desconhecido")))      ; compativel | incompativel | desconhecido
(deftemplate rastro (slot regra) (slot id))
(deftemplate excluido (slot id) (slot motivo))
(deftemplate admissivel (slot id))
(deftemplate aviso (slot id) (slot motivo))

; ---------- Exclusões ----------
(defrule excluir-versao-superada
  (documento (id ?id) (versao "superada"))
  =>
  (assert (excluido (id ?id) (motivo "Versão documental superada.")))
  (assert (rastro (regra excluir-versao-superada) (id ?id))))

(defrule excluir-periodo-incompativel
  (documento (id ?id) (periodo ?p&~"não informado") (alvo ?a&~"não informado"&~?p))
  =>
  (assert (excluido (id ?id) (motivo "Período anotado do documento difere do período da alegação.")))
  (assert (rastro (regra excluir-periodo-incompativel) (id ?id))))

(defrule excluir-publicacao-posterior
  ; Publicada no dia do evento ou depois: pode ser cobertura da própria fala checada.
  (documento (id ?id) (publicacao "posterior"))
  =>
  (assert (excluido (id ?id) (motivo "Publicada no dia do evento ou depois; pode avaliar a própria fala.")))
  (assert (rastro (regra excluir-publicacao-posterior) (id ?id))))

(defrule excluir-anos-citados-incompativeis
  ; A fala cita anos e nenhum ano citado no documento fica a até um ano deles.
  (documento (id ?id) (anos "incompativel"))
  =>
  (assert (excluido (id ?id) (motivo "Os anos citados no texto não correspondem aos anos da alegação.")))
  (assert (rastro (regra excluir-anos-citados-incompativeis) (id ?id))))

(defrule excluir-busca-sem-relacao
  ; Fontes da busca precisam tratar do assunto; as citadas pela checagem foram escolhidas por jornalistas.
  (documento (id ?id) (origem "busca") (termos ?n&:(< ?n 2)))
  =>
  (assert (excluido (id ?id) (motivo "Fonte da busca com menos de dois termos da alegação no texto.")))
  (assert (rastro (regra excluir-busca-sem-relacao) (id ?id))))

; ---------- Admissão (depois de todas as exclusões) ----------
(defrule admitir-fonte-disponivel
  (declare (salience -10))
  (documento (id ?id))
  (not (excluido (id ?id)))
  =>
  (assert (admissivel (id ?id)))
  (assert (rastro (regra admitir-fonte-disponivel) (id ?id))))

; ---------- Avisos (não excluem) ----------
(defrule registrar-vigencia-desconhecida
  (documento (id ?id) (versao "nao_verificada"))
  =>
  (assert (aviso (id ?id) (motivo "Estado da versão documental não informado.")))
  (assert (rastro (regra registrar-vigencia-desconhecida) (id ?id))))

(defrule registrar-periodo-desconhecido
  (documento (id ?id) (periodo "não informado"))
  =>
  (assert (aviso (id ?id) (motivo "Período único do documento não anotado.")))
  (assert (rastro (regra registrar-periodo-desconhecido) (id ?id))))

(defrule registrar-periodo-alegacao-desconhecido
  (documento (id ?id) (alvo "não informado"))
  =>
  (assert (aviso (id ?id) (motivo "Período da alegação não informado nos metadados.")))
  (assert (rastro (regra registrar-periodo-alegacao-desconhecido) (id ?id))))

(defrule registrar-origem-secundaria
  (documento (id ?id) (tipo "secundaria"))
  =>
  (assert (aviso (id ?id) (motivo "Fonte secundária. Considere a independência e a fundamentação do texto.")))
  (assert (rastro (regra registrar-origem-secundaria) (id ?id))))

(defrule registrar-publicacao-desconhecida
  (documento (id ?id) (publicacao "desconhecida"))
  =>
  (assert (aviso (id ?id) (motivo "Data de publicação não identificada; não foi possível checar se é posterior ao evento.")))
  (assert (rastro (regra registrar-publicacao-desconhecida) (id ?id))))

(defrule registrar-fonte-da-busca
  (documento (id ?id) (origem "busca"))
  =>
  (assert (aviso (id ?id) (motivo "Fonte encontrada pela busca web, não citada pela checagem.")))
  (assert (rastro (regra registrar-fonte-da-busca) (id ?id))))

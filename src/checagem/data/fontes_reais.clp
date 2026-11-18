(deftemplate documento
  (slot id) (slot tipo) (slot periodo) (slot alvo) (slot versao))
(deftemplate rastro (slot regra) (slot id))
(deftemplate contexto-compativel (slot id))
(deftemplate admissivel (slot id))
(deftemplate aviso (slot id) (slot motivo))

(defrule excluir-versao-superada
  (documento (id ?id) (versao "superada"))
  => (assert (rastro (regra excluir-versao-superada) (id ?id))))

(defrule excluir-periodo-incompativel
  (documento (id ?id) (periodo ?p&~"não informado") (alvo ?a&~"não informado"&~?p))
  => (assert (rastro (regra excluir-periodo-incompativel) (id ?id))))

(defrule reconhecer-contexto-compativel
  (documento (id ?id) (periodo ?p) (alvo ?a))
  (test (or (eq ?p ?a) (eq ?p "não informado") (eq ?a "não informado")))
  =>
  (assert (contexto-compativel (id ?id)))
  (assert (rastro (regra reconhecer-contexto-compativel) (id ?id))))

(defrule admitir-fonte-disponivel
  (documento (id ?id) (versao ?v&~"superada"))
  (contexto-compativel (id ?id))
  =>
  (assert (admissivel (id ?id)))
  (assert (rastro (regra admitir-fonte-disponivel) (id ?id))))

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

(deftemplate documento
  (slot id) (slot tipo) (slot periodo) (slot alvo) (slot versao))
(deftemplate rastro (slot regra) (slot id))
(deftemplate admissivel (slot id))

(defrule excluir-secundaria
  (documento (id ?id) (tipo "secundaria"))
  => (assert (rastro (regra excluir-secundaria) (id ?id))))
(defrule excluir-periodo
  (documento (id ?id) (periodo ?p) (alvo ?a&~?p))
  => (assert (rastro (regra excluir-periodo) (id ?id))))
(defrule excluir-versao
  (documento (id ?id) (versao ?v&~"vigente"))
  => (assert (rastro (regra excluir-versao) (id ?id))))
(defrule admitir-primaria-vigente
  (documento (id ?id) (tipo "primaria") (periodo ?p) (alvo ?p) (versao "vigente"))
  =>
  (assert (rastro (regra admitir-primaria-vigente) (id ?id)))
  (assert (admissivel (id ?id))))

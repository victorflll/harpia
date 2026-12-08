(deftemplate documento (slot id) (slot tipo) (slot periodo) (slot alvo) (slot versao))
(deftemplate rastro (slot regra) (slot id))
(deftemplate admissivel (slot id))
(defrule excluir-periodo
 (documento (id ?id) (periodo ?p) (alvo ?a&~?p))
 => (assert (rastro (regra excluir-periodo) (id ?id))))
(defrule excluir-versao
 (documento (id ?id) (versao ?v&~"vigente"))
 => (assert (rastro (regra excluir-versao) (id ?id))))
(defrule admitir-primaria
 (documento (id ?id) (tipo "primaria") (periodo ?p) (alvo ?p) (versao "vigente"))
 => (assert (admissivel (id ?id))) (assert (rastro (regra admitir-primaria) (id ?id))))
(defrule admitir-secundaria
 (documento (id ?id) (tipo "secundaria") (periodo ?p) (alvo ?p) (versao "vigente"))
 => (assert (admissivel (id ?id))) (assert (rastro (regra admitir-secundaria-com-ressalva) (id ?id))))

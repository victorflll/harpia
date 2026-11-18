(deftemplate fato
  (slot id) (slot entidade) (slot metrica) (slot periodo)
  (slot unidade) (slot valor (type INTEGER)))
(deftemplate comparavel (slot id) (slot alegado) (slot observado))
(deftemplate relacao (slot id) (slot veredito))
(deftemplate rastro (slot regra) (slot id))

(defrule comparar-mesmo-contexto
  (fato (id "alegacao") (entidade ?e) (metrica ?m) (periodo ?p) (unidade ?u) (valor ?a))
  (fato (id ?id&~"alegacao") (entidade ?e) (metrica ?m) (periodo ?p) (unidade ?u) (valor ?b))
  =>
  (assert (rastro (regra comparar-mesmo-contexto) (id ?id)))
  (assert (comparavel (id ?id) (alegado ?a) (observado ?b))))
(defrule inferir-apoio
  (comparavel (id ?id) (alegado ?v) (observado ?v))
  =>
  (assert (rastro (regra inferir-apoio) (id ?id)))
  (assert (relacao (id ?id) (veredito "sustentada"))))
(defrule inferir-contradicao
  (comparavel (id ?id) (alegado ?a) (observado ?b&~?a))
  =>
  (assert (rastro (regra inferir-contradicao) (id ?id)))
  (assert (relacao (id ?id) (veredito "contradita"))))

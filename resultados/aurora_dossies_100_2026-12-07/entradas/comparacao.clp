(deftemplate fato
  (slot id) (slot entidade) (slot metrica) (slot periodo)
  (slot unidade) (slot valor (type NUMBER)) (slot tolerancia (type NUMBER) (default 0)))
(deftemplate comparavel (slot id) (slot alegado) (slot observado) (slot tolerancia))
(deftemplate relacao (slot id) (slot veredito))
(deftemplate rastro (slot regra) (slot id))

(defrule comparar-mesmo-contexto
  (fato (id "alegacao") (entidade ?e) (metrica ?m) (periodo ?p) (unidade ?u) (valor ?a) (tolerancia ?t))
  (fato (id ?id&~"alegacao") (entidade ?e) (metrica ?m) (periodo ?p) (unidade ?u) (valor ?b))
  =>
  (assert (rastro (regra comparar-mesmo-contexto) (id ?id)))
  (assert (comparavel (id ?id) (alegado ?a) (observado ?b) (tolerancia ?t))))
(defrule inferir-apoio
  ; A tolerância cobre o arredondamento da própria fala ("6 mil" = 5.500 a 6.499).
  (comparavel (id ?id) (alegado ?a) (observado ?b) (tolerancia ?t))
  (test (<= (abs (- ?a ?b)) ?t))
  =>
  (assert (rastro (regra inferir-apoio) (id ?id)))
  (assert (relacao (id ?id) (veredito "sustentada"))))
(defrule inferir-contradicao
  (comparavel (id ?id) (alegado ?a) (observado ?b) (tolerancia ?t))
  (test (> (abs (- ?a ?b)) ?t))
  =>
  (assert (rastro (regra inferir-contradicao) (id ?id)))
  (assert (relacao (id ?id) (veredito "contradita"))))

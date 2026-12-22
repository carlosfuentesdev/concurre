select lote_id from {{ ref('fct_adjudicacion') }}
where (desenlace = 'desierto' and not poca_competencia)
   or (aviso_recuento_dudoso and poca_competencia is not null)
   or (desenlace = 'adjudicado' and ofertas > 1 and poca_competencia)
   or (desenlace in ('desistido', 'otro') and poca_competencia is not null)
   or (aviso_sin_ofertas and poca_competencia is not null)

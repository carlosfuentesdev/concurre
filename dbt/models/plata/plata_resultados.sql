select
    v.expediente_id, v.n_version, r.orden, coalesce(r.lote, 'unico') as lote,
    r.resultado, r.fecha_adjudicacion, r.ofertas, r.ofertas_pyme,
    r.adjudicatario_clase, r.adjudicatario_nif, r.adjudicatario_nombre, r.adjudicatario_pyme,
    r.importe, r.oferta_minima, r.oferta_maxima, r.fecha_contrato
from {{ source('bronce', 'resultados') }} as r
inner join {{ ref('plata_versiones') }} as v using (fuente, id, actualizado, huella)

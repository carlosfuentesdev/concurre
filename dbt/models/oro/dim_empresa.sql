-- Solo personas jurídicas: el lector descarta la identidad de las demás antes de guardar.
select
    r.adjudicatario_nif as nif,
    any_value(r.adjudicatario_nombre order by v.actualizado desc) as nombre,
    count(distinct r.expediente_id)::bigint as expedientes,
    min(r.fecha_adjudicacion) as primera_adjudicacion,
    max(r.fecha_adjudicacion) as ultima_adjudicacion
from {{ ref('plata_resultados') }} as r
inner join {{ ref('plata_versiones') }} as v using (expediente_id, n_version)
where r.adjudicatario_nif is not null
group by r.adjudicatario_nif

select
    fuente,
    count(*)::bigint as versiones,
    count(distinct id)::bigint as expedientes,
    min(actualizado) as primer_dato,
    max(actualizado) as ultimo_dato,
    (select count(*) from {{ source('bronce', 'cuarentena') }} as q where q.fuente = v.fuente)::bigint as cuarentena
from {{ source('bronce', 'versiones') }} as v
group by fuente

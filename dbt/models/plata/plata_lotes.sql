select v.expediente_id, v.n_version, l.lote, l.nombre, l.presupuesto, l.cpv, l.nuts
from {{ source('bronce', 'lotes') }} as l
inner join {{ ref('plata_versiones') }} as v using (fuente, id, actualizado, huella)
qualify row_number() over (partition by v.expediente_id, v.n_version, l.lote order by l.nombre) = 1

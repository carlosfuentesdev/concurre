-- Expedientes cuya última noticia es un borrado. Si después vuelve a publicarse, deja de estar retirado.
with borrado as (
    select fuente || '-' || id as expediente_id, max(borrado) as retirado
    from {{ source('bronce', 'borrados') }}
    group by all
),
ultima as (
    select expediente_id, max(actualizado) as actualizado
    from {{ ref('plata_versiones') }}
    group by all
)
select b.expediente_id, b.retirado
from borrado as b
left join ultima as u using (expediente_id)
where u.actualizado is null or b.retirado >= u.actualizado

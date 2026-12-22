-- Un órgano puede cambiar de nombre: una fila por nombre, con el periodo en que se vio.
with nombres as (
    select
        organo_id, organo_nombre as nombre,
        any_value(organo_jerarquia order by actualizado desc) as jerarquia,
        any_value(organo_tipo order by actualizado desc) as tipo,
        any_value(organo_dir3 order by actualizado desc) as dir3,
        min(actualizado) as visto_desde, max(actualizado) as visto_hasta,
        count(distinct expediente_id)::bigint as expedientes
    from {{ ref('plata_versiones') }}
    group by organo_id, organo_nombre
)
select
    *,
    row_number() over (partition by organo_id order by visto_hasta desc, nombre) = 1 as vigente
from nombres

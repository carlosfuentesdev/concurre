-- Una fila por versión con contenido distinto. La plataforma repite entradas idénticas con otra fecha:
-- esas no son un cambio y se funden con la anterior.
with unicas as (
    select * exclude (fichero, mes)
    from {{ source('bronce', 'versiones') }}
    qualify row_number() over (partition by fuente, id, actualizado order by huella) = 1
),
con_anterior as (
    select *, lag(huella) over (partition by fuente, id order by actualizado) as huella_anterior
    from unicas
)
select
    fuente || '-' || id as expediente_id,
    * exclude (huella_anterior),
    row_number() over w as n_version,
    lead(actualizado) over w as valido_hasta,
    case
        when fuente = 'perfiles' then coalesce('p:' || organo_plataforma, 'n:' || organo_nif)
    end as organo_codigo,
    coalesce(
        case when fuente = 'perfiles' then coalesce('p:' || organo_plataforma, 'n:' || organo_nif) end,
        't:' || md5({{ normal("organo_nombre || ' ' || coalesce(organo_jerarquia, '')") }})
    ) as organo_id,
    min(publicado) over (partition by fuente, id) as primera_publicacion
from con_anterior
where huella_anterior is null or huella_anterior <> huella
window w as (partition by fuente, id order by actualizado)

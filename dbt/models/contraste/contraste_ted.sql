-- Mismo lote en la Plataforma y en el diario europeo, unidos por el identificador de procedimiento.
with aviso as (
    -- Un lote puede volver a anunciarse: vale el último recuento.
    select uuid_ted, lote, ofertas, fecha, publicacion
    from {{ source('bronce', 'ted') }}
    qualify row_number() over (partition by uuid_ted, lote order by fecha desc, publicacion desc) = 1
),
expediente as (
    select distinct on (uuid) lower(uuid_ted) as uuid, expediente_id
    from {{ ref('plata_versiones') }}
    where uuid_ted is not null
    order by uuid, actualizado desc
)
select
    t.uuid_ted, t.lote, t.publicacion, t.fecha, a.lote_id, a.fuente,
    t.ofertas as ofertas_ted, a.ofertas as ofertas_plataforma,
    t.ofertas = a.ofertas as coincide
from aviso as t
inner join expediente as e on e.uuid = t.uuid_ted
inner join {{ ref('fct_adjudicacion') }} as a
    on a.expediente_id = e.expediente_id and ltrim(a.lote, '0') = t.lote
where a.ofertas is not null

-- Cada lote abierto a todos, descrito con lo que se sabía cuando se publicó.
with elegida as (
    select
        *,
        case when estado = 'PUB' then 'en_plazo' when estado in ('PRE', 'EV') then 'en_evaluacion' else 'ya_resuelto' end
            as origen_variables
    from {{ ref('plata_versiones') }}
    qualify row_number() over (
        partition by expediente_id
        order by case estado when 'PUB' then 0 when 'EV' then 1 when 'PRE' then 2 else 3 end, n_version
    ) = 1
),
unidades as (
    select l.expediente_id, l.lote from {{ ref('plata_lotes') }} as l
    inner join elegida as e using (expediente_id, n_version)
    union
    select expediente_id, lote from {{ ref('fct_adjudicacion') }}
    union
    select e.expediente_id, 'unico' from elegida as e
    where e.n_lotes = 0 and not exists (
        select 1 from {{ ref('fct_adjudicacion') }} as a where a.expediente_id = e.expediente_id
    )
),
u as (
    select
        x.expediente_id || '|' || x.lote as lote_id,
        x.expediente_id, x.lote, e.fuente, e.origen_variables, e.organo_id,
        coalesce(e.primera_publicacion, e.actualizado::date) as publicado,
        date_trunc('month', coalesce(e.primera_publicacion, e.actualizado::date))::date as mes_publicacion,
        coalesce(l.cpv, e.cpv) as cpv,
        left(coalesce(l.cpv, e.cpv), 2) as cpv2,
        left(coalesce(l.cpv, e.cpv), 4) as cpv4,
        coalesce(l.nuts, e.nuts) as nuts,
        coalesce(l.presupuesto, case when e.n_lotes = 0 then e.presupuesto end) as presupuesto,
        e.presupuesto as presupuesto_expediente,
        e.valor_estimado, e.n_lotes, e.tipo, e.procedimiento, e.urgencia, e.sistema, e.presentacion,
        e.sobre_umbral_ue, e.fondos_ue, e.prorroga, e.exige_clasificacion, e.n_criterios, e.peso_precio,
        case e.duracion_unidad when 'ANN' then e.duracion * 12 when 'MON' then e.duracion
            when 'DAY' then e.duracion / 30.4 end as duracion_meses,
        date_diff('day', coalesce(e.primera_publicacion, e.actualizado::date), e.fin_presentacion::date)
            as dias_plazo
    from unidades as x
    inner join elegida as e using (expediente_id)
    left join {{ ref('plata_lotes') }} as l
        on l.expediente_id = x.expediente_id and l.n_version = e.n_version and l.lote = x.lote
    where e.procedimiento in ('1', '2', '4', '5', '8', '9', '10', '13', '14', '100', '999')
        and coalesce(e.sistema, '0') not in ('3', '4')
),
h_todo as (
    select mes_conocido, sum(sum(peso)) over w as n, sum(sum(peso * poca)) over w as poca
    from {{ ref('lotes_conocidos') }}
    group by mes_conocido
    window w as (order by mes_conocido rows unbounded preceding)
),
h_organo as ({{ historial(['organo_id']) }}),
h_cpv2 as ({{ historial(['cpv2']) }}),
h_cpv4 as ({{ historial(['cpv4']) }}),
h_organo_cpv2 as ({{ historial(['organo_id', 'cpv2']) }}),
ganadores as (
    -- ¿Se reparte o repite siempre la misma empresa? Solo con lo adjudicado antes de ese mes.
    select k.organo_id, k.cpv2, k.mes_publicacion, c.adjudicatario_nif, sum(c.peso) as n
    from (select distinct organo_id, cpv2, mes_publicacion from u) as k
    inner join {{ ref('lotes_conocidos') }} as c
        on c.organo_id = k.organo_id and c.cpv2 = k.cpv2 and c.mes_conocido < k.mes_publicacion
        and c.mes_conocido >= k.mes_publicacion - interval 24 month
    where c.adjudicatario_nif is not null
    group by all
),
concentracion as (
    select organo_id, cpv2, mes_publicacion, max(n) / sum(n) as cuota_principal, count(*) as empresas
    from ganadores group by all
)
select
    u.*,
    h_todo.n as n_todo, h_todo.poca as poca_todo,
    h_organo.n as n_organo, h_organo.poca as poca_organo, h_organo.ofertas as ofertas_organo,
    h_cpv2.n as n_cpv2, h_cpv2.poca as poca_cpv2, h_cpv2.ofertas as ofertas_cpv2,
    h_cpv4.n as n_cpv4, h_cpv4.poca as poca_cpv4, h_cpv4.ofertas as ofertas_cpv4,
    h_organo_cpv2.n as n_organo_cpv2, h_organo_cpv2.poca as poca_organo_cpv2,
    h_organo_cpv2.ofertas as ofertas_organo_cpv2,
    c.cuota_principal, c.empresas,
    k.poca, k.ofertas_acotadas, k.conocido, k.peso
from u
{{ cruce_historial('h_organo', ['organo_id']) }}
{{ cruce_historial('h_cpv2', ['cpv2']) }}
{{ cruce_historial('h_cpv4', ['cpv4']) }}
{{ cruce_historial('h_organo_cpv2', ['organo_id', 'cpv2']) }}
asof left join h_todo on h_todo.mes_conocido < u.mes_publicacion
left join concentracion as c
    on c.organo_id = u.organo_id and c.cpv2 = u.cpv2 and c.mes_publicacion = u.mes_publicacion
left join {{ ref('lotes_conocidos') }} as k on k.lote_id = u.lote_id

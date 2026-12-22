-- Ningún órgano que ponga siempre tantas ofertas como ganadores se cuela sin marcar.
select organo_id, fuente, year(coalesce(adjudicado, informado::date)) as anio, count(*) as lotes
from {{ ref('fct_adjudicacion') }}
where desenlace = 'adjudicado' and ofertas >= 1 and not aviso_recuento_dudoso
group by all
having count(*) >= 50 and count(*) filter (ofertas > adjudicatarios) <= 0.02 * count(*)

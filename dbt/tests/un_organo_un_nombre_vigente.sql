select organo_id from {{ ref('dim_organo') }}
group by organo_id having count(*) filter (vigente) <> 1

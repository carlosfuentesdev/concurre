select nif from {{ ref('dim_empresa') }}
where not regexp_full_match(nif, '[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]')

-- Data-quality scorecard per check, source system and month: records checked, findings,
-- how many the platform handled itself (linked, repaired, corrected, removed, mapped) and
-- how many need a data steward; rates per 1,000 records. Categories after Kahn et al. (2016).
with f as (
    select check_id, source_system, status,
           coalesce(cast(date_trunc('month', {{ local_date('event_utc') }}) as date),
                    case when regexp_matches(source_key, '^\d{4}-\d{2}/') then cast(left(source_key, 7) || '-01' as date) end)
               as month
    from {{ ref('dq_finding') }}
),
fm as (
    select check_id, source_system, month, count(*) as findings,
           count(*) filter (where status in ('auto-linked', 'repaired', 'resolved', 'corrected', 'removed', 'mapped')) as handled,
           count(*) filter (where status in ('open', 'review')) as needs_action
    from f group by all
),
p as (select * from {{ ref('dq_population') }})
select c.check_id, c.kahn_category, c.kahn_subcategory, c.entity, c.rule,
       coalesce(p.source_system, fm.source_system) as source_system,
       coalesce(p.month, fm.month) as month,
       coalesce(p.records, 0) as records,
       coalesce(fm.findings, 0) as findings,
       coalesce(fm.handled, 0) as handled,
       coalesce(fm.needs_action, 0) as needs_action,
       round(1000.0 * coalesce(fm.findings, 0) / nullif(p.records, 0), 3) as findings_per_1000,
       round(1.0 - coalesce(fm.findings, 0) / nullif(p.records, 0), 6) as pass_rate
from p
full join fm on fm.check_id = p.check_id and fm.source_system = p.source_system and fm.month = p.month
join {{ ref('dq_check') }} c on c.check_id = coalesce(p.check_id, fm.check_id)

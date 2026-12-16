{#- Time conventions. Every timestamp in staging and later is UTC (columns *_utc). Source
    systems write local time without offset (most), UTC (laboratory) or local time with
    its offset (radiology); see L2. Local times in the repeated hour at the end of summer
    time are read as standard time, as the source systems' own conversion does. -#}

{#- HL7 DTM (YYYYMMDD[HHMM[SS]][+/-ZZZZ]) to UTC. A value without offset is hospital local time. -#}
{% macro hl7_ts(value) -%}
case
    when {{ value }} is null then null
    when length({{ value }}) > 14 then timezone('UTC', strptime({{ value }}, '%Y%m%d%H%M%S%z'))
    when length({{ value }}) = 14 then timezone('UTC', timezone('{{ var("timezone") }}', strptime({{ value }}, '%Y%m%d%H%M%S')))
    when length({{ value }}) = 8 then timezone('UTC', timezone('{{ var("timezone") }}', strptime({{ value }}, '%Y%m%d')))
end
{%- endmacro %}

{#- True when an HL7 DTM holds a date only (the time of day was not recorded). -#}
{% macro hl7_date_only(value) -%}
(length({{ value }}) = 8)
{%- endmacro %}

{#- Local wall-clock timestamp (TIMESTAMP or text) to UTC. -#}
{% macro local_to_utc(value) -%}
timezone('UTC', timezone('{{ var("timezone") }}', cast({{ value }} as timestamp)))
{%- endmacro %}

{#- UTC timestamp to local wall-clock time and local date. -#}
{% macro utc_to_local(value) -%}
timezone('{{ var("timezone") }}', timezone('UTC', {{ value }}))
{%- endmacro %}

{% macro local_date(value) -%}
cast({{ utc_to_local(value) }} as date)
{%- endmacro %}

{#- The extract instant (UTC), the end of everything the platform can know. -#}
{% macro extract_utc() -%}
timestamp '{{ var("extract_utc") }}'
{%- endmacro %}

{#- Pseudonym of an identifier in a domain (HMAC-SHA-256, registered by the plugin). -#}
{% macro pseudo(domain, value) -%}
pseudonym('{{ domain }}', {{ value }})
{%- endmacro %}

{#- FHIR dateTime (ISO 8601 with offset, or a date only) to UTC. A date only is read as
    local midnight; use fhir_date_only() to tell the two apart. -#}
{% macro fhir_ts(value) -%}
case
    when {{ value }} is null then null
    when length({{ value }}) = 10 then {{ local_to_utc('cast(' ~ value ~ ' as date)') }}
    else timezone('UTC', cast({{ value }} as timestamptz))
end
{%- endmacro %}

{% macro fhir_date_only(value) -%}
(length({{ value }}) = 10)
{%- endmacro %}

{#- A CSV text value (empty = NULL) to a type. -#}
{% macro csv(value, type='varchar') -%}
cast(nullif({{ value }}, '') as {{ type }})
{%- endmacro %}

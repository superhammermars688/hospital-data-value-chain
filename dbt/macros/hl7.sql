{#- Parsing HL7 v2 ER7 text in SQL.

    A message is segments separated by carriage returns; a segment is fields separated
    by "|"; a field may repeat ("~") and has components ("^"). In MSH the field
    separator itself is MSH-1, so MSH-n is element n of the split segment; in every other
    segment field n is element n + 1. The encoding characters are the defaults
    (^~\&), which every message in this hospital declares in MSH-2. -#}

{#- Fields of the first segment with this name, as a list. -#}
{% macro hl7_seg(payload, name) -%}
string_split(list_filter(string_split({{ payload }}, chr(13)), lambda s: starts_with(s, '{{ name }}|'))[1], '|')
{%- endmacro %}

{#- Field n of a split segment (NULL when empty). -#}
{% macro hl7_f(fields, n, msh=false) -%}
nullif({{ fields }}[{{ n if msh else n + 1 }}], '')
{%- endmacro %}

{#- Component k of a field value (NULL when empty). -#}
{% macro hl7_c(value, k) -%}
nullif(split_part({{ value }}, '^', {{ k }}), '')
{%- endmacro %}

{#- Identifier of the given type (CX-5) among the repetitions of a CX field, e.g. PID-3. -#}
{% macro hl7_id(value, id_type) -%}
nullif(split_part(list_filter(string_split(coalesce({{ value }}, ''), '~'), lambda r: split_part(r, '^', 5) = '{{ id_type }}')[1], '^', 1), '')
{%- endmacro %}

{#- Undo the HL7 escape sequences of a text value (\F\ \S\ \T\ \R\, then \E\). -#}
{% macro hl7_text(value) -%}
replace(replace(replace(replace(replace({{ value }}, '\F\', '|'), '\S\', '^'), '\T\', '&'), '\R\', '~'), '\E\', '\')
{%- endmacro %}

{#- One row per segment of the messages of a channel, numbered from 1, with the
    running count of a group-opening segment (e.g. ORC or OBR) as the group number. -#}
{% macro hl7_segments(channel, group_start, message_type=none) -%}
    select message_id, sending_system, loaded_utc, seg_no, segment, left(segment, 3) as seg_name,
           string_split(segment, '|') as f,
           cast(sum(case when starts_with(segment, '{{ group_start }}|') then 1 else 0 end)
               over (partition by message_id order by seg_no) as integer) as grp
    from (
        select m.message_id, m.sending_system, m.loaded_utc, u.segment, u.seg_no
        from {{ source('raw', 'hl7_message') }} m,
             unnest(string_split(m.payload, chr(13))) with ordinality as u(segment, seg_no)
        where m.channel = '{{ channel }}'
        {% if message_type %} and m.message_type = '{{ message_type }}' {% endif %}
    )
    where segment <> ''
{%- endmacro %}

{#- Key of a laboratory result for data stewards: specimen / LOINC / result time (UTC). -#}
{% macro lab_result_key(specimen, loinc, resulted) -%}
({{ specimen }} || '/' || {{ loinc }} || '/' || strftime({{ resulted }}, '%Y-%m-%dT%H:%M:%SZ'))
{%- endmacro %}

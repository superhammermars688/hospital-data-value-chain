select g.doc_no, g.posting_date, g.period, g.account, a.label as account_label, a.account_type,
       g.cost_centre, g.amount, g.doc_type, g.posting_text
from {{ ref('stg_file__gl_entry') }} g
left join {{ ref('stg_db__account') }} a using (account)

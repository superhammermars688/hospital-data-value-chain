select invoice_id, supplier, cast(invoice_date as date) as invoice_date, service_period, amount
from {{ source('raw', 'db_erp_ap_invoices') }}

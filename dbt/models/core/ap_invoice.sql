select invoice_id, supplier, invoice_date, service_period, amount from {{ ref('stg_db__ap_invoice') }}

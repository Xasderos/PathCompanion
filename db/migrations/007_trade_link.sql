-- Los raros se buscan con un enlace a trade: ya no se estiman con precios guardados.
DROP TABLE price_seen;
DELETE FROM setting WHERE key IN ('adapt', 'min_results', 'remember', 'remember_days');

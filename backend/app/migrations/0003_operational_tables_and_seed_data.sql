CREATE TABLE IF NOT EXISTS staging.seed_suppliers (
    supplier_id INTEGER NOT NULL,
    supplier_name TEXT,
    supplier_city TEXT,
    supplier_state TEXT,
    supplier_country TEXT,
    lead_time_days INTEGER,
    supplier_status TEXT,

    CONSTRAINT seed_suppliers_pkey
        PRIMARY KEY (supplier_id)
);

CREATE TABLE IF NOT EXISTS staging.seed_warehouses (
    warehouse_id INTEGER NOT NULL,
    warehouse_name TEXT,
    warehouse_city TEXT,
    warehouse_state TEXT,
    warehouse_country TEXT,
    warehouse_capacity INTEGER,
    warehouse_status TEXT,

    CONSTRAINT seed_warehouses_pkey
        PRIMARY KEY (warehouse_id)
);

CREATE TABLE IF NOT EXISTS staging.seed_inventory (
    inventory_id BIGINT NOT NULL,
    warehouse_id INTEGER,
    product_id INTEGER,
    stock_quantity INTEGER,
    reorder_point INTEGER,
    reorder_quantity INTEGER,
    last_updated TIMESTAMP,

    CONSTRAINT seed_inventory_pkey
        PRIMARY KEY (inventory_id)
);

CREATE TABLE IF NOT EXISTS staging.seed_shipments (
    shipment_id BIGINT NOT NULL,
    order_id INTEGER,
    warehouse_id INTEGER,
    carrier TEXT,
    tracking_number TEXT,
    shipping_mode TEXT,
    dispatch_date TIMESTAMP,
    expected_delivery_date TIMESTAMP,
    actual_delivery_date TIMESTAMP,

    CONSTRAINT seed_shipments_pkey
        PRIMARY KEY (shipment_id)
);

CREATE TABLE IF NOT EXISTS staging.seed_deliveries (
    delivery_id BIGINT NOT NULL,
    shipment_id BIGINT,
    order_id INTEGER,
    delivery_status TEXT,
    scheduled_delivery_date TIMESTAMP,
    actual_delivery_date TIMESTAMP,
    days_late INTEGER,
    on_time BOOLEAN,

    CONSTRAINT seed_deliveries_pkey
        PRIMARY KEY (delivery_id)
);

CREATE TABLE IF NOT EXISTS staging.seed_supplier_products (
    supplier_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    supplier_unit_cost NUMERIC,
    lead_time_days INTEGER,

    CONSTRAINT seed_supplier_products_pkey
        PRIMARY KEY (supplier_id, product_id),

    CONSTRAINT seed_supplier_products_supplier_fk
        FOREIGN KEY (supplier_id)
        REFERENCES staging.seed_suppliers(supplier_id),

    CONSTRAINT seed_supplier_products_product_fk
        FOREIGN KEY (product_id)
        REFERENCES staging.products(product_id),

    CONSTRAINT supplier_unit_cost_check
        CHECK (supplier_unit_cost >= 0),

    CONSTRAINT supplier_lead_time_check
        CHECK (lead_time_days >= 0)
);

INSERT INTO staging.seed_suppliers (
    supplier_id,
    supplier_name,
    supplier_city,
    supplier_state,
    supplier_country,
    lead_time_days,
    supplier_status
)
VALUES
(1, 'Supplier A', 'Mumbai', 'Maharashtra', 'India', 4, 'Active'),
(2, 'Supplier B', 'Delhi', 'Delhi', 'India', 3, 'Active'),
(3, 'Supplier C', 'Bengaluru', 'Karnataka', 'India', 5, 'Active'),
(4, 'Supplier D', 'Chennai', 'Tamil Nadu', 'India', 6, 'Active'),
(5, 'Supplier E', 'Hyderabad', 'Telangana', 'India', 4, 'Active'),
(6, 'Supplier F', 'Pune', 'Maharashtra', 'India', 7, 'Active'),
(7, 'Supplier G', 'Kolkata', 'West Bengal', 'India', 5, 'Active'),
(8, 'Supplier H', 'Ahmedabad', 'Gujarat', 'India', 6, 'Active'),
(9, 'Supplier I', 'Jaipur', 'Rajasthan', 'India', 4, 'Active'),
(10, 'Supplier J', 'Lucknow', 'Uttar Pradesh', 'India', 5, 'Active')
ON CONFLICT (supplier_id)
DO UPDATE SET
    supplier_name = EXCLUDED.supplier_name,
    supplier_city = EXCLUDED.supplier_city,
    supplier_state = EXCLUDED.supplier_state,
    supplier_country = EXCLUDED.supplier_country,
    lead_time_days = EXCLUDED.lead_time_days,
    supplier_status = EXCLUDED.supplier_status;

INSERT INTO staging.seed_warehouses (
    warehouse_id,
    warehouse_name,
    warehouse_city,
    warehouse_state,
    warehouse_country,
    warehouse_capacity,
    warehouse_status
)
VALUES
(1, 'WH-North', 'Delhi', 'Delhi', 'India', 10000, 'Active'),
(2, 'WH-West', 'Mumbai', 'Maharashtra', 'India', 12000, 'Active'),
(3, 'WH-South', 'Bengaluru', 'Karnataka', 'India', 11000, 'Active'),
(4, 'WH-East', 'Kolkata', 'West Bengal', 'India', 9000, 'Active'),
(5, 'WH-Central', 'Hyderabad', 'Telangana', 'India', 10000, 'Active')
ON CONFLICT (warehouse_id)
DO UPDATE SET
    warehouse_name = EXCLUDED.warehouse_name,
    warehouse_city = EXCLUDED.warehouse_city,
    warehouse_state = EXCLUDED.warehouse_state,
    warehouse_country = EXCLUDED.warehouse_country,
    warehouse_capacity = EXCLUDED.warehouse_capacity,
    warehouse_status = EXCLUDED.warehouse_status;

-- =====================================================================
-- T1-A : SALES ORDER  (Tier 1 - 10 tables)  [mysql]
-- Loaded into the sales_order database.
-- Order-to-cash model: regions -> customers -> orders.
-- =====================================================================

CREATE TABLE regions (
    region_id     BIGINT        NOT NULL AUTO_INCREMENT,
    region_code   VARCHAR(10)   NOT NULL,
    region_name   VARCHAR(80)   NOT NULL,
    country       VARCHAR(60)   NOT NULL,
    CONSTRAINT pk_regions PRIMARY KEY (region_id),
    CONSTRAINT uq_regions_code UNIQUE (region_code)
) ENGINE=InnoDB;

CREATE TABLE product_categories (
    category_id        BIGINT     NOT NULL AUTO_INCREMENT,
    category_name      VARCHAR(80) NOT NULL,
    parent_category_id BIGINT,
    CONSTRAINT pk_product_categories PRIMARY KEY (category_id),
    CONSTRAINT fk_category_parent FOREIGN KEY (parent_category_id)
        REFERENCES product_categories (category_id)
) ENGINE=InnoDB;

CREATE TABLE products (
    product_id     BIGINT         NOT NULL AUTO_INCREMENT,
    sku            VARCHAR(40)    NOT NULL,
    product_name   VARCHAR(150)   NOT NULL,
    category_id    BIGINT         NOT NULL,
    unit_price     DECIMAL(12,2)  NOT NULL,
    is_active      CHAR(1)        DEFAULT 'Y' NOT NULL,
    CONSTRAINT pk_products PRIMARY KEY (product_id),
    CONSTRAINT uq_products_sku UNIQUE (sku),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id)
        REFERENCES product_categories (category_id),
    CONSTRAINT ck_products_active CHECK (is_active IN ('Y','N')),
    CONSTRAINT ck_products_price CHECK (unit_price >= 0)
) ENGINE=InnoDB;

CREATE TABLE warehouses (
    warehouse_id   BIGINT        NOT NULL AUTO_INCREMENT,
    warehouse_code VARCHAR(10)   NOT NULL,
    region_id      BIGINT        NOT NULL,
    city           VARCHAR(80),
    CONSTRAINT pk_warehouses PRIMARY KEY (warehouse_id),
    CONSTRAINT uq_warehouses_code UNIQUE (warehouse_code),
    CONSTRAINT fk_warehouses_region FOREIGN KEY (region_id)
        REFERENCES regions (region_id)
) ENGINE=InnoDB;

CREATE TABLE inventory (
    warehouse_id   BIGINT      NOT NULL,
    product_id     BIGINT      NOT NULL,
    qty_on_hand    INT         DEFAULT 0 NOT NULL,
    reorder_level  INT         DEFAULT 0 NOT NULL,
    CONSTRAINT pk_inventory PRIMARY KEY (warehouse_id, product_id),
    CONSTRAINT fk_inventory_wh FOREIGN KEY (warehouse_id)
        REFERENCES warehouses (warehouse_id),
    CONSTRAINT fk_inventory_prod FOREIGN KEY (product_id)
        REFERENCES products (product_id),
    CONSTRAINT ck_inventory_qty CHECK (qty_on_hand >= 0)
) ENGINE=InnoDB;

CREATE TABLE customers (
    customer_id    BIGINT        NOT NULL AUTO_INCREMENT,
    customer_name  VARCHAR(150)  NOT NULL,
    email          VARCHAR(150),
    phone          VARCHAR(40),
    region_id      BIGINT        NOT NULL,
    signup_date    DATE,
    created_at     DATE          DEFAULT (CURDATE()) NOT NULL,
    CONSTRAINT pk_customers PRIMARY KEY (customer_id),
    CONSTRAINT uq_customers_email UNIQUE (email),
    CONSTRAINT fk_customers_region FOREIGN KEY (region_id)
        REFERENCES regions (region_id)
) ENGINE=InnoDB;

CREATE TABLE customer_addresses (
    address_id     BIGINT        NOT NULL AUTO_INCREMENT,
    customer_id    BIGINT        NOT NULL,
    address_type   VARCHAR(20)   DEFAULT 'SHIPPING' NOT NULL,
    line1          VARCHAR(150)  NOT NULL,
    line2          VARCHAR(150),
    city           VARCHAR(80)   NOT NULL,
    postal_code    VARCHAR(20),
    country        VARCHAR(60)   NOT NULL,
    CONSTRAINT pk_customer_addresses PRIMARY KEY (address_id),
    CONSTRAINT fk_addr_customer FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id),
    CONSTRAINT ck_addr_type CHECK (address_type IN ('SHIPPING','BILLING'))
) ENGINE=InnoDB;

CREATE TABLE orders (
    order_id        BIGINT        NOT NULL AUTO_INCREMENT,
    order_number    VARCHAR(30)   NOT NULL,
    customer_id     BIGINT        NOT NULL,
    ship_address_id BIGINT,
    order_date      DATE          DEFAULT (CURDATE()) NOT NULL,
    status          VARCHAR(20)   DEFAULT 'NEW' NOT NULL,
    total_amount    DECIMAL(14,2),
    CONSTRAINT pk_orders PRIMARY KEY (order_id),
    CONSTRAINT uq_orders_number UNIQUE (order_number),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id),
    CONSTRAINT fk_orders_address FOREIGN KEY (ship_address_id)
        REFERENCES customer_addresses (address_id),
    CONSTRAINT ck_orders_status CHECK (status IN ('NEW','PAID','SHIPPED','DELIVERED','CANCELLED'))
) ENGINE=InnoDB;

CREATE TABLE order_lines (
    order_line_id  BIGINT        NOT NULL AUTO_INCREMENT,
    order_id       BIGINT        NOT NULL,
    product_id     BIGINT        NOT NULL,
    quantity       INT           NOT NULL,
    unit_price     DECIMAL(12,2) NOT NULL,
    line_total     DECIMAL(14,2) NOT NULL,
    CONSTRAINT pk_order_lines PRIMARY KEY (order_line_id),
    CONSTRAINT fk_ol_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id),
    CONSTRAINT fk_ol_product FOREIGN KEY (product_id)
        REFERENCES products (product_id),
    CONSTRAINT ck_ol_qty CHECK (quantity > 0)
) ENGINE=InnoDB;

CREATE TABLE payments (
    payment_id     BIGINT        NOT NULL AUTO_INCREMENT,
    order_id       BIGINT        NOT NULL,
    paid_at        DATETIME      DEFAULT CURRENT_TIMESTAMP NOT NULL,
    amount         DECIMAL(14,2) NOT NULL,
    method         VARCHAR(20)   NOT NULL,
    status         VARCHAR(20)   DEFAULT 'CAPTURED' NOT NULL,
    CONSTRAINT pk_payments PRIMARY KEY (payment_id),
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id),
    CONSTRAINT ck_payments_method CHECK (method IN ('CARD','ACH','WIRE','PAYPAL','CASH')),
    CONSTRAINT ck_payments_status CHECK (status IN ('CAPTURED','REFUNDED','FAILED'))
) ENGINE=InnoDB;

CREATE INDEX ix_orders_customer ON orders (customer_id);
CREATE INDEX ix_order_lines_order ON order_lines (order_id);
CREATE INDEX ix_payments_order ON payments (order_id);
CREATE INDEX ix_customers_region ON customers (region_id);

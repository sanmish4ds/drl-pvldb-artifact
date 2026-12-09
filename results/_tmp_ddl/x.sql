
CREATE TABLE product_categories (category_id BIGINT PRIMARY KEY, parent_category_id BIGINT REFERENCES product_categories(category_id));
CREATE TABLE customers (customer_id BIGINT PRIMARY KEY, name VARCHAR(80));
CREATE TABLE orders (
  order_id BIGINT PRIMARY KEY,
  customer_id BIGINT NOT NULL,
  total_amount DECIMAL(14,2),
  status VARCHAR(20) CHECK (status IN ('paid','shipped','cancelled')),
  CONSTRAINT fk_c FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

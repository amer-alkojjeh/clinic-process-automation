-- V4: auditably persisted laboratory requests. No catalogue SKU or shipment is assumed.
-- The unique treatment key enforces one logical request per treatment.
CREATE TABLE IF NOT EXISTS lab_orders (
    order_id VARCHAR(36) PRIMARY KEY,
    treatment_id BIGINT NOT NULL UNIQUE,
    treatment_type VARCHAR(255) NOT NULL,
    product_id VARCHAR(255),
    status VARCHAR(32) NOT NULL,
    created_at TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    published_at TIMESTAMP(6) WITH TIME ZONE,
    completed_at TIMESTAMP(6) WITH TIME ZONE,
    version BIGINT NOT NULL DEFAULT 0,
    CONSTRAINT ck_lab_orders_status CHECK (
        status IN ('QUEUED','PUBLISHED','PROCESSING','LAB_WORKFLOW_COMPLETED')
    )
);
CREATE INDEX IF NOT EXISTS ix_lab_orders_status_created
    ON lab_orders(status, created_at);

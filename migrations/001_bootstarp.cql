-- Keyspace and initial schema for tracking migrations
CREATE KEYSPACE IF NOT EXISTS example_db 
WITH replication = {
    'class': 'SimpleStrategy',
    'replication_factor': 1
};

USE example_db;

-- ============================================
-- Table: Schema_Migrations
-- ============================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    version text PRIMARY KEY,
    description text,
    executed_at timestamp
);
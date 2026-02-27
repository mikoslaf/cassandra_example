-- Initial schema for the air quality monitoring system

USE example_db;

-- ============================================
-- Table: Locations
-- ============================================
CREATE TABLE IF NOT EXISTS locations (
    id UUID PRIMARY KEY,
    localization_lat DOUBLE,
    localization_lon DOUBLE
);

-- ============================================
-- Table: Sensors
-- ============================================
CREATE TABLE IF NOT EXISTS sensors (
    id UUID PRIMARY KEY,
    id_location UUID,
    status TEXT,
    "token" TEXT
);

CREATE TABLE IF NOT EXISTS sensors_by_token (
    "token" TEXT PRIMARY KEY,
    id UUID,
    id_location UUID,
    status TEXT
);

CREATE TABLE IF NOT EXISTS sensors_by_location (
    id_location UUID,
    id UUID,
    status TEXT,
    "token" TEXT,
    PRIMARY KEY (id_location, id)
);

-- ============================================
-- Table: Readings
-- ============================================
CREATE TABLE IF NOT EXISTS readings (
    id_sensor UUID,
    id_location UUID,
    "token" TEXT,
    created_at TIMESTAMP,
    co2 DOUBLE,
    tvoc DOUBLE,
    pm1 DOUBLE,
    pm10 DOUBLE,
    pm25 DOUBLE,
    pressure DOUBLE,
    humidity DOUBLE,
    temperature DOUBLE,
    PRIMARY KEY (id_sensor, created_at)
) WITH CLUSTERING ORDER BY (created_at DESC)
AND compaction = {
    'class': 'TimeWindowCompactionStrategy',
    'compaction_window_size': 1,
    'compaction_window_unit': 'DAYS'
};

-- ============================================
-- Table: Federations
-- ============================================
CREATE TABLE IF NOT EXISTS federations (
    id UUID PRIMARY KEY,
    name TEXT,
    trust_score INT,
    description TEXT
);

-- ============================================
-- Table: tokens
-- ============================================
CREATE TABLE IF NOT EXISTS tokens (
    "token" TEXT PRIMARY KEY,
    federation_id UUID, 
    description TEXT,
    created_at TIMESTAMP
);

-- ==============================================================
-- Table: tokens_by_federation
-- ==============================================================
CREATE TABLE IF NOT EXISTS tokens_by_federation (
    federation_id UUID,
    "token" TEXT,
    description TEXT,
    created_at TIMESTAMP,
    PRIMARY KEY ((federation_id), "token")
);
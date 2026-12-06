
CREATE TABLE fields (
    field_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    crop_type TEXT NOT NULL,
    target_moisture_pct NUMERIC(5, 2) NOT NULL CHECK (target_moisture_pct >= 0 AND target_moisture_pct <= 100)
);

CREATE TABLE calibration_profiles (
    profile_id SERIAL PRIMARY KEY,
    field_id INTEGER NOT NULL REFERENCES fields(field_id) ON DELETE CASCADE,
    header_width_m NUMERIC(6, 2) NOT NULL CHECK (header_width_m > 0),
    gain_factor NUMERIC(8, 4) NOT NULL DEFAULT 1.0000,
    offset_value NUMERIC(8, 4) NOT NULL DEFAULT 0.0000
);

CREATE TABLE yield_readings (
    reading_id SERIAL PRIMARY KEY,
    field_id INTEGER NOT NULL REFERENCES fields(field_id) ON DELETE CASCADE,
    profile_id INTEGER NOT NULL REFERENCES calibration_profiles(profile_id) ON DELETE CASCADE,
    recorded_at TIMESTAMPTZ NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    speed_mps NUMERIC(6, 2) NOT NULL CHECK (speed_mps >= 0),
    mass_flow_kgps NUMERIC(8, 3) NOT NULL CHECK (mass_flow_kgps >= 0),
    moisture_pct NUMERIC(5, 2) NOT NULL CHECK (moisture_pct >= 0 AND moisture_pct <= 100),
    yield_kg_per_ha NUMERIC(10, 2),
    yield_tier TEXT CHECK (yield_tier IN ('LOW', 'MEDIUM', 'HIGH')),
    color_hex TEXT CHECK (color_hex IN ('#DC2626', '#EAB308', '#16A34A'))
);

-- Realistic field and calibration records
INSERT INTO fields (name, crop_type, target_moisture_pct)
VALUES
    ('River Valley Block A', 'Maize', 14.00),
    ('Upland Terrace B', 'Soybean', 13.00),
    ('swamp paddy C', 'Rice',10.00);

INSERT INTO calibration_profiles (field_id, header_width_m, gain_factor, offset_value)
VALUES
    (1, 6.00, 1.0200, -0.0500),
    (2, 7.50, 0.9850, 0.0000),
    (3, 5.60, 1.3300, 0.1000);

-- Realistic harvest telemetry across LOW (#DC2626), MEDIUM (#EAB308), and HIGH (#16A34A) zones
INSERT INTO yield_readings (
    field_id, profile_id, recorded_at, latitude, longitude,
    speed_mps, mass_flow_kgps, moisture_pct,
    yield_kg_per_ha, yield_tier, color_hex
)
VALUES
    (1, 1, '2026-11-27T08:15:00Z', 8.4610, -13.2320, 2.20, 2.30, 16.80, 1791.27, 'LOW', '#DC2626'),
    (1, 1, '2026-11-27T08:15:05Z', 8.4612, -13.2318, 2.25, 4.90, 15.40, 3917.44, 'MEDIUM', '#EAB308'),
    (1, 1, '2026-11-27T08:15:10Z', 8.4614, -13.2316, 2.30, 7.60, 14.60, 6053.68, 'HIGH', '#16A34A'),
    (1, 1, '2026-11-27T08:15:15Z', 8.4616, -13.2314, 2.15, 2.10, 17.20, 1697.81, 'LOW', '#DC2626'),
    (1, 1, '2026-11-27T08:15:20Z', 8.4618, -13.2312, 2.20, 5.40, 14.90, 4345.47, 'MEDIUM', '#EAB308'),
    (1, 1, '2026-11-27T08:15:25Z', 8.4620, -13.2310, 2.25, 8.10, 14.20, 6630.52, 'HIGH', '#16A34A'),
    (1, 1, '2026-11-27T08:15:30Z', 8.4622, -13.2308, 2.20, 3.80, 15.80, 3001.36, 'MEDIUM', '#EAB308'),
    (1, 1, '2026-11-27T08:15:35Z', 8.4624, -13.2306, 2.30, 7.90, 14.40, 6314.87, 'HIGH', '#16A34A');


ALTER TABLE yield_readings
    ADD COLUMN IF NOT EXISTS data_status TEXT NOT NULL DEFAULT 'VALID'
        CHECK (data_status IN ('VALID', 'FLAGGED_OUTLIER')),
    ADD COLUMN IF NOT EXISTS flag_reason TEXT NOT NULL DEFAULT 'NONE',
    ADD COLUMN IF NOT EXISTS drying_risk TEXT NOT NULL DEFAULT 'LOW_RISK'
        CHECK (drying_risk IN ('LOW_RISK', 'MODERATE_RISK', 'HIGH_RISK'));
        
INSERT INTO yield_readings (
    field_id, profile_id, recorded_at, latitude, longitude,
    speed_mps, mass_flow_kgps, moisture_pct,
    yield_kg_per_ha, yield_tier, color_hex,
    data_status, flag_reason, drying_risk
)
VALUES
    -- Normal harvest readings (target moisture = 13.00%)
    (2, 2, '2026-11-28T09:10:00Z', 8.4680, -13.2250, 2.30, 2.50, 12.80, 1430.52, 'LOW', '#DC2626', 'VALID', 'NONE', 'LOW_RISK'),
    (2, 2, '2026-11-28T09:10:05Z', 8.4682, -13.2248, 2.35, 5.80, 13.40, 3226.40, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'LOW_RISK'),
    (2, 2, '2026-11-28T09:10:10Z', 8.4684, -13.2246, 2.40, 10.20, 13.10, 5573.98, 'HIGH', '#16A34A', 'VALID', 'NONE', 'LOW_RISK'),
    (2, 2, '2026-11-28T09:10:15Z', 8.4686, -13.2244, 2.25, 6.40, 15.20, 3639.04, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'MODERATE_RISK'),
    (2, 2, '2026-11-28T09:10:20Z', 8.4688, -13.2242, 2.30, 9.80, 17.40, 5176.26, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'HIGH_RISK'),
    -- Simulated sensor fault (high flow while stopped) to test diagnostics
    (2, 2, '2026-11-28T09:10:25Z', 8.4688, -13.2242, 0.10, 4.50, 13.50, NULL, NULL, NULL, 'FLAGGED_OUTLIER', 'FLOW_WHILE_STOPPED', 'LOW_RISK');

    INSERT INTO yield_readings (
        field_id, profile_id, recorded_at, latitude, longitude, 
        speed_mps, mass_flow_kgps, moisture_pct, 
        yield_kg_per_ha, yield_tier, color_hex,
        data_status, flag_reason, drying_risk
    )
    VALUES 
    (3, 3, '2026-12-28T09:10:00Z', 8.4680, -13.2250, 2.30, 2.50, 12.80, 1430.52, 'LOW', '#DC2626', 'VALID', 'NONE', 'LOW_RISK'),
    (3, 3, '2026-12-28T09:10:05Z', 8.4682, -13.2248, 2.35, 5.80, 13.40, 3226.40, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'LOW_RISK'),
    (3, 3, '2026-12-28T09:10:10Z', 8.4684, -13.2246, 2.40, 10.20, 13.10, 5573.98, 'HIGH', '#16A34A', 'VALID', 'NONE', 'LOW_RISK'),
    (3, 3, '2026-12-28T09:10:15Z', 8.4686, -13.2244, 2.25, 6.40, 15.20, 3639.04, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'MODERATE_RISK'),
    (3, 3, '2026-12-28T09:10:20Z', 8.4688, -13.2242, 2.30, 9.80, 17.40, 5176.26, 'MEDIUM', '#EAB308', 'VALID', 'NONE', 'HIGH_RISK');

    SELECT * FROM yield_readings
    SELECT * FROM calibration_profiles
    SELECT * FROM yield_readings WHERE profile_id = 1
    
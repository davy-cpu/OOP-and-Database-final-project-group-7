from dataclasses import dataclass
import psycopg
from psycopg.rows import dict_row

@dataclass 
class SensorReading:
    field_id: int
    profile_id: int 
    recorded_at: int 
    latitude: float
    longitude: float
    speed_mps: float
    mass_flow_kgps: float
    moisture_pct: float
    header_active: bool

@dataclass
class CalibrationConfig:
    header_width_m: float
    target_moisture_pct: float
    gain_factor: float = 1.0
    offset_value: float = 0.0
    low_threshold_kg_ha: float = 3000.0
    high_threshold_kg_ha: float = 5500.0

class YieldCalculator:
    # Computes moisture-normalized yield in kilograms per hectare (kg/ha)

    def calculate_yield_kg_per_ha(
            self, reading: SensorReading, config: CalibrationConfig
    ) -> float | None:
            if not reading.header_active or reading.speed_mps <= 0.1:
                 return None
            ha_per_sec = (reading.speed_mps * config.header_width_m) / 10000.0
            calibrated_flow_kgps = (
                 reading.mass_flow_kgps * config.gain_factor
            ) + config.offset_value
            moisture_ratio = (100.0 - reading.moisture_pct) / (
                 100.0 - config.target_moisture_pct
            )
            normalized_flow_kgps = max(0.0, calibrated_flow_kgps * moisture_ratio)
            return round(normalized_flow_kgps / ha_per_sec, 2)
class YieldClassifier:
         #Maps numerical yield values into color-coded zone signals 

         COLOR_MAP = {
              "LOW": "#DC2626",
              "MEDIUM": "#EAB308",
              "HIGH": "#16A34A",      
         }

         def classify(
                   self, yield_kg_ha: float | None, config: CalibrationConfig
         ) -> tuple[str | None, str | None]:
              if yield_kg_ha is None:
                   return None, None
              if yield_kg_ha < config.low_threshold_kg_ha:
                   tier = "LOW"
              elif yield_kg_ha > config.high_threshold_kg_ha:
                   tier = "HIGH"
              else:
                   tier ="MEDIUM"
              return tier, self.COLOR_MAP[tier]
class SensorDiagnostics:
     #Detects likely sensor faults or outlier spikes before trusting yield totals
     def evaluate(
               self, reading: SensorReading, previous_flow_kgps: float | None = None
     ) -> tuple[str,str]:
               reasons: list[str] = []

               if reading.moisture_pct < 5.0 or reading.moisture_pct > 45.0:
                    reasons.append("MOISTURE_OUT_OF_RANGE")

               if reading.speed_mps <= 0.2 and reading.mass_flow_kgps >= 1.5:
                    reasons.append("FLOW_WHILE_STOPPED")

               if previous_flow_kgps is not None:
                    flow_jump = abs(reading.mass_flow_kgps - previous_flow_kgps)
                    if flow_jump > 8.0:
                         reasons.append("SUDDEN_FLOW_SPIKE")

               if reasons:
                    return "FLAGGED_OUTLIER", ",".join(reasons)
               return "VALID", "NONE"
class SpoilageRiskEvaluator:
          #Estimates post-harvest drying urgency from moisture above target

          def evaluate_risk(self, moisture_pct: float, target_moisture_pct: float) -> str:
               excess_pct = moisture_pct - target_moisture_pct
               if excess_pct > 3.5:
                    return "HIGH_RISK"
               if excess_pct > 1.5:
                    return "MODERATE_RISK"
               return "LOW_RISK"


class PgYieldRepository:
     #Reads and writes crop yield telemetry and diagnostics in postgreSQL

     def __init__(
        self,
        dbname: str = "crop_yield_monitor database",
        user: str ="postgres",
        password: str = "infobox",
        host: str = "localhost",
        port: int = 5432,
     ):
        self.conn = psycopg.connect(
             dbname=dbname,
             user=user,
             password=password,
             host=host,
             port=port,
             row_factory=dict_row,
        )

     def get_fields(self) -> list[dict]:
         with self.conn.cursor() as cur:
             cur.execute(
                 """
                SELECT f.field_id, f.name, f.crop_type, f.target_moisture_pct,
                       cp.profile_id, cp.header_width_m, cp.gain_factor, cp.offset_value
                FROM fields f
                LEFT JOIN calibration_profiles cp ON f.field_id = cp.field_id
                ORDER BY f.field_id ASC, cp.profile_id ASC
                """
            )
             return cur.fetchall()

     def get_last_flow(self, field_id: int) -> float | None:
         with self.conn.cursor() as cur:
             cur.execute(
                 """
                SELECT mass_flow_kgps
                FROM yield_readings
                WHERE field_id = %s
                ORDER BY reading_id DESC
                LIMIT 1
                """,
                 (field_id,),
             )
             row = cur.fetchone()
             return float(row["mass_flow_kgps"]) if row else None

     def save_reading(
         self,
         reading: SensorReading,
         yield_val: float | None,
         tier: str | None,
         color_hex: str | None,
         data_status: str = "VALID",
         flag_reason: str = "NONE",
         drying_risk: str = "LOW_RISK",
     ) -> None:
         with self.conn.cursor() as cur:
             cur.execute(
                 """
                INSERT INTO yield_readings (
                    field_id, profile_id, recorded_at, latitude, longitude,
                    speed_mps, mass_flow_kgps, moisture_pct,
                    yield_kg_per_ha, yield_tier, color_hex,
                    data_status, flag_reason, drying_risk
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    reading.field_id,
                    reading.profile_id,
                    reading.recorded_at,
                    reading.latitude,
                    reading.longitude,
                    reading.speed_mps,
                    reading.mass_flow_kgps,
                    reading.moisture_pct,
                    yield_val,
                    tier,
                    color_hex,
                    data_status,
                    flag_reason,
                    drying_risk,
                ),
            )
         self.conn.commit()

     def get_readings_for_field(self, field_id: int) -> list[dict]:
         with self.conn.cursor() as cur:
             cur.execute(
                 """
                SELECT reading_id, recorded_at, latitude, longitude,
                       speed_mps, mass_flow_kgps, moisture_pct,
                       yield_kg_per_ha, yield_tier, color_hex,
                       data_status, flag_reason, drying_risk
                FROM yield_readings
                WHERE field_id = %s
                ORDER BY reading_id ASC
                """,
                (field_id,),
            )
             return cur.fetchall()

     def close(self) -> None:
         self.conn.close()
        
                            
                
if __name__ == "__main__":
    repo = PgYieldRepository(
        dbname="crop_yield_monitor database",
        user="postgres",
        password="infobox",  
        host="localhost",
    )

    fields = repo.get_fields()
    print("Fields found:", len(fields))
    for f in fields:
        print(" -", f["field_id"], f["name"], f["crop_type"])

    if fields:
        f = fields[0]
        rows = repo.get_readings_for_field(int(f["field_id"]))
        print(f"Readings in field {f['field_id']}: {len(rows)}")
        for r in rows[-3:]:
            print(
                f"   #{r['reading_id']} | yield={r['yield_kg_per_ha']} kg/ha | "
                f"tier={r['yield_tier']} | status={r['data_status']} | drying={r['drying_risk']}"
            )

    repo.close()
                  
             

                           
         

     

         
     
         
         
    
            

    

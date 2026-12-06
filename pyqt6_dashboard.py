import sys
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pg_yield_monitor import (
    CalibrationConfig,
    PgYieldRepository,
    SensorDiagnostics,
    SensorReading,
    SpoilageRiskEvaluator,
    YieldCalculator,
    YieldClassifier,
)


class YieldMapCanvas(QWidget):
    """Custom PyQt6 widget plotting color-coded GPS yield points and outlier rings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points: list[dict] = []
        self.setMinimumSize(480, 320)

    def set_points(self, rows: list[dict]) -> None:
        self.points = rows
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        pad = 36

        painter.fillRect(0, 0, w, h, QColor("#111827"))
        painter.setPen(QPen(QColor("#374151"), 1))
        painter.drawRect(8, 8, w - 16, h - 16)

        valid_pts = [
            p
            for p in self.points
            if p.get("latitude") is not None and p.get("longitude") is not None
        ]
        if not valid_pts:
            painter.setPen(QColor("#D1D5DB"))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, "No GPS points to plot"
            )
            return

        lats = [float(p["latitude"]) for p in valid_pts]
        lons = [float(p["longitude"]) for p in valid_pts]
        lat_span = max(max(lats) - min(lats), 1e-6)
        lon_span = max(max(lons) - min(lons), 1e-6)
        label_rects: list[QRectF] = []
        font_metrics = QFontMetricsF(painter.font())

        for p in valid_pts:
            x = pad + ((float(p["longitude"]) - min(lons)) / lon_span) * (w - 2 * pad)
            y = h - pad - ((float(p["latitude"]) - min(lats)) / lat_span) * (
                h - 2 * pad
            )

            fill_color = QColor(p.get("color_hex") or "#9CA3AF")
            is_flagged = p.get("data_status") == "FLAGGED_OUTLIER"

            outline_color = QColor("#22D3EE") if is_flagged else QColor("#FFFFFF")
            outline_width = 3.0 if is_flagged else 1.5

            painter.setBrush(fill_color)
            painter.setPen(QPen(outline_color, outline_width))
            painter.drawEllipse(QPointF(x, y), 9.0, 9.0)

            tier_or_flag = "[FLAG]" if is_flagged else (p.get("yield_tier") or "-")
            painter.setPen(QColor("#F9FAFB"))
            label = f"#{p['reading_id']} {tier_or_flag}"
            label_width = font_metrics.horizontalAdvance(label) + 8
            label_height = font_metrics.height() + 4
            origins = [
                (x + 12, y - label_height - 8),
                (x + 12, y + 8),
                (x - label_width - 12, y - label_height - 8),
                (x - label_width - 12, y + 8),
                (x - label_width / 2, y - label_height - 18),
                (x - label_width / 2, y + 18),
            ]
            candidates = []
            for label_x, label_y in origins:
                rect = QRectF(label_x, label_y, label_width, label_height)
                rect.moveLeft(max(8, min(rect.left(), w - label_width - 8)))
                rect.moveTop(max(8, min(rect.top(), h - label_height - 8)))
                candidates.append(rect)

            label_rect = min(
                candidates,
                key=lambda rect: sum(rect.intersects(placed) for placed in label_rects),
            )
            label_rects.append(label_rect)
            painter.drawText(
                label_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label,
            )


class PyQtYieldDashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Crop Yield Monitor — PyQt6 + Diagnostics & Drying Risk")
        self.resize(1180, 700)

        self.calculator = YieldCalculator()
        self.classifier = YieldClassifier()
        self.diagnostics = SensorDiagnostics()
        self.spoilage = SpoilageRiskEvaluator()
        self.repo: PgYieldRepository | None = None
        self.field_profiles: dict[int, dict] = {}

        self._build_ui()
        self.connect_and_load()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)

        # Connection bar
        conn_bar = QHBoxLayout()
        self.host_input = QLineEdit("localhost")
        self.db_input = QLineEdit("yield_monitor")
        self.user_input = QLineEdit("postgres")
        self.pass_input = QLineEdit("postgres")
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)

        connect_btn = QPushButton("Connect")
        connect_btn.clicked.connect(self.connect_and_load)

        self.field_combo = QComboBox()
        self.field_combo.currentIndexChanged.connect(self.refresh_field_data)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_field_data)

        for label_text, widget in [
            ("Host:", self.host_input),
            ("DB:", self.db_input),
            ("User:", self.user_input),
            ("Pass:", self.pass_input),
        ]:
            conn_bar.addWidget(QLabel(label_text))
            conn_bar.addWidget(widget)

        conn_bar.addWidget(connect_btn)
        conn_bar.addWidget(QLabel("Field:"))
        conn_bar.addWidget(self.field_combo)
        conn_bar.addWidget(refresh_btn)
        root_layout.addLayout(conn_bar)

        self.summary_label = QLabel("Status: Disconnected")
        self.summary_label.setStyleSheet("font-weight: bold; padding: 4px 0;")
        root_layout.addWidget(self.summary_label)

        # Main split: Left (Map + Input Form), Right (PostgreSQL Table)
        content_layout = QHBoxLayout()
        left_layout = QVBoxLayout()

        left_layout.addWidget(
            QLabel(
                "Spatial Yield Map (Green = HIGH, Yellow = MEDIUM, Red = LOW | Cyan Ring = Flagged Outlier)"
            )
        )
        self.map_canvas = YieldMapCanvas()
        left_layout.addWidget(self.map_canvas)

        form_group = QGroupBox(
            "Log New Reading (Auto-Checks Sensor Faults & Drying Risk)"
        )
        form_layout = QFormLayout(form_group)

        self.time_input = QLineEdit("2026-11-29T22:45:00Z")

        self.lat_input = QDoubleSpinBox()
        self.lat_input.setDecimals(6)
        self.lat_input.setRange(-90.0, 90.0)
        self.lat_input.setValue(8.4626)

        self.lon_input = QDoubleSpinBox()
        self.lon_input.setDecimals(6)
        self.lon_input.setRange(-180.0, 180.0)
        self.lon_input.setValue(-13.2304)

        self.speed_input = QDoubleSpinBox()
        self.speed_input.setDecimals(2)
        self.speed_input.setRange(0.0, 25.0)
        self.speed_input.setValue(2.20)

        self.flow_input = QDoubleSpinBox()
        self.flow_input.setDecimals(2)
        self.flow_input.setRange(0.0, 100.0)
        self.flow_input.setValue(6.50)

        self.moisture_input = QDoubleSpinBox()
        self.moisture_input.setDecimals(2)
        self.moisture_input.setRange(0.0, 100.0)
        self.moisture_input.setValue(18.20)

        save_btn = QPushButton("Evaluate & Save Reading")
        save_btn.clicked.connect(self.save_new_reading)

        form_layout.addRow("Timestamp:", self.time_input)
        form_layout.addRow("Latitude:", self.lat_input)
        form_layout.addRow("Longitude:", self.lon_input)
        form_layout.addRow("Speed (m/s):", self.speed_input)
        form_layout.addRow("Mass Flow (kg/s):", self.flow_input)
        form_layout.addRow("Moisture (%):", self.moisture_input)
        form_layout.addRow("", save_btn)

        left_layout.addWidget(form_group)
        content_layout.addLayout(left_layout, stretch=1)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Yield (kg/ha)", "Tier", "Status", "Drying Risk", "Flag Reason"]
        )
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        for column in range(5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(5, 300)
        self.table.setWordWrap(True)
        content_layout.addWidget(self.table, stretch=1)

        root_layout.addLayout(content_layout)

    def connect_and_load(self) -> None:
        if self.repo:
            self.repo.close()
            self.repo = None

        try:
            self.repo = PgYieldRepository(
                dbname=self.db_input.text().strip(),
                user=self.user_input.text().strip(),
                password=self.pass_input.text(),
                host=self.host_input.text().strip(),
            )
            fields = self.repo.get_fields()
        except Exception as exc:
            QMessageBox.critical(self, "Connection Error", str(exc))
            self.summary_label.setText("Status: Disconnected")
            return

        self.field_combo.blockSignals(True)
        self.field_combo.clear()
        self.field_profiles.clear()

        for f in fields:
            fid = int(f["field_id"])
            self.field_profiles[fid] = f
            self.field_combo.addItem(f"{fid}: {f['name']} ({f['crop_type']})", fid)

        self.field_combo.blockSignals(False)
        self.refresh_field_data()

    def refresh_field_data(self) -> None:
        if not self.repo or self.field_combo.count() == 0:
            return

        field_id = self.field_combo.currentData()
        rows = self.repo.get_readings_for_field(int(field_id))
        self.map_canvas.set_points(rows)

        self.table.setRowCount(len(rows))
        valid_yields = []
        flagged_count = 0
        high_drying_count = 0

        for idx, r in enumerate(rows):
            y_val = r.get("yield_kg_per_ha")
            tier = r.get("yield_tier") or "N/A"
            status = r.get("data_status") or "VALID"
            drying = r.get("drying_risk") or "LOW_RISK"
            reason = r.get("flag_reason") or "NONE"

            if status == "FLAGGED_OUTLIER":
                flagged_count += 1
            elif y_val is not None:
                valid_yields.append(float(y_val))

            if drying == "HIGH_RISK":
                high_drying_count += 1

            cells = [
                str(r["reading_id"]),
                f"{float(y_val):.2f}" if y_val is not None else "Skipped",
                tier,
                status,
                drying,
                reason.replace(",", ",\n"),
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 2 and r.get("color_hex"):
                    item.setBackground(QColor(r["color_hex"]))
                    item.setForeground(QColor("#FFFFFF"))
                elif col == 3 and status == "FLAGGED_OUTLIER":
                    item.setBackground(QColor("#0E7490"))
                    item.setForeground(QColor("#FFFFFF"))
                elif col == 4 and drying == "HIGH_RISK":
                    item.setBackground(QColor("#991B1B"))
                    item.setForeground(QColor("#FFFFFF"))
                self.table.setItem(idx, col, item)

        self.table.resizeRowsToContents()
        avg_valid = sum(valid_yields) / len(valid_yields) if valid_yields else 0.0
        self.summary_label.setText(
            f"Valid Avg Yield: {avg_valid:.2f} kg/ha | Total Rows: {len(rows)} | "
            f"Flagged Outliers: {flagged_count} | High Drying Risk: {high_drying_count}"
        )

    def save_new_reading(self) -> None:
        if not self.repo or self.field_combo.count() == 0:
            QMessageBox.warning(
                self, "No Field Selected", "Connect to PostgreSQL and select a field."
            )
            return

        field_id = int(self.field_combo.currentData())
        finfo = self.field_profiles[field_id]

        reading = SensorReading(
            field_id=field_id,
            profile_id=int(finfo["profile_id"] or 1),
            recorded_at=self.time_input.text().strip(),
            latitude=self.lat_input.value(),
            longitude=self.lon_input.value(),
            speed_mps=self.speed_input.value(),
            mass_flow_kgps=self.flow_input.value(),
            moisture_pct=self.moisture_input.value(),
            header_active=True,
        )

        config = CalibrationConfig(
            header_width_m=float(finfo["header_width_m"] or 6.0),
            target_moisture_pct=float(finfo["target_moisture_pct"] or 14.0),
            gain_factor=float(finfo["gain_factor"] or 1.0),
            offset_value=float(finfo["offset_value"] or 0.0),
        )

        prev_flow = self.repo.get_last_flow(reading.field_id)
        data_status, flag_reason = self.diagnostics.evaluate(reading, prev_flow)
        drying_risk = self.spoilage.evaluate_risk(
            reading.moisture_pct, config.target_moisture_pct
        )
        yield_val = self.calculator.calculate_yield_kg_per_ha(reading, config)
        tier, color_hex = self.classifier.classify(yield_val, config)

        try:
            self.repo.save_reading(
                reading,
                yield_val,
                tier,
                color_hex,
                data_status=data_status,
                flag_reason=flag_reason,
                drying_risk=drying_risk,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Database Error", str(exc))
            return

        self.refresh_field_data()

    def closeEvent(self, event) -> None:
        if self.repo:
            self.repo.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PyQtYieldDashboard()
    window.show()
    sys.exit(app.exec())
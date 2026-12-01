import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFileDialog, QCheckBox, QSpinBox, QGroupBox,
    QScrollArea, QWidget, QMessageBox, QSlider
)

class SettingsDialog(QDialog):
    """Giao diện Cài đặt tổng (chọn ổ đĩa APO, bật/tắt phần cứng & từng Feature)."""

    def __init__(self, config_manager, features_meta: list[dict], hardware_hub, parent=None):
        super().__init__(parent)
        self.config = config_manager
        self.features_meta = features_meta
        self.hardware_hub = hardware_hub
        self.feature_checkboxes: dict[str, QCheckBox] = {}

        self.setWindowTitle("Auris - Cài đặt hệ thống (Herta 2.0)")
        self.setMinimumSize(480, 460)
        self._build_ui()

    def _calibrate_ear_limit(self) -> None:
        if not self.hardware_hub:
            return
        vol_pct, vol_db = self.hardware_hub.get_master_volume_info()
        eff_db = int(round(self.hardware_hub.latest_rms_db + vol_db))
        vol_int = max(5, min(100, int(round(vol_pct))))
        eff_clamped = max(-60, min(0, eff_db))

        self.vol_slider.setValue(vol_int)
        self.db_slider.setValue(eff_clamped)
        QMessageBox.information(
            self,
            "Hiệu chuẩn tai nghe",
            f"Đã chốt ngưỡng theo mức hiện tại:\n- Trần Windows Volume: {vol_int}%\n- Ngưỡng thực tế: {eff_clamped} dB"
        )

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # 1. Đường dẫn Equalizer APO linh hoạt
        apo_group = QGroupBox("1. Thư mục config của Equalizer APO (Không bắt buộc ổ C)")
        apo_layout = QVBoxLayout(apo_group)

        path_row = QHBoxLayout()
        self.apo_input = QLineEdit(self.config.get("eq_apo_config_dir", ""))
        self.apo_input.setPlaceholderText(r"Ví dụ: D:\AudioTools\EqualizerAPO\config")
        browse_btn = QPushButton("Chọn thư mục...")
        browse_btn.clicked.connect(self._browse_apo_dir)
        path_row.addWidget(self.apo_input)
        path_row.addWidget(browse_btn)
        apo_layout.addLayout(path_row)

        self.apo_status = QLabel()
        self._update_apo_status(self.apo_input.text())
        self.apo_input.textChanged.connect(self._update_apo_status)
        apo_layout.addWidget(self.apo_status)
        layout.addWidget(apo_group)

        # 2. Phần cứng (Camera & Micro)
        hw_group = QGroupBox("2. Quyền phần cứng (Lazy Hardware Hub)")
        hw_layout = QVBoxLayout(hw_group)

        self.cam_check = QCheckBox("Cho phép dùng Webcam (Soi cột sống / Chống buồn ngủ)")
        self.cam_check.setChecked(self.config.get("enable_camera", True))
        hw_layout.addWidget(self.cam_check)

        cam_row = QHBoxLayout()
        cam_row.addWidget(QLabel("Chỉ số Camera (0 = mặc định):"))
        self.cam_spin = QSpinBox()
        self.cam_spin.setRange(0, 10)
        self.cam_spin.setValue(self.config.get("camera_index", 0))
        cam_row.addWidget(self.cam_spin)
        cam_row.addStretch()
        hw_layout.addLayout(cam_row)

        self.mic_check = QCheckBox("Cho phép dùng Micro (Đo độ ồn / Tiếng ngáp)")
        self.mic_check.setChecked(self.config.get("enable_mic", True))
        hw_layout.addWidget(self.mic_check)
        layout.addWidget(hw_group)

        # 3. Nhóm An toàn thính giác (f01_ear_safety)
        ear_group = QGroupBox("3. Ngưỡng an toàn thính giác (f01_ear_safety)")
        ear_layout = QVBoxLayout(ear_group)

        # Thanh trượt 1: Trần Windows Volume (%)
        cur_max_vol = int(self.config.get_feature_setting("f01_ear_safety", "max_volume_pct", 30))
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Trần Windows Volume:"))
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(5, 100)
        self.vol_slider.setValue(cur_max_vol)
        self.vol_label = QLabel(f"{cur_max_vol}%")
        self.vol_label.setFixedWidth(40)
        self.vol_slider.valueChanged.connect(lambda v: self.vol_label.setText(f"{v}%"))
        vol_row.addWidget(self.vol_slider)
        vol_row.addWidget(self.vol_label)
        ear_layout.addLayout(vol_row)

        # Thanh trượt 2: Ngưỡng độ lớn thực tế (Effective dB)
        cur_eff_db = int(self.config.get_feature_setting("f01_ear_safety", "limit_effective_db", -30))
        db_row = QHBoxLayout()
        db_row.addWidget(QLabel("Ngưỡng âm thực tế:"))
        self.db_slider = QSlider(Qt.Orientation.Horizontal)
        self.db_slider.setRange(-60, 0)
        self.db_slider.setValue(cur_eff_db)
        self.db_label = QLabel(f"{cur_eff_db} dB")
        self.db_label.setFixedWidth(50)
        self.db_slider.valueChanged.connect(lambda v: self.db_label.setText(f"{v} dB"))
        db_row.addWidget(self.db_slider)
        db_row.addWidget(self.db_label)
        ear_layout.addLayout(db_row)

        # Nút Hiệu chuẩn 1 chạm theo mức nhạc đang phát
        calib_btn = QPushButton("🎯 Lấy mức đang nghe hiện tại làm ngưỡng tối đa")
        calib_btn.clicked.connect(self._calibrate_ear_limit)
        ear_layout.addWidget(calib_btn)

        layout.addWidget(ear_group)

        # 3. Quản lý các tính năng tự trị trong features/
        feat_group = QGroupBox("3. Danh sách tính năng đã nạp (features/)")
        feat_layout = QVBoxLayout(feat_group)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        vbox = QVBoxLayout(content)

        if not self.features_meta:
            vbox.addWidget(QLabel("Chưa có tính năng nào trong thư mục features/"))
        else:
            for meta in self.features_meta:
                fid = meta["id"]
                label = f"{meta.get('name', fid)}  [{fid}]"
                cb = QCheckBox(label)
                cb.setToolTip(meta.get("description", ""))
                cb.setChecked(self.config.is_feature_enabled(fid, meta.get("default_enabled", True)))
                self.feature_checkboxes[fid] = cb
                vbox.addWidget(cb)

        vbox.addStretch()
        scroll.setWidget(content)
        feat_layout.addWidget(scroll)
        layout.addWidget(feat_group)

        # Nút Lưu / Hủy
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        save_btn = QPushButton("Lưu cài đặt")
        save_btn.clicked.connect(self._save_and_close)
        cancel_btn = QPushButton("Hủy")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

    def _browse_apo_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục config của Equalizer APO")
        if folder:
            self.apo_input.setText(os.path.normpath(folder))

    def _update_apo_status(self, path: str) -> None:
        if path and os.path.isdir(path):
            self.apo_status.setText("✅ Thư mục hợp lệ (Sẵn sàng điều khiển EQ)")
            self.apo_status.setStyleSheet("color: #2e7d32;")
        else:
            self.apo_status.setText("⚠️ Không tìm thấy thư mục (Tự động bỏ qua lệnh EQ)")
            self.apo_status.setStyleSheet("color: #d32f2f;")

    def _save_and_close(self) -> None:
        self.config.set("eq_apo_config_dir", self.apo_input.text().strip())
        self.config.set("enable_camera", self.cam_check.isChecked())
        self.config.set("camera_index", self.cam_spin.value())
        self.config.set("enable_mic", self.mic_check.isChecked())
        self.config.set_feature_setting("f01_ear_safety", "max_volume_pct", float(self.vol_slider.value()))
        self.config.set_feature_setting("f01_ear_safety", "limit_effective_db", float(self.db_slider.value()))

        for fid, cb in self.feature_checkboxes.items():
            self.config.set_feature_enabled(fid, cb.isChecked())

        if self.hardware_hub:
            self.hardware_hub.refresh_permissions()

        QMessageBox.information(self, "Auris", "Đã lưu cấu hình! Herta đã áp dụng thay đổi.")
        self.accept()
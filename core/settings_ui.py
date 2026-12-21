from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QGroupBox, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget, QLineEdit
)
import hmac

SECRET_PASSWORD = "herta36"


class SettingsDialog(QDialog):
    """Cửa sổ cài đặt tổng chia theo từng trang (Tab)."""

    def __init__(
        self,
        config_manager,
        features_meta: list[dict],
        hardware_hub,
        on_anim_changed=None,
        parent=None,
        on_secret_voice=None,
    ):
        super().__init__(parent)
        self.config = config_manager
        self.features_meta = features_meta
        self.hardware_hub = hardware_hub
        self.on_anim_changed = on_anim_changed
        self.on_secret_voice = on_secret_voice
        self.feature_checkboxes: dict[str, QCheckBox] = {}
        self.feature_controls = {}
        self.preview_states = {}
        self.preview_labels = {}
        self.preview_callbacks = {}

        self.setWindowTitle("Auris - Cài đặt hệ thống (Herta 2.0)")
        self.setMinimumSize(820, 720)
        self._build_ui()
        self.finished.connect(self._stop_previews)
        self.preview_timer = QTimer(self)
        self.preview_timer.setInterval(150)
        self.preview_timer.timeout.connect(self._refresh_previews)
        self.preview_timer.start()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()

        tabs.addTab(self._build_audio_hw_tab(), "Âm thanh & Phần cứng")
        tabs.addTab(self._build_herta_anim_tab(), "Diễn hoạt Herta 2.5D")
        tabs.addTab(self._build_features_tab(), "Tính năng")
        tabs.addTab(self._build_secret_tab(), "Mật mã")
        root.addWidget(tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        save_btn = QPushButton("Lưu cài đặt")
        save_btn.clicked.connect(self._save_and_close)
        cancel_btn = QPushButton("Hủy")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        root.addLayout(btn_row)

    def _build_secret_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.secret_input = QLineEdit()
        self.secret_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret_input.setPlaceholderText("Nhập mật mã")

        self.secret_status = QLabel()
        unlock = QPushButton("Xác nhận")
        unlock.clicked.connect(self._try_secret)

        layout.addWidget(self.secret_input)
        layout.addWidget(unlock)
        layout.addWidget(self.secret_status)
        layout.addStretch()
        return page


    def _try_secret(self):
        entered = self.secret_input.text()
        self.secret_input.clear()

        if hmac.compare_digest(entered, SECRET_PASSWORD):
            if self.on_secret_voice:
                self.on_secret_voice()
            self.secret_status.setText("")
        else:
            self.secret_status.setText("Mật mã không đúng.")

    # ---------- TAB 1: ÂM THANH & PHẦN CỨNG ----------
    def _build_audio_hw_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        hw_group = QGroupBox("Quyền phần cứng (Lazy Hardware Hub)")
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

        ear_group = QGroupBox("Ngưỡng an toàn thính giác (f01_ear_safety)")
        ear_layout = QVBoxLayout(ear_group)

        cur_max_vol = int(self.config.get_feature_setting("f01_ear_safety", "max_volume_pct", 30))
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Trần Windows Volume:"))
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(5, 100)
        self.vol_slider.setValue(cur_max_vol)
        self.vol_label = QLabel(f"{cur_max_vol}%")
        self.vol_label.setFixedWidth(44)
        self.vol_slider.valueChanged.connect(lambda v: self.vol_label.setText(f"{v}%"))
        vol_row.addWidget(self.vol_slider)
        vol_row.addWidget(self.vol_label)
        ear_layout.addLayout(vol_row)

        cur_muddy_sec = int(self.config.get_feature_setting("f01_ear_safety", "muddy_duration_sec", 4))
        muddy_row = QHBoxLayout()
        muddy_row.addWidget(QLabel("Thời gian phạt muddy (giây):"))
        self.muddy_spin = QSpinBox()
        self.muddy_spin.setRange(1, 15)
        self.muddy_spin.setValue(cur_muddy_sec)
        muddy_row.addWidget(self.muddy_spin)
        muddy_row.addStretch()
        ear_layout.addLayout(muddy_row)

        layout.addWidget(ear_group)

        layout.addStretch()
        return page

    # ---------- TAB 2: DIỄN HOẠT HERTA 2.5D (TRANG RIÊNG) ----------
    def _build_herta_anim_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        anim = self.config.get("avatar_anim", {})

        # Nhóm 1: Nhịp thở & Nhún theo nhạc
        motion_group = QGroupBox("Chuyển động cơ thể & Nhún theo nhạc")
        m_layout = QVBoxLayout(motion_group)

        breath_val = int(round(float(anim.get("breath_amp", 2.2)) * 10))
        b_row = QHBoxLayout()
        b_row.addWidget(QLabel("Biên độ nhịp thở:"))
        self.breath_slider = QSlider(Qt.Orientation.Horizontal)
        self.breath_slider.setRange(0, 60)  # 0.0 -> 6.0 px
        self.breath_slider.setValue(breath_val)
        self.breath_label = QLabel(f"{breath_val / 10:.1f} px")
        self.breath_label.setFixedWidth(48)
        self.breath_slider.valueChanged.connect(lambda v: self.breath_label.setText(f"{v / 10:.1f} px"))
        b_row.addWidget(self.breath_slider)
        b_row.addWidget(self.breath_label)
        m_layout.addLayout(b_row)

        self.music_bounce_check = QCheckBox("Bật nhún cơ thể & lắc đầu theo nhịp nhạc (Bass)")
        self.music_bounce_check.setChecked(bool(anim.get("music_bounce_enabled", True)))
        m_layout.addWidget(self.music_bounce_check)

        mb_val = int(round(float(anim.get("music_bounce_strength", 1.0)) * 100))
        mb_row = QHBoxLayout()
        mb_row.addWidget(QLabel("Độ mạnh nhún theo nhạc:"))
        self.music_bounce_slider = QSlider(Qt.Orientation.Horizontal)
        self.music_bounce_slider.setRange(0, 250)  # 0% -> 250%
        self.music_bounce_slider.setValue(mb_val)
        self.music_bounce_label = QLabel(f"{mb_val}%")
        self.music_bounce_label.setFixedWidth(48)
        self.music_bounce_slider.valueChanged.connect(lambda v: self.music_bounce_label.setText(f"{v}%"))
        mb_row.addWidget(self.music_bounce_slider)
        mb_row.addWidget(self.music_bounce_label)
        m_layout.addLayout(mb_row)
        layout.addWidget(motion_group)

        # Nhóm 2: Mắt & Tương tác biểu cảm
        eye_group = QGroupBox("Ánh mắt tự nhiên & Biểu cảm")
        e_layout = QVBoxLayout(eye_group)

        self.idle_eye_check = QCheckBox("Tự đảo mắt tự nhiên khi chuột đứng im")
        self.idle_eye_check.setChecked(bool(anim.get("idle_eye_enabled", True)))
        e_layout.addWidget(self.idle_eye_check)

        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel("Thời gian chuột đứng im để đổi mắt (giây):"))
        self.idle_delay_spin = QDoubleSpinBox()
        self.idle_delay_spin.setRange(0.5, 15.0)
        self.idle_delay_spin.setSingleStep(0.5)
        self.idle_delay_spin.setValue(float(anim.get("idle_eye_delay_sec", 2.5)))
        delay_row.addWidget(self.idle_delay_spin)
        delay_row.addStretch()
        e_layout.addLayout(delay_row)

        track_val = int(round(float(anim.get("eye_track_strength", 1.0)) * 100))
        t_row = QHBoxLayout()
        t_row.addWidget(QLabel("Độ nhạy liếc mắt theo chuột:"))
        self.eye_track_slider = QSlider(Qt.Orientation.Horizontal)
        self.eye_track_slider.setRange(0, 150)
        self.eye_track_slider.setValue(track_val)
        self.eye_track_label = QLabel(f"{track_val}%")
        self.eye_track_label.setFixedWidth(48)
        self.eye_track_slider.valueChanged.connect(lambda v: self.eye_track_label.setText(f"{v}%"))
        t_row.addWidget(self.eye_track_slider)
        t_row.addWidget(self.eye_track_label)
        e_layout.addLayout(t_row)

        self.pat_close_eyes_check = QCheckBox("Nhắm mắt (05_eyes_closed) khi được xoa đầu")
        self.pat_close_eyes_check.setChecked(bool(anim.get("close_eyes_on_headpat", True)))
        e_layout.addWidget(self.pat_close_eyes_check)

        mouth_val = int(anim.get("mouth_speed_ms", 110))
        mouth_row = QHBoxLayout()
        mouth_row.addWidget(QLabel("Nhịp nhép miệng (mở vừa / mở lớn):"))
        self.mouth_speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.mouth_speed_slider.setRange(60, 220)
        self.mouth_speed_slider.setValue(mouth_val)
        self.mouth_speed_label = QLabel(f"{mouth_val} ms")
        self.mouth_speed_label.setFixedWidth(52)
        self.mouth_speed_slider.valueChanged.connect(lambda v: self.mouth_speed_label.setText(f"{v} ms"))
        mouth_row.addWidget(self.mouth_speed_slider)
        mouth_row.addWidget(self.mouth_speed_label)
        e_layout.addLayout(mouth_row)

        layout.addWidget(eye_group)
        layout.addStretch()
        

        # Nhóm 3: Né chuột (Mờ đi & Bấm xuyên qua)
        ghost_group = QGroupBox("Chế độ né chuột (Mờ đi & Bấm xuyên qua)")
        g_layout = QVBoxLayout(ghost_group)

        self.hover_ghost_check = QCheckBox("Mờ đi và cho phép bấm xuyên qua khi di chuột vào avatar")
        self.hover_ghost_check.setChecked(bool(anim.get("hover_ghost_enabled", False)))
        g_layout.addWidget(self.hover_ghost_check)

        ghost_val = int(round(float(anim.get("hover_ghost_opacity", 0.25)) * 100))
        g_row = QHBoxLayout()
        g_row.addWidget(QLabel("Độ rõ hiển thị khi chuột đè lên:"))
        self.ghost_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ghost_opacity_slider.setRange(5, 90)  # 5% (gần như tàng hình) -> 90%
        self.ghost_opacity_slider.setValue(ghost_val)
        self.ghost_opacity_label = QLabel(f"{ghost_val}%")
        self.ghost_opacity_label.setFixedWidth(48)
        self.ghost_opacity_slider.valueChanged.connect(lambda v: self.ghost_opacity_label.setText(f"{v}%"))
        g_row.addWidget(self.ghost_opacity_slider)
        g_row.addWidget(self.ghost_opacity_label)
        g_layout.addLayout(g_row)

        layout.addWidget(ghost_group)

        return page

    # ---------- TAB 3: TÍNH NĂNG (FEATURES) ----------
    def _build_features_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        vbox = QVBoxLayout(content)

        for meta in self.features_meta:
            fid = meta["id"]
            cb = QCheckBox(f"{meta.get('name', fid)}  [{fid}]")
            cb.setToolTip(meta.get("description", ""))
            cb.setChecked(self.config.is_feature_enabled(fid, meta.get("default_enabled", True)))
            self.feature_checkboxes[fid] = cb
            vbox.addWidget(cb)
        vbox.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

        detail_tabs = QTabWidget()
        detail_tabs.addTab(self._build_feature_settings_page(
            "f02_auto_eq", "Auto-EQ", (
                ("listen_minutes", "Thời gian nghe trước khi áp dụng (phút)", 75, 15, 180, 5, 0),
                ("filter_freq_hz", "Tần số lọc (Hz)", 3000, 500, 10000, 100, 0),
                ("filter_gain_db", "Mức giảm (dB)", -2.5, -8, 0, 0.5, 1),
                ("filter_q", "Độ rộng Q", 1.0, 0.2, 5, 0.1, 1),
                ("audio_threshold_db", "Ngưỡng phát hiện âm thanh (dBFS)", -45, -80, 0, 1, 0),
                ("quiet_reset_sec", "Thời gian im lặng để đặt lại (giây)", 300, 10, 1800, 10, 0),
            )), "F02")
        detail_tabs.addTab(self._build_feature_settings_page(
            "f03_posture_pan", "Tư thế", (
                ("sample_sec", "Chu kỳ phân tích (giây)", 3, 0.5, 15, 0.5, 1),
                ("calibration_sec", "Thời gian lấy tư thế chuẩn (giây)", 10, 2, 60, 1, 0),
                ("warn_sec", "Thời gian sai tư thế để nhắc (giây)", 10, 2, 120, 1, 0),
                ("pan_delay_sec", "Thời gian trước khi chỉnh cân bằng (giây)", 15, 2, 180, 1, 0),
                ("recovery_sec", "Thời gian ngồi thẳng để phục hồi (giây)", 10, 2, 120, 1, 0),
                ("cooldown_sec", "Nghỉ giữa các lần nhắc (giây)", 180, 10, 1800, 10, 0),
                ("drop_fraction", "Ngưỡng gục người (tỉ lệ 0-1)", 0.15, 0.05, 0.5, 0.01, 2),
                ("tilt_deg", "Ngưỡng nghiêng vai (độ)", 7, 2, 30, 1, 0),
                ("min_confidence", "Độ tin cậy nhận diện (0-1)", 0.5, 0.1, 1, 0.05, 2),
            ), hardware="camera"), "F03")
        detail_tabs.addTab(self._build_feature_settings_page(
            "f04_anti_sleep", "Chống buồn ngủ", (
                ("eyes_closed_sec", "Nhắm mắt liên tục để nhắc (giây)", 8, 1, 60, 1, 0),
                ("head_down_sec", "Gục đầu liên tục để nhắc (giây)", 8, 1, 60, 1, 0),
                ("head_down_deg", "Góc cúi đầu (độ)", 30, 5, 80, 1, 0),
                ("followup_sec", "Khoảng cách nhắc lần hai (giây)", 15, 3, 120, 1, 0),
                ("cooldown_sec", "Nghỉ giữa các lượt nhắc (giây)", 180, 10, 1800, 10, 0),
                ("eye_closed_score", "Ngưỡng nhắm mắt (0-1)", 0.6, 0.1, 1, 0.05, 2),
                ("eye_closed_ratio", "Ngưỡng độ mở mắt (tỉ lệ)", 0.19, 0.05, 0.5, 0.01, 2),
                ("frame_gap_sec", "Giới hạn mất hình (giây)", 4.5, 1, 20, 0.5, 1),
                ("alarm_volume", "Âm lượng báo thức (0-1)", 0.35, 0, 1, 0.05, 2),
            ), hardware="camera"), "F04")
        detail_tabs.addTab(self._build_feature_settings_page(
            "f05_herta_dice", "Xúc xắc", (
                ("round_interval_sec", "Thời gian mỗi lượt (giây)", 2, 2, 10, 0.5, 1),
                ("voice_commands_enabled", "Điều khiển bằng giọng nói", True, None, None, None, None),
            ), hardware="mic"), "F05")
        layout.addWidget(detail_tabs, 1)
        return page

    def _build_feature_settings_page(self, feature_id, title, schema, hardware=None):
        page = QWidget()
        layout = QVBoxLayout(page)
        group = QGroupBox(f"Cài đặt {title} ({feature_id})")
        form = QVBoxLayout(group)
        controls = {}
        for key, label, default, minimum, maximum, step, decimals in schema:
            row = QHBoxLayout()
            if isinstance(default, bool):
                control = QCheckBox(label)
                control.setChecked(bool(self.config.get_feature_setting(feature_id, key, default)))
            else:
                row.addWidget(QLabel(label))
                control = QDoubleSpinBox()
                control.setRange(minimum, maximum)
                control.setSingleStep(step)
                control.setDecimals(decimals)
                control.setValue(float(self.config.get_feature_setting(feature_id, key, default)))
                row.addWidget(control)
            controls[key] = control
            if isinstance(default, bool):
                form.addWidget(control)
            else:
                row.addStretch()
                form.addLayout(row)
        self.feature_controls[feature_id] = controls
        layout.addWidget(group)

        if hardware == "camera":
            preview = QLabel("Preview camera đang tắt")
            preview.setMinimumSize(360, 200)
            preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            preview.setStyleSheet("background: #15191b; color: #d7dddf; border: 1px solid #667276;")
            toggle = QCheckBox("Bật preview camera")
            state = {"frame": None}
            callback = lambda frame, state=state: state.__setitem__("frame", frame.copy())
            toggle.toggled.connect(
                lambda enabled, cb=callback, state=state, label=preview:
                    self._set_camera_preview(enabled, cb, state, label))
            layout.addWidget(toggle)
            layout.addWidget(preview)
            self.preview_states[feature_id] = state
            self.preview_labels[feature_id] = preview
            self.preview_callbacks[feature_id] = callback
        elif hardware == "mic":
            self.mic_preview_state = {"rms": None}
            self.mic_preview_callback = lambda rms: self.mic_preview_state.__setitem__("rms", rms)
            self.mic_preview_label = QLabel("Micro preview đang tắt")
            toggle = QCheckBox("Bật đo tín hiệu micro")
            toggle.toggled.connect(self._set_mic_preview)
            layout.addWidget(toggle)
            layout.addWidget(self.mic_preview_label)

        layout.addStretch()
        return page

    def _set_camera_preview(self, enabled, callback, state, label):
        if enabled:
            state["frame"] = None
            self.hardware_hub.subscribe_camera(callback)
            label.setText("Đang chờ camera…")
        else:
            self.hardware_hub.unsubscribe_camera(callback)
            label.setPixmap(QPixmap())
            label.setText("Preview camera đang tắt")

    def _set_mic_preview(self, enabled):
        if enabled:
            self.mic_preview_state["rms"] = None
            self.hardware_hub.subscribe_mic(self.mic_preview_callback)
            self.mic_preview_label.setText("Đang chờ tín hiệu micro…")
        else:
            self.hardware_hub.unsubscribe_mic(self.mic_preview_callback)
            self.mic_preview_label.setText("Micro preview đang tắt")

    def _refresh_previews(self):
        for feature_id, state in self.preview_states.items():
            frame = state.get("frame")
            if frame is None:
                continue
            height, width = frame.shape[:2]
            image = QImage(frame.data, width, height, frame.strides[0],
                           QImage.Format.Format_BGR888).copy()
            pixmap = QPixmap.fromImage(image).scaled(
                self.preview_labels[feature_id].size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self.preview_labels[feature_id].setPixmap(pixmap)
        if hasattr(self, "mic_preview_state"):
            rms = self.mic_preview_state.get("rms")
            if rms is not None:
                self.mic_preview_label.setText(f"Tín hiệu micro: {rms:.1f} dBFS")


    def _save_and_close(self) -> None:
        self.config.set("enable_camera", self.cam_check.isChecked())
        self.config.set("camera_index", self.cam_spin.value())
        self.config.set("enable_mic", self.mic_check.isChecked())

        self.config.set_feature_setting("f01_ear_safety", "max_volume_pct", float(self.vol_slider.value()))
        self.config.set_feature_setting("f01_ear_safety", "muddy_duration_sec", float(self.muddy_spin.value()))

        for feature_id, controls in self.feature_controls.items():
            for key, control in controls.items():
                value = control.isChecked() if isinstance(control, QCheckBox) else control.value()
                self.config.set_feature_setting(feature_id, key, value)

        anim_cfg = {
            "breath_amp": round(self.breath_slider.value() / 10.0, 2),
            "music_bounce_enabled": self.music_bounce_check.isChecked(),
            "music_bounce_strength": round(self.music_bounce_slider.value() / 100.0, 2),
            "idle_eye_enabled": self.idle_eye_check.isChecked(),
            "idle_eye_delay_sec": round(self.idle_delay_spin.value(), 2),
            "eye_track_strength": round(self.eye_track_slider.value() / 100.0, 2),
            "close_eyes_on_headpat": self.pat_close_eyes_check.isChecked(),
            "mouth_speed_ms": int(self.mouth_speed_slider.value()),
            "hover_ghost_enabled": self.hover_ghost_check.isChecked(),
            "hover_ghost_opacity": round(self.ghost_opacity_slider.value() / 100.0, 2),
        }
        self.config.set("avatar_anim", anim_cfg)

        for fid, cb in self.feature_checkboxes.items():
            self.config.set_feature_enabled(fid, cb.isChecked())

        if self.hardware_hub:
            self.hardware_hub.refresh_permissions()
        if self.on_anim_changed:
            self.on_anim_changed(anim_cfg)

        QMessageBox.information(self, "Auris", "Đã lưu cấu hình! Herta đã áp dụng thay đổi.")
        self.accept()

    def _stop_previews(self, *_):
        for callback in self.preview_callbacks.values():
            if self.hardware_hub:
                self.hardware_hub.unsubscribe_camera(callback)
        if self.hardware_hub and hasattr(self, "mic_preview_callback"):
            self.hardware_hub.unsubscribe_mic(self.mic_preview_callback)

    def closeEvent(self, event):
        self._stop_previews()
        super().closeEvent(event)
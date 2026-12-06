from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QGroupBox, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget
)


class SettingsDialog(QDialog):
    """Cửa sổ cài đặt tổng chia theo từng trang (Tab)."""

    def __init__(
        self,
        config_manager,
        features_meta: list[dict],
        hardware_hub,
        on_anim_changed=None,
        parent=None,
    ):
        super().__init__(parent)
        self.config = config_manager
        self.features_meta = features_meta
        self.hardware_hub = hardware_hub
        self.on_anim_changed = on_anim_changed
        self.feature_checkboxes: dict[str, QCheckBox] = {}

        self.setWindowTitle("Auris - Cài đặt hệ thống (Herta 2.0)")
        self.setMinimumSize(500, 480)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()

        tabs.addTab(self._build_audio_hw_tab(), "Âm thanh & Phần cứng")
        tabs.addTab(self._build_herta_anim_tab(), "Diễn hoạt Herta 2.5D")
        tabs.addTab(self._build_features_tab(), "Tính năng")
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

        if not self.features_meta:
            vbox.addWidget(QLabel("Chưa có tính năng nào trong thư mục features/"))
        else:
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
        return page


    def _save_and_close(self) -> None:
        self.config.set("enable_camera", self.cam_check.isChecked())
        self.config.set("camera_index", self.cam_spin.value())
        self.config.set("enable_mic", self.mic_check.isChecked())

        self.config.set_feature_setting("f01_ear_safety", "max_volume_pct", float(self.vol_slider.value()))
        self.config.set_feature_setting("f01_ear_safety", "muddy_duration_sec", float(self.muddy_spin.value()))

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
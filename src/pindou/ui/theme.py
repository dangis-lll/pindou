STYLE = """
QWidget { color: #202624; font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QMainWindow, QTabWidget::pane { background: #E7E9E5; border: 0; }
QMenuBar { background: #F7F8F5; padding: 4px 12px; border-bottom: 1px solid #D5D9D3; }
QMenuBar::item:selected, QMenu::item:selected { background: #DCE8E2; }
QTabBar { background: #F7F8F5; }
QTabBar::tab { padding: 14px 28px; margin: 0; color: #66706B; border-bottom: 3px solid transparent; font-weight: 600; }
QTabBar::tab:selected { color: #1F6F5C; border-bottom-color: #2D846D; background: #EEF4F0; }
QFrame#rail, QFrame#panel, QFrame#buildHeader { background: #F7F8F5; border: 1px solid #D5D9D3; border-radius: 12px; }
QFrame#workspace { background: #F9FAF7; border: 1px solid #D5D9D3; border-radius: 12px; }
QFrame#toolShelf { background: #F2F4F0; border-top: 1px solid #DDE1DB; border-bottom: 1px solid #DDE1DB; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
QLabel#pageTitle { font-size: 24px; font-weight: 700; }
QLabel#sectionTitle { font-size: 19px; font-weight: 700; line-height: 1.25; }
QLabel#sectionLabel, QLabel#fieldLabel { font-size: 12px; font-weight: 700; color: #505B56; }
QLabel#eyebrow { font-size: 11px; font-weight: 700; color: #2D846D; }
QLabel#muted, QLabel#helper { color: #747D78; font-size: 11px; }
QLabel#emptyCopy { color: #67716C; padding: 18px 2px; }
QLabel#metric { font-size: 18px; font-weight: 700; padding: 10px 0; }
QLabel#buildCurrent { font-size: 19px; font-weight: 700; }
QPushButton, QToolButton { background: #EEF0EC; border: 1px solid #D1D5CF; border-radius: 7px; padding: 8px 13px; font-weight: 600; }
QPushButton:hover, QToolButton:hover { background: #E4E8E3; border-color: #B8BFB9; }
QPushButton:pressed, QToolButton:pressed { background: #D9DDD8; padding-top: 9px; padding-bottom: 7px; }
QPushButton#primaryButton { background: #2D846D; color: #F8FAF8; border-color: #256F5C; }
QPushButton#primaryButton:hover { background: #277660; }
QPushButton#secondaryButton { background: #F7F8F5; }
QPushButton#modeButton { padding: 6px 14px; background: #F7F8F5; }
QPushButton#modeButton:checked { color: #F8FAF8; background: #2D846D; border-color: #256F5C; }
QPushButton[navigation="true"] { text-align: left; border: 0; padding: 10px 12px; background: transparent; }
QPushButton[navigation="true"][active="true"] { color: #1F6F5C; background: #DCE8E2; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #FFFFFF; border: 1px solid #C9CEC8; border-radius: 7px; padding: 7px 10px; min-height: 20px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 2px solid #3C9079; padding: 6px 9px; }
QComboBox { padding-right: 34px; }
QComboBox:hover { border-color: #98A39D; }
QComboBox:on { border-color: #3C9079; border-bottom-left-radius: 4px; border-bottom-right-radius: 4px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 30px; border: 0; border-left: 1px solid #D9DDD7; background: #F2F4F0; border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
QComboBox QAbstractItemView { background: #FFFFFF; color: #202624; border: 1px solid #9DA8A1; border-radius: 6px; padding: 4px; outline: 0; selection-background-color: #D9E8E1; selection-color: #245F50; }
QSpinBox, QDoubleSpinBox { padding-right: 10px; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0; height: 0; border: 0; }
QTableWidget, QListWidget { background: #FBFCFA; border: 1px solid #D7DBD5; border-radius: 8px; alternate-background-color: #F2F4F0; outline: none; }
QTableWidget::item { padding: 6px; }
QListWidget::item { padding: 7px; border-radius: 5px; }
QListWidget::item:selected { background: #D9E8E1; color: #245F50; }
QHeaderView::section { background: #EEF1EC; color: #606A65; border: 0; border-bottom: 1px solid #D2D7D1; padding: 8px; font-weight: 700; }
QProgressBar { background: #E4E7E2; border: 0; border-radius: 5px; text-align: center; min-height: 20px; }
QProgressBar::chunk { background: #3C9079; border-radius: 5px; }
QScrollBar:vertical { background: #E9ECE7; width: 12px; margin: 0; border-radius: 6px; }
QScrollBar::handle:vertical { background: #AEB8B1; border: 2px solid #E9ECE7; border-radius: 6px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #7F9187; }
QScrollBar:horizontal { background: #E9ECE7; height: 12px; margin: 0; border-radius: 6px; }
QScrollBar::handle:horizontal { background: #AEB8B1; border: 2px solid #E9ECE7; border-radius: 6px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: #7F9187; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: #D7DDD8; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #3C9079; border-radius: 2px; }
QSlider::handle:horizontal { background: #FFFFFF; border: 2px solid #3C9079; width: 14px; height: 14px; margin: -6px 0; border-radius: 8px; }
QStatusBar { background: #F7F8F5; color: #6C7671; }
"""

DARK_STYLE = STYLE + """
QWidget { color: #E5E9E5; }
QMainWindow, QTabWidget::pane { background: #202522; }
QMenuBar, QTabBar, QStatusBar { background: #282E2A; color: #C9D0CB; border-color: #3A423D; }
QTabBar::tab { color: #9EA8A1; }
QTabBar::tab:selected { color: #9FD0BE; background: #293B34; border-bottom-color: #58A48B; }
QFrame#rail, QFrame#panel, QFrame#buildHeader, QFrame#workspace { background: #292F2B; border-color: #3D4640; }
QFrame#toolShelf { background: #252B27; border-color: #3D4640; }
QLabel#muted, QLabel#helper, QLabel#emptyCopy { color: #9AA49D; }
QLabel#sectionLabel, QLabel#fieldLabel { color: #C3CAC5; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget, QListWidget { background: #222724; color: #E2E7E3; border-color: #48514B; alternate-background-color: #282E2A; }
QComboBox::drop-down { background: #303732; border-left-color: #48514B; }
QComboBox QAbstractItemView { background: #222724; color: #E2E7E3; border-color: #59645C; selection-background-color: #355448; selection-color: #D9F0E7; }
QHeaderView::section { background: #323934; color: #CDD4CF; border-color: #48514B; }
QPushButton, QToolButton { background: #343B36; color: #E1E6E2; border-color: #4A544D; }
QPushButton:hover, QToolButton:hover { background: #3E4741; }
QPushButton#secondaryButton { background: #2D342F; }
QPushButton#modeButton:checked { color: #F8FAF8; background: #3C9079; border-color: #58A48B; }
QListWidget::item:selected { background: #355448; color: #D9F0E7; }
QProgressBar { background: #3A423D; color: #E4E9E5; }
QScrollBar:vertical, QScrollBar:horizontal { background: #242A26; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: #59665E; border-color: #242A26; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: #718077; }
QSlider::groove:horizontal { background: #465049; }
QSlider::sub-page:horizontal { background: #58A48B; }
QSlider::handle:horizontal { background: #292F2B; border-color: #69B299; }
"""

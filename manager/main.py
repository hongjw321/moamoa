import sys
import json
import csv
import hashlib
import uuid
import re
from urllib.parse import quote
import hmac
import os
from datetime import datetime, timezone, timedelta
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer, QDateTime
from PySide6.QtGui import QDesktopServices, QFont, QPixmap, QPainter, QColor, QPen, QBrush
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QStackedWidget, QLineEdit, QMessageBox, QTextEdit,
    QFormLayout, QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView, QProgressBar, QInputDialog, QFileDialog, QScrollArea, QGridLayout, QSizePolicy, QTabWidget, QCheckBox, QComboBox, QAbstractItemView, QDialog, QDateTimeEdit)
from services import SettingsStore, SupabaseService, GitHubService, AdminUsersService, ensure_public_supabase_key, analyze_activity_anomalies, merge_operational_logs, summarize_error_logs, compare_restore_records, summarize_error_trend, inspect_backup_integrity, summarize_admin_workload, explain_admin_error, build_operational_alerts, latest_workflow_run, build_order_export_rows, build_order_attention_alerts, build_inventory_alerts, build_inventory_export_rows, build_product_catalog_export_rows, build_product_profitability_rows, parse_product_catalog_import_rows, build_sales_export_rows, build_supplier_settlement_export_rows, build_member_order_export_rows, calculate_member_tier

APP_VERSION = "1.86.1"
PINK = "#E66D98"
DARK = "#493443"
MUTED = "#8C7885"

class Worker(QThread):
    done = Signal(object, object)
    def __init__(self, fn):
        super().__init__(); self.fn = fn
    def run(self):
        try: self.done.emit(self.fn(), None)
        except Exception as exc: self.done.emit(None, str(exc))

class Card(QFrame):
    def __init__(self, title, value="확인 전", subtitle=""):
        super().__init__(); self.setObjectName("card")
        lay=QVBoxLayout(self); lay.setContentsMargins(12,10,12,10); lay.setSpacing(5)
        self.title=QLabel(title); self.title.setObjectName("muted"); self.title.setWordWrap(True)
        self.value=QLabel(value); self.value.setObjectName("cardValue"); self.value.setWordWrap(True)
        self.sub=QLabel(subtitle); self.sub.setObjectName("muted"); self.sub.setWordWrap(True)
        lay.addWidget(self.title); lay.addWidget(self.value); lay.addWidget(self.sub)
        self.setMinimumHeight(112); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        for label in (self.title, self.value, self.sub):
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            label.setMinimumWidth(0)
    def set_value(self, value, subtitle=None):
        self.value.setText(str(value))
        if subtitle is not None: self.sub.setText(subtitle)

class MiniBarChart(QWidget):
    def __init__(self,title,parent=None):
        super().__init__(parent); self.chart_title=title; self.values=[]
        self.setMinimumHeight(230); self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
    def set_data(self,values):
        self.values=[(str(label),max(0,float(value or 0))) for label,value in (values or [])][-12:]; self.update()
    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.Antialiasing); bounds=self.rect()
        painter.setPen(QColor("#493443")); painter.setFont(QFont("Malgun Gothic",10,QFont.Bold)); painter.drawText(12,22,self.chart_title)
        left,right,top,bottom=48,max(58,bounds.width()-12),38,max(72,bounds.height()-34)
        chart_h=max(20,bottom-top); chart_w=max(20,right-left); max_value=max([v for _,v in self.values] or [0]); max_value=max(1,max_value)
        painter.setFont(QFont("Malgun Gothic",8))
        for step in range(5):
            y=bottom-int(chart_h*step/4); painter.setPen(QPen(QColor("#EADFE5"),1)); painter.drawLine(left,y,right,y)
            painter.setPen(QColor("#8C7885")); painter.drawText(2,y+4,42,14,Qt.AlignRight|Qt.AlignVCenter,f"{max_value*step/4:,.0f}")
        if not self.values:
            painter.setPen(QColor("#8C7885")); painter.drawText(left,top+chart_h//2,chart_w,22,Qt.AlignCenter,"조회 후 차트가 표시됩니다."); return
        slot=chart_w/len(self.values); bar_w=max(5,min(34,slot*0.58))
        for index,(label,value) in enumerate(self.values):
            x=left+slot*index+(slot-bar_w)/2; height=chart_h*value/max_value; y=bottom-height
            painter.setPen(Qt.NoPen); painter.setBrush(QBrush(QColor("#E66D98"))); painter.drawRoundedRect(int(x),int(y),max(1,int(bar_w)),max(1,int(height)),4,4)
            painter.setPen(QColor("#493443")); painter.drawText(int(x-slot*.4),max(top-1,int(y)-5),int(slot*1.8),16,Qt.AlignHCenter,f"{value:,.0f}")
            painter.setPen(QColor("#8C7885")); short=label[-5:] if len(label)>5 else label
            painter.drawText(int(left+slot*index),bottom+5,int(slot),24,Qt.AlignHCenter|Qt.AlignTop,short)


class Manager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MOAMOA MANAGER")
        self.resize(1180, 760); self.setMinimumSize(680, 500)
        self.store=SettingsStore(); self.cfg=self.store.load()
        self.invalid_saved_supabase_key=False
        saved_key=str(self.cfg.get("supabase_anon_key","") or "").strip()
        if saved_key:
            try:
                ensure_public_supabase_key(saved_key)
            except RuntimeError:
                self.cfg["supabase_anon_key"]=""
                self.store.save(self.cfg)
                self.invalid_saved_supabase_key=True
        self.github=GitHubService(self.store); self.supabase=SupabaseService(self.cfg); self.admin_users=AdminUsersService(self.cfg,self.store)
        self.admin_info={}
        self.workers=[]
        # Create shared widgets before page builders reference them.
        self.log=QTextEdit(); self.log.setReadOnly(True); self.log.setMaximumHeight(95)
        self.log.setPlaceholderText("작업 기록이 여기에 표시됩니다.")
        root=QWidget(); self.setCentralWidget(root)
        outer=QHBoxLayout(root); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); side.setObjectName("sidebar"); side.setMinimumWidth(145); side.setMaximumWidth(185)
        sl=QVBoxLayout(side); sl.setContentsMargins(12,20,12,16); sl.setSpacing(8)
        brand=QLabel("MOAMOA"); brand.setObjectName("brand")
        sl.addWidget(brand); sl.addWidget(QLabel("MANAGER  ·  ADMIN DESK"))
        sl.addSpacing(22)
        self.stack=QStackedWidget()
        self.pages=[]
        for label, page in [("대시보드",self.dashboard_page()),("회원 관리",self.members_page()),("데이터 관리",self.data_page()),("운영 관리",self.operations_page()),("관리자 계정",self.admin_accounts_page()),("GitHub 배포",self.github_page()),("환경 설정",self.settings_page()),("판매 관리",self.sales_page()),("마케팅 관리",self.marketing_page()),("홈페이지 꾸미기",self.site_design_page())]:
            b=QPushButton(label); b.setObjectName("nav"); b.setCheckable(True)
            b.clicked.connect(lambda checked=False, i=len(self.pages): self.go(i))
            sl.addWidget(b); self.pages.append((b,page))
            # 각 관리 페이지를 스크롤 영역에 넣어 작은 창에서도 하단 내용에 접근할 수 있게 합니다.
            page_scroll=QScrollArea()
            page_scroll.setWidgetResizable(True)
            page_scroll.setFrameShape(QFrame.NoFrame)
            page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            page_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            page_scroll.setWidget(page)
            self.stack.addWidget(page_scroll)
        sl.addStretch()
        note=QLabel("안전한 운영을 위한\nMOAMOA 관리 도구"); note.setObjectName("sideNote"); sl.addWidget(note)
        self.sidebar=side
        outer.addWidget(self.sidebar); content=QWidget(); cl=QVBoxLayout(content); cl.setContentsMargins(12,12,12,12)
        header_row=QHBoxLayout()
        self.header=QLabel("대시보드"); self.header.setObjectName("pageTitle"); self.header.setWordWrap(True)
        self.compact_nav=QComboBox()
        for nav_button,_page in self.pages: self.compact_nav.addItem(nav_button.text())
        self.compact_nav.currentIndexChanged.connect(self.go)
        self.compact_nav.setMinimumWidth(130); self.compact_nav.hide()
        header_row.addWidget(self.header,1); header_row.addWidget(self.compact_nav)
        cl.addLayout(header_row)
        self.status=QLabel("설정에서 Supabase와 GitHub를 연결해 주세요."); self.status.setObjectName("muted"); self.status.setWordWrap(True); cl.addWidget(self.status)
        self.global_role_status=QLabel("권한: 로그인 필요"); self.global_role_status.setObjectName("roleStatus"); self.global_role_status.setWordWrap(True); cl.addWidget(self.global_role_status)
        cl.addSpacing(16); cl.addWidget(self.stack); outer.addWidget(content,1)
        self.apply_admin_permissions({})
        self.go(0); self.refresh_dashboard()
        self.check_for_updates(silent=True)
        self._auto_backup_running = False
        self.auto_backup_timer = QTimer(self)
        self.auto_backup_timer.setInterval(60 * 1000)
        self.auto_backup_timer.timeout.connect(self.auto_backup_tick)
        self.auto_backup_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "sidebar") and hasattr(self, "compact_nav"):
            compact = self.width() < 900
            self.sidebar.setVisible(not compact)
            self.compact_nav.setVisible(compact)
            if compact and self.compact_nav.currentIndex() != self.stack.currentIndex():
                self.compact_nav.blockSignals(True)
                self.compact_nav.setCurrentIndex(self.stack.currentIndex())
                self.compact_nav.blockSignals(False)

    def title_block(self, title, desc):
        w=QWidget(); l=QVBoxLayout(w); l.setContentsMargins(0,0,0,12)
        t=QLabel(title); t.setObjectName("sectionTitle"); t.setWordWrap(True); d=QLabel(desc); d.setObjectName("muted"); d.setWordWrap(True)
        l.addWidget(t); l.addWidget(d); return w
    def button(self, text, fn, primary=False):
        b=QPushButton(text); b.setObjectName("primary" if primary else "action"); b.clicked.connect(fn); return b
    def go(self, i):
        self.stack.setCurrentIndex(i); self.header.setText(["대시보드","회원 관리","데이터 관리","운영 관리","관리자 계정","GitHub 배포","환경 설정","판매 관리","마케팅 관리","홈페이지 꾸미기"][i])
        for n,(b,_) in enumerate(self.pages): b.setChecked(n==i)
        if i==9 and hasattr(self,"site_design_status"): self.load_site_design()
    def apply_admin_permissions(self, info=None):
        """Apply server-returned capabilities to navigation and page controls.
        Server-side Edge Function checks remain the security boundary.
        """
        if info is not None:
            self.admin_info = dict(info or {})
        info = getattr(self, "admin_info", {}) or {}
        role = info.get("role", "")
        caps = set(info.get("capabilities") or [])
        if role == "super_admin":
            caps.update({"members_read", "members_edit", "members_ban", "members_delete",
                         "data_read", "data_restore", "announcements_manage",
                         "activity_logs_read", "error_logs_read", "security_logs_read", "admins_manage",
                         "products_manage", "orders_read", "orders_manage", "coupons_manage", "promotions_manage", "site_design_manage"})
        self.admin_capabilities = caps
        if hasattr(self,"member_activity_button"):
            self.member_activity_button.setVisible("activity_logs_read" in caps)
        if hasattr(self, "pages"):
            # Page builders call this method while __init__ is still constructing pages.
            # Guard every index so partially built navigation cannot raise IndexError.
            visibility = {
                1: True,
                2: bool(caps.intersection({"data_read", "data_restore"})),
                3: bool(caps.intersection({
                    "announcements_manage", "activity_logs_read",
                    "error_logs_read", "security_logs_read"
                })) or bool(info),
                4: "admins_manage" in caps,
                7: bool(caps.intersection({"products_manage", "orders_read", "orders_manage"})),
                8: bool(caps.intersection({"coupons_manage", "promotions_manage"})),
                9: "site_design_manage" in caps,
            }
            for page_index, visible in visibility.items():
                if page_index < len(self.pages):
                    self.pages[page_index][0].setVisible(visible)
        controls = getattr(self, "_permission_controls", {})
        for name, entry in controls.items():
            if isinstance(entry, tuple) and len(entry) == 2:
                capability, widget = entry
            else:
                widget, capability = entry, "members_read"
            widget.setVisible(capability in caps)
        if hasattr(self,"dashboard_orders_shortcut"):
            self.dashboard_orders_shortcut.setVisible(bool(caps.intersection({"orders_read","orders_manage"})))
        if hasattr(self,"marketing_tabs"):
            self.marketing_tabs.setTabVisible(0,"coupons_manage" in caps)
            self.marketing_tabs.setTabVisible(1,"promotions_manage" in caps)
            if "coupons_manage" in caps and "promotions_manage" not in caps: self.marketing_tabs.setCurrentIndex(0)
            elif "promotions_manage" in caps and "coupons_manage" not in caps: self.marketing_tabs.setCurrentIndex(1)
        if hasattr(self, "sales_tabs"):
            self.sales_tabs.setTabVisible(0, "products_manage" in caps)
            self.sales_tabs.setTabVisible(1, bool(caps.intersection({"orders_read", "orders_manage"})))
            self.order_update_button.setVisible("orders_manage" in caps)
            if self.sales_tabs.count()>2:
                self.sales_tabs.setTabVisible(2,"products_manage" in caps)
            if self.sales_tabs.count()>3:
                self.sales_tabs.setTabVisible(3,bool(caps.intersection({"orders_read","orders_manage"})))
            if self.sales_tabs.count()>4:
                self.sales_tabs.setTabVisible(4,bool(caps.intersection({"orders_read","orders_manage"})))
        if hasattr(self, "ops_tabs"):
            tab_caps = ["announcements_manage", "activity_logs_read", "error_logs_read", "activity_logs_read", "security_logs_read"]
            for index, capability in enumerate(tab_caps):
                if index < self.ops_tabs.count():
                    self.ops_tabs.setTabVisible(index, capability is None or capability in caps)
        if hasattr(self, "data_tools"):
            self.data_tools.setVisible("data_read" in caps or "data_restore" in caps)
            for widget_name in ("data_refresh_button", "data_export_selected_button", "data_export_all_button"):
                widget = getattr(self, widget_name, None)
                if widget:
                    widget.setVisible("data_read" in caps)
            restore_button = getattr(self, "data_restore_button", None)
            if restore_button:
                restore_button.setVisible("data_restore" in caps)
        if hasattr(self, "stack") and len(getattr(self, "pages", [])) >= 9:
            current = self.stack.currentIndex()
            if current in (2, 3, 4, 8, 9) and not self.pages[current][0].isVisible():
                self.go(1)
        label = "최고 관리자" if role == "super_admin" else "일반 관리자"
        if hasattr(self, "admin_role_status"):
            if info:
                self.admin_role_status.setText(f"권한: {label} · 메뉴는 부여된 권한에 따라 표시됩니다.")
            else:
                self.admin_role_status.setText("권한: 로그인 필요")
        if hasattr(self, "global_role_status"):
            if info:
                self.global_role_status.setText(f"권한: {label} · 서버 검증")
            else:
                self.global_role_status.setText("권한: 로그인 필요")

    def run_async(self, fn, callback):
        w=Worker(fn); self.workers.append(w)
        def completed(result,error):
            if error: self.capture_error(error)
            callback(result,error)
            if w in self.workers: self.workers.remove(w)
        w.done.connect(completed)
        w.start()
    def capture_error(self, message):
        if not self.store.admin_session().get("access_token"): return
        w=Worker(lambda:self.admin_users.report_error("manager",str(message)))
        self.workers.append(w)
        w.done.connect(lambda result,error: self.workers.remove(w) if w in self.workers else None)
        w.start()
    def log_line(self, text):
        self.log.append(text); self.status.setText(text)
    def sales_page(self):
        root=QWidget(); layout=QVBoxLayout(root)
        layout.addWidget(self.title_block("상품·외부 제작·주문 관리","상품 기획과 판매를 관리하고, 제작과 포장은 외부 업체가 담당하며 고객에게 직접 배송하는 구조입니다."))
        self.sales_tabs=QTabWidget()
        products=QWidget(); pl=QVBoxLayout(products)
        self.products_status=QLabel("상품 목록을 불러오세요."); pl.addWidget(self.products_status)
        self.inventory_alert_status=QLabel("재고 알림: 확인 전"); self.inventory_alert_status.setWordWrap(True); pl.addWidget(self.inventory_alert_status)
        product_filters=QHBoxLayout()
        self.product_search_input=QLineEdit()
        self.product_search_input.setPlaceholderText("상품 코드 · 상품명 · 카테고리 검색")
        self.product_search_input.textChanged.connect(self.render_products)
        self.product_status_filter=QComboBox()
        for label,value in [("전체 상품","all"),("판매 중","active"),("판매 중지","inactive"),("주문제작","made_to_order"),("재고 판매","stocked")]:
            self.product_status_filter.addItem(label,value)
        self.product_status_filter.currentIndexChanged.connect(self.render_products)
        product_filters.addWidget(self.product_search_input,2)
        product_filters.addWidget(self.product_status_filter,1)
        pl.addLayout(product_filters)
        self.inventory_filter=QCheckBox("품절·재고 부족 상품만 보기")
        self.inventory_filter.stateChanged.connect(self.render_products)
        pl.addWidget(self.inventory_filter)
        self.product_table=QTableWidget(0,11)
        self.product_table.setHorizontalHeaderLabels(["상품 코드","상품명","판매가","판매 방식","제작업체","제작 원가","예상 마진*","재고","판매 상태","상품 ID","카테고리"])
        self.product_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.product_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.product_table.setEditTriggers(QTableWidget.NoEditTriggers)
        pl.addWidget(self.product_table)
        pl.addWidget(QLabel("* 예상 마진 = 판매가 - 업체 제작 원가이며 결제 수수료·쿠폰·배송비는 제외한 단순 추정치입니다."))
        pl.addWidget(QLabel("상품 관리"))
        tools=QGridLayout(); tools.setHorizontalSpacing(8); tools.setVerticalSpacing(6)
        product_actions=[
            ("새 상품 등록",self.new_product,True),("선택 상품 수정",self.edit_product,False),("선택 상품 복제",self.duplicate_product,False),
            ("판매 중지",self.archive_product,False),("판매 재개",self.activate_product,False),("상품 변경 이력",self.show_product_history,False),
        ]
        for i,(label,handler,primary) in enumerate(product_actions):
            tools.addWidget(self.button(label,handler,primary),i//3,i%3)
        pl.addLayout(tools)
        pl.addWidget(QLabel("상품 데이터 가져오기·내보내기"))
        catalog_tools=QGridLayout(); catalog_tools.setHorizontalSpacing(8); catalog_tools.setVerticalSpacing(6)
        catalog_actions=[
            ("CSV 양식 저장",self.export_product_import_template),("CSV 상품 가져오기",self.import_product_catalog_csv),("상품 목록 CSV",self.export_product_catalog_csv),
            ("수익성 보고서 CSV",self.export_product_profitability_csv),("재고 알림 CSV",self.export_inventory_alerts),("상품 새로고침",self.load_products),
        ]
        for i,(label,handler) in enumerate(catalog_actions):
            catalog_tools.addWidget(self.button(label,handler),i//3,i%3)
        pl.addLayout(catalog_tools); self.sales_tabs.addTab(products,"상품·제작")
        orders=QWidget(); ol=QVBoxLayout(orders)
        self.orders_status=QLabel("주문 목록을 불러오세요."); ol.addWidget(self.orders_status)
        self.order_status_filter=QComboBox(); self.order_status_filter.addItem("전체 주문","")
        for key,label in [("pending_payment","결제 대기"),("paid","결제 완료"),("preparing","상품 준비"),("shipped","배송 중"),("delivered","배송 완료"),("cancelled","취소")]:
            self.order_status_filter.addItem(label,key)
        ol.addWidget(self.order_status_filter)
        self.order_status_filter.currentIndexChanged.connect(self.reset_order_page)
        order_filters=QHBoxLayout()
        self.order_search_input=QLineEdit()
        self.order_search_input.setPlaceholderText("주문번호 · 주문자 · 이메일 검색")
        self.order_search_input.returnPressed.connect(self.reset_order_page)
        self.order_from_date=QLineEdit(); self.order_from_date.setPlaceholderText("시작일 YYYY-MM-DD"); self.order_from_date.setMaximumWidth(150)
        self.order_to_date=QLineEdit(); self.order_to_date.setPlaceholderText("종료일 YYYY-MM-DD"); self.order_to_date.setMaximumWidth(150)
        order_filters.addWidget(self.order_search_input,2)
        order_filters.addWidget(self.order_from_date)
        order_filters.addWidget(self.order_to_date)
        order_filters.addWidget(self.button("검색 적용",self.reset_order_page,True))
        order_filters.addWidget(self.button("필터 초기화",self.clear_order_filters))
        ol.addLayout(order_filters)
        self.order_attention_status=QLabel("주문 주의 알림: 조회 전"); self.order_attention_status.setWordWrap(True); ol.addWidget(self.order_attention_status)
        self.order_table=QTableWidget(0,7)
        self.order_table.setHorizontalHeaderLabels(["주문 번호","주문일","주문자","이메일","상품","금액","상태"])
        self.order_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.order_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.order_table.setEditTriggers(QTableWidget.NoEditTriggers); ol.addWidget(self.order_table)
        ol.addWidget(QLabel("선택 주문 작업"))
        order_actions=QGridLayout(); order_actions.setHorizontalSpacing(8); order_actions.setVerticalSpacing(6)
        self.order_detail_button=self.button("주문 상세 정보",self.view_selected_order)
        self.order_track_button=self.button("선택 주문 배송 조회",self.track_selected_order)
        self.order_update_button=self.button("배송 상태 변경",self.update_selected_order,True)
        self.order_export_button=self.button("현재 페이지 CSV 내보내기",self.export_orders_page_csv)
        for i,button in enumerate((self.order_detail_button,self.order_track_button,self.order_update_button,self.order_export_button)):
            order_actions.addWidget(button,i//2,i%2)
        ol.addLayout(order_actions)
        order_paging=QHBoxLayout()
        self.order_page=1; self.order_total_pages=1
        self.order_page_status=QLabel("페이지 정보 대기 중")
        order_paging.addWidget(self.order_page_status); order_paging.addStretch()
        self.order_prev_button=self.button("이전 페이지",self.previous_order_page)
        self.order_next_button=self.button("다음 페이지",self.next_order_page)
        order_paging.addWidget(self.order_prev_button); order_paging.addWidget(self.order_next_button)
        order_paging.addWidget(self.button("주문 새로고침",self.load_orders))
        ol.addLayout(order_paging)
        self.sales_tabs.addTab(orders,"주문·배송")
        suppliers=QWidget(); spl=QVBoxLayout(suppliers)
        self.suppliers_status=QLabel("외부 제작업체를 등록하고 상품에 연결하세요."); spl.addWidget(self.suppliers_status)
        self.suppliers_table=QTableWidget(0,9)
        self.suppliers_table.setHorizontalHeaderLabels(["업체명","담당자","이메일","연락처","주문 방식","API 연동 단계","제작 기간","배송 기간","정산 조건"])
        self.suppliers_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.suppliers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.suppliers_table.setEditTriggers(QTableWidget.NoEditTriggers)
        spl.addWidget(self.suppliers_table)
        supplier_actions=QHBoxLayout()
        supplier_actions.addWidget(self.button("제작업체 등록",self.new_supplier,True))
        supplier_actions.addWidget(self.button("선택 업체 수정",self.edit_supplier))
        supplier_actions.addWidget(self.button("업체 새로고침",self.load_suppliers))
        spl.addLayout(supplier_actions)
        self.sales_tabs.addTab(suppliers,"제작업체")
        settlement=QWidget(); sl=QVBoxLayout(settlement)
        self.supplier_settlement_status=QLabel("제작업체별 지급 예정·실제 지급·미지급 내역을 조회하세요."); self.supplier_settlement_status.setWordWrap(True); sl.addWidget(self.supplier_settlement_status)
        sl.addWidget(QLabel("업체별 정산 현황"))
        self.supplier_settlement_table=QTableWidget(0,9)
        self.supplier_settlement_table.setHorizontalHeaderLabels(["제작업체","작업 수","주문 수","지급 예정","지급 완료","미지급 잔액","원가 미등록","연체 작업","연체 잔액"])
        self.supplier_settlement_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.supplier_settlement_table.setSelectionBehavior(QTableWidget.SelectRows); self.supplier_settlement_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.supplier_settlement_table.itemSelectionChanged.connect(self.filter_supplier_settlement_jobs)
        sl.addWidget(self.supplier_settlement_table)
        sl.addWidget(QLabel("선택 업체 제작 작업별 정산"))
        self.supplier_settlement_jobs_table=QTableWidget(0,11)
        self.supplier_settlement_jobs_table.setHorizontalHeaderLabels(["주문번호","상품","수량","상태","개당 원가","지급 예정","지급 완료","미지급","발주일","지급 기한","연체 일수"])
        self.supplier_settlement_jobs_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.supplier_settlement_jobs_table.setSelectionBehavior(QTableWidget.SelectRows); self.supplier_settlement_jobs_table.setEditTriggers(QTableWidget.NoEditTriggers)
        sl.addWidget(self.supplier_settlement_jobs_table)
        sl.addWidget(QLabel("선택 업체 실제 지급 이력"))
        self.supplier_payments_table=QTableWidget(0,7)
        self.supplier_payments_table.setHorizontalHeaderLabels(["지급일","주문번호","상품","지급액","거래/이체 참조","메모","기록 관리자"])
        self.supplier_payments_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.supplier_payments_table.setEditTriggers(QTableWidget.NoEditTriggers); sl.addWidget(self.supplier_payments_table)
        sl.addWidget(QLabel("월별 업체 정산 흐름"))
        self.supplier_monthly_table=QTableWidget(0,7)
        self.supplier_monthly_table.setHorizontalHeaderLabels(["발주 접수 월","제작업체","신규 지급 예정","해당 월 실제 지급","해당 월 작업 미지급","연체 잔액","작업 수"])
        self.supplier_monthly_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.supplier_monthly_table.setEditTriggers(QTableWidget.NoEditTriggers)
        sl.addWidget(self.supplier_monthly_table)
        settlement_actions=QHBoxLayout()
        settlement_actions.addWidget(self.button("정산 현황 새로고침",self.load_supplier_settlements,True))
        settlement_actions.addWidget(self.button("선택 작업 지급 내역 등록",self.record_selected_supplier_payment))
        settlement_actions.addWidget(self.button("정산 보고서 CSV",self.export_supplier_settlement_csv))
        sl.addLayout(settlement_actions)
        self.sales_tabs.addTab(settlement,"업체 정산")
        fulfillment=QWidget(); fl=QVBoxLayout(fulfillment)
        self.fulfillment_status=QLabel("결제 완료 후 제작업체 발주 대기 작업이 여기에 표시됩니다."); fl.addWidget(self.fulfillment_status)
        self.fulfillment_table=QTableWidget(0,10)
        self.fulfillment_table.setHorizontalHeaderLabels(["주문번호","상품","수량","제작업체","제작 상태","예상 도착","예상 제작 원가","업체 주문번호","택배사","운송장"])
        self.fulfillment_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.fulfillment_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.fulfillment_table.setEditTriggers(QTableWidget.NoEditTriggers)
        fl.addWidget(self.fulfillment_table)
        fulfillment_actions=QHBoxLayout()
        fulfillment_actions.addWidget(self.button("선택 작업 상태 변경",self.update_selected_fulfillment,True))
        fulfillment_actions.addWidget(self.button("선택 작업 이력",self.show_fulfillment_history))
        fulfillment_actions.addWidget(self.button("선택 발주서 CSV",self.export_selected_fulfillment))
        fulfillment_actions.addWidget(self.button("업체별 대기 주문 일괄 CSV",self.export_supplier_batch_orders))
        fulfillment_actions.addWidget(self.button("제작 작업 새로고침",self.load_fulfillment_jobs))
        fl.addLayout(fulfillment_actions)
        self.sales_tabs.addTab(fulfillment,"제작·직배송")
        stats=QWidget(); st=QVBoxLayout(stats)
        self.sales_summary_status=QLabel("기간을 선택하고 매출 통계를 조회하세요."); st.addWidget(self.sales_summary_status)
        sales_filters=QHBoxLayout()
        self.sales_from_date=QLineEdit(); self.sales_from_date.setPlaceholderText("시작일 YYYY-MM-DD")
        self.sales_to_date=QLineEdit(); self.sales_to_date.setPlaceholderText("종료일 YYYY-MM-DD")
        sales_filters.addWidget(self.sales_from_date); sales_filters.addWidget(self.sales_to_date)
        sales_filters.addWidget(self.button("매출 통계 조회",self.load_sales_summary,True)); st.addLayout(sales_filters)
        self.sales_totals_label=QLabel("확정 매출 0원 · 주문 0건 · 평균 0원"); self.sales_totals_label.setWordWrap(True); st.addWidget(self.sales_totals_label)
        self.sales_profit_label=QLabel("잠정 수익성: 집계 전"); self.sales_profit_label.setWordWrap(True); st.addWidget(self.sales_profit_label)
        self.sales_expense_label=QLabel("배송·결제·기타 비용: 집계 전"); self.sales_expense_label.setWordWrap(True); st.addWidget(self.sales_expense_label)
        st.addWidget(QLabel("주문별 실제 비용 관리 (주문을 선택한 뒤 비용을 등록하거나 수정하세요)"))
        self.sales_orders_table=QTableWidget(0,7); self.sales_orders_table.setHorizontalHeaderLabels(["주문번호","주문일","주문자","실제 배송비","결제 수수료","기타 비용","비용 등록 상태"])
        self.sales_orders_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.sales_orders_table.setSelectionBehavior(QTableWidget.SelectRows); self.sales_orders_table.setEditTriggers(QTableWidget.NoEditTriggers); st.addWidget(self.sales_orders_table)
        st.addWidget(self.button("선택 주문 비용 등록·수정",self.edit_selected_order_expenses,True))
        st.addWidget(QLabel("월별 정산 요약"))
        self.sales_monthly_table=QTableWidget(0,10); self.sales_monthly_table.setHorizontalHeaderLabels(["월","주문","매출","제작원가 등록분","배송비","결제 수수료","기타 비용","잠정 잔여액","비용 미등록","원가 미확인"])
        self.sales_monthly_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents); self.sales_monthly_table.setEditTriggers(QTableWidget.NoEditTriggers); st.addWidget(self.sales_monthly_table)
        charts=QHBoxLayout()
        self.sales_daily_chart=MiniBarChart("일자별 매출 추이")
        self.sales_product_chart=MiniBarChart("상품별 판매 수량 TOP 12")
        charts.addWidget(self.sales_daily_chart); charts.addWidget(self.sales_product_chart); st.addLayout(charts)
        stats_actions=QHBoxLayout()
        stats_actions.addWidget(self.button("매출 통계 CSV 내보내기",self.export_sales_summary))
        stats_actions.addWidget(self.button("재구매 분석",self.show_repeat_purchase_summary))
        stats_actions.addWidget(self.button("재구매 분석 CSV",self.export_repeat_purchase_summary))
        stats_actions.addWidget(self.button("최근 30일",self.set_sales_last_30_days)); st.addLayout(stats_actions)
        st.addWidget(QLabel("상품별 판매 현황"))
        self.sales_product_table=QTableWidget(0,4); self.sales_product_table.setHorizontalHeaderLabels(["상품명","상품 코드","판매 수량","상품 매출"])
        self.sales_product_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.sales_product_table.setEditTriggers(QTableWidget.NoEditTriggers); st.addWidget(self.sales_product_table)
        st.addWidget(QLabel("일자별 주문 현황"))
        self.sales_daily_table=QTableWidget(0,3); self.sales_daily_table.setHorizontalHeaderLabels(["날짜","주문 건수","주문 매출"])
        self.sales_daily_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.sales_daily_table.setEditTriggers(QTableWidget.NoEditTriggers); st.addWidget(self.sales_daily_table)
        self.sales_tabs.addTab(stats,"매출 통계")
        layout.addWidget(self.sales_tabs)
        self._products=[]; self._orders=[]; self._suppliers=[]; self._fulfillment_jobs=[]
        self.apply_admin_permissions(getattr(self,"admin_info",{}))
        return root


    def load_suppliers(self):
        if not self.require_ops_login(self.suppliers_status): return
        def done(rows,error):
            if error: self.suppliers_status.setText("제작업체 조회 실패: "+str(error)); return
            self._suppliers=rows or []
            self.suppliers_table.setRowCount(len(self._suppliers))
            for i,item in enumerate(self._suppliers):
                integration_labels={"not_started":"미신청","applied":"승인 대기","approved_dev":"개발 API 승인","mapping":"상품·옵션 매핑","test_passed":"테스트 완료","production_approved":"운영 승인"}
                values=[item.get("name",""),item.get("contact_name",""),item.get("email",""),item.get("phone",""),
                        item.get("order_method","manual"),integration_labels.get(item.get("integration_status","not_started"),"미신청"),
                        f"{int(item.get('production_lead_days',0))}일",
                        f"{int(item.get('shipping_lead_days',0))}일",f"{int(item.get('settlement_terms_days',0))}일" if int(item.get("settlement_terms_days",0))>0 else "미설정"]
                for j,value in enumerate(values): self.suppliers_table.setItem(i,j,QTableWidgetItem(str(value)))
            self.suppliers_status.setText(f"등록 제작업체 {len(self._suppliers)}개 · 상품 편집에서 업체를 연결할 수 있습니다.")
            self.render_products()
        self.run_async(self.admin_users.list_suppliers,done)

    def selected_supplier(self):
        row=self.suppliers_table.currentRow()
        return self._suppliers[row] if 0<=row<len(self._suppliers) else None

    def supplier_prompt(self,supplier=None):
        supplier=supplier or {}
        name,ok=QInputDialog.getText(self,"제작업체 정보","업체명",text=str(supplier.get("name","")))
        if not ok or not name.strip(): return
        contact,ok=QInputDialog.getText(self,"제작업체 정보","담당자명",text=str(supplier.get("contact_name","")))
        if not ok: return
        email,ok=QInputDialog.getText(self,"제작업체 정보","이메일",text=str(supplier.get("email","")))
        if not ok: return
        phone,ok=QInputDialog.getText(self,"제작업체 정보","연락처",text=str(supplier.get("phone","")))
        if not ok: return
        website,ok=QInputDialog.getText(self,"제작업체 정보","업체 웹사이트 (https://)",text=str(supplier.get("website","")))
        if not ok: return
        methods=["manual","email","portal","api"]
        labels=["수동 발주","이메일 발주","업체 주문 페이지","API 자동 연동"]
        current=methods.index(supplier.get("order_method","manual")) if supplier.get("order_method","manual") in methods else 0
        method_label,ok=QInputDialog.getItem(self,"발주 방식","현재 연결 수준에 맞게 선택하세요. API는 실제 연동 개발 후 사용합니다.",labels,current,False)
        if not ok: return
        integration_methods=["not_started","applied","approved_dev","mapping","test_passed","production_approved"]
        integration_labels=["미신청","승인 대기","개발 API 승인","상품·옵션 매핑","테스트 완료","운영 승인"]
        current_integration=integration_methods.index(supplier.get("integration_status","not_started")) if supplier.get("integration_status","not_started") in integration_methods else 0
        integration_label,ok=QInputDialog.getItem(self,"외부 API 연동 단계","업체의 실제 승인·테스트 진행 상황만 선택하세요. 운영 승인은 POD SHOP의 최종 승인 후에만 설정합니다.",integration_labels,current_integration,False)
        if not ok: return
        production,ok=QInputDialog.getInt(self,"제작업체 정보","평균 제작 기간 (일)",int(supplier.get("production_lead_days",5)),0,365)
        if not ok: return
        shipping,ok=QInputDialog.getInt(self,"제작업체 정보","평균 배송 기간 (일)",int(supplier.get("shipping_lead_days",3)),0,90)
        if not ok: return
        settlement_terms,ok=QInputDialog.getInt(self,"제작업체 정산 조건","업체 발주 접수일 기준 지급 기한 (일) · 0은 미설정",int(supplier.get("settlement_terms_days",0)),0,365)
        if not ok: return
        notes,ok=QInputDialog.getMultiLineText(self,"제작업체 정보","메모 / API 연결 관련 참고",str(supplier.get("notes","")))
        if not ok: return
        payload={"name":name.strip(),"contact_name":contact.strip(),"email":email.strip(),"phone":phone.strip(),
                 "website":website.strip(),"order_method":methods[labels.index(method_label)],
                 "production_lead_days":production,"shipping_lead_days":shipping,"settlement_terms_days":settlement_terms,
                 "integration_status":integration_methods[integration_labels.index(integration_label)],"notes":notes,
                 "is_active":bool(supplier.get("is_active",True))}
        if supplier.get("id"): payload["id"]=supplier["id"]
        self.run_async(lambda:self.admin_users.save_supplier(payload),
                       lambda result,error: QMessageBox.warning(self,"업체 저장 실패",str(error)) if error else self.load_suppliers())

    def new_supplier(self): self.supplier_prompt()
    def edit_supplier(self):
        supplier=self.selected_supplier()
        if not supplier: QMessageBox.information(self,"업체 선택","수정할 제작업체를 선택해 주세요."); return
        self.supplier_prompt(supplier)

    def load_supplier_settlements(self):
        if not self.require_ops_login(self.supplier_settlement_status): return
        self.supplier_settlement_status.setText("업체별 정산 현황을 조회하고 있습니다...")
        def done(result,error):
            if error:
                self.supplier_settlement_status.setText("업체 정산 조회 실패: "+str(error)); return
            self._supplier_settlement_data=result or {"suppliers":[],"jobs":[],"payments":[]}
            suppliers=self._supplier_settlement_data.get("suppliers",[])
            self.supplier_settlement_table.setRowCount(len(suppliers))
            for row,item in enumerate(suppliers):
                values=[item.get("supplier_name",""),f"{int(item.get('job_count',0)):,}건",f"{int(item.get('order_count',0)):,}건",
                    f"{int(item.get('payable_krw',0)):,}원",f"{int(item.get('paid_krw',0)):,}원",
                    f"{int(item.get('unpaid_krw',0)):,}원",f"{int(item.get('missing_cost_jobs',0)):,}건",f"{int(item.get('overdue_jobs',0)):,}건",f"{int(item.get('overdue_krw',0)):,}원"]
                for col,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    if col==0: cell.setData(Qt.UserRole,item)
                    self.supplier_settlement_table.setItem(row,col,cell)
            payable=sum(int(x.get("payable_krw",0) or 0) for x in suppliers)
            paid=sum(int(x.get("paid_krw",0) or 0) for x in suppliers)
            unpaid=sum(int(x.get("unpaid_krw",0) or 0) for x in suppliers)
            overdue=sum(int(x.get("overdue_krw",0) or 0) for x in suppliers)
            warnings=[]
            if self._supplier_settlement_data.get("jobs_limited"): warnings.append("제작 작업 최근 1,000건 제한")
            if self._supplier_settlement_data.get("payments_limited"): warnings.append("지급 이력 최근 2,000건 제한")
            suffix=(" · "+" / ".join(warnings)) if warnings else ""
            self.supplier_settlement_status.setText(
                f"업체 {len(suppliers)}개 · 지급 예정 {payable:,}원 · 실제 지급 기록 {paid:,}원 · 미지급 잔액 {unpaid:,}원 · 연체 잔액 {overdue:,}원\n"
                "※ 실제 송금 후 기록하는 장부이며 자동 송금하지 않습니다. 원가 미등록 작업은 지급 예정액에서 제외됩니다."+suffix)
            if suppliers: self.supplier_settlement_table.selectRow(0)
            else: self.filter_supplier_settlement_jobs()
        self.run_async(self.admin_users.get_supplier_settlement_summary,done)

    def filter_supplier_settlement_jobs(self):
        data=getattr(self,"_supplier_settlement_data",{}) or {}
        row=self.supplier_settlement_table.currentRow()
        selected_item=self.supplier_settlement_table.item(row,0) if row>=0 else None
        selected=selected_item.data(Qt.UserRole) if selected_item else None
        supplier_id=selected.get("supplier_id") if isinstance(selected,dict) else None
        jobs=[x for x in data.get("jobs",[]) if not supplier_id or x.get("supplier_id")==supplier_id]
        self.supplier_settlement_jobs_table.setRowCount(len(jobs))
        for row,item in enumerate(jobs):
            values=[item.get("order_number",""),item.get("product_name",""),f"{int(item.get('quantity',0)):,}개",
                item.get("status",""),f"{int(item.get('supplier_unit_cost_krw',0)):,}원" if item.get("cost_registered") else "미등록",
                f"{int(item.get('payable_krw',0)):,}원" if item.get("cost_registered") else "확인 필요",
                f"{int(item.get('paid_krw',0)):,}원",f"{int(item.get('unpaid_krw',0)):,}원",str(item.get("submitted_at") or item.get("created_at") or "")[:10],str(item.get("due_date") or "미설정"),f"{int(item.get('days_overdue',0)):,}일" if item.get("days_overdue") else "-"]
            for col,value in enumerate(values):
                cell=QTableWidgetItem(str(value))
                if col==0: cell.setData(Qt.UserRole,item)
                self.supplier_settlement_jobs_table.setItem(row,col,cell)
        payments=[x for x in data.get("payments",[]) if not supplier_id or x.get("supplier_id")==supplier_id]
        self.supplier_payments_table.setRowCount(len(payments))
        for row,item in enumerate(payments):
            values=[item.get("paid_at",""),item.get("order_number",""),item.get("product_name",""),
                f"{int(item.get('amount_krw',0)):,}원",item.get("payment_reference",""),item.get("note",""),item.get("actor_email","")]
            for col,value in enumerate(values): self.supplier_payments_table.setItem(row,col,QTableWidgetItem(str(value)))
        monthly=[x for x in data.get("monthly",[]) if not supplier_id or x.get("supplier_id")==supplier_id]
        self.supplier_monthly_table.setRowCount(len(monthly))
        for row,item in enumerate(monthly):
            values=[item.get("month",""),item.get("supplier_name",""),f"{int(item.get('payable_krw',0)):,}원",
                f"{int(item.get('paid_krw',0)):,}원",f"{int(item.get('unpaid_krw',0)):,}원",
                f"{int(item.get('overdue_krw',0)):,}원",f"{int(item.get('job_count',0)):,}건"]
            for col,value in enumerate(values): self.supplier_monthly_table.setItem(row,col,QTableWidgetItem(str(value)))

    def selected_supplier_settlement_job(self):
        row=self.supplier_settlement_jobs_table.currentRow()
        item=self.supplier_settlement_jobs_table.item(row,0) if row>=0 else None
        value=item.data(Qt.UserRole) if item else None
        return value if isinstance(value,dict) else None

    def record_selected_supplier_payment(self):
        job=self.selected_supplier_settlement_job()
        if not job:
            QMessageBox.information(self,"제작 작업 선택","지급 내역을 기록할 작업을 먼저 선택해 주세요."); return
        if not job.get("cost_registered") or int(job.get("unpaid_krw",0) or 0)<=0:
            QMessageBox.information(self,"지급 등록 불가","등록된 제작 원가가 없거나 미지급 잔액이 없습니다."); return
        if job.get("status") not in {"submitted","accepted","producing","ready_to_ship","shipped","delivered"} and not (job.get("status")=="issue" and job.get("submitted_at")):
            QMessageBox.information(self,"지급 등록 불가","업체 발주가 접수된 작업만 지급 기록을 남길 수 있습니다."); return
        remaining=int(job.get("unpaid_krw",0))
        amount,ok=QInputDialog.getInt(self,"실제 지급 내역 등록",
            f"{job.get('supplier_name')} · {job.get('product_name')}\n미지급 잔액 {remaining:,}원\n이미 송금 완료한 금액을 입력하세요.",remaining,1,remaining)
        if not ok:return
        paid_at,ok=QInputDialog.getText(self,"실제 지급 내역 등록","실제 지급일 (YYYY-MM-DD)",text=datetime.now().date().isoformat())
        if not ok:return
        reference,ok=QInputDialog.getText(self,"실제 지급 내역 등록","거래번호 / 이체 메모 (선택)")
        if not ok:return
        note,ok=QInputDialog.getText(self,"실제 지급 내역 등록","메모 (선택)")
        if not ok:return
        if QMessageBox.question(self,"실제 지급 완료 확인",
            f"{amount:,}원을 이미 업체에 송금했나요?\n이 기능은 송금하지 않고 완료된 송금 내역만 기록합니다.")!=QMessageBox.Yes:return
        def done(result,error):
            if error: QMessageBox.warning(self,"지급 내역 저장 실패",str(error)); return
            QMessageBox.information(self,"저장 완료","실제 지급 내역을 기록했습니다.")
            self.load_supplier_settlements()
        self.run_async(lambda:self.admin_users.record_supplier_payment(job.get("id"),amount,paid_at.strip(),reference.strip(),note.strip()),done)

    def export_supplier_settlement_csv(self):
        data=getattr(self,"_supplier_settlement_data",{}) or {}
        if not data.get("suppliers") and not data.get("jobs"):
            QMessageBox.information(self,"정산 보고서","먼저 업체 정산 현황을 조회해 주세요."); return
        path,_=QFileDialog.getSaveFileName(self,"제작업체 정산 보고서 저장","MOAMOA_제작업체_정산.csv","CSV 파일 (*.csv)")
        if not path:return
        if not path.lower().endswith(".csv"):path+=".csv"
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as handle:
                csv.writer(handle).writerows(build_supplier_settlement_export_rows(data))
            QMessageBox.information(self,"내보내기 완료",f"업체 {len(data.get('suppliers',[]))}개 정산 보고서를 저장했습니다.\n{path}")
        except Exception as exc:
            QMessageBox.critical(self,"내보내기 실패",str(exc))

    def load_fulfillment_jobs(self):
        if not self.require_ops_login(self.fulfillment_status): return
        if not getattr(self,"_suppliers",[]): self.load_suppliers()
        def done(rows,error):
            if error: self.fulfillment_status.setText("제작 작업 조회 실패: "+str(error)); return
            self._fulfillment_jobs=rows or []
            self.fulfillment_table.setRowCount(len(self._fulfillment_jobs))
            labels={"needs_supplier":"업체 미지정","awaiting_supplier":"발주 대기","submitted":"업체 발주 완료","accepted":"업체 접수","producing":"제작 중","ready_to_ship":"출고 준비","shipped":"업체 출고","delivered":"배송 완료","issue":"문제 발생","cancelled":"취소"}
            for i,item in enumerate(self._fulfillment_jobs):
                supplier=item.get("moamoa_suppliers") or {}
                order=item.get("moamoa_orders") or {}
                expected="미정"
                try:
                    created=datetime.fromisoformat(str(item.get("created_at","")).replace("Z","+00:00"))
                    lead_days=int(supplier.get("production_lead_days",5) or 0)+int(supplier.get("shipping_lead_days",3) or 0)
                    expected_date=(created+timedelta(days=lead_days)).date()
                    expected=expected_date.isoformat()
                    if expected_date<datetime.now().date() and item.get("status") not in ("delivered","cancelled"):
                        expected="지연 · "+expected
                except (TypeError,ValueError,OverflowError):
                    pass
                quantity=max(0,int(item.get("quantity",0) or 0))
                unit_cost=max(0,int(item.get("supplier_unit_cost_krw",0) or 0))
                estimated_cost=unit_cost*quantity
                values=[order.get("order_number","-"),item.get("product_name",""),f"{quantity}개",
                        supplier.get("name","업체 미지정"),labels.get(item.get("status"),item.get("status","")),expected,
                        f"{estimated_cost:,}원" if unit_cost else "미등록",
                        item.get("supplier_order_reference",""),item.get("tracking_company",""),item.get("tracking_number","")]
                for j,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    if j==6 and unit_cost:
                        cell.setToolTip(f"개당 예상 원가 {unit_cost:,}원 × {quantity}개")
                    self.fulfillment_table.setItem(i,j,cell)
            waiting=sum(1 for item in self._fulfillment_jobs if item.get("status") in ("needs_supplier","awaiting_supplier"))
            issues=sum(1 for item in self._fulfillment_jobs if item.get("status")=="issue")
            late=0
            today=datetime.now().date()
            for item in self._fulfillment_jobs:
                if item.get("status") in ("delivered","cancelled","issue") or not item.get("created_at"):
                    continue
                supplier=item.get("moamoa_suppliers") or {}
                try:
                    created=datetime.fromisoformat(str(item.get("created_at","")).replace("Z","+00:00"))
                    lead_days=max(0,int(supplier.get("production_lead_days",5) or 0))+max(0,int(supplier.get("shipping_lead_days",3) or 0))
                    if (created+timedelta(days=lead_days)).date()<today:
                        late+=1
                except (TypeError,ValueError,OverflowError):
                    continue
            total_cost=sum(max(0,int(item.get("supplier_unit_cost_krw",0) or 0))*max(0,int(item.get("quantity",0) or 0)) for item in self._fulfillment_jobs)
            self.fulfillment_status.setText(
                f"제작 작업 {len(self._fulfillment_jobs)}건 · 발주 대기 {waiting}건 · 일정 지연 {late}건 · 문제 발생 {issues}건 · 등록된 예상 제작 원가 합계 {total_cost:,}원"
            )
        self.run_async(self.admin_users.list_fulfillment_jobs,done)

    def selected_fulfillment_job(self):
        row=self.fulfillment_table.currentRow()
        return self._fulfillment_jobs[row] if 0<=row<len(self._fulfillment_jobs) else None

    def show_fulfillment_history(self):
        job=self.selected_fulfillment_job()
        if not job: QMessageBox.information(self,"작업 선택","이력을 확인할 제작 작업을 선택해 주세요."); return
        def done(rows,error):
            if error: QMessageBox.warning(self,"제작·배송 이력",str(error)); return
            dialog=QDialog(self); dialog.setWindowTitle("제작·배송 이력 · "+str(job.get("product_name",""))); dialog.resize(760,440)
            layout=QVBoxLayout(dialog); table=QTableWidget(0,4)
            table.setHorizontalHeaderLabels(["기록 일시","상태","내용","관리자"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            labels={"queued":"발주 대기 생성","awaiting_supplier":"업체 발주 대기","submitted":"업체 발주 완료",
                    "accepted":"업체 접수","producing":"제작 중","ready_to_ship":"출고 준비",
                    "shipped":"업체 출고","delivered":"배송 완료","issue":"문제 발생","cancelled":"취소"}
            rows=rows or []; table.setRowCount(len(rows))
            for i,item in enumerate(rows):
                metadata=item.get("metadata") or {}
                values=[str(item.get("created_at",""))[:19],labels.get(item.get("event_type"),item.get("event_type","")),
                        item.get("message",""),metadata.get("actor_email","시스템")]
                for j,value in enumerate(values): table.setItem(i,j,QTableWidgetItem(str(value)))
            layout.addWidget(table)
            if not rows: layout.addWidget(QLabel("기록된 작업 이력이 없습니다."))
            close=QPushButton("닫기"); close.clicked.connect(dialog.accept); layout.addWidget(close)
            dialog.exec()
        self.run_async(lambda:self.admin_users.list_fulfillment_events(job["id"]),done)

    def update_selected_fulfillment(self):
        job=self.selected_fulfillment_job()
        if not job: QMessageBox.information(self,"작업 선택","상태를 변경할 제작 작업을 선택해 주세요."); return
        transitions={"needs_supplier":["awaiting_supplier","cancelled"],"awaiting_supplier":["submitted","issue","cancelled"],
                     "submitted":["accepted","issue","cancelled"],"accepted":["producing","issue","cancelled"],
                     "producing":["ready_to_ship","issue"],"ready_to_ship":["shipped","issue"],"shipped":["delivered","issue"],
                     "issue":["awaiting_supplier","submitted","accepted","producing","ready_to_ship","shipped","cancelled"]}
        choices=transitions.get(job.get("status"),[])
        if not choices: QMessageBox.information(self,"상태 변경","현재 상태에서 변경 가능한 작업이 없습니다."); return
        supplier_id=None
        labels={"awaiting_supplier":"업체 발주 대기","submitted":"업체 발주 완료 (직접 발주 후 기록)","accepted":"업체 접수","producing":"제작 중","ready_to_ship":"출고 준비","shipped":"업체 출고","delivered":"배송 완료","issue":"문제 발생","cancelled":"취소"}
        display_choices=[labels.get(value,value) for value in choices]
        selected_label,ok=QInputDialog.getItem(self,"제작·직배송 상태","변경할 상태",display_choices,0,False)
        if not ok: return
        selected=choices[display_choices.index(selected_label)]
        if job.get("status")=="needs_supplier" and selected=="awaiting_supplier":
            active_suppliers=[item for item in getattr(self,"_suppliers",[]) if item.get("is_active",True)]
            if not active_suppliers:
                QMessageBox.information(self,"제작업체 지정","먼저 제작업체 탭에서 업체를 등록하고 새로고침해 주세요."); return
            supplier_names=[str(item.get("name","업체")) for item in active_suppliers]
            supplier_name,ok=QInputDialog.getItem(self,"제작업체 지정","이 주문을 제작할 업체를 선택하세요.",supplier_names,0,False)
            if not ok: return
            supplier_id=next((item.get("id") for item in active_suppliers if item.get("name")==supplier_name),None)
        reference,ok=QInputDialog.getText(self,"업체 주문 정보","업체 주문번호 (없으면 비워두기)",text=str(job.get("supplier_order_reference","")))
        if not ok: return
        carrier=str(job.get("tracking_company","")); tracking=str(job.get("tracking_number",""))
        if selected=="shipped":
            carrier,ok=QInputDialog.getText(self,"업체 출고 정보","택배사",text=carrier or "CJ대한통운")
            if not ok: return
            tracking,ok=QInputDialog.getText(self,"업체 출고 정보","운송장 번호",text=tracking)
            if not ok: return
            normalized="".join(ch for ch in tracking if ch.isalnum())
            if not carrier.strip() or not 6<=len(normalized)<=40:
                QMessageBox.warning(self,"배송 정보 확인","택배사와 6~40자리 운송장 번호를 확인해 주세요."); return
        note,ok=QInputDialog.getText(self,"작업 메모","업체 전달 / 상태 변경 메모")
        if not ok: return
        self.run_async(lambda:self.admin_users.update_fulfillment_job(job["id"],selected,reference,carrier,tracking,note,supplier_id),
                       lambda result,error: self.load_fulfillment_jobs() if not error else QMessageBox.warning(self,"작업 변경 실패",str(error)))

    def export_selected_fulfillment(self):
        job=self.selected_fulfillment_job()
        if not job: QMessageBox.information(self,"작업 선택","업체 발주서를 만들 작업을 선택해 주세요."); return
        order=job.get("moamoa_orders") or {}
        supplier=job.get("moamoa_suppliers") or {}
        if not order:
            QMessageBox.warning(self,"발주서 생성","주문 배송 정보를 확인할 수 없어 발주서를 만들 수 없습니다."); return
        if QMessageBox.question(self,"외부 업체 발주서","선택한 주문의 고객 이름·연락처·배송 주소가 포함된 CSV를 저장합니다.\\n해당 제작업체에만 안전하게 전달해 주세요. 계속할까요?")!=QMessageBox.Yes: return
        path,_=QFileDialog.getSaveFileName(self,"제작업체 발주서 저장",f"MOAMOA_supplier_order_{order.get('order_number','')}.csv","CSV 파일 (*.csv)")
        if not path: return
        address=" ".join(str(order.get(key) or "").strip() for key in ("shipping_postcode","shipping_address","shipping_address_detail")).strip()
        rows=[
            ["항목","내용"],["제작업체",supplier.get("name","")],["주문번호",order.get("order_number","")],
            ["상품명",job.get("product_name","")],["업체 상품 코드",job.get("supplier_sku","")],
            ["수량",job.get("quantity",1)],["수령인",order.get("customer_name","")],
            ["연락처",order.get("customer_phone","")],["배송 주소",address],["요청 메모",""],
        ]
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file: csv.writer(file).writerows(rows)
            QMessageBox.information(self,"발주서 저장 완료","제작업체 전달용 CSV를 저장했습니다. 실제 발주 전 고객 주소와 수량을 확인해 주세요.")
        except Exception as exc: QMessageBox.warning(self,"발주서 저장 실패",str(exc))


    def export_supplier_batch_orders(self):
        job=self.selected_fulfillment_job()
        if not job or not job.get("supplier_id"):
            QMessageBox.information(self,"제작업체 선택","제작업체가 연결된 작업을 선택해 주세요."); return
        supplier_id=job.get("supplier_id")
        supplier=job.get("moamoa_suppliers") or {}
        pending=[item for item in self._fulfillment_jobs
                 if item.get("supplier_id")==supplier_id and item.get("status") in ("needs_supplier","awaiting_supplier")]
        if not pending:
            QMessageBox.information(self,"발주 대기","선택한 업체에 발주할 대기 주문이 없습니다."); return
        if QMessageBox.question(self,"업체별 일괄 발주서",
            f"{supplier.get('name','선택 업체')}의 발주 대기 {len(pending)}건을 CSV로 저장합니다.\\n고객 이름·연락처·주소가 포함되므로 해당 업체에만 안전하게 전달해 주세요. 계속할까요?")!=QMessageBox.Yes: return
        path,_=QFileDialog.getSaveFileName(self,"업체별 발주 대기 CSV 저장",
            f"MOAMOA_supplier_batch_{supplier.get('name','supplier')}.csv","CSV 파일 (*.csv)")
        if not path: return
        rows=[["업체명","주문번호","상품명","업체 상품 코드","수량","수령인","연락처","우편번호","배송 주소","주문 메모"]]
        for item in pending:
            order=item.get("moamoa_orders") or {}
            address=" ".join(str(order.get(key) or "").strip() for key in ("shipping_address","shipping_address_detail")).strip()
            rows.append([supplier.get("name",""),order.get("order_number",""),item.get("product_name",""),
                item.get("supplier_sku",""),item.get("quantity",1),order.get("customer_name",""),
                order.get("customer_phone",""),order.get("shipping_postcode",""),address,""])
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file: csv.writer(file).writerows(rows)
            QMessageBox.information(self,"일괄 발주서 저장 완료",
                f"{len(pending)}건의 업체별 발주서를 저장했습니다. 실제 발주 후 각 주문의 상태를 '업체 발주 완료'로 변경해 주세요.")
        except Exception as exc: QMessageBox.warning(self,"발주서 저장 실패",str(exc))

    def load_sales_summary(self):
        if not self.require_ops_login(self.sales_summary_status): return
        from_date=self.sales_from_date.text().strip(); to_date=self.sales_to_date.text().strip()
        self.sales_summary_status.setText("매출 통계를 집계하는 중...")
        def done(result,error):
            if error: self.sales_summary_status.setText("매출 통계 조회 실패: "+str(error)); return
            self.sales_totals_label.setText(f"확정 주문 매출 {int(result.get('total_sales',0)):,}원 · 주문 {int(result.get('order_count',0)):,}건 · 평균 주문액 {int(result.get('average_order',0)):,}원")
            margin=result.get("provisional_gross_margin_pct")
            margin_text=f"{float(margin):.1f}%" if margin is not None else "산출 불가"
            self.sales_profit_label.setText(
                f"잠정 매출총이익 {int(result.get('provisional_gross_profit',0)):,}원 · 제작원가 등록분 {int(result.get('supplier_cost_known',0)):,}원 · 잠정 이익률 {margin_text}\n"
                f"할인 {int(result.get('total_discount',0)):,}원 · 원가 미등록 작업 {int(result.get('missing_cost_jobs',0)):,}건 · 제작 작업 미연결 주문 {int(result.get('orders_without_fulfillment',0)):,}건\n"
                "※ 제작원가 등록분만 반영한 잠정치입니다. 배송비·PG 수수료·세금·기타 운영비는 미반영이며, 미등록 원가는 0원으로 간주하지 않습니다."
            )
            remaining=int(result.get("provisional_remaining_after_recorded_costs",0))
            remaining_margin=result.get("provisional_remaining_margin_pct")
            remaining_margin_text=f"{float(remaining_margin):.1f}%" if remaining_margin is not None else "산출 불가"
            self.sales_expense_label.setText(
                f"등록된 배송비 {int(result.get('recorded_shipping_cost',0)):,}원 · 결제 수수료 {int(result.get('recorded_payment_fees',0)):,}원 · 기타 비용 {int(result.get('recorded_other_costs',0)):,}원\n"
                f"등록 비용 차감 후 잠정 잔여액 {remaining:,}원 · 잠정 잔여율 {remaining_margin_text} · 비용 미등록 주문 {int(result.get('orders_without_expenses',0)):,}건\n"
                "※ 실제 등록된 비용만 차감한 값이며, 미등록 비용은 0원으로 확정한 것이 아닙니다. 주문별 상세 표시는 최대 500건입니다."
            )
            expense_orders=result.get("orders",[])
            self.sales_orders_table.setRowCount(len(expense_orders))
            for row,order in enumerate(expense_orders):
                values=[order.get("order_number",""),str(order.get("created_at",""))[:10],order.get("customer_name",""),
                        f"{int(order.get('shipping_cost_krw',0)):,}원",f"{int(order.get('payment_fee_krw',0)):,}원",f"{int(order.get('other_cost_krw',0)):,}원",
                        "등록됨" if order.get("recorded_expense") else "미등록"]
                for col,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    if col==0: cell.setData(Qt.UserRole,order)
                    self.sales_orders_table.setItem(row,col,cell)
            monthly_rows=result.get("monthly",[])
            self.sales_monthly_table.setRowCount(len(monthly_rows))
            for row,month in enumerate(monthly_rows):
                values=[month.get("month",""),f"{int(month.get('order_count',0)):,}건",f"{int(month.get('sales',0)):,}원",
                        f"{int(month.get('supplier_cost_known',0)):,}원",f"{int(month.get('shipping_cost',0)):,}원",
                        f"{int(month.get('payment_fees',0)):,}원",f"{int(month.get('other_costs',0)):,}원",
                        f"{int(month.get('provisional_remaining',0)):,}원",f"{int(month.get('orders_without_expenses',0)):,}건",
                        f"{int(month.get('missing_supplier_cost_jobs',0))+int(month.get('orders_without_fulfillment',0)):,}건"]
                for col,value in enumerate(values): self.sales_monthly_table.setItem(row,col,QTableWidgetItem(str(value)))
            products=result.get("products",[]); self.sales_product_table.setRowCount(len(products))
            self.sales_daily_chart.set_data([(str(item.get("date",""))[-5:],item.get("sales",0)) for item in result.get("daily",[])])
            self.sales_product_chart.set_data([(str(item.get("name","상품"))[:8],item.get("quantity",0)) for item in products[:12]])
            self._last_sales_summary=result
            for row,item in enumerate(products):
                for col,value in enumerate([item.get("name","상품 정보 없음"),item.get("sku","-"),f"{int(item.get('quantity',0)):,}개",f"{int(item.get('sales',0)):,}원"]):
                    self.sales_product_table.setItem(row,col,QTableWidgetItem(str(value)))
            daily=result.get("daily",[]); self.sales_daily_table.setRowCount(len(daily))
            for row,item in enumerate(daily):
                for col,value in enumerate([item.get("date",""),f"{int(item.get('order_count',0)):,}건",f"{int(item.get('sales',0)):,}원"]):
                    self.sales_daily_table.setItem(row,col,QTableWidgetItem(str(value)))
            note=" · 조회 상한 20,000건 도달" if result.get("truncated") else ""
            self.sales_summary_status.setText(f"집계 완료 · {result.get('from_date') or '전체 기간'} ~ {result.get('to_date') or '현재'}{note}")
        self.run_async(lambda:self.admin_users.get_sales_summary(from_date,to_date),done)

    def edit_selected_order_expenses(self):
        row=self.sales_orders_table.currentRow()
        item=self.sales_orders_table.item(row,0) if row>=0 else None
        order=item.data(Qt.UserRole) if item else None
        if not isinstance(order,dict):
            QMessageBox.information(self,"주문 선택","비용을 등록할 주문을 먼저 선택해 주세요."); return
        def ask_amount(title,key):
            return QInputDialog.getInt(self,title,f"{title} (원)",int(order.get(key,0) or 0),0,2000000000)
        shipping,ok=ask_amount("실제 배송비","shipping_cost_krw")
        if not ok:return
        payment,ok=ask_amount("실제 결제 수수료","payment_fee_krw")
        if not ok:return
        other,ok=ask_amount("기타 주문 비용","other_cost_krw")
        if not ok:return
        note,ok=QInputDialog.getText(self,"비용 메모","예: 택배 정산 내역 / PG 정산 내역",text=str(order.get("note","")))
        if not ok:return
        payload={"order_id":order.get("id"),"shipping_cost_krw":shipping,"payment_fee_krw":payment,
                 "other_cost_krw":other,"note":note.strip()}
        def done(result,error):
            if error: QMessageBox.warning(self,"비용 저장 실패",str(error)); return
            self.load_sales_summary()
            QMessageBox.information(self,"저장 완료","주문별 실제 비용을 저장했습니다.")
        self.run_async(lambda:self.admin_users.save_order_expenses(payload),done)

    def set_sales_last_30_days(self):
        today=datetime.now().date(); self.sales_to_date.setText(today.isoformat())
        self.sales_from_date.setText((today-timedelta(days=29)).isoformat()); self.load_sales_summary()

    def export_sales_summary(self):
        summary=getattr(self,"_last_sales_summary",None)
        if not isinstance(summary,dict): QMessageBox.information(self,"매출 통계","먼저 매출 통계를 조회해 주세요."); return
        path,_=QFileDialog.getSaveFileName(self,"매출 통계 CSV 저장","moamoa_sales_summary.csv","CSV 파일 (*.csv)")
        if not path: return
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file: csv.writer(file).writerows(build_sales_export_rows(summary))
            self.sales_summary_status.setText("매출 통계 CSV 저장 완료 · "+path); QMessageBox.information(self,"내보내기 완료","매출 통계 CSV를 저장했습니다.")
        except Exception as exc: QMessageBox.warning(self,"내보내기 실패",str(exc))

    def export_product_profitability_csv(self):
        if not self.require_ops_login(self.products_status): return
        rows=build_product_profitability_rows(getattr(self,"_products",[]))
        path,_=QFileDialog.getSaveFileName(self,"상품 수익성 보고서 저장","moamoa_product_profitability.csv","CSV 파일 (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path+=".csv"
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as handle:
                csv.writer(handle).writerows(rows)
            summary=rows[1:]
            missing=sum(1 for row in summary if row[-1]=="원가 미등록")
            loss=sum(1 for row in summary if row[-1]=="단위 적자")
            low=sum(1 for row in summary if row[-1]=="마진 주의")
            QMessageBox.information(self,"수익성 보고서 저장",f"상품 {len(summary)}개 분석 완료\n원가 미등록 {missing}개 · 단위 적자 {loss}개 · 마진 20% 미만 {low}개")
            self.log_line("상품 수익성 보고서 CSV 저장 · "+path)
        except Exception as exc:
            QMessageBox.warning(self,"보고서 저장 실패",str(exc))

    def export_product_import_template(self):
        if not self.require_ops_login(self.products_status): return
        path,_=QFileDialog.getSaveFileName(self,"상품 CSV 양식 저장","moamoa_product_import_template.csv","CSV 파일 (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path+=".csv"
        headers=["상품 코드","상품명","카테고리","판매가(원)","판매 방식","재고","제작업체","업체 상품 코드","제작 원가(원)","대표 이미지 URL","상품 설명"]
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as handle:
                csv.writer(handle).writerow(headers)
            QMessageBox.information(self,"상품 CSV 양식 저장","빈 양식을 저장했습니다.\\n각 열에 상품 정보를 입력한 뒤 '상품 CSV 가져오기'로 등록하세요.\\n판매 방식은 주문제작 또는 재고 판매로 입력하고, 제작업체는 등록된 업체 이름과 정확히 일치해야 합니다.")
            self.log_line("상품 CSV 가져오기 양식 저장 · "+path)
        except Exception as exc:
            QMessageBox.warning(self,"양식 저장 실패",str(exc))

    def import_product_catalog_csv(self):
        if not self.require_ops_login(self.products_status): return
        path,_=QFileDialog.getOpenFileName(self,"상품 CSV 가져오기","","CSV 파일 (*.csv)")
        if not path: return
        try:
            if os.path.getsize(path)>5*1024*1024:
                raise ValueError("상품 CSV 파일은 5MB 이하만 가져올 수 있습니다.")
            with open(path,"r",encoding="utf-8-sig",newline="") as handle:
                reader=csv.DictReader(handle)
                if not reader.fieldnames:
                    raise ValueError("CSV 헤더를 읽을 수 없습니다.")
                rows=list(reader)
        except (OSError,UnicodeError,csv.Error,ValueError) as exc:
            QMessageBox.warning(self,"CSV 읽기 실패",str(exc)); return
        products,errors=parse_product_catalog_import_rows(rows,getattr(self,"_suppliers",[]),getattr(self,"_products",[]))
        if errors:
            preview="\n".join(errors[:12])
            if len(errors)>12: preview+=f"\n외 {len(errors)-12}건의 오류"
            QMessageBox.warning(self,"상품 CSV 검증 실패",f"등록 가능한 상품 {len(products)}개 · 오류 {len(errors)}개\n\n{preview}\n\n오류가 있는 파일은 일부만 등록하지 않고 전체 가져오기를 중단합니다.")
            return
        if not products:
            QMessageBox.information(self,"상품 CSV 가져오기","가져올 신규 상품이 없습니다."); return
        names="\n".join(f"• {item['sku']} · {item['name']}" for item in products[:8])
        if len(products)>8: names+=f"\n외 {len(products)-8}개"
        answer=QMessageBox.question(self,"상품 일괄 등록 미리보기",
            f"신규 상품 {len(products)}개를 등록합니다.\n모든 상품은 실수로 판매되지 않도록 '판매 중지' 상태로 등록됩니다.\n이미지 갤러리와 옵션은 상품 편집에서 추가해 주세요.\n\n{names}\n\n계속할까요?",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes: return
        def save_all():
            saved=[]; failures=[]
            for product in products:
                try:
                    self.admin_users.save_product(product)
                    saved.append(product["sku"])
                except Exception as exc:
                    failures.append(f"{product['sku']}: {str(exc)[:180]}")
            return {"saved":saved,"failures":failures}
        def done(result,error):
            if error:
                QMessageBox.warning(self,"상품 가져오기 실패",str(error)); return
            result=result or {}; saved=result.get("saved",[]); failures=result.get("failures",[])
            self.load_products()
            message=f"등록 성공 {len(saved)}개 · 실패 {len(failures)}개"
            if failures: message+="\n\n"+"\n".join(failures[:10])
            QMessageBox.information(self,"상품 CSV 가져오기 결과",message)
            self.log_line("상품 CSV 일괄 등록 · "+message.replace("\n"," / "))
        self.run_async(save_all,done)

    def export_product_catalog_csv(self):
        products=getattr(self,"_products",[])
        if not products:
            QMessageBox.information(self,"상품 목록 내보내기","내보낼 상품이 없습니다. 먼저 상품 목록을 새로고침해 주세요."); return
        path,_=QFileDialog.getSaveFileName(self,"상품 목록 CSV 저장","moamoa_product_catalog.csv","CSV 파일 (*.csv)")
        if not path:return
        supplier_names={str(item.get("id")):item.get("name","") for item in getattr(self,"_suppliers",[]) if item.get("id")}
        rows=build_product_catalog_export_rows(products,getattr(self,"_suppliers",[]))
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file: csv.writer(file).writerows(rows)
            self.products_status.setText(f"상품 목록 CSV 저장 완료 · {len(products)}개 상품")
            QMessageBox.information(self,"내보내기 완료",f"상품 {len(products)}개의 목록을 CSV로 저장했습니다.")
        except Exception as exc: QMessageBox.warning(self,"내보내기 실패",str(exc))

    def export_inventory_alerts(self):
        rows=build_inventory_export_rows(self._products,5)
        if len(rows)==1: QMessageBox.information(self,"재고 알림","현재 품절 또는 재고 부족 상품이 없습니다."); return
        path,_=QFileDialog.getSaveFileName(self,"재고 알림 CSV 저장","moamoa_restock_alerts.csv","CSV 파일 (*.csv)")
        if not path: return
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file: csv.writer(file).writerows(rows)
            self.products_status.setText(f"재고 보충 목록 CSV 저장 완료 · {len(rows)-1}개 상품")
            QMessageBox.information(self,"내보내기 완료",f"재고 보충 대상 {len(rows)-1}개 상품을 저장했습니다.")
        except Exception as exc: QMessageBox.warning(self,"내보내기 실패",str(exc))

    def show_product_history(self):
        product=self.selected_product()
        if not product: QMessageBox.information(self,"상품 선택","변경 이력을 확인할 상품을 선택해 주세요."); return
        def done(rows,error):
            if error: QMessageBox.warning(self,"상품 변경 이력",str(error)); return
            dialog=QDialog(self); dialog.setWindowTitle("상품 변경 이력 · "+str(product.get("name",""))); dialog.resize(820,480)
            layout=QVBoxLayout(dialog); table=QTableWidget(0,4); table.setHorizontalHeaderLabels(["변경 일시","작업","관리자","변경 내용"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); table.setEditTriggers(QTableWidget.NoEditTriggers)
            rows=rows or []; table.setRowCount(len(rows))
            for i,log in enumerate(rows):
                details=log.get("details") or {}; before=details.get("before") or {}; after=details.get("after") or {}; changes=[]
                for key,label in [("name","상품명"),("price_krw","판매가"),("stock_quantity","재고"),("fulfillment_mode","판매 방식"),("supplier_id","제작업체 ID"),("supplier_sku","업체 상품 코드"),("supplier_cost_krw","제작 원가"),("is_active","판매 상태")]:
                    if key in before or key in after:
                        left=before.get(key,"-"); right=after.get(key,"-")
                        if left!=right: changes.append(f"{label}: {left} → {right}")
                values=[str(log.get("created_at",""))[:19],log.get("action",""),log.get("email","")," / ".join(changes) or str(details.get("sku",""))]
                for j,value in enumerate(values): table.setItem(i,j,QTableWidgetItem(str(value)))
            layout.addWidget(table)
            if not rows: layout.addWidget(QLabel("기록된 상품 변경 이력이 없습니다."))
            close=QPushButton("닫기"); close.clicked.connect(dialog.accept); layout.addWidget(close); dialog.exec()
        self.run_async(lambda:self.admin_users.list_product_history(product.get("id")),done)

    def render_products(self):
        products=self._products if isinstance(self._products,list) else []
        alerts=build_inventory_alerts([p for p in products if p.get("fulfillment_mode")=="stocked"],5)
        out_count=sum(1 for item in alerts if item["level"]=="품절")
        low_count=len(alerts)-out_count
        self.inventory_alert_status.setText(f"재고 알림 · 품절 {out_count}개 / 재고 부족 {low_count}개 (재고 1~5개)")
        visible=products
        query=self.product_search_input.text().strip().casefold() if hasattr(self,"product_search_input") else ""
        if query:
            visible=[item for item in visible if query in " ".join(str(item.get(key) or "") for key in ("sku","name","category","description")).casefold()]
        status=self.product_status_filter.currentData() if hasattr(self,"product_status_filter") else "all"
        if status=="active": visible=[item for item in visible if item.get("is_active")]
        elif status=="inactive": visible=[item for item in visible if not item.get("is_active")]
        elif status in ("made_to_order","stocked"): visible=[item for item in visible if item.get("fulfillment_mode","made_to_order")==status]
        if hasattr(self,"inventory_filter") and self.inventory_filter.isChecked():
            alert_ids={item["id"] for item in alerts}
            visible=[item for item in visible if str(item.get("id") or "") in alert_ids]
        self._visible_products=visible
        self.product_table.setRowCount(len(visible))
        for i,row in enumerate(visible):
            try: stock=int(row.get("stock_quantity",0) or 0)
            except (TypeError,ValueError): stock=0
            stock_label=("주문제작" if row.get("fulfillment_mode","made_to_order")=="made_to_order" else ("품절" if stock<=0 else ("재고 부족" if stock<=5 else "정상"))) if row.get("is_active") else "판매 중지"
            mode="주문제작·업체연동대기" if row.get("fulfillment_mode","made_to_order")=="made_to_order" else "재고 판매"
            supplier=next((s.get("name","") for s in getattr(self,"_suppliers",[]) if s.get("id")==row.get("supplier_id")),"미지정")
            vals=[row.get("sku",""),row.get("name",""),f"{int(row.get('price_krw',0) or 0):,}원",mode,supplier,
                  f"{int(row.get('supplier_cost_krw',0) or 0):,}원",f"{int(row.get('price_krw',0) or 0)-int(row.get('supplier_cost_krw',0) or 0):,}원",("해당 없음" if mode.startswith("주문제작") else str(stock)),
                  "판매 중" if row.get("is_active") else "중지",row.get("id",""),row.get("category","기타")]
            for j,value in enumerate(vals): self.product_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.products_status.setText(f"상품 {len(visible)}개 표시 · 전체 {len(products)}개")

    def load_products(self):
        if not self.require_ops_login(self.products_status): return
        if not getattr(self,"_suppliers",[]): self.load_suppliers()
        def done(rows,error):
            if error: self.products_status.setText(str(error)); return
            self._products=rows or []
            self.render_products()
        self.run_async(self.admin_users.list_products,done)

    def selected_product(self):
        row=self.product_table.currentRow()
        visible=getattr(self,"_visible_products",self._products)
        return visible[row] if 0<=row<len(visible) else None

    def edit_product_option_choices(self, group):
        """Add, edit, and remove individual choices in one product option group."""
        choices=[dict(item) for item in (group.get("choices") or []) if isinstance(item,dict)]
        while True:
            labels=[f"{i+1}. {item.get('name','선택지')} (+{int(item.get('price_delta_krw',0) or 0):,}원)" for i,item in enumerate(choices)]
            action,ok=QInputDialog.getItem(self,"옵션 선택 항목 관리","현재 선택 항목:\\n"+("\\n".join(labels) if labels else "선택 항목이 없습니다."),["선택 항목 추가","선택 항목 수정","선택 항목 삭제","완료"],0,False)
            if not ok or action=="완료": break
            if action=="선택 항목 추가":
                if len(choices)>=20:
                    QMessageBox.information(self,"선택 항목 제한","그룹당 선택 항목은 최대 20개입니다."); continue
                name,ok=QInputDialog.getText(self,"선택 항목 추가","선택지 이름")
                if not ok or not name.strip(): continue
                price,ok=QInputDialog.getInt(self,"선택 항목 추가","추가금 (원)",0,0,1000000)
                if ok: choices.append({"name":name.strip(),"price_delta_krw":price})
            elif action in ("선택 항목 수정","선택 항목 삭제") and choices:
                selected,ok=QInputDialog.getItem(self,"선택 항목 관리","대상 선택",labels,0,False)
                if not ok: continue
                index=labels.index(selected)
                if action=="선택 항목 삭제":
                    if QMessageBox.question(self,"선택 항목 삭제",f"'{choices[index].get('name')}' 항목을 삭제할까요?")==QMessageBox.Yes: choices.pop(index)
                else:
                    item=choices[index]
                    name,ok=QInputDialog.getText(self,"선택 항목 수정","선택지 이름",text=str(item.get("name","")))
                    if not ok or not name.strip(): continue
                    price,ok=QInputDialog.getInt(self,"선택 항목 수정","추가금 (원)",int(item.get("price_delta_krw",0) or 0),0,1000000)
                    if ok: choices[index]={"name":name.strip(),"price_delta_krw":price}
        group["choices"]=choices
        return group

    def edit_product_gallery(self, existing=None):
        """Manage existing gallery URLs and their display order without deleting remote files."""
        urls=[url for url in (existing or []) if isinstance(url,str) and url.lower().startswith("https://")]
        while True:
            labels=[f"{i+1}. {url}" for i,url in enumerate(urls)]
            action,ok=QInputDialog.getItem(self,"상품 갤러리 관리","이미지 순서는 홈페이지 노출 순서입니다.",["이미지 주소 추가","선택 이미지 위로","선택 이미지 아래로","선택 이미지 제거","완료"],0,False)
            if not ok or action=="완료": break
            if action=="이미지 주소 추가":
                if len(urls)>=8:
                    QMessageBox.information(self,"갤러리 제한","추가 이미지는 최대 8장까지 등록할 수 있습니다."); continue
                url,ok=QInputDialog.getText(self,"이미지 주소 추가","HTTPS 이미지 주소")
                url=url.strip()
                if ok and url.lower().startswith("https://"): urls.append(url)
                elif ok: QMessageBox.warning(self,"주소 확인","https://로 시작하는 주소만 등록할 수 있습니다.")
                continue
            if not urls:
                continue
            selected,ok=QInputDialog.getItem(self,"상품 갤러리 관리","변경할 이미지 선택",labels,0,False)
            if not ok: continue
            index=labels.index(selected)
            if action=="선택 이미지 제거":
                if QMessageBox.question(self,"이미지 제거","갤러리 목록에서 이 이미지를 제거할까요? 원본 파일은 저장소에서 삭제되지 않습니다.")==QMessageBox.Yes: urls.pop(index)
            elif action=="선택 이미지 위로" and index>0: urls[index-1],urls[index]=urls[index],urls[index-1]
            elif action=="선택 이미지 아래로" and index<len(urls)-1: urls[index+1],urls[index]=urls[index],urls[index+1]
        if not urls:
            action,ok=QInputDialog.getItem(self,"상품 갤러리 관리","갤러리에 등록된 이미지가 없습니다.",["이미지 주소 추가","완료"],0,False)
            if ok and action=="이미지 주소 추가":
                url,ok=QInputDialog.getText(self,"이미지 주소 추가","HTTPS 이미지 주소")
                if ok and url.strip().lower().startswith("https://"): urls.append(url.strip())
                elif ok: QMessageBox.warning(self,"주소 확인","https://로 시작하는 주소만 등록할 수 있습니다.")
        return urls

    def edit_product_options(self, existing=None):
        """Guided product option editor; no manual JSON editing is required."""
        groups=[dict(group) for group in (existing or []) if isinstance(group,dict)]
        while True:
            lines=[f"{i+1}. {g.get('name','옵션')} · {'필수' if g.get('required') else '선택'} · {len(g.get('choices') or [])}개 선택지" for i,g in enumerate(groups)]
            action,ok=QInputDialog.getItem(self,"상품 옵션 편집","현재 옵션 그룹:\n"+("\n".join(lines) if lines else "등록된 옵션이 없습니다."),["옵션 그룹 추가","옵션 그룹 수정","옵션 그룹 삭제","완료"],0,False)
            if not ok or action=="완료": return groups
            if action=="옵션 그룹 추가":
                if len(groups)>=8:
                    QMessageBox.information(self,"옵션 제한","옵션 그룹은 최대 8개까지 등록할 수 있습니다."); continue
                name,ok=QInputDialog.getText(self,"옵션 그룹 추가","그룹 이름 (예: 색상, 기종, 사이즈)")
                if not ok: continue
                name=name.strip()
                if not 1<=len(name)<=30:
                    QMessageBox.warning(self,"그룹 이름","그룹 이름은 1~30자로 입력해 주세요."); continue
                required,ok=QInputDialog.getItem(self,"옵션 필수 여부","고객이 반드시 선택해야 하나요?",["필수","선택"],0,False)
                if not ok: continue
                choices=[]
                while len(choices)<20:
                    choice,ok=QInputDialog.getText(self,"선택 항목 추가","선택지 이름 (취소하거나 빈칸이면 그룹 저장)")
                    if not ok or not choice.strip(): break
                    extra,ok=QInputDialog.getInt(self,"선택 항목 추가",f"'{choice.strip()}' 추가금 (원)",0,0,1000000)
                    if ok: choices.append({"name":choice.strip(),"price_delta_krw":extra})
                if not choices:
                    QMessageBox.warning(self,"선택 항목","옵션 그룹에는 1~20개의 선택지가 필요합니다."); continue
                groups.append({"name":name,"required":required=="필수","choices":choices})
            elif action=="옵션 그룹 수정" and groups:
                labels=[f"{i+1}. {g.get('name','옵션')}" for i,g in enumerate(groups)]
                selected,ok=QInputDialog.getItem(self,"옵션 그룹 수정","수정할 그룹",labels,0,False)
                if not ok: continue
                index=labels.index(selected); group=groups[index]
                name,ok=QInputDialog.getText(self,"옵션 그룹 수정","그룹 이름",text=str(group.get("name","")))
                if not ok: continue
                if not 1<=len(name.strip())<=30:
                    QMessageBox.warning(self,"그룹 이름","그룹 이름은 1~30자로 입력해 주세요."); continue
                required,ok=QInputDialog.getItem(self,"옵션 그룹 수정","필수 여부",["필수","선택"],0 if group.get("required") else 1,False)
                if not ok: continue
                group={"name":name.strip(),"required":required=="필수","choices":group.get("choices",[])}
                groups[index]=self.edit_product_option_choices(group)
            elif action=="옵션 그룹 삭제" and groups:
                labels=[f"{i+1}. {g.get('name','옵션')}" for i,g in enumerate(groups)]
                selected,ok=QInputDialog.getItem(self,"옵션 그룹 삭제","삭제할 그룹",labels,0,False)
                if ok:
                    index=labels.index(selected)
                    if QMessageBox.question(self,"옵션 그룹 삭제",f"'{groups[index].get('name')}' 그룹을 삭제할까요?")==QMessageBox.Yes: groups.pop(index)

    def product_prompt(self,product=None):
        product=product or {}
        # 상품 코드는 신규 등록 시 자동 생성하고, 기존 상품 수정 시에는 기존 코드를 유지합니다.
        sku=str(product.get("sku") or "").strip().upper()
        if not sku:
            import secrets
            while True:
                sku="MOA-"+datetime.now().strftime("%y%m%d")+"-"+secrets.token_hex(2).upper()
                if not any(str(item.get("sku") or "").upper()==sku for item in getattr(self,"_products",[])):
                    break
        name,ok=QInputDialog.getText(self,"상품 정보","상품명",text=str(product.get("name","")))
        if not ok: return
        price,ok=QInputDialog.getInt(self,"상품 정보","판매가 (원)",int(product.get("price_krw",0)),0,2000000000)
        if not ok: return
        mode_items=["주문 후 제작 · 업체 승인/연동 대기","직접 재고 보유 (선택)"]
        current_mode=0 if product.get("fulfillment_mode","made_to_order")=="made_to_order" else 1
        mode,ok=QInputDialog.getItem(self,"상품 판매 방식","재고를 직접 보유하지 않는 방식을 권장합니다. 업체 승인과 공식 연동 전에는 실제 발주·제작·배송이 진행되지 않습니다.",mode_items,current_mode,False)
        if not ok: return
        fulfillment_mode="made_to_order" if mode_items.index(mode)==0 else "stocked"
        stock=0
        if fulfillment_mode=="stocked":
            stock,ok=QInputDialog.getInt(self,"상품 정보","보유 재고 수량",int(product.get("stock_quantity",0)),0,10000000)
            if not ok: return
        supplier_choices=["업체 미지정"]+[str(s.get("name","업체")) for s in getattr(self,"_suppliers",[]) if s.get("is_active",True)]
        current_supplier=next((s.get("name") for s in getattr(self,"_suppliers",[]) if s.get("id")==product.get("supplier_id") and s.get("is_active",True)), "업체 미지정")
        supplier_index=supplier_choices.index(current_supplier) if current_supplier in supplier_choices else 0
        supplier,ok=QInputDialog.getItem(self,"제작업체 연결","이 상품을 제작할 외부 업체",supplier_choices,supplier_index,False)
        if not ok: return
        supplier_id=None
        if supplier!="업체 미지정":
            supplier_id=next((s.get("id") for s in self._suppliers if s.get("name")==supplier and s.get("is_active",True)),None)
        supplier_sku,ok=QInputDialog.getText(self,"업체 상품 정보","제작업체 상품 코드 (선택)",text=str(product.get("supplier_sku","")))
        if not ok: return
        supplier_cost,ok=QInputDialog.getInt(self,"업체 상품 정보","업체 제작 원가 (개당 원)",int(product.get("supplier_cost_krw",0)),0,2000000000)
        if not ok: return
        description,ok=QInputDialog.getMultiLineText(self,"상품 정보","상품 설명",str(product.get("description","")))
        if not ok: return
        image_url,ok=QInputDialog.getText(self,"상품 정보","대표 이미지 URL (선택)",text=str(product.get("image_url","")))
        if not ok: return
        category,ok=QInputDialog.getText(self,"상품 카테고리","카테고리 (예: 폰케이스, 키링, 그립톡)",text=str(product.get("category","기타")))
        if not ok: return
        gallery_urls=self.edit_product_gallery(product.get("gallery_urls") or [])
        option_groups=self.edit_product_options(product.get("option_groups") or [])
        sku=sku.strip().upper()
        name=name.strip()
        supplier_sku=supplier_sku.strip()
        description=description.strip()
        image_url=image_url.strip()
        category=category.strip() or "기타"
        if not isinstance(gallery_urls,list) or len(gallery_urls)>8 or any(not isinstance(url,str) or not url.lower().startswith("https://") for url in gallery_urls):
            QMessageBox.warning(self,"이미지 갤러리 확인","추가 이미지는 https:// 주소로 최대 8개까지 등록해 주세요.")
            return
        if not isinstance(option_groups,list) or len(option_groups)>8:
            QMessageBox.warning(self,"상품 옵션 확인","옵션 그룹은 최대 8개까지 등록할 수 있습니다.")
            return
        for group in option_groups:
            if not isinstance(group,dict) or not isinstance(group.get("name"),str) or not 1<=len(group["name"].strip())<=30 or not isinstance(group.get("choices"),list) or not 1<=len(group["choices"])<=20:
                QMessageBox.warning(self,"상품 옵션 확인","각 옵션은 이름과 1~20개의 선택 항목이 필요합니다.")
                return
            for choice in group["choices"]:
                if not isinstance(choice,dict) or not isinstance(choice.get("name"),str) or not 1<=len(choice["name"].strip())<=40 or type(choice.get("price_delta_krw",0)) is not int or not 0<=choice.get("price_delta_krw",0)<=1000000:
                    QMessageBox.warning(self,"상품 옵션 확인","선택 항목은 이름과 0~1,000,000원 사이의 정수 추가금이 필요합니다.")
                    return
        if not 1<=len(category)<=50:
            QMessageBox.warning(self,"카테고리 확인","카테고리는 1~50자로 입력해 주세요.")
            return
        if not name or len(name)>120:
            QMessageBox.warning(self,"상품명 확인","상품명은 필수이며 120자 이내로 입력해 주세요.")
            return
        if len(description)>3000 or len(supplier_sku)>120:
            QMessageBox.warning(self,"상품 정보 확인","상품 설명은 3,000자, 업체 상품 코드는 120자 이내로 입력해 주세요.")
            return
        if image_url and not image_url.lower().startswith("https://"):
            QMessageBox.warning(self,"이미지 주소 확인","이미지 주소는 https://로 시작해야 합니다.")
            return
        payload={"sku":sku,"name":name,"price_krw":price,"stock_quantity":stock,"description":description,
                 "fulfillment_mode":fulfillment_mode,"supplier_id":supplier_id,"supplier_sku":supplier_sku,
                 "supplier_cost_krw":supplier_cost,"image_url":image_url,"is_active":bool(product.get("is_active",True)),
                 "category":category,"gallery_urls":gallery_urls,"option_groups":option_groups}
        if product.get("id"): payload["id"]=product["id"]
        def save_payload():
            def saved(result,error):
                if error: QMessageBox.warning(self,"상품 저장 실패",str(error)); return
                self.load_products()
            self.run_async(lambda:self.admin_users.save_product(payload),saved)
        def upload_gallery_and_save(paths):
            if not paths:
                save_payload()
                return
            if len(gallery_urls)+len(paths)>8:
                QMessageBox.warning(self,"갤러리 제한","대표 이미지 외 추가 이미지는 최대 8개까지 등록할 수 있습니다."); return
            def upload_all():
                uploaded=[]
                for path in paths:
                    if os.path.getsize(path)>3*1024*1024:
                        raise RuntimeError(f"{os.path.basename(path)}: 이미지가 3MB를 초과합니다.")
                    if QPixmap(path).isNull():
                        raise RuntimeError(f"{os.path.basename(path)}: 이미지 파일을 읽을 수 없습니다.")
                    uploaded.append(self.admin_users.upload_product_image(path))
                return uploaded
            def gallery_done(urls,error):
                if error:
                    QMessageBox.warning(self,"갤러리 업로드 실패",str(error)); return
                payload["gallery_urls"]=gallery_urls+urls
                save_payload()
            self.run_async(upload_all,gallery_done)
        gallery_paths,_=QFileDialog.getOpenFileNames(self,"추가 상품 이미지 선택 (선택 사항)","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if QMessageBox.question(self,"상품 이미지","내 PC에서 대표 이미지를 선택해 업로드할까요?\nJPG, PNG, WebP / 최대 3MB",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)==QMessageBox.Yes:
            file_path,_=QFileDialog.getOpenFileName(self,"상품 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
            if file_path:
                try:
                    if os.path.getsize(file_path)>3*1024*1024:
                        raise RuntimeError("상품 이미지는 3MB 이하만 업로드할 수 있습니다.")
                    pixmap=QPixmap(file_path)
                    if pixmap.isNull():
                        raise RuntimeError("이미지 파일을 읽을 수 없습니다. JPG, PNG 또는 WebP 파일을 선택해 주세요.")
                except Exception as exc:
                    QMessageBox.warning(self,"이미지 확인",str(exc)); return
                preview=QDialog(self); preview.setWindowTitle("상품 이미지 미리보기"); preview.setMinimumWidth(420)
                preview_layout=QVBoxLayout(preview)
                preview_image=QLabel(); preview_image.setAlignment(Qt.AlignCenter)
                preview_image.setPixmap(pixmap.scaled(560,420,Qt.KeepAspectRatio,Qt.SmoothTransformation))
                preview_layout.addWidget(preview_image)
                preview_layout.addWidget(QLabel(f"{os.path.basename(file_path)} · {pixmap.width()} × {pixmap.height()} px"))
                preview_actions=QHBoxLayout()
                upload_button=QPushButton("이 이미지 업로드")
                cancel_button=QPushButton("취소")
                upload_button.clicked.connect(preview.accept); cancel_button.clicked.connect(preview.reject)
                preview_actions.addStretch(); preview_actions.addWidget(cancel_button); preview_actions.addWidget(upload_button)
                preview_layout.addLayout(preview_actions)
                if preview.exec()!=QDialog.Accepted: return
                def uploaded(result,error):
                    if error: QMessageBox.warning(self,"이미지 업로드 실패",str(error)); return
                    payload["image_url"]=result
                    upload_gallery_and_save(gallery_paths)
                self.run_async(lambda:self.admin_users.upload_product_image(file_path),uploaded)
                return
        upload_gallery_and_save(gallery_paths)

    def new_product(self): self.product_prompt()

    def duplicate_product(self):
        """Create a new catalogue item from the selected product without copying its database identity."""
        product=self.selected_product()
        if not product:
            QMessageBox.information(self,"상품 선택","복제할 상품을 먼저 선택해 주세요.")
            return
        import secrets
        while True:
            sku="MOA-"+datetime.now().strftime("%y%m%d")+"-"+secrets.token_hex(2).upper()
            if not any(str(item.get("sku") or "").upper()==sku for item in getattr(self,"_products",[])):
                break
        clone=dict(product)
        clone.pop("id",None)
        clone["sku"]=sku
        clone["name"]=(str(product.get("name") or "새 상품")[:110]+" (복사본)")[:120]
        clone["is_active"]=False
        clone["stock_quantity"]=0 if clone.get("fulfillment_mode")=="stocked" else int(clone.get("stock_quantity",0) or 0)
        QMessageBox.information(self,"상품 복제","상품 정보와 이미지·옵션을 복사했습니다. 새 상품은 판매 중지 상태로 등록되며, 저장 전 상품명·가격·재고·이미지를 확인할 수 있습니다.")
        self.product_prompt(clone)
    def edit_product(self):
        product=self.selected_product()
        if not product: QMessageBox.information(self,"상품 선택","상품을 먼저 선택해 주세요."); return
        self.product_prompt(product)
    def archive_product(self):
        product=self.selected_product()
        if not product: QMessageBox.information(self,"상품 선택","상품을 먼저 선택해 주세요."); return
        if QMessageBox.question(self,"판매 중지","선택한 상품의 판매를 중지할까요?")!=QMessageBox.Yes: return
        self.run_async(lambda:self.admin_users.archive_product(product["id"]),
                       lambda result,error: self.load_products() if not error else QMessageBox.warning(self,"오류",str(error)))

    def activate_product(self):
        product=self.selected_product()
        if not product:
            QMessageBox.information(self,"상품 선택","판매를 재개할 상품을 먼저 선택해 주세요."); return
        if product.get("is_active"):
            QMessageBox.information(self,"판매 상태","이미 판매 중인 상품입니다."); return
        if QMessageBox.question(self,"판매 재개","선택한 상품을 다시 판매하시겠습니까?")!=QMessageBox.Yes: return
        payload={key:product.get(key) for key in ("id","sku","name","description","price_krw","stock_quantity","fulfillment_mode","supplier_id","supplier_sku","supplier_cost_krw","image_url","category","gallery_urls","option_groups")}
        payload["is_active"]=True
        self.run_async(lambda:self.admin_users.save_product(payload),
                       lambda result,error: self.load_products() if not error else QMessageBox.warning(self,"판매 재개 실패",str(error)))

    def reset_order_page(self):
        self.order_page=1
        self.load_orders()

    def previous_order_page(self):
        if self.order_page>1:
            self.order_page-=1
            self.load_orders()

    def next_order_page(self):
        if self.order_page<self.order_total_pages:
            self.order_page+=1
            self.load_orders()

    def load_orders(self):
        if not self.require_ops_login(self.orders_status): return
        status=self.order_status_filter.currentData()
        search=self.order_search_input.text().strip()
        from_date=self.order_from_date.text().strip()
        to_date=self.order_to_date.text().strip()
        requested_page=self.order_page
        def done(result,error):
            if error: self.orders_status.setText(str(error)); return
            self._orders=result.get("orders",[]); self.order_table.setRowCount(len(self._orders))
            attention=build_order_attention_alerts(self._orders)
            if attention:
                preview=" · ".join(f"{item['order_number']}: {item['reason']}" for item in attention[:3])
                if len(attention)>3: preview+=f" · 외 {len(attention)-3}건"
                self.order_attention_status.setText(f"현재 페이지 주의 주문 {len(attention)}건 · "+preview)
            else:
                self.order_attention_status.setText("현재 페이지 주의 주문 없음 · 결제 대기 24시간, 준비 48시간, 배송 중 운송장 누락 기준")
            for i,row in enumerate(self._orders):
                items=row.get("items") if isinstance(row.get("items"),list) else []
                summary=", ".join(str(x.get("name","상품")) for x in items[:3] if isinstance(x,dict))
                if row.get("coupon_code") and int(row.get("discount_amount_krw",0) or 0)>0:
                    summary+=f' · 쿠폰 {row.get("coupon_code")} −{int(row.get("discount_amount_krw",0)):,}원'
                order_status_labels={"pending_payment":"결제 대기","paid":"결제 완료","preparing":"상품 준비 중","shipped":"배송 중","delivered":"배송 완료","cancelled":"취소","refunded":"환불"}
                order_status_label="결제 승인 확인 중" if row.get("payment_status")=="processing" else order_status_labels.get(row.get("status"),row.get("status",""))
                vals=[row.get("order_number",""),str(row.get("created_at",""))[:19],row.get("customer_name",""),
                      row.get("customer_email",""),summary,(f'{int(row.get("subtotal_amount_krw",row.get("total_amount_krw",0)) or 0):,}원 → {int(row.get("total_amount_krw",0) or 0):,}원' if int(row.get("discount_amount_krw",0) or 0)>0 else f'{int(row.get("total_amount_krw",0) or 0):,}원'),order_status_label]
                for j,value in enumerate(vals): self.order_table.setItem(i,j,QTableWidgetItem(str(value)))
            total=max(0,int(result.get("total",len(self._orders)) or 0))
            per_page=max(1,int(result.get("per_page",200) or 200))
            self.order_total_pages=max(1,(total+per_page-1)//per_page)
            self.order_page=min(max(1,int(result.get("page",requested_page) or requested_page)),self.order_total_pages)
            first=(self.order_page-1)*per_page+1 if total else 0
            last=min(self.order_page*per_page,total)
            self.orders_status.setText(f"주문 {first:,}~{last:,}건 표시 · 전체 {total:,}건")
            self.order_page_status.setText(f"{self.order_page} / {self.order_total_pages} 페이지")
            self.order_prev_button.setEnabled(self.order_page>1)
            self.order_next_button.setEnabled(self.order_page<self.order_total_pages)
        self.run_async(lambda:self.admin_users.list_orders_page(
            requested_page,200,status,search,from_date,to_date),done)

    def clear_order_filters(self):
        self.order_search_input.clear()
        self.order_from_date.clear()
        self.order_to_date.clear()
        self.order_status_filter.setCurrentIndex(0)
        self.order_page=1
        self.load_orders()

    def export_orders_page_csv(self):
        if not self.require_ops_login(self.orders_status):
            return
        if not self._orders:
            QMessageBox.information(self,"주문 내보내기","내보낼 주문이 없습니다. 주문 목록을 먼저 새로고침해 주세요.")
            return
        if QMessageBox.question(self,"개인정보 포함 CSV 내보내기",
                "현재 화면에 표시된 주문만 CSV로 저장합니다. 연락처와 배송 주소가 포함되므로 파일을 안전하게 보관하고 필요한 담당자에게만 전달하세요. 계속할까요?")!=QMessageBox.Yes:
            return
        path,_=QFileDialog.getSaveFileName(self,"현재 페이지 주문 CSV 저장",
            f"MOAMOA_주문_{self.order_page}페이지.csv","CSV 파일 (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            rows=build_order_export_rows(self._orders)
            with open(path,"w",newline="",encoding="utf-8-sig") as handle:
                writer=csv.writer(handle)
                writer.writerows(rows)
            QMessageBox.information(self,"내보내기 완료",f"현재 페이지 주문 {len(rows)-1:,}건을 저장했습니다.\\n{path}")
            self.log_line(f"주문 CSV 내보내기 완료 · {len(rows)-1}건")
        except Exception as exc:
            QMessageBox.critical(self,"내보내기 실패",str(exc))

    def view_selected_order(self):
        row=self.order_table.currentRow()
        if row<0 or row>=len(self._orders):
            QMessageBox.information(self,"주문 선택","상세 정보를 확인할 주문을 먼저 선택해 주세요."); return
        order=self._orders[row]
        items=order.get("items") if isinstance(order.get("items"),list) else []
        lines=[
            "주문 번호: "+str(order.get("order_number","-")),
            "주문 시각: "+str(order.get("created_at","-")),
            "주문 상태: "+("결제 승인 확인 중" if order.get("payment_status")=="processing" else {"pending_payment":"결제 대기","paid":"결제 완료","preparing":"상품 준비 중","shipped":"배송 중","delivered":"배송 완료","cancelled":"취소","refunded":"환불"}.get(order.get("status"),str(order.get("status","-")))),
            "결제 상태: "+{"unverified":"결제 확인 전","pending":"결제 진행 중","processing":"결제 승인 확인 중","paid":"결제 완료","failed":"결제 실패","cancelled":"결제 취소","refunded":"환불"}.get(order.get("payment_status"),str(order.get("payment_status","-"))),
            "",
            "[주문자]",
            "이름: "+str(order.get("customer_name","-")),
            "이메일: "+str(order.get("customer_email","-")),
            "전화번호: "+str(order.get("customer_phone","-")),
            "",
            "[배송지]",
            "우편번호: "+str(order.get("shipping_postcode","-")),
            "주소: "+str(order.get("shipping_address","-")),
            "상세 주소: "+str(order.get("shipping_address_detail","-")),
            "배송 요청: "+str(order.get("customer_note","-")),
            "",
            "[상품]"
        ]
        for item in items:
            if isinstance(item,dict):
                amount=int(item.get("line_total_krw") or 0)
                lines.append(f"{item.get('name','상품')} × {item.get('quantity',0)} · {amount:,}원")
                selected_options=item.get("options") if isinstance(item.get("options"),list) else []
                if selected_options:
                    lines.append("  옵션: "+", ".join(str(option.get("group_name","옵션"))+": "+str(option.get("choice_name","")) for option in selected_options if isinstance(option,dict)))
        lines.extend([
            "",
            "총 주문 금액: "+format(int(order.get("total_amount_krw") or 0),",")+"원",
            "택배사: "+str(order.get("tracking_company") or "-"),
            "운송장: "+str(order.get("tracking_number") or "-"),
            "관리자 메모: "+str(order.get("admin_note") or "-"),
            "",
            "※ 개인정보가 포함되어 있습니다. 필요한 업무 담당자만 확인하고 외부에 공유하지 마세요."
        ])
        dialog=QMessageBox(self)
        dialog.setWindowTitle("주문 상세 정보")
        dialog.setIcon(QMessageBox.Information)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(chr(10).join(lines))
        dialog.setStandardButtons(QMessageBox.Ok)
        dialog.exec()
        def history_loaded(logs,error):
            if error:
                QMessageBox.warning(self,"주문 이력 조회 실패",str(error)); return
            history_lines=[]
            for entry in (logs or []):
                details=entry.get("details") if isinstance(entry.get("details"),dict) else {}
                before=str(details.get("from") or "-")
                after=str(details.get("to") or "-")
                history_lines.append(
                    f"{entry.get('created_at','-')}  ·  {entry.get('action','기록')}\n"
                    f"관리자: {entry.get('email') or details.get('actor_email') or '-'}  ·  상태: {before} → {after}"
                )
            history_dialog=QMessageBox(self)
            history_dialog.setWindowTitle("주문 처리 이력")
            history_dialog.setIcon(QMessageBox.Information)
            history_dialog.setTextFormat(Qt.PlainText)
            history_dialog.setText("\n\n".join(history_lines) if history_lines else "이 주문에 기록된 관리자 변경 이력이 없습니다.")
            history_dialog.setStandardButtons(QMessageBox.Ok)
            history_dialog.exec()
        self.run_async(lambda:self.admin_users.list_order_history(order["id"]),history_loaded)

    def track_selected_order(self):
        if not self.require_ops_login(self.orders_status):
            return
        row=self.order_table.currentRow()
        if row<0 or row>=len(self._orders):
            QMessageBox.information(self,"배송 조회","먼저 배송 조회할 주문을 선택해 주세요.")
            return
        order=self._orders[row]
        carrier=str(order.get("tracking_company") or "").strip()
        tracking=str(order.get("tracking_number") or "").strip()
        if not carrier or not tracking:
            QMessageBox.information(self,"배송 조회","이 주문에는 아직 택배사 또는 운송장 번호가 등록되지 않았습니다.")
            return
        query=quote(f"{carrier} {tracking} 배송조회")
        url=QUrl("https://search.naver.com/search.naver?query="+query)
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self,"배송 조회","기본 브라우저를 열지 못했습니다. 운송장 번호를 주문 상세 정보에서 확인해 주세요.")

    def update_selected_order(self):
        row=self.order_table.currentRow()
        if row<0 or row>=len(self._orders): QMessageBox.information(self,"주문 선택","주문을 먼저 선택해 주세요."); return
        order=self._orders[row]
        if order.get("payment_status")=="processing":
            QMessageBox.information(self,"결제 승인 확인 중","PG 결제 승인 결과를 확인 중인 주문입니다. 확인이 끝날 때까지 취소할 수 없습니다."); return
        transitions={"pending_payment":["cancelled"],"paid":["preparing"],"preparing":["shipped"],"shipped":["delivered"]}
        choices=transitions.get(order.get("status"),[])
        if not choices: QMessageBox.information(self,"상태 변경","현재 상태에서 가능한 변경이 없습니다."); return
        target,ok=QInputDialog.getItem(self,"주문 상태 변경","변경할 상태",choices,0,False)
        if not ok: return
        carrier=order.get("tracking_company",""); tracking=order.get("tracking_number","")
        if target=="shipped":
            dialog=QDialog(self)
            dialog.setWindowTitle("배송 정보 입력")
            dialog.setMinimumWidth(360)
            form=QVBoxLayout(dialog)
            form.addWidget(QLabel("택배사를 선택하거나 직접 입력하세요."))
            carrier_box=QComboBox()
            carrier_box.setEditable(True)
            carrier_box.addItems(["CJ대한통운","롯데택배","한진택배","로젠택배","우체국택배","경동택배","대신택배","천일택배","건영택배","기타"])
            carrier_box.setCurrentText(carrier or "CJ대한통운")
            form.addWidget(carrier_box)
            form.addWidget(QLabel("운송장 번호"))
            tracking_input=QLineEdit(tracking)
            tracking_input.setPlaceholderText("운송장 번호를 입력해 주세요.")
            tracking_input.setMaxLength(120)
            form.addWidget(tracking_input)
            buttons=QHBoxLayout()
            confirm_button=QPushButton("배송 등록")
            cancel_button=QPushButton("취소")
            confirm_button.clicked.connect(dialog.accept)
            cancel_button.clicked.connect(dialog.reject)
            buttons.addWidget(cancel_button)
            buttons.addWidget(confirm_button)
            form.addLayout(buttons)
            if dialog.exec()!=QDialog.Accepted: return
            carrier=carrier_box.currentText().strip()
            tracking=tracking_input.text().strip()
            normalized_tracking="".join(ch for ch in tracking if ch.isalnum())
            if not carrier or len(normalized_tracking)<6 or len(normalized_tracking)>40:
                QMessageBox.warning(self,"배송 정보 확인","택배사와 6~40자리 운송장 번호를 정확히 입력해 주세요.")
                return
        self.run_async(lambda:self.admin_users.update_order(order["id"],target,carrier,tracking,order.get("admin_note","")),
                       lambda result,error: self.load_orders() if not error else QMessageBox.warning(self,"주문 변경 실패",str(error)))

    def dashboard_page(self):
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        w=QWidget(); l=QVBoxLayout(w); l.setContentsMargins(4,4,4,12); l.setSpacing(10)
        l.addWidget(self.title_block("운영 현황","모아모아 홈페이지와 외부 서비스 연결 상태를 확인합니다."))
        l.addWidget(QLabel("빠른 이동"))
        quick_grid=QGridLayout(); quick_grid.setHorizontalSpacing(8); quick_grid.setVerticalSpacing(6)
        quick_actions=[
            ("회원 관리 열기",1,"members_read"),
            ("상품 관리 열기",7,"products_manage"),
            ("홈페이지 꾸미기 열기",9,"site_design_manage"),
        ]
        for i,(label,page_index,capability) in enumerate(quick_actions):
            button=self.button(label,lambda checked=False,index=page_index:self.go(index))
            quick_grid.addWidget(button,i//2,i%2)
            if not hasattr(self,"_permission_controls"): self._permission_controls={}
            self._permission_controls["대시보드 "+label]=(capability,button)
        self.dashboard_orders_shortcut=self.button("주문 관리 열기",lambda:self.go(7))
        quick_grid.addWidget(self.dashboard_orders_shortcut,1,1)
        l.addLayout(quick_grid)
        service_grid=QGridLayout(); service_grid.setSpacing(8)
        self.sup_card=Card("SUPABASE 연결"); self.gh_card=Card("GITHUB 저장소"); self.pages_card=Card("최근 배포")
        self.admin_api_card=Card("관리자 API","로그인 필요","관리자 인증 및 서버 권한 확인")
        self.backup_health_card=Card("로컬 백업 상태","확인 전","이 PC에 저장된 백업")
        self.quality_card=Card("코드 품질 검사","확인 전","GitHub Actions 자동 검사 결과")
        for i,c in enumerate((self.sup_card,self.gh_card,self.pages_card,self.quality_card,self.admin_api_card,self.backup_health_card)):
            service_grid.addWidget(c,i//2,i%2)
        l.addWidget(self.button("연결·백업 상태 새로고침",self.refresh_operational_health))
        l.addLayout(service_grid)
        l.addWidget(self.title_block("서비스 통계","회원 및 서비스 데이터 기준 · 관리자 로그인 필요"))
        self.stat_users=Card("전체 가입 회원","-","전체 페이지 조회 기준")
        self.stat_today=Card("오늘 신규 가입","-","조회된 회원 기준")
        self.stat_verified=Card("이메일 인증 완료","-","조회된 회원 기준")
        self.stat_banned=Card("현재 차단 회원","-","조회된 회원 기준")
        self.stat_owned=Card("보유 캐릭터 합계","-","전체 회원 데이터 조회 기준")
        self.stat_draws=Card("뽑기 기록 합계","-","전체 회원 데이터 조회 기준")
        self.stat_attendance=Card("출석 기록 합계","-","전체 회원 데이터 조회 기준")
        self.stat_cart=Card("장바구니 항목 합계","-","전체 회원 데이터 조회 기준")
        self.stat_server_draws=Card("서버 승인 무료 뽑기","-","서버 전체 페이지 조회 · 기존 이관 기록 제외")
        self.stat_server_attendance=Card("서버 승인 출석","-","서버 전체 페이지 조회 · 서버 승인 출석 원장 기준")
        stats_grid=QGridLayout(); stats_grid.setSpacing(8)
        stat_cards=(self.stat_users,self.stat_today,self.stat_verified,self.stat_banned,
                    self.stat_owned,self.stat_draws,self.stat_attendance,self.stat_cart,
                    self.stat_server_draws,self.stat_server_attendance)
        for i,c in enumerate(stat_cards):
            stats_grid.addWidget(c,i//2,i%2)
        l.addLayout(stats_grid)
        l.addWidget(self.title_block("캐릭터 획득 현황","전체 회원 데이터의 보유 목록과 뽑기 기록 집계입니다. 브라우저 저장 데이터 기반이므로 공정성·확률 검증용 지표는 아닙니다."))
        self.character_stats_table=QTableWidget(0,5)
        self.character_stats_table.setHorizontalHeaderLabels(["캐릭터","등급","보유 회원 수","뽑기 기록 수","보유 비율"])
        self.character_stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.character_stats_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.character_stats_table.setAlternatingRowColors(True)
        self.character_stats_table.setMaximumHeight(280)
        l.addWidget(self.character_stats_table)
        l.addWidget(self.title_block("서버 검증 캐릭터 통계","서버에서 승인된 무료 뽑기만 집계합니다. 기존 브라우저 기록 이관분은 별도로 표시하며 신규 서버 뽑기와 섞지 않습니다."))
        self.server_character_stats_table=QTableWidget(0,3)
        self.server_character_stats_table.setHorizontalHeaderLabels(["캐릭터","신규 서버 승인","기존 기록 이관"])
        self.server_character_stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.server_character_stats_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.server_character_stats_table.setAlternatingRowColors(True)
        self.server_character_stats_table.setMaximumHeight(220)
        l.addWidget(self.server_character_stats_table)
        l.addWidget(self.title_block("관리자 알림 센터","최근 회원 활동·시스템 오류·보안 이벤트를 권한 범위 안에서 모아 보여줍니다."))
        self.notification_status=QLabel("관리자 로그인 후 알림을 불러올 수 있습니다.")
        self.notification_status.setObjectName("muted")
        self.notification_status.setWordWrap(True)
        l.addWidget(self.notification_status)
        self.notification_table=QTableWidget(0,4)
        self.notification_table.setHorizontalHeaderLabels(["구분","발생 시각","내용","상세"])
        self.notification_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.notification_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.notification_table.setAlternatingRowColors(True)
        self.notification_table.setMaximumHeight(240)
        l.addWidget(self.notification_table)
        self.operational_alert_status=QLabel("운영 로그를 기반으로 확인이 필요한 신호를 정리합니다. 자동 차단이나 자동 삭제는 수행하지 않습니다.")
        self.operational_alert_status.setObjectName("muted")
        self.operational_alert_status.setWordWrap(True)
        l.addWidget(self.operational_alert_status)
        self.operational_alert_table=QTableWidget(0,4)
        self.operational_alert_table.setHorizontalHeaderLabels(["등급","유형","확인 항목","근거 / 상세"])
        self.operational_alert_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.operational_alert_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.operational_alert_table.setMaximumHeight(230)
        l.addWidget(self.operational_alert_table)
        l.addWidget(self.button("알림·운영 위험 신호 새로고침",self.load_admin_notifications))
        l.addWidget(self.button("회원·서비스 통계 새로고침",self.refresh_dashboard_stats,True))
        l.addWidget(self.title_block("기간별 운영 분석","최근 회원 활동 로그 기준 · 최대 200건 · 전체 기간 통계가 아닌 조회된 기록의 집계입니다."))
        analytics_tools=QHBoxLayout()
        self.analytics_days=7
        analytics_tools.addWidget(QLabel("조회 기간"))
        for days,label in ((7,"최근 7일"),(30,"최근 30일"),(90,"최근 90일"),(365,"최근 1년")):
            analytics_tools.addWidget(self.button(label,lambda checked=False,d=days:self.set_analytics_period(d),days==7))
        analytics_tools.addStretch()
        analytics_tools.addWidget(self.button("CSV 내보내기",self.export_activity_analytics_csv))
        analytics_tools.addWidget(self.button("PDF 운영 보고서",self.export_operations_pdf))
        analytics_tools.addWidget(self.button("분석 새로고침",self.refresh_activity_analytics))
        l.addLayout(analytics_tools)
        analytics_cards=QGridLayout(); analytics_cards.setSpacing(8)
        self.analytics_total=Card("기간 내 활동 기록","-","최근 활동 로그 기준")
        self.analytics_signups=Card("회원가입 기록","-","활동 로그에 남은 가입")
        self.analytics_logins=Card("로그인 기록","-","활동 로그에 남은 로그인")
        for i,card in enumerate((self.analytics_total,self.analytics_signups,self.analytics_logins)):
            analytics_cards.addWidget(card,0,i)
        l.addLayout(analytics_cards)
        self.analytics_chart=QTableWidget(0,4)
        self.analytics_chart.setHorizontalHeaderLabels(["날짜","회원가입 추이","로그인 추이","기타 활동"])
        self.analytics_chart.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.analytics_chart.setEditTriggers(QTableWidget.NoEditTriggers)
        self.analytics_chart.setMaximumHeight(260)
        l.addWidget(self.analytics_chart)
        self.analytics_table=QTableWidget(0,4)
        self.analytics_table.setHorizontalHeaderLabels(["날짜","회원가입","로그인","기타 활동"])
        self.analytics_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.analytics_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.analytics_table.setAlternatingRowColors(True)
        self.analytics_table.setMaximumHeight(250)
        l.addWidget(self.analytics_table)
        l.addWidget(QLabel("최근 가입 회원"))
        self.recent_members=QTableWidget(0,4)
        self.recent_members.setHorizontalHeaderLabels(["이메일","이름","닉네임","가입일"])
        self.recent_members.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.recent_members.setWordWrap(True)
        self.recent_members.verticalHeader().setDefaultSectionSize(34)
        self.recent_members.setEditTriggers(QTableWidget.NoEditTriggers)
        self.recent_members.setMaximumHeight(190)
        l.addWidget(self.recent_members)
        l.addWidget(self.button("전체 연결 상태 확인",self.refresh_dashboard))
        l.addWidget(QLabel("최근 작업")); l.addWidget(self.log)
        l.addStretch()
        scroll.setWidget(w)
        return scroll
    def load_admin_notifications(self):
        if not hasattr(self,"notification_table"): return
        if not self.store.admin_session().get("access_token"):
            self.notification_status.setText("관리자 로그인 후 알림을 확인할 수 있습니다.")
            self.notification_table.setRowCount(0)
            return
        caps=getattr(self,"admin_capabilities",set())
        tasks=[]
        if "activity_logs_read" in caps: tasks.append(("활동",self.admin_users.list_activity_logs))
        if "error_logs_read" in caps: tasks.append(("오류",self.admin_users.list_error_logs))
        if "security_logs_read" in caps: tasks.append(("보안",self.admin_users.list_security_events))
        if not tasks:
            self.notification_status.setText("알림 조회 권한이 없습니다.")
            self.notification_table.setRowCount(0)
            return
        self.notification_status.setText("최근 운영 알림을 불러오는 중...")
        def work():
            combined=[]
            failures=[]
            backup_summary=self.store.backup_storage_summary()
            cfg=self.store.load()
            interval=max(0,int(cfg.get("auto_backup_interval_hours",0) or 0))
            backup_summary["stale_after_hours"]=max(24,interval*2) if interval else 168
            alert_sources={"member":[],"error":[],"security":[],"backup":[],
                           "local_security":self.store.load_security_events(),
                           "backup_summary":backup_summary}
            for category,fn in tasks:
                try:
                    rows=fn() or []
                    source_key={"활동":"member","오류":"error","보안":"security"}.get(category)
                    if source_key: alert_sources[source_key]=rows
                    for row in rows[:200]:
                        if category=="활동":
                            action=str(row.get("action") or "회원 활동")
                            if not any(word in action for word in ("가입","로그인","탈퇴","차단","삭제","변경")):
                                continue
                            detail=row.get("email") or row.get("user_id") or "-"
                        elif category=="오류":
                            action=str(row.get("message") or "시스템 오류")
                            detail=str(row.get("source") or "관리자 API")
                        else:
                            action=str(row.get("event_type") or "보안 이벤트")
                            detail=str(row.get("result") or "-")+" · "+str(row.get("email") or "-")
                        combined.append({"category":category,"created_at":row.get("created_at") or "",
                                         "message":action,"detail":detail})
                except Exception as exc:
                    failures.append(category+": "+str(exc))
            combined.sort(key=lambda row:row.get("created_at") or "",reverse=True)
            alert_sources["backup"]=[dict(row) for row in self.store.load_backup_events()]
            return combined[:50],failures,build_operational_alerts(alert_sources)
        def done(result,error):
            if error:
                self.notification_status.setText("알림 조회 실패: "+error)
                return
            rows,failures,alerts=result
            self.notification_table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                values=[row["category"],str(row["created_at"])[:19].replace("T"," "),
                        row["message"],row["detail"]]
                for j,value in enumerate(values):
                    self.notification_table.setItem(i,j,QTableWidgetItem(str(value)[:500]))
            suffix=(" · 일부 조회 실패: "+" / ".join(failures)) if failures else ""
            self.notification_status.setText(f"최근 운영 알림 {len(rows)}건 표시 · 실시간 푸시가 아닌 새로고침 기반입니다."+suffix)
            self.operational_alert_table.setRowCount(len(alerts))
            for i,alert in enumerate(alerts):
                values=[alert["level"],alert["category"],alert["title"],alert["detail"]]
                for j,value in enumerate(values):
                    self.operational_alert_table.setItem(i,j,QTableWidgetItem(str(value)[:500]))
            risk_count=sum(1 for item in alerts if item["level"]=="위험")
            self.operational_alert_status.setText(
                f"운영 확인 신호 {len(alerts)}건 · 위험 {risk_count}건 · 기존 로그 기반 참고 정보이며 자동 조치는 실행하지 않습니다.")

        self.run_async(work,done)

    def refresh_operational_health(self):
        """Refresh authenticated API health and local backup freshness indicators."""
        if hasattr(self, "admin_api_card"):
            session = self.store.admin_session()
            if not session.get("access_token"):
                self.admin_api_card.set_value("로그인 필요", "회원 관리에서 관리자 로그인")
            else:
                self.admin_api_card.set_value("확인 중...", "관리자 인증 및 서버 권한 확인")
                def api_done(info, error):
                    if error:
                        self.admin_api_card.set_value("점검 필요", str(error)[:180])
                        return
                    role = "최고 관리자" if info.get("role") == "super_admin" else "일반 관리자"
                    email = info.get("email") or session.get("email") or "관리자"
                    self.admin_api_card.set_value("정상", f"{role} · {email}")
                self.run_async(self.admin_users.get_admin_info, api_done)

        if hasattr(self, "backup_health_card"):
            cfg = self.store.load()
            interval = int(cfg.get("auto_backup_interval_hours", 0) or 0)
            last_text = cfg.get("last_auto_backup_at")
            if interval <= 0:
                history = self.store.load_backup_history()
                latest = history[0] if history else None
                if latest:
                    stamp = str(latest.get("created_at") or "-")[:19].replace("T", " ")
                    self.backup_health_card.set_value("수동 백업 모드", f"최근 백업 {stamp} · 자동 백업 꺼짐")
                else:
                    self.backup_health_card.set_value("백업 기록 없음", "자동 백업을 설정하거나 수동 백업을 생성하세요.")
            elif not last_text:
                self.backup_health_card.set_value("첫 백업 대기", f"자동 백업 {interval}시간 간격 · 프로그램 실행 및 관리자 로그인 필요")
            else:
                try:
                    last = datetime.fromisoformat(str(last_text).replace("Z", "+00:00"))
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    age_hours = max(0, (datetime.now(timezone.utc) - last.astimezone(timezone.utc)).total_seconds() / 3600)
                    stamp = last.astimezone().strftime("%Y-%m-%d %H:%M")
                    if age_hours > interval * 2:
                        self.backup_health_card.set_value("백업 확인 필요", f"마지막 자동 백업 {stamp} · 약 {age_hours:.1f}시간 경과")
                    else:
                        self.backup_health_card.set_value("정상", f"마지막 자동 백업 {stamp} · 약 {age_hours:.1f}시간 전")
                except Exception:
                    self.backup_health_card.set_value("백업 시각 확인 필요", "저장된 자동 백업 시각을 읽을 수 없습니다.")
            self.backup_health_card.setToolTip("백업 파일은 이 PC에만 저장됩니다. 관리자 프로그램이 실행 중이고 data_read 권한으로 로그인한 동안 자동 백업이 작동합니다.")

    def refresh_dashboard(self):
        self.refresh_operational_health()
        self.sup_card.set_value("확인 중...")
        self.gh_card.set_value("확인 중...")
        self.run_async(self.supabase.health, lambda r,e: self.sup_card.set_value("연결 정상" if r else "연결 실패", "Supabase Auth API 응답" if r else (e or "주소와 공개 키를 확인하세요.")))
        def gh():
            info=self.github.repo_info()
            runs=self.github.latest_runs()
            return info,latest_workflow_run(runs,"pages build and deployment"),latest_workflow_run(runs,"quality checks")
        def done(result,error):
            if error:
                self.gh_card.set_value("연결 실패",error); self.pages_card.set_value("확인 불가"); self.log_line("GitHub: "+error); return
            info,pages_run,quality_run=result
            self.gh_card.set_value(info.get("full_name","연결됨"),"기본 브랜치: "+info.get("default_branch","-"))
            if pages_run:
                self.pages_card.set_value(pages_run.get("conclusion") or pages_run.get("status"),
                    str(pages_run.get("created_at") or "")[:19].replace("T"," "))
            else: self.pages_card.set_value("기록 없음","Pages 배포 실행 내역 없음")
            if quality_run:
                self.quality_card.set_value(quality_run.get("conclusion") or quality_run.get("status"),
                    str(quality_run.get("created_at") or "")[:19].replace("T"," "))
            else: self.quality_card.set_value("기록 없음","품질 검사 실행 내역 없음")
            self.log_line("GitHub 저장소 연결 확인 완료")
        self.run_async(gh,done)
        self.refresh_dashboard_stats()
    def set_analytics_period(self, days):
        self.analytics_days=days
        self.refresh_activity_analytics()

    def refresh_activity_analytics(self):
        if not self.store.admin_session().get("access_token"):
            self.analytics_total.set_value("로그인 필요","회원 관리에서 관리자 로그인")
            self.analytics_signups.set_value("로그인 필요")
            self.analytics_logins.set_value("로그인 필요")
            self.analytics_table.setRowCount(0)
            return
        if "activity_logs_read" not in getattr(self, "admin_capabilities", set()):
            self.analytics_total.set_value("권한 없음", "활동 로그 조회 권한이 필요합니다.")
            self.analytics_signups.set_value("권한 없음")
            self.analytics_logins.set_value("권한 없음")
            self.analytics_table.setRowCount(0)
            self.analytics_chart.setRowCount(0)
            return
        self.analytics_total.set_value("조회 중...")
        self.analytics_signups.set_value("조회 중...")
        self.analytics_logins.set_value("조회 중...")
        self.run_async(lambda:self.admin_users.list_activity_analytics(self.analytics_days),self.render_activity_analytics)

    def render_activity_analytics(self, rows, error):
        if error:
            for card in (self.analytics_total,self.analytics_signups,self.analytics_logins):
                card.set_value("조회 실패",error)
            self.analytics_table.setRowCount(0)
            return
        from collections import defaultdict
        days=self.analytics_days
        today=datetime.now().astimezone().date()
        start=today-timedelta(days=days-1)
        daily=defaultdict(lambda:{"signup":0,"login":0,"other":0})
        total=signups=logins=0
        for row in (rows or []):
            stamp=row.get("created_at") or ""
            try:
                day=datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone().date()
            except Exception:
                continue
            if day<start or day>today:
                continue
            action=str(row.get("action") or "")
            bucket="signup" if "회원가입" in action else ("login" if "로그인" in action else "other")
            daily[day][bucket]+=1
            total+=1
            if bucket=="signup": signups+=1
            elif bucket=="login": logins+=1
        capped=len(rows or [])>=10000
        self.analytics_total.set_value(f"{total:,}건",f"최근 {days}일 · "+("최대 10,000건 조회 제한" if capped else "기간 내 조회된 활동 전체"))
        self.analytics_signups.set_value(f"{signups:,}건","회원가입 활동 로그")
        self.analytics_logins.set_value(f"{logins:,}건","로그인 활동 로그")
        self.analytics_table.setRowCount(days)
        self.analytics_chart.setRowCount(days)
        maxima={key:max([daily[start+timedelta(days=i)][key] for i in range(days)]+[1])
                for key in ("signup","login","other")}
        for index in range(days):
            day=start+timedelta(days=index)
            values=[day.isoformat(),daily[day]["signup"],daily[day]["login"],daily[day]["other"]]
            self.analytics_table.setItem(index,0,QTableWidgetItem(values[0]))
            self.analytics_chart.setItem(index,0,QTableWidgetItem(values[0][5:]))
            for col,key in enumerate(("signup","login","other"),start=1):
                value=values[col]
                self.analytics_table.setItem(index,col,QTableWidgetItem(str(value)))
                bar=QProgressBar()
                bar.setRange(0,maxima[key])
                bar.setValue(value)
                bar.setFormat(f"{value:,}건")
                self.analytics_chart.setCellWidget(index,col,bar)
        self.analytics_table.scrollToBottom()
        self.log_line(f"기간별 운영 분석 갱신 완료 · 최근 {days}일 · 활동 {total}건")

    def export_activity_analytics_csv(self):
        if self.analytics_table.rowCount()==0:
            QMessageBox.information(self,"내보내기","먼저 운영 분석을 새로고침해 주세요.")
            return
        path,_=QFileDialog.getSaveFileName(self,"운영 분석 CSV 저장",
            f"MOAMOA_운영분석_{self.analytics_days}일.csv","CSV 파일 (*.csv)")
        if not path:
            return
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as file:
                writer=csv.writer(file)
                writer.writerow(["날짜","회원가입","로그인","기타 활동"])
                for row in range(self.analytics_table.rowCount()):
                    writer.writerow([
                        self.analytics_table.item(row,col).text() if self.analytics_table.item(row,col) else ""
                        for col in range(self.analytics_table.columnCount())
                    ])
            QMessageBox.information(self,"내보내기 완료",f"운영 분석 데이터를 저장했습니다.\\n{path}")
            self.log_line(f"운영 분석 CSV 내보내기 완료 · 최근 {self.analytics_days}일")
        except Exception as exc:
            QMessageBox.critical(self,"내보내기 실패",str(exc))

    def export_operations_pdf(self):
        if not getattr(self,"analytics_table",None) or self.analytics_table.rowCount()==0:
            QMessageBox.information(self,"PDF 보고서","먼저 운영 분석을 새로고침해 주세요."); return
        path,_=QFileDialog.getSaveFileName(self,"MOAMOA 운영 보고서 저장",
            f"MOAMOA_운영보고서_{self.analytics_days}일.pdf","PDF 파일 (*.pdf)")
        if not path: return
        if not path.lower().endswith(".pdf"): path += ".pdf"
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            font_name="Helvetica"
            for font_path in (r"C:\Windows\Fonts\malgun.ttf",r"C:\Windows\Fonts\NanumGothic.ttf"):
                if os.path.exists(font_path):
                    try: pdfmetrics.registerFont(TTFont("MOAMOAKorean",font_path)); font_name="MOAMOAKorean"; break
                    except Exception: pass
            styles=getSampleStyleSheet()
            title_style=ParagraphStyle("MOAMOATitle",parent=styles["Title"],fontName=font_name,fontSize=18,leading=24)
            body_style=ParagraphStyle("MOAMOABody",parent=styles["BodyText"],fontName=font_name,fontSize=8,leading=12)
            story=[Paragraph("MOAMOA 운영 분석 보고서",title_style),
                Paragraph(f"작성 시각: {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')} · 분석 기간: 최근 {self.analytics_days}일",body_style),
                Spacer(1,5*mm)]
            summary=[["항목","집계"],["전체 활동 기록",self.analytics_total.value.text()],
                     ["회원가입",self.analytics_signups.value.text()],["로그인",self.analytics_logins.value.text()]]
            table=Table(summary,colWidths=[55*mm,90*mm])
            table.setStyle(TableStyle([("FONTNAME",(0,0),(-1,-1),font_name),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#493443")),
                ("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#D8CDD4")),
                ("PADDING",(0,0),(-1,-1),6),("FONTSIZE",(0,0),(-1,-1),8)]))
            story += [table,Spacer(1,6*mm),Paragraph("일자별 활동 추이",ParagraphStyle("MOAMOASection",parent=styles["Heading2"],fontName=font_name))]
            daily=[["날짜","회원가입","로그인","기타 활동"]]
            for row in range(self.analytics_table.rowCount()):
                daily.append([self.analytics_table.item(row,col).text() if self.analytics_table.item(row,col) else "" for col in range(4)])
            daily_table=Table(daily,repeatRows=1,colWidths=[35*mm,35*mm,35*mm,35*mm])
            daily_table.setStyle(TableStyle([("FONTNAME",(0,0),(-1,-1),font_name),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#493443")),
                ("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.3,colors.HexColor("#D8CDD4")),
                ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F8F4F6")]),("ALIGN",(1,1),(-1,-1),"RIGHT"),
                ("FONTSIZE",(0,0),(-1,-1),7),("PADDING",(0,0),(-1,-1),4)]))
            story += [daily_table,Spacer(1,6*mm)]
            workload=getattr(self,"admin_workload_table",None)
            if workload and workload.rowCount():
                story.append(Paragraph("관리자별 작업량 (최근 조회된 활동 로그 기준)",ParagraphStyle("MOAMOAWTitle",parent=styles["Heading2"],fontName=font_name)))
                admin_rows=[["관리자 이메일","권한","작업 건수","최근 활동"]]
                for row in range(workload.rowCount()):
                    admin_rows.append([workload.item(row,col).text() if workload.item(row,col) else "" for col in range(4)])
                admin_table=Table(admin_rows,repeatRows=1,colWidths=[65*mm,30*mm,25*mm,55*mm])
                admin_table.setStyle(TableStyle([("FONTNAME",(0,0),(-1,-1),font_name),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#493443")),
                    ("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.3,colors.HexColor("#D8CDD4")),
                    ("FONTSIZE",(0,0),(-1,-1),7),("PADDING",(0,0),(-1,-1),4)]))
                story.append(admin_table)
            SimpleDocTemplate(path,pagesize=landscape(A4),rightMargin=15*mm,leftMargin=15*mm,topMargin=15*mm,bottomMargin=15*mm).build(story)
            self.log_line(f"PDF 운영 보고서 생성 완료 · 최근 {self.analytics_days}일")
            QMessageBox.information(self,"PDF 저장 완료",f"운영 보고서를 저장했습니다.\\n{path}")
        except Exception as exc: QMessageBox.warning(self,"PDF 생성 실패",str(exc))

    def refresh_dashboard_stats(self):
        session=self.store.admin_session()
        if not session.get("access_token"):
            for card in (self.stat_users,self.stat_today,self.stat_verified,self.stat_banned,
                         self.stat_owned,self.stat_draws,self.stat_attendance,self.stat_cart,
                         self.stat_server_draws,self.stat_server_attendance):
                card.set_value("로그인 필요","회원 관리에서 관리자 로그인")
            self.recent_members.setRowCount(0)
            return
        caps = getattr(self, "admin_capabilities", set())
        if not {"members_read", "data_read"}.issubset(caps):
            for card in (self.stat_users,self.stat_today,self.stat_verified,self.stat_banned,
                         self.stat_owned,self.stat_draws,self.stat_attendance,self.stat_cart,
                         self.stat_server_draws,self.stat_server_attendance):
                card.set_value("권한 제한", "회원 조회 및 데이터 조회 권한이 모두 필요합니다.")
            self.recent_members.setRowCount(0)
            self.server_character_stats_table.setRowCount(0)
            return
        for card in (self.stat_users,self.stat_today,self.stat_verified,self.stat_banned,
                     self.stat_owned,self.stat_draws,self.stat_attendance,self.stat_cart,
                     self.stat_server_draws,self.stat_server_attendance):
            card.set_value("조회 중...")
        self.refresh_activity_analytics()
        def work():
            # Dashboard KPIs must represent the complete dataset, not only the
            # first visible page in the member/data management tables.
            users=self.admin_users.list_all_users()
            records=self.admin_users.list_all_data()
            server_draws=[]
            server_attendance=[]
            server_error=""
            try:
                server_draws=self.admin_users.list_server_gacha_draws()
                server_attendance=self.admin_users.list_server_attendance()
            except Exception as exc:
                server_error=str(exc)
            return users,records,server_draws,server_attendance,server_error
        def done(result,error):
            if error:
                for card in (self.stat_users,self.stat_today,self.stat_verified,self.stat_banned,
                             self.stat_owned,self.stat_draws,self.stat_attendance,self.stat_cart,
                             self.stat_server_draws,self.stat_server_attendance):
                    card.set_value("조회 실패",error)
                self.server_character_stats_table.setRowCount(0)
                self.log_line("대시보드 통계 조회 실패: "+error)
                return
            users,records,server_draws,server_attendance,server_error=result
            today=datetime.now().date()
            today_count=0; verified=0; banned=0
            for u in users:
                created=u.get("created_at") or ""
                try:
                    if datetime.fromisoformat(created.replace("Z","+00:00")).astimezone().date()==today:
                        today_count+=1
                except Exception: pass
                if u.get("email_confirmed_at"): verified+=1
                until=u.get("banned_until") or ""
                try:
                    expiry=datetime.fromisoformat(until.replace("Z","+00:00"))
                    if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
                    if expiry>datetime.now(timezone.utc): banned+=1
                except Exception: pass
            self.stat_users.set_value(f"{len(users):,}명","전체 회원 페이지 조회 완료")
            self.stat_today.set_value(f"{today_count:,}명","오늘 가입 · 전체 회원 기준")
            self.stat_verified.set_value(f"{verified:,}명","전체 회원 기준")
            self.stat_banned.set_value(f"{banned:,}명","현재 차단 중 · 전체 회원 기준")
            totals={"owned":0,"history":0,"attendance":0,"cart":0}
            character_names={"tori":("토리","전설"),"mongi":("몽이","희귀"),
                             "paenggu":("팽구","일반"),"nabi":("나비","희귀"),
                             "ppiyak":("삐약","일반"),"mochi":("모찌","에픽")}
            owners={key:set() for key in character_names}
            draws={key:0 for key in character_names}
            for record in records:
                payload=record.get("payload") or {}
                for key in totals:
                    value=payload.get(key) or []
                    if isinstance(value,list): totals[key]+=len(value)
                user_id=str(record.get("user_id") or "")
                owned=payload.get("owned") or []
                if isinstance(owned,list):
                    for character_id in set(owned):
                        if character_id in owners: owners[character_id].add(user_id)
                history=payload.get("history") or []
                if isinstance(history,list):
                    for item in history:
                        if isinstance(item,dict) and item.get("id") in draws:
                            draws[item["id"]]+=1
            self.character_stats_table.setRowCount(len(character_names))
            denominator=max(1,len(records))
            ranking=sorted(character_names,key=lambda key:(len(owners[key]),draws[key]),reverse=True)
            for row,character_id in enumerate(ranking):
                name,rarity=character_names[character_id]
                values=[name,rarity,f"{len(owners[character_id]):,}명",
                        f"{draws[character_id]:,}회",f"{len(owners[character_id])/denominator*100:.1f}%"]
                for col,value in enumerate(values):
                    self.character_stats_table.setItem(row,col,QTableWidgetItem(str(value)))
            self.stat_owned.set_value(f"{totals['owned']:,}개","전체 회원 데이터 기준")
            self.stat_draws.set_value(f"{totals['history']:,}건","전체 회원 데이터 기준")
            self.stat_attendance.set_value(f"{totals['attendance']:,}건","전체 회원 데이터 기준")
            cart_units=0
            for record in records:
                payload=record.get("payload") or {}
                cart=payload.get("cart") or []
                if not isinstance(cart,list):
                    continue
                for item in cart:
                    if not isinstance(item,dict):
                        continue
                    try:
                        cart_units+=max(0,min(99,int(item.get("qty",1) or 1)))
                    except (TypeError,ValueError):
                        continue
            self.stat_cart.set_value(f"{cart_units:,}개","장바구니 상품 수량 합계 · 전체 회원 기준")
            verified_draws=[item for item in server_draws if not item.get("is_legacy")]
            legacy_draws=[item for item in server_draws if item.get("is_legacy")]
            self.stat_server_draws.set_value(
                f"{len(verified_draws):,}회",
                f"전체 페이지 조회 · 기존 기록 이관 {len(legacy_draws):,}건 제외")
            self.stat_server_attendance.set_value(
                f"{len(server_attendance):,}건","전체 페이지 조회 · 서버 승인 출석 원장 기준")
            if server_error:
                self.stat_server_draws.set_value("조회 실패",server_error)
                self.stat_server_attendance.set_value("조회 실패",server_error)
                self.server_character_stats_table.setRowCount(0)
            else:
                server_names={"tori":"토리","mongi":"몽이","paenggu":"팽구",
                              "nabi":"나비","ppiyak":"삐약","mochi":"모찌"}
                verified_counts={key:0 for key in server_names}
                legacy_counts={key:0 for key in server_names}
                for item in server_draws:
                    character_id=item.get("character_id")
                    if character_id not in server_names:
                        continue
                    target=legacy_counts if item.get("is_legacy") else verified_counts
                    target[character_id]+=1
                self.server_character_stats_table.setRowCount(len(server_names))
                order=sorted(server_names,key=lambda key:(verified_counts[key],legacy_counts[key]),reverse=True)
                for row,character_id in enumerate(order):
                    values=[server_names[character_id],f"{verified_counts[character_id]:,}회",
                            f"{legacy_counts[character_id]:,}건"]
                    for col,value in enumerate(values):
                        self.server_character_stats_table.setItem(row,col,QTableWidgetItem(value))
            recent=sorted(users,key=lambda u:u.get("created_at") or "",reverse=True)[:5]
            self.recent_members.setRowCount(len(recent))
            for i,u in enumerate(recent):
                meta=u.get("user_metadata") or {}
                vals=[u.get("email",""),meta.get("full_name",""),meta.get("nickname",""),(u.get("created_at") or "-")[:10]]
                for j,value in enumerate(vals): self.recent_members.setItem(i,j,QTableWidgetItem(str(value)))
            self.log_line(f"대시보드 전체 통계 갱신 완료 · 회원 {len(users)}명 / 데이터 {len(records)}건")
        self.run_async(work,done)
    def members_page(self):
        w=QWidget(); l=QVBoxLayout(w); l.setSpacing(10)
        l.addWidget(self.title_block("회원 관리","회원 검색부터 상세 확인, 운영 조치와 뽑기권 지급까지 업무별로 관리합니다."))
        auth=QGroupBox("관리자 로그인"); form=QFormLayout(auth)
        self.admin_email=QLineEdit(); self.admin_email.setPlaceholderText("관리자 이메일")
        self.admin_password=QLineEdit(); self.admin_password.setEchoMode(QLineEdit.Password); self.admin_password.setPlaceholderText("Supabase 로그인 비밀번호")
        session=self.store.admin_session()
        if session.get("email"): self.admin_email.setText(session["email"])
        form.addRow("이메일",self.admin_email); form.addRow("비밀번호",self.admin_password)
        authrow=QHBoxLayout()
        authrow.addWidget(self.button("관리자 로그인",self.admin_login,True))
        authrow.addWidget(self.button("로그아웃",self.admin_logout))
        authrow.addStretch(); form.addRow(authrow); l.addWidget(auth)
        self.member_status=QLabel("관리자 로그인 후 회원 목록을 불러올 수 있습니다."); self.member_status.setObjectName("muted"); self.member_status.setWordWrap(True); l.addWidget(self.member_status)
        self.admin_role_status=QLabel("권한: 로그인 필요"); self.admin_role_status.setObjectName("muted"); l.addWidget(self.admin_role_status)

        if not hasattr(self, "_permission_controls"): self._permission_controls = {}
        search_group=QGroupBox("회원 검색 및 목록")
        search_grid=QGridLayout(search_group)
        self.member_search=QLineEdit(); self.member_search.setPlaceholderText("이메일 / 이름 / 닉네임 검색 후 Enter")
        self.member_search.returnPressed.connect(self.load_members)
        search_grid.addWidget(self.member_search,0,0,1,3)
        refresh_button=self.button("검색 및 새로고침",self.load_members,True)
        self._permission_controls["검색 및 새로고침"]=("members_read",refresh_button)
        search_grid.addWidget(refresh_button,0,3)
        current_csv=self.button("현재 페이지 CSV",self.export_members_csv)
        all_csv=self.button("전체 회원 CSV",self.export_all_members_csv)
        self._permission_controls["현재 페이지 CSV"]=("members_read",current_csv)
        self._permission_controls["전체 회원 CSV"]=("members_read",all_csv)
        search_grid.addWidget(current_csv,1,0)
        search_grid.addWidget(all_csv,1,1)
        search_grid.addWidget(QLabel("회원 상태"),1,2)
        self.member_status_filter=QComboBox()
        self.member_status_filter.addItem("전체 상태","all")
        self.member_status_filter.addItem("인증 완료","verified")
        self.member_status_filter.addItem("미인증","unverified")
        self.member_status_filter.addItem("차단 중","banned")
        self.member_status_filter.addItem("정상","active")
        self.member_status_filter.currentIndexChanged.connect(self.filter_member_rows)
        search_grid.addWidget(self.member_status_filter,1,3)
        l.addWidget(search_group)

        action_group=QGroupBox("선택 회원 작업  ·  표에서 한 명 또는 여러 명을 선택하세요")
        action_grid=QGridLayout(action_group)
        edit_button=self.button("회원 정보 수정",self.edit_member)
        delete_button=self.button("회원 삭제",self.delete_member)
        detail_button=self.button("회원 상세 보기",self.show_member_detail)
        orders_button=self.button("회원 구매 내역",self.show_member_orders)
        tier_button=self.button("회원 등급 · 구매 실적",self.show_member_tier)
        self.member_activity_button=self.button("선택 회원 활동 이력",self.show_member_activity)
        self.member_activity_button.setVisible(False)
        batch_ban=self.button("선택 회원 일괄 차단",self.batch_ban_members)
        batch_unban=self.button("선택 회원 일괄 해제",self.batch_unban_members)
        ban_button=self.button("회원 차단",self.ban_member)
        unban_button=self.button("차단 해제",self.unban_member)
        for label,capability,button in (
            ("회원 정보 수정","members_edit",edit_button),
            ("회원 삭제","members_delete",delete_button),
            ("회원 상세 보기","members_read",detail_button),
            ("회원 구매 내역","orders_read",orders_button),
            ("회원 등급·구매 실적","members_read",tier_button),
            ("선택 회원 일괄 차단","members_ban",batch_ban),
            ("선택 회원 일괄 해제","members_ban",batch_unban),
            ("회원 차단","members_ban",ban_button),
            ("차단 해제","members_ban",unban_button),
        ):
            self._permission_controls[label]=(capability,button)
        action_buttons=[
            edit_button,detail_button,orders_button,
            tier_button,self.member_activity_button,delete_button,
            ban_button,unban_button,batch_ban,batch_unban
        ]
        for index,button in enumerate(action_buttons):
            action_grid.addWidget(button,index//3,index%3)
        l.addWidget(action_group)

        ticket_group=QGroupBox("뽑기권 관리")
        ticket_row=QHBoxLayout(ticket_group)
        ticket_note=QLabel("선택한 회원에게 유료 구매와 별개로 뽑기권을 무상 지급합니다.")
        ticket_note.setObjectName("muted"); ticket_note.setWordWrap(True)
        ticket_row.addWidget(ticket_note,1)
        grant_tickets_button=self.button("선택 회원에게 뽑기권 지급",self.grant_member_gacha_tickets,True)
        self._permission_controls["뽑기권 무상 지급"]=("members_edit",grant_tickets_button)
        ticket_row.addWidget(grant_tickets_button)
        l.addWidget(ticket_group)

        page_tools=QHBoxLayout()
        self.member_page=1
        self.member_page_status=QLabel("페이지 정보 대기 중")
        page_tools.addWidget(self.member_page_status)
        page_tools.addStretch()
        page_tools.addWidget(self.button("이전 페이지",self.previous_member_page))
        page_tools.addWidget(self.button("다음 페이지",self.next_member_page))
        l.addLayout(page_tools)
        self.members_table=QTableWidget(0,8)
        self.members_table.setHorizontalHeaderLabels(["이메일","이름","닉네임","휴대폰","이메일 인증","계정 상태","가입일","최근 로그인"])
        self.members_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._member_map={}
        self.members_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.members_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.members_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.members_table.setAlternatingRowColors(True)
        self.members_table.setMinimumHeight(280)
        l.addWidget(self.members_table,1)
        security_note=QLabel("보안: 관리자 이메일 허용 목록(MOAMOA_ADMIN_EMAILS)에 등록된 계정만 접근할 수 있습니다. service_role 키는 서버에만 보관됩니다.")
        security_note.setObjectName("muted"); security_note.setWordWrap(True); l.addWidget(security_note)
        return w
    def admin_login(self):
        email=self.admin_email.text().strip(); password=self.admin_password.text()
        if not email or not password:
            QMessageBox.warning(self,"입력 확인","관리자 이메일과 비밀번호를 입력해 주세요."); return
        self.member_status.setText("로그인 확인 중...")
        def work():
            self.supabase.admin_login(email,password,self.store)
            info=self.admin_users.get_admin_info()
            self.admin_users.request({"action":"list","page":1,"perPage":1})
            return info
        def done(result,error):
            self.admin_password.clear()
            if error:
                self.store.record_security_event(email,"실패",str(error)[:300])
                self.store.clear_admin_session(); self.member_status.setText("로그인 실패: "+error)
                self.admin_role_status.setText("권한: 확인 실패")
                self.global_role_status.setText("권한: 확인 실패")
                return
            self.store.record_security_event(email,"성공","관리자 인증 완료")
            self.apply_admin_permissions(result)
            role=result.get("role","admin")
            role_label="최고 관리자" if role=="super_admin" else "일반 관리자"
            self.member_status.setText("관리자 인증 완료 · "+email)
            self.admin_role_status.setText(f"권한: {role_label} · 서버에서 권한을 검증합니다.")
            self.global_role_status.setText(f"권한: {role_label} · 서버 검증")
            self.log_line("관리자 인증 완료 · "+role_label)
            self.load_members()
            self.refresh_dashboard_stats()
            self.load_admin_notifications()
            self.refresh_operational_health()
            self.auto_backup_tick()
        self.run_async(work,done)
        self.admin_password.clear()
    def admin_logout(self):
        self.store.clear_admin_session(); self.members_table.setRowCount(0)
        self.apply_admin_permissions({})
        self.member_status.setText("로그아웃했습니다.")
        self.admin_role_status.setText("권한: 로그인 필요")
        self.global_role_status.setText("권한: 로그인 필요")
        if hasattr(self,"notification_table"):
            self.notification_table.setRowCount(0)
            self.notification_status.setText("관리자 로그인 후 알림을 확인할 수 있습니다.")
        self.refresh_operational_health()
        self.log_line("관리자 로그아웃")
    def previous_member_page(self):
        if self.member_page>1:
            self.member_page-=1
            self.load_members()

    def next_member_page(self):
        total=getattr(self,"_member_total",None)
        per_page=100
        if total is not None and self.member_page*per_page>=total:
            return
        if total is None and getattr(self,"_member_page_count",0)<per_page:
            return
        self.member_page+=1
        self.load_members()

    def load_members(self):
        session=self.store.admin_session()
        if not session.get("access_token"):
            self.member_status.setText("먼저 관리자 로그인을 해주세요."); return
        query=self.member_search.text()
        if query != getattr(self,"_member_last_query",""):
            self.member_page=1
            self._member_last_query=query
        self.member_status.setText(f"{self.member_page}페이지 회원 목록을 불러오는 중...")
        def done(result,error):
            if error:
                self.member_status.setText("조회 실패: "+error); return
            users=result.get("users",[])
            self._member_page_count=len(users)
            self._member_total=result.get("total")
            self.members_table.setRowCount(len(users))
            self._member_map={u.get('id'):u for u in users}
            self._member_cache=users
            for i,u in enumerate(users):
                meta=u.get("user_metadata") or {}
                confirmed=bool(u.get("email_confirmed_at") or u.get("confirmed_at"))
                banned_until=u.get("banned_until")
                account_status="정상"
                if banned_until:
                    try:
                        expiry=datetime.fromisoformat(str(banned_until).replace("Z","+00:00"))
                        if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
                        if expiry > datetime.now(timezone.utc): account_status="차단 중"
                    except Exception:
                        account_status="차단 설정 확인 필요"
                vals=[u.get("email",""),meta.get("full_name",""),meta.get("nickname",""),meta.get("phone",""),"인증 완료" if confirmed else "미인증",account_status,u.get("created_at","")[:10],(u.get("last_sign_in_at") or "-")[:10]]
                for j,v in enumerate(vals):
                    item=QTableWidgetItem(str(v))
                    if j==0: item.setData(Qt.UserRole,u.get("id"))
                    self.members_table.setItem(i,j,item)
            total_text=f"{self._member_total:,}명" if self._member_total is not None else "전체 인원 확인 불가"
            self.member_page_status.setText(f"{self.member_page}페이지 · {len(users)}명 표시 · 전체 {total_text}")
            self.filter_member_rows()
            search_note="검색 결과" if query.strip() else "회원 목록"
            limit_note=" · 검색 범위 100만 명 제한에 도달함" if result.get("search_limited") else ""
            self.member_status.setText(f"{search_note} {len(users)}명 표시 중 · 페이지당 최대 100명{limit_note}")
            self.log_line(f"회원 목록 {self.member_page}페이지 · {len(users)}명 조회")
        self.run_async(lambda:self.admin_users.list_users_page(self.member_page,100,query),done)
    def export_all_members_csv(self):
        if not self.store.admin_session().get("access_token"):
            QMessageBox.warning(self,"로그인 필요","전체 회원 내보내기는 관리자 로그인이 필요합니다.")
            return
        path,_=QFileDialog.getSaveFileName(self,"전체 회원 목록 CSV 저장","MOAMOA_전체회원목록.csv","CSV 파일 (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        self.member_status.setText("전체 회원 목록을 페이지 단위로 수집하는 중...")
        def done(users,error):
            if error:
                self.member_status.setText("전체 회원 조회 실패: "+error)
                QMessageBox.warning(self,"내보내기 실패",error)
                return
            try:
                with open(path,"w",newline="",encoding="utf-8-sig") as file:
                    writer=csv.writer(file)
                    writer.writerow(["이메일","이름","닉네임","휴대폰","주소","이메일 인증","계정 상태","가입일","최근 로그인","회원 ID"])
                    for u in users:
                        meta=u.get("user_metadata") or {}
                        until=u.get("banned_until") or ""
                        status="정상"
                        try:
                            expiry=datetime.fromisoformat(until.replace("Z","+00:00"))
                            if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
                            if expiry>datetime.now(timezone.utc): status="차단 중"
                        except Exception:
                            pass
                        writer.writerow([
                            u.get("email",""),meta.get("full_name",""),meta.get("nickname",""),
                            meta.get("phone",""),meta.get("address",""),
                            "인증 완료" if (u.get("email_confirmed_at") or u.get("confirmed_at")) else "미인증",
                            status,u.get("created_at",""),u.get("last_sign_in_at",""),u.get("id","")
                        ])
                self.member_status.setText(f"전체 회원 CSV 저장 완료 · {len(users):,}명")
                self.log_line(f"전체 회원 CSV 내보내기 완료 · {len(users):,}명")
                QMessageBox.information(self,"내보내기 완료",f"전체 회원 {len(users):,}명의 정보를 저장했습니다.\\n{path}")
            except Exception as exc:
                QMessageBox.warning(self,"내보내기 실패",str(exc))
        self.run_async(self.admin_users.list_all_users,done)

    def export_members_csv(self):
        if self.members_table.rowCount()==0:
            QMessageBox.information(self,"내보낼 회원 없음","먼저 회원 목록을 조회해 주세요.")
            return
        path,_=QFileDialog.getSaveFileName(self,"회원 목록 CSV 저장","MOAMOA_회원목록.csv","CSV 파일 (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as file:
                writer=csv.writer(file)
                writer.writerow(["이메일","이름","닉네임","휴대폰","이메일 인증","계정 상태","가입일","최근 로그인"])
                for row in range(self.members_table.rowCount()):
                    writer.writerow([
                        self.members_table.item(row,col).text() if self.members_table.item(row,col) else ""
                        for col in range(self.members_table.columnCount())
                    ])
            self.member_status.setText(f"회원 목록 CSV 저장 완료 · {self.members_table.rowCount()}명")
            QMessageBox.information(self,"내보내기 완료",f"회원 {self.members_table.rowCount()}명의 목록을 저장했습니다.\\n{path}")
            self.log_line(f"회원 목록 CSV 내보내기 완료 · {self.members_table.rowCount()}명")
        except Exception as exc:
            QMessageBox.warning(self,"내보내기 실패",str(exc))

    def filter_member_rows(self):
        if not hasattr(self,"members_table") or not hasattr(self,"member_status_filter"):
            return
        mode=self.member_status_filter.currentData()
        visible=0
        for row in range(self.members_table.rowCount()):
            verified=self.members_table.item(row,4).text()=="인증 완료" if self.members_table.item(row,4) else False
            status=self.members_table.item(row,5).text() if self.members_table.item(row,5) else ""
            show=(mode=="all" or
                  (mode=="verified" and verified) or
                  (mode=="unverified" and not verified) or
                  (mode=="banned" and status=="차단 중") or
                  (mode=="active" and status=="정상"))
            self.members_table.setRowHidden(row,not show)
            if show: visible+=1
        if hasattr(self,"member_page_status"):
            self.member_page_status.setToolTip(f"상태 필터 결과 {visible}명")

    def selected_member_ids(self):
        rows=sorted({index.row() for index in self.members_table.selectionModel().selectedRows()})
        selected=[]
        for row in rows:
            item=self.members_table.item(row,0)
            if item:
                user_id=item.data(Qt.UserRole)
                if user_id: selected.append((user_id,item.text()))
        return selected

    def show_member_detail(self):
        row=self.members_table.currentRow()
        if row<0:
            selected=self.members_table.selectionModel().selectedRows()
            row=selected[0].row() if selected else -1
        if row<0:
            QMessageBox.information(self,"회원 선택","상세 정보를 확인할 회원을 선택해 주세요.")
            return
        item=self.members_table.item(row,0)
        user_id=item.data(Qt.UserRole) if item else None
        user=getattr(self,"_member_map",{}).get(user_id,{})
        meta=user.get("user_metadata") or {}
        confirmed=bool(user.get("email_confirmed_at"))
        details=[
            f"이메일: {user.get('email','-')}",
            f"이름: {meta.get('full_name','-')}",
            f"닉네임: {meta.get('nickname','-')}",
            f"휴대폰: {meta.get('phone','-')}",
            f"주소: {meta.get('address','-')}",
            f"이메일 인증: {'완료' if confirmed else '미인증'}",
            f"계정 상태: {self.members_table.item(row,5).text() if self.members_table.item(row,5) else '-'}",
            f"가입일: {user.get('created_at','-')}",
            f"최근 로그인: {user.get('last_sign_in_at','-')}",
            f"회원 ID: {user_id or '-'}",
        ]
        QMessageBox.information(self,"회원 상세 정보","\\n".join(details))

    def show_member_orders(self):
        row=self.members_table.currentRow()
        if row<0:
            selected=self.members_table.selectionModel().selectedRows(); row=selected[0].row() if selected else -1
        if row<0: QMessageBox.information(self,"회원 선택","구매 내역을 확인할 회원을 선택해 주세요."); return
        item=self.members_table.item(row,0); user_id=item.data(Qt.UserRole) if item else None; email=item.text() if item else "선택 회원"
        if not user_id: QMessageBox.warning(self,"회원 정보","회원 ID를 확인할 수 없습니다."); return
        self.member_status.setText(email+" 회원의 구매 내역을 조회하는 중...")
        def done(rows,error):
            if error: QMessageBox.warning(self,"회원 구매 내역",str(error)); return
            rows=rows if isinstance(rows,list) else []
            dialog=QDialog(self); dialog.setWindowTitle("회원 구매 내역 · "+email); dialog.resize(980,560)
            layout=QVBoxLayout(dialog)
            report=build_member_order_export_rows(rows)
            summary=QLabel(f"전체 주문 {max(0,len(report)-7):,}건 · 확정 구매 {report[2][1]}건 · 확정 구매액 {int(report[3][1]):,}원")
            summary.setWordWrap(True); layout.addWidget(summary)
            table=QTableWidget(0,6); table.setHorizontalHeaderLabels(["주문번호","주문일","상품","결제 금액","상태","운송장"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setAlternatingRowColors(True); table.setRowCount(len(rows))
            for i,order in enumerate(rows):
                if not isinstance(order,dict): continue
                items=order.get("items") or []; names=[]
                if isinstance(items,list):
                    for entry in items:
                        if isinstance(entry,dict): names.append(str(entry.get("name") or entry.get("product_name") or entry.get("sku") or "상품"))
                try: amount=max(0,int(order.get("total_amount_krw",0) or 0))
                except (TypeError,ValueError,OverflowError): amount=0
                values=[order.get("order_number",""),str(order.get("created_at",""))[:19],", ".join(names) or "-",f"{amount:,}원",order.get("status",""),order.get("tracking_number","")]
                for j,value in enumerate(values): table.setItem(i,j,QTableWidgetItem(str(value)))
            layout.addWidget(table)
            if not rows: layout.addWidget(QLabel("이 회원의 주문 내역이 없습니다."))
            actions=QHBoxLayout()
            def export_history():
                path,_=QFileDialog.getSaveFileName(dialog,"회원 주문 이력 CSV 저장","MOAMOA_회원주문이력.csv","CSV 파일 (*.csv)")
                if not path:return
                if not path.lower().endswith(".csv"):path+=".csv"
                try:
                    with open(path,"w",newline="",encoding="utf-8-sig") as handle:
                        csv.writer(handle).writerows(report)
                    QMessageBox.information(dialog,"저장 완료","회원 주문 이력 보고서를 저장했습니다.\n"+path)
                except Exception as exc: QMessageBox.critical(dialog,"저장 실패",str(exc))
            export_button=QPushButton("주문 이력 CSV 저장"); export_button.clicked.connect(export_history)
            close=QPushButton("닫기"); close.clicked.connect(dialog.accept)
            actions.addWidget(export_button); actions.addStretch(); actions.addWidget(close); layout.addLayout(actions)
            dialog.exec()
        self.run_async(lambda:self.admin_users.list_member_orders(user_id),done)

    def show_member_tier(self):
        row=self.members_table.currentRow()
        if row<0:
            selected=self.members_table.selectionModel().selectedRows()
            row=selected[0].row() if selected else -1
        if row<0:
            QMessageBox.information(self,"회원 선택","등급을 확인할 회원을 선택해 주세요."); return
        item=self.members_table.item(row,0); user_id=item.data(Qt.UserRole) if item else None
        email=item.text() if item else "선택 회원"
        if not user_id:
            QMessageBox.warning(self,"회원 정보","회원 ID를 확인할 수 없습니다."); return
        self.member_status.setText(email+" 회원의 누적 구매 실적을 조회하는 중...")
        def done(result,error):
            if error:
                self.member_status.setText("구매 실적 조회 실패: "+error)
                QMessageBox.warning(self,"회원 등급",str(error)); return
            total=int(result.get("total_spend",0) or 0); count=int(result.get("order_count",0) or 0)
            next_tier=result.get("next_tier"); remaining=int(result.get("remaining",0) or 0)
            detail=[f"회원: {email}",f"회원 등급: {result.get('tier','일반')}",f"누적 구매액: {total:,}원",f"확정 주문: {count:,}건"]
            detail.append(f"다음 등급: {next_tier} · {remaining:,}원 추가 구매 필요" if next_tier else "최고 등급에 도달했습니다.")
            detail.append("등급 기준: 실버 5만원 · 골드 15만원 · VIP 30만원")
            detail.append("기준: 결제 완료 및 배송 진행/완료 주문 · 환불/취소 제외")
            if result.get("truncated"): detail.append("주의: 주문 조회 상한 20,000건에 도달하여 합계가 일부일 수 있습니다.")
            QMessageBox.information(self,"회원 등급·구매 실적","\\n".join(detail))
            self.member_status.setText(email+" 회원 구매 실적 조회 완료")
        self.run_async(lambda:self.admin_users.get_member_purchase_summary(user_id),done)

    def grant_member_gacha_tickets(self):
        selected=self.selected_member_ids()
        if not selected:
            QMessageBox.information(self,"회원 선택","뽑기권을 지급할 회원을 한 명 이상 선택해 주세요.")
            return
        amount,ok=QInputDialog.getInt(self,"뽑기권 무상 지급","회원 1명당 지급할 뽑기권 수량",1,1,10000,1)
        if not ok:return
        reason,ok=QInputDialog.getText(self,"지급 사유 입력","지급 사유 (예: 이벤트 당첨, 고객 보상)")
        if not ok:return
        reason=reason.strip()
        if len(reason)<2 or len(reason)>300:
            QMessageBox.warning(self,"지급 사유","지급 사유는 2~300자로 입력해 주세요.")
            return
        preview="\\n".join(email for _user_id,email in selected[:8])
        if len(selected)>8:preview+=f"\\n외 {len(selected)-8}명"
        answer=QMessageBox.question(
            self,"뽑기권 지급 확인",
            f"선택 회원 {len(selected)}명에게 각각 {amount:,}장을 무상 지급합니다.\\n"
            f"총 지급 예정: {len(selected)*amount:,}장\\n사유: {reason}\\n\\n{preview}",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        user_ids=[user_id for user_id,_email in selected]
        request_id=str(uuid.uuid4())
        self.member_status.setText(f"{len(selected)}명에게 뽑기권을 지급하는 중...")
        def done(result,error):
            if error:
                self.member_status.setText("뽑기권 지급 실패: "+str(error))
                QMessageBox.warning(self,"지급 실패",str(error));return
            results=result.get("results",[]) if isinstance(result,dict) else []
            success=[item for item in results if item.get("ok")]
            failed=[item for item in results if not item.get("ok")]
            self.member_status.setText(f"뽑기권 지급 완료 · 성공 {len(success)}명 · 실패 {len(failed)}명")
            details=[f"성공: {len(success)}명",f"실패: {len(failed)}명",f"1인당 지급: {amount:,}장",f"총 지급: {len(success)*amount:,}장"]
            if failed:details.append("실패 회원: "+", ".join(str(item.get("user_id",""))[:8] for item in failed[:10]))
            QMessageBox.information(self,"뽑기권 지급 결과","\\n".join(details))
            self.log_line(f"관리자 뽑기권 무상 지급 · {len(success)}명 · {amount}장씩 · {reason}")
        self.run_async(lambda:self.admin_users.grant_gacha_tickets(user_ids,amount,reason,request_id),done)

    def show_member_activity(self):
        row=self.members_table.currentRow()
        if row<0:
            selected=self.members_table.selectionModel().selectedRows()
            row=selected[0].row() if selected else -1
        if row<0:
            QMessageBox.information(self,"회원 선택","활동 이력을 확인할 회원을 선택해 주세요.")
            return
        item=self.members_table.item(row,0)
        user_id=item.data(Qt.UserRole) if item else None
        email=item.text() if item else "선택 회원"
        if not user_id:
            QMessageBox.warning(self,"회원 정보","회원 ID를 확인할 수 없습니다.")
            return
        if "activity_logs_read" not in getattr(self,"admin_capabilities",set()):
            QMessageBox.warning(self,"권한 없음","회원 활동 이력 조회 권한이 필요합니다.")
            return
        self.member_status.setText(email+" 회원의 활동 이력을 조회하는 중...")
        def done(rows,error):
            if error:
                self.member_status.setText("활동 이력 조회 실패: "+str(error))
                QMessageBox.warning(self,"활동 이력 조회 실패",str(error))
                return
            rows=rows or []
            safe_rows=[]
            sensitive=("phone","address","password","access_token","refresh_token","authorization","email","token","secret")
            for entry in rows[:100]:
                if not isinstance(entry,dict): continue
                details=entry.get("details") if isinstance(entry.get("details"),dict) else {}
                safe_details={str(key):value for key,value in details.items()
                              if not any(term in str(key).lower() for term in sensitive)}
                safe_rows.append({
                    "created_at":str(entry.get("created_at") or "-"),
                    "action":str(entry.get("action") or "활동")[:120],
                    "details":json.dumps(safe_details,ensure_ascii=False,default=str)[:1000]
                })
            self._member_activity_rows=safe_rows
            self._member_activity_email=email
            self.member_status.setText(f"{email} 활동 이력 {len(safe_rows)}건 조회 완료 · 최근 최대 100건")
            dialog=QDialog(self)
            dialog.setWindowTitle("회원 활동 이력")
            dialog.resize(980,560)
            layout=QVBoxLayout(dialog)
            heading=QLabel(f"{email} 회원의 최근 활동 기록 · 최대 100건")
            heading.setWordWrap(True)
            layout.addWidget(heading)
            table=QTableWidget(len(safe_rows),3)
            table.setHorizontalHeaderLabels(["발생 시각","활동","상세 정보"])
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setAlternatingRowColors(True)
            table.setWordWrap(True)
            table.setSortingEnabled(False)
            for index,entry in enumerate(safe_rows):
                stamp=entry["created_at"][:19].replace("T"," ")
                table.setItem(index,0,QTableWidgetItem(stamp))
                table.setItem(index,1,QTableWidgetItem(entry["action"]))
                table.setItem(index,2,QTableWidgetItem(entry["details"] or "-"))
            table.setColumnWidth(0,175)
            table.setColumnWidth(1,180)
            table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
            table.verticalHeader().setVisible(False)
            layout.addWidget(table)
            tools=QHBoxLayout()
            count=QLabel(f"총 {len(safe_rows)}건")
            tools.addWidget(count)
            tools.addStretch()
            export_button=QPushButton("CSV 내보내기")
            export_button.clicked.connect(self.export_member_activity_csv)
            close_button=QPushButton("닫기")
            close_button.clicked.connect(dialog.accept)
            tools.addWidget(export_button)
            tools.addWidget(close_button)
            layout.addLayout(tools)
            dialog.exec()
        self.run_async(lambda:self.admin_users.list_member_activity_logs(user_id),done)

    def export_member_activity_csv(self):
        rows=getattr(self,"_member_activity_rows",[])
        if not rows:
            QMessageBox.information(self,"내보낼 기록 없음","먼저 회원 활동 이력을 조회해 주세요.")
            return
        email=getattr(self,"_member_activity_email","member")
        safe_email="".join(ch for ch in email if ch.isalnum() or ch in "@._-")[:80] or "member"
        path,_=QFileDialog.getSaveFileName(
            self,"회원 활동 이력 CSV 저장",
            f"MOAMOA_회원활동_{safe_email}.csv","CSV 파일 (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path += ".csv"
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as file:
                writer=csv.writer(file)
                writer.writerow(["발생 시각","활동","상세 정보"])
                for entry in rows:
                    writer.writerow([entry["created_at"],entry["action"],entry["details"]])
            self.log_line(f"회원 활동 이력 CSV 내보내기 완료 · {len(rows)}건")
            QMessageBox.information(self,"내보내기 완료",f"회원 활동 이력 {len(rows)}건을 저장했습니다.\\n{path}")
        except Exception as exc:
            QMessageBox.warning(self,"내보내기 실패",str(exc))

    def batch_ban_members(self):
        selected=self.selected_member_ids()
        if not selected:
            QMessageBox.information(self,"회원 선택","Ctrl 또는 Shift를 이용해 차단할 회원을 여러 명 선택해 주세요.")
            return
        choices=["24시간","7일","30일","장기 차단(약 100년)"]
        choice,ok=QInputDialog.getItem(self,"일괄 회원 차단",f"선택한 {len(selected)}명의 차단 기간을 선택하세요.",choices,0,False)
        if not ok: return
        duration={"24시간":"24h","7일":"168h","30일":"720h","장기 차단(약 100년)":"876000h"}[choice]
        preview="\\n".join(email for _,email in selected[:8])
        if len(selected)>8: preview+=f"\\n외 {len(selected)-8}명"
        if QMessageBox.question(self,"일괄 차단 확인",
            f"선택한 {len(selected)}명을 {choice} 동안 차단할까요?\\n\\n{preview}",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.member_status.setText(f"{len(selected)}명 일괄 차단 처리 중...")
        def done(result,error):
            if error:
                self.member_status.setText("일괄 차단 실패: "+error)
                QMessageBox.warning(self,"일괄 차단 실패",error)
                return
            succeeded=result.get("succeeded",0); failed=result.get("failed",[])
            self.log_line(f"회원 일괄 차단 완료 · 성공 {succeeded}명 / 실패 {len(failed)}명")
            QMessageBox.information(self,"일괄 차단 결과",
                f"성공: {succeeded}명\\n실패: {len(failed)}명"+
                ("\\n\\n"+", ".join(x.get("email",x.get("user_id","")) for x in failed[:5]) if failed else ""))
            self.load_members()
        self.run_async(lambda:self.admin_users.batch_member_action([x[0] for x in selected],"ban",duration),done)

    def batch_unban_members(self):
        selected=self.selected_member_ids()
        if not selected:
            QMessageBox.information(self,"회원 선택","Ctrl 또는 Shift를 이용해 차단 해제할 회원을 여러 명 선택해 주세요.")
            return
        preview="\\n".join(email for _,email in selected[:8])
        if len(selected)>8: preview+=f"\\n외 {len(selected)-8}명"
        if QMessageBox.question(self,"일괄 차단 해제 확인",
            f"선택한 {len(selected)}명의 차단을 해제할까요?\\n\\n{preview}",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.member_status.setText(f"{len(selected)}명 일괄 차단 해제 처리 중...")
        def done(result,error):
            if error:
                self.member_status.setText("일괄 차단 해제 실패: "+error)
                QMessageBox.warning(self,"일괄 차단 해제 실패",error)
                return
            succeeded=result.get("succeeded",0); failed=result.get("failed",[])
            self.log_line(f"회원 일괄 차단 해제 완료 · 성공 {succeeded}명 / 실패 {len(failed)}명")
            QMessageBox.information(self,"일괄 차단 해제 결과",
                f"성공: {succeeded}명\\n실패: {len(failed)}명"+
                ("\\n\\n"+", ".join(x.get("email",x.get("user_id","")) for x in failed[:5]) if failed else ""))
            self.load_members()
        self.run_async(lambda:self.admin_users.batch_member_action([x[0] for x in selected],"unban"),done)

    def selected_member(self):
        row=self.members_table.currentRow()
        if row<0: return None
        item=self.members_table.item(row,0)
        if not item: return None
        user_id=item.data(Qt.UserRole)
        return next((u for u in getattr(self,"_member_cache",[]) if u.get("id")==user_id),{"id":user_id,"email":item.text(),"user_metadata":{}})
    def edit_member(self):
        row=self.members_table.currentRow()
        if row<0:
            QMessageBox.information(self,"회원 선택","수정할 회원을 먼저 선택해 주세요."); return
        email=self.members_table.item(row,0).text()
        user_id=self.members_table.item(row,0).data(Qt.UserRole)
        current=getattr(self,"_member_map",{}).get(user_id,{})
        meta=current.get("user_metadata") or {}
        fields=[("이름","full_name"),("닉네임","nickname"),("휴대폰","phone"),("주소","address")]
        profile={}
        for label,key in fields:
            value,ok=QInputDialog.getText(self,"회원 정보 수정",label,text=str(meta.get(key,"")))
            if not ok: return
            profile[key]=value.strip()
        if not profile["full_name"] or not profile["nickname"]:
            QMessageBox.warning(self,"입력 확인","이름과 닉네임은 필수입니다."); return
        self.member_status.setText("회원 정보를 저장하는 중...")
        def done(result,error):
            if error: self.member_status.setText("수정 실패: "+error); return
            self.member_status.setText(email+" 회원 정보 수정 완료"); self.load_members()
        self.run_async(lambda:self.admin_users.update_profile(user_id,profile),done)
    def ban_member(self):
        row=self.members_table.currentRow()
        if row<0:
            QMessageBox.information(self,"회원 선택","차단할 회원을 먼저 선택해 주세요."); return
        user_id=self.members_table.item(row,0).data(Qt.UserRole)
        email=self.members_table.item(row,0).text()
        current=getattr(self,"_member_map",{}).get(user_id,{})
        banned_until=current.get("banned_until") or ""
        if banned_until:
            try:
                expiry=datetime.fromisoformat(str(banned_until).replace("Z","+00:00"))
                if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
                if expiry > datetime.now(timezone.utc):
                    QMessageBox.information(self,"이미 차단된 회원","이 회원은 이미 차단 중입니다. 먼저 차단 해제를 진행해 주세요."); return
            except Exception:
                pass
        choices=["24시간","7일","30일","장기 차단(약 100년)"]
        choice,ok=QInputDialog.getItem(self,"회원 차단",f"{email} 회원의 차단 기간을 선택하세요.",choices,0,False)
        if not ok: return
        duration={"24시간":"24h","7일":"168h","30일":"720h","장기 차단(약 100년)":"876000h"}[choice]
        if QMessageBox.question(self,"회원 차단 확인",f"{email} 회원을 {choice} 동안 차단할까요?\n차단 중에는 해당 회원의 로그인 및 인증된 세션 이용이 제한됩니다.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.member_status.setText("회원 차단을 적용하는 중...")
        def done(result,error):
            if error: self.member_status.setText("차단 실패: "+error); QMessageBox.warning(self,"차단 실패",error); return
            self.log_line(f"회원 차단 적용: {email} ({choice})")
            self.load_members()
        self.run_async(lambda:self.admin_users.ban_user(user_id,duration),done)
    def unban_member(self):
        row=self.members_table.currentRow()
        if row<0:
            QMessageBox.information(self,"회원 선택","차단 해제할 회원을 먼저 선택해 주세요."); return
        user_id=self.members_table.item(row,0).data(Qt.UserRole)
        email=self.members_table.item(row,0).text()
        current=getattr(self,"_member_map",{}).get(user_id,{})
        banned_until=current.get("banned_until") or ""
        active=False
        try:
            expiry=datetime.fromisoformat(str(banned_until).replace("Z","+00:00"))
            if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
            active=expiry > datetime.now(timezone.utc)
        except Exception:
            pass
        if not active:
            QMessageBox.information(self,"차단 상태","선택한 회원은 현재 차단 중이 아닙니다."); return
        if QMessageBox.question(self,"차단 해제 확인",f"{email} 회원의 차단을 해제할까요?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.member_status.setText("차단을 해제하는 중...")
        def done(result,error):
            if error: self.member_status.setText("차단 해제 실패: "+error); QMessageBox.warning(self,"차단 해제 실패",error); return
            self.log_line("회원 차단 해제: "+email)
            self.load_members()
        self.run_async(lambda:self.admin_users.unban_user(user_id),done)
    def delete_member(self):
        row=self.members_table.currentRow()
        if row<0:
            QMessageBox.information(self,"회원 선택","삭제할 회원을 먼저 선택해 주세요."); return
        email=self.members_table.item(row,0).text()
        user_id=self.members_table.item(row,0).data(Qt.UserRole)
        if QMessageBox.question(self,"회원 계정 영구 삭제",f"{email} 계정을 영구 삭제할까요?\\n연결된 user_data도 함께 삭제되며 복구할 수 없습니다.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.member_status.setText("회원 계정을 삭제하는 중...")
        def done(result,error):
            if error: self.member_status.setText("삭제 실패: "+error); return
            self.member_status.setText(email+" 회원 계정 삭제 완료"); self.log_line("회원 계정 삭제: "+email); self.load_members()
        self.run_async(lambda:self.admin_users.delete_user(user_id),done)
    def data_page(self):
        w=QWidget(); l=QVBoxLayout(w)
        l.addWidget(self.title_block("데이터 관리","회원별 보유 캐릭터·뽑기·출석 데이터를 조회하고 JSON 파일로 백업하거나 복구합니다."))
        info=QLabel("안내: 백업 파일에는 회원별 서비스 데이터가 포함됩니다. 안전한 장소에 보관하고 외부에 공유하지 마세요.")
        info.setObjectName("muted"); l.addWidget(info)
        self.data_status=QLabel("관리자 로그인 후 데이터 목록을 불러올 수 있습니다.")
        self.data_status.setObjectName("muted"); l.addWidget(self.data_status)
        tools=QGridLayout(); tools.setHorizontalSpacing(8); tools.setVerticalSpacing(6)
        self.data_tools = QWidget(); self.data_tools.setLayout(tools)
        self.data_refresh_button = self.button("데이터 새로고침",self.load_data,True)
        self.data_export_selected_button = self.button("선택 회원 백업",lambda:self.export_data(True))
        self.data_export_all_button = self.button("전체 데이터 백업",lambda:self.export_data(False))
        self.data_restore_button = self.button("백업 파일 복구",self.import_data)
        for index,button in enumerate((self.data_refresh_button,self.data_export_selected_button,self.data_export_all_button,self.data_restore_button)):
            tools.addWidget(button,index//2,index%2)
        l.addWidget(self.data_tools)
        self.data_table=QTableWidget(0,7)
        self.data_table.setHorizontalHeaderLabels(["회원 ID","사용 여부","보유 캐릭터","뽑기 기록","출석 기록","장바구니","최근 수정"])
        self.data_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.data_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.data_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.data_table.setAlternatingRowColors(True)
        l.addWidget(self.data_table,1)
        l.addWidget(self.title_block("서버 검증 기록","서버가 직접 승인한 회원 무료 뽑기와 출석 기록입니다. 브라우저 저장 데이터와 분리된 원본 기록입니다."))
        self.server_records_status=QLabel("서버 검증 기록을 불러오려면 새로고침을 눌러 주세요.")
        self.server_records_status.setObjectName("muted")
        self.server_records_status.setWordWrap(True)
        l.addWidget(self.server_records_status)
        self.server_records_table=QTableWidget(0,5)
        self.server_records_table.setHorizontalHeaderLabels(["기록 종류","회원 ID","캐릭터 / 날짜","서버 처리 시각","상태"])
        self.server_records_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.server_records_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.server_records_table.setAlternatingRowColors(True)
        self.server_records_table.setMaximumHeight(260)
        l.addWidget(self.server_records_table)
        server_export_tools=QGridLayout(); server_export_tools.setHorizontalSpacing(8)
        server_export_tools.addWidget(self.button("서버 기록 새로고침",self.load_server_verified_records,True),0,0)
        server_export_tools.addWidget(self.button("서버 기록 CSV 내보내기",self.export_server_verified_records_csv),0,1)
        l.addLayout(server_export_tools)
        l.addWidget(self.title_block("회원별 서버 활동 요약","서버 승인 무료 뽑기와 출석 기록을 회원 단위로 묶어 확인합니다. 기존 기록 이관 뽑기는 신규 서버 승인 횟수와 분리합니다."))
        self.server_member_summary_table=QTableWidget(0,5)
        self.server_member_summary_table.setHorizontalHeaderLabels(["회원 ID","신규 서버 뽑기","기존 기록 이관","출석 일수","최근 출석"])
        self.server_member_summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.server_member_summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.server_member_summary_table.setAlternatingRowColors(True)
        self.server_member_summary_table.setMaximumHeight(260)
        l.addWidget(self.server_member_summary_table)
        l.addWidget(QLabel("로컬 백업 이력 · 이 PC의 MOAMOA Manager 폴더에 저장됩니다."))
        self.backup_storage_status=QLabel("백업 저장소 상태를 확인하는 중...")
        self.backup_storage_status.setObjectName("muted")
        self.backup_storage_status.setWordWrap(True)
        l.addWidget(self.backup_storage_status)
        backup_tools=QGridLayout(); backup_tools.setHorizontalSpacing(8); backup_tools.setVerticalSpacing(6)
        backup_actions=(self.button("현재 데이터 안전 백업",self.create_safety_backup,True),
                        self.button("백업 이력 새로고침",self.refresh_backup_history),
                        self.button("선택 백업 파일 열기",self.open_selected_backup),
                        self.button("선택 백업 무결성 검사",self.verify_selected_backup),
                        self.button("전체 백업 일괄 검사",self.verify_all_backups))
        for index,button in enumerate(backup_actions):
            backup_tools.addWidget(button,index//2,index%2)
        l.addLayout(backup_tools)
        self.backup_history_table=QTableWidget(0,4)
        self.backup_history_table.setHorizontalHeaderLabels(["백업 시각","백업 유형","데이터 건수","파일 경로"])
        self.backup_history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.backup_history_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.backup_history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.backup_history_table.setMaximumHeight(190)
        l.addWidget(self.backup_history_table)
        l.addWidget(QLabel("백업 오류 및 처리 이력"))
        self.backup_events_table=QTableWidget(0,3)
        self.backup_events_table.setHorizontalHeaderLabels(["발생 시각","결과","상세 내용"])
        self.backup_events_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.backup_events_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.backup_events_table.setMaximumHeight(150)
        l.addWidget(self.backup_events_table)
        l.addWidget(self.button("Supabase Table Editor 열기",lambda: QDesktopServices.openUrl(QUrl("https://supabase.com/dashboard/project/gugyczralmtvowfhulqe/editor"))))
        self._data_records=[]
        auto_box=QGroupBox("자동 백업 설정")
        auto_form=QFormLayout(auto_box)
        self.auto_backup_interval=QComboBox()
        for label,hours in [("사용 안 함",0),("6시간마다",6),("12시간마다",12),("24시간마다",24),("48시간마다",48)]:
            self.auto_backup_interval.addItem(label,hours)
        current_interval=int(self.cfg.get("auto_backup_interval_hours",0) or 0)
        interval_index=self.auto_backup_interval.findData(current_interval)
        self.auto_backup_interval.setCurrentIndex(max(0,interval_index))
        self.auto_backup_retention=QComboBox()
        for label,days in [("7일 보관",7),("30일 보관",30),("90일 보관",90),("180일 보관",180)]:
            self.auto_backup_retention.addItem(label,days)
        current_retention=int(self.cfg.get("auto_backup_retention_days",30) or 30)
        retention_index=self.auto_backup_retention.findData(current_retention)
        self.auto_backup_retention.setCurrentIndex(max(0,retention_index))
        auto_form.addRow("백업 주기",self.auto_backup_interval)
        auto_form.addRow("자동 백업 보관 기간",self.auto_backup_retention)
        auto_note=QLabel("프로그램이 실행 중이고 데이터 조회 권한이 있는 관리자가 로그인한 동안에만 자동 백업됩니다. 수동 백업은 자동 삭제되지 않습니다.")
        auto_note.setObjectName("muted"); auto_note.setWordWrap(True)
        auto_form.addRow(auto_note)
        auto_form.addRow(self.button("자동 백업 설정 저장",self.save_auto_backup_settings,True))
        l.addWidget(auto_box)
        self.refresh_backup_history()
        self.refresh_backup_events()
        return w
    def load_server_verified_records(self):
        if not hasattr(self,"server_records_table"): return
        if not self.store.admin_session().get("access_token"):
            self.server_records_status.setText("관리자 로그인 후 확인할 수 있습니다.")
            self.server_records_table.setRowCount(0)
            return
        if "data_read" not in getattr(self,"admin_capabilities",set()):
            self.server_records_status.setText("서버 검증 기록 조회 권한이 없습니다.")
            self.server_records_table.setRowCount(0)
            return
        self.server_records_status.setText("서버 검증 기록을 불러오는 중...")
        def work():
            draws=self.admin_users.list_server_gacha_draws()
            attendance=self.admin_users.list_server_attendance()
            rows=[]
            for item in draws:
                rows.append({"kind":"무료 뽑기","user_id":item.get("user_id",""),
                    "value":item.get("character_id",""),"time":item.get("drawn_at",""),"status":"기존 기록 이관" if item.get("is_legacy") else "서버 승인"})
            for item in attendance:
                rows.append({"kind":"출석체크","user_id":item.get("user_id",""),
                    "value":item.get("attendance_date",""),"time":item.get("checked_at",""),"status":"서버 승인"})
            rows.sort(key=lambda x:x.get("time") or "",reverse=True)
            members={}
            for item in draws:
                uid=str(item.get("user_id") or "")
                if not uid: continue
                entry=members.setdefault(uid,{"draws":0,"legacy":0,"attendance":0,"latest":""})
                if item.get("is_legacy"): entry["legacy"]+=1
                else: entry["draws"]+=1
            for item in attendance:
                uid=str(item.get("user_id") or "")
                if not uid: continue
                entry=members.setdefault(uid,{"draws":0,"legacy":0,"attendance":0,"latest":""})
                entry["attendance"]+=1
                day=str(item.get("attendance_date") or "")
                if day>entry["latest"]: entry["latest"]=day
            summary=[{"user_id":uid,**values} for uid,values in members.items()]
            summary.sort(key=lambda x:(x["draws"],x["attendance"],x["legacy"]),reverse=True)
            return rows[:1500],len(draws),len(attendance),summary,rows
        def done(result,error):
            if error:
                self.server_records_status.setText("조회 실패: "+error+" · SQL 적용 및 Edge Function 재배포 여부를 확인해 주세요.")
                return
            rows,draw_count,attendance_count,summary,all_rows=result
            self._server_verified_rows=all_rows
            self.server_records_table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                values=[row["kind"],row["user_id"],row["value"],
                    str(row["time"])[:19].replace("T"," "),row["status"]]
                for j,value in enumerate(values):
                    self.server_records_table.setItem(i,j,QTableWidgetItem(str(value)))
            self.server_records_status.setText(
                f"서버 검증 기록 · 무료 뽑기 {draw_count:,}건 · 출석 {attendance_count:,}건 · 최근 {len(rows):,}건 표시")
            self.server_member_summary_table.setRowCount(len(summary))
            for i,item in enumerate(summary):
                values=[item["user_id"],f'{item["draws"]:,}회',f'{item["legacy"]:,}건',
                        f'{item["attendance"]:,}일',item["latest"] or "-"]
                for j,value in enumerate(values):
                    self.server_member_summary_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.run_async(work,done)

    def export_server_verified_records_csv(self):
        rows=getattr(self,"_server_verified_rows",[])
        if not rows:
            QMessageBox.information(self,"내보내기","먼저 서버 검증 기록을 새로고침해 주세요."); return
        path,_=QFileDialog.getSaveFileName(self,"서버 검증 기록 CSV 저장",
            f"MOAMOA_서버검증기록_{datetime.now().strftime('%Y%m%d')}.csv","CSV 파일 (*.csv)")
        if not path: return
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as file:
                writer=csv.writer(file)
                writer.writerow(["기록 종류","회원 ID","캐릭터 또는 출석일","서버 처리 시각","상태"])
                for item in rows:
                    writer.writerow([item.get("kind",""),item.get("user_id",""),
                        item.get("value",""),item.get("time",""),item.get("status","")])
            QMessageBox.information(self,"내보내기 완료",f"서버 검증 기록을 저장했습니다.\\n{path}")
            self.log_line(f"서버 검증 기록 CSV 내보내기 완료 · {len(rows):,}건")
        except Exception as exc:
            QMessageBox.critical(self,"내보내기 실패",str(exc))

    def load_data(self):
        session=self.store.admin_session()
        if not session.get("access_token"):
            self.data_status.setText("먼저 회원 관리 페이지에서 관리자 로그인을 해주세요."); return
        self.data_status.setText("회원 데이터를 불러오는 중...")
        def done(result,error):
            if error:
                self.data_status.setText("데이터 조회 실패: "+error); return
            records=result.get("records",[])
            total=result.get("total")
            self._data_records=records
            self.data_table.setRowCount(len(records))
            for i,record in enumerate(records):
                payload=record.get("payload") or {}
                vals=[record.get("user_id",""),"사용함" if payload.get("used") else "미사용",
                    len(payload.get("owned") or []),len(payload.get("history") or []),
                    len(payload.get("attendance") or []),len(payload.get("cart") or []),
                    str(record.get("updated_at") or "-")[:19].replace("T"," ")]
                for j,value in enumerate(vals):
                    item=QTableWidgetItem(str(value))
                    if j==0: item.setData(Qt.UserRole,record.get("user_id"))
                    self.data_table.setItem(i,j,item)
            total_label=f"전체 {total}건 중 최신 {len(records)}건 표시" if total is not None else f"{len(records)}건 표시"
            self.data_status.setText(f"회원 데이터 조회 완료 · {total_label}. 전체 백업은 전체 데이터를 별도 수집합니다.")
            self.log_line(f"회원 데이터 목록 조회 · {len(records)}건 표시 / 전체 {total if total is not None else '확인 불가'}건")
        self.run_async(lambda:self.admin_users.list_data_page(1,500),done)
    def refresh_backup_history(self):
        if not hasattr(self,"backup_history_table"): return
        rows=self.store.load_backup_history()
        self.backup_history_table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                  row.get("label","백업"),row.get("record_count",0),row.get("path","")]
            for j,value in enumerate(vals):
                item=QTableWidgetItem(str(value))
                if j==0: item.setData(Qt.UserRole,row.get("path",""))
                self.backup_history_table.setItem(i,j,item)
        if hasattr(self,"data_status"):
            self.data_status.setToolTip(f"이 PC에 저장된 백업 이력 {len(rows)}건")
        if hasattr(self,"backup_storage_status"):
            try:
                summary=self.store.backup_storage_summary()
                size_mb=summary["total_bytes"]/(1024*1024)
                newest=datetime.fromtimestamp(summary["newest_mtime"]).astimezone().strftime("%Y-%m-%d %H:%M") if summary["newest_mtime"] else "없음"
                self.backup_storage_status.setText(
                    f"저장소 현황 · 백업 파일 {summary['file_count']:,}개 · 총 용량 {size_mb:.2f}MB · 최근 파일 {newest} · 파일이 없는 이력 {summary['missing_history_files']:,}건")
            except Exception as exc:
                self.backup_storage_status.setText("백업 저장소 현황을 읽지 못했습니다: "+str(exc))

    def refresh_backup_events(self):
        if not hasattr(self,"backup_events_table"): return
        rows=self.store.load_backup_events()
        self.backup_events_table.setRowCount(min(len(rows),30))
        for i,row in enumerate(rows[:30]):
            vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                  row.get("result","-"),row.get("message","-")]
            for j,value in enumerate(vals):
                self.backup_events_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.backup_events_table.setToolTip(f"이 PC에 저장된 백업 처리 이력 {len(rows)}건")

    def verify_selected_backup(self):
        row=self.backup_history_table.currentRow()
        if row<0:
            QMessageBox.information(self,"백업 선택","검사할 백업 파일을 먼저 선택해 주세요."); return
        item=self.backup_history_table.item(row,0)
        path=item.data(Qt.UserRole) if item else ""
        try:
            if not path or not __import__("pathlib").Path(path).is_file():
                raise ValueError("백업 파일을 찾을 수 없습니다.")
            file_size=os.path.getsize(path)
            if file_size > 100 * 1024 * 1024:
                raise ValueError("백업 파일은 100MB 이하만 검사할 수 있습니다.")
            with open(path,"r",encoding="utf-8") as handle:
                backup=json.load(handle)
            if not isinstance(backup,dict) or backup.get("format")!="MOAMOA_DATA_BACKUP" or backup.get("version")!=1:
                raise ValueError("MOAMOA 백업 형식 또는 버전이 올바르지 않습니다.")
            records=backup.get("records")
            if not isinstance(records,list):
                raise ValueError("백업 records 항목이 목록 형식이 아닙니다.")
            seen_ids=set()
            for record in records:
                if not isinstance(record,dict) or not isinstance(record.get("user_id"),str) or not record.get("user_id").strip() or not isinstance(record.get("payload"),dict):
                    raise ValueError("백업 내부의 회원 ID 또는 payload 형식이 올바르지 않습니다.")
                user_id=record["user_id"].strip()
                if user_id in seen_ids:
                    raise ValueError("중복 회원 ID가 포함된 백업 파일입니다.")
                seen_ids.add(user_id)
            expected=backup.get("sha256")
            if expected is not None:
                canonical=json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
                actual=hashlib.sha256(canonical).hexdigest()
                if not isinstance(expected,str) or not hmac.compare_digest(expected,actual):
                    raise ValueError("SHA-256 불일치: 파일이 손상되었거나 내용이 변경되었습니다.")
                self.store.record_backup_event("검증 성공",f"{path} · {len(records)}건 · SHA-256 일치")
                self.refresh_backup_events()
                QMessageBox.information(self,"무결성 검사 완료",f"정상 백업 파일입니다.\n회원 데이터: {len(records)}건\nSHA-256 검증: 일치")
            else:
                self.store.record_backup_event("구버전 확인",f"{path} · 체크섬 없음 · 구조 검사만 통과")
                self.refresh_backup_events()
                QMessageBox.warning(self,"구버전 백업",f"파일 구조는 정상입니다. 다만 SHA-256 체크섬이 없어 내용 무결성은 확인할 수 없습니다.\n회원 데이터: {len(records)}건")
        except Exception as exc:
            self.store.record_backup_event("검증 실패",f"{path}: {exc}")
            self.refresh_backup_events()
            QMessageBox.warning(self,"무결성 검사 실패",str(exc))


    def verify_all_backups(self):
        root=self.store.backup_dir()
        paths=sorted(root.glob("MOAMOA_backup_*.json"))
        if not paths:
            QMessageBox.information(self,"백업 검사","검사할 백업 파일이 없습니다.")
            return
        valid=0
        legacy=0
        invalid=[]
        skipped=0
        for path in paths:
            try:
                if path.is_symlink() or not path.is_file():
                    skipped+=1
                    continue
                if path.stat().st_size>100*1024*1024:
                    invalid.append(f"{path.name}: 100MB 검사 제한 초과")
                    continue
                with path.open("r",encoding="utf-8") as handle:
                    backup=json.load(handle)
                result=inspect_backup_integrity(backup)
                if result["valid"] and result.get("verified"):
                    valid+=1
                elif result["valid"]:
                    legacy+=1
                else:
                    invalid.append(f"{path.name}: {result['reason']}")
            except Exception as exc:
                invalid.append(f"{path.name}: {str(exc)[:180]}")
        self.store.record_backup_event("일괄 검사",f"전체 {len(paths)}개 · 체크섬 정상 {valid}개 · 구버전 구조 정상 {legacy}개 · 문제 {len(invalid)}개 · 건너뜀 {skipped}개")
        self.refresh_backup_events()
        self.refresh_backup_history()
        detail="\n".join(invalid[:20]) if invalid else "검사 대상 백업의 구조 검사가 모두 통과했습니다."
        if len(invalid)>20:
            detail+=f"\n그 외 {len(invalid)-20}개 문제는 생략했습니다."
        QMessageBox.information(self,"전체 백업 무결성 검사",
            f"검사 대상: {len(paths)}개\nSHA-256 정상: {valid}개\n구버전(구조만 정상): {legacy}개\n문제: {len(invalid)}개\n건너뜀: {skipped}개\n\n{detail}")

    def open_selected_backup(self):
        row=self.backup_history_table.currentRow()
        if row<0:
            QMessageBox.information(self,"백업 선택","열 백업 파일을 먼저 선택해 주세요."); return
        item=self.backup_history_table.item(row,0)
        path=item.data(Qt.UserRole) if item else ""
        if not path or not __import__("pathlib").Path(path).exists():
            QMessageBox.warning(self,"파일 확인","백업 파일을 찾을 수 없습니다."); return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def create_safety_backup(self):
        if not self._data_records:
            QMessageBox.information(self,"백업할 데이터 없음","먼저 데이터 새로고침을 눌러 최신 데이터를 불러와 주세요."); return
        try:
            path=self.store.create_local_backup(self._data_records,"수동 안전 백업")
            self.refresh_backup_history()
            self.refresh_operational_health()
            self.data_status.setText(f"안전 백업 완료 · {len(self._data_records)}건")
            self.log_line(f"로컬 안전 백업 생성 · {len(self._data_records)}건")
            QMessageBox.information(self,"백업 완료",f"현재 조회된 {len(self._data_records)}건을 백업했습니다.\\n{path}")
        except Exception as exc:
            self.store.record_backup_event("실패",f"수동 안전 백업 실패: {exc}")
            self.refresh_backup_events()
            QMessageBox.warning(self,"백업 실패",str(exc))

    def save_auto_backup_settings(self):
        cfg=self.store.load()
        cfg["auto_backup_interval_hours"]=int(self.auto_backup_interval.currentData() or 0)
        cfg["auto_backup_retention_days"]=int(self.auto_backup_retention.currentData() or 30)
        self.store.save(cfg); self.cfg=cfg
        removed=self.store.prune_auto_backups(cfg["auto_backup_retention_days"])
        self.refresh_backup_history()
        self.refresh_operational_health()
        if cfg["auto_backup_interval_hours"]:
            self.data_status.setText(f"자동 백업 설정 저장 완료 · {cfg['auto_backup_interval_hours']}시간 간격 · {cfg['auto_backup_retention_days']}일 보관 · 만료 자동 백업 {removed}개 정리")
        else:
            self.data_status.setText(f"자동 백업을 사용하지 않도록 설정했습니다. · 만료 자동 백업 {removed}개 정리")
        self.store.record_backup_event("설정 저장",f"주기 {cfg['auto_backup_interval_hours']}시간 · 보관 {cfg['auto_backup_retention_days']}일 · 만료 파일 {removed}개 정리")
        self.refresh_backup_events()
        self.log_line("자동 백업 정책 저장")

    def auto_backup_tick(self):
        if self._auto_backup_running:
            return
        if not self.store.admin_session().get("access_token"):
            return
        if "data_read" not in getattr(self,"admin_capabilities",set()):
            return
        cfg=self.store.load()
        interval=int(cfg.get("auto_backup_interval_hours",0) or 0)
        if interval <= 0:
            return
        now=datetime.now(timezone.utc)
        last_text=cfg.get("last_auto_backup_at")
        if last_text:
            try:
                last=datetime.fromisoformat(str(last_text).replace("Z","+00:00"))
                if last.tzinfo is None: last=last.replace(tzinfo=timezone.utc)
                if (now-last).total_seconds() < interval*3600:
                    return
            except Exception:
                pass
        attempt_text=cfg.get("last_auto_backup_attempt_at")
        if attempt_text:
            try:
                attempt=datetime.fromisoformat(str(attempt_text).replace("Z","+00:00"))
                if attempt.tzinfo is None: attempt=attempt.replace(tzinfo=timezone.utc)
                if (now-attempt).total_seconds() < 15*60:
                    return
            except Exception:
                pass
        cfg["last_auto_backup_attempt_at"]=now.isoformat()
        self.store.save(cfg); self.cfg=cfg
        self._auto_backup_running=True
        if hasattr(self,"data_status"):
            self.data_status.setText("예약된 자동 백업을 위해 회원 데이터를 조회하고 있습니다...")
        def completed(records,error):
            self._auto_backup_running=False
            if error:
                self.store.record_backup_event("실패","자동 백업 데이터 조회 실패: "+error)
                self.refresh_backup_events()
                self.log_line("자동 백업 실패: "+error)
                if hasattr(self,"data_status"): self.data_status.setText("자동 백업 실패: "+error)
                QMessageBox.warning(self,"자동 백업 실패","회원 데이터 조회 중 오류가 발생했습니다.\n"+error)
                return
            try:
                path=self.store.create_local_backup(records,"자동 백업")
                cfg=self.store.load()
                cfg["last_auto_backup_at"]=datetime.now(timezone.utc).isoformat()
                self.store.save(cfg); self.cfg=cfg
                removed=self.store.prune_auto_backups(int(cfg.get("auto_backup_retention_days",30) or 30))
                self.store.record_backup_event("성공",f"자동 백업 완료 · {len(records)}건 · {path} · 만료 백업 {removed}개 정리")
                self.refresh_backup_history()
                self.refresh_backup_events()
                self.refresh_operational_health()
                self.log_line(f"자동 백업 완료 · {len(records)}건 · 만료 백업 {removed}개 정리")
                if hasattr(self,"data_status"):
                    self.data_status.setText(f"자동 백업 완료: {len(records)}건 · {path}")
            except Exception as exc:
                self.store.record_backup_event("실패","자동 백업 저장/정리 실패: "+str(exc))
                self.refresh_backup_events()
                self.log_line("자동 백업 저장 실패: "+str(exc))
                if hasattr(self,"data_status"): self.data_status.setText("자동 백업 저장 실패: "+str(exc))
                QMessageBox.warning(self,"자동 백업 저장 실패",str(exc))
        self.run_async(self.admin_users.list_all_data,completed)

    def export_data(self,selected_only=False):
        if selected_only:
            row=self.data_table.currentRow()
            if row<0:
                QMessageBox.information(self,"회원 선택","백업할 회원의 행을 먼저 선택해 주세요."); return
            user_id=self.data_table.item(row,0).data(Qt.UserRole)
            records=[r for r in self._data_records if r.get("user_id")==user_id]
            self.finish_export_data(records,True)
            return
        self.data_status.setText("전체 회원 데이터를 페이지별로 수집하고 있습니다...")
        def done(records,error):
            if error:
                self.data_status.setText("전체 데이터 백업 준비 실패: "+error)
                QMessageBox.warning(self,"백업 준비 실패",error); return
            self.finish_export_data(records,False)
        self.run_async(self.admin_users.list_all_data,done)

    def finish_export_data(self,records,selected_only=False):
        if not records:
            QMessageBox.information(self,"백업할 데이터 없음","백업할 회원 데이터가 없습니다."); return
        default_name="moamoa-selected-backup.json" if selected_only else "moamoa-full-backup.json"
        path,_=QFileDialog.getSaveFileName(self,"MOAMOA 데이터 백업 저장",default_name,"JSON 파일 (*.json)")
        if not path: return
        canonical=json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
        backup={"format":"MOAMOA_DATA_BACKUP","version":1,"created_at":datetime.now(timezone.utc).isoformat(),
                "records":records,"sha256":hashlib.sha256(canonical).hexdigest()}
        try:
            self.store.write_backup_file(path,backup)
            label="선택 회원 백업" if selected_only else "전체 데이터 파일 내보내기"
            self.store.record_backup(path,len(records),label)
            self.store.record_backup_event("내보내기 완료",f"{label} · {len(records)}건 · {path}")
            self.refresh_backup_history(); self.refresh_backup_events()
            self.data_status.setText(f"백업 저장 완료: {len(records)}건")
            self.log_line(f"회원 데이터 백업 저장: {len(records)}건")
            QMessageBox.information(self,"백업 완료",f"{len(records)}건의 데이터를 백업했습니다.\n{path}")
        except Exception as exc:
            self.store.record_backup_event("실패",f"파일 내보내기 실패: {exc}")
            self.refresh_backup_events()
            QMessageBox.warning(self,"백업 실패",str(exc))
    def import_data(self):
        path,_=QFileDialog.getOpenFileName(self,"MOAMOA 백업 파일 선택","","JSON 파일 (*.json)")
        if not path: return
        try:
            legacy_backup=False
            file_size=os.path.getsize(path)
            if file_size > 100 * 1024 * 1024:
                raise ValueError("백업 파일은 100MB 이하만 복구할 수 있습니다.")
            with open(path,"r",encoding="utf-8") as f: backup=json.load(f)
            if not isinstance(backup,dict) or backup.get("format")!="MOAMOA_DATA_BACKUP" or backup.get("version")!=1 or not isinstance(backup.get("records"),list):
                raise ValueError("MOAMOA 백업 파일 형식이 올바르지 않습니다.")
            records=backup["records"]
            if not records or len(records)>50000: raise ValueError("복구 가능한 데이터는 1~50,000건입니다.")
            if "sha256" in backup:
                expected_digest=backup.get("sha256")
                canonical=json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
                actual_digest=hashlib.sha256(canonical).hexdigest()
                if not isinstance(expected_digest,str) or not hmac.compare_digest(expected_digest,actual_digest):
                    raise ValueError("백업 파일 무결성 검사에 실패했습니다. 파일이 손상되었거나 내용이 변경되었을 수 있어 복구를 중단합니다.")
            else:
                legacy_backup=True
            seen_user_ids=set()
            duplicate_user_ids=set()
            total_payload_bytes=0
            for item in records:
                if not isinstance(item,dict) or not isinstance(item.get("user_id"),str) or not item.get("user_id").strip() or not isinstance(item.get("payload"),dict):
                    raise ValueError("백업 파일의 회원 ID 또는 payload 형식이 올바르지 않습니다.")
                user_id=item["user_id"].strip()
                if user_id in seen_user_ids:
                    duplicate_user_ids.add(user_id)
                seen_user_ids.add(user_id)
                total_payload_bytes += len(json.dumps(item["payload"],ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            if duplicate_user_ids:
                raise ValueError(f"중복 회원 ID {len(duplicate_user_ids)}개가 발견되어 복구를 중단했습니다. 백업 파일을 정리한 뒤 다시 시도해 주세요.")
            payload_mb=total_payload_bytes/(1024*1024)
        except Exception as exc:
            QMessageBox.warning(self,"백업 파일 사전 검사",str(exc)); return
        legacy_note="\\n\\n이 백업은 체크섬이 없는 구버전 파일입니다. 구조 검사만 수행했습니다." if legacy_backup else ""
        answer=QMessageBox.question(self,"데이터 복구 사전 검사 완료",
            f"백업 사전 검사를 통과했습니다.\\n\\n회원 데이터: {len(records):,}건\\n파일 크기: {file_size/(1024*1024):.2f}MB\\n회원 payload 합계: {payload_mb:.2f}MB\\n중복 회원 ID: 0건\\n무결성 검사: {'구조 검사만 통과' if legacy_backup else 'SHA-256 일치'}\\n\\n복구를 진행할까요?\\n같은 회원의 기존 데이터는 백업 파일 내용으로 덮어씁니다.\\n복구 전에 현재 데이터는 자동으로 안전 백업됩니다.{legacy_note}",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes: return
        self.data_status.setText("복구 전 현재 데이터를 안전 백업하는 중...")
        def prepare_restore(current,error):
            if error:
                self.data_status.setText("복구 전 데이터 조회 실패: "+error)
                QMessageBox.warning(self,"복구 중단","현재 데이터를 조회하지 못해 복구 영향도를 비교할 수 없습니다.\\n"+error)
                return
            try:
                impact=compare_restore_records(current,records)
                preview=(
                    f"복구 영향도 미리보기\\n\\n"
                    f"현재 서버 데이터: {impact['current_count']:,}건\\n"
                    f"백업 파일 데이터: {impact['incoming_count']:,}건\\n\\n"
                    f"신규 추가 대상: {impact['added']:,}건\\n"
                    f"기존 데이터 변경 대상: {impact['changed']:,}건\\n"
                    f"내용이 동일한 대상: {impact['unchanged']:,}건\\n"
                    f"백업에 없는 기존 데이터: {impact['current_only']:,}건\\n\\n"
                    "주의: 백업에 없는 기존 데이터는 삭제하지 않습니다. 복구는 백업 파일에 포함된 회원 데이터만 추가하거나 덮어씁니다.\\n\\n"
                    "이 영향도를 확인하고 복구를 계속할까요?"
                )
                proceed=QMessageBox.question(self,"복구 영향도 미리보기",preview,
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
                if proceed!=QMessageBox.Yes:
                    self.data_status.setText("복구 취소 · 서버 데이터 변경 없음")
                    self.store.record_backup_event("복구 취소",f"영향도 미리보기 후 취소 · 신규 {impact['added']}건 · 변경 {impact['changed']}건 · 동일 {impact['unchanged']}건")
                    self.refresh_backup_events()
                    return
                backup_path=self.store.create_local_backup(current,"복구 직전 자동 백업")
                self.refresh_backup_history()
            except Exception as exc:
                self.data_status.setText("안전 백업 저장 실패: "+str(exc))
                QMessageBox.warning(self,"복구 중단","복구 전 백업 파일을 저장하지 못해 복구를 중단했습니다.\\n"+str(exc))
                return
            self.data_status.setText("데이터를 복구하는 중...")
            def done(result,restore_error):
                if restore_error:
                    self.data_status.setText("복구 실패: "+restore_error)
                    self.store.record_backup_event("복구 실패",f"복구 대상 {len(records)}건 · 기존 데이터 {len(current)}건 · 안전 백업 {backup_path} · {restore_error}")
                    self.refresh_backup_events()
                    self.log_line("회원 데이터 복구 실패: "+restore_error)
                    guidance=explain_admin_error(restore_error)
                    guide_text=guidance["title"]+"\\n\\n"+"\\n".join("• "+step for step in guidance["steps"])
                    QMessageBox.warning(self,"복구 실패 · "+guidance["category"],
                        restore_error+"\\n\\n[확인 순서]\\n"+guide_text+
                        "\\n\\n중요: 일부 요청 묶음이 이미 반영됐을 수 있습니다. 즉시 재실행하지 말고 서버 데이터와 복구 직전 안전 백업을 먼저 확인하세요.")
                    return
                restored_count=int(result.get("restored",0))
                batch_count=int(result.get("batches",0))
                self.store.record_backup_event("복구 완료",f"복구 요청 {restored_count}건 · 요청 묶음 {batch_count}개 · 복구 전 데이터 {len(current)}건 · 안전 백업 {backup_path}")
                self.refresh_backup_events()
                self.data_status.setText(f"데이터 복구 완료: {restored_count}건 · 복구 후 건수 확인 중...")
                self.log_line(f"회원 데이터 복구 완료: {restored_count}건 · {batch_count}개 묶음 · 사전 백업 저장")
                self.load_data()
                def compare_after_restore(after,error):
                    if error:
                        self.store.record_backup_event("복구 비교 미완료",f"복구 요청 {restored_count}건 · 복구 전 {len(current)}건 · 복구 후 조회 실패: {error}")
                        self.refresh_backup_events()
                        self.data_status.setText(f"복구는 완료됐지만 전후 건수 비교는 실패했습니다. 복구 {restored_count}건")
                        return
                    after_count=len(after or [])
                    delta=after_count-len(current)
                    self.store.record_backup_event("복구 전후 비교",f"복구 요청 {restored_count}건 · 실제 회원 데이터 {len(current)}건 → {after_count}건 · 증감 {delta:+,}건 · 안전 백업 {backup_path}")
                    self.refresh_backup_events()
                    self.data_status.setText(f"복구 완료 · 복구 요청 {restored_count}건 · 실제 데이터 {len(current)}건 → {after_count}건 ({delta:+,})")
                self.run_async(self.admin_users.list_data,compare_after_restore)
                QMessageBox.information(self,"복구 완료",f"{restored_count}건의 데이터를 복구했습니다.\\n복구 전 데이터: {len(current)}건\\n복구 직전 백업: {backup_path}")
            self.run_async(lambda:self.admin_users.restore_data(records),done)
        self.run_async(self.admin_users.list_data,prepare_restore)
    def operations_page(self):
        w=QWidget(); outer=QVBoxLayout(w)
        outer.addWidget(self.title_block("운영 관리","공지사항을 게시하고 회원 활동 및 시스템 오류 이력을 확인합니다."))
        self.ops_tabs=QTabWidget()
        ann=QWidget(); al=QVBoxLayout(ann)
        self.announcement_status=QLabel("관리자 로그인 후 공지사항을 관리할 수 있습니다."); self.announcement_status.setObjectName("muted")
        al.addWidget(self.announcement_status)
        self.announcement_table=QTableWidget(0,3)
        self.announcement_table.setHorizontalHeaderLabels(["제목","게시 상태","작성일"])
        self.announcement_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.announcement_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.announcement_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.announcement_table.itemSelectionChanged.connect(self.select_announcement)
        al.addWidget(self.announcement_table,1)
        form=QFormLayout()
        self.announcement_title=QLineEdit(); self.announcement_title.setPlaceholderText("공지사항 제목 (최대 120자)")
        self.announcement_body=QTextEdit(); self.announcement_body.setPlaceholderText("공지사항 내용을 입력하세요."); self.announcement_body.setMinimumHeight(100)
        self.announcement_published=QCheckBox("홈페이지에 게시")
        self.announcement_schedule_enabled=QCheckBox("예약 공개 사용")
        self.announcement_publish_at=QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600)); self.announcement_publish_at.setCalendarPopup(True); self.announcement_publish_at.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.announcement_teaser=QCheckBox("예약 공개 전 홈페이지에 ‘출시 예정’으로 미리 표시")
        self.announcement_new_until_enabled=QCheckBox("출시 후 NEW 표시")
        self.announcement_new_until=QDateTimeEdit(QDateTime.currentDateTime().addDays(7)); self.announcement_new_until.setCalendarPopup(True); self.announcement_new_until.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.announcement_type=QComboBox(); self.announcement_type.addItem("일반 공지","notice"); self.announcement_type.addItem("신규 캐릭터 소식","character_news")
        self.announcement_character=QComboBox(); self.announcement_character.addItem("연결할 캐릭터 없음","")
        for character in getattr(self,"_site_characters",[]):
            self.announcement_character.addItem(str(character.get("name") or character.get("id")),str(character.get("id") or ""))
        self.announcement_image=QLineEdit(); self.announcement_image.setPlaceholderText("선택 사항 · 캐릭터 소식 이미지")
        announcement_image_row=QHBoxLayout(); announcement_image_row.addWidget(self.announcement_image,1)
        announcement_image_row.addWidget(self.button("이미지 업로드",self.upload_announcement_art))
        form.addRow("게시 유형",self.announcement_type); form.addRow("연결 캐릭터",self.announcement_character)
        form.addRow("소식 이미지",announcement_image_row)
        schedule_row=QVBoxLayout(); schedule_row.addWidget(self.announcement_schedule_enabled); schedule_row.addWidget(self.announcement_publish_at); schedule_row.addWidget(self.announcement_teaser)
        form.addRow("공개 일정",schedule_row)
        new_row=QVBoxLayout(); new_row.addWidget(self.announcement_new_until_enabled); new_row.addWidget(self.announcement_new_until)
        form.addRow("NEW 표시 기간",new_row)
        form.addRow("제목",self.announcement_title); form.addRow("내용",self.announcement_body); form.addRow("",self.announcement_published)
        al.addLayout(form)
        ann_buttons=QHBoxLayout()
        ann_buttons.addWidget(self.button("새 공지 작성",self.new_announcement))
        ann_buttons.addWidget(self.button("선택 공지 저장",self.save_announcement,True))
        ann_buttons.addWidget(self.button("선택 공지 삭제",self.delete_announcement))
        ann_buttons.addWidget(self.button("목록 새로고침",self.load_announcements))
        al.addLayout(ann_buttons)
        self.ops_tabs.addTab(ann,"공지사항")
        activity=QWidget(); vl=QVBoxLayout(activity)
        self.activity_status=QLabel("회원가입·로그인·프로필 변경 및 관리자 작업 이력을 표시합니다."); self.activity_status.setObjectName("muted")
        vl.addWidget(self.activity_status)
        activity_tools=QHBoxLayout()
        self.activity_search=QLineEdit(); self.activity_search.setPlaceholderText("이메일 / 활동 / 회원 ID 검색")
        self.activity_search.textChanged.connect(self.filter_activity_logs)
        activity_tools.addWidget(self.activity_search,1)
        activity_tools.addWidget(self.button("CSV 내보내기",self.export_activity_logs))
        vl.addLayout(activity_tools)
        self.activity_anomaly_status=QLabel("반복 로그인·짧은 시간 내 반복 가입 등 이상 징후를 참고용으로 탐지합니다. 자동 차단은 수행하지 않습니다.")
        self.activity_anomaly_status.setObjectName("muted")
        self.activity_anomaly_status.setWordWrap(True)
        vl.addWidget(self.activity_anomaly_status)
        self.activity_anomaly_table=QTableWidget(0,4)
        self.activity_anomaly_table.setHorizontalHeaderLabels(["탐지 유형","이메일","탐지 건수","최근 발생"])
        self.activity_anomaly_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.activity_anomaly_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.activity_anomaly_table.setMaximumHeight(150)
        vl.addWidget(self.activity_anomaly_table)
        self.activity_table=QTableWidget(0,5)
        self.activity_table.setHorizontalHeaderLabels(["발생 시각","이메일","활동","회원 ID","상세 정보"])
        self.activity_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.activity_table.setEditTriggers(QTableWidget.NoEditTriggers); self.activity_table.setAlternatingRowColors(True)
        vl.addWidget(self.activity_table,1)
        vl.addWidget(self.button("회원 활동 이력 새로고침",self.load_activity_logs,True))
        self.ops_tabs.addTab(activity,"회원 활동 로그")
        errors=QWidget(); el=QVBoxLayout(errors)
        self.error_status=QLabel("관리자 API 및 관리자 프로그램에서 기록한 오류를 표시합니다."); self.error_status.setObjectName("muted")
        el.addWidget(self.error_status)
        error_tools=QHBoxLayout()
        self.error_search=QLineEdit(); self.error_search.setPlaceholderText("발생 위치 / 오류 내용 검색")
        self.error_search.textChanged.connect(self.filter_error_logs)
        error_tools.addWidget(self.error_search,1)
        error_tools.addWidget(self.button("CSV 내보내기",self.export_error_logs))
        el.addLayout(error_tools)
        self.error_summary_status=QLabel("오류 유형별 빈도와 반복 발생을 분석합니다.")
        self.error_summary_status.setObjectName("muted"); self.error_summary_status.setWordWrap(True)
        el.addWidget(self.error_summary_status)
        el.addWidget(QLabel("최근 14일 오류 발생 추이"))
        self.error_trend_table=QTableWidget(0,2)
        self.error_trend_table.setHorizontalHeaderLabels(["날짜","오류 발생"])
        self.error_trend_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.error_trend_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.error_trend_table.setMaximumHeight(190)
        el.addWidget(self.error_trend_table)
        el.addWidget(QLabel("반복 오류 유형 TOP 10 · 이메일·UUID·시간·숫자 값은 묶음 분석 시 일반화합니다."))
        self.error_fingerprint_table=QTableWidget(0,4)
        self.error_fingerprint_table.setHorizontalHeaderLabels(["발생 위치","반복 건수","최근 발생","오류 유형"])
        self.error_fingerprint_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.error_fingerprint_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.error_fingerprint_table.setMaximumHeight(220)
        el.addWidget(self.error_fingerprint_table)
        self.error_table=QTableWidget(0,5)
        self.error_table.setHorizontalHeaderLabels(["중요도","발생 시각","발생 위치","오류 내용","상세 정보"])
        self.error_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.error_table.setEditTriggers(QTableWidget.NoEditTriggers); self.error_table.setAlternatingRowColors(True)
        el.addWidget(self.error_table,1)
        el.addWidget(self.button("오류 로그 새로고침",self.load_error_logs,True))
        self.ops_tabs.addTab(errors,"오류 로그")
        unified=QWidget(); ul=QVBoxLayout(unified)
        self.unified_log_status=QLabel("회원 활동·시스템 오류·보안·관리자 작업·백업 이력을 시간순으로 통합합니다. 권한이 없는 자료는 부분 결과로 표시됩니다.")
        self.unified_log_status.setObjectName("muted"); self.unified_log_status.setWordWrap(True)
        ul.addWidget(self.unified_log_status)
        unified_tools=QHBoxLayout()
        self.unified_log_search=QLineEdit(); self.unified_log_search.setPlaceholderText("유형 / 이메일 / 활동 / 상세 내용 검색")
        self.unified_log_search.textChanged.connect(self.filter_unified_logs)
        unified_tools.addWidget(self.unified_log_search,1)
        self.unified_log_days_combo=QComboBox()
        for days,label in ((7,"최근 7일"),(30,"최근 30일"),(90,"최근 90일"),(365,"최근 1년")):
            self.unified_log_days_combo.addItem(label,days)
        self.unified_log_days_combo.setCurrentIndex(2)
        self.unified_log_days_combo.currentIndexChanged.connect(lambda _=None:self.set_unified_log_period(self.unified_log_days_combo.currentData()))
        unified_tools.addWidget(self.unified_log_days_combo)
        unified_tools.addWidget(self.button("CSV 내보내기",self.export_unified_logs))
        unified_tools.addWidget(self.button("통합 로그 새로고침",self.refresh_unified_logs,True))
        ul.addLayout(unified_tools)
        self.unified_log_table=QTableWidget(0,6)
        self.unified_log_table.setHorizontalHeaderLabels(["발생 시각","유형","사용자 / 관리자","활동","상세 정보","출처"])
        self.unified_log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.unified_log_table.setEditTriggers(QTableWidget.NoEditTriggers); self.unified_log_table.setAlternatingRowColors(True)
        ul.addWidget(self.unified_log_table,1)
        self.ops_tabs.addTab(unified,"통합 타임라인")
        security=QWidget(); sl=QVBoxLayout(security)
        self.security_status=QLabel("이 PC에서 수행한 관리자 로그인 시도만 기록합니다. 비밀번호와 인증 토큰은 저장하지 않습니다.")
        self.security_status.setObjectName("muted"); self.security_status.setWordWrap(True); sl.addWidget(self.security_status)
        self.security_table=QTableWidget(0,4)
        self.security_table.setHorizontalHeaderLabels(["발생 시각","이메일","결과","사유"])
        self.security_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.security_table.setEditTriggers(QTableWidget.NoEditTriggers); self.security_table.setAlternatingRowColors(True)
        sl.addWidget(QLabel("이 PC의 로그인 시도 기록"))
        sl.addWidget(self.security_table,1)
        sl.addWidget(self.button("로컬 보안 기록 새로고침",self.load_security_events))
        sl.addWidget(QLabel("서버 중앙 보안 기록 · 관리자 인증 성공 기록"))
        self.central_security_table=QTableWidget(0,5)
        self.central_security_table.setHorizontalHeaderLabels(["발생 시각","이메일","이벤트","결과","상세 정보"])
        self.central_security_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.central_security_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.central_security_table.setMaximumHeight(220)
        sl.addWidget(self.central_security_table)
        sl.addWidget(self.button("서버 보안 기록 새로고침",self.load_central_security_events,True))
        self.ops_tabs.addTab(security,"보안 모니터링")
        outer.addWidget(self.ops_tabs,1)
        self.apply_admin_permissions(getattr(self, "admin_info", {}))
        self._announcements=[]
        return w

    def site_design_page(self):
        w=QWidget(); root=QVBoxLayout(w)
        root.addWidget(self.title_block("홈페이지 꾸미기","배너·로고·메뉴 이름·팝업 이미지를 바꾸는 공간입니다. 배경색과 색상 코드는 기본 테마를 유지합니다."))
        self.site_design_status=QLabel("관리자 로그인 후 홈페이지 디자인을 불러올 수 있습니다.")
        self.site_design_status.setObjectName("muted"); self.site_design_status.setWordWrap(True); root.addWidget(self.site_design_status)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); body=QWidget(); form=QVBoxLayout(body)
        hero=QGroupBox("메인 배너"); grid=QFormLayout(hero)
        self.design_eyebrow=QLineEdit(); self.design_title=QTextEdit(); self.design_title.setMaximumHeight(82)
        self.design_subtitle=QLineEdit(); self.design_button_label=QLineEdit(); self.design_button_url=QLineEdit()
        self.design_hero_image=QLineEdit(); self.design_hero_title_image=QLineEdit(); self.design_bg=QLineEdit(); self.design_accent=QLineEdit(); self.design_text=QLineEdit()
        image_row=QHBoxLayout(); image_row.addWidget(self.design_hero_image,1); image_row.addWidget(self.button("이미지 업로드",self.upload_site_hero_image))
        grid.addRow("상단 문구",self.design_eyebrow); grid.addRow("메인 제목",self.design_title); grid.addRow("보조 문구",self.design_subtitle)
        grid.addRow("버튼 문구",self.design_button_label); grid.addRow("버튼 링크",self.design_button_url); grid.addRow("대표 이미지",image_row)
        title_art_row=QHBoxLayout(); title_art_row.addWidget(self.design_hero_title_image,1); title_art_row.addWidget(self.button("타이포그래피 업로드",self.upload_site_hero_title_image)); title_art_row.addWidget(self.button("초기화",lambda:self.design_hero_title_image.clear()))
        grid.addRow("메인 제목 디자인 이미지",title_art_row)
        self.design_hero_title_preview=QLabel("제목 이미지 미리보기 · 투명 배경 PNG 권장")
        self.design_hero_title_preview.setAlignment(Qt.AlignCenter); self.design_hero_title_preview.setMinimumHeight(90); self.design_hero_title_preview.setMaximumHeight(150)
        self.design_hero_title_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
        grid.addRow("타이포그래피 미리보기",self.design_hero_title_preview)
        grid.addRow("권장 규격",QLabel("투명 배경 PNG · 가로형 · 2배 이상 고해상도 · 문구 외 배경은 투명 · 원본 15MB 이하"))
        self.design_hero_preview=QLabel("메인 배너 미리보기 · 권장 2560 × 1707px (PC 메인 3:2 비율)")
        self.design_hero_preview.setAlignment(Qt.AlignCenter); self.design_hero_preview.setMinimumHeight(150); self.design_hero_preview.setMaximumHeight(210)
        self.design_hero_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
        grid.addRow("이미지 미리보기",self.design_hero_preview)
        grid.addRow("이미지 규격",QLabel("PC 메인 배너 2560×1707px 권장 (3:2 비율) · JPG/PNG/WebP · 원본 15MB 이하(3MB 초과 시 자동 WebP 최적화) · 주요 그림/문구는 가장자리에서 5% 안쪽에 배치"))
        # 기본 테마 색상은 내부 설정으로 유지하며 일반 꾸미기 화면에서는 수정하지 않습니다.
        form.addWidget(hero)
        header=QGroupBox("공통 헤더와 메뉴"); header_form=QFormLayout(header)
        self.design_logo_text=QLineEdit(); self.design_tagline=QLineEdit(); self.design_logo_image=QLineEdit()
        self.design_menu_labels=[QLineEdit() for _ in range(5)]
        logo_row=QHBoxLayout(); logo_row.addWidget(self.design_logo_image,1); logo_row.addWidget(self.button("로고 업로드",self.upload_site_logo_image))
        header_form.addRow("로고 이름",self.design_logo_text); header_form.addRow("로고 보조 문구",self.design_tagline); header_form.addRow("로고 이미지",logo_row)
        self.design_logo_preview=QLabel("로고 미리보기 · 권장 512 × 512px (정사각형)")
        self.design_logo_preview.setAlignment(Qt.AlignCenter); self.design_logo_preview.setMinimumHeight(90); self.design_logo_preview.setMaximumHeight(120)
        self.design_logo_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
        header_form.addRow("로고 미리보기",self.design_logo_preview)
        for label,field in zip(["홈 메뉴","가챠 메뉴","도감 메뉴","샵 메뉴","이벤트 메뉴"],self.design_menu_labels): header_form.addRow(label,field)
        form.addWidget(header)
        footer=QGroupBox("공통 푸터"); footer_form=QFormLayout(footer)
        self.design_footer_title=QLineEdit(); self.design_footer_copy=QLineEdit(); self.design_footer_notice=QLineEdit()
        footer_form.addRow("푸터 브랜드",self.design_footer_title); footer_form.addRow("푸터 문구",self.design_footer_copy); footer_form.addRow("하단 안내 문구",self.design_footer_notice)
        form.addWidget(footer)
        popup=QGroupBox("홈페이지 팝업"); popup_form=QFormLayout(popup)
        self.design_popup_enabled=QCheckBox("팝업 표시"); self.design_popup_title=QLineEdit(); self.design_popup_body=QTextEdit(); self.design_popup_body.setMaximumHeight(70)
        self.design_popup_image=QLineEdit(); self.design_popup_url=QLineEdit(); self.design_popup_button=QLineEdit()
        popup_image_row=QHBoxLayout(); popup_image_row.addWidget(self.design_popup_image,1); popup_image_row.addWidget(self.button("이미지 업로드",self.upload_site_popup_image))
        popup_form.addRow(self.design_popup_enabled); popup_form.addRow("팝업 제목",self.design_popup_title); popup_form.addRow("팝업 내용",self.design_popup_body)
        popup_form.addRow("팝업 이미지",popup_image_row); popup_form.addRow("버튼 문구",self.design_popup_button); popup_form.addRow("버튼 링크",self.design_popup_url)
        self.design_popup_preview=QLabel("팝업 미리보기 · 권장 1000 × 1200px (세로형)")
        self.design_popup_preview.setAlignment(Qt.AlignCenter); self.design_popup_preview.setMinimumHeight(130); self.design_popup_preview.setMaximumHeight(180)
        self.design_popup_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
        popup_form.addRow("이미지 미리보기",self.design_popup_preview)
        popup_form.addRow("이미지 규격",QLabel("팝업 1000×1200px 권장 · 서브페이지 대표 이미지 1600×900px 권장 · JPG/PNG/WebP · 원본 15MB 이하(3MB 초과 시 자동 최적화)"))
        form.addWidget(popup)
        home_art=QGroupBox("홈페이지 카드 이미지 · 업로드 이미지는 카드 전체 배경으로 꽉 채워집니다")
        home_art_form=QFormLayout(home_art)
        self.design_home_art={}
        for art_key,art_label,ratio in [
            ("new_character","캐릭터 소식 카드 전체 배경","1200×600px · 가로 2:1 · 카드 전체 채움"),
            ("welcome_event","무료 체험 이벤트 배너","600×600px · 정사각형"),
            ("season_event","시즌 한정 이벤트 카드 전체 배경","1200×600px · 가로 2:1 · 카드 전체 채움"),
            ("gacha_promo","지금 바로 뽑아보세요 카드 전체 배경","1200×600px · 가로 2:1 · 카드 전체 채움"),
            ("product_1","굿즈 카테고리 이미지 · 케이스","800×800px · 정사각형"),
            ("product_2","굿즈 카테고리 이미지 · 키링","800×800px · 정사각형"),
            ("product_3","굿즈 카테고리 이미지 · 그립톡","800×800px · 정사각형"),
            ("product_4","굿즈 카테고리 이미지 · 스티커","800×800px · 정사각형"),
        ]:
            field=QLineEdit(); field.setPlaceholderText("이미지 업로드 후 주소가 자동 입력됩니다.")
            preview=QLabel(f"{art_label} 미리보기 · 권장 {ratio}")
            preview.setAlignment(Qt.AlignCenter); preview.setMinimumHeight(95); preview.setMaximumHeight(135)
            preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
            row=QHBoxLayout(); row.addWidget(field,1)
            row.addWidget(self.button("이미지 업로드",lambda checked=False,k=art_key,f=field,p=preview:self.upload_site_home_art(k,f,p)))
            home_art_form.addRow(art_label,row); home_art_form.addRow("미리보기",preview)
            home_art_form.addRow("권장 크기",QLabel(ratio+" · JPG/PNG/WebP · 원본 15MB 이하(3MB 초과 시 자동 최적화) · 배너 안쪽 안전 여백 5%"))
            self.design_home_art[art_key]=(field,preview,ratio)
        form.addWidget(home_art)

        ticket_group=QGroupBox("뽑기권 판매 상품 · 가격과 판매 상태 관리")
        ticket_form=QFormLayout(ticket_group)
        ticket_note=QLabel("1장·5장·10장 상품의 판매가를 수정할 수 있습니다. 저장하면 가챠 페이지의 상품 가격과 결제 금액에 바로 반영됩니다. 10장 묶음은 연속 뽑기 10회에 사용할 수 있습니다.")
        ticket_note.setWordWrap(True);ticket_note.setObjectName("muted")
        ticket_form.addRow(ticket_note)
        self.design_gacha_ticket_packages={}
        for package_id,label,ticket_count,default_price in [
            ("ticket_1","뽑기권 1장",1,1000),
            ("ticket_5","뽑기권 5장",5,4500),
            ("ticket_10","뽑기권 10장",10,8000),
        ]:
            price=QLineEdit(str(default_price));price.setPlaceholderText("판매 가격(원)")
            active=QCheckBox("판매 중");active.setChecked(True)
            row=QHBoxLayout();row.addWidget(QLabel(f"{ticket_count}장 상품"));row.addWidget(price,1);row.addWidget(active)
            ticket_form.addRow(label,row)
            self.design_gacha_ticket_packages[package_id]=(ticket_count,price,active)
        ticket_form.addRow("안내",QLabel("권장 시작 가격: 1장 1,000원 · 5장 4,500원 · 10장 8,000원. 가격은 운영 상황에 따라 언제든 변경할 수 있습니다."))
        form.addWidget(ticket_group)

        ranking_group=QGroupBox("인기 캐릭터 TOP 3 · 직접 순위 지정")
        ranking_form=QFormLayout(ranking_group)
        ranking_note=QLabel("회원 보유 수나 실제 이용 데이터와 관계없이, 아래에서 지정한 캐릭터가 1·2·3위로 고정 표시됩니다. 홍보·추천용 순위입니다.")
        ranking_note.setWordWrap(True);ranking_note.setObjectName("muted")
        ranking_form.addRow(ranking_note)
        self.design_home_rank_slots=[]
        for rank,label in enumerate(("1위 캐릭터","2위 캐릭터","3위 캐릭터"),1):
            combo=QComboBox()
            combo.addItem("캐릭터 선택","")
            ranking_form.addRow(label,combo)
            self.design_home_rank_slots.append(combo)
        form.addWidget(ranking_group)

        category_group=QGroupBox("메인 굿즈 카테고리 노출 설정")
        category_form=QFormLayout(category_group)
        self.design_home_categories=QLineEdit()
        self.design_home_categories.setPlaceholderText("예: 케이스, 키링, 그립톡, 스티커")
        category_form.addRow("메인에 보여줄 카테고리",self.design_home_categories)
        category_form.addRow("안내",QLabel("쉼표로 구분해 입력한 카테고리 메뉴만 메인에 표시됩니다. 상품 등록 여부와 관계없이 항상 표시되며, 카테고리 이미지는 위의 굿즈 카테고리 이미지 업로드에서 지정한 이미지만 사용합니다. 상품 대표 이미지는 자동으로 가져오지 않습니다."))
        form.addWidget(category_group)

        icon_group=QGroupBox("공용 아이콘 보관함 · 메뉴·카테고리·홈페이지 곳곳에서 재사용")
        icon_layout=QVBoxLayout(icon_group)
        icon_note=QLabel("아이콘을 한 번 등록해 헤더 메뉴와 메인 화면의 제목·버튼 앞에 연결할 수 있습니다. 기존 아이콘은 새로 지정하지 않은 한 유지됩니다.")
        icon_note.setWordWrap(True);icon_note.setObjectName("muted");icon_layout.addWidget(icon_note)
        icon_toolbar=QHBoxLayout()
        icon_toolbar.addWidget(self.button("＋ 아이콘 등록",self.add_site_icon,True))
        icon_toolbar.addWidget(self.button("선택 아이콘 삭제",self.remove_site_icon))
        icon_toolbar.addStretch();icon_layout.addLayout(icon_toolbar)
        self.design_icon_table=QTableWidget(0,3)
        self.design_icon_table.setHorizontalHeaderLabels(["아이콘 이름","이미지 미리보기","이미지 주소"])
        self.design_icon_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeToContents)
        self.design_icon_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeToContents)
        self.design_icon_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.design_icon_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.design_icon_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.design_icon_table.setMaximumHeight(230);icon_layout.addWidget(self.design_icon_table)
        self.design_menu_icon_keys=[]
        for menu_label in ["홈 메뉴 아이콘","가챠 메뉴 아이콘","도감 메뉴 아이콘","샵 메뉴 아이콘","이벤트 메뉴 아이콘"]:
            combo=QComboBox();combo.addItem("기본 아이콘 사용","")
            self.design_menu_icon_keys.append(combo);icon_layout.addWidget(QLabel(menu_label));icon_layout.addWidget(combo)
        self.design_home_icon_keys={}
        home_icon_slots=[
            ("hero_cta","메인 배너 · 무료 체험 뽑기 버튼"),
            ("new_heading","캐릭터 소식 · 제목"),
            ("new_button","캐릭터 소식 · 신규 캐릭터 보기 버튼"),
            ("rank_heading","인기 캐릭터 TOP 3 · 제목"),
            ("gacha_heading","지금 바로 뽑아보세요 · 제목"),
            ("gacha_button","가챠 이벤트 · 참여하기 버튼"),
            ("goods_heading","굿즈 카테고리 · 제목"),
            ("goods_more","굿즈 카테고리 · 더보기 버튼"),
            ("season_heading","시즌 한정 이벤트 · 제목"),
            ("season_button","시즌 한정 이벤트 · 확인하기 버튼"),
            ("ticket_heading","마이페이지 · 남은 뽑기권 제목"),
            ("ticket_charge","마이페이지 · 뽑기권 충전 버튼")
        ]
        for slot_key,slot_label in home_icon_slots:
            combo=QComboBox();combo.addItem("아이콘 없음","")
            self.design_home_icon_keys[slot_key]=combo
            icon_layout.addWidget(QLabel(slot_label));icon_layout.addWidget(combo)
        form.addWidget(icon_group)
        self._site_icons=[]

        character_art_group=QGroupBox("캐릭터·프로필 이미지 관리 · 무제한 추가 및 동물별 분류")
        character_art_layout=QVBoxLayout(character_art_group)
        default_avatar_row=QHBoxLayout()
        self.design_profile_default_avatar=QLineEdit()
        self.design_profile_default_avatar.setPlaceholderText("기본 프로필 이미지 업로드 후 주소가 표시됩니다.")
        self.design_profile_default_preview=QLabel("기본 프로필 이미지 미리보기 · 권장 512×512px")
        self.design_profile_default_preview.setAlignment(Qt.AlignCenter);self.design_profile_default_preview.setMinimumHeight(88);self.design_profile_default_preview.setMaximumHeight(120)
        self.design_profile_default_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
        default_avatar_row.addWidget(self.design_profile_default_avatar,1)
        default_avatar_row.addWidget(self.button("기본 이미지 업로드",self.upload_site_profile_default_avatar))
        character_art_layout.addWidget(QLabel("기본 프로필 이미지 · 프로필을 선택하지 않은 회원에게 표시"))
        character_art_layout.addLayout(default_avatar_row)
        character_art_layout.addWidget(self.design_profile_default_preview)
        character_art_layout.addWidget(QLabel("회원은 아래에 등록된 동물별 프로필 이미지만 선택할 수 있습니다. 도감용 원화와 프로필용 이미지는 별도로 관리하며, 프로필 이미지가 없는 동물은 선택 목록에 표시하지 않습니다."))
        character_art_note=QLabel("동물마다 도감용 원화와 프로필용 이미지를 각각 따로 업로드합니다. 두 이미지는 서로 덮어쓰지 않습니다. 회원은 도감에 보유한 친구 중 프로필 이미지가 등록된 동물만 선택할 수 있습니다. 100종 이상이어도 동물 카테고리와 검색으로 관리할 수 있습니다. 이미지 권장 512×512px · JPG/PNG/WebP · 원본 15MB 이하")
        character_art_note.setWordWrap(True); character_art_note.setObjectName("muted")
        character_art_layout.addWidget(character_art_note)
        character_toolbar=QHBoxLayout()
        self.design_character_search=QLineEdit(); self.design_character_search.setPlaceholderText("캐릭터 이름 또는 동물 종류 검색")
        self.design_character_search.textChanged.connect(self.render_site_character_cards)
        self.design_character_category=QComboBox(); self.design_character_category.addItem("동물 카테고리 선택","__choose__"); self.design_character_category.addItem("전체 보기","all")
        self.design_character_category.currentIndexChanged.connect(self.render_site_character_cards)
        character_toolbar.addWidget(self.design_character_search,2); character_toolbar.addWidget(self.design_character_category,1)
        character_toolbar.addWidget(self.button("＋ 캐릭터 추가",self.add_site_character,True))
        character_art_layout.addLayout(character_toolbar)
        self.design_character_count=QLabel("등록 캐릭터 0종")
        self.design_character_count.setObjectName("muted"); character_art_layout.addWidget(self.design_character_count)
        self.design_character_cards_scroll=QScrollArea(); self.design_character_cards_scroll.setWidgetResizable(True)
        self.design_character_cards_scroll.setMinimumHeight(280); self.design_character_cards_scroll.setMaximumHeight(520)
        self.design_character_cards_host=QWidget(); self.design_character_cards_layout=QVBoxLayout(self.design_character_cards_host)
        self.design_character_cards_layout.setContentsMargins(4,4,4,4); self.design_character_cards_layout.setSpacing(8)
        self.design_character_cards_scroll.setWidget(self.design_character_cards_host)
        character_art_layout.addWidget(self.design_character_cards_scroll)
        character_defaults=[
            ("tori","토리","토끼","전설","assets/tori.svg"),
            ("mongi","몽이","곰","희귀","assets/mongi.svg"),
            ("paenggu","팽구","펭귄","일반","assets/paenggu.svg"),
            ("nabi","나비","고양이","희귀","assets/nabi.svg"),
            ("ppiyak","판이","판다","에픽","assets/ppiyak.svg"),
            ("mochi","코아","코알라","에픽","assets/mochi.svg"),
            ("dori","도리","다람쥐","희귀",""),
            ("coco","코코","웰시코기","일반",""),
            ("mongsil","몽실","양","희귀",""),
            ("rangi","랑이","호랑이","전설",""),
            ("hamji","햄찌","햄스터","일반",""),
            ("kkurung","꾸룽","회색 고양이","전설",""),
            ("kkungdi","꿍디","흰 고양이","전설",""),
        ]
        self._site_character_defaults=[]
        for character_id,character_name,animal,rarity,asset_path in character_defaults:
            default_url=("https://hongjw321.github.io/moamoa/"+asset_path) if asset_path else ""
            self._site_character_defaults.append({"id":character_id,"name":character_name,"animal":animal,"rarity":rarity,
                "variety":animal,"image_url":default_url,"is_custom":False})
        self._site_characters=[dict(item) for item in self._site_character_defaults]
        self.design_character_art={}
        self.render_site_character_cards()
        form.addWidget(character_art_group)

        page_group=QGroupBox("서브페이지 간편 편집 · 페이지별 제목, 설명, 대표 이미지")
        page_group_layout=QVBoxLayout(page_group)
        page_tabs=QTabWidget(); page_tabs.setDocumentMode(True); page_tabs.setMovable(False)
        self.design_page_controls={}
        page_defaults=[
            ("gacha","가챠 페이지","SPECIAL GACHA","귀여운 친구를 뽑아보세요","첫 만남의 설렘을 시작해요."),
            ("collection","캐릭터 도감","CHARACTER COLLECTION","모아모아 친구 도감","다양한 친구들의 매력을 하나씩 만나보세요."),
            ("character","캐릭터 상세","MEET YOUR FRIEND","나만의 친구를 만나보세요","친구의 이야기를 확인해보세요."),
            ("shop","모아모아 샵","MOAMOA SHOP","귀여움을 일상으로","좋아하는 친구를 굿즈로 만나보세요."),
            ("event","이벤트 페이지","SPECIAL EVENT","모아모아의 작은 축제","매일 새로운 즐거움을 확인해보세요."),
            ("mypage","마이페이지","MY MOAMOA","나의 모아모아","내 계정과 수집 현황을 관리해요."),
            ("orders","주문 내역","MY ORDERS","주문 내역","주문 상태와 배송 정보를 확인해보세요."),
            ("auth","로그인·회원가입","WELCOME BACK","모아모아에 오신 걸 환영해요","로그인하고 나만의 친구들을 모아보세요."),
            ("terms","이용약관","MOAMOA TERMS","이용약관","모아모아 서비스 이용 안내입니다."),
            ("privacy","개인정보 처리방침","PRIVACY POLICY","개인정보 처리방침","개인정보 보호와 처리 기준을 안내합니다."),
            ("payment-success","결제 완료","PAYMENT COMPLETE","주문이 완료되었어요","모아모아를 이용해 주셔서 감사합니다."),
        ]
        for key,label,eyebrow_default,title_default,subtitle_default in page_defaults:
            page_widget=QWidget(); page_form=QFormLayout(page_widget)
            fields=(QLineEdit(),QLineEdit(),QLineEdit(),QLineEdit())
            for field in fields: field.setClearButtonEnabled(True)
            fields[0].setPlaceholderText(eyebrow_default); fields[1].setPlaceholderText(title_default); fields[2].setPlaceholderText(subtitle_default)
            image_row=QHBoxLayout(); image_row.addWidget(fields[3],1)
            image_row.addWidget(self.button("이미지 업로드",lambda checked=False,page_key=key:self.upload_site_page_image(page_key)))
            page_form.addRow("상단 문구",fields[0])
            page_form.addRow("페이지 제목",fields[1])
            page_form.addRow("설명 문구",fields[2])
            page_form.addRow("대표 이미지",image_row)
            page_preview=QLabel("서브페이지 이미지 미리보기 · 권장 1600 × 900px")
            page_preview.setAlignment(Qt.AlignCenter); page_preview.setMinimumHeight(100); page_preview.setMaximumHeight(145)
            page_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:12px;color:#9b7587;padding:8px;")
            page_form.addRow("미리보기",page_preview)
            fields=fields+(page_preview,)
            page_tabs.addTab(page_widget,label)
            self.design_page_controls[key]=fields
        page_group_layout.addWidget(page_tabs)
        form.addWidget(page_group)
        sections=QGroupBox("홈페이지 영역 표시 및 순서"); section_form=QFormLayout(sections)
        self.design_section_controls={}
        for key,label in [("quick_links","바로가기"),("intro","캐릭터 소개"),("showcase","캐릭터 소식"),("products","추천 상품"),("daily","오늘의 행운"),("promotions","프로모션")]:
            row=QHBoxLayout(); visible=QCheckBox("표시"); order=QLineEdit(); order.setMaximumWidth(70); title=QLineEdit(); title.setPlaceholderText("영역 제목")
            up=self.button("↑",lambda checked=False,field=order:self.bump_section_order(field,-1)); down=self.button("↓",lambda checked=False,field=order:self.bump_section_order(field,1))
            row.addWidget(visible); row.addWidget(QLabel("순서")); row.addWidget(order); row.addWidget(up); row.addWidget(down); row.addWidget(title,1)
            section_form.addRow(label,row); self.design_section_controls[key]=(visible,order,title)
        form.addWidget(sections)
        history_group=QGroupBox("디자인 변경 이력 · 이 PC에 최대 20개 버전 보관")
        history_row=QHBoxLayout(history_group)
        history_row.addWidget(QLabel("저장에 성공한 디자인 설정을 이 PC에 보관합니다. 다른 PC와는 자동 동기화되지 않습니다."),1)
        history_row.addWidget(self.button("변경 이력 보기 / 복원",self.show_site_design_history))
        form.addWidget(history_group)
        actions=QHBoxLayout(); actions.addWidget(self.button("설정 불러오기",self.load_site_design)); actions.addWidget(self.button("미리보기",self.preview_site_design)); actions.addWidget(self.button("저장 및 홈페이지 반영",self.save_site_design,True)); form.addLayout(actions)
        form.addWidget(QLabel("회원가입·로그인·가챠·도감·주문 기능은 유지하고 홈페이지 디자인 설정만 변경합니다."))
        scroll.setWidget(body); root.addWidget(scroll,1)
        return w

    def apply_site_theme_preset(self):
        presets={
            "pink":("#fff8fb","#e66d98","#79465d"),
            "lavender":("#f8f5ff","#9274d8","#51446e"),
            "mint":("#f1fbf7","#55ad91","#365f54"),
            "cream":("#fff9ed","#d59a55","#6f5336"),
        }
        key=self.design_theme_preset.currentData()
        background,accent,foreground=presets.get(key,presets["pink"])
        self.design_bg.setText(background); self.design_accent.setText(accent); self.design_text.setText(foreground)
        if hasattr(self,"site_design_status"):
            self.site_design_status.setText("테마 색상을 적용했습니다. 미리보기 후 저장하면 홈페이지에 반영됩니다.")

    def reset_site_design_theme(self):
        self.design_theme_preset.setCurrentIndex(0)
        self.apply_site_theme_preset()

    def bump_section_order(self,field,delta):
        try:current=int(field.text().strip() or "0")
        except ValueError:current=0
        field.setText(str(max(0,min(10000,current+delta*10))))

    def load_site_design(self):
        if "site_design_manage" not in getattr(self,"admin_capabilities",set()):
            self.site_design_status.setText("홈페이지 디자인 관리 권한이 없습니다."); return
        self.site_design_status.setText("홈페이지 설정을 불러오는 중...")
        def done(result,error):
            if error:self.site_design_status.setText("불러오기 실패: "+str(error));return
            settings=result or {}; hero=settings.get("hero") or {}; theme=settings.get("theme") or {}; sections=settings.get("sections") or {}
            header=settings.get("header") or {}; footer=settings.get("footer") or {}; popup=settings.get("popup") or {}
            self.design_logo_text.setText(str(header.get("logo_text","MOAMOA"))); self.design_tagline.setText(str(header.get("tagline","Collect Your Little Friends!"))); self.design_logo_image.setText(str(header.get("logo_image_url","")))
            for field,value in zip(self.design_menu_labels,header.get("menu_labels",["홈","가챠","캐릭터 도감","샵","이벤트"])): field.setText(str(value))
            self.design_footer_title.setText(str(footer.get("title","MOAMOA"))); self.design_footer_copy.setText(str(footer.get("copy","작은 행운을 모으는 곳, 모아모아"))); self.design_footer_notice.setText(str(footer.get("notice","© 2026 MOAMOA · Demo")))
            self.design_popup_enabled.setChecked(popup.get("enabled",False) is True); self.design_popup_title.setText(str(popup.get("title",""))); self.design_popup_body.setPlainText(str(popup.get("body","")))
            self.design_popup_image.setText(str(popup.get("image_url",""))); self.design_popup_url.setText(str(popup.get("button_url",""))); self.design_popup_button.setText(str(popup.get("button_label","")))
            home_art=settings.get("home_art") or {}
            home_categories=settings.get("home_categories") if isinstance(settings.get("home_categories"),dict) else {}
            selected_categories=home_categories.get("visible") if isinstance(home_categories.get("visible"),list) else ["케이스","키링","그립톡","스티커"]
            self.design_home_categories.setText(", ".join(str(item).strip() for item in selected_categories if str(item).strip() and str(item).strip()!="기타"))
            self._site_icons=[dict(item) for item in (settings.get("icons") or []) if isinstance(item,dict) and item.get("id") and str(item.get("url") or "").startswith("https://")]
            self.render_site_icons()
            menu_icon_keys=header.get("menu_icon_keys") if isinstance(header.get("menu_icon_keys"),list) else []
            for index,combo in enumerate(self.design_menu_icon_keys):
                combo.blockSignals(True);combo.setCurrentIndex(max(0,combo.findData(menu_icon_keys[index] if index<len(menu_icon_keys) else "")));combo.blockSignals(False)
            home_icon_map=settings.get("home_icon_map") if isinstance(settings.get("home_icon_map"),dict) else {}
            for slot_key,combo in self.design_home_icon_keys.items():
                combo.blockSignals(True);combo.clear();combo.addItem("아이콘 없음","")
                for icon in self._site_icons:combo.addItem(str(icon.get("name") or icon.get("id")),str(icon.get("id")))
                combo.setCurrentIndex(max(0,combo.findData(str(home_icon_map.get(slot_key) or ""))));combo.blockSignals(False)
            for art_key,(field,preview,ratio) in self.design_home_art.items():
                field.setText(str(home_art.get(art_key,"")))
                self.set_site_design_image_preview(preview,field.text(),ratio.split(" · ")[0])
            saved_ticket_packages=settings.get("gacha_ticket_packages") if isinstance(settings.get("gacha_ticket_packages"),list) else []
            ticket_package_map={str(item.get("id") or ""):item for item in saved_ticket_packages if isinstance(item,dict)}
            for package_id,(ticket_count,price_field,active_check) in self.design_gacha_ticket_packages.items():
                package=ticket_package_map.get(package_id,{})
                price_field.setText(str(package.get("price_krw",{"ticket_1":1000,"ticket_5":4500,"ticket_10":8000}[package_id])))
                active_check.setChecked(package.get("active",True) is True)
            self.design_profile_default_avatar.setText(str(settings.get("profile_default_avatar_url","")))
            self.set_site_design_image_preview(self.design_profile_default_preview,self.design_profile_default_avatar.text(),"512×512px · 정사각형")
            character_art=settings.get("character_art") or {}
            profile_character_art=settings.get("profile_character_art") or {}
            saved_characters=settings.get("characters") if isinstance(settings.get("characters"),list) else []
            merged_characters=[dict(item) for item in self._site_character_defaults]
            by_id={item["id"]:item for item in merged_characters}
            for saved in saved_characters:
                if not isinstance(saved,dict):continue
                character_id=str(saved.get("id") or "").strip()
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",character_id):continue
                current=by_id.get(character_id)
                if current is None:
                    current={"id":character_id,"is_custom":True}
                    merged_characters.append(current);by_id[character_id]=current
                for key in ("name","animal","rarity","variety"):
                    value=str(saved.get(key) or "").strip()
                    if value:current[key]=value[:60]
            for character in merged_characters:
                character["image_url"]=str(character_art.get(character["id"],character.get("image_url","")) or "")
                character["profile_image_url"]=str(profile_character_art.get(character["id"],"") or "")
            self._site_characters=merged_characters
            saved_home_ranking=settings.get("home_ranking") if isinstance(settings.get("home_ranking"),list) else []
            self.refresh_home_rank_character_choices(saved_home_ranking)
            self.render_site_character_cards()
            if hasattr(self,"announcement_character"):
                selected_character=self.announcement_character.currentData()
                self.announcement_character.blockSignals(True)
                self.announcement_character.clear()
                self.announcement_character.addItem("연결할 캐릭터 없음","")
                for character in self._site_characters:
                    self.announcement_character.addItem(str(character.get("name") or character.get("id")),str(character.get("id") or ""))
                selected_index=self.announcement_character.findData(selected_character)
                self.announcement_character.setCurrentIndex(max(0,selected_index))
                self.announcement_character.blockSignals(False)
            for key,fields in self.design_page_controls.items():
                item=(settings.get("pages") or {}).get(key) or {}
                fields[0].setText(str(item.get("eyebrow",""))); fields[1].setText(str(item.get("title",""))); fields[2].setText(str(item.get("subtitle",""))); fields[3].setText(str(item.get("image_url","")))
                if len(fields)>4:self.set_site_design_image_preview(fields[4],fields[3].text(),"1600×900px")
            self.design_eyebrow.setText(str(hero.get("eyebrow",""))); self.design_title.setPlainText(str(hero.get("title","")))
            self.design_hero_title_image.setText(str(hero.get("title_image_url","")))
            self.set_site_design_image_preview(self.design_hero_title_preview,self.design_hero_title_image.text(),"투명 PNG · 가로형")
            self.design_subtitle.setText(str(hero.get("subtitle",""))); self.design_button_label.setText(str(hero.get("button_label","")))
            self.design_button_url.setText(str(hero.get("button_url",""))); self.design_hero_image.setText(str(hero.get("image_url","")))
            self.set_site_design_image_preview(self.design_hero_preview,self.design_hero_image.text(),"2560×1707px · 3:2")
            self.set_site_design_image_preview(self.design_logo_preview,self.design_logo_image.text(),"512×512px")
            self.set_site_design_image_preview(self.design_popup_preview,self.design_popup_image.text(),"1000×1200px")
            self.design_bg.setText(str(theme.get("background","#fff8fb"))); self.design_accent.setText(str(theme.get("accent","#e66d98"))); self.design_text.setText(str(theme.get("text","#79465d")))
            section_defaults={"quick_links":"바로가기","intro":"다양한 친구들의 세계","showcase":"새로운 친구들이 모였어요!","products":"추천 아이템","daily":"오늘의 작은 행운","promotions":"지금 진행 중인 혜택"}
            for key,(visible,order,title) in self.design_section_controls.items():
                item=sections.get(key) or {}; visible.setChecked(item.get("visible",True) is True); order.setText(str(item.get("sort",0))); title.setText(str(item.get("title") or section_defaults.get(key,"")) )
            self._site_design_original=settings
            self.site_design_status.setText("홈페이지 디자인 설정을 불러왔습니다.")
        self.run_async(self.admin_users.get_site_design,done)

    def site_design_payload(self):
        import re
        # 색상 편집은 일반 홈페이지 꾸미기 화면에서 숨겨져 있으므로,
        # 입력칸이 비어 있으면 기존 서버 테마(또는 기본 핑크 테마)를 그대로 보존합니다.
        original=getattr(self,"_site_design_original",{}) or {}
        original_theme=original.get("theme") if isinstance(original.get("theme"),dict) else {}
        defaults=("#fff8fb","#e66d98","#79465d")
        fields=(self.design_bg.text().strip(),self.design_accent.text().strip(),self.design_text.text().strip())
        colors=[value or str(original_theme.get(key) or default)
                for value,key,default in zip(fields,("background","accent","text"),defaults)]
        if any(not re.fullmatch(r"#[0-9a-fA-F]{6}",value) for value in colors):
            colors=list(defaults)
        hero={"eyebrow":self.design_eyebrow.text().strip(),"title":self.design_title.toPlainText().strip(),
              "subtitle":self.design_subtitle.text().strip(),"button_label":self.design_button_label.text().strip(),
              "button_url":self.design_button_url.text().strip(),"image_url":self.design_hero_image.text().strip(),"title_image_url":self.design_hero_title_image.text().strip()}
        if len(hero["title"])>180 or len(hero["subtitle"])>200 or len(hero["eyebrow"])>100:raise ValueError("배너 문구가 너무 깁니다.")
        if hero["image_url"] and not hero["image_url"].startswith("https://"):raise ValueError("이미지 주소는 HTTPS여야 합니다.")
        if hero["title_image_url"] and not hero["title_image_url"].startswith("https://"):raise ValueError("타이포그래피 이미지 주소는 HTTPS여야 합니다.")
        if hero["button_url"] and not (hero["button_url"].startswith("https://") or re.fullmatch(r"[a-zA-Z0-9_./#?=&%-]{1,300}",hero["button_url"])):raise ValueError("버튼 링크를 확인해 주세요.")
        sections={}
        for key,(visible,order,title) in self.design_section_controls.items():
            try:sort=int(order.text().strip() or "0")
            except ValueError:raise ValueError("영역 순서는 숫자로 입력해 주세요.")
            if sort<0 or sort>10000:raise ValueError("영역 순서는 0~10000 사이여야 합니다.")
            sections[key]={"visible":visible.isChecked(),"sort":sort,"title":title.text().strip()[:100]}
        header={"logo_text":self.design_logo_text.text().strip(),"tagline":self.design_tagline.text().strip(),"logo_image_url":self.design_logo_image.text().strip(),
                "menu_labels":[field.text().strip() for field in self.design_menu_labels]}
        footer={"title":self.design_footer_title.text().strip(),"copy":self.design_footer_copy.text().strip(),"notice":self.design_footer_notice.text().strip()}
        popup={"enabled":self.design_popup_enabled.isChecked(),"title":self.design_popup_title.text().strip(),
               "body":self.design_popup_body.toPlainText().strip(),"image_url":self.design_popup_image.text().strip(),
               "button_label":self.design_popup_button.text().strip(),"button_url":self.design_popup_url.text().strip()}
        if any(len(x)>40 for x in header["menu_labels"]) or len(header["logo_text"])>40 or len(header["tagline"])>100:raise ValueError("헤더 문구가 너무 깁니다.")
        if header["logo_image_url"] and not header["logo_image_url"].startswith("https://"):raise ValueError("로고 이미지 주소는 HTTPS여야 합니다.")
        if any(len(x)>160 for x in footer.values()):raise ValueError("푸터 문구가 너무 깁니다.")
        if len(popup["title"])>100 or len(popup["body"])>500 or len(popup["button_label"])>40:raise ValueError("팝업 문구가 너무 깁니다.")
        if popup["image_url"] and not popup["image_url"].startswith("https://"):raise ValueError("팝업 이미지 주소는 HTTPS여야 합니다.")
        if popup["button_url"] and not (popup["button_url"].startswith("https://") or re.fullmatch(r"[a-zA-Z0-9_./#?=&%-]{1,300}",popup["button_url"])):raise ValueError("팝업 버튼 링크를 확인해 주세요.")
        home_art={key:field.text().strip() for key,(field,preview,ratio) in self.design_home_art.items()}
        gacha_ticket_packages=[]
        for package_id,(ticket_count,price_field,active_check) in self.design_gacha_ticket_packages.items():
            raw_price=price_field.text().strip().replace(",","")
            if not raw_price.isdigit():raise ValueError("뽑기권 상품 가격은 숫자로 입력해 주세요.")
            price_krw=int(raw_price)
            if price_krw<100 or price_krw>1000000:raise ValueError("뽑기권 상품 가격은 100~1,000,000원 사이여야 합니다.")
            gacha_ticket_packages.append({"id":package_id,"name":f"뽑기권 {ticket_count}장","tickets":ticket_count,"price_krw":price_krw,"active":active_check.isChecked()})
        if not any(item["active"] for item in gacha_ticket_packages):raise ValueError("최소 한 개의 뽑기권 상품은 판매 중이어야 합니다.")
        home_ranking=[str(combo.currentData() or "") for combo in self.design_home_rank_slots]
        selected_ranks=[value for value in home_ranking if value]
        if len(selected_ranks)!=len(set(selected_ranks)):raise ValueError("인기 캐릭터 TOP 3에는 서로 다른 캐릭터를 지정해 주세요.")
        home_categories=list(dict.fromkeys(item.strip()[:40] for item in self.design_home_categories.text().split(",") if item.strip() and item.strip()!="기타"))
        icons=[]
        seen_icon_ids=set()
        for icon in self._site_icons:
            icon_id=str(icon.get("id") or "").strip()
            name=str(icon.get("name") or "").strip()
            url=str(icon.get("url") or "").strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,50}",icon_id):raise ValueError("아이콘 ID 형식이 올바르지 않습니다.")
            if icon_id in seen_icon_ids:raise ValueError("중복된 아이콘 ID가 있습니다.")
            if not name or len(name)>40 or not url.startswith("https://"):raise ValueError("아이콘 이름과 HTTPS 이미지 주소를 확인해 주세요.")
            seen_icon_ids.add(icon_id);icons.append({"id":icon_id,"name":name,"url":url})
        if len(icons)>100:raise ValueError("공용 아이콘은 최대 100개까지 등록할 수 있습니다.")
        icon_ids={item["id"] for item in icons}
        header["menu_icon_keys"]=[str(combo.currentData() or "") for combo in self.design_menu_icon_keys]
        if any(key and key not in icon_ids for key in header["menu_icon_keys"]):raise ValueError("메뉴에 연결된 아이콘이 보관함에 없습니다.")
        home_icon_map={slot_key:str(combo.currentData() or "") for slot_key,combo in self.design_home_icon_keys.items()}
        if any(icon_id and icon_id not in icon_ids for icon_id in home_icon_map.values()):raise ValueError("메인 화면에 연결된 아이콘을 보관함에서 찾을 수 없습니다.")
        if len(home_categories)>30:raise ValueError("메인에 노출할 카테고리는 최대 30개까지 선택할 수 있습니다.")
        if any(value and not value.startswith("https://") for value in home_art.values()):raise ValueError("홈페이지 배너 이미지는 HTTPS 주소여야 합니다.")
        profile_default_avatar_url=self.design_profile_default_avatar.text().strip()
        if profile_default_avatar_url and not profile_default_avatar_url.startswith("https://"):raise ValueError("기본 프로필 이미지는 HTTPS 주소여야 합니다.")
        character_art={str(character.get("id")):str(character.get("image_url") or "").strip() for character in self._site_characters}
        profile_character_art={str(character.get("id")):str(character.get("profile_image_url") or "").strip() for character in self._site_characters}
        if any(value and not value.startswith("https://") for value in character_art.values()):raise ValueError("도감용 캐릭터 이미지는 HTTPS 주소여야 합니다.")
        if any(value and not value.startswith("https://") for value in profile_character_art.values()):raise ValueError("프로필용 캐릭터 이미지는 HTTPS 주소여야 합니다.")
        characters=[]
        for character in self._site_characters:
            character_id=str(character.get("id") or "").strip()
            name=str(character.get("name") or "").strip()
            animal=str(character.get("animal") or "").strip()
            rarity=str(character.get("rarity") or "일반").strip()
            variety=str(character.get("variety") or animal).strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",character_id):raise ValueError("캐릭터 식별자 형식이 올바르지 않습니다.")
            if not name or not animal:raise ValueError("모든 캐릭터에 이름과 동물 종류가 필요합니다.")
            if rarity not in ("일반","희귀","에픽","전설"):raise ValueError(f"{name} 캐릭터의 등급을 확인해 주세요.")
            characters.append({"id":character_id,"name":name[:40],"animal":animal[:40],"rarity":rarity,"variety":variety[:60]})
        if len(characters)>300:raise ValueError("캐릭터는 최대 300종까지 등록할 수 있습니다.")
        if len({item["id"] for item in characters})!=len(characters):raise ValueError("중복된 캐릭터 ID가 있습니다.")
        pages={}
        for key,fields in self.design_page_controls.items():
            item={"eyebrow":fields[0].text().strip(),"title":fields[1].text().strip(),"subtitle":fields[2].text().strip(),"image_url":fields[3].text().strip()}
            if any(len(item[name])>limit for name,limit in (("eyebrow",80),("title",100),("subtitle",180))):raise ValueError("서브페이지 문구가 너무 깁니다.")
            if item["image_url"] and not item["image_url"].startswith("https://"):raise ValueError("서브페이지 이미지는 HTTPS 주소여야 합니다.")
            pages[key]=item
        return {"version":7,"theme":{"background":colors[0],"accent":colors[1],"text":colors[2]},"hero":hero,"sections":sections,"header":header,"footer":footer,"popup":popup,"home_art":home_art,"gacha_ticket_packages":gacha_ticket_packages,"home_ranking":home_ranking,"home_categories":{"visible":home_categories},"icons":icons,"home_icon_map":home_icon_map,"profile_default_avatar_url":profile_default_avatar_url,"character_art":character_art,"profile_character_art":profile_character_art,"characters":characters,"pages":pages}

    def refresh_home_rank_character_choices(self,selected_ids=None):
        if not hasattr(self,"design_home_rank_slots"):return
        selected_ids=list(selected_ids) if isinstance(selected_ids,(list,tuple)) else []
        for index,combo in enumerate(self.design_home_rank_slots):
            desired=str(selected_ids[index] if index<len(selected_ids) else "")
            if not desired and index<len(self._site_characters):
                desired=str(self._site_characters[index].get("id") or "")
            combo.blockSignals(True)
            combo.clear();combo.addItem("캐릭터 선택","")
            for character in self._site_characters:
                character_id=str(character.get("id") or "")
                name=str(character.get("name") or character_id)
                animal=str(character.get("animal") or "")
                combo.addItem(f"{name} · {animal}" if animal else name,character_id)
            selected_index=combo.findData(desired)
            combo.setCurrentIndex(selected_index if selected_index>=0 else 0)
            combo.blockSignals(False)

    def set_site_design_image_preview(self,label,url,recommendation=""):
        url=str(url or "").strip()
        label._moamoa_preview_url=url
        if not url:
            label.setPixmap(QPixmap()); label.setText("이미지를 업로드하면 미리보기가 표시됩니다."+(f" · 권장 {recommendation}" if recommendation else "")); return
        if not url.startswith("https://"):
            label.setPixmap(QPixmap()); label.setText("HTTPS 이미지 주소가 아닙니다. 업로드한 이미지 URL을 확인해 주세요."); return
        label.setPixmap(QPixmap()); label.setText("이미지 미리보기를 불러오는 중...")
        def fetch():
            import urllib.request
            request=urllib.request.Request(url,headers={"User-Agent":"MOAMOA-Manager/1.83","Accept":"image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"})
            with urllib.request.urlopen(request,timeout=18) as response:
                data=response.read(8*1024*1024+1)
                if len(data)>8*1024*1024: raise ValueError("이미지가 8MB를 초과합니다.")
                return data
        def done(data,error):
            if getattr(label,"_moamoa_preview_url","")!=url:return
            if error:
                label.setPixmap(QPixmap()); label.setText("미리보기 실패: "+str(error)[:180]); return
            pixmap=QPixmap()
            if not pixmap.loadFromData(data):
                label.setPixmap(QPixmap()); label.setText("이미지 파일을 해석하지 못했습니다. JPG/PNG/WebP 파일인지 확인해 주세요."); return
            label.setPixmap(pixmap.scaled(max(220,label.width()-20),max(70,label.height()-12),Qt.KeepAspectRatio,Qt.SmoothTransformation))
            label.setText("")
            label.setToolTip(f"원본 크기: {pixmap.width()} × {pixmap.height()}px"+(f" · 권장 {recommendation}" if recommendation else ""))
        self.run_async(fetch,done)

    def preview_site_design(self):
        try:payload=self.site_design_payload()
        except ValueError as exc:QMessageBox.warning(self,"입력 확인",str(exc));return
        dialog=QDialog(self); dialog.setWindowTitle("미리보기에서 바로 편집"); dialog.resize(980,700)
        image_state={"url":""}
        root=QVBoxLayout(dialog)
        top=QHBoxLayout(); top.addWidget(QLabel("편집할 페이지"))
        target=QComboBox()
        target.addItem("홈페이지 메인 배너","home")
        page_labels={"gacha":"가챠","collection":"캐릭터 도감","character":"캐릭터 상세","shop":"샵","event":"이벤트","mypage":"마이페이지","orders":"주문 내역","auth":"로그인·회원가입","terms":"이용약관","privacy":"개인정보 처리방침","payment-success":"결제 완료"}
        for key,label in page_labels.items():target.addItem(label,key)
        top.addWidget(target,1); mode=QComboBox(); mode.addItems(["PC 화면","모바일 화면"]); top.addWidget(mode); root.addLayout(top)
        body=QHBoxLayout()
        edit_group=QGroupBox("선택한 페이지 바로 수정"); edit_form=QFormLayout(edit_group)
        edit_eyebrow=QLineEdit(); edit_title=QLineEdit(); edit_subtitle=QLineEdit(); edit_image=QLineEdit()
        edit_form.addRow("상단 문구",edit_eyebrow); edit_form.addRow("제목",edit_title); edit_form.addRow("설명",edit_subtitle); edit_form.addRow("이미지 HTTPS 주소",edit_image)
        body.addWidget(edit_group,1)
        preview_group=QGroupBox("실시간 미리보기"); preview_layout=QVBoxLayout(preview_group)
        preview_card=QFrame(); preview_card.setMinimumHeight(300)
        preview_inside=QVBoxLayout(preview_card); preview_inside.setContentsMargins(22,22,22,22)
        preview_brand=QLabel("MOAMOA  ·  Collect Your Little Friends!"); preview_brand.setStyleSheet("font-weight:800;font-size:13px;")
        preview_eyebrow=QLabel(); preview_eyebrow.setStyleSheet("font-size:11px;font-weight:800;")
        preview_title=QLabel(); preview_title.setWordWrap(True); preview_title.setStyleSheet("font-size:25px;font-weight:900;")
        preview_subtitle=QLabel(); preview_subtitle.setWordWrap(True)
        preview_image=QLabel("대표 이미지가 설정되지 않았습니다."); preview_image.setWordWrap(True); preview_image.setAlignment(Qt.AlignCenter); preview_image.setMinimumHeight(150); preview_image.setMaximumHeight(260); preview_image.setStyleSheet("background:#fff;border:1px dashed #edcbd9;border-radius:14px;padding:8px;color:#9a8290;")
        preview_inside.addWidget(preview_brand); preview_inside.addSpacing(12); preview_inside.addWidget(preview_eyebrow); preview_inside.addWidget(preview_title); preview_inside.addWidget(preview_subtitle); preview_inside.addStretch(); preview_inside.addWidget(preview_image)
        preview_layout.addWidget(preview_card,1); body.addWidget(preview_group,2); root.addLayout(body,1)
        note=QLabel("여기서 수정한 내용은 왼쪽 편집 화면에도 연결됩니다. 실제 홈페이지 반영은 '저장 및 홈페이지 반영'을 눌러야 완료됩니다.")
        note.setObjectName("muted"); note.setWordWrap(True); root.addWidget(note)
        buttons=QHBoxLayout(); open_site=self.button("실제 홈페이지 열기",lambda:QDesktopServices.openUrl(QUrl("https://hongjw321.github.io/moamoa/")));buttons.addWidget(open_site);buttons.addStretch();buttons.addWidget(self.button("닫기",dialog.accept));root.addLayout(buttons)
        current={"fields":None,"key":None}
        def bind_target(index):
            key=target.itemData(index)
            if key=="home":
                fields=(self.design_eyebrow,self.design_title,self.design_subtitle,self.design_hero_image)
                values=(fields[0].text(),fields[1].toPlainText(),fields[2].text(),fields[3].text())
            else:
                fields=self.design_page_controls.get(key)
                if not fields:return
                values=tuple(field.text() for field in fields)
            current["fields"]=fields;current["key"]=key
            for widget,value in zip((edit_eyebrow,edit_title,edit_subtitle,edit_image),values):widget.blockSignals(True);widget.setText(value);widget.blockSignals(False)
            render()
        def render():
            key=current["key"] or "home"
            bg=self.design_bg.text().strip();accent=self.design_accent.text().strip();fg=self.design_text.text().strip()
            bg=bg if re.fullmatch(r"#[0-9a-fA-F]{6}",bg) else "#fff8fb"
            accent=accent if re.fullmatch(r"#[0-9a-fA-F]{6}",accent) else "#e66d98"
            fg=fg if re.fullmatch(r"#[0-9a-fA-F]{6}",fg) else "#79465d"
            preview_card.setStyleSheet("QFrame{background:"+bg+";border:1px solid #f0dce5;border-radius:20px;}")
            preview_brand.setStyleSheet("color:"+fg+";font-weight:800;font-size:13px;")
            preview_eyebrow.setStyleSheet("color:"+accent+";font-size:11px;font-weight:800;")
            preview_title.setStyleSheet("color:"+fg+";font-size:25px;font-weight:900;")
            preview_subtitle.setStyleSheet("color:"+fg+";font-size:13px;")
            preview_eyebrow.setText(edit_eyebrow.text() or "MOAMOA")
            preview_title.setText(edit_title.text() or "페이지 제목 미리보기")
            preview_subtitle.setText(edit_subtitle.text() or "페이지 설명 미리보기")
            image_url=edit_image.text().strip()
            if not image_url:
                preview_image.setPixmap(QPixmap());preview_image.setText("대표 이미지가 설정되지 않았습니다.");image_state["url"]=""
            elif not re.fullmatch(r"https://[^\s]+",image_url):
                preview_image.setPixmap(QPixmap());preview_image.setText("HTTPS 이미지 주소를 입력하면 실제 이미지가 표시됩니다.");image_state["url"]=""
            elif image_state["url"]!=image_url:
                image_state["url"]=image_url
                preview_image.setPixmap(QPixmap());preview_image.setText("이미지를 불러오는 중...")
                def fetch_preview():
                    import urllib.request
                    request=urllib.request.Request(image_url,headers={"User-Agent":"MOAMOA-Manager/1.83","Accept":"image/*,*/*;q=0.8"})
                    with urllib.request.urlopen(request,timeout=18) as response:
                        data=response.read(8*1024*1024+1)
                    if len(data)>8*1024*1024:raise ValueError("미리보기 이미지가 8MB를 초과합니다.")
                    return data
                def preview_done(data,error,requested_url=image_url):
                    if requested_url!=edit_image.text().strip():return
                    if error:
                        preview_image.setPixmap(QPixmap());preview_image.setText("이미지를 불러오지 못했습니다: "+str(error)[:180]);return
                    pixmap=QPixmap()
                    if not pixmap.loadFromData(data):
                        preview_image.setPixmap(QPixmap());preview_image.setText("이미지 형식을 확인해 주세요. JPG/PNG/WebP 지원");return
                    preview_image.setPixmap(pixmap.scaled(620,240,Qt.KeepAspectRatio,Qt.SmoothTransformation))
                    preview_image.setText("")
                self.run_async(fetch_preview,preview_done)
            preview_brand.setVisible(key=="home")
        def push_edits():
            fields=current["fields"]
            if not fields:return
            vals=(edit_eyebrow.text(),edit_title.text(),edit_subtitle.text(),edit_image.text())
            if current["key"]=="home":
                fields[0].setText(vals[0]);fields[1].setPlainText(vals[1]);fields[2].setText(vals[2]);fields[3].setText(vals[3])
            else:
                for field,value in zip(fields,vals):field.setText(value)
        def edited(_value=None):
            push_edits();render()
        for widget in (edit_eyebrow,edit_title,edit_subtitle,edit_image):widget.textEdited.connect(edited)
        target.currentIndexChanged.connect(bind_target)
        def change_mode(index):
            if index==1:dialog.resize(430,760);preview_card.setMaximumWidth(360);edit_group.setMaximumWidth(390)
            else:dialog.resize(980,700);preview_card.setMaximumWidth(16777215);edit_group.setMaximumWidth(16777215)
        mode.currentIndexChanged.connect(change_mode)
        bind_target(0)
        dialog.exec()

    def render_site_icons(self):
        if not hasattr(self,"design_icon_table"):return
        self.design_icon_table.setRowCount(0)
        for icon in self._site_icons:
            row=self.design_icon_table.rowCount();self.design_icon_table.insertRow(row)
            self.design_icon_table.setItem(row,0,QTableWidgetItem(str(icon.get("name") or icon.get("id") or "")))
            preview=QLabel();preview.setFixedSize(42,42);preview.setAlignment(Qt.AlignCenter)
            preview.setStyleSheet("background:#fff7fb;border:1px solid #f0dce5;border-radius:8px;padding:3px;")
            self.design_icon_table.setCellWidget(row,1,preview)
            self.set_site_design_image_preview(preview,str(icon.get("url") or ""),"아이콘 · 정사각형 권장")
            self.design_icon_table.setItem(row,2,QTableWidgetItem(str(icon.get("url") or "")))
        # Keep every icon assignment selector synchronized immediately after add/remove.
        # Clearing a saved icon also resets any selector that referenced the deleted ID.
        selectors=[
            *getattr(self,"design_menu_icon_keys",[]),
            *getattr(self,"design_home_icon_keys",{}).values(),
        ]
        for combo in selectors:
            selected=str(combo.currentData() or "")
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("기본 아이콘 사용" if combo in getattr(self,"design_menu_icon_keys",[]) else "아이콘 없음","")
            for icon in self._site_icons:
                combo.addItem(str(icon.get("name") or icon.get("id")),str(icon.get("id")))
            combo.setCurrentIndex(max(0,combo.findData(selected)))
            combo.blockSignals(False)

    def add_site_icon(self):
        name,ok=QInputDialog.getText(self,"공용 아이콘 등록","아이콘 이름")
        if not ok:return
        name=name.strip()
        if not name or len(name)>40:
            QMessageBox.warning(self,"아이콘 이름 확인","아이콘 이름은 1~40자로 입력해 주세요.");return
        if any(str(item.get("name") or "").casefold()==name.casefold() for item in self._site_icons):
            QMessageBox.warning(self,"중복 아이콘","같은 이름의 아이콘이 이미 있습니다.");return
        path,_=QFileDialog.getOpenFileName(self,"아이콘 이미지 선택","","이미지 파일 (*.png *.webp *.jpg *.jpeg)")
        if not path:return
        self.site_design_status.setText("공용 아이콘을 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("아이콘 업로드 실패: "+str(error));return
            import re
            base=re.sub(r"[^a-zA-Z0-9_-]+","-",name.lower()).strip("-")[:36] or "icon"
            icon_id=base;suffix=2;existing={str(item.get("id") or "") for item in self._site_icons}
            while icon_id in existing:icon_id=f"{base}-{suffix}";suffix+=1
            self._site_icons.append({"id":icon_id,"name":name,"url":url})
            self.render_site_icons()
            self.site_design_status.setText("아이콘 업로드 완료. 메뉴 또는 카테고리에 연결한 뒤 '저장 및 홈페이지 반영'을 눌러주세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def remove_site_icon(self):
        row=self.design_icon_table.currentRow()
        if row<0 or row>=len(self._site_icons):
            QMessageBox.information(self,"아이콘 선택","삭제할 아이콘을 목록에서 선택해 주세요.");return
        icon=self._site_icons[row]
        if QMessageBox.question(self,"아이콘 삭제",f"'{icon.get('name')}' 아이콘을 보관함에서 삭제할까요? 연결된 메뉴·카테고리 지정도 해제해야 합니다.")!=QMessageBox.Yes:return
        self._site_icons.pop(row);self.render_site_icons()
        self.site_design_status.setText("아이콘을 목록에서 제거했습니다. 연결된 메뉴·카테고리도 확인한 뒤 저장해 주세요.")

    def upload_site_home_art(self,art_key,field,preview):
        path,_=QFileDialog.getOpenFileName(self,"홈페이지 배너 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("홈페이지 배너 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("배너 이미지 업로드 실패: "+str(error));return
            field.setText(url)
            self.set_site_design_image_preview(preview,url,{"new_character":"1200×600px","welcome_event":"600×600px","season_event":"1200×600px","rank_1":"512×512px","rank_2":"512×512px","rank_3":"512×512px","gacha_promo":"1200×600px","product_1":"800×800px","product_2":"800×800px","product_3":"800×800px","product_4":"800×800px"}.get(art_key,""))
            self.site_design_status.setText("배너 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def site_character_animal_group(self,value):
        animal=str(value or "").strip()
        if "고양이" in animal:return "고양이"
        if animal=="웰시코기" or "강아지" in animal:return "강아지"
        return animal or "기타"

    def render_site_character_cards(self):
        if not hasattr(self,"design_character_cards_layout"):return
        while self.design_character_cards_layout.count():
            item=self.design_character_cards_layout.takeAt(0)
            widget=item.widget()
            if widget:widget.deleteLater()
        self.design_character_art={}
        selected=self.design_character_category.currentData() if hasattr(self,"design_character_category") else "all"
        query=self.design_character_search.text().strip().casefold() if hasattr(self,"design_character_search") else ""
        animals=sorted({self.site_character_animal_group(item.get("animal")) for item in self._site_characters},key=str.casefold)
        if hasattr(self,"design_character_category"):
            previous=self.design_character_category.currentData()
            self.design_character_category.blockSignals(True)
            self.design_character_category.clear();self.design_character_category.addItem("동물 카테고리 선택","__choose__");self.design_character_category.addItem(f"전체 보기 ({len(self._site_characters)}종)","all")
            for animal in animals:
                count=sum(1 for item in self._site_characters if self.site_character_animal_group(item.get("animal"))==animal)
                self.design_character_category.addItem(f"{animal} ({count}종)",animal)
            index=self.design_character_category.findData(previous)
            self.design_character_category.setCurrentIndex(index if index>=0 else 0)
            self.design_character_category.blockSignals(False)
            selected=self.design_character_category.currentData()
        filtered=[item for item in self._site_characters
            if (selected=="all" or (selected=="__choose__" and bool(query)) or (selected!="__choose__" and self.site_character_animal_group(item.get("animal"))==selected))
            and (not query or query in " ".join(str(item.get(key,"")) for key in ("name","animal","rarity","id")).casefold())]
        self.design_character_count.setText(f"전체 {len(self._site_characters)}종 등록 · 현재 표시 {len(filtered)}종 · 동물 종류 {len(animals)}개")
        if not filtered:
            empty=QLabel("동물 카테고리를 선택하면 해당 동물 친구들만 표시됩니다." if selected=="__choose__" and not query else "조건에 맞는 캐릭터가 없습니다. 검색어나 동물 카테고리를 바꿔보세요.")
            empty.setObjectName("muted");self.design_character_cards_layout.addWidget(empty)
        for character in filtered:
            character_id=str(character["id"]);name=str(character.get("name") or "이름 없음")
            animal=str(character.get("animal") or "기타");rarity=str(character.get("rarity") or "일반")
            card=QGroupBox(f"{name}  ·  {animal}  ·  {rarity}")
            card_layout=QVBoxLayout(card);card_layout.setContentsMargins(10,8,10,8);card_layout.setSpacing(7)
            catalogue_row=QHBoxLayout()
            preview=QLabel("도감용 원화")
            preview.setAlignment(Qt.AlignCenter);preview.setFixedSize(68,68)
            preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:10px;color:#9b7587;padding:3px;")
            field=QLineEdit(str(character.get("image_url") or ""))
            field.setPlaceholderText("도감에 표시할 캐릭터 원화 이미지 주소")
            field.textChanged.connect(lambda value,k=character_id:self.update_site_character_image_value(k,value))
            upload=self.button("도감 이미지 업로드",lambda checked=False,k=character_id,f=field,p=preview:self.upload_site_character_art(k,f,p))
            catalogue_row.addWidget(preview);catalogue_row.addWidget(field,1);catalogue_row.addWidget(upload)
            card_layout.addLayout(catalogue_row)
            profile_row=QHBoxLayout()
            profile_preview=QLabel("프로필용")
            profile_preview.setAlignment(Qt.AlignCenter);profile_preview.setFixedSize(68,68)
            profile_preview.setStyleSheet("background:#fff7fb;border:1px dashed #e9bfd0;border-radius:10px;color:#9b7587;padding:3px;")
            profile_field=QLineEdit(str(character.get("profile_image_url") or ""))
            profile_field.setPlaceholderText("회원 프로필 선택 팝업에 표시할 전용 이미지 주소")
            profile_field.textChanged.connect(lambda value,k=character_id:self.update_site_character_profile_image_value(k,value))
            profile_upload=self.button("프로필 이미지 업로드",lambda checked=False,k=character_id,f=profile_field,p=profile_preview:self.upload_site_character_profile_art(k,f,p))
            profile_row.addWidget(profile_preview);profile_row.addWidget(profile_field,1);profile_row.addWidget(profile_upload)
            card_layout.addLayout(profile_row)
            actions=QHBoxLayout()
            actions.addWidget(self.button("정보 수정",lambda checked=False,k=character_id:self.edit_site_character(k)))
            if character.get("is_custom"):
                actions.addWidget(self.button("삭제",lambda checked=False,k=character_id:self.remove_site_character(k)))
            actions.addStretch();card_layout.addLayout(actions)
            self.design_character_art[character_id]=(field,preview,name,animal,rarity,profile_field,profile_preview)
            if len(filtered)<=40:
                self.set_site_design_image_preview(preview,field.text(),"도감용 · 512×512px")
                self.set_site_design_image_preview(profile_preview,profile_field.text(),"프로필용 · 512×512px")
            else:
                preview.setText("카테고리 선택 시 미리보기")
                profile_preview.setText("카테고리 선택 시 미리보기")
            self.design_character_cards_layout.addWidget(card)
        self.design_character_cards_layout.addStretch()

    def update_site_character_image_value(self,character_id,value):
        character=next((item for item in self._site_characters if item.get("id")==character_id),None)
        if character:character["image_url"]=str(value or "").strip()

    def update_site_character_profile_image_value(self,character_id,value):
        character=next((item for item in self._site_characters if item.get("id")==character_id),None)
        if character:character["profile_image_url"]=str(value or "").strip()

    def upload_site_character_profile_art(self,character_id,field,preview):
        character=self.design_character_art.get(character_id)
        character_name=character[2] if character else character_id
        path,_=QFileDialog.getOpenFileName(self,character_name+" 프로필 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText(character_name+" 전용 프로필 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText(character_name+" 프로필 이미지 업로드 실패: "+str(error));return
            field.setText(url)
            self.set_site_design_image_preview(preview,url,"프로필용 512×512px")
            self.site_design_status.setText(character_name+" 프로필 전용 이미지 업로드 완료. 저장하면 도감 원화와 별도로 반영됩니다.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def edit_site_character(self,character_id):
        character=next((item for item in self._site_characters if item.get("id")==character_id),None)
        if not character:return
        dialog=QDialog(self);dialog.setWindowTitle("캐릭터 정보 수정");dialog.resize(420,320)
        layout=QVBoxLayout(dialog);form=QFormLayout()
        name=QLineEdit(str(character.get("name") or ""))
        animal=QLineEdit(str(character.get("animal") or ""))
        rarity=QComboBox();rarity.addItems(["일반","희귀","에픽","전설"])
        rarity.setCurrentText(str(character.get("rarity") or "일반"))
        variety=QLineEdit(str(character.get("variety") or character.get("animal") or ""))
        form.addRow("캐릭터 이름",name);form.addRow("동물 종류",animal)
        form.addRow("등급",rarity);form.addRow("세부 종류",variety)
        layout.addLayout(form)
        note=QLabel("정보를 수정해도 기존 이미지 주소와 보유 데이터는 유지됩니다. 동물 종류를 바꾸면 카테고리도 함께 이동합니다.")
        note.setWordWrap(True);note.setObjectName("muted");layout.addWidget(note)
        actions=QHBoxLayout();actions.addStretch()
        actions.addWidget(self.button("취소",dialog.reject))
        actions.addWidget(self.button("변경 저장",dialog.accept,True));layout.addLayout(actions)
        if dialog.exec()!=QDialog.Accepted:return
        character_name=name.text().strip();animal_name=animal.text().strip();variety_name=variety.text().strip()
        if not character_name or not animal_name:
            QMessageBox.warning(self,"입력 확인","캐릭터 이름과 동물 종류를 모두 입력해 주세요.");return
        if len(character_name)>40 or len(animal_name)>40 or len(variety_name)>60:
            QMessageBox.warning(self,"입력 확인","이름과 동물 종류는 40자, 세부 종류는 60자 이내로 입력해 주세요.");return
        character.update({"name":character_name,"animal":animal_name,"rarity":rarity.currentText(),
            "variety":variety_name or animal_name})
        self.refresh_home_rank_character_choices([combo.currentData() for combo in self.design_home_rank_slots])
        self.render_site_character_cards()
        category=self.site_character_animal_group(animal_name)
        index=self.design_character_category.findData(category)
        if index>=0:self.design_character_category.setCurrentIndex(index)
        self.site_design_status.setText(f"{character_name} 정보를 수정했습니다. '저장 및 홈페이지 반영'을 눌러주세요.")

    def add_site_character(self):
        dialog=QDialog(self);dialog.setWindowTitle("새 캐릭터 등록");dialog.resize(420,300)
        layout=QVBoxLayout(dialog);form=QFormLayout()
        name=QLineEdit();name.setPlaceholderText("예: 별이")
        animal=QLineEdit();animal.setPlaceholderText("예: 여우, 사슴, 고양이")
        rarity=QComboBox();rarity.addItems(["일반","희귀","에픽","전설"])
        variety=QLineEdit();variety.setPlaceholderText("세부 종류 (선택)")
        form.addRow("캐릭터 이름",name);form.addRow("동물 종류",animal);form.addRow("등급",rarity);form.addRow("세부 종류",variety)
        layout.addLayout(form)
        note=QLabel("등록 후 이미지 업로드 버튼으로 그림을 연결할 수 있습니다. 이름과 동물 종류는 도감 카테고리에도 사용됩니다.")
        note.setWordWrap(True);note.setObjectName("muted");layout.addWidget(note)
        actions=QHBoxLayout();actions.addStretch();actions.addWidget(self.button("취소",dialog.reject));actions.addWidget(self.button("등록",dialog.accept,True));layout.addLayout(actions)
        if dialog.exec()!=QDialog.Accepted:return
        character_name=name.text().strip();animal_name=animal.text().strip();variety_name=variety.text().strip()
        if not character_name or not animal_name:
            QMessageBox.warning(self,"입력 확인","캐릭터 이름과 동물 종류를 모두 입력해 주세요.");return
        if len(character_name)>40 or len(animal_name)>40 or len(variety_name)>60:
            QMessageBox.warning(self,"입력 확인","이름과 동물 종류는 40자, 세부 종류는 60자 이내로 입력해 주세요.");return
        digest=hashlib.sha1((character_name+animal_name+datetime.now().isoformat()).encode("utf-8")).hexdigest()[:12]
        character_id="custom_"+digest
        self._site_characters.append({"id":character_id,"name":character_name,"animal":animal_name,"rarity":rarity.currentText(),
            "variety":variety_name or animal_name,"image_url":"","is_custom":True})
        self.render_site_character_cards()
        index=self.design_character_category.findData(self.site_character_animal_group(animal_name))
        if index>=0:self.design_character_category.setCurrentIndex(index)
        self.site_design_status.setText(f"{character_name} 캐릭터를 추가했습니다. 이미지를 연결하고 '저장 및 홈페이지 반영'을 눌러주세요.")

    def remove_site_character(self,character_id):
        character=next((item for item in self._site_characters if item.get("id")==character_id),None)
        if not character or not character.get("is_custom"):return
        if QMessageBox.question(self,"캐릭터 삭제",f"{character.get('name')} 캐릭터를 목록에서 삭제할까요?")!=QMessageBox.Yes:return
        self._site_characters=[item for item in self._site_characters if item.get("id")!=character_id]
        self.refresh_home_rank_character_choices([combo.currentData() for combo in self.design_home_rank_slots])
        self.render_site_character_cards()
        self.site_design_status.setText("캐릭터를 삭제했습니다. 저장해야 홈페이지에도 반영됩니다.")

    def upload_site_profile_default_avatar(self):
        path,_=QFileDialog.getOpenFileName(self,"기본 프로필 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("기본 프로필 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("기본 프로필 이미지 업로드 실패: "+str(error));return
            self.design_profile_default_avatar.setText(url)
            self.set_site_design_image_preview(self.design_profile_default_preview,url,"512×512px · 정사각형")
            self.site_design_status.setText("기본 프로필 이미지 업로드 완료. 저장하면 기본 프로필로 반영됩니다.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_character_art(self,character_id,field,preview):
        character=self.design_character_art.get(character_id)
        character_name=character[2] if character else character_id
        path,_=QFileDialog.getOpenFileName(self,character_name+" 캐릭터 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText(character_name+" 캐릭터 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText(character_name+" 이미지 업로드 실패: "+str(error));return
            field.setText(url)
            self.set_site_design_image_preview(preview,url,"512×512px · 정사각형")
            self.site_design_status.setText(character_name+" 이미지 업로드 완료. 전체 캐릭터 이미지를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_hero_image(self):
        path,_=QFileDialog.getOpenFileName(self,"메인 배너 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("대표 배너 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("이미지 업로드 실패: "+str(error));return
            self.design_hero_image.setText(url); self.set_site_design_image_preview(self.design_hero_preview,url,"2560×1707px · 3:2"); self.site_design_status.setText("대표 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_hero_title_image(self):
        path,_=QFileDialog.getOpenFileName(self,"메인 제목 타이포그래피 이미지 선택","","투명 PNG 이미지 (*.png);;이미지 파일 (*.png *.webp *.jpg *.jpeg)")
        if not path:return
        self.site_design_status.setText("메인 제목 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("타이포그래피 업로드 실패: "+str(error));return
            self.design_hero_title_image.setText(url)
            self.set_site_design_image_preview(self.design_hero_title_preview,url,"투명 PNG · 가로형")
            self.site_design_status.setText("메인 제목 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_logo_image(self):
        path,_=QFileDialog.getOpenFileName(self,"로고 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("로고 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("로고 업로드 실패: "+str(error));return
            self.design_logo_image.setText(url); self.set_site_design_image_preview(self.design_logo_preview,url,"512×512px"); self.site_design_status.setText("로고 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_popup_image(self):
        path,_=QFileDialog.getOpenFileName(self,"팝업 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("팝업 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("이미지 업로드 실패: "+str(error));return
            self.design_popup_image.setText(url); self.set_site_design_image_preview(self.design_popup_preview,url,"1000×1200px"); self.site_design_status.setText("팝업 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def upload_site_page_image(self,page_key):
        fields=self.design_page_controls.get(page_key)
        if not fields:return
        path,_=QFileDialog.getOpenFileName(self,"서브페이지 대표 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.site_design_status.setText("페이지 대표 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.site_design_status.setText("페이지 이미지 업로드 실패: "+str(error));return
            fields[3].setText(url)
            if len(fields)>4:self.set_site_design_image_preview(fields[4],url,"1600×900px")
            self.site_design_status.setText("페이지 대표 이미지 업로드 완료. 미리보기를 확인한 뒤 저장하세요.")
        self.run_async(lambda:self.admin_users.upload_promotion_image(path),done)

    def show_site_design_history(self):
        revisions=self.store.load_site_design_revisions()
        dialog=QDialog(self); dialog.setWindowTitle("홈페이지 디자인 변경 이력"); dialog.resize(860,480)
        layout=QVBoxLayout(dialog)
        note=QLabel("이 이력은 현재 PC에 저장된 기록입니다. 선택한 버전을 홈페이지에 다시 적용하면 현재 디자인이 덮어써집니다.")
        note.setWordWrap(True); note.setObjectName("muted"); layout.addWidget(note)
        table=QTableWidget(0,3); table.setHorizontalHeaderLabels(["저장 일시","구분","요약"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setSelectionBehavior(QTableWidget.SelectRows); table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setRowCount(len(revisions))
        for index,item in enumerate(revisions):
            settings=item.get("settings") or {}; hero=settings.get("hero") or {}; theme=settings.get("theme") or {}
            values=[item.get("created_at",""),item.get("label","저장"),str(hero.get("title",""))[:100]+f' · {theme.get("accent","")}']
            for col,value in enumerate(values):
                cell=QTableWidgetItem(str(value))
                if col==0:cell.setData(Qt.UserRole,item)
                table.setItem(index,col,cell)
        layout.addWidget(table,1)
        actions=QHBoxLayout()
        restore=self.button("선택한 버전 복원",lambda:self.restore_site_design_revision(table,dialog),True)
        restore.setEnabled(bool(revisions)); actions.addWidget(restore)
        actions.addStretch(); actions.addWidget(self.button("닫기",dialog.accept)); layout.addLayout(actions)
        if revisions:table.selectRow(0)
        dialog.exec()

    def restore_site_design_revision(self,table,dialog):
        row=table.currentRow()
        cell=table.item(row,0) if row>=0 else None
        revision=cell.data(Qt.UserRole) if cell else None
        settings=revision.get("settings") if isinstance(revision,dict) else None
        if not isinstance(settings,dict):
            QMessageBox.information(self,"버전 선택","복원할 디자인 버전을 선택해 주세요.");return
        if not self.require_ops_login(self.site_design_status):return
        title=str((settings.get("hero") or {}).get("title") or "제목 없음")
        if QMessageBox.question(self,"디자인 버전 복원",
            f'"{title}" 디자인을 홈페이지에 다시 적용할까요?\n현재 홈페이지 설정이 선택한 버전으로 바뀝니다.')!=QMessageBox.Yes:return
        self.site_design_status.setText("선택한 디자인 버전을 홈페이지에 복원하는 중...")
        def done(result,error):
            if error:
                self.site_design_status.setText("디자인 복원 실패: "+str(error))
                QMessageBox.warning(self,"복원 실패",str(error));return
            self.store.save_site_design_revision(settings,"이력 복원")
            self.site_design_status.setText("디자인 버전을 홈페이지에 복원했습니다.")
            dialog.accept(); self.load_site_design()
        self.run_async(lambda:self.admin_users.save_site_design(settings),done)

    def save_site_design(self):
        if not self.require_ops_login(self.site_design_status):return
        try:payload=self.site_design_payload()
        except ValueError as exc:QMessageBox.warning(self,"입력 확인",str(exc));return
        self.site_design_status.setText("홈페이지 디자인을 저장하는 중...")
        def done(result,error):
            if error:self.site_design_status.setText("저장 실패: "+str(error));return
            self.store.save_site_design_revision(payload,"홈페이지 반영")
            self.site_design_status.setText("저장 완료! 홈페이지를 새로고침하면 변경된 디자인이 표시됩니다. 이 PC에도 변경 이력을 보관했습니다.")
        self.run_async(lambda:self.admin_users.save_site_design(payload),done)

    def marketing_page(self):
        w=QWidget(); root=QVBoxLayout(w)
        root.addWidget(self.title_block("마케팅·배너 관리","쿠폰과 홈페이지 배너/프로모션을 등록·수정합니다. 배너 이미지는 이 프로그램에서 직접 업로드할 수 있습니다."))
        self.marketing_status=QLabel("관리자 로그인 후 쿠폰과 프로모션을 관리할 수 있습니다.")
        self.marketing_status.setObjectName("muted"); self.marketing_status.setWordWrap(True); root.addWidget(self.marketing_status)
        self.marketing_tabs=QTabWidget(); root.addWidget(self.marketing_tabs,1)
        coupon=QWidget(); cv=QVBoxLayout(coupon); tools=QHBoxLayout()
        tools.addWidget(self.button("쿠폰 등록",self.create_coupon,True)); tools.addWidget(self.button("선택 쿠폰 수정",self.edit_coupon))
        tools.addWidget(self.button("선택 쿠폰 활성 / 중지",self.toggle_coupon)); tools.addWidget(self.button("선택 쿠폰 사용 내역",self.show_coupon_redemptions)); tools.addWidget(self.button("쿠폰 성과 분석",self.show_coupon_performance)); tools.addWidget(self.button("구매 구간별 고객 규모",self.show_purchase_segment_summary)); tools.addWidget(self.button("새로고침",self.load_coupons))
        cv.addLayout(tools); self.coupon_table=QTableWidget(0,9)
        self.coupon_table.setHorizontalHeaderLabels(["쿠폰 코드","할인","최소 주문","사용량","대상 등급","구매 구간","시작","종료","상태"])
        self.coupon_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.coupon_table.setSelectionBehavior(QTableWidget.SelectRows); self.coupon_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.coupon_table.setAlternatingRowColors(True); cv.addWidget(self.coupon_table,1); self.marketing_tabs.addTab(coupon,"쿠폰 관리")
        promo=QWidget(); pv=QVBoxLayout(promo); pt=QHBoxLayout()
        pt.addWidget(self.button("프로모션 등록",self.create_promotion,True)); pt.addWidget(self.button("선택 프로모션 수정",self.edit_promotion))
        pt.addWidget(self.button("선택 프로모션 활성 / 중지",self.toggle_promotion))
        pt.addWidget(self.button("선택 배너 위로",lambda:self.move_selected_promotion(-1)))
        pt.addWidget(self.button("선택 배너 아래로",lambda:self.move_selected_promotion(1)))
        pt.addWidget(self.button("새로고침",self.load_promotions))
        pv.addLayout(pt); self.promotion_table=QTableWidget(0,5)
        self.promotion_table.setHorizontalHeaderLabels(["배너 / 프로모션 제목","운영 시작","운영 종료","정렬 순서","상태"])
        self.promotion_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.promotion_table.setSelectionBehavior(QTableWidget.SelectRows); self.promotion_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.promotion_table.setAlternatingRowColors(True); pv.addWidget(self.promotion_table,1); self.marketing_tabs.addTab(promo,"홈페이지 배너 / 프로모션")
        return w

    def selected_marketing_row(self,table,rows):
        row=table.currentRow()
        if row<0:
            QMessageBox.information(self,"항목 선택","먼저 목록에서 항목을 선택해 주세요."); return None
        item=table.item(row,0); item_id=item.data(Qt.UserRole) if item else None
        return next((x for x in rows if x.get("id")==item_id),None)

    def show_purchase_segment_summary(self):
        if not self.require_ops_login(self.marketing_status): return
        if "coupons_manage" not in getattr(self,"admin_capabilities",set()):
            self.marketing_status.setText("구매 구간별 대상 규모 조회 권한이 없습니다."); return
        self.marketing_status.setText("누적 구매 횟수별 고객 규모를 집계하고 있습니다…")
        def done(result,error):
            if error:
                self.marketing_status.setText("고객 규모 조회 실패: "+str(error)); return
            labels=[("first_purchase","첫 구매 고객(1회)"),("repeat","재구매 고객(2~4회)"),
                ("loyal","충성 고객(5~9회)"),("vip","VIP 고객(10회 이상)")]
            lines=[]
            for key,label in labels:
                item=result.get(key) or {}
                lines.append(f'{label}: {int(item.get("customers",0)):,}명 · 누적 확정 매출 {int(item.get("sales_krw",0)):,}원')
            lines.append(f'구매 이력이 있는 회원: {int(result.get("unique_buyers",0)):,}명')
            lines.append(f'확정 구매 주문: {int(result.get("confirmed_orders",0)):,}건')
            lines.append("첫 구매 전 회원 수는 전체 인증 회원 집계 권한 범위 밖이라 별도 표시하지 않습니다.")
            if result.get("truncated"): lines.append("주의: 조회 상한 20,000건에 도달해 집계가 일부 제한됐습니다.")
            QMessageBox.information(self,"구매 구간별 쿠폰 대상 규모","\n".join(lines))
            self.marketing_status.setText("구매 구간별 대상 규모 조회 완료 · 개인정보 없이 집계")
        self.run_async(lambda:self.admin_users.request({"action":"purchase_segment_summary"}),done)

    def show_coupon_performance(self):
        if not self.require_ops_login(self.marketing_status): return
        from_date,ok=QInputDialog.getText(self,"쿠폰 성과 조회 기간","시작일 (YYYY-MM-DD) · 전체 기간은 비워두세요")
        if not ok:return
        to_date,ok=QInputDialog.getText(self,"쿠폰 성과 조회 기간","종료일 (YYYY-MM-DD) · 전체 기간은 비워두세요")
        if not ok:return
        from_date=from_date.strip(); to_date=to_date.strip()
        try:
            for value in (from_date,to_date):
                if value and (len(value)!=10 or datetime.strptime(value,"%Y-%m-%d").strftime("%Y-%m-%d")!=value):
                    raise ValueError
            if from_date and to_date and from_date>to_date: raise ValueError
        except ValueError:
            QMessageBox.warning(self,"조회 기간 확인","날짜는 YYYY-MM-DD 형식으로 입력하고 시작일이 종료일보다 늦지 않게 해 주세요."); return
        self.marketing_status.setText("선택한 기간의 쿠폰 성과를 집계하고 있습니다…")
        def done(result,error):
            if error:
                self.marketing_status.setText("쿠폰 성과 분석 실패: "+str(error)); return
            coupons=result.get("coupons") or []
            lines=[]
            for item in coupons[:15]:
                lines.append(f'{item.get("coupon_code","쿠폰")} · {int(item.get("redemptions",0)):,}회 · 할인 {int(item.get("discount_krw",0)):,}원')
            period=(from_date or "시작일 제한 없음")+" ~ "+(to_date or "종료일 제한 없음")
            summary=f'조회 기간: {period}\n결제 완료 사용 {int(result.get("redemptions",0)):,}회\n총 할인 금액 {int(result.get("total_discount_krw",0)):,}원'
            if result.get("truncated"): summary+="\n조회 상한 20,000건에 도달했습니다."
            QMessageBox.information(self,"쿠폰 성과 분석",summary+("\n\n"+ "\n".join(lines) if lines else "\n\n해당 기간에 결제 완료된 쿠폰 사용이 없습니다."))
            self.marketing_status.setText(f'쿠폰 사용 {int(result.get("redemptions",0)):,}회 · 총 할인 {int(result.get("total_discount_krw",0)):,}원 · {period}')
            if not result.get("redemptions"): return
            path,_=QFileDialog.getSaveFileName(self,"쿠폰 성과 CSV 저장","moamoa_coupon_performance.csv","CSV 파일 (*.csv)")
            if not path:return
            try:
                rows=[["MOAMOA 쿠폰 성과 보고서"],["조회 시작일",from_date or "전체"],["조회 종료일",to_date or "전체"],
                    ["결제 완료 쿠폰 사용 횟수",str(int(result.get("redemptions",0)))],
                    ["총 할인 금액(원)",str(int(result.get("total_discount_krw",0)))],[],
                    ["쿠폰 코드","사용 횟수","할인 금액(원)"]]
                for item in coupons:
                    code=str(item.get("coupon_code") or "쿠폰")
                    if code.startswith(("=","+","-","@","\t","\r")): code="'"+code
                    rows.append([code,str(int(item.get("redemptions",0))),str(int(item.get("discount_krw",0)))])
                if result.get("truncated"): rows.append(["안내","최대 20,000건까지만 집계됨",""])
                with open(path,"w",encoding="utf-8-sig",newline="") as handle: csv.writer(handle).writerows(rows)
                QMessageBox.information(self,"내보내기 완료","쿠폰 성과 CSV를 저장했습니다.\n"+path)
            except Exception as exc:
                QMessageBox.warning(self,"내보내기 실패",str(exc))
        self.run_async(lambda:self.admin_users.get_coupon_performance(from_date,to_date),done)

    def show_repeat_purchase_summary(self):
        if not self.require_ops_login(self.sales_summary_status): return
        from_date=self.sales_from_date.text().strip(); to_date=self.sales_to_date.text().strip()
        self.sales_summary_status.setText("재구매 데이터를 분석하는 중...")
        def done(result,error):
            if error:
                self.sales_summary_status.setText("재구매 분석 실패: "+str(error)); return
            self._last_repeat_purchase_summary=dict(result)
            message=(f'구매 회원 {int(result.get("unique_customers",0)):,}명 · 1회 구매 {int(result.get("one_time_customers",0)):,}명\n'
                f'재구매 회원 {int(result.get("repeat_customers",0)):,}명 · 재구매율 {float(result.get("repeat_rate",0)):.1f}%\n'
                f'회원 구매 주문 {int(result.get("member_order_count",0)):,}건 · 회원당 평균 주문 {float(result.get("average_orders_per_customer",0)):.2f}회\n'
                f'재구매 주문 {int(result.get("repeat_order_count",0)):,}건 · 회원 주문 중 {float(result.get("repeat_order_share",0)):.1f}%\n'
                f'재구매 매출 {int(result.get("repeat_sales_krw",0)):,}원 · 전체 매출 중 {float(result.get("repeat_sales_share",0)):.1f}%\n'
                f'1회 구매 회원 매출 {int(result.get("one_time_sales_krw",0)):,}원\n'
                f'2회 구매 회원 {int(result.get("two_order_customers",0)):,}명 · 매출 {int(result.get("two_order_sales_krw",0)):,}원\n'
                f'3~4회 구매 회원 {int(result.get("three_to_four_order_customers",0)):,}명 · 매출 {int(result.get("three_to_four_order_sales_krw",0)):,}원\n'
                f'5회 이상 단골 회원 {int(result.get("five_plus_order_customers",0)):,}명 · 매출 {int(result.get("five_plus_order_sales_krw",0)):,}원\n'
                f'5~9회 구매 단골 {int(result.get("five_to_nine_order_customers",0)):,}명 · 매출 {int(result.get("five_to_nine_order_sales_krw",0)):,}원\n'
                f'10회 이상 VIP {int(result.get("ten_plus_order_customers",0)):,}명 · 매출 {int(result.get("ten_plus_order_sales_krw",0)):,}원\n'
                f'전체 확정 매출 {int(result.get("total_sales_krw",0)):,}원')
            if result.get("truncated"): message+="\n조회 상한 20,000건에 도달했습니다."
            QMessageBox.information(self,"재구매 분석",message)
            self.sales_summary_status.setText(f'재구매율 {float(result.get("repeat_rate",0)):.1f}% · 재구매 매출 비중 {float(result.get("repeat_sales_share",0)):.1f}%')
        self.run_async(lambda:self.admin_users.get_repeat_purchase_summary(from_date,to_date),done)

    def export_repeat_purchase_summary(self):
        result=getattr(self,"_last_repeat_purchase_summary",None)
        if not isinstance(result,dict):
            QMessageBox.information(self,"재구매 분석 CSV","먼저 재구매 분석을 실행해 주세요."); return
        rows=[
            ["항목","값"],
            ["조회 기간 시작",result.get("from_date") or "전체 기간"],
            ["조회 기간 종료",result.get("to_date") or "현재"],
            ["구매 회원 수",str(int(result.get("unique_customers",0)))],
            ["1회 구매 회원 수",str(int(result.get("one_time_customers",0)))],
            ["재구매 회원 수",str(int(result.get("repeat_customers",0)))],
            ["재구매율(%)",str(result.get("repeat_rate",0))],
            ["회원 구매 주문 수",str(int(result.get("member_order_count",0)))],
            ["회원당 평균 주문 수",str(result.get("average_orders_per_customer",0))],
            ["재구매 주문 수",str(int(result.get("repeat_order_count",0)))],
            ["회원 주문 중 재구매 주문 비중(%)",str(result.get("repeat_order_share",0))],
            ["재구매 매출(원)",str(int(result.get("repeat_sales_krw",0)))],
            ["전체 매출 중 재구매 매출 비중(%)",str(result.get("repeat_sales_share",0))],
            ["1회 구매 회원 매출(원)",str(int(result.get("one_time_sales_krw",0)))],
            ["2회 구매 회원 수",str(int(result.get("two_order_customers",0)))],
            ["2회 구매 회원 매출(원)",str(int(result.get("two_order_sales_krw",0)))],
            ["3~4회 구매 회원 수",str(int(result.get("three_to_four_order_customers",0)))],
            ["3~4회 구매 회원 매출(원)",str(int(result.get("three_to_four_order_sales_krw",0)))],
            ["5회 이상 단골 회원 수",str(int(result.get("five_plus_order_customers",0)))],
            ["5회 이상 단골 회원 매출(원)",str(int(result.get("five_plus_order_sales_krw",0)))],
            ["5~9회 구매 단골 회원 수",str(int(result.get("five_to_nine_order_customers",0)))],
            ["5~9회 구매 단골 회원 매출(원)",str(int(result.get("five_to_nine_order_sales_krw",0)))],
            ["10회 이상 VIP 회원 수",str(int(result.get("ten_plus_order_customers",0)))],
            ["10회 이상 VIP 회원 매출(원)",str(int(result.get("ten_plus_order_sales_krw",0)))],
            ["전체 확정 매출(원)",str(int(result.get("total_sales_krw",0)))],
            ["조회 상한 도달", "예" if result.get("truncated") else "아니오"],
            ["집계 기준","결제 완료·상품 준비·배송 중·배송 완료 주문 중 회원 ID가 연결된 구매 기준; 개인 식별 정보 미포함"],
        ]
        path,_=QFileDialog.getSaveFileName(self,"재구매 분석 CSV 저장","moamoa_repeat_purchase_analysis.csv","CSV 파일 (*.csv)")
        if not path:return
        if not path.lower().endswith(".csv"):path+=".csv"
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as handle: csv.writer(handle).writerows(rows)
            self.sales_summary_status.setText("재구매 분석 CSV 저장 완료 · "+path)
            QMessageBox.information(self,"내보내기 완료","재구매 분석 요약 CSV를 저장했습니다.")
        except Exception as exc: QMessageBox.warning(self,"내보내기 실패",str(exc))

    def show_coupon_redemptions(self):
        coupon=self.selected_marketing_row(self.coupon_table,getattr(self,"_coupons",[]))
        if not coupon: return
        if "coupons_manage" not in getattr(self,"admin_capabilities",set()):
            self.marketing_status.setText("쿠폰 사용 내역 조회 권한이 없습니다."); return
        def done(rows,error):
            if error:
                self.marketing_status.setText("쿠폰 사용 내역 조회 실패: "+str(error)); return
            rows=rows or []
            if not rows:
                QMessageBox.information(self,"쿠폰 사용 내역","아직 이 쿠폰의 주문 예약 또는 사용 기록이 없습니다."); return
            labels={"reserved":"결제 대기(예약)","redeemed":"사용 완료","released":"예약 해제"}
            lines=[]
            for item in rows[:100]:
                order=item.get("moamoa_orders") or {}
                lines.append(f'{labels.get(item.get("status"),item.get("status",""))} · {order.get("order_number","주문")} · {order.get("customer_name","회원")} · 할인 {int(item.get("discount_amount_krw",0) or 0):,}원 · {str(item.get("created_at",""))[:16]}')
            QMessageBox.information(self,"쿠폰 사용 내역",f'{coupon.get("code","")} · 총 {len(rows)}건\n\n'+"\n".join(lines))
            self.marketing_status.setText(f'{coupon.get("code","")} 사용 기록 {len(rows)}건 조회 완료')
        self.run_async(lambda:self.admin_users.list_coupon_redemptions(coupon.get("id")),done)

    def load_coupons(self):
        if not self.require_ops_login(self.marketing_status): return
        if "coupons_manage" not in getattr(self,"admin_capabilities",set()):
            self.marketing_status.setText("쿠폰 관리 권한이 없습니다."); return
        def done(rows,error):
            if error: self.marketing_status.setText("쿠폰 조회 실패: "+error); return
            self._coupons=rows or []; self.coupon_table.setRowCount(len(self._coupons))
            for i,row in enumerate(self._coupons):
                discount=str(row.get("discount_value",0))+("%" if row.get("discount_type")=="percent" else "원")
                usage=f'{row.get("usage_count",0)} 완료 + {row.get("reserved_count",0)} 예약 / {row.get("usage_limit") if row.get("usage_limit") is not None else "무제한"}'
                values=[row.get("code",""),discount,f'{int(row.get("min_order_amount",0) or 0):,}원',usage,{"all":"전체 회원"}.get(row.get("target_tier","all"),row.get("target_tier","all")),
                    {"all":"전체 구매 구간","new_customer":"구매 0회(첫 구매 전)","first_purchase":"구매 1회","repeat":"구매 2~4회","loyal":"구매 5~9회","vip":"구매 10회 이상"}.get(row.get("target_purchase_segment","all"),"전체 구매 구간"),
                    str(row.get("starts_at",""))[:16],str(row.get("ends_at") or "제한 없음")[:16],"활성" if row.get("is_active") else "중지"]
                for j,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    if j==0: cell.setData(Qt.UserRole,row.get("id"))
                    self.coupon_table.setItem(i,j,cell)
            self.marketing_status.setText(f"쿠폰 {len(self._coupons)}개 조회 완료 · 사용량은 결제 완료 기준으로 집계됩니다.")
        self.run_async(self.admin_users.list_coupons,done)

    def validate_campaign_schedule(self, starts, ends, label="운영"):
        """Reject malformed campaign timestamps and end times before start times."""
        parsed=[]
        for field,value in (("시작",str(starts or "").strip()),("종료",str(ends or "").strip())):
            if not value:
                parsed.append(None)
                continue
            try:
                moment=datetime.fromisoformat(value.replace("Z","+00:00"))
                parsed.append(moment.timestamp())
            except (TypeError,ValueError,OverflowError):
                QMessageBox.warning(self,f"{label} 일정 확인",f"{field} 일시 형식이 올바르지 않습니다. ISO 8601 형식으로 입력해 주세요.\\n예: 2026-12-20T09:00:00+09:00")
                return False
        if parsed[0] is not None and parsed[1] is not None and parsed[1]<=parsed[0]:
            QMessageBox.warning(self,f"{label} 일정 확인","종료 일시는 시작 일시보다 뒤여야 합니다.")
            return False
        return True

    def coupon_form(self,coupon=None):
        coupon=coupon or {}
        code,ok=QInputDialog.getText(self,"쿠폰 코드","영문 대문자·숫자·하이픈·밑줄",text=str(coupon.get("code","")))
        if not ok:return
        description,ok=QInputDialog.getText(self,"쿠폰 설명","설명",text=str(coupon.get("description","")))
        if not ok:return
        types=["정률 할인 (%)","정액 할인 (원)"]
        default=0 if coupon.get("discount_type","percent")=="percent" else 1
        kind,ok=QInputDialog.getItem(self,"할인 방식","할인 유형",types,default,False)
        if not ok:return
        value,ok=QInputDialog.getInt(self,"할인 값","할인율 또는 할인 금액",int(coupon.get("discount_value",10)),1,100000000)
        if not ok:return
        minimum,ok=QInputDialog.getInt(self,"최소 주문 금액","최소 주문 금액 (원)",int(coupon.get("min_order_amount",0)),0,1000000000)
        if not ok:return
        tiers=["전체 회원","일반","실버","골드","VIP"]
        current_tier=str(coupon.get("target_tier","all"))
        tier_index={"all":0,"일반":1,"실버":2,"골드":3,"VIP":4}.get(current_tier,0)
        tier,ok=QInputDialog.getItem(self,"대상 회원 등급","쿠폰을 사용할 수 있는 회원 등급",tiers,tier_index,False)
        if not ok:return
        purchase_segments=["전체 구매 구간","첫 구매 전(구매 0회)","첫 구매 고객(구매 1회)","재구매 고객(2~4회)","충성 고객(5~9회)","VIP 고객(10회 이상)"]
        segment_values=["all","new_customer","first_purchase","repeat","loyal","vip"]
        current_segment=str(coupon.get("target_purchase_segment","all"))
        segment_index=segment_values.index(current_segment) if current_segment in segment_values else 0
        purchase_segment,ok=QInputDialog.getItem(self,"대상 구매 구간","쿠폰을 사용할 수 있는 누적 구매 횟수 구간",purchase_segments,segment_index,False)
        if not ok:return
        max_default="" if coupon.get("max_discount_amount") is None else str(coupon.get("max_discount_amount"))
        maximum,ok=QInputDialog.getText(self,"최대 할인 금액","비워두면 제한 없음 (원)",text=max_default)
        if not ok:return
        limit_default="" if coupon.get("usage_limit") is None else str(coupon.get("usage_limit"))
        limit,ok=QInputDialog.getText(self,"사용 한도","비워두면 무제한",text=limit_default)
        if not ok:return
        starts,ok=QInputDialog.getText(self,"시작 일시","ISO 8601 · 비우면 지금",text=str(coupon.get("starts_at","")))
        if not ok:return
        ends,ok=QInputDialog.getText(self,"종료 일시","ISO 8601 · 비우면 기간 제한 없음",text=str(coupon.get("ends_at") or ""))
        if not ok:return
        if not self.validate_campaign_schedule(starts,ends,"쿠폰"): return
        active=QMessageBox.question(self,"쿠폰 상태","쿠폰을 활성 상태로 저장할까요?",QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)==QMessageBox.Yes
        try:
            payload={"id":coupon.get("id",""),"code":code.strip().upper(),"description":description.strip(),
                "discount_type":"percent" if kind==types[0] else "fixed","discount_value":value,
                "min_order_amount":minimum,"target_tier":"all" if tier==tiers[0] else tier,"target_purchase_segment":segment_values[purchase_segments.index(purchase_segment)],"max_discount_amount":int(maximum) if maximum.strip() else None,
                "usage_limit":int(limit) if limit.strip() else None,"starts_at":starts.strip(),"ends_at":ends.strip(),"is_active":active}
            if not payload["code"]: raise ValueError("쿠폰 코드를 입력해 주세요.")
            if payload["discount_type"]=="percent" and value>100: raise ValueError("정률 할인은 100% 이하여야 합니다.")
            if payload["max_discount_amount"] is not None and payload["max_discount_amount"]<0: raise ValueError("최대 할인 금액을 확인해 주세요.")
            if payload["usage_limit"] is not None and payload["usage_limit"]<1: raise ValueError("사용 한도는 1 이상이어야 합니다.")
        except ValueError as exc:
            QMessageBox.warning(self,"쿠폰 입력 확인",str(exc)); return
        def done(result,error):
            if error: QMessageBox.warning(self,"쿠폰 저장 실패",error); self.marketing_status.setText(error); return
            self.load_coupons()
        self.run_async(lambda:self.admin_users.save_coupon(payload),done)

    def create_coupon(self): self.coupon_form()
    def edit_coupon(self):
        coupon=self.selected_marketing_row(self.coupon_table,getattr(self,"_coupons",[]))
        if coupon:self.coupon_form(coupon)
    def toggle_coupon(self):
        coupon=self.selected_marketing_row(self.coupon_table,getattr(self,"_coupons",[]))
        if not coupon:return
        active=not bool(coupon.get("is_active"))
        if QMessageBox.question(self,"쿠폰 상태 변경",f'{coupon.get("code")} 쿠폰을 {"활성화" if active else "중지"}할까요?')!=QMessageBox.Yes:return
        def done(result,error):
            if error:QMessageBox.warning(self,"쿠폰 상태 변경 실패",error)
            else:self.load_coupons()
        self.run_async(lambda:self.admin_users.set_coupon_active(coupon["id"],active),done)

    def load_promotions(self):
        if not self.require_ops_login(self.marketing_status): return
        if "promotions_manage" not in getattr(self,"admin_capabilities",set()):
            self.marketing_status.setText("프로모션 관리 권한이 없습니다."); return
        def done(rows,error):
            if error:self.marketing_status.setText("프로모션 조회 실패: "+error);return
            self._promotions=rows or []; self.promotion_table.setRowCount(len(self._promotions))
            for i,row in enumerate(self._promotions):
                values=[row.get("title",""),str(row.get("starts_at",""))[:16],str(row.get("ends_at") or "제한 없음")[:16],
                    str(row.get("sort_order",0)),"활성" if row.get("is_active") else "중지"]
                for j,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    if j==0:cell.setData(Qt.UserRole,row.get("id"))
                    self.promotion_table.setItem(i,j,cell)
            self.marketing_status.setText(f"홈페이지 배너/프로모션 {len(self._promotions)}개 조회 완료 · 활성 상태와 운영 기간에 따라 홈페이지에 노출됩니다.")
        self.run_async(self.admin_users.list_promotions,done)

    def promotion_form(self,promo=None):
        promo=promo or {}
        title,ok=QInputDialog.getText(self,"배너 제목","홈페이지에 표시할 제목",text=str(promo.get("title","")))
        if not ok:return
        subtitle,ok=QInputDialog.getText(self,"배너 부제목","짧은 보조 문구",text=str(promo.get("subtitle","")))
        if not ok:return
        description,ok=QInputDialog.getMultiLineText(self,"배너 설명","설명",text=str(promo.get("description","")))
        if not ok:return
        image=str(promo.get("image_url","") or "")
        choice=QMessageBox.question(self,"배너 이미지","이미지 파일을 새로 업로드할까요?\n예: PC에서 이미지 선택 · 아니요: 기존 이미지 URL 직접 입력",QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.Yes)
        if choice==QMessageBox.Cancel:return
        image_file=""
        if choice==QMessageBox.Yes:
            image_file,_=QFileDialog.getOpenFileName(self,"배너 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
            if not image_file:return
        else:
            image,ok=QInputDialog.getText(self,"배너 이미지 URL","HTTPS 이미지 URL (비우면 이미지 없음)",text=image)
            if not ok:return
        label,ok=QInputDialog.getText(self,"버튼 문구","CTA 문구",text=str(promo.get("cta_label","")))
        if not ok:return
        url,ok=QInputDialog.getText(self,"버튼 링크","HTTPS URL (선택)",text=str(promo.get("cta_url","")))
        if not ok:return
        starts,ok=QInputDialog.getText(self,"시작 일시","ISO 8601 · 비우면 지금",text=str(promo.get("starts_at","")))
        if not ok:return
        ends,ok=QInputDialog.getText(self,"종료 일시","ISO 8601 · 비우면 기간 제한 없음",text=str(promo.get("ends_at") or ""))
        if not ok:return
        if not self.validate_campaign_schedule(starts,ends,"프로모션"): return
        sort,ok=QInputDialog.getInt(self,"정렬 순서","숫자가 작을수록 먼저 노출",int(promo.get("sort_order",0)),0,100000)
        if not ok:return
        active=QMessageBox.question(self,"배너 상태","홈페이지에 노출하도록 활성 상태로 저장할까요?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
        payload={"id":promo.get("id",""),"title":title.strip(),"subtitle":subtitle.strip(),"description":description.strip(),
            "image_url":image.strip(),"cta_label":label.strip(),"cta_url":url.strip(),"starts_at":starts.strip(),
            "ends_at":ends.strip(),"sort_order":sort,"is_active":active}
        if not payload["title"]:QMessageBox.warning(self,"입력 확인","제목을 입력해 주세요.");return
        if payload["image_url"] and not payload["image_url"].startswith("https://"):QMessageBox.warning(self,"입력 확인","이미지 URL은 HTTPS여야 합니다.");return
        if payload["cta_url"] and not payload["cta_url"].startswith("https://"):QMessageBox.warning(self,"입력 확인","버튼 URL은 HTTPS여야 합니다.");return
        def save_payload():
            def done(result,error):
                if error:QMessageBox.warning(self,"배너 저장 실패",error);self.marketing_status.setText(error);return
                self.marketing_status.setText("배너/프로모션이 저장되었습니다. 홈페이지 노출 상태를 확인해 주세요.")
                self.load_promotions()
            self.run_async(lambda:self.admin_users.save_promotion(payload),done)
        if image_file:
            self.marketing_status.setText("배너 이미지를 안전하게 업로드하고 있습니다…")
            def uploaded(result,error):
                if error:QMessageBox.warning(self,"배너 이미지 업로드 실패",str(error));self.marketing_status.setText(str(error));return
                payload["image_url"]=result
                save_payload()
            self.run_async(lambda:self.admin_users.upload_promotion_image(image_file),uploaded)
        else:
            save_payload()

    def create_promotion(self):self.promotion_form()
    def edit_promotion(self):
        promo=self.selected_marketing_row(self.promotion_table,getattr(self,"_promotions",[]))
        if promo:self.promotion_form(promo)
    def toggle_promotion(self):
        promo=self.selected_marketing_row(self.promotion_table,getattr(self,"_promotions",[]))
        if not promo:return
        active=not bool(promo.get("is_active"))
        if QMessageBox.question(self,"프로모션 상태 변경",f'{promo.get("title")} 프로모션을 {"활성화" if active else "중지"}할까요?')!=QMessageBox.Yes:return
        def done(result,error):
            if error:QMessageBox.warning(self,"프로모션 상태 변경 실패",error)
            else:self.load_promotions()
        self.run_async(lambda:self.admin_users.set_promotion_active(promo["id"],active),done)

    def move_selected_promotion(self,direction):
        promo=self.selected_marketing_row(self.promotion_table,getattr(self,"_promotions",[]))
        if not promo:return
        ordered=sorted(getattr(self,"_promotions",[]),key=lambda item:(int(item.get("sort_order",0) or 0),str(item.get("created_at",""))))
        try:index=next(i for i,item in enumerate(ordered) if item.get("id")==promo.get("id"))
        except StopIteration:return
        target_index=index+(-1 if direction<0 else 1)
        if target_index<0 or target_index>=len(ordered):
            self.marketing_status.setText("이미 해당 방향의 첫 번째 또는 마지막 배너입니다."); return
        neighbor=ordered[target_index]
        current_order=int(promo.get("sort_order",0) or 0)
        neighbor_order=int(neighbor.get("sort_order",0) or 0)
        new_order=max(0,neighbor_order-1) if direction<0 else min(100000,neighbor_order+1)
        payload={"id":promo.get("id"),"title":promo.get("title",""),"subtitle":promo.get("subtitle",""),
            "description":promo.get("description",""),"image_url":promo.get("image_url",""),
            "cta_label":promo.get("cta_label",""),"cta_url":promo.get("cta_url",""),
            "starts_at":promo.get("starts_at",""),"ends_at":promo.get("ends_at") or "",
            "sort_order":new_order,"is_active":bool(promo.get("is_active"))}
        self.marketing_status.setText(f'배너 "{promo.get("title","")}"의 노출 순서를 변경하고 있습니다...')
        def done(result,error):
            if error:
                self.marketing_status.setText("배너 순서 변경 실패: "+str(error))
                QMessageBox.warning(self,"배너 순서 변경 실패",str(error)); return
            self.load_promotions()
            self.marketing_status.setText(f'배너 노출 순서를 변경했습니다. (이전 순서 {current_order} → {new_order})')
        self.run_async(lambda:self.admin_users.save_promotion(payload),done)

    def require_ops_login(self,label):
        if not self.store.admin_session().get("access_token"):
            label.setText("먼저 회원 관리 페이지에서 관리자 로그인을 해주세요.")
            return False
        return True
    def load_security_events(self):
        if not hasattr(self,"security_table"): return
        rows=self.store.load_security_events()
        self.security_table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                  row.get("email") or "-",row.get("result") or "-",row.get("reason") or "-"]
            for j,value in enumerate(vals): self.security_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.security_status.setText(f"이 PC의 관리자 로그인 시도 {len(rows)}건 · 비밀번호 및 토큰은 기록하지 않습니다.")

    def load_central_security_events(self):
        if not self.require_ops_login(self.security_status): return
        if "security_logs_read" not in getattr(self,"admin_capabilities",set()):
            self.security_status.setText("서버 중앙 보안 기록 조회 권한이 없습니다.")
            return
        self.security_status.setText("서버 중앙 보안 기록을 불러오는 중...")
        def done(rows,error):
            if error:
                self.security_status.setText("중앙 보안 기록 조회 실패: "+error); return
            self.central_security_table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                details=row.get("details") or {}
                vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                      row.get("email") or "-",row.get("event_type") or "-",
                      row.get("result") or "-",json.dumps(details,ensure_ascii=False)[:500]]
                for j,value in enumerate(vals):
                    self.central_security_table.setItem(i,j,QTableWidgetItem(str(value)))
            self.security_status.setText(f"서버 중앙 보안 기록 {len(rows)}건 · 현재는 관리자 인증 성공 이벤트를 기록합니다.")
        self.run_async(self.admin_users.list_security_events,done)

    def upload_announcement_art(self):
        path,_=QFileDialog.getOpenFileName(self,"캐릭터 출시 소식 이미지 선택","","이미지 파일 (*.jpg *.jpeg *.png *.webp)")
        if not path:return
        self.announcement_status.setText("캐릭터 소식 이미지를 업로드하는 중...")
        def done(url,error):
            if error:self.announcement_status.setText("이미지 업로드 실패: "+str(error));QMessageBox.warning(self,"업로드 실패",str(error));return
            self.announcement_image.setText(url)
            self.announcement_status.setText("캐릭터 소식 이미지 업로드 완료")
        self.run_async(lambda:self.admin_users.upload_announcement_image(path),done)

    def load_announcements(self):
        if not self.require_ops_login(self.announcement_status): return
        self.announcement_status.setText("공지사항을 불러오는 중...")
        def done(rows,error):
            if error:
                self.announcement_status.setText("조회 실패: "+error); return
            self._announcements=rows; self.announcement_table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                scheduled=row.get("publish_at")
                teaser=bool(row.get("show_teaser")) and bool(scheduled)
                is_future=False
                if scheduled:
                    try:
                        scheduled_dt=datetime.fromisoformat(str(scheduled).replace("Z","+00:00"))
                        if scheduled_dt.tzinfo is None: scheduled_dt=scheduled_dt.replace(tzinfo=timezone.utc)
                        is_future=scheduled_dt>datetime.now(timezone.utc)
                    except ValueError: is_future=False
                state="비공개"
                if row.get("is_published"):
                    if is_future: state="출시 예정 미리보기" if teaser else "예약 공개"
                    else: state="게시 중"
                vals=[row.get("title",""),state,str(scheduled or row.get("created_at") or "-")[:19].replace("T"," ")]
                for j,value in enumerate(vals):
                    item=QTableWidgetItem(str(value))
                    if j==0: item.setData(Qt.UserRole,row.get("id"))
                    self.announcement_table.setItem(i,j,item)
            self.announcement_status.setText(f"공지사항 {len(rows)}건 조회 완료")
        self.run_async(self.admin_users.list_announcements,done)
    def select_announcement(self):
        row=self.announcement_table.currentRow()
        if row<0: return
        item=self.announcement_table.item(row,0)
        if not item: return
        announcement=next((x for x in self._announcements if x.get("id")==item.data(Qt.UserRole)),None)
        if not announcement: return
        self.announcement_title.setText(announcement.get("title",""))
        self.announcement_body.setPlainText(announcement.get("body",""))
        self.announcement_published.setChecked(bool(announcement.get("is_published")))
        self.announcement_type.setCurrentIndex(max(0,self.announcement_type.findData(announcement.get("announcement_type") or "notice")))
        self.announcement_character.setCurrentIndex(max(0,self.announcement_character.findData(announcement.get("character_id") or "")))
        self.announcement_image.setText(announcement.get("image_url") or "")
        publish_at=announcement.get("publish_at")
        self.announcement_schedule_enabled.setChecked(bool(publish_at))
        if publish_at:
            parsed=QDateTime.fromString(str(publish_at),Qt.ISODate)
            if parsed.isValid(): self.announcement_publish_at.setDateTime(parsed.toLocalTime())
        self.announcement_teaser.setChecked(bool(announcement.get("show_teaser")))
        new_until=announcement.get("new_until")
        self.announcement_new_until_enabled.setChecked(bool(new_until))
        if new_until:
            parsed=QDateTime.fromString(str(new_until),Qt.ISODate)
            if parsed.isValid(): self.announcement_new_until.setDateTime(parsed.toLocalTime())
    def new_announcement(self):
        self.announcement_table.clearSelection()
        self.announcement_title.clear(); self.announcement_body.clear(); self.announcement_published.setChecked(False)
        self.announcement_type.setCurrentIndex(0); self.announcement_character.setCurrentIndex(0); self.announcement_image.clear()
        self.announcement_schedule_enabled.setChecked(False); self.announcement_publish_at.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.announcement_teaser.setChecked(False); self.announcement_new_until_enabled.setChecked(True)
        self.announcement_new_until.setDateTime(QDateTime.currentDateTime().addDays(7))
        self.announcement_title.setFocus()
    def save_announcement(self):
        if not self.require_ops_login(self.announcement_status): return
        title=self.announcement_title.text().strip(); body=self.announcement_body.toPlainText().strip()
        if not title or not body:
            QMessageBox.warning(self,"입력 확인","공지사항 제목과 내용을 입력해 주세요."); return
        if self.announcement_teaser.isChecked() and (
            not self.announcement_published.isChecked()
            or self.announcement_type.currentData()!="character_news"
            or not self.announcement_schedule_enabled.isChecked()
        ):
            QMessageBox.warning(self,"출시 예정 미리보기","미리보기는 게시 상태인 신규 캐릭터 소식에 예약 공개 시간을 지정했을 때 사용할 수 있습니다."); return
        row=self.announcement_table.currentRow()
        announcement_id=self.announcement_table.item(row,0).data(Qt.UserRole) if row>=0 and self.announcement_table.item(row,0) else None
        publish_at_value=self.announcement_publish_at.dateTime().toString(Qt.ISODate) if self.announcement_schedule_enabled.isChecked() else ""
        new_until_value=self.announcement_new_until.dateTime().toString(Qt.ISODate) if self.announcement_new_until_enabled.isChecked() else ""
        if publish_at_value and new_until_value and self.announcement_new_until.dateTime()<=self.announcement_publish_at.dateTime():
            self.announcement_new_until.setDateTime(self.announcement_publish_at.dateTime().addDays(7))
            new_until_value=self.announcement_new_until.dateTime().toString(Qt.ISODate)
        self.announcement_status.setText("공지사항을 저장하는 중...")
        def done(result,error):
            if error:
                self.announcement_status.setText("저장 실패: "+error); QMessageBox.warning(self,"저장 실패",error); return
            self.announcement_status.setText("공지사항 저장 완료")
            self.load_announcements()
        self.run_async(lambda:self.admin_users.save_announcement(announcement_id,title,body,self.announcement_published.isChecked(),
                self.announcement_type.currentData(),self.announcement_character.currentData(),self.announcement_image.text().strip(),
                publish_at_value,self.announcement_teaser.isChecked(),new_until_value),done)
    def delete_announcement(self):
        row=self.announcement_table.currentRow()
        if row<0:
            QMessageBox.information(self,"공지 선택","삭제할 공지사항을 먼저 선택해 주세요."); return
        item=self.announcement_table.item(row,0); announcement_id=item.data(Qt.UserRole)
        if QMessageBox.question(self,"공지사항 삭제","선택한 공지사항을 삭제할까요?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        def done(result,error):
            if error:
                self.announcement_status.setText("삭제 실패: "+error); QMessageBox.warning(self,"삭제 실패",error); return
            self.new_announcement(); self.load_announcements()
        self.run_async(lambda:self.admin_users.delete_announcement(announcement_id),done)
    def set_unified_log_period(self, days):
        try:
            days=max(1,min(365,int(days)))
        except (TypeError,ValueError):
            days=90
        self.unified_log_days=days
        self.refresh_unified_logs()

    def refresh_unified_logs(self):
        if not self.require_ops_login(self.unified_log_status): return
        self.unified_log_status.setText("통합 로그를 조회하는 중...")
        def fetch_sources():
            sources={}
            errors=[]
            days=int(getattr(self,"unified_log_days",90))
            tasks=[
                ("member",lambda:self.admin_users.list_activity_logs(days=days,extended=True)),
                ("error",self.admin_users.list_error_logs),
                ("security",self.admin_users.list_security_events),
                ("admin",lambda:self.admin_users.list_admin_activity_logs(days=days)),
            ]
            for key,fn in tasks:
                try:
                    sources[key]=fn() or []
                except Exception as exc:
                    sources[key]=[]
                    errors.append(f"{key}: {exc}")
            try:
                sources["local_security"]=self.store.load_security_events()
            except Exception as exc:
                sources["local_security"]=[]
                errors.append(f"local_security: {exc}")
            try:
                sources["backup"]=[dict(row,created_at=row.get("created_at") or row.get("timestamp")) for row in self.store.load_backup_events()]
            except Exception as exc:
                sources["backup"]=[]
                errors.append(f"backup: {exc}")
            return {"sources":sources,"errors":errors}
        def done(result,error):
            if error:
                self.unified_log_status.setText("통합 로그 조회 실패: "+str(error)); return
            self._unified_log_rows=merge_operational_logs(result.get("sources") or {})
            self._unified_log_errors=result.get("errors") or []
            self.filter_unified_logs()
            suffix=(" · 일부 자료 조회 제한: "+"; ".join(self._unified_log_errors)) if self._unified_log_errors else ""
            self.unified_log_status.setText(f"통합 기록 {len(self._unified_log_rows):,}건 · 최신순 정렬 · 서버/로컬 기록 혼합"+suffix)
        self.run_async(fetch_sources,done)

    def filter_unified_logs(self):
        rows=getattr(self,"_unified_log_rows",[])
        query=self.unified_log_search.text().strip().lower() if hasattr(self,"unified_log_search") else ""
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("created_at") or ""),str(row.get("category") or ""),
                str(row.get("actor") or ""),str(row.get("action") or ""),
                json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        table=getattr(self,"unified_log_table",None)
        if table is None: return
        table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            details=json.dumps(row.get("details") or {},ensure_ascii=False)
            values=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                    row.get("category") or "-",row.get("actor") or "-",
                    row.get("action") or "-",details[:700],
                    "로컬" if row.get("category") in ("로컬 보안","백업·복구") else "서버"]
            for j,value in enumerate(values):
                table.setItem(i,j,QTableWidgetItem(str(value)))
        if hasattr(self,"unified_log_status"):
            self.unified_log_status.setText(f"검색 결과 {len(rows):,}건 / 통합 기록 {len(getattr(self,'_unified_log_rows',[])):,}건 · 최신순")

    def export_unified_logs(self):
        rows=getattr(self,"_unified_log_rows",[])
        query=self.unified_log_search.text().strip().lower() if hasattr(self,"unified_log_search") else ""
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("created_at") or ""),str(row.get("category") or ""),
                str(row.get("actor") or ""),str(row.get("action") or ""),
                json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        self.export_log_csv(rows,"moamoa-unified-operations.csv","통합 운영 로그",
            ["발생 시각","유형","사용자/관리자","활동","상세 정보"],
            lambda row:[row.get("created_at") or "",row.get("category") or "",row.get("actor") or "",
                        row.get("action") or "",json.dumps(row.get("details") or {},ensure_ascii=False)])

    def load_activity_logs(self):
        if not self.require_ops_login(self.activity_status): return
        self.activity_status.setText("회원 활동 이력을 불러오는 중...")
        def done(rows,error):
            if error:
                self.activity_status.setText("조회 실패: "+error); return
            self._activity_rows=rows or []
            self.filter_activity_logs()
        self.run_async(self.admin_users.list_activity_logs,done)

    def filter_activity_logs(self):
        source_rows=getattr(self,"_activity_rows",[])
        if hasattr(self,"activity_anomaly_table"):
            alerts=analyze_activity_anomalies(source_rows)
            self.activity_anomaly_table.setRowCount(len(alerts))
            for i,alert in enumerate(alerts):
                vals=[alert["kind"],alert["email"],f'{alert["count"]}건',str(alert["latest_at"])[:19].replace("T"," ")]
                for j,value in enumerate(vals):
                    self.activity_anomaly_table.setItem(i,j,QTableWidgetItem(str(value)))
            if alerts:
                self.activity_anomaly_status.setText(f"주의 신호 {len(alerts)}건 감지 · 최근 조회된 최대 200건 기준 · 실제 부정행위 확정이 아니며 관리자 확인이 필요합니다.")
            else:
                self.activity_anomaly_status.setText("현재 조회된 활동 로그에서 설정된 반복 패턴은 발견되지 않았습니다. 최근 최대 200건 기준이며 이상 활동이 없음을 보장하지 않습니다.")
        rows=source_rows
        query=self.activity_search.text().strip().lower()
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("email") or ""),str(row.get("action") or ""),
                str(row.get("user_id") or ""),json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        self.activity_table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            details=json.dumps(row.get("details") or {},ensure_ascii=False)
            vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),row.get("email") or "-",row.get("action") or "-",row.get("user_id") or "-",details[:500]]
            for j,value in enumerate(vals): self.activity_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.activity_status.setText(f"검색 결과 {len(rows)}건 / 전체 {len(getattr(self,'_activity_rows',[]))}건 · 최근 최대 200건")

    def export_activity_logs(self):
        rows=getattr(self,"_activity_rows",[])
        query=self.activity_search.text().strip().lower()
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("email") or ""),str(row.get("action") or ""),
                str(row.get("user_id") or ""),json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        self.export_log_csv(rows,"moamoa-member-activity.csv","회원 활동 내역",
            ["발생 시각","이메일","활동","회원 ID","상세 정보"],
            lambda row:[row.get("created_at") or "",row.get("email") or "",row.get("action") or "",row.get("user_id") or "",json.dumps(row.get("details") or {},ensure_ascii=False)])

    def load_error_logs(self):
        if not self.require_ops_login(self.error_status): return
        self.error_status.setText("오류 로그를 불러오는 중...")
        def done(rows,error):
            if error:
                self.error_status.setText("조회 실패: "+error); return
            self._error_rows=rows or []
            self.filter_error_logs()
        self.run_async(self.admin_users.list_error_logs,done)

    def filter_error_logs(self):
        rows=getattr(self,"_error_rows",[])
        query=self.error_search.text().strip().lower()
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("source") or ""),str(row.get("message") or ""),
                json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        self.error_table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            details=json.dumps(row.get("details") or {},ensure_ascii=False)
            severity=self.classify_error_severity(row)
            vals=[severity,str(row.get("created_at") or "-")[:19].replace("T"," "),
                  row.get("source") or "-",row.get("message") or "-",details[:500]]
            for j,value in enumerate(vals):
                item=QTableWidgetItem(str(value))
                if j==0: item.setData(Qt.UserRole,severity)
                self.error_table.setItem(i,j,item)
        total_rows=getattr(self,"_error_rows",[])
        severity_counts={"긴급":0,"높음":0,"주의":0,"정보":0}
        for row in total_rows:
            severity_counts[self.classify_error_severity(row)]+=1
        fingerprints=summarize_error_logs(total_rows,10)
        trend=summarize_error_trend(total_rows,14)
        if hasattr(self,"error_trend_table"):
            self.error_trend_table.setRowCount(len(trend))
            for i,item in enumerate(trend):
                values=[item["date"],f'{item["count"]:,}건']
                for j,value in enumerate(values):
                    self.error_trend_table.setItem(i,j,QTableWidgetItem(str(value)))
        if hasattr(self,"error_fingerprint_table"):
            self.error_fingerprint_table.setRowCount(len(fingerprints))
            for i,item in enumerate(fingerprints):
                values=[item["source"],f"{item['count']:,}건",str(item["latest_at"] or "-")[:19].replace("T"," "),item["sample_message"]]
                for j,value in enumerate(values):
                    self.error_fingerprint_table.setItem(i,j,QTableWidgetItem(str(value)))
        repeat_text=(f" · 최다 반복 유형: {fingerprints[0]['source']} ({fingerprints[0]['count']}회)" if fingerprints and fingerprints[0]["count"]>1 else " · 반복 오류 유형 없음")
        if hasattr(self,"error_summary_status"):
            self.error_summary_status.setText(
                f"중요도 집계 · 긴급 {severity_counts['긴급']}건 / 높음 {severity_counts['높음']}건 / 주의 {severity_counts['주의']}건 / 정보 {severity_counts['정보']}건"+repeat_text)
        self.error_status.setText(f"검색 결과 {len(rows)}건 / 전체 {len(total_rows)}건 · 최근 최대 200건 · 중요도 자동 분류")

    def classify_error_severity(self,row):
        message=(str(row.get("message") or "")+" "+str(row.get("source") or "")).lower()
        critical_terms=("permission denied","service_role","unauthorized","forbidden","credential","secret","token","database","42501")
        high_terms=("500","timeout","timed out","connection","failed","exception","traceback","error")
        if any(term in message for term in critical_terms): return "긴급"
        if any(term in message for term in high_terms): return "높음"
        if any(term in message for term in ("warning","retry","limit","rate")): return "주의"
        return "정보"

    def export_error_logs(self):
        rows=getattr(self,"_error_rows",[])
        query=self.error_search.text().strip().lower()
        if query:
            rows=[row for row in rows if query in " ".join([
                str(row.get("source") or ""),str(row.get("message") or ""),
                json.dumps(row.get("details") or {},ensure_ascii=False)
            ]).lower()]
        self.export_log_csv(rows,"moamoa-error-logs.csv","오류 로그",
            ["중요도","발생 시각","발생 위치","오류 내용","상세 정보"],
            lambda row:[self.classify_error_severity(row),row.get("created_at") or "",row.get("source") or "",row.get("message") or "",json.dumps(row.get("details") or {},ensure_ascii=False)])

    def export_log_csv(self,rows,default_name,title,headers,row_values):
        if not rows:
            QMessageBox.information(self,"내보낼 기록 없음","먼저 로그를 새로고침하거나 검색 조건을 확인해 주세요.")
            return
        path,_=QFileDialog.getSaveFileName(self,title+" CSV 저장",default_name,"CSV 파일 (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path += ".csv"
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                writer=csv.writer(f); writer.writerow(headers)
                for row in rows: writer.writerow(row_values(row))
            QMessageBox.information(self,"내보내기 완료",f"{title} {len(rows)}건을 저장했습니다.\\n{path}")
        except Exception as exc:
            QMessageBox.warning(self,"내보내기 실패",str(exc))
    def admin_accounts_page(self):
        w=QWidget(); l=QVBoxLayout(w)
        l.addWidget(self.title_block("관리자 계정 관리","최고 관리자 전용 · 관리자 등록과 일반 관리자 접근 활성화/비활성화를 관리합니다."))
        note=QLabel("등록할 이메일은 먼저 MOAMOA 홈페이지에 회원가입되어 있어야 합니다. 최고 관리자 권한은 Supabase 보안 설정에서만 지정할 수 있습니다.")
        note.setObjectName("muted"); note.setWordWrap(True); l.addWidget(note)
        addrow=QHBoxLayout()
        self.new_admin_email=QLineEdit(); self.new_admin_email.setPlaceholderText("추가할 관리자 이메일")
        addrow.addWidget(self.new_admin_email,1)
        addrow.addWidget(self.button("일반 관리자 등록",self.add_admin_account,True))
        addrow.addWidget(self.button("목록 새로고침",self.load_admin_accounts))
        l.addLayout(addrow)
        self.admin_accounts_table=QTableWidget(0,4)
        self.admin_accounts_table.setHorizontalHeaderLabels(["이메일","권한","상태","등록일"])
        self.admin_accounts_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.admin_accounts_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.admin_accounts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.admin_accounts_table.setAlternatingRowColors(True)
        l.addWidget(self.admin_accounts_table,1)
        actions=QHBoxLayout()
        actions.addWidget(self.button("선택 관리자 비활성화",lambda:self.change_admin_active(False)))
        actions.addWidget(self.button("선택 관리자 다시 활성화",lambda:self.change_admin_active(True)))
        actions.addWidget(self.button("선택 관리자 권한 설정",self.configure_admin_capabilities))
        actions.addStretch(); l.addLayout(actions)
        self.admin_accounts_status=QLabel("최고 관리자 로그인 후 목록을 불러올 수 있습니다.")
        self.admin_accounts_status.setObjectName("muted"); l.addWidget(self.admin_accounts_status)
        l.addWidget(QLabel("관리자 활동 내역"))
        self.admin_activity_status=QLabel("관리자 로그인 및 관리자 작업 이력을 확인합니다. 최근 500건까지 표시됩니다.")
        self.admin_activity_status.setObjectName("muted"); l.addWidget(self.admin_activity_status)
        activity_tools=QHBoxLayout()
        self.admin_activity_search=QLineEdit()
        self.admin_activity_search.setPlaceholderText("관리자 이메일 또는 활동 내용 검색")
        self.admin_activity_search.textChanged.connect(self.filter_admin_activity_logs)
        activity_tools.addWidget(self.admin_activity_search,1)
        activity_tools.addWidget(self.button("CSV 내보내기",self.export_admin_activity_logs))
        l.addLayout(activity_tools)
        l.addWidget(QLabel("관리자별 작업량 요약"))
        self.admin_workload_table=QTableWidget(0,5)
        self.admin_workload_table.setHorizontalHeaderLabels(["관리자 이메일","권한","작업 건수","주의 작업","최근 활동"])
        self.admin_workload_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.admin_workload_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.admin_workload_table.setMaximumHeight(160)
        l.addWidget(self.admin_workload_table)
        self.admin_activity_table=QTableWidget(0,5)
        self.admin_activity_table.setHorizontalHeaderLabels(["발생 시각","관리자 이메일","권한","활동","상세 정보"])
        self.admin_activity_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.admin_activity_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.admin_activity_table.setAlternatingRowColors(True)
        self.admin_activity_table.setMaximumHeight(220)
        l.addWidget(self.admin_activity_table)
        l.addWidget(self.button("관리자 활동 내역 새로고침",self.load_admin_activity_logs,True))
        return w

    def load_admin_activity_logs(self):
        if not self.store.admin_session().get("access_token"):
            self.admin_activity_status.setText("먼저 최고 관리자 계정으로 로그인해 주세요."); return
        self.admin_activity_status.setText("관리자 활동 내역을 불러오는 중...")
        def done(rows,error):
            if error:
                self.admin_activity_status.setText("조회 실패: "+error); return
            self._admin_activity_rows=rows or []
            self.filter_admin_activity_logs()
        self.run_async(self.admin_users.list_admin_activity_logs,done)

    def filtered_admin_activity_rows(self):
        rows=getattr(self,"_admin_activity_rows",[])
        query=self.admin_activity_search.text().strip().lower() if hasattr(self,"admin_activity_search") else ""
        if not query: return rows
        matched=[]
        for row in rows:
            details=row.get("details") or {}
            searchable=" ".join([
                str(row.get("email") or details.get("actor_email") or ""),
                str(row.get("action") or ""),
                str(details.get("admin_role") or ""),
                json.dumps(details,ensure_ascii=False)
            ]).lower()
            if query in searchable: matched.append(row)
        return matched

    def filter_admin_activity_logs(self):
        rows=self.filtered_admin_activity_rows()
        self.admin_activity_table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            details=row.get("details") or {}
            detail_text=json.dumps(details,ensure_ascii=False)
            vals=[str(row.get("created_at") or "-")[:19].replace("T"," "),
                  row.get("email") or details.get("actor_email") or "-",
                  details.get("admin_role") or "-",
                  row.get("action") or "-",
                  detail_text[:500]]
            for j,value in enumerate(vals):
                self.admin_activity_table.setItem(i,j,QTableWidgetItem(str(value)))
        summary=summarize_admin_workload(getattr(self,"_admin_activity_rows",[]))
        ordered=summary["admins"]
        self.admin_workload_table.setRowCount(len(ordered))
        for i,entry in enumerate(ordered):
            values=[entry["email"],"최고 관리자" if entry["role"]=="super_admin" else "일반 관리자",
                    f'{entry["count"]:,}건',f'{entry["risky_count"]:,}건',
                    str(entry["latest"])[:19].replace("T"," ")]
            for j,value in enumerate(values):
                self.admin_workload_table.setItem(i,j,QTableWidgetItem(str(value)))
        self.admin_activity_status.setText(f"검색 결과 {len(rows)}건 / 전체 {total}건 · 최근 최대 500건 · 관리자 {len(ordered)}명 · 주의 작업 {summary['risky_count']:,}건 (삭제·차단·권한 변경·비활성화·데이터 복구 포함)")

    def export_admin_activity_logs(self):
        rows=self.filtered_admin_activity_rows()
        if not rows:
            QMessageBox.information(self,"내보낼 기록 없음","먼저 관리자 활동 내역을 새로고침하거나 검색 조건을 확인해 주세요.")
            return
        path,_=QFileDialog.getSaveFileName(self,"관리자 활동 내역 CSV 저장","moamoa-admin-activity.csv","CSV 파일 (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path += ".csv"
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                writer=csv.writer(f)
                writer.writerow(["발생 시각","관리자 이메일","권한","활동","상세 정보"])
                for row in rows:
                    details=row.get("details") or {}
                    writer.writerow([
                        row.get("created_at") or "",
                        row.get("email") or details.get("actor_email") or "",
                        details.get("admin_role") or "",
                        row.get("action") or "",
                        json.dumps(details,ensure_ascii=False)
                    ])
            self.admin_activity_status.setText(f"CSV 저장 완료 · {len(rows)}건")
            QMessageBox.information(self,"내보내기 완료",f"관리자 활동 내역 {len(rows)}건을 저장했습니다.\n{path}")
        except Exception as exc:
            QMessageBox.warning(self,"내보내기 실패",str(exc))

    def load_admin_accounts(self):
        if not self.store.admin_session().get("access_token"):
            self.admin_accounts_status.setText("먼저 최고 관리자 계정으로 로그인해 주세요."); return
        self.admin_accounts_status.setText("관리자 목록을 불러오는 중...")
        def done(rows,error):
            if error:
                self.admin_accounts_status.setText("조회 실패: "+error); return
            self.admin_accounts_table.setRowCount(len(rows))
            self._admin_account_rows={}
            for i,row in enumerate(rows):
                email=row.get("email","")
                self._admin_account_rows[i]=row
                vals=[email,"최고 관리자" if row.get("role")=="super_admin" else "일반 관리자",
                      "활성" if row.get("is_active") else "비활성",
                      (row.get("created_at") or "-")[:10]]
                for j,value in enumerate(vals):
                    item=QTableWidgetItem(str(value)); self.admin_accounts_table.setItem(i,j,item)
            self.admin_accounts_status.setText(f"관리자 {len(rows)}개 계정 · 최고 관리자 계정은 여기서 비활성화할 수 없습니다.")
        self.run_async(self.admin_users.list_admin_accounts,done)

    def configure_admin_capabilities(self):
        row=self.admin_accounts_table.currentRow()
        if row<0 or row not in getattr(self,"_admin_account_rows",{}):
            QMessageBox.information(self,"계정 선택","권한을 설정할 일반 관리자를 선택해 주세요."); return
        account=self._admin_account_rows[row]
        if account.get("role")=="super_admin":
            QMessageBox.warning(self,"변경 불가","최고 관리자 권한은 여기서 변경할 수 없습니다."); return
        available={"members_read":"회원 목록 조회","members_edit":"회원 정보 수정","members_ban":"회원 차단 및 해제",
            "members_delete":"회원 계정 삭제","data_read":"회원 데이터 조회 및 백업","data_restore":"회원 데이터 복구",
            "announcements_manage":"공지사항 관리","activity_logs_read":"회원 활동 로그 조회","error_logs_read":"오류 로그 조회","security_logs_read":"중앙 보안 기록 조회","products_manage":"상품·재고 관리","orders_read":"주문 조회","orders_manage":"주문 상태·배송 관리",
            "coupons_manage":"쿠폰 발급·관리","promotions_manage":"프로모션 관리","site_design_manage":"홈페이지 디자인 관리"}
        current=account.get("capabilities") or ["members_read","announcements_manage","activity_logs_read"]
        current_text=", ".join(key for key in available if key in current)
        value,ok=QInputDialog.getMultiLineText(self,"일반 관리자 권한 설정",
            "허용할 권한 코드를 쉼표로 구분해 입력하세요.\\n\\n"+
            "\\n".join(f"{key} — {label}" for key,label in available.items()),current_text)
        if not ok: return
        selected=[x.strip() for x in value.split(",") if x.strip()]
        unknown=[x for x in selected if x not in available]
        if unknown:
            QMessageBox.warning(self,"권한 코드 확인","알 수 없는 권한: "+", ".join(unknown)); return
        email=account.get("email","")
        if QMessageBox.question(self,"권한 저장",f"{email} 관리자에게 다음 권한을 적용할까요?\\n"+", ".join(selected))!=QMessageBox.Yes: return
        def done(result,error):
            if error: QMessageBox.warning(self,"권한 저장 실패",error); return
            self.admin_accounts_status.setText("관리자 권한 저장 완료"); self.load_admin_accounts()
        self.run_async(lambda:self.admin_users.set_admin_capabilities(email,selected),done)

    def add_admin_account(self):
        email=self.new_admin_email.text().strip().lower()
        if not email:
            QMessageBox.warning(self,"입력 확인","등록할 이메일을 입력해 주세요."); return
        if QMessageBox.question(self,"관리자 등록",f"{email} 계정을 일반 관리자로 등록할까요?")!=QMessageBox.Yes:
            return
        def done(result,error):
            if error:
                QMessageBox.warning(self,"등록 실패",error); return
            self.new_admin_email.clear(); self.admin_accounts_status.setText("일반 관리자 등록 완료")
            self.load_admin_accounts()
        self.run_async(lambda:self.admin_users.add_admin_account(email),done)

    def change_admin_active(self,active):
        row=self.admin_accounts_table.currentRow()
        if row<0 or row not in getattr(self,"_admin_account_rows",{}):
            QMessageBox.information(self,"계정 선택","상태를 변경할 관리자 계정을 선택해 주세요."); return
        account=self._admin_account_rows[row]
        if account.get("role")=="super_admin":
            QMessageBox.warning(self,"변경 불가","최고 관리자 계정은 여기서 변경할 수 없습니다."); return
        email=account.get("email","")
        action="활성화" if active else "비활성화"
        if QMessageBox.question(self,"관리자 계정 변경",f"{email} 계정을 {action}할까요?")!=QMessageBox.Yes:
            return
        def done(result,error):
            if error:
                QMessageBox.warning(self,"변경 실패",error); return
            self.admin_accounts_status.setText(f"{email} 계정 {action} 완료")
            self.load_admin_accounts()
        self.run_async(lambda:self.admin_users.set_admin_active(email,active),done)

    def github_page(self):
        w=QWidget(); l=QVBoxLayout(w); l.addWidget(self.title_block("GitHub 배포","저장소 정보, 배포 기록, 프로그램 업데이트를 확인합니다."))
        self.update_status=QLabel(f"현재 프로그램 버전: v{APP_VERSION} · 업데이트 확인 전")
        self.update_status.setObjectName("muted"); self.update_status.setWordWrap(True); l.addWidget(self.update_status)
        self.repo_label=QLabel("저장소: hongjw321/moamoa"); self.run_table=QTableWidget(0,4); self.run_table.setHorizontalHeaderLabels(["워크플로","상태","결과","실행 시각"])
        self.run_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        l.addWidget(self.repo_label); l.addWidget(self.run_table)
        row=QHBoxLayout(); row.addWidget(self.button("저장소 열기",lambda: QDesktopServices.openUrl(QUrl("https://github.com/hongjw321/moamoa"))))
        row.addWidget(self.button("Actions 열기",lambda: QDesktopServices.openUrl(QUrl("https://github.com/hongjw321/moamoa/actions"))))
        row.addWidget(self.button("배포 기록 새로고침",self.load_runs,True))
        row.addWidget(self.button("업데이트 확인",lambda:self.check_for_updates(silent=False)))
        l.addLayout(row); l.addStretch(); return w

    def _version_tuple(self,value):
        parts=[]
        for part in str(value or "").strip().lstrip("vV").split("."):
            digits="".join(ch for ch in part if ch.isdigit())
            if not digits: break
            parts.append(int(digits))
        return tuple((parts+[0,0,0])[:3])

    def check_for_updates(self,silent=False):
        self.update_status.setText(f"현재 버전 v{APP_VERSION} · 최신 버전 확인 중...")
        def work():
            try:
                return self.github._get("releases/latest")
            except Exception as exc:
                message=str(exc)
                if "HTTP 404" in message:
                    return {"_no_release":True}
                raise
        def done(release,error):
            if error:
                self.update_status.setText("업데이트 확인 실패 · 인터넷 또는 GitHub 연결을 확인해 주세요.")
                if not silent:
                    QMessageBox.warning(self,"업데이트 확인 실패",error)
                return
            if release.get("_no_release"):
                self.update_status.setText(f"현재 버전 v{APP_VERSION} · GitHub Release가 아직 등록되지 않았습니다.")
                if not silent:
                    QMessageBox.information(self,"업데이트 확인","아직 공개된 업데이트가 없습니다. GitHub Releases에 새 버전이 등록되면 여기서 확인할 수 있습니다.")
                return
            latest=str(release.get("tag_name") or "").strip()
            if not latest:
                self.update_status.setText("최신 버전 정보를 읽을 수 없습니다.")
                return
            newer=self._version_tuple(latest)>self._version_tuple(APP_VERSION)
            release_url=release.get("html_url") or "https://github.com/hongjw321/moamoa/releases"
            self.latest_release_url=release_url
            if newer:
                self.update_status.setText(f"새 버전 발견 · {latest} (현재 v{APP_VERSION})")
                if not silent or newer:
                    answer=QMessageBox.question(self,"MOAMOA Manager 업데이트",
                        f"새 버전 {latest}이(가) 등록되었습니다.\\n현재 버전: v{APP_VERSION}\\n\\nGitHub 배포 페이지를 열까요?",
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)
                    if answer==QMessageBox.Yes:
                        QDesktopServices.openUrl(QUrl(release_url))
            else:
                self.update_status.setText(f"최신 버전 사용 중 · v{APP_VERSION}")
                if not silent:
                    QMessageBox.information(self,"업데이트 확인",f"현재 v{APP_VERSION}은 최신 버전입니다.")
        self.run_async(work,done)

    def load_runs(self):
        self.run_async(self.github.latest_runs, self.show_runs)
    def show_runs(self,runs,error):
        if error: self.log_line("Actions 조회 실패: "+error); return
        self.run_table.setRowCount(len(runs))
        for i,x in enumerate(runs):
            vals=[x.get("name",""),x.get("status",""),x.get("conclusion") or "-",x.get("created_at","")]
            for j,v in enumerate(vals): self.run_table.setItem(i,j,QTableWidgetItem(str(v)))
        self.log_line(f"GitHub Actions {len(runs)}건을 불러왔습니다.")
    def settings_page(self):
        w=QWidget(); l=QVBoxLayout(w); l.setSpacing(12)
        l.addWidget(self.title_block("환경 설정","연결 정보를 구역별로 관리합니다. 민감한 키는 이 PC의 안전한 저장소에 보관합니다."))
        if self.invalid_saved_supabase_key:
            warning=QLabel("보안 안내: 이전에 저장된 Supabase 비밀 키 또는 service_role 키를 감지해 이 PC의 설정에서 제거했습니다. 공개 publishable/anon 키를 다시 입력해 주세요.")
            warning.setWordWrap(True); warning.setStyleSheet("color:#B94470;font-weight:700;background:#FFF0F6;padding:10px;border-radius:8px;")
            l.addWidget(warning)
        cloud_group=QGroupBox("홈페이지 데이터 연결 · Supabase")
        cloud_form=QFormLayout(cloud_group)
        self.url=QLineEdit(self.cfg.get("supabase_url","")); self.url.setPlaceholderText("https://xxxx.supabase.co")
        self.anon=QLineEdit(self.cfg.get("supabase_anon_key","")); self.anon.setEchoMode(QLineEdit.Password); self.anon.setPlaceholderText("Supabase publishable / anon key")
        cloud_form.addRow("프로젝트 URL",self.url); cloud_form.addRow("공개 API 키",self.anon)
        l.addWidget(cloud_group)
        github_group=QGroupBox("소스 코드 및 배포 관리 · GitHub")
        github_form=QFormLayout(github_group)
        self.repo=QLineEdit(self.cfg.get("github_repo","hongjw321/moamoa")); self.repo.setPlaceholderText("owner/repository")
        self.token=QLineEdit(); self.token.setEchoMode(QLineEdit.Password); self.token.setPlaceholderText("새 토큰을 입력할 때만 작성")
        github_form.addRow("저장소",self.repo); github_form.addRow("새 토큰 입력",self.token)
        token_saved=bool(self.store.github_token())
        self.github_token_status=QLabel("보안 저장소에 토큰이 저장되어 있습니다." if token_saved else "저장된 토큰이 없습니다. 토큰 없이도 홈페이지 관리 기능은 사용할 수 있습니다.")
        self.github_token_status.setWordWrap(True); self.github_token_status.setObjectName("muted")
        github_form.addRow("토큰 상태",self.github_token_status)
        l.addWidget(github_group)
        security_note=QLabel("보안 안내: Supabase service_role / secret 키는 입력하지 마세요. GitHub 토큰은 필요한 저장소와 Actions 읽기 권한만 부여하고, 입력한 토큰은 Windows 자격 증명 저장소에 보관합니다. 토큰 입력란을 비워두면 기존 토큰을 유지합니다.")
        security_note.setWordWrap(True); security_note.setObjectName("muted")
        l.addWidget(security_note)
        actions=QHBoxLayout()
        actions.addWidget(self.button("설정 저장",self.save_settings,True))
        actions.addWidget(self.button("저장 후 연결 상태 확인",self.test_settings))
        actions.addStretch(); l.addLayout(actions)
        l.addStretch(); return w
    def save_settings(self):
        cfg=self.store.load()
        raw_key=self.anon.text().strip()
        try:
            safe_key=ensure_public_supabase_key(raw_key) if raw_key else ""
        except RuntimeError as exc:
            QMessageBox.warning(self,"Supabase 키 확인",str(exc)+"\n설정은 저장되지 않았습니다.")
            return False
        cfg.update({"supabase_url":self.url.text().strip().rstrip("/"),"supabase_anon_key":safe_key,"github_repo":self.repo.text().strip()})
        self.store.save(cfg)
        if self.token.text().strip(): self.store.save_github_token(self.token.text().strip())
        self.token.clear()
        if hasattr(self,"github_token_status"):
            self.github_token_status.setText("보안 저장소에 토큰이 저장되어 있습니다." if self.store.github_token() else "저장된 토큰이 없습니다.")
        self.cfg=cfg; self.supabase=SupabaseService(cfg); self.github=GitHubService(self.store)
        self.invalid_saved_supabase_key=False
        QMessageBox.information(self,"저장 완료","설정을 이 PC에 저장했습니다. GitHub 토큰은 Windows 자격 증명 저장소에 저장했습니다.")
        self.log_line("설정 저장 완료")
        return True
    def test_settings(self):
        if self.save_settings(): self.refresh_dashboard()
    def closeEvent(self,event):
        event.accept()

def main():
    app=QApplication(sys.argv); app.setStyle("Fusion")
    app.setStyleSheet("""
    QWidget{font-family:'Malgun Gothic';font-size:13px;color:#493443;background:#FFF9FC}
    #sidebar{background:#FFF0F6;border-right:1px solid #F4D9E4}
    #brand{font-size:25px;font-weight:900;color:#D85F8B}
    #sideNote{color:#A27F91;font-size:11px}
    #pageTitle{font-size:22px;font-weight:800;color:#493443}
    #sectionTitle{font-size:18px;font-weight:800}
    #muted{color:#9B8792;font-size:12px}
    #card{background:white;border:1px solid #F3DDE6;border-radius:16px}
    #cardValue{font-size:17px;font-weight:800;color:#D85F8B}
    QPushButton{border:1px solid #F0D5E0;border-radius:10px;padding:10px 14px;background:white}
    QPushButton:hover{background:#FFF0F6}
    QPushButton#nav{border:0;text-align:left;padding:12px;color:#765D6B;background:transparent}
    QPushButton#nav:checked{background:#F8DCE8;color:#B94470;font-weight:800}
    QPushButton#primary{background:#D85F8B;color:white;border:0;font-weight:700}
    QLineEdit{background:white;border:1px solid #EBD4DE;border-radius:9px;padding:10px}
    QGroupBox{border:1px solid #F0D8E2;border-radius:12px;margin-top:12px;padding:14px;font-weight:700}
    QGroupBox::title{subcontrol-origin:margin;left:12px;padding:0 5px}
    QTableWidget{background:white;border:1px solid #F0D8E2;border-radius:10px;gridline-color:#F7E8EE}
    """)
    win=Manager(); win.show(); sys.exit(app.exec())

if __name__=="__main__": main()

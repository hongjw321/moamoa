import json, os, hashlib, tempfile, hmac, base64, mimetypes, re, io
from pathlib import Path
import requests
import keyring

APP_NAME="MOAMOA_MANAGER"

def ensure_public_supabase_key(value):
    """Reject server-only Supabase secret/service-role keys in desktop clients."""
    key=str(value or "").strip()
    if not key:
        raise RuntimeError("Supabase 공개 키를 입력해 주세요.")
    if key.lower().startswith("sb_secret_"):
        raise RuntimeError("Supabase Secret Key는 관리자 프로그램에 입력할 수 없습니다. Publishable/anon 공개 키를 사용하세요.")
    parts=key.split(".")
    if len(parts)==3:
        try:
            payload=parts[1] + "=" * (-len(parts[1]) % 4)
            claims=json.loads(base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8"))
        except Exception:
            claims={}
        if isinstance(claims,dict) and str(claims.get("role","")).lower()=="service_role":
            raise RuntimeError("service_role 키는 관리자 프로그램에 입력할 수 없습니다. Publishable/anon 공개 키를 사용하세요.")
    return key

def analyze_activity_anomalies(rows, login_threshold=8, signup_threshold=3, window_minutes=10):
    """Flag unusually dense account activity; advisory only, never blocks users."""
    from collections import defaultdict
    from datetime import datetime, timedelta, timezone
    grouped=defaultdict(list)
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):
            continue
        email=str(row.get("email") or "").strip().lower()
        action=str(row.get("action") or "")
        stamp=str(row.get("created_at") or "")
        if not email or not stamp:
            continue
        kind="login" if "로그인" in action else ("signup" if "회원가입" in action else "")
        if not kind:
            continue
        try:
            when=datetime.fromisoformat(stamp.replace("Z","+00:00"))
            if when.tzinfo is None:
                when=when.replace(tzinfo=timezone.utc)
            when=when.astimezone(timezone.utc)
        except Exception:
            continue
        grouped[(email,kind)].append(when)
    alerts=[]
    for (email,kind),stamps in grouped.items():
        stamps.sort()
        window=timedelta(minutes=window_minutes if kind=="login" else 60)
        threshold=login_threshold if kind=="login" else signup_threshold
        left=0
        peak=0
        peak_end=None
        for right,stamp in enumerate(stamps):
            while stamp-stamps[left]>window:
                left+=1
            count=right-left+1
            if count>peak:
                peak=count
                peak_end=stamp
        if peak>=threshold:
            alerts.append({
                "email":email,
                "kind":"반복 로그인" if kind=="login" else "짧은 시간 내 반복 가입",
                "count":peak,
                "window_minutes":window_minutes if kind=="login" else 60,
                "latest_at":peak_end.isoformat() if peak_end else ""
            })
    return sorted(alerts,key=lambda item:(-item["count"],item["email"]))


def compare_restore_records(current_records, incoming_records):
    """Preview upsert impact; rows absent from backup are preserved."""
    def index_rows(rows):
        result={}
        for row in rows if isinstance(rows,list) else []:
            if isinstance(row,dict) and isinstance(row.get("user_id"),str) and row["user_id"].strip():
                result[row["user_id"].strip()]=row.get("payload") if isinstance(row.get("payload"),dict) else {}
        return result
    current=index_rows(current_records)
    incoming=index_rows(incoming_records)
    added=changed=unchanged=0
    for user_id,payload in incoming.items():
        if user_id not in current:
            added+=1
        elif json.dumps(current[user_id],ensure_ascii=False,sort_keys=True,separators=(",",":")) != json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":")):
            changed+=1
        else:
            unchanged+=1
    return {"added":added,"changed":changed,"unchanged":unchanged,
            "current_only":len(set(current)-set(incoming)),
            "current_count":len(current),"incoming_count":len(incoming)}

def summarize_error_logs(rows, limit=10):
    """Group noisy error messages into stable fingerprints without retaining extra data."""
    import re
    from collections import defaultdict
    grouped=defaultdict(list)
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):
            continue
        source=str(row.get("source") or "-").strip()[:120]
        message=str(row.get("message") or "").strip()
        if not message:
            continue
        normalized=message.lower()
        normalized=re.sub(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", "<email>", normalized)
        normalized=re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b", "<uuid>", normalized)
        normalized=re.sub(r"\bhttps?://\S+", "<url>", normalized)
        normalized=re.sub(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:z|[+-]\d{2}:?\d{2})?\b", "<timestamp>", normalized)
        normalized=re.sub(r"\b\d{2,}\b", "<n>", normalized)
        normalized=re.sub(r"\s+", " ", normalized).strip()
        grouped[(source,normalized)].append(row)
    summaries=[]
    for (source,fingerprint),items in grouped.items():
        latest=max((str(item.get("created_at") or "") for item in items),default="")
        summaries.append({"source":source,"fingerprint":fingerprint[:300],
                          "count":len(items),"latest_at":latest,
                          "sample_message":str(items[0].get("message") or "")[:240]})
    summaries.sort(key=lambda item:(-item["count"],item["source"],item["fingerprint"]))
    try:
        limit=max(1,min(100,int(limit)))
    except Exception:
        limit=10
    return summaries[:limit]

def calculate_member_tier(total_spend):
    amount=max(0,int(total_spend or 0))
    tiers=[("일반",0),("실버",50000),("골드",150000),("VIP",300000)]
    current=tiers[0]
    for tier in tiers:
        if amount>=tier[1]: current=tier
    next_tier=next((tier for tier in tiers if tier[1]>amount),None)
    return {"tier":current[0],"total_spend":amount,"next_tier":next_tier[0] if next_tier else None,
            "next_threshold":next_tier[1] if next_tier else None,
            "remaining":max(0,next_tier[1]-amount) if next_tier else 0}


def build_inventory_alerts(products, low_stock_threshold=5):
    """Summarize active products that are out of stock or at/below the low-stock threshold."""
    try:
        threshold=max(0,int(low_stock_threshold))
    except (TypeError,ValueError):
        threshold=5
    alerts=[]
    for product in products if isinstance(products,list) else []:
        if not isinstance(product,dict) or not product.get("is_active"):
            continue
        try:
            stock=int(product.get("stock_quantity",0))
        except (TypeError,ValueError):
            continue
        if stock<0:
            continue
        if stock==0:
            level="품절"
        elif stock<=threshold:
            level="재고 부족"
        else:
            continue
        alerts.append({"id":str(product.get("id") or ""),"sku":str(product.get("sku") or ""),
                       "name":str(product.get("name") or "이름 없는 상품"),
                       "stock_quantity":stock,"level":level})
    alerts.sort(key=lambda row:(0 if row["level"]=="품절" else 1,row["stock_quantity"],row["name"]))
    return alerts


def build_inventory_export_rows(products, low_stock_threshold=5):
    """Build a safe CSV list of products needing replenishment."""
    def cell(value):
        text=str(value if value is not None else "")
        if text.lstrip().startswith(("=","+","-","@")): return "'"+text
        return text
    rows=[["상품 코드","상품명","현재 재고","재고 상태"]]
    for item in build_inventory_alerts(products,low_stock_threshold):
        rows.append([cell(item["sku"]),cell(item["name"]),str(item["stock_quantity"]),cell(item["level"])])
    return rows


def parse_product_catalog_import_rows(rows, suppliers=None, existing_products=None):
    """Validate a product CSV and prepare safe, inactive new-product payloads."""
    required={"상품 코드","상품명","카테고리","판매가(원)","판매 방식","재고","제작업체","업체 상품 코드","제작 원가(원)","대표 이미지 URL","상품 설명"}
    supplier_map={}
    for supplier in suppliers if isinstance(suppliers,list) else []:
        if isinstance(supplier,dict) and supplier.get("id") and supplier.get("name") and supplier.get("is_active",True):
            key=str(supplier["name"]).strip().casefold()
            supplier_map.setdefault(key,[]).append(str(supplier["id"]))
    existing={str(item.get("sku") or "").strip().upper() for item in (existing_products if isinstance(existing_products,list) else []) if isinstance(item,dict)}
    seen=set()
    products=[]; errors=[]
    if not isinstance(rows,list):
        return [],["CSV 행 데이터가 올바르지 않습니다."]
    if len(rows)>200:
        return [],["한 번에 최대 200개 상품까지만 등록할 수 있습니다."]
    for number,row in enumerate(rows,2):
        if not isinstance(row,dict):
            errors.append(f"{number}행: 데이터 형식이 올바르지 않습니다."); continue
        missing=required-set(row)
        if missing:
            errors.append(f"{number}행: 필수 열 누락 - {', '.join(sorted(missing))}"); continue
        def value(key):
            return str(row.get(key) or "").strip()
        sku=value("상품 코드").upper()
        name=value("상품명")
        category=value("카테고리") or "기타"
        mode=value("판매 방식")
        supplier_name=value("제작업체")
        image=value("대표 이미지 URL")
        try:
            price=int(value("판매가(원)"))
            stock=int(value("재고") or "0")
            cost=int(value("제작 원가(원)") or "0")
        except (TypeError,ValueError,OverflowError):
            errors.append(f"{number}행: 판매가·재고·제작 원가는 정수로 입력해 주세요."); continue
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,39}",sku):
            errors.append(f"{number}행: 상품 코드 형식이 올바르지 않습니다."); continue
        if sku in existing or sku in seen:
            errors.append(f"{number}행: 상품 코드 {sku}가 기존 상품 또는 CSV 내부에서 중복됩니다."); continue
        seen.add(sku)
        if not name or len(name)>120 or not 1<=len(category)<=50:
            errors.append(f"{number}행: 상품명(1~120자) 또는 카테고리(1~50자)를 확인해 주세요."); continue
        if not 0<=price<=2000000000 or not 0<=stock<=10000000 or not 0<=cost<=2000000000:
            errors.append(f"{number}행: 판매가·재고·제작 원가 범위를 확인해 주세요."); continue
        if mode not in ("주문제작","재고 판매"):
            errors.append(f"{number}행: 판매 방식은 '주문제작' 또는 '재고 판매'여야 합니다."); continue
        if len(value("업체 상품 코드"))>120 or len(value("상품 설명"))>3000:
            errors.append(f"{number}행: 업체 상품 코드는 120자, 상품 설명은 3,000자 이내여야 합니다."); continue
        if image and not image.lower().startswith("https://"):
            errors.append(f"{number}행: 대표 이미지 주소는 https://로 시작해야 합니다."); continue
        supplier_id=None
        if supplier_name and supplier_name!="미지정":
            matches=supplier_map.get(supplier_name.casefold(),[])
            if len(matches)!=1:
                errors.append(f"{number}행: 제작업체 '{supplier_name}'를 찾을 수 없거나 이름이 중복됩니다."); continue
            supplier_id=matches[0]
        products.append({"sku":sku,"name":name,"category":category,"price_krw":price,
            "fulfillment_mode":"made_to_order" if mode=="주문제작" else "stocked",
            "stock_quantity":stock,"supplier_id":supplier_id,"supplier_sku":value("업체 상품 코드"),
            "supplier_cost_krw":cost,"image_url":image,"description":value("상품 설명"),
            "gallery_urls":[],"option_groups":[],"is_active":False})
    return products,errors



def build_member_order_export_rows(orders):
    """Build a privacy-minimal, formula-safe order-history CSV for one selected member."""
    def cell(value):
        text=str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=","+","-","@")) else text
    rows=list(orders) if isinstance(orders,list) else []
    confirmed={"paid","preparing","shipped","delivered","completed"}
    confirmed_orders=[]
    total=0
    for order in rows:
        if not isinstance(order,dict):
            continue
        status=str(order.get("status") or "")
        try:
            amount=max(0,int(order.get("total_amount_krw",0) or 0))
        except (TypeError,ValueError,OverflowError):
            amount=0
        if status in confirmed:
            confirmed_orders.append(order)
            total+=amount
    output=[["회원 주문 이력 보고서"],["조회 주문 수",str(sum(1 for item in rows if isinstance(item,dict)))],
            ["확정 구매 주문 수",str(len(confirmed_orders))],["확정 구매액(원)",str(total)],
            ["※ 기준","결제 완료·상품 준비·배송 중·배송 완료 주문만 구매액에 포함; 취소·환불·결제 대기 제외"],
            [],["주문번호","주문일","상품","결제 금액(원)","주문 상태","운송장"]]
    for order in rows:
        if not isinstance(order,dict):
            continue
        items=order.get("items") if isinstance(order.get("items"),list) else []
        names=[]
        for entry in items:
            if isinstance(entry,dict):
                names.append(str(entry.get("name") or entry.get("product_name") or entry.get("sku") or "상품"))
        try:
            amount=max(0,int(order.get("total_amount_krw",0) or 0))
        except (TypeError,ValueError,OverflowError):
            amount=0
        output.append([cell(order.get("order_number")),cell(str(order.get("created_at") or "")[:19]),
            cell(", ".join(names) or "-"),str(amount),cell(order.get("status")),cell(order.get("tracking_number"))])
    return output

def build_product_profitability_rows(products, low_margin_threshold=20):
    """Build a formula-safe estimated unit profitability report."""
    def cell(value):
        text=str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=","+","-","@")) else text
    try:
        threshold=float(low_margin_threshold)
        if not 0<=threshold<=100: threshold=20.0
    except (TypeError,ValueError,OverflowError):
        threshold=20.0
    rows=[["상품 코드","상품명","판매 상태","판매 방식","판매가(원)","제작 원가(원)","개당 예상 차액(원)","예상 차액률(%)","원가 대비 차액률(%)","수익성 판정"]]
    for item in products if isinstance(products,list) else []:
        if not isinstance(item,dict): continue
        try: price=int(item.get("price_krw",0) or 0)
        except (TypeError,ValueError,OverflowError): price=0
        try: cost=int(item.get("supplier_cost_krw",0) or 0)
        except (TypeError,ValueError,OverflowError): cost=0
        margin=price-cost
        margin_pct=(margin/price*100) if price>0 else None
        markup_pct=(margin/cost*100) if cost>0 else None
        if cost<=0: status="원가 미등록"
        elif margin<0: status="단위 적자"
        elif margin_pct is not None and margin_pct<threshold: status="마진 주의"
        else: status="양호"
        rows.append([cell(item.get("sku")),cell(item.get("name")),"판매 중" if item.get("is_active") else "판매 중지",
            "주문제작" if item.get("fulfillment_mode","made_to_order")=="made_to_order" else "재고 판매",str(price),str(cost) if cost>0 else "",
            str(margin) if cost>0 else "",f"{margin_pct:.1f}" if margin_pct is not None and cost>0 else "",
            f"{markup_pct:.1f}" if markup_pct is not None else "",status])
    return rows


def build_product_catalog_export_rows(products, suppliers=None):
    """Build a complete, formula-safe product catalogue CSV."""
    def cell(value):
        text=str(value if value is not None else "")
        return "'"+text if text.lstrip().startswith(("=","+","-","@")) else text
    supplier_names={}
    for supplier in suppliers if isinstance(suppliers,list) else []:
        if isinstance(supplier,dict) and supplier.get("id"):
            supplier_names[str(supplier["id"])]=cell(supplier.get("name",""))
    rows=[["상품 코드","상품명","카테고리","판매가(원)","판매 방식","재고","제작업체","업체 상품 코드",
           "제작 원가(원)","예상 마진(원)","판매 상태","대표 이미지 URL","추가 이미지 수","옵션 그룹 수","상품 설명"]]
    for item in products if isinstance(products,list) else []:
        if not isinstance(item,dict): continue
        try: price=max(0,int(item.get("price_krw",0) or 0))
        except (TypeError,ValueError,OverflowError): price=0
        try: cost=max(0,int(item.get("supplier_cost_krw",0) or 0))
        except (TypeError,ValueError,OverflowError): cost=0
        try: stock=max(0,int(item.get("stock_quantity",0) or 0))
        except (TypeError,ValueError,OverflowError): stock=0
        gallery=item.get("gallery_urls") if isinstance(item.get("gallery_urls"),list) else []
        options=item.get("option_groups") if isinstance(item.get("option_groups"),list) else []
        rows.append([cell(item.get("sku")),cell(item.get("name")),cell(item.get("category") or "기타"),str(price),
            "주문제작" if item.get("fulfillment_mode","made_to_order")=="made_to_order" else "재고 판매",
            str(stock),supplier_names.get(str(item.get("supplier_id") or ""),"미지정"),
            cell(item.get("supplier_sku")),str(cost),str(price-cost),
            "판매 중" if item.get("is_active") else "판매 중지",cell(item.get("image_url")),
            str(len(gallery)),str(len(options)),cell(item.get("description"))])
    return rows


def build_supplier_settlement_export_rows(summary):
    """Build formula-safe supplier payable, payment and outstanding-balance CSV rows."""
    def cell(value):
        text=str(value if value is not None else "")
        return "'"+text if text.lstrip().startswith(("=","+","-","@")) else text
    data=summary if isinstance(summary,dict) else {}
    rows=[["MOAMOA 제작업체 정산 보고서"],["주의","지급 완료는 운영자가 실제 송금한 후 직접 기록한 금액이며 자동 송금하지 않습니다."],
          [],["업체별 정산","제작 작업","주문","지급 예정(원)","지급 완료(원)","미지급(원)","원가 미등록 작업"]]
    for item in data.get("suppliers",[]) if isinstance(data.get("suppliers"),list) else []:
        if isinstance(item,dict):
            rows.append([cell(item.get("supplier_name")),str(item.get("job_count",0)),str(item.get("order_count",0)),
                str(item.get("payable_krw",0)),str(item.get("paid_krw",0)),str(item.get("unpaid_krw",0)),str(item.get("missing_cost_jobs",0))])
    rows.extend([[],["작업별 정산","업체","주문번호","상품","수량","상태","지급 예정(원)","지급 완료(원)","미지급(원)","지급 기한","연체 일수"]])
    for item in data.get("jobs",[]) if isinstance(data.get("jobs"),list) else []:
        if isinstance(item,dict):
            rows.append(["작업",cell(item.get("supplier_name")),cell(item.get("order_number")),cell(item.get("product_name")),
                str(item.get("quantity",0)),cell(item.get("status")),str(item.get("payable_krw",0)),
                str(item.get("paid_krw",0)),str(item.get("unpaid_krw",0)),cell(item.get("due_date") or "미설정"),str(item.get("days_overdue",0))])
    rows.extend([[],["구분","발주 접수 월","업체","신규 지급 예정(원)","해당 월 실제 지급(원)","해당 월 작업 미지급(원)","연체 잔액(원)","작업 수"]])
    for item in data.get("monthly",[]) if isinstance(data.get("monthly"),list) else []:
        if isinstance(item,dict):
            rows.append(["월별",cell(item.get("month")),cell(item.get("supplier_name")),str(item.get("payable_krw",0)),
                str(item.get("paid_krw",0)),str(item.get("unpaid_krw",0)),str(item.get("overdue_krw",0)),str(item.get("job_count",0))])
    rows.extend([[],["실제 지급 내역","지급일","업체","주문번호","상품","지급액(원)","거래/이체 참조","메모"]])
    for item in data.get("payments",[]) if isinstance(data.get("payments"),list) else []:
        if isinstance(item,dict):
            rows.append(["지급",cell(item.get("paid_at")),cell(item.get("supplier_name")),cell(item.get("order_number")),
                cell(item.get("product_name")),str(item.get("amount_krw",0)),cell(item.get("payment_reference")),cell(item.get("note"))])
    return rows


def build_sales_export_rows(summary):
    """Build a formula-safe monthly settlement and order-expense CSV."""
    def cell(value):
        text=str(value if value is not None else "")
        if text.lstrip().startswith(("=","+","-","@")): return "'"+text
        return text
    result=summary if isinstance(summary,dict) else {}
    rows=[["MOAMOA 월간 매출·정산 보고서"],["조회 시작일",cell(result.get("from_date") or "")],
          ["조회 종료일",cell(result.get("to_date") or "")],["전체 조회 제한 여부","일부 제한" if result.get("truncated") else "전체 조회"],
          ["주문별 상세 내역","최대 500건 제한" if result.get("order_detail_truncated") else "전체 조회"],
          [],["요약 항목","금액/건수"]]
    for label,key in [("확정 주문 매출","total_sales"),("제작원가 등록분","supplier_cost_known"),
                      ("잠정 매출총이익","provisional_gross_profit"),("등록 배송비","recorded_shipping_cost"),
                      ("등록 결제 수수료","recorded_payment_fees"),("등록 기타 비용","recorded_other_costs"),
                      ("등록 비용 차감 후 잠정 잔여액","provisional_remaining_after_recorded_costs"),
                      ("비용 미등록 주문","orders_without_expenses"),("원가 미등록 작업","missing_cost_jobs"),
                      ("제작 작업 미연결 주문","orders_without_fulfillment")]:
        rows.append([label,str(result.get(key,0) if result.get(key) is not None else "")])
    rows.extend([[],["월별 정산","주문 건수","매출(원)","제작원가 등록분(원)","배송비(원)","결제 수수료(원)","기타 비용(원)","잠정 잔여액(원)","비용 미등록 주문","원가 미확인 작업"]])
    for item in result.get("monthly",[]) if isinstance(result.get("monthly"),list) else []:
        if isinstance(item,dict):
            rows.append([cell(item.get("month")),str(item.get("order_count",0)),str(item.get("sales",0)),
                str(item.get("supplier_cost_known",0)),str(item.get("shipping_cost",0)),str(item.get("payment_fees",0)),
                str(item.get("other_costs",0)),str(item.get("provisional_remaining",0)),
                str(item.get("orders_without_expenses",0)),str(int(item.get("missing_supplier_cost_jobs",0))+int(item.get("orders_without_fulfillment",0)))])
    rows.extend([[],["주문별 비용 내역","주문번호","주문일","주문자","주문 매출(원)","제작원가 등록분(원)","배송비(원)","결제 수수료(원)","기타 비용(원)","비용 등록","미확인 제작원가 작업","메모"]])
    for item in result.get("orders",[]) if isinstance(result.get("orders"),list) else []:
        if isinstance(item,dict):
            rows.append(["주문",cell(item.get("order_number")),cell(item.get("created_at")),cell(item.get("customer_name")),
                str(item.get("total_amount_krw",0)),str(item.get("supplier_cost_known_krw",0)),
                str(item.get("shipping_cost_krw",0)),str(item.get("payment_fee_krw",0)),str(item.get("other_cost_krw",0)),
                "등록" if item.get("recorded_expense") else "미등록",str(item.get("supplier_cost_missing_jobs",0)),cell(item.get("note"))])
    rows.extend([[],["일자별 매출","날짜","주문 건수","매출(원)"]])
    for item in result.get("daily",[]) if isinstance(result.get("daily"),list) else []:
        if isinstance(item,dict): rows.append(["일자별",cell(item.get("date")),str(item.get("order_count",0)),str(item.get("sales",0))])
    rows.extend([[],["상품별 판매","상품명","상품 코드","판매 수량","매출(원)"]])
    for item in result.get("products",[]) if isinstance(result.get("products"),list) else []:
        if isinstance(item,dict): rows.append(["상품별",cell(item.get("name")),cell(item.get("sku")),str(item.get("quantity",0)),str(item.get("sales",0))])
    return rows


def build_order_attention_alerts(orders, now=None):
    """Return advisory aging/fulfilment alerts for the currently loaded order page."""
    from datetime import datetime, timezone
    current=now or datetime.now(timezone.utc)
    if current.tzinfo is None: current=current.replace(tzinfo=timezone.utc)
    alerts=[]
    for order in orders if isinstance(orders,list) else []:
        if not isinstance(order,dict): continue
        try:
            created=datetime.fromisoformat(str(order.get("created_at","")).replace("Z","+00:00"))
            if created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
            age_hours=max(0,(current-created).total_seconds()/3600)
        except (TypeError,ValueError,OverflowError):
            age_hours=None
        status=str(order.get("status") or "")
        reason=None
        if status=="shipped" and not str(order.get("tracking_number") or "").strip():
            reason="배송 중 상태지만 운송장 번호가 없습니다."
        elif age_hours is not None and status=="pending_payment" and age_hours>=24:
            reason="결제 대기 상태가 24시간을 넘었습니다."
        elif age_hours is not None and status=="paid" and age_hours>=24:
            reason="결제 완료 후 24시간 이상 준비가 시작되지 않았습니다."
        elif age_hours is not None and status=="preparing" and age_hours>=48:
            reason="상품 준비 상태가 48시간을 넘었습니다."
        if reason:
            alerts.append({"order_id":str(order.get("id") or ""),"order_number":str(order.get("order_number") or "주문번호 없음"),
                "status":status,"age_hours":round(age_hours,1) if age_hours is not None else None,"reason":reason})
    return alerts


def build_order_export_rows(orders):
    """Build a privacy-conscious CSV export and neutralize spreadsheet formulas."""
    def cell(value):
        text=str(value if value is not None else "")
        if text.lstrip().startswith(("=","+","-","@")):
            return "'"+text
        return text
    headers=["주문번호","주문일","주문자","이메일","연락처","배송지","상세주소","배송요청","상품","총금액(원)","주문상태","결제상태","택배사","운송장"]
    labels={"pending_payment":"결제 대기","paid":"결제 완료","preparing":"상품 준비 중","shipped":"배송 중","delivered":"배송 완료","cancelled":"취소","refunded":"환불"}
    rows=[headers]
    for order in orders if isinstance(orders,list) else []:
        if not isinstance(order,dict):
            continue
        items=order.get("items") if isinstance(order.get("items"),list) else []
        summary=[]
        for item in items:
            if isinstance(item,dict):
                summary.append(f"{item.get('name','상품')} x {item.get('quantity',0)}")
        status="결제 승인 확인 중" if order.get("payment_status")=="processing" else labels.get(order.get("status"),order.get("status",""))
        rows.append([cell(order.get("order_number")),cell(order.get("created_at")),cell(order.get("customer_name")),
            cell(order.get("customer_email")),cell(order.get("customer_phone")),cell(order.get("shipping_address")),
            cell(order.get("shipping_address_detail")),cell(order.get("customer_note")),cell(", ".join(summary)),
            cell(order.get("total_amount_krw")),cell(status),cell(order.get("payment_status")),
            cell(order.get("tracking_company")),cell(order.get("tracking_number"))])
    return rows


def merge_operational_logs(sources):
    """Normalize heterogeneous local/server audit streams into a newest-first timeline."""
    from datetime import datetime, timezone
    definitions = [
        ("member", "회원 활동", "action"),
        ("error", "시스템 오류", "message"),
        ("security", "서버 보안", "event_type"),
        ("local_security", "로컬 보안", "result"),
        ("admin", "관리자 작업", "action"),
        ("backup", "백업·복구", "result"),
    ]
    merged=[]
    for key,label,action_key in definitions:
        rows=sources.get(key,[]) if isinstance(sources,dict) else []
        if not isinstance(rows,list):
            continue
        for row in rows:
            if not isinstance(row,dict):
                continue
            stamp=str(row.get("created_at") or row.get("timestamp") or "")
            actor=str(row.get("email") or row.get("actor_email") or "")
            details=row.get("details") if isinstance(row.get("details"),dict) else {}
            # Admin events are supplied by the dedicated admin stream below.
            if key=="member" and details.get("actor")=="admin":
                continue
            action=str(row.get(action_key) or row.get("event") or row.get("reason") or label)
            if key=="backup":
                action=str(row.get("result") or row.get("label") or "백업 이벤트")
                details={"message":str(row.get("message") or "")[:1000]}
            elif key=="error":
                details={"details":details,"message":str(row.get("message") or "")[:1000]}
            elif key=="local_security":
                details={"reason":str(row.get("reason") or "")[:500]}
            elif key=="security":
                actor=actor or str(details.get("actor_email") or "")
                action=str(row.get("event_type") or row.get("event") or "보안 이벤트")
            elif key=="admin":
                actor=actor or str(details.get("actor_email") or "")
            try:
                parsed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
                if parsed.tzinfo is None:
                    parsed=parsed.replace(tzinfo=timezone.utc)
                sort_key=parsed.timestamp()
            except Exception:
                sort_key=0
            merged.append({"created_at":stamp,"category":label,"actor":actor or "-",
                           "action":action[:300],"details":details,"_sort":sort_key})
    merged.sort(key=lambda item:item["_sort"],reverse=True)
    for row in merged:
        row.pop("_sort",None)
    return merged

def config_path():
    base=Path(os.getenv("APPDATA",Path.home()))/"MOAMOA Manager"
    base.mkdir(parents=True,exist_ok=True)
    return base/"settings.json"

class SettingsStore:
    def backup_dir(self):
        folder=config_path().parent/"Backups"
        folder.mkdir(parents=True,exist_ok=True)
        return folder
    def load_backup_history(self):
        path=config_path().parent/"backup-history.json"
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data,list) else []
        except Exception:
            return []
    def load_site_design_revisions(self):
        path=config_path().parent/"site-design-history.json"
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data,list):return []
            return [item for item in data if isinstance(item,dict) and isinstance(item.get("settings"),dict)][:20]
        except Exception:
            return []
    def save_site_design_revision(self,settings,label="홈페이지 반영"):
        if not isinstance(settings,dict):
            raise ValueError("디자인 설정은 객체여야 합니다.")
        encoded=json.dumps(settings,ensure_ascii=False,separators=(",",":"))
        if len(encoded)>150000:
            raise ValueError("디자인 설정이 허용된 크기(150KB)를 초과합니다.")
        from datetime import datetime
        history=self.load_site_design_revisions()
        history.insert(0,{"created_at":datetime.now().astimezone().isoformat(),
                          "label":str(label or "홈페이지 반영")[:40],
                          "settings":json.loads(encoded)})
        history=history[:20]
        self._atomic_write_json(config_path().parent/"site-design-history.json",history)
        return history
    def backup_storage_summary(self):
        """Return a read-only inventory of backup files and history references."""
        root=self.backup_dir()
        files=[]
        total_bytes=0
        newest_mtime=None
        for path in root.glob("MOAMOA_backup_*.json"):
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat=path.stat()
                files.append(path.resolve())
                total_bytes+=stat.st_size
                newest_mtime=max(newest_mtime or stat.st_mtime,stat.st_mtime)
            except OSError:
                continue
        history=self.load_backup_history()
        known={str(Path(str(row.get("path",""))).resolve()) for row in history if isinstance(row,dict) and row.get("path")}
        missing=sum(1 for item in known if not Path(item).is_file())
        return {"file_count":len(files),"total_bytes":total_bytes,
                "newest_mtime":newest_mtime,"missing_history_files":missing}
    def record_backup(self,path,record_count,label="수동 백업"):
        from datetime import datetime
        history=self.load_backup_history()
        history.insert(0,{"path":str(path),"record_count":int(record_count),
                          "label":str(label),"created_at":datetime.now().astimezone().isoformat()})
        history=history[:100]
        self._atomic_write_json(config_path().parent/"backup-history.json",history)
        return history
    def _atomic_write_json(self,path,data):
        path=Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        temp_path=None
        try:
            with tempfile.NamedTemporaryFile("w",encoding="utf-8",
                    dir=str(path.parent),prefix=path.name+".",suffix=".tmp",delete=False) as handle:
                temp_path=Path(handle.name)
                json.dump(data,handle,ensure_ascii=False,indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(str(temp_path),str(path))
        finally:
            if temp_path and temp_path.exists():
                try: temp_path.unlink()
                except OSError: pass
    def write_backup_file(self,path,backup):
        if not isinstance(backup,dict) or backup.get("format")!="MOAMOA_DATA_BACKUP" or backup.get("version")!=1:
            raise ValueError("올바른 MOAMOA 백업 형식이 아닙니다.")
        records=backup.get("records")
        if not isinstance(records,list):
            raise ValueError("백업 records는 목록이어야 합니다.")
        self._atomic_write_json(path,backup)
        return str(path)
    def create_local_backup(self,records,label="자동 안전 백업"):
        from datetime import datetime, timezone
        if not isinstance(records,list):
            raise ValueError("백업 데이터는 목록 형식이어야 합니다.")
        stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path=self.backup_dir()/f"MOAMOA_backup_{stamp}.json"
        canonical=json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
        backup={"format":"MOAMOA_DATA_BACKUP","version":1,
                "created_at":datetime.now(timezone.utc).isoformat(),"records":records,
                "sha256":hashlib.sha256(canonical).hexdigest()}
        self.write_backup_file(path,backup)
        self.record_backup(path,len(records),label)
        return str(path)
    def prune_auto_backups(self,retention_days):
        """Delete only expired, directly-contained automatic backup files."""
        from datetime import datetime, timedelta, timezone
        allowed_days={7,30,90,180}
        try:
            days=int(retention_days)
        except (TypeError,ValueError):
            raise ValueError("백업 보관 기간은 7, 30, 90, 180일 중 하나여야 합니다.")
        if days not in allowed_days:
            raise ValueError("백업 보관 기간은 7, 30, 90, 180일 중 하나여야 합니다.")
        cutoff=datetime.now(timezone.utc)-timedelta(days=days)
        root=self.backup_dir().resolve()
        history=self.load_backup_history()
        kept=[]
        removed=0
        for row in history:
            if not isinstance(row,dict) or not str(row.get("label","")).startswith("자동 백업"):
                kept.append(row)
                continue
            try:
                created=datetime.fromisoformat(str(row.get("created_at","")).replace("Z","+00:00"))
                if created.tzinfo is None:
                    created=created.replace(tzinfo=timezone.utc)
                raw_path=Path(str(row.get("path","")))
                if raw_path.is_symlink():
                    kept.append(row)
                    continue
                candidate=raw_path.resolve()
                if candidate.parent != root or candidate.name in ("","Backups") or not candidate.name.startswith("MOAMOA_backup_") or candidate.suffix.lower()!=".json":
                    kept.append(row)
                    continue
                if created < cutoff:
                    if candidate.is_file():
                        candidate.unlink()
                        removed += 1
                    else:
                        # Preserve a history entry if the referenced file is already missing.
                        kept.append(row)
                else:
                    kept.append(row)
            except Exception:
                kept.append(row)
        self._atomic_write_json(config_path().parent/"backup-history.json",kept[:100])
        return removed
    def load_backup_events(self):
        path=config_path().parent/"backup-events.json"
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data,list) else []
        except Exception:
            return []
    def record_backup_event(self,result,message):
        from datetime import datetime
        rows=self.load_backup_events()
        rows.insert(0,{"created_at":datetime.now().astimezone().isoformat(),
                       "result":str(result)[:20],"message":str(message)[:1000]})
        rows=rows[:100]
        self._atomic_write_json(config_path().parent/"backup-events.json",rows)
        return rows
    def load(self):
        p=config_path()
        if p.exists():
            try: return json.loads(p.read_text(encoding="utf-8"))
            except Exception: pass
        return {"supabase_url":"https://gugyczralmtvowfhulqe.supabase.co","supabase_anon_key":"","github_repo":"hongjw321/moamoa"}
    def save(self,cfg):
        if not isinstance(cfg,dict):
            raise ValueError("설정 데이터 형식이 올바르지 않습니다.")
        stored_key=str(cfg.get("supabase_anon_key","") or "").strip()
        if stored_key:
            ensure_public_supabase_key(stored_key)
        self._atomic_write_json(config_path(),cfg)
    def save_github_token(self,token):
        keyring.set_password(APP_NAME,"github_token",token)
    def github_token(self):
        try: return keyring.get_password(APP_NAME,"github_token")
        except Exception: return None
    def save_admin_session(self,access_token,email,refresh_token=None):
        keyring.set_password(APP_NAME,"admin_access_token",access_token)
        keyring.set_password(APP_NAME,"admin_email",email)
        if refresh_token:
            keyring.set_password(APP_NAME,"admin_refresh_token",refresh_token)
    def admin_session(self):
        try:
            return {"access_token":keyring.get_password(APP_NAME,"admin_access_token"),
                    "refresh_token":keyring.get_password(APP_NAME,"admin_refresh_token"),
                    "email":keyring.get_password(APP_NAME,"admin_email")}
        except Exception: return {"access_token":None,"refresh_token":None,"email":None}
    def load_security_events(self):
        path=config_path().parent/"security-events.json"
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data,list) else []
        except Exception: return []
    def record_security_event(self,email,result,reason=""):
        from datetime import datetime
        rows=self.load_security_events()
        rows.insert(0,{"created_at":datetime.now().astimezone().isoformat(),
                       "email":str(email or "")[:254],"result":str(result)[:20],
                       "reason":str(reason or "")[:300]})
        path=config_path().parent/"security-events.json"
        self._atomic_write_json(path,rows[:300])
        return rows[:300]
    def clear_admin_session(self):
        for key in ("admin_access_token","admin_refresh_token","admin_email"):
            try: keyring.delete_password(APP_NAME,key)
            except Exception: pass

class SupabaseService:
    def __init__(self,cfg): self.cfg=cfg
    def health(self):
        url=self.cfg.get("supabase_url","").rstrip("/")
        key=ensure_public_supabase_key(self.cfg.get("supabase_anon_key",""))
        if not url: raise RuntimeError("설정 화면에서 Supabase URL을 먼저 저장하세요.")
        r=requests.get(url+"/auth/v1/health",headers={"apikey":key},timeout=12)
        if r.status_code>=400: raise RuntimeError(f"Supabase 응답 오류: HTTP {r.status_code}")
        return True
    def admin_login(self,email,password,store):
        url=self.cfg.get("supabase_url","").rstrip("/")
        key=ensure_public_supabase_key(self.cfg.get("supabase_anon_key",""))
        if not url: raise RuntimeError("환경 설정에서 Supabase URL을 먼저 저장하세요.")
        r=requests.post(url+"/auth/v1/token?grant_type=password",
            headers={"apikey":key,"Content-Type":"application/json"},
            json={"email":email.strip(),"password":password},timeout=20)
        if r.status_code>=400:
            try: msg=r.json().get("msg") or r.json().get("message") or r.json().get("error_description")
            except Exception: msg=None
            raise RuntimeError(msg or "로그인에 실패했습니다. 이메일과 비밀번호를 확인하세요.")
        data=r.json()
        if not data.get("access_token"): raise RuntimeError("로그인 세션을 받지 못했습니다.")
        store.save_admin_session(data["access_token"],data.get("user",{}).get("email",email.strip()),data.get("refresh_token"))
        return data.get("user",{})

class AdminUsersService:
    def __init__(self,cfg,store):
        self.cfg=cfg; self.store=store
    def get_admin_info(self):
        return self.request({"action":"get_admin_info"})
    def request(self,payload):
        url=self.cfg.get("supabase_url","").rstrip("/")
        key=ensure_public_supabase_key(self.cfg.get("supabase_anon_key",""))
        session=self.store.admin_session()
        token=session.get("access_token")
        if not url or not key: raise RuntimeError("Supabase 연결 설정이 필요합니다.")
        if not token: raise RuntimeError("먼저 관리자 로그인을 해주세요.")

        def send(access_token):
            return requests.post(url+"/functions/v1/admin-users",
                headers={"apikey":key,"Authorization":"Bearer "+access_token,"Content-Type":"application/json"},
                json=payload,timeout=45)

        r=send(token)
        if r.status_code==401:
            refresh_token=session.get("refresh_token")
            if refresh_token:
                try:
                    refreshed=requests.post(url+"/auth/v1/token?grant_type=refresh_token",
                        headers={"apikey":key,"Content-Type":"application/json"},
                        json={"refresh_token":refresh_token},timeout=20)
                    refreshed_data=refreshed.json()
                except Exception:
                    refreshed_data={}
                    refreshed=None
                if refreshed is not None and refreshed.status_code<400 and refreshed_data.get("access_token"):
                    token=refreshed_data["access_token"]
                    self.store.save_admin_session(token,session.get("email") or "",
                        refreshed_data.get("refresh_token") or refresh_token)
                    r=send(token)
            if r.status_code==401:
                self.store.clear_admin_session()
                try: error_data=r.json()
                except Exception: error_data={}
                detail=error_data.get("error") or error_data.get("message")
                raise RuntimeError(detail or "로그인 인증이 만료되었거나 거부되었습니다. 관리자 프로그램에서 다시 로그인해 주세요.")
        try: data=r.json()
        except Exception: data={}
        if r.status_code>=400:
            raise RuntimeError(data.get("error") or f"관리자 API 오류 HTTP {r.status_code}")
        return data
    def list_users_page(self,page=1,per_page=100,search=""):
        q=search.strip()
        if q:
            data=self.request({"action":"search","query":q,"page":int(page),"perPage":int(per_page)})
        else:
            data=self.request({"action":"list","page":int(page),"perPage":int(per_page)})
        return {"users":data.get("users",[]),"page":data.get("page",page),
                "per_page":data.get("perPage",per_page),"total":data.get("total"),
                "search_limited":data.get("search_limited",False)}
    def list_users(self,search=""):
        return self.list_users_page(1,100,search).get("users",[])
    def list_all_users(self):
        all_users=[]
        page=1
        max_pages=10000
        while page<=max_pages:
            result=self.list_users_page(page,100,"")
            users=result.get("users",[])
            if not isinstance(users,list):
                raise RuntimeError("회원 목록 응답 형식이 올바르지 않습니다.")
            all_users.extend(users)
            total=result.get("total")
            if total is not None:
                total=int(total)
                if len(all_users)>=total:
                    return all_users[:total]
            if len(users)<100:
                return all_users
            page+=1
        raise RuntimeError("전체 회원 조회 한도(1,000,000명)에 도달했습니다. 일부 데이터만 내보내지 않도록 작업을 중단했습니다.")
    def update_profile(self,user_id,profile):
        return self.request({"action":"update_profile","user_id":user_id,"profile":profile})
    def delete_user(self,user_id):
        return self.request({"action":"delete_user","user_id":user_id,"confirmation":"DELETE_MEMBER"})
    def ban_user(self,user_id,duration):
        return self.request({"action":"ban_user","user_id":user_id,"duration":duration})
    def unban_user(self,user_id):
        return self.request({"action":"unban_user","user_id":user_id})
    def grant_gacha_tickets(self,user_ids,amount,reason,request_id):
        ids=list(dict.fromkeys(str(value) for value in (user_ids or []) if value))
        if not ids or len(ids)>100: raise RuntimeError("지급할 회원을 1~100명 선택해 주세요.")
        count=int(amount)
        if count<1 or count>10000: raise RuntimeError("지급 수량은 1~10,000장이어야 합니다.")
        note=str(reason or "").strip()
        if len(note)<2 or len(note)>300: raise RuntimeError("지급 사유는 2~300자로 입력해 주세요.")
        return self.request({"action":"grant_gacha_tickets","user_ids":ids,"amount":count,
                             "reason":note,"request_id":str(request_id)})
    def batch_member_action(self,user_ids,operation,duration="24h"):
        return self.request({"action":"batch_member_action","user_ids":user_ids,
                             "operation":operation,"duration":duration})
    def _list_all_server_rows(self, action, key):
        rows=[]
        page=1
        per_page=1000
        while page<=10000:
            data=self.request({"action":action,"page":page,"perPage":per_page})
            batch=data.get(key,[])
            rows.extend(batch)
            total=data.get("total")
            if total is not None and page*per_page>=int(total):
                break
            if len(batch)<per_page:
                break
            page+=1
        else:
            raise RuntimeError("서버 기록 페이지 조회 한도(10,000페이지)에 도달했습니다.")
        return rows
    def list_server_gacha_draws(self):
        return self._list_all_server_rows("list_gacha_draws","draws")
    def list_server_attendance(self):
        return self._list_all_server_rows("list_attendance","attendance")
    def list_data_page(self,page=1,per_page=500):
        data=self.request({"action":"list_data","page":int(page),"perPage":int(per_page)})
        if data.get("page") != int(page) or "total" not in data:
            raise RuntimeError("전체 데이터 페이지 조회를 사용하려면 Supabase admin-users Edge Function을 최신 GitHub 코드로 다시 배포해야 합니다.")
        return {"records":data.get("records",[]),"page":data.get("page",page),
                "per_page":data.get("perPage",per_page),"total":data.get("total")}
    def list_all_data(self):
        all_records=[]
        page=1
        max_pages=1000
        while page<=max_pages:
            result=self.list_data_page(page,500)
            batch=result.get("records",[])
            if not isinstance(batch,list):
                raise RuntimeError("회원 데이터 응답 형식이 올바르지 않습니다.")
            all_records.extend(batch)
            total=result.get("total")
            if total is not None:
                total=int(total)
                if len(all_records)>=total:
                    return all_records[:total]
            if len(batch)<500:
                return all_records
            page+=1
        raise RuntimeError("전체 데이터 조회 한도(500,000건)에 도달했습니다. 일부 데이터만 백업하지 않도록 작업을 중단했습니다.")
    def list_data(self):
        return self.list_all_data()
    def restore_data(self,records):
        if not isinstance(records,list):
            raise RuntimeError("복구 데이터는 목록 형식이어야 합니다.")
        if not records or len(records)>50000:
            raise RuntimeError("한 번의 복구 작업은 1~50,000건까지 가능합니다.")
        # Validate every record and prepare every request before changing server data.
        seen_ids=set()
        chunks=[]
        chunk=[]
        max_payload_bytes=4_000_000
        request_overhead_bytes=256
        chunk_size=request_overhead_bytes
        for index,record in enumerate(records,1):
            if not isinstance(record,dict) or not isinstance(record.get("user_id"),str) or not record["user_id"].strip() or not isinstance(record.get("payload"),dict):
                raise RuntimeError(f"{index}번째 데이터의 회원 ID 또는 payload 형식이 올바르지 않습니다.")
            user_id=record["user_id"].strip()
            if user_id in seen_ids:
                raise RuntimeError(f"중복 회원 ID가 발견됐습니다: {user_id}. 서버 변경 전에 복구를 중단했습니다.")
            seen_ids.add(user_id)
            encoded=len(json.dumps(record,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            if encoded+request_overhead_bytes>max_payload_bytes:
                raise RuntimeError(f"{index}번째 데이터가 요청 안전 크기 제한(약 3.99MB)을 초과합니다. 서버 변경 전에 복구를 중단했습니다.")
            if chunk and (len(chunk)>=500 or chunk_size+encoded+1>max_payload_bytes):
                chunks.append(chunk)
                chunk=[]; chunk_size=request_overhead_bytes
            chunk.append(record); chunk_size+=encoded+1
        if chunk:
            chunks.append(chunk)
        restored=0
        for chunk_index,batch in enumerate(chunks,1):
            try:
                result=self.request({"action":"restore_data","records":batch})
                restored+=int(result.get("restored",len(batch)))
            except Exception as exc:
                raise RuntimeError(f"복구 요청 {chunk_index}/{len(chunks)}에서 오류가 발생했습니다. 앞선 요청으로 {restored}건이 이미 반영됐을 수 있습니다. 복구 직전 안전 백업을 이용해 상태를 확인하세요. 원인: {exc}") from exc
        return {"restored":restored,"batches":len(chunks)}
    def list_security_events(self):
        return self.request({"action":"list_security_events"}).get("events",[])
    def list_announcements(self):
        return self.request({"action":"list_announcements"}).get("announcements",[])
    def save_announcement(self,announcement_id,title,body,is_published,announcement_type="notice",character_id="",image_url="",publish_at="",show_teaser=False,new_until=""):
        return self.request({"action":"save_announcement","id":announcement_id,"title":title,
                             "body":body,"is_published":is_published,"announcement_type":announcement_type,
                             "character_id":character_id,"image_url":image_url,"publish_at":publish_at or None,
                             "show_teaser":show_teaser,"new_until":new_until or None})
    def delete_announcement(self,announcement_id):
        return self.request({"action":"delete_announcement","id":announcement_id})
    def list_products(self):
        return self.request({"action":"list_products"}).get("products",[])
    def save_product(self,product):
        if not isinstance(product,dict):
            raise RuntimeError("상품 정보 형식이 올바르지 않습니다.")
        return self.request({"action":"save_product",**product})
    def upload_product_image(self,file_path):
        path=Path(file_path)
        if not path.is_file():
            raise RuntimeError("선택한 이미지 파일을 찾을 수 없습니다.")
        size=path.stat().st_size
        if size<=0 or size>3*1024*1024:
            raise RuntimeError("상품 이미지는 3MB 이하의 파일만 업로드할 수 있습니다.")
        mime=mimetypes.guess_type(path.name)[0]
        if mime not in ("image/jpeg","image/png","image/webp"):
            raise RuntimeError("JPG, PNG 또는 WebP 이미지 파일만 업로드할 수 있습니다.")
        encoded=base64.b64encode(path.read_bytes()).decode("ascii")
        result=self.request({"action":"upload_product_image","file_name":path.name,
                             "content_type":mime,"file_base64":encoded})
        url=str(result.get("image_url") or "").strip()
        if not result.get("uploaded") or not url.startswith("https://"):
            raise RuntimeError("이미지 업로드 응답을 확인할 수 없습니다.")
        return url
    def upload_promotion_image(self,file_path):
        path=Path(file_path)
        if not path.is_file():
            raise RuntimeError("선택한 배너 이미지 파일을 찾을 수 없습니다.")
        size=path.stat().st_size
        if size<=0 or size>15*1024*1024:
            raise RuntimeError("배너 원본은 15MB 이하의 JPG, PNG 또는 WebP 파일을 선택해 주세요.")
        mime=mimetypes.guess_type(path.name)[0]
        if mime not in ("image/jpeg","image/png","image/webp"):
            raise RuntimeError("JPG, PNG 또는 WebP 배너 이미지 파일만 업로드할 수 있습니다.")
        image_bytes=path.read_bytes()
        file_name=path.name
        # 3MB를 초과하는 원본만 WebP로 최적화합니다. 해상도와 투명 배경은 유지합니다.
        if len(image_bytes)>3*1024*1024:
            try:
                from PIL import Image, ImageOps
                with Image.open(io.BytesIO(image_bytes)) as source:
                    source=ImageOps.exif_transpose(source)
                    has_alpha=("A" in source.getbands()) or ("transparency" in source.info)
                    image=source.convert("RGBA" if has_alpha else "RGB")
                    optimized=None
                    for quality in (90,86,82,78,74,70):
                        output=io.BytesIO()
                        image.save(output,format="WEBP",quality=quality,method=6)
                        candidate=output.getvalue()
                        if len(candidate)<=3*1024*1024:
                            optimized=candidate
                            break
                    if optimized is None:
                        raise RuntimeError("원본 해상도를 유지한 채 3MB 이하로 줄이지 못했습니다. 이미지 용량이 더 작은 파일을 사용해 주세요.")
                    image_bytes=optimized
                    file_name=path.stem+".webp"
                    mime="image/webp"
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError("이미지 자동 최적화에 실패했습니다. JPG, PNG 또는 WebP 파일인지 확인해 주세요.") from exc
        encoded=base64.b64encode(image_bytes).decode("ascii")
        result=self.request({"action":"upload_promotion_image","file_name":file_name,
                             "content_type":mime,"file_base64":encoded})
        url=str(result.get("image_url") or "").strip()
        if not result.get("uploaded") or not url.startswith("https://"):
            raise RuntimeError("배너 이미지 업로드 응답을 확인할 수 없습니다.")
        return url
    def upload_announcement_image(self,file_path):
        path=Path(file_path)
        if not path.is_file():
            raise RuntimeError("선택한 캐릭터 소식 이미지 파일을 찾을 수 없습니다.")
        size=path.stat().st_size
        if size<=0 or size>15*1024*1024:
            raise RuntimeError("캐릭터 소식 이미지 원본은 15MB 이하의 JPG, PNG 또는 WebP 파일을 선택해 주세요.")
        mime=mimetypes.guess_type(path.name)[0]
        if mime not in ("image/jpeg","image/png","image/webp"):
            raise RuntimeError("JPG, PNG 또는 WebP 배너 이미지 파일만 업로드할 수 있습니다.")
        image_bytes=path.read_bytes()
        file_name=path.name
        # 3MB를 초과하는 원본만 WebP로 최적화합니다. 해상도와 투명 배경은 유지합니다.
        if len(image_bytes)>3*1024*1024:
            try:
                from PIL import Image, ImageOps
                with Image.open(io.BytesIO(image_bytes)) as source:
                    source=ImageOps.exif_transpose(source)
                    has_alpha=("A" in source.getbands()) or ("transparency" in source.info)
                    image=source.convert("RGBA" if has_alpha else "RGB")
                    optimized=None
                    for quality in (90,86,82,78,74,70):
                        output=io.BytesIO()
                        image.save(output,format="WEBP",quality=quality,method=6)
                        candidate=output.getvalue()
                        if len(candidate)<=3*1024*1024:
                            optimized=candidate
                            break
                    if optimized is None:
                        raise RuntimeError("원본 해상도를 유지한 채 3MB 이하로 줄이지 못했습니다. 이미지 용량이 더 작은 파일을 사용해 주세요.")
                    image_bytes=optimized
                    file_name=path.stem+".webp"
                    mime="image/webp"
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError("이미지 자동 최적화에 실패했습니다. JPG, PNG 또는 WebP 파일인지 확인해 주세요.") from exc
        encoded=base64.b64encode(image_bytes).decode("ascii")
        result=self.request({"action":"upload_announcement_image","file_name":file_name,
                             "content_type":mime,"file_base64":encoded})
        url=str(result.get("image_url") or "").strip()
        if not result.get("uploaded") or not url.startswith("https://"):
            raise RuntimeError("캐릭터 소식 이미지 업로드 응답을 확인할 수 없습니다.")
        return url
    def archive_product(self,product_id):
        return self.request({"action":"archive_product","id":str(product_id)})
    def list_suppliers(self):
        return self.request({"action":"list_suppliers"}).get("suppliers",[])
    def save_supplier(self,supplier):
        if not isinstance(supplier,dict) or not str(supplier.get("name") or "").strip():
            raise RuntimeError("제작업체 이름이 필요합니다.")
        return self.request({"action":"save_supplier",**supplier})
    def list_fulfillment_jobs(self):
        return self.request({"action":"list_fulfillment_jobs"}).get("jobs",[])
    def list_fulfillment_events(self,job_id):
        value=str(job_id or "").strip()
        if not value: raise RuntimeError("제작 작업 ID가 필요합니다.")
        return self.request({"action":"list_fulfillment_events","job_id":value}).get("events",[])
    def update_fulfillment_job(self,job_id,status,supplier_order_reference="",tracking_company="",tracking_number="",message="",supplier_id=None):
        value=str(job_id or "").strip()
        if not value: raise RuntimeError("제작 작업 ID가 필요합니다.")
        payload={"action":"update_fulfillment_job","id":value,"status":str(status),
                 "supplier_order_reference":str(supplier_order_reference),
                 "tracking_company":str(tracking_company),"tracking_number":str(tracking_number),
                 "message":str(message)}
        if supplier_id: payload["supplier_id"]=str(supplier_id)
        return self.request(payload)
    def list_orders_page(self,page=1,per_page=100,status="",search="",from_date="",to_date=""):
        data=self.request({"action":"list_orders","page":int(page),"perPage":int(per_page),"status":str(status or ""),
                           "search":str(search or ""),"from_date":str(from_date or ""),"to_date":str(to_date or "")})
        if data.get("page") != int(page) or "total" not in data:
            raise RuntimeError("주문 목록을 가져오려면 admin-users Edge Function 최신 버전을 배포해야 합니다.")
        return {"orders":data.get("orders",[]),"page":data["page"],
                "per_page":data.get("perPage",per_page),"total":data["total"]}
    def get_coupon_performance(self,from_date="",to_date=""):
        return self.request({"action":"coupon_performance_summary","from_date":str(from_date or ""),"to_date":str(to_date or "")})
    def get_repeat_purchase_summary(self,from_date="",to_date=""):
        return self.request({"action":"repeat_purchase_summary","from_date":str(from_date or ""),"to_date":str(to_date or "")})
    def get_sales_summary(self,from_date="",to_date=""):
        return self.request({"action":"sales_summary","from_date":str(from_date or ""),"to_date":str(to_date or "")})
    def save_order_expenses(self,payload):
        if not isinstance(payload,dict) or not str(payload.get("order_id") or "").strip():
            raise RuntimeError("비용을 등록할 주문을 선택해 주세요.")
        return self.request({"action":"save_order_expenses",**payload})
    def get_supplier_settlement_summary(self):
        return self.request({"action":"supplier_settlement_summary"})
    def record_supplier_payment(self,fulfillment_job_id,amount_krw,paid_at,payment_reference="",note=""):
        if not str(fulfillment_job_id or "").strip():
            raise RuntimeError("지급을 등록할 제작 작업을 선택해 주세요.")
        return self.request({"action":"record_supplier_payment","fulfillment_job_id":str(fulfillment_job_id),
            "amount_krw":int(amount_krw),"paid_at":str(paid_at),"payment_reference":str(payment_reference or ""),
            "note":str(note or "")})
    def list_member_orders(self,user_id):
        value=str(user_id or "").strip()
        if not value: raise RuntimeError("회원 ID가 필요합니다.")
        return self.request({"action":"list_member_orders","user_id":value}).get("orders",[])
    def list_product_history(self,product_id):
        value=str(product_id or "").strip()
        if not value: raise RuntimeError("상품 ID가 필요합니다.")
        return self.request({"action":"list_product_history","product_id":value}).get("logs",[])
    def get_member_purchase_summary(self,user_id):
        value=str(user_id or "").strip()
        if not value: raise RuntimeError("회원 ID가 필요합니다.")
        return self.request({"action":"member_purchase_summary","user_id":value})
    def list_coupons(self):
        return self.request({"action":"list_coupons"}).get("coupons",[])
    def save_coupon(self,coupon):
        return self.request({"action":"save_coupon",**coupon})
    def set_coupon_active(self,coupon_id,is_active):
        return self.request({"action":"set_coupon_active","id":str(coupon_id),"is_active":bool(is_active)})
    def list_coupon_redemptions(self,coupon_id):
        value=str(coupon_id or "").strip()
        if not value: raise RuntimeError("쿠폰 ID가 필요합니다.")
        return self.request({"action":"list_coupon_redemptions","coupon_id":value}).get("redemptions",[])
    def get_site_design(self):
        return self.request({"action":"get_site_design"}).get("settings",{})
    def save_site_design(self,settings):
        if not isinstance(settings,dict):raise RuntimeError("홈페이지 디자인 설정 형식이 올바르지 않습니다.")
        return self.request({"action":"save_site_design","settings":settings})
    def list_promotions(self):
        return self.request({"action":"list_promotions"}).get("promotions",[])
    def save_promotion(self,promotion):
        return self.request({"action":"save_promotion",**promotion})
    def set_promotion_active(self,promotion_id,is_active):
        return self.request({"action":"set_promotion_active","id":str(promotion_id),"is_active":bool(is_active)})
    def list_order_history(self,order_id):
        value=str(order_id or "").strip()
        if not value:
            raise RuntimeError("주문 ID가 필요합니다.")
        return self.request({"action":"list_order_history","order_id":value}).get("logs",[])
    def update_order(self,order_id,status,tracking_company="",tracking_number="",admin_note=""):
        return self.request({"action":"update_order","id":str(order_id),"status":str(status),
                             "tracking_company":str(tracking_company),"tracking_number":str(tracking_number),
                             "admin_note":str(admin_note)})
    def list_activity_logs(self, days=None, extended=False):
        payload={"action":"list_activity_logs"}
        if days is not None: payload["days"]=int(days)
        if extended: payload["extended"]=True
        return self.request(payload).get("logs",[])
    def list_member_activity_logs(self,user_id):
        return self.request({"action":"list_member_activity_logs","user_id":str(user_id)}).get("logs",[])
    def list_activity_analytics(self,days=365):
        data=self.request({"action":"list_activity_logs","days":int(days),"analytics":True})
        return data.get("logs",[])
    def list_error_logs(self):
        return self.request({"action":"list_error_logs"}).get("logs",[])
    def list_admin_accounts(self):
        return self.request({"action":"list_admin_accounts"}).get("admins",[])
    def list_admin_activity_logs(self, days=90):
        return self.request({"action":"list_admin_activity_logs","days":int(days)}).get("logs",[])
    def add_admin_account(self,email):
        return self.request({"action":"add_admin_account","email":email})
    def set_admin_capabilities(self,email,capabilities):
        return self.request({"action":"set_admin_capabilities","email":email,"capabilities":capabilities})
    def set_admin_active(self,email,is_active):
        return self.request({"action":"set_admin_active","email":email,"is_active":is_active})
    def report_error(self,source,message):
        return self.request({"action":"report_error","source":source,"message":message})

class GitHubService:
    def __init__(self,store): self.store=store
    def _get(self,path):
        repo=self.store.load().get("github_repo","hongjw321/moamoa")
        if not repo or "/" not in repo: raise RuntimeError("GitHub 저장소 형식은 owner/repo 입니다.")
        token=self.store.github_token()
        headers={"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
        if token: headers["Authorization"]="Bearer "+token
        endpoint="https://api.github.com/repos/"+repo
        if path: endpoint+="/"+path.lstrip("/")
        r=requests.get(endpoint,headers=headers,timeout=15)
        if r.status_code>=400: raise RuntimeError(f"GitHub API 오류 HTTP {r.status_code}: {r.text[:240]}")
        return r.json()
    def repo_info(self): return self._get("")
    def latest_runs(self): return self._get("actions/runs?per_page=30").get("workflow_runs",[])



def summarize_admin_workload(rows):
    """Summarize the latest admin audit window and count sensitive operations."""
    from collections import defaultdict
    risky_terms=("삭제","차단","권한 변경","비활성화","데이터 복구")
    totals=defaultdict(lambda:{"role":"-","count":0,"risky_count":0,"latest":""})
    risky_events=[]
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):
            continue
        details=row.get("details") if isinstance(row.get("details"),dict) else {}
        email=str(row.get("email") or details.get("actor_email") or "이메일 없음").strip().lower()
        action=str(row.get("action") or "")
        role=str(details.get("admin_role") or "-")
        stamp=str(row.get("created_at") or "")
        entry=totals[email]
        entry["role"]=role if role!="-" else entry["role"]
        entry["count"]+=1
        if stamp>entry["latest"]:
            entry["latest"]=stamp
        is_risky=any(term in action for term in risky_terms)
        if is_risky:
            entry["risky_count"]+=1
            risky_events.append({"email":email,"action":action[:160],"created_at":stamp})
    workload=[{"email":email,**values} for email,values in totals.items()]
    workload.sort(key=lambda item:(-item["risky_count"],-item["count"],item["email"]))
    risky_events.sort(key=lambda item:item["created_at"],reverse=True)
    return {"admins":workload,"risky_events":risky_events,
            "total_events":sum(item["count"] for item in workload),
            "risky_count":len(risky_events)}


def summarize_error_trend(rows, days=14, now=None):
    """Return a complete day-by-day error count series, including zero days."""
    from collections import Counter
    from datetime import date, datetime, timedelta, timezone
    try:
        days=max(1,min(90,int(days)))
    except Exception:
        days=14
    if now is None:
        today=datetime.now().astimezone().date()
    elif isinstance(now,datetime):
        today=now.date()
    elif isinstance(now,date):
        today=now
    else:
        today=datetime.now().astimezone().date()
    counts=Counter()
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):
            continue
        stamp=str(row.get("created_at") or "")
        try:
            parsed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
            if parsed.tzinfo is None:
                parsed=parsed.replace(tzinfo=timezone.utc)
            day=parsed.astimezone().date()
        except Exception:
            continue
        if today-timedelta(days=days-1) <= day <= today:
            counts[day]+=1
    return [{"date":(today-timedelta(days=offset)).isoformat(),
             "count":counts[today-timedelta(days=offset)]}
            for offset in range(days-1,-1,-1)]


def inspect_backup_integrity(backup):
    """Validate a parsed MOAMOA backup; legacy files are structure-only, not corrupt."""
    if not isinstance(backup,dict):
        return {"valid":False,"verified":False,"reason":"최상위 데이터가 JSON 객체가 아닙니다.","record_count":0}
    if backup.get("format")!="MOAMOA_DATA_BACKUP" or backup.get("version")!=1:
        return {"valid":False,"verified":False,"reason":"지원하지 않는 백업 형식 또는 버전입니다.","record_count":0}
    records=backup.get("records")
    if not isinstance(records,list):
        return {"valid":False,"verified":False,"reason":"records가 목록 형식이 아닙니다.","record_count":0}
    seen=set()
    for index,row in enumerate(records,1):
        if not isinstance(row,dict) or not isinstance(row.get("user_id"),str) or not row["user_id"].strip():
            return {"valid":False,"verified":False,"reason":f"{index}번째 레코드의 회원 ID가 올바르지 않습니다.","record_count":len(records)}
        if not isinstance(row.get("payload"),dict):
            return {"valid":False,"verified":False,"reason":f"{index}번째 레코드의 payload가 객체가 아닙니다.","record_count":len(records)}
        user_id=row["user_id"].strip()
        if user_id in seen:
            return {"valid":False,"verified":False,"reason":f"중복 회원 ID가 있습니다: {user_id[:80]}","record_count":len(records)}
        seen.add(user_id)
    expected=backup.get("sha256")
    if expected is None:
        return {"valid":True,"verified":False,"reason":"구버전 백업 · 구조 검사 통과 · SHA-256 체크섬 없음","record_count":len(records)}
    if not isinstance(expected,str):
        return {"valid":False,"verified":False,"reason":"SHA-256 체크섬 형식이 올바르지 않습니다.","record_count":len(records)}
    canonical=json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    actual=hashlib.sha256(canonical).hexdigest()
    if not hmac.compare_digest(actual,expected.strip().lower()):
        return {"valid":False,"verified":False,"reason":"SHA-256 체크섬이 일치하지 않습니다.","record_count":len(records)}
    return {"valid":True,"verified":True,"reason":"구조 및 SHA-256 검증 통과","record_count":len(records)}



def explain_admin_error(error):
    """Translate common transport/API failures into safe, actionable recovery steps."""
    message=str(error or "").strip()
    import re
    match=re.search(r"HTTP\s*(\d{3})",message,re.I)
    code=int(match.group(1)) if match else None
    lower=message.lower()
    if code==401 or any(word in lower for word in ("세션이 만료","unauthorized","invalid jwt")):
        return {"category":"인증","title":"관리자 로그인이 만료됐습니다.",
                "steps":["회원 관리 화면에서 로그아웃 후 다시 로그인하세요.",
                         "PC의 날짜와 시간이 자동 동기화 상태인지 확인하세요.",
                         "반복되면 관리자 계정의 활성 상태와 서버 권한을 확인하세요."]}
    if code==403 or any(word in lower for word in ("permission denied","권한이 없습니다","forbidden")):
        return {"category":"권한","title":"현재 관리자에게 필요한 권한이 없습니다.",
                "steps":["최고 관리자에게 해당 기능의 권한 부여 여부를 확인해 주세요.",
                         "권한 변경 후 다시 로그인하고 작업을 재시도하세요.",
                         "service_role 키를 프로그램 설정에 입력하지 마세요."]}
    if code==404:
        return {"category":"배포/API","title":"서버 API 주소 또는 배포 버전을 확인해야 합니다.",
                "steps":["Supabase 프로젝트와 admin-users 함수 이름을 확인하세요.",
                         "저장소의 최신 Edge Function을 Supabase에 배포했는지 확인하세요.",
                         "프로그램의 Supabase URL 설정을 확인하세요."]}
    if code==409:
        return {"category":"충돌","title":"서버 데이터가 동시에 변경되어 충돌했습니다.",
                "steps":["데이터를 새로고침해 현재 서버 상태를 다시 확인하세요.",
                         "백업 복구라면 영향도 미리보기를 다시 확인한 뒤 재시도하세요."]}
    if code==413 or "payload" in lower or "크기 제한" in message:
        return {"category":"요청 크기","title":"요청 데이터가 서버 크기 제한을 초과했습니다.",
                "steps":["한 번에 처리하는 데이터 건수를 줄이세요.",
                         "대용량 복구는 여러 묶음으로 나누어 처리하고 각 묶음 결과를 확인하세요."]}
    if code==429 or "rate limit" in lower:
        return {"category":"호출 제한","title":"요청이 짧은 시간에 너무 많이 발생했습니다.",
                "steps":["잠시 기다린 뒤 다시 시도하세요.",
                         "반복 새로고침이나 중복 실행을 중단하고 한 번만 요청하세요."]}
    if code and code>=500 or any(word in lower for word in ("timeout","timed out","connectionerror","연결 시간")):
        return {"category":"서버/네트워크","title":"서버 또는 네트워크 응답이 불안정합니다.",
                "steps":["인터넷 연결과 Supabase 서비스 상태를 확인하세요.",
                         "잠시 후 다시 시도하고, 복구 작업이었다면 먼저 백업과 서버 데이터를 확인하세요.",
                         "요청 실패가 표시돼도 이전 묶음이 반영됐을 수 있으니 중복 복구를 바로 실행하지 마세요."]}
    return {"category":"기타","title":"작업이 완료되지 않았습니다.",
            "steps":["오류 전문과 발생 시각을 운영 로그에 남겨 주세요.",
                     "서버 상태와 관리자 권한을 확인한 뒤 재시도하세요.",
                     "데이터 복구 오류라면 안전 백업 파일을 보존하세요."]}


def build_operational_alerts(sources, now=None):
    """Build advisory alerts from existing server/local logs; never trigger automatic actions."""
    from datetime import datetime, timezone
    sources=sources if isinstance(sources,dict) else {}
    alerts=[]
    def add(level,category,title,detail,stamp=""):
        alerts.append({"level":level,"category":category,"title":title[:180],
                       "detail":detail[:500],"created_at":str(stamp or "")})
    for anomaly in analyze_activity_anomalies(sources.get("member",[])):
        add("주의","회원 활동 이상 징후",
            f"{anomaly['kind']} · {anomaly['email']}",
            f"{anomaly['count']}회 / {anomaly['window_minutes']}분 이내 반복 활동",
            anomaly.get("latest_at",""))
    for row in sources.get("error",[]) if isinstance(sources.get("error"),list) else []:
        if not isinstance(row,dict): continue
        message=str(row.get("message") or "").strip()
        if message:
            add("주의","시스템 오류",message[:100],str(row.get("source") or "오류 로그"),row.get("created_at"))
    for row in sources.get("backup",[]) if isinstance(sources.get("backup"),list) else []:
        if not isinstance(row,dict): continue
        result=str(row.get("result") or "")
        if any(word in result for word in ("실패","오류","미완료")):
            add("위험","백업·복구",result,str(row.get("message") or ""),row.get("created_at"))
    for row in sources.get("security",[]) if isinstance(sources.get("security"),list) else []:
        if not isinstance(row,dict): continue
        result=str(row.get("result") or "").lower()
        if any(word in result for word in ("fail","실패","denied","거부")):
            add("주의","보안",str(row.get("event_type") or "보안 이벤트"),
                str(row.get("email") or "계정 정보 없음"),row.get("created_at"))
    for row in sources.get("local_security",[]) if isinstance(sources.get("local_security"),list) else []:
        if not isinstance(row,dict): continue
        result=str(row.get("result") or "").lower()
        if any(word in result for word in ("fail","실패","거부","denied")):
            add("주의","로컬 보안",result,str(row.get("reason") or ""),row.get("created_at"))
    backup=sources.get("backup_summary")
    if isinstance(backup,dict):
        missing=int(backup.get("missing_history_files") or 0)
        if missing:
            add("위험","백업 저장소", "백업 이력에 파일이 없습니다.",
                f"이력에서 찾을 수 없는 백업 파일 {missing}개")
        if backup.get("file_count",0)==0:
            add("주의","백업 저장소","로컬 백업 파일이 없습니다.",
                "현재 PC의 MOAMOA Manager 백업 폴더를 확인하세요.")
        else:
            try:
                newest=float(backup.get("newest_mtime"))
                current=(now.timestamp() if hasattr(now,"timestamp") else float(now)) if now is not None else datetime.now(timezone.utc).timestamp()
                age_hours=max(0.0,(current-newest)/3600)
                stale_after=max(1.0,min(8760.0,float(backup.get("stale_after_hours",168) or 168)))
                if age_hours>stale_after:
                    add("주의","백업 최신성","최근 백업이 권장 확인 기간보다 오래됐습니다.",
                        f"마지막 백업 이후 약 {age_hours:.1f}시간 경과 · 기준 {stale_after:.0f}시간")
            except (TypeError,ValueError,OverflowError):
                pass
    def sort_key(row):
        try:
            stamp=datetime.fromisoformat(row["created_at"].replace("Z","+00:00"))
            if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
            return stamp.timestamp()
        except Exception: return 0
    priority={"위험":0,"주의":1,"안내":2}
    alerts.sort(key=lambda row:(priority.get(row["level"],3),-sort_key(row)))
    return alerts[:100]


def latest_workflow_run(runs, keyword):
    """Select the newest workflow run matching a name fragment."""
    needle=str(keyword or "").strip().lower()
    candidates=[row for row in runs if isinstance(row,dict)
                and needle in str(row.get("name") or "").lower()]
    candidates.sort(key=lambda row:str(row.get("created_at") or ""),reverse=True)
    return candidates[0] if candidates else None

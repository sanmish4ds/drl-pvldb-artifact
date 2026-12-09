#!/usr/bin/env python3
"""
ESQ-Bench Tier-1 data seeder (backend-agnostic).

Deterministic loader satisfying the Complete Data Specification for
T1-A (Sales Order) and T1-B (University), incl. the critical conditions.
Runs against any engine via a dbio backend (Oracle, Postgres, ...).
"""
import datetime as dt
import random

GRADES = ["A", "B", "C", "D", "F", "W", "I"]  # + NULL


def d(y, m, day):
    return dt.date(y, m, day)


def rand_date(rng, start, end):
    return start + dt.timedelta(days=rng.randint(0, (end - start).days))


# --------------------------------------------------------------------------- #
# T1-A  SALES ORDER
# --------------------------------------------------------------------------- #
def seed_sales_order(db):
    rng = random.Random(42)
    db.wipe(["payments", "order_lines", "orders", "customer_addresses",
             "inventory", "customers", "warehouses", "products",
             "product_categories", "regions"])

    regions = [(i, f"R{i:02d}", f"Region {i}", rng.choice(["USA", "UK", "India", "Germany"]))
               for i in range(1, 11)]
    db.insert("regions", ["region_id", "region_code", "region_name", "country"], regions)

    n_cat = 12
    cats = [(i, f"Category {i}", None) for i in range(1, n_cat + 1)]
    db.insert("product_categories", ["category_id", "category_name", "parent_category_id"], cats)

    pair_prices = [100.0 * k for k in range(1, 11)]      # 10 tied price pairs
    products = []
    for i in range(1, 201):
        cat = ((i - 1) % n_cat) + 1
        price = pair_prices[(i - 1) // 2] if i <= 20 else round(1500 + i + rng.random(), 2)
        products.append((i, f"SKU-{i:04d}", f"Product {i}", cat, price, "Y"))
    db.insert("products", ["product_id", "sku", "product_name", "category_id",
                           "unit_price", "is_active"], products)
    price_of = {p[0]: p[4] for p in products}

    warehouses = [(i, f"WH{i:03d}", rng.randint(1, 10), rng.choice(["Boston", "London", "Pune", "Berlin"]))
                  for i in range(1, 21)]
    db.insert("warehouses", ["warehouse_id", "warehouse_code", "region_id", "city"], warehouses)

    inv = []
    for w in range(1, 21):
        for p in rng.sample(range(1, 201), 25):
            inv.append((w, p, rng.randint(0, 1000), rng.randint(0, 50)))
    db.insert("inventory", ["warehouse_id", "product_id", "qty_on_hand", "reorder_level"], inv)

    null_email = set(rng.sample(range(1, 1001), 150))     # 15% NULL email
    tied_date = d(2021, 6, 15)                            # 50 tied signup_date
    cust = []
    for i in range(1, 1001):
        email = None if i in null_email else f"cust{i}@example.com"
        signup = tied_date if i <= 50 else rand_date(rng, d(2018, 1, 1), d(2023, 12, 31))
        cust.append((i, f"Customer {i}", email, f"+1-555-{i:04d}", rng.randint(1, 10), signup, signup))
    db.insert("customers", ["customer_id", "customer_name", "email", "phone", "region_id",
                            "signup_date", "created_at"], cust)

    addrs = [(i, i, "SHIPPING", f"{i} Main St", None, "Anytown", f"{10000+i}", "USA")
             for i in range(1, 1001)]
    db.insert("customer_addresses", ["address_id", "customer_id", "address_type", "line1",
                                     "line2", "city", "postal_code", "country"], addrs)

    # plan lines first to compute per-order totals; customers 1..900 each get >=1 order
    order_customer = {oid: oid for oid in range(1, 901)}
    for oid in range(901, 5001):
        order_customer[oid] = rng.randint(1, 900)         # 100 customers (901..1000) get none

    allowed_products = list(range(1, 181))                # 181..200 never ordered (20)
    lines = []
    order_total = {oid: 0.0 for oid in range(1, 5001)}
    plan = [(oid,) for oid in range(1, 5001)] + [(rng.randint(1, 5000),) for _ in range(10000)]
    lid = 0
    for (oid,) in plan:
        lid += 1
        prod = rng.choice(allowed_products)
        qty = rng.randint(1, 10)
        price = price_of[prod]
        total = round(qty * price, 2)
        lines.append((lid, oid, prod, qty, price, total))
        order_total[oid] += total

    null_total = set(rng.sample(range(1, 5001), 250))     # 5% NULL total_amount
    statuses = ["NEW", "PAID", "SHIPPED", "DELIVERED", "CANCELLED"]
    orders = []
    for oid in range(1, 5001):
        cust_id = order_customer[oid]
        ship = None if rng.random() < 0.10 else cust_id
        total = None if oid in null_total else round(order_total[oid], 2)
        orders.append((oid, f"ORD-{oid:06d}", cust_id, ship,
                       rand_date(rng, d(2023, 1, 1), d(2024, 12, 31)),
                       rng.choice(statuses), total))
    db.insert("orders", ["order_id", "order_number", "customer_id", "ship_address_id",
                         "order_date", "status", "total_amount"], orders)
    db.insert("order_lines", ["order_line_id", "order_id", "product_id", "quantity",
                              "unit_price", "line_total"], lines)

    methods = ["CARD", "ACH", "WIRE", "PAYPAL", "CASH"]
    pstatus = ["CAPTURED", "REFUNDED", "FAILED"]
    payments = []
    for pid, oid in enumerate(rng.sample(range(1, 5001), 3000), start=1):
        amt = order_total[oid] if order_total[oid] > 0 else 100.0
        payments.append((pid, oid, round(amt, 2), rng.choice(methods), rng.choice(pstatus)))
    db.insert("payments", ["payment_id", "order_id", "amount", "method", "status"], payments)

    db.commit()
    print(f"  {db.engine} T1-A: products=200 customers=1000 orders=5000 order_lines={len(lines)} payments=3000")


# --------------------------------------------------------------------------- #
# T1-B  UNIVERSITY
# --------------------------------------------------------------------------- #
def seed_university(db):
    rng = random.Random(43)
    db.wipe(["enrollments", "sections", "course_prerequisites", "courses",
             "classrooms", "terms", "students", "instructors", "programs", "departments"])

    depts = [(i, f"D{i:02d}", f"Department {i}", rng.choice(["Science Hall", "Arts", "Eng"]))
             for i in range(1, 13)]
    db.insert("departments", ["department_id", "dept_code", "dept_name", "building"], depts)

    levels = ["CERT", "BACHELOR", "MASTER", "PHD"]
    progs = [(i, f"Program {i}", rng.randint(1, 12), rng.choice(levels)) for i in range(1, 31)]
    db.insert("programs", ["program_id", "program_name", "department_id", "degree_level"], progs)

    insts = [(i, f"First{i}", f"Last{i}", f"inst{i}@uni.edu", rng.randint(1, 12),
              rng.choice(["Prof", "Assoc Prof", "Lecturer"]),
              rand_date(rng, d(2005, 1, 1), d(2022, 12, 31))) for i in range(1, 81)]
    db.insert("instructors", ["instructor_id", "first_name", "last_name", "email",
                              "department_id", "title", "hire_date"], insts)

    terms = []
    for i in range(1, 9):
        yr = 2021 + (i - 1) // 2
        if i % 2 == 1:
            terms.append((i, f"Fall {yr}", d(yr, 9, 1), d(yr, 12, 20)))
        else:
            terms.append((i, f"Spring {yr}", d(yr, 1, 15), d(yr, 5, 10)))
    db.insert("terms", ["term_id", "term_name", "start_date", "end_date"], terms)

    rooms = [(i, rng.choice(["Science Hall", "Arts", "Eng"]), f"{100 + i}", rng.randint(20, 200))
             for i in range(1, 41)]
    db.insert("classrooms", ["classroom_id", "building", "room_number", "capacity"], rooms)

    courses = [(i, f"C{i:04d}", f"Course {i}", rng.randint(1, 12), rng.choice([1.0, 2.0, 3.0, 4.0]))
               for i in range(1, 151)]
    db.insert("courses", ["course_id", "course_code", "title", "department_id", "credits"], courses)

    prereq = set()
    while len(prereq) < 100:
        a, b = rng.randint(1, 150), rng.randint(1, 150)
        if a != b:
            prereq.add((a, b))
    db.insert("course_prerequisites", ["course_id", "prereq_course_id"], list(prereq))

    null_gpa = set(rng.sample(range(1, 501), 50))         # 10% NULL gpa
    students = []
    for i in range(1, 501):
        gpa = None if i in null_gpa else round(rng.uniform(0, 4), 2)
        students.append((i, f"S{i:05d}", f"First{i}", f"Last{i}", f"stu{i}@uni.edu",
                         rng.randint(1, 30), gpa, rand_date(rng, d(2019, 8, 1), d(2024, 8, 1)),
                         rng.choice(["ACTIVE", "GRADUATED", "WITHDRAWN", "LEAVE"])))
    db.insert("students", ["student_id", "student_number", "first_name", "last_name", "email",
                           "program_id", "gpa", "enrollment_date", "status"], students)

    sections = []
    seen = set()
    sid = 0
    while sid < 400:
        course, term, sec_no = rng.randint(1, 150), rng.randint(1, 8), f"{rng.randint(1, 9):02d}"
        if (course, term, sec_no) in seen:
            continue
        seen.add((course, term, sec_no))
        sid += 1
        sections.append((sid, course, term, rng.choice([None] + list(range(1, 81))),
                         rng.choice([None] + list(range(1, 41))), sec_no, rng.randint(20, 60)))
    db.insert("sections", ["section_id", "course_id", "term_id", "instructor_id",
                           "classroom_id", "section_no", "capacity"], sections)

    grade_values = GRADES + [None]                        # every grade incl NULL
    enroll = []
    pairs = set()
    eid = 0

    def pick_section(student):
        for _ in range(20):
            sec = rng.randint(1, 400)
            if (sec, student) not in pairs:
                pairs.add((sec, student))
                return sec
        return None

    for st in range(1, 451):                              # students 1..450 each >=1 (50 with none)
        sec = pick_section(st)
        if sec is not None:
            eid += 1
            enroll.append([eid, sec, st, None, "ENROLLED"])
    while len(enroll) < 3000:
        st = rng.randint(1, 450)
        sec = pick_section(st)
        if sec is None:
            continue
        eid += 1
        enroll.append([eid, sec, st, None, rng.choice(["ENROLLED", "DROPPED", "COMPLETED"])])
    for idx, gv in enumerate(grade_values):
        enroll[idx][3] = gv
    for row in enroll[len(grade_values):]:
        row[3] = rng.choice(grade_values)
    db.insert("enrollments", ["enrollment_id", "section_id", "student_id", "grade", "status"],
              [tuple(r) for r in enroll])

    db.commit()
    print(f"  {db.engine} T1-B: students=500 sections=400 enrollments={len(enroll)}")

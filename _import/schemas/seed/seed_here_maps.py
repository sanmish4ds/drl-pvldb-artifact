#!/usr/bin/env python3
"""Seed HERE_MAPS anchor schema (production DDL + evaluation data).

DDL structure is from OA_HERE_MAPS Oracle export (Q3 2018). Seed rows are
synthetic but sized to satisfy all 20 gold queries in here_maps_questions.json.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "schemas" / "seed"))
from dbio import open_db  # noqa: E402

TABLES = [
    "NEIGHBORHOODS",
    "US_ZIPS",
    "BI_COUNTRY_PROFILE",
    "BI_M_ISO_COUNTRY_CODES",
    "BI_ADMIN_AREA",
    "NTC_META_CHAIN",
    "NTC_META_CUISINE",
    "NTC_META_FTYPE_REF",
]


def wipe(con):
    cur = con.cursor()
    for t in TABLES:
        try:
            cur.execute(f"DELETE FROM {t}")
        except Exception:
            pass
    con.commit()


def seed(con):
    cur = con.cursor()

    # Reference metadata (unused by questions but part of production subset)
    cur.executemany(
        "INSERT INTO NTC_META_FTYPE_REF (FEATURE_TYPE, AREA_OR_LINE, IS_ADMIN, NAME, TABLE_NAME) "
        "VALUES (:1, :2, :3, :4, :5)",
        [(1, "A", "Y", "Admin area", "BI_ADMIN_AREA"), (2, "L", "N", "Road", "ROADS")],
    )

    # ISO countries — XX has no profile (hm-008)
    iso_rows = [
        ("United States", "US", "USA", 840),
        ("Canada", "CA", "CAN", 124),
        ("Germany", "DE", "DEU", 276),
        ("France", "FR", "FRA", 250),
        ("Japan", "JP", "JPN", 392),
        ("Australia", "AU", "AUS", 36),
        ("Brazil", "BR", "BRA", 76),
        ("India", "IN", "IND", 356),
        ("Mexico", "MX", "MEX", 484),
        ("Orphanland", "XX", "XXX", 999),
    ]
    cur.executemany(
        "INSERT INTO BI_M_ISO_COUNTRY_CODES (COUNTRY_NAME, COUNTRY_CODE_2, COUNTRY_CODE_3, ISO_NUMBER) "
        "VALUES (:1, :2, :3, :4)",
        iso_rows,
    )

    profiles = [
        ("United States", "USA", "US", "eng", "spa", "fre", "ger", 7, 5, 4, 3),
        ("Canada", "CAN", "CA", "eng", "fre", None, None, 6, 4, 3, 2),
        ("Germany", "DEU", "DE", "deu", "eng", None, None, 5, 4, 3, 2),
        ("France", "FRA", "FR", "fra", "eng", None, None, 5, 4, 3, 2),
        ("Japan", "JPN", "JP", "jpn", "eng", None, None, 4, 3, 2, 1),
        ("Australia", "AUS", "AU", "eng", None, None, None, 4, 3, 2, 1),
        ("Brazil", "BRA", "BR", "por", "eng", None, None, 5, 4, 3, 2),
        ("India", "IND", "IN", "hin", "eng", None, None, 6, 5, 4, 3),
        ("Mexico", "MEX", "MX", "spa", "eng", None, None, 5, 4, 3, 2),
        ("Null Levels", "NLD", "NL", "nld", None, None, None, None, None, None, None),
    ]
    for row in profiles:
        cur.execute(
            """
            INSERT INTO BI_COUNTRY_PROFILE (
                COUNTRY_NAME, COUNTRY_CODE_3, COUNTRY_CODE_2,
                LANG_CODE_1, LANG_CODE_2, LANG_CODE_3, LANG_CODE_4,
                NUMBER_ADMIN_LEVELS, SETTLEMENT_LEVEL, MUNICIPALITY_LEVEL, REGION_LEVEL,
                AREA_ID
            ) VALUES (
                :1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, NULL
            )
            """,
            row,
        )

    # US admin hierarchy: 1 country + 150 counties for hm-006 (>100), CONNECT BY hm-015
    areas = []
    area_id = 1
    us_root = area_id
    areas.append(
        (area_id, "United States", "eng", 1, 1, 1, None, None, None, None, None, None, "US", "US", "N", None, "AD")
    )
    area_id += 1
    # Level-2 region with no level-3 children (hm-020)
    orphan_l2 = area_id
    areas.append(
        (area_id, "Lonely Region", "eng", 2, 1, area_id, None, None, None, None, None, None, "US", "Lonely", "N", None, "RG")
    )
    area_id += 1
    # Normal hierarchy under US
    state_id = area_id
    areas.append(
        (area_id, "California", "eng", 2, 1, state_id, state_id, None, None, None, None, None, "US", "CA", "N", None, "ST")
    )
    area_id += 1
    muni_id = area_id
    areas.append(
        (area_id, "San Francisco", "eng", 4, 1, state_id, state_id, muni_id, muni_id, None, None, None, "US", "94102", "N", None, "MU")
    )
    area_id += 1
    # 1700 US county-like rows (hm-006 >100; hm-018 eng NVL sum >5000)
    for i in range(1700):
        cid = area_id
        areas.append(
            (
                cid,
                f"US County {i:03d}",
                "eng",
                3,
                1,
                cid,
                state_id,
                cid,
                None,
                None,
                None,
                None,
                "US",
                f"{90000 + i}",
                "N",
                None,
                "CY",
            )
        )
        area_id += 1

    # Other countries — smaller sets; ZZ in admin only (hm-009)
    for code, name, n in [("DE", "Germany", 20), ("FR", "France", 15), ("JP", "Japan", 10), ("ZZ", "Zanzibar Zone", 5)]:
        root = area_id
        areas.append(
            (area_id, name, "deu" if code == "DE" else "fra", 1, 1, root, None, None, None, None, None, None, code, name[:2], "N", None, "AD")
        )
        area_id += 1
        for j in range(n):
            cid = area_id
            areas.append(
                (
                    cid,
                    f"{name} Area {j}",
                    "deu" if code == "DE" else "fra",
                    2 + (j % 3),
                    1,
                    root,
                    cid,
                    None,
                    None,
                    None,
                    None,
                    None,
                    code,
                    None,
                    "N",
                    None,
                    "RG",
                )
            )
            area_id += 1

    # NULL admin level + lang rows
    areas.append((area_id, "Mystery Area", None, None, 1, area_id, None, None, None, None, None, None, "US", None, "N", None, None))
    area_id += 1

    cur.executemany(
        """
        INSERT INTO BI_ADMIN_AREA (
            AREA_ID, AREA_NAME, LANG_CODE, ADMIN_LEVEL,
            LEVEL1_AREA_ID, LEVEL2_AREA_ID, LEVEL3_AREA_ID, LEVEL4_AREA_ID,
            LEVEL5_AREA_ID, LEVEL6_AREA_ID, LEVEL7_AREA_ID,
            POSTAL_CODE, COUNTRY_CODE_2, REAL_NAME, IS_ALIAS, ZONE_ID, ZONE_TYPE
        ) VALUES (
            :1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, :12, :13, :14, :15, :16, :17
        )
        """,
        areas,
    )

    # US zips for hm-014
    zip_rows = []
    for st, base in [("CA", 100), ("TX", 200), ("NY", 50), ("FL", 80), ("WA", 30)]:
        for i in range(12):
            zip_rows.append(
                (f"{st}{90000 + i}", "USA", "Admin1", None, None, None, None, st, base + i,
                 f"Place{i}", "STANDARD", "County", "PA", "12345", "001", "01", "GNIS")
            )
    cur.executemany(
        "INSERT INTO US_ZIPS (POSTCODE, ISO_CTRY, ADMIN1, ADMIN2, ADMIN3, ADMIN4, ADMIN5, "
        "STATE, AREA, PC_NAME, PC_TYPE, COUNTY, PA_NAME, FIPS_PA, FIPSCO, FIPSST, GNIS) "
        "VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, :12, :13, :14, :15, :16, :17)",
        zip_rows,
    )

    # Neighborhoods — hm-011, hm-019 (LANG_CODE_4 countries: US has 4 langs)
    nbh = [
        (1001, 1, "eng", "Mission", "OFF", "OWN", muni_id, muni_id, state_id, None, "94110", "SF", "San Francisco", "California"),
        (1002, 1, "eng", "Sunset", "OFF", "OWN", muni_id, muni_id, state_id, None, "94122", "SF", "San Francisco", "California"),
        (1003, 1, "eng", "Pioneer", "OFF", "OWN", muni_id, muni_id, state_id, None, "94133", "SF", "San Francisco", "California"),
    ]
    cur.executemany(
        """
        INSERT INTO NEIGHBORHOODS (
            CARTO_ID, FEATURE_TYPE, LANGUAGE_CODE, NAME, NAME_TYPE, OWNER,
            SETTLEMENT_ID, MUNICIPALITY_ID, REGION_ID, ROAD_ID, POSTALCODE,
            SETTLEMENT_NAME, MUNICIPALITY_NAME, REGION_NAME
        ) VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, :12, :13, :14)
        """,
        nbh,
    )
    con.commit()
    print(f"Seeded HERE_MAPS: {len(areas)} admin areas, {len(iso_rows)} ISO rows, {len(zip_rows)} zips, {len(nbh)} neighborhoods")


def main():
    db = open_db("oracle", "HERE_MAPS")
    try:
        wipe(db.con)
        seed(db.con)
        cur = db.con.cursor()
        for t in ["BI_ADMIN_AREA", "BI_COUNTRY_PROFILE", "BI_M_ISO_COUNTRY_CODES", "US_ZIPS", "NEIGHBORHOODS"]:
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            print(f"  {t}: {cur.fetchone()[0]} rows")
    finally:
        db.close()


if __name__ == "__main__":
    main()

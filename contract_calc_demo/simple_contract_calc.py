#!/usr/bin/env python3
"""
Simple Contract #1 (Smart SGHA) Calculator — using ONLY the 6 needed CSV files.

Goal: Make it crystal clear WHAT actually affects a flight's contract total
and WHICH CSV file controls each part of the calculation:

  CSV 02 (02_contract_rules_active_318.csv)   -> Active rate card (base price, ThirdPrice override,
                                                 MinPrice, Discount, Disbursement, SurCharge,
                                                 RightToUse, AirportTax, UOM, CalcMethod)
  CSV 04 (04_packages_otr_rmf.csv)            -> BSC (Basic Ground Handling) package price by MTOW/Model
  CSV 05 (05_package_sub_services.csv)        -> Sub-services INCLUDED for $0 inside BSC + max usage caps
  CSV 06 (06_stander_price_ranged_subtiers.csv)-> Tiered rates by MTOW / Hours / Seats / PAX (AC or SL)
  CSV 07 (07_calculation_formulas_22.csv)     -> The exact 22-step formula order (compounding sequence)
  CSV 08 (08_fuel_setup.csv)                  -> Optional Jet A-1 fuel rate (only if fuel is uplifted)

Not used:
  - CSV 01 (unfiltered superset — replaced by CSV 02)
  - CSV 03 (already-calculated output snapshot — for verification only)
"""

import csv
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

CSV_DIR = Path(__file__).parent / "csv"


# ---------------------------------------------------------------------------
# 1. Load ONLY the needed CSV files
# ---------------------------------------------------------------------------
def load_csv(filename: str) -> list[dict]:
    with open(CSV_DIR / filename, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


RULES = load_csv("02_contract_rules_active_318.csv")
PACKAGES = load_csv("04_packages_otr_rmf.csv")
PKG_INCLUDED = load_csv("05_package_sub_services.csv")
TIERS = load_csv("06_stander_price_ranged_subtiers.csv")
FORMULAS = load_csv("07_calculation_formulas_22.csv")
FUEL_RATES = load_csv("08_fuel_setup.csv")


def num(val, default=0.0) -> float:
    try:
        return float(val) if val not in (None, "") else default
    except ValueError:
        return default


def round_half_up(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def matches_csv_list(field_val: str, target: str) -> bool:
    """Matches '*' or comma-separated codes like 'HESH,HEBA,HEGN'."""
    if not field_val or field_val.strip() == "*":
        return True
    items = [x.strip() for x in field_val.split(",")]
    return target in items


# ---------------------------------------------------------------------------
# 2. The 22-Step Formula Engine (from CSV 07: 07_calculation_formulas_22.csv)
# ---------------------------------------------------------------------------
def apply_22_step_formula(
    stander_price: float,
    third_price: float = 0.0,
    min_price: float = 0.0,
    discount_val: float = 0.0,
    discount_ind: str = "%N",
    disbursement_val: float = 0.0,
    disbursement_ind: str = "%N",
    surcharge_rate: float = 0.0,
    right_to_use_rate: float = 0.0,
    airport_tax_rate: float = 0.0,
) -> tuple[float, list[str]]:
    """
    Applies the exact order from 07_calculation_formulas_22.csv:
      1. Base price = ThirdPrice (if != 0) else StanderPrice
      2. Subtract Discount ($ or %)
      3. Enforce MinimumPrice floor
      4. Add Disbursement ($ or %)
      5. Compound SurCharge (%)
      6. Compound RightToUse (%)
      7. Compound AirportTax (%)
    """
    notes = []

    # Step 1: ThirdPrice override
    if third_price != 0:
        price = third_price
        notes.append(f"ThirdPrice override (${stander_price:.2f} -> ${third_price:.2f})")
    else:
        price = stander_price

    # Steps 3-8: Discount
    if discount_val:
        disc = price * (discount_val / 100.0) if discount_ind.startswith("%") else discount_val
        price -= disc
        notes.append(f"-Discount ${disc:.2f}")

    # Step 9: MinimumPrice floor
    if min_price > 0 and price < min_price:
        price = min_price
        notes.append(f"MinPrice floor -> ${min_price:.2f}")

    # Steps 10-15: Disbursement
    if disbursement_val:
        disb = price * (disbursement_val / 100.0) if disbursement_ind.startswith("%") else disbursement_val
        price += disb
        notes.append(f"+Disbursement ${disb:.2f}")

    # Steps 16-17: SurCharge (compounded)
    if surcharge_rate:
        sc = price * surcharge_rate
        price += sc
        notes.append(f"+SurCharge {surcharge_rate*100:.0f}% (${sc:.2f})")

    # Steps 18-19: RightToUse (compounded)
    if right_to_use_rate:
        rtu = price * right_to_use_rate
        price += rtu
        notes.append(f"+RightToUse {right_to_use_rate*100:.0f}% (${rtu:.2f})")

    # Steps 20-21: AirportTax (compounded)
    if airport_tax_rate:
        tax = price * airport_tax_rate
        price += tax
        notes.append(f"+AirportTax {airport_tax_rate*100:.0f}% (${tax:.2f})")

    return round_half_up(price), notes


# ---------------------------------------------------------------------------
# 3. Lookups across CSVs 02, 04, 05, 06, 08
# ---------------------------------------------------------------------------
def lookup_bsc_package(airport_group: str, mtow_tons: float) -> tuple[str, float]:
    """CSV 04: Find BSC package by AirportGroup + MTOW bracket using RampPrice."""
    mtow_kg = mtow_tons * 1000
    for r in PACKAGES:
        if r["airportGroupCode"] == airport_group and r["modelCode"] == "":
            lo, hi = num(r["mtowFrom"]), num(r["mtowTo"])
            if lo < mtow_kg <= hi or (lo == 0 and mtow_kg <= hi):
                return r["packageCode"], num(r["rampPrice"])
    raise ValueError(f"No BSC package found for {airport_group} / {mtow_tons}t")


def lookup_included_cap(package_code: str, service_code: str) -> int:
    """CSV 05: Return how many uses of `service_code` are FREE inside `package_code`."""
    for r in PKG_INCLUDED:
        if r["BasicAGSHCode"] == package_code and r["ServiceCode"] == service_code:
            return int(num(r["MaximumUse"], 1))
    return 0


def lookup_tiered_price(
    airport_group: str,
    airport: str,
    service_code: str,
    day_type: int,
    mtow_tons: float,
    ground_minutes: int,
    calc_method: str,
) -> tuple[float, float, float, str]:
    """
    CSV 06: Compute ranged price:
      - AC (Accumulative): sum each MTOW bracket slice (like tax brackets) -> LAND, PARK
      - SL (Slab): pick the single matching MTOW + Time bracket -> JETUBE
    Returns (base_price, min_price, surcharge_rate, explanation)
    """
    mtow_kg = mtow_tons * 1000
    rows = [
        r for r in TIERS
        if matches_csv_list(r["AirportGroupCode"], airport_group)
        and matches_csv_list(r["AirportCode"], airport)
        and r["ServiceCode"] == service_code
        and int(num(r["DayTypeCode"])) in (0, day_type)
    ]

    if calc_method == "AC":
        total = 0.0
        parts = []
        min_p = 0.0
        for r in sorted(rows, key=lambda x: num(x["MTOWFrom"])):
            lo, hi, rate = num(r["MTOWFrom"]), num(r["MTOWTo"]), num(r["StanderPrice"])
            min_p = max(min_p, num(r["MinimumPrice"]))
            if mtow_kg > lo:
                tons_in_band = (min(mtow_kg, hi) - lo) / 1000.0
                total += tons_in_band * rate
                parts.append(f"{tons_in_band:g}t×${rate}")
        return total, min_p, 0.0, "AC: " + " + ".join(parts)

    if calc_method == "SL":
        for r in rows:
            lo_m, hi_m = num(r["MTOWFrom"]), num(r["MTOWTo"])
            lo_h, hi_h = num(r["HourFrom"]), num(r["HourTo"])
            if lo_m <= mtow_kg <= hi_m and lo_h <= ground_minutes <= hi_h:
                return (
                    num(r["StanderPrice"]),
                    num(r["MinimumPrice"]),
                    num(r["SurCharge"]),
                    f"SL: {int(lo_m/1000)}-{int(hi_m/1000)}t & {int(lo_h)}-{int(hi_h)}min",
                )
    raise ValueError(f"No CSV 06 tier matched {service_code} ({calc_method})")


def find_rule(
    airport_group: str,
    airport: str,
    service_code: str,
    supplier: str,
    flight_type: str,
    body_type: str,
    day_type: int,
) -> dict:
    """CSV 02: Find the matching active contract rule row."""
    for r in RULES:
        if (
            matches_csv_list(r["AirportGroupCode"], airport_group)
            and matches_csv_list(r["AirportCode"], airport)
            and r["ServiceCode"] == service_code
            and r["SupplierCode"] == supplier
            and matches_csv_list(r["FlightTypeCode"], flight_type)
            and matches_csv_list(r["BodyTypeCode"], body_type)
            and int(num(r["DayTypeCode"])) in (0, day_type)
        ):
            return r
    raise ValueError(f"No active rule in CSV 02 for {service_code} / {supplier}")


def lookup_fuel_usd_per_gal(airport: str) -> float:
    """CSV 08: Latest Jet A-1 rate in USD/US-gallon (USC / 100)."""
    matches = [r for r in FUEL_RATES if r["AirportCode"] == airport and r["FuelTypeCode"] == "JETA1"]
    latest = sorted(matches, key=lambda r: r["StartDate"])[-1]
    return num(latest["Price"]) / 100.0  # USC -> USD


# ---------------------------------------------------------------------------
# 4. Run a Complete Flight Calculation
# ---------------------------------------------------------------------------
@dataclass
class FlightInput:
    airport_group: str = "OTR"
    airport: str = "HEGN"
    handler: str = "EAS"
    flight_type: str = "CHRT"
    body_type: str = "N"        # Narrow body
    mtow_tons: float = 83.0     # Aircraft weight in metric tons
    day_type: int = 1           # 1 = Day, 2 = Night
    parking_hours: float = 1.0  # Billable parking hours (after free landing hours)
    jetube_minutes: int = 60    # 60 min (0-2h slab) vs 180 min (2-6h slab, +50% surcharge)
    departing_pax: int = 150    # International departing passengers
    toilet_qty: int = 1         # 1 is included free in BSC; 2+ charges extra
    fuel_gallons: float = 0.0   # Optional Jet A-1 uplift (US gallons)
    egp_to_usd: float = 50.0    # Contract exchange rate for EGP-priced fees


def calculate_flight(flight: FlightInput) -> tuple[list[dict], float]:
    lines = []

    # A) BSC — Basic Ground Handling (CSV 04)
    pkg_code, bsc_price = lookup_bsc_package(flight.airport_group, flight.mtow_tons)
    lines.append({
        "service": "BSC (Basic Ground Handling)",
        "csv": "04",
        "qty": 1,
        "unit_usd": bsc_price,
        "total_usd": bsc_price,
        "why": f"{pkg_code} RampPrice for {flight.mtow_tons:g}t",
    })

    # B) Tiered Airport Charges (CSV 02 + CSV 06 + CSV 07)
    for svc, qty, label in [
        ("LAND", 1, "Landing"),
        ("PARK", flight.parking_hours, "Parking"),
        ("JETUBE", 1, "Jet Tube"),
    ]:
        rule = find_rule(flight.airport_group, flight.airport, svc, "EAC", flight.flight_type, flight.body_type, flight.day_type)
        base, min_p, tier_sc, tier_why = lookup_tiered_price(
            flight.airport_group, flight.airport, svc, flight.day_type,
            flight.mtow_tons, flight.jetube_minutes, rule["CalcMethod"],
        )
        unit, formula_notes = apply_22_step_formula(
            stander_price=base,
            third_price=num(rule["ThirdPrice"]),
            min_price=min_p or num(rule["MinimumPrice"]),
            surcharge_rate=tier_sc or num(rule["SureCharge"]),
            right_to_use_rate=num(rule["RightToUse"]),
            airport_tax_rate=num(rule["AirportTax"]),
        )
        why = tier_why + (f" | {'; '.join(formula_notes)}" if formula_notes else "")
        lines.append({
            "service": f"{svc} ({label})",
            "csv": "02+06+07",
            "qty": qty,
            "unit_usd": unit,
            "total_usd": round(unit * qty, 2),
            "why": why,
        })

    # C) Flat / Override / Tax / Package-Included Services (CSV 02 + CSV 05 + CSV 07)
    requested_services = [
        ("FLWME", "EAC", 1, "Follow Me"),
        ("SUPVSN", "TAS", 1, "TAS Supervision"),
        ("PUSH", flight.handler, 1, "Push Back"),
        ("TLTSRV", flight.handler, flight.toilet_qty, "Toilet Service"),
        ("IntlDepPax", "EAC", flight.departing_pax, "Intl Departure Pax Fee"),
        ("DFSSP", "EAC", flight.departing_pax, "Security System Fee"),
        ("PFF", "EAC", flight.departing_pax, "Police Fund Fee (EGP)"),
    ]
    for svc, supplier, qty, label in requested_services:
        rule = find_rule(flight.airport_group, flight.airport, svc, supplier, flight.flight_type, flight.body_type, flight.day_type)
        unit_native, formula_notes = apply_22_step_formula(
            stander_price=num(rule["StanderPrice"]),
            third_price=num(rule["ThirdPrice"]),
            min_price=num(rule["MinimumPrice"]),
            surcharge_rate=num(rule["SureCharge"]),
            right_to_use_rate=num(rule["RightToUse"]),
            airport_tax_rate=num(rule["AirportTax"]),
        )
        # Convert EGP -> USD if needed
        if rule["CurrencyCode"] == "EGP":
            unit_usd = round(unit_native / flight.egp_to_usd, 4)
            formula_notes.append(f"{unit_native:.2f} EGP / {flight.egp_to_usd:g}")
        else:
            unit_usd = unit_native

        # Check CSV 05: Is this service already included FREE inside BSC?
        free_cap = lookup_included_cap(pkg_code, svc)
        billable_qty = max(0, qty - free_cap)
        csv_used = "02+05+07" if free_cap > 0 else "02+07"
        if free_cap > 0:
            formula_notes.append(f"BSC includes {free_cap} free -> billing {billable_qty}/{qty}")

        lines.append({
            "service": f"{svc} ({label})",
            "csv": csv_used,
            "qty": billable_qty,
            "unit_usd": unit_usd,
            "total_usd": round(unit_usd * billable_qty, 2),
            "why": "; ".join(formula_notes) if formula_notes else "Flat StanderPrice",
        })

    # D) Conditional Fuel (CSV 08)
    if flight.fuel_gallons > 0:
        fuel_rate = lookup_fuel_usd_per_gal(flight.airport)
        lines.append({
            "service": "JETA1 (Aviation Fuel)",
            "csv": "08",
            "qty": flight.fuel_gallons,
            "unit_usd": fuel_rate,
            "total_usd": round(fuel_rate * flight.fuel_gallons, 2),
            "why": f"${fuel_rate:.4f}/gal at {flight.airport}",
        })

    grand_total = round(sum(x["total_usd"] for x in lines), 2)
    return lines, grand_total


def print_report():
    baseline = FlightInput()
    lines, base_total = calculate_flight(baseline)

    print("=" * 105)
    print(f"CONTRACT #1 (Smart SGHA) — BASELINE FLIGHT CALCULATION (Loaded {len(FORMULAS)} formula steps from CSV 07)")
    print(f"Flight: {baseline.airport} ({baseline.airport_group}) | {baseline.mtow_tons:g}t {baseline.body_type} | "
          f"{'Day' if baseline.day_type == 1 else 'Night'} | {baseline.handler} | "
          f"{baseline.departing_pax} PAX | {baseline.parking_hours:g}h park | {baseline.jetube_minutes}min JetTube | "
          f"{baseline.toilet_qty} Toilet | {baseline.fuel_gallons:g} gal Fuel")
    print("=" * 105)
    print(f"{'Service':<32} {'CSV':<9} {'Qty':>6} {'Unit USD':>10} {'Total USD':>11}  Why / Rule Applied")
    print("-" * 105)
    for row in lines:
        print(f"{row['service']:<32} {row['csv']:<9} {row['qty']:>6g} {row['unit_usd']:>10.2f} {row['total_usd']:>11.2f}  {row['why']}")
    print("-" * 105)
    print(f"{'FLIGHT GRAND TOTAL (USD)':<60} ${base_total:>10,.2f}")
    print("=" * 105)

    # Sensitivity: Change ONE driver at a time to see what REALLY moves the total
    scenarios = [
        ("Day -> Night flight (DayType 1 -> 2)", FlightInput(day_type=2), "CSV 06 (LAND & PARK +25% night rate)"),
        ("Heavier aircraft (MTOW 83t -> 150t)", FlightInput(mtow_tons=150.0), "CSV 04 (BSC jump) + CSV 06 (LAND/PARK/JETUBE tiers)"),
        ("2nd Toilet Service (qty 1 -> 2)", FlightInput(toilet_qty=2), "CSV 05 (exceeds 1 free in BSC -> bills 1 extra)"),
        ("Longer Jet Tube stay (1h -> 3h)", FlightInput(jetube_minutes=180), "CSV 06 + 07 (triggers +50% SurCharge)"),
        ("More passengers (150 -> 200 PAX)", FlightInput(departing_pax=200), "CSV 02 (PAXOUT fees scale linearly per pax)"),
        ("Add 2,000 gal Jet A-1 Fuel", FlightInput(fuel_gallons=2000.0), "CSV 08 (conditional fuel table activates)"),
    ]

    print("\nWHAT ACTUALLY AFFECTS THE TOTAL? (Changing 1 factor at a time vs. Baseline)")
    print("-" * 105)
    print(f"{'Scenario':<38} {'New Total':>12} {'Delta':>12}  Driven By")
    print("-" * 105)
    for name, cfg, driver in scenarios:
        _, new_total = calculate_flight(cfg)
        delta = new_total - base_total
        print(f"{name:<38} ${new_total:>11,.2f} +${delta:>10,.2f}  {driver}")
    print("-" * 105)


if __name__ == "__main__":
    print_report()

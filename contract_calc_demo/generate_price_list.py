#!/usr/bin/env python3
"""Generate a complete printable Markdown Price List for Contract #1 (Smart SGHA)."""

import csv
from collections import defaultdict
from pathlib import Path
from simple_contract_calc import apply_22_step_formula, num

BASE_DIR = Path(__file__).parent
CSV_DIR = BASE_DIR / "csv"


def load(name: str) -> list[dict]:
    with open(CSV_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def calc_unit(r: dict) -> tuple[float, list[str]]:
    return apply_22_step_formula(
        stander_price=num(r["StanderPrice"]),
        third_price=num(r["ThirdPrice"]),
        min_price=num(r["MinimumPrice"]),
        surcharge_rate=num(r["SureCharge"]),
        right_to_use_rate=num(r["RightToUse"]),
        airport_tax_rate=num(r["AirportTax"]),
    )


def main():
    rules = load("02_contract_rules_active_318.csv")
    pkgs = load("04_packages_otr_rmf.csv")
    fuel = load("08_fuel_setup.csv")

    out = [
        "# Contract #1 (`Smart SGHA`) — Full Price List",
        "",
        "**Contract ID:** `1` | **Airport Groups:** `OTR` (HEGN, HESH, HEBA, etc.) & `RMF` (HEMA) | **Valid:** `2023-01-01` – `2023-12-31` | **Package Rate:** `RampPrice`",
        "",
        "## 1. Basic Ground Handling (`BSC`) Packages — By MTOW",
        "",
        "| Airport Group | Supplier | Package Code | MTOW (kg) | Ramp Price (USD) | Full Price (USD) |",
        "|---|---|---|---:|---:|---:|",
    ]

    seen_pkg = set()
    for p in pkgs:
        if p["modelCode"] == "":
            key = (p["airportGroupCode"], p["supplierCode"], p["packageCode"], p["mtowFrom"], p["mtowTo"])
            if key in seen_pkg:
                continue
            seen_pkg.add(key)
            ag = p["airportGroupCode"]
            sup = p["supplierCode"]
            pc = p["packageCode"]
            lo = int(num(p["mtowFrom"]))
            hi = int(num(p["mtowTo"]))
            rp = num(p["rampPrice"])
            fp = num(p["fullPrice"])
            out.append(f"| {ag} | {sup} | `{pc}` | {lo:,} – {hi:,} | **${rp:,.2f}** | ${fp:,.2f} |")

    out.extend(["", "## 2. All Active Services (318 Rules)", ""])

    by_grp = defaultdict(list)
    for r in rules:
        by_grp[r["ServiceGroupName"]].append(r)

    group_order = [
        "Airport Charges",
        "Pax Charges",
        "TAS Services",
        "Ramp Services",
        "Civil Aviation Fees",
        "Security Services",
        "Maintenance Services",
        "Catering Services",
        "Accommodation Services",
        "Cargo Services",
    ]
    for grp in group_order:
        grows = by_grp.get(grp, [])
        if not grows:
            continue
        out.append(f"### {grp} ({len(grows)} items)")
        out.append("")
        out.append("| Code | Description | Airport Grp / Airport | Supplier | Day | UOM | Currency | Base | Final Unit | Calc / Notes |")
        out.append("|---|---|---|---|---|---|---|---:|---:|---|")
        for r in sorted(grows, key=lambda x: (x["ServiceCode"], x["AirportGroupCode"], x["SupplierCode"], x["DayTypeCode"])):
            unit, notes = calc_unit(r)
            day_lbl = {"0": "All", "1": "Day", "2": "Night"}.get(r["DayTypeCode"], r["DayTypeCode"])
            ag = r["AirportGroupCode"]
            ap = r["AirportCode"]
            loc = ag if ap == "*" else f"{ag}/{ap}"
            note_parts = []
            if r["CalcMethod"]:
                note_parts.append(f"Tiered ({r['CalcMethod']})")
            if num(r["MinimumPrice"]) > 0:
                note_parts.append(f"Min {num(r['MinimumPrice']):g}")
            note_parts.extend(notes)
            if r["QuotationSelected"] == "True":
                note_parts.append("Core")
            out.append(
                f"| `{r['ServiceCode']}` | {r['PriceDescription']} | {loc} | {r['SupplierCode']} | {day_lbl} | {r['UOM']} | {r['CurrencyCode']} | {num(r['StanderPrice']):,.2f} | **{unit:,.2f}** | {'; '.join(note_parts)} |"
            )
        out.append("")

    out.extend([
        "## 3. Aviation Fuel Rates (`JETA1`)",
        "",
        "| Airport | Fuel Type | Effective From | Supplier | Rate | UOM | Currency |",
        "|---|---|---|---|---:|---|---|",
    ])
    for fr in fuel:
        out.append(
            f"| {fr['AirportCode']} | {fr['FuelTypeCode']} | {fr['StartDate'][:10]} | {fr['SupplierCode']} | **{num(fr['Price']):,.2f}** | {fr['UOM']} | {fr['CurrencyCode']} |"
        )

    out_path = BASE_DIR / "contract_1_price_list.md"
    out_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({len(out)} lines)")

    # Print Core OTR items for quick summary
    print("\n=== CORE OTR QUOTATION ITEMS ===")
    core = [r for r in rules if r["QuotationSelected"] == "True" and ("OTR" in r["AirportGroupCode"] or r["AirportGroupCode"] == "*")]
    print(f"Count: {len(core)}")
    for r in sorted(core, key=lambda x: (int(num(x["QuotationOrder"], 9999)), x["ServiceCode"], x["SupplierCode"])):
        unit, notes = calc_unit(r)
        day_lbl = {"0": "All", "1": "Day", "2": "Night"}.get(r["DayTypeCode"], r["DayTypeCode"])
        print(
            f"{r['ServiceGroupName']:<18} | {r['ServiceCode']:<12} | {r['PriceDescription'][:40]:<40} | {r['SupplierCode']:<6} | {day_lbl:<5} | {r['UOM']:<12} | {r['CurrencyCode']:<3} | {unit:8.2f} | {r['CalcMethod']:<2} | {'; '.join(notes)}"
        )


if __name__ == "__main__":
    main()

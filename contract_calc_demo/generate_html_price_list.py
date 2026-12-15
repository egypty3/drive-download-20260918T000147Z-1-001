#!/usr/bin/env python3
"""Generate a formatted, print-ready HTML Price List + Interactive Flight Total Calculator for Contract #1 (Smart SGHA)."""

import csv
import html
import json
from collections import defaultdict
from pathlib import Path
from simple_contract_calc import apply_22_step_formula, num

BASE_DIR = Path(__file__).parent
CSV_DIR = BASE_DIR / "csv"


def load(name: str) -> list[dict]:
    with open(CSV_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def esc(val) -> str:
    return html.escape(str(val or ""))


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
    pkg_inc = load("05_package_sub_services.csv")
    tiers = load("06_stander_price_ranged_subtiers.csv")
    fuel = load("08_fuel_setup.csv")
    contract = json.loads((CSV_DIR / "contract.json").read_text(encoding="utf-8"))[0]
    kickbacks = json.loads((CSV_DIR / "kickback_discounts.json").read_text(encoding="utf-8"))

    # Parse non-financial & commercial contract details
    footer_clauses = [c.strip() for c in contract.get("quotationFooter", "").split("\t") if c.strip()]
    footer_li = "".join(f"<li>{esc(c)}</li>" for c in footer_clauses)
    kickback_txt = ", ".join(
        f"{k['serviceCode']} ({k['discount']} / Cust {k['customerCode']})" for k in kickbacks
    ) or "None"
    load_types_badges = " ".join(f"<code>{esc(x)}</code>" for x in contract.get("loadTypeArr", []) if x)
    flight_types_badges = " ".join(f"<code>{esc(x)}</code>" for x in contract.get("flightTypeArr", []) if x)
    airports_badges = " ".join(f"<code>{esc(x)}</code>" for x in contract.get("airportsArr", []) if x)
    groups_badges = " ".join(f"<code>{esc(x)}</code>" for x in contract.get("airportGroupsArr", []) if x)
    valid_from = contract.get("validFrom", "")[:10]
    valid_to = contract.get("validTo", "")[:10]
    effective_from = contract.get("effectiveFrom", "")[:10]
    created_date = contract.get("created", "")[:10]
    updated_date = contract.get("updated", "")[:10]
    status_badge = "<span class='badge badge-green'>Active</span>" if contract.get("statusCode") else "<span class='badge badge-amber'>Inactive</span>"
    yes_no = lambda b: "Yes" if b else "No"

    # 1. BSC Packages (OTR & RMF by MTOW) — deduplicate identical EAGS/EAS rows
    otr_map, rmf_map = {}, {}
    for p in pkgs:
        if p["modelCode"] == "":
            key = (p["packageCode"], p["mtowFrom"], p["mtowTo"], p["rampPrice"], p["fullPrice"])
            target = otr_map if p["airportGroupCode"] == "OTR" else (rmf_map if p["airportGroupCode"] == "RMF" else None)
            if target is None:
                continue
            if key not in target:
                target[key] = dict(p, suppliers=[p["supplierCode"]])
            elif p["supplierCode"] not in target[key]["suppliers"]:
                target[key]["suppliers"].append(p["supplierCode"])
    otr_pkgs = list(otr_map.values())
    rmf_pkgs = list(rmf_map.values())

    # Included sub-services summary for FP_OTR_51_999_CRMDAP_TTFN (deduplicated)
    inc_seen = set()
    inc_items = []
    inc_caps_by_pkg = defaultdict(dict)
    for r in pkg_inc:
        inc_caps_by_pkg[r["BasicAGSHCode"]][r["ServiceCode"]] = int(num(r["MaximumUse"], 1))
        if r["BasicAGSHCode"] == "FP_OTR_51_999_CRMDAP_TTFN" and r["ServiceCode"] not in inc_seen:
            inc_seen.add(r["ServiceCode"])
            inc_items.append(f"{r['ServiceName']} ({r['ServiceCode']}, max {int(num(r['MaximumUse'], 1))})")

    # 2. Core OTR Quotation items
    core_otr = [
        r for r in rules
        if r["QuotationSelected"] == "True"
        and ("OTR" in r["AirportGroupCode"] or r["AirportGroupCode"] == "*")
        and r["ServiceCode"] != "BSC"
    ]
    core_by_grp = defaultdict(list)
    for r in sorted(core_otr, key=lambda x: (int(num(x["QuotationOrder"], 9999)), x["ServiceCode"], x["SupplierCode"])):
        core_by_grp[r["ServiceGroupName"]].append(r)

    # 3. Tiered rows (LAND, PARK, JETUBE for OTR)
    tier_rows = [
        r for r in tiers
        if "OTR" in r["AirportGroupCode"] and r["ServiceCode"] in ("LAND", "PARK", "JETUBE")
    ]

    # 4. Latest fuel rates per (AirportCode, FuelTypeCode)
    latest_fuel = {}
    for fr in sorted(fuel, key=lambda x: x["StartDate"]):
        latest_fuel[(fr["AirportCode"], fr["FuelTypeCode"])] = fr

    # Build clean JSON dataset for the interactive calculator (sourced 100% from the 6 CSVs)
    hegn_fuel = latest_fuel.get(("HEGN", "JETA1"))
    calc_data = {
        "otrPackages": [
            {
                "code": p["packageCode"],
                "mtowFrom": num(p["mtowFrom"]),
                "mtowTo": num(p["mtowTo"]),
                "rampPrice": num(p["rampPrice"]),
            }
            for p in otr_pkgs
        ],
        "includedCaps": dict(inc_caps_by_pkg),
        "tiers": [
            {
                "svc": r["ServiceCode"],
                "day": int(num(r["DayTypeCode"])),
                "mtowFrom": num(r["MTOWFrom"]),
                "mtowTo": num(r["MTOWTo"]),
                "hrFrom": num(r["HourFrom"]),
                "hrTo": num(r["HourTo"]),
                "rate": num(r["StanderPrice"]),
                "minPrice": num(r["MinimumPrice"]),
                "surcharge": num(r["SurCharge"]),
            }
            for r in tier_rows
        ],
        "fuelUsdPerGal": round(num(hegn_fuel["Price"]) / 100.0, 4) if hegn_fuel else 2.7865,
    }
    calc_data_json = json.dumps(calc_data)

    # Build HTML tables
    def pkg_rows_html(items):
        rows_out = []
        for p in items:
            lo = int(num(p["mtowFrom"]))
            hi = int(num(p["mtowTo"]))
            band = f"{lo:,} – {hi:,} kg" if hi < 900000 else f"{lo:,}+ kg"
            rows_out.append(
                f"<tr>"
                f"<td><code>{esc(p['packageCode'])}</code></td>"
                f"<td>{esc(' / '.join(p['suppliers']))}</td>"
                f"<td class='num'>{band}</td>"
                f"<td class='num price'>${num(p['rampPrice']):,.2f}</td>"
                f"<td class='num muted'>${num(p['fullPrice']):,.2f}</td>"
                f"</tr>"
            )
        return "\n".join(rows_out)

    core_sections_html = []
    for grp in ["Airport Charges", "Pax Charges", "TAS Services", "Ramp Services"]:
        items = core_by_grp.get(grp, [])
        if not items:
            continue
        tr_list = []
        for r in items:
            unit, notes = calc_unit(r)
            day_lbl = {"0": "All", "1": "Day", "2": "Night"}.get(r["DayTypeCode"], r["DayTypeCode"])
            badges = []
            if r["CalcMethod"] == "AC":
                badges.append("<span class='badge badge-blue'>Tiered AC</span>")
            elif r["CalcMethod"] == "SL":
                badges.append("<span class='badge badge-purple'>Slab SL</span>")
            if num(r["ThirdPrice"]) != 0:
                badges.append("<span class='badge badge-green'>ThirdPrice</span>")
            if num(r["AirportTax"]) > 0:
                badges.append(f"<span class='badge badge-amber'>+{num(r['AirportTax'])*100:.0f}% Tax</span>")
            if r["ServiceCode"] == "TLTSRV":
                badges.append("<span class='badge badge-teal'>1 Free in BSC</span>")
            note_txt = "; ".join(notes)
            price_str = f"{unit:,.2f} {esc(r['CurrencyCode'])}"
            if r["CalcMethod"] == "AC":
                price_str = f"Min {unit:,.2f} {esc(r['CurrencyCode'])}"
            tr_list.append(
                f"<tr>"
                f"<td><code>{esc(r['ServiceCode'])}</code></td>"
                f"<td>{esc(r['PriceDescription'])} {' '.join(badges)}</td>"
                f"<td>{esc(r['SupplierCode'])}</td>"
                f"<td>{day_lbl}</td>"
                f"<td><code>{esc(r['UOM'])}</code></td>"
                f"<td class='num price'>{price_str}</td>"
                f"<td class='muted small'>{esc(note_txt)}</td>"
                f"</tr>"
            )
        core_sections_html.append(
            f"<div class='section-block'>"
            f"<h3>{esc(grp)} <span class='count-pill'>{len(items)} items</span></h3>"
            f"<table><thead><tr>"
            f"<th style='width:10%'>Code</th>"
            f"<th style='width:34%'>Service Description</th>"
            f"<th style='width:9%'>Supplier</th>"
            f"<th style='width:7%'>Day</th>"
            f"<th style='width:11%'>UOM</th>"
            f"<th class='num' style='width:14%'>Effective Rate</th>"
            f"<th style='width:15%'>Notes</th>"
            f"</tr></thead><tbody>{''.join(tr_list)}</tbody></table>"
            f"</div>"
        )

    # Tiered breakdown rows
    tier_tr = []
    for r in tier_rows:
        day_lbl = {"0": "All", "1": "Day", "2": "Night"}.get(r["DayTypeCode"], r["DayTypeCode"])
        lo_m, hi_m = int(num(r["MTOWFrom"]) / 1000), int(num(r["MTOWTo"]) / 1000)
        m_band = f"{lo_m} – {hi_m}t" if hi_m < 900 else f"{lo_m}+ t"
        lo_h, hi_h = int(num(r["HourFrom"])), int(num(r["HourTo"]))
        h_band = f"{lo_h} – {hi_h} min" if hi_h < 9000 else f"{lo_h}+ min"
        sc = f"+{num(r['SurCharge'])*100:.0f}%" if num(r["SurCharge"]) > 0 else "—"
        tier_tr.append(
            f"<tr>"
            f"<td><code>{esc(r['ServiceCode'])}</code></td>"
            f"<td>{esc(r['AirportCode'])}</td>"
            f"<td>{day_lbl}</td>"
            f"<td class='num'>{m_band}</td>"
            f"<td class='num'>{h_band}</td>"
            f"<td class='num price'>${num(r['StanderPrice']):,.4f}</td>"
            f"<td class='num'>{sc}</td>"
            f"<td class='num muted'>${num(r['MinimumPrice']):,.2f}</td>"
            f"</tr>"
        )

    # Fuel rows
    fuel_tr = []
    for (_, _), fr in sorted(latest_fuel.items()):
        rate_val = num(fr["Price"])
        usd_equiv = f"${rate_val/100:.4f}/gal" if fr["CurrencyCode"] == "USC" else f"${rate_val:.4f}/{fr['UOM']}"
        fuel_tr.append(
            f"<tr>"
            f"<td><strong>{esc(fr['AirportCode'])}</strong></td>"
            f"<td><code>{esc(fr['FuelTypeCode'])}</code></td>"
            f"<td>{esc(fr['StartDate'][:10])}</td>"
            f"<td>{esc(fr['SupplierCode'])}</td>"
            f"<td class='num price'>{usd_equiv}</td>"
            f"<td class='num muted'>{rate_val:,.2f} {esc(fr['CurrencyCode'])} / {esc(fr['UOM'])}</td>"
            f"</tr>"
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Contract #1 (Smart SGHA) — Official Price List &amp; Flight Total Calculator</title>
<style>
  :root {{
    --navy: #0f2942;
    --navy-light: #1e4268;
    --accent: #0284c7;
    --border: #dce3ec;
    --bg-soft: #f6f8fb;
    --text: #1e293b;
    --muted: #64748b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 20px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    color: var(--text);
    background: #eef2f7;
    font-size: 13px;
    line-height: 1.45;
  }}
  .sheet {{
    max-width: 1020px;
    margin: 0 auto;
    background: #ffffff;
    border-radius: 10px;
    box-shadow: 0 8px 28px rgba(15, 41, 66, 0.08);
    overflow: hidden;
  }}
  .header {{
    background: linear-gradient(135deg, var(--navy) 0%, var(--navy-light) 100%);
    color: #fff;
    padding: 24px 30px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
  }}
  .header h1 {{
    margin: 0 0 6px 0;
    font-size: 21px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }}
  .header .subtitle {{
    color: #cbd5e1;
    font-size: 12.5px;
    margin: 0;
  }}
  .header-actions {{
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 8px;
  }}
  .btn-print {{
    background: #ffffff;
    color: var(--navy);
    border: none;
    padding: 8px 16px;
    border-radius: 6px;
    font-weight: 600;
    font-size: 12.5px;
    cursor: pointer;
    box-shadow: 0 2px 6px rgba(0,0,0,0.15);
  }}
  .btn-print:hover {{ background: #f1f5f9; }}
  .header-total {{
    background: rgba(255,255,255,0.14);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 8px;
    padding: 8px 14px;
    text-align: right;
    min-width: 190px;
  }}
  .header-total .ht-label {{
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #bfdbfe;
    font-weight: 700;
  }}
  .header-total .ht-val {{
    font-size: 22px;
    font-weight: 800;
    color: #ffffff;
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
    margin-top: 2px;
  }}
  .header-total .ht-terms {{
    font-size: 10.5px;
    color: #dbeafe;
    margin-top: 2px;
  }}
  .summary-breakdown {{
    display: flex;
    justify-content: flex-end;
    gap: 24px;
    padding: 8px 14px;
    background: #f1f5f9;
    border: 1px solid var(--border);
    border-radius: 6px;
    margin-top: 8px;
    font-size: 12px;
  }}
  .summary-breakdown .sb-item {{ text-align: right; }}
  .summary-breakdown .sb-k {{ color: var(--muted); font-size: 10.5px; text-transform: uppercase; font-weight: 600; }}
  .summary-breakdown .sb-v {{ color: var(--navy); font-weight: 700; font-variant-numeric: tabular-nums; }}
  .meta-bar {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    padding: 14px 30px;
    background: var(--bg-soft);
    border-bottom: 1px solid var(--border);
  }}
  .meta-item .label {{
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    font-weight: 600;
  }}
  .meta-item .val {{
    font-size: 13px;
    font-weight: 700;
    color: var(--navy);
    margin-top: 2px;
  }}
  .content {{
    padding: 22px 30px 30px;
  }}
  h2 {{
    font-size: 15.5px;
    color: var(--navy);
    margin: 26px 0 10px;
    padding-bottom: 6px;
    border-bottom: 2px solid var(--navy);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  h2:first-child {{ margin-top: 0; }}
  h3 {{
    font-size: 13.5px;
    color: var(--navy-light);
    margin: 16px 0 8px;
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .count-pill {{
    font-size: 11px;
    font-weight: 600;
    background: #e2e8f0;
    color: var(--navy);
    padding: 2px 8px;
    border-radius: 999px;
  }}

  /* Interactive Calculator Box */
  .calc-box {{
    background: #f8fafc;
    border: 1.5px solid #cbd5e1;
    border-radius: 8px;
    padding: 16px 18px;
    margin-bottom: 20px;
  }}
  .calc-controls {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 10px 12px;
    margin-bottom: 12px;
  }}
  .field label {{
    display: block;
    font-size: 10.5px;
    font-weight: 600;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 3px;
  }}
  .field input, .field select {{
    width: 100%;
    padding: 6px 8px;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--navy);
    background: #fff;
  }}
  .toggles {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px 14px;
    padding: 8px 10px;
    background: #fff;
    border: 1px solid var(--border);
    border-radius: 6px;
    margin-bottom: 12px;
    font-size: 12px;
  }}
  .toggles label {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    cursor: pointer;
    font-weight: 500;
  }}
  .total-banner {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: linear-gradient(135deg, #0f2942 0%, #1d4ed8 100%);
    color: #fff;
    padding: 12px 18px;
    border-radius: 7px;
    margin-top: 8px;
  }}
  .total-banner .t-label {{
    font-size: 12.5px;
    font-weight: 600;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    color: #dbeafe;
  }}
  .total-banner .t-sub {{
    font-size: 11px;
    color: #bfdbfe;
    margin-top: 2px;
  }}
  .total-banner .t-amount {{
    font-size: 24px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
  }}
  .print-summary-bar {{
    display: none;
    background: var(--bg-soft);
    border: 1px solid var(--border);
    padding: 8px 12px;
    border-radius: 5px;
    margin-bottom: 10px;
    font-size: 11.5px;
    color: var(--navy);
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 10px;
    font-size: 12px;
  }}
  th {{
    background: var(--bg-soft);
    color: var(--navy);
    text-align: left;
    padding: 7px 8px;
    font-weight: 600;
    border-top: 1px solid var(--border);
    border-bottom: 1.5px solid #cbd5e1;
    font-size: 10.8px;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }}
  td {{
    padding: 6px 8px;
    border-bottom: 1px solid #edf2f7;
    vertical-align: middle;
  }}
  tbody tr:nth-child(even) {{ background: #fafcff; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .price {{ font-weight: 700; color: var(--navy); }}
  .muted {{ color: var(--muted); }}
  .small {{ font-size: 11px; }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    background: #f1f5f9;
    padding: 1px 5px;
    border-radius: 4px;
    color: #0f172a;
  }}
  .badge {{
    display: inline-block;
    font-size: 9.8px;
    font-weight: 600;
    padding: 1.5px 6px;
    border-radius: 999px;
    margin-left: 4px;
    vertical-align: middle;
  }}
  .badge-blue {{ background: #e0f2fe; color: #0369a1; }}
  .badge-purple {{ background: #f3e8ff; color: #7e22ce; }}
  .badge-green {{ background: #dcfce7; color: #15803d; }}
  .badge-amber {{ background: #fef3c7; color: #b45309; }}
  .badge-teal {{ background: #ccfbf1; color: #0f766e; }}
  .callout {{
    background: #f0f9ff;
    border-left: 4px solid var(--accent);
    padding: 10px 14px;
    border-radius: 0 6px 6px 0;
    margin: 10px 0 16px;
    font-size: 11.8px;
    color: #0c4a6e;
  }}
  .formula-strip {{
    background: var(--bg-soft);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 10px 14px;
    font-size: 11.8px;
    margin-top: 8px;
  }}
  .footer {{
    border-top: 1px solid var(--border);
    padding: 12px 30px;
    background: var(--bg-soft);
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: var(--muted);
  }}
  .section-block {{ break-inside: avoid; }}
  .detail-grid {{
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 14px;
    margin-bottom: 14px;
  }}
  .detail-card {{
    background: var(--bg-soft);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 12px 14px;
  }}
  .detail-card h4 {{
    margin: 0 0 8px 0;
    font-size: 11.5px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--navy);
    border-bottom: 1px solid var(--border);
    padding-bottom: 5px;
  }}
  .kv-table {{
    width: 100%;
    margin: 0;
    font-size: 11.8px;
  }}
  .kv-table td {{
    padding: 3.5px 4px;
    border-bottom: 1px dashed #e2e8f0;
    background: transparent !important;
  }}
  .kv-table tr:last-child td {{ border-bottom: none; }}
  .kv-table td.k {{ color: var(--muted); font-weight: 500; width: 44%; }}
  .kv-table td.v {{ color: var(--navy); font-weight: 600; }}
  .terms-list {{
    margin: 6px 0 0 18px;
    padding: 0;
    font-size: 11.8px;
    color: var(--text);
  }}
  .terms-list li {{ margin-bottom: 4px; }}
  @media (max-width: 640px) {{
    .calc-controls, .meta-bar, .detail-grid {{ grid-template-columns: 1fr; }}
  }}
  @media print {{
    @page {{ size: A4; margin: 12mm; }}
    body {{ background: #fff; padding: 0; font-size: 11px; }}
    .sheet {{ box-shadow: none; border-radius: 0; max-width: 100%; }}
    .header, .header-total, .total-banner, .meta-bar, .summary-breakdown, th, .callout, .badge {{
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    .btn-print, .calc-controls, .toggles {{ display: none !important; }}
    .print-summary-bar {{ display: block !important; }}
    .content {{ padding: 14px 18px; }}
    .page-break {{ page-break-before: always; }}
    tr {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="sheet">
  <div class="header">
    <div>
      <h1>Contract #1 — Smart SGHA Price List &amp; Flight Total</h1>
      <p class="subtitle">Egyptian Aviation Ground Handling, Airport Charges, Passenger Fees &amp; Fuel Schedule</p>
    </div>
    <div class="header-actions">
      <div class="header-total">
        <div class="ht-label">Contract Total Due (USD)</div>
        <div class="ht-val" id="headerTotalDue">$7,725.91</div>
        <div class="ht-terms">Ref TVS/2605/{contract.get("quotationRefNo")} &bull; {esc(contract.get("paymentMethod"))} Net {esc(contract.get("paymentTerm"))}d</div>
      </div>
      <button class="btn-print" onclick="window.print()">Print / Save as PDF</button>
    </div>
  </div>

  <div class="meta-bar">
    <div class="meta-item"><div class="label">Customer</div><div class="val">TVS &mdash; Smartwings, A.S.</div></div>
    <div class="meta-item"><div class="label">Contract Validity</div><div class="val">{esc(valid_from)} &ndash; {esc(valid_to)}</div></div>
    <div class="meta-item"><div class="label">Payment / Basis</div><div class="val">{esc(contract.get("paymentMethod"))} ({esc(contract.get("paymentTerm"))}d) &bull; {esc(contract.get("packagePrice"))}</div></div>
    <div class="meta-item"><div class="label">SGHA Standard</div><div class="val">IATA {esc(contract.get("iataVersionCode"))} (669 clauses)</div></div>
  </div>

  <div class="content">
    <h2>1. Contract Profile, Operational Scope &amp; Non-Financial Terms</h2>
    <div class="detail-grid">
      <div class="detail-card">
        <h4>Identity, Parties &amp; Governance</h4>
        <table class="kv-table">
          <tr><td class="k">Contract ID / Code</td><td class="v">#{contract.get("contractID")} &mdash; {esc(contract.get("contractCode"))} {status_badge}</td></tr>
          <tr><td class="k">Description</td><td class="v">{esc(contract.get("contractDescription"))}</td></tr>
          <tr><td class="k">Contract Type</td><td class="v">Type {contract.get("contractTypeID")} &mdash; Pax Handling (Code 105)</td></tr>
          <tr><td class="k">Customer / Billing To</td><td class="v">{esc(contract.get("customerCode"))} (Smartwings, A.S.) &rarr; {esc(contract.get("invoiceForCode"))}</td></tr>
          <tr><td class="k">IATA SGHA Scope</td><td class="v">{esc(contract.get("iataVersionCode"))} &bull; 669 / 1,033 clauses (Sec 1, 2, 3, 7) &bull; 168 services</td></tr>
          <tr><td class="k">Effective / Valid Dates</td><td class="v">Eff. {esc(effective_from)} &bull; Valid {esc(valid_from)} to {esc(valid_to)}</td></tr>
          <tr><td class="k">Created / Last Updated</td><td class="v">{esc(created_date)} / {esc(updated_date)}</td></tr>
          <tr><td class="k">Quotation Ref / Lifecycle</td><td class="v">TVS/2605/{contract.get("quotationRefNo")} &bull; Standard: {yes_no(contract.get("standerFlag"))} &bull; Terminated: No</td></tr>
        </table>
      </div>
      <div class="detail-card">
        <h4>Operational Scope &amp; Policies</h4>
        <table class="kv-table">
          <tr><td class="k">Airport Groups</td><td class="v">{groups_badges}</td></tr>
          <tr><td class="k">Covered Stations</td><td class="v">{airports_badges}</td></tr>
          <tr><td class="k">Flight Types</td><td class="v">{flight_types_badges} (Charter)</td></tr>
          <tr><td class="k">Load Types</td><td class="v">{load_types_badges}</td></tr>
          <tr><td class="k">Airlines / Aircraft</td><td class="v">All Airlines &amp; Aircraft (No exclusions)</td></tr>
          <tr><td class="k">Equipment Supplier Rule</td><td class="v">Enabled: {yes_no(contract.get("eqSupplierFlag"))} &bull; Mandatory: {yes_no(contract.get("eqSupplierMust"))}</td></tr>
          <tr><td class="k">Fuel Supplier Rule</td><td class="v">Enabled: {yes_no(contract.get("fuelSupplierFlag"))} &bull; Mandatory: {yes_no(contract.get("fuelSupplierMust"))}</td></tr>
          <tr><td class="k">Ground-Time Caps (NB / WB)</td><td class="v">Customer: {contract.get("customerNarrowLandingTime")}m / {contract.get("customerWideLandingTime")}m &bull; Supplier: {contract.get("supplierNarrowLandingTime")}m / {contract.get("supplierWideLandingTime")}m</td></tr>
          <tr><td class="k">Payment / Broker / Disb.</td><td class="v">{esc(contract.get("paymentMethod"))} {esc(contract.get("paymentTerm"))}d (USD) &bull; Broker: {esc(contract.get("brokerRate"))} &bull; Header Disb.: {esc(contract.get("disbursement"))}</td></tr>
          <tr><td class="k">Kickback Discounts</td><td class="v">{esc(kickback_txt)}</td></tr>
        </table>
      </div>
    </div>

    <h3>Covered Station Authority Thresholds (<code>Opr_Airports</code>)</h3>
    <table>
      <thead>
        <tr>
          <th>ICAO</th><th>IATA</th><th>Airport Name</th><th>Group</th><th>Auth.</th>
          <th class="num">Landing</th><th class="num">Parking</th><th class="num">Housing</th>
        </tr>
      </thead>
      <tbody>
        <tr><td><code>HEGN</code></td><td><code>HRG</code></td><td>Hurghada International Airport</td><td>OTR</td><td>EAC</td><td class="num">2 hrs</td><td class="num">3 hrs</td><td class="num">5 hrs</td></tr>
        <tr><td><code>HESH</code></td><td><code>SSH</code></td><td>Sharm El Sheikh International Airport</td><td>OTR</td><td>EAC</td><td class="num">2 hrs</td><td class="num">3 hrs</td><td class="num">5 hrs</td></tr>
        <tr><td><code>HEMA</code></td><td><code>RMF</code></td><td>Marsa Alam International Airport</td><td>RMF</td><td>EMAK</td><td class="num">1 hr</td><td class="num">5 hrs</td><td class="num">6 hrs</td></tr>
      </tbody>
    </table>

    <div class="detail-card" style="margin-bottom: 18px;">
      <h4>Official Contract Terms &amp; Quotation Footer Clauses</h4>
      <ul class="terms-list">{footer_li}</ul>
    </div>

    <h2>2. Flight Total Calculator &amp; Quotation Summary (HEGN / OTR)</h2>
    <div class="calc-box">
      <div class="calc-controls">
        <div class="field">
          <label for="mtow">MTOW (Metric Tons)</label>
          <input id="mtow" type="number" min="1" max="500" step="1" value="83">
        </div>
        <div class="field">
          <label for="dayType">Flight Time</label>
          <select id="dayType">
            <option value="1" selected>Day (DayType 1)</option>
            <option value="2">Night (+25%, DayType 2)</option>
          </select>
        </div>
        <div class="field">
          <label for="pax">Departing Intl PAX</label>
          <input id="pax" type="number" min="0" max="600" step="1" value="150">
        </div>
        <div class="field">
          <label for="parkHrs">Billable Parking (Hrs)</label>
          <input id="parkHrs" type="number" min="0" max="240" step="1" value="1">
        </div>
        <div class="field">
          <label for="jetube">Jet Tube Duration</label>
          <select id="jetube">
            <option value="60" selected>0–2 Hours (0% SurCharge)</option>
            <option value="180">2–6 Hours (+50% SurCharge)</option>
            <option value="400">6+ Hours (+100% SurCharge)</option>
            <option value="0">Not Used ($0)</option>
          </select>
        </div>
        <div class="field">
          <label for="toiletQty">Toilet Service Qty</label>
          <input id="toiletQty" type="number" min="0" max="10" step="1" value="1">
        </div>
        <div class="field">
          <label for="fuelGal">Jet A-1 Fuel (US Gal)</label>
          <input id="fuelGal" type="number" min="0" max="50000" step="100" value="0">
        </div>
        <div class="field">
          <label for="fxRate">EGP &rarr; USD Rate</label>
          <input id="fxRate" type="number" min="1" max="200" step="0.5" value="50">
        </div>
      </div>

      <div class="toggles">
        <label><input type="checkbox" id="optFlwme" checked> Follow Me ($21)</label>
        <label><input type="checkbox" id="optSupvsn" checked> TAS Supervision ($80)</label>
        <label><input type="checkbox" id="optPush" checked> Push Back NB ($143.75 w/ 25% tax)</label>
        <label><input type="checkbox" id="optGpu"> GPU 90 KVA ($130/hr)</label>
        <label><input type="checkbox" id="optAsu"> Air Starter NB ($95)</label>
        <label><input type="checkbox" id="optPaxbus"> Pax Bus ($45)</label>
        <label><input type="checkbox" id="optCrwbus"> Crew Bus ($30)</label>
      </div>

      <div id="printSummary" class="print-summary-bar"></div>

      <table>
        <thead>
          <tr>
            <th style="width:28%">Service</th>
            <th style="width:11%">CSV</th>
            <th class="num" style="width:8%">Qty</th>
            <th class="num" style="width:13%">Unit (USD)</th>
            <th class="num" style="width:14%">Total (USD)</th>
            <th style="width:26%">Rule / Calculation</th>
          </tr>
        </thead>
        <tbody id="calcBody"></tbody>
      </table>

      <div class="summary-breakdown">
        <div class="sb-item"><div class="sb-k">Services Subtotal</div><div class="sb-v" id="servicesSubtotal">$7,725.91</div></div>
        <div class="sb-item"><div class="sb-k">Header Disbursement ({esc(contract.get("disbursement"))}%)</div><div class="sb-v" id="headerDisb">$0.00</div></div>
        <div class="sb-item"><div class="sb-k">Payment Terms</div><div class="sb-v">{esc(contract.get("paymentMethod"))} &mdash; Net {esc(contract.get("paymentTerm"))} Days</div></div>
      </div>

      <div class="total-banner">
        <div>
          <div class="t-label">Contract Total Due (USD)</div>
          <div class="t-sub" id="totalSubtitle">HEGN (OTR) &bull; Contract #1 Smart SGHA</div>
        </div>
        <div class="t-amount" id="grandTotal">$7,725.91</div>
      </div>
    </div>

    <div class="page-break"></div>
    <h2>3. Basic Ground Handling (BSC) Packages — By MTOW</h2>
    <h3>OTR Airports (HEGN, HESH, HEBA, etc.) <span class="count-pill">{len(otr_pkgs)} tiers</span></h3>
    <table>
      <thead><tr><th>Package Code</th><th>Sup.</th><th class="num">MTOW Band</th><th class="num">Ramp Price</th><th class="num">Full Price</th></tr></thead>
      <tbody>{pkg_rows_html(otr_pkgs)}</tbody>
    </table>

    <h3>RMF Airport (HEMA) <span class="count-pill">{len(rmf_pkgs)} tiers</span></h3>
    <table>
      <thead><tr><th>Package Code</th><th>Sup.</th><th class="num">MTOW Band</th><th class="num">Ramp Price</th><th class="num">Full Price</th></tr></thead>
      <tbody>{pkg_rows_html(rmf_pkgs)}</tbody>
    </table>

    <div class="callout">
      <strong>Included Free in OTR Full Package (<code>FP_OTR_51_999_CRMDAP_TTFN</code>):</strong>
      {esc(', '.join(inc_items))}. Usage up to each cap is billed at <strong>$0.00</strong>; only extra units above the cap are charged.
    </div>

    <h2>4. Core Quotation Services — OTR Airports</h2>
    {''.join(core_sections_html)}

    <div class="page-break"></div>
    <h2>5. Tiered Airport Charge Schedules (OTR — EAC)</h2>
    <p class="muted small" style="margin-top:0;">
      <strong>AC (Accumulative)</strong> sums each weight band progressively (like tax brackets).
      <strong>SL (Slab)</strong> applies the single matching MTOW &amp; duration bracket plus any surcharge.
    </p>
    <table>
      <thead>
        <tr>
          <th>Service</th><th>Airport</th><th>Day</th>
          <th class="num">MTOW Band</th><th class="num">Time Band</th>
          <th class="num">Rate (USD)</th><th class="num">SurCharge</th><th class="num">Min Price</th>
        </tr>
      </thead>
      <tbody>{''.join(tier_tr)}</tbody>
    </table>

    <h2>6. Aviation Fuel Rates (Latest Active — Conditional)</h2>
    <table>
      <thead>
        <tr><th>Airport</th><th>Fuel Type</th><th>Effective</th><th>Supplier</th><th class="num">Effective Rate (USD)</th><th class="num">Raw Contract Rate</th></tr>
      </thead>
      <tbody>{''.join(fuel_tr)}</tbody>
    </table>

    <h2>7. 22-Step Pricing Formula Order (CSV 07)</h2>
    <div class="formula-strip">
      <strong>1.</strong> Base = <code>ThirdPrice</code> (if &ne; 0) else <code>StanderPrice</code> &nbsp;&rarr;&nbsp;
      <strong>2.</strong> &minus; <code>Discount</code> &nbsp;&rarr;&nbsp;
      <strong>3.</strong> Enforce <code>MinimumPrice</code> floor &nbsp;&rarr;&nbsp;
      <strong>4.</strong> + <code>Disbursement</code> &nbsp;&rarr;&nbsp;
      <strong>5.</strong> &times; (1 + <code>SurCharge</code>) &nbsp;&rarr;&nbsp;
      <strong>6.</strong> &times; (1 + <code>RightToUse</code>) &nbsp;&rarr;&nbsp;
      <strong>7.</strong> &times; (1 + <code>AirportTax</code>) = <strong>FinalPrice</strong>
    </div>
  </div>

  <div class="footer">
    <span>Generated from Contract #1 active CSV datasets (02, 04, 05, 06, 07, 08)</span>
    <span>TAS Ground Handling &bull; Print-Ready A4 Sheet</span>
  </div>
</div>

<script>
const DATA = {calc_data_json};

function round2(n) {{
  return Math.round((n + Number.EPSILON) * 100) / 100;
}}
function fmt(n) {{
  return '$' + n.toLocaleString('en-US', {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
}}

function lookupBSC(mtowTons) {{
  const kg = mtowTons * 1000;
  for (const p of DATA.otrPackages) {{
    if ((p.mtowFrom < kg && kg <= p.mtowTo) || (p.mtowFrom === 0 && kg <= p.mtowTo)) {{
      return p;
    }}
  }}
  return DATA.otrPackages[DATA.otrPackages.length - 1];
}}

function calcAC(svc, dayType, mtowTons) {{
  const kg = mtowTons * 1000;
  const rows = DATA.tiers
    .filter(t => t.svc === svc && t.day === dayType)
    .sort((a, b) => a.mtowFrom - b.mtowFrom);
  let total = 0, minP = 0;
  const parts = [];
  for (const r of rows) {{
    minP = Math.max(minP, r.minPrice);
    if (kg > r.mtowFrom) {{
      const tons = (Math.min(kg, r.mtowTo) - r.mtowFrom) / 1000;
      total += tons * r.rate;
      parts.push(`${{tons}}t×$${{r.rate}}`);
    }}
  }}
  const unit = round2(Math.max(total, minP));
  const note = total < minP ? `MinPrice floor ($${{minP.toFixed(2)}})` : `AC: ${{parts.join(' + ')}}`;
  return {{ unit, note }};
}}

function calcJetube(mtowTons, mins) {{
  const kg = mtowTons * 1000;
  const row = DATA.tiers.find(t =>
    t.svc === 'JETUBE' &&
    t.mtowFrom <= kg && kg <= t.mtowTo &&
    t.hrFrom <= mins && mins <= t.hrTo
  );
  if (!row) return {{ unit: 0, note: 'No matching bracket' }};
  const unit = round2(row.rate * (1 + row.surcharge));
  const scTxt = row.surcharge > 0 ? ` +${{Math.round(row.surcharge*100)}}% SurCharge` : '';
  return {{ unit, note: `SL: ${{row.mtowFrom/1000}}-${{row.mtowTo/1000}}t, ${{row.hrFrom}}-${{row.hrTo}}m${{scTxt}}` }};
}}

function recalculate() {{
  const mtow = Math.max(1, parseFloat(document.getElementById('mtow').value) || 83);
  const dayType = parseInt(document.getElementById('dayType').value, 10);
  const pax = Math.max(0, parseInt(document.getElementById('pax').value, 10) || 0);
  const parkHrs = Math.max(0, parseFloat(document.getElementById('parkHrs').value) || 0);
  const jetubeMins = parseInt(document.getElementById('jetube').value, 10);
  const toiletQty = Math.max(0, parseInt(document.getElementById('toiletQty').value, 10) || 0);
  const fuelGal = Math.max(0, parseFloat(document.getElementById('fuelGal').value) || 0);
  const fx = Math.max(1, parseFloat(document.getElementById('fxRate').value) || 50);

  const lines = [];

  // 1. BSC Package (CSV 04)
  const bsc = lookupBSC(mtow);
  lines.push({{
    svc: 'BSC (Basic Ground Handling)', csv: '04', qty: 1,
    unit: bsc.rampPrice, total: bsc.rampPrice,
    why: `${{bsc.code}} RampPrice (${{mtow}}t)`
  }});

  // 2. LAND (CSV 02+06+07)
  const land = calcAC('LAND', dayType, mtow);
  lines.push({{
    svc: `LAND (Landing ${{dayType === 1 ? 'Day' : 'Night'}})`, csv: '02+06+07', qty: 1,
    unit: land.unit, total: land.unit, why: land.note
  }});

  // 3. PARK (CSV 02+06+07)
  if (parkHrs > 0) {{
    const park = calcAC('PARK', dayType, mtow);
    lines.push({{
      svc: `PARK (Parking ${{dayType === 1 ? 'Day' : 'Night'}})`, csv: '02+06+07', qty: parkHrs,
      unit: park.unit, total: round2(park.unit * parkHrs), why: park.note
    }});
  }}

  // 4. JETUBE (CSV 02+06+07)
  if (jetubeMins > 0) {{
    const jt = calcJetube(mtow, jetubeMins);
    lines.push({{
      svc: 'JETUBE (Jet Tube - HEGN)', csv: '02+06+07', qty: 1,
      unit: jt.unit, total: jt.unit, why: jt.note
    }});
  }}

  // 5. Optional Flat / Override / Tax Services
  if (document.getElementById('optFlwme').checked) {{
    lines.push({{ svc: 'FLWME (Follow Me)', csv: '02+07', qty: 1, unit: 21.00, total: 21.00, why: 'Flat StanderPrice' }});
  }}
  if (document.getElementById('optSupvsn').checked) {{
    lines.push({{ svc: 'SUPVSN (TAS Supervision)', csv: '02+07', qty: 1, unit: 80.00, total: 80.00, why: 'ThirdPrice override ($150 -> $80)' }});
  }}
  if (document.getElementById('optPush').checked) {{
    lines.push({{ svc: 'PUSH (Push Back NB)', csv: '02+07', qty: 1, unit: 143.75, total: 143.75, why: '$115 + 25% AirportTax ($28.75)' }});
  }}
  if (document.getElementById('optGpu').checked) {{
    lines.push({{ svc: 'GPU (Ground Power 90 KVA)', csv: '02+07', qty: 1, unit: 130.00, total: 130.00, why: 'Flat StanderPrice (1 hr)' }});
  }}
  if (document.getElementById('optAsu').checked) {{
    lines.push({{ svc: 'ASU (Air Starter NB)', csv: '02+07', qty: 1, unit: 95.00, total: 95.00, why: 'Flat StanderPrice' }});
  }}
  if (document.getElementById('optPaxbus').checked) {{
    lines.push({{ svc: 'PAXBUS (Passenger Bus)', csv: '02+07', qty: 1, unit: 45.00, total: 45.00, why: 'Flat StanderPrice' }});
  }}
  if (document.getElementById('optCrwbus').checked) {{
    lines.push({{ svc: 'CRWBUS (Crew Microbus)', csv: '02+07', qty: 1, unit: 30.00, total: 30.00, why: 'Flat StanderPrice' }});
  }}

  // 6. Toilet Service (CSV 02+05+07 — included cap check)
  if (toiletQty > 0) {{
    const freeCap = (DATA.includedCaps[bsc.code] && DATA.includedCaps[bsc.code]['TLTSRV']) || 0;
    const billable = Math.max(0, toiletQty - freeCap);
    lines.push({{
      svc: 'TLTSRV (Toilet Service)', csv: freeCap > 0 ? '02+05+07' : '02+07',
      qty: billable, unit: 145.00, total: round2(145.00 * billable),
      why: freeCap > 0 ? `BSC includes ${{freeCap}} free -> billing ${{billable}}/${{toiletQty}}` : 'Flat StanderPrice'
    }});
  }}

  // 7. Passenger Fees (CSV 02+07)
  if (pax > 0) {{
    lines.push({{ svc: 'IntlDepPax (Intl Departure Pax)', csv: '02+07', qty: pax, unit: 29.71, total: round2(29.71 * pax), why: 'Per departing PAX' }});
    lines.push({{ svc: 'DFSSP (Security System Fee)', csv: '02+07', qty: pax, unit: 2.00, total: round2(2.00 * pax), why: 'Per departing PAX (HEGN)' }});
    const pffUsd = round2((15.30 / fx) * 100) / 100; // keep 4-dec precision for total
    const pffExact = 15.30 / fx;
    lines.push({{ svc: 'PFF (Police Fund Fee - EGP)', csv: '02+07', qty: pax, unit: round2(pffExact), total: round2(pffExact * pax), why: `15.30 EGP / ${{fx}}` }});
  }}

  // 8. Conditional Fuel (CSV 08)
  if (fuelGal > 0) {{
    const fr = DATA.fuelUsdPerGal;
    lines.push({{
      svc: 'JETA1 (Aviation Fuel)', csv: '08', qty: fuelGal,
      unit: fr, total: round2(fr * fuelGal), why: `$${{fr.toFixed(4)}}/gal at HEGN`
    }});
  }}

  const subtotal = round2(lines.reduce((s, x) => s + x.total, 0));
  const headerDisbRate = {num(contract.get("disbursement"))};
  const headerDisbAmt = round2(subtotal * (headerDisbRate / 100));
  const grand = round2(subtotal + headerDisbAmt);

  document.getElementById('calcBody').innerHTML = lines.map(l => `
    <tr>
      <td><strong>${{l.svc}}</strong></td>
      <td><code>${{l.csv}}</code></td>
      <td class="num">${{l.qty}}</td>
      <td class="num">${{fmt(l.unit)}}</td>
      <td class="num price">${{fmt(l.total)}}</td>
      <td class="muted small">${{l.why}}</td>
    </tr>
  `).join('');

  document.getElementById('servicesSubtotal').textContent = fmt(subtotal);
  document.getElementById('headerDisb').textContent = fmt(headerDisbAmt);
  document.getElementById('grandTotal').textContent = fmt(grand);
  document.getElementById('headerTotalDue').textContent = fmt(grand);
  const summaryText = `HEGN (OTR) • ${{mtow}}t • ${{dayType === 1 ? 'Day' : 'Night'}} • ${{pax}} PAX • ${{parkHrs}}h Park • ${{jetubeMins ? jetubeMins + 'm JetTube' : 'No JetTube'}} • ${{toiletQty}} Toilet • ${{fuelGal.toLocaleString()}} gal Fuel`;
  document.getElementById('totalSubtitle').textContent = summaryText;
  document.getElementById('printSummary').innerHTML = `<strong>Flight Parameters:</strong> ${{summaryText}}`;
}}

document.querySelectorAll('.calc-box input, .calc-box select').forEach(el => {{
  el.addEventListener('input', recalculate);
  el.addEventListener('change', recalculate);
}});
recalculate();
</script>
</body>
</html>
"""

    out_path = BASE_DIR / "contract_1_price_list.html"
    out_path.write_text(html_doc, encoding="utf-8")
    print(f"Wrote {out_path} ({len(html_doc):,} bytes)")


if __name__ == "__main__":
    main()
